#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
m5_rebuild_from_m1_20261129.py — 一次性修复件:从 stock_minute_1 全量重派生 2026 年 stock_minute_5

背景: 生产聚合器(wb factor_engine/Scripts/update_minute_from_tdx.py)旧版 _aggregate_m5
  分组键=(code,btime) 缺 date → 批次跨日叠加(当天+次日的桶合成一行: open取首日/close取末日/
  量相加), 即台账四百零三/v2.10 审计的"6 个坏交易日"根因。2026-11-29 已修复分组键。
本件: 对 m1 覆盖的全部日期逐日 DELETE+重聚合重写 m5(复用修复后的 _aggregate_m5 保证口径
  与生产一致), 不区分哪天坏——重聚合天然消灭一切叠加行, 覆盖"精确找坏日"不可行(批次构成
  无法重演)的问题。m1 表不动(它是源)。
幂等: 重跑收敛同值。逐日 commit, 中断可续跑(--from 指定起始日)。
零交易权: 只修历史分钟数据, 不碰任何闸门/executor。

用法:
  python analysis/m5_rebuild_from_m1_20261129.py                # 全部 m1 覆盖日期
  python analysis/m5_rebuild_from_m1_20261129.py --from 20261101  # 从指定日起续跑
"""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

META_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"
sys.path.insert(0, r"D:\workbuddyspace\factor_engine\Scripts")
from update_minute_from_tdx import _aggregate_m5  # noqa: E402  生产聚合器修复版,口径唯一真源


def log(s):
    print(s, flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="from_date", type=int, default=0)
    args = ap.parse_args()

    con = sqlite3.connect(META_DB, timeout=300)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")

    dates = [r[0] for r in con.execute(
        "SELECT DISTINCT date FROM stock_minute_1 ORDER BY date")]
    if args.from_date:
        dates = [d for d in dates if d >= args.from_date]
    log(f"[RUN] 待重派生日: {len(dates)} 天 ({dates[0] if dates else '-'} ~ {dates[-1] if dates else '-'})")

    t0 = time.time()
    for i, d in enumerate(dates, 1):
        td = time.time()
        df = pd.read_sql_query(
            "SELECT code, date, time, open, high, low, close, amount, volume "
            "FROM stock_minute_1 WHERE date=? ORDER BY code, time", con, params=(d,))
        if df.empty:
            log(f"  {d}: m1 无行, 跳过")
            continue
        agg = _aggregate_m5(df)
        con.execute("BEGIN")
        con.execute("DELETE FROM stock_minute_5 WHERE date=?", (d,))
        con.executemany(
            "INSERT OR REPLACE INTO stock_minute_5 VALUES (?,?,?,?,?,?,?,?,?)",
            list(agg.itertuples(index=False, name=None)))
        con.commit()
        log(f"  [{i}/{len(dates)}] {d}: m1={len(df):,} → m5={len(agg):,} ({time.time()-td:.0f}s)")
    log(f"[OK] 完成 {len(dates)} 天, 总耗时 {time.time()-t0:.0f}s")

    # 终检: 行数守恒 sanity
    m1n = con.execute("SELECT COUNT(*) FROM stock_minute_1 WHERE date>=20260101").fetchone()[0]
    m5n = con.execute("SELECT COUNT(*) FROM stock_minute_5 WHERE date>=20260101").fetchone()[0]
    log(f"[CHECK] 2026 起 m1={m1n:,} 行, m5={m5n:,} 行(压缩比≈{m1n/max(m5n,1):.2f}, 正常≈5)")
    con.close()


if __name__ == "__main__":
    sys.exit(main())
