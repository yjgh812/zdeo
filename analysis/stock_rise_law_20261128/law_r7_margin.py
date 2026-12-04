# -*- coding: utf-8 -*-
"""第七轮 D4 (2026-11-29, 设计见 reports/stock_rise_law_20261128/law_r7_design.md §5): 融资盘浓度 (水平) 与 量比.
 (1) 融资盘浓度: 宇宙 = 有融资余额记录的股票 (两融标的), 2020-01 ~ 2026-10 (流通市值自 2020-01 起才有); 指标 = 融资余额 / 流通市值 (月末);
     每月在两融标的宇宙内分五档. 基准: 两融标的宇宙等权 (主口径) 与全体可买股票等权 (对照). 持 20 / 60 / 120 / 250 日.
     控制 (逐月秩回归): 对数成交额、对数流通市值、20 日涨幅、换手率.
 (2) 量比 (附带一张表): 20 日日均成交额 / 过去 250 日日均成交额, 全宇宙五档, 2017 年起, 全宇宙基准, 控制对数成交额与 20 日涨幅.
 定位: 描述统计; 证伪档案判死的是"融资余额单日异动"当选股池过滤器与各类放量突破策略, 不是这两张表. 只读; 只打印."""
import os, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
HS = (20, 60, 120, 250); F = [f"fwd{h}" for h in HS]
P = pd.read_parquet(os.path.join(L.TMP, "law_kb_panel.parquet"), columns=["code", "date", "board", "list_age_days", "tradable", "is_st", "amt20", "ret20", "rzye", "circ_mv", "turnover_rate"] + F)
U = P[P["board"].isin(["MAIN", "CYB"]) & (P["list_age_days"] >= 240) & P["tradable"] & ~P["is_st"] & (P["date"] <= "2026-10-31")].copy(); del P
for h in HS: U[f"ex{h}"] = U[f"fwd{h}"] - U.groupby("date")[f"fwd{h}"].transform("mean")
U["lamt"] = np.log(U["amt20"].clip(lower=1))
UMF = {h: U.groupby("date")[f"fwd{h}"].mean() for h in HS}
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
# ---------- (1) 融资盘浓度 ----------
E = U[U["rzye"].notna() & U["circ_mv"].notna() & (U["circ_mv"] > 0) & (U["date"] >= "2020-01-01")].copy()
E["ratio"] = E["rzye"] / E["circ_mv"]; E["lmv"] = np.log(E["circ_mv"].clip(lower=1)); E["lrz"] = np.log(E["rzye"].clip(lower=1))
UME = {h: E.groupby("date")[f"fwd{h}"].mean() for h in HS}
lap(f"全宇宙 {len(U):,} 股票-月; 两融标的且可算占比的 {len(E):,} 股票-月 ({E['date'].nunique()} 个月, {E['date'].min().date()} ~ {E['date'].max().date()}), 占同期全宇宙 {len(E) / max(len(U[U['date'] >= '2020-01-01']), 1) * 100:.1f}%")
print("  融资余额/流通市值 分位 (%):", (E["ratio"].quantile([.1, .5, .9, .99]) / 1e4 * 100).round(2).to_dict(), "| 两融标的里对数流通市值的中位 %.2f, 全宇宙 %.2f" % (E["lmv"].median(), U.loc[U["date"] >= "2020-01-01", "circ_mv"].clip(lower=1).pipe(np.log).median()))
E["档"] = L.quint(E, "ratio", 5, lambda x: nm5[x]); E["余额档"] = L.quint(E, "lrz", 5, lambda x: nm5[x])
T = pd.concat([L.basket(E, (E["档"] == v).to_numpy(), "融资占比 " + v, UM=UME) for v in nm5.values()], ignore_index=True)
L.show(T, "A1. 融资余额 / 流通市值 五档 (每月在两融标的内分档) —— 基准 = 两融标的宇宙等权", hs=HS, cols=("月均超额", "校正t", "月度胜率%", "个股胜率%"))
print("  各档切点中位数 (%):", (E.groupby("date")["ratio"].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median() / 1e4 * 100).round(2).to_dict())   # 面板里融资余额单位是元、流通市值单位是万元, 比值 x 1e-4 = 占比
T = pd.concat([L.basket(E, (E["档"] == v).to_numpy(), "融资占比 " + v, UM=UMF) for v in nm5.values()], ignore_index=True)
L.show(T, "A2. 同上 —— 基准换成全体可买股票", hs=HS, cols=("月均超额", "校正t", "月度胜率%"))
T = pd.concat([L.basket(E, (E["余额档"] == v).to_numpy(), "融资余额 " + v, UM=UME) for v in nm5.values()], ignore_index=True)
L.show(T, "A3. 对照: 融资余额的绝对水平 (对数) 五档 —— 基准 = 两融标的宇宙等权", hs=HS, cols=("月均超额", "校正t", "月度胜率%"))
Fm = L.fm(E, [f"ex{h}" for h in HS], ["ratio", "lamt", "lmv", "ret20"]); L.show_fm(Fm, "A4. 逐月秩回归 (两融标的内): 远期超额的秩 ~ 秩(融资占比) + 秩(对数成交额) + 秩(对数流通市值) + 秩(20 日涨幅)")
E2 = E[E["turnover_rate"].notna()].copy()
Fm = L.fm(E2, [f"ex{h}" for h in HS], ["ratio", "lamt", "lmv", "ret20", "turnover_rate"]); L.show_fm(Fm, "A5. 同上, 再加换手率")
print("\n  A6. 逐年: 融资占比最高档减最低档的月均超额 (基准 = 两融标的), 持 20 / 60 日:")
for h in (20, 60):
    a = E[E["档"] == "5 最高"].groupby("date")[f"fwd{h}"].mean(); b = E[E["档"] == "1 最低"].groupby("date")[f"fwd{h}"].mean(); d = (a - b).dropna()
    print(f"    持 {h} 日: " + "  ".join(f"{y}:{v * 100:+.2f}" for y, v in d.groupby(d.index.year).mean().items()))
