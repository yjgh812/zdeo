# -*- coding: utf-8 -*-
"""第六轮 D4 (2026-11-28, 设计见 reports/stock_rise_law_20261128/law_r6_design.md §5): 隔夜 / 日内收益分量 (月度面板, 日线自算, 2017-01 ~ 2026-10).
 起因: 上一轮分时维度 (§3.15) 只在 2026 年看到"过去 20 天隔夜跳空均值高的股票之后 20 天略好 (+1.93 个点, t 5.1)"; 本轮用日线数据把同一条线索放到 2017 ~ 2025 年上检验,
   并问: 把过去一段时间的涨跌拆成"隔夜"与"日内"两部分, 各自有没有预测力, 在同涨幅的股票里是否还有区分. 项目档案 REVERSAL-WEEKLY / TREND-QUALITY-ER 记有"强势股的损耗集中在隔夜分量", 一并互证.
 口径: 隔夜收益 = ln(当日开盘 / 昨收), 日内收益 = ln(当日收盘 / 当日开盘), 单日截到 ±21%; 信号日前 20 / 60 个交易日 (该股自身行情行数, 至少 75% 有效) 的对数收益之和;
   两者之和 = 同期对数总收益. 只读 qfq 行情库 / 身份库 / factor_idvol.db / 系统临时目录面板; 只打印."""
