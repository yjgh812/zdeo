# -*- coding: utf-8 -*-
"""任务书续篇 D1 (2026-11-28): 补测四个此前没检验过的维度 (只读, 只打印).
 宇宙与口径同知识库: 月末面板 2017-01~2026-10, 主板+创业板, 行情满 240 行, T+1 买得到, 非当日 ST (逐日源, 2021 年起);
   超额 = 个股收益 - 同日全体可买股票等权平均; 月度序列的 t 用 Newey-West 校正 (滞后 = 持有期/20 - 1); 两种胜率 (个股 / 月度).
 (1) 商誉占净资产比: event_calendar.db goodwill_stock_hist (2016 年报起), 按可见日 (pit_avail_date = 公告日) 做向后匹配, 只用信号日之前已公开的记录.
 (2) 业绩增速: 用 factor_pit.db 的年报 (12-31) 记录按法定披露截止日推同比 —— 两年都盈利才算 (EPS 口径与每股营收口径); 不用任何未滞后数据.
 (3) 龙虎榜席位类型: fundamental_data.db lhb_seat_detail (2010 起); 信号日前 30 个自然日内的上榜事件按席位归类. 沪深股通席位属北向资金, 项目已全线退役, 不使用.
 (4) 行业内冷门: 冷门 (成交额最低 20%) 是不是行业构成的产物 —— 行业内排名最低 20% 的篮子, 以及冷门篮子相对自己行业的超额."""
import os, time, sqlite3, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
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
for h in (20, 60, 250):
    U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
UM = {h: U.groupby('date')[f'fwd{h}'].mean() for h in (20, 60, 250)}
PERIODS = (('全样本', None, None), ('2017~2020', None, '2020-12-31'), ('2021起', '2020-12-31', None))
def basket(mask, name, extra=None):
    """mask: U 上的布尔掩码. extra: 可选, 另一个同长度的数值列 (如相对自己行业的超额) 的名字 -> 列."""
    m = mask.fillna(False) if hasattr(mask, 'fillna') else mask
    z = U[m]; rows = []
    for per, lo, hi in PERIODS:
        zz = z[z['date'] > lo] if lo else z
        if hi: zz = zz[zz['date'] <= hi]
        if len(zz) < 200: continue
        rec = {'分组': name, '期间': per, '股票月': len(zz)}
        for h in (20, 60, 250):
            b = zz.groupby('date')[f'fwd{h}'].mean(); ex = (b - UM[h].reindex(b.index)).dropna()
            rec[f'{h}日个股超额'] = zz[f'ex{h}'].mean() * 100; rec[f'{h}日个股胜率%'] = (zz[f'ex{h}'] > 0).mean() * 100
            rec[f'{h}日月均超额'] = ex.mean() * 100; rec[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0)); rec[f'{h}日月度胜率%'] = (ex > 0).mean() * 100
        rows.append(rec)
    return pd.DataFrame(rows)
def show(T, title):
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8)
    if T is None or T.empty or '分组' not in T.columns:
        print("  (样本不足, 没有可展示的分组)"); return
    for h in (20, 60, 250):
        print(f"  -- 持有 {h} 日: 个股平均超额 / 个股胜率% | 月均超额 / 校正 t / 月度胜率% --")
        print(T.pivot(index='分组', columns='期间', values=[f'{h}日个股超额', f'{h}日个股胜率%', f'{h}日月均超额', f'{h}日校正t', f'{h}日月度胜率%']).round(2).to_string())
    print("  股票月:"); print(T.pivot(index='分组', columns='期间', values='股票月').to_string())
def quint(col, k, fmt):
    r = U.groupby('date')[col].rank(pct=True, method='first'); b = np.minimum(np.ceil(r * k), k)
    return b.map(lambda x: fmt(int(x)) if x == x else np.nan)
