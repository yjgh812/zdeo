# -*- coding: utf-8 -*-
"""第六轮 D2 (2026-11-28, 设计见 reports/stock_rise_law_20261128/law_r6_design.md §3): 盈利意外 (SUE) 与应计.
 定位: 单维度、无止损的描述统计. 证伪档案 PEAD-PREG 判死的是"业绩预增 + T+1 开盘买入 + -8% 止损 + 持 20 日"这套实现, 明文不判死漂移方向本身.
   只读 factor_pit.db (带可见日的季报每股收益) / dragon_quant.db sue_oacc / 系统临时目录面板; 只打印.
 SUE 自己算: 由累计每股收益差出单季值 -> 季节差 (本季 - 去年同季) / 过去 8 个季度季节差的标准差 (至少 4 个) -> 截到 ±10; 可见日 = 所用季报的 pit_avail_date;
   月末信号日向后匹配, 200 天内有效; 同一可见日有两条记录 (年报与一季报) 时取报告期最新的一条. 应计用项目现成的 oacc_proxy (快照日向后匹配, 200 天内有效; 代码不足 6 位的行丢弃)."""
import os, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
import law_r6_lib as L
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
PIT = r"D:\zcodesj\factor_pit.db"; DQ = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
U = L.load_universe(); U['lamt'] = np.log(U['amt20'].clip(lower=1))
# ---------- SUE ----------
c = L.ro(PIT)
A = pd.read_sql("select code, report_date, pit_avail_date, eps from stock_factors_fundamental_pit_v2 where report_date>='20120331' and eps is not null and pit_avail_date is not null", c); c.close()
A['code'] = A['code'].astype(str).str.zfill(6); A['pa'] = pd.to_datetime(A['pit_avail_date'].astype(str), format='%Y%m%d', errors='coerce'); A = A.dropna(subset=['pa'])
A['rd'] = pd.to_datetime(A['report_date'].astype(str), format='%Y%m%d', errors='coerce'); A['y'] = A['rd'].dt.year; A['q'] = A['rd'].dt.month // 3
A = A[A['q'].isin([1, 2, 3, 4])].sort_values(['pa', 'code', 'rd']).drop_duplicates(['code', 'rd'], keep='last')
E = A.pivot(index=['code', 'y'], columns='q', values='eps').rename(columns={1: 'c1', 2: 'c2', 3: 'c3', 4: 'c4'})
PA = A.pivot(index=['code', 'y'], columns='q', values='pa').rename(columns={1: 'p1', 2: 'p2', 3: 'p3', 4: 'p4'})
cum_share = ((E['c4'].abs() >= E['c2'].abs() * 0.98) & (E['c2'].abs() >= E['c1'].abs() * 0.98))[E['c4'].notna() & E['c2'].notna() & E['c1'].notna()].mean()
print(f"PIT 季报 {len(A):,} 条 ({A['rd'].min().date()} ~ {A['rd'].max().date()}), 可见日 - 报告期 天数中位 {int((A['pa'] - A['rd']).dt.days.median())}; 年报 |每股收益| >= 中报 >= 一季报 的占比 {cum_share * 100:.1f}% -> 按{'累计' if cum_share > 0.6 else '单季'}口径差分")
S = pd.DataFrame({'sq': pd.concat([E['c1'], E['c2'] - E['c1'], E['c3'] - E['c2'], E['c4'] - E['c3']]), 'pa': pd.concat([PA['p1'], PA['p2'], PA['p3'], PA['p4']])})
S = S.reset_index(); S['q'] = [1] * len(E) + [2] * len(E) + [3] * len(E) + [4] * len(E); S['t'] = S['y'] * 4 + S['q']
S = S.dropna(subset=['sq', 'pa']).sort_values(['code', 't']).reset_index(drop=True)
S['t4'] = S.groupby('code')['t'].shift(4); S['sq4'] = S.groupby('code')['sq'].shift(4)
S['dq'] = np.where(S['t'] - S['t4'] == 4, S['sq'] - S['sq4'], np.nan)
S['sd'] = S.groupby('code')['dq'].transform(lambda s: s.rolling(8, min_periods=4).std())
S['sue'] = (S['dq'] / S['sd']).clip(-10, 10); S = S.dropna(subset=['sue']).sort_values(['pa', 't'])
# ^ 同一可见日有两条记录 (4 月 30 日: 年报与一季报) 时取报告期最新的一条 (一季报): merge_asof 取满足条件的最后一行, 所以必须把 t 显式写成次关键字 ——
#   单关键字排序不是稳定排序, 谁排到最后是随机的 (2026-11-29 独立校验员复现不出本脚本数字, 追查后发现就是这个原因; 两种取法结果差别很大, 见 law_r6_sue_diag.py)
print(f"单季每股收益序列 -> 可算 SUE 的季度记录 {len(S):,} 条 ({S['t'].min() // 4} 年 ~ {S['t'].max() // 4} 年第 {S['t'].max() % 4} 季), 涉及 {S['code'].nunique()} 只; SUE 分位 {S['sue'].quantile([.1, .25, .5, .75, .9]).round(2).to_dict()}")
key = U[['code', 'date']].reset_index().sort_values('date')
mm = pd.merge_asof(key, S[['code', 'pa', 'sue', 'q']], left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=200))
U['sue'] = mm.set_index('index')['sue'].reindex(U.index).values; U['sue_pa'] = mm.set_index('index')['pa'].reindex(U.index).values; U['sue_q'] = mm.set_index('index')['q'].reindex(U.index).values
U['sue_age'] = (U['date'] - U['sue_pa']).dt.days / 30.44
# ---------- 应计与项目的 sue (快照日) ----------
c = L.ro(DQ); O = pd.read_sql("select code, trade_date, oacc_proxy, sue from sue_oacc where trade_date>='20160101'", c); c.close()
O['code'] = O['code'].astype(str); n_short = int((O['code'].str.len() != 6).sum()); O = O[O['code'].str.len() == 6].copy()
# ^ 表里有一部分行的代码只有 4 位 (如 '0802', 只有应计值、没有 SUE): 它们与补零后的同号 6 位代码在同一天都有记录, 而且数值几乎都不同 (1,743 对里 1,736 对不同), 是别的股票,
#   疑似少了前缀的创业板代码、无法确证是哪一只. 第一版把它们补零成 000 开头, 等于把别的股票的应计值安到同号的深市股票上, 同日两行并存时取哪一行还是随机的
#   (2026-11-29 独立校验员发现; 主 agent 核实见 law_r6_postcheck.py). 现在一律丢弃.
O['snap'] = pd.to_datetime(O['trade_date'].astype(str), format='%Y%m%d', errors='coerce'); O = O.dropna(subset=['snap']).sort_values(['snap', 'code'])
print(f"项目 sue_oacc 快照 {O['snap'].nunique()} 个 ({O['snap'].min().date()} ~ {O['snap'].max().date()}), 每年 {O.assign(y=O['snap'].dt.year).groupby('y')['snap'].nunique().to_dict()}; 代码不足 6 位而丢弃 {n_short:,} 行")
mm = pd.merge_asof(key, O[['code', 'snap', 'oacc_proxy', 'sue']].rename(columns={'sue': 'sue_proj'}).sort_values(['snap', 'code']), left_on='date', right_on='snap', by='code', direction='backward', tolerance=pd.Timedelta(days=200))
U['oacc'] = mm.set_index('index')['oacc_proxy'].reindex(U.index).values; U['sue_proj'] = mm.set_index('index')['sue_proj'].reindex(U.index).values
print(f"面板 {len(U):,} 股票-月: 能取到自算 SUE 的 {int(U['sue'].notna().sum()):,} ({U['sue'].notna().mean() * 100:.1f}%), 项目 SUE 的 {int(U['sue_proj'].notna().sum()):,}, 应计的 {int(U['oacc'].notna().sum()):,}; 自算与项目 SUE 的秩相关 {U[['sue', 'sue_proj']].dropna().corr(method='spearman').iloc[0, 1]:.3f} (同月同股)")
# ---------- SUE 五档 ----------
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
U['SUE档'] = L.quint(U, 'sue', 5, lambda x: nm5[x])
T = pd.concat([L.basket(U, U['SUE档'] == k, "SUE " + k) for k in nm5.values()], ignore_index=True)
L.show(T, "标准化盈利意外 SUE (信号日前已可见的最近一季) 五档: 之后 20/60/120/250 日超额 (个点)", cols=('月均超额', '校正t', '月度胜率%', '个股胜率%'))
hi = U['SUE档'] == "5 最高"; lo = U['SUE档'] == "1 最低"
for h in (20, 60, 120):
    UM = U.groupby('date')[f'fwd{h}'].mean(); a = U[hi].groupby('date')[f'fwd{h}'].mean() - UM; b = U[lo].groupby('date')[f'fwd{h}'].mean() - UM; d = (a - b).dropna()
    print(f"  SUE 最高档减最低档 持 {h} 日: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, max(h // 20 - 1, 0)):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月; 逐年月均(个点): " + " ".join(f"{y}:{v:+.2f}" for y, v in (d.groupby(d.index.year).mean() * 100).round(2).items()))