lap("融资盘浓度完成")
# ---------- (2) 量比 ----------
V = R.load_daily(["me", "cal_ok", "unb", "amt20", "amt250"])
V = V[V["me"] & V["cal_ok"] & ~V["unb"] & V["amt250"].notna() & (V["amt20"] > 0)].rename(columns={"amt20": "amt20_d"})
Q = U.merge(V[["code", "date", "amt250"]], on=["code", "date"], how="inner"); Q["vr"] = Q["amt20"] / Q["amt250"]
Q = Q[np.isfinite(Q["vr"]) & (Q["vr"] > 0)].reset_index(drop=True)
for h in HS: Q[f"ex{h}"] = Q[f"fwd{h}"] - Q.groupby("date")[f"fwd{h}"].transform("mean")
UMQ = {h: Q.groupby("date")[f"fwd{h}"].mean() for h in HS}
Q["档"] = L.quint(Q, "vr", 5, lambda x: nm5[x])
lap(f"量比可算的股票-月 {len(Q):,} (占全宇宙 {len(Q) / len(U) * 100:.1f}%), {Q['date'].min().date()} ~ {Q['date'].max().date()}")
T = pd.concat([L.basket(Q, (Q["档"] == v).to_numpy(), "量比 " + v, UM=UMQ) for v in nm5.values()], ignore_index=True)
L.show(T, "B1. 量比 (20 日日均成交额 / 250 日日均成交额) 五档 —— 基准 = 全体可买股票", hs=HS, cols=("月均超额", "校正t", "月度胜率%", "个股胜率%"))
print("  各档切点中位数:", Q.groupby("date")["vr"].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(2).to_dict())
Fm = L.fm(Q, [f"ex{h}" for h in HS], ["vr", "lamt", "ret20"]); L.show_fm(Fm, "B2. 逐月秩回归: 远期超额的秩 ~ 秩(量比) + 秩(对数成交额) + 秩(20 日涨幅)")
print("\n  B3. 逐年: 量比最高档减最低档的月均超额, 持 20 / 60 日:")
for h in (20, 60):
    a = Q[Q["档"] == "5 最高"].groupby("date")[f"fwd{h}"].mean(); b = Q[Q["档"] == "1 最低"].groupby("date")[f"fwd{h}"].mean(); d = (a - b).dropna()
    print(f"    持 {h} 日: " + "  ".join(f"{y}:{v * 100:+.2f}" for y, v in d.groupby(d.index.year).mean().items()))
# 成交额五档同口径对照 (区分"冷热"与"相对自己历史的量")
Q["额档"] = L.quint(Q, "amt20", 5, lambda x: nm5[x])
T = pd.concat([L.basket(Q, (Q["额档"] == v).to_numpy(), "20 日成交额 " + v, UM=UMQ) for v in nm5.values()], ignore_index=True)
L.show(T, "B4. 对照: 20 日日均成交额的水平 五档 (同一批股票-月)", hs=(20, 60, 250), cols=("月均超额", "校正t", "月度胜率%"))
print("  量比五档里成交额属于最低两档的比例:", {v: "%.0f%%" % (Q.loc[Q['档'] == v, 'amt20'].pipe(lambda s: (s <= Q['amt20'].quantile(0.4))).mean() * 100) for v in nm5.values()})
lap("ALL DONE"); print("EXIT=0")
