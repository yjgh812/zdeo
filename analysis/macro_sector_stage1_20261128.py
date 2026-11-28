# -*- coding: utf-8 -*-
"""
宏观→板块传导 stage-1 侦察 — PREREG_MACRO_SECTOR_STAGE1_20261128（locked，指纹 ca709c15a7978987）
命题（冻结）：ΔPMI/ΔM2yoy/ΔPPIyoy 对冻结行业组次月超额收益的方向传导。
方向假设（冻结，错=FAIL）：ΔPMI>0→顺周期组（有色/钢铁/煤炭/基础化工/机械/建材）超额>0；ΔM2>0→金融地产组（银行/非银/房地产）超额>0；ΔPPI>0→顺周期组（与PMI正交后仍显著才计独立）。
PIT（冻结纪律）：信号=收益月开始前已发布的最新读数——PMI 用 m-1 读数（次月首日发布）；M2/PPI 用 m-2 读数（次月中旬发布，发布日前不使用）。
三关（冻结）：G1 方向斜率 |t|>=2（月度聚类）；G2 方向一致年>=7/11；G3 IQR 传导强度>=0.5pp/月。任一宏观变量三关全过=STAGE2_REQUEST，否则 FAIL 归档，trial_budget=1。
口径：qfq 唯一价格源；行业=申万L1快照映射(ambiguous_flag=0)；行业月度等权收益=月末收盘环比，成员>=10只/月（先例资格门槛）；超额=行业-全行业等权。
"""
import json
import sqlite3
import sys
import time
from datetime import date

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
STH = "file:D:/zcodesj/data/st_history.db?mode=ro"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
PREREG = r"D:\zcodesj\data\PREREG_MACRO_SECTOR_STAGE1_20261128.json"
OUT = r"D:\zcodesj\analysis\macro_sector_stage1_20261128_result.json"

CYCLICAL = ["有色金属", "钢铁", "煤炭", "基础化工", "机械设备", "建筑材料"]
FINRE = ["银行", "非银金融", "房地产"]
MIN_MEMBERS = 10
G1_MIN_T = 2.0
G2_MIN_YEARS = 7
G3_MIN_PP = 0.005

t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
log(f"预注册锁定指纹 {pre['meta']['fingerprint'][:16]}... 判据按冻结文本执行")

# ---------- 1) 宏观采集（akshare，落盘留痕 + 与 MCP 实测值抽查一致） ----------
import akshare as ak


def ym_parse(s):
    s = str(s)
    return int(s[:4]) * 100 + int(s[s.find("年") + 1:s.find("月")])


def find_col(cols, *keys):
    for c in cols:
        if all(k in c for k in keys):
            return c
    raise KeyError(f"列未找到: {keys} in {list(cols)}")


pmi = ak.macro_china_pmi()
pmi_c = find_col(pmi.columns, "制造业", "指数")
pmi = pmi[["月份", pmi_c]].rename(columns={"月份": "ym", pmi_c: "pmi"})
pmi["ym"] = pmi["ym"].apply(ym_parse)
pmi = pmi.sort_values("ym").dropna()
assert pmi.iloc[-1]["pmi"] == 49.3, f"PMI 最新值与 MCP 实测 49.3 不一致: {pmi.iloc[-1].to_dict()}"
pmi.to_csv(r"D:\zcodesj\data\macro_monthly_pmi.csv", index=False)

m2 = ak.macro_china_money_supply()
m2_c = find_col(m2.columns, "M2", "同比")
m2 = m2[["月份", m2_c]].rename(columns={"月份": "ym", m2_c: "m2yoy"})
m2["ym"] = m2["ym"].apply(ym_parse)
m2 = m2.sort_values("ym").dropna()
m2.to_csv(r"D:\zcodesj\data\macro_monthly_m2.csv", index=False)

ppi = ak.macro_china_ppi()
ppi_c = find_col(ppi.columns, "当月", "同比")
ppi = ppi[["月份", ppi_c]].rename(columns={"月份": "ym", ppi_c: "ppiyoy"})
ppi["ym"] = ppi["ym"].apply(ym_parse)
ppi = ppi.sort_values("ym").dropna()
ppi.to_csv(r"D:\zcodesj\data\macro_monthly_ppi.csv", index=False)
log(f"宏观落盘: PMI {pmi.ym.min()}~{pmi.ym.max()}, M2 {m2.ym.min()}~{m2.ym.max()}, PPI {ppi.ym.min()}~{ppi.ym.max()}")

