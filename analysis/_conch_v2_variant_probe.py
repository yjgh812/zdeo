# -*- coding: utf-8 -*-
"""临时探针：比较突破确认 A(回踩确认) / B(强势横盘确认) / 裸突破 的前瞻表现。"""
import sys
sys.path.insert(0, r"D:\zcodesj\analysis")
import numpy as np
import pandas as pd
import conch_v2_screen_20261206 as m

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

pv, av, cv, dates, codes = m.load_matrices()
f = m.compute_features(pv, av)
confA, bo = m.confirm_events(pv, av, f)
log = m.log
log(f"矩阵 {pv.shape} 当前A={int(confA.iloc[-1].sum())} 裸突破={int(bo.iloc[-1].sum())}")

# B: 突破后连续 k+1 日收盘全部在箱顶×1.01 上方，量缩，未过度延伸
confB = pd.DataFrame(False, index=pv.index, columns=pv.columns)
for k in range(3, 11):
    bo_k = bo.shift(k).fillna(False).astype(bool)
    top_k = f["box_hi_prev"].shift(k)
    bo_amt = av.shift(k)
    low_since = pv.rolling(k + 1, min_periods=k + 1).min()
    mean_amt = av.rolling(k + 1, min_periods=k + 1).mean()
    ok = (bo_k & top_k.notna()
          & (low_since >= top_k * 1.01)
          & (pv <= top_k * (1 + m.MAX_EXT))
          & (mean_amt <= bo_amt * 0.8))
    confB |= ok.fillna(False)

T = len(dates) - 1
for nm, mat in (("A回踩", confA), ("B强势", confB), ("裸突破", bo)):
    log(f"{nm} 当日 {int(mat.iloc[T].sum())} 只 / 近20日 {int(mat.iloc[T-19:T+1].sum().sum())} 事件")

# 全期前瞻统计
h = 60
fwd = (pv.shift(-h) / pv - 1)
mkt = fwd.mean(axis=1)
rows = []
for nm, mat in (("A回踩", confA), ("B强势", confB), ("裸突破", bo)):
    ii, jj = np.where(mat.values)
    keep = [k for k in range(len(ii)) if dates[ii[k]] >= "20160101" and pv.iloc[ii[k], jj[k]] <= 30]
    ii, jj = ii[keep], jj[keep]
    r60 = np.array([fwd.iloc[i, j] for i, j in zip(ii, jj)])
    x60 = np.array([fwd.iloc[i, j] - mkt.iloc[i] for i, j in zip(ii, jj)])
    top = np.array([f["box_hi_prev"].iloc[i, j] for i, j in zip(ii, jj)])
    seg20 = np.array([bool((pv.iloc[i + 1:min(i + 21, len(dates)), j] < top[k] * 0.98).any())
                      for k, (i, j) in enumerate(zip(ii, jj))])
    rows.append(dict(形态=nm, n=len(ii), n_dates=len(set(dates[i] for i in ii)),
                     r60_mean=round(float(np.nanmean(r60)) * 100, 2),
                     x60_mean=round(float(np.nanmean(x60)) * 100, 2),
                     x60_win=round(float(np.nanmean(x60 > 0)) * 100, 1),
                     fail20=round(float(np.nanmean(seg20)) * 100, 1)))
log(pd.DataFrame(rows).to_string(index=False))

# 当前 B 名单
for nm, mat in (("A", confA), ("B", confB)):
    idxs = np.where(mat.iloc[T].values)[0]
    out = []
    for j in idxs:
        if pv.iloc[T, j] <= 30 and np.isfinite(pv.iloc[T, j]):
            out.append((codes[j], round(float(pv.iloc[T, j]), 2),
                        round(float(f["box_hi_prev"].iloc[T, j]), 2)))
    print(nm, out)
