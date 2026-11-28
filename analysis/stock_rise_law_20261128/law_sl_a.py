# -*- coding: utf-8 -*-
"""任务书续篇 S1 (2026-11-28, 第二版): 止损/止盈的适用边界 —— 用项目自己的两条策略逐笔成交单, 做"止损之后的回头看"与"买入后各种卖法的固定持有期对照".
 只读, 只打印. 成交单 = reports/tulong_ab_winrate_20260828/{bp_ep_core,ml_signal}__base_trades.csv (2026-08-28 同引擎 qfq+next-bar+PIT).
 背景: 该次对照只有 固定-8% / ATR2.5 宽止损 / 10% 移动止盈 三档, 没有"不止损"一档. 成交单记法: bp_ep 一笔持仓分多行(分批减持), ml 的持有根数字段与
 买入到卖出的实际交易日数不一致, 所以本脚本不依赖成交单的持有期记法, 改用固定窗口:
   表A 止损后的回头看: 对每一行止损卖出, 从止损卖出价起算之后 20/60/120 个交易日 (该股自身行情行) 的涨跌, 并对比同期全市场等权 (800 只随机样本).
   表B 买入后卖法对照: 对每一笔买入 (bp_ep 按 买入日+代码 去重), 入场=买入日开盘, 固定持有 20/60/120 行, 比较 持有到期 / 止损 -5~15% 两口径 / 止盈 +10%/+20% / 组合.
 卖法全部从买入次日起算 (T+1 当日不能卖), 一字跌停日视为卖不出、顺延; 止损·保守=收盘确认后下一个可卖日开盘卖, 止损·乐观=盘中触及即按触发价成交."""
import os, time, sqlite3, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
t0 = time.time()
def lap(m): print(f"[{time.time() - t0:6.1f}s] {m}", flush=True)
AB = r"D:\zcodesj\reports\tulong_ab_winrate_20260828"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
STOPS = (0.05, 0.08, 0.10, 0.15); TPS = (0.10, 0.20); COMBOS = ((0.08, 0.10), (0.08, 0.20)); HORIZONS = (20, 60, 120); LOOK = (20, 60, 120)
CYB20 = np.datetime64("2020-08-24")
def zc(s): return str(s).split(".")[0].zfill(6)
def limit_thr(code, dates):
    p = code[:3]
    if p in ("688", "689"): return np.full(len(dates), 0.20)
    if p in ("300", "301", "302"): return np.where(dates >= CYB20, 0.20, 0.10)
    return np.full(len(dates), 0.10)
def path(o, h, l, c, th, e, i, j_end):
    j_end = min(j_end, len(c) - 1)
    if j_end < i + 2: return None
    pc = c[i:j_end]; cl = c[i + 1:j_end + 1]; hi = h[i + 1:j_end + 1]; lo = l[i + 1:j_end + 1]; op = o[i + 1:j_end + 1]; t_ = th[i + 1:j_end + 1]
    lwd = (hi == lo) & (cl <= pc * (1 - t_) + 0.011); hold = cl[-1] / e - 1
    out = {"hold": hold}; sd = {}
    for s in STOPS:
        k0 = np.flatnonzero(cl <= e * (1 - s)); sl = hold
        for j in range(int(k0[0]) + 1, len(cl)) if len(k0) else ():
            if not lwd[j]:
                sl = op[j] / e - 1; break
        ks0 = np.flatnonzero((lo <= e * (1 - s)) & ~lwd)
        out[f"sl{s}"] = sl; out[f"sli{s}"] = min(op[ks0[0]], e * (1 - s)) / e - 1 if len(ks0) else hold; sd[s] = int(k0[0]) if len(k0) else None
    for tp in TPS:
        kk = np.flatnonzero(hi >= e * (1 + tp)); out[f"tp{tp}"] = (max(op[kk[0]], e * (1 + tp)) / e - 1) if len(kk) else hold
    for s, tp in COMBOS:
        kk = np.flatnonzero(hi >= e * (1 + tp)); out[f"combo{s}_{tp}"] = out[f"tp{tp}"] if (len(kk) and (sd[s] is None or kk[0] <= sd[s])) else out[f"sl{s}"]
    return out
