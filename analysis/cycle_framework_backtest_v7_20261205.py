# -*- coding: utf-8 -*-
"""框架回测 v7（最终口径）：单一财务源 stock_financial + 不复权价 + PIT 门槛。

相对 v6 的修正：
  v6 用 finance_daily 手算同比增速，但该表只到 2026 中报（缺 Q3），且需自算易错。
  stock_financial 覆盖 11154 只到 2026Q3，自带 roe/profit_growth/bps，且经交叉验证
  与手算一致（603260 20260630 均为 +181.7%）。

口径：
  · 财务：stock_financial，只取 pit_avail_date <= 当日 的最近一期
  · 估值：PB = stock_daily_raw.close（不复权） / bps
  · 收益：qfq 前复权（收益用复权价才对）
  · 截面：按年月聚合（不按个股最后交易日）
  · 统计：月频等权，NW lag=6（f120）/12（f250）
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


def build():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql("""
        SELECT code, report_date, pit_avail_date, roe, profit_growth, bps
        FROM stock_financial WHERE report_date >= 20150101
    """, con)
    raw = pd.read_sql("""
        SELECT code, date, close FROM stock_daily_raw WHERE date >= 20160101
        AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')
    """, con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin["report_date"].astype(str).str.zfill(8)
    fin["avail"] = fin["pit_avail_date"].astype(str).str.zfill(8)
    fin = fin[fin.avail.str.len() == 8]
    fin = fin.drop_duplicates(["code", "rd"]).sort_values(["code", "avail", "rd"]).reset_index(drop=True)
    for c in ["roe", "profit_growth"]:
        fin[f"{c}_p1"] = fin.groupby("code")[c].shift(1)
        fin[f"{c}_p2"] = fin.groupby("code")[c].shift(2)

    raw["code"] = raw["code"].astype(str).str.zfill(6)
    raw["date"] = raw["date"].astype(str)
    raw = raw[raw.close > 0].drop_duplicates(["code", "date"])
    raw["ym"] = raw["date"].str[:6]
    rm = raw.groupby(["code", "ym"]).tail(1)[["code", "ym", "date", "close"]].rename(
        columns={"close": "raw_close"})

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("""
        SELECT date, code, close FROM stock_daily_meta_qfq WHERE date >= 20160101
        AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')
    """, con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q.sort_values(["code", "date"]).reset_index(drop=True)
    g = q.groupby("code")["close"]
    q["f120"] = g.transform(lambda z: z.shift(-120) / z - 1)
    q["f250"] = g.transform(lambda z: z.shift(-250) / z - 1)
    q["ym"] = q["date"].str[:6]
    qm = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "date", "f120", "f250"]]

    snap = qm.merge(rm[["code", "ym", "raw_close"]], on=["code", "ym"], how="left")

    try:
        con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
        im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
        con.close()
        im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
        ind_map = im.drop_duplicates("code").set_index("code")["l1"]
    except Exception as e:
        print(f"[WARN] 行业表: {e}")
        ind_map = pd.Series(dtype=object)

    res = []
    for ym, g_snap in snap.groupby("ym"):
        me = g_snap.date.max()
        f_m = fin[fin.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        d = g_snap.set_index("code").join(
            last[["rd", "roe", "roe_p1", "roe_p2", "profit_growth", "profit_growth_p1", "bps"]],
            how="inner")
        d["ym"] = ym
        res.append(d.reset_index())
    allm = pd.concat(res, ignore_index=True)
    allm["pb"] = allm["raw_close"] / allm["bps"]
    allm["行业"] = allm["code"].map(ind_map)
    allm.to_parquet(CACHE, index=False)
    print(f"缓存 → {CACHE} ({len(allm)} 行, {allm.ym.nunique()} 个月)")
    return allm


def main():
    allm = pd.read_parquet(CACHE) if os.path.exists(CACHE) else build()
    d = allm[allm.f120.notna() & allm.pb.notna() & (allm.pb > 0) & (allm.pb < 100)].copy()
    print(f"样本 {len(d)} | 月份 {d.ym.nunique()} | 股票 {d.code.nunique()}")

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
    d["pg_win"] = d.profit_growth.clip(-200, 300)
    d["pgp_win"] = d.profit_growth_p1.clip(-200, 300)
    d["pg_improve"] = d.pg_win > d.pgp_win
    d["pg_turn"] = (d.profit_growth > 0) & (d.profit_growth_p1 <= 0)
    d["size_ok"] = d.bps.notna()  # 占位，规模用净利另行判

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
              f" 120日={e1.mean()*100:>+6.2f}pp t={nw_t(e1.values,6):>+5.2f} "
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

    print(f"基准：120日 {base.f120.mean()*100:.2f}% | 250日 {base.f250.mean()*100:.2f}%\n")
    print("=== A. 单条件 ===")
    rep("绝对低PB(≤30分位)", d.low_pb)
    rep("行业内低PB(≤30)", d.low_pb_in)
    rep("ROE连续回升", d.roe_up)
    rep("利润增速改善(缩尾)", d.pg_improve)
    rep("利润增速由负转正", d.pg_turn)

    print("\n=== B. 组合 ===")
    rep("★原框架三条全满足", d.low_pb & d.roe_up & d.pg_improve)
    rep("低PB∧利润改善(去ROE)", d.low_pb & d.pg_improve)
    rep("★★行业内低PB∧利润改善", d.low_pb_in & d.pg_improve, show_year=True)
    rep("行业内低PB∧利润转正", d.low_pb_in & d.pg_turn)
    rep("行业内低PB∧ROE回升", d.low_pb_in & d.roe_up)
    rep("行业内低PB∧三条件", d.low_pb_in & d.roe_up & d.pg_improve)


if __name__ == "__main__":
    main()
