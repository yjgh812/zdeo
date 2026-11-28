# -*- coding: utf-8 -*-
"""任务书续篇 S2 (2026-11-28): 止损/止盈的适用边界地图 —— 在 30 元以下研究宇宙 (主板+创业板, 约 38.6 万股票-月) 上, 按股票类型分档, 持有期 20/60/120 个交易日.
 只读临时面板 parquet (系统临时目录的 law_kb_panel.parquet, 由 law_kb_a1.py 生成) 与 qfq 行情库, 只打印, 另把逐行路径结果写系统临时目录 law_sl_b_R.parquet. 面板 = analysis/stock_rise_law_20261128/law_kb_a1.py 的产物 (特征只用信号日及之前的数据).
 卖法见 law_exit_lib.path. 市场基准 = 同月全宇宙等权的同期收益. 只统计窗口完整的股票-月."""
import os, sys, time, warnings
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # 公共函数 law_exit_lib 与本脚本同目录
from law_exit_lib import limit_thr, load_qfq, path
warnings.filterwarnings("ignore")
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
HOR = (20, 60, 120)
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U = U[(U['px'] <= 30) & ~((U['tail35'] == 1) & ((U['exited'] == 1) | U['name'].astype(str).str.startswith('退')))].copy()
codes = sorted(U['code'].unique())
d = load_qfq(codes); lap(f"宇宙 {len(U):,} 股票-月, {len(codes):,} 个代码; 行情 {len(d):,} 行")
rows = []; mis = 0
for code, g in d.groupby("code", sort=False):
    sub = U[U['code'] == code]
    dd = g['date'].values; o = g['open'].to_numpy(float); h = g['high'].to_numpy(float); l = g['low'].to_numpy(float); c = g['close'].to_numpy(float); n = len(c); th = limit_thr(code, dd)
    for r in sub.itertuples():
        i = r.i
        if i >= n or abs(c[i] - r.close) > 1e-4:
            mis += 1; continue
        if i + 1 >= n:
            continue
        for H in HOR:
            res = path(o, h, l, c, th, o[i + 1], i, i + H)
            if res is None:
                continue
            res.update(code=code, date=r.date, i=i, H=H, complete=(i + H <= n - 1), px=r.px, amt20=r.amt20, vol20=r.vol20, ret60=r.ret60, hi250=r.hi250,
                       ep=r.ep, bp=r.bp, circ_mv=r.circ_mv, lev=r.lev, roe=r.roe, board=r.board, p_fwd=getattr(r, f'fwd{H}'), p_sl20=r.sl20, p_sli20=r.sli20, p_tp10=r.tp10)
            rows.append(res)
R = pd.DataFrame(rows); lap(f"路径计算完成 {len(R):,} 行; 下标错位 {mis} 行")
chk = R[(R['H'] == 20) & R['complete']]
print(f"自检 (H=20, 窗口完整 {len(chk):,} 行) 重放结果与面板列之差的中位数: 持有到期 {(chk['hold'] - chk['p_fwd']).abs().median():.1e} | 止损-8%保守 {(chk['sl0.08'] - chk['p_sl20']).abs().median():.1e} | 止损-8%乐观 {(chk['sli0.08'] - chk['p_sli20']).abs().median():.1e} | 止盈+10% {(chk['tp0.1'] - chk['p_tp10']).abs().median():.1e}")
mkt = R[R['complete']].groupby(['H', 'date'])['hold'].mean().rename('mkt').reset_index()
R = R.merge(mkt, on=['H', 'date'], how='left')
# ---------- 分档 (全部按当月横截面) ----------
def bucket(col, k, names):
    r = R.groupby('date')[col].rank(pct=True, method='first')
    b = np.minimum(np.ceil(r * k), k)
    return b.map(lambda x: names.get(int(x)) if x == x else np.nan)
R['估值'] = R.groupby('date')['ep'].rank(pct=True) + R.groupby('date')['bp'].rank(pct=True)        # 估值分 = 盈利收益率排名 + 账面市值比排名, 越高越便宜
R['估值档'] = bucket('估值', 5, {1: "1 最贵", 2: "2 偏贵", 3: "3 中等", 4: "4 偏便宜", 5: "5 最便宜"})
R['市值档'] = bucket('circ_mv', 5, {1: "1 最小", 2: "2 偏小", 3: "3 中等", 4: "4 偏大", 5: "5 最大"})
R['成交额档'] = bucket('amt20', 5, {1: "1 最冷", 2: "2", 3: "3", 4: "4", 5: "5 最热"})
R['波动档'] = bucket('vol20', 3, {1: "1 低波动", 2: "2 中波动", 3: "3 高波动"})
R['近60日涨幅档'] = bucket('ret60', 3, {1: "1 涨得少或跌", 2: "2 中等", 3: "3 涨得多"})
R['距一年高点档'] = bucket('hi250', 3, {1: "1 离高点最远", 2: "2 中等", 3: "3 离高点最近"})
R['杠杆档'] = bucket('lev', 3, {1: "1 低杠杆", 2: "2 中等", 3: "3 高杠杆"})
R['ROE档'] = bucket('roe', 3, {1: "1 ROE最低", 2: "2 中等", 3: "3 ROE最高"})
R['价格档'] = pd.cut(R['px'], [0, 3, 5, 10, 20, 30], labels=["1 3元以下", "2 3~5元", "3 5~10元", "4 10~20元", "5 20~30元"]).astype(str)
R['板块'] = R['board'].map({'MAIN': "主板", 'CYB': "创业板"})
def stats(z):
    st = (z['sl0.08'] - z['hold']).abs() > 1e-9; s = z[st]
    return pd.Series({'股票月': len(z), '持有到期%': z['hold'].mean() * 100, '同期市场%': z['mkt'].mean() * 100, '止损-8%成本': (z['hold'] - z['sl0.08']).mean() * 100,
                      '止损-8%乐观成本': (z['hold'] - z['sli0.08']).mean() * 100, '止损-5%成本': (z['hold'] - z['sl0.05']).mean() * 100, '止损-15%成本': (z['hold'] - z['sl0.15']).mean() * 100,
                      '被止损比例%': st.mean() * 100, '被止损股:持有-止损': (s['hold'] - s['sl0.08']).mean() * 100 if len(s) else np.nan, '被止损股反弹比例%': (s['hold'] > s['sl0.08']).mean() * 100 if len(s) else np.nan,
                      '持有亏超15%占比%': (z['hold'] < -0.15).mean() * 100, '止损后亏超15%占比%': (z['sl0.08'] < -0.15).mean() * 100,
                      '止盈+10%成本': (z['hold'] - z['tp0.1']).mean() * 100, '止盈+20%成本': (z['hold'] - z['tp0.2']).mean() * 100})
