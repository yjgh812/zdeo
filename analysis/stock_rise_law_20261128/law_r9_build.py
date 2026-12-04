# -*- coding: utf-8 -*-
"""第九轮数据准备 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r9_design.md): 在第八轮口径上新增三组滚动特征
 (收益偏度 / 市场 beta / 上行波动占比, 窗口 250 行主口径 + 120 行敏感性), 供三个维度 (偏度 / beta / 上行波动占比) 共用.
 口径与 law_r8_build.py 完全相同 (含创业板 ST 涨跌幅 20% 修正); 只读数据库, 只写系统临时目录的 parquet.
 滚动统计实现: 组内 cumsum 的 k 阶矩技巧 (Σr, Σr², Σr³, 计数; Σr*m, Σm²; 正行的计数/和/平方和), 窗口 = 组内前 250/120 行.
 全市场等权日收益 m = 同日全体主板+创业板样本股 ret1 的等权平均 (同一日期对所有行相同)."""
import os, sqlite3, time
import numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
STDB = "D:/workbuddyspace/data/baostock/baostock_daily.db"
CYB20 = np.datetime64('2020-08-24'); MAINREG = np.datetime64('2023-02-17'); ST20 = np.datetime64('2021-01-01')
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
def ro(p): return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
# ---------- 读数 (与 r8_build 相同) ----------
ci = ro(IDENT); I = pd.read_sql("select code, list_date from stock_info where lower(trim(instrument_type))='stock'", ci); ci.close()
I['code'] = I['code'].astype(str).str[-6:].str.zfill(6); I = I[I['code'].str[:2].isin(['60', '00', '30'])].drop_duplicates('code')
I['ld'] = pd.to_datetime(I['list_date'].astype(str), format='%Y%m%d', errors='coerce'); I = I.dropna(subset=['ld'])
c = ro(QFQ)
cal = pd.DatetimeIndex(pd.to_datetime(pd.read_sql("select distinct date from stock_daily_meta_qfq NOT INDEXED order by date", c)['date'].astype(str), format='%Y%m%d', errors='coerce')).dropna()
df = pd.read_sql("select code, date, open, high, low, close, volume, amount from stock_daily_meta_qfq NOT INDEXED where date>='20160101'", c); c.close()
lap(f"日线读入 {len(df):,} 行")
df['code'] = df['code'].astype(str).str[-6:].str.zfill(6); df = df[df['code'].isin(set(I['code']))]
df['date'] = pd.to_datetime(df['date'].astype(str), format='%Y%m%d', errors='coerce')
for k in ('open', 'high', 'low', 'close', 'volume', 'amount'): df[k] = pd.to_numeric(df[k], errors='coerce')
df = df[(df['volume'] > 0) & np.isfinite(df['open']) & np.isfinite(df['close']) & np.isfinite(df['high']) & np.isfinite(df['low']) & (df['open'] > 0) & df['date'].notna()]
df = df.sort_values(['code', 'date']).reset_index(drop=True)
code_i, first_code = pd.factorize(df['code'])
ld_code = pd.DatetimeIndex(I.set_index('code')['ld'].reindex(first_code).values).values.astype('datetime64[ns]')
cyb_code = np.array([x.startswith('30') for x in first_code])
cc = code_i.astype(np.int32); n = len(df)
ld_row = ld_code[cc]; cyb = cyb_code[cc]
o = df['open'].to_numpy(float); h = df['high'].to_numpy(float); l = df['low'].to_numpy(float); cl = df['close'].to_numpy(float); amt = df['amount'].to_numpy(float)
d = df['date'].values.astype('datetime64[ns]'); code_s = df['code'].to_numpy()
del df, I
st = np.flatnonzero(np.r_[True, cc[1:] != cc[:-1]]); en = np.r_[st[1:], n]
rn = np.arange(n) - np.repeat(st, en - st)
def gsh(a, k):
    out = np.full(len(a), np.nan)
    for s, e in zip(st, en):
        m = e - s
        if k > 0 and m > k: out[s + k:e] = a[s:e - k]
        elif k < 0 and m > -k: out[s:e + k] = a[s - k:e]
        elif k == 0: out[s:e] = a[s:e]
    return out
def gcum(a):
    out = np.empty(len(a))
    for s, e in zip(st, en): out[s:e] = np.cumsum(a[s:e])
    return out
def rollmean(a, k):
    cs = gcum(np.where(np.isfinite(a), a, 0.0)); r = (cs - gsh(cs, k)) / k; r[rn < k - 1] = np.nan; return r
lap(f"主板+创业板有成交的行 {n:,}, 股票 {len(st):,} 只")
# ---------- 当日特征 (与 r8_build 相同) ----------
pc = gsh(cl, 1); ret1 = cl / pc - 1
age = (d - ld_row).astype('timedelta64[D]').astype(float)
first_is_list = np.zeros(n, bool); fc = np.full(n, np.nan)
for s in st:
    if d[s] == ld_row[s]: first_is_list[s] = True; fc[s] = cl[s]
