# -*- coding: utf-8 -*-
"""最后一道检验：利润增速的「负数基数」问题。

合盛硅业 603260 上年净利润亏损 29.9 亿（每股 -2.55），本期转盈 0.37 →
"利润增速 +235%" 是从负数基数算出来的，比较无意义。
海螺 2016 的情形不同：2015 利润下滑 31.6% 但**仍为正**（ROE 10.66%）。

本脚本把信号拆成三种基数口径，检验哪一种才是真有效：
  A 不设限（现口径，含亏损基数）
  B 当期每股收益 > 0
  C 两期每股收益都 > 0（对应海螺「下滑但仍盈利→转正」）
  D 单独看「亏损→转盈」这一类（负基数，是否另有价值）
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v7.parquet"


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
    d = d[d.f120.notna() & d.pb.notna() & (d.pb > 0) & (d.pb < 100)].copy()

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    eps = pd.read_sql(
        "SELECT code, report_date, basic_eps FROM stock_financial WHERE report_date>='20150101'", con)
    con.close()
    eps["code"] = eps["code"].astype(str).str.zfill(6)
    eps["rd"] = eps["report_date"].astype(str).str.zfill(8)
    eps = eps.drop_duplicates(["code", "rd"]).sort_values(["code", "rd"])
    eps["eps_p1"] = eps.groupby("code")["basic_eps"].shift(1)
    d = d.merge(eps[["code", "rd", "basic_eps", "eps_p1"]], on=["code", "rd"], how="left")
    print(f"样本 {len(d)} | eps 可用 {d.basic_eps.notna().sum()} | 两期可用 "
          f"{(d.basic_eps.notna() & d.eps_p1.notna()).sum()}")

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

    pg = d.profit_growth.clip(-200, 300)
    pgp = d.profit_growth_p1.clip(-200, 300)
    core = (d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
    imp = pg > pgp

    d["sigA"] = core & imp
    d["sigB"] = core & imp & (d.basic_eps > 0)
    d["sigC"] = core & imp & (d.basic_eps > 0) & (d.eps_p1 > 0)
    d["sigD"] = core & (d.basic_eps > 0) & (d.eps_p1 <= 0)   # 亏损→转盈
    d["sigE"] = core & (d.basic_eps > 0) & (d.eps_p1 > 0)     # 只要求两期盈利，不管是否改善

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<32} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<32} n={len(s):>7}"
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")

    print()
    rep("A 不限基数（现口径）", d.sigA)
    rep("B 当期盈利", d.sigB)
    rep("C 两期都盈利（海螺型）", d.sigC)
    rep("D 亏损→转盈（合盛型）", d.sigD)
    rep("E 两期盈利但不管改善", d.sigE)


if __name__ == "__main__":
    main()
