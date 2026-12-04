#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
unlock_hist_daily.py — 解禁历史研究表日更唯一写入方

库表: D:\zcodesj\event_calendar.db restricted_release_hist_em
  (M-2 解禁研究历史表, 2026-09-09 由 backfill_unlock_hist_2016_2026.py 一次性回填
   2016-01-01~2026-09-08, source=em_dxf_detail_20260909; 此前无日更接线 → 断在 2026-09-08。
   本件补齐日更, 与历史回填器同库同表同列同主键同口径。)

源: akshare 东财 dxf/detail 接口(与 backfill_unlock_hist_2016_2026.py 同源同列)。
  注: 源现多一列"解禁后20日涨跌幅"(前视列)——不入库, schema 12 列固定不变。
窗口: 默认从表内 MAX(float_date) 所在年 1 月 1 日 → 今天(年度窗口重拉, 幂等 REPLACE 收敛同值);
      跨年后自动进入新年份。节假日/接口空窗口如实记 0 行(解禁日集中在部分交易日, 空窗正常)。
幂等: INSERT OR REPLACE ON (float_date, code, type) 与历史回填器完全同键。
零交易权: 本件只写历史研究表, 不触碰任何闸门/executor/订单。R19 闸门消费的是前瞻表
  restricted_release(event_data_tools.py --refresh 维护), 与本件互不干扰。
检查: --check 只读新鲜度(照 lhb_update 口径: 落后≥5天 WARN, ≥14天 exit 2;
      以自然日差计, 解禁数据非每日必有, 周末/假期贴边属正常)。

用法:
  python unlock_hist_daily.py                                  # 增量日更(默认)
  python unlock_hist_daily.py --check                          # 只读新鲜度
  python unlock_hist_daily.py --from 20260909 --to 20261129    # 显式窗口(回补用)
"""
import argparse
import sqlite3
import sys
import time
from datetime import date, datetime

import akshare as ak

DB = r"D:\zcodesj\event_calendar.db"
TABLE = "restricted_release_hist_em"
SOURCE_TAG = "em_dxf_detail_daily"
STALE_WARN_DAYS = 5
STALE_FAIL_DAYS = 14


def log(s):
    print(s, flush=True)


def _fmt_date(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def _max_float_date(con: sqlite3.Connection):
    row = con.execute(f"SELECT MAX(float_date) FROM {TABLE}").fetchone()
    return row[0] if row else None


def _calc_gap_days(max_float_date: str) -> int:
    """表内最新解禁日距今天数(自然日)。"""
    y, m, d = (int(x) for x in max_float_date.split("-"))
    return (date.today() - date(y, m, d)).days


def do_check() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        mx = _max_float_date(con)
    finally:
        con.close()
    if not mx:
        log("[FAIL] 表为空")
        return 2
    gap = _calc_gap_days(mx)
    log(f"[CHECK] {TABLE} 最新解禁日={mx} 距今{gap}天(自然日)")
    if gap >= STALE_FAIL_DAYS:
        log(f"[FAIL] 落后≥{STALE_FAIL_DAYS}天 → 运行 python unlock_hist_daily.py 补跑")
        return 2
    if gap >= STALE_WARN_DAYS:
        log(f"[WARN] 落后{gap}天(周末/假期尾部属正常, 长假后请补跑)")
        return 0
    log("[OK] 新鲜度正常")
    return 0


def do_refresh(start: str, end: str) -> int:
    """拉 [start, end](YYYYMMDD) 窗口入库。返回夜链 tail 语义的退出码。"""
    con = sqlite3.connect(DB, timeout=60)
    con.execute("""CREATE TABLE IF NOT EXISTS restricted_release_hist_em (
        float_date TEXT NOT NULL, code TEXT NOT NULL, name TEXT, type TEXT,
        shares REAL, actual_shares REAL, actual_mv REAL, ratio REAL, prev_close REAL,
        pre20_chg REAL, source TEXT, fetch_date TEXT,
        PRIMARY KEY (float_date, code, type))""")
    con.commit()

    df = None
    for attempt in (1, 2, 3):
        try:
            df = ak.stock_restricted_release_detail_em(start_date=start, end_date=end)
            break
        except Exception as e:
            log(f"[WARN] 拉取 attempt{attempt} 失败: {str(e)[:120]}")
            time.sleep(5 * attempt)
            df = None
    if df is None or len(df) == 0:
        # 空窗口=该时段无解禁事件, 如实记 0 行(非失败); 接口连续失败同样落 WARN 行留痕
        log(f"[WARN] 窗口 {start}~{end} 拉取 0 行(接口空/失败; 节假日空窗正常, 连续多日空窗请人工复核)")
        con.close()
        return 0

    def fnum(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    fetch_date = datetime.now().strftime("%Y-%m-%d")
    recs = []
    for _, r in df.iterrows():
        fd = str(r.get("解禁时间", ""))[:10].replace("/", "-")
        code = str(r.get("股票代码", "")).zfill(6)
        if not fd or not code or code == "000000":
            continue
        recs.append((
            fd, code, r.get("股票简称"), r.get("限售股类型"),
            fnum(r.get("解禁数量")), fnum(r.get("实际解禁数量")),
            fnum(r.get("实际解禁市值")), fnum(r.get("占解禁前流通市值比例")),
            fnum(r.get("解禁前一交易日收盘价")), fnum(r.get("解禁前20日涨跌幅")),
            SOURCE_TAG, fetch_date))
    recs = [r for r in recs if r[0] and r[1]]
    con.executemany(
        f"INSERT OR REPLACE INTO {TABLE} VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", recs)
    con.commit()
    n_total = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    mx = _max_float_date(con)
    con.close()

    log(f"[OK] 窗口 {start}~{end} 入库 {len(recs)} 行 | 表内 {n_total} 行 | 最新解禁日={mx}")
    if mx:
        gap = _calc_gap_days(mx)
        if gap >= STALE_FAIL_DAYS:
            log(f"[FAIL] 更新后仍落后≥{STALE_FAIL_DAYS}天(接口数据未更新?)")
            return 2
        if gap >= STALE_WARN_DAYS:
            log(f"[WARN] 更新后最新解禁日距今{gap}天(近端无解禁事件属正常)")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="解禁历史研究表日更(akshare 东财 dxf/detail)")
    ap.add_argument("--check", action="store_true", help="只读新鲜度检查")
    ap.add_argument("--from", dest="from_date", default=None, help="起始 YYYYMMDD(显式窗口)")
    ap.add_argument("--to", dest="to_date", default=None, help="截止 YYYYMMDD(默认今天)")
    args = ap.parse_args()

    if args.check:
        return do_check()

    today = date.today()
    to_d = args.to_date or today.strftime("%Y%m%d")
    if args.from_date:
        start = args.from_date
    else:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            mx = _max_float_date(con)
        finally:
            con.close()
        if mx:
            start = f"{mx[:4]}0101".replace("-", "")
        else:
            start = "20260101"
    log(f"[RUN] 窗口 {start}~{to_d}")
    return do_refresh(start, to_d)


if __name__ == "__main__":
    sys.exit(main())