U['新鲜度'] = np.where(U['sue'].isna(), None, np.where(U['sue_age'] <= 2.5, '新鲜(可见后0~2个月)', '陈旧(3个月以上)'))
fr = U['新鲜度'] == '新鲜(可见后0~2个月)'; hi_f = hi & fr; lo_f = fr & lo
for per, lo_, hi_ in (('全样本', None, None), ('2017~2020', None, pd.Timestamp('2020-12-31')), ('2021起', pd.Timestamp('2020-12-31'), None)):
    z = U[fr]; z = z[z['date'] > lo_] if lo_ is not None else z
    if hi_ is not None: z = z[z['date'] <= hi_]
    a = (z[z['SUE档'] == "5 最高"].groupby('date')['fwd60'].mean() - z.groupby('date')['fwd60'].mean()); b = (z[z['SUE档'] == "1 最低"].groupby('date')['fwd60'].mean() - z.groupby('date')['fwd60'].mean()); d = (a - b).dropna()
    print(f"  只看新鲜 (可见后 0~2 个月): SUE 最高档减最低档 持 60 日, {per}: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, 2):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月; 逐年(个点): " + " ".join(f"{y}:{v:+.2f}" for y, v in (d.groupby(d.index.year).mean() * 100).round(2).items()))
U['新鲜度'] = np.where(U['sue'].isna(), None, np.where(U['sue_age'] <= 2.5, '新鲜(可见后0~2个月)', '陈旧(3个月以上)'))
# ---------- 敏感性: 同一可见日改取报告期最早的一条 (年报) ----------
S2 = S.sort_values(['pa', 't'], ascending=[True, False]); mm2 = pd.merge_asof(key, S2[['code', 'pa', 'sue', 'q']], left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=200))
Ub = U.copy(); Ub['sue'] = mm2.set_index('index')['sue'].reindex(U.index).values; Ub['sue_pa'] = mm2.set_index('index')['pa'].reindex(U.index).values; Ub['sue_age'] = (Ub['date'] - Ub['sue_pa']).dt.days / 30.44
Ub['SUE档'] = L.quint(Ub, 'sue', 5, lambda x: nm5[x]); frb = Ub['sue_age'] <= 2.5
for per, lo_, hi_ in (('全样本', None, None), ('2017~2020', None, pd.Timestamp('2020-12-31')), ('2021起', pd.Timestamp('2020-12-31'), None)):
    z = Ub[frb]; z = z[z['date'] > lo_] if lo_ is not None else z
    if hi_ is not None: z = z[z['date'] <= hi_]
    d = (z[z['SUE档'] == "5 最高"].groupby('date')['fwd60'].mean() - z[z['SUE档'] == "1 最低"].groupby('date')['fwd60'].mean()).dropna()
    print(f"  敏感性 (同可见日改取年报): 新鲜 SUE 最高档减最低档 持 60 日, {per}: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, 2):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月")
