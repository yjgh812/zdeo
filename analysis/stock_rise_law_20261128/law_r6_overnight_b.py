# -*- coding: utf-8 -*-
"""第六轮 D4 补充 (2026-11-28): 隔夜 / 日内分量的稳健性检查 —— 主体结果 (law_r6_overnight.py) 出来之后加做, 属设计之外的复核, 只用于判断结论能不能站住.
 (1) 秩回归加更多控制变量 (波动率、近 20 日涨停次数、大幅低开 / 高开天数、流通市值); (2) 只看 30 元以下; (3) 逐月回归系数的逐年均值;
 (4) 隔夜与日内正负的 2x2; (5) 极端档按"有没有大幅低开 / 高开 / 涨停"拆开; (6) 十档看形状.
 只读 qfq 行情库 / 系统临时目录的面板与特征文件 (law_r6_ovn_features.parquet); 只打印."""
import os, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
import law_r6_lib as L
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
U = L.load_universe(); FE = pd.read_parquet(os.path.join(L.TMP, "law_r6_ovn_features.parquet"))
W = U[['code', 'i']].merge(FE, on=['code', 'i'], how='left')
for c_ in ('ovn20', 'intra20', 'ovn60', 'intra60', 'gd520', 'gu520', 'nd20'): U[c_] = W[c_].values
U = U.dropna(subset=['ovn20', 'intra20']).reset_index(drop=True)
for h in L.HS: U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
U['lret20'] = U['ovn20'] + U['intra20']; U['lamt'] = np.log(U['amt20'].clip(lower=1)); U['lmv'] = np.log(U['circ_mv'].clip(lower=1))
print(f"股票-月 {len(U):,}; 面板波动率/涨停次数字段可用: vol20 {U['vol20'].notna().mean() * 100:.1f}%, lu20 {U['lu20'].notna().mean() * 100:.1f}%, 流通市值 {U['lmv'].notna().mean() * 100:.1f}%")
# (1) 加控制变量
base = ['ovn20', 'intra20', 'lamt']
F = L.fm(U, ['ex20', 'ex60', 'ex120', 'ex250'], base); L.show_fm(F, "回归 1: ~ 隔夜20 + 日内20 + 对数成交额")
F = L.fm(U, ['ex20', 'ex60', 'ex120', 'ex250'], base + ['vol20', 'lu20']); L.show_fm(F, "回归 2: 再加 20 日波动率、近 20 日涨停次数")
F = L.fm(U, ['ex20', 'ex60', 'ex120', 'ex250'], base + ['vol20', 'lu20', 'gd520', 'gu520']); L.show_fm(F, "回归 3: 再加 近 20 日大幅低开(<=-5%)天数、大幅高开(>=5%)天数")
Z = U[U['date'] >= '2020-08-01'].dropna(subset=['lmv']).copy(); [Z.__setitem__(f'ex{h}', Z[f'fwd{h}'] - Z.groupby('date')[f'fwd{h}'].transform('mean')) for h in L.HS]
F = L.fm(Z, ['ex20', 'ex60', 'ex120', 'ex250'], base + ['vol20', 'lu20', 'lmv']); L.show_fm(F, "回归 4: 2020-08 起, 加流通市值")
# (2) 只看 30 元以下
U30 = U[U['close'] <= 30].copy(); [U30.__setitem__(f'ex{h}', U30[f'fwd{h}'] - U30.groupby('date')[f'fwd{h}'].transform('mean')) for h in L.HS]
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
for col, lab in (('ovn20', '隔夜 20 日'), ('intra20', '日内 20 日')):
    U30['g'] = L.quint(U30, col, 5, lambda x: nm5[x])
    T = pd.concat([L.basket(U30, U30['g'] == v, lab + " " + v) for v in nm5.values()], ignore_index=True)
    L.show(T, f"只看 30 元以下: {lab} 五档", hs=(20, 60, 120), cols=('月均超额', '校正t', '月度胜率%'))
