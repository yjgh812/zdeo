# -*- coding: utf-8 -*-
"""任务书补件 B-二 (2026-11-28): 激进 / 稳健 / 保守三套选股方法回测. 自 law_kb_b.py 第二部分拆出, 按独立校验意见重写.
 只读临时面板 parquet 与身份库(取名称); 只打印; 逐笔明细 CSV 写系统临时目录 (再由主 agent 拷去 reports 留档). 不写项目任何文件.
 研究宇宙 U = 主板+创业板, 行情满 240 行, T+1 买得到, 非 ST(逐日源), 实际价格 <= 30 元 (项目铁律), 剔除摘牌前最后 35 个交易日 = 已退出行情的代码(或名称以"退"开头的代码)的最后 35 个有成交的交易日(退市整理期、吸收合并等摘牌前); 只剔这一段, 不剔该股此前的正常交易期.
 入场 = 信号日 T 之后第一个交易日开盘; 持有 20 行. 卖法全部取自面板 (入场次日起算, T+1 当日不能卖, 一字跌停日卖不出):
   持有到期 / 只止盈+10% / 只止盈+20% / 止损-8% (保守 = 收盘确认后下一个可卖日开盘卖; 乐观 = 盘中触及即按 -8% 成交) / 止损+止盈两口径.
 费用 = 单位换手 0.3% (一次完整买卖 = 1 个单位换手); 提前卖出的仓位计入买入侧与卖出侧换手 (面板 xflag 位掩码)."""
