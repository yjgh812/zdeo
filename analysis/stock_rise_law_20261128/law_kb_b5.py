# -*- coding: utf-8 -*-
"""只读补件 B5 (2026-11-28): "摘牌前最后 35 个交易日"这条剔除规则到底剔掉了哪些交易, 以及它对"盈利单 vs 亏损单买入前特征"的影响.
 旧版文档里"亏损单的共性是停牌多"这条结论, 就是这些股票 (停牌几十天、波动极大) 把月内标准化拉偏造成的. 只读临时面板, 只打印."""
import os, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
SPLIT = pd.Timestamp("2023-10-31")
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
def build(exclude):
    V = U[U['px'] <= 30].copy()
    if exclude:
        bad = (V['tail35'] == 1) & ((V['exited'] == 1) | V['name'].astype(str).str.startswith('退'))
        V = V[~bad].copy()
    steady = (V['r_amt'] <= 0.20) & ~((V['bias20'] >= 0.05) | (V['lu20'] >= 1))
    v_med = V['date'].map(V[steady].groupby('date')['vol60'].median())
    cons = steady & (V['list_age_days'] >= 1095) & (V['px'] >= 2) & (V['susp60'] <= 2) & (V['vol60'] <= v_med)
    aggr = (V['r_amt'] <= 0.10) & (V['px'] <= 10)
    out = []
    for nm, sel in (('激进', aggr), ('稳健', steady), ('保守', cons)):
        s = V[sel.fillna(False) & (V['date'] > SPLIT)].sort_values(['date', 'amt20']).groupby('date').head(50).copy(); s['strategy'] = nm; out.append(s)
    return V, pd.concat(out, ignore_index=True)
cols = ['susp60', 'bias20', 'vol20', 'ret20', 'ret60', 'roe', 'lev']
pd.set_option("display.width", 300)
V0, T0 = build(False); V1, T1 = build(True)
print(f"宇宙(30元以下): 不剔除 {len(V0):,} 股票-月; 剔除后 {len(V1):,} 股票-月 (剔 {len(V0) - len(V1):,}); 已摘牌代码数 {int(U['exited'].sum() > 0 and U.loc[U['exited'] == 1, 'code'].nunique())}, 其中进入 30 元以下宇宙的有 {int(V0['exited'].sum() > 0 and V0.loc[V0['exited'] == 1, 'code'].nunique())} 个")
k = ['date', 'code', 'strategy']
gone = T0.merge(T1[k], on=k, how='left', indicator=True); gone = gone[gone['_merge'] == 'left_only']
print(f"\n样本外'每期最冷 50 只'逐笔里被这条规则剔掉的交易 {len(gone)} 笔:")
print(gone[['date', 'code', 'name', 'strategy', 'susp60', 'vol20', 'fwd20']].round(4).to_string(index=False))
def zscore(df):
    z = df[cols].astype(float)
    return (z - z.groupby(df['date']).transform('mean')) / z.groupby(df['date']).transform('std').replace(0, np.nan)
bench = V1.groupby('date')['fwd20'].mean()
for nm, T in (('不剔除', T0), ('剔除后', T1)):
    s = T[T['strategy'] == '稳健'].copy(); s['b'] = s['date'].map(bench); s['grp'] = np.where(s['fwd20'] > s['b'], '跑赢同月宇宙', '跑输同月宇宙')
    z = zscore(s.dropna(subset=cols)); z['grp'] = s.loc[z.index, 'grp'].values
    print(f"\n稳健组样本外逐笔 ({nm}, {len(s)} 笔; 其中有停牌天的 {int((s['susp60'] > 0).sum())} 笔, 20 日波动最大值 {s['vol20'].max():.3f}) 买入前特征均值 (月内标准化, 0=当月中位):")
    print(z.groupby('grp')[cols].mean().round(3).to_string())
print("\nEXIT=0")
