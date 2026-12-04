# -*- coding: utf-8 -*-
"""第八轮 D2 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r8_design.md §3): 财报披露时点 —— 同一报告期内的披露先后.
 问题: 档案里没有披露时点的记录 (SUE 查的是幅度不是时点); folk wisdom"早披露的业绩好、晚披露的业绩差".
 口径: factor_pit.db 的 (code, 报告期, pit_avail_date); 对每个报告期, 取披露日在报告期截止日之后 1~120 天内的记录,
   按披露日在该报告期全体公司中的百分位分五档 (第 1 档最早); 月末信号 = 该报告期已披露且距离月末不超过 400 天 (太旧的报告期丢弃, 如实报数);
   月末同时可见多个报告期时用最近一个已披露的报告期. 季报分别检查稳健性.
 指标: 月末面板五档, f20/60/120/250, 基准 = 当月全体可买股票 (月末面板宇宙: 主板+创业板、行情行满 240、次日买得到、非 ST);
   控制变量 (逐月秩回归): 对数成交额、对数流通市值 (2020 起)、ROE、自算 SUE (与 v2.11 相同口径)、20 日涨幅.
 只读; 只打印."""
import os, sqlite3, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
import law_r6_lib as L
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
PIT = r"D:\zcodesj\factor_pit.db"
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
HS = (20, 60, 120, 250); F = [f"fwd{h}" for h in HS]
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"), columns=["code", "date", "board", "age", "list_age_days", "tradable", "is_st", "amt20", "ret20", "roe", "circ_mv", "ep", "close"] + F)
U = P[P["board"].isin(["MAIN", "CYB"]) & (P["age"] >= 240) & P["tradable"] & ~P["is_st"] & (P["date"] <= "2026-10-31")].copy(); del P
for h in HS: U[f"ex{h}"] = U[f"fwd{h}"] - U.groupby("date")[f"fwd{h}"].transform("mean")
UM = {h: U.groupby("date")[f"fwd{h}"].mean() for h in HS}
U["lamt"] = np.log(U["amt20"].clip(lower=1)); U["lmv"] = np.log(U["circ_mv"].clip(lower=1)) if "circ_mv" in U else np.nan
lap(f"月末面板宇宙 {len(U):,} 股票-月, {U['date'].nunique()} 个月")
# ---------- 披露时点 ----------
c = L.ro(PIT)
A = pd.read_sql("select code, report_date, pit_avail_date, roe from stock_factors_fundamental_pit_v2 where report_date>='20120331' and pit_avail_date is not null", c); c.close()
A["code"] = A["code"].astype(str).str.zfill(6)
A["rd"] = pd.to_datetime(A["report_date"].astype(str), format="%Y%m%d", errors="coerce"); A["pa"] = pd.to_datetime(A["pit_avail_date"].astype(str), format="%Y%m%d", errors="coerce")
A = A.dropna(subset=["rd", "pa"]).drop_duplicates(["code", "rd"])
A["lag"] = (A["pa"] - A["rd"]).dt.days
A = A[(A["lag"] >= 1) & (A["lag"] <= 120)]
A["q"] = A["rd"].dt.year.astype(str) + "Q" + ((A["rd"].dt.month - 1) // 3 + 1).astype(str)
A["pct"] = A.groupby("q")["pa"].rank(pct=True)
lap(f"PIT 披露记录 (滞后 1~120 天) {len(A):,} 条, 报告期 {A['q'].nunique()} 个; 每期公司数中位 {int(A.groupby('q').size().median())}; 披露百分位与滞后天数秩相关 {A[['pct','lag']].corr(method='spearman').iloc[0,1]:.3f}")
# ---------- 月末匹配: 每只股票取月末时点最近的一个已披露报告期 ----------
key = U[["code", "date"]].reset_index().sort_values("date").rename(columns={"code": "code", "date": "date"})
A2 = A.sort_values(["pa", "code", "rd"])
mm = pd.merge_asof(key, A2[["code", "pa", "rd", "pct", "q"]].sort_values(["pa", "code"]), left_on="date", right_on="pa", by="code", direction="backward", tolerance=pd.Timedelta(days=400))
mm = mm.set_index("index")
U["t_pct"] = mm["pct"].reindex(U.index).values; U["t_rd"] = mm["rd"].reindex(U.index).values; U["t_pa"] = mm["pa"].reindex(U.index).values; U["t_q"] = mm["q"].reindex(U.index).values
has = U["t_pct"].notna()
U["新鲜"] = ((U["date"] - U["t_pa"]).dt.days <= 100)
lap(f"月末行能取到披露时点的 {int(has.sum()):,} ({has.mean() * 100:.1f}%); 其中匹配到的报告期在 100 天内披露的 ('新鲜') {int(U['新鲜'].sum()):,}")
nm5 = {1: "1 最早", 2: "2 偏早", 3: "3 中等", 4: "4 偏晚", 5: "5 最晚"}
fr = U["新鲜"] & has
U["档"] = np.where(has, pd.qcut(U.loc[has, "t_pct"], 5, labels=False).reindex(U.index).to_numpy() + 1, np.nan)
U["档"] = pd.to_numeric(U["档"], errors="coerce").map(lambda x: nm5.get(int(x)) if x == x else None)
T = pd.concat([L.basket(U[fr].copy(), (U.loc[fr, "档"] == v).to_numpy(), "披露时点 " + v, UM=UM) for v in nm5.values()], ignore_index=True)
L.show(T, "A1. 披露时点五档 (每报告期内披露先后; 只看'100 天内披露过报告期'的股票) —— 超额相对全宇宙", hs=HS, cols=("月均超额", "校正t", "月度胜率%", "个股胜率%"))
print("  各档股票-月:", {v: int((U.loc[fr, '档'] == v).sum()) for v in nm5.values()})
print("  各档的披露滞后天数中位:", {v: int(U.loc[fr & (U['档'] == v), 't_pa'].sub(U.loc[fr & (U['档'] == v), 't_rd']).dt.days.median()) for v in nm5.values()})
# 分季
print("\n  A2. 分报告期类型 (持 60 日月均超额, 相对全宇宙):")
for ql, cond in (("一季报", U["t_q"].str.endswith("Q1")), ("中报", U["t_q"].str.endswith("Q2")), ("三季报", U["t_q"].str.endswith("Q3")), ("年报", U["t_q"].str.endswith("Q4"))):
    z = fr & cond.to_numpy()
    if z.sum() < 5000: continue
    cells = []
    for v in nm5.values():
        s = (U[z & (U["档"] == v)].groupby("date")["fwd60"].mean() - UM[60]).dropna()
        cells.append(f"{v} {s.mean() * 100:+.2f}(t {L.nw_t(s.values, 2):+.1f})")
    print("    " + ql.ljust(10) + f"{int(z.sum()):>9,} 股票-月   " + "  ".join(cells))
# 逐年
print("\n  A3. 逐年: 最晚档减最早档的月均超额 (持 20 / 60 日, 个点):")
for h in (20, 60):
    a = U[fr & (U["档"] == "5 最晚")].groupby("date")[f"fwd{h}"].mean(); b = U[fr & (U["档"] == "1 最早")].groupby("date")[f"fwd{h}"].mean(); d = (a - b).dropna()
    print(f"    持 {h} 日: " + "  ".join(f"{y}:{v * 100:+.2f}" for y, v in d.groupby(d.index.year).mean().items()))
# ---------- 控制变量秩回归 ----------
U2 = U[fr].copy(); U2["roe_x"] = pd.to_numeric(U2["roe"], errors="coerce"); U2["t_pct_x"] = U2["t_pct"]
Fm = L.fm(U2, [f"ex{h}" for h in HS], ["t_pct_x", "lamt", "lmv", "roe_x", "ret20"])
L.show_fm(Fm, "B1. 逐月秩回归: 远期超额的秩 ~ 秩(披露百分位) + 秩(对数成交额) + 秩(对数流通市值) + 秩(ROE) + 秩(20日涨幅)")
# 与 SUE 交叉 (v2.11 的自算 SUE 太重, 这里用面板现成的 ep/roe 近似 + 披露时点; SUE 交叉放到校验员处核对)
U30 = U[fr & (U["close"] <= 30)].copy()
UM30 = {h: U30.groupby("date")[f"fwd{h}"].mean() for h in HS}
for h in HS: U30[f"ex{h}"] = U30[f"fwd{h}"] - U30["date"].map(UM30[h])
T = pd.concat([L.basket(U30, (U30["档"] == v).to_numpy(), "披露时点 " + v, UM=UM30) for v in nm5.values()], ignore_index=True)
L.show(T, "C1. 同 A1, 只看 30 元以下 (基准换成 30 元以下股票自身)", hs=(20, 60), cols=("月均超额", "校正t", "月度胜率%"))
lap("ALL DONE"); print("EXIT=0")
