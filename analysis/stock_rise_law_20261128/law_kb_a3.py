# -*- coding: utf-8 -*-
"""只读补件 (2026-11-28): 规律的月度序列在 20/60/120/250 日的 月均超额, 普通t 与 按重叠阶数校正的 Newey-West t (滞后 = h/20 - 1). 只读临时面板, 只打印."""
import os, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
for h in (20, 60, 120, 250):
    U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
def rk(c): return U.groupby('date')[c].rank(pct=True)
L = {'冷门20%': rk('amt20') <= 0.20, '最冷10%': rk('amt20') <= 0.10, '最热10%': rk('amt20') > 0.90, '偏离20日线>=10%': U['bias20'] >= 0.10, '近20日有涨停': U['lu20'] >= 1, '近20日涨停>=2次': U['lu20'] >= 2,
     '上龙虎榜': U['lhb_20d'], '价格<=5元': U['px'] <= 5, '价格>30元': U['px'] > 30, '流通市值最小20%': rk('circ_mv') <= 0.20, '换手率最高20%': rk('turn20') > 0.80, '高波动': rk('vol20') > 0.80,
     '融资余额增幅最高20%': rk('rz_chg20') > 0.80, '60日涨幅最高10%': rk('ret60') > 0.90, 'ROE最高20%': rk('roe') > 0.80, 'ROE最低20%': rk('roe') <= 0.20, '获利比例90%以上': U['profit_ratio'] > 0.90, '近60日停牌>=5天': U['susp60'] >= 5}
def nw_t(x, L_):
    x = np.asarray(x, float); n = len(x)
    if n < 12: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L_ + 1):
        lrv += 2 * (1 - j / (L_ + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
rows = []
for nm, m in L.items():
    sub = U[m.fillna(False)]; r = {'规律': nm, '股票月': int(m.fillna(False).sum())}
    for h in (20, 60, 120, 250):
        s = sub.dropna(subset=[f'ex{h}']).groupby('date')[f'ex{h}'].mean()
        r[f'{h}日月均'] = s.mean() * 100; r[f'{h}日普通t'] = s.mean() / s.std() * np.sqrt(len(s)); r[f'{h}日NWt'] = nw_t(s.values, max(1, h // 20 - 1)); r[f'{h}日月数'] = len(s); r[f'{h}日正月%'] = (s > 0).mean() * 100
    rows.append(r)
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 60)
T = pd.DataFrame(rows).set_index('规律')
print(T[[c for c in T.columns if '月均' in c or 'NWt' in c or '普通t' in c]].round(2).to_string())
print("\n月数与正月占比:"); print(T[[c for c in T.columns if '月数' in c or '正月' in c]].round(0).to_string())
m = U[U['date'] >= '2020-07-01']
print("\n2020-07 起各周期全体平均涨幅%%: " + " | ".join(f"{h}日 {U.dropna(subset=[f'fwd{h}']).groupby('date')[f'fwd{h}'].mean().mean() * 100:.1f}" for h in (20, 60, 120, 250)))