for s, e in zip(st, en):
    if first_is_list[s]: fc[s:e] = cl[s]
gain = np.where(np.isfinite(fc), cl / fc - 1, np.nan)
is_st = np.zeros(n, bool)
c = ro(STDB); S = pd.read_sql("select code, date from daily where date>='2021-01-01' and isST=1", c); c.close()
S['date'] = pd.to_datetime(S['date']); S = S[S['code'].isin(set(first_code))]
S = S.merge(pd.DataFrame({'code': code_s, 'date': d, 'k': np.arange(n)}), on=['code', 'date'], how='inner'); is_st[S['k'].to_numpy()] = True; del S
young_nolim = (rn <= 4) & ((ld_row >= MAINREG) | (cyb & (ld_row >= CYB20)))
lim = np.where(cyb & (d >= CYB20), 0.20, 0.10); lim = np.where(is_st & (d >= ST20) & ~((cyb) & (d >= CYB20)), 0.05, lim); lim = np.where(young_nolim, 9.9, lim)
lu = ret1 >= lim - 0.002; ld_ = ret1 <= -lim + 0.002
brk = (np.abs(ret1) > lim + 0.02) & np.isfinite(ret1)
gap = o / pc - 1; rng = h - l; clv = np.where(rng > 0, (cl - l) / np.where(rng > 0, rng, 1), np.nan)
ush = (h - np.maximum(o, cl)) / pc; lsh = (np.minimum(o, cl) - l) / pc
valid = np.isfinite(ret1)
stk_up = np.zeros(n, float); stk_dn = np.zeros(n, float)
chg = np.r_[True, ((ret1[1:] > 0) != (ret1[:-1] > 0)) | ((ret1[1:] < 0) != (ret1[:-1] < 0)) | ~valid[1:]]
pos_seq = pd.Series(np.arange(n)).groupby(np.cumsum(chg)).cumcount().to_numpy() + 1
stk_up = np.where(valid & (ret1 > 0), pos_seq, 0.0); stk_dn = np.where(valid & (ret1 < 0), pos_seq, 0.0)
amt20 = rollmean(amt, 20); amt250 = rollmean(amt, 250); ret20 = cl / gsh(cl, 20) - 1; ret60 = cl / gsh(cl, 60) - 1
csb = gcum(brk.astype(float)); gtot = csb[en - 1]
def nfwd(k):
    r = gsh(csb, -k); r = np.where(np.isfinite(r), r, np.repeat(gtot, en - st)); return r - csb
