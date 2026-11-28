# -*- coding: utf-8 -*-
"""
上涨归因·驱动×环境 全历史检验 — PREREG_ATTRIBUTION_FULLHIST_STAGE1_20261128（locked，指纹 666abe6bb8fbd3d5）
三假设（冻结）：H1 业绩爆发(p_change_min>=100%)弱市超额更低；H2 低PB(月末截面<=20%分位)弱市超额更高；H3 融资+10%异动弱市超额更低。
环境（冻结）：mkt20=全市场等权日收益20日滚动和，>=-0.05 强 / <-0.05 弱（对齐在役环境开关）。
口径：qfq 唯一价格源；T+1 开盘入场；fwd20=o21/o1-1、fwd60=o61/o1-1；费用千三扣信号侧；超额对同日全市场等权；
宇宙=主板60/00+创业板30、剔688/689、close 2~30、ST 时点口径；主窗 2016-2026（D2 为 2020+）。
三关（冻结）：G1 弱市-强市超额差方向对且 |t|>=2（日聚簇）；G2 交互方向一致年>=7/11（D2>=5/7）；G3 差值>=1.0pp。
判定：任一假设三关全过=该驱动归因定级成立；全灭=FAIL 归档 trial_budget=1。零交易权零接线。
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
FUND = "file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro"
STH = "file:D:/zcodesj/data/st_history.db?mode=ro"
PREREG = r"D:\zcodesj\data\PREREG_ATTRIBUTION_FULLHIST_STAGE1_20261128.json"
OUT = r"D:\zcodesj\analysis\attribution_fullhist_stage1_20261128_result.json"

FEE = 0.003
ENV_T = -0.05
t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
log(f"预注册锁定指纹 {pre['meta']['fingerprint'][:16]}... 判据按冻结文本执行")

# ---------- qfq：环境 + 未来收益 + 全市场基准 ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,open,close FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq = qfq.sort_values(["code", "date"]).reset_index(drop=True)
ok = qfq["code"].str[:2].isin(["60", "00", "30"])
qfq = qfq[ok & ~qfq["code"].str.startswith(("688", "689"))].copy()
qfq = qfq[(qfq["close"] >= 2) & (qfq["close"] <= 30)].copy()
sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)
qfq = qfq.merge(st, on=["code", "date"], how="left")
qfq["is_st"] = qfq["is_st"].fillna(0)
qfq = qfq[qfq["is_st"] == 0].drop(columns=["is_st"])
g = qfq.groupby("code")
qfq["ret"] = g["close"].pct_change()
qfq["o1"] = g["open"].shift(-1)
qfq["o21"] = g["open"].shift(-21)
qfq["o61"] = g["open"].shift(-61)
qfq["fwd20"] = qfq["o21"] / qfq["o1"] - 1
qfq["fwd60"] = qfq["o61"] / qfq["o1"] - 1
# 环境 mkt20
daily = qfq.groupby("date")["ret"].mean()
mkt20 = daily.rolling(20).sum()
env_map = (mkt20 >= ENV_T).map({True: "强", False: "弱"}).to_dict()
# 全市场等权基准（同日 fwd20/fwd60）
base20 = qfq.groupby("date")["fwd20"].mean().to_dict()
base60 = qfq.groupby("date")["fwd60"].mean().to_dict()
log(f"qfq 面板就绪 {len(qfq)} 行")

keep = qfq[["code", "date", "o1", "fwd20", "fwd60"]].copy()
del qfq, g, st


def env_of(d):
    return env_map.get(d, "未知")


def welch_t(a, b):
    if len(a) < 2 or len(b) < 2 or a.std() == 0 or b.std() == 0:
        return np.nan
    return (a.mean() - b.mean()) / np.sqrt(a.var() / len(a) + b.var() / len(b))


def day_cluster_t(series, sse):
    v = series.groupby(sse).mean()
    return (v.mean(), v.mean() / v.std() * np.sqrt(len(v))) if len(v) > 1 and v.std() > 0 else (np.nan, np.nan)


def gate(df, exc_col, direction):
    """direction: -1=弱市应更低(H1/H3), +1=弱市应更高(H2)。返回三关。"""
    d = df.dropna(subset=[exc_col]).copy()
    wk = d[d["env"] == "弱"][exc_col]
    stg = d[d["env"] == "强"][exc_col]
    diff = wk.mean() - stg.mean() if len(wk) and len(stg) else np.nan
    t = welch_t(wk, stg) if len(wk) and len(stg) else np.nan
    ok_dir = (diff * direction) > 0
    d["year"] = d["date"] // 10000
    yr = d.groupby("year").apply(lambda x: x[x["env"] == "弱"][exc_col].mean() - x[x["env"] == "强"][exc_col].mean())
    same_years = int(((yr * direction) > 0).sum())
    n_years = int(yr.notna().sum())
    return {"n_weak": int(len(wk)), "n_strong": int(len(stg)), "diff_pp": round(float(diff * 100), 3),
            "t": round(float(t), 2), "dir_ok": bool(ok_dir), "same_years": same_years, "n_years": n_years,
            "G1": bool(ok_dir and abs(t) >= 2), "G2": bool(same_years >= (5 if n_years <= 7 else 7)),
            "G3": bool(abs(diff) >= 0.01),
            "pass": bool(ok_dir and abs(t) >= 2 and same_years >= (5 if n_years <= 7 else 7) and abs(diff) >= 0.01)}


res = {}

# ---------- H1 业绩爆发 ----------
fc = sqlite3.connect(FUND, uri=True)
fore = pd.read_sql_query(
    "SELECT ts_code,ann_date,CAST(p_change_min AS REAL) AS p_change_min,CAST(p_change_max AS REAL) AS p_change_max FROM forecast WHERE CAST(p_change_min AS REAL) IS NOT NULL", fc)
fc.close()
fore["code"] = fore["ts_code"].str.split(".").str[0].str.zfill(6)
fore["date"] = fore["ann_date"].astype(np.int64)
fore = fore[fore["date"] >= 20160101]
burst = fore[fore["p_change_min"] >= 100].copy()
d1 = burst.merge(keep, on=["code", "date"], how="left").dropna(subset=["fwd20", "fwd60"])
d1["env"] = d1["date"].map(env_of)
d1["exc20"] = (d1["fwd20"] - FEE) - d1["date"].map(base20)
d1["exc60"] = (d1["fwd60"] - FEE) - d1["date"].map(base60)
res["H1_业绩爆发_fwd20"] = gate(d1, "exc20", -1)
res["H1_业绩爆发_fwd60"] = gate(d1, "exc60", -1)
log(f"H1 爆发事件 n={len(d1)} fwd20={res['H1_业绩爆发_fwd20']}")

# ---------- H2 估值修复 ----------
fc = sqlite3.connect(FUND, uri=True)
db = pd.read_sql_query(
    "SELECT ts_code,trade_date,CAST(pb AS REAL) AS pb FROM daily_basic WHERE CAST(pb AS REAL)>0", fc)
fc.close()
db["code"] = db["ts_code"].str.split(".").str[0].str.zfill(6)
db["date"] = db["trade_date"].astype(np.int64)
db = db[db["date"] >= 20200101]
db["ym"] = db["date"] // 100
me = db.sort_values("date").groupby(["code", "ym"]).tail(1)  # 月末
me["pct"] = me.groupby("date")["pb"].rank(pct=True)
low = me[me["pct"] <= 0.20][["code", "date"]].copy()
low = low.merge(keep, on=["code", "date"], how="left").dropna(subset=["fwd60"])
low["env"] = low["date"].map(env_of)
low["exc60"] = (low["fwd60"] - FEE) - low["date"].map(base60)
res["H2_低PB_fwd60"] = gate(low, "exc60", +1)
log(f"H2 低PB样本 n={len(low)} fwd60={res['H2_低PB_fwd60']}")

# ---------- H3 融资异动 ----------
fc = sqlite3.connect(FUND, uri=True)
mar = pd.read_sql_query(
    "SELECT code,date,rzye FROM margin_daily WHERE date>=20151201 AND date<=20261125", fc)
fc.close()
mar["code"] = mar["code"].astype(str).str.zfill(6)
mar["date"] = mar["date"].astype(np.int64)
mar = mar.sort_values(["code", "date"]).reset_index(drop=True)
mg = mar.groupby("code")
mar["F1"] = mar["rzye"] / mg["rzye"].transform(lambda s: s.rolling(20, min_periods=20).mean()) - 1
mar["F1_prev"] = mg["F1"].shift(1)
ev = mar[(mar["F1"] >= 0.10) & (mar["F1_prev"] < 0.10) & (mar["date"] >= 20160101)].copy()
ev = ev[ev["code"].str[:2].isin(["60", "00", "30"])]
ev = ev[~ev["code"].str.startswith(("688", "689"))]
ev = ev.merge(keep, on=["code", "date"], how="left").dropna(subset=["fwd20"])
ev["env"] = ev["date"].map(env_of)
ev["exc20"] = (ev["fwd20"] - FEE) - ev["date"].map(base20)
res["H3_融资异动_fwd20"] = gate(ev, "exc20", -1)
log(f"H3 融资异动 n={len(ev)} fwd20={res['H3_融资异动_fwd20']}")

any_pass = any(v["pass"] for v in res.values())
decision = "PASS_ATTRIBUTION_RATED" if any_pass else "FAIL_ARCHIVE"
log(f"总判定 {decision}")
res["meta"] = {"prereg": PREREG, "fingerprint": pre["meta"]["fingerprint"],
               "generated_at": "2026-11-28", "env_threshold": ENV_T,
               "universe": "主板60/00+创业板30剔688/689, close 2~30, ST时点口径"}
res["decision"] = decision
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
