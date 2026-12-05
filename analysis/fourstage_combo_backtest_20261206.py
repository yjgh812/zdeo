# -*- coding: utf-8 -*-
"""四段式材料完整条件组合回测（预注册 PREREG_FOURSTAGE_COMBO_20261206）。

臂A=材料硬性条件表突破确认入场（新增共振/回撤/流动性三条件）；臂B=底部末期左侧埋伏。
口径见预注册文档；判定=T+120 超额>0 且 NW t≥2；对照基线只引用不重跑。
"""
import sys, sqlite3
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\zcodesj")
from candidate_rank_settle import universe_daily_returns

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
H1, H2 = 60, 120

con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq WHERE date>='20140601' "
                "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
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

q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
am["date"] = am["date"].astype(str); am["code"] = am["code"].astype(str).str.zfill(6)
q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
am = am[am.amount > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
dates = sorted(q.date.unique())
dpos = {d: i for i, d in enumerate(dates)}

pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
am = am.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float32")
pv, vv, am = pv.reindex(dates), vv.reindex(dates), am.reindex(index=pv.index, columns=pv.columns)
log_shape = pv.shape
valid_counts = pv.notna().sum()
young = valid_counts < 400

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
resonance = pd.DataFrame(res_vals, index=res20.index, columns=pv.columns).ge(0.40) & \
    pd.DataFrame(res_vals, index=res20.index, columns=pv.columns).notna()
width = above.mean(axis=1) * 100.0

bm = universe_daily_returns()
bm = bm.set_index(pd.to_datetime(bm["date"], format="%Y%m%d"))["idx"] if False else bm
bidx = bm.set_index(bm["date"].astype(str))["idx"]
bidx = bidx.reindex(dates).ffill()
bidx_v = bidx.values

def run_arm(cond_T, name):
    sigs = []
    C = cond_T.reindex(index=pv.index, columns=pv.columns).fillna(False).values
    for j, c in enumerate(pv.columns):
        if young.get(c, True):
            continue
        col = C[:, j]
        idxs = np.where(col)[0]
        last = -10 ** 9
        for i in idxs:
            if i - last < 60:
                continue
            i0 = i + 1                      # T+1 收盘成交
            if i0 >= len(dates) - H2 - 1 or (c, dates[i]) in stset or (c, dates[i0]) in stset:
                continue
            last = i
            c0 = float(pv.iloc[i0, j])
            if not c0 or c0 <= 0:
                continue
            sigs.append((i0, j, c))
    ex = {"nostop": {60: [], 120: []}, "stop": {60: [], 120: []}}
    win = {"nostop": {60: [], 120: []}, "stop": {60: [], 120: []}}
    meta = []
    for i0, j, c in sigs:
        closes = pv.iloc[i0: i0 + H2 + 1, j]
        c0 = closes.iloc[0]
        for h in (H1, H2):
            if len(closes) > h:
                r = closes.iloc[h] / c0 - 1.0
                b = bidx_v[i0 + h] / bidx_v[i0] - 1.0
                ok = pd.notna(r) and pd.notna(b)
                ex["nostop"][h].append(((r - b) * 100) if ok else np.nan)
                win["nostop"][h].append(((r - b) * 100 > 0) if ok else np.nan)
        run, out_i = None, None
        for k in range(len(closes)):
            v = float(closes.iloc[k])
            if run is None or v < run:
                run = v if run is None else run
            if v < c0 * 0.92:
                out_i = k
                break
        for h in (H1, H2):
            k = out_i if (out_i is not None and out_i <= h) else min(h, len(closes) - 1)
            r = float(closes.iloc[k]) / c0 - 1.0
            b = bidx_v[i0 + k] / bidx_v[i0] - 1.0
            ok = pd.notna(r) and pd.notna(b)
            ex["stop"][h].append(((r - b) * 100) if ok else np.nan)
            win["stop"][h].append(((r - b) * 100 > 0) if ok else np.nan)
        meta.append((dates[i0 - 1], dates[i0], c, width.iloc[i0 - 1]))

    rows = []
    for ver in ("nostop", "stop"):
        for h in (H1, H2):
            arr = ex[ver][h]
            wn = win[ver][h]
            e_all = np.array(arr, dtype=float)
            w_all = np.array(wn, dtype=float)
            mask = ~np.isnan(e_all)
            _mm = np.array(meta, dtype=object)[:len(e_all)]
            e, w, mm = e_all[mask], w_all[mask], _mm[mask]
            if len(e) < 20:
                rows.append(dict(臂=name, 版本=ver, 期限="%dd" % h, n=len(e), 超额中位=None, 日聚类t=None,
                                 胜率=None, 盈亏比=None, 备注="样本<20不判定"))
                continue
            dm = {}
            for k, (d0, d1, c, w_) in enumerate(mm):
                dm.setdefault(d1, []).append(e[k])
            ds = pd.Series({k: np.mean(v) for k, v in dm.items()}).sort_index()
            lag = max(1, min(6, len(ds) // 3))
            d_ = ds - ds.mean()
            var = (d_ ** 2).sum() / len(ds)
            for L in range(1, lag + 1):
                var += 2 * (1 - L / (lag + 1)) * (d_.values[L:] * d_.values[:-L]).sum() / len(ds)
            se = np.sqrt(max(var, 1e-18) / len(ds))
            t = ds.mean() / se if se > 0 else np.nan
            pos = e[e > 0]; neg = e[e <= 0]
            plr = (pos.mean() / abs(neg.mean())) if len(pos) and len(neg) else np.nan
            rows.append(dict(臂=name, 版本=ver, 期限="%dd" % h, n=len(e),
                             超额中位=round(float(np.median(e)), 2),
                             日聚类t=round(float(t), 2),
                             胜率=round(float(np.mean(w)) * 100, 1),
                             盈亏比=round(float(plr), 2) if pd.notna(plr) else None, 备注=""))
    # 分市况（按 meta 宽度，nostop 120）
    e120_all = np.array(ex["nostop"][H2], dtype=float)
    w120_all = np.array(win["nostop"][H2], dtype=float)
    m2 = ~np.isnan(e120_all)
    _mm2 = np.array(meta, dtype=object)[:len(e120_all)]
    e120, w120, mm2 = e120_all[m2], w120_all[m2], _mm2[m2]
    hi = [e120[k] for k, (d0, d1, c, w_) in enumerate(mm2) if w_ is not None and w_ >= 40]
    lo = [e120[k] for k, (d0, d1, c, w_) in enumerate(mm2) if w_ is not None and w_ < 40]
    split = dict(n_hi=len(hi), med_hi=round(float(np.median(hi)), 2) if hi else None,
                 n_lo=len(lo), med_lo=round(float(np.median(lo)), 2) if lo else None)
    return rows, split, len(sigs)

bottomA = mature & (pos250 <= 0.7) & (dd <= -0.30) & shrink & below
armA = bottomA.shift(3).fillna(False) & confirm & resonance & liq
armB = mature & shrink & below & (pos250 <= 0.7) & liq

rowsA, splitA, nA = run_arm(armA, "A材料组合")
rowsB, splitB, nB = run_arm(armB, "B左侧埋伏")
dfA = pd.DataFrame(rowsA); dfB = pd.DataFrame(rowsB)
print("信号数: A=%d B=%d  矩阵%s" % (nA, nB, log_shape))
print(dfA.to_string(index=False))
print(dfB.to_string(index=False))
print("A分市况(T120无止损):", splitA)
print("B分市况(T120无止损):", splitB)