import os, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 400)
import law_r6_lib as L
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"; IDV = r"D:\zcodesj\factor_idvol.db"
PRE = "('000','001','002','003','300','301','302','600','601','603','605')"
ci = L.ro(IDENT); stocks = {str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")}; ci.close()
cq = L.ro(QFQ); df = pd.read_sql("select code,date,open,close,volume from stock_daily_meta_qfq where date>='20150601' and length(code)=6 and substr(code,1,3) in %s" % PRE, cq); cq.close()
df = df[df['code'].isin(stocks)]; df['date'] = pd.to_datetime(df['date'], format='%Y%m%d')
df = df[(df['volume'] > 0) & np.isfinite(df['close']) & np.isfinite(df['open']) & (df['open'] > 0)].sort_values(['code', 'date']).reset_index(drop=True)
df['i'] = df.groupby('code').cumcount(); pc = df.groupby('code').shift(1)['close']
ok = pc > 0
df['ovn'] = np.where(ok, np.log(df['open'] / pc), np.nan); df['intra'] = np.where(ok, np.log(df['close'] / df['open']), np.nan)
df['ovn'] = df['ovn'].clip(-0.21, 0.21); df['intra'] = df['intra'].clip(-0.21, 0.21)
r_d = (df['close'] / pc - 1).clip(-0.21, 0.21); g_d = df['open'] / pc - 1
df['gd5'] = ((g_d <= -0.05) & ok).astype(float); df['gu5'] = ((g_d >= 0.05) & ok).astype(float); df['nd'] = ((r_d <= -0.095) & ok).astype(float)   # 低开 >=5% / 高开 >=5% / 当日跌幅 >=9.5% 的天数
for col in ('ovn', 'intra'):
    for w in (20, 60):
        df[f'{col}{w}'] = df.groupby('code')[col].transform(lambda s: s.rolling(w, min_periods=int(w * 0.75)).sum())
for col in ('gd5', 'gu5', 'nd'):
    df[col + '20'] = df.groupby('code')[col].transform(lambda s: s.rolling(20, min_periods=15).sum())
FE = df[['code', 'i', 'ovn20', 'intra20', 'ovn60', 'intra60', 'gd520', 'gu520', 'nd20']]; FE.to_parquet(os.path.join(L.TMP, "law_r6_ovn_features.parquet"), index=False)   # 供补充检查脚本复用 (系统临时目录)
lap(f"日线 {len(df):,} 行; 日隔夜收益均值 {df['ovn'].mean() * 100:+.3f}% 中位 {df['ovn'].median() * 100:+.3f}%, 日内收益均值 {df['intra'].mean() * 100:+.3f}% 中位 {df['intra'].median() * 100:+.3f}%")
U = L.load_universe(); U['lamt'] = np.log(U['amt20'].clip(lower=1))
W = U[['code', 'i', 'close', 'ret20']].merge(FE.assign(close=df['close'].values), on=['code', 'i'], how='left', suffixes=('_u', '_d'))
align = (W['close_u'] - W['close_d']).abs() < 1e-6
print(f"面板行与日线按 (代码, 行号) 对齐: {align.mean() * 100:.2f}% 收盘价一致; 对齐行里 ln(1+ret20) 与 隔夜20+日内20 的平均绝对差 {(W.loc[align, 'ret20'].map(np.log1p) - (W.loc[align, 'ovn20'] + W.loc[align, 'intra20'])).abs().mean():.4f}")
for c_ in ('ovn20', 'intra20', 'ovn60', 'intra60'): U[c_] = W[c_].values
U = U.dropna(subset=['ovn20', 'intra20']).reset_index(drop=True)
for h in L.HS: U[f'ex{h}'] = U[f'fwd{h}'] - U.groupby('date')[f'fwd{h}'].transform('mean')
U['lret20'] = U['ovn20'] + U['intra20']; U['tug'] = U['ovn20'] - U['intra20']
print(f"可用股票-月 {len(U):,}; 隔夜20 与 日内20 的秩相关 {U[['ovn20', 'intra20']].corr(method='spearman').iloc[0, 1]:+.3f}; 隔夜20 与 近20日总收益 {U[['ovn20', 'lret20']].corr(method='spearman').iloc[0, 1]:+.3f}; 日内20 与总收益 {U[['intra20', 'lret20']].corr(method='spearman').iloc[0, 1]:+.3f}")
print("  隔夜20 的分位 (对数收益):", U['ovn20'].quantile([.1, .25, .5, .75, .9]).round(3).to_dict(), "| 日内20:", U['intra20'].quantile([.1, .25, .5, .75, .9]).round(3).to_dict())
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
for col, lab in (('ovn20', '隔夜收益 20 日'), ('intra20', '日内收益 20 日'), ('ovn60', '隔夜收益 60 日'), ('intra60', '日内收益 60 日'), ('lret20', '对照: 近 20 日总收益')):
    U['g'] = L.quint(U, col, 5, lambda x: nm5[x])
    T = pd.concat([L.basket(U, U['g'] == v, lab + " " + v) for v in nm5.values()], ignore_index=True)
    L.show(T, f"{lab} 五档: 之后的超额 (个点)", cols=('月均超额', '校正t', '月度胜率%'))
    hi = U['g'] == "5 最高"; lo = U['g'] == "1 最低"
    for h in (20, 60):
        UM = U.groupby('date')[f'fwd{h}'].mean(); d = ((U[hi].groupby('date')[f'fwd{h}'].mean() - UM) - (U[lo].groupby('date')[f'fwd{h}'].mean() - UM)).dropna()
        yr_ = d.groupby(d.index.year).mean() * 100
        print(f"  {lab}: 最高档减最低档, 持 {h} 日: 月均 {d.mean() * 100:+.2f} 个点, t {L.nw_t(d.values, max(h // 20 - 1, 0)):+.2f}, 月度胜率 {(d > 0).mean() * 100:.0f}%, {len(d)} 个月; 逐年(个点): " + " ".join(f"{y}:{v:+.2f}" for y, v in yr_.round(2).items()))
lap("五档完成")
# ---------- 同涨幅之内, 隔夜分量还有没有区分 ----------
U['gR'] = L.quint(U, 'lret20', 3, lambda x: "近20日涨幅" + "低中高"[x - 1]); U['gO'] = L.quint(U, 'intra20', 3, lambda x: "日内" + "低中高"[x - 1])
for h in (20, 60):
    UM = U.groupby('date')[f'fwd{h}'].mean()
    print(f"\n  3x3 (行 = 近 20 日总收益三档, 列 = 其中的隔夜分量三档): 持 {h} 日平均月度超额 (个点)")
    out = {}
    for rt in "低中高":
        sub = U[U['gR'] == "近20日涨幅" + rt].copy(); sub['g'] = L.quint(sub, 'ovn20', 3, lambda x: "隔夜" + "低中高"[x - 1])
        row = {}
        for ot in "低中高":
            z = sub[sub['g'] == "隔夜" + ot]; d = (z.groupby('date')[f'fwd{h}'].mean() - UM).dropna(); row["隔夜" + ot] = f"{d.mean() * 100:+.2f} (t {L.nw_t(d.values, max(h // 20 - 1, 0)):+.1f})"
        out["近20日涨幅" + rt] = row
    print(pd.DataFrame(out).T.to_string())
# ---------- 秩回归 ----------
F = L.fm(U, ['ex20', 'ex60', 'ex250'], ['ovn20', 'lret20', 'lamt']); L.show_fm(F, "逐月秩回归 A: 远期超额的秩 ~ 秩(隔夜 20 日) + 秩(近 20 日总收益) + 秩(对数成交额)")
F = L.fm(U, ['ex20', 'ex60', 'ex250'], ['intra20', 'lret20', 'lamt']); L.show_fm(F, "逐月秩回归 B: 远期超额的秩 ~ 秩(日内 20 日) + 秩(近 20 日总收益) + 秩(对数成交额)")
F = L.fm(U, ['ex20', 'ex60', 'ex250'], ['ovn20', 'intra20', 'lamt']); L.show_fm(F, "逐月秩回归 C: 远期超额的秩 ~ 秩(隔夜 20 日) + 秩(日内 20 日) + 秩(对数成交额)")
F = L.fm(U, ['ex20', 'ex60', 'ex250'], ['ovn60', 'intra60', 'lamt']); L.show_fm(F, "逐月秩回归 D: 换成 60 日分量")
# ---------- 外推检验: 逐年秩相关 ----------
ics = []
for d, g in U.groupby('date'):
    if len(g) >= 300: ics.append({'date': d, 'ic_ovn': g['ovn20'].rank().corr(g['fwd20'].rank()), 'ic_intra': g['intra20'].rank().corr(g['fwd20'].rank()), 'ic_ret': g['lret20'].rank().corr(g['fwd20'].rank())})
I = pd.DataFrame(ics).set_index('date'); I['y'] = I.index.year
print("\n" + "=" * 8 + " 外推检验: 每月横截面秩相关 (特征, 之后 20 日收益) 的年均值" + "=" * 8)
print(I.groupby('y')[['ic_ovn', 'ic_intra', 'ic_ret']].mean().round(4).assign(月数=I.groupby('y').size()).to_string())
for per, lo, hi in (('2017~2025', None, pd.Timestamp('2025-12-31')), ('2026', pd.Timestamp('2025-12-31'), None)):
    z = I[I.index > lo] if lo is not None else I
    if hi is not None: z = z[z.index <= hi]
    print(f"  {per}: 隔夜20 的月均秩相关 {z['ic_ovn'].mean():+.4f} (t {L.nw_t(z['ic_ovn'].values, 0):+.2f}, {len(z)} 个月, 为正的月份 {(z['ic_ovn'] > 0).mean() * 100:.0f}%) | 日内20 {z['ic_intra'].mean():+.4f} (t {L.nw_t(z['ic_intra'].values, 0):+.2f}) | 总收益 {z['ic_ret'].mean():+.4f} (t {L.nw_t(z['ic_ret'].values, 0):+.2f})")
# ---------- 特质波动 (项目因子库) ----------
c = L.ro(IDV); V = pd.read_sql("select code, date, value from factor_price_volume where factor='id_vol'", c); c.close()
V['code'] = V['code'].astype(str).str.zfill(6); V['ym'] = pd.to_datetime(V['date'].astype(str), format='%Y%m%d').dt.to_period('M')
U['ym'] = U['date'].dt.to_period('M')
key = V.set_index(['code', 'ym'])['value']; U['idvol'] = key.reindex(pd.MultiIndex.from_frame(U[['code', 'ym']])).values
print(f"\n特质波动因子 (factor_idvol, 月频) 能取到的股票-月 {int(U['idvol'].notna().sum()):,} ({U['idvol'].notna().mean() * 100:.1f}%), 月份 {U.loc[U['idvol'].notna(), 'ym'].nunique()}")
Ui = U.dropna(subset=['idvol']).copy(); Ui['g'] = L.quint(Ui, 'idvol', 5, lambda x: nm5[x])
T = pd.concat([L.basket(Ui, Ui['g'] == v, "特质波动 " + v) for v in nm5.values()], ignore_index=True)
L.show(T, "特质波动 (项目因子库现成因子) 五档: 之后的超额 (个点)", hs=(20, 60, 250), cols=('月均超额', '校正t', '月度胜率%'))
lap("ALL DONE"); print("EXIT=0")
