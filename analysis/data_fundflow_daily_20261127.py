#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""data_fundflow_daily_20261127.py — 主力资金流每日增量采集(同花顺全市场快照, 兜底积累)
================================================================================
背景: 东财个股资金流历史接口断连、同花顺个股历史接口损坏(2026-11-27 实测), 主力资金流
历史回填暂无源。本件为务实兜底: 每日收盘后拉同花顺全市场资金流快照(约20秒), 按当日落库
积累, 日积月累形成自己的历史。
落库: fundamental_data.db 新表 fund_flow_ths_daily(code, date, inflow, outflow, net,
main_inflow, main_outflow, main_net, PRIMARY KEY(code,date)); 幂等(同日已采则跳过,
--force 可覆盖); 宇宙过滤=股票前缀 60/00/30。
用法: python -I analysis/data_fundflow_daily_20261127.py [--force]
"""
from __future__ import annotations

import sqlite3
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = "D:/workbuddyspace/databases/fundamental_data.db"


def num(x):
    """同花顺数值带单位: '5276.64万'/'1.14亿' → 元。"""
    try:
        s = str(x).replace(",", "").replace("%", "").strip()
        if s.endswith("亿"):
            return float(s[:-1]) * 1e8
        if s.endswith("万"):
            return float(s[:-1]) * 1e4
        return float(s)
    except (ValueError, TypeError):
        return None


def main():
    import akshare as ak
    force = "--force" in sys.argv
    # 归属锚: 显式 --date 优先; 否则 qfq 最新交易日(须在夜链更新后调用, 否则会把当日快照错记到昨日)
    if "--date" in sys.argv:
        last = int(sys.argv[sys.argv.index("--date") + 1])
        anchor = "显式 --date"
    else:
        q = sqlite3.connect("file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro", uri=True, timeout=120)
        last = int(str(q.execute("SELECT MAX(date) FROM stock_daily_meta_qfq").fetchone()[0]))
        q.close()
        anchor = "qfq最新交易日(夜链后调用才正确)"
    c = sqlite3.connect(DB, timeout=120, isolation_level=None)
    c.execute("PRAGMA busy_timeout=120000")
    c.execute("CREATE TABLE IF NOT EXISTS fund_flow_ths_daily ("
              "code TEXT, date INTEGER, price REAL, inflow REAL, outflow REAL, net REAL, "
              "main_inflow REAL, main_outflow REAL, main_net REAL, PRIMARY KEY(code, date))")
    t0 = time.time()
    df = ak.stock_fund_flow_individual(symbol="即时")
    if df is None or len(df) == 0:
        print("[STOP] 同花顺快照为空")
        c.close()
        return 3
    print("归属锚: %s = %d" % (anchor, last))
    have = c.execute("SELECT COUNT(*) FROM fund_flow_ths_daily WHERE date=?", (last,)).fetchone()[0]
    if have and not force:
        print("[跳过] %d 已采集 %d 行(--force 可覆盖)" % (last, have))
        c.close()
        return 0
    rows = []
    for _, r in df.iterrows():
        code = str(r.get("股票代码", "")).zfill(6)
        if code[:2] not in ("60", "00", "30"):
            continue
        inflow, outflow = num(r.get("流入资金")), num(r.get("流出资金"))
        net = num(r.get("净额"))
        if net is None and inflow is not None and outflow is not None:
            net = inflow - outflow
        # 同花顺即时口径无主力单列(主力流入/流出/净流入), 置 None(东财源恢复后补)
        rows.append((code, last, num(r.get("最新价")), inflow, outflow, net, None, None, None))
    rows = [x for x in rows if x[0]]
    c.execute("BEGIN IMMEDIATE")
    try:
        if force:
            c.execute("DELETE FROM fund_flow_ths_daily WHERE date=?", (last,))
        c.executemany("INSERT OR REPLACE INTO fund_flow_ths_daily VALUES (?,?,?,?,?,?,?,?,?)", rows)
        c.execute("COMMIT")
    except Exception:
        c.execute("ROLLBACK")
        raise
    print("[OK] %d 采集 %d 行(宇宙过滤后) | 耗时 %.0fs" % (last, len(rows), time.time() - t0))
    chk = c.execute("SELECT code, date, net, main_net FROM fund_flow_ths_daily LIMIT 3").fetchall()
    for r in chk:
        print("  抽查:", r)
    c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
