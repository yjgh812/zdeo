# -*- coding: utf-8 -*-
"""冷门效应的风格分解 (2026-11-28): 冷门篮子的月超额里, 有多少只是"小盘股涨、大盘股跌"? 只读临时面板 parquet, 只打印.
 宇宙与口径同知识库 (主板+创业板, 不限价, 月末面板 2017-01~2026-10, 超额 = 个股收益 - 同日全体可买股票等权平均).
 (1) 风格价差的时间序列: 每月按流通市值分五档, 最小一档减最大一档的等权收益 = 市值风格价差 S_t; 估值 (最便宜减最贵)、波动 (低波减高波) 同理. 流通市值 2020 年起才有.
 (2) 冷门篮子月超额 C_t 对 S_t 回归: 斜率、拟合优度、残差 (剔除小盘风格后剩下的"冷门效应") 及其分段均值.
 (3) 市值组内的冷热价差: 在每个市值五档内部, 成交额最低 20% 减最高 20% 的等权收益, 分段均值与校正 t —— 若各市值档都有正价差, 冷门就不只是"小盘".
 这只是归因, 不是择时信号 (项目证伪档案里择时类路线均已判死)."""
import os, sys, time, warnings
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # 公共函数 law_dim_lib 与本脚本同目录
from law_dim_lib import nw_t, load_universe, quint
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
HOR = (20, 60, 250)
U = load_universe()
UM = {h: U.groupby('date')[f'fwd{h}'].mean() for h in HOR}
Z = U.dropna(subset=['circ_mv']).copy()                                   # 2020-01 起
nm5 = {1: "1 最小", 2: "2", 3: "3", 4: "4", 5: "5 最大"}
Z['市值档'] = quint(Z, 'circ_mv', 5, nm5)
Z['估值'] = Z.groupby('date')['ep'].rank(pct=True) + Z.groupby('date')['bp'].rank(pct=True)
Z['估值档'] = quint(Z, '估值', 5, {1: "1 最贵", 2: "2", 3: "3", 4: "4", 5: "5 最便宜"})
Z['波动档'] = quint(Z, 'vol20', 5, {1: "1 最低波", 2: "2", 3: "3", 4: "4", 5: "5 最高波"})
Z['成交额档'] = quint(Z, 'amt20', 5, {1: "1 最冷", 2: "2", 3: "3", 4: "4", 5: "5 最热"})
print(f"有流通市值的股票-月 {len(Z):,} ({Z['date'].min().date()} ~ {Z['date'].max().date()}, {Z['date'].nunique()} 个月)")
PER = (('全期 2020-01~2026-10', '2020-01-01', '2026-12-31'), ('前段 2020-01~2022-12', '2020-01-01', '2022-12-31'), ('后段 2023-01~2026-10', '2023-01-01', '2026-12-31'),
       ('2020-01~2020-12', '2020-01-01', '2020-12-31'), ('2021', '2021-01-01', '2021-12-31'), ('2022', '2022-01-01', '2022-12-31'), ('2023', '2023-01-01', '2023-12-31'), ('2024', '2024-01-01', '2024-12-31'), ('2025', '2025-01-01', '2025-12-31'), ('2026(到10月)', '2026-01-01', '2026-12-31'))
def spread(df, col, lo, hi, h):                                          # 档 lo 减档 hi 的月度等权收益差
    return df[df[col] == lo].groupby('date')[f'fwd{h}'].mean() - df[df[col] == hi].groupby('date')[f'fwd{h}'].mean()
