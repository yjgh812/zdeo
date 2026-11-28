# -*- coding: utf-8 -*-
"""
两融因子 stage-1 侦察 — PREREG_MARGIN_FACTOR_STAGE1_20261128（locked，指纹 ea95c2ac38e13bf72b66415d604ddab4882c0f0f36358c67a472707bf283f83b）
三关：G1 截面存在性（月度截面 Spearman IC）/ G2 分桶单调（日度五分位 Q5-Q1 费后超额）/ G3 事件异动（F1>=+10%）。
参数全部固定不扫描；零交易权零接线。产出 analysis/margin_factor_stage1_20261128_result.json + stdout。
口径（与预注册逐字对齐）：qfq 唯一价格源；入场 T+1 开盘；fwd20=open(T+21)/open(T+1)-1；费用单边千三扣信号侧（保守）；
基准=同日两融池内等权；ST 用 st_history 时点口径；价格闸 close 2~30；宇宙=主板60/00+创业板30，剔 688/689。
判读注记：G1/G2 为秩口径，对成交额/余额单位不敏感；F2 仅进 G1/G2，G3 只用 F1。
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
PREREG = r"D:\zcodesj\data\PREREG_MARGIN_FACTOR_STAGE1_20261128.json"
OUT = r"D:\zcodesj\analysis\margin_factor_stage1_20261128_result.json"

COST = 0.003
WIN = 20
EVT = 0.10
G1_MIN_IC, G1_MIN_T = 0.02, 2.0
G2_MIN_PP, G2_MIN_T, G2_MIN_YEARS = 0.015, 2.0, 8
G3_MIN_PP, G3_MIN_T, G3_MIN_YEARS, G3_MIN_N = 0.010, 2.0, 7, 3000
MIN_BUCKET_N = 20
MIN_IC_N = 30

t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


pre = json.load(open(PREREG, encoding="utf-8"))
assert pre["meta"]["status"] == "locked_active", "预注册未锁定，拒跑"
FPRINT = pre["meta"]["fingerprint"]
log(f"预注册锁定指纹 {FPRINT[:16]}... 判据按冻结文本执行")

# ---------- 1) qfq 价格与未来收益 ----------
qc = sqlite3.connect(QFQ, uri=True)
qfq = pd.read_sql_query(
    "SELECT code,date,open,close,amount FROM stock_daily_meta_qfq WHERE date>=20151201", qc)
qc.close()
qfq["code"] = qfq["code"].astype(str).str.zfill(6)
qfq["date"] = qfq["date"].astype(np.int64)
qfq = qfq.sort_values(["code", "date"]).reset_index(drop=True)
log(f"qfq {len(qfq)} 行, MAX={qfq.date.max()}")

g = qfq.groupby("code")
qfq["o1"] = g["open"].shift(-1)
qfq["o6"] = g["open"].shift(-6)
qfq["o21"] = g["open"].shift(-21)
qfq["fwd5"] = qfq["o6"] / qfq["o1"] - 1
qfq["fwd20"] = qfq["o21"] / qfq["o1"] - 1
keep = qfq[["code", "date", "close", "amount", "fwd5", "fwd20"]].copy()
del qfq, g

# ---------- 2) 两融信号 ----------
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
log(f"margin {len(mar)} 行（窗口={WIN} 行≈20 交易日，停牌/缺行以实际行为准）")

# ---------- 3) 宇宙与合并 ----------
df = mar.merge(keep, on=["code", "date"], how="left")
df = df[df["code"].str[:2].isin(["60", "00", "30"])].copy()
df = df[~df["code"].str.startswith(("688", "689"))].copy()
df = df[(df["close"] >= 2) & (df["close"] <= 30)].copy()
df = df[df["rzye"] > 0].copy()

sc = sqlite3.connect(STH, uri=True)
st = pd.read_sql_query("SELECT code,date,is_st FROM st_daily", sc)
sc.close()
st["code"] = st["code"].str.split(".").str[-1]
st["date"] = st["date"].astype(np.int64)
df = df.merge(st, on=["code", "date"], how="left")
df["is_st"] = df["is_st"].fillna(0)
df = df[df["is_st"] == 0].drop(columns=["is_st"]).copy()

df["F2"] = df["rz_mre"] / df["amount"].where(df["amount"] > 0)
log(f"宇宙池 {len(df)} 行, {df.date.min()}~{df.date.max()}, 票数 {df.code.nunique()}")

# ---------- 4) 超额（同日池内等权基准，费用扣信号侧） ----------
b5 = df.groupby("date")["fwd5"].transform("mean")
b20 = df.groupby("date")["fwd20"].transform("mean")
df["exc5"] = (df["fwd5"] - COST) - b5
df["exc20"] = (df["fwd20"] - COST) - b20
df = df[df["fwd20"].notna()].copy()
# 主窗对齐：2015-12 仅作滚动预热（F1/F4 的 MA20 起算），统计窗口一律 2016-01-01 起（冻结合同 universe.main_window）
df = df[df["date"] >= 20160101].copy()
df["year"] = df["date"] // 10000
log(f"fwd20 有效行 {len(df)}（尾段受未来 21 根 bar 约束自然截断）")

FS = ["F1", "F2", "F3", "F4"]


def daily_t(s, sse):
    """日聚簇 t：对每日均值序列。"""
    v = s.groupby(sse).mean()
    return v.mean() / v.std() * np.sqrt(len(v)) if len(v) > 1 and v.std() > 0 else np.nan


# ---------- 5) G1 月度截面 Spearman IC（vs fwd20，月末截面） ----------
mondays = sorted(df["date"].unique())
me = [mondays[i] for i in range(len(mondays) - 1) if mondays[i] // 100 != mondays[i + 1] // 100]
g1 = {}
for f in FS:
    ics = []
    for d in me:
        sub = df[df["date"] == d][[f, "fwd20"]].dropna()
        if len(sub) < MIN_IC_N:
            continue
        r1, r2 = sub[f].rank(), sub["fwd20"].rank()
        ics.append(r1.corr(r2))
    ics = np.array(ics)
    ic_mean, t = (ics.mean(), ics.mean() / ics.std() * np.sqrt(len(ics))) if len(ics) else (np.nan, np.nan)
    g1[f] = {"n_months": int(len(ics)), "ic_mean": round(float(ic_mean), 4), "t": round(float(t), 2),
             "pass": bool(len(ics) and abs(ic_mean) >= G1_MIN_IC and abs(t) >= G1_MIN_T)}
    log(f"G1 {f}: n_months={len(ics)} IC={ic_mean:+.4f} t={t:+.2f} pass={g1[f]['pass']}")

# ---------- 6) G2 日度五分位 Q5-Q1 ----------
g2 = {}
for f in FS:
    # 用 np.floor 保留 NaN（NaN 行不进 0~4 桶，不参与 Q5/Q1 对比——与冻结判据"按信号五分位"语义一致；astype(int) 吃不下 NaN 系实现缺陷）
    q = df.groupby("date")[f].transform(lambda s: np.floor(s.rank(pct=True) * 5 - 1e-9))
    d = df[["date", "year", "exc20"]].copy()
    d["q"] = q
    days = []
    for _, sub in d[d["q"].isin([0, 4])].groupby("date"):
        hi = sub[sub["q"] == 4]["exc20"]
        lo = sub[sub["q"] == 0]["exc20"]
        if len(hi) >= MIN_BUCKET_N and len(lo) >= MIN_BUCKET_N:
            days.append((sub["year"].iloc[0], hi.mean() - lo.mean()))
    if not days:
        g2[f] = {"n_days": 0, "pp": np.nan, "t": np.nan, "dir_years": 0, "pass": False}
        continue
    dy = pd.DataFrame(days, columns=["year", "diff"])
    pp = dy["diff"].mean()
    t = pp / dy["diff"].std() * np.sqrt(len(dy)) if dy["diff"].std() > 0 else np.nan
    sign = np.sign(pp)
    dir_years = int(((dy.groupby("year")["diff"].mean() * sign) > 0).sum())
    g2[f] = {"n_days": int(len(dy)), "pp": round(float(pp * 100), 3), "t": round(float(t), 2),
             "dir_years": dir_years,
             "pass": bool(abs(pp) >= G2_MIN_PP and abs(t) >= G2_MIN_T and dir_years >= G2_MIN_YEARS)}
    log(f"G2 {f}: n_days={len(dy)} Q5-Q1={pp*100:+.3f}pp t={t:+.2f} 同向年={dir_years} pass={g2[f]['pass']}")

# ---------- 7) G3 事件异动（F1>=+10% 且前日不满足） ----------
ev = df[(df["F1"] >= EVT) & (df["F1_prev"] < EVT)].copy()
g3 = {"n": int(len(ev))}
if len(ev) < G3_MIN_N:
    g3.update({"pp": np.nan, "t": np.nan, "dir_years": 0, "pass": False})
else:
    pp = ev["exc20"].mean()
    t = daily_t(ev["exc20"], ev["date"])
    sign = np.sign(pp)
    dir_years = int(((ev.groupby("year")["exc20"].mean() * sign) > 0).sum())
    g3.update({"pp": round(float(pp * 100), 3), "t": round(float(t), 2), "dir_years": dir_years,
               "pass": bool(abs(pp) >= G3_MIN_PP and abs(t) >= G3_MIN_T and dir_years >= G3_MIN_YEARS)})
log(f"G3 事件(F1>={EVT}): n={g3['n']} pp={g3.get('pp')} t={g3.get('t')} 同向年={g3.get('dir_years')} pass={g3['pass']}")

# ---------- 8) 判定 ----------
passed = []
for f in FS:
    if g1[f]["pass"] or g2[f]["pass"]:
        passed.append(f)
overall = "STAGE2_REQUEST" if (passed or g3["pass"]) else "FAIL_ARCHIVE"
log(f"过关信号: {passed or '无'}; G3事件关: {g3['pass']} → 总判定 {overall}")

res = {
    "meta": {"prereg": PREREG, "fingerprint": FPRINT, "generated_at": "2026-11-28",
             "pool_rows": int(len(df)), "pool_codes": int(df.code.nunique()),
             "pool_dates": f"{df.date.min()}~{df.date.max()}"},
    "g1": g1, "g2": g2, "g3": g3,
    "overall": overall,
    "note": "任一信号过 G1/G2 或 G3 过=提请主人 stage-2（池内增量，另行预注册，不自动接线）；全灭=FAIL 归档，trial_budget=1 耗尽",
}
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"结果已写 {OUT}")
print(json.dumps(res, ensure_ascii=False, indent=2))
