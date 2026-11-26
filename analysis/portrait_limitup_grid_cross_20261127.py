#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_limitup_grid_cross_20261127.py — 涨停事件×画像格子交叉·探索性统计(零交易权, 只读)
================================================================================
P1 事件链交叉第一步(主人『继续』令): 涨停事件(zt_pool 2020起)×画像格子归属的探索统计——
核心问题: 低位低波股(深蹲低波)涨停(蓄势启动)后 20 日怎么走? 家族股涨停后呢?
口径: 事件日=t, 格子归属用 t 日收盘特征(涨停前状态: vola20/pos60 为截至 t 的滚动值, 当日大涨
尚未计入 vola20); 收益两口径: t 收盘买(理论)与 t+1 开盘买(可执行, 涨停日买不到的诚实口径);
基准=同日全市场 fwd20 中位。窗 20230101~最新(涨停池止 20261125)。ST/科创/北交按前缀+名称剔除。
性质: 探索性统计, 用于判定是否立项预注册, 不构成结论。
"""
from __future__ import annotations

import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
ZT = "D:/zcodesj/data/zt_pool_history.db"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]


def nw(x):
    x = np.asarray(x, float)
    n = len(x)
    if n < 30:
        return np.nan, np.nan
    m = x.mean()
    e = x - m
    s = (e * e).sum() / n
    for l in range(1, 21):
        s += 2.0 * (1.0 - l / 21.0) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=300)
    df = pd.read_sql_query("SELECT code, date, open, high, low, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
                           "AND CAST(date AS INTEGER)>=20210901 ORDER BY code, date", con)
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
    df["fwd20_t1"] = (g["close"].shift(-20) / g["open"].shift(-1) - 1.0).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["pb"] = np.digitize(df["pos60"].to_numpy(), E_POS)
    df["vb"] = np.digitize(df["vola20"].to_numpy(), E_VOL)
    zc = sqlite3.connect("file:%s?mode=ro" % ZT, uri=True, timeout=120)
    zt = pd.read_sql_query("SELECT date, code, name FROM zt_pool WHERE CAST(date AS INTEGER)>=20230101", zc)
    zc.close()
    zt["code"] = zt["code"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
    zt["date"] = pd.to_numeric(zt["date"].astype(str), errors="coerce").astype("int64")
    zt = zt[zt["code"].str[:2].isin(["60", "00", "30"]) & ~zt["name"].str.upper().str.contains("ST", na=False)]
    feat = df[["code", "date", "pb", "vb", "fwd20", "fwd20_t1"]]
    m = zt.merge(feat, on=["code", "date"], how="inner")
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    m = m[m["date"] <= cutoff]
    allmed = df[(df["date"] >= 20230101) & (df["date"] <= cutoff) & df["fwd20"].notna()].groupby("date")["fwd20"].median()
    m["excess"] = m["fwd20"] - m["date"].map(allmed)
    m["excess_t1"] = m["fwd20_t1"] - m["date"].map(allmed)
    print("涨停事件(窗内, 宇宙过滤后) %d 个 | 耗时 %.0fs" % (len(m), time.time() - t0))
    groups = [("全部涨停", m), ("家族格(pb3vb0)", m[(m["pb"] == 3) & (m["vb"] == 0)]),
              ("低位低波(pb0vb1)", m[(m["pb"] == 0) & (m["vb"] == 1)]),
              ("低位中波(pb0vb2)", m[(m["pb"] == 0) & (m["vb"] == 2)]),
              ("低位(pb0全部)", m[m["pb"] == 0]), ("高位低波(pb4vb1)", m[(m["pb"] == 4) & (m["vb"] == 1)])]
    for name, sub in groups:
        if len(sub) < 30:
            print("%s: 事件 %d (不足30, 不统计)" % (name, len(sub)))
            continue
        d = sub.dropna(subset=["excess_t1"]).groupby("date")["excess_t1"].mean()
        mm, tt = nw(d.to_numpy())
        print("%s: 事件 %d | t+1开盘买口径: 超额均值 %+.2f%%(行级%+.2f%%) 日度NWt=%.3f 胜率%.1f%% 触及10%%=%.1f%%" % (
            name, len(sub), mm * 100, sub["excess_t1"].mean() * 100, tt,
            (sub["fwd20_t1"] > 0).mean() * 100, (m.loc[sub.index, "fwd20"] >= 0.10).mean() * 100))
    # 低位涨停按波动桶分解
    low = m[m["pb"] == 0]
    for v in range(5):
        sub = low[low["vb"] == v]
        if len(sub) < 30:
            print("  低位vb%d: 事件 %d (不足30)" % (v + 1, len(sub)))
            continue
        print("  低位vb%d: 事件 %d | t+1开盘超额行级 %+.2f%% 胜率%.1f%% 触及10%%=%.1f%% 触及20%%=%.1f%%" % (
            v + 1, len(sub), sub["excess_t1"].mean() * 100, (sub["fwd20_t1"] > 0).mean() * 100,
            (m.loc[sub.index, "fwd20"] >= 0.10).mean() * 100, (m.loc[sub.index, "fwd20"] >= 0.20).mean() * 100))
    # 每年低位低波涨停事件数(样本分布)
    low = m[(m["pb"] == 0) & (m["vb"] == 1)]
    if len(low):
        print("低位低波涨停按年:", {str(y): int(n) for y, n in low.groupby(low["date"] // 10000).size().items()})
    print("性质: 探索性统计, 用于立项判断, 不构成结论")
    return 0


if __name__ == "__main__":
    sys.exit(main())
