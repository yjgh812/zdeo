# -*- coding: utf-8 -*-
"""分钟线库对账审计 (2026-11-28, 只读): 用逐日行情库 (baostock_daily.db, 不复权) 当裁判, 逐只股票、逐个交易日核对本地 5 分钟线库
 (dragon_quant_meta.db 表 stock_minute_5) 聚合到日之后的收盘价与成交量. 只打印, 不写任何库.
 起因: 个股上涨规律研究的分时维度检验里, "低开高走之后跑输"一度被归因于除权除息日; 追查后查明是分钟线库有若干交易日的行被写成了
 "当天 + 之后某天" 的叠加 (每根 5 分钟线: 开盘取当天、收盘取后者、最高取两者较高、最低取两者较低、成交量相加), 已用逐日行情库逐只核对.
 成因 (读源码确认): update_minute_from_tdx.py 的 _aggregate_m5 按 (代码, 5 分钟时间槽) 分组、不带队列日期, 一次补多个交易日时几天的 1 分钟线被并进第一天.
 判定口径 (两边都有的代码): 收盘像当日 = 分钟线 15:00 收盘 / 逐日源当日收盘 - 1 的绝对值 < 0.3%;
   量像当日 = 分钟线成交量合计 / 逐日源当日成交量 - 1 的绝对值 < 2%; 量像两日和 = 分钟线成交量合计 / (当日 + 下一交易日成交量) - 1 的绝对值 < 2%.
 注意: 逐日行情库 2026-08-18 之前不覆盖创业板 300344 以后与全部 301 代码, 所以这里只核对共同代码; 要查别的时段改 START / END."""
import sqlite3
import numpy as np, pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 400)
META = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"; BSD = r"D:\workbuddyspace\data\baostock\baostock_daily.db"
START, END = "20260105", "20261130"
PRE = "('000','001','002','003','300','301','302','600','601','603','605')"
cm = sqlite3.connect("file:%s?mode=ro" % META, uri=True)
M = pd.read_sql("select code, date, sum(volume) mv, sum(case when time=1500 then close end) mc, sum(case when time=935 then open end) mo, max(high) mh, min(low) ml "
                "from stock_minute_5 where date>=? and date<=? and substr(code,1,3) in " + PRE + " group by code, date", cm, params=(START, END)); cm.close()
M['code'] = M['code'].astype(str).str.zfill(6)
cb = sqlite3.connect("file:%s?mode=ro" % BSD, uri=True)
B = pd.read_sql("select code, date, open, high, low, close, volume from daily where date>=? and date<=?", cb, params=("-".join([START[:4], START[4:6], START[6:]]), "-".join([END[:4], END[4:6], END[6:]]))); cb.close()
B['code'] = B['code'].astype(str).str.zfill(6); B['date'] = B['date'].str.replace('-', '').astype(int)
B = B.sort_values(['code', 'date'])
B['close_nxt'] = B.groupby('code')['close'].shift(-1); B['vol_nxt'] = B.groupby('code')['volume'].shift(-1)     # 同一只股票在逐日源里的下一个交易日
T = M.merge(B, on=['code', 'date'], how='inner')
T = T[(T['volume'] > 0) & T['close_nxt'].notna() & T['vol_nxt'].notna()]
T['像当日'] = (T['mc'] / T['close'] - 1).abs() < 0.003
T['像次日'] = (T['mc'] / T['close_nxt'] - 1).abs() < 0.003
T['量像两日和'] = (T['mv'] / (T['volume'] + T['vol_nxt']) - 1).abs() < 0.02
T['量像当日'] = (T['mv'] / T['volume'] - 1).abs() < 0.02
g = T.groupby('date').agg(n=('像当日', 'size'), 收盘像当日=('像当日', 'mean'), 收盘像次日=('像次日', 'mean'), 量像两日和=('量像两日和', 'mean'), 量像当日=('量像当日', 'mean'))
g[['收盘像当日', '收盘像次日', '量像两日和', '量像当日']] *= 100
print(f"共同代码-日 {len(T):,}, {len(g)} 个交易日 ({g.index.min()} ~ {g.index.max()})")
print("正常交易日的四项 (%): 收盘像当日≈99, 收盘像次日≈随机重合, 量像两日和≈0, 量像当日≈99")
bad = g[(g['量像两日和'] > 5) | (g['收盘像当日'] < 97)]
print("\n对不上的交易日:"); print(bad.round(1).to_string())
ok = g.drop(bad.index)
print("\n其余交易日四项的范围 (%): 最小 / 中位"); print(ok[['收盘像当日', '收盘像次日', '量像两日和', '量像当日']].agg(['min', 'median']).round(1).to_string())
for d in bad.index:
    s = T[T['date'] == d]
    print(f"{d}: 像两日和 {int(s['量像两日和'].sum())} 只 (其中收盘像次日 {int((s['量像两日和'] & s['像次日']).sum())}); 不像两日和的 {int((~s['量像两日和']).sum())} 只 (其中收盘像当日 {int((~s['量像两日和'] & s['像当日']).sum())}); "
          f"分钟线成交量 / 逐日源当日成交量的中位 {float((s['mv'] / s['volume']).median()):.2f}")
