# -*- coding: utf-8 -*-
"""分时维度·提取 (2026-11-28): 从本地 5 分钟线库提取 2026-01 起每个股票-日的日内特征, 写系统临时目录 parquet. 只读数据库; 只写系统临时目录.
 数据家底 (实测): dragon_quant_meta.db 表 stock_minute_5 在 2020~2025 年每天只有约 560~680 个代码 (系统跟踪的小范围),
   2026-01 起约 5,200 个代码、2026-08 起约 9,000 个代码 (含基金等), 所以只能做 2026 年的短样本研究.
 每根 K 线的 time 是该 bar 的结束时刻 (935 = 09:30~09:35 … 1500 = 14:55~15:00).
 日内特征 (全部用当日及之前的数据):
   gap 隔夜跳空 = 首根 bar 开盘 / 昨收 - 1 ; open30 开盘半小时 = 10:00 收盘 / 开盘 - 1 ; am 上午 = 11:30 收盘 / 10:00 收盘 - 1 ;
   pm_open 下午开盘 = 13:05 这根 bar 的开盘 / 11:30 收盘 - 1 ; tail30 尾盘半小时 = 收盘 / 14:30 收盘 - 1 ; day_ret = 收盘 / 昨收 - 1 ;
   clv 收盘在当日区间的位置 = (收 - 最低) / (最高 - 最低) ; tail_vs / open_vs / am_vs = 尾盘半小时 / 开盘半小时 / 上午 成交量占全天的比例 ;
   rv = 5 分钟对数收益标准差 x sqrt(48) (日内已实现波动). complete = 该股当日至少 46 根 bar 且有 15:00 收盘."""
import os, sqlite3, time
import numpy as np, pandas as pd
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
META = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT = r"C:\Users\Administrator\AppData\Local\Temp\law_intraday_daily.parquet"
PRE = "('000','001','002','003','300','301','302','600','601','603','605')"
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
days = [str(r[0]) for r in cq.execute("select distinct date from stock_daily_meta_qfq where date>='20260105' and length(code)=6 and substr(code,1,3) in " + PRE + " order by date")]; cq.close()
cm = sqlite3.connect("file:%s?mode=ro" % META, uri=True)
first_day = int(cm.execute("select min(date) from stock_minute_5 where date>='20260101'").fetchone()[0])
days = [d for d in days if int(d) >= first_day]
print(f"交易日 {len(days)} 个: {days[0]} ~ {days[-1]} (5 分钟库 2026 年起最早 {first_day})")
BARS = [935, 940, 945, 950, 955, 1000, 1005, 1010, 1015, 1020, 1025, 1030, 1035, 1040, 1045, 1050, 1055, 1100, 1105, 1110, 1115, 1120, 1125, 1130,
        1305, 1310, 1315, 1320, 1325, 1330, 1335, 1340, 1345, 1350, 1355, 1400, 1405, 1410, 1415, 1420, 1425, 1430, 1435, 1440, 1445, 1450, 1455, 1500]
O30 = [b for b in BARS if b <= 1000]; AM = [b for b in BARS if b <= 1130]; T30 = [b for b in BARS if b >= 1435]
parts = []; prev_close = {}; n_rows = 0
for k, d in enumerate(days):
    x = pd.read_sql("select code, time, open, high, low, close, volume from stock_minute_5 where date=? and substr(code,1,3) in " + PRE, cm, params=(int(d),))
    if x.empty:
        continue
    x = x[x['time'].isin(BARS)]
    close = x.pivot(index='code', columns='time', values='close').reindex(columns=BARS)
    volume = x.pivot(index='code', columns='time', values='volume').reindex(columns=BARS).fillna(0.0)
    high = x.pivot(index='code', columns='time', values='high').reindex(columns=BARS).max(axis=1)
    low = x.pivot(index='code', columns='time', values='low').reindex(columns=BARS).min(axis=1)
    xs = x.sort_values(['code', 'time'], kind='stable')
    day_open = xs.groupby('code', sort=False)['open'].first()
    pm_open = xs[xs['time'] == 1305].set_index('code')['open']
    nbar = close.notna().sum(axis=1)
    f = pd.DataFrame({'date': int(d), 'code': close.index}).set_index('code')
    f['complete'] = (nbar >= 46) & close[1500].notna()
    f['nbars'] = nbar
    f['open'] = day_open; f['close'] = close[1500]; f['high'] = high; f['low'] = low
    pc = pd.Series(prev_close).reindex(f.index)
    f['gap'] = day_open / pc - 1; f['open30'] = close[1000] / day_open - 1; f['am'] = close[1130] / close[1000] - 1
    f['pm_open'] = pm_open / close[1130] - 1; f['tail30'] = close[1500] / close[1430] - 1; f['day_ret'] = close[1500] / pc - 1
    rng = (high - low).where(high > low)
    f['clv'] = ((close[1500] - low) / rng).clip(0, 1)
    vt = volume.sum(axis=1).where(lambda s: s > 0)
    f['tail_vs'] = volume[T30].sum(axis=1) / vt; f['open_vs'] = volume[O30].sum(axis=1) / vt; f['am_vs'] = volume[AM].sum(axis=1) / vt
    lr = np.log(close.where(close > 0)).diff(axis=1)
    f['rv'] = lr.std(axis=1, skipna=True) * np.sqrt(48)
    f['vol'] = volume.sum(axis=1)
    parts.append(f.reset_index()); n_rows += len(f)
    prev_close = close[1500].dropna().to_dict()
    if (k + 1) % 20 == 0 or k == len(days) - 1:
        lap(f"{d}: 累计 {n_rows:,} 股票-日, 当日 {len(f):,} 个代码, 完整 {int(f['complete'].sum()):,}")
cm.close()
D = pd.concat(parts, ignore_index=True)
D.to_parquet(OUT, index=False)
print(f"已写 {OUT}: {len(D):,} 行, {D['code'].nunique():,} 个代码, {D['date'].nunique()} 个交易日; 完整股票-日 {int(D['complete'].sum()):,}; gap 可算 (有昨收) {int(D['gap'].notna().sum()):,}")
print("EXIT=0")