nbrk60 = nfwd(60); nbrk120 = nfwd(120)
pbrk6 = csb - gsh(csb, 6); pbrk6 = np.where(np.isfinite(pbrk6), pbrk6, csb)
open1 = gsh(o, -1); date1 = gsh(d.astype('int64'), -1).astype('datetime64[ns]')
posd = cal.get_indexer(pd.DatetimeIndex(d)); posd1 = cal.get_indexer(pd.DatetimeIndex(date1)); cal_ok = posd1 == posd + 1
is_st1 = np.nan_to_num(gsh(is_st.astype(float), -1)).astype(bool)
young1 = (rn <= 3) & ((ld_row >= MAINREG) | (cyb & (ld_row >= CYB20)))
lim1 = np.where(cyb & (date1 >= CYB20), 0.20, 0.10); lim1 = np.where(is_st1 & (date1 >= ST20) & ~((cyb) & (date1 >= CYB20)), 0.05, lim1); lim1 = np.where(young1, 9.9, lim1)
unb = (open1 / cl - 1) >= (lim1 - 0.003)
F = {f'f{h}': gsh(cl, -h) / open1 - 1 for h in (1, 5, 20, 60, 120, 250)}
FO = {f'fo{h}': gsh(cl, -h) / o - 1 for h in (1, 5, 20, 60, 120)}
pre20 = gsh(cl, 1) / gsh(cl, 21) - 1
s_ = pd.Series(cal); ME = pd.DatetimeIndex(s_.groupby([s_.dt.year, s_.dt.month]).max().values)
me = np.isin(d.astype('datetime64[D]'), ME.values.astype('datetime64[D]'))
# ---------- 新增: 全市场等权日收益 m (同日全体样本股 ret1 等权平均) ----------
day_u, day_idx = np.unique(d, return_inverse=True)
cnt = np.bincount(day_idx, minlength=len(day_u)).astype(float)
s1 = np.bincount(day_idx, weights=np.where(valid, ret1, 0.0), minlength=len(day_u))
m_d = np.where(cnt > 0, s1 / np.maximum(cnt, 1), np.nan)
m_row = m_d[day_idx]
lap(f"全市场等权日收益: {len(day_u):,} 个交易日")
# ---------- 新增: 滚动 k 阶矩特征 (窗口 250 主口径 + 120 敏感性) ----------
def roll_moments(r, m, w, minobs):
    """滚动 w 行的 均值/方差/偏度/beta/upvol. r, m 为行级; 有效行才计入."""
    v = np.isfinite(r) & np.isfinite(m)
    r0 = np.where(v, r, 0.0); m0 = np.where(v, m, 0.0); w_r = np.where(v, r * m, 0.0); w_m2 = np.where(v, m * m, 0.0)
    pos = v & (r > 0)
    p0 = np.where(pos, 1.0, 0.0); p_r = np.where(pos, r, 0.0); p_r2 = np.where(pos, r * r, 0.0)
    C = lambda a: gcum(a)
    n = C(v.astype(float)); s1 = C(r0); s2 = C(r0 * r0); s3 = C(r0 * r0 * r0)
    sm1 = C(w_r); sm2 = C(w_m2); smr = C(m0)
    cp = C(p0); cp1 = C(p_r); cp2 = C(p_r * p_r)
    nw_raw = np.maximum(n - gsh(n, w), 0.0)                       # 窗口内有效行数 (第一版误用 win(n), 其值恒为 1, ok 条件永假, 特征全空 —— 2026-11-30 自查改正)
    cnt_p_raw = np.maximum(cp - gsh(cp, w), 0.0)                  # 窗口内上行日计数 (第一版误用 win(cp)=占比, >=20 条件永假)
    def win(a): return (a - gsh(a, w)) / np.maximum(nw_raw, 1)
    nw = nw_raw; mu = win(s1); e2 = win(s2) - mu * mu; e3 = win(s3) - 3 * mu * win(s2) + 3 * mu * mu * mu
    var_m = win(sm2) - win(smr) ** 2 / np.maximum(nw, 1e-12)
    cov = win(sm1) - mu * (win(smr) / np.maximum(nw, 1e-12))
    var_p = win(cp2) / np.maximum(win(cp), 1e-12) - (win(cp1) / np.maximum(win(cp), 1e-12)) ** 2
    ok = (nw >= minobs) & (cnt_p_raw >= 20)
    skew = np.where(ok & (e2 > 0), e3 / np.maximum(e2, 1e-24) ** 1.5, np.nan); skew[~ok] = np.nan
    beta = np.where(ok & (var_m > 1e-18), cov / var_m, np.nan); beta[~ok] = np.nan
    upv = np.where(ok & (e2 > 0), np.sqrt(np.maximum(var_p, 0)) / np.sqrt(e2), np.nan); upv[~ok] = np.nan
    vol = np.where(ok & (e2 > 0), np.sqrt(e2), np.nan); vol[~ok] = np.nan
    return skew, beta, upv, vol
sk250, be250, up250, vo250 = roll_moments(ret1, m_row, 250, 200)
sk120, be120, up120, vo120 = roll_moments(ret1, m_row, 120, 100)
lap("滚动矩特征完成 (skew/beta/upvol/vol × 250/120)")
# ---------- 落盘 ----------
out = pd.DataFrame({'code': code_s, 'date': d})
for k, v in [('gap', gap), ('clv', clv), ('ret1', ret1), ('ret20', ret20), ('amt20', amt20), ('amt250', amt250), ('close', cl), ('pre20', pre20),
             ('nbrk60', nbrk60), ('nbrk120', nbrk120), ('pbrk6', pbrk6), ('skew250', sk250), ('skew120', sk120), ('beta250', be250), ('beta120', be120),
             ('upvol250', up250), ('upvol120', up120), ('vol250', vo250), ('vol120', vo120)] + list(F.items()) + list(FO.items()):
    out[k] = pd.Series(v).astype(np.float32).to_numpy()
for k, v in [('lu', lu), ('ld', ld_), ('brk', brk), ('is_st', is_st), ('cal_ok', cal_ok), ('unb', unb), ('me', me)]: out[k] = np.asarray(v, bool)
out['age'] = np.where(np.isfinite(age), age, -1).astype(np.int32); out['cyb'] = cyb
out.to_parquet(os.path.join(TMP, 'law_r9_daily.parquet'), index=False)
lap(f"写出 law_r9_daily.parquet: {out.shape}, 日期 {pd.Timestamp(d.min()).date()} ~ {pd.Timestamp(d.max()).date()}")
# ---------- 自检 (只数个数与特征分布, 不看之后的收益) ----------
print(f"复权断点行 {int(brk.sum()):,}; 2021 年起标记 ST 的行 {int((is_st & (d >= ST20)).sum()):,}")
mev = me & cal_ok & ~unb
sk_v = out.loc[mev, 'skew250'].to_numpy() if hasattr(mev, 'loc') else np.nan
sub = out['me'].to_numpy() & out['cal_ok'].to_numpy() & ~out['unb'].to_numpy()
for k in ('skew250', 'beta250', 'upvol250', 'vol250'):
    v = out.loc[sub, k]
    print(f"  {k}: 月末行非空 {int(v.notna().sum()):,}, 分位 {v.quantile([.1, .25, .5, .75, .9]).round(3).to_dict()}")
print("EXIT=0")