q60 = [f"{(Ub[Ub['SUE档'] == nm5[k]].groupby('date')['fwd60'].mean() - U.groupby('date')['fwd60'].mean()).dropna().mean() * 100:+.2f}" for k in range(1, 6)]
print("  敏感性 (同可见日改取年报): SUE 五档持 60 日月均超额 (个点): " + " / ".join(q60))
T = pd.concat([L.basket(U, (U['SUE档'] == "5 最高") & (U['新鲜度'] == f), "SUE 最高-" + f) for f in ('新鲜(可见后0~2个月)', '陈旧(3个月以上)')] +
              [L.basket(U, (U['SUE档'] == "1 最低") & (U['新鲜度'] == f), "SUE 最低-" + f) for f in ('新鲜(可见后0~2个月)', '陈旧(3个月以上)')], ignore_index=True)
L.show(T, "按新鲜度拆开: SUE 最高档 / 最低档", cols=('月均超额', '校正t', '月度胜率%'))
U30 = U[U['close'] <= 30].copy()
for h in L.HS: U30[f'ex{h}'] = U30[f'fwd{h}'] - U30.groupby('date')[f'fwd{h}'].transform('mean')
U30['SUE档'] = L.quint(U30, 'sue', 5, lambda x: nm5[x])
T = pd.concat([L.basket(U30, U30['SUE档'] == k, "SUE " + k) for k in nm5.values()], ignore_index=True)
L.show(T, "同上, 只看 30 元以下的股票", hs=(20, 60, 120), cols=('月均超额', '校正t', '月度胜率%'))
# ---------- 应计五档 ----------
U['应计档'] = L.quint(U, 'oacc', 5, lambda x: nm5[x])
T = pd.concat([L.basket(U, U['应计档'] == k, "应计 " + k) for k in nm5.values()], ignore_index=True)
L.show(T, "应计代理 oacc_proxy (项目现成指标, 快照日向后匹配) 五档: 之后 20/60/120/250 日超额 (个点)", cols=('月均超额', '校正t', '月度胜率%'))
print("  应计各档的切点中位数:", U.groupby('date')['oacc'].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(2).to_dict())
# ---------- 秩回归 ----------
F = L.fm(U, ['ex20', 'ex60', 'ex120', 'ex250'], ['sue', 'lamt']); L.show_fm(F, "逐月横截面秩回归: 远期超额的秩 ~ 秩(SUE) + 秩(对数 20 日成交额)")
F = L.fm(U.assign(**{'oacc_x': U['oacc']}), ['ex20', 'ex60', 'ex120', 'ex250'], ['oacc_x', 'lamt']); L.show_fm(F, "逐月横截面秩回归: 远期超额的秩 ~ 秩(应计) + 秩(对数 20 日成交额)")
F = L.fm(U.dropna(subset=['sue', 'oacc']), ['ex20', 'ex60', 'ex120'], ['sue', 'oacc', 'lamt']); L.show_fm(F, "逐月横截面秩回归: 远期超额的秩 ~ 秩(SUE) + 秩(应计) + 秩(对数 20 日成交额)")
lap("ALL DONE"); print("EXIT=0")
