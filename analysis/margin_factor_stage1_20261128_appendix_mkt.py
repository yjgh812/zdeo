# -*- coding: utf-8 -*-
"""
两融侦察附录：全市场等权基准口径 — PREREG_MARGIN_FACTOR_STAGE1_20261128 universe.benchmark 承诺的参考口径。
只重报 G2 分桶与 G3 事件在"全市场等权"基准下的超额；G1(IC) 与基准无关，不重报。
主判据=池内等权基准（margin_factor_stage1_20261128.py，已过 m7 复核）；本附录=参考呈现，零交易权，不进判定。
实现注记：独立脚本复用主脚本的装载口径，但基准改为全市场同日等权（同宇宙过滤、不要求两融池成员）。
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
OUT = r"D:\zcodesj\analysis\margin_factor_stage1_20261128_appendix_mkt.json"

COST, WIN, EVT = 0.003, 20, 0.10
G2_MIN_PP, G2_MIN_T, G2_MIN_YEARS = 0.015, 2.0, 8
G3_MIN_PP, G3_MIN_T, G3_MIN_YEARS, G3_MIN_N = 0.010, 2.0, 7, 3000
MIN_BUCKET_N = 20
t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


# ---------- qfq ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,open,close,amount FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq = qfq.sort_values(["code", "date"]).reset_index(drop=True)
g = qfq.groupby("code")
qfq["o1"] = g["open"].shift(-1)
qfq["o6"] = g["open"].shift(-6)
qfq["o21"] = g["open"].shift(-21)
qfq["fwd5"] = qfq["o6"] / qfq["o1"] - 1
qfq["fwd20"] = qfq["o21"] / qfq["o1"] - 1
keep = qfq[["code", "date", "close", "amount", "fwd5", "fwd20"]].copy()
del qfq, g
log(f"qfq 装载完成 MAX={keep.date.max()}")

# ---------- ST 时点 ----------
sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)

# ---------- 全市场基准（同宇宙过滤、不要求两融池成员） ----------
mkt = keep.merge(st, on=["code", "date"], how="left")
mkt["is_st"] = mkt["is_st"].fillna(0)
mkt = mkt[mkt["code"].str[:2].isin(["60", "00", "30"])]
mkt = mkt[~mkt["code"].str.startswith(("688", "689"))]
mkt = mkt[(mkt["close"] >= 2) & (mkt["close"] <= 30) & (mkt["is_st"] == 0)]
mkt = mkt[(mkt["date"] >= 20160101) & mkt["fwd20"].notna()]
mkt_bench = mkt.groupby("date")["fwd20"].mean().rename("b20_mkt")
log(f"全市场基准 {len(mkt_bench)} 个交易日")

# ---------- 两融信号（与主脚本同口径） ----------
mc = sqlite3.connect(MAR, uri=True)
mar = pd.read_sql_query(
    "SELECT code,date,rzye,rz_mre,rz_che,rqyl FROM margin_daily WHERE date>=20151201 AND date<=20261125", mc)
mc.close()
mar["code"] = mar["code"].astype(str).str.zfill(6)
mar["date"] = mar["date"].astype(np.int64)
mar = mar.sort_values(["code", "date"]).reset_index(drop=True)
mg = mar.groupby("code")
mar["F1"] = mar["rzye"] / mg["rzye"].transform(lambda s: s.rolling(WIN, min_periods=WIN).mean()) - 1
mar["F3"] = (mar["rz_mre"] - mar["rz_che"]) / mg["rzye"].shift(1)
rqma = mg["rqyl"].transform(lambda s: s.rolling(WIN, min_periods=WIN).mean())
mar["F4"] = mar["rqyl"] / rqma - 1
mar.loc[mar["rqyl"] <= 0, "F4"] = np.nan
mar["F1_prev"] = mg["F1"].shift(1)

df = mar.merge(keep, on=["code", "date"], how="left")
df = df[df["code"].str[:2].isin(["60", "00", "30"])]
df = df[~df["code"].str.startswith(("688", "689"))]
df = df[(df["close"] >= 2) & (df["close"] <= 30) & (df["rzye"] > 0)]
df = df.merge(st, on=["code", "date"], how="left")
df["is_st"] = df["is_st"].fillna(0)
df = df[df["is_st"] == 0].drop(columns=["is_st"])
df["F2"] = df["rz_mre"] / df["amount"].where(df["amount"] > 0)
df = df[df["fwd20"].notna()]
df = df[df["date"] >= 20160101].copy()
df["year"] = df["date"] // 10000
df = df.merge(mkt_bench, on="date", how="left")
df["exc20_mkt"] = (df["fwd20"] - COST) - df["b20_mkt"]
log(f"两融池 {len(df)} 行（主窗 2016+，fwd20 有效）")

FS = ["F1", "F2", "F3", "F4"]


def g2_calc(exc_col):
    out = {}
    for f in FS:
        q = df.groupby("date")[f].transform(lambda s: np.floor(s.rank(pct=True) * 5 - 1e-9))
        d = df[["date", "year", exc_col]].copy()
        d["q"] = q
        days = []
        for _, sub in d[d["q"].isin([0, 4])].groupby("date"):
            hi = sub[sub["q"] == 4][exc_col]
            lo = sub[sub["q"] == 0][exc_col]
            if len(hi) >= MIN_BUCKET_N and len(lo) >= MIN_BUCKET_N:
                days.append((sub["year"].iloc[0], hi.mean() - lo.mean()))
        if not days:
            out[f] = {"n_days": 0, "pp": None, "t": None, "dir_years": 0, "pass": False}
            continue
        dy = pd.DataFrame(days, columns=["year", "diff"])
        pp = dy["diff"].mean()
        t = pp / dy["diff"].std() * np.sqrt(len(dy)) if dy["diff"].std() > 0 else np.nan
        sign = np.sign(pp)
        dir_years = int(((dy.groupby("year")["diff"].mean() * sign) > 0).sum())
        out[f] = {"n_days": int(len(dy)), "pp": round(float(pp * 100), 3), "t": round(float(t), 2),
                  "dir_years": dir_years,
                  "pass": bool(abs(pp) >= G2_MIN_PP and abs(t) >= G2_MIN_T and dir_years >= G2_MIN_YEARS)}
    return out


def g3_calc(exc_col):
    ev = df[(df["F1"] >= EVT) & (df["F1_prev"] < EVT)].copy()
    out = {"n": int(len(ev))}
    if len(ev) < G3_MIN_N:
        out.update({"pp": None, "t": None, "dir_years": 0, "pass": False})
        return out
    pp = ev[exc_col].mean()
    v = ev[exc_col].groupby(ev["date"]).mean()
    t = v.mean() / v.std() * np.sqrt(len(v)) if len(v) > 1 and v.std() > 0 else np.nan
    sign = np.sign(pp)
    dir_years = int(((ev.groupby("year")[exc_col].mean() * sign) > 0).sum())
    out.update({"pp": round(float(pp * 100), 3), "t": round(float(t), 2), "dir_years": dir_years,
                "pass": bool(abs(pp) >= G3_MIN_PP and abs(t) >= G3_MIN_T and dir_years >= G3_MIN_YEARS)})
    return out


res = {
    "meta": {"prereg": "D:\\zcodesj\\data\\PREREG_MARGIN_FACTOR_STAGE1_20261128.json",
             "appendix_of": "margin_factor_stage1_20261128_result.json",
             "benchmark": "全市场同日等权 fwd20（同宇宙过滤、不要求两融池成员）",
             "note": "参考口径，不进三关判定；G1(IC) 与基准无关不重报",
             "generated_at": "2026-11-28"},
    "g2_mkt": g2_calc("exc20_mkt"),
    "g3_mkt": g3_calc("exc20_mkt"),
}
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"附录已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
