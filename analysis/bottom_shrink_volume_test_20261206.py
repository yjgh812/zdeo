# -*- coding: utf-8 -*-
"""底部缩量条件有效性回测（预注册 PREREG_BOTTOM_SHRINK_VOLUME_20261206.md）。

问题：L2 画像新增的「成交额缩量」条件，能否提升"底部成熟"标的的前瞻收益？
方法：2016-2026 月度截面，R1 成熟底部状态上叠加缩量变体甲/乙，前瞻收益聚类对比。
"""
import sqlite3
import sys
import io

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
ST_DB = r"D:\zcodesj\data\st_history.db"

HORIZONS = (60, 120, 250)


def nw_t(x):
    s = pd.Series(x).dropna().values
    n = len(s)
    if n < 15:
        return np.nan
    mu = s.mean()
    se = s.std(ddof=1) / np.sqrt(n)
    return mu / se if se > 0 else np.nan


def main():
    # 价格+成交量（qfq）+ 成交额（raw，元）
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' "
                    "OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT date, code, close, amount FROM stock_daily_raw "
                      "WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' "
                      "OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()

    for d in (q, raw):
        d["date"] = d["date"].astype(str)
        d["code"] = d["code"].astype(str).str.zfill(6)
    raw = raw[(raw.close > 0) & (raw.amount > 0)]
    q = q[q.close > 0]
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))

    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    am = raw.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float32")
    am = am.reindex(index=pv.index, columns=pv.columns)
    dates = pv.index.astype(str)
    n = len(dates)
    print(f"矩阵 {pv.shape}，{dates[0]}~{dates[-1]}")

    ma250 = pv.rolling(250, min_periods=250).mean()
    min40 = pv.rolling(40, min_periods=40).min()
    min250 = pv.rolling(250, min_periods=250).min()
    max250 = pv.rolling(250, min_periods=250).max()
    mature = (min250 < min40) & min40.notna() & min250.notna()
    pos = (pv - min250) / (max250 - min250)
    below = pv < ma250
    bottom_state = mature & below & (pos <= 0.7) & pos.notna()

    # 缩量：成交额口径（raw.amt，元）
    amt20 = am.rolling(20, min_periods=20).mean()
    amt250m = am.rolling(250, min_periods=250).mean()
    ratio = amt20 / amt250m
    shrink_a = ratio <= 0.8                                   # 材料公式A口径
    a_min = amt20.rolling(250, min_periods=250).min()
    a_max = amt20.rolling(250, min_periods=250).max()
    pctl = (amt20 - a_min) / (a_max - a_min)                  # amt20 在自身近250日区间的分位
    shrink_b = pctl <= 0.20                                   # 材料文字口径（20%分位）

    # 市场等权基准
    ret1 = pv.pct_change(fill_method=None)
    mkt = ret1.mean(axis=1)
    nav = (1 + mkt).cumprod()
    fwd_mkt = {h: (nav.shift(-h) / nav - 1) for h in HORIZONS}

    # 月度截面结算
    month_idx = []
    seen = set()
    for i in range(250, n - 1):
        d = dates[i]
        if d[6:] > "28":
            continue
        ym = d[:6]
        if ym in seen:
            continue
        seen.add(ym)
        month_idx.append(i)

    recs = []
    for i in month_idx:
        if i + 250 >= n:
            continue                                          # 末段无250日前瞻，跳过该月
        d = dates[i]
        ym = d[:6]
        bs = bottom_state.iloc[i]
        sa = shrink_a.iloc[i]
        sb = shrink_b.iloc[i] if shrink_b is not None else pd.Series(dtype="float64")
        codes = bs.index[bs.values]
        codes = [c for c in codes if (c, d) not in stset]
        if len(codes) < 30:
            continue
        base_f = {h: float(fwd_mkt[h].iloc[i]) for h in HORIZONS}
        for c in codes:
            j_a = min(i + 60, n - 1); j_b = min(i + 120, n - 1); j_c = min(i + 250, n - 1)
            entry = pv.iloc[i][c]
            cc = pv[c]
            def fr(j):
                v = cc.iloc[j] / entry - 1
                return v if not np.isnan(v) else np.nan
            recs.append(dict(ym=ym, code=c,
                             grp=("缩量甲" if sa.get(c, False) else
                                  "缩量乙" if sb.get(c, False) else
                                  ("成熟不缩量")),
                             r60=fr(j_a) - base_f[60],
                             r120=fr(j_b) - base_f[120],
                             r250=fr(j_c) - base_f[250],
                             gross60=fr(j_a), gross120=fr(j_b), gross250=fr(j_c)))
    df = pd.DataFrame(recs)
    print(f"月度截面样本 {len(df)}（R1 成熟底部状态）")
    # DEBUG：定位 t=nan 根因
    dbg = df[df.grp == "缩量甲"]
    g_dbg = dbg.groupby("ym")["r120"].mean().dropna() * 100
    print(f"[DEBUG] 缩量甲 月度组数 {len(g_dbg)} std {float(g_dbg.std()):.3f} "
          f"mean {float(g_dbg.mean()):.3f} head {dict(list(g_dbg.items())[:3])}")

    def stat(grp_name, h):
        v = df[df.grp == grp_name][f"r{h}"].dropna()
        if len(v) < 100:
            return None
        g = v.groupby(df.loc[v.index, "ym"]).mean().dropna() * 100
        return v.mean() * 100, nw_t(g.values), (v > 0).mean() * 100, len(v)

    print("\n=== 前瞻超额（对等权市场，按月聚类 NW t）===")
    print(f"{'组':<14}{'样本':>9}{'r60超额':>9}{'t':>7}{'r120超额':>9}{'t':>7}{'r250超额':>9}{'t':>7}")
    for grp_name in ["缩量甲", "缩量乙", "成熟不缩量"]:
        row = [grp_name]
        vals = [stat(grp_name, h) for h in HORIZONS]
        n_all = sum(v[3] for v in vals if v)
        row.append(n_all)
        cells = ""
        for v in vals:
            if v is None:
                cells += f"{'—':>9}{'—':>7}"
            else:
                cells += f"{v[0]:>8.2f}%{v[1]:>6.2f}"
        print(f"{row[0]:<14}{row[-1]:>9}" + cells)

    # 缩量 vs 不缩量的组内差（同月配对）
    print("\n=== 组内差检验（缩量 − 不缩量，同月聚类）===")
    both = df[df.grp.isin(["缩量甲", "成熟不缩量"])]
    for h in HORIZONS:
        col = f"r{h}"
        piv = both.pivot_table(index="ym", columns="grp", values=col).dropna()
        if len(piv) < 10:
            print(f"  r{h}: 配对月不足")
            continue
        diff = piv["缩量甲"] - piv["成熟不缩量"]
        print(f"  r{h}: 月度差均值 {diff.mean()*100:+.2f}pp  t={nw_t(diff.values):+.2f}  "
              f"胜月 {(diff>0).mean()*100:.0f}%")

    print("\n判定（冻结）：变体若 T+120 超额>0 且 t≥2 且优于『成熟不缩量』组 → 采纳进标准 V2；否则不采纳。")


if __name__ == "__main__":
    main()