# 信号序列（发布对齐：PMI 滞后1个月、M2/PPI 滞后2个月的读数作用于当月收益）
# 月份平移用日历语义（整数+1 跨年断链：201612+1=201613 非法月，m7 复核抓出的缺陷）
def ym_shift(s, k):
    y = s // 100
    m = s % 100
    t = y * 12 + (m - 1) + k
    return (t // 12) * 100 + (t % 12) + 1


pmi["d_pmi"] = pmi["pmi"].diff()
m2["d_m2"] = m2["m2yoy"].diff()
ppi["d_ppi"] = ppi["ppiyoy"].diff()
sig = pmi[["ym", "d_pmi"]].copy()
sig["ym"] = ym_shift(sig["ym"], 1)  # PMI: m-1 读数→m 月可用（月末发布，+1 PIT 干净）
sig = sig.merge(m2[["ym", "d_m2"]].assign(ym=ym_shift(m2["ym"], 2)), on="ym", how="left")   # M2 次月中旬发布
sig = sig.merge(ppi[["ym", "d_ppi"]].assign(ym=ym_shift(ppi["ym"], 2)), on="ym", how="left")  # PPI 次月中旬发布

# ---------- 2) 行业月度等权收益（月末收盘环比） ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,close FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq["ym"] = qfq["date"] // 100
ic = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
ind = pd.read_sql_query("SELECT code,l1 FROM l1_member WHERE ambiguous_flag=0", ic)
ic.close()
ind["code"] = ind["code"].astype(str).str.zfill(6)
qfq = qfq.merge(ind, on="code", how="left")
sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)
qfq = qfq.merge(st, on=["code", "date"], how="left")
qfq["is_st"] = qfq["is_st"].fillna(0)

ok = qfq["code"].str[:2].isin(["60", "00", "30"])
qfq = qfq[ok & ~qfq["code"].str.startswith(("688", "689"))]
qfq = qfq[(qfq["close"] >= 2) & (qfq["close"] <= 30) & (qfq["is_st"] == 0) & qfq["l1"].notna()]
me = qfq.sort_values("date").groupby(["code", "ym"]).tail(1)  # 每票每月末收盘
me = me.sort_values(["code", "ym"])
mg = me.groupby("code")
me["mret"] = mg["close"].pct_change()
me = me.dropna(subset=["mret"])
me = me[me["ym"] >= 201601]
ind_ret = me.groupby(["ym", "l1"])["mret"].agg(["mean", "count"]).reset_index()
ind_ret = ind_ret[ind_ret["count"] >= MIN_MEMBERS].rename(columns={"mean": "ind_ret"})
ind_ret = ind_ret[ind_ret["ym"] <= 202610]  # 冻结主窗到 2026-10（202611 为未走完的当月，剔除）
xsec = ind_ret.groupby("ym")["ind_ret"].transform("mean")
ind_ret["exc"] = ind_ret["ind_ret"] - xsec
log(f"行业月度面板 {len(ind_ret)} 行（成员>={MIN_MEMBERS}），{ind_ret.ym.min()}~{ind_ret.ym.max()}")

# ---------- 3) 传导检验 ----------
def clustered_ols(df, y, x, dummy_col):
    """含行业哑变量的 OLS + 月度聚类 t。返回 slope, t, n_obs, n_clusters。"""
    d = df[[y, x, "ym", dummy_col]].dropna().copy()
    X = pd.get_dummies(d[[dummy_col]], drop_first=True).astype(float)
    X["_c"] = 1.0
    X[x] = d[x].values
    Xv = X.values
    Y = d[[y]].values.astype(float)
    beta, _, _, _ = np.linalg.lstsq(Xv, Y, rcond=None)
    d["e"] = (Y - Xv @ beta).ravel()
    k = Xv.shape[1]
    meat = np.zeros((k, k))
    for _, gdf in d.groupby("ym"):
        Xg = X.loc[gdf.index].values
        eg = gdf["e"].values
        meat += np.outer(Xg.T @ eg, Xg.T @ eg)
    XtX_inv = np.linalg.pinv(Xv.T @ Xv)
    V = XtX_inv @ meat @ XtX_inv
    idx = X.columns.get_loc(x)
    se = np.sqrt(max(V[idx, idx], 1e-30))
    return float(beta[idx, 0]), float(beta[idx, 0] / se), int(len(d)), int(d["ym"].nunique())


