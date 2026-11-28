# -*- coding: utf-8 -*-
"""
产业链·龙头联动效应 stage-1 侦察 — PREREG_INDUSTRY_LEADER_LINKAGE_STAGE1_20261128（locked，指纹 365eb4933a73db51）
命题（冻结）：行业龙头（当日成交额最大票）大涨日（qfq 涨幅>=+5%），同行业滞涨票（当日涨幅<=+2%，非龙头）次日起是否系统性补涨。
三关（冻结，全过才算过关）：G1 事件日跟随票平均超额>=+0.5pp 且日聚簇t>=2；G2 同向年>=8/11；G3 事件增量>=+0.3pp 且日聚簇t>=2。
口径：qfq 唯一价格源；T+1 开盘入场；fwd20=open(T+21)/open(T+1)-1；费用千三扣信号侧；基准=同日同行业跟随池内等权（附录=全市场等权）；
行业=2025-08 快照映射（申万L1，ambiguous_flag=0），分类漂移按上界口径解读；ST 用 st_history 时点口径。
判定：三关全过=STAGE2_REQUEST（另行预注册，不自动接线）；任一不过=FAIL 归档，trial_budget=1。
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
STH = "file:D:/zcodesj/data/st_history.db?mode=ro"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
PREREG = r"D:\zcodesj\data\PREREG_INDUSTRY_LEADER_LINKAGE_STAGE1_20261128.json"
OUT = r"D:\zcodesj\analysis\industry_leader_linkage_stage1_20261128_result.json"

COST = 0.003
EVT = 0.05
FOL_MAX_CHG = 0.02
G1_MIN_PP, G1_MIN_T = 0.005, 2.0
G2_MIN_YEARS = 8
G3_MIN_PP, G3_MIN_T = 0.003, 2.0

t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
log(f"预注册锁定指纹 {pre['meta']['fingerprint'][:16]}... 判据按冻结文本执行")

# ---------- 1) qfq ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,open,close,amount FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq = qfq.sort_values(["code", "date"]).reset_index(drop=True)
g = qfq.groupby("code")
qfq["chg"] = g["close"].transform(lambda s: s.pct_change())
qfq["o1"] = g["open"].shift(-1)
qfq["o6"] = g["open"].shift(-6)
qfq["o21"] = g["open"].shift(-21)
qfq["fwd5"] = qfq["o6"] / qfq["o1"] - 1
qfq["fwd20"] = qfq["o21"] / qfq["o1"] - 1
log(f"qfq {len(qfq)} 行, MAX={qfq.date.max()}")

# ---------- 2) 行业 + ST + 宇宙过滤 ----------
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

p = qfq[qfq["code"].str[:2].isin(["60", "00", "30"])].copy()
p = p[~p["code"].str.startswith(("688", "689"))]
p = p[(p["close"] >= 2) & (p["close"] <= 30) & (p["is_st"] == 0) & p["l1"].notna()]
p = p[(p["date"] >= 20160101) & p["fwd20"].notna()].copy()
p["year"] = p["date"] // 10000
del qfq, st, ind
log(f"宇宙面板 {len(p)} 行, {p.l1.nunique()} 个申万L1, {p.code.nunique()} 只票")

# ---------- 3) 龙头与事件 ----------
idx = p.groupby(["date", "l1"], sort=False)["amount"].idxmax()
leaders = p.loc[idx, ["date", "l1", "code", "chg"]].rename(
    columns={"code": "leader_code", "chg": "leader_chg"})
p = p.merge(leaders, on=["date", "l1"], how="left")
event = p["leader_chg"] >= EVT
follower = (p["code"] != p["leader_code"]) & (p["chg"] <= FOL_MAX_CHG)
n_evt_days = p.loc[event & follower, "date"].nunique()
log(f"事件日(龙头>={EVT}) 有效日 {n_evt_days}, 事件日跟随行 {(event & follower).sum()}")

# ---------- 4) 超额（行业池内等权基准 + 全市场附录基准） ----------
fol = p[follower].copy()
fol["is_evt"] = event[follower]  # 布尔列在 merge 之前固化，防止索引错位
b_pool = fol.groupby(["date", "l1"])["fwd20"].transform("mean")
fol["exc"] = (fol["fwd20"] - COST) - b_pool
mkt_map = p.groupby("date")["fwd20"].mean().rename("b_mkt")
fol = fol.merge(mkt_map, on="date", how="left")
fol["exc_mkt"] = (fol["fwd20"] - COST) - fol["b_mkt"]
fol_evt = fol[fol["is_evt"]].copy()
fol_nev = fol[~fol["is_evt"]].copy()
log(f"跟随行 {len(fol)}（事件日 {len(fol_evt)} / 非事件日 {len(fol_nev)}）")


def daily_t(series, key):
    v = series.groupby(key).mean()
    return (v.mean(), v.mean() / v.std() * np.sqrt(len(v))) if len(v) > 1 and v.std() > 0 else (np.nan, np.nan)


def gate(evt_series, nev_series, exc_col):
    """G1+G2 用事件行；G3=事件行-非事件行（按日对齐）。返回 dict。"""
    m1, t1 = daily_t(evt_series[exc_col], evt_series["date"])
    sign = np.sign(m1)
    yr = evt_series.groupby("year")[exc_col].mean()
    dir_years = int(((yr * sign) > 0).sum()) if not np.isnan(sign) else 0
    mE = evt_series.groupby("date")[exc_col].mean()
    mN = nev_series.groupby("date")[exc_col].mean()
    d = (mE - mN).dropna()
    m3 = d.mean() if len(d) else np.nan
    t3 = (m3 / d.std() * np.sqrt(len(d))) if len(d) > 1 and d.std() > 0 else np.nan
    return {"g1_mean_pp": round(float(m1 * 100), 3) if not np.isnan(m1) else None,
            "g1_t": round(float(t1), 2) if not np.isnan(t1) else None,
            "g1_n_days": int(evt_series["date"].nunique()),
            "g2_dir_years": dir_years,
            "g3_inc_pp": round(float(m3 * 100), 3) if not np.isnan(m3) else None,
            "g3_t": round(float(t3), 2) if not np.isnan(t3) else None,
            "g3_n_days": int(len(d)),
            "G1": bool((not np.isnan(m1)) and m1 >= G1_MIN_PP and abs(t1) >= G1_MIN_T),
            "G2": bool(dir_years >= G2_MIN_YEARS),
            "G3": bool((not np.isnan(m3)) and m3 >= G3_MIN_PP and abs(t3) >= G3_MIN_T)}


main = gate(fol_evt, fol_nev, "exc")
apx = gate(fol_evt, fol_nev, "exc_mkt")
decision = "STAGE2_REQUEST" if (main["G1"] and main["G2"] and main["G3"]) else "FAIL_ARCHIVE"
log(f"主口径 G1={main['G1']}({main['g1_mean_pp']}pp/t={main['g1_t']}) G2={main['G2']}(同向{main['g2_dir_years']}年) G3={main['G3']}({main['g3_inc_pp']}pp/t={main['g3_t']}) → {decision}")

res = {
    "meta": {"prereg": PREREG, "fingerprint": pre["meta"]["fingerprint"], "generated_at": "2026-11-28",
             "panel_rows": int(len(p)), "panel_codes": int(p.code.nunique()), "n_l1": int(p.l1.nunique()),
             "event_follower_rows": int(len(fol_evt)), "industry_snapshot_note": "2025-08快照映射，分类漂移按上界口径"},
    "main": main, "appendix_mkt": apx, "decision": decision,
    "note": "三关全过=STAGE2_REQUEST（池内增量，另行预注册，不自动接线）；任一不过=FAIL归档，trial_budget=1耗尽",
}
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