# 个股级污染: 整天正常的交易日里, 个别股票的分钟线与日线对不上 (收盘对不上, 或成交量不是日线的 0.85~1.15 倍)
okd = T[T['date'].isin(ok.index)].copy()
okd['坏'] = (~okd['像当日']) | ~((okd['mv'] / okd['volume']).between(0.85, 1.15))
nbad = okd.groupby('date')['坏'].sum()
print(f"\n其余交易日里的个股级污染: 共 {int(okd['坏'].sum()):,} 个股票-日 (占 {okd['坏'].mean() * 100:.2f}%), 出现在 {int((nbad > 0).sum())} 个交易日; 按月:")
print(okd[okd['坏']].assign(m=lambda x: x['date'].astype(str).str[:6]).groupby('m').size().to_string())
vc = okd[okd['坏']].groupby('code').size().sort_values(ascending=False)
print(f"涉及 {len(vc)} 个代码; 其中出现 20 天以上的 {int((vc >= 20).sum())} 个 (2026-11-28 校验员查明: 是同编号的上证指数行情写进了深市 000 开头的股票):")
print(vc[vc >= 20].to_string())
# 逐根 K 线看两个例子: 叠加日 的每根线 与 次日 的每根线
cm = sqlite3.connect("file:%s?mode=ro" % META, uri=True)
for cd, d_bad, d_next in (('600338', 20260714, 20260715), ('603726', 20260723, 20260724), ('600338', 20260107, 20260112)):
    a = pd.read_sql("select time, open, high, low, close, volume from stock_minute_5 where code=? and date=? order by time", cm, params=(cd, d_bad)).set_index('time')
    b = pd.read_sql("select time, open, high, low, close, volume from stock_minute_5 where code=? and date=? order by time", cm, params=(cd, d_next)).set_index('time')
    j = a.join(b, lsuffix='_a', rsuffix='_b')
    print(f"\n逐根 K 线 {cd}: 标注日 {d_bad} (_a) 对 次一交易日 {d_next} (_b); 根数 {len(a)} / {len(b)}")
    print(f"  收盘相等的根数 {int((j['close_a'] == j['close_b']).sum())}; 开盘相等的根数 {int((j['open_a'] == j['open_b']).sum())}; "
          f"标注日成交量合计 {a['volume'].sum():,.0f}, 次日 {b['volume'].sum():,.0f}; 标注日最高 {a['high'].max():.2f} / 最低 {a['low'].min():.2f}, 次日最高 {b['high'].max():.2f} / 最低 {b['low'].min():.2f}")
    print(j.iloc[[0, 1, 2, 23, 24, 46, 47]][['open_a', 'high_a', 'low_a', 'close_a', 'volume_a', 'open_b', 'high_b', 'low_b', 'close_b', 'volume_b']].round(2).to_string())
cm.close()
print("\nEXIT=0")
