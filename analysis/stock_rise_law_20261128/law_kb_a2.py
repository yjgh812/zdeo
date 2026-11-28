# -*- coding: utf-8 -*-
"""任务书补件 A2 (2026-11-28): 在 A1 的月末面板上做多维分析. 只读临时 parquet, 只打印, 不写项目任何文件.
 研究宇宙 U = 主板+创业板, 上市满 240 行, T+1 买得到, 非 ST (逐日 ST 源; 2021 年前 ST 不可知, 如实披露).
 同日基准 = 同一信号日 U 内等权平均; 超额 = 个股远期收益 - 同日基准.
 (1) 分周期(5/20/60/120/250 日)胜率与涨幅表  (2) 牛/熊/震荡  (3) 冷门篮子内跨维度组合增益
 (4) 核心驱动 vs 伴随特征 (逐月截面回归)  (5) 冷门篮子内的反例  (6) 失效与先兆  (7) 科创板/北交所 920 段  (8) 筹码代理"""
import time, warnings, os, sys
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 80); pd.set_option("display.max_rows", 500)
t0 = time.time()
def lap(m): print(f"\n[{time.time()-t0:6.1f}s] {m}", flush=True)
def section(t): print("\n" + "=" * 8 + " " + t + " " + "=" * 8, flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
FWD = (5, 20, 60, 120, 250)
PANEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(TMP, "law_kb_panel.parquet")
P = pd.read_parquet(PANEL)
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy()
del P
for h in FWD:
    U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
def rk(col):
    return U.groupby('date')[col].rank(pct=True)
U['r_amt'] = rk('amt20'); U['r_ret60'] = rk('ret60'); U['r_vol20'] = rk('vol20'); U['r_ret20'] = rk('ret20')
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])            # 实际价格(2020 起有), 之前用复权价近似
LAWS = {
    '冷门20%(成交额最低)': U['r_amt'] <= 0.20, '最冷10%': U['r_amt'] <= 0.10, '最热10%': U['r_amt'] > 0.90, '最热20%': U['r_amt'] > 0.80,
    '偏离20日线>=10%': U['bias20'] >= 0.10, '偏离20日线<=-10%': U['bias20'] <= -0.10, '偏离120日线>=30%': U['bias120'] >= 0.30, '偏离120日线<=-20%': U['bias120'] <= -0.20,
    '价格<=5元': U['px'] <= 5, '价格>30元': U['px'] > 30, '价格<=30元': U['px'] <= 30,
    '近20日有涨停': U['lu20'] >= 1, '近20日涨停>=2次': U['lu20'] >= 2,
    '距一年高点5%以内': U['hi250'] >= -0.05, '距一年高点回撤50%以上': U['hi250'] <= -0.50,
    '60日涨幅最高10%': U['r_ret60'] > 0.90, '60日跌幅最大10%': U['r_ret60'] <= 0.10, '20日涨幅最高10%': U['r_ret20'] > 0.90, '20日跌幅最大10%': U['r_ret20'] <= 0.10,
    '低波动20%(20日)': U['r_vol20'] <= 0.20, '高波动20%': U['r_vol20'] > 0.80, '均线多头(收盘>20日>60日)': U['ma_align'],
    '近60日停牌>=5天': U['susp60'] >= 5,
    '换手率最低20%(2020起)': rk('turn20') <= 0.20, '换手率最高20%(2020起)': rk('turn20') > 0.80,
    '流通市值最小20%(2020起)': rk('circ_mv') <= 0.20, '流通市值最大20%(2020起)': rk('circ_mv') > 0.80,
    '净资产收益率最高20%': rk('roe') > 0.80, '净资产收益率最低20%': rk('roe') <= 0.20, '盈利收益率(EP)最高20%': rk('ep') > 0.80, '盈利改善最高20%': rk('droe') > 0.80, '杠杆最高20%': rk('lev') > 0.80,
    '融资余额20日增幅最高20%': rk('rz_chg20') > 0.80, '融资余额20日降幅最大20%': rk('rz_chg20') <= 0.20,
    '近20日上龙虎榜': U['lhb_20d'], '近90日业绩预告利好': U['fc_pos90'] == 1, '近90日业绩预告利空': U['fc_neg90'] == -1,
    '获利比例90%以上(2020起)': U['profit_ratio'] > 0.90, '获利比例10%以下(套牢重,2020起)': U['profit_ratio'] <= 0.10,
}
def stats(sub, h):
    x = sub[f'ex{h}'].dropna()
    if len(x) < 30:
        return None
    m = x.groupby(sub.loc[x.index, 'date']).mean()
    return {'n': len(x), '月数': len(m), '涨幅%': sub.loc[x.index, f'fwd{h}'].mean() * 100, '超额%': x.mean() * 100, '胜率%': (x > 0).mean() * 100,
            '月均超额%': m.mean() * 100, 't': m.mean() / m.std() * np.sqrt(len(m)) if len(m) > 2 and m.std() > 0 else np.nan, '正月%': (m > 0).mean() * 100}