F = L.fm(U30, ['ex20', 'ex60', 'ex120'], base + ['vol20', 'lu20']); L.show_fm(F, "只看 30 元以下: 回归 ~ 隔夜20 + 日内20 + 对数成交额 + 波动率 + 涨停次数")
# (3) 逐月系数的逐年均值
res = []
for d, g in U.dropna(subset=['ovn20', 'intra20', 'lamt', 'vol20', 'lu20', 'ex60']).groupby('date'):
    if len(g) < 300: continue
    X = np.column_stack([np.ones(len(g))] + [g[x].rank(pct=True).values for x in base + ['vol20', 'lu20']]); Y = g['ex60'].rank(pct=True).values
    res.append(np.r_[d, np.linalg.lstsq(X, Y, rcond=None)[0][1:]])
R = pd.DataFrame(np.vstack(res), columns=['date'] + base + ['vol20', 'lu20']).set_index('date'); R.index = pd.to_datetime(R.index)
print("\n" + "=" * 8 + " 逐月秩回归 (因变量 = 之后 60 日超额的秩; 自变量 = 隔夜20、日内20、对数成交额、波动率、涨停次数) 系数的逐年均值" + "=" * 8)
print((R.groupby(R.index.year).mean() * 100).round(1).assign(月数=R.groupby(R.index.year).size()).to_string())
for per, lo, hi in (('2017~2020', None, '2020-12-31'), ('2021起', '2020-12-31', None)):
    z = R[R.index > lo] if lo is not None else R
    if hi is not None: z = z[z.index <= hi]
    print(f"  {per}: 隔夜20 {z['ovn20'].mean() * 100:+.1f} (t {L.nw_t(z['ovn20'].values, 2):+.1f}, 为正的月份 {(z['ovn20'] > 0).mean() * 100:.0f}%) | 日内20 {z['intra20'].mean() * 100:+.1f} (t {L.nw_t(z['intra20'].values, 2):+.1f}, 为负的月份 {(z['intra20'] < 0).mean() * 100:.0f}%)")
# (4) 正负 2x2
grp = np.select([(U['ovn20'] > 0) & (U['intra20'] <= 0), (U['ovn20'] <= 0) & (U['intra20'] > 0), (U['ovn20'] > 0) & (U['intra20'] > 0)], ['隔夜正、日内负', '隔夜负、日内正', '两者都正'], '两者都负')
T = pd.concat([L.basket(U, pd.Series(grp == k, index=U.index), k) for k in ['隔夜正、日内负', '隔夜负、日内正', '两者都正', '两者都负']], ignore_index=True)
L.show(T, "按过去 20 日隔夜、日内两分量的正负分四组", hs=(20, 60, 120), cols=('月均超额', '校正t', '月度胜率%'))
# (5) 极端档拆开
g = L.quint(U, 'ovn20', 5, lambda x: nm5[x]); gi = L.quint(U, 'intra20', 5, lambda x: nm5[x])
T = pd.concat([L.basket(U, (g == "1 最低") & (U['gd520'] > 0), "隔夜最低档 & 近20日有大幅低开"), L.basket(U, (g == "1 最低") & (U['gd520'] == 0), "隔夜最低档 & 没有大幅低开"),
               L.basket(U, (g == "5 最高") & (U['gu520'] > 0), "隔夜最高档 & 近20日有大幅高开"), L.basket(U, (g == "5 最高") & (U['gu520'] == 0), "隔夜最高档 & 没有大幅高开"),
               L.basket(U, (gi == "5 最高") & (U['lu20'] >= 1), "日内最高档 & 近20日有涨停"), L.basket(U, (gi == "5 最高") & (U['lu20'] == 0), "日内最高档 & 近20日没有涨停")], ignore_index=True)
L.show(T, "极端档按'有没有大幅低开 / 大幅高开 / 涨停'拆开", hs=(20, 60, 120), cols=('月均超额', '校正t', '月度胜率%'))
# (6) 十档
for col, lab in (('ovn20', '隔夜 20 日'), ('intra20', '日内 20 日')):
    U['d'] = L.quint(U, col, 10, lambda x: x)
    for h in (20, 60):
        UM = U.groupby('date')[f'fwd{h}'].mean()
        m = {k: ((U[U['d'] == k].groupby('date')[f'fwd{h}'].mean() - UM).dropna().mean() * 100) for k in range(1, 11)}
        print(f"  {lab} 十档 (1 最低 ~ 10 最高) 持 {h} 日月均超额 (个点): " + " ".join(f"{m[k]:+.2f}" for k in range(1, 11)))
lap("ALL DONE"); print("EXIT=0")