# ================= (1) 商誉 =================
c = ro(EVT)
G = pd.read_sql("select code, report_date, pit_avail_date, gw_to_net_assets from goodwill_stock_hist where gw_to_net_assets is not null", c); c.close()
G['code'] = G['code'].astype(str).str.zfill(6); G['pa'] = pd.to_datetime(G['pit_avail_date'].astype(str), errors='coerce')      # 库里存的是 YYYY-MM-DD
G = G.dropna(subset=['pa']).sort_values(['pa', 'code']).drop_duplicates(['code', 'pa', 'report_date'], keep='last')
key = U[['code', 'date']].reset_index().sort_values('date')
mm = pd.merge_asof(key, G[['code', 'pa', 'gw_to_net_assets']].sort_values('pa'), left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=550))
U['gw'] = mm.set_index('index')['gw_to_net_assets']
g = U['gw']
print(f"商誉记录 {len(G):,} 条 ({G['pa'].min().date()} ~ {G['pa'].max().date()}); 面板里能取到'信号日前已公开'商誉比例的股票-月 {int(g.notna().sum()):,} ({g.notna().mean() * 100:.1f}%)")
U['商誉档'] = np.select([g.isna(), g <= 0, g <= 0.05, g <= 0.20, g <= 0.50, g <= 1.0], ['无记录', '无商誉', '0~5%', '5%~20%', '20%~50%', '50%~100%'], '超100%')
T = pd.concat([basket(U['商誉档'] == k, k) for k in ['无商誉', '0~5%', '5%~20%', '20%~50%', '50%~100%', '超100%']], ignore_index=True) if U['gw'].notna().any() else None
show(T, "商誉占净资产比 (信号日前已公开的最近一期): 超额 (个点)")
jan = U[U['date'].dt.month == 1]
T = pd.concat([basket((U['商誉档'] == k) & (U['date'].dt.month == 1), k) for k in ['无商誉', '0~5%', '5%~20%', '20%~50%', '50%~100%', '超100%']], ignore_index=True)
show(T, "同上, 只看一月的信号 (年报预告与商誉减值集中期)")
lap("商誉完成")
# ================= (2) 业绩增速 =================
c = ro(PIT)
A = pd.read_sql("select code, report_date, pit_avail_date, eps, sps from stock_factors_fundamental_pit_v2 where substr(report_date,5,4)='1231' and pit_avail_date is not null", c); c.close()
A['code'] = A['code'].astype(str).str.zfill(6); A['y'] = A['report_date'].astype(str).str[:4].astype(int); A['pa'] = pd.to_datetime(A['pit_avail_date'].astype(str), format='%Y%m%d', errors='coerce')
A = A.dropna(subset=['pa']).sort_values(['code', 'y']).drop_duplicates(['code', 'y'])
A['eps_p'] = A.groupby('code')['eps'].shift(1); A['sps_p'] = A.groupby('code')['sps'].shift(1); A['y_p'] = A.groupby('code')['y'].shift(1)
ok = (A['y'] == A['y_p'] + 1) & (A['eps'] > 0) & (A['eps_p'] > 0) & (A['sps'] > 0) & (A['sps_p'] > 0)
A['g_eps'] = np.where(ok, A['eps'] / A['eps_p'] - 1, np.nan); A['g_sps'] = np.where(ok, A['sps'] / A['sps_p'] - 1, np.nan)
A = A.dropna(subset=['g_eps', 'g_sps']).sort_values('pa')
mm = pd.merge_asof(key, A[['code', 'pa', 'g_eps', 'g_sps']].sort_values('pa'), left_on='date', right_on='pa', by='code', direction='backward', tolerance=pd.Timedelta(days=550))
U['g_eps'] = mm.set_index('index')['g_eps'].reindex(U.index).values; U['g_sps'] = mm.set_index('index')['g_sps'].reindex(U.index).values
print(f"\n年报同比记录 {len(A):,} 条 (两年都盈利的才计入; {A['y'].min()}~{A['y'].max()} 年报); 面板里可取到的股票-月 {int(U['g_eps'].notna().sum()):,} ({U['g_eps'].notna().mean() * 100:.1f}%)")
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
U['EPS增速档'] = quint('g_eps', 5, lambda x: nm5[x]); U['营收增速档'] = quint('g_sps', 5, lambda x: nm5[x])
T = pd.concat([basket(U['EPS增速档'] == k, "EPS同比 " + k) for k in nm5.values()] + [basket(U['营收增速档'] == k, "每股营收同比 " + k) for k in nm5.values()], ignore_index=True) if U['g_eps'].notna().any() else None
show(T, "业绩增速 (年报同比, 按法定披露截止日滞后; EPS 同比 = 五档 / 每股营收同比 = 五档): 超额 (个点)")
print("  EPS同比五档的切点 (各月分位切点的中位数):", U.groupby('date')['g_eps'].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(3).to_dict())
lap("增速完成")
# ================= (3) 龙虎榜席位类型 =================
c = ro(FUND)
S = pd.read_sql("select trade_date, ts_code, side, operate_dept_name, buy, sell, net from lhb_seat_detail where trade_date>='2015-12-01'", c); c.close()
S['code'] = S['ts_code'].astype(str).str[:6].str.zfill(6); S['d'] = pd.to_datetime(S['trade_date'])
S = S.drop_duplicates(['code', 'd', 'side', 'operate_dept_name', 'buy', 'sell'])
n_all = len(S); S = S[~S['operate_dept_name'].isin(['深股通专用', '沪股通专用'])].copy()
S['inst'] = np.where(S['operate_dept_name'] == '机构专用', S['net'].fillna(0), 0.0)
S['retail'] = np.where(S['operate_dept_name'].astype(str).str.contains('拉萨'), S['net'].fillna(0), 0.0)
S['anet'] = S['net'].fillna(0).abs()
E = S.groupby(['code', 'd'], as_index=False)[['inst', 'retail', 'anet']].sum()
E['n'] = 1; E = E.sort_values('d')
for col in ('inst', 'retail', 'anet', 'n'): E['c_' + col] = E.groupby('code')[col].cumsum()
print(f"\n龙虎榜席位明细 2016 起 {n_all:,} 行 -> 去掉沪深股通席位、去重后 {len(S):,} 行, 事件 (代码×日) {len(E):,} 个; 机构专用净买额合计 {S['inst'].sum() / 1e8:,.0f} 亿, 东财拉萨系营业部净买额合计 {S['retail'].sum() / 1e8:,.0f} 亿")
k1 = key.sort_values('date'); k2 = key.assign(date2=key['date'] - pd.Timedelta(days=30)).sort_values('date2')
a = pd.merge_asof(k1, E[['code', 'd', 'c_inst', 'c_retail', 'c_anet', 'c_n']].sort_values('d'), left_on='date', right_on='d', by='code', direction='backward')
b = pd.merge_asof(k2, E[['code', 'd', 'c_inst', 'c_retail', 'c_anet', 'c_n']].sort_values('d'), left_on='date2', right_on='d', by='code', direction='backward')
a = a.set_index('index').sort_index(); b = b.set_index('index').sort_index().reindex(a.index)
W = a[['c_inst', 'c_retail', 'c_anet', 'c_n']].fillna(0) - b[['c_inst', 'c_retail', 'c_anet', 'c_n']].fillna(0)
W.columns = ['w_inst', 'w_retail', 'w_anet', 'w_n']; U = pd.concat([U, W.reindex(U.index)], axis=1)
any_ = U['w_n'] > 0
print(f"信号日前 30 个自然日内有上榜记录的股票-月 {int(any_.sum()):,} (面板原口径 lhb_20d 为 {int(U['lhb_20d'].sum()):,}; 两者同时为真的 {int((any_ & U['lhb_20d']).sum()):,})")
U['席位档'] = np.select([~any_, U['w_inst'] > 0, (U['w_retail'] > 0) & (U['w_inst'] <= 0)], ['未上榜', '机构席位净买入', '东财拉萨席位净买入且机构未净买'], '其它上榜')
T = pd.concat([basket(U['席位档'] == k, k) for k in ['机构席位净买入', '东财拉萨席位净买入且机构未净买', '其它上榜']], ignore_index=True)
show(T, "龙虎榜席位类型 (信号日前 30 个自然日内的上榜记录; 沪深股通席位不计): 超额 (个点)")
ev = U[any_ & (U['w_anet'] > 0)].copy(); ev['inst_ratio'] = ev['w_inst'] / ev['w_anet']
ev['机构净买占比档'] = np.select([ev['inst_ratio'] <= -0.2, ev['inst_ratio'] <= 0, ev['inst_ratio'] <= 0.2, ev['inst_ratio'] <= 0.5], ['机构净卖(占比<-20%)', '机构小幅净卖(0~-20%)', '机构净买 0~20%', '机构净买 20%~50%'], '机构净买 >50%')
rows = []
for k in ['机构净卖(占比<-20%)', '机构小幅净卖(0~-20%)', '机构净买 0~20%', '机构净买 20%~50%', '机构净买 >50%']:
    idx = ev.index[ev['机构净买占比档'] == k]
    z = U.loc[idx]
    for per, lo, hi in PERIODS:
        zz = z[z['date'] > lo] if lo else z
        if hi: zz = zz[zz['date'] <= hi]
        if len(zz) < 100: continue
        rec = {'机构净买占比': k, '期间': per, '股票月': len(zz)}
        for h in (20, 60, 250):
            b = zz.groupby('date')[f'fwd{h}'].mean(); ex = (b - UM[h].reindex(b.index)).dropna()
            rec[f'{h}日月均超额'] = ex.mean() * 100; rec[f'{h}日校正t'] = nw_t(ex.values, max(h // 20 - 1, 0))
        rows.append(rec)
print("\n  上榜事件内: 机构净买占比 (= 机构席位净买额 / 全部席位净买卖出额绝对值之和) 分档, 月均超额 (个点) 与校正 t:")
R_ = pd.DataFrame(rows)
for h in (20, 60, 250):
    print(f"  -- 持有 {h} 日 --"); print(R_.pivot(index='机构净买占比', columns='期间', values=[f'{h}日月均超额', f'{h}日校正t']).round(2).to_string())
print("  股票月:"); print(R_.pivot(index='机构净买占比', columns='期间', values='股票月').to_string())
lap("席位完成")
# ================= (4) 行业内冷门 =================
U['cnt_ind'] = U.groupby(['date', 'industry'])['code'].transform('size')
U['r_ind'] = U.groupby(['date', 'industry'])['amt20'].rank(pct=True, method='first')
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
cold_ind = (U['cnt_ind'] >= 20) & (U['r_ind'] <= 0.20); cold_all = U['r_amt'] <= 0.20
print(f"\n行业 (申万一级) 字段可用 {U['industry'].notna().mean() * 100:.1f}% 行业 {U['industry'].nunique()} 个; 行业内股票数 >=20 的股票-月 {int((U['cnt_ind'] >= 20).sum()):,}; 全市场冷门 20% {int(cold_all.sum()):,} 股票-月, 行业内冷门 20% {int(cold_ind.sum()):,} 股票-月; 两者重合 {int((cold_all & cold_ind).sum()):,}")
for h in (20, 60, 250):
    U[f'indm{h}'] = U.groupby(['date', 'industry'])[f'fwd{h}'].transform('mean'); U[f'exind{h}'] = U[f'fwd{h}'] - U[f'indm{h}']
saveM = UM.copy()
UMi = {h: U.groupby('date')[f'indm{h}'].mean() for h in (20, 60, 250)}          # 基准换成"每只股票都取其所在行业平均"后的全宇宙
UM.update(UMi)
T = pd.concat([basket(cold_all, "全市场冷门20%"), basket(cold_ind, "行业内冷门20%")], ignore_index=True)
show(T, "冷门篮子相对'行业中性后全宇宙' (每只股票都换成其所在行业平均) 的超额 (个点) —— 剔除行业构成后的冷门效应")
UM.clear(); UM.update(saveM)
rows = []
for per, lo, hi in PERIODS:
    zz = U[U['date'] > lo] if lo else U
    if hi: zz = zz[zz['date'] <= hi]
    for nm, m in (('全市场冷门20% 相对自己所在行业', cold_all), ('行业内冷门20% 相对自己所在行业', cold_ind)):
        z = zz[m.reindex(zz.index).fillna(False)]
        rec = {'篮子': nm, '期间': per, '股票月': len(z)}
        for h in (20, 60, 250):
            s = z.groupby('date')[f'exind{h}'].mean().dropna(); rec[f'{h}日相对本行业月均'] = s.mean() * 100; rec[f'{h}日校正t'] = nw_t(s.values, max(h // 20 - 1, 0)); rec[f'{h}日月度胜率%'] = (s > 0).mean() * 100
        rows.append(rec)
R_ = pd.DataFrame(rows)
print("\n  冷门篮子里每只股票相对自己所在行业平均的差额, 再按篮子等权:")
for h in (20, 60, 250):
    print(f"  -- 持有 {h} 日 --"); print(R_.pivot(index='篮子', columns='期间', values=[f'{h}日相对本行业月均', f'{h}日校正t', f'{h}日月度胜率%']).round(2).to_string())
print("\n  全市场冷门篮子的行业构成 (股票-月占比前 12) 与各行业在全宇宙中的占比:")
ca = U[cold_all].groupby('industry').size().sort_values(ascending=False); al = U.groupby('industry').size()
print(pd.DataFrame({'冷门篮子内占比%': (ca / ca.sum() * 100).round(1), '全宇宙占比%': (al / al.sum() * 100).round(1).reindex(ca.index)}).head(12).to_string())
lap("ALL DONE"); print("EXIT=0")
