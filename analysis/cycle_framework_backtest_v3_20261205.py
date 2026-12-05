# -*- coding: utf-8 -*-
"""框架回测 v3：正确的重叠窗口 t 值 + 行业内检验（低PB是选股还是押行业）。

v2 已修：PB 分位改扩张窗口（消灭前视）→ 120日超额 11.5pp 塌到 4.8pp。
v2 仍有错：月频样本 ~100 点，却用 NW lag=120，估计量退化 → t 值假低。
v3 修正：
  · NW lag = 前瞻期对应的月数（f120 → 6，f250 → 12），逐序列按实际重叠度
  · 增加**行业内**检验：低PB 分位在申万一级行业内重算，看剥离行业暴露后还剩多少
  · 截面中间结果缓存 parquet，后续统计不再重算
"""
import sqlite3
import sys
import io
import os

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v3.parquet"


def nw_t(series, lag):
    s = pd.Series(series).dropna().values
    n = len(s)
    if n < 20:
        return np.nan
    lag = max(1, min(lag, n // 3))
    mu = s.mean()
    d = s - mu
    var = (d ** 2).sum() / n
    for L in range(1, lag + 1):
        w = 1 - L / (lag + 1)
        var += 2 * w * (d[L:] * d[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se if se > 0 else np.nan


def build():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT code, report_date, pit_avail_date, roe, profit_growth, bps FROM stock_financial "
        "WHERE report_date >= '20170101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin["report_date"].astype(str)
    pa = fin["pit_avail_date"].astype(str)
    fb = (pd.to_datetime(fin["rd"], format="%Y%m%d") + pd.Timedelta(days=90)).dt.strftime("%Y%m%d")
    fin["avail"] = np.where(pa.str.len() == 8, pa, fb)
    fin = fin.dropna(subset=["avail"]).drop_duplicates(["code", "avail"])
    fin = fin.sort_values(["code", "avail"]).reset_index(drop=True)
    fin["roe_p1"] = fin.groupby("code")["roe"].shift(1)
    fin["roe_p2"] = fin.groupby("code")["roe"].shift(2)
    fin["pg_p1"] = fin.groupby("code")["profit_growth"].shift(1)

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql(
        "SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20170101' "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    px["date"] = px["date"].astype(str)
    px["code"] = px["code"].astype(str).str.zfill(6)
    px = px.sort_values(["code", "date"]).reset_index(drop=True)
    g = px.groupby("code")["close"]
    px["f120"] = g.transform(lambda z: z.shift(-120) / z - 1)
    px["f250"] = g.transform(lambda z: z.shift(-250) / z - 1)

    try:
        con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
        im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
        con.close()
        im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
        ind_map = im.drop_duplicates("code").set_index("code")["l1"]
    except Exception as e:
        print(f"[WARN] 行业表读取失败: {e}")
        ind_map = pd.Series(dtype=object)

    px["ym"] = px["date"].str[:6]
    monthly = px.groupby(["code", "ym"]).tail(1)
    res = []
    for m in sorted(monthly["ym"].unique()):
        me = monthly[monthly.ym == m]["date"].max()
        f_m = fin[fin.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        snap = monthly[monthly.ym == m].set_index("code")[["close", "date", "f120", "f250"]]
        d = snap.join(last[["roe", "roe_p1", "roe_p2", "profit_growth", "pg_p1", "bps"]],
                      how="inner")
        d["pb"] = d["close"] / d["bps"].replace(0, np.nan)
        d["ym"] = m
        res.append(d.reset_index())
    allm = pd.concat(res, ignore_index=True)
    allm["行业"] = allm["code"].map(ind_map)

    # 扩张窗口 PB 分位（只用过去）
    allm = allm.sort_values(["code", "ym"]).reset_index(drop=True)
    pct = np.full(len(allm), np.nan)
    for _, gg in allm.groupby("code", sort=False):
        v = gg["pb"].values
        idx = gg.index.values
        for i in range(len(v)):
            h = v[:i]
            h = h[~np.isnan(h)]
            if len(h) >= 12 and not np.isnan(v[i]):
                pct[idx[i]] = (h < v[i]).mean() * 100
    allm["pb_pct"] = pct
    allm.to_parquet(CACHE, index=False)
    print(f"缓存 → {CACHE} ({len(allm)} 行)")
    return allm


def main():
    if os.path.exists(CACHE):
        allm = pd.read_parquet(CACHE)
        print(f"读缓存 {len(allm)} 行")
    else:
        allm = build()

    allm = allm[allm.f120.notna()].copy()
    allm["low_pb"] = allm.pb_pct <= 30
    allm["roe_up"] = (allm.roe > allm.roe_p1) & (allm.roe_p1 >= allm.roe_p2)
    allm["pg_improve"] = allm.profit_growth > allm.pg_p1
    allm["all3"] = allm.low_pb & allm.roe_up & allm.pg_improve

    # 行业内 PB 分位（同月同行业内排位）→ 剥离行业暴露
    allm["pb_pct_in"] = allm.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100
    allm["low_pb_in"] = allm.pb_pct_in <= 30
    allm["all3_in"] = allm.low_pb_in & allm.roe_up & allm.pg_improve

    base = allm.groupby("date")[["f120", "f250"]].mean()

    def report(title, mask):
        s = allm[mask]
        if len(s) < 500:
            print(f"  {title}: 样本不足({len(s)})")
            return
        daily = s.groupby("date")[["f120", "f250"]].mean()
        ex = (daily.f120 - base.f120).dropna()
        ex2 = (daily.f250 - base.f250).dropna()
        t1 = nw_t(ex.values, 6)     # 月频 × 6个月重叠
        t2 = nw_t(ex2.values, 12)
        print(f"  {title:<24} n={len(s):>7} 120日={s.f120.mean()*100:>6.2f}% "
              f"超额={(s.f120.mean()-allm.f120.mean())*100:>+6.2f}pp t={t1:>+6.2f} | "
              f"250日={s.f250.mean()*100:>6.2f}% "
              f"超额={(s.f250.mean()-allm.f250.mean())*100:>+6.2f}pp t={t2:>+6.2f}")

    print(f"\n样本 {len(allm)} 行 | 基准120日 {allm.f120.mean()*100:.2f}% | "
          f"基准250日 {allm.f250.mean()*100:.2f}%\n")
    print("=== 绝对分位（含行业暴露）===")
    report("低PB(后30%)", allm.low_pb)
    report("ROE连续回升", allm.roe_up)
    report("利润增速改善", allm.pg_improve)
    report("★三条全满足", allm.all3)

    print("\n=== 行业内分位（剥离行业暴露）===")
    report("行业内低PB(后30%)", allm.low_pb_in)
    report("行业内三条全满足", allm.all3_in)

    print("\n=== 组合对照 ===")
    report("低PB ∧ ROE回升", allm.low_pb & allm.roe_up)
    report("低PB ∧ 利润改善", allm.low_pb & allm.pg_improve)
    report("ROE回升 ∧ 利润改善", allm.roe_up & allm.pg_improve)

    # 行业分布：低PB 组都在哪些行业（暴露来源）
    print("\n=== 低PB组行业分布（前12）===")
    dist = allm[allm.low_pb]["行业"].value_counts(normalize=True).head(12) * 100
    base_dist = allm["行业"].value_counts(normalize=True).reindex(dist.index) * 100
    for k, v in dist.items():
        print(f"  {k:<10} 组内{v:5.1f}%  全样本{base_dist.get(k, 0):5.1f}%  "
              f"超配{v - base_dist.get(k, 0):+5.1f}pp")


if __name__ == "__main__":
    main()
