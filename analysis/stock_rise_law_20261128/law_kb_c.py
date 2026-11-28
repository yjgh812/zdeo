# -*- coding: utf-8 -*-
"""任务书补件 C (2026-11-28): 超短线事件研究 (信号日 2021-01-04 ~ 2026-10-31, 逐日). 只读, 只打印, 不写项目任何文件.
 宇宙: 主板+创业板, 上市满 240 行, T+1 不是一字涨停(买得到), 非当日 ST (逐日 ST 源, 2021 年起才可用, 故本脚本只用 2021 年起).
 买入 = 信号日 T 之后第一个交易日开盘; 超短两个周期: 持 1 天 (次日开盘卖) 与 持 5 天 (第 5 个交易日开盘卖).
 同日基准 = 同一信号日宇宙内等权平均; 超额 = 个股 - 基准. 显著性用"按日等权"的日度序列 (Newey-West 滞后 6 阶), 防止单日暴跌把按笔平均拉偏."""
import sqlite3, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time()-t0:6.1f}s] {m}", flush=True)
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
FUND = "D:/workbuddyspace/databases/fundamental_data.db"; STDB = "D:/workbuddyspace/data/baostock/baostock_daily.db"
CYB = {"300", "301", "302"}; CYB20 = np.datetime64("2020-08-24"); D0 = np.datetime64("2021-01-01"); D1 = np.datetime64("2026-10-31")
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
stocks = {str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")}; ci.close()
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
df = pd.read_sql("select code,date,open,close,volume from stock_daily_meta_qfq where date>='20191201' and length(code)=6 and substr(code,1,3) in ('000','001','002','003','300','301','302','600','601','603','605')", cq); cq.close()
df = df[df['code'].isin(stocks)]
df['date'] = pd.to_datetime(df['date'], format='%Y%m%d')
df = df[(df['volume'] > 0) & np.isfinite(df['close']) & np.isfinite(df['open'])].sort_values(['code', 'date']).reset_index(drop=True)
df['cp'] = pd.DatetimeIndex(df['date'].unique()).sort_values().searchsorted(df['date'].values)
parts = []
for code, g in df.groupby('code', sort=False):
    n = len(g)
    if n < 240:
        continue
    d = g['date'].values; idx = np.flatnonzero((d >= D0) & (d <= D1) & (np.arange(n) >= 239))
    if len(idx) == 0:
        continue
    o = g['open'].to_numpy(float); c = g['close'].to_numpy(float); cp = g['cp'].to_numpy()
    s_c = pd.Series(c); r1 = s_c.pct_change().to_numpy(); ma20 = s_c.rolling(20).mean().to_numpy(); ret5 = (s_c / s_c.shift(5) - 1).to_numpy()
    p3 = code[:3]; thr = 0.20 if p3 in CYB else 0.10
    lu = np.nan_to_num(r1 >= thr - 0.002); ld = np.nan_to_num(r1 <= -thr + 0.002)
    lu_prev = np.r_[False, lu[:-1]]; ld_prev = np.r_[False, ld[:-1]]
    oo1 = np.full(n, np.nan); oo1[:n - 2] = o[2:] / o[1:n - 1] - 1
    oo5 = np.full(n, np.nan); oo5[:n - 6] = o[6:] / o[1:n - 5] - 1
    nxt = np.r_[(cp[1:] - cp[:-1]) == 1, False]
    gap1 = np.r_[o[1:] / c[:-1] - 1, np.nan]
    buyable = nxt & ~(gap1 >= thr - 0.003)
    parts.append(pd.DataFrame({'code': code, 'date': d[idx], 'r1': r1[idx], 'bias20': c[idx] / ma20[idx] - 1, 'ret5': ret5[idx], 'lu': lu[idx], 'ld': ld[idx],
                               'lu2': (lu[idx] & lu_prev[idx]), 'ld2': (ld[idx] & ld_prev[idx]), 'buyable': buyable[idx], 'oo1': oo1[idx], 'oo5': oo5[idx]}))
del df
D = pd.concat(parts, ignore_index=True); del parts
lap(f"逐日样本 {len(D):,} 行, {D['code'].nunique()} 个代码, {D['date'].nunique()} 个交易日")
cb = sqlite3.connect("file:%s?mode=ro" % STDB, uri=True)
S = pd.read_sql("SELECT date, code FROM daily WHERE isST=1 AND date>='2021-01-01'", cb); cb.close()
S['date'] = pd.to_datetime(S['date']); S['code'] = S['code'].astype(str); S['st'] = True
D = D.merge(S, on=['code', 'date'], how='left'); D['st'] = D['st'].fillna(False)
cb = sqlite3.connect("file:%s?mode=ro" % FUND, uri=True)
L = pd.read_sql("select 代码 as code, 上榜日 as d from longhubang_daily", cb)
L['date'] = pd.to_datetime(L['d'], errors='coerce'); L['code'] = L['code'].astype(str).str.zfill(6); L = L.dropna(subset=['date']).drop_duplicates(['code', 'date']); L['lhb'] = True
F = pd.read_sql("select ts_code, ann_date, type from forecast", cb); cb.close()
F['code'] = F['ts_code'].str[:6]; F['date'] = pd.to_datetime(F['ann_date'], format='%Y%m%d', errors='coerce'); F = F.dropna(subset=['date'])
F['fc'] = np.select([F['type'].isin(['预增', '略增', '扭亏', '续盈']), F['type'].isin(['预减', '略减', '首亏', '续亏'])], ['pos', 'neg'], None)
F = F.drop_duplicates(['code', 'date'])
D = D.merge(L[['code', 'date', 'lhb']], on=['code', 'date'], how='left').merge(F[['code', 'date', 'fc']], on=['code', 'date'], how='left')
D['lhb'] = D['lhb'].fillna(False)
D = D[D['buyable'] & ~D['st']].copy()
for h in ('oo1', 'oo5'):
    D['ex' + h[2:]] = D[h] - D.groupby('date')[h].transform('mean')
lap(f"可买且非 ST 的逐日样本 {len(D):,} 行")
def nw_t(x, L=6):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
EV = {
    '全部(基准)': pd.Series(True, index=D.index),
    '当日涨停': D['lu'] == 1, '连板(今昨两日涨停)': D['lu2'] == True, '当日跌停': D['ld'] == 1, '连续两日跌停': D['ld2'] == True,
    '当日涨5%以上(未涨停)': (D['r1'] >= 0.05) & (D['lu'] == 0), '当日跌5%以上(未跌停)': (D['r1'] <= -0.05) & (D['ld'] == 0),
    '5日涨幅>=15%': D['ret5'] >= 0.15, '5日跌幅>=15%': D['ret5'] <= -0.15,
    '偏离20日线>=10%': D['bias20'] >= 0.10, '偏离20日线<=-10%': D['bias20'] <= -0.10,
    '当日上龙虎榜': D['lhb'], '当日发布业绩预告利好': D['fc'] == 'pos', '当日发布业绩预告利空': D['fc'] == 'neg',
}
print("\n超短线事件表: 信号日 T 收盘确认, T+1 开盘买入. [涨幅%] 个股平均; [超额%] 相对同日等权基准; [胜率%] 超额为正的比例; [按日超额%] 先求每个信号日的平均再按日平均; [按日t] 日度序列的 Newey-West t (滞后 6).")
rows = []
for nm, m in EV.items():
    sub = D[m]; r = {'事件': nm, '笔数': len(sub), '天数': sub['date'].nunique()}
    for h, lab in (('oo1', '1天'), ('oo5', '5天')):
        x = sub[f'ex{h[2:]}'].dropna()
        byday = x.groupby(sub.loc[x.index, 'date']).mean()
        r[f'{lab}涨幅%'] = sub.loc[x.index, h].mean() * 100; r[f'{lab}超额%'] = x.mean() * 100; r[f'{lab}胜率%'] = (x > 0).mean() * 100
        r[f'{lab}按日超额%'] = byday.mean() * 100; r[f'{lab}按日t'] = nw_t(byday.values)
    rows.append(r)
T = pd.DataFrame(rows)
print(T.round(2).set_index('事件').to_string())
print("\n逐年: 涨停 / 连板 事件 持 1 天与 5 天的按日超额% (个点):")
for nm in ('当日涨停', '连板(今昨两日涨停)', '当日跌停'):
    sub = D[EV[nm]]; out = {}
    for y, g in sub.groupby(sub['date'].dt.year):
        out[y] = " | ".join(f"{h[2:]}天 {g.groupby('date')[f'ex{h[2:]}'].mean().mean() * 100:+.2f}" for h in ('oo1', 'oo5'))
    print(f"  {nm}: " + " ; ".join(f"{k}: {v}" for k, v in out.items()))
lap("ALL DONE")