print(f"研究宇宙 U: {len(U):,} 个股票-月, {U['date'].nunique()} 个月末 ({U['date'].min().date()} ~ {U['date'].max().date()}), 每月约 {len(U) // U['date'].nunique()} 只; 其中 ST 状态未知 {int((~U['st_cov']).sum()):,} 行 (2021 年前全部未知)")

# ---------- (1) 分周期表 ----------
section("(1) 分周期: 超额(个股远期收益 - 同日等权基准) 与胜率(超额>0 的比例)  [全样本 2017-01~2026-10, 各周期末尾未走完的月份自动剔除]")
rows = []
base = {'全部(基准)': pd.Series(True, index=U.index)}
for nm, m in list(base.items()) + list(LAWS.items()):
    sub = U[m.fillna(False)]
    for h in FWD:
        s = stats(sub, h)
        rows.append({'规律': nm, '周期(日)': h, **(s if s else {'n': 0})})
T1 = pd.DataFrame(rows)
show = T1.pivot(index='规律', columns='周期(日)', values='超额%').round(2)
show.columns = [f"{c}日超额%" for c in show.columns]
win = T1.pivot(index='规律', columns='周期(日)', values='胜率%').round(1); win.columns = [f"{c}日胜率%" for c in win.columns]
nn = T1[T1['周期(日)'] == 20].set_index('规律')[['n', '月数']]
raw = T1.pivot(index='规律', columns='周期(日)', values='涨幅%').round(2); raw.columns = [f"{c}日涨幅%" for c in raw.columns]
print(pd.concat([nn, raw, show, win], axis=1).to_string())
print("\n20 日与 60 日的月度序列显著性 (月均超额 / t / 正月占比):")
tt = T1[T1['周期(日)'].isin([20, 60, 250])].pivot(index='规律', columns='周期(日)', values=['月均超额%', 't', '正月%']).round(2)
print(tt.to_string())
section("(1b) 同一张表, 只看 2021 年起 (逐日 ST 源可用, ST 已真正剔除)")
U2 = U[U['date'] >= '2021-01-01']
def st2(nm, m, h):
    s = stats(U2[m.loc[U2.index].fillna(False)], h); return None if s is None else s
rows = []
for nm, m in list(base.items()) + list(LAWS.items()):
    for h in FWD:
        s = st2(nm, m, h); rows.append({'规律': nm, '周期(日)': h, **(s if s else {'n': 0})})
T1b = pd.DataFrame(rows)
a = T1b.pivot(index='规律', columns='周期(日)', values='超额%').round(2); a.columns = [f"{c}日超额%" for c in a.columns]
b = T1b.pivot(index='规律', columns='周期(日)', values='胜率%').round(1); b.columns = [f"{c}日胜率%" for c in b.columns]
print(pd.concat([a, b], axis=1).to_string())

# ---------- (2) 牛熊震荡 ----------
section("(2) 牛/熊/震荡 (按信号日前 120 个交易日全市场等权涨跌幅事后可知地划分: >=+10% 牛, <=-10% 熊, 其余震荡)")
print("各市况的月末数:", U.drop_duplicates('date').groupby('regime')['date'].nunique().to_dict())
for nm in ['冷门20%(成交额最低)', '最热10%', '偏离20日线>=10%', '偏离20日线<=-10%', '60日涨幅最高10%', '低波动20%(20日)', '流通市值最小20%(2020起)', '净资产收益率最高20%']:
    m = LAWS[nm].fillna(False); out = []
    for rg in ('bull', 'sideways', 'bear'):
        sub = U[m & (U['regime'] == rg)]
        vals = []
        for h in (20, 60, 120):
            s = stats(sub, h); vals.append("%+.2f%%(胜%.0f%%,n=%d)" % (s['超额%'], s['胜率%'], s['n']) if s else "N/A")
        out.append(f"{rg}: 20日 {vals[0]} | 60日 {vals[1]} | 120日 {vals[2]}")
    print(f"  {nm}:\n     " + "\n     ".join(out))
    mm_ = U[m].groupby('regime')[[f'ex{h}' for h in (20, 60)]].mean().mul(100).round(2)

