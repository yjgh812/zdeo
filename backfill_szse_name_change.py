#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
backfill_szse_name_change.py — 深交所官方"简称变更"全量回填(一次性研究回填件, 不挂调度)

目的: ST 历史区间表(stock_name_change, tushare namechange 口径)的双源交叉验证。
  深交所官网"简称变更"大全 = 与 tushare 无关的独立官方源, 深市半边全历史 1992 起。
  tushare 回填完成后跑对账: 深市段逐股简称序列两源比对, 不一致=数据真相级问题。

库表: D:\workbuddyspace\databases\fundamental_data.db stock_name_change_szse
  原样落深交所行(变更日期/证券代码/证券简称/变更前简称/变更后简称), PK(证券代码,变更日期,变更后简称)
  幂等 INSERT OR REPLACE, 重跑收敛同值。
源: akshare stock_info_sz_change_name(symbol='简称变更') — 实测 7513 行 1.9s, 免费无频控。
零交易权: 纯研究验证表, 不碰任何闸门/executor。

用法:
  python backfill_szse_name_change.py           # 全量回填
  python backfill_szse_name_change.py --check   # 只读统计
"""
import argparse
import sqlite3
import sys
import time

import akshare as ak

FUND_DB = r"D:\workbuddyspace\databases\fundamental_data.db"
TABLE = "stock_name_change_szse"


def log(s):
    print(s, flush=True)


def do_check() -> int:
    con = sqlite3.connect(f"file:{FUND_DB}?mode=ro", uri=True)
    try:
        n = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
        st = con.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE 变更后简称 LIKE '%ST%'").fetchone()[0]
        rng = con.execute(f"SELECT MIN(变更日期), MAX(变更日期) FROM {TABLE}").fetchone()
        log(f"[CHECK] {TABLE}: {n} 行 (ST段 {st}) 范围 {rng[0]}~{rng[1]}")
        return 0
    except Exception as e:
        log(f"[FAIL] {e}")
        return 2
    finally:
        con.close()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        return do_check()

    t0 = time.time()
    df = ak.stock_info_sz_change_name(symbol="简称变更")
    log(f"[RUN] 拉到 {len(df)} 行, 耗时 {time.time()-t0:.1f}s")

    con = sqlite3.connect(FUND_DB, timeout=120)
    con.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        变更日期 TEXT NOT NULL, 证券代码 TEXT NOT NULL, 证券简称 TEXT,
        变更前简称 TEXT, 变更后简称 TEXT,
        PRIMARY KEY (证券代码, 变更日期, 变更后简称))""")
    con.commit()
    recs = []
    for _, r in df.iterrows():
        code = str(r.get("证券代码", "")).zfill(6)
        d = str(r.get("变更日期", ""))[:10]
        if not code or not d:
            continue
        recs.append((d, code, str(r.get("证券简称", "")),
                     str(r.get("变更前简称", "")), str(r.get("变更后简称", ""))))
    con.executemany(f"INSERT OR REPLACE INTO {TABLE} VALUES (?,?,?,?,?)", recs)
    con.commit()
    n = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    st = con.execute(f"SELECT COUNT(*) FROM {TABLE} WHERE 变更后简称 LIKE '%ST%'").fetchone()[0]
    rng = con.execute(f"SELECT MIN(变更日期), MAX(变更日期) FROM {TABLE}").fetchone()
    con.close()
    log(f"[OK] 入库 {len(recs)} 行 | 表内 {n} 行 (ST段 {st}) | 范围 {rng[0]}~{rng[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
