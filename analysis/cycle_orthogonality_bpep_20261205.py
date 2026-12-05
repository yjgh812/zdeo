# -*- coding: utf-8 -*-
"""正交检验：我的「行业内便宜+业绩改善」信号，在生产 bp_ep 之外还有没有独立增量。

生产口径（tulong_production_config.json）：
  strategies.bp+ep_core = factor_pit PIT口径 EP+BP 等权排名 Top15，月度22日调仓，价格≤30

本脚本用 factor_pit.db 的真实 PIT ep/bp（as-of = pit_avail_date<=T 的最新报告，
陈旧度<=400自然日），把两个信号放进同一截面比较：

  A. 重叠度：我的信号与 bp_ep 头部有多少重合
  B. 条件检验：在 bp_ep 的每个分位区间内，我的信号是否仍有效
  C. 组合检验：bp_ep 头部 / bp_ep头部∩我的信号 / 只用我的信号
  D. 秩相关与 IC 对比
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
PIT = r"D:\zcodesj\factor_pit.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v7.parquet"
STALE_DAYS = 400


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
    d = d[d.f120.notna() & d.pb.notna() & (d.pb > 0) & (d.pb < 100) & d.行业.notna()].copy()

    # ---- 我的信号 ----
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

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    eps = pd.read_sql(
        "SELECT code, report_date, basic_eps FROM stock_financial WHERE report_date>='20150101'", con)
    con.close()
    eps["code"] = eps["code"].astype(str).str.zfill(6)
    eps["rd"] = eps["report_date"].astype(str).str.zfill(8)
    eps = eps.drop_duplicates(["code", "rd"]).sort_values(["code", "rd"])
    eps["eps_p1"] = eps.groupby("code")["basic_eps"].shift(1)
    d = d.merge(eps[["code", "rd", "basic_eps", "eps_p1"]], on=["code", "rd"], how="left")

    pg = d.profit_growth.clip(-200, 300)
    pgp = d.profit_growth_p1.clip(-200, 300)
    d["sig"] = ((d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
                & (pg > pgp) & (d.basic_eps > 0) & (d.eps_p1 > 0))

    # ---- 生产 PIT bp/ep ----
    con = sqlite3.connect(f"file:{PIT}?mode=ro", uri=True)
    f = pd.read_sql("""
        SELECT code, report_date, pit_avail_date, ep, bp, ref_close
        FROM stock_factors_fundamental_pit_v2
        WHERE report_date >= 20150101 AND ep IS NOT NULL AND bp IS NOT NULL
    """, con)
    con.close()
    f["code"] = f["code"].astype(str).str.zfill(6)
    f["rd"] = f["report_date"].astype(str).str.zfill(8).str[:8]
    f["avail"] = f["pit_avail_date"].astype(str).str.zfill(8)
    f = f[(f.avail.str.len() == 8) & (f.ref_close > 0)]
    f["eps_abs"] = f.ep * f.ref_close     # 真实EPS
    f["bps_abs"] = f.bp * f.ref_close     # 真实BPS
    f = f.drop_duplicates(["code", "rd"]).sort_values(["code", "avail", "rd"])

    # 每个月末做 as-of 取数
    me_by_ym = d.groupby("ym").date.max()
    rows = []
    for ym, me in me_by_ym.items():
        f_m = f[f.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        t = me
        stale = (pd.to_datetime(t, format="%Y%m%d")
                 - pd.to_datetime(last.rd, format="%Y%m%d")).dt.days
        last = last[stale <= STALE_DAYS]
        sub = last[["eps_abs", "bps_abs"]].copy()
        sub["ym"] = ym
        rows.append(sub.reset_index())
    pe = pd.concat(rows, ignore_index=True)
    d = d.merge(pe, on=["code", "ym"], how="left", suffixes=("", "_pit"))

    # 用当月不复权价还原 ep/bp
    d["ep_t"] = d.eps_abs / d.raw_close
    d["bp_t"] = d.bps_abs / d.raw_close
    ok = d.ep_t.notna() & d.bp_t.notna()
    print(f"样本 {len(d)} | PIT ep/bp 可用 {ok.sum()} ({ok.mean()*100:.1f}%)")
    d = d[ok].copy()

    # 生产口径：EP+BP 等权排名
    d["r_ep"] = d.groupby("ym")["ep_t"].rank(pct=True)
    d["r_bp"] = d.groupby("ym")["bp_t"].rank(pct=True)
    d["bpep"] = (d.r_ep + d.r_bp) / 2
    d["bpep_pct"] = d.groupby("ym")["bpep"].rank(pct=True) * 100

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask):
        s = d[mask]
        if len(s) < 200:
            print(f"  {title:<36} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<36} n={len(s):>7}"
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")

    print("\n=== A. 两个信号各自的表现 ===")
    rep("我的信号(行业内便宜+ROE回升+利润改善)", d.sig)
    rep("bp_ep 前10%（生产风格代理）", d.bpep_pct >= 90)
    rep("bp_ep 前 2%（更接近Top15/Top50）", d.bpep_pct >= 98)

    print("\n=== B. 重叠度 ===")
    for q in [90, 98]:
        top = d[d.bpep_pct >= q]
        both = top[top.sig]
        print(f"  bp_ep 前{100-q}% 共 {len(top)} 个观测，其中同时命中我的信号 {len(both)} 个 "
              f"= {len(both)/max(len(top),1)*100:.1f}%")
    print(f"  我的信号总量 {d.sig.sum()}，落在 bp_ep 前10% 内的 "
          f"{len(d[d.sig & (d.bpep_pct>=90)])} = "
          f"{len(d[d.sig & (d.bpep_pct>=90)])/max(d.sig.sum(),1)*100:.1f}%")
    # 月度秩相关
    cors = d.groupby("ym").apply(
        lambda g: g.bpep.rank().corr(g.pb_in.rank() * -1), include_groups=False)
    print(f"  bp_ep 与「行业内便宜」的月度秩相关中位数: {cors.median():+.3f} "
          f"(负值=便宜者分数高，绝对值越小越独立)")

    print("\n=== C. 条件检验：在 bp_ep 各分位内，我的信号是否仍有效 ===")
    for lo, hi, lab in [(0, 20, "后20%"), (20, 40, "20~40%"), (40, 60, "40~60%"),
                        (60, 80, "60~80%"), (80, 100, "前20%")]:
        band = (d.bpep_pct > lo) & (d.bpep_pct <= hi)
        rep(f"信号 ∧ bp_ep{lab}", d.sig & band)
        rep(f"非信号 ∧ bp_ep{lab}", (~d.sig) & band)

    print("\n=== D. 组合检验 ===")
    rep("只用我的信号", d.sig)
    rep("只用 bp_ep 前10%", d.bpep_pct >= 90)
    rep("bp_ep前10% ∩ 我的信号", (d.bpep_pct >= 90) & d.sig)
    rep("bp_ep前10% ∧ 非我的信号", (d.bpep_pct >= 90) & (~d.sig))
    rep("并集(bp_ep前10% 或 我的信号)", (d.bpep_pct >= 90) | d.sig)

    print("\n=== E. 秩IC对比（对f120）===")
    for lab, col, sign in [("bp_ep", "bpep", 1), ("行业内便宜(负排名)", "pb_in", -1)]:
        ics = d.dropna(subset=["f120"]).groupby("ym").apply(
            lambda g: g[col].rank().corr((g.f120 * sign).rank()), include_groups=False)
        print(f"  {lab:<20} 月度IC中位={ics.median():+.4f} 均值={ics.mean():+.4f} "
              f"t={nw_t(ics.values,6):+.2f}")


if __name__ == "__main__":
    main()
