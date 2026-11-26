#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_anchor_reverify_20261126.py — 画像选股家族核心证据·独立重算(新模型复核用; 全程只读)
================================================================================
目的(2026-11-26 主人令: 换模型后对画像系统核心结论重新复核): 用与既有 runner 无关的全新代码, 独立重算
「H-R6 家族」的样本外锚点(2023-01-01~2026-11-19 窗, fwd20 可计算性截止 2026-11-19)与 H-R7 精化(∧当日收小阳线)
的边际增量。家族定义(冻结合同, 不重估): 60日位置 pos60∈[0.51,0.769076) 且 20日波动率 vola20<0.015339;
精确口径=H-R6 规则8 分桶(edges 取自已发布结果, float32 量化特征)。只读 qfq 库; 不写任何文件。
对照已发布值: 家族行数 207,673 / 行级超额均值 +2.302% / NW(20) t=3.870; H-R7 小阳精化增量 +0.106pp。
"""
from __future__ import annotations

import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]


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
    df = pd.read_sql_query("SELECT code, date, open, high, low, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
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
    df["excess"] = df["fwd20"] - df.groupby("date")["fwd20"].transform("median")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    # 锚点窗: 20230101 起, fwd20 可计算性截止 20261119 -> 最后一个可算日=20261119 往前第20个交易日
    alldays = sorted(df["date"].unique())
    days_le = [d for d in alldays if d <= 20261119]
    cutoff = days_le[-21]                                  # fwd20(d) 要用 d 之后第20个交易日, 该日须 <=20261119 -> d <= 倒数第21个交易日
    w = df[(df["date"] >= 20230101) & (df["date"] <= cutoff) & df["excess"].notna()]
    fam = w[w["fam"]]
    # H-R7 正式小阳口径(v3 单K 9 类, 与 runner 逐字一致): 非十字星 ∧ 0<ret1<0.02;
    # 十字星 = 实体/振幅 < 0.1 且 |ret1| < 0.01
    rng = w["high"] - w["low"] + 1e-9
    doji = ((w["close"] - w["open"]).abs() / rng < 0.1) & (w["ret1"].abs() < 0.01)
    yang = fam[~doji[fam.index] & (fam["ret1"] > 0) & (fam["ret1"] < 0.02)]
    m0, t0v = nw_t(fam["excess"].to_numpy())               # 家族超额均值的 NW t(按行)
    m1, t1v = nw_t(yang["excess"].to_numpy())
    # 日度聚合口径(与 H-R6 报告同式): 按日等权超额均值序列的 NW t
    daily_fam = fam.groupby("date")["excess"].mean()
    daily_yang = yang.groupby("date")["excess"].mean()
    dm, dt = nw_t(daily_fam.to_numpy())
    dm1, dt1 = nw_t(daily_yang.to_numpy())
    print("数据: qfq 载入 %d 行 / %d 只 | 最新日期 %d | 截止日(往前第20个交易日) %d | 耗时 %.0fs" % (
        len(df), df["code"].nunique(), alldays[-1], cutoff, time.time() - t0))
    print("锚点窗 [20230101, %d] 全市场有效行 %d | 家族命中 %d 行 / %d 个交易日" % (cutoff, len(w), len(fam), fam["date"].nunique()))
    print("  独立重算: 家族行级超额均值 %+.4f%% | 行级 NW(20) t=%.4f | 按日等权超额均值 %+.4f%% | 日度 NW(20) t=%.4f" % (m0 * 100, t0v, dm * 100, dt))
    print("  已发布锚点: 行数 207,673 | 超额 +2.302%% | t=3.870")
    print("  H-R7 小阳精化(同日 ∧ 0<ret1<0.02): 命中 %d 行 | 行级超额均值 %+.4f%% | 相对家族整体增量 %+.3fpp | 已发布增量 +0.106pp" % (
        len(yang), m1 * 100, (m1 - m0) * 100))
    print("  小阳叠加后日度 NW(20) t=%.4f | 已发布 4.0072 | 命中天 %d" % (dt1, yang["date"].nunique()))


if __name__ == "__main__":
    sys.exit(main())