import os, time, sqlite3, warnings, sys
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 80); pd.set_option("display.max_rows", 500)
t0 = time.time()
def lap(m): print(f"\n[{time.time()-t0:6.1f}s] {m}", flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
PANEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(TMP, "law_kb_panel.parquet")
P = pd.read_parquet(PANEL)
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
def zscore(df, cols):
    z = df[cols].astype(float)
    return (z - z.groupby(df['date']).transform('mean')) / z.groupby(df['date']).transform('std').replace(0, np.nan)

print("=" * 8 + " 激进 / 稳健 / 保守 三套选股方法: 月末等权, 次日开盘买入, 持有 20 行; 前 70% 月份(2017-01~2023-10)为样本内, 后 30%(2023-11 起)为样本外 " + "=" * 8, flush=True)
V = U[U['px'] <= 30].copy(); del U
bad = (V['tail35'] == 1) & ((V['exited'] == 1) | V['name'].astype(str).str.startswith('退'))      # 摘牌前最后 35 行: 已退出行情的代码(或名称以"退"开头)
n_del = int(bad.sum()); V = V[~bad].copy()
steady = (V['r_amt'] <= 0.20) & ~((V['bias20'] >= 0.05) | (V['lu20'] >= 1))
v_med = V['date'].map(V[steady].groupby('date')['vol60'].median())          # 当月稳健组 60 日波动中位数, 对齐到 V 的索引
cons = steady & (V['list_age_days'] >= 1095) & (V['px'] >= 2) & (V['susp60'] <= 2) & (V['vol60'] <= v_med)      # 保守 = 低波动 + 无停牌 + 真实上市满 3 年(身份表上市日期) + 价格 >= 2 元; 不加财务质量过滤
aggr = (V['r_amt'] <= 0.10) & (V['px'] <= 10)
V['sel_steady'] = steady.fillna(False); V['sel_cons'] = cons.fillna(False); V['sel_aggr'] = aggr.fillna(False)
print(f"  宇宙(30元以下) 剔除摘牌前最后 35 个交易日的 {n_del:,} 股票-月后余 {len(V):,} 股票-月; 身份表缺上市日期 {int(V['list_age_days'].isna().sum()):,} 行; "
      f"稳健组空仓的月份 {int(V['date'].nunique() - V.loc[V['sel_steady'], 'date'].nunique())} 个; 保守组首个有数据的月份 {V.loc[V['sel_cons'], 'date'].min().date()}", flush=True)
RULE = {'宇宙等权(30元以下, 基准)': '全部 30 元以下股票等权', '激进': '成交额最冷10% 且 价格<=10元', '稳健': '成交额最冷20% 且 偏离20日线<5% 且 近20日无涨停',
        '保守': '稳健条件 且 真实上市满3年 且 价格>=2元 且 近60日停牌<=2天 且 60日波动不高于稳健组当月中位'}
GRPS = [('宇宙等权(30元以下, 基准)', pd.Series(True, index=V.index)), ('激进', V['sel_aggr']), ('稳健', V['sel_steady']), ('保守', V['sel_cons'])]
VAR = [('持有到期', 'fwd20', 0), ('只止盈+10%', 'tp10', 4), ('只止盈+20%', 'tp20', 8), ('止损-8%·保守', 'sl20', 1), ('止损-8%·乐观', 'sli20', 2), ('止损-8%+止盈+20%·保守', 'sltp20', 16), ('止损-8%+止盈+20%·乐观', 'sltpi20', 32)]
SPLIT = pd.Timestamp('2023-10-31')
bench = V.groupby('date')[[c for _, c, _ in VAR]].mean()
def run(sel, col, bit):
    """月度净收益序列: 等权平均个股收益 - 0.3% x 换手. 换手 = 0.5 x (买入侧 + 卖出侧).
    买入侧 = 新入选 + 上期提前卖出后本期再次入选; 卖出侧 = 本期提前卖出(xflag 对应位) + 期末仍持有但下期不再入选."""
    sub = V[sel].dropna(subset=[col]); out = {}; prev = None
    for d, g in sub.groupby('date'):
        cur = set(g['code']); early = set(g.loc[(g['xflag'] & bit) > 0, 'code']) if bit else set()
        if prev is None:
            buy, sell = 1.0, 0.0
        else:
            pcur, pearly = prev
            buy = (len(cur - pcur) + len(pearly & cur)) / max(len(cur), 1)
            sell = (len(early) + len((pcur - pearly) - cur)) / max(len(pcur), 1)
        out[d] = (g[col].mean() - 0.003 * 0.5 * (buy + sell), len(g), 0.5 * (buy + sell)); prev = (cur, early)
    return pd.DataFrame(out, index=['net', 'n', 'turn']).T
def metrics(net, label, col):
    net = net.dropna(); b = bench.loc[net.index, col]                     # 同一种卖法下的全宇宙等权 = 基准
    nav = (1 + net).cumprod(); yrs = len(net) / 12
    ann = nav.iloc[-1] ** (1 / yrs) - 1; ann_b = (1 + b).prod() ** (1 / yrs) - 1
    ex = net - b
    return {'组合': label, '月数': len(net), '平均持股': np.nan, '月换手%': np.nan, '年化收益%': ann * 100, '同期宇宙年化%': ann_b * 100, '年化差(个点)': (ann - ann_b) * 100,
            '月胜率%(绝对)': (net > 0).mean() * 100, '月胜率%(超额)': (ex > 0).mean() * 100, '月超额均值(个点)': ex.mean() * 100, '月超额t': ex.mean() / ex.std() * np.sqrt(len(ex)),
            '盈亏比(月)': net[net > 0].sum() / abs(net[net < 0].sum()) if (net < 0).any() else np.nan, '最大回撤%': (nav / nav.cummax() - 1).min() * 100,
            '夏普(月, 无风险按0)': net.mean() / net.std() * np.sqrt(12), '最差月%': net.min() * 100}
rows = []
for nm, sel in GRPS:
    for vn, col, bit in VAR:
        r = run(sel, col, bit)
        for pn, lo, hi_ in (('样本内(2017-01~2023-10)', None, SPLIT), ('样本外(2023-11起)', SPLIT, None), ('全样本', None, None)):
            x = r[r.index > lo] if lo is not None else r
            if hi_ is not None:
                x = x[x.index <= hi_]
            m = metrics(x['net'], f"{nm} [{vn}] {pn}", col); m['平均持股'] = x['n'].mean(); m['月换手%'] = x['turn'].mean() * 100; rows.append(m)
R = pd.DataFrame(rows)
cols1 = ['组合', '月数', '平均持股', '月换手%', '年化收益%', '同期宇宙年化%', '年化差(个点)']
print("\n  绩效汇总 (全样本; 净收益已扣换手费 0.3% x 换手率; 基准 = 全宇宙 30 元以下等权、同一种卖法):")
print(R[R['组合'].str.contains('全样本')][cols1].round(2).to_string(index=False))
cols2 = ['组合', '月胜率%(绝对)', '月胜率%(超额)', '月超额均值(个点)', '月超额t', '盈亏比(月)', '最大回撤%', '夏普(月, 无风险按0)', '最差月%']
print("\n  风险与稳定性 (全样本):")
print(R[R['组合'].str.contains('全样本')][cols2].round(2).to_string(index=False))
print("\n  样本内 vs 样本外 (年化差 个点 / 月超额t / 最大回撤%):")
piv = R[~R['组合'].str.contains('全样本')].copy(); piv['期'] = np.where(piv['组合'].str.contains('样本内'), '样本内', '样本外'); piv['组合'] = piv['组合'].str.replace(r' \[(样本内|样本外|全样本).*$', '', regex=True)
print(piv.pivot_table(index='组合', columns='期', values=['年化差(个点)', '月超额t', '最大回撤%'], aggfunc='first').round(2).to_string())

print("\n  逐年净收益% (按信号月份年份, 已扣换手费; 持有到期 与 止损-8%·保守):")
yr = {}
for nm, sel in GRPS:
    for vn, col, bit in (('持有到期', 'fwd20', 0), ('止损-8%·保守', 'sl20', 1)):
        s = run(sel, col, bit)['net']; yr[f"{nm}·{vn}"] = (1 + s).groupby(s.index.year).prod() - 1
Y = pd.DataFrame(yr) * 100
Y['样本内/外'] = np.where(Y.index <= 2023, '内', '外'); Y.loc[2023, '样本内/外'] = '内(到10月)'
print(Y.round(1).to_string())

print("\n  可执行版 (每期只持最冷的 50 只) 逐笔统计 (样本外 2023-11 起; 未扣费; 超额 = 相对同月全宇宙同一种卖法):")
trad_rows = []
for nm, sel in GRPS[1:]:
    sub = V[sel & (V['date'] > SPLIT)].copy()
    sub = sub.sort_values(['date', 'amt20']).groupby('date').head(50)
    sub = sub.merge(bench, left_on='date', right_index=True, how='left', suffixes=('', '_b'))
    sub['strategy'] = nm; sub['entry_rule'] = f"月末: {RULE[nm]}, 取最冷50只, 次日开盘买入, 持有20个交易日; 卖出最早 T+1; 止损-8%(保守=收盘<=-8%后下一个可卖日开盘卖 / 乐观=盘中触及即按-8%成交); 止盈=盘中触及+10%/+20%即卖"
    trad_rows.append(sub)
    parts = []
    for vn, col, bit in VAR:
        x = sub[col].dropna(); w = x[x > 0]; l_ = x[x <= 0]; exd = (sub[col] - sub[col + '_b']).dropna()
        parts.append(f"{vn}: 胜率 {(x > 0).mean() * 100:.0f}% 平均 {x.mean() * 100:+.2f}% 盈亏比 {w.mean() / abs(l_.mean()) if len(l_) and len(w) else np.nan:.2f} | 超额 {exd.mean() * 100:+.2f} 个点 | 提前卖出 {(sub['xflag'] & bit).gt(0).mean() * 100 if bit else 0:.0f}%")
    m50 = sub.groupby('date')[['fwd20', 'fwd20_b']].mean(); ex50 = m50['fwd20'] - m50['fwd20_b']
    clip = sub.assign(rc=sub['fwd20'].clip(-0.2, 0.2)).groupby('date')['rc'].mean() - m50['fwd20_b']
    print(f"  {nm}: {len(sub):,} 笔, {sub['date'].nunique()} 期 | 入选股票 20 日平均成交额 最小 {sub['amt20'].min() / 1e4:.0f} 万 / 中位 {sub['amt20'].median() / 1e4:.0f} 万 / 最大 {sub['amt20'].max() / 1e4:.0f} 万\n     " + "\n     ".join(parts)
          + f"\n     持有到期 月均超额(未扣费): {ex50.mean() * 100:+.2f} 个点 (t={ex50.mean() / ex50.std() * np.sqrt(len(ex50)):.2f}, {len(ex50)} 个月, 正月 {(ex50 > 0).mean() * 100:.0f}%); 个股收益截到 ±20% 后: {clip.mean() * 100:+.2f} 个点 (t={clip.mean() / clip.std() * np.sqrt(len(clip)):.2f})")
TR = pd.concat(trad_rows, ignore_index=True)
TR_OUT = TR[['strategy', 'date', 'code', 'name', 'px', 'amt20', 'fwd20', 'tp10', 'tp20', 'sl20', 'sli20', 'sltp20', 'sltpi20', 'fwd20_b', 'entry_rule']].rename(
    columns={'date': 'signal_date', 'px': 'price_at_signal', 'amt20': 'avg_amount_20d', 'fwd20': 'ret_hold_to_exit', 'tp10': 'ret_take_profit_10pct', 'tp20': 'ret_take_profit_20pct',
             'sl20': 'ret_stop_loss_8pct_next_open', 'sli20': 'ret_stop_loss_8pct_intraday', 'sltp20': 'ret_stop_and_take_profit_next_open', 'sltpi20': 'ret_stop_and_take_profit_intraday', 'fwd20_b': 'universe_ret_same_period_hold'})
TR_OUT['excess_hold'] = TR_OUT['ret_hold_to_exit'] - TR_OUT['universe_ret_same_period_hold']
TR_OUT.to_csv(os.path.join(TMP, "law_kb_strategy_trades_oos.csv"), index=False, encoding="utf-8-sig")
print(f"\n  逐笔明细 (样本外, 三套方法共 {len(TR_OUT):,} 笔) 已写 {TMP}\\law_kb_strategy_trades_oos.csv")
print("  样本外逐笔复盘 (持有到期): 跑赢同月宇宙的笔数占比 " + " | ".join(f"{s_}: {(TR[TR['strategy'] == s_]['fwd20'] > TR[TR['strategy'] == s_]['fwd20_b']).mean() * 100:.0f}%" for s_ in ('激进', '稳健', '保守')))
S_ = TR[TR['strategy'] == '稳健'].copy()
zcols = ['px', 'bias20', 'ret20', 'ret60', 'vol20', 'lu20', 'susp60', 'roe', 'lev']
Zt = zscore(S_, zcols); Zt['grp'] = np.where(S_['fwd20'] > S_['fwd20_b'], '跑赢同月宇宙', '跑输同月宇宙')
print("  稳健组逐笔特征均值 (月内标准化, 0=当月中位):"); print(Zt.groupby('grp')[zcols].mean().round(3).to_string())
print("EXIT=0")
lap("ALL DONE")