# ---------- 基准: 800 只随机样本的全市场等权指数 ----------
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
allc = [str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")]; ci.close()
samp = sorted(pd.Series(allc).sample(n=min(800, len(allc)), random_state=20261128).tolist())
trades = {k: pd.read_csv(os.path.join(AB, f"{k}__base_trades.csv")) for k in ("bp_ep_core", "ml_signal")}
for k in trades:
    trades[k]["code"] = trades[k]["symbol"].map(zc); trades[k]["entry_date"] = pd.to_datetime(trades[k]["entry_date"]); trades[k]["exit_date"] = pd.to_datetime(trades[k]["exit_date"])
codes = sorted(set(samp) | set(trades["bp_ep_core"]["code"]) | set(trades["ml_signal"]["code"]))
cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
d = pd.read_sql("select code,date,open,high,low,close,volume from stock_daily_meta_qfq where date>='20151201' and code in (%s)" % ",".join("?" * len(codes)), cq, params=codes); cq.close()
d = d[d["volume"] > 0].copy(); d["date"] = pd.to_datetime(d["date"], format="%Y%m%d"); d = d.sort_values(["code", "date"]).reset_index(drop=True)
lap(f"行情 {len(d):,} 行, {d['code'].nunique()} 个代码 (含 800 只基准样本)")
CAL = pd.DatetimeIndex(d["date"].unique()).sort_values()                      # 全市场交易日历
s = d[d["code"].isin(samp)].copy(); s["r"] = s.groupby("code")["close"].pct_change(); s["cp"] = CAL.searchsorted(s["date"].values)
mkt = s.dropna(subset=["r"]).groupby("cp")["r"].mean().reindex(range(len(CAL))).fillna(0.0)
IDX = (1 + mkt).cumprod().to_numpy()
print(f"基准指数: {CAL[0].date()} ~ {CAL[-1].date()}, {len(CAL)} 个交易日; 每日入样中位 {int(s.groupby('cp').size().median())} 只")
pos = {c: g for c, g in d.groupby("code", sort=False)}
def arrs(code):
    g = pos[code]; return g["date"].values, g["open"].to_numpy(float), g["high"].to_numpy(float), g["low"].to_numpy(float), g["close"].to_numpy(float), CAL.searchsorted(g["date"].values)
def study(name):
    t = trades[name]
    print("\n" + "=" * 12 + f" {name}: 成交单 {len(t):,} 行; 卖出原因 {t['exit_reason'].value_counts().to_dict()}; 买入 {t.groupby(['entry_date', 'code']).ngroups:,} 笔; 买入期间 {t['entry_date'].min().date()} ~ {t['entry_date'].max().date()} " + "=" * 12)
    # ---------- 表A ----------
    st = t[t["exit_reason"] == "stop_loss"]; rows = []
    for r in st.itertuples():
        if r.code not in pos: continue
        dd, o, h, l, c, cp = arrs(r.code); k = np.flatnonzero(dd == np.datetime64(r.entry_date)); ks = np.flatnonzero(dd == np.datetime64(r.exit_date))
        if not len(k) or not len(ks): continue
        e = o[k[0]]; p_stop = r.exit_price * e / r.entry_price; s0 = int(ks[0])                     # 止损卖出价换算到现库复权基准
        row = {"code": r.code, "name": r.symbol_name, "entry_date": r.entry_date, "stop_date": r.exit_date, "year": r.exit_date.year, "file_pct": r.pnl_pct / 100,
               "stop_vs_entry": p_stop / e - 1, "bars_held_before_stop": s0 - int(k[0])}
        for kk in LOOK:
            j = s0 + kk
            row[f"r{kk}"] = c[j] / p_stop - 1 if j < len(c) else np.nan
            row[f"m{kk}"] = IDX[min(cp[s0] + kk, len(IDX) - 1)] / IDX[cp[s0]] - 1 if cp[s0] + kk < len(IDX) else np.nan
        rows.append(row)
    A = pd.DataFrame(rows)
    print(f"\n  表A 止损后的回头看 ({name}): 止损卖出 {len(A):,} 行; 成交单口径止损收益 平均 {A['file_pct'].mean() * 100:+.2f}%; 止损前已持有根数 中位 {A['bars_held_before_stop'].median():.0f} (25%~75%: {A['bars_held_before_stop'].quantile(.25):.0f}~{A['bars_held_before_stop'].quantile(.75):.0f})")
    rows = []
    for kk in LOOK:
        z = A.dropna(subset=[f"r{kk}"]); ex = z[f"r{kk}"] - z[f"m{kk}"]
        rows.append({"止损后持有": f"{kk} 个交易日", "样本": len(z), "个股平均%": z[f"r{kk}"].mean() * 100, "个股中位%": z[f"r{kk}"].median() * 100, "同期全市场%": z[f"m{kk}"].mean() * 100,
                     "超额平均%": ex.mean() * 100, "超额中位%": ex.median() * 100, "涨回止损价以上的占比%": (z[f"r{kk}"] > 0).mean() * 100, "跑赢全市场的占比%": (ex > 0).mean() * 100,
                     "再跌超10%的占比%": (z[f"r{kk}"] < -0.10).mean() * 100, "再涨超10%的占比%": (z[f"r{kk}"] > 0.10).mean() * 100,
                     "按买入日聚类的t": z.groupby("entry_date")[f"r{kk}"].mean().mean() / z.groupby("entry_date")[f"r{kk}"].mean().std() * np.sqrt(z["entry_date"].nunique())})
    print(pd.DataFrame(rows).round(2).to_string(index=False))
    y = A.groupby("year").apply(lambda z: pd.Series({"止损行数": len(z), "后20日%": z["r20"].mean() * 100, "同期市场%": z["m20"].mean() * 100, "后60日%": z["r60"].mean() * 100, "同期市场%_60": z["m60"].mean() * 100,
                                                      "20日涨回占比%": (z["r20"] > 0).mean() * 100}), include_groups=False)
    print("  逐年:"); print(y.round(2).to_string())
    # ---------- 表B ----------
    buys = t.drop_duplicates(["entry_date", "code"])[["entry_date", "code", "symbol_name"]]; rows = []
    for r in buys.itertuples():
        if r.code not in pos: continue
        dd, o, h, l, c, cp = arrs(r.code); k = np.flatnonzero(dd == np.datetime64(r.entry_date))
        if not len(k): continue
        i = int(k[0]); th = limit_thr(r.code, dd); base = {"code": r.code, "name": r.symbol_name, "entry_date": r.entry_date, "year": r.entry_date.year}
        for H in HORIZONS:
            res = path(o, h, l, c, th, o[i], i, i + H)
            if res is None: continue
            mret = IDX[min(cp[i] + H, len(IDX) - 1)] / IDX[cp[i]] - 1 if cp[i] + H < len(IDX) else np.nan
            rows.append({**base, "H": H, **res, "mkt": mret, "complete": (i + H <= len(c) - 1) and (cp[i] + H < len(IDX))})
    B = pd.DataFrame(rows)
    print(f"\n  表B 买入后各种卖法的对照 ({name}: {buys.shape[0]:,} 笔买入, 入场=买入日开盘, 固定持有 H 行; 只统计窗口完整的) ------")
    out = []
    for H in HORIZONS:
        z = B[(B["H"] == H) & B["complete"]]
        if z.empty: continue
        rec = {"持有期": H, "笔数": len(z), "同期全市场%": z["mkt"].mean() * 100}
        rec["持有到期·平均%"] = z["hold"].mean() * 100; rec["持有到期·中位%"] = z["hold"].median() * 100; rec["持有到期·亏损超15%%"] = (z["hold"] < -0.15).mean() * 100
        for s_ in STOPS:
            for key, lab in (("sl", "保守"), ("sli", "乐观")):
                x = z[f"{key}{s_}"]; rec[f"止损-{int(s_ * 100)}%·{lab}·平均%"] = x.mean() * 100; rec[f"止损-{int(s_ * 100)}%·{lab}·成本"] = (z["hold"] - x).mean() * 100; rec[f"止损-{int(s_ * 100)}%·{lab}·触发%"] = (np.abs(x - z["hold"]) > 1e-9).mean() * 100
        for tp in TPS:
            x = z[f"tp{tp}"]; rec[f"止盈+{int(tp * 100)}%·平均%"] = x.mean() * 100; rec[f"止盈+{int(tp * 100)}%·成本"] = (z["hold"] - x).mean() * 100
        for s_, tp in COMBOS:
            x = z[f"combo{s_}_{tp}"]; rec[f"止损-8+止盈{int(tp * 100)}·平均%"] = x.mean() * 100
        out.append(rec)
    O = pd.DataFrame(out).set_index("持有期").T
    print(O.round(2).to_string())
    for H in HORIZONS:
        q_ = B[(B["H"] == H) & B["complete"]].assign(c=lambda x: x["hold"] - x["sl0.08"])
        x = q_["c"].to_numpy(float); g = q_["entry_date"].to_numpy(); n = len(x); m = x.mean(); s_ = pd.Series(x - m).groupby(g).sum().to_numpy(); G = len(s_)
        se = np.sqrt((G / (G - 1)) * (s_ @ s_)) / n
        print(f"  {name}: 持 {H} 日 −8%止损·保守 成本的 95% 区间 (按买入日聚类): {m * 100:+.2f} [{(m - 1.96 * se) * 100:+.2f}, {(m + 1.96 * se) * 100:+.2f}] ({G} 个买入日)")
    print(f"\n  {name}: 逐年 持有到期% / -8%止损·保守% / 止损成本(持有-止损, 个点) / 止损后涨回(表A 后20日)%,  H=20 与 H=60 ------")
    for H in (20, 60):
        z = B[(B["H"] == H) & B["complete"]]
        y = z.groupby("year").apply(lambda q: pd.Series({"笔数": len(q), "持有到期%": q["hold"].mean() * 100, "止损-8%保守%": q["sl0.08"].mean() * 100, "止损成本": (q["hold"] - q["sl0.08"]).mean() * 100,
                                                          "被止损比例%": (np.abs(q["sl0.08"] - q["hold"]) > 1e-9).mean() * 100, "止盈+10%成本": (q["hold"] - q["tp0.1"]).mean() * 100}), include_groups=False)
        print(f"  H={H}:"); print(y.round(2).to_string())
    return A, B
Ab, Bb = study("bp_ep_core"); Am, Bm = study("ml_signal")
lap("ALL DONE"); print("EXIT=0")
