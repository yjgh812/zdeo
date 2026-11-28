# -*- coding: utf-8 -*-
"""任务书补件 B-一 (2026-11-28): 三类上涨画像的评分体系 (按时间 70/30 切分, 样本外验证). 原第二部分 (三套选股方法回测) 已拆到 law_kb_strategy.py.
 只读临时面板 parquet 与身份库(取名称); 只打印; 各画像的匹配分写系统临时目录 parquet 供 B2 复用. 不写项目任何文件.
 研究宇宙 U = 主板+创业板, 上市满 240 行, T+1 买得到, 非 ST(逐日源), 实际价格 <= 30 元 (项目铁律; 2020 年前用复权价近似).
 入场 = 信号日 T 之后第一个交易日开盘; 持有 20 行."""
import os, time, sqlite3, warnings, sys
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from scipy.stats import spearmanr
warnings.filterwarnings("ignore")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 80); pd.set_option("display.max_rows", 500)
t0 = time.time()
def lap(m): print(f"\n[{time.time()-t0:6.1f}s] {m}", flush=True)
def section(t): print("\n" + "=" * 8 + " " + t + " " + "=" * 8, flush=True)
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
PANEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(TMP, "law_kb_panel.parquet")
P = pd.read_parquet(PANEL)
U = P[(P['board'].isin(['MAIN', 'CYB'])) & (P['age'] >= 240) & P['tradable'] & ~P['is_st']].copy(); del P
for h in (5, 20, 60, 120, 250):
    U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
U['px'] = U['close_raw'].where(U['close_raw'] > 0, U['close'])
U['l_amt'] = np.log(U['amt20'].clip(lower=1)); U['l_px'] = np.log(U['px'].clip(lower=0.2)); U['age_l'] = np.log1p(U['list_age_days'] / 30.4)   # 真实上市月数(身份表上市日期); age 列只是行情长度, 不能当上市时间用
U['r_amt'] = U.groupby('date')['amt20'].rank(pct=True, method='first')
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
name_map = {}
for c6, nm in ci.execute("select code, name from stock_info where lower(trim(instrument_type))='stock'"):
    name_map.setdefault(str(c6), nm)
ci.close()
U['name'] = U['code'].map(name_map).fillna("(身份表无名称)")
def zscore(df, cols):
    z = df[cols].astype(float)
    return (z - z.groupby(df['date']).transform('mean')) / z.groupby(df['date']).transform('std').replace(0, np.nan)
def nw_t(x, L=12):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 10: return np.nan
    e = x - x.mean(); lrv = (e @ e) / n
    for j in range(1, L + 1):
        lrv += 2 * (1 - j / (L + 1)) * (e[j:] @ e[:-j]) / n
    return x.mean() / np.sqrt(lrv / n)

