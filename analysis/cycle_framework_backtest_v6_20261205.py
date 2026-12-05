# -*- coding: utf-8 -*-
"""框架回测 v6（正式口径）：同时消除三条前视/错配。

已排除的偏差：
  ① v1 用全样本历史算 PB 分位 → 前视。改扩张窗口。
  ② v2-v5 用 qfq 前复权价 / 原始 BPS 算 PB → 复权系数含未来分红送转，是前视通道。
     改：PB 一律用**不复权价**（stock_daily_raw）+ 原始 BPS。
  ③ stock_factors_fundamental 的 bp/roe 行按 report_date 回填，pit_avail_date 之前
     就已出现（实测海螺 2016-01-04 就带着 4/30 才公布的年报）。
     改：只取 pit_avail_date <= 当日 的最近一期财报。
  ④ 停牌股"当月最后交易日"不同 → 一个月被拆成多个小组。改按年月聚合。

收益仍用 qfq（前复权）——收益口径用复权价是对的，估值口径用不复权价。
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


def build():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    # 每期财报一行的隐含 BPS（bp*close 在该期内恒定）
    fin = pd.read_sql("""
        SELECT code, report_date, pit_avail_date,
               AVG(bp * close) AS bps_implied, AVG(roe) AS roe
        FROM stock_factors_fundamental
        WHERE date >= 20150101 AND bp IS NOT NULL AND close > 0 AND bp > 0
        GROUP BY code, report_date, pit_avail_date
    """, con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin["report_date"].astype(str)
    fin["avail"] = fin["pit_avail_date"].astype(str)
    fin = fin[(fin.avail.str.len() == 8) & (fin.bps_implied > 0)]
    fin = fin.drop_duplicates(["code", "rd"]).sort_values(["code", "avail", "rd"])

    # 利润增速：从 finance_daily 取净利润做同比
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    npf = pd.read_sql(
        "SELECT code, report_date, net_profit FROM finance_daily WHERE report_date >= 20140101", con)
    con.close()
    npf["code"] = npf["code"].astype(str).str.zfill(6)
    npf["rd"] = npf["report_date"].astype(str)
    npf = npf.dropna(subset=["net_profit"]).drop_duplicates(["code", "rd"])
    npf["rd_ly"] = (npf.rd.str[:4].astype(int) - 1).astype(str) + npf.rd.str[4:]
    m = npf.merge(npf[["code", "rd", "net_profit"]].rename(
        columns={"rd": "rd_ly", "net_profit": "np_ly"}), on=["code", "rd_ly"], how="left")
    m["profit_growth"] = np.where(
        m.np_ly.notna() & (m.np_ly.abs() > 0), (m.net_profit - m.np_ly) / m.np_ly.abs() * 100, np.nan)
    fin = fin.merge(m[["code", "rd", "profit_growth"]], on=["code", "rd"], how="left")

    # 不复权价（估值用）
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql(
        "SELECT code, date, close FROM stock_daily_raw WHERE date >= 20160101 "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    raw["code"] = raw["code"].astype(str).str.zfill(6)
    raw["date"] = raw["date"].astype(str)
    raw = raw[raw.close > 0].drop_duplicates(["code", "date"])

    # 前复权价（收益用）
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql(
        "SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20160101' "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q.sort_values(["code", "date"]).reset_index(drop=True)
    g = q.groupby("code")["close"]
    q["f120"] = g.transform(lambda z: z.shift(-120) / z - 1)
    q["f250"] = g.transform(lambda z: z.shift(-250) / z - 1)
    q["ym"] = q["date"].str[:6]

    # 月末（该股当月最后一个有价日）取样，但按 ym 聚合
    qm = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "date", "f120", "f250"]]
    rm = raw.copy()
    rm["ym"] = rm["date"].str[:6]
    rm = rm.groupby(["code", "ym"]).tail(1)[["code", "ym", "close"]].rename(
        columns={"close": "raw_close"})
    snap = qm.merge(rm, on=["code", "ym"], how="left")

    # 按可用日对齐财报（关键修正③）
    res = []
    for ym, g_snap in snap.groupby("ym"):
        me = g_snap.date.max()
        f_m = fin[fin.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        d = g_snap.set_index("code").join(
            last[["rd", "roe", "bps_implied", "profit_growth"]], how="inner")
        d["ym"] = ym
        res.append(d.reset_index())
    allm = pd.concat(res, ignore_index=True)
    allm["pb"] = allm["raw_close"] / allm["bps_implied"]

    # 行业
    try:
        con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
        im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
        con.close()
        im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
        allm["行业"] = allm["code"].map(im.drop_duplicates("code").set_index("code")["l1"])
    except Exception as e:
        print(f"[WARN] 行业表: {e}")
        allm["行业"] = np.nan

    # 同比增速的上期值：按 (code, rd) 顺序取前两期
    fin2 = fin.sort_values(["code", "avail", "rd"]).reset_index(drop=True)
    for c in ["roe", "profit_growth"]:
        fin2[f"{c}_p1"] = fin2.groupby("code")[c].shift(1)
        fin2[f"{c}_p2"] = fin2.groupby("code")[c].shift(2)
    allm = allm.merge(
        fin2[["code", "rd", "roe", "roe_p1", "roe_p2", "profit_growth_p1"]],
        on=["code", "rd"], how="left", suffixes=("", "_x"))

    allm.to_parquet(CACHE, index=False)
    print(f"缓存 → {CACHE} ({len(allm)} 行, {allm.ym.nunique()} 个月)")
    return allm


def main():
    allm = pd.read_parquet(CACHE) if os.path.exists(CACHE) else build()
    d = allm[allm.f120.notna() & allm.pb.notna() & (allm.pb > 0)].copy()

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

    d["low_pb"] = d.pb_pct <= 30
    d["low_pb_in"] = d.pb_in <= 30
    d["roe_up"] = (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
    d["pg_improve"] = d.profit_growth > d.profit_growth_p1
    d["pg_turn"] = (d.profit_growth > 0) & (d.profit_growth_p1 <= 0)

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask, show_year=False):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<28} 样本不足({len(s)})")
            return
        mo = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (mo.f120 - base.f120).dropna()
        e2 = (mo.f250 - base.f250).dropna()
        print(f"  {title:<28} n={len(s):>7} 月={len(e1):>3}"
              f" 120日超额={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
              f"胜月={(e1>0).mean()*100:>3.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={nw_t(e2.values,12):>+5.2f}")
        if show_year:
            for y, gg in s.groupby(s.ym.str[:4]):
                if len(gg) < 150:
                    continue
                dy = gg.groupby("ym").f120.mean()
                ex = (dy - base.f120.reindex(dy.index)).dropna()
                print(f"      {y}: n={len(gg):5d} 超额={ex.mean()*100:+6.2f}pp "
                      f"胜月={(ex>0).mean()*100:3.0f}%")

    print(f"\n样本 {len(d)} 行 / {d.ym.nunique()} 个月 | 平均每股月 "
          f"{d.groupby('code').size().mean():.0f}")
    print(f"基准：120日 {base.f120.mean()*100:.2f}% | 250日 {base.f250.mean()*100:.2f}%\n")

    print("=== A. 单条件 ===")
    rep("绝对低PB(≤30分位)", d.low_pb)
    rep("行业内低PB(≤30)", d.low_pb_in)
    rep("ROE连续回升", d.roe_up)
    rep("利润增速改善", d.pg_improve)
    rep("利润增速由负转正", d.pg_turn)

    print("\n=== B. 组合 ===")
    rep("★原框架三条全满足", d.low_pb & d.roe_up & d.pg_improve)
    rep("低PB∧利润改善(去ROE)", d.low_pb & d.pg_improve)
    rep("★★行业内低PB∧利润改善", d.low_pb_in & d.pg_improve, show_year=True)
    rep("行业内低PB∧利润转正", d.low_pb_in & d.pg_turn)
    rep("行业内低PB∧ROE回升", d.low_pb_in & d.roe_up)
    rep("行业内低PB∧三条件", d.low_pb_in & d.roe_up & d.pg_improve)

    print("\n=== C. ROE回升反向证据 ===")
    rep("ROE回升 ∧ PB高(≥70)", d.roe_up & (d.pb_pct >= 70))


if __name__ == "__main__":
    main()
