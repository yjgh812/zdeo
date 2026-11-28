# -*- coding: utf-8 -*-
"""任务书补件 A1 (2026-11-28): 构建月末横截面面板 2017-01 ~ 2026-10, 存系统临时目录 parquet 供 A2/B/C 复用.
 只读行情库/身份库/每日指标/PIT 财务/两融/龙虎榜/业绩预告/逐日 ST 源/行业表/市场情绪; 不写项目任何文件.
 范围: 主板+创业板+科创板(688/689)+北交所新代码段(920), 身份表内股票; 已退市代码保留(行情库里最后数据日早于库末日的代码仍在).
 口径: 个股自身行为单位(只保留有成交的行); 特征全部用 T 及之前的数据.
   远期收益 fwd_h = 第 i+h 行收盘 / 第 i+1 行开盘 - 1 (要求第 i+1 行是全市场下一交易日; 一字涨停买不到另用 unbuyable 标记).
   mfe20/mae20 = 持有 20 行内最高/最低价相对入场开盘价 (含入场当日).
   卖法收益列 (逐日路径从入场次日起算, T+1 当日不能卖, 一字跌停日卖不出; 详见 path() 的说明):
     sl20 止损-8%·保守 / sli20 止损-8%·乐观 / tp10 止盈+10% / tp20 止盈+20% / sltp20 组合·保守 / sltpi20 组合·乐观 / xflag 位掩码(是否提前卖出).
   tail35 = 该股行情的最后 35 行; exited = 该代码已退出行情 (两者同时成立 = 退市整理期, 仅在策略回测里剔除).
   list_age_days = 真实上市天数 (身份表 list_date); age 列只是行情长度 (全市场数据自 2016-01 起), 不能当上市时间用."""