# ======================= 一、画像评分体系 =======================
section("一、三类上涨画像: 特征权重、匹配分(0~100)与上涨概率 (按信号月份先后切分: 前 70% 月份训练, 后 30% 月份检验)")
MODES = {
    '短线爆发': dict(outcome='mfe20', target=0.10, desc='入场后 20 个交易日内最高价较入场价 >= +10%',
                 feats=['l_amt', 'l_px', 'bias20', 'bias60', 'ret5', 'ret20', 'ret60', 'vol20', 'amp20', 'lu20', 'lu60', 'ma_align', 'hi250', 'susp60'],
                 fnames=['对数成交额', '对数价格', '偏离20日线', '偏离60日线', '5日涨幅', '20日涨幅', '60日涨幅', '20日波动', '20日振幅', '近20日涨停次数', '近60日涨停次数', '均线多头', '距一年高点', '近60日停牌天数']),
    '中线趋势': dict(outcome='ex60', target=0.10, desc='入场后 60 个交易日超额(相对同日全市场等权) >= +10 个百分点',
                 feats=['l_amt', 'l_px', 'bias20', 'bias120', 'ret20', 'ret60', 'ret120', 'vol60', 'ma_align', 'hi250', 'roe', 'droe', 'ep'],
                 fnames=['对数成交额', '对数价格', '偏离20日线', '偏离120日线', '20日涨幅', '60日涨幅', '120日涨幅', '60日波动', '均线多头', '距一年高点', '净资产收益率', '盈利改善', '盈利收益率EP']),
    '长线价值': dict(outcome='ex250', target=0.20, desc='入场后 250 个交易日超额 >= +20 个百分点',
                 feats=['ep', 'bp', 'sp', 'roe', 'droe', 'lev', 'ato', 'pm', 'l_px', 'l_amt', 'ret250', 'hi250', 'lo250', 'vol60', 'age_l'],
                 fnames=['盈利收益率EP', '账面市值比BP', '销售市值比SP', '净资产收益率', '盈利改善', '杠杆', '资产周转率', '毛利率', '对数价格', '对数成交额', '250日涨幅', '距一年高点', '距一年低点', '60日波动', '对数上市月数(真实上市日期)']),
}
SCORE_TABLES = {}
for mode, cfg in MODES.items():
    feats = cfg['feats']
    D = U.dropna(subset=[cfg['outcome']] + feats).copy()
    months = sorted(D['date'].unique()); n_tr = int(len(months) * 0.7)
    tr_months, te_months = months[:n_tr], months[n_tr:]
    D['y'] = (D[cfg['outcome']] >= cfg['target']).astype(int)
    D['train'] = D['date'].isin(tr_months)
    Z = zscore(D, feats).fillna(0.0)
    lr = LogisticRegression(C=0.5, max_iter=3000)
    lr.fit(Z.loc[D['train'], feats].to_numpy(), D.loc[D['train'], 'y'].to_numpy())
    D['lin'] = lr.decision_function(Z[feats].to_numpy())
    D['score'] = D.groupby('date')['lin'].rank(pct=True, method='first') * 100
    D['dec'] = np.ceil(D['score'] / 10).clip(lower=1, upper=10)
    tr, te = D[D['train']], D[~D['train']]
    auc_tr = roc_auc_score(tr['y'], tr['lin']); auc_te = roc_auc_score(te['y'], te['lin'])
    print(f"\n------ {mode}: {cfg['desc']} ------")
    print(f"  样本: 训练 {tr['date'].min().date()}~{tr['date'].max().date()} ({len(tr_months)} 个月, {len(tr):,} 股票-月, 出现率 {tr['y'].mean() * 100:.1f}%) | 检验 {te['date'].min().date()}~{te['date'].max().date()} ({len(te_months)} 个月, {len(te):,} 股票-月, 出现率 {te['y'].mean() * 100:.1f}%)")
    print(f"  区分度 AUC: 训练 {auc_tr:.3f} | 检验 {auc_te:.3f} (0.5=没有区分力; 特征 {len(feats)} 个)")
    ic_m = {f: [] for f in feats}
    for d, g in tr.groupby('date'):
        for f in feats:
            if g[f].notna().sum() > 100 and g[f].std() > 0:
                ic_m[f].append(spearmanr(g[f], g[cfg['outcome']]).correlation)
    rows = []
    for f, fn in zip(feats, cfg['fnames']):
        q = tr.groupby('date')[f].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1)
        rates = [tr.loc[q == k, 'y'].mean() * 100 for k in range(1, 6)]
        coef = lr.coef_[0][feats.index(f)]
        cuts = D[D['train']].groupby('date')[f].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median()      # 月度分位切点的中位数(原始单位)
        rows.append({'特征': fn, '标准化系数': coef, '权重%(按绝对值)': abs(coef) / np.abs(lr.coef_[0]).sum() * 100, '方向': '越高越像' if coef > 0 else '越低越像',
                     '训练期秩相关IC均值': np.nanmean(ic_m[f]), 'IC的t': nw_t(ic_m[f]),
                     '切点20%': cuts[0.2], '切点40%': cuts[0.4], '切点60%': cuts[0.6], '切点80%': cuts[0.8],
                     '出现率_最低档%': rates[0], '出现率_2档%': rates[1], '出现率_3档%': rates[2], '出现率_4档%': rates[3], '出现率_最高档%': rates[4]})
    print("  特征权重与阈值区间 (训练期; 档位=该特征在当月横截面里的五分位, 从低到高; 切点=各月分位切点的中位数, 原始单位: 比率类为小数, 对数类为自然对数):")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    tab = []
    for k in range(1, 11):
        a, b = tr[tr['dec'] == k], te[te['dec'] == k]
        tab.append({'匹配分': f"{(k - 1) * 10}~{k * 10}", '训练_股票月': len(a), '训练_出现率%': a['y'].mean() * 100, '检验_股票月': len(b), '检验_出现率%': b['y'].mean() * 100,
                    '检验_5日上涨概率%': (b['ex5'] > 0).mean() * 100, '检验_20日上涨概率%': (b['ex20'] > 0).mean() * 100, '检验_120日上涨概率%': (b.dropna(subset=['ex120'])['ex120'] > 0).mean() * 100,
                    '检验_20日平均超额%': b['ex20'].mean() * 100, '检验_60日平均超额%': b['ex60'].mean() * 100, '检验_250日平均超额%': b['ex250'].mean() * 100})
    T = pd.DataFrame(tab); SCORE_TABLES[mode] = T
    print("  匹配分(0~100, 当月横截面百分位) 对应的上涨概率 (上涨 = 超额为正; 检验期):")
    print(T.round(2).to_string(index=False))
    hi = te[te['score'] >= 80]
    mk = U.groupby('date')['fwd20'].mean()
    s_hi = hi.groupby('date')['fwd20'].mean() - mk.loc[sorted(hi['date'].unique())]
    rel = (1 + s_hi).cumprod(); dd = (rel / rel.cummax() - 1).min()
    abs_ = hi.groupby('date')['fwd20'].mean(); nav_a = (1 + abs_).cumprod(); dd_a = (nav_a / nav_a.cummax() - 1).min()
    print(f"  高匹配(>=80分)在检验期: 每月约 {len(hi) / hi['date'].nunique():.0f} 只 (占宇宙 {len(hi) / len(te) * 100:.0f}%) | 20 日相对全市场: 月均 {s_hi.mean() * 100:+.2f} 个点 (t={s_hi.mean() / s_hi.std() * np.sqrt(len(s_hi)):.2f}, 正月 {(s_hi > 0).mean() * 100:.0f}%) | 相对净值最大回撤 {dd * 100:.1f}% | 20 日平均涨幅 {hi['fwd20'].mean() * 100:+.2f}% (同日全市场 {te['fwd20'].mean() * 100:+.2f}%) | 绝对净值最大回撤 {dd_a * 100:.1f}% | 目标出现率 {hi['y'].mean() * 100:.1f}% (检验期全体 {te['y'].mean() * 100:.1f}%)")
    rg = hi.groupby('regime')['ex20'].agg(['mean', 'size'])
    print("  高匹配组按市况的 20 日平均超额%: " + " | ".join(f"{k} {v['mean'] * 100:+.2f} (n={int(v['size'])})" for k, v in rg.iterrows()) + f" | 最差 3 个月: " + ", ".join(f"{d.date()} {v * 100:+.1f}" for d, v in s_hi.nsmallest(3).items()))
    D[['code', 'date', 'score']].to_parquet(os.path.join(TMP, f"law_kb_score_{['短线爆发', '中线趋势', '长线价值'].index(mode)}.parquet"), index=False)
print("EXIT=0")
lap("ALL DONE (画像评分部分; 三套选股方法回测见 law_kb_strategy.py)")
