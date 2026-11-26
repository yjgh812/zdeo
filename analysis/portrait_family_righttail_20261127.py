#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_family_righttail_20261127.py — 家族收益右尾/空间全画像 + 费后可执行性(零交易权, 只读)
================================================================================
背景(2026-11-27 主人决策): 「上涨空间大」= 20日内最大能涨到10%以上; 每次买3只优中选优;
波段2-3周可拿数月。本件回答: 家族未来20日的空间有多大(右尾分布/触及+10%概率/盈亏比/MFE)、
费后还剩多少、每天命中多少只(容量), 并量化「从230只随机选3只 vs 全买」的差距(筛选必要性的证据)。
口径与锚点复核件一致: 家族=pos60∈[0.51,0.769076) ∧ vola20<0.015339(float32量化+精确边, H-R6规则8);
窗=[20230101, 20261022](fwd20可计算性截止20261119)。买入口径两档: 当日收盘(理论)/次日开盘(可执行);
费用三档: 0.2%/0.4%/0.6%。产物 reports/PORTRAIT_FAMILY_RIGHTTAIL_20261127.json。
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
OUT = "reports/PORTRAIT_FAMILY_RIGHTTAIL_20261127.json"


def pct(x):
    return [round(float(np.percentile(x, q)), 4) for q in (25, 50, 75, 90, 95, 99)]


