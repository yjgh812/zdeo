# -*- coding: utf-8 -*-
"""第八轮 D1 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r8_design.md §2): 龙虎榜按上榜原因细分.
 问题: 档案里龙虎榜是最稳定的负向信号 (K5/K15, 按席位细分过), 但上榜原因 (涨幅偏离 / 跌幅偏离 / 换手率 / 振幅 / 连续三日) 没人拆过.
 样本: fundamental_data.db 的 dragon_tiger_new, 2010-01 ~ 2026-11, 同一 (code, 日) 多条原因合并 (事件只算一次, 原因标签作分组维度);
 原因归并为五类 (互斥优先级: 连续三日 > 振幅 > 换手率 > 跌幅偏离 > 涨幅偏离), 另按当日方向与近 12 个月首次/多次细分.
 事件: T 日收盘可知, T+1 开盘买入; 超额 = 个股 - 同日全体可比股票等权平均 (主口径), 另报"同日其他上榜股票"对照 (事后探索);
 按日等权, t 的滞后 = 持有期交易日数. 只读; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r8_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
C = ["f5", "f20", "f60"]
D = R.load_daily(["gap", "clv", "lu", "ld", "is_st", "cal_ok", "unb", "nbrk60", "pbrk6", "close", "age", "ret1"] + C)
D = D[D["cal_ok"] & ~D["unb"] & (D["nbrk60"] == 0) & (D["pbrk6"] == 0) & ~D["is_st"] & (D["age"] >= 240) & (D["date"] >= "2010-01-01")].reset_index(drop=True)
U = D[np.isfinite(D["f20"])].reset_index(drop=True); del D
B = R.bench_by_date(U, C)
lap(f"可比股票-日 (2010 起, 上市满 240 天, 次日买得到, 断点邻域外, 非 ST) {len(U):,} 行, {U['code'].nunique()} 只, {U['date'].nunique()} 个交易日")
# ---------- 龙虎榜事件 ----------
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
T = pd.read_sql("select trade_date, ts_code, reason, net_amount, amount from dragon_tiger_new", c); c.close()
T["code"] = T["ts_code"].astype(str).str[:6]
T["date"] = pd.to_datetime(T["trade_date"].astype(str), format="%Y%m%d", errors="coerce")
for k in ("net_amount", "amount"): T[k] = pd.to_numeric(T[k], errors="coerce")
T = T.dropna(subset=["code", "date"])
def cat_of(r):
    r = str(r)
    if "连续三个" in r: return "连续三日"
    if "振幅" in r: return "振幅类"
    if "换手" in r: return "换手率类"
    if "跌幅" in r: return "跌幅偏离"
    if "涨幅" in r: return "涨幅偏离"
    return "其他"
T["cat"] = T["reason"].map(cat_of)
order = ["连续三日", "振幅类", "换手率类", "跌幅偏离", "涨幅偏离", "其他"]
E = T.groupby(["code", "date"]).agg(cat=("cat", lambda s: sorted(s, key=order.index)[0]), n_reason=("cat", "size"), net=("net_amount", "mean")).reset_index()
lap(f"龙虎榜事件 (code, 日) {len(E):,} 个 ({E['date'].min().date()} ~ {E['date'].max().date()}), {E['code'].nunique()} 只; 原因类别: {E['cat'].value_counts().to_dict()}; 每 (code,日) 的原因条数分布 {E['n_reason'].value_counts().sort_index().to_dict()}")
E = E.sort_values(["code", "date"]).reset_index(drop=True)
prev = E.groupby("code")["date"].shift(1)
E["first"] = prev.isna() | ((E["date"] - prev) > pd.Timedelta(days=365))
# ---------- 与日线行对齐 (在 U 上打标签, 不改 U 的行序) ----------
key = pd.MultiIndex.from_frame(E[["code", "date"]]); ukey = pd.MultiIndex.from_frame(U[["code", "date"]])
cat_map = E.set_index(["code", "date"])["cat"]; first_map = E.set_index(["code", "date"])["first"]
U["cat"] = pd.Series(ukey.map(cat_map).to_numpy(), index=U.index); U["first"] = pd.Series(ukey.map(first_map).to_numpy(), index=U.index)
isev = U["cat"].notna(); X = U[isev].copy()
lap(f"能对上日线行 (T 日有行情且在样本宇宙内) 的事件 {len(X):,} ({len(X) / max(len(E), 1) * 100:.1f}%)")
cat_masks = {k: (U["cat"] == k).to_numpy() for k in order[:5]}
def run(masks, BB, title, cols=("f5", "f20", "f60"), dmask=None):
    ms = {k: (m if dmask is None else (m & dmask)) for k, m in masks.items()}
    R.show_ev([(k, R.ev_stats(U, m, list(cols), BB)) for k, m in ms.items()], list(cols), title)
run(cat_masks, B, "A. 五类原因, T+1 开盘买入后的超额 (2010~2026 全样本, 全价位)")
print("  当日涨停 / 跌停占各事件的比例:", {k: "%.1f%% / %.1f%%" % ((m & U['lu'].to_numpy()).sum() / m.sum() * 100, (m & U['ld'].to_numpy()).sum() / m.sum() * 100) for k, m in cat_masks.items()})
run({k: m & ~U["lu"].to_numpy() & ~U["ld"].to_numpy() for k, m in cat_masks.items()}, B, "B. 同上, 剔除当日涨停 / 跌停")
p1 = (U["date"] <= "2020-12-31").to_numpy()
run(cat_masks, B, "C1. 分段 2017~2020 (那几年 ST 基本未剔除)", cols=("f5", "f20"), dmask=p1 & (U["date"] >= "2017-01-01").to_numpy())
run(cat_masks, B, "C2. 分段 2021 起", cols=("f5", "f20"), dmask=~p1)
up = (U["ret1"] > 0).to_numpy(); dn = (U["ret1"] < 0).to_numpy()
run({k: m & up for k, m in cat_masks.items()}, B, "D1. 按当日方向细分: 当日上涨的上榜", cols=("f5", "f20"))
run({k: m & dn for k, m in cat_masks.items()}, B, "D2. 按当日方向细分: 当日下跌的上榜", cols=("f5", "f20"))
isev = U["cat"].notna().to_numpy()
run({"首次上榜 (近12个月, 仅事件行)": isev & U["first"].fillna(True).to_numpy(), "12个月内多次上榜 (仅事件行)": isev & (~U["first"].fillna(True)).to_numpy()}, B, "E. 近 12 个月首次 vs 多次上榜 (全部原因合并)")
c30 = (U["close"] <= 30).to_numpy()
run({k: m & c30 for k, m in cat_masks.items()}, B, "F. 只看 30 元以下", cols=("f5", "f20"))
# ---------- 事后探索: 同类内对照 (该类事件 vs 同日其他上榜股票) ----------
XB = {c: X.groupby("date")[c].mean() for c in C}
print("\n" + "=" * 8 + " G. 事后探索: 各类事件相对'同日其他上榜股票'的超额 (不是相对全市场) " + "=" * 8)
print("  " + "事件".ljust(30) + "事件数".rjust(9) + "".join(("持%d日 均值(t)/胜率%%" % R.h_of(c)).rjust(24) for c in C))
for k in order[:5]:
    z = X[X["cat"] == k]; cells = []
    for c in C:
        s = pd.Series(z[c].to_numpy(float) - z["date"].map(XB[c]).to_numpy(float), index=z["date"].to_numpy()).dropna().groupby(level=0).mean()
        cells.append("%+.2f(%+.1f)/%2.0f" % (s.mean() * 100, L.nw_t(s.values, R.h_of(c)), (s > 0).mean() * 100))
    print("  " + k.ljust(30) + (f"{len(z):,}").rjust(9) + "".join(x.rjust(24) for x in cells))
print("  各类里当日上涨的占比:", {k: "%.1f%%" % ((z["ret1"] > 0).mean() * 100) for k, z in X.groupby("cat")})
for c in ("f5", "f20", "f60"):
    R.show_years([(k, R.by_year(U, m, c, B)) for k, m in cat_masks.items()], c, B, "H. 各类原因持 %d 日超额逐年" % R.h_of(c))
lap("ALL DONE"); print("EXIT=0")
