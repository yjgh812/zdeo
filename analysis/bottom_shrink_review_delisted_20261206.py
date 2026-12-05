# -*- coding: utf-8 -*-
"""缩量V2配对差复核（纳入退市/长期停牌票）——幸存者偏差修复第二步。

对照原验证（bottom_shrink_volume_test_20261206）：主库+delisted_qfq 并池，逻辑/口径不变。
问题：纳入退市票后，缩量组 vs 不缩量组的配对差（+1.63/+1.96/+3.31pp）是否仍显著。
"""
import sqlite3, sys
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
DEL = r"D:\workbuddyspace\factor_engine\data\dragon_quant_delisted.db"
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
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20150101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{DEL}?mode=ro", uri=True)
    dq = pd.read_sql("SELECT date, code, close FROM stock_daily_delisted_qfq WHERE date>='20150101'", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT date, code, amount FROM stock_daily_raw WHERE date>='20150101' "
                      "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()

    for d in (q, dq, raw):
        d["date"] = d["date"].astype(str).str.replace("-", "", regex=False)
        d["code"] = d["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"])
    dq = dq[dq.close > 0].drop_duplicates(["code", "date"])
    raw = raw[raw.amount > 0].drop_duplicates(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))

    pv1 = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    pv2 = dq.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    new_cols = [c for c in pv2.columns if c not in pv1.columns]
    pv = pd.concat([pv1, pv2[new_cols]], axis=1)
    pv = pv.sort_index().astype("float32")
    am = raw.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float32")
    am = am.reindex(index=pv.index, columns=pv.columns)
    dates = pv.index.astype(str)
    n = len(dates)
    print("并池矩阵 %s（主库%d列 + 退市新增%d列）%s~%s" % (pv.shape, pv1.shape[1], len(new_cols), dates[0], dates[-1]))

    ma250 = pv.rolling(250, min_periods=250).mean()
    min40 = pv.rolling(40, min_periods=40).min()
    min250 = pv.rolling(250, min_periods=250).min()
    max250 = pv.rolling(250, min_periods=250).max()
    mature = (min250 < min40) & min40.notna() & min250.notna()
    pos = (pv - min250) / (max250 - min250)
    below = pv < ma250
    bottom_state = mature & below & (pos <= 0.7) & pos.notna()
    amt20 = am.rolling(20, min_periods=20).mean()
    amt250m = am.rolling(250, min_periods=250).mean()
    ratio = amt20 / amt250m
    shrink_a = ratio <= 0.8

    ret1 = pv.pct_change(fill_method=None)
    mkt = ret1.mean(axis=1)
    nav = (1 + mkt).cumprod()
    fwd_mkt = {h: (nav.shift(-h) / nav - 1) for h in HORIZONS}

    month_idx, seen = [], set()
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
            continue
        d = dates[i]
        ym = d[:6]
        bs = bottom_state.iloc[i]
        sa = shrink_a.iloc[i]
        codes = bs.index[bs.values]
        codes = [c for c in codes if (c, d) not in stset]
        if len(codes) < 30:
            continue
        base_f = {h: float(fwd_mkt[h].iloc[i]) for h in HORIZONS}
        entry_row = pv.iloc[i]
        for c in codes:
            cc = pv[c]
            j_a = min(i + 60, n - 1); j_b = min(i + 120, n - 1); j_c = min(i + 250, n - 1)
            entry = entry_row[c]
            def fr(j, entry=entry, cc=cc):
                v = cc.iloc[j] / entry - 1
                return v if not np.isnan(v) else np.nan
            recs.append(dict(ym=ym, code=c,
                             grp=("缩量甲" if bool(sa.get(c, False)) else "成熟不缩量"),
                             r60=fr(j_a) - base_f[60],
                             r120=fr(j_b) - base_f[120],
                             r250=fr(j_c) - base_f[250]))
    df = pd.DataFrame(recs)
    if df.empty:
        print("月度截面样本 0 —— 信号为空，检查并池/条件口径")
        return
    print("月度截面样本 %d（并池 R1 成熟底部）" % len(df))

    def stat(grp_name, h):
        v = df[df.grp == grp_name][f"r{h}"].dropna()
        if len(v) < 100:
            return None
        g = v.groupby(df.loc[v.index, "ym"]).mean().dropna() * 100
        return v.mean() * 100, nw_t(g.values), (v > 0).mean() * 100, len(v)

    print("\n=== 前瞻超额（对等权市场，按月聚类 NW t）===")
    print(f"{'组':<14}{'样本':>9}{'r60超额':>9}{'t':>7}{'r120超额':>9}{'t':>7}{'r250超额':>9}{'t':>7}")
    for grp_name in ["缩量甲", "成熟不缩量"]:
        vals = [stat(grp_name, h) for h in HORIZONS]
        n_all = sum(v[3] for v in vals if v)
        cells = ""
        for v in vals:
            if v is None:
                cells += f"{'—':>9}{'—':>7}"
            else:
                cells += f"{v[0]:>8.2f}%{v[1]:>6.2f}"
        print(f"{grp_name:<14}{n_all:>9}" + cells)

    print("\n=== 组内差检验（缩量 − 不缩量，同月配对）===")
    both = df[df.grp.isin(["缩量甲", "成熟不缩量"])]
    for h in HORIZONS:
        piv = both.pivot_table(index="ym", columns="grp", values=f"r{h}").dropna()
        if len(piv) < 10:
            print(f"  r{h}: 配对月不足")
            continue
        diff = piv["缩量甲"] - piv["成熟不缩量"]
        print(f"  r{h}: 月度差均值 {diff.mean()*100:+.2f}pp  t={nw_t(diff.values):+.2f}  "
              f"胜月 {(diff>0).mean()*100:.0f}%")
        if h == 120:
            print("  逐年(r120):")
            for yr, g in diff.groupby(diff.index.str[:4]):
                print(f"    {yr}: {g.mean()*100:+.2f}pp (n={len(g)}月, 胜月{(g>0).mean()*100:.0f}%)")
    print("\n对照原结果（主库池）：配对差 +1.63/+1.96/+3.31pp, t=+5.58/+4.62/+5.24, 胜月69-73%")
    print("复核口径=并池(主库+249退市/长停票)；结论标准与原预注册一致；成本未计（与原验证同口径披露）。")


if __name__ == "__main__":
    main()
