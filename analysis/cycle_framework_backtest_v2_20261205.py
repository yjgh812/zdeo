# -*- coding: utf-8 -*-
"""框架回测 v2：堵三个偏差后再看结论是否成立。

v1 结果（低PB +11.5pp/120日）三个可疑点已修：
  ① PB 分位改为**扩张窗口**（只用 t 时点之前的自身历史），消灭前视
  ② 剔除 银行 行业，检验是否只是「银行/低估值风格」的单一暴露
  ③ 未来收益按**日度截面**聚合后再做 Newey-West(lag=120)，不把重叠样本当独立观测
  ④ 报样本股票数逐年变化，暴露幸存者偏差（退市股无未来价格=被静默剔除）
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"


def newey_west_t(series, lag):
    """重叠窗口 corrected t：series 为按时间排序的日度超额序列。"""
    s = pd.Series(series).dropna().values
    n = len(s)
    if n < 30:
        return np.nan, n
    mu = s.mean()
    d = s - mu
    g0 = (d ** 2).sum() / n
    var = g0
    for L in range(1, min(lag, n - 1) + 1):
        w = 1 - L / (lag + 1)
        gl = (d[L:] * d[:-L]).sum() / n
        var += 2 * w * gl
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se, n


def main():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT code, report_date, pit_avail_date, roe, profit_growth, bps FROM stock_financial "
        "WHERE report_date >= '20170101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin["report_date"].astype(str)
    pa = fin["pit_avail_date"].astype(str)
    fallback = (pd.to_datetime(fin["rd"], format="%Y%m%d") + pd.Timedelta(days=90)).dt.strftime("%Y%m%d")
    fin["avail"] = np.where(pa.str.len() == 8, pa, fallback)
    fin = fin.dropna(subset=["avail"])
    fin = fin.drop_duplicates(["code", "avail"]).sort_values(["code", "avail"]).reset_index(drop=True)
    for c, lag in [("roe", 1), ("roe", 2), ("profit_growth", 1)]:
        fin[f"{c}_p{lag}"] = fin.groupby("code")[c].shift(lag)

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

    # 存活检查：每年出现的股票数（暴露幸存者偏差方向）
    px["年"] = px["date"].str[:4]
    print("=== 每年有价格的股票数（若逐年下降=退市股缺失）===")
    cnt = px.groupby("年")["code"].nunique()
    print("  " + " | ".join(f"{y}:{v}" for y, v in cnt.items()))
    never_fwd = px.groupby("code")["f250"].apply(lambda s: s.notna().sum() == 0).sum()
    print(f"  全样本内从未算出 250日前瞻收益的股票: {never_fwd} 只（退市/末段=被静默剔除）")

    # 行业（剔银行用）
    try:
        con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
        im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
        con.close()
        im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
        ind_map = im.drop_duplicates("code").set_index("code")["l1"]
    except Exception as e:
        print(f"[WARN] 行业表读取失败 {e}, 跳过银行剔除")
        ind_map = pd.Series(dtype=object)

    # 月末截面
    px["ym"] = px["date"].str[:6]
    monthly = px.groupby(["code", "ym"]).tail(1).copy()
    months = sorted(monthly["ym"].unique())

    res = []
    for m in months:
        me = monthly[monthly.ym == m]["date"].max()
        f_m = fin[fin.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        snap = monthly[monthly.ym == m].set_index("code")[["close", "date"]]
        d = snap.join(last[["roe", "roe_p1", "roe_p2", "profit_growth",
                            "profit_growth_p1", "bps"]], how="inner")
        d["pb"] = d["close"] / d["bps"].replace(0, np.nan)
        d["ym"] = m
        res.append(d.reset_index())

    allm = pd.concat(res, ignore_index=True)
    allm = allm.join(px.set_index(["code", "date"])[["f120", "f250"]],
                     on=["code", "date"], how="left")
    # 扩张窗口 PB 分位（只用过去，剔除前视）
    allm = allm.sort_values(["code", "ym"]).reset_index(drop=True)
    allm["pb_pct"] = np.nan
    for c, gg in allm.groupby("code"):
        v = gg["pb"].values
        out = np.full(len(v), np.nan)
        for i in range(len(v)):
            hist = v[: i + 1]
            hist = hist[~np.isnan(hist)]
            if len(hist) >= 12 and not np.isnan(v[i]):
                out[i] = (hist[:-1] < v[i]).mean() * 100 if len(hist) > 1 else np.nan
        allm.loc[gg.index, "pb_pct"] = out
    allm["行业"] = allm["code"].map(ind_map)

    allm["low_pb"] = allm["pb_pct"] <= 30
    allm["roe_up"] = (allm.roe > allm.roe_p1) & (allm.roe_p1 >= allm.roe_p2)
    allm["pg_improve"] = allm.profit_growth > allm.profit_growth_p1
    allm["all3"] = allm.low_pb & allm.roe_up & allm.pg_improve

    for universe, mask_u, tag in [
        ("全市场", pd.Series(True, index=allm.index), "ALL"),
        ("剔除银行", allm["行业"] != "银行", "EXBANK"),
    ]:
        d = allm[mask_u & allm.f120.notna()].copy()
        print(f"\n{'='*90}\n=== {universe} | 可评估截面样本 {len(d)} 行\n{'='*90}")
        print(f"{'分组':<22}{'n':>8}{'120日':>9}{'超额':>9}{'NW-t':>8}"
              f"{'250日':>9}{'超额':>9}{'NW-t':>8}")
        for lab, mask in [
            ("全市场基准", pd.Series(True, index=d.index)),
            ("低PB(扩张窗口后30%)", d.low_pb),
            ("ROE连续回升", d.roe_up),
            ("利润增速改善", d.pg_improve),
            ("★三条全满足", d.all3),
        ]:
            s = d[mask]
            if len(s) < 1000:
                continue
            base = d.f120.mean()
            base250 = d.f250.mean()
            # 日度截面聚合 → NW
            daily = s.groupby("date").agg({"f120": "mean", "f250": "mean"})
            based = d.groupby("date").agg({"f120": "mean", "f250": "mean"})
            ex = (daily.f120 - based.f120).dropna()
            ex250 = (daily.f250 - based.f250).dropna()
            t120, n120 = newey_west_t(ex.values, 120)
            t250, _ = newey_west_t(ex250.values, 250)
            print(f"{lab:<22}{len(s):>8}{s.f120.mean()*100:>8.2f}%"
                  f"{(s.f120.mean()-base)*100:>8.2f}pp{t120:>8.2f}"
                  f"{s.f250.mean()*100:>8.2f}%{(s.f250.mean()-base250)*100:>8.2f}pp{t250:>8.2f}")

        # 分年度
        print(f"  --- {universe} 三条全满足 分年度 120日超额(NW-t) ---")
        for y, gg in d.groupby(d.ym.str[:4]):
            s = gg[gg.all3]
            if len(s) < 200:
                continue
            daily = s.groupby("date").f120.mean()
            based = gg.groupby("date").f120.mean()
            ex = (daily - based).dropna()
            t, _ = newey_west_t(ex.values, 30)
            print(f"    {y}: n={len(s):5d} 超额={(s.f120.mean()-gg.f120.mean())*100:+6.2f}pp  NW-t={t:+5.2f}")


if __name__ == "__main__":
    main()