import sqlite3, time, warnings, os, sys
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
t0 = time.time()
def lap(m): print(f"[{time.time()-t0:6.1f}s] {m}", flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
FUND = "D:/workbuddyspace/databases/fundamental_data.db"
PIT = "D:/zcodesj/factor_pit.db"
STDB = "D:/workbuddyspace/data/baostock/baostock_daily.db"
PRE = "('000','001','002','003','300','301','302','600','601','603','605','688','689','920')"
CYB = {"300", "301", "302"}; STAR = {"688", "689"}; BSE = {"920"}
FWD = (5, 20, 60, 120, 250)
CYB20 = np.datetime64("2020-08-24")

# ---------- 1. 行情 -> 月末行 ----------
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
stocks = {str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")}; ci.close()
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
df = pd.read_sql("select code,date,open,high,low,close,volume,amount from stock_daily_meta_qfq "
                 f"where date>='20150601' and length(code)=6 and substr(code,1,3) in {PRE}", cq); cq.close()
n_all = len(df)
# 身份表不含北交所新代码段(920 开头); 任务书要求覆盖北交所 -> 920 开头的行情行按代码段直接视为股票(项目交易宇宙不含北交所, 这里只作研究对照)
df = df[df['code'].isin(stocks) | (df['code'].str[:3] == '920')]
df['date'] = pd.to_datetime(df['date'], format='%Y%m%d')
df = df[(df['volume'] > 0) & np.isfinite(df['close']) & np.isfinite(df['open'])].sort_values(['code', 'date']).reset_index(drop=True)
df['cp'] = pd.DatetimeIndex(df['date'].unique()).sort_values().searchsorted(df['date'].values)
print(f"行情 {n_all:,} 行 -> 身份表内且有成交 {len(df):,} 行, {df['code'].nunique()} 个代码 (含科创板/北交所 920 段)")
dts = pd.DatetimeIndex(df.loc[df['date'] >= '2017-01-01', 'date'].unique()); dts = dts[dts <= pd.Timestamp('2026-10-31')]
s_ = pd.Series(dts); ME = pd.DatetimeIndex(s_.groupby([s_.dt.year, s_.dt.month]).max().values); me_vals = ME.values; D_LAST = df['date'].max()
rows_out = []
for code, g in df.groupby('code', sort=False):
    n = len(g)
    if n < 240:
        continue
    d = g['date'].values
    idx = np.flatnonzero(np.isin(d, me_vals) & (np.arange(n) >= 239))
    if len(idx) == 0:
        continue
    tail35 = (n - 1 - idx) < 35; exited = int(d[-1] < D_LAST - np.timedelta64(20, 'D'))   # 该股行情的最后 35 行; 已退出行情(最后数据日早于库末日 20 天以上)的代码, 这 35 行 = 摘牌前最后 35 个交易日(退市整理期 / 吸收合并等摘牌前)
    o = g['open'].to_numpy(float); h = g['high'].to_numpy(float); l = g['low'].to_numpy(float)
    c = g['close'].to_numpy(float); a = g['amount'].to_numpy(float); cp = g['cp'].to_numpy()
    p3 = code[:3]
    thr = np.full(n, 0.20 if p3 in STAR else 0.30 if p3 in BSE else 0.10)
    if p3 in CYB:
        thr = np.where(d >= CYB20, 0.20, 0.10)
    s_c = pd.Series(c); r1 = s_c.pct_change().to_numpy(); absr = np.abs(r1)
    def roll(x, w, fn, mp=None):
        return getattr(pd.Series(x).rolling(w, min_periods=(w if mp is None else mp)), fn)().to_numpy()
    ma20, ma60, ma120 = roll(c, 20, 'mean'), roll(c, 60, 'mean'), roll(c, 120, 'mean')
    amt20, vol20, vol60, amp20 = roll(a, 20, 'mean'), roll(r1, 20, 'std'), roll(r1, 60, 'std'), roll((h - l) / c, 20, 'mean')
    amihud = roll(np.where(a > 0, absr / a, np.nan), 20, 'mean') * 1e9
    hi250 = c / roll(h, 250, 'max', 200) - 1; lo250 = c / roll(l, 250, 'min', 200) - 1
    lu = np.where(np.isnan(r1), 0.0, (r1 >= thr - 0.002).astype(float))
    lu20, lu60 = roll(lu, 20, 'sum'), roll(lu, 60, 'sum')
    ret = {k: c / np.r_[np.full(k, np.nan), c[:-k]] - 1 for k in (5, 20, 60, 120, 250)}
    nxt = np.r_[(cp[1:] - cp[:-1]) == 1, False]
    gap1 = np.r_[o[1:] / c[:-1] - 1, np.nan]
    fwd = {}
    for k in FWD:
        arr = np.full(n, np.nan); arr[:n - k] = c[k:] / o[1:n - k + 1] - 1; fwd[k] = arr
    o_next = np.r_[o[1:], np.nan]
    mfe20 = pd.Series(np.r_[h[1:], h[-1]][::-1]).rolling(20, min_periods=1).max().to_numpy()[::-1] / o_next - 1
    mae20 = pd.Series(np.r_[l[1:], l[-1]][::-1]).rolling(20, min_periods=1).min().to_numpy()[::-1] / o_next - 1
    susp60 = np.r_[np.full(min(60, n), np.nan), (cp[60:] - cp[:-60]) - 60]

    def path(i):
        """持有第 i+1..i+20 行, 入场=第 i+1 行开盘; 按 T+1 制度最早第 i+2 行才能卖 (逐日路径从 i+2 起算).
        一字跌停日 (最高=最低 且 收盘 <= 昨收 x (1-跌停线) + 0.011) 视为卖不出: 该日不成交任何卖出, 顺延到其后第一个可卖日.
        止损两口径: 保守 sl20 = 收盘 <= 入场价 x 0.92 当日收盘才确认, 其后第一个可卖日开盘卖出 (窗口内已无可卖日则按最后收盘);
                    乐观 sli20 = 盘中最低价 <= 入场价 x 0.92 当日即成交, 成交价 = min(开盘, 0.92 倍) (条件单近似, 不计滑点).
        止盈版 (+10% / +20%): 最高价 >= 入场价 x (1+x) 时按该价 (开盘已超过则按开盘价) 卖出 = 挂限价卖单.
        组合版 sltp20(保守) / sltpi20(乐观): 止盈触发日不晚于止损触发日按止盈, 否则按对应口径的止损; 同日两者都触按止损算.
        返回值末位 early = 位掩码(该卖法是否在持有期最后一天之前就已卖出): 1=止损保守 2=止损乐观 4=止盈+10% 8=止盈+20% 16=组合保守 32=组合乐观."""
        e = o[i + 1]; j_end = min(i + 20, n - 1)
        if j_end < i + 2:
            return (np.nan,) * 6 + (0,)
        pc = c[i + 1:j_end]; cl = c[i + 2:j_end + 1]; hi = h[i + 2:j_end + 1]; lo = l[i + 2:j_end + 1]; op = o[i + 2:j_end + 1]; th = thr[i + 2:j_end + 1]
        lwd = (hi == lo) & (cl <= pc * (1 - th) + 0.011)            # 一字跌停: 卖不出
        last = cl[-1] / e - 1; L = len(cl)
        k0 = np.flatnonzero(cl <= e * 0.92); ks0 = np.flatnonzero((lo <= e * 0.92) & ~lwd)
        sl = last; js = L - 1                                          # 保守止损的实际卖出日下标 (没触发或已无可卖日 = 最后一天)
        if len(k0):
            for j in range(int(k0[0]) + 1, L):                         # 收盘确认之后的第一个可卖日 (不含确认当日) 开盘
                if not lwd[j]:
                    sl = op[j] / e - 1; js = j
                    break
        ji = int(ks0[0]) if len(ks0) else L - 1
        sli = min(op[ji], e * 0.92) / e - 1 if len(ks0) else last

        def tp_of(x):
            kk = np.flatnonzero(hi >= e * (1 + x))
            return ((max(op[kk[0]], e * (1 + x)) / e - 1), int(kk[0]), len(kk) > 0) if len(kk) else (last, L - 1, False)
        (tp10, jt10, _), (tp, jt, h20) = tp_of(0.10), tp_of(0.20)
        tp_first = h20 and (not len(k0) or jt <= k0[0])
        sltp = tp if tp_first else sl
        tpi_first = h20 and (not len(ks0) or jt < ks0[0])
        sltpi = tp if tpi_first else sli
        e_tp, e_sl, e_sli = int(jt < L - 1), int(js < L - 1), int(ji < L - 1)
        early = e_sl | (e_sli << 1) | (int(jt10 < L - 1) << 2) | (e_tp << 3) | ((e_tp if tp_first else e_sl) << 4) | ((e_tp if tpi_first else e_sli) << 5)
        return sl, sli, tp, sltp, sltpi, tp10, int(early)
    for k_, i in enumerate(idx):
        if i + 1 >= n:                                          # 该股行情到此为止(退市/停牌至今): 无从买入
            sl = sli = tp = sltp = sltpi = tp10 = np.nan; early = 0
        else:
            sl, sli, tp, sltp, sltpi, tp10, early = path(i)
        rows_out.append((code, d[i], int(i), int(i + 1), c[i], amt20[i], ma20[i], ma60[i], ma120[i], vol20[i], vol60[i], amp20[i], amihud[i], hi250[i], lo250[i],
                         lu20[i], lu60[i], ret[5][i], ret[20][i], ret[60][i], ret[120][i], ret[250][i], susp60[i], bool(nxt[i]), gap1[i], float(thr[i]),
                         fwd[5][i], fwd[20][i], fwd[60][i], fwd[120][i], fwd[250][i], mfe20[i], mae20[i], sl, sli, tp, sltp, sltpi, tp10, early, int(tail35[k_]), exited))
del df
M = pd.DataFrame(rows_out, columns=["code", "date", "i", "age", "close", "amt20", "ma20", "ma60", "ma120", "vol20", "vol60", "amp20", "amihud", "hi250", "lo250",
                                    "lu20", "lu60", "ret5", "ret20", "ret60", "ret120", "ret250", "susp60", "next1", "gap1", "thr",
                                    "fwd5", "fwd20", "fwd60", "fwd120", "fwd250", "mfe20", "mae20", "sl20", "sli20", "tp20", "sltp20", "sltpi20", "tp10", "xflag", "tail35", "exited"])
M['bias20'] = M['close'] / M['ma20'] - 1; M['bias60'] = M['close'] / M['ma60'] - 1; M['bias120'] = M['close'] / M['ma120'] - 1
M['ma_align'] = (M['close'] > M['ma20']) & (M['ma20'] > M['ma60'])
p3 = M['code'].str[:3]
M['board'] = np.select([p3.isin(STAR), p3.isin(BSE), p3.isin(CYB)], ['STAR', 'BSE', 'CYB'], 'MAIN')
M['unbuyable'] = M['gap1'] >= M['thr'] - 0.003
M['tradable'] = M['next1'] & ~M['unbuyable']
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
ld = {}
for c6, ldate, nm in ci.execute("select code, list_date, name from stock_info where lower(trim(instrument_type))='stock'"):
    ld.setdefault(str(c6), (str(ldate) if ldate else None, nm))
ci.close()
M['list_age_days'] = (M['date'] - pd.to_datetime(M['code'].map(lambda x: ld.get(x, (None, None))[0]), format='%Y%m%d', errors='coerce')).dt.days   # 真实上市天数(身份表 list_date); 行情表全市场数据自 2016-01 起, age 列只是行情长度
M['name'] = M['code'].map(lambda x: ld.get(x, (None, None))[1])
lap(f"月末面板 {len(M):,} 行, {M['code'].nunique()} 个代码, {M['date'].nunique()} 个月末; 按板: {M['board'].value_counts().to_dict()}")

# ---------- 2. 逐日 ST 源 ----------
cb = sqlite3.connect("file:%s?mode=ro" % STDB, uri=True)
ds = [x.strftime("%Y-%m-%d") for x in ME]
st_rows = cb.execute("SELECT date, code, isST FROM daily WHERE date IN (%s)" % ",".join("?" * len(ds)), ds).fetchall(); cb.close()
cov, flag = {}, {}
for d6, c6, f in st_rows:
    k = pd.Timestamp(d6); cov.setdefault(k, set()).add(str(c6))
    if f == 1:
        flag.setdefault(k, set()).add(str(c6))
M['st_cov'] = [c6 in cov.get(d, set()) for c6, d in zip(M['code'], M['date'])]
M['is_st'] = [c6 in flag.get(d, set()) for c6, d in zip(M['code'], M['date'])]
lap(f"逐日 ST 源: {len(cov)} 个月末有数据; 面板里 ST {int(M['is_st'].sum()):,} 行, 状态未知 {int((~M['st_cov']).sum()):,} 行")

# ---------- 3. 每日指标 (2020 起) + 筹码代理 ----------
cb = sqlite3.connect("file:%s?mode=ro" % FUND, uri=True)
B = pd.read_sql("select ts_code, trade_date, close, turnover_rate, pe_ttm, pb, dv_ratio, total_mv, circ_mv from daily_basic where trade_date>='20191001'", cb)
B['code'] = B['ts_code'].str[:6]; B = B[B['code'].isin(set(M['code']))].copy()
B['date'] = pd.to_datetime(B['trade_date'], format='%Y%m%d'); B = B.drop(columns=['ts_code', 'trade_date']).sort_values(['code', 'date'])
B['turn20'] = B.groupby('code', sort=False)['turnover_rate'].transform(lambda s: s.rolling(20, min_periods=15).mean())
B['turn5'] = B.groupby('code', sort=False)['turnover_rate'].transform(lambda s: s.rolling(5, min_periods=3).mean())
B['turn60'] = B.groupby('code', sort=False)['turnover_rate'].transform(lambda s: s.rolling(60, min_periods=40).mean())
keep = ['code', 'date', 'close', 'turnover_rate', 'turn5', 'turn20', 'turn60', 'pe_ttm', 'pb', 'dv_ratio', 'total_mv', 'circ_mv']
M = M.merge(B[B['date'].isin(set(ME))][keep].rename(columns={'close': 'close_raw'}), on=['code', 'date'], how='left')
lap(f"每日指标合并: 换手率非空 {int(M['turn20'].notna().sum()):,} 行, 流通市值非空 {int(M['circ_mv'].notna().sum()):,} 行")
W = B.pivot(index='date', columns='code', values='close'); Tn = B.pivot(index='date', columns='code', values='turnover_rate') / 100.0
codes_b = W.columns.to_numpy(); dates_b = W.index
one_m = (1.0 - Tn.fillna(0.0)).cumprod().to_numpy(); turn_a = Tn.fillna(0.0).to_numpy(); close_a = W.to_numpy()
pos_b = {d: i for i, d in enumerate(dates_b)}
res = []
col_idx = np.arange(len(codes_b))
for d in ME:
    if d not in pos_b:
        continue
    t = pos_b[d]
    if t < 120:
        continue
    lo = max(0, t - 249)
    cl = close_a[lo:t + 1]; okw = np.isfinite(cl)
    w = np.nan_to_num(turn_a[lo:t + 1] * (one_m[t][None, :] / one_m[lo:t + 1])) * okw
    tot = w.sum(axis=0); safe = np.where(tot > 0, tot, np.nan)
    px_now = close_a[t]
    profit = ((cl < px_now[None, :]) * w).sum(axis=0) / safe
    avgcost = (np.nan_to_num(cl) * w).sum(axis=0) / safe
    order = np.argsort(np.where(okw, cl, np.inf), axis=0)
    cl_s = np.take_along_axis(np.nan_to_num(cl), order, axis=0); w_s = np.take_along_axis(w, order, axis=0)
    cw = np.cumsum(w_s, axis=0) / safe[None, :]
    k05 = np.nanargmax(np.where(np.isfinite(cw), cw >= 0.05, False), axis=0); k95 = np.nanargmax(np.where(np.isfinite(cw), cw >= 0.95, False), axis=0)
    p05 = cl_s[k05, col_idx]; p95 = cl_s[k95, col_idx]
    res.append(pd.DataFrame({'code': codes_b, 'date': d, 'profit_ratio': profit, 'avg_cost': avgcost, 'chip_conc': (p95 - p05) / (p95 + p05)}))
del W, Tn, B, one_m, turn_a, close_a
C = pd.concat(res, ignore_index=True); del res
M = M.merge(C, on=['code', 'date'], how='left')
M['cost_bias'] = M['close_raw'] / M['avg_cost'] - 1
lap(f"筹码代理: 获利比例非空 {int(M['profit_ratio'].notna().sum()):,} 行")

# ---------- 4. PIT 财务 ----------
cp_ = sqlite3.connect("file:%s?mode=ro" % PIT, uri=True)
P = pd.read_sql("select code, pit_avail_date, ep, bp, sp, roe, droe, lev, ato, pm, roa from stock_factors_fundamental_pit_v2 where pit_avail_date>='20160101'", cp_); cp_.close()
P['code'] = P['code'].astype(str).str.zfill(6); P['pa'] = pd.to_datetime(P['pit_avail_date'].astype(str), format='%Y%m%d', errors='coerce')
P = P.dropna(subset=['pa']).sort_values(['pa', 'code']).drop(columns=['pit_avail_date'])
key = M[['code', 'date']].reset_index().rename(columns={'index': 'rid'}).sort_values('date')
mm = pd.merge_asof(key, P, left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=550))
mm = mm.sort_values('rid')
for col in ['ep', 'bp', 'sp', 'roe', 'droe', 'lev', 'ato', 'pm', 'roa']:
    M[col] = mm[col].to_numpy()
lap(f"PIT 财务合并: roe 非空 {int(M['roe'].notna().sum()):,} 行")

# ---------- 5. 两融 / 龙虎榜 / 业绩预告 / 行业 ----------
Mg = pd.read_sql("select code, date, rzye from margin_daily where substr(code,1,2) in ('00','30','60','68') and date>=20170101", cb)
Mg['date'] = pd.to_datetime(Mg['date'].astype(str), format='%Y%m%d', errors='coerce'); Mg = Mg.dropna(subset=['date']).sort_values(['code', 'date'])
Mg['rzye'] = pd.to_numeric(Mg['rzye'], errors='coerce')
grp = Mg.groupby('code', sort=False)['rzye']
Mg['rz_chg20'] = (grp.shift(0) / grp.shift(20) - 1).to_numpy(); Mg['rz_chg60'] = (grp.shift(0) / grp.shift(60) - 1).to_numpy()
M = M.merge(Mg[Mg['date'].isin(set(ME))][['code', 'date', 'rzye', 'rz_chg20', 'rz_chg60']], on=['code', 'date'], how='left'); del Mg
lap(f"两融合并: 融资余额非空 {int(M['rzye'].notna().sum()):,} 行")
L = pd.read_sql("select 代码 as code, 上榜日 as d, 龙虎榜净买额 as net from longhubang_daily", cb)
L['date'] = pd.to_datetime(L['d'], errors='coerce'); L = L.dropna(subset=['date']); L['code'] = L['code'].astype(str).str.zfill(6)
L = L.groupby(['code', 'date'], as_index=False)['net'].sum().sort_values('date')
F = pd.read_sql("select ts_code, ann_date, type from forecast", cb)
F['code'] = F['ts_code'].str[:6]; F['date'] = pd.to_datetime(F['ann_date'], format='%Y%m%d', errors='coerce'); F = F.dropna(subset=['date'])
F['sgn'] = np.select([F['type'].isin(['预增', '略增', '扭亏', '续盈']), F['type'].isin(['预减', '略减', '首亏', '续亏'])], [1, -1], 0)
ind = pd.read_sql("select ts_code, industry_name from industry_map where level='L1' and src='stock_basic'", cb)
ind = dict(zip(ind['ts_code'].str[:6], ind['industry_name']))
S = pd.read_sql("select trade_date, limit_up, limit_down, total_stocks, avg_amplitude, sentiment_score from feature_market_sentiment where trade_date>='20161201'", cb); cb.close()
S['date'] = pd.to_datetime(S['trade_date'].astype(str), format='%Y%m%d', errors='coerce'); S = S.dropna(subset=['date']).drop(columns=['trade_date'])
M['industry'] = M['code'].map(ind)
M = M.merge(S, on='date', how='left')
me_list = sorted(M['date'].unique()); lrows, frows = [], []
for d in me_list:
    zz = L[(L['date'] > d - pd.Timedelta(days=20)) & (L['date'] <= d)]
    x = zz.groupby('code')['net'].agg(['sum', 'count']); lrows.append(x.assign(date=d).reset_index())
    zz = F[(F['date'] > d - pd.Timedelta(days=90)) & (F['date'] <= d)]
    x = zz.groupby('code')['sgn'].agg(fc_sum90='sum', fc_pos90='max', fc_neg90='min', fc_cnt90='count'); frows.append(x.assign(date=d).reset_index())
Lm = pd.concat(lrows, ignore_index=True).rename(columns={'sum': 'lhb_net20', 'count': 'lhb_cnt20'})
Fm = pd.concat(frows, ignore_index=True)
M = M.merge(Lm, on=['code', 'date'], how='left').merge(Fm, on=['code', 'date'], how='left')
for k in ('lhb_cnt20', 'fc_cnt90'):
    M[k] = M[k].fillna(0)
for k in ('fc_sum90', 'fc_pos90', 'fc_neg90'):
    M[k] = M[k].fillna(0)
M['lhb_20d'] = M['lhb_cnt20'] > 0
lap(f"龙虎榜(20日内) {int(M['lhb_20d'].sum()):,} 行; 业绩预告(90日内) {int((M['fc_cnt90'] > 0).sum()):,} 行; 行业非空 {int(M['industry'].notna().sum()):,} 行")

# ---------- 6. 市场等权日收益 -> 市况 ----------
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
D = pd.read_sql("select code,date,close,volume from stock_daily_meta_qfq where date>='20150601' and length(code)=6 and substr(code,1,3) in ('000','001','002','003','300','301','302','600','601','603','605')", cq); cq.close()
D = D[(D['volume'] > 0) & D['code'].isin(stocks)].sort_values(['code', 'date'])
D['date'] = pd.to_datetime(D['date'], format='%Y%m%d')
D['r1'] = D.groupby('code', sort=False)['close'].transform(lambda x: x / x.shift(1) - 1)
D['age'] = D.groupby('code', sort=False).cumcount()
mk = D[D['age'] >= 239].groupby('date')['r1'].mean()
del D
mkt = pd.DataFrame({'mkt_r': mk})
mkt['mkt_ret20'] = (1 + mkt['mkt_r']).rolling(20).apply(np.prod, raw=True) - 1
mkt['mkt_ret120'] = (1 + mkt['mkt_r']).rolling(120, min_periods=100).apply(np.prod, raw=True) - 1
mkt['mkt_ret250'] = (1 + mkt['mkt_r']).rolling(250, min_periods=200).apply(np.prod, raw=True) - 1
mkt['mkt_vol60'] = mkt['mkt_r'].rolling(60).std() * np.sqrt(243)
M = M.merge(mkt.reset_index().rename(columns={'index': 'date'}), on='date', how='left')
M['regime'] = np.select([M['mkt_ret120'] >= 0.10, M['mkt_ret120'] <= -0.10], ['bull', 'bear'], 'sideways')
OUT_NAME = sys.argv[1] if len(sys.argv) > 1 else "law_kb_panel.parquet"
M.to_parquet(os.path.join(TMP, OUT_NAME), index=False)
lap(f"面板已存: {len(M):,} 行 x {M.shape[1]} 列 -> {TMP}\\law_kb_panel.parquet | {pd.Timestamp(M['date'].min()).date()} ~ {pd.Timestamp(M['date'].max()).date()}")
print(M.groupby('board').agg(rows=('code', 'size'), codes=('code', 'nunique')).to_string())
print("逐月末行数(首/末各5):", M.groupby('date').size().iloc[:5].to_dict(), M.groupby('date').size().iloc[-5:].to_dict())
print("非空率(%):", {k: round(float(M[k].notna().mean() * 100), 1) for k in ['turn20', 'circ_mv', 'profit_ratio', 'roe', 'droe', 'rzye', 'lhb_20d', 'fc_cnt90', 'industry', 'mkt_ret120', 'fwd20', 'fwd250']})
print("市况分布(月末):", M.drop_duplicates('date')['regime'].value_counts().to_dict())