def suite(x, name):
    x = np.asarray(x, float)
    pos = x[x > 0]
    neg = x[x < 0]
    return {name + ".n": int(len(x)), name + ".mean": round(float(x.mean()), 4),
            name + ".pct25_50_75_90_95_99": pct(x),
            name + ".share_gt0": round(float((x > 0).mean()), 4),
            name + ".share_ge5": round(float((x >= 0.05).mean()), 4),
            name + ".share_ge10": round(float((x >= 0.10).mean()), 4),
            name + ".share_ge20": round(float((x >= 0.20).mean()), 4),
            name + ".mean_win": round(float(pos.mean()) if len(pos) else np.nan, 4),
            name + ".mean_loss": round(float(neg.mean()) if len(neg) else np.nan, 4),
            name + ".plr": round(float(pos.mean() / abs(neg.mean())) if len(pos) and len(neg) else np.nan, 3)}


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=120)
    df = pd.read_sql_query("SELECT code, date, open, high, low, close FROM stock_daily_meta_qfq "
                           "WHERE close>0 AND volume>0 AND CAST(date AS INTEGER)>=20220901 ORDER BY code, date", con)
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
    df["fwd20"] = (g["close"].shift(-20) / df["close"] - 1.0).astype("float32")       # 当日收盘买
    df["fwd20_t1"] = (g["close"].shift(-20) / g["open"].shift(-1) - 1.0).astype("float32")  # 次日开盘买, +20收盘卖
    df["fwd20_t1o"] = (g["open"].shift(-20) / g["open"].shift(-1) - 1.0).astype("float32")  # 次日开盘买, +20开盘卖(最保守)
    # MFE20/MAE20: 未来20日路径最大涨幅/最大回撤(rolling 在 t+20 位置给出 t+1..t+20 的极值, 故 shift(-20))
    mfe = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max()).shift(-20)
    mae = g["low"].transform(lambda s: s.rolling(20, min_periods=20).min()).shift(-20)
    df["mfe20"] = (mfe / df["close"] - 1.0).astype("float32")
    df["mae20"] = (mae / df["close"] - 1.0).astype("float32")
    df["excess"] = df["fwd20"] - df.groupby("date")["fwd20"].transform("median")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    alldays = sorted(df["date"].unique())
    days_le = [d for d in alldays if d <= 20261119]
    cutoff = days_le[-21]                                                        # fwd20(d) 用 d 之后第20个交易日
    w = df[(df["date"] >= 20230101) & (df["date"] <= cutoff) & df["excess"].notna()].copy()
    fam = w[w["fam"]]
    yang = fam[(fam["ret1"] > 0) & (fam["ret1"] < 0.02)]
    nd = ((w["close"] - w["open"]).abs() / (w["high"] - w["low"] + 1e-9) < 0.1) & (w["ret1"].abs() < 0.01)
    yang2 = fam[~nd[fam.index] & (fam["ret1"] > 0) & (fam["ret1"] < 0.02)]        # H-R7 正式小阳口径
    daily_n = fam.groupby("date").size()
    res = {"built_at": time.strftime("%F %T"), "window": [20230101, int(cutoff)], "universe_rows": int(len(w)),
           "family_rows": int(len(fam)), "family_days": int(daily_n.size)}
    for name, sub in (("all", w), ("family", fam), ("family_yang_official", yang2)):
        for metric, col in (("fwd20", "fwd20"), ("fwd20_t1open", "fwd20_t1"), ("fwd20_t1open_sell_open", "fwd20_t1o"),
                            ("mfe20", "mfe20"), ("mae20", "mae20"), ("excess", "excess")):
            res.update(suite(sub[col].to_numpy(), "%s.%s" % (name, metric)))
    res["capacity.daily_n_family.mean"] = round(float(daily_n.mean()), 1)
    res["capacity.daily_n_family.pct25_50_75"] = pct(daily_n.to_numpy())[:3]
    res["capacity.daily_n_family.min_max"] = [int(daily_n.min()), int(daily_n.max())]
    res["capacity.daily_n_family.by_year"] = {str(y): int(n) for y, n in fam.groupby(fam["date"] // 10000).size().items()}
    # 费用三档(按当日收盘买口径)
    for cost in (0.002, 0.004, 0.006):
        net = fam["fwd20"] - cost
        res["cost_%.3f.net_mean" % cost] = round(float(net.mean()), 4)
        res["cost_%.3f.share_gt0" % cost] = round(float((net > 0).mean()), 4)
        res["cost_%.3f.share_ge10" % cost] = round(float((net >= 0.10).mean()), 4)
    # 随机选3只 vs 全买(容量/筛选必要性证据; 同一天命中行随机不放回抽3只, 每轮重抽, 500轮平均)
    rng = np.random.default_rng(20261127)
    sims = []
    for _ in range(500):
        sim = fam.groupby("date")["fwd20"].apply(lambda s: s.sample(n=min(3, len(s)), random_state=int(rng.integers(0, 2**31))).mean())
        sims.append(sim.mean())
    sims = np.array(sims)
    res["pick3.mean_of_means"] = round(float(sims.mean()), 4)
    res["pick3.pct25_50_75"] = pct(sims)[:3]
    res["pick3.share_gt0"] = round(float((sims > 0).mean()), 4)
    res["pick3.vs_family_all"] = round(float(sims.mean() - fam["fwd20"].mean()), 4)
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("全市场行 %d | 家族 %d 行 / %d 天 | 小阳(正式口径) %d 行 | 截止 %d | 耗时 %.0fs" % (
        len(w), len(fam), daily_n.size, len(yang2), cutoff, time.time() - t0))
    print("家族 fwd20: mean %+.2f%% | 分位25/50/75/90/95/99 = %s" % (
        res["family.fwd20.mean"] * 100, ["%+.1f%%" % (q * 100) for q in pct(fam["fwd20"].to_numpy())]))
    print("  涨10%%以上概率 fwd20=%.1f%% | MFE20=%.1f%% | 涨20%%以上 MFE20=%.1f%%" % (
        res["family.fwd20.share_ge10"] * 100, res["family.mfe20.share_ge10"] * 100, res["family.mfe20.share_ge20"] * 100))
    print("  盈亏比(赚组均值/亏组均值) fwd20=%.2f | MFE20=%.2f | 胜率(>0)=%.1f%%" % (
        res["family.fwd20.plr"], res["family.mfe20.plr"], res["family.fwd20.share_gt0"] * 100))
    print("  小阳(正式) fwd20 mean %+.2f%% | 涨10%%以上 %.1f%% | MFE>=10%% %.1f%%" % (
        res["family_yang_official.fwd20.mean"] * 100, res["family_yang_official.fwd20.share_ge10"] * 100,
        res["family_yang_official.mfe20.share_ge10"] * 100))
    print("  全市场对照 fwd20 mean %+.2f%% | 涨10%%以上 %.1f%% | MFE>=10%% %.1f%%" % (
        res["all.fwd20.mean"] * 100, res["all.fwd20.share_ge10"] * 100, res["all.mfe20.share_ge10"] * 100))
    print("  次日开盘买口径 mean %+.2f%% | 开盘卖更保守 %+.2f%%" % (
        res["family.fwd20_t1open.mean"] * 100, res["family.fwd20_t1open_sell_open.mean"] * 100))
    for cost in (0.002, 0.004, 0.006):
        print("  扣费 %.1f%%: 净均值 %+.2f%% | 胜率 %.1f%% | >=10%%概率 %.1f%%" % (
            cost * 100, res["cost_%.3f.net_mean" % cost] * 100, res["cost_%.3f.share_gt0" % cost] * 100,
            res["cost_%.3f.share_ge10" % cost] * 100))
    print("容量: 日均命中 %.0f 只 | 中位 %d | 25-75分位 %s | 按年 %s" % (
        res["capacity.daily_n_family.mean"], res["capacity.daily_n_family.pct25_50_75"][1],
        res["capacity.daily_n_family.pct25_50_75"], res["capacity.daily_n_family.by_year"]))
    print("随机选3只(500轮): 均值 %+.2f%% | 25-75分位 %s | >0概率 %.1f%% | vs 全买 %+.2fpp" % (
        res["pick3.mean_of_means"] * 100, ["%+.1f%%" % (q * 100) for q in res["pick3.pct25_50_75"]],
        res["pick3.share_gt0"] * 100, res["pick3.vs_family_all"] * 100))
    print("落 %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
