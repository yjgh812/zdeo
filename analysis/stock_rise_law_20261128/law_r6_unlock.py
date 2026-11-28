# -*- coding: utf-8 -*-
"""第六轮 D1 (2026-11-28, 设计见 reports/stock_rise_law_20261128/law_r6_design.md §2): 限售解禁.
 定位: 证伪档案 M2-UNLOCK-FILTER / 买入闸门 R19 已有结论 (解禁前跨越解禁日持有、比例越大跑输越多) —— 本脚本只做 (a) 不同口径的独立复现,
   (b) 档案没覆盖的两问: 解禁落地之后股票怎么走、不同解禁类型差多少. 只读 event_calendar.db / qfq 行情库 / 身份库 / 系统临时目录面板; 只打印.
 口径: 事件 = restricted_release_hist_em 同一代码同一日合并 (比例取最大值、类型取比例最大那条, 与 R19 的最坏情况一致); t0 = 解禁日, e = 该股第一个不早于 t0 的交易日的行号
   (停牌超过 10 个自然日才复牌的舍弃); 要求事件前至少 240 根行情. 各窗口收盘到收盘:
   事前 20 日 / 事前 5 日 / 解禁当日 / 事后 5、20、60 日 (从事前一日收盘起算) / 跨越解禁 (e-10 收盘到 e+10 收盘, 档案口径).
   超额 = 个股窗口收益 - 同期全体主板+创业板股票等权累计收益 (按该股实际交易日); 显著性: 按事件日等权的日度序列, Newey-West 滞后 = 窗口交易日数."""
