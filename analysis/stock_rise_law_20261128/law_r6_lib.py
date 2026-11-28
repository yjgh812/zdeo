# -*- coding: utf-8 -*-
"""第六轮公共函数 (2026-11-28, 设计见 reports/stock_rise_law_20261128/law_r6_design.md): 宇宙与超额、Newey-West t、篮子统计、分档、逐月横截面秩回归.
 供 law_r6_*.py 导入 (只定义函数, 不执行读写). 口径与前几轮一致: 月末面板 2017-01~2026-10, 主板+创业板, 行情满 240 行, 次日买得到, 非当日 ST;
 超额 = 个股 - 同日全体可买股票等权平均; 篮子按月等权; 月度序列的 t 用 Newey-West 校正 (滞后 = 持有期/20 - 1)."""
import os, sqlite3
import numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
HS = (20, 60, 120, 250)
PERIODS = (('全样本', None, None), ('2017~2020', None, '2020-12-31'), ('2021起', '2020-12-31', None))
def ro(p): return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
def nw_t(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
def load_universe(price_cap=None):
    """月末面板宇宙; price_cap 给定时只保留信号日收盘价不超过该值的股票, 超额基准也换成这个子集."""
    P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
    U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
    if price_cap is not None: U = U[U['close'] <= price_cap]
    for h in HS:
        U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
    return U.reset_index(drop=True)
def basket(U, mask, name, periods=PERIODS, min_n=200, UM=None):
    """mask: 与 U 对齐的布尔序列. UM: 可选, 各持有期的基准月度序列 {h: Series}; 不传时用 U 自身的当月等权平均 ——
    传入的 U 若是全宇宙的一个子集 (例如'能映射到行业的股票'), 必须同时传全宇宙的 UM, 否则基准会悄悄变成子集自身 (2026-11-29 独立校验员指出)."""
    z = U[mask.fillna(False).values if hasattr(mask, 'values') else mask]; UM = UM if UM is not None else {h: U.groupby('date')[f'fwd{h}'].mean() for h in HS}; rows = []
    for per, lo, hi in periods:
        zz = z[z['date'] > lo] if lo else z
        if hi: zz = zz[zz['date'] <= hi]
        if len(zz) < min_n or zz['date'].nunique() < 12: continue
        rec = {'分组': name, '期间': per, '股票月': len(zz)}
        for h in HS:
            b = zz.groupby('date')[f'fwd{h}'].mean(); ex = (b - UM[h].reindex(b.index)).dropna()
            rec[f'{h}日个股超额'] = zz[f'ex{h}'].mean() * 100; rec[f'{h}日个股胜率%'] = (zz[f'ex{h}'] > 0).mean() * 100
            rec[f'{h}日月均超额'] = ex.mean() * 100; rec[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0)); rec[f'{h}日月度胜率%'] = (ex > 0).mean() * 100
        rows.append(rec)
    return pd.DataFrame(rows)
def show(T, title, hs=HS, cols=('月均超额', '校正t', '月度胜率%')):
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8)
    if T is None or T.empty or '分组' not in T.columns:
        print("  (样本不足, 没有可展示的分组)"); return
    ps = [p for p, _, _ in PERIODS if p in set(T['期间'])]
    for h in hs:
        cs = [f'{h}日{c}' for c in cols]
        print(f"  -- 持有 {h} 日: " + " / ".join(cols) + " --")
        print(T.pivot(index='分组', columns='期间', values=cs).round(2).to_string())
    print("  股票月:"); print(T.pivot(index='分组', columns='期间', values='股票月')[ps].to_string())
def quint(U, col, k, fmt):
    """每月横截面按 col 排名分 k 档 (第 1 档最低)."""
    r = U.groupby('date')[col].rank(pct=True, method='first'); b = np.minimum(np.ceil(r * k), k)
    return b.map(lambda x: fmt(int(x)) if x == x else None)
def tercile_label(U, col, names):
    return quint(U, col, 3, lambda x: names[x - 1])
def grid32(U, colA, colB, h, namesA, namesB, UM=None):
    """colA 三档 × colB 三档 的平均月度超额 (个点): 每月先算格内等权减全体等权, 再对月平均. UM 同 basket: U 是子集时须传全宇宙基准."""
    A = quint(U, colA, 3, lambda x: namesA[x - 1]); B = quint(U, colB, 3, lambda x: namesB[x - 1])
    if UM is None: UM = U.groupby('date')[f'fwd{h}'].mean()
    z = U[[f'fwd{h}', 'date']].assign(A=A.values, B=B.values).dropna()
    g = (z.groupby(['date', 'A', 'B'])[f'fwd{h}'].mean() - UM).groupby(['A', 'B']).mean().unstack('B') * 100
    n = z.groupby(['A', 'B']).size().unstack('B')
    return g.reindex(index=namesA, columns=namesB), n.reindex(index=namesA, columns=namesB)
def fm(U, ys, xs, min_n=300):
    """逐月横截面秩回归: 每月把 y 与各自变量换成当月百分位秩, 含截距的 OLS; 系数 = 自变量从最低排到最高时 y 的秩平均变化多少 (0~1 刻度).
    返回 长表: y × 自变量 的 系数 / Newey-West t (滞后 = 持有期/20-1) / 月数."""
    rows = []
    Z = U.dropna(subset=list(ys) + list(xs))
    for y in ys:
        res = []
        for d, g in Z.groupby('date'):
            if len(g) < min_n: continue
            X = np.column_stack([np.ones(len(g))] + [g[x].rank(pct=True).values for x in xs]); Y = g[y].rank(pct=True).values
            beta = np.linalg.lstsq(X, Y, rcond=None)[0]
            res.append(np.r_[beta[1:]])
        if not res: continue
        R = pd.DataFrame(np.vstack(res), columns=xs); L = max(int(y.replace('ex', '')) // 20 - 1, 0)
        for x in xs:
            rows.append({'因变量': y, '自变量': x, '系数': R[x].mean(), 't': nw_t(R[x].values, L), '月数': len(R), '每月平均股票数': len(Z) / max(Z['date'].nunique(), 1)})
    return pd.DataFrame(rows)
def show_fm(F, title):
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8)
    if F is None or F.empty:
        print("  (样本不足)"); return
    print(F.pivot(index='自变量', columns='因变量', values=['系数', 't']).round(3).to_string())
    print("  月数:", F.groupby('因变量')['月数'].first().to_dict())
