#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
st_hist_daily.py — 全历史股票改名/ST 状态区间表日更唯一写入方

背景: baostock 逐日 isST 字段 2015~2020 每天只标 4~12 只(真实约 100~200 只),
  2021 后创业板也只覆盖约 1/3——研究面板"逐日 ST 源"那些年基本无效(台账四百零三
  待主人裁决项"2017~2020 历史ST来源"的落地件)。改名记录(tushare namechange)是
  ST 状态的权威事实源: 简称带 ST/*ST/退 = 风险警示/退市整理, 区间字段完备。

库表: D:\workbuddyspace\databases\fundamental_data.db stock_name_change
  主键 (ts_code, start_date, name); INSERT OR REPLACE 幂等。
ST 判定口径(消费方示例 SQL):
  is_st      = name LIKE '%ST%'          -- 含 *ST/ST
  delisting  = name LIKE '%退市%' OR name LIKE '%退'  -- 退市整理期
  逐日判定: date BETWEEN start_date AND COALESCE(end_date, '20991231')
源: tushare pro namechange(与 MCP 同源; token=env TUSHARE_TOKEN → config/tushare_token.txt,
  照 build_qfq_meta_tdx.py 既有读取惯例)。单次上限 10000 条 → 按公告年分段。
零交易权: 只写研究用状态表, 不碰任何闸门/executor。

用法:
  python st_hist_daily.py                    # 增量(表内 MAX(ann_date) 当年 1/1 → 今天)
  python st_hist_daily.py --full             # 全历史回填(2010 起)
  python st_hist_daily.py --check            # 只读新鲜度
"""
import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path

import tushare as ts

FUND_DB = r"D:\workbuddyspace\databases\fundamental_data.db"
TABLE = "stock_name_change"
STALE_WARN_DAYS = 5
STALE_FAIL_DAYS = 14
FULL_START_YEAR = 2010


def log(s):
    print(s, flush=True)


def _get_pro():
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if not token:
        f = Path(r"D:\zcodesj\config\tushare_token.txt")
        if f.is_file():
            token = f.read_text(encoding="utf-8").strip()
    if not token:
        raise RuntimeError("TUSHARE_TOKEN missing (env → config/tushare_token.txt)")
    ts.set_token(token)
    return ts.pro_api()


def _fmt(y, m=None, d=None):
    return f"{y}{m:02d}{d:02d}" if m else f"{y}0101"


def do_check() -> int:
    con = sqlite3.connect(f"file:{FUND_DB}?mode=ro", uri=True)
    try:
        mx = con.execute(f"SELECT MAX(ann_date) FROM {TABLE}").fetchone()[0]
    except Exception as e:
        log(f"[FAIL] {e}")
        return 2
    finally:
        con.close()
    if not mx:
        log("[FAIL] 表为空")
        return 2
    gap = _days_gap(mx)
    log(f"[CHECK] {TABLE} 最新公告日={mx} 距今{gap}自然日")
    if gap >= STALE_FAIL_DAYS:
        log(f"[FAIL] 落后≥{STALE_FAIL_DAYS}天 → 运行 python st_hist_daily.py 补跑")
        return 2
    if gap >= STALE_WARN_DAYS:
        log(f"[WARN] 落后{gap}天")
        return 0
    log("[OK] 新鲜度正常")
    return 0


def _days_gap(ymd: str) -> int:
    from datetime import date
    return (date.today() - date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:8]))).days


def do_refresh(start_year: int, end_date: str, force: bool = False) -> int:
    pro = _get_pro()
    con = sqlite3.connect(FUND_DB, timeout=120)
    con.execute("""CREATE TABLE IF NOT EXISTS stock_name_change (
        ts_code TEXT NOT NULL, name TEXT NOT NULL, start_date TEXT,
        end_date TEXT, ann_date TEXT, change_reason TEXT,
        PRIMARY KEY (ts_code, start_date, name))""")
    con.commit()

    from datetime import date as _d
    today = _d.today()
    total = 0
    for year in range(start_year, today.year + 1):
        sd, ed = f"{year}0101", min(f"{year}1231", end_date)
        if sd > end_date:
            break
        # 断点续跑: 该年已有行且未指定 --force 时跳过(防重跑烧 tushare 1次/分钟额度)
        if not force:
            n_have = con.execute(
                f"SELECT COUNT(*) FROM {TABLE} WHERE ann_date LIKE '{year}%'").fetchone()[0]
            if n_have > 0:
                log(f"  {year}: 已有 {n_have} 行, SKIP(增量窗口内重复年份用 --force 重拉)")
                continue
        df = None
        year_failed = False
        for attempt in (1, 2, 3):
            try:
                df = pro.namechange(start_date=sd, end_date=ed,
                                    fields="ts_code,name,start_date,end_date,ann_date,change_reason")
                break
            except Exception as e:
                # namechange 频控=1次/分钟; 撞小时级限流=前轮烧穿额度, 等10分钟;
                # 撞天级额度(实测 5次/天)=今日额度耗尽, 立即中止不重试(重试也刷新窗口)。
                # 3次失败中止整轮(fail-loud), 次日夜链自动续跑(断点续跑 SKIP 已有年)。
                hourly = "小时" in str(e) or "hour" in str(e).lower()
                daily = "天" in str(e) or "day" in str(e).lower()
                if daily:
                    log(f"[FAIL] {year} 天级额度耗尽(5次/天), 中止本轮; 夜链次日自动续跑(断点续跑)")
                    con.close()
                    return 3
                log(f"[WARN] {year} attempt{attempt} 失败(等{'600' if hourly else '65'}s重试): {str(e)[:90]}")
                time.sleep(600 if hourly else 65)
                df = None
        else:
            log(f"[FAIL] {year} 连续3次失败, 中止本轮(额度窗口未恢复; 稍后 --full 重跑, 断点续跑)")
            con.close()
            return 3
        if df is None or len(df) == 0:
            log(f"  {year}: 0 行(接口空/失败)")
            continue
        if df is None or len(df) == 0:
            log(f"  {year}: 0 行(接口空/失败)")
            continue
        recs = [(str(r.ts_code), str(r.name),
                 str(r.start_date) if r.start_date else None,
                 str(r.end_date) if r.end_date else None,
                 str(r.ann_date) if r.ann_date else None,
                 str(r.change_reason) if r.change_reason else None)
                for r in df.itertuples(index=False)]
        con.executemany(
            f"INSERT OR REPLACE INTO {TABLE} VALUES (?,?,?,?,?,?)", recs)
        con.commit()
        total += len(recs)
        log(f"  {year}: {len(recs)} 行入库")
        time.sleep(65)  # namechange 频控 1次/分钟, 年与年之间等满间隔
    n = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    st_n = con.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE name LIKE '%ST%'").fetchone()[0]
    dl_n = con.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE name LIKE '%退市%' OR name LIKE '%退'").fetchone()[0]
    mx = con.execute(f"SELECT MAX(ann_date) FROM {TABLE}").fetchone()[0]
    con.close()
    log(f"[OK] 本轮 {total} 行 | 表内 {n} 行(ST段 {st_n}, 退市段 {dl_n}) | 最新公告日={mx}")
    if mx and _days_gap(mx) >= STALE_FAIL_DAYS:
        log("[FAIL] 更新后最新公告日仍落后≥14天(tushare 源未更新?)")
        return 2
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="改名/ST 状态区间表日更(tushare namechange)")
    ap.add_argument("--full", action="store_true", help="全历史回填(2010 起)")
    ap.add_argument("--check", action="store_true", help="只读新鲜度检查")
    args = ap.parse_args()
    if args.check:
        return do_check()

    from datetime import date
    end_date = date.today().strftime("%Y%m%d")
    if args.full:
        return do_refresh(FULL_START_YEAR, end_date)
    # 增量: 表内 MAX(ann_date) 所在年 1/1 → 今天(年度窗口重拉幂等)
    try:
        con = sqlite3.connect(f"file:{FUND_DB}?mode=ro", uri=True)
        mx = con.execute(f"SELECT MAX(ann_date) FROM {TABLE}").fetchone()[0]
        con.close()
        start_year = int(mx[:4]) if mx else FULL_START_YEAR
    except Exception:
        start_year = FULL_START_YEAR
    log(f"[RUN] {start_year}~{end_date}")
    return do_refresh(start_year, end_date)


if __name__ == "__main__":
    sys.exit(main())