import os, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
import law_r6_lib as L
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"; EVT = r"D:\zcodesj\event_calendar.db"
PRE = ('000', '001', '002', '003', '300', '301', '302', '600', '601', '603', '605')
# ---------- 行情与全市场等权日收益 ----------
ci = L.ro(IDENT); stocks = {str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")}; ci.close()
cq = L.ro(QFQ)
df = pd.read_sql("select code,date,close,volume from stock_daily_meta_qfq where date>='20150601' and length(code)=6 and substr(code,1,3) in %s" % str(PRE).replace("'", "'"), cq); cq.close()
df = df[df['code'].isin(stocks)]; df['date'] = pd.to_datetime(df['date'], format='%Y%m%d')
df = df[(df['volume'] > 0) & np.isfinite(df['close'])].sort_values(['code', 'date']).reset_index(drop=True)
cal = pd.DatetimeIndex(sorted(df['date'].unique())); N = len(cal)
df['cp'] = cal.searchsorted(df['date'].values)
df['r1'] = df.groupby('code')['close'].pct_change()
lm = np.log1p(df.groupby('cp')['r1'].mean().reindex(range(N)))          # 每个交易日 (位置 0..N-1) 的全市场等权对数收益
lms = lm.fillna(0.0).values; MCUM = np.r_[0.0, np.cumsum(lms)]          # MCUM[k] = 前 k 个交易日的累计; 位置 a..b (含) 的窗口 = MCUM[b+1]-MCUM[a]
def mkt_win(a, b): return np.exp(MCUM[b + 1] - MCUM[a]) - 1 if (a >= 0 and b + 1 <= N) else np.nan
lap(f"行情 {len(df):,} 行, {df['code'].nunique()} 个代码, 交易日 {N} 个 ({cal[0].date()} ~ {cal[-1].date()})")
# ---------- 事件 ----------
c = L.ro(EVT); R = pd.read_sql("select float_date, code, type, ratio, actual_mv from restricted_release_hist_em", c); c.close()
R['code'] = R['code'].astype(str).str.zfill(6); R['fd'] = pd.to_datetime(R['float_date']); n_raw = len(R)
R = R[R['ratio'].notna() & (R['ratio'] > 0) & R['code'].str[:3].isin(PRE) & R['code'].isin(stocks)]
R = R.sort_values(['code', 'fd', 'ratio']).drop_duplicates(['code', 'fd'], keep='last').reset_index(drop=True)
tp = R['type'].astype(str)
R['grp'] = np.select([tp.str.contains('定向增发'), tp.str.contains('股权激励'), tp.str.contains('首发')], ['定向增发机构配售', '股权激励', '首发类'], '其他')
R['rg'] = pd.cut(R['ratio'], [0, 0.01, 0.03, 0.10, 0.30, 1e9], right=False, labels=['<1%', '1%~3%', '3%~10%', '10%~30%', '>=30%'])
rows = []; G = {k: (g['date'].values, g['cp'].values, g['close'].to_numpy(float)) for k, g in df.groupby('code', sort=False)}
n_far = n_short = 0
for r in R.itertuples():
    g = G.get(r.code)
    if g is None: continue
    d, cp, cl = g; n = len(cl); e = int(np.searchsorted(d, np.datetime64(r.fd)))
    if e >= n: continue
    if (d[e] - np.datetime64(r.fd)).astype('timedelta64[D]').astype(int) > 10: n_far += 1; continue
    if e < 240 or e + 1 >= n: n_short += 1; continue
    def w(k_a, k_b):                                                                                       # 行号窗口 [e+k_a, e+k_b] 的个股与市场收益
        a, b = e + k_a, e + k_b
        if a < 0 or b >= n: return np.nan, np.nan
        return cl[b] / cl[a] - 1, mkt_win(cp[a], cp[b])
    rec = {'code': r.code, 'fd': r.fd, 'ce': cp[e], 'ratio': r.ratio, 'grp': r.grp, 'rg': r.rg, 'px': cl[e - 1], 'y': pd.Timestamp(r.fd).year}
    for nm, ka, kb in (('pre20', -21, -1), ('pre5', -6, -1), ('d0', -1, 0), ('post5', -1, 5), ('post20', -1, 20), ('post60', -1, 60), ('cross', -10, 10)):
        s, m = w(ka, kb); rec[nm] = s - m
    rows.append(rec)
E = pd.DataFrame(rows)
print(f"解禁表 {n_raw:,} 行 -> 主板+创业板且比例>0、同代码同日合并后 {len(R):,} 个事件 -> 行情足够 (事件前 >=240 根、当天前后有行情) 的 {len(E):,} 个 (舍弃: 复牌晚于解禁日 10 天以上 {n_far}, 行情不足 {n_short}); {E['fd'].min().date()} ~ {E['fd'].max().date()}")
print("按年事件数:", E.groupby('y').size().to_dict())
WIN = (('pre20', 20), ('pre5', 5), ('d0', 1), ('post5', 5), ('post20', 20), ('post60', 60), ('cross', 20))
def table(mask, title):
    z = E[mask.fillna(True).values if hasattr(mask, 'fillna') else mask]
    out = []
    for per, lo, hi in (('全样本', None, None), ('~2020', None, pd.Timestamp('2020-12-31')), ('2021起', pd.Timestamp('2020-12-31'), None)):
        zz = z[z['fd'] > lo] if lo is not None else z
        if hi is not None: zz = zz[zz['fd'] <= hi]
        rec = {'期间': per, '事件数': len(zz), '事件日数': zz['ce'].nunique()}
        for nm, lag in WIN:
            x = zz[['ce', nm]].dropna(); by = x.groupby('ce')[nm].mean()
            rec[nm] = by.mean() * 100; rec[nm + ' t'] = L.nw_t(by.values, lag)
        out.append(rec)
    print("\n" + "=" * 6 + " " + title + " " + "=" * 6)
    T = pd.DataFrame(out).set_index('期间')
    for nm, _ in WIN:
        print(f"  {nm:7s} 按事件日等权超额% / t: " + " | ".join(f"{p}: {T.loc[p, nm]:+.2f} ({T.loc[p, nm + ' t']:+.1f})" for p in T.index))
    print("  事件数 / 事件日数: " + " | ".join(f"{p}: {int(T.loc[p, '事件数']):,} / {int(T.loc[p, '事件日数']):,}" for p in T.index))
table(pd.Series(True, index=E.index), "全部解禁事件")
for k in ['<1%', '1%~3%', '3%~10%', '10%~30%', '>=30%']:
    table(E['rg'] == k, "解禁比例 " + k)
for k in ['定向增发机构配售', '股权激励', '首发类', '其他']:
    table(E['grp'] == k, "类型: " + k)
table(E['px'] <= 30, "只看 30 元以下 (解禁前一日收盘)")
table((E['px'] <= 30) & (E['ratio'] >= 0.03), "只看 30 元以下 且 比例 >=3% (闸门 R19 的拦截范围)")
# ---------- 复现档案: 比例五分位 (年内分位) 的"跨越解禁"超额 ----------
E['q5'] = E.groupby('y')['ratio'].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1)
print("\n" + "=" * 6 + " 复现档案口径: 解禁比例按年分五档 (1 最低 ~ 5 最高), 各窗口按事件日等权超额% (括号内 t)" + "=" * 6)
for per, lo, hi in (('全样本', None, None), ('~2020', None, pd.Timestamp('2020-12-31')), ('2021起', pd.Timestamp('2020-12-31'), None)):
    zz = E[E['fd'] > lo] if lo is not None else E
    if hi is not None: zz = zz[zz['fd'] <= hi]
    for nm, lag in (('cross', 20), ('post20', 20), ('post60', 60)):
        x = zz[['ce', 'q5', nm]].dropna(); by = x.groupby(['q5', 'ce'])[nm].mean().unstack('q5')
        line = " | ".join(f"Q{int(q)} {by[q].mean() * 100:+.2f}" for q in by.columns)
        d = (by[by.columns[-1]] - by[by.columns[0]]).dropna()
        print(f"  {per} {nm:6s}: {line} | Q5-Q1 {d.mean() * 100:+.2f} (t {L.nw_t(d.values, lag):+.1f}, {len(d)} 个事件日)")
