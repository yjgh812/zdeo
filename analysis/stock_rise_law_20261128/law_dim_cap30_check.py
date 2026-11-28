# -*- coding: utf-8 -*-
"""同口径复核 (2026-11-28, v2.9): 把 v2.8 的四个新维度 (商誉 / 业绩增速 / 龙虎榜席位 / 行业内冷门) 放到与独立校验员相同的股票范围上重跑一次,
 看两边相差超过 0.5 个点的 5 个格子是否收敛. 范围 = 30 元以下 + 剔除摘牌前最后 35 个交易日 (校验员用的范围, 385,779 股票-月).
 口径同 law_dim_1.py (超额 = 个股收益 - 同日全体可买股票等权平均; 月度序列的 Newey-West t). 只读, 只打印."""
import os, sqlite3, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
EVT = r"D:\zcodesj\event_calendar.db"; PIT = r"D:\zcodesj\factor_pit.db"; FUND = r"D:\workbuddyspace\databases\fundamental_data.db"
def ro(p): return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
def nw_t(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"))
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U = U[(U['px'] <= 30) & ~((U['tail35'] == 1) & ((U['exited'] == 1) | U['name'].astype(str).str.startswith('退')))].copy().reset_index(drop=True)
UM = {h: U.groupby('date')[f'fwd{h}'].mean() for h in (20, 60, 250)}
PER = (('全样本', None, None), ('2017~2020', None, '2020-12-31'), ('2021起', '2020-12-31', None))
def stat(mask, name, hs=(20, 60, 250)):
    z = U[mask.fillna(False)]; out = []
    for per, lo, hi in PER:
        zz = z[z['date'] > lo] if lo else z
        if hi: zz = zz[zz['date'] <= hi]
        if len(zz) < 100: continue
        rec = {'分组': name, '期间': per, '股票月': len(zz)}
        for h in hs:
            b = zz.groupby('date')[f'fwd{h}'].mean(); ex = (b - UM[h].reindex(b.index)).dropna()
            rec[f'{h}日月均超额'] = ex.mean() * 100; rec[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0))
        out.append(rec)
    return out
key = U[['code', 'date']].reset_index().sort_values('date')
rows = []
# 商誉
c = ro(EVT); G = pd.read_sql("select code, report_date, pit_avail_date, gw_to_net_assets from goodwill_stock_hist where gw_to_net_assets is not null", c); c.close()
G['code'] = G['code'].astype(str).str.zfill(6); G['pa'] = pd.to_datetime(G['pit_avail_date'].astype(str), errors='coerce')
G = G.dropna(subset=['pa']).sort_values('pa').drop_duplicates(['code', 'pa', 'report_date'], keep='last')
mm = pd.merge_asof(key, G[['code', 'pa', 'gw_to_net_assets']].sort_values('pa'), left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=550))
g = mm.set_index('index')['gw_to_net_assets'].reindex(U.index)
for nm, m in (('商誉 0~5%', (g > 0) & (g <= 0.05)), ('商誉 20%~50%', (g > 0.20) & (g <= 0.50)), ('商誉 50%~100%', (g > 0.50) & (g <= 1.0))):
    rows += stat(m, nm)