# ---------- (3) 冷门篮子内的跨维度组合增益 ----------
section("(3) 冷门 20% 篮子内, 按另一维度分五档 (1 低 ~ 5 高): 各档 20/60/120/250 日超额% (括号内胜率%) —— 看叠加别的维度有没有增益")
C = U[LAWS['冷门20%(成交额最低)']].copy()
DIMS = [('净资产收益率', 'roe'), ('盈利改善', 'droe'), ('盈利收益率EP', 'ep'), ('杠杆', 'lev'), ('周转率', 'ato'), ('毛利率', 'pm'),
        ('20日波动', 'vol20'), ('偏离20日线', 'bias20'), ('60日涨幅', 'ret60'), ('价格', 'px'), ('距一年高点', 'hi250'), ('近20日涨停次数', 'lu20'), ('近60日停牌天数', 'susp60'),
        ('换手率20日(2020起)', 'turn20'), ('流通市值(2020起)', 'circ_mv'), ('融资余额20日变化', 'rz_chg20'), ('获利比例(2020起)', 'profit_ratio'), ('筹码集中度(2020起)', 'chip_conc'), ('市盈率TTM(2020起)', 'pe_ttm')]
rows = []
for nm, col in DIMS:
    q = C.groupby('date')[col].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1 if s.notna().sum() >= 50 else np.nan)
    for k in range(1, 6):
        sub = C[q == k]
        r = {'维度': nm, '档(1低~5高)': k}
        for h in (20, 60, 120, 250):
            ss = stats(sub, h); r[f'{h}日'] = "%+.2f(%.0f)" % (ss['超额%'], ss['胜率%']) if ss else "N/A"
        r['n'] = len(sub); rows.append(r)
    s_lo, s_hi = stats(C[q == 1], 60), stats(C[q == 5], 60)
    a, b = stats(C[q == 1], 250), stats(C[q == 5], 250)
    rows.append({'维度': nm, '档(1低~5高)': '差(5档-1档)', '20日': '', '60日': "%+.2f" % (s_hi['超额%'] - s_lo['超额%']) if s_lo and s_hi else '', '120日': '', '250日': "%+.2f" % (b['超额%'] - a['超额%']) if a and b else '', 'n': ''})
    rows.append({'维度': '', '档(1低~5高)': '', '20日': '', '60日': '', '120日': '', '250日': '', 'n': ''})
T3 = pd.DataFrame(rows)
print(T3[T3['档(1低~5高)'] != ''].to_string(index=False))
print("  (冷门 20% 篮子整体, 20/60/120/250 日超额: " + " / ".join("%+.2f" % stats(C, h)['超额%'] for h in (20, 60, 120, 250)) + ")")

# ---------- (4) 核心驱动 vs 伴随特征: 逐月截面回归 ----------
section("(4) 逐月横截面回归 (特征在月内标准化; 系数为月度均值, t 为 Newey-West 滞后 12 阶): 单变量 vs 多变量 —— 控制住别的特征后仍显著的才算核心驱动")
def nw_t(x, L=12):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); g0 = (e @ e) / n; lrv = g0
    for j in range(1, L + 1):
        gj = (e[j:] @ e[:-j]) / n; lrv += 2 * (1 - j / (L + 1)) * gj
    return x.mean() / np.sqrt(lrv / n)
def zscore(df, cols):
    z = df[cols].copy()
    mu = z.groupby(df['date']).transform('mean'); sd = z.groupby(df['date']).transform('std')
    return (z - mu) / sd
FEATS = [('对数成交额', 'l_amt'), ('对数价格', 'l_px'), ('偏离20日线', 'bias20'), ('60日涨幅', 'ret60'), ('20日波动', 'vol20'), ('非流动性(Amihud)', 'l_amihud'), ('距一年高点', 'hi250'),
         ('近20日涨停次数', 'lu20'), ('停牌天数', 'susp60'), ('净资产收益率', 'roe'), ('盈利改善', 'droe'), ('EP', 'ep'), ('杠杆', 'lev'), ('盈利市值比BP', 'bp')]