rows = []
for h in HOR:
    S = spread(Z, '市值档', '1 最小', '5 最大', h).dropna(); V = spread(Z, '估值档', '5 最便宜', '1 最贵', h).dropna(); W = spread(Z, '波动档', '1 最低波', '5 最高波', h).dropna()
    cold = U.groupby('date')['amt20'].rank(pct=True, method='first') <= 0.20
    C = (U[cold].groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna()
    idx = C.index.intersection(S.index)
    c, s, v, w = C.reindex(idx), S.reindex(idx), V.reindex(idx), W.reindex(idx)
    for per, lo, hi in PER:
        m = (idx >= lo) & (idx <= hi)
        if m.sum() < 10: continue
        X = np.c_[np.ones(m.sum()), s[m].to_numpy()]; b = np.linalg.lstsq(X, c[m].to_numpy(), rcond=None)[0]
        adj = (c[m] - b[1] * s[m]).to_numpy()                                  # 剔除小盘风格后的冷门超额 = 冷门超额 - 斜率 x 当月市值价差 (均值即回归截距)
        r2 = 1 - (c[m].to_numpy() - X @ b).var() / c[m].to_numpy().var()
        rows.append({'持有期': h, '期间': per, '月数': int(m.sum()), '冷门月超额': c[m].mean() * 100, '市值价差(小-大)': s[m].mean() * 100, '冷门与市值价差相关': np.corrcoef(c[m], s[m])[0, 1],
                     '冷门对市值价差斜率': b[1], '回归解释度R2': r2, '风格部分(斜率x市值价差)': b[1] * s[m].mean() * 100, '剔除小盘风格后的冷门月超额': adj.mean() * 100,
                     '其校正t': nw_t(adj, max(h // 20 - 1, 0)), '其月度胜率%': (adj > 0).mean() * 100,
                     '冷门与估值价差相关': np.corrcoef(c[m], v[m])[0, 1], '冷门与低价差波动相关': np.corrcoef(c[m], w[m])[0, 1]})
print("\n(1)(2) 冷门篮子月超额 与 市值风格价差 (个点 / 月):")
print(pd.DataFrame(rows).set_index(['持有期', '期间']).round(2).to_string())
print("\n(3) 市值组内的冷热价差: 每个市值五档内部, 成交额最低 20% 减最高 20% 的等权收益 (月均, 个点 / Newey-West 校正 t / 月度胜率%):")
rows = []
for h in HOR:
    for q in nm5.values():
        zq = Z[Z['市值档'] == q]
        cold_q = zq.groupby('date')['amt20'].rank(pct=True, method='first') <= 0.20; hot_q = zq.groupby('date')['amt20'].rank(pct=True, method='first') > 0.80
        sp = (zq[cold_q].groupby('date')[f'fwd{h}'].mean() - zq[hot_q].groupby('date')[f'fwd{h}'].mean()).dropna()
        for per, lo, hi in PER[:3]:
            x = sp[(sp.index >= lo) & (sp.index <= hi)]
            if len(x) < 10: continue
            rows.append({'持有期': h, '市值档': q, '期间': per, '月数': len(x), '组内冷热价差': x.mean() * 100, '校正t': nw_t(x.values, max(h // 20 - 1, 0)), '月度胜率%': (x > 0).mean() * 100})
print(pd.DataFrame(rows).set_index(['持有期', '市值档', '期间']).round(2).to_string())
print("\n(3b) 各市值档自己的月均超额 (相对全宇宙等权, 个点) 与组内最冷 20% 的月均超额:")
rows = []
for h in HOR:
    for q in nm5.values():
        zq = Z[Z['市值档'] == q]; cold_q = zq.groupby('date')['amt20'].rank(pct=True, method='first') <= 0.20
        a = (zq.groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna(); b_ = (zq[cold_q].groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna()
        for per, lo, hi in PER[:3]:
            x = a[(a.index >= lo) & (a.index <= hi)]; y = b_[(b_.index >= lo) & (b_.index <= hi)]
            if len(x) < 10: continue
            rows.append({'持有期': h, '市值档': q, '期间': per, '该档整体月超额': x.mean() * 100, '该档内最冷20%月超额': y.mean() * 100, '最冷减整体': y.mean() * 100 - x.mean() * 100,
                         '最冷减整体 t': nw_t((y - x.reindex(y.index)).values, max(h // 20 - 1, 0))})
print(pd.DataFrame(rows).set_index(['持有期', '市值档', '期间']).round(2).to_string())
print("\n逐年: 冷门篮子 20 日月超额 / 市值价差 (小-大) / 估值价差 (便宜-贵) / 低波减高波 (个点):")
yr = {}
for h in (20,):
    cold = U.groupby('date')['amt20'].rank(pct=True, method='first') <= 0.20
    C = (U[cold].groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna()
    yr.update({'冷门月超额': C, '市值价差(小-大)': spread(Z, '市值档', '1 最小', '5 最大', h), '估值价差(便宜-贵)': spread(Z, '估值档', '5 最便宜', '1 最贵', h), '低波减高波': spread(Z, '波动档', '1 最低波', '5 最高波', h),
               '全宇宙等权': UM[h]})
Y = pd.DataFrame(yr) * 100
print(Y.groupby(Y.index.year).agg(['mean', 'count']).round(2).to_string())
Y.to_pickle(r"C:\Users\Administrator\AppData\Local\Temp\law_style_decomp_monthly.pkl")   # 逐月数字存临时目录备查, 不打印
lap("ALL DONE"); print("EXIT=0")
