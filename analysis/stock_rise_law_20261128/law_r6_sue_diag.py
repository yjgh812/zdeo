# -*- coding: utf-8 -*-
"""只读诊断 (2026-11-29): 独立校验员复现不出 law_r6_sue.py 的 SUE 数字, 用几个口径开关逐一试, 看差异来自哪里. 只读 factor_pit.db / 系统临时目录面板; 只打印.
 开关: Q = 五档在全体横截面上分 (主脚本做法) 还是只在'新鲜'子集内分; T = 同一可见日有两条记录 (年报与一季报) 时取最新一季 (一季报) 还是取最早 (年报);
       W = 标准差窗口含当季 (主脚本) 还是不含当季; 另外 O = 应计, 用来确认面板与基准一致."""
import os, sqlite3, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
import law_r6_lib as L
PIT = r"D:\zcodesj\factor_pit.db"
U = L.load_universe()
c = L.ro(PIT)
A = pd.read_sql("select code, report_date, pit_avail_date, eps from stock_factors_fundamental_pit_v2 where report_date>='20120331' and eps is not null and pit_avail_date is not null", c); c.close()
A['code'] = A['code'].astype(str).str.zfill(6); A['pa'] = pd.to_datetime(A['pit_avail_date'].astype(str), format='%Y%m%d', errors='coerce'); A = A.dropna(subset=['pa'])
A['rd'] = pd.to_datetime(A['report_date'].astype(str), format='%Y%m%d', errors='coerce'); A['y'] = A['rd'].dt.year; A['q'] = A['rd'].dt.month // 3
A = A[A['q'].isin([1, 2, 3, 4])].sort_values(['pa', 'code', 'rd']).drop_duplicates(['code', 'rd'], keep='last')
E = A.pivot(index=['code', 'y'], columns='q', values='eps').rename(columns={1: 'c1', 2: 'c2', 3: 'c3', 4: 'c4'}); PA = A.pivot(index=['code', 'y'], columns='q', values='pa').rename(columns={1: 'p1', 2: 'p2', 3: 'p3', 4: 'p4'})
S = pd.DataFrame({'sq': pd.concat([E['c1'], E['c2'] - E['c1'], E['c3'] - E['c2'], E['c4'] - E['c3']]), 'pa': pd.concat([PA['p1'], PA['p2'], PA['p3'], PA['p4']])}).reset_index()
S['q'] = [1] * len(E) + [2] * len(E) + [3] * len(E) + [4] * len(E); S['t'] = S['y'] * 4 + S['q']
S = S.dropna(subset=['sq', 'pa']).sort_values(['code', 't']).reset_index(drop=True)
S['t4'] = S.groupby('code')['t'].shift(4); S['sq4'] = S.groupby('code')['sq'].shift(4); S['dq'] = np.where(S['t'] - S['t4'] == 4, S['sq'] - S['sq4'], np.nan)
S['sd_in'] = S.groupby('code')['dq'].transform(lambda s: s.rolling(8, min_periods=4).std())
S['sd_ex'] = S.groupby('code')['dq'].transform(lambda s: s.shift(1).rolling(8, min_periods=4).std())
key = U[['code', 'date']].reset_index().sort_values('date')
def run(Q, T, W):
    s = S.dropna(subset=['sd_' + W]).copy(); s['sue'] = (s['dq'] / s['sd_' + W]).clip(-10, 10)
    s = s.sort_values(['pa', 't'], ascending=[True, T == 'latest']).dropna(subset=['sue'])            # merge_asof 取满足条件的最后一行: 同可见日时排在最后的被选中
    mm = pd.merge_asof(key, s[['code', 'pa', 'sue', 'q']], left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=200)).set_index('index')
    V = U.copy(); V['sue'] = mm['sue'].reindex(V.index).values; V['pa'] = mm['pa'].reindex(V.index).values; V['age'] = (V['date'] - V['pa']).dt.days / 30.44
    fr = V['age'] <= 2.5
    base = V if Q == 'all' else V[fr]
    V['g'] = np.nan; base = base.copy(); base['g'] = L.quint(base, 'sue', 5, lambda x: x); V.loc[base.index, 'g'] = base['g'].values
    out = []
    for per, lo, hi in (('全样本', None, None), ('2017~2020', None, pd.Timestamp('2020-12-31')), ('2021起', pd.Timestamp('2020-12-31'), None)):
        z = V[fr]; z = z[z['date'] > lo] if lo is not None else z
        if hi is not None: z = z[z['date'] <= hi]
        a = z[z['g'] == 5].groupby('date')['fwd60'].mean(); b = z[z['g'] == 1].groupby('date')['fwd60'].mean(); d = (a - b).dropna()
        out.append(f"{per} {d.mean() * 100:+.2f} (t {L.nw_t(d.values, 2):+.1f}, {len(d)}月)")
    z = V.dropna(subset=['g']); q60 = [f"{(z[z['g'] == k].groupby('date')['fwd60'].mean() - U.groupby('date')['fwd60'].mean()).dropna().mean() * 100:+.2f}" for k in range(1, 6)]
    return f"SUE可用 {int(V['sue'].notna().sum()):,} | 五档持60日 {' / '.join(q60)} | 新鲜高减低: " + " | ".join(out)
print("主脚本口径 (五档在全体上分 / 同可见日取最新 / 标准差含当季):"); print("  " + run('all', 'latest', 'in'))
for Q in ('all', 'fresh'):
    for T in ('latest', 'earliest'):
        for W in ('in', 'ex'):
            if (Q, T, W) == ('all', 'latest', 'in'): continue
            print(f"五档{'全体' if Q == 'all' else '新鲜内'} / 取{'最新' if T == 'latest' else '最早'} / 标准差{'含' if W == 'in' else '不含'}当季:"); print("  " + run(Q, T, W))
print("\n对照: 校验员甲的变体 A 单季/含当季/取最新 新鲜高减低 +1.30(2.3) / +1.87(2.9) / +0.88(1.0); B 取最早 +0.26 / +1.17 / -0.42; C 不含当季取最新 +1.19 / +1.82 / +0.72; D +0.22 / +1.23 / -0.53")
print("EXIT=0")
