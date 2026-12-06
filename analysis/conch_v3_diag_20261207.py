# -*- coding: utf-8 -*-
"""诊断 V3 突破确认法为什么近20天0只：逐个条件叠加看剩多少。"""
import sys
sys.path.insert(0, r"D:\zcodesj\analysis")
from conch_v3_screen_20261207 import (
    load_matrices, compute_features,
    BASE_AGE_MIN, BASE_AGE_MAX, DECLINE_MAX, AMP_MAX,
    SHRINK_MAX, CONTRACT_MAX, BO_MARGIN, BO_VOL_MULT,
    NEWHIGH_GUARD, MAX_EXT,
)

pv, av, cv, dates, codes = load_matrices()
f = compute_features(pv, av)
T = len(dates) - 1
print("数据日", dates[T], "宇宙", len(codes))

amt20_prev = f["amt20"].shift(1)
box_hi_prev = f["box_hi_prev"]
bo = (
    (pv > box_hi_prev * (1 + BO_MARGIN))
    & (av >= BO_VOL_MULT * amt20_prev)
    & (box_hi_prev < f["max250_prev"] * NEWHIGH_GUARD)
    & (pv <= box_hi_prev * (1 + MAX_EXT))
).fillna(False)

win = slice(T - 20, T + 1)
mask = bo.iloc[win].values
print(f"近20天 放量破顶+非新高(不要求底部): {int(mask.sum())} 次")

steps = [
    ("底部成熟40~250天", (f["base_age"] >= BASE_AGE_MIN) & (f["base_age"] <= BASE_AGE_MAX)),
    ("前期深跌<=-35%", f["decline"] <= DECLINE_MAX),
    ("箱体振幅<=35%", f["amp"] <= AMP_MAX),
    ("缩量<=0.8", f["shrink"] <= SHRINK_MAX),
    ("波动收敛<=0.75", f["contract"] <= CONTRACT_MAX),
]
for name, cond in steps:
    sub = mask & cond.iloc[win].values
    print(f"  + {name}: {int(sub.sum())}")
    mask = sub

print()
print("=== 关键诊断：去掉缩量/收敛后 ===")
base_loose = (
    (f["base_age"] >= BASE_AGE_MIN) & (f["base_age"] <= BASE_AGE_MAX)
    & (f["decline"] <= DECLINE_MAX)
    & (f["amp"] <= AMP_MAX)
)
mask2 = bo.iloc[win].values & base_loose.iloc[win].values
print(f"放量破顶+底部成熟+深跌+箱体(不要缩量/收敛): {int(mask2.sum())} 次")

# 这些股突破后到今天还在箱顶上方吗
import numpy as np
rows = []
for i_rel in range(21):
    i = T - 20 + i_rel
    for j in np.where(bo.iloc[i].values & base_loose.iloc[i].values)[0]:
        top = float(box_hi_prev.iloc[i, j])
        now_px = float(pv.iloc[T, j])
        held = now_px >= top * 0.97
        rows.append((dates[i], codes[j], round(top, 2), round(now_px, 2),
                     round((now_px / top - 1) * 100, 1), held))
print(f"其中突破后到今天仍守住箱顶(>=箱顶*0.97): {sum(1 for r in rows if r[5])} 只")
for r in rows:
    print("  ", r)
