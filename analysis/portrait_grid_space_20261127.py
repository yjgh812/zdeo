#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_grid_space_20261127.py — 全格子空间画像(P1 家族外开拓第一步; 描述性, 零交易权, 只读)
================================================================================
背景(H-R9 FAIL 后按 PREREG 边界: 空间来源转向家族外): 把市场按 60日位置(5桶, H-R6 精确边)×20日波动率
(5桶, H-R6 精确边)分 25 格, 逐格算 OOS(20230101~20261022): 行数/超额行级均值/日度NW(20)t/胜率/
触及+10%概率(MFE20>=10%)/触及+20%概率——定位『空间大』的格子在哪里。
性质: 描述性画像(用于定位研究), 格级结论未经预注册验证, 不构成选股规则; 单格显著声明须预注册。
产物 reports/PORTRAIT_GRID_SPACE_20261127.json。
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
OUT = "reports/PORTRAIT_GRID_SPACE_20261127.json"
POS_CN = ["p1最低", "p2低", "p3中低", "p4中高", "p5最高"]
VOL_CN = ["v1极低", "v2低", "v3中", "v4高", "v5极高"]


def nw_t(x, lag=20):
    x = np.asarray(x, float)
    n = len(x)
    if n < 30:
        return np.nan, np.nan
    m = x.mean()
    e = x - m
    s = float((e * e).sum() / n)
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=300)
    df = pd.read_sql_query("SELECT code, date, high, low, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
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
    df["fwd20"] = (g["close"].shift(-20) / df["close"] - 1.0).astype("float32")
    mfe = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max()).shift(-20)
    df["mfe20"] = (mfe / df["close"] - 1.0).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    pb = np.digitize(df["pos60"].to_numpy(), E_POS)
    vb = np.digitize(df["vola20"].to_numpy(), E_VOL)
    df["pb"] = pb
    df["vb"] = vb
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    w = df[(df["date"] >= 20230101) & (df["date"] <= cutoff) & df["fwd20"].notna()].copy()
    med = w.groupby("date")["fwd20"].transform("median")
    w["excess"] = w["fwd20"] - med
    res = {"built_at": time.strftime("%F %T"), "window": [20230101, int(cutoff)], "rows": int(len(w)),
           "nature": "描述性画像, 格级结论未经预注册验证, 不构成选股规则", "grid": []}
    print("窗 %d~%d | 有效行 %d | 耗时 %.0fs" % (20230101, cutoff, len(w), time.time() - t0))
    print("%-8s %-8s %8s %10s %8s %8s %10s %10s" % ("位置", "波动", "行数", "超额均值", "日度t", "胜率", "触及10%", "触及20%"))
    for p in range(5):
        for v in range(5):
            sub = w[(w["pb"] == p) & (w["vb"] == v)]
            if len(sub) < 200:
                continue
            m, t = nw_t(sub.groupby("date")["excess"].mean().to_numpy())
            rec = {"pos": POS_CN[p], "vol": VOL_CN[v], "n": int(len(sub)),
                   "excess_row_mean_pct": round(float(sub["excess"].mean()) * 100, 3),
                   "nw_t": round(float(t), 3) if np.isfinite(t) else None,
                   "share_pos_pct": round(float((sub["fwd20"] > 0).mean()) * 100, 1),
                   "mfe10_pct": round(float((sub["mfe20"] >= 0.10).mean()) * 100, 1),
                   "mfe20_pct": round(float((sub["mfe20"] >= 0.20).mean()) * 100, 1)}
            res["grid"].append(rec)
            print("%-8s %-8s %8d %10.2f%% %8.2f %7.1f%% %9.1f%% %9.1f%%" % (
                POS_CN[p], VOL_CN[v], rec["n"], rec["excess_row_mean_pct"], rec["nw_t"] or 0,
                rec["share_pos_pct"], rec["mfe10_pct"], rec["mfe20_pct"]))
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("落 %s | 性质: 描述性画像, 格级结论未经预注册验证" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
