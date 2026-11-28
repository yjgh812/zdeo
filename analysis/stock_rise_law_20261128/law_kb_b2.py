# -*- coding: utf-8 -*-
"""任务书补件 B2 (2026-11-28): "短线爆发"画像高分组(>=80分)在检验期, 不同卖法下的结果 —— 验证"高分组必须配合止盈才成立"这句话. 只读临时 parquet, 只打印.
 卖法全部取自面板 (入场次日起算, T+1 当日不能卖, 一字跌停日卖不出): 持有到期 / 止盈+10% / 止盈+20% /
 止损-8% (保守 = 收盘确认后下一个可卖日开盘卖; 乐观 = 盘中触及即按 -8% 成交) / 止损+止盈两口径."""
import os, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
S = pd.read_parquet(os.path.join(TMP, "law_kb_score_0.parquet"))
EX = (('fwd20', '持有到期'), ('tp10', '止盈+10%'), ('tp20', '止盈+20%'), ('sl20', '止损-8%·保守'), ('sli20', '止损-8%·乐观'), ('sltp20', '止损+止盈·保守'), ('sltpi20', '止损+止盈·乐观'), ('mfe20', '期内最高涨幅'))
COLS = ["code", "date", "board", "age", "tradable", "is_st", "xflag", "mae20"] + [k for k, _ in EX]
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"), columns=COLS)
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U = U.merge(S, on=["code", "date"], how="left")
te = U[U['date'] >= '2023-11-01'].dropna(subset=['score'])
KS = [k for k, _ in EX]
b = te.groupby('date')[KS].mean()
def row(z, nm):
    g = z.groupby('date')[KS].mean().reindex(b.index)
    out = {'组': nm, '股票月': len(z), '每月约': len(z) / z['date'].nunique()}
    for k, lab in EX:
        ex = (g[k] - b[k]).dropna()
        out[f'{lab}平均%'] = z[k].mean() * 100; out[f'{lab}月均超额'] = ex.mean() * 100
        out[f'{lab}超额t'] = ex.mean() / ex.std() * np.sqrt(len(ex)) if ex.std() > 0 else np.nan
    out['触达+10%比例'] = (z['mfe20'] >= 0.10).mean() * 100; out['触达+20%比例'] = (z['mfe20'] >= 0.20).mean() * 100
    out['期内最低价跌破-8%比例'] = (z['mae20'] <= -0.08).mean() * 100
    out['止损-8%·保守实际提前卖出比例'] = ((z['xflag'] & 1) > 0).mean() * 100; out['止损-8%·乐观实际提前卖出比例'] = ((z['xflag'] & 2) > 0).mean() * 100
    return out
rows = [row(te, '全宇宙'), row(te[te['score'] >= 80], '高匹配(>=80分)'), row(te[te['score'] >= 90], '最高档(90~100分)'), row(te[te['score'] < 20], '最低两档(<20分)')]
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print("检验期 2023-11 ~ 2026-10, 月末=信号日; 超额 = 相对同月全宇宙等权的同一种卖法 (月度序列均值/t); 触达比例含入场当日(T+1 当日不能卖):")
print(pd.DataFrame(rows).set_index('组').round(2).T.to_string())
print("EXIT=0")
