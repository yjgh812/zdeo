# -*- coding: utf-8 -*-
"""分时维度·检验 (2026-11-28): 用 2026 年的日内特征做两项检验. 只读 qfq 行情库 / 身份表 / 逐日 ST 源与系统临时目录的日内特征 parquet; 只打印.
 样本只有 2026-01 起约 10 个半月 (全市场 5 分钟线只有这段), 结论只能算线索, 不能当长期规律.
 三类剔除 (2026-11-28 独立校验后逐项查明):
  ①分钟线库不可信的交易日: 该库有 6 个交易日的行是错的 —— 07-14、07-23、07-27 全部股票, 07-03 沪市股票, 07-08 深市与创业板股票, 每根线被写成了"当天 + 次一交易日"的叠加
    (开盘取当天、收盘取后者、最高取两者较高、最低取两者较低、成交量相加); 01-07 是"累积桶" (当天 + 之后 110 个交易日全市场的行情都累加进了这一天); 09-28 的少量代码同样是错的数据.
    对账脚本 law_minute_audit.py 用逐日行情库逐只核对. 本脚本按"分钟线成交量 / 日线成交量 > 1.15 的股票占比 > 5%"自动识别, 整天剔除 (07-03、07-08 另半边交易所其实是干净的,
    整天剔除偏保守); 其次一交易日的开盘跳空与当日涨跌幅改用前复权日线计算 (分钟线的昨收已被污染);
  ②数据几乎空白的交易日 (代码数 < 1500: 01-05、01-06、01-08、01-09、09-28);
  ③分钟线与日线对不上的股票-日: (a) 前复权收盘的日变动 / 分钟线收盘的日变动 偏离 1 超过 0.5% —— 分钟线不复权, 绝大多数是除权除息日 (当天的开盘会被当成"低开");
    (b) 分钟线成交量合计 / 日线成交量 偏离 1 超过 15% —— 主要是个股级污染: 2026-01-12 ~ 08-06 有 115 个交易日, 固定 37~45 只深市 000 开头股票的分钟线被同编号的上证指数行情替换
    (校验员查明; 写入脚本里"沪市 000 开头指数与深市同号股票互相覆盖"的缺陷, 2026-10-13 已修, 历史数据未重建).
 ST: 当日在逐日 ST 源里是 ST 的剔除; 该源 2026-08-18 之前不覆盖创业板 300344及更大的与全部 301 开头的代码 (样本里 969 只), 这一段 (逐日源当天没有记录时) 才用身份表的 ST 快照兜底
    (2026-08-08 的静态标记; 校验员测得对应 8 只创业板 ST、约 1 千个股票-日); 有记录的日子一律以逐日源为准, 快照里已摘帽或后来才戴帽的不受影响.
 已知瑕疵: 2026-06-01 之前 5 分钟线的最高/最低价偶尔偏窄 (约 7% 的股票-日, 中位差 0.02 元, 校验员用 1 分钟线仲裁确认), 对"收在日内最高附近"约 1% 假阳性, 未处理.
 A. 日内事件研究: 事件在 T 日收盘可知, T+1 开盘买入 (T+1 必须是下一个交易日, 次日停牌的不算), 持 1 / 5 / 20 个交易日 (开盘到开盘; 持有期内停牌则顺延到复牌后),
    超额 = 个股 - 同日全体可买股票等权平均; 显著性用按日等权的日度序列 (Newey-West, 滞后 = 持有天数 + 1); 另按季度列出 5 日超额看稳定性,
    并列出剔除当日收盘涨停的股票之后的结果 (校验员提醒: 日内强势形态的负超额可能主要来自涨停股).
 B. 平滑日内特征的横截面秩相关: 每个特征取过去 20 个交易日均值 (含当日; 窗口同样跳过上述三类), 与之后 20 日超额做每日横截面秩相关 (Spearman), 报告日均秩相关、
    Newey-West t (滞后 19)、以及最高五分位减最低五分位的日均 20 日超额."""