lap("事件研究完成")
# ---------- 月末面板: 即将解禁 / 刚落地 ----------
U = L.load_universe()
U['k'] = cal.searchsorted(U['date'].values)
E2 = R.assign(ce=cal.searchsorted(R['fd'].values))[['code', 'ce', 'ratio']]
Mg = U[['code']].reset_index().merge(E2, on='code', how='inner'); Mg['w'] = Mg['ce'] - U.loc[Mg['index'], 'k'].values
def tag(mask_fn):
    idx = Mg[mask_fn(Mg)]['index'].unique(); s = pd.Series(False, index=U.index); s.loc[idx] = True; return s
big_up = tag(lambda m: (m['w'] > 0) & (m['w'] <= 20) & (m['ratio'] >= 0.03))
small_up = tag(lambda m: (m['w'] > 0) & (m['w'] <= 20) & (m['ratio'] >= 0.01) & (m['ratio'] < 0.03)) & ~big_up
big_past = tag(lambda m: (m['w'] < 0) & (m['w'] >= -20) & (m['ratio'] >= 0.03)) & ~big_up
big_past60 = tag(lambda m: (m['w'] < 0) & (m['w'] >= -60) & (m['ratio'] >= 0.03)) & ~tag(lambda m: (m['w'] > 0) & (m['w'] <= 60) & (m['ratio'] >= 0.03))
none_any = ~(tag(lambda m: (m['w'].abs() <= 60) & (m['ratio'] >= 0.01)))
print(f"\n面板 {len(U):,} 股票-月: 未来 20 个交易日内有解禁且比例>=3% {int(big_up.sum()):,} 股票-月; 比例 1%~3% {int(small_up.sum()):,}; 过去 20 个交易日内刚落地且比例>=3% {int(big_past.sum()):,}; 过去 60 个交易日内落地且比例>=3%、未来 60 个交易日内无 >=3% 解禁 {int(big_past60.sum()):,}; 前后 60 个交易日内都没有 >=1% 解禁 {int(none_any.sum()):,}")
T = pd.concat([L.basket(U, big_up, "未来20日内解禁>=3%"), L.basket(U, small_up, "未来20日内解禁1%~3%"), L.basket(U, big_past, "过去20日内落地>=3%"),
               L.basket(U, big_past60, "过去60日内落地>=3%且未来60日无"), L.basket(U, none_any, "前后60日均无解禁(对照)")], ignore_index=True)
L.show(T, "月末面板: 按解禁时间表分组, 之后 20/60/120/250 日超额 (个点; 档案结论的面板口径复现 + 落地之后)", hs=(20, 60, 120, 250), cols=('月均超额', '校正t', '个股胜率%'))
U30 = L.load_universe(price_cap=30); U30['k'] = cal.searchsorted(U30['date'].values)
Mg = U30[['code']].reset_index().merge(E2, on='code', how='inner'); Mg['w'] = Mg['ce'] - U30.loc[Mg['index'], 'k'].values
def tag30(mask_fn):
    idx = Mg[mask_fn(Mg)]['index'].unique(); s = pd.Series(False, index=U30.index); s.loc[idx] = True; return s
b_up30 = tag30(lambda m: (m['w'] > 0) & (m['w'] <= 20) & (m['ratio'] >= 0.03)); b_past30 = tag30(lambda m: (m['w'] < 0) & (m['w'] >= -20) & (m['ratio'] >= 0.03)) & ~b_up30
T = pd.concat([L.basket(U30, b_up30, "未来20日内解禁>=3%"), L.basket(U30, b_past30, "过去20日内落地>=3%")], ignore_index=True)
L.show(T, "同上, 只看 30 元以下的股票", hs=(20, 60, 120), cols=('月均超额', '校正t'))
lap("ALL DONE"); print("EXIT=0")
