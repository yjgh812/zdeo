# -*- coding: utf-8 -*-
"""第六轮 D3 (2026-11-28, 设计见 reports/stock_rise_law_20261128/law_r6_design.md §4): 行业 —— 不同形成期的行业动量 + "涨得多之后跑输, 是行业热还是个股热".
 定位: 证伪档案 INDUSTRY-MOMENTUM-M-FAIL-20261115 已判死"20 日行业动量、月频"; 本脚本把形成期换成 3/6/12 个月 (跳过最近 20 个交易日) 与 3 年,
   并把个股的过去涨幅拆成"所在行业"与"个股相对行业"两部分做归因描述 —— 不是策略复活; 1 个月口径作为档案结论的复现锚点.
 只读 sw_industry.db (31 个申万一级行业指数日线) / dragon_quant_meta.db stock_sector_sw1 (个股 -> 申万一级, 当前快照, 不是历史映射) / qfq 行情库 / 系统临时目录面板; 只打印.
 行业收益: 行业指数日收盘在交易日历上的位置之比; 个股收益: 面板的 ret20/60/120/250 (该股自身行情行数口径) 换算, k−1 = (1+ret_{k})/(1+ret20)−1.
 超额基准: 全宇宙 (全部可买股票) 的当月等权平均 —— 行业表只在能映射到申万一级的股票上做, 但基准仍取全宇宙 (2026-11-29 更正: 第一版误用"能映射的股票"自身当基准, 水平整体被压低)."""
import os, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
import law_r6_lib as L
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
SW = r"D:\workbuddyspace\databases\sw_industry.db"; META = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"; QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
U = L.load_universe(); U['lamt'] = np.log(U['amt20'].clip(lower=1))
cq = L.ro(QFQ); cal = pd.DatetimeIndex(pd.to_datetime(pd.read_sql("select distinct date from stock_daily_meta_qfq where date>='20130101' order by date", cq)['date'].astype(str), format='%Y%m%d').values); cq.close()
c = L.ro(SW); K = pd.read_sql("select name, trade_date, close from industry_kline_sw where level='L1'", c); c.close()
K['date'] = pd.to_datetime(K['trade_date']); PIV = K.pivot(index='date', columns='name', values='close').reindex(cal).sort_index().ffill(limit=5)
c = L.ro(META); M = pd.read_sql("select code, sector_name from stock_sector_sw1", c); c.close()
U['sw1'] = U['code'].map(dict(zip(M['code'].astype(str).str[2:], M['sector_name'])))
j = PIV.columns.get_indexer(U['sw1']); k = cal.get_indexer(U['date'])
print(f"面板 {len(U):,} 股票-月; 行业指数 {PIV.shape[1]} 个一级、{PIV.shape[0]} 个交易日历位置; 个股能映射到申万一级的 {int((j >= 0).sum()):,} ({(j >= 0).mean() * 100:.1f}%)")
cov = pd.Series(np.where(j >= 0, 1.0, 0.0), index=U['date']).groupby(level=0).mean()
def feat(a, b):
    """行业指数在日历位置 k-a 与 k-b 之间的收益 (b 个交易日之前 -> a 个交易日之前)."""
    A = PIV.shift(a).values; B = PIV.shift(b).values; ok = (j >= 0) & (k - b >= 0); out = np.full(len(U), np.nan); ii = np.flatnonzero(ok)
    out[ii] = A[k[ii], j[ii]] / B[k[ii], j[ii]] - 1; return out
U['ind_r1'] = feat(0, 20); U['ind_r3'] = feat(20, 60); U['ind_r6'] = feat(20, 120); U['ind_r12'] = feat(20, 260); U['ind_r36'] = feat(0, 750)
for nm, n in (('3', 60), ('6', 120), ('12', 250)):
    U['stk_r' + nm] = (1 + U['ret%d' % n]) / (1 + U['ret20']) - 1; U['rel_r' + nm] = np.log1p(U['stk_r' + nm]) - np.log1p(U['ind_r' + nm])
