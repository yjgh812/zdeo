# -*- coding: utf-8 -*-
"""任务书续篇 D2 (2026-11-28): 再补三个此前没检验过的维度 (只读, 只打印). 口径同 D1 (见 law_dim_lib).
 (1) 长期反转: dragon_quant.db 表 long_term_reversal (m24 = 过去 24 个月涨跌, m60 = 过去 60 个月涨跌; 1995 年起) —— 信号日之前最近一期的值.
 (2) 聪明资金: dragon_quant.db 表 mv_daily_smart_money (日频 smart_money 指标, 2016 年起) —— 信号日当天的值, 与之前 20 个交易日的均值.
 (3) 残差动量: dragon_quant.db 表 residual_momentum (im6, im12; 2020-07 起).
 说明: 项目证伪档案里已判死的是"多因子 ICIR 含 SUE""118 异象 7 因子"这类组合策略路线; 这里只做单维度描述统计, 不构成任何策略建议."""
import os, sys, time, warnings
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # 公共函数 law_dim_lib 与本脚本同目录
from law_dim_lib import ro, basket, show, quint, load_universe, TMP
warnings.filterwarnings("ignore")
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
DQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
U = load_universe(); lap(f"研究宇宙 {len(U):,} 股票-月")
key = U[['code', 'date']].reset_index().sort_values('date')
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
# ---------- (1) 长期反转 ----------
c = ro(DQ)
L = pd.read_sql("select code, trade_date, m24, m60 from long_term_reversal where trade_date>='20161101'", c)
print(f"long_term_reversal 2016-11 起 {len(L):,} 行; 2026 年的不同日期数 {L[L['trade_date'].astype(str).str[:4] == '2026']['trade_date'].nunique()}; 样例: {L.tail(2).to_dict('records')}")
L['code'] = L['code'].astype(str).str.zfill(6); L['td'] = pd.to_datetime(L['trade_date'].astype(str), errors='coerce'); L = L.dropna(subset=['td'])
L = L.sort_values('td').drop_duplicates(['code', 'td'], keep='last')
for col in ('m24', 'm60'):
    mm = pd.merge_asof(key, L[['code', 'td', col]].dropna().sort_values('td'), left_on='date', right_on='td', by='code', direction='backward', tolerance=pd.Timedelta(days=14))
    U[col] = mm.set_index('index')[col].reindex(U.index)
print(f"长期反转字段可用: m24 {U['m24'].notna().mean() * 100:.1f}% / m60 {U['m60'].notna().mean() * 100:.1f}% 股票-月; m24 切点 {U.groupby('date')['m24'].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(3).to_dict()}")
U['24个月涨跌档'] = quint(U, 'm24', 5, nm5); U['60个月涨跌档'] = quint(U, 'm60', 5, nm5)
T = pd.concat([basket(U, U['24个月涨跌档'] == k, "过去24个月涨跌 " + k) for k in nm5.values()] + [basket(U, U['60个月涨跌档'] == k, "过去60个月涨跌 " + k) for k in nm5.values()], ignore_index=True)
show(T, "长期反转 (信号日前最近一期的长期涨跌, 五档): 超额 (个点)")
lap("长期反转完成")
# ---------- (2) 聪明资金 ----------
S = pd.read_sql("select code, date, smart_money from mv_daily_smart_money where date>='20161201'", c)
S['code'] = S['code'].astype(str).str.zfill(6); S['d'] = pd.to_datetime(S['date'].astype(str), format='%Y%m%d', errors='coerce'); S = S.dropna(subset=['d', 'smart_money']).sort_values(['code', 'd'])
S['sm20'] = S.groupby('code')['smart_money'].transform(lambda x: x.rolling(20, min_periods=15).mean()); S['sm60'] = S.groupby('code')['smart_money'].transform(lambda x: x.rolling(60, min_periods=45).mean())
me = set(pd.DatetimeIndex(U['date'].unique()))
Sm = S[S['d'].isin(me)][['code', 'd', 'smart_money', 'sm20', 'sm60']]
Sm = Sm.drop_duplicates(['code', 'd'], keep='last')
U = U.merge(Sm.rename(columns={'d': 'date'}), on=['code', 'date'], how='left')
print(f"\nmv_daily_smart_money 2016-12 起 {len(S):,} 行; 月末行上可取到的股票-月 {int(U['smart_money'].notna().sum()):,} ({U['smart_money'].notna().mean() * 100:.1f}%); smart_money 当月分位切点的中位数 {U.groupby('date')['smart_money'].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(4).to_dict()}")
U['聪明资金当日档'] = quint(U, 'smart_money', 5, nm5); U['聪明资金20日档'] = quint(U, 'sm20', 5, nm5); U['聪明资金60日档'] = quint(U, 'sm60', 5, nm5)
T = pd.concat([basket(U, U['聪明资金当日档'] == k, "信号日当天 " + k) for k in nm5.values()] + [basket(U, U['聪明资金20日档'] == k, "前20日均值 " + k) for k in nm5.values()] +
              [basket(U, U['聪明资金60日档'] == k, "前60日均值 " + k) for k in nm5.values()], ignore_index=True)
