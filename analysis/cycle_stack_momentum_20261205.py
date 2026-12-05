# -*- coding: utf-8 -*-
"""决定性一测：价值+业绩拐点 与 行业动量 能否叠加。

已有证据：
  · 行业内低PB∧利润改善：+2.11pp/120日 t=3.54（v6+抗噪），但只在中小市值有效
  · 行业动量>20% ∧ 刚突破MA250：+1.72pp；行业动量<0 ∧ 突破：-2.63pp（前期已验证）
  · 行业层面「低PB×利润转正」择时：无效（t=-0.90）

本脚本把两者放进同一张表：行业内低PB∧利润改善 在各行业动量档位内分别取值，
判断是互补（两层都有效可叠加）还是替代（只在一个档位有效）。
行业动量 = 该行业等权指数过去 250 个交易日累计涨幅（用 qfq）。
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v6.parquet"


def nw_t(s, lag):
    s = pd.Series(s).dropna().values
    n = len(s)
    if n < 20:
        return np.nan
    lag = max(1, min(lag, n // 3))
    mu = s.mean()
    d = s - mu
    var = (d ** 2).sum() / n
    for L in range(1, lag + 1):
        var += 2 * (1 - L / (lag + 1)) * (d[L:] * d[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se if se > 0 else np.nan


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.f120.notna() & d.pb.notna() & (d.pb > 0) & d.行业.notna()].copy()
    d = d.sort_values(["code", "ym"]).reset_index(drop=True)

    pct = np.full(len(d), np.nan)
    for _, gg in d.groupby("code", sort=False):
        v, idx = gg["pb"].values, gg.index.values
        for i in range(len(v)):
            h = v[:i]
            h = h[~np.isnan(h)]
            if len(h) >= 12 and not np.isnan(v[i]):
                pct[idx[i]] = (h < v[i]).mean() * 100
    d["pb_in"] = d.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100
    d["low_pb_in"] = d.pb_in <= 30
    pg_ok = (d.profit_growth.clip(-200, 300) > d.profit_growth_p1.clip(-200, 300))
    d["sig"] = d.low_pb_in & pg_ok

    # 行业动量：行业等权指数过去250交易日涨幅
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20160101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q.merge(d[["code", "行业"]].drop_duplicates("code"), on="code", how="inner")
    idx = q.groupby(["date", "行业"])["close"].mean().unstack()
    idx = idx.sort_index()
    mom = (idx / idx.shift(250) - 1) * 100
    mom = mom.stack().rename("ind_mom").reset_index()
    mom.columns = ["date", "行业", "ind_mom"]
    mom["ym"] = mom.date.str[:6]
    # 每个行业每月取月末值
    mom = mom.groupby(["ym", "行业"]).tail(1)[["ym", "行业", "ind_mom"]]
    d = d.merge(mom, on=["ym", "行业"], how="left")

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<40} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<40} n={len(s):>7}"
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")

    print(f"样本 {len(d)} | 行业动量非空 {d.ind_mom.notna().sum()}\n")

    print("=== A. 行业动量单独（分档）===")
    bins = [(-999, -10, "动量<-10%"), (-10, 0, "-10~0%"), (0, 10, "0~10%"),
            (10, 20, "10~20%"), (20, 999, "动量>20%")]
    for lo, hi, lab in bins:
        rep(f"全样本 行业{lab}", (d.ind_mom > lo) & (d.ind_mom <= hi))

    print("\n=== B. 【低估值∧业绩拐点】在各动量档内 ===")
    for lo, hi, lab in bins:
        rep(f"信号股 行业{lab}", d.sig & (d.ind_mom > lo) & (d.ind_mom <= hi))

    print("\n=== C. 对照：非信号股在同档 ===")
    for lo, hi, lab in bins:
        rep(f"非信号 行业{lab}", (~d.sig) & (d.ind_mom > lo) & (d.ind_mom <= hi))

    print("\n=== D. 叠加 vs 单独 ===")
    rep("只信号（不限动量）", d.sig)
    rep("只动量>0（不限信号）", d.ind_mom > 0)
    rep("★信号 ∧ 动量>0", d.sig & (d.ind_mom > 0))
    rep("信号 ∧ 动量>10%", d.sig & (d.ind_mom > 10))
    rep("信号 ∧ 动量<0（逆势）", d.sig & (d.ind_mom < 0))


if __name__ == "__main__":
    main()
