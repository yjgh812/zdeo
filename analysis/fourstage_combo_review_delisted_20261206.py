# -*- coding: utf-8 -*-
"""组合回测并池复核（纳入退市/长停票）——幸存者偏差修复第三步。

对照原回测（fourstage_combo_backtest_20261206，四百五十七两臂判死）：
并池(主库+delisted_qfq)重跑臂A材料组合/臂B左侧埋伏，基准同步改并池等权。
预期方向：判死臂负超额只会更负（复核=确认健壮性，非翻案）。
"""
import sqlite3, sys
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
DEL = r"D:\workbuddyspace\factor_engine\data\dragon_quant_delisted.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
H1, H2 = 60, 120

con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq WHERE date>='20140601' "
                "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
con.close()
con = sqlite3.connect(f"file:{DEL}?mode=ro", uri=True)
dq = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_delisted_qfq WHERE date>='20140601'", con)
con.close()
con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
am = pd.read_sql("SELECT date, code, amount FROM stock_daily_raw WHERE date>='20140601' "
                 "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
info = pd.read_sql("SELECT code, name FROM stock_info", con)
con.close()
con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
con.close()
con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
secmap = dict(con.execute("SELECT code, l1 FROM l1_member").fetchall())
con.close()

for d in (q, dq, am):
    d["date"] = d["date"].astype(str).str.replace("-", "", regex=False)
    d["code"] = d["code"].astype(str).str.zfill(6)
q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
dq = dq[dq.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
am = am[am.amount > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))

pv1 = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
vv1 = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
pv2 = dq.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
vv2 = dq.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
new_cols = [c for c in pv2.columns if c not in pv1.columns]
pv = pd.concat([pv1, pv2[new_cols]], axis=1).sort_index().astype("float32")
vv = pd.concat([vv1, vv2[[c for c in new_cols if c in vv2.columns]]], axis=1).reindex(index=pv.index, columns=pv.columns).astype("float32")
am = am.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float32")
am = am.reindex(index=pv.index, columns=pv.columns)
dates = pv.index.astype(str)
n = len(dates)
print("并池矩阵 %s（退市新增 %d 列）%s~%s" % (pv.shape, len(new_cols), dates[0], dates[-1]))

ma250 = pv.rolling(250, min_periods=250).mean()
above = (pv > ma250).where(ma250.notna(), False)
min40 = pv.rolling(40, min_periods=40).min()
min250 = pv.rolling(250, min_periods=250).min()
max250 = pv.rolling(250, min_periods=250).max()
mature = (min250 < min40) & min40.notna() & min250.notna()
pos250 = (pv - min250) / (max250 - min250)
below = pv < ma250
dd = pv / max250 - 1.0
shrink = (am.rolling(20, min_periods=20).mean() / am.rolling(250, min_periods=250).mean()) <= 0.8
liq = am >= 3e7
volok = vv >= 1.5 * vv.rolling(20, min_periods=20).mean()
cross = above & ~above.shift(1).fillna(True)
stand3 = above.rolling(3, min_periods=3).min() == 1
confirm = cross.shift(2).fillna(False) & volok.shift(2).fillna(False) & stand3

up = pv.pct_change() > 0
secser = pd.Series([secmap.get(c, "") for c in pv.columns], index=pv.columns)
SR = pd.DataFrame({s: up.loc[:, secser == s].mean(axis=1) for s in sorted(set(secser) - {""})})
res20 = SR.rolling(20, min_periods=20).mean()
uniq, inv = np.unique(secser.values, return_inverse=True)
_r = res20.to_numpy()
res_vals = np.full((len(res20), len(secser)), np.nan)
for k, s in enumerate(uniq):
    p = res20.columns.get_loc(s) if s in res20.columns else None
    if p is not None:
        res_vals[:, inv == k] = _r[:, p][:, None]
resonance = pd.DataFrame(res_vals, index=res20.index, columns=pv.columns)
resonance = resonance.ge(0.40) & resonance.notna()
width = above.mean(axis=1) * 100.0

# 并池等权基准（含退市票——与原版主库基准不同，复核口径）
ret1 = pv.pct_change(fill_method=None)
mkt = ret1.mean(axis=1, skipna=True).dropna()
nav = (1 + mkt).cumprod()
bidx = nav.reindex(dates).ffill()
bidx_v = bidx.values

valid_counts = pv.notna().sum()
young = valid_counts < 400


def run_arm(cond_T, name):
    cond = cond_T.reindex(index=pv.index, columns=pv.columns).fillna(False).values
    sigs = []
    for j, c in enumerate(pv.columns):
        if young.get(c, True):
            continue
        idxs = np.where(cond[:, j])[0]
        last = -10 ** 9
        for i in idxs:
            if i - last < 60:
                continue
            i0 = i + 1
            if i0 >= len(dates) - H2 - 1 or (c, dates[i]) in stset or (c, dates[i0]) in stset:
                continue
            c0 = float(pv.iloc[i0, j])
            if not pd.notna(c0) or c0 <= 0:
                continue
            last = i
            sigs.append((i0, j))
    ex = {"nostop": {60: [], 120: []}, "stop": {60: [], 120: []}}
    meta = []
    for i0, j in sigs:
        closes = pv.iloc[i0: i0 + H2 + 1, j]
        c0 = float(closes.iloc[0])
        for h in (H1, H2):
            if len(closes) > h:
                r = float(closes.iloc[h]) / c0 - 1.0
                b = bidx_v[i0 + h] / bidx_v[i0] - 1.0
                ok = pd.notna(r) and pd.notna(b)
                ex["nostop"][h].append(((r - b) * 100) if ok else np.nan)
        run = None
        out_i = None
        for k in range(len(closes)):
            v = float(closes.iloc[k])
            if run is None or v < run:
                run = v
            if v < c0 * 0.92:
                out_i = k
                break
        for h in (H1, H2):
            k = out_i if (out_i is not None and out_i <= h) else min(h, len(closes) - 1)
            r = float(closes.iloc[k]) / c0 - 1.0
            b = bidx_v[i0 + k] / bidx_v[i0] - 1.0
            ok = pd.notna(r) and pd.notna(b)
            ex["stop"][h].append(((r - b) * 100) if ok else np.nan)
        meta.append(dates[i0])
    rows = []
    for ver in ("nostop", "stop"):
        for h in (H1, H2):
            e_all = np.array(ex[ver][h], dtype=float)
            m = ~np.isnan(e_all)
            e = e_all[m]
            _mm = np.array(meta, dtype=object)[:len(e_all)][m]
            if len(e) < 20:
                rows.append(dict(臂=name, 版本=ver, 期限="%dd" % h, n=len(e), 超额中位=None, t=None, 胜率=None, 备注="样本<20"))
                continue
            dm = {}
            for k, d1 in enumerate(_mm):
                dm.setdefault(d1, []).append(e[k])
            ds = pd.Series({k: np.mean(v) for k, v in dm.items()}).sort_index()
            lag = max(1, min(6, len(ds) // 3))
            d_ = ds - ds.mean()
            var = (d_ ** 2).sum() / len(ds)
            for L in range(1, lag + 1):
                var += 2 * (1 - L / (lag + 1)) * (d_.values[L:] * d_.values[:-L]).sum() / len(ds)
            se = np.sqrt(max(var, 1e-18) / len(ds))
            t = ds.mean() / se if se > 0 else np.nan
            rows.append(dict(臂=name, 版本=ver, 期限="%dd" % h, n=len(e),
                             超额中位=round(float(np.median(e)), 2), t=round(float(t), 2),
                             胜率=round(float((e > 0).mean()) * 100, 1), 备注=""))
    return rows, len(sigs)


bottomA = mature & (pos250 <= 0.7) & (dd <= -0.30) & shrink & below
armA = bottomA.shift(3).fillna(False) & confirm & resonance & liq
armB = mature & shrink & below & (pos250 <= 0.7) & liq
rowsA, nA = run_arm(armA, "A材料组合")
rowsB, nB = run_arm(armB, "B左侧埋伏")
print("信号数: A=%d B=%d" % (nA, nB))
print(pd.DataFrame(rowsA + rowsB).to_string(index=False))
print("对照原版(主库池): A nostop T120 -10.01pp t=-2.98 胜率32.5% | B nostop T120 -5.91pp t=-3.57 胜率37.2%")
