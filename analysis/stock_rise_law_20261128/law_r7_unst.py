# -*- coding: utf-8 -*-
"""第七轮 D3 (2026-11-29, 设计见 reports/stock_rise_law_20261128/law_r7_design.md §4): 摘帽 / 戴帽事件 (2021 年起).
 事件日 T = 逐日 ST 源里标记翻转的第一天 (同一股票相邻两条记录间隔 <= 10 天): 摘帽 (1 -> 0), 戴帽 (0 -> 1). 2021-01 ~ 2026-10, 主板 + 创业板.
 摘帽: 两个入场点 —— T 日开盘 (撤销风险警示的公告在前一晚已披露) 与 T 日收盘 (保守); 之后 1 / 5 / 20 / 60 / 120 日超额; 事件前 20 日.
 戴帽 (持有者视角): T 日相对前一日收盘的涨跌、T 日收盘是否跌停 (卖不掉), 以及 T 日收盘之后 5 / 20 / 60 / 120 日超额.
 基准: 同日老股票 (上市 >= 730 天、次日买得到、非 ST、之后 120 行内无复权断点) 相同口径的等权平均.
 另报: 摘帽后 12 个月内再次戴帽的比例; 摘帽后第 1~12 个月的逐月超额.
 只读数据库与系统临时目录 parquet; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
STDB = "D:/workbuddyspace/data/baostock/baostock_daily.db"
FO = [f"fo{h}" for h in (1, 5, 20, 60, 120)]; FF = [f"f{h}" for h in (1, 5, 20, 60, 120)]
# ---------- 事件 ----------
c = sqlite3.connect("file:%s?mode=ro" % STDB, uri=True)
S = pd.read_sql("select code, date, isST from daily where date>='2020-10-01' and date<='2026-10-31'", c); c.close()
S = S[S["code"].isin(set(pd.read_parquet(R.PQ, columns=["code"])["code"].unique()))]
S["d"] = pd.to_datetime(S["date"]); S = S.sort_values(["code", "d"]).reset_index(drop=True)
S["prev"] = S.groupby("code")["isST"].shift(1); S["gapd"] = S.groupby("code")["d"].diff().dt.days
ok = S["gapd"] <= 10
EV = pd.concat([S[ok & (S["prev"] == 1) & (S["isST"] == 0)].assign(kind="摘帽"), S[ok & (S["prev"] == 0) & (S["isST"] == 1)].assign(kind="戴帽")])[["code", "d", "kind"]]
EV = EV[(EV["d"] >= "2021-01-01") & (EV["d"] <= "2026-10-31")].reset_index(drop=True)
# 一只股票在同一段里第一次翻转才算一个事件 (同一天只有一条)
print("事件数: %s; 逐年: %s" % (dict(EV["kind"].value_counts()), {k: v.groupby(v["d"].dt.year).size().to_dict() for k, v in EV.groupby("kind")}))
# ---------- 日线行 ----------
D = R.load_daily(["gap", "ret1", "lu", "ld", "is_st", "cal_ok", "unb", "nbrk120", "age", "close", "pre20", "me"] + FO + FF)
D = D.sort_values(["code", "date"]).reset_index(drop=True)
g = D.groupby("code", sort=False)
D["p_cal_ok"] = g["cal_ok"].shift(1); D["p_unb"] = g["unb"].shift(1)                       # 前一行 (同一股票) 的"次日是否交易日 / 次日开盘是否买不到"
D["n_after"] = D.groupby("code", sort=False)["date"].transform("size") - 1 - g.cumcount()   # 该行之后同一股票还有多少行行情
D["d21"] = g["date"].shift(21)                                                                  # 往前数 21 行的日期 (事件前窗口的起点)
old = (D["age"] >= 730) & D["cal_ok"] & ~D["unb"] & (D["nbrk120"] == 0) & ~D["is_st"] & (D["date"] >= "2021-01-01")
O = D[old]; BO = {c: O.groupby("date")[c].mean() for c in FO + FF + ["pre20"]}
E = EV.merge(D, left_on=["code", "d"], right_on=["code", "date"], how="inner")
lap(f"事件 {len(EV):,} 个, 其中能在日线里找到事件日行的 {len(E):,} 个 (找不到的 {len(EV) - len(E)} 个: 事件日当天没有成交 / 代码不在主板创业板 / 已无行情); 老股票基准行 {len(O):,}")
# 退市整理期首日: 简称变成"退市XX", 逐日 ST 源的标记由 1 变 0, 会被当成"摘帽"; 首日不设涨跌幅, 常见跌幅 50%~95%. 判定: 事件日涨跌 <= -20%, 或之后 30 行内行情就结束.
E["退市整理首日"] = (E["ret1"] <= -0.20) | (E["n_after"] <= 30)
for k in ("摘帽", "戴帽"):
    z = E[E["kind"] == k]; print("  %s: 事件日行 %d 个, 其中退市整理首日 / 无涨跌幅限制的异常日 %d 个 (剔除; 其事件日涨跌中位 %+.1f%%)" % (k, len(z), int(z["退市整理首日"].sum()), z.loc[z["退市整理首日"], "ret1"].median() * 100))
E = E[~E["退市整理首日"]]
E["pre_ok"] = (E["date"] - E["d21"]) <= pd.Timedelta(days=45)                              # 事件前 20 日的窗口在日历上连续 (没跨长期停牌)
print("  事件前 20 日窗口在日历上连续 (21 行跨度 <= 45 天) 的: 摘帽 %d / %d, 戴帽 %d / %d" % (int(E.loc[E['kind'] == '摘帽', 'pre_ok'].sum()), int((E['kind'] == '摘帽').sum()), int(E.loc[E['kind'] == '戴帽', 'pre_ok'].sum()), int((E['kind'] == '戴帽').sum())))
def rep(z, cols, BO_, title):
    print("\n  " + title + "  [按日等权: 均值 (t) / 胜率%;  个股口径: 均值 / 胜率%]")
    for lab, zz in z:
        cells = []
        for c in cols:
            if len(zz) == 0: cells.append("-".rjust(30)); continue
            ex = zz[c].to_numpy(float) - zz["date"].map(BO_[c]).to_numpy(float); f = np.isfinite(ex); ex = ex[f]
            s = pd.Series(ex, index=zz["date"].to_numpy()[f]).groupby(level=0).mean()
            cells.append(("%+.2f(%+.1f)/%2.0f  %+.2f/%2.0f" % (s.mean() * 100, L.nw_t(s.values, R.h_of(c)), (s > 0).mean() * 100, ex.mean() * 100, (ex > 0).mean() * 100)).rjust(34))
        print("    " + lab.ljust(26) + (f"{len(zz):,}").rjust(7) + "".join(cells))
# ---------- 摘帽 ----------
U = E[E["kind"] == "摘帽"]
print("\n" + "=" * 8 + " A. 摘帽 (ST -> 非 ST), 事件日 T " + "=" * 8)
print("  T 日: 开盘跳空 均值 %+.2f%% 中位 %+.2f%%; T 日涨跌 均值 %+.2f%% 中位 %+.2f%%; T 日收盘涨停 %.1f%%; T 日开盘买不到 %.1f%%; T 的前一个交易日停牌 (撤销风险警示的常规做法: 公告后停牌一天) %.1f%%; T 日涨跌 >= 20%% (创业板摘帽日或仍无涨跌幅限制) %.1f%%" % (
    U["gap"].mean() * 100, U["gap"].median() * 100, U["ret1"].mean() * 100, U["ret1"].median() * 100, U["lu"].mean() * 100, U["p_unb"].astype(bool).mean() * 100, (~U["p_cal_ok"].astype(bool)).mean() * 100, (U["ret1"] >= 0.20).mean() * 100))
print("  按月份分布:", {int(k): int(v) for k, v in U.groupby(U["date"].dt.month).size().items()})
rep([("事件前 20 日 (T-20 收盘 -> T-1 收盘; 窗口连续)", U[U["pre_ok"]])], ["pre20"], BO, "A1. 事件前")
rep([("全部", U), ("T 日开盘买得到", U[~U["p_unb"].astype(bool)]), ("T 日收盘未涨停", U[~U["lu"].astype(bool)]), ("T 日收盘涨停", U[U["lu"].astype(bool)])], FO, BO, "A2. T 日开盘买入 (公告已披露), 之后 1 / 5 / 20 / 60 / 120 日")
rep([("全部", U), ("T 日收盘未涨停", U[~U["lu"].astype(bool)]), ("T 日收盘涨停", U[U["lu"].astype(bool)])], FF, BO, "A3. T 日收盘买入 (即 T+1 开盘入场), 之后 1 / 5 / 20 / 60 / 120 日")
yr = U["date"].dt.year
rep([(str(y), U[yr == y]) for y in sorted(yr.unique())], ["fo20", "fo60", "fo120"], BO, "A4. 分年 (T 日开盘买入, 持 20 / 60 / 120 日)")
rep([("2021~2023", U[U["date"] <= "2023-12-31"]), ("2024 起", U[U["date"] > "2023-12-31"])], ["fo20", "fo60", "fo120"], BO, "A5. 分段 (T 日开盘买入)")
# ---------- 摘帽后逐月 ----------
M = D[D["me"] & D["cal_ok"] & ~D["unb"] & ~D["is_st"] & (D["nbrk120"] == 0) & (D["date"] >= "2021-01-01") & (D["date"] <= "2026-10-31")]
X = M.rename(columns={"date": "mdate"}).merge(U[["code", "date"]].rename(columns={"date": "edate"}), on="code")
X = X[(X["mdate"] > X["edate"]) & (X["mdate"] <= X["edate"] + pd.Timedelta(days=400))].copy()
X["k"] = ((X["mdate"] - X["edate"]).dt.days / 30.44).astype(int) + 1; X["date"] = X["mdate"]
bm = D[D["me"] & D["cal_ok"] & ~D["unb"] & ~D["is_st"] & (D["nbrk120"] == 0) & (D["age"] >= 730) & (D["date"] >= "2021-01-01")].groupby("date")["f20"].mean()
X = X[X["k"] <= 12]; X["ex"] = X["f20"] - X["date"].map(bm)
print("\n  A6. 摘帽后第 k 个月 (月末买入、持 20 日) 的超额: 均值 / 中位 (个点), 次数")
print("      " + "  ".join("%d: %+.2f/%+.2f(%d)" % (k, v["ex"].mean() * 100, v["ex"].median() * 100, len(v)) for k, v in X.groupby("k")))
# ---------- 摘帽后再次戴帽 ----------
ON = EV[EV["kind"] == "戴帽"].rename(columns={"d": "d2"}); back = U[["code", "date"]].merge(ON[["code", "d2"]], on="code"); back = back[(back["d2"] > back["date"]) & (back["d2"] <= back["date"] + pd.Timedelta(days=365))]
print("  A7. 摘帽后 12 个月内再次戴帽: %d / %d = %.1f%%" % (len(back), len(U), len(back) / max(len(U), 1) * 100))
# ---------- 戴帽 ----------
V = E[E["kind"] == "戴帽"]
print("\n" + "=" * 8 + " B. 戴帽 (非 ST -> ST), 事件日 T (持有者视角) " + "=" * 8)
print("  T 日: 开盘跳空 均值 %+.2f%% 中位 %+.2f%%; T 日涨跌 均值 %+.2f%% 中位 %+.2f%%; T 日收盘跌停 (卖不掉) %.1f%%; T 日开盘即跌停 %.1f%%; T 不是前一交易日的下一交易日 %.1f%%" % (
    V["gap"].mean() * 100, V["gap"].median() * 100, V["ret1"].mean() * 100, V["ret1"].median() * 100, V["ld"].mean() * 100, (V["gap"] <= -0.045).mean() * 100, (~V["p_cal_ok"].astype(bool)).mean() * 100))
rep([("事件前 20 日 (T-20 收盘 -> T-1 收盘; 窗口连续)", V[V["pre_ok"]])], ["pre20"], BO, "B1. 事件前")
pv = V[V["pre_ok"]].copy(); pv["ex"] = pv["pre20"] - pv["date"].map(BO["pre20"])
print("  戴帽前 20 日超额 按年 (按日等权均值 / 个股中位, 个点):", {int(y): "%+.1f / %+.1f" % (v.groupby(v["date"].dt.dayofyear).first()["ex"].mean() * 100, v["ex"].median() * 100) for y, v in pv.groupby(pv["date"].dt.year)})
print("  戴帽前 20 日超额 按事件年份 (按日等权均值 / 个股中位, 个点):", {int(y): "%+.1f / %+.1f" % (s.mean() * 100, v["ex"].median() * 100) for y, v in pv.groupby(pv["date"].dt.year) for s in [pd.Series(v["ex"].to_numpy(), index=v["date"].to_numpy()).groupby(level=0).mean()]})
print("  戴帽事件按月份:", {int(k): int(v) for k, v in V.groupby(V["date"].dt.month).size().items()})
ns = V[~V["ld"].astype(bool)]
print("  T 日收盘未跌停的 %d 个: T 日涨跌 中位 %+.1f%%, 均值 %+.1f%%, 最差 %+.1f%%, 最好 %+.1f%%; 其中 T 日上涨的 %d 个; 按年 %s" % (
    len(ns), ns["ret1"].median() * 100, ns["ret1"].mean() * 100, ns["ret1"].min() * 100, ns["ret1"].max() * 100, int((ns["ret1"] > 0).sum()), {int(y): int(v) for y, v in ns.groupby(ns["date"].dt.year).size().items()}))
print("  这 %d 个里, 之前 20 日窗口连续的 %d 个; T 日开盘价相对前收 中位 %+.1f%%" % (len(ns), int(ns["pre_ok"].sum()), ns["gap"].median() * 100))
rep([("全部 (T 日收盘卖出)", V), ("T 日收盘未跌停 (卖得掉)", V[~V["ld"].astype(bool)]), ("T 日收盘跌停 (当日卖不掉, 按次日开盘起算)", V[V["ld"].astype(bool)])], FF, BO, "B2. T 日收盘之后 1 / 5 / 20 / 60 / 120 日 (相对同日老股票同口径)")
b2 = {c: (1 + O["ret1"]) * (1 + O[c]) - 1 for c in FF}; b2 = {c: pd.Series(v.to_numpy(), index=O["date"].to_numpy()).groupby(level=0).mean() for c, v in b2.items()}   # 老股票同样从 T-1 收盘起算 (先逐股相乘再等权)
rep([("持有者: T-1 收盘起算 (含戴帽当日)", V.assign(**{c: (1 + V["ret1"]) * (1 + V[c]) - 1 for c in FF}))], FF, b2, "B3. 前一日收盘持有不动, 之后 1 / 5 / 20 / 60 / 120 日的总收益相对老股票 (老股票同样从 T-1 收盘起算)")
yr = V["date"].dt.year
rep([(str(y), V[yr == y]) for y in sorted(yr.unique())], ["f20", "f60", "f120"], BO, "B4. 分年 (T 日收盘之后 20 / 60 / 120 日)")
# ---------- 对照: 摘帽日前后各 5 个交易日的逐日超额 (事件时间路径) ----------
lap("ALL DONE"); print("EXIT=0")