FEATS20 = FEATS + [('对数流通市值', 'l_mv'), ('换手率20日', 'turn20'), ('融资余额20日变化', 'rz_chg20'), ('获利比例', 'profit_ratio')]
U['l_amt'] = np.log(U['amt20'].clip(lower=1)); U['l_px'] = np.log(U['px'].clip(lower=0.2)); U['l_amihud'] = np.log(U['amihud'].clip(lower=1e-4)); U['l_mv'] = np.log(U['circ_mv'].where(U['circ_mv'] > 0))
for label, feats, start in (('2017 年起 (无市值/换手/两融/筹码)', FEATS, '2017-01-01'), ('2020 年 7 月起 (含市值/换手/两融/筹码)', FEATS20, '2020-07-01')):
    for h in (20, 60, 250):
        cols = [c for _, c in feats]
        sub = U[U['date'] >= start].dropna(subset=[f'ex{h}'] + cols)
        Z = zscore(sub, cols); Z['y'] = sub[f'ex{h}'] * 100; Z['date'] = sub['date']
        uni = {c: [] for c in cols}; mult = {c: [] for c in cols}
        for d, g in Z.groupby('date'):
            if len(g) < 100: continue
            X = np.c_[np.ones(len(g)), g[cols].to_numpy()]; y = g['y'].to_numpy()
            try:
                b = np.linalg.lstsq(X, y, rcond=None)[0]
            except Exception:
                continue
            for j, c in enumerate(cols): mult[c].append(b[j + 1])
            for j, c in enumerate(cols):
                xj = np.c_[np.ones(len(g)), g[c].to_numpy()]
                uni[c].append(np.linalg.lstsq(xj, y, rcond=None)[0][1])
        out = pd.DataFrame({'特征': [n for n, _ in feats],
                            '单变量系数': [np.nanmean(uni[c]) for c in cols], '单变量t': [nw_t(uni[c]) for c in cols],
                            '多变量系数': [np.nanmean(mult[c]) for c in cols], '多变量t': [nw_t(mult[c]) for c in cols]})
        print(f"\n  [{label}] 因变量 = {h} 日超额(百分点) | 月数 {Z['date'].nunique()} | 行数 {len(sub):,}")
        print(out.round(3).to_string(index=False))

# ---------- (5) 冷门篮子内的反例 ----------
section("(5) 冷门 20% 篮子内的反例: 符合“小而冷”却没涨的股票是谁")
x = C['ex20'].dropna()
print(f"  20 日超额分布: 上涨(超额>0) {(x > 0).mean() * 100:.1f}% | 超额<=-10% {(x <= -0.10).mean() * 100:.1f}% | <=-20% {(x <= -0.20).mean() * 100:.1f}% | >=+10% {(x >= 0.10).mean() * 100:.1f}% | >=+20% {(x >= 0.20).mean() * 100:.1f}%")
print(f"  对照 最热 10%: 上涨 {(U.loc[LAWS['最热10%'], 'ex20'].dropna() > 0).mean() * 100:.1f}% | <=-10% {(U.loc[LAWS['最热10%'], 'ex20'].dropna() <= -0.10).mean() * 100:.1f}% | >=+10% {(U.loc[LAWS['最热10%'], 'ex20'].dropna() >= 0.10).mean() * 100:.1f}%")
C['cls'] = np.select([C['ex20'] <= -0.15, C['ex20'] < 0, C['ex20'] < 0.15], ['大跌(超额<=-15%)', '小跌', '小涨'], '大涨(>=+15%)')
cols = ['px', 'bias20', 'ret20', 'ret60', 'vol20', 'lu20', 'susp60', 'hi250', 'age', 'roe', 'lev', 'turn20', 'circ_mv', 'profit_ratio']
Zc = zscore(C, cols); Zc['cls'] = C['cls']; Zc['ex20'] = C['ex20']
print("\n  各组占比与特征均值(月内标准化, 0=当月中位水平):")
g = Zc.groupby('cls')
print(pd.concat([g.size().rename('只数').to_frame(), (g.size() / g.size().sum() * 100).round(1).rename('占比%'), g[cols].mean().round(3)], axis=1).to_string())
print("\n  冷门篮子内: 按各特征分五档后的 20 日上涨概率% (括号: 平均超额%):")
for nm, col in [('近20日涨幅', 'ret20'), ('偏离20日线', 'bias20'), ('20日波动', 'vol20'), ('近20日涨停次数', 'lu20'), ('近60日停牌天数', 'susp60'), ('距一年高点', 'hi250'), ('净资产收益率', 'roe'), ('杠杆', 'lev'), ('换手率20日', 'turn20'), ('流通市值', 'circ_mv')]:
    q = C.groupby('date')[col].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1 if s.notna().sum() >= 50 else np.nan)
    parts = []
    for k in range(1, 6):
        xx = C.loc[q == k, 'ex20'].dropna(); parts.append("%.1f(%+.1f)" % ((xx > 0).mean() * 100, xx.mean() * 100))
    print(f"    {nm:10s}: " + " | ".join(parts))

