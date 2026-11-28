# -*- coding: utf-8 -*-
"""只读核对 (2026-11-29, 第六轮校验后): 独立校验员提出的两条数据质量线索, 写进总账前主 agent 自己核实. 只读 dragon_quant.db / dragon_quant_meta.db / 系统临时目录面板; 只打印.
 1) 项目指标表 sue_oacc 里代码不足 6 位的行: 有多少、与同号的 6 位代码是否同一段时间都有记录、同日的数值是否相同 (判断是"少了前缀的创业板代码"还是"同一只股票的另一种写法"),
    以及 law_r6_sue.py 第一版按补零到 6 位处理后, 面板里最多有多少股票-月的应计值来自这些行 (让四位代码的行排在同日同码的最后, 即脚本现状下错配的最坏情况);
    再把这些行全部丢弃后重算应计五档, 与第一版的数字对照."""
import numpy as np, pandas as pd
import law_r6_lib as L
DQ = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"; META = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"
c = L.ro(DQ); O = pd.read_sql("select code, trade_date, oacc_proxy, sue from sue_oacc where trade_date>='20160101'", c); c.close()
raw = O['code'].astype(str); short = raw.str.len() != 6
print(f"sue_oacc 2016 年起 {len(O):,} 行; 代码不是 6 位的 {int(short.sum()):,} 行 ({short.mean() * 100:.3f}%), 位数分布 {raw.str.len().value_counts().sort_index().to_dict()}, 其中四位代码 {raw[short & (raw.str.len() == 4)].nunique()} 个")
S = O[short].copy(); S['snap'] = pd.to_datetime(S['trade_date'].astype(str), format='%Y%m%d', errors='coerce')
print("  四位代码 (按行数前 10):", S['code'].value_counts().head(10).to_dict(), "| 四位代码行的日期个数", S['snap'].nunique(), "| 有应计值", int(S['oacc_proxy'].notna().sum()), "/ 有 SUE 值", int(S['sue'].notna().sum()))
same = diff = 0; coexist = 0
for k, a in S.groupby('code'):
    b = O[raw == k.zfill(6)]
    if len(b) == 0: continue
    coexist += 1
    j = a.merge(b, on='trade_date', suffixes=('_s', '_6'))
    eq = np.isclose(j['oacc_proxy_s'], j['oacc_proxy_6'], rtol=1e-9, atol=1e-12) | (j['oacc_proxy_s'].isna() & j['oacc_proxy_6'].isna())
    same += int(eq.sum()); diff += int((~eq).sum())
print(f"  313 个四位代码里, 补零后的 6 位代码在表里也有记录的 {coexist} 个; 这些同码同日的记录对比: 应计数值相同 {same} 对, 不同 {diff} 对 -> {'同一只股票的两种写法' if diff == 0 else '不是同一只股票 (数值不同)'}")
# ---- 面板里有多少股票-月的应计来自这些行 (最坏情况) ----
U = L.load_universe(); key = U[['code', 'date']].reset_index().sort_values('date').rename(columns={'code': 'code6'})
O['code6'] = raw.str.zfill(6); O['short'] = short.values; O['snap'] = pd.to_datetime(O['trade_date'].astype(str), format='%Y%m%d', errors='coerce')
O = O.dropna(subset=['snap']).sort_values(['snap', 'code6', 'short'])
mm = pd.merge_asof(key, O[['code', 'code6', 'snap', 'oacc_proxy', 'sue', 'short']].rename(columns={'sue': 'sue_proj'}), left_on='date', right_on='snap', by='code6', direction='backward', tolerance=pd.Timedelta(days=200)).set_index('index')
has = mm['oacc_proxy'].notna().values; from_short = has & mm['short'].astype('boolean').fillna(False).astype(bool).values
print(f"面板 {len(U):,} 股票-月: 取到应计的 {int(has.sum()):,}, 其中来自不足 6 位代码行的最多 {int(from_short.sum()):,} ({from_short.sum() / max(has.sum(), 1) * 100:.3f}%), 涉及股票 {mm.loc[from_short, 'code6'].nunique()} 只")
# ---- 丢弃不足 6 位的行之后重算应计五档 ----
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
def acc(V, lab):
    V = V.copy(); V['应计档'] = L.quint(V, 'oacc', 5, lambda x: nm5[x])
    T = pd.concat([L.basket(V, V['应计档'] == k, "应计 " + k) for k in nm5.values()], ignore_index=True)
    r = T[T['期间'] == '全样本'].set_index('分组')
    print(f"  {lab}: 取到应计 {int(V['oacc'].notna().sum()):,} 股票-月; 五档月均超额 持 20 日 " + " / ".join(f"{r.loc['应计 ' + k, '20日月均超额']:+.2f}" for k in nm5.values()) + " | 持 60 日 " + " / ".join(f"{r.loc['应计 ' + k, '60日月均超额']:+.2f}" for k in nm5.values()) +
          " | 持 120 日 " + " / ".join(f"{r.loc['应计 ' + k, '120日月均超额']:+.2f}" for k in nm5.values()) + " | 持 250 日 " + " / ".join(f"{r.loc['应计 ' + k, '250日月均超额']:+.2f}" for k in nm5.values()))
    F = L.fm(V.assign(**{'oacc_x': V['oacc']}), ['ex20', 'ex60', 'ex120', 'ex250'], ['oacc_x', 'lamt'] if 'lamt' in V else ['oacc_x'])
    if 'lamt' in V: print("     秩回归 (应计 + 对数成交额) 应计系数 / t: " + " / ".join(f"{row['因变量']} {row['系数']:+.3f} ({row['t']:+.1f})" for _, row in F[F['自变量'] == 'oacc_x'].iterrows()))
U['lamt'] = np.log(U['amt20'].clip(lower=1)); V1 = U.copy(); V1['oacc'] = mm['oacc_proxy'].reindex(U.index).values
acc(V1, "第一版做法 (四位代码补零到 6 位, 且让它排在同日同码最后)")
O2 = O[~O['short']]; mm2 = pd.merge_asof(key, O2[['code6', 'snap', 'oacc_proxy']].sort_values(['snap', 'code6']), left_on='date', right_on='snap', by='code6', direction='backward', tolerance=pd.Timedelta(days=200)).set_index('index')
V2 = U.copy(); V2['oacc'] = mm2['oacc_proxy'].reindex(U.index).values
acc(V2, "改正后 (丢弃不足 6 位的行)")
# ---- 行业映射 ----
c = L.ro(META); M = pd.read_sql("select code, sector_name from stock_sector_sw1", c); c.close()
g = M.assign(c6=M['code'].astype(str).str[-6:]).groupby('sector_name')['c6'].nunique().sort_values()
print(f"stock_sector_sw1 {len(M)} 行, {M['sector_name'].nunique()} 个行业; 代码数最少的 5 个行业:", {k: int(v) for k, v in g.head(5).items()})
print("  代码数最多的 3 个行业:", {k: int(v) for k, v in g.tail(3).items()})
lowc = M[M['sector_name'] == g.index[0]]; print(f"  '{g.index[0]}' 的代码:", lowc['code'].tolist()[:10])
print("EXIT=0")
