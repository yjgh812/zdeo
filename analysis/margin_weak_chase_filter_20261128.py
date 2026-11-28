# -*- coding: utf-8 -*-
"""
融资异动×弱市排雷·追涨类候选池内增量检验 — PREREG_MARGIN_WEAK_CHASE_FILTER_20261128（locked，指纹 7369adc7d64d1460）
池（冻结）：弱市档(mkt20<-5%)追涨类事件=首板涨停/连板/20日新高突破/跳空高开>=3%（事件定义沿用 event_grid_scan_20261113 冻结口径）。
排雷（冻结）：买入日前 5 个交易日内存在融资余额单日异动(F1>=+10% 首次，两融 stage-1 口径)→剔除。
三关（冻结）：G1 重叠率>=5%；G2 大亏(fwd20<=-8%)降幅>=10%；G3 收益拖累>=-3pp。全过=提请接线决策，任一不过=FAIL 归档 trial_budget=1。
口径：qfq 唯一价格源；T+1 开盘入场；费用千三扣信号侧；宇宙=主板+创业板剔688/689、close 2~30、ST 时点；主窗 2016-2026。零接线零交易权。
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
RAWDB = "file:D:/workbuddyspace/factor_engine/data/dragon_quant.db?mode=ro"
FUND = "file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro"
STH = "file:D:/zcodesj/data/st_history.db?mode=ro"
PREREG = r"D:\zcodesj\data\PREREG_MARGIN_WEAK_CHASE_FILTER_20261128.json"
OUT = r"D:\zcodesj\analysis\margin_weak_chase_filter_20261128_result.json"

FEE = 0.003
ENV_T = -0.05
LOOKBACK_TD = 5
t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
log(f"预注册锁定指纹 {pre['meta']['fingerprint'][:16]}... 判据按冻结文本执行")

# ---------- qfq：环境、新高/跳空、fwd、基准 ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,open,close FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq = qfq.sort_values(["code", "date"]).reset_index(drop=True)
ok = qfq["code"].str[:2].isin(["60", "00", "30"])
qfq = qfq[ok & ~qfq["code"].str.startswith(("688", "689"))].copy()
g = qfq.groupby("code")
qfq["ret"] = g["close"].pct_change()
qfq["o1"] = g["open"].shift(-1)
qfq["o21"] = g["open"].shift(-21)
qfq["fwd20"] = qfq["o21"] / qfq["o1"] - 1
hi20 = g["close"].transform(lambda s: s.shift(1).rolling(20).max())
qfq["is_new20"] = qfq["close"] >= hi20
qfq["prev_new20"] = g["is_new20"].shift(1).fillna(False)
qfq["gap"] = qfq["open"] / g["close"].shift(1) - 1
mkt20 = qfq.groupby("date")["ret"].mean().rolling(20).sum()
env_weak = (mkt20 < ENV_T)
log(f"qfq 就绪 {len(qfq)} 行")

# ---------- raw 涨停判定（event_grid 冻结口径） ----------
rc = sqlite3.connect(RAWDB, uri=True)
raw = pd.read_sql_query(
    "SELECT code,date,open AS o_r,close AS c_r FROM stock_daily_raw WHERE date>=20151201", rc)
rc.close()
raw["code"] = raw["code"].astype(str).str.zfill(6)
raw["date"] = raw["date"].astype(np.int64)
raw = raw.sort_values(["code", "date"]).reset_index(drop=True)
gr = raw.groupby("code")
raw["prev_c"] = gr["c_r"].shift(1)
lim = np.where(raw["code"].str.startswith(("300", "301")),
               np.where(raw["date"] >= 20200824, 0.20, 0.10), 0.10)
raw["chg_raw"] = raw["c_r"] / raw["prev_c"] - 1
raw["is_zt"] = raw["chg_raw"] >= lim - 1e-4
raw["prev_zt"] = gr["is_zt"].shift(1).fillna(False).astype(bool)
zt = raw[["code", "date", "is_zt", "prev_zt"]]
del raw, gr

# ---------- 宇宙与事件合成 ----------
df = qfq.merge(zt, on=["code", "date"], how="left")
for c in ("is_zt", "prev_zt"):
    df[c] = df[c].fillna(False)
sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)
df = df.merge(st, on=["code", "date"], how="left")
df["is_st"] = df["is_st"].fillna(0)
df = df[(df["close"] >= 2) & (df["close"] <= 30) & (df["is_st"] == 0)]
df = df[(df["date"] >= 20160101) & df["fwd20"].notna()].copy()
df["weak"] = df["date"].map(env_weak.to_dict()).fillna(False)
ev = (
    (df["is_zt"] & ~df["prev_zt"] & (df["close"] > df["open"] * 0.999))   # 首板
    | (df["is_zt"] & df["prev_zt"])                                        # 连板
    | (df["is_new20"] & ~df["prev_new20"])                                 # 新高突破
    | ((df["gap"] >= 0.03) & (df["close"] > df["open"]))                   # 跳空（E6 冻结口径含收阳条件）
)
pool = df[ev & df["weak"]].copy()
log(f"弱市追涨候选池 n={len(pool)}")

# ---------- 融资异动事件 ----------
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
mrev = mar[(mar["F1"] >= 0.10) & (mar["F1_prev"] < 0.10) & (mar["date"] >= 20160101)]
mrev = mrev[mrev["code"].str[:2].isin(["60", "00", "30"])]
mrev = mrev[~mrev["code"].str.startswith(("688", "689"))]
events = set(zip(mrev["code"], mrev["date"]))
log(f"融资异动事件集 {len(events)}")

cal = sorted(df["date"].unique())
cal_pos = {d: i for i, d in enumerate(cal)}
def flagged(code, entry_date):
    # 冻结口径：买入日=T+1 开盘，窗口=T-4..T（含事件日 T）
    i = cal_pos.get(entry_date)
    if i is None:
        return False
    return any((code, d) in events for d in cal[max(0, i - LOOKBACK_TD + 1):i + 1])

pool["flagged"] = [flagged(c, d) for c, d in zip(pool["code"], pool["date"])]
pool["net20"] = pool["fwd20"] - FEE
n = len(pool)
nf = int(pool["flagged"].sum())
overlap = nf / n if n else 0.0
big_base = int((pool["net20"] <= -0.08).sum())
big_flagged = int(((pool["flagged"]) & (pool["net20"] <= -0.08)).sum())
cut = big_flagged / big_base if big_base else 0.0
mean_base = pool["net20"].mean()
unf = pool[~pool["flagged"]]
mean_filt = unf["net20"].mean() if len(unf) else np.nan
drag = mean_filt - mean_base
res = {"meta": {"prereg": PREREG, "fingerprint": pre["meta"]["fingerprint"], "generated_at": "2026-11-28",
                "pool": "弱市档追涨事件(首板/连板/新高突破/跳空)"},
       "n": n, "n_flagged": nf, "overlap": round(overlap, 4), "big_loss_base": big_base,
       "big_loss_flagged": big_flagged, "big_loss_cut": round(cut, 4),
       "mean_net_base": round(float(mean_base) * 100, 3), "mean_net_filtered": round(float(mean_filt) * 100, 3),
       "drag_pp": round(float(drag) * 100, 3),
       "flagged_mean": round(float(pool[pool["flagged"]]["net20"].mean()) * 100, 3) if nf else None,
       "G1": bool(overlap >= 0.05), "G2": bool(cut >= 0.10), "G3": bool(drag >= -0.03)}
res["decision"] = "WIRING_DECISION_REQUEST" if (res["G1"] and res["G2"] and res["G3"]) else "FAIL_ARCHIVE"
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"重叠={overlap:.4f} 大亏降幅={cut:.4f} 拖累={drag*100:+.2f}pp → {res['decision']}")
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
