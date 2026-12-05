# -*- coding: utf-8 -*-
"""行业层面检验：海螺的真正驱动是「行业价格周期」，不是公司会计形态。

v6 已证：公司层面「低PB+业绩拐点」只在中小市值有效（净利≥10亿组 t=0.09，等于没有）。
海螺 2016 市值约 500 亿，落在"无效"档 —— 说明公司层面会计筛选抓不到这类行情。

本脚本改测行业层面（真正的海螺逻辑）：
  ① 行业整体 PB 分位（扩张窗口，只用过去）
  ② 行业整体利润增速转正 / 转正家数占比
  ③ 前瞻：该行业等权未来 120/250 日收益 vs 全市场
判据：若"行业低PB ∧ 行业利润转正"显著为正，则框架的可用层在行业，不在个股。
"""
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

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
    d = d[d.pb.notna() & (d.pb > 0) & d.行业.notna()].copy()

    # 行业月度聚合
    ind = d.groupby(["ym", "行业"]).agg(
        med_pb=("pb", "median"),
        med_pg=("profit_growth", "median"),
        frac_pg_pos=("profit_growth", lambda s: (s > 0).mean() * 100),
        n=("code", "size"),
        f120=("f120", "mean"),
        f250=("f250", "mean"),
    ).reset_index()
    ind = ind[ind.n >= 8]

    # 市场月度基准（等权全市场）
    mkt = d.groupby("ym")[["f120", "f250"]].mean()

    # 行业 PB 分位：扩张窗口（只用该行业过去）
    ind = ind.sort_values(["行业", "ym"]).reset_index(drop=True)
    pct = np.full(len(ind), np.nan)
    for _, gg in ind.groupby("行业", sort=False):
        v, idx = gg["med_pb"].values, gg.index.values
        for i in range(len(v)):
            h = v[:i]
            h = h[~np.isnan(h)]
            if len(h) >= 18 and not np.isnan(v[i]):
                pct[idx[i]] = (h < v[i]).mean() * 100
    ind["pb_pct"] = pct

    # 行业利润增速转正（由负转正）
    ind["pg_p1"] = ind.groupby("行业")["med_pg"].shift(1)
    ind["pg_turn"] = (ind.med_pg > 0) & (ind.pg_p1 <= 0)
    ind["pg_improve"] = ind.med_pg > ind.pg_p1

    # 行业前瞻收益相对全市场的超额（按 ym 对齐）
    ind = ind.merge(mkt.rename(columns={"f120": "m120", "f250": "m250"}),
                    left_on="ym", right_index=True, how="left")
    ind["ex120"] = ind.f120 - ind.m120
    ind["ex250"] = ind.f250 - ind.m250

    def rep(title, mask):
        s = ind[mask].dropna(subset=["ex120", "ex250"])
        if len(s) < 100:
            print(f"  {title:<36} 样本不足({len(s)})")
            return
        by_ym = s.groupby("ym")[["ex120", "ex250"]].mean()
        print(f"  {title:<36} n={len(s):>5} 月={len(by_ym):>3}"
              f" 120日超额={s.ex120.mean()*100:>+6.2f}pp t={nw_t(by_ym.ex120.values,6):>+5.2f} "
              f"胜月={(by_ym.ex120>0).mean()*100:>3.0f}%"
              f" | 250日={s.ex250.mean()*100:>+6.2f}pp t={nw_t(by_ym.ex250.values,12):>+5.2f}")

    print(f"行业月度样本 {len(ind)} 行 / {ind.行业.nunique()} 个行业 / {ind.ym.nunique()} 个月\n")
    print("=== A. 行业单条件 ===")
    rep("行业PB低(后30分位)", ind.pb_pct <= 30)
    rep("行业PB高(前30分位)", ind.pb_pct >= 70)
    rep("行业利润增速中位数>0", ind.med_pg > 0)
    rep("行业利润增速由负转正", ind.pg_turn)
    rep("行业内利润转正家数>50%", ind.frac_pg_pos > 50)
    rep("行业内利润转正家数>70%", ind.frac_pg_pos > 70)

    print("\n=== B. 海螺式组合（行业估值底 × 行业业绩拐点）===")
    rep("行业低PB ∧ 利润转正", (ind.pb_pct <= 30) & ind.pg_turn)
    rep("行业低PB ∧ 转正家数>50%", (ind.pb_pct <= 30) & (ind.frac_pg_pos > 50))
    rep("行业低PB ∧ 转正家数>70%", (ind.pb_pct <= 30) & (ind.frac_pg_pos > 70))
    rep("行业低PB ∧ 利润改善", (ind.pb_pct <= 30) & ind.pg_improve)
    rep("行业低PB（不分业绩）", ind.pb_pct <= 30)

    print("\n=== C. 反向：行业高PB ∧ 利润转正（追高）===")
    rep("行业高PB ∧ 利润转正", (ind.pb_pct >= 70) & ind.pg_turn)
    rep("行业高PB ∧ 转正家数>70%", (ind.pb_pct >= 70) & (ind.frac_pg_pos > 70))

    # 逐行业：低PB∧转正 命中次数与平均超额
    print("\n=== D. 逐行业统计（行业低PB∧利润转正 命中时）===")
    hit = ind[(ind.pb_pct <= 30) & ind.pg_turn]
    g = hit.groupby("行业").agg(次数=("ym", "size"), 平均超额=("ex120", lambda s: s.mean() * 100)).reset_index()
    g = g[g.次数 >= 5].sort_values("平均超额", ascending=False)
    print(g.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
