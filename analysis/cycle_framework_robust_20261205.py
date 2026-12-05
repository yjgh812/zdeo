# -*- coding: utf-8 -*-
"""v6 抗噪检验：利润增速的极端值是否在制造虚假的显著性。

问题：v6 里 profit_growth = (净利-上年净利)/|上年净利|，上年净利接近 0 时
会炸出上千百分点的假增速，这类样本集中在「困境反转」股上，正好和低PB组重合。
处置：① 缩尾到 [-200%, +300%]；② 要求上年净利绝对值 ≥ 1000 万（剔除微利基数）；
     ③ 两者叠加；④ 用净利变化额/总资产 替代增速（不受基数影响）。
对比：若显著性在缩尾后消失，则原结论是极端值幻觉。
"""
import sys
import io
import sqlite3

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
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
    d = d[d.f120.notna() & d.pb.notna() & (d.pb > 0)].copy()

    # 扩张窗口 PB 分位（与 v6 一致）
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
    d["low_pb_in"] = d.pb_in <= 30

    # 诊断：原始增速的极端程度
    pg = d.profit_growth.dropna()
    print(f"利润增速原始分布: p1={pg.quantile(.01):.0f}% p50={pg.quantile(.5):.0f}% "
          f"p99={pg.quantile(.99):.0f}% | >1000%: {(pg>1000).sum()} 行 "
          f"({(pg>1000).mean()*100:.2f}%) | <-100%: {(pg<-100).sum()} 行")

    d["pg_win"] = d.profit_growth.clip(-200, 300)

    # 上年净利规模（判断是否微利基数）
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    npf = pd.read_sql(
        "SELECT code, report_date, net_profit, total_assets FROM finance_daily "
        "WHERE report_date >= 20140101", con)
    con.close()
    npf["code"] = npf["code"].astype(str).str.zfill(6)
    npf["rd"] = npf["report_date"].astype(str)
    npf = npf.dropna(subset=["net_profit"]).drop_duplicates(["code", "rd"])
    npf["rd_ly"] = (npf.rd.str[:4].astype(int) - 1).astype(str) + npf.rd.str[4:]
    npf["np_p1"] = npf.net_profit.abs()
    d = d.merge(npf[["code", "rd", "np_p1"]].rename(columns={"rd": "rd"}), on=["code", "rd"],
                how="left")

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<34} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<34} n={len(s):>7}"
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")

    print("\n=== 利润增速改善：不同抗噪口径 ===")
    rep("原始增速", d.profit_growth > d.profit_growth_p1)
    rep("缩尾[-200,300]", d.pg_win > d.profit_growth_p1.clip(-200, 300))
    rep("缩尾 ∧ 上年净利≥1000万", (d.pg_win > d.profit_growth_p1.clip(-200, 300))
        & (d.np_p1 >= 1e7))
    rep("原始增速 ∧ 上年净利≥1000万", (d.profit_growth > d.profit_growth_p1)
        & (d.np_p1 >= 1e7))

    print("\n=== 核心组合的抗噪检验（行业内低PB ∧ 利润改善）===")
    strict = (d.pg_win > d.profit_growth_p1.clip(-200, 300)) & (d.np_p1 >= 1e7)
    rep("原始口径", d.low_pb_in & (d.profit_growth > d.profit_growth_p1))
    rep("缩尾+净利门槛", d.low_pb_in & strict)

    print("\n=== 上年净利规模分层（看小基数是否贡献全部超额）===")
    for lab, mk in [("<1000万(微利)", d.np_p1 < 1e7),
                    ("1000万~1亿", (d.np_p1 >= 1e7) & (d.np_p1 < 1e8)),
                    ("1亿~10亿", (d.np_p1 >= 1e8) & (d.np_p1 < 1e9)),
                    ("≥10亿", d.np_p1 >= 1e9)]:
        rep(f"行业内低PB∧改善 {lab}", d.low_pb_in & (d.profit_growth > d.profit_growth_p1) & mk)


if __name__ == "__main__":
    main()
