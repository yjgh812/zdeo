# -*- coding: utf-8 -*-
"""任务书续篇 S3 (2026-11-28): 模拟盘真实成交上的止损/止盈对照. 只读, 只打印.
 数据: attribution/attribution.db 的 trade_records (买入记录, westock 成交的归因层台账; 2026-07-22 起) 与 position_history (已平仓记录, 含卖出理由).
      同一成交重复记录的按 (代码, 日期, 价格, 数量) 去重. 成交真值仍是 westock 接口, 这里只做研究对照 (与接口 2026-11-27 09:32 的三笔卖出逐价核对一致).
 表B 每笔买入: 入场 = 实际成交价换算到前复权基准, 固定持有 20/60 个交易日, 比较 持有到期 / 止损两口径 / 止盈 / 组合 (同 law_exit_lib.path).
 表A S-5 止损卖出后的回头看: 从止损卖出价起算之后 20/60 个交易日的涨跌, 对比同期全市场等权 (身份表全部股票).
 另: 已平仓记录按卖出理由分类的实际盈亏."""
import os, re, sys, time, sqlite3, warnings
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # 公共函数 law_exit_lib 与本脚本同目录
from law_exit_lib import limit_thr, load_qfq, path, IDENT, zc
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
ATTR = r"D:\zcodesj\attribution\attribution.db"; BSD = r"D:\workbuddyspace\data\baostock\baostock_daily.db"
con = sqlite3.connect("file:%s?mode=ro" % ATTR, uri=True)
tr = pd.read_sql("select id, code, name, trade_date, price, volume, amount from trade_records where upper(action)='BUY'", con)
ph = pd.read_sql("select code, name, entry_date, entry_price, exit_date, exit_price, exit_reason, pnl_pct, holding_days, status from position_history where status='CLOSED' and exit_date is not null", con)
con.close()
for df in (tr, ph):
    df['code'] = df['code'].astype(str).str.extract(r'(\d{6})', expand=False).str.zfill(6)
tr['d'] = pd.to_datetime(tr['trade_date'].astype(str), format='%Y%m%d', errors='coerce'); tr = tr.dropna(subset=['d'])
tr['volume'] = pd.to_numeric(tr['volume'], errors='coerce'); tr['price'] = pd.to_numeric(tr['price'], errors='coerce')
n0 = len(tr); tr = tr.drop_duplicates(['code', 'd', 'price', 'volume']).reset_index(drop=True)
print(f"模拟盘买入记录 {n0:,} 行, 去重后 {len(tr):,} 笔 (重复 {n0 - len(tr):,} 行), {tr['d'].min().date()} ~ {tr['d'].max().date()}")
# ---------- 行情与复权换算 ----------
codes = sorted(set(tr['code']) | set(ph['code']))
q = load_qfq(codes, start="20260601"); pos = {c: g for c, g in q.groupby('code', sort=False)}
cb = sqlite3.connect("file:%s?mode=ro" % BSD, uri=True)
flags = cb.execute("select adjustflag, count(*) from daily where date>='2026-07-01' group by 1").fetchall()
bs = pd.read_sql("select code, date, close from daily where date>='2026-06-01' and code in (%s)" % ",".join("?" * len(codes)), cb, params=list(codes)); cb.close()
bs['date'] = pd.to_datetime(bs['date']); raw = bs.set_index(['code', 'date'])['close']
PKL = os.path.join(r"C:\Users\Administrator\AppData\Local\Temp", "law_paper_buys.pkl")          # 买入时的归类来自探索脚本 law_study8.py 的缓存 (未入库); 没有它就跳过分型, 其余结果不受影响
if os.path.exists(PKL):
    tr = tr.merge(pd.read_pickle(PKL)[['code', 'd', 'cat']].drop_duplicates(['code', 'd']), on=['code', 'd'], how='left')
else:
    tr['cat'] = np.nan
    print("[提示] 系统临时目录里没有 law_paper_buys.pkl, 跳过'按买入时归类'的分型")
