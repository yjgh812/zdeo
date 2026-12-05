# -*- coding: utf-8 -*-
"""v7 缓存上的分层与稳健性终检。

要回答两个问题：
  ① 三条件组合（行业内低PB + ROE回升 + 利润改善）的效应集中在哪个市值档？
     若大市值档为 0，则「框架描述海螺但抓不住海螺」成立。
  ② 利润增速极端值是否在制造显著性？（缩尾 vs 原始 vs 加净利门槛）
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

    # 市值：用不复权价 × 总股本（从 stock_financial 取总股本）
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    sh = pd.read_sql(
        "SELECT code, report_date, total_shares FROM stock_financial WHERE report_date>='20150101'", con)
    con.close()
    sh["code"] = sh["code"].astype(str).str.zfill(6)
    sh["rd"] = sh["report_date"].astype(str).str.zfill(8)
    sh = sh.drop_duplicates(["code", "rd"]).set_index(["code", "rd"])["total_shares"]
    d = d.merge(sh.rename("total_shares"), left_on=["code", "rd"], right_index=True, how="left")
    d["mcap_yi"] = d.raw_close * d.total_shares / 1e8

    # 净资产规模（bps × 总股本 = 净资产），近似上年净利分层的替代
    d["equity_yi"] = d.bps * d.total_shares / 1e8

    d = d.sort_values(["code", "ym"]).reset_index(drop=True)
    pct = np.full(len(d), np.nan)
    for _, gg in d.groupby("code", sort=False):
        v, idx = gg["pb"].values, gg.index.values
        for i in range(len(v)):
            h = v[:i]
            h = h[~np.isnan(h)]
            if len(h) >= 12 and not np.isnan(v[i]):
                pct[idx[i]] = (h < v[i]).mean() * 100
    d["pb_pct"] = pct
    d["pb_in"] = d.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100

    pg_win = d.profit_growth.clip(-200, 300)
    pgp_win = d.profit_growth_p1.clip(-200, 300)
    d["sig_in"] = (d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2) & (pg_win > pgp_win)
    d["sig_abs"] = (d.pb_pct <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2) & (pg_win > pgp_win)

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<36} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<36} n={len(s):>7}"
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")

    print(f"样本 {len(d)} | 市值可算 {d.mcap_yi.notna().sum()}\n")

    print("=== 一、按总市值分层（三条件组合 行业内低PB+ROE回升+利润改善）===")
    for lo, hi, lab in [(0, 30, "<30亿"), (30, 60, "30~60亿"), (60, 150, "60~150亿"),
                        (150, 500, "150~500亿"), (500, 99999, "≥500亿")]:
        rep(f"信号 市值{lab}", d.sig_in & (d.mcap_yi >= lo) & (d.mcap_yi < hi))
    print()
    for lo, hi, lab in [(0, 30, "<30亿"), (30, 60, "30~60亿"), (60, 150, "60~150亿"),
                        (150, 500, "150~500亿"), (500, 99999, "≥500亿")]:
        rep(f"对照(同市值全部) {lab}", (d.mcap_yi >= lo) & (d.mcap_yi < hi))

    print("\n=== 二、海螺落点：2016年市值约500亿 ===")
    rep("信号 ∧ 市值≥150亿", d.sig_in & (d.mcap_yi >= 150))
    rep("信号 ∧ 市值≥500亿", d.sig_in & (d.mcap_yi >= 500))
    rep("信号 ∧ 市值<150亿", d.sig_in & (d.mcap_yi < 150))

    print("\n=== 三、绝对 vs 行业内 低PB（同分层对照）===")
    for lo, hi, lab in [(0, 150, "<150亿"), (150, 99999, "≥150亿")]:
        rep(f"绝对低PB版 市值{lab}", d.sig_abs & (d.mcap_yi >= lo) & (d.mcap_yi < hi))
        rep(f"行业内低PB版 市值{lab}", d.sig_in & (d.mcap_yi >= lo) & (d.mcap_yi < hi))

    print("\n=== 四、利润增速抗噪（只看信号内）===")
    base_raw = (d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2) & \
               (d.profit_growth > d.profit_growth_p1)
    rep("原始增速版", base_raw)
    rep("缩尾版", d.sig_in)


if __name__ == "__main__":
    main()
