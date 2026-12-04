# -*- coding: utf-8 -*-
"""第八轮 D3 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r8_design.md §4): 业绩预告 —— 类型、幅度、公告早晚、年度的深度拆分.
 问题: 本档案浅层记录是"利好组 20 日 +0.18 (t 2.0), 幅度太小"; PEAD-PREG 判死的是"预增 + T+1 开盘 + -8% 止损"的实现. 按预告类型与幅度细分、
 以及预告公告日的早晚 (同一预告期内各公司公告日先后, 用的 forecast 表 ann_date 是真实的逐公司日期), 没人做过.
 样本: fundamental_data.db.forecast, 2016-01 ~ 2026-04; 同一 (code, end_date) 多条时取 ann_date 最新的一条; ann_date 须落在报告期截止日之后 1~120 天.
 事件: 公告日 T 收盘可知, T+1 开盘买入, f5/f20/f60; 超额 = 个股 - 同日全体可比股票等权平均; 按日等权, t 滞后 = 持有期交易日数.
 只读; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r8_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
C = ["f5", "f20", "f60"]
D = R.load_daily(["lu", "ld", "is_st", "cal_ok", "unb", "nbrk60", "pbrk6", "close", "age", "ret1"] + C)
D = D[D["cal_ok"] & ~D["unb"] & (D["nbrk60"] == 0) & (D["pbrk6"] == 0) & ~D["is_st"] & (D["age"] >= 240) & (D["date"] >= "2016-01-01")].reset_index(drop=True)
U = D[np.isfinite(D["f20"])].reset_index(drop=True); del D
B = R.bench_by_date(U, C)
lap(f"可比股票-日 {len(U):,} 行, {U['code'].nunique()} 只, {U['date'].nunique()} 个交易日")
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
FC = pd.read_sql("select ts_code, ann_date, end_date, type, p_change_min, p_change_max, net_profit_min, last_parent_net, update_flag from forecast", c); c.close()
FC["code"] = FC["ts_code"].astype(str).str[:6]
for k in ("p_change_min", "p_change_max", "net_profit_min", "last_parent_net"): FC[k] = pd.to_numeric(FC[k], errors="coerce")
FC["d"] = pd.to_datetime(FC["ann_date"].astype(str), format="%Y%m%d", errors="coerce"); FC["ed"] = pd.to_datetime(FC["end_date"].astype(str), format="%Y%m%d", errors="coerce")
FC = FC.dropna(subset=["code", "d", "ed"])
FC["lag"] = (FC["d"] - FC["ed"]).dt.days
n0 = len(FC); FC = FC[(FC["lag"] >= 1) & (FC["lag"] <= 120)]
FC = FC.sort_values(["code", "ed", "d"]).drop_duplicates(["code", "ed"], keep="last").reset_index(drop=True)
n_dup_d = int(FC.duplicated(["code", "d"]).sum()); FC = FC.sort_values(["code", "d", "ed"]).drop_duplicates(["code", "d"], keep="last").reset_index(drop=True)   # 同一天公告两期预告 (如年报与一季报) 的, 每个事件行只留报告期最新的一条
print(f"预告事件: 原始 {n0:,} 行 -> 报告期窗口内 {n0 - n_dup_d:,}... 同日两期的去重后再计; 剔除公告日窗口外的 {n0 - len(FC) - n_dup_d:,} 行, 同日多期去重 {n_dup_d:,} 行 -> 事件 {len(FC):,} 个; 同一 (code, 报告期) 取公告最晚的一条")
print("  类型分布:", FC["type"].value_counts().to_dict())
FC["幅度"] = FC[["p_change_min", "p_change_max"]].mean(axis=1)
print("  幅度可算 (min/max 都有) 的 %d (%.1f%%), 分位 %s" % (int(FC["幅度"].notna().sum()), FC["幅度"].notna().mean() * 100, FC["幅度"].quantile([.1, .5, .9]).round(1).to_dict()))
# 公告早晚: 同一报告期 (end_date) 内的公告日百分位
FC["q"] = FC["ed"].astype(str)
FC["早percentile"] = FC.groupby("q")["d"].rank(pct=True)
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
# ---------- 与日线行对齐 ----------
key = pd.MultiIndex.from_frame(FC[["code", "d"]]); ukey = pd.MultiIndex.from_frame(U[["code", "date"]])
for col in ("type", "幅度", "早percentile"):
    m = FC.set_index(["code", "d"])[col]
    U[col] = pd.Series(ukey.map(m).to_numpy(), index=U.index)
isev = U["type"].notna(); X = U[isev].copy()
lap(f"能对上日线行 (公告日 T 在样本宇宙内) 的事件 {len(X):,} ({len(X) / max(len(FC), 1) * 100:.1f}%)")
types = [t for t in FC["type"].value_counts().index if t != "不确定"]
def run(masks, BB, title, cols=("f5", "f20", "f60"), dmask=None, base=None):
    ms = {k: (m if dmask is None else (m & dmask)) for k, m in masks.items()}
    bb = BB if base is None else base
    R.show_ev([(k, R.ev_stats(base if base is not None else U, m, list(cols), bb)) for k, m in ms.items()], list(cols), title)
tmask = {t: (U["type"] == t).to_numpy() for t in types}
run(tmask, B, "A. 按预告类型, T+1 开盘买入后的超额 (2016~2026 全样本)")
print("  当日涨停 / 跌停占各事件的比例:", {k: "%.1f%% / %.1f%%" % ((m & U['lu'].to_numpy()).sum() / m.sum() * 100, (m & U['ld'].to_numpy()).sum() / m.sum() * 100) for k, m in tmask.items()})
run({k: m & ~U["lu"].to_numpy() & ~U["ld"].to_numpy() for k, m in tmask.items()}, B, "B. 同上, 剔除当日涨停 / 跌停")
amp_ok = U["幅度"].notna().to_numpy()
U["幅度档"] = np.where(amp_ok, pd.qcut(U.loc[amp_ok, "幅度"], 5, labels=False).reindex(U.index).to_numpy() + 1, np.nan)
U["幅度档"] = pd.to_numeric(U["幅度档"], errors="coerce").map(lambda x: nm5.get(int(x)) if x == x else None)
run({("幅度 " + v): (U["幅度档"] == v).to_numpy() for v in nm5.values()}, B, "C. 按预告幅度五档 (预告净利变动区间的中点; 档在全体预告事件内分)", cols=("f5", "f20", "f60"))
U["早晚档"] = np.where(U["早percentile"].notna(), pd.qcut(U.loc[U["早percentile"].notna(), "早percentile"], 3, labels=False).reindex(U.index).to_numpy() + 1, np.nan)
U["早晚"] = U["早晚档"].map({1.0: "公告早 (期内前1/3)", 2.0: "公告中 (期内中1/3)", 3.0: "公告晚 (期内后1/3)"})
run({("公告 " + v.split(" ")[1] if False else v): (U["早晚"] == v).to_numpy() for v in ("公告早 (期内前1/3)", "公告中 (期内中1/3)", "公告晚 (期内后1/3)")}, B, "D. 按公告日在同一预告期内的先后三档 (全部类型合并)", cols=("f5", "f20", "f60"))
p1 = (U["date"] <= "2020-12-31").to_numpy()
run({"预增 2016~2020": tmask["预增"] & p1, "预增 2021起": tmask["预增"] & ~p1, "预减 2016~2020": tmask["预减"] & p1, "预减 2021起": tmask["预减"] & ~p1,
     "首亏 2016~2020": tmask.get("首亏", np.zeros(len(U), bool)) & p1, "首亏 2021起": tmask.get("首亏", np.zeros(len(U), bool)) & ~p1}, B, "E. 三个大类的分段 (第一版标签误写 2017~2020: p1 的切点是 2020-12-31 而宇宙自 2016 年起, 实际是 2016~2020; 2026-11-30 独立校验员乙指出后改正)", cols=("f5", "f20"))
for c in ("f5", "f20", "f60"):
    R.show_years([(t, R.by_year(U, m, c, B)) for t, m in tmask.items() if t in ("预增", "预减", "首亏", "扭亏")], c, B, "F. 主要类型持 %d 日超额逐年" % R.h_of(c))
run({("幅度 " + v): (U["幅度档"] == v).to_numpy() & ~U["lu"].to_numpy() & ~U["ld"].to_numpy() for v in nm5.values()}, B, "G. 幅度五档, 剔除当日涨停 / 跌停", cols=("f5", "f20"))
lap("ALL DONE"); print("EXIT=0")