# ---------- (6) 失效与先兆 ----------
section("(6) 失效与先兆: 冷门 20% 篮子的逐月超额(20 日) —— 哪些月份失效, 失效前有没有可观测的先兆")
mkt = U.drop_duplicates('date').set_index('date')[['mkt_ret20', 'mkt_ret120', 'mkt_vol60', 'regime', 'limit_up']]
ser = {}
for nm in ['冷门20%(成交额最低)', '最热10%', '偏离20日线>=10%', '偏离20日线<=-10%']:
    ser[nm] = U[LAWS[nm].fillna(False)].groupby('date')['ex20'].mean() * 100
S = pd.DataFrame(ser).join(mkt, how='left')
c = S['冷门20%(成交额最低)'].dropna()
print("  逐年月均超额(个点) 与 正月占比:")
yr = S.groupby(S.index.year).agg(冷门=('冷门20%(成交额最低)', 'mean'), 冷门正月=('冷门20%(成交额最低)', lambda x: (x > 0).mean() * 100), 最热=('最热10%', 'mean'),
                                 追高=('偏离20日线>=10%', 'mean'), 超跌=('偏离20日线<=-10%', 'mean'), 月数=('冷门20%(成交额最低)', 'size')).round(2)
print(yr.to_string())
r12 = c.rolling(12).mean()
print(f"\n  滚动 12 个月平均超额: 最低 {r12.min():+.2f} ({r12.idxmin().date()}) | 中位 {r12.median():+.2f} | 最高 {r12.max():+.2f} ({r12.idxmax().date()}) | 为负的月份占比 {(r12.dropna() < 0).mean() * 100:.0f}%")
print("  自相关(滞后 1/3/6/12 个月): " + " | ".join(f"{k}: {c.autocorr(k):+.2f}" for k in (1, 3, 6, 12)))
S['trail12'] = c.shift(1).rolling(12).mean(); S['trail6'] = c.shift(1).rolling(6).mean(); S['next'] = c
reg = S.dropna(subset=['trail12', 'next'])
import numpy.linalg as la
def ols(y, X):
    X1 = np.c_[np.ones(len(X)), X]; b = la.lstsq(X1, y, rcond=None)[0]; r = y - X1 @ b
    dof = max(len(y) - X1.shape[1], 1)
    se = np.sqrt(np.diag(la.pinv(X1.T @ X1) * ((r @ r) / dof))); return b, b / np.where(se > 0, se, np.nan)
for nm, xs in (('滞后12月超额', ['trail12']), ('滞后6月超额', ['trail6']), ('市场前120日涨幅', ['mkt_ret120']), ('市场60日波动', ['mkt_vol60']), ('涨停家数', ['limit_up']), ('四者同时', ['trail12', 'mkt_ret120', 'mkt_vol60', 'limit_up'])):
    rr = reg.dropna(subset=xs)
    if len(rr) < 12:
        print(f"  下月冷门超额 ~ {nm}: 样本不足 ({len(rr)}), 跳过"); continue
    b, t = ols(rr['next'].to_numpy(), rr[xs].to_numpy())
    print(f"  下月冷门超额 ~ {nm}: 系数 " + ", ".join(f"{bb:+.3f}(t={tt:+.2f})" for bb, tt in zip(b[1:], t[1:])) + f" | 月数 {len(rr)}")
