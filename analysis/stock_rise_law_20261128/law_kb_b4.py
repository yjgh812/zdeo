# -*- coding: utf-8 -*-
"""任务书补件 B4 (2026-11-28): 机械止损 -8% 在 20 日持有期内"帮还是拖"的分场景拆解. 只读临时面板 parquet, 只打印.
 宇宙同策略回测 (主板+创业板, 行情满 240 行, T+1 买得到, 非 ST, 30 元以下, 剔退市整理期).
 止损成本 = 持有到期收益 - 止损后收益 (全样本平均, 个点); 反弹比例 = 被止损的股票里, 若不止损持有到期反而比止损价高的占比."""
import os, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U = U[(U['px'] <= 30) & ~((U['tail35'] == 1) & ((U['exited'] == 1) | U['name'].astype(str).str.startswith('退')))]
U = U.dropna(subset=['fwd20', 'sl20', 'sli20'])
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
U['amt_dec'] = np.minimum((U['r_amt'] * 10).astype(int) + 1, 10)
U['vol_ter'] = U.groupby('date')['vol20'].transform(lambda s: pd.qcut(s.rank(method='first'), 3, labels=['低波动', '中波动', '高波动']))
U['stopped'] = (U['xflag'] & 1) > 0
def row(z, nm):
    s = z[z['stopped']]
    return {'分组': nm, '股票月': len(z), '被止损比例%': z['stopped'].mean() * 100, '持有到期平均%': z['fwd20'].mean() * 100, '止损保守平均%': z['sl20'].mean() * 100,
            '止损乐观平均%': z['sli20'].mean() * 100, '止损成本(个点)': (z['fwd20'] - z['sl20']).mean() * 100, '被止损股:止损价收益%': s['sl20'].mean() * 100,
            '被止损股:若持有到期%': s['fwd20'].mean() * 100, '被止损股反弹比例%': (s['fwd20'] > s['sl20']).mean() * 100,
            '被止损股亏损超-15%占比(不止损)%': (s['fwd20'] < -0.15).mean() * 100, '被止损股亏损超-15%占比(止损)%': (s['sl20'] < -0.15).mean() * 100}
rows = [row(U, '全部')]
for col, lab in (('regime', '市况'), ('board', '板块'), ('amt_dec', '成交额十分位(1最冷)'), ('vol_ter', '20日波动三分位')):
    order = {'regime': ['bull', 'sideways', 'bear'], 'board': ['MAIN', 'CYB'], 'amt_dec': list(range(1, 11)), 'vol_ter': ['低波动', '中波动', '高波动']}[col]
    rows += [row(U[U[col] == k], f"{lab}={k}") for k in order]
T = pd.DataFrame(rows).set_index('分组')
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40)
print("机械止损 -8% 的分场景拆解 (2017-01~2026-10, 20 日持有期; 止损保守 = 收盘<=-8%后下一个可卖日开盘卖; 止损乐观 = 盘中触及即按 -8% 成交):")
print(T.round(2).to_string())
print("\n逐年: 持有到期平均% / 止损保守平均% / 止损成本(个点) / 被止损比例%:")
y = U.groupby(U['date'].dt.year).apply(lambda z: pd.Series({'持有到期平均%': z['fwd20'].mean() * 100, '止损保守平均%': z['sl20'].mean() * 100, '止损成本(个点)': (z['fwd20'] - z['sl20']).mean() * 100, '被止损比例%': z['stopped'].mean() * 100}), include_groups=False)
print(y.round(2).to_string())
print("\n按'被止损后的持有到期结果'分布 (被止损股, 保守口径):")
s = U[U['stopped']]
print((pd.cut(s['fwd20'], [-1, -0.30, -0.20, -0.15, -0.10, -0.05, 0, 0.05, 0.10, 1]).value_counts().sort_index() / len(s) * 100).round(1).to_string())
print(f"被止损股 {len(s):,} 股票-月; 其中止损后仍亏超 20%: {(s['sl20'] < -0.20).mean() * 100:.1f}%; 不止损会亏超 20%: {(s['fwd20'] < -0.20).mean() * 100:.1f}%; 不止损会亏超 30%: {(s['fwd20'] < -0.30).mean() * 100:.1f}%")
print("EXIT=0")
