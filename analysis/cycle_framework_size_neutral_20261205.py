# -*- coding: utf-8 -*-
"""市值中性检验：扣除同档市值基准后，信号还剩多少。

v7 分层出现的混淆：<30亿档全样本本身就有 +3.61pp 超额（2016-2026 小盘风格），
信号在那一档 +3.71pp ≈ 风格本身，没增量。而 60~150亿档全样本 -1.67pp，
信号 +2.50pp → 净 +4.17pp。
本脚本按「同月×同市值档」构造基准，逐档计算信号的净超额。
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
    sh = pd.read_sql(
        "SELECT code, report_date, total_shares FROM stock_financial WHERE report_date>='20150101'", con)
    con.close()
    sh["code"] = sh["code"].astype(str).str.zfill(6)
    sh["rd"] = sh["report_date"].astype(str).str.zfill(8)
    sh = sh.drop_duplicates(["code", "rd"]).set_index(["code", "rd"])["total_shares"]
    d = d.merge(sh.rename("total_shares"), left_on=["code", "rd"], right_index=True, how="left")
    d["mcap"] = d.raw_close * d.total_shares / 1e8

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

    pg_win = d.profit_growth.clip(-200, 300)
    pgp_win = d.profit_growth_p1.clip(-200, 300)
    d["sig"] = (d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2) & (pg_win > pgp_win)

    # 市值分档
    d["档"] = pd.cut(d.mcap, [0, 30, 60, 150, 500, 1e6],
                     labels=["<30亿", "30~60亿", "60~150亿", "150~500亿", "≥500亿"])

    # 全市场月度基准 + 同档月度基准
    mkt = d.groupby("ym")[["f120", "f250"]].mean()
    bucket = d.groupby(["ym", "档"], observed=True)[["f120", "f250"]].mean()

    base_map = bucket.stack(level=0, future_stack=True) if hasattr(bucket, "stack") else None
    # 直接 merge 更稳
    d = d.merge(bucket.rename(columns={"f120": "b120", "f250": "b250"}),
                left_on=["ym", "档"], right_index=True, how="left")
    d = d.merge(mkt.rename(columns={"f120": "m120", "f250": "m250"}),
                left_on="ym", right_index=True, how="left")

    def rep(title, mask, neutral=True):
        s = d[mask & d.mcap.notna()]
        if len(s) < 200:
            print(f"  {title:<34} 样本不足({len(s)})")
            return
        col120 = "e120" if neutral else "m120"
        mo = s.groupby("ym").apply(
            lambda g: pd.Series({
                "ex": (g.f120 - g[col120]).mean(),
                "ex250": (g.f250 - g["b250" if neutral else "m250"]).mean()}), include_groups=False)
        print(f"  {title:<34} n={len(s):>7}"
              f" 120日净超额={mo.ex.mean()*100:>+6.2f}pp t={nw_t(mo.ex.values,6):>+5.2f} "
              f"胜月={(mo.ex>0).mean()*100:>3.0f}%"
              f" | 250日={mo.ex250.mean()*100:>+6.2f}pp t={nw_t(mo.ex250.values,12):>+5.2f}")

    d["e120"] = d.f120 - d.b120
    d["e250"] = d.f250 - d.b250

    print(f"样本 {len(d)} | 市值可算 {d.mcap.notna().sum()}\n")
    print("=== 一、信号在每档的净超额（扣除同月同档基准）===")
    for lab in ["<30亿", "30~60亿", "60~150亿", "150~500亿", "≥500亿"]:
        rep(f"信号 市值{lab}", d.sig & (d.档 == lab))

    print("\n=== 二、信号合计（市值中性）===")
    rep("全部信号", d.sig)
    rep("信号 ∧ 市值<150亿", d.sig & (d.mcap < 150))
    rep("信号 ∧ 市值≥150亿", d.sig & (d.mcap >= 150))

    print("\n=== 三、对照：把同档基准换成全市场基准（看市值风格贡献）===")
    rep("全部信号(对全市场)", d.sig, neutral=False)
    rep("信号 ∧ <150亿(对全市场)", d.sig & (d.mcap < 150), neutral=False)
    rep("信号 ∧ ≥150亿(对全市场)", d.sig & (d.mcap >= 150), neutral=False)


if __name__ == "__main__":
    main()