SHOW = ['股票月', '持有到期%', '止损-8%成本', '止损-8%乐观成本', '被止损比例%', '被止损股:持有-止损', '被止损股反弹比例%', '持有亏超15%占比%', '止损后亏超15%占比%', '止盈+10%成本', '止盈+20%成本']
C = R[R['complete']]
print("\n读法: 成本 = 持有到期收益 - 该卖法收益 (个点, 正数=该卖法比持有到期少赚); 被止损股反弹比例 = 被止损的股票里持有到期反而高于止损价的比例.")
for col in ['估值档', '价格档', '市值档', '成交额档', '波动档', '近60日涨幅档', '距一年高点档', 'ROE档', '杠杆档', '板块']:
    T = C.groupby([col, 'H'], observed=True).apply(stats, include_groups=False)
    print("\n" + "=" * 8 + f" 按【{col}】 (列=持有 20 / 60 / 120 个交易日) " + "=" * 8)
    for v in SHOW:
        print(f"  {v}:")
        print(T[v].unstack('H').round(2).to_string())
z20 = C[C['H'] == 20].assign(c8=lambda x: (x['hold'] - x['sl0.08']) * 100)
print("\n" + "=" * 8 + " 估值档 × 成交额档: 止损-8%成本 (个点, 持有 20 日) " + "=" * 8)
print(z20.pivot_table(index='估值档', columns='成交额档', values='c8', aggfunc='mean', observed=True).round(2).to_string())
print("  股票月:"); print(z20.pivot_table(index='估值档', columns='成交额档', values='c8', aggfunc='size', observed=True).to_string())
print("\n" + "=" * 8 + " 类价值策略篮子 (每月按估值分取最便宜的前 20 只 / 前 5%, 30 元以下) " + "=" * 8)
out = []
for H in HOR:
    zz = C[(C['H'] == H) & C['估值'].notna()].copy()
    rk = zz.groupby('date')['估值'].rank(ascending=False, method='first')
    for nm, sel in (('每月最便宜前 20 只', rk <= 20), ('每月最便宜前 5%', rk <= zz.groupby('date')['估值'].transform('size') * 0.05)):
        out.append({'持有期': H, '篮子': nm, **stats(zz[sel]).to_dict()})
print(pd.DataFrame(out).set_index(['篮子', '持有期'])[SHOW].round(2).to_string())
print("\n分段 (2017~2020 对 2021 起): 止损-8%成本 (个点), 列=持有期")
C = C.assign(c8=lambda x: (x['hold'] - x['sl0.08']) * 100, 期间=lambda x: np.where(x['date'] <= '2020-12-31', '2017~2020', '2021起'))
print(C.pivot_table(index='期间', columns='H', values='c8', aggfunc='mean').round(2).to_string())
print("\n" + "=" * 8 + " 止损成本随'持有期内全市场涨跌'的变化 (各持有期的月份按同期全市场收益从低到高分成三档; 这是事后分组, 只用来解释, 不是事前信号) " + "=" * 8)
rows = []
for H in HOR:
    z = C[C['H'] == H].copy()
    mr = z.groupby('date')['mkt'].first()
    ter = pd.qcut(mr.rank(method='first'), 3, labels=['下跌段', '中段', '上涨段'])
    z['市场段'] = z['date'].map(ter)
    for k, g_ in z.groupby('市场段', observed=True):
        st = (g_['sl0.08'] - g_['hold']).abs() > 1e-9; s = g_[st]
        rows.append({'持有期': H, '市场段': k, '月数': g_['date'].nunique(), '全市场平均%': g_['mkt'].mean() * 100, '持有到期%': g_['hold'].mean() * 100, '止损-8%成本': (g_['hold'] - g_['sl0.08']).mean() * 100,
                     '止损-8%乐观成本': (g_['hold'] - g_['sli0.08']).mean() * 100, '被止损比例%': st.mean() * 100, '被止损股反弹比例%': (s['hold'] > s['sl0.08']).mean() * 100,
                     '持有亏超15%占比%': (g_['hold'] < -0.15).mean() * 100, '止损后亏超15%占比%': (g_['sl0.08'] < -0.15).mean() * 100, '止盈+10%成本': (g_['hold'] - g_['tp0.1']).mean() * 100})
M = pd.DataFrame(rows).set_index(['市场段', '持有期'])
print(M.round(2).to_string())
R.to_parquet(os.path.join(TMP, "law_sl_b_R.parquet"))
lap("ALL DONE"); print("EXIT=0")
