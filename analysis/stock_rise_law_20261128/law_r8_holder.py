# -*- coding: utf-8 -*-
"""第八轮 D4 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r8_design.md §5): 股东减持 —— 幅度 x 窗口的深度拆分.
 数据实情 (实跑中逐层查明, 设计 §5 的假设改了两处, 见设计 §7 偏离记录):
  (1) 本地 holder_change 表 60,292 条有效记录全部是持股减少 (无增持记录; 增持方向引用档案 HOLDER-INCREASE-EVENT-NO-EDGE);
  (2) hold_after 一列全部为 0 (占位列, 不可用), 可用的是 hold_before (变动前持股) 与 change_qty (本次变动股数, 全为减持).
 事件: 变动日 T (change_date) 收盘可知, T+1 开盘买入, f5/f20/f60; 超额 = 个股 - 同日全体可比股票等权平均; 按日等权, t 滞后 = 持有期交易日数.
 幅度两个口径: 冲击比 = 减持股数 x 当日收盘 / 20 日日均成交额 (减持市值相对日常流动性); 占比 = 减持股数 / 变动前持股合计 (同日同股).
 只读; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r8_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
C = ["f5", "f20", "f60", "amt20", "close"]
D = R.load_daily(["lu", "ld", "is_st", "cal_ok", "unb", "nbrk60", "pbrk6", "close", "age", "ret1", "amt20"] + C)
D = D[D["cal_ok"] & ~D["unb"] & (D["nbrk60"] == 0) & (D["pbrk6"] == 0) & ~D["is_st"] & (D["age"] >= 240) & (D["date"] >= "2014-01-01")].reset_index(drop=True)
U = D[np.isfinite(D["f20"])].reset_index(drop=True); del D
B = R.bench_by_date(U, C)
lap(f"可比股票-日 {len(U):,} 行, {U['code'].nunique()} 只, {U['date'].nunique()} 个交易日")
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
H = pd.read_sql("select exchange, code, name, person, duty, stock_type, hold_before, change_qty, hold_after, change_date, reason from holder_change", c); c.close()
H["code"] = H["code"].astype(str).str[-6:].str.zfill(6)
for k in ("hold_before", "change_qty", "hold_after"): H[k] = pd.to_numeric(H[k], errors="coerce")
H["d"] = pd.to_datetime(H["change_date"].astype(str), errors="coerce")
H = H.dropna(subset=["code", "d", "hold_before", "change_qty"])
n_after0 = int((H["hold_after"] == 0).sum()); n_after = int(H["hold_after"].notna().sum())
print(f"原始 {len(H):,} 行; hold_after 非空 {n_after:,} 行中为 0 的 {n_after0:,} ({n_after0 / max(n_after, 1) * 100:.1f}%) —— 该列是占位列, 不可用 (设计 §5 用它算方向的假设作废)")
n_pos = int((H["change_qty"] > 0).sum()); n_neg = int((H["change_qty"] < 0).sum())
print(f"change_qty 的符号分布: >0 (增持方向) {n_pos:,} 行, <0 (减持方向) {n_neg:,} 行 —— 独立校验员乙指出 change_qty 是带符号的, 第一版把 >0 当减持方向标反了 (作废重跑)")
# 方向按 change_qty 的符号: >0 = 增持, <0 = 减持 (幅度用绝对值)
H["方向"] = np.where(H["change_qty"] > 0, "增持", "减持")
H["股数"] = H["change_qty"].abs()
H = H[H["股数"] > 0]
for drc in ("增持", "减持"):
    z = H[H["方向"] == drc]
    lap(f"{drc}记录 {len(z):,} 条, {z['code'].nunique()} 只, {z['d'].min().date()} ~ {z['d'].max().date()}; 股数分位 {z['股数'].quantile([.1, .5, .9]).round(0).to_dict()}")
print("  stock_type 构成 (全部):", H["stock_type"].value_counts().to_dict())
# 同一 (code, 日) 合并: 净股数 = 带符号求和; 事件按净方向分, 幅度用 |净股数|
G = H.groupby(["code", "d"]).agg(qty=("change_qty", "sum"), n=("change_qty", "size"), 增=("股数", lambda s: s[H.loc[s.index, "方向"] == "增持"].sum()), 减=("股数", lambda s: s[H.loc[s.index, "方向"] == "减持"].sum())).reset_index()
G = G[G["qty"] != 0]
G["净方向"] = np.where(G["qty"] > 0, "净增持", "净减持")
G["股数"] = G["qty"].abs()
G["增减"] = np.where(G["净方向"] == "净增持", G["增"], G["减"])
lap(f"按 (code, 变动日) 合并后 {len(G):,} 个事件; 净方向: {G['净方向'].value_counts().to_dict()}; 每事件记录数中位 {int(G['n'].median())}; 净股数分位 {G['股数'].quantile([.1, .5, .9]).round(0).to_dict()}")
key = pd.MultiIndex.from_frame(G[["code", "d"]]); ukey = pd.MultiIndex.from_frame(U[["code", "date"]])
for col in ("qty", "股数", "净方向", "增减", "n"):
    m = G.set_index(["code", "d"])[col]
    U[col] = pd.Series(ukey.map(m).to_numpy(), index=U.index)
isev = U["净方向"].notna(); X = U[isev].copy()
lap(f"能对上日线行 (变动日 T 在样本宇宙内) 的事件 {len(X):,} ({len(X) / max(len(G), 1) * 100:.1f}%)")
X["冲击比"] = X["股数"] * X["close"] / X["amt20"].clip(lower=1)
U["冲击比"] = U["股数"] * U["close"] / U["amt20"].clip(lower=1)
U.loc[~isev, "冲击比"] = np.nan
print("  冲击比 (变动市值 / 20 日日均成交额) 分位:", X["冲击比"].quantile([.1, .5, .9]).round(2).to_dict())
def run(masks, BB, title, cols=("f5", "f20", "f60"), dmask=None):
    ms = {k: (m if dmask is None else (m & dmask)) for k, m in masks.items()}
    R.show_ev([(k, R.ev_stats(U, m, list(cols), BB)) for k, m in ms.items()], list(cols), title)
dmasks = {k: (U["净方向"] == k).to_numpy() for k in ("净增持", "净减持")}
run(dmasks, B, "A. 按净方向 (同日全部记录带符号变动股数之和的符号), T+1 开盘买入后的超额 (2014~2026 全样本)")
print("  当日涨停 / 跌停占比:", {k: "%.1f%% / %.1f%%" % ((U.loc[isev & (U['净方向'] == k), 'lu']).mean() * 100, (U.loc[isev & (U['净方向'] == k), 'ld']).mean() * 100) for k in dmasks})
run({k: m & ~U["lu"].to_numpy() & ~U["ld"].to_numpy() for k, m in dmasks.items()}, B, "B. 同上, 剔除当日涨停 / 跌停")
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
U["冲击档"] = np.nan
q = pd.qcut(X["冲击比"], 5, labels=False, duplicates="drop").to_numpy() + 1
U.loc[X.index, "冲击档"] = q
def masks_of(lab):
    return {lab.replace("档", "") + " " + nm5[k]: (U[lab] == k).to_numpy() for k in range(1, 6) if (U.loc[isev, lab] == k).any()}
run(masks_of("冲击档"), B, "C1. 按冲击比五档 (全部事件合并; 变动市值 / 20 日日均成交额)")
print("  各档冲击比切点:", pd.qcut(X["冲击比"], 5, retbins=True, duplicates="drop")[1].round(2).tolist())
for drc in ("净增持", "净减持"):
    sub = (U["净方向"] == drc).to_numpy()
    z = U[sub & U["冲击比"].notna()].copy()
    qq = pd.qcut(z["冲击比"], 5, labels=False, duplicates="drop").to_numpy() + 1
    masks = {}
    for k in range(1, 6):
        m = np.zeros(len(U), bool); m[np.flatnonzero(sub & U["冲击比"].notna())[qq == k]] = True
        masks[f"{drc} 冲击比 " + nm5[k]] = m
    run(masks, B, f"C{1 if drc == '净增持' else 2}. {drc}按冲击比五档 (在该方向的事件内分)", cols=("f5", "f20", "f60"))
run({k: m & ~U["lu"].to_numpy() & ~U["ld"].to_numpy() for k, m in dmasks.items()}, B, "D. 净方向两组, 剔除当日涨停 / 跌停")
p1 = (U["date"] <= "2020-12-31").to_numpy()
run(dmasks, B, "E1. 净方向两组, 2017~2020 段", cols=("f5", "f20"), dmask=p1)
run(dmasks, B, "E2. 净方向两组, 2021 起段", cols=("f5", "f20"), dmask=~p1)
for c in ("f5", "f20", "f60"):
    R.show_years([(k, R.by_year(U, m, c, B)) for k, m in dmasks.items()], c, B, "F. 净增持 / 净减持持 %d 日超额逐年" % R.h_of(c))
lap("ALL DONE"); print("EXIT=0")
