# -*- coding: utf-8 -*-
"""业绩预告领先信号回测（预注册 PREREG_BREADTH_COND_AND_FORECAST_20261206.md 回测二）。

信号：forecast 表 type ∈ {预增, 扭亏, 略增} 且增幅中位 ≥50%
入场：公告日次一交易日收盘（公告通常盘后，无前视）
卖出：-8% 止损 + 无止损双臂；基准等权全市场；按公告日聚类。
覆盖：2016-01 ~ 2026-04（表止于 2026-04-01）。
"""
import sqlite3
import sys
import io
import os

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FC_DB = r"D:\workbuddyspace\databases\fundamental_data.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
ST_DB = r"D:\zcodesj\data\st_history.db"

HORIZONS = (60, 120, 250)
STOPS = {"stop8": 0.92, "nostop": None}


def nw_t(x):
    s = pd.Series(x).dropna().values
    n = len(s)
    if n < 15:
        return np.nan
    mu = s.mean()
    se = s.std(ddof=1) / np.sqrt(n)
    return mu / se if se > 0 else np.nan


def main():
    con = sqlite3.connect(f"file:{FC_DB}?mode=ro", uri=True)
    fc = pd.read_sql("SELECT ts_code, ann_date, end_date, type, p_change_min, p_change_max "
                     "FROM forecast WHERE ann_date>='20160101'", con)
    con.close()
    fc["code"] = fc.ts_code.astype(str).str[:6]
    fc = fc[fc.code.str.match(r"^(00|30|60)")]
    fc["ann_date"] = fc.ann_date.astype(str)
    fc = fc[fc.ann_date.str.len() == 8]
    ok_type = fc.type.isin(["预增", "扭亏", "略增"])
    mid = (fc.p_change_min + fc.p_change_max) / 2
    sig = fc[ok_type & (mid >= 50)].drop_duplicates(["code", "end_date"]).sort_values("ann_date")
    print(f"预告信号 {len(sig)} 条 / {sig.code.nunique()} 只（预增/扭亏/略增 且 中位≥50%）")

    # 价格
    codes = sig.code.unique().tolist()
    ph = ",".join("?" * len(codes))
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql(f"SELECT date, code, close FROM stock_daily_meta_qfq WHERE code IN ({ph}) "
                    "AND date>='20150101'", con, params=codes)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    dates = pv.index.astype(str)
    dpos = {d: i for i, d in enumerate(dates)}
    n = len(dates)

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))

    # 市场等权基准
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q2 = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20150101' "
                     "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q2["date"] = q2["date"].astype(str)
    q2["code"] = q2["code"].astype(str).str.zfill(6)
    q2 = q2[q2.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv2 = q2.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    mkt = pv2.pct_change(fill_method=None).mean(axis=1)
    nav = (1 + mkt).cumprod()
    fwd_mkt = {h: (nav.shift(-h) / nav - 1) for h in HORIZONS}

    # 全市场等权逐日收益的前瞻：对齐信号
    # O(1) 列索引表（逐行 list().index 是 O(5000)，17k 条会拖死）
    col_idx = {c: i for i, c in enumerate(pv.columns)}
    pv_arr = pv.values

    recs = []
    seen = set()
    last_i = {}
    import bisect
    for r in sig.itertuples():
        c = r.code
        d0 = r.ann_date
        if c not in col_idx:
            continue
        # 公告日可能非交易日 → 取公告后的第一个交易日收盘
        i_e = bisect.bisect_right(dates, d0)
        if i_e >= n:
            continue
        if (dates[i_e], c) in stset:
            continue
        key = (c, r.end_date)
        if key in seen:
            continue
        seen.add(key)
        if i_e - last_i.get(c, -10 ** 9) < 30:
            continue
        last_i[c] = i_e
        cj = col_idx[c]
        entry = pv_arr[i_e, cj]
        if not entry or entry <= 0 or np.isnan(entry):
            continue
        rec = dict(date=dates[i_e], code=c)
        for k, thr in STOPS.items():
            stop_i = None
            for j in range(i_e + 1, min(i_e + 250, n)):
                cc = pv_arr[j, cj]
                if not np.isnan(cc) and thr is not None and cc <= entry * thr:
                    stop_i = j
                    break
            for h in HORIZONS:
                j = min(i_e + h, n - 1)
                jj = j
                if k == "stop8" and stop_i is not None and stop_i <= j:
                    jj = stop_i
                v = pv_arr[jj, cj] / entry - 1
                rec[f"{k}_r{h}"] = v
        recs.append(rec)
    out = pd.DataFrame(recs)
    out["date"] = out["date"].astype(str)
    print(f"结算入场 {len(out)}")

    def stat(sub, h, k):
        v = sub[f"{k}_r{h}"].dropna()
        if len(v) < 30:
            return np.nan, np.nan, np.nan
        g = sub.groupby("date")[f"{k}_r{h}"].mean().dropna() * 100
        bm = fwd_mkt[h].reindex(g.index).dropna() * 100
        ex = g - bm
        return v.mean() * 100, ex.mean(), nw_t(ex.values)

    for k, lab in [("stop8", "带-8%止损"), ("nostop", "无止损持有")]:
        print(f"\n=== {lab} ===")
        for h in HORIZONS:
            m, ex, t = stat(out, h, k)
            v = out[f"{k}_r{h}"].dropna()
            print(f"  T+{h}: 均值{m:+.1f}% 聚类超额{ex:+.2f}pp (t={t:+.2f}) 胜率{(v>0).mean()*100:.1f}%")
        v120 = out[f"{k}_r120"].dropna()
        print(f"  T+120 涨≥50%: {(v120>0.5).mean()*100:.1f}%")

    print("\n判定（冻结）：T+120 聚类超额>0 且 t≥2 → 预告信号有领先价值；否则判死（仅作排雷用）。")


if __name__ == "__main__":
    main()
