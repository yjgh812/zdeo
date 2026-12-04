# -*- coding: utf-8 -*-
"""第七轮数据准备 (2026-11-29, 设计见 reports/stock_rise_law_20261128/law_r7_design.md): 从前复权日线算出每个股票-日的形态特征、上市天数、
成交额均线与之后的收益, 四个维度 (次新股 / 日线形态 / 摘帽戴帽 / 融资盘浓度) 共用. 只读数据库, 只写系统临时目录的 parquet.
 口径与主面板 law_kb_a1.py 一致: 只保留有成交的行; 远期收益 = 第 i+h 行收盘 / 第 i+1 行开盘 - 1; 次日须为全市场下一交易日;
 次日开盘涨幅 >= 涨跌幅限制 - 0.003 视为买不到; 涨停 / 跌停 = 当日涨幅 >= 限制 - 0.002 / <= -限制 + 0.002.
 另算: 跳空 / 日内位置 / 上下影线 / 连涨连跌天数 (事件在 T 日收盘可知), 从 T 日开盘起的收益 (摘帽事件用), T 日之前 20 日的涨幅,
 复权断点标记 (单日涨跌超过限制 2 个点以上) 及其邻域, 逐日 ST 标记 (2021 年起), 真实上市天数与上市以来涨幅."""
import os, sqlite3, time
import numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
STDB = "D:/workbuddyspace/data/baostock/baostock_daily.db"
CYB20 = np.datetime64('2020-08-24'); MAINREG = np.datetime64('2023-02-17'); ST20 = np.datetime64('2021-01-01')
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
def ro(p): return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
# ---------- 读数 ----------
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
code_i, first_code = pd.factorize(df['code'])                                  # 股票编号 (首次出现的顺序)
ld_code = pd.DatetimeIndex(I.set_index('code')['ld'].reindex(first_code).values).values.astype('datetime64[ns]')
cyb_code = np.array([x.startswith('30') for x in first_code])
cc = code_i.astype(np.int32); n = len(df)
ld_row = ld_code[cc]; cyb = cyb_code[cc]
o = df['open'].to_numpy(float); h = df['high'].to_numpy(float); l = df['low'].to_numpy(float); cl = df['close'].to_numpy(float); amt = df['amount'].to_numpy(float)
d = df['date'].values.astype('datetime64[ns]'); code_s = df['code'].to_numpy()
del df, I
# 分组边界 (已按 code, date 排序)
st = np.flatnonzero(np.r_[True, cc[1:] != cc[:-1]]); en = np.r_[st[1:], n]
rn = np.arange(n) - np.repeat(st, en - st)                                     # 组内行号 (0 起)
def gsh(a, k):
    """按股票分组整体位移 k 行 (k>0 取之前, k<0 取之后), 越界为 NaN."""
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
# ---------- 当日特征 ----------
pc = gsh(cl, 1); ret1 = cl / pc - 1
age = (d - ld_row).astype('timedelta64[D]').astype(float)                     # 真实上市天数 (自然日)
first_is_list = np.zeros(n, bool); fc = np.full(n, np.nan)                    # 首行即上市日 -> 上市以来涨幅可算
for s in st:
    if d[s] == ld_row[s]: first_is_list[s] = True; fc[s] = cl[s]
for s, e in zip(st, en):
    if first_is_list[s]: fc[s:e] = cl[s]
gain = np.where(np.isfinite(fc), cl / fc - 1, np.nan)
is_st = np.zeros(n, bool)
c = ro(STDB); S = pd.read_sql("select code, date from daily where date>='2021-01-01' and isST=1", c); c.close()
S['date'] = pd.to_datetime(S['date']); S = S[S['code'].isin(set(first_code))]
S = S.merge(pd.DataFrame({'code': code_s, 'date': d, 'k': np.arange(n)}), on=['code', 'date'], how='inner'); is_st[S['k'].to_numpy()] = True; del S
young_nolim = (rn <= 4) & ((ld_row >= MAINREG) | (cyb & (ld_row >= CYB20)))     # 上市头 5 个交易日不限价 (主板全面注册制 2023-02-17 起, 创业板 2020-08-24 起)
lim = np.where(cyb & (d >= CYB20), 0.20, 0.10); lim = np.where(is_st & (d >= ST20), 0.05, lim); lim = np.where(young_nolim, 9.9, lim)
lu = ret1 >= lim - 0.002; ld_ = ret1 <= -lim + 0.002
brk = (np.abs(ret1) > lim + 0.02) & np.isfinite(ret1)                         # 复权断点 (假跳变)
gap = o / pc - 1; rng = h - l; clv = np.where(rng > 0, (cl - l) / np.where(rng > 0, rng, 1), np.nan)
ush = (h - np.maximum(o, cl)) / pc; lsh = (np.minimum(o, cl) - l) / pc
valid = np.isfinite(ret1); up = np.where(valid, ret1 > 0, False); dn = np.where(valid, ret1 < 0, False)
chg = np.r_[True, (up[1:] != up[:-1]) | (dn[1:] != dn[:-1]) | ~valid[1:]]
pos = pd.Series(np.arange(n)).groupby(np.cumsum(chg)).cumcount().to_numpy() + 1        # 连续段内的位置 (1 起)
stk_up = np.where(valid & up, pos, 0.0); stk_dn = np.where(valid & dn, pos, 0.0)
amt20 = rollmean(amt, 20); amt250 = rollmean(amt, 250); ret20 = cl / gsh(cl, 20) - 1; ret60 = cl / gsh(cl, 60) - 1
# ---------- 断点邻域 ----------
csb = gcum(brk.astype(float)); gtot = csb[en - 1]
def nfwd(k):
    r = gsh(csb, -k); r = np.where(np.isfinite(r), r, np.repeat(gtot, en - st)); return r - csb