import os, sqlite3, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"; BSD = r"D:\workbuddyspace\data\baostock\baostock_daily.db"
CYB20 = np.datetime64("2020-08-24")
def nw_t(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
def limit_thr(code, dates):
    p = code[:3]
    if p in ("300", "301", "302"): return np.where(dates >= CYB20, 0.20, 0.10)
    return np.full(len(dates), 0.10)
def evt_stats(sub, hs=(1, 5, 20)):
    r = {}
    for h in hs:
        lab = f'{h}天'; x = sub[f'ex{h}'].dropna(); byday = sub.loc[x.index].groupby('date')[f'ex{h}'].mean()
        r[f'{lab}按日超额%'] = byday.mean() * 100; r[f'{lab}按日t'] = nw_t(byday.values, h + 1)
    return r
D = pd.read_parquet(os.path.join(TMP, "law_intraday_daily.parquet"))
D = D[D['complete']].copy(); D['date'] = pd.to_datetime(D['date'].astype(str), format='%Y%m%d')
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
stocks = {str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")}
st_static = {str(r[0]).zfill(6) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock' and is_st='1'")}; ci.close()   # ST 快照, 只用于兜底
D = D[D['code'].isin(stocks)]
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
codes = sorted(D['code'].unique()); px = []
for k in range(0, len(codes), 400):
    ch = codes[k:k + 400]
    px.append(pd.read_sql("select code,date,open,close,volume from stock_daily_meta_qfq where date>='20251201' and code in (%s)" % ",".join("?" * len(ch)), cq, params=ch))
cq.close(); px = pd.concat(px, ignore_index=True); px['date'] = pd.to_datetime(px['date'], format='%Y%m%d'); px = px[px['volume'] > 0].sort_values(['code', 'date'])
cal = sorted(px['date'].unique())                                  # 全市场交易日历
nxt_day = {cal[i]: cal[i + 1] for i in range(len(cal) - 1)}; prv_day = {cal[i]: cal[i - 1] for i in range(1, len(cal))}
cb = sqlite3.connect("file:%s?mode=ro" % BSD, uri=True)
S = pd.read_sql("select code, date, isST from daily where date>='2026-01-01'", cb); cb.close(); S['date'] = pd.to_datetime(S['date']); S['code'] = S['code'].str.zfill(6)
rec_set = set(zip(S['code'], S['date'])); st_set = set(zip(S.loc[S['isST'] == 1, 'code'], S.loc[S['isST'] == 1, 'date']))     # 逐日 ST 源: 当天有记录的以它为准
daycnt = D.groupby('date')['code'].size()
blank = sorted(set(daycnt.index) - set(daycnt[daycnt >= 1500].index))                                         # ② 数据几乎空白的交易日
V = D[['code', 'date', 'vol']].merge(px[['code', 'date', 'volume']], on=['code', 'date'], how='inner')
shr = V[V['volume'] > 0].assign(b=lambda x: x['vol'] / x['volume'] > 1.15).groupby('date')['b'].mean()
bad = sorted(set(shr[shr > 0.05].index))                                                                     # ① 分钟线成交量是日线成交量的倍数 = 叠加数据
fmt = lambda xs: [pd.Timestamp(x).strftime('%m-%d') for x in sorted(xs)]
print(f"分钟线库不可信的交易日 (分钟线成交量 / 日线成交量 > 1.15 的股票占比 > 5%): {[(pd.Timestamp(x).strftime('%m-%d'), round(float(shr[x]) * 100, 1)) for x in bad if x in shr.index]}")
print(f"数据空白日 (代码数 < 1500): {fmt(blank)}")
good = set(daycnt[daycnt >= 1500].index) - set(bad)
rows = []; adj_set = set(); fix = {}; n_adj_close = n_adj_vol = 0                               # adj_set = 分钟线与日线对不上; fix = 昨收被污染、跳空改用日线的股票-日
Dg = {c: g for c, g in D.groupby('code', sort=False)}
for code, g in px.groupby('code', sort=False):
    s = Dg.get(code)
    if s is None: continue
    dd = g['date'].values; o = g['open'].to_numpy(float); c = g['close'].to_numpy(float); v = g['volume'].to_numpy(float); n = len(c); th = limit_thr(code, dd)
    pos = {x: i for i, x in enumerate(dd)}; rawc = dict(zip(s['date'].values, s['close'].to_numpy(float)))
    for r in s.itertuples():
        i = pos.get(np.datetime64(r.date))
        if i is None or i < 1 or r.date not in good: continue
        pdv = prv_day.get(r.date); rc_prev = rawc.get(dd[i - 1])
        vr = r.vol / v[i] if (v[i] > 0 and r.vol > 0) else np.nan
        if not (0.85 <= vr <= 1.15):                                                           # ③(b) 分钟线成交量合计 / 日线成交量 偏离 1 超过 15%
            adj_set.add((code, r.date)); n_adj_vol += 1; continue
        if pdv in bad and dd[i - 1] == pdv:                                      # 前一交易日 (本股上一个有成交的日子) 的分钟线被污染: 跳空与当日涨跌幅取前复权日线
            gap, dr = o[i] / c[i - 1] - 1, c[i] / c[i - 1] - 1; fix[(code, r.date)] = (gap, dr)
        else:
            if not (rc_prev and rc_prev > 0 and r.close > 0 and c[i - 1] > 0): continue              # 分钟线没有可用的昨收
            if abs((c[i] / c[i - 1]) / (r.close / rc_prev) - 1) > 0.005:                           # ③(a) 前复权收盘的日变动 / 分钟线收盘的日变动 偏离 1 超过 0.5%
                adj_set.add((code, r.date)); n_adj_close += 1; continue
            gap, dr = r.gap, r.day_ret
        if i + 1 >= n or dd[i + 1] != nxt_day[r.date]: continue                     # T+1 不是下一个交易日 (次日停牌或样本末尾)
        buyable = o[i + 1] / c[i] - 1 < th[i + 1] - 0.003                          # T+1 一字涨停买不到
        is_st = (code, r.date) in st_set or ((code, r.date) not in rec_set and code in st_static)      # 逐日源当天没有记录时才用身份表快照兜底
        if is_st or c[i] > 30: continue                                                 # 当日 ST / 收盘价超 30 元 (项目铁律)
        row = {'code': code, 'date': r.date, 'buyable': buyable, 'px': c[i], 'gap': gap, 'day_ret': dr, 'lu': bool(c[i] / c[i - 1] - 1 >= th[i] - 0.003)}
        for h in (1, 5, 20):
            row[f'f{h}'] = o[i + 1 + h] / o[i + 1] - 1 if i + 1 + h < n else np.nan
        for f in ('open30', 'am', 'pm_open', 'tail30', 'clv', 'tail_vs', 'open_vs', 'am_vs', 'rv', 'high', 'low'):
            row[f] = getattr(r, f)
        rows.append(row)
X = pd.DataFrame(rows)
print(f"剔除: 分钟线收盘与日线对不上 (以除权除息日为主) {n_adj_close:,} 个股票-日; 分钟线成交量与日线对不上 (以同编号指数行情混入为主) {n_adj_vol:,} 个股票-日; 前一交易日分钟线被污染、跳空改用日线计算 {len(fix):,} 个股票-日")
lap(f"股票-日 {len(X):,} 行, {X['date'].nunique()} 个交易日 {X['date'].min().date()} ~ {X['date'].max().date()}")
X = X[X['buyable']].copy()
X['amp'] = (X['high'] - X['low']) / (X['px'] / (1 + X['day_ret'].fillna(0)))
for h in (1, 5, 20):
    X[f'ex{h}'] = X[f'f{h}'] - X.groupby('date')[f'f{h}'].transform('mean')
EV = {
    '尾盘拉升 (尾盘半小时 >= +2%)': X['tail30'] >= 0.02,
    '尾盘拉升且全天平淡 (尾盘半小时 >= +1.5%, 全天涨跌在 ±3% 内)': (X['tail30'] >= 0.015) & (X['day_ret'].between(-0.03, 0.03)),
    '尾盘砸盘 (尾盘半小时 <= -2%)': X['tail30'] <= -0.02,
    '高开低走 (跳空 >= +2%, 收在日内下方 20%)': (X['gap'] >= 0.02) & (X['clv'] <= 0.2),
    '低开高走 (跳空 <= -2%, 收在日内上方 80%)': (X['gap'] <= -0.02) & (X['clv'] >= 0.8),
    '开盘半小时涨 >= 3%': X['open30'] >= 0.03,
    '尾盘放量 (尾盘半小时成交占比当日前 10%)': X['tail_vs'] >= X.groupby('date')['tail_vs'].transform(lambda s: s.quantile(0.9)),
    '尾盘缩量 (尾盘半小时成交占比当日后 10%)': X['tail_vs'] <= X.groupby('date')['tail_vs'].transform(lambda s: s.quantile(0.1)),
    '收在日内最高附近 (位置 >= 0.95)': X['clv'] >= 0.95,
    '收在日内最低附近 (位置 <= 0.05)': X['clv'] <= 0.05,
    '日内振幅 >= 8%': X['amp'] >= 0.08,
}
print("\nA. 日内事件研究: T 日收盘确认, T+1 开盘买入 (买不到的与 ST、30 元以上已剔除). 超额% = 个股 - 同日全体可买股票等权平均; t = 按日等权序列的 Newey-West t.")
out = []
for nm, m in EV.items():
    sub = X[m.fillna(False)]; r = {'事件': nm, '笔数': len(sub), '天数': sub['date'].nunique()}
    for h, lab in ((1, '1天'), (5, '5天'), (20, '20天')):
        x = sub[f'ex{h}'].dropna(); byday = sub.loc[x.index].groupby('date')[f'ex{h}'].mean()
        r[f'{lab}涨幅%'] = sub.loc[x.index, f'f{h}'].mean() * 100; r[f'{lab}超额%'] = x.mean() * 100; r[f'{lab}胜率%'] = (x > 0).mean() * 100
        r[f'{lab}按日超额%'] = byday.mean() * 100; r[f'{lab}按日t'] = nw_t(byday.values, h + 1)
    out.append(r)
T = pd.DataFrame(out); print(T.round(2).set_index('事件').to_string())
print("\n   按季度的 5 日按日超额% (个点):")
X['q'] = X['date'].dt.to_period('Q').astype(str)
qs = []
for nm, m in EV.items():
    sub = X[m.fillna(False)].copy(); sub['ex5'] = sub['ex5'].where(sub['ex5'].notna())
    g = sub.groupby(['q', 'date'])['ex5'].mean().groupby('q').mean() * 100
    qs.append(g.rename(nm[:14]))
print(pd.concat(qs, axis=1).round(2).to_string())
print(f"\nA2. 剔除当日收盘涨停的股票之后 (全样本里当日收盘涨停的占 {X['lu'].mean() * 100:.2f}%):")
out = []
for nm, m in EV.items():
    sub = X[m.fillna(False)]; r = {'事件': nm, '笔数': len(sub), '其中当日涨停%': sub['lu'].mean() * 100}
    sub = sub[~sub['lu']]; r['剔除后笔数'] = len(sub); r.update(evt_stats(sub, (5, 20))); out.append(r)
print(pd.DataFrame(out).round(2).set_index('事件').to_string())
print("\nB. 平滑日内特征 (过去 20 个交易日均值) 与之后 20 日超额: 每日横截面秩相关的日均 / Newey-West t (滞后 19) / 最高五分位减最低五分位的日均 20 日超额 (个点) / 其 t")
FEATS = [('tail_vs', '尾盘半小时成交占比'), ('open_vs', '开盘半小时成交占比'), ('am_vs', '上午成交占比'), ('tail30', '尾盘半小时收益'), ('open30', '开盘半小时收益'), ('gap', '隔夜跳空'),
         ('clv', '收盘在日内区间的位置'), ('rv', '日内已实现波动'), ('day_ret', '当日涨跌幅')]
raw = D[D['date'].isin(good) & ~D.set_index(['code', 'date']).index.isin(adj_set)].sort_values(['code', 'date']).copy()   # 平滑窗口同样跳过三类
F = pd.DataFrame([(k[0], k[1], v[0], v[1]) for k, v in fix.items()], columns=['code', 'date', 'gap_q', 'dr_q'])
raw = raw.merge(F, on=['code', 'date'], how='left'); mfix = raw['gap_q'].notna()
raw.loc[mfix, 'gap'] = raw.loc[mfix, 'gap_q']; raw.loc[mfix, 'day_ret'] = raw.loc[mfix, 'dr_q']
sm = raw[['code', 'date']].copy()
for f, _ in FEATS:
    sm[f] = raw.groupby('code')[f].transform(lambda s: s.rolling(20, min_periods=18).mean())
sm = sm.rename(columns={f: f + '_20' for f, _ in FEATS})
Y = X.merge(sm, on=['code', 'date'], how='left').dropna(subset=['ex20'])
lap(f"B 段样本 {len(Y):,} 股票-日, {Y['date'].nunique()} 天")
out = []
for f, nm in FEATS:
    col = f + '_20'; ics = []; sp = []
    for d, g in Y.groupby('date'):
        g = g[g[col].notna()]
        if len(g) < 300: continue
        ics.append(g[col].rank().corr(g['ex20'].rank()))
        q = (g[col].rank(method='first') / len(g) * 5).clip(upper=4.9999).astype(int)
        sp.append(g.loc[q == 4, 'ex20'].mean() - g.loc[q == 0, 'ex20'].mean())
    ics = np.array(ics); sp = np.array(sp)
    out.append({'特征 (20日均值)': nm, '天数': len(ics), '日均秩相关': ics.mean(), '秩相关 NW t': nw_t(ics, 19), '秩相关为正的天数占比%': (ics > 0).mean() * 100,
                '高五分位减低五分位 20日超额': sp.mean() * 100, '其 NW t': nw_t(sp, 19)})
print(pd.DataFrame(out).set_index('特征 (20日均值)').round(4).to_string())
lap("ALL DONE"); print("EXIT=0")
