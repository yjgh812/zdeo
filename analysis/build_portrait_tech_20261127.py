#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""build_portrait_tech_20261127.py — 画像技术指标库生成器(全市场逐日 BBI+MACD, 幂等, 零交易权)
================================================================================
主人令(2026-11-27): 画像系统要把每只股票的 BBI 和 MACD 计算在内。本件把全市场逐日技术指标
计算并落库, 作为画像系统的正式计算件:
  BBI  = (MA3 + MA6 + MA12 + MA24) / 4 (收盘价, qfq 前复权口径)
  MACD = DIF(EMA12-EMA26), DEA(EMA9 of DIF), 柱=(DIF-DEA)*2 (中国看盘惯例, 与 H-R10 同式)
落库: data/portrait_tech.db 表 tech_daily(code, date, bbi, dif, dea, hist, PRIMARY KEY(code,date));
build_meta 记录生成信息保证幂等(重复运行跳过或增量)。指标从每股首个有效行起算(ewm 全历史递归),
早期值受预热影响如实保留(不截断)。用法: python -I analysis/build_portrait_tech_20261127.py [--rebuild]
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
TECH = "D:/zcodesj/data/portrait_tech.db"


def main():
    t0 = time.time()
    rebuild = "--rebuild" in sys.argv
    os.makedirs(os.path.dirname(TECH), exist_ok=True)
    t = sqlite3.connect(TECH, timeout=120, isolation_level=None)
    t.execute("PRAGMA busy_timeout=120000")
    t.execute("CREATE TABLE IF NOT EXISTS tech_daily (code TEXT, date INTEGER, bbi REAL, dif REAL, dea REAL, hist REAL, "
              "PRIMARY KEY(code, date))")
    t.execute("CREATE TABLE IF NOT EXISTS build_meta (key TEXT PRIMARY KEY, value TEXT)")
    src_ver = t.execute("SELECT value FROM build_meta WHERE key='source_qfq_maxdate'").fetchone()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=300)
    qmax = con.execute("SELECT MAX(date) FROM stock_daily_meta_qfq").fetchone()[0]
    qmax = int(str(qmax))
    if src_ver and not rebuild:
        prev = int(src_ver[0])
        if qmax <= prev:
            print("[跳过] 源库无新数据(上次生成至 %s, 当前 %s); --rebuild 可强制重建" % (prev, qmax))
            con.close()
            t.close()
            return 0
        lo = prev
    else:
        lo = 0
    df = pd.read_sql_query("SELECT code, date, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
                           "AND CAST(date AS INTEGER)>=%d ORDER BY code, date" % (lo - 30 if lo else 0), con)
    con.close()
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    df = df.reset_index(drop=True)
    g = df.groupby("code", sort=False)
    c = df["close"].astype(float)
    ma3 = g["close"].transform(lambda s: s.rolling(3, min_periods=3).mean())
    ma6 = g["close"].transform(lambda s: s.rolling(6, min_periods=6).mean())
    ma12 = g["close"].transform(lambda s: s.rolling(12, min_periods=12).mean())
    ma24 = g["close"].transform(lambda s: s.rolling(24, min_periods=24).mean())
    df["bbi"] = ((ma3 + ma6 + ma12 + ma24) / 4.0).astype("float64")
    ema12 = g["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    ema26 = g["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    df["dif"] = (ema12 - ema26)
    df["dea"] = df.groupby("code", sort=False)["dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    df["hist"] = (df["dif"] - df["dea"]) * 2.0
    rows = df[["code", "date", "bbi", "dif", "dea", "hist"]].dropna(subset=["bbi"])
    rows = rows.where(pd.notna(rows), None)
    t.execute("BEGIN IMMEDIATE")
    if rebuild:
        t.execute("DELETE FROM tech_daily")
    try:
        if lo:
            t.execute("DELETE FROM tech_daily WHERE date>?", (lo,))
        chunk = 200000
        arr = rows.to_numpy(object)
        for i in range(0, len(arr), chunk):
            t.executemany("INSERT OR REPLACE INTO tech_daily VALUES (?,?,?,?,?,?)",
                          [tuple(x) for x in arr[i:i + chunk]])
        t.execute("INSERT OR REPLACE INTO build_meta VALUES ('source_qfq_maxdate', ?)", (str(qmax),))
        t.execute("INSERT OR REPLACE INTO build_meta VALUES ('built_at', ?)", (time.strftime("%F %T"),))
        n = t.execute("SELECT COUNT(*) FROM tech_daily").fetchone()[0]
        t.execute("COMMIT")
    except Exception:
        t.execute("ROLLBACK")
        raise
    print("源库最新 %d | 生成 tech_daily %d 行(%d 只) | 耗时 %.0fs" % (
        qmax, n, rows["code"].nunique(), time.time() - t0))
    chk = t.execute("SELECT code, date, bbi, dif, dea, hist FROM tech_daily WHERE code='600519' ORDER BY date DESC LIMIT 3").fetchall()
    for r in chk:
        print("  抽查 600519 贵州茅台:", r)
    t.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