show(T, "聪明资金指标 (项目库日频 smart_money, 月内五档): 超额 (个点)")
lap("聪明资金完成")
# ---------- (3) 残差动量 ----------
R = pd.read_sql("select code, trade_date, im6, im12 from residual_momentum where trade_date>='20200701'", c); c.close()
R['code'] = R['code'].astype(str).str.zfill(6); R['td'] = pd.to_datetime(R['trade_date'].astype(str), errors='coerce'); R = R.dropna(subset=['td']).sort_values('td').drop_duplicates(['code', 'td'], keep='last')
key2 = U[['code', 'date']].reset_index().sort_values('date')          # 合并聪明资金后 U 的行号已重置, 必须用新的行号对齐 (2026-11-28 校验更正: 旧版沿用合并前的行号, 残差动量整列错位)
for col in ('im6', 'im12'):
    mm = pd.merge_asof(key2, R[['code', 'td', col]].dropna().sort_values('td'), left_on='date', right_on='td', by='code', direction='backward', tolerance=pd.Timedelta(days=14))
    U[col] = mm.set_index('index')[col].reindex(U.index)
chk = U.dropna(subset=['im12']).merge(R[['code', 'td', 'im12']].rename(columns={'td': 'date'}), on=['code', 'date'], how='left', suffixes=('', '_tbl'))
print(f"\nresidual_momentum 2020-07 起 {len(R):,} 行; 可取到的股票-月 {int(U['im6'].notna().sum()):,}; 逐行对表自检 (月末恰好有记录的行): im12 与表内值不一致 {int((chk['im12'] - chk['im12_tbl']).abs().gt(1e-9).sum())} 行 / 可比 {int(chk['im12_tbl'].notna().sum()):,} 行")
U['残差动量6月档'] = quint(U, 'im6', 5, nm5); U['残差动量12月档'] = quint(U, 'im12', 5, nm5)
T = pd.concat([basket(U, U['残差动量6月档'] == k, "残差动量 6 个月 " + k) for k in nm5.values()] + [basket(U, U['残差动量12月档'] == k, "残差动量 12 个月 " + k) for k in nm5.values()], ignore_index=True)
show(T, "残差动量 (2020-08 起; 信号日前最近一期, 五档): 超额 (个点)", periods=('2020-08起(仅此段有数据)',))
lap("残差动量完成")
# ---------- (4) 长期反转是不是"冷门/小市值/近一年超跌"的另一种说法: 双重排序 + 逐月秩回归 ----------
from law_dim_lib import nw_t
U['成交额档'] = quint(U, 'amt20', 5, nm5)
z = U.dropna(subset=['m24'])
pv = z.groupby(['24个月涨跌档', '成交额档'], observed=True).apply(lambda q: q.groupby('date')['ex250'].mean().mean() * 100, include_groups=False).unstack('成交额档')
print("\n" + "=" * 8 + " 双重排序: 过去 24 个月涨跌 (行) × 成交额 (列), 持有 250 日的月均超额 (个点) " + "=" * 8)
print(pv.round(2)[[k for k in nm5.values() if k in pv.columns]].to_string())
U['对数成交额'] = np.log(U['amt20'].clip(lower=1)); U['对数价格'] = np.log(U['close_raw'].where(U['close_raw'] > 0, U['close']).clip(lower=0.2)); U['对数流通市值'] = np.log(U['circ_mv'].where(U['circ_mv'] > 0))
REG = {'过去24个月涨跌': 'm24', '近250日涨跌': 'ret250', '距一年高点': 'hi250', '对数成交额': '对数成交额', '对数价格': '对数价格', '对数流通市值': '对数流通市值'}
for h in (20, 250):
    for names, lab in ((['过去24个月涨跌', '近250日涨跌', '距一年高点', '对数成交额', '对数价格'], '不含市值 (2017 起)'), (list(REG), '含市值 (2020 起)')):
        cols = [REG[n] for n in names]; zz = U.dropna(subset=[f'ex{h}'] + cols)
        Z = zz[cols].groupby(zz['date']).rank(pct=True) - 0.5; out = []
        for d, g in zz.groupby('date'):
            X = np.c_[np.ones(len(g)), Z.loc[g.index].to_numpy()]; out.append(np.linalg.lstsq(X, g[f'ex{h}'].to_numpy(), rcond=None)[0])
        C = pd.DataFrame(out, columns=['截断'] + names)
        print(f"\n  逐月横截面秩回归 (特征 = 当月百分位 - 0.5; 系数 = 特征从最低到最高时, {h} 日超额平均相差多少个点 / Newey-West t), {lab}, {len(C)} 个月:")
        print(pd.DataFrame({'系数(个点)': C.mean() * 100, 'NW t': [nw_t(C[c].values, max(h // 20 - 1, 0)) for c in C.columns], '为正的月份占比%': (C > 0).mean() * 100}).round(2).to_string())
lap("ALL DONE"); print("EXIT=0")