lap("商誉")
# 业绩增速
c = ro(PIT); A = pd.read_sql("select code, report_date, pit_avail_date, eps, sps from stock_factors_fundamental_pit_v2 where substr(report_date,5,4)='1231' and pit_avail_date is not null", c); c.close()
A['code'] = A['code'].astype(str).str.zfill(6); A['y'] = A['report_date'].astype(str).str[:4].astype(int); A['pa'] = pd.to_datetime(A['pit_avail_date'].astype(str), format='%Y%m%d', errors='coerce')
A = A.dropna(subset=['pa']).sort_values(['code', 'y']).drop_duplicates(['code', 'y'])
A['eps_p'] = A.groupby('code')['eps'].shift(1); A['sps_p'] = A.groupby('code')['sps'].shift(1); A['y_p'] = A.groupby('code')['y'].shift(1)
ok = (A['y'] == A['y_p'] + 1) & (A['eps'] > 0) & (A['eps_p'] > 0) & (A['sps'] > 0) & (A['sps_p'] > 0)
A['g_eps'] = np.where(ok, A['eps'] / A['eps_p'] - 1, np.nan); A['g_sps'] = np.where(ok, A['sps'] / A['sps_p'] - 1, np.nan)
A = A.dropna(subset=['g_eps', 'g_sps']).sort_values('pa')
mm = pd.merge_asof(key, A[['code', 'pa', 'g_eps', 'g_sps']].sort_values('pa'), left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=550))
gs = mm.set_index('index')['g_sps'].reindex(U.index)
r = gs.groupby(U['date']).rank(pct=True, method='first')
rows += stat(r > 0.80, '每股营收同比最高档')
lap("增速")
# 龙虎榜席位
c = ro(FUND); S = pd.read_sql("select trade_date, ts_code, side, operate_dept_name, buy, sell, net from lhb_seat_detail where trade_date>='2015-12-01'", c); c.close()
S['code'] = S['ts_code'].astype(str).str[:6].str.zfill(6); S['d'] = pd.to_datetime(S['trade_date'])
S = S.drop_duplicates(['code', 'd', 'side', 'operate_dept_name', 'buy', 'sell']); S = S[~S['operate_dept_name'].isin(['深股通专用', '沪股通专用'])].copy()
S['inst'] = np.where(S['operate_dept_name'] == '机构专用', S['net'].fillna(0), 0.0); S['retail'] = np.where(S['operate_dept_name'].astype(str).str.contains('拉萨'), S['net'].fillna(0), 0.0); S['n'] = 1
E = S.groupby(['code', 'd'], as_index=False)[['inst', 'retail', 'n']].sum().sort_values('d')
for col in ('inst', 'retail', 'n'): E['c_' + col] = E.groupby('code')[col].cumsum()
k1 = key.sort_values('date'); k2 = key.assign(date2=key['date'] - pd.Timedelta(days=30)).sort_values('date2')
Ecs = E[['code', 'd', 'c_inst', 'c_retail', 'c_n']].sort_values('d')
a = pd.merge_asof(k1, Ecs, left_on='date', right_on='d', by='code', direction='backward').set_index('index').sort_index()
b = pd.merge_asof(k2, Ecs, left_on='date2', right_on='d', by='code', direction='backward').set_index('index').sort_index().reindex(a.index)
W = a[['c_inst', 'c_retail', 'c_n']].fillna(0) - b[['c_inst', 'c_retail', 'c_n']].fillna(0)
any_ = (W['c_n'] > 0).reindex(U.index).fillna(False); wi = W['c_inst'].reindex(U.index).fillna(0); wr = W['c_retail'].reindex(U.index).fillna(0)
rows += stat(any_ & (wi > 0), '龙虎榜·机构席位净买入'); rows += stat(any_ & (wr > 0) & (wi <= 0), '龙虎榜·东财拉萨席位净买入且机构未净买'); rows += stat(any_ & ~((wi > 0) | ((wr > 0) & (wi <= 0))), '龙虎榜·其它上榜')
lap("席位")
# 行业内冷门
cnt = U.groupby(['date', 'industry'])['code'].transform('size'); rind = U.groupby(['date', 'industry'])['amt20'].rank(pct=True, method='first')
rows += stat((cnt >= 20) & (rind <= 0.20), '行业内冷门20%')
R = pd.DataFrame(rows)
print(f"股票范围: 30 元以下 + 剔除摘牌前 35 行 = {len(U):,} 股票-月 (校验员 385,779)")
for h in (20, 60, 250):
    print(f"\n-- 持有 {h} 日: 月均超额 (校正 t), 同口径重跑 --")
    print(R.pivot(index='分组', columns='期间', values=[f'{h}日月均超额', f'{h}日校正t']).round(2).to_string())
print("\n股票月:"); print(R.pivot(index='分组', columns='期间', values='股票月').to_string())
lap("ALL DONE"); print("EXIT=0")