nbrk60 = nfwd(60); nbrk120 = nfwd(120)
pbrk6 = csb - gsh(csb, 6); pbrk6 = np.where(np.isfinite(pbrk6), pbrk6, csb)       # 当行及之前 5 行
# ---------- 远期收益与可买性 ----------
open1 = gsh(o, -1); date1 = gsh(d.astype('int64'), -1).astype('datetime64[ns]')
posd = cal.get_indexer(pd.DatetimeIndex(d)); posd1 = cal.get_indexer(pd.DatetimeIndex(date1)); cal_ok = posd1 == posd + 1
is_st1 = np.nan_to_num(gsh(is_st.astype(float), -1)).astype(bool)
young1 = (rn <= 3) & ((ld_row >= MAINREG) | (cyb & (ld_row >= CYB20)))
lim1 = np.where(cyb & (date1 >= CYB20), 0.20, 0.10); lim1 = np.where(is_st1 & (date1 >= ST20), 0.05, lim1); lim1 = np.where(young1, 9.9, lim1)
unb = (open1 / cl - 1) >= (lim1 - 0.003)
F = {f'f{h}': gsh(cl, -h) / open1 - 1 for h in (1, 5, 20, 60, 120, 250)}
FO = {f'fo{h}': gsh(cl, -h) / o - 1 for h in (1, 5, 20, 60, 120)}
pre20 = gsh(cl, 1) / gsh(cl, 21) - 1                                                 # 之前 20 行的涨幅: 前一行收盘 / 往前数第 21 行收盘 - 1 (第一版位移方向写反, 算成了之后 20 天涨幅的倒数, 2026-11-29 改正)
# ---------- 月末标记 ----------
s_ = pd.Series(cal); ME = pd.DatetimeIndex(s_.groupby([s_.dt.year, s_.dt.month]).max().values)
me = np.isin(d.astype('datetime64[D]'), ME.values.astype('datetime64[D]'))
# ---------- 落盘 ----------
out = pd.DataFrame({'code': code_s, 'date': d})
for k, v in [('gap', gap), ('clv', clv), ('ush', ush), ('lsh', lsh), ('ret1', ret1), ('ret20', ret20), ('ret60', ret60), ('amt20', amt20), ('amt250', amt250), ('gain', gain),
             ('stk_up', stk_up), ('stk_dn', stk_dn), ('close', cl), ('pre20', pre20), ('nbrk60', nbrk60), ('nbrk120', nbrk120), ('pbrk6', pbrk6)] + list(F.items()) + list(FO.items()):
    out[k] = pd.Series(v).astype(np.float32).to_numpy()
for k, v in [('lu', lu), ('ld', ld_), ('brk', brk), ('is_st', is_st), ('cal_ok', cal_ok), ('unb', unb), ('me', me)]: out[k] = np.asarray(v, bool)
out['age'] = np.where(np.isfinite(age), age, -1).astype(np.int32); out['cyb'] = cyb
out.to_parquet(os.path.join(TMP, 'law_r7_daily.parquet'), index=False)
lap(f"写出 law_r7_daily.parquet: {out.shape}, 日期 {pd.Timestamp(d.min()).date()} ~ {pd.Timestamp(d.max()).date()}")
# ---------- 自检 (只数个数, 不看之后的收益) ----------
print(f"次日是全市场下一交易日: {cal_ok.mean() * 100:.2f}%; 其中买不到 (次日开盘涨停): {(unb & cal_ok).sum() / max(cal_ok.sum(), 1) * 100:.2f}%")
print(f"复权断点行 {int(brk.sum()):,} ({brk.mean() * 100:.3f}%); 2021 年起标记 ST 的行 {int((is_st & (d >= ST20)).sum()):,}; 上市以来涨幅可算的行 {int(np.isfinite(gain).sum()):,} ({np.isfinite(gain).mean() * 100:.1f}%)")
E = {'E1 低开高走': (gap <= -0.02) & (clv >= 0.8), 'E2 高开低走': (gap >= 0.02) & (clv <= 0.2), 'E3 收在日内最高附近': clv >= 0.95, 'E4 收在日内最低附近': clv <= 0.05,
     'E5 长上影': ush >= 0.03, 'E6 长下影': lsh >= 0.03, 'E7 连涨>=5': stk_up >= 5, 'E8 连跌>=5': stk_dn >= 5}
base = (d >= np.datetime64('2017-01-01')) & (d <= np.datetime64('2025-12-31')) & (age >= 240) & cal_ok & ~unb & (nbrk60 == 0) & (pbrk6 == 0) & np.isfinite(clv)
print("2017~2025、上市满 240 天、次日买得到、断点邻域外 的股票-日:", f"{int(base.sum()):,}", f"(占同期上市满 240 天股票-日 {base.sum() / max(((d >= np.datetime64('2017-01-01')) & (d <= np.datetime64('2025-12-31')) & (age >= 240)).sum(), 1) * 100:.1f}%)")
for k, m in E.items(): print(f"  {k}: {int((m & base).sum()):,} 个 (其中当日涨停 {int((m & base & lu).sum()):,}, 当日跌停 {int((m & base & ld_).sum()):,})")
m = me & cal_ok
cuts = [-1, 19, 59, 119, 239, 364, 729, 100000]; labs = ['<20', '20~59', '60~119', '120~239', '240~364', '365~729', '>=730']
print("月末行 (次日是下一交易日) 按真实上市天数:", {k: int(v) for k, v in pd.Series(pd.cut(age[m], cuts, labels=labs)).value_counts().sort_index().items()})
print("  其中买不到:", {k: int(v) for k, v in pd.Series(pd.cut(age[m & unb], cuts, labels=labs)).value_counts().sort_index().items()})
print("EXIT=0")