print(f"买入时的归类 (总账 §4.4 口径: 买入前一日特征): {tr['cat'].value_counts(dropna=False).to_dict()}")
print(f"baostock 日线 adjustflag 分布 (2026-07 起): {dict(flags)} (3=不复权); 不复权收盘价可用 {len(bs):,} 行")
def ratio(code, d):                                                    # 前复权收盘 / 不复权收盘 (无不复权价时按 1)
    v = raw.get((code, pd.Timestamp(d)), np.nan)
    g = pos.get(code)
    if g is None: return np.nan, False
    k = np.flatnonzero(g['date'].values == np.datetime64(pd.Timestamp(d)))
    if not len(k): return np.nan, False
    cq_ = float(g['close'].to_numpy()[k[0]])
    return (cq_ / v if np.isfinite(v) and v > 0 else 1.0), bool(np.isfinite(v) and v > 0)
# ---------- 全市场等权基准 (身份表全部股票; 2026-11-28 校验更正: 旧版把模拟盘自己买过的代码并进了随机样本, 基准被自身持仓污染, 已改为干净的全市场等权) ----------
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
allc = [str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")]; ci.close()
samp = sorted(set(allc))
s = load_qfq(samp, start="20260601"); CAL = pd.DatetimeIndex(s['date'].unique()).sort_values()
s['r'] = s.groupby('code')['close'].pct_change(); s['cp'] = CAL.searchsorted(s['date'].values)
IDX = (1 + s.dropna(subset=['r']).groupby('cp')['r'].mean().reindex(range(len(CAL))).fillna(0.0)).cumprod().to_numpy()
print(f"全市场等权基准: 身份表全部股票 {len(samp):,} 个代码, 每日入样中位 {int(s.groupby('cp').size().median()):,} 只, {CAL[0].date()} ~ {CAL[-1].date()} (含科创板与 ST, 用当前名单)")
def ci95(z, col):
    """逐笔均值的 95% 区间, 标准误按买入日聚类 (同一买入日的交易相关)."""
    x = z[col].to_numpy(float); g = z['d'].to_numpy(); n = len(x); m = x.mean()
    s = pd.Series(x - m).groupby(g).sum().to_numpy(); G = len(s)
    se = np.sqrt((G / (G - 1)) * (s @ s)) / n
    return f"{m * 100:+.2f} [{(m - 1.96 * se) * 100:+.2f}, {(m + 1.96 * se) * 100:+.2f}] ({G} 个买入日)"
# ---------- 表B: 买入后卖法对照 ----------
rows = []
for r in tr.itertuples():
    g = pos.get(r.code)
    if g is None: continue
    dd = g['date'].values; k = np.flatnonzero(dd == np.datetime64(r.d))
    if not len(k): continue
    i = int(k[0]); o = g['open'].to_numpy(float); h = g['high'].to_numpy(float); l = g['low'].to_numpy(float); c = g['close'].to_numpy(float); cp = CAL.searchsorted(dd)
    f, ok = ratio(r.code, r.d); e = r.price * f
    for H in (20, 60):
        res = path(o, h, l, c, limit_thr(r.code, dd), e, i, i + H)
        if res is None: continue
        res.update(code=r.code, name=r.name, d=r.d, H=H, cat=(r.cat if isinstance(r.cat, str) else '未归类'), complete=(i + H <= len(c) - 1) and (cp[i] + H < len(IDX)), raw_ok=ok, mkt=IDX[min(cp[i] + H, len(IDX) - 1)] / IDX[cp[i]] - 1 if cp[i] + H < len(IDX) else np.nan)
        rows.append(res)
B = pd.DataFrame(rows)
print(f"\n表B 模拟盘买入后各种卖法的对照 ({tr['d'].min().date()} ~ {tr['d'].max().date()}; 入场=实际成交价; 固定持有 H 个交易日; 只统计窗口完整的) ------")
out = []
for H in (20, 60):
    z = B[(B['H'] == H) & B['complete']]
    if z.empty: continue
    rec = {'持有期': H, '笔数': len(z), '买入截至': str(z['d'].max().date()), '同期全市场%': z['mkt'].mean() * 100}
    rec['持有到期·平均%'] = z['hold'].mean() * 100; rec['持有到期·中位%'] = z['hold'].median() * 100; rec['持有到期·亏损超15%占比%'] = (z['hold'] < -0.15).mean() * 100
    for s_ in (0.05, 0.08, 0.10, 0.15):
        x = z[f'sl{s_}']; rec[f'止损-{int(s_ * 100)}%保守·平均%'] = x.mean() * 100; rec[f'止损-{int(s_ * 100)}%保守·成本'] = (z['hold'] - x).mean() * 100
        if s_ == 0.08:
            rec['止损-8%乐观·平均%'] = z['sli0.08'].mean() * 100; rec['止损-8%乐观·成本'] = (z['hold'] - z['sli0.08']).mean() * 100; rec['被止损比例%'] = ((x - z['hold']).abs() > 1e-9).mean() * 100
            st = (x - z['hold']).abs() > 1e-9; rec['被止损股:持有-止损'] = (z.loc[st, 'hold'] - x[st]).mean() * 100; rec['被止损股反弹比例%'] = (z.loc[st, 'hold'] > x[st]).mean() * 100
            rec['止损后亏损超15%占比%'] = (x < -0.15).mean() * 100
    for tp in (0.10, 0.20):
        x = z[f'tp{tp}']; rec[f'止盈+{int(tp * 100)}%·平均%'] = x.mean() * 100; rec[f'止盈+{int(tp * 100)}%·成本'] = (z['hold'] - x).mean() * 100
    out.append(rec)
O = pd.DataFrame(out).set_index('持有期').T
print(O.round(2).to_string())
print("\n  止损-8%·保守 成本的 95% 区间 (按买入日聚类):")
for H in (20, 60):
    z = B[(B['H'] == H) & B['complete']]
    if len(z): print(f"    持 {H} 日: {ci95(z.assign(c=lambda x: x['hold'] - x['sl0.08']), 'c')}")
print("\n  逐月 (H=20): 笔数 / 持有到期% / -8%止损成本 / 被止损比例% ------")
z = B[(B['H'] == 20) & B['complete']]
print(z.groupby(z['d'].dt.to_period('M')).apply(lambda q_: pd.Series({'笔数': len(q_), '持有到期%': q_['hold'].mean() * 100, '同期市场%': q_['mkt'].mean() * 100, '止损-8%成本': (q_['hold'] - q_['sl0.08']).mean() * 100,
                                                                       '被止损比例%': ((q_['sl0.08'] - q_['hold']).abs() > 1e-9).mean() * 100, '止盈+10%成本': (q_['hold'] - q_['tp0.1']).mean() * 100}), include_groups=False).round(2).to_string())
def bstats(z):
    st = (z['sl0.08'] - z['hold']).abs() > 1e-9; s = z[st]
    return pd.Series({'笔数': len(z), '持有到期%': z['hold'].mean() * 100, '同期市场%': z['mkt'].mean() * 100, '止损-8%成本': (z['hold'] - z['sl0.08']).mean() * 100, '止损-8%乐观成本': (z['hold'] - z['sli0.08']).mean() * 100,
                      '被止损比例%': st.mean() * 100, '被止损股反弹比例%': (s['hold'] > s['sl0.08']).mean() * 100 if len(s) else np.nan, '持有亏超15%占比%': (z['hold'] < -0.15).mean() * 100,
                      '止损后亏超15%占比%': (z['sl0.08'] < -0.15).mean() * 100, '止盈+10%成本': (z['hold'] - z['tp0.1']).mean() * 100})
print("\n  按买入时的归类 (追热 = 买入前偏离 20 日线 >=10% 或 5 日涨幅 >=15% 或 5 日内有涨停; 超跌 = 偏离 <=-10% 或 20 日跌幅 >=15%; 冷门 = 成交额最低 20%):")
print(B[B['complete']].groupby(['H', 'cat']).apply(bstats, include_groups=False).round(2).to_string())
# ---------- 已平仓记录: 按卖出理由分类 ----------
def cls(t):
    t = str(t)
    for kw, nm in (('S-5', 'S-5 止损'), ('移动止盈', '移动止盈'), ('PD-042', '碎仓清理(PD-042)'), ('主线', '主线更换'), ('走坏', '趋势走坏'), ('持有周期', '持有周期退出'), ('主人', '主人指令卖出'), ('清理', '清理'), ('盘后审计导入', '盘后审计导入(理由待补评)')):
        if kw in t: return nm
    return '其他'
ph['cls'] = ph['exit_reason'].map(cls); ph['pnl_pct'] = pd.to_numeric(ph['pnl_pct'], errors='coerce'); ph['xd'] = pd.to_datetime(ph['exit_date'].astype(str), format='%Y%m%d', errors='coerce')
ph = ph.dropna(subset=['pnl_pct', 'xd'])
print(f"\n已平仓记录 {len(ph):,} 笔 (本地归因台账, westock 为成交真值), 按卖出理由: ")
print(ph.groupby('cls').agg(笔数=('pnl_pct', 'size'), 平均盈亏=('pnl_pct', 'mean'), 中位盈亏=('pnl_pct', 'median'), 平均持有天数=('holding_days', 'mean')).round(2).sort_values('笔数', ascending=False).to_string())
# ---------- 表A: S-5 止损卖出后的回头看 ----------
sl = ph[ph['cls'] == 'S-5 止损']; rows = []
for r in sl.itertuples():
    g = pos.get(r.code)
    if g is None: continue
    dd = g['date'].values; k = np.flatnonzero(dd == np.datetime64(r.xd))
    if not len(k): continue
    i = int(k[0]); c = g['close'].to_numpy(float); f, ok = ratio(r.code, r.xd); p0 = float(r.exit_price) * f; cp = CAL.searchsorted(dd)
    row = {'code': r.code, 'name': r.name, 'xd': r.xd, 'pnl': r.pnl_pct}
    for kk in (20, 60):
        row[f'r{kk}'] = c[i + kk] / p0 - 1 if i + kk < len(c) else np.nan
        row[f'm{kk}'] = IDX[min(cp[i] + kk, len(IDX) - 1)] / IDX[cp[i]] - 1 if cp[i] + kk < len(IDX) else np.nan
    rows.append(row)
A = pd.DataFrame(rows); out = []
for kk in (20, 60):
    z = A.dropna(subset=[f'r{kk}'])
    if z.empty: continue
    ex = z[f'r{kk}'] - z[f'm{kk}']
    out.append({'止损后持有': f"{kk} 个交易日", '样本': len(z), '个股平均%': z[f'r{kk}'].mean() * 100, '个股中位%': z[f'r{kk}'].median() * 100, '同期全市场%': z[f'm{kk}'].mean() * 100, '超额平均%': ex.mean() * 100,
                '涨回止损价以上的占比%': (z[f'r{kk}'] > 0).mean() * 100, '跑赢全市场的占比%': (ex > 0).mean() * 100, '再跌超10%的占比%': (z[f'r{kk}'] < -0.10).mean() * 100, '再涨超10%的占比%': (z[f'r{kk}'] > 0.10).mean() * 100,
                '按卖出日聚类的t': z.groupby('xd')[f'r{kk}'].mean().mean() / z.groupby('xd')[f'r{kk}'].mean().std() * np.sqrt(z['xd'].nunique()) if z['xd'].nunique() > 2 else np.nan})
print(f"\n表A 模拟盘 S-5 止损卖出后的回头看 ({len(sl)} 笔止损卖出, 其中 {len(A)} 笔可重放; 卖出日 {sl['xd'].min().date()} ~ {sl['xd'].max().date()}):")
print(pd.DataFrame(out).round(2).to_string(index=False))
lap("ALL DONE"); print("EXIT=0")
