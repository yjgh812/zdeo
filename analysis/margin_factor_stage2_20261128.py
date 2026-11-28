# -*- coding: utf-8 -*-
"""
两融排雷过滤 stage-2：现役选股池内增量检验 — PREREG_MARGIN_FACTOR_STAGE2_20261128（locked，指纹 6fc06e08e968f3a7）
过滤定义（冻结）：调仓日 T 往前 5 个交易日内，该票发生融资余额单日异动事件（F1>=+10% 且前一日 F1<+10%）→ 剔除该票。
池（冻结口径解释）：生产组合两腿的历史买入台账=acceptance 引擎最新全域回测的交易日志
  reports/backtest_full_20261127_eod_v33/{bp_ep_core,ml_signal}_trades_full.csv（bp+ep S-3 Top15 与 ML M-3 口径的实际买入记录，
  生产真源=production_combo_monthly 同构实现，本脚本只消费其输出不复制选股逻辑）。
判据（冻结）：G1 事件重叠率>=5%；G2 剔除后大亏笔（盈亏<=-8%）降幅>=10%；G3 剔除后平均盈亏变化>=-3pp。三关全过=提请接线决策，任一不过=FAIL 归档，trial_budget=1。
已知局限声明：st_history 刷新脚本在 D:\zcodesj 全库未找到（数据治理缺口，另行呈报主人），尾部 20261024~20261125 按非 ST 处理，影响事件量级见 stage-1（59事件/0.08%）。
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
MAR = "file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro"
STH = "file:D:/zcodesj/data/st_history.db?mode=ro"
PREREG = r"D:\zcodesj\data\PREREG_MARGIN_FACTOR_STAGE2_20261128.json"
OUT = r"D:\zcodesj\analysis\margin_factor_stage2_20261128_result.json"
V33 = r"D:\zcodesj\reports\backtest_full_20261127_eod_v33"

WIN, EVT = 20, 0.10
LOOKBACK_TD = 5
G1_MIN_OVERLAP = 0.05
G2_MIN_CUT = 0.10
G3_MIN_DRAG = -0.03
BIG_LOSS = -8.0

t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
log(f"预注册锁定指纹 {pre['meta']['fingerprint'][:16]}... 判据按冻结文本执行")

# ---------- 1) 事件序列（复用 stage-1 冻结口径） ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq_close = pd.read_sql_query(
    "SELECT code,date,close FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
cal = pd.read_sql_query(
    "SELECT DISTINCT date FROM stock_daily_meta_qfq WHERE date>=20151201 ORDER BY date", qc)
qc.close()
qfq_close["code"] = qfq_close["code"].astype(str).str.zfill(6)
qfq_close["date"] = qfq_close["date"].astype(np.int64)
cal = sorted(cal["date"].astype(np.int64).tolist())

mc = sqlite3.connect(MAR, uri=True)
mar = pd.read_sql_query(
    "SELECT code,date,rzye FROM margin_daily WHERE date>=20151201 AND date<=20261125", mc)
mc.close()
mar["code"] = mar["code"].astype(str).str.zfill(6)
mar["date"] = mar["date"].astype(np.int64)
mar = mar.sort_values(["code", "date"]).reset_index(drop=True)
mg = mar.groupby("code")
mar["F1"] = mar["rzye"] / mg["rzye"].transform(lambda s: s.rolling(WIN, min_periods=WIN).mean()) - 1
mar["F1_prev"] = mg["F1"].shift(1)

ev = mar[(mar["F1"] >= EVT) & (mar["F1_prev"] < EVT)].copy()
ev = ev[ev["code"].str[:2].isin(["60", "00", "30"])]
ev = ev[~ev["code"].str.startswith(("688", "689"))]
ev = ev.merge(qfq_close, on=["code", "date"], how="left")
ev = ev[(ev["close"] >= 2) & (ev["close"] <= 30)]
sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)
ev = ev.merge(st, on=["code", "date"], how="left")
ev["is_st"] = ev["is_st"].fillna(0)
ev = ev[ev["is_st"] == 0]
ev = ev[ev["date"] >= 20160101]
events = set(zip(ev["code"], ev["date"]))
log(f"事件集 {len(events)} 条（宇宙过滤后，主窗 2016+）")

# 日历索引：买入日前 5 个交易日
cal_pos = {d: i for i, d in enumerate(cal)}


def prior5(buy_date):
    i = cal_pos.get(buy_date)
    if i is None:
        return []
    return cal[max(0, i - LOOKBACK_TD):i]


def is_flagged(code, buy_date):
    return any((code, d) in events for d in prior5(buy_date))


# ---------- 2) 交易台账（两腿） ----------
legs = {}
for leg in ("bp_ep_core", "ml_signal"):
    df = pd.read_csv(f"{V33}/{leg}_trades_full.csv", encoding="utf-8-sig")
    df = df.rename(columns={"股票代码": "code", "买入日期": "buy_date", "盈亏比例%": "pnl_pct"})
    df["code"] = df["code"].astype(str).str.zfill(6)
    df["buy_date"] = pd.to_datetime(df["buy_date"]).dt.strftime("%Y%m%d").astype(np.int64)
    df["pnl_pct"] = pd.to_numeric(df["pnl_pct"], errors="coerce")
    df["flagged"] = [is_flagged(c, d) for c, d in zip(df["code"], df["buy_date"])]
    df["big_loss"] = df["pnl_pct"] <= BIG_LOSS
    legs[leg] = df
    log(f"{leg}: {len(df)} 笔, 命中事件 {df['flagged'].sum()} 笔")

all_trades = pd.concat([legs["bp_ep_core"], legs["ml_signal"]], ignore_index=True)

# ---------- 3) 三关判据 ----------
def eval_leg(df, name):
    n = len(df)
    nf = int(df["flagged"].sum())
    overlap = nf / n if n else 0.0
    big_base = int(df["big_loss"].sum())
    big_flagged = int((df["flagged"] & df["big_loss"]).sum())
    cut = big_flagged / big_base if big_base else 0.0
    mean_base = df["pnl_pct"].mean()
    unflagged = df[~df["flagged"]]
    mean_filt = unflagged["pnl_pct"].mean() if len(unflagged) else np.nan
    drag = (mean_filt - mean_base) / 100.0 if len(unflagged) else np.nan  # pp->比例
    flagged_mean = df[df["flagged"]]["pnl_pct"].mean() if nf else np.nan
    return {"n": n, "n_flagged": nf, "overlap": round(overlap, 4), "big_loss_base": big_base,
            "big_loss_flagged": big_flagged, "big_loss_cut": round(cut, 4),
            "mean_pnl_base": round(float(mean_base), 2), "mean_pnl_filtered": round(float(mean_filt), 2),
            "drag_pp": round(float(drag) * 100, 2), "flagged_mean_pnl": round(float(flagged_mean), 2),
            "G1": bool(overlap >= G1_MIN_OVERLAP), "G2": bool(cut >= G2_MIN_CUT),
            "G3": bool(drag >= G3_MIN_DRAG)}


res = {"meta": {"prereg": PREREG, "fingerprint": pre["meta"]["fingerprint"],
                "generated_at": "2026-11-28",
                "st_history_note": "刷新脚本未找到，尾部20261024~20261125按非ST处理（stage-1已量化59事件/0.08%）",
                "pool_source": f"{V33}/{{bp_ep_core,ml_signal}}_trades_full.csv（acceptance引擎最新全域回测交易日志）",
                "filter": f"买入日前{LOOKBACK_TD}个交易日内存在融资异动事件(F1>={EVT}首次)"},
       "legs": {k: eval_leg(v, k) for k, v in legs.items()},
       "combined": eval_leg(all_trades, "combined")}
# 冻结合同原文：G1=两腿池合计事件重叠率>=5%（combined 口径）；分腿重叠率仅作参考呈报
G1 = res["combined"]["G1"]
G2 = res["combined"]["G2"]
G3 = res["combined"]["G3"]
res["verdict"] = {"G1_overlap_all_legs": G1, "G2_bigloss_cut": G2, "G3_return_drag": G3,
                  "decision": "WIRING_DECISION_REQUEST" if (G1 and G2 and G3) else "FAIL_ARCHIVE"}
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"总判定 {res['verdict']['decision']}（G1={G1} G2={G2} G3={G3}）")
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
