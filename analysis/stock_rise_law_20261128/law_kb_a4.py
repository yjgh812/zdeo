# -*- coding: utf-8 -*-
"""任务书补件 A4 (2026-11-28): 独立校验指出"冷门效应几乎全部来自 2021 年之后" —— 主 agent 用同一面板亲手拆分 2017~2020 与 2021 起两段复核. 只读临时面板, 只打印.
 宇宙与 A3 相同: 主板+创业板, 行情满 240 行, T+1 买得到, 非当日 ST (逐日源, 2021 年前基本未剔). 月均超额 = 篮子等权 - 同月宇宙等权; t = Newey-West (滞后 = 持有期/20 - 1)."""
import os, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
def nw_t(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
GROUPS = {'冷门20%': U['r_amt'] <= 0.20, '最冷10%': U['r_amt'] <= 0.10, '最热10%': U['r_amt'] > 0.90, '近20日有涨停': U['lu20'] >= 1, '近20日上过龙虎榜': U['lhb_20d'].fillna(0).astype(float) > 0}
PERIODS = {'全样本': (None, None), '2017~2020': (None, '2020-12-31'), '2021起': ('2020-12-31', None)}
rows = []
for g, m in GROUPS.items():
    for pn, (lo, hi) in PERIODS.items():
        z = U[m.fillna(False)]
        if lo: z = z[z['date'] > lo]
        if hi: z = z[z['date'] <= hi]
        r = {'规律': g, '期间': pn, '股票月': len(z)}
        for h in (20, 60, 120, 250):
            b = z.groupby('date')[f'fwd{h}'].mean(); u = U.loc[U['date'].isin(b.index)].groupby('date')[f'fwd{h}'].mean().reindex(b.index)
            ex = (b - u).dropna()
            r[f'{h}日月均超额'] = ex.mean() * 100; r[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0)); r[f'{h}日月度胜率%'] = (ex > 0).mean() * 100; r[f'{h}日月数'] = len(ex)
        rows.append(r)
T = pd.DataFrame(rows)
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40)
print("冷门 / 追热 规律分段复核 (篮子月均超额 个点 / Newey-West 校正 t / 月度胜率%):")
print(T.round(2).to_string(index=False))
print("\n逐年 冷门20% 月均超额 (个点):")
z = U[GROUPS['冷门20%']]
print("  " + " | ".join(f"{h}日: " + ", ".join(f"{y} {v * 100:+.2f}" for y, v in (z.groupby('date')[f'fwd{h}'].mean() - U.groupby('date')[f'fwd{h}'].mean()).dropna().groupby(lambda d: d.year).mean().items()) for h in (20, 250)))
print("\nEXIT=0")
