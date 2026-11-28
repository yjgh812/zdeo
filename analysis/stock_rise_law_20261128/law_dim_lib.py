# -*- coding: utf-8 -*-
"""任务书续篇公共函数 D (2026-11-28): 单维度检验的通用件 —— 宇宙与超额、Newey-West t、篮子统计表、分档. 供 law_dim_2.py 导入 (只定义函数)."""
import os, sqlite3
import numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
def ro(p): return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
def nw_t(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
def load_universe():
    P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
    U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
    for h in (20, 60, 250):
        U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
    return U
def basket(U, mask, name, periods=(('全样本', None, None), ('2017~2020', None, '2020-12-31'), ('2021起', '2020-12-31', None), ('2020-08起(仅此段有数据)', '2020-08-01', None)), min_n=200):
    """mask: 与 U 对齐的布尔序列. 返回长表: 分组 × 期间 × 各持有期的 个股超额/个股胜率/月均超额/校正t/月度胜率."""
    z = U[mask.fillna(False)]; UM = {h: U.groupby('date')[f'fwd{h}'].mean() for h in (20, 60, 250)}; rows = []
    for per, lo, hi in periods:
        zz = z[z['date'] > lo] if lo else z
        if hi: zz = zz[zz['date'] <= hi]
        if len(zz) < min_n or zz['date'].nunique() < 12: continue
        rec = {'分组': name, '期间': per, '股票月': len(zz), '月数': zz['date'].nunique()}
        for h in (20, 60, 250):
            b = zz.groupby('date')[f'fwd{h}'].mean(); ex = (b - UM[h].reindex(b.index)).dropna()
            rec[f'{h}日个股超额'] = zz[f'ex{h}'].mean() * 100; rec[f'{h}日个股胜率%'] = (zz[f'ex{h}'] > 0).mean() * 100
            rec[f'{h}日月均超额'] = ex.mean() * 100; rec[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0)); rec[f'{h}日月度胜率%'] = (ex > 0).mean() * 100
        rows.append(rec)
    return pd.DataFrame(rows)
def show(T, title, periods=('全样本', '2017~2020', '2021起', '2020-08起(仅此段有数据)')):
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8)
    if T is None or T.empty:
        print("  (样本不足, 没有可展示的分组)"); return
    ps = [p for p in periods if p in set(T['期间'])]
    for h in (20, 60, 250):
        print(f"  -- 持有 {h} 日: 个股平均超额 / 个股胜率% | 月均超额 / 校正 t / 月度胜率% --")
        piv = T.pivot(index='分组', columns='期间', values=[f'{h}日个股超额', f'{h}日个股胜率%', f'{h}日月均超额', f'{h}日校正t', f'{h}日月度胜率%'])
        print(piv.round(2)[[(c, p) for c in [f'{h}日个股超额', f'{h}日个股胜率%', f'{h}日月均超额', f'{h}日校正t', f'{h}日月度胜率%'] for p in ps]].to_string())
    print("  股票月:"); print(T.pivot(index='分组', columns='期间', values='股票月')[ps].to_string())
def quint(U, col, k, names):
    r = U.groupby('date')[col].rank(pct=True, method='first'); b = np.minimum(np.ceil(r * k), k)
    return b.map(lambda x: names[int(x)] if x == x else np.nan)