print("\n  冷门篮子表现最差的 10 个月 (信号日 / 冷门超额 / 同期全市场20日涨幅 / 市况 / 前120日市场涨幅 / 前12月冷门平均超额):")
mm_ = U.groupby('date')['fwd20'].mean() * 100
S['mkt_fwd20'] = mm_
print(S.nsmallest(10, '冷门20%(成交额最低)')[['冷门20%(成交额最低)', 'mkt_fwd20', 'regime', 'mkt_ret120', 'trail12']].round(2).to_string())
print("\n  冷门篮子表现最好的 5 个月:")
print(S.nlargest(5, '冷门20%(成交额最低)')[['冷门20%(成交额最低)', 'mkt_fwd20', 'regime', 'mkt_ret120', 'trail12']].round(2).to_string())
print("\n  按市况: 冷门篮子月均超额 / 正月占比 / 月数")
print(S.groupby('regime')['冷门20%(成交额最低)'].agg(['mean', lambda x: (x > 0).mean() * 100, 'size']).round(2).to_string())

# ---------- (7) 科创板 / 北交所 920 段 ----------
section("(7) 板块覆盖: 科创板(688/689) 与 北交所新代码段(920) —— 板块内按成交额分十档, 月末等权, 20 日收益年化% (这两个板块没有逐日 ST 源, ST 未能剔除)")
P2 = pd.read_parquet(PANEL, columns=['code', 'date', 'board', 'age', 'tradable', 'is_st', 'amt20', 'fwd20', 'fwd5', 'bias20', 'ret60', 'close'])
for bd, nm in (('STAR', '科创板'), ('BSE', '北交所920段'), ('CYB', '创业板(对照)'), ('MAIN', '主板(对照)')):
    Ub = P2[(P2['board'] == bd) & (P2['age'] >= 240) & P2['tradable'] & ~P2['is_st']].dropna(subset=['fwd20']).copy()
    if bd in ('STAR', 'BSE'):
        Ub = Ub[Ub['date'] >= '2020-08-01']
    if len(Ub) < 1000:
        print(f"  {nm}: 样本不足 ({len(Ub)})"); continue
    Ub['dec'] = np.ceil(Ub.groupby('date')['amt20'].rank(pct=True, method='first') * 10).clip(upper=10)
    piv = Ub.pivot_table(index='date', columns='dec', values='fwd20', aggfunc='mean')
    ann = (1 + piv.fillna(0)).prod() ** (12 / len(piv)) - 1
    allr = Ub.groupby('date')['fwd20'].mean(); ann_all = (1 + allr).prod() ** (12 / len(allr)) - 1
    ex1 = piv[1.0] - allr; ex10 = piv[10.0] - allr
    from scipy.stats import spearmanr
    rho = spearmanr(ann.index, ann.values).correlation
    print(f"  {nm}: {len(Ub):,} 股票-月, 月数 {len(piv)}, 每月约 {int(len(Ub) / len(piv))} 只 | 全部等权年化 {ann_all * 100:+.1f}% | 逐档年化%: " + " ".join(f"{k:.0f}:{v * 100:+.1f}" for k, v in ann.items())
          + f" | 单调性(档位与年化的秩相关) {rho:+.2f} | 最冷-全部 月均 {ex1.mean() * 100:+.2f} 个点 (t={ex1.mean() / ex1.std() * np.sqrt(len(ex1)):.2f}) | 最热-全部 {ex10.mean() * 100:+.2f} (t={ex10.mean() / ex10.std() * np.sqrt(len(ex10)):.2f})")
    hi = Ub[Ub['bias20'] >= 0.10].groupby('date')['fwd20'].mean() - allr; lo = Ub[Ub['bias20'] <= -0.10].groupby('date')['fwd20'].mean() - allr
    print(f"       偏离20日线>=10%: 月均 {hi.mean() * 100:+.2f} 个点 | <=-10%: {lo.mean() * 100:+.2f} 个点")
del P2

# ---------- (8) 筹码代理 ----------
section("(8) 筹码代理 (2020 年 7 月起, 换手衰减筹码模型): 全宇宙按获利比例/套牢比例/集中度分五档的 20/60 日超额%")
U3 = U[U['date'] >= '2020-07-01']
for nm, col in [('获利比例', 'profit_ratio'), ('筹码集中度(越大越分散)', 'chip_conc'), ('现价相对平均成本', 'cost_bias')]:
    q = U3.groupby('date')[col].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1)
    parts = []
    for k in range(1, 6):
        s20 = stats(U3[q == k], 20); s60 = stats(U3[q == k], 60); parts.append(f"{k}: {s20['超额%']:+.2f}/{s60['超额%']:+.2f}")
    print(f"  {nm}: " + " | ".join(parts))
lap("ALL DONE")