V = U.dropna(subset=['ind_r12']).copy()
UMU = {h: U.groupby('date')[f'fwd{h}'].mean() for h in L.HS}                      # 基准 = 全宇宙 (含映射不到行业的股票) 的当月等权平均, 与设计 §1 一致
basketV = lambda mask, name, **kw: L.basket(V, mask, name, UM=UMU, **kw)          # V 只是全宇宙的一个子集, 基准必须外传 (2026-11-29 独立校验员指出: 旧版用子集自身当基准)
print(f"映射不到申万一级的股票-月 {int((~U.index.isin(V.index)).sum()):,} 个, 它们相对全宇宙等权平均的月均收益差 (个点): " + " / ".join(f"持{h}日 {(U.loc[~U.index.isin(V.index)].groupby('date')[f'fwd{h}'].mean() - UMU[h]).mean() * 100:+.2f}" for h in (20, 60, 250)))
print(f"行业指数 12 个月口径可用的股票-月 {len(V):,} ({len(V) / len(U) * 100:.1f}%), 月份 {V['date'].nunique()} 个 ({V['date'].min().date()} ~ {V['date'].max().date()})")
yr = V.groupby(V['date'].dt.year).size(); print("  逐年股票-月:", yr.to_dict())
print("  个股 12-1 月涨幅与其所在行业 12-1 月涨幅的秩相关 (全样本):", round(V[['stk_r12', 'ind_r12']].corr(method='spearman').iloc[0, 1], 3), "| 行业 12-1 与个股相对强弱:", round(V[['ind_r12', 'rel_r12']].corr(method='spearman').iloc[0, 1], 3))
def ind_group(col, k, fmt):
    """每月把 31 个行业按 col 排名分 k 档, 再映射到成分股."""
    S = V[['date', 'sw1', col]].dropna().drop_duplicates(['date', 'sw1']); r = S.groupby('date')[col].rank(pct=True, method='first'); b = np.minimum(np.ceil(r * k), k)
    S['g'] = [fmt(int(x)) for x in b]; return V[['date', 'sw1']].merge(S[['date', 'sw1', 'g']], on=['date', 'sw1'], how='left')['g'].values
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
for col, lab in (('ind_r1', '行业近 20 日'), ('ind_r3', '行业 3-1 月'), ('ind_r6', '行业 6-1 月'), ('ind_r12', '行业 12-1 月'), ('ind_r36', '行业 3 年')):
    g = ind_group(col, 5, lambda x: nm5[x]); V['g'] = g
    T = pd.concat([basketV(V['g'] == v, lab + " " + v) for v in nm5.values()], ignore_index=True)
    L.show(T, f"行业动量/反转: 按{lab}涨幅把 31 个行业分五档, 成分股之后的超额 (个点)", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
    hi = V['g'] == "5 最高"; lo = V['g'] == "1 最低"
    for h in (20, 250):
        UM = V.groupby('date')[f'fwd{h}'].mean(); d = ((V[hi].groupby('date')[f'fwd{h}'].mean() - UM) - (V[lo].groupby('date')[f'fwd{h}'].mean() - UM)).dropna()
        print(f"  {lab}: 行业最高档减最低档, 持 {h} 日: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, max(h // 20 - 1, 0)):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月")
lap("行业动量完成")
for col, lab in (('stk_r12', '个股 12-1 月总涨幅'), ('rel_r12', '个股相对所在行业 12-1 月'), ('ind_r12', '所在行业 12-1 月')):
    V['g'] = L.quint(V, col, 5, lambda x: nm5[x])
    T = pd.concat([basketV(V['g'] == v, lab + " " + v) for v in nm5.values()], ignore_index=True)
    L.show(T, f"把个股过去涨幅拆开: {lab} 五档, 之后的超额 (个点)", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
V['gA'] = L.quint(V, 'ind_r12', 3, lambda x: "行业动量" + "低中高"[x - 1]); V['gB'] = L.quint(V, 'rel_r12', 3, lambda x: "个股相对" + "低中高"[x - 1])
A3 = ["行业动量低", "行业动量中", "行业动量高"]; B3 = ["个股相对低", "个股相对中", "个股相对高"]
for h in (20, 60, 250):
    g, n = L.grid32(V, 'ind_r12', 'rel_r12', h, A3, B3, UM=UMU[h])
    print(f"\n  3x3 (行 = 所在行业 12-1 月动量三档, 列 = 个股相对行业 12-1 月三档): 持 {h} 日平均月度超额 (个点) / 股票-月\n" + g.round(2).to_string() + "\n" + n.to_string())
T = pd.concat([basketV((V['gA'] == "行业动量高") & (V['gB'] == "个股相对低"), "强行业里的滞涨股"), basketV((V['gA'] == "行业动量高") & (V['gB'] == "个股相对高"), "强行业里的强势股"),
               basketV((V['gA'] == "行业动量低") & (V['gB'] == "个股相对高"), "弱行业里的强势股"), basketV((V['gA'] == "行业动量低") & (V['gB'] == "个股相对低"), "弱行业里的滞涨股")], ignore_index=True)
L.show(T, "3x3 的四个角", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
F = L.fm(V, ['ex20', 'ex60', 'ex250'], ['stk_r12', 'ind_r12', 'lamt']); L.show_fm(F, "逐月秩回归 A: 远期超额的秩 ~ 秩(个股 12-1 总涨幅) + 秩(行业 12-1) + 秩(对数成交额)")
F = L.fm(V, ['ex20', 'ex60', 'ex250'], ['ind_r12', 'rel_r12', 'lamt']); L.show_fm(F, "逐月秩回归 B: 远期超额的秩 ~ 秩(行业 12-1) + 秩(个股相对行业 12-1) + 秩(对数成交额)")
F = L.fm(V, ['ex20', 'ex60', 'ex250'], ['ind_r6', 'rel_r6', 'lamt']); L.show_fm(F, "逐月秩回归 C: 同 B, 换成 6-1 月")
# ---------- 事后探索 (设计之外, 12-1 月口径看到"强行业里的滞涨股"为正之后才加; 结论只能当线索) ----------
print("\n" + "#" * 8 + " 事后探索 (设计外): '强行业里的滞涨股' 换形成期是否还在 / 按成交额拆开是不是冷门效应的翻版 " + "#" * 8)
for col_i, col_s, lab in (('ind_r6', 'rel_r6', '6-1 月'), ('ind_r3', 'rel_r3', '3-1 月')):
    gA = L.quint(V, col_i, 3, lambda x: "行业动量" + "低中高"[x - 1]); gB = L.quint(V, col_s, 3, lambda x: "个股相对" + "低中高"[x - 1])
    T = pd.concat([basketV((gA == "行业动量高") & (gB == "个股相对低"), lab + ": 强行业里的滞涨股"), basketV((gA == "行业动量高") & (gB == "个股相对高"), lab + ": 强行业里的强势股"),
                   basketV((gA == "行业动量低") & (gB == "个股相对高"), lab + ": 弱行业里的强势股"), basketV((gA == "行业动量低") & (gB == "个股相对低"), lab + ": 弱行业里的滞涨股")], ignore_index=True)
    L.show(T, "换形成期 (" + lab + "): 3x3 的四个角", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
corner = (V['gA'] == "行业动量高") & (V['gB'] == "个股相对低")
gT = L.quint(V, 'amt20', 3, lambda x: "成交额" + "低中高"[x - 1])
T = pd.concat([basketV(corner & (gT == "成交额" + x), "强行业滞涨股 & " + "成交额" + x) for x in "低中高"] + [basketV(gT == "成交额低", "对照: 全市场成交额低")], ignore_index=True)
L.show(T, "12-1 月口径: '强行业里的滞涨股' 按成交额三档拆开 (对照 = 全市场成交额最低三档)", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
print("  '强行业里的滞涨股' 里成交额三档的构成:", (gT[corner].value_counts(normalize=True) * 100).round(1).to_dict())
gS = L.quint(V, 'ret20', 3, lambda x: "近20日" + "弱中强"[x - 1])
T = pd.concat([basketV(corner & (gS == "近20日" + x), "强行业滞涨股 & 近20日" + x) for x in "弱中强"], ignore_index=True)
L.show(T, "同上, 按最近 20 日涨跌三档拆开", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
cold = L.quint(V, 'amt20', 5, lambda x: nm5[x]) == "1 最低"; gi = L.quint(V, 'ind_r12', 3, lambda x: "低中高"[x - 1])
T = pd.concat([basketV(cold & (gi == x), "冷门 20% 里, 所在行业 12-1 月动量" + x) for x in "低中高"] + [basketV(cold, "对照: 全部冷门 20%")], ignore_index=True)
L.show(T, "事后探索: 冷门篮子 (成交额最低 20%) 内部, 按所在行业 12-1 月动量三档拆开 (超额仍相对全宇宙)", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
Z = V[cold.values]; Zg = gi[cold.values].values; UM = {h: V.groupby('date')[f'fwd{h}'].mean() for h in (20, 60, 250)}
for h in (20, 60, 250):
    a = (Z[Zg == "高"].groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna(); b = (Z[Zg == "低"].groupby('date')[f'fwd{h}'].mean() - UM[h]).dropna(); d = (a - b).dropna()
    print(f"  冷门篮子里 行业动量高 减 低, 持 {h} 日: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, max(h // 20 - 1, 0)):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月")
lap("ALL DONE"); print("EXIT=0")
