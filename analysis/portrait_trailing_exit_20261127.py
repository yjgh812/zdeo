#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_trailing_exit_20261127.py — 家族命中后的退出规则探索(零交易权, 只读)
================================================================================
背景(三百七十六登记待立项; 主人决策: 波段2-3周为主、涨得好可拿数月): 入场与持有期已验证,
本件探索退出规则的量化结构。
规则(全部收盘价口径, entry=信号日收盘):
  R1 固定持有: 20/40/60 个交易日收盘离场(基准)
  SL 硬止损: 自入场价回撤 8% 离场(与现行止损链同口径), 未触发持有到 60 日
  R2 峰值回撤: 持有期内自持仓峰值回撤 X%(5/8/10/15)离场, 未触发持有到 60 日
  R3 追踪止盈: 触及+10%后自其后峰值回撤 Y%(5/8/10)离场; 未触及+10%则持有到 60 日
窗: OOS 20230101~20261022(路径可计算截止); 持有上限 60 个交易日。
性质: 探索性统计, 结构清晰再预注册, 不构成规则。
产物 reports/PORTRAIT_TRAILING_EXIT_20261127.json。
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
OUT = "reports/PORTRAIT_TRAILING_EXIT_20261127.json"
H = 60


def summarize(rets, name):
    r = np.asarray([x for x in rets if np.isfinite(x)], float)
    pos, neg = r[r > 0], r[r < 0]
    return {"name": name, "n": int(len(r)), "mean_pct": round(float(r.mean()) * 100, 3),
            "median_pct": round(float(np.median(r)) * 100, 3),
            "win_pct": round(float((r > 0).mean()) * 100, 1),
            "p90_pct": round(float(np.percentile(r, 90)) * 100, 2),
            "p10_pct": round(float(np.percentile(r, 10)) * 100, 2),
            "plr": round(float(pos.mean() / abs(neg.mean())), 3) if len(pos) and len(neg) else None}


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=300)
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
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    fam = df[(df["date"] >= 20230101) & (df["date"] <= cutoff) & df["fam"]]
    closes = {c: s.to_numpy(float) for c, s in df.groupby("code", sort=False)["close"]}
    pos_of = {}
    for c, s in df.groupby("code", sort=False)["date"]:
        pos_of[c] = {int(d): i for i, d in enumerate(s.to_numpy())}
    R1 = {20: [], 40: [], 60: []}
    SL, R2, R3 = {x: [] for x in (5, 8, 10, 15)}, {}, {y: [] for y in (5, 8, 10)}
    n_short = 0
    for code, d0 in zip(fam["code"].to_numpy(), fam["date"].to_numpy()):
        arr = closes.get(code)
        i0 = pos_of.get(code, {}).get(int(d0))
        if arr is None or i0 is None or i0 + 11 > len(arr):
            n_short += 1
            continue
        path = arr[i0 + 1:i0 + 1 + H]
        entry = arr[i0]
        ret = path / entry - 1.0
        peak = np.maximum.accumulate(path)
        dd = path / peak - 1.0
        last = path[-1] / entry - 1.0
        full60 = len(path) >= H
        for k in R1:
            if len(path) >= k:
                R1[k].append(path[k - 1] / entry - 1.0)
        h_sl = np.where(ret <= -0.08)[0]
        SL[8].append(path[h_sl[0]] / entry - 1.0 if len(h_sl) else last)
        for x in (5, 8, 10, 15):
            h2 = np.where(dd <= -x / 100.0)[0]
            R2.setdefault(x, []).append(path[h2[0]] / entry - 1.0 if len(h2) else last)
        for y in (5, 8, 10):
            h10 = np.where(ret >= 0.10)[0]
            if len(h10):
                seg = path[h10[0]:]
                pk = np.maximum.accumulate(seg)
                dd2 = seg / pk - 1.0
                h3 = np.where(dd2 <= -y / 100.0)[0]
                R3[y].append(seg[h3[0]] / entry - 1.0 if len(h3) else seg[-1] / entry - 1.0)
            else:
                R3[y].append((path[H - 1] if full60 else path[-1]) / entry - 1.0)
    res = {"built_at": time.strftime("%F %T"), "family_rows": int(len(fam)), "skipped_short": n_short,
           "nature": "探索性统计, 结构清晰再预注册, 不构成规则", "rules": []}
    for k in (20, 40, 60):
        res["rules"].append(summarize(R1[k], "R1_hold%d" % k))
    res["rules"].append(summarize(SL[8], "SL_stop8_hard"))
    for x in (5, 8, 10, 15):
        res["rules"].append(summarize(R2[x], "R2_peakdd%d" % x))
    for y in (5, 8, 10):
        res["rules"].append(summarize(R3[y], "R3_trail10_then%d" % y))
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("家族命中 %d 行(路径不足跳过 %d) | 耗时 %.0fs" % (len(fam), n_short, time.time() - t0))
    for r in res["rules"]:
        print("%-22s n=%6d | 均值 %+.3f%% 中位 %+.2f%% | 胜率 %.1f%% | P90 %+.1f%% P10 %+.1f%% | 盈亏比 %.2f" % (
            r["name"], r["n"], r["mean_pct"], r["median_pct"], r["win_pct"], r["p90_pct"], r["p10_pct"], r["plr"] or 0))
    print("性质: 探索性统计, 结构清晰再预注册, 不构成规则 | 落 %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