def year_consistency(df, x, group):
    """G2：逐年「Δx>0月 组超额均值 - Δx<=0月 组超额均值」的方向一致年数。"""
    sub = df[df["l1"].isin(group)][["ym", "l1", "exc"]].dropna()
    m = sub.groupby("ym")["exc"].mean()
    s = df[df["l1"].isin(group)][["ym", x]].drop_duplicates("ym").set_index("ym")[x]
    both = pd.concat([m.rename("exc"), s], axis=1).dropna()
    pos = both[both[x] > 0]["exc"].mean()
    neg = both[both[x] <= 0]["exc"].mean()
    diff = pos - neg
    both["year"] = both.index // 100
    yr = both.groupby("year").apply(lambda g: g[g[x] > 0]["exc"].mean() - g[g[x] <= 0]["exc"].mean())
    same = int(((yr * np.sign(diff)) > 0).sum())
    return diff, same, len(yr)


res_g = {}
tests = [("d_pmi", "pmi", CYCLICAL), ("d_m2", "m2", FINRE), ("d_ppi", "ppi", CYCLICAL)]
for xcol, name, group in tests:
    d = ind_ret.merge(sig[["ym", xcol]], on="ym", how="left")
    sub = d[d["l1"].isin(group)]
    slope, t, n, nc = clustered_ols(sub, "exc", xcol, "l1")
    diff, same, nyr = year_consistency(d, xcol, group)
    iqr = sub[xcol].quantile(0.75) - sub[xcol].quantile(0.25)
    econ = slope * iqr
    g1 = bool((np.sign(slope) > 0) and abs(t) >= G1_MIN_T)
    g2 = bool(same >= G2_MIN_YEARS)
    g3 = bool(econ >= G3_MIN_PP)
    res_g[name] = {"group": group, "n_obs": n, "n_months": nc, "slope_per_unit": round(slope, 6),
                   "t": round(t, 2), "diff_pp": round(float(diff) * 100, 3), "same_years": same, "n_years": nyr,
                   "iqr": round(float(iqr), 4), "econ_pp": round(float(econ) * 100, 3),
                   "G1": g1, "G2": g2, "G3": g3, "pass": bool(g1 and g2 and g3)}
    log(f"{name}: slope={slope:+.6f}/单位 t={t:+.2f} 高低差={diff*100:+.3f}pp 同向{same}/{nyr}年 IQR传导={econ*100:+.3f}pp G1={g1} G2={g2} G3={g3}")

any_pass = any(v["pass"] for v in res_g.values())
# PPI 与 PMI 正交性条款：PPI 通过时须对 PMI 残差化后仍显著才计独立
ppi_orthog = None
if res_g["ppi"]["pass"]:
    d = ind_ret.merge(sig[["ym", "d_pmi", "d_ppi"]], on="ym", how="left").dropna(subset=["d_pmi", "d_ppi"])
    r = np.polyfit(d["d_pmi"], d["d_ppi"], 1)
    d["d_ppi_orth"] = d["d_ppi"] - np.polyval(r, d["d_pmi"])
    sub = d[d["l1"].isin(CYCLICAL)]
    slope2, t2, _, _ = clustered_ols(sub, "exc", "d_ppi_orth", "l1")
    ppi_orthog = {"slope": round(slope2, 6), "t": round(t2, 2), "still_significant": bool(np.sign(slope2) > 0 and abs(t2) >= G1_MIN_T)}
    if not ppi_orthog["still_significant"]:
        res_g["ppi"]["pass"] = False
        res_g["ppi"]["note"] = "正交化后不再显著，按冻结条款不计独立信号"
    any_pass = any(v["pass"] for v in res_g.values())

decision = "STAGE2_REQUEST" if any_pass else "FAIL_ARCHIVE"
log(f"总判定 {decision}")

res = {"meta": {"prereg": PREREG, "fingerprint": pre["meta"]["fingerprint"], "generated_at": "2026-11-28",
                "pit_note": "PMI 用 m-1 读数、M2/PPI 用 m-2 读数（发布日对齐）；行业月度收益=月末收盘环比、成员>=10只/月"},
       "signals": res_g, "ppi_orthogonal_check": ppi_orthog, "decision": decision,
       "note": "任一宏观变量三关全过=STAGE2_REQUEST（个股层传导接线研究，另行预注册）；否则 FAIL 归档，trial_budget=1 耗尽"}
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
