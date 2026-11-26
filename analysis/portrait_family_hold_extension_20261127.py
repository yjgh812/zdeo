#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_family_hold_extension_20261127.py — 家族持有期延展研究(零交易权, 只读)
================================================================================
背景(2026-11-27 主人决策: 波段2-3周为主, 涨得好可拿数月): 回答三个问题——
  1) 持有期从20日延展到40/60日, 家族超额是否衰减、还显不显著?
  2) 20日后浮盈, 继续拿20日的期望(涨得好的股票该不该多拿)?
  3) 20日后浮亏, 继续拿20日的期望(为-8%硬止损提供条件证据)?
口径与家族右尾画像件一致(家族=pos60∈[0.51,0.769076)∧vola20<0.015339, float32量化+精确边;
窗=[20230101,20261022]; 超额=fwdK−同日全市场中位; 日度等权NW(20)t)。
产物 reports/PORTRAIT_FAMILY_HOLD_EXTENSION_20261127.json。运行须避开与其他大内存计算并发。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]
OUT = "reports/PORTRAIT_FAMILY_HOLD_EXTENSION_20261127.json"
KS = (20, 40, 60)


def nw_t(x, lag=20):
    x = np.asarray(x, float)
    n = len(x)
    m = x.mean()
    e = x - m
    s = float((e * e).sum() / n)
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=120)
    df = pd.read_sql_query("SELECT code, date, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
                           "AND CAST(date AS INTEGER)>=20220901 ORDER BY code, date", con)
    con.close()
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    df = df.reset_index(drop=True)
    g = df.groupby("code", sort=False)
    df["ret1"] = (df["close"] / g["close"].shift(1) - 1.0).fillna(0.0)
    df["vola20"] = df.groupby("code", sort=False)["ret1"].transform(lambda s: s.rolling(20, min_periods=20).std(ddof=0))
    lo = g["close"].transform(lambda s: s.rolling(60, min_periods=60).min())
    hi = g["close"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["pos60"] = (df["close"] - lo) / (hi - lo)
    for k in KS:
        df["fwd%d" % k] = (g["close"].shift(-k) / df["close"] - 1.0).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    w = df[(df["date"] >= 20230101) & (df["date"] <= cutoff)].copy()
    for k in KS:
        med = w.groupby("date")["fwd%d" % k].transform("median")
        w["exc%d" % k] = w["fwd%d" % k] - med
    fam = w[w["fam"]]
    res = {"built_at": time.strftime("%F %T"), "window": [20230101, int(cutoff)],
           "family_rows": int(len(fam)), "family_days": int(fam["date"].nunique())}
    # Q1 各持有期超额与显著性(fwdK 在窗口尾部无定义, 各持有期用各自有效行/有效日)
    for k in KS:
        sub = fam[fam["exc%d" % k].notna()]
        m, t = nw_t(sub.groupby("date")["exc%d" % k].mean().to_numpy())
        res["hold%d.excess_daily_mean" % k] = round(m * 100, 4)
        res["hold%d.nw_t" % k] = round(t, 4)
        res["hold%d.share_pos" % k] = round(float((sub["fwd%d" % k] > 0).mean()) * 100, 2)
        res["hold%d.n_days_valid" % k] = int(sub["date"].nunique())
    # Q2 20日后浮盈, 继续拿20日的增量期望(仅限 fwd40 有效的行)
    up = fam[(fam["fwd20"] > 0) & fam["fwd40"].notna()]
    dn = fam[(fam["fwd20"] < 0) & fam["fwd40"].notna()]
    res["cond.up.n"] = int(len(up))
    res["cond.up.inc20_mean"] = round(float((up["fwd40"] - up["fwd20"]).mean()) * 100, 4)
    res["cond.up.inc20_share_pos"] = round(float(((up["fwd40"] - up["fwd20"]) > 0).mean()) * 100, 2)
    res["cond.up.fwd40_mean"] = round(float(up["fwd40"].mean()) * 100, 4)
    res["cond.dn.n"] = int(len(dn))
    res["cond.dn.inc20_mean"] = round(float((dn["fwd40"] - dn["fwd20"]).mean()) * 100, 4)
    res["cond.dn.inc20_share_pos"] = round(float(((dn["fwd40"] - dn["fwd20"]) > 0).mean()) * 100, 2)
    res["cond.dn.fwd40_mean"] = round(float(dn["fwd40"].mean()) * 100, 4)
    # Q3 涨得好的子集(fwd20>=10%) 继续拿到 60 日
    big = fam[(fam["fwd20"] >= 0.10) & fam["fwd60"].notna()]
    res["cond.big.n"] = int(len(big))
    res["cond.big.fwd60_mean"] = round(float(big["fwd60"].mean()) * 100, 4)
    res["cond.big.fwd60_share_ge20"] = round(float((big["fwd60"] >= 0.20).mean()) * 100, 2)
    res["cond.big.inc40_mean"] = round(float((big["fwd60"] - big["fwd20"]).mean()) * 100, 4)
    res["cond.big.inc40_share_pos"] = round(float(((big["fwd60"] - big["fwd20"]) > 0).mean()) * 100, 2)
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("家族 %d 行 / %d 天 | 耗时 %.0fs" % (len(fam), fam["date"].nunique(), time.time() - t0))
    for k in KS:
        print("持有%d日(有效%d天): 日度超额均值 %+.3f%% | NW(20)t=%.3f | 原始胜率 %.1f%%" % (
            k, res["hold%d.n_days_valid" % k], res["hold%d.excess_daily_mean" % k],
            res["hold%d.nw_t" % k], res["hold%d.share_pos" % k]))
    print("20日后浮盈(n=%d): 再拿20日增量 %+.3f%% | 增量>0概率 %.1f%% | 40日累计 %+.3f%%" % (
        res["cond.up.n"], res["cond.up.inc20_mean"], res["cond.up.inc20_share_pos"], res["cond.up.fwd40_mean"]))
    print("20日后浮亏(n=%d): 再拿20日增量 %+.3f%% | 增量>0概率 %.1f%% | 40日累计 %+.3f%%" % (
        res["cond.dn.n"], res["cond.dn.inc20_mean"], res["cond.dn.inc20_share_pos"], res["cond.dn.fwd40_mean"]))
    print("20日已涨10%%+(n=%d): 拿到60日累计 %+.3f%% | 60日>=20%%概率 %.1f%% | 40日增量 %+.3f%%(>0概率 %.1f%%)" % (
        res["cond.big.n"], res["cond.big.fwd60_mean"], res["cond.big.fwd60_share_ge20"],
        res["cond.big.inc40_mean"], res["cond.big.inc40_share_pos"]))
    print("落 %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
