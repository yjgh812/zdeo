# -*- coding: utf-8 -*-
"""shrinkvol_lurk_eventstudy_20261205.py — 缩量潜伏型 v1 事件研究（预注册冻结版，零调参自由度）

预注册: data/PREREG_SHRINKVOL_LURK_V1_20261205.json
指纹  : 0aef78ece61540ca51253717b27dd9ebe3e094751f6fc9d083a38b79babecc2f (frozen 20261205)
证伪对照: BOX-BREAKOUT-LOWPOS (LOW_POS=0.35/BOX_AMP=0.25/VOL_X=1.2, 档案脚本忠实重放)
        + BREAKOUT-SCOUT-TRADEABLE (结构互斥: 本信号T日要求个股未涨停, scout信号日=涨停日)
判据: G1 聚日t>=2+超额>=0 / G2 正超额年>=50%且剔最佳年仍>=0 / G3 2018超额>-2%胜率>40%
     / G4 与BOX及SCOUT信号重叠率各<30%
"""
import hashlib
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREREG = r"D:\zcodesj\data\PREREG_SHRINKVOL_LURK_V1_20261205.json"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
META = r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db"
STDB = r"D:\zcodesj\data\st_history.db"
OUT_MD = r"D:\zcodesj\reports\SHRINKVOL_LURK_EVENT_STUDY_20261205.md"
OUT_JSON = r"D:\zcodesj\data\shrinkvol_lurk_eventstudy_result_20261205.json"
WSTART, WEND = 20160101, 20261204
COST_RT = 0.002          # 双边千三
GAP_MAX = 10             # 入场跨日>10 天丢弃(box 档案惯例)

# ── 预注册完整性校验 ──
prereg = json.load(open(PREREG, encoding="utf-8"))
canon = json.dumps({k: v for k, v in prereg.items() if k != "fingerprint_sha256"},
                   ensure_ascii=False, sort_keys=True, separators=(",", ":"))
fp = hashlib.sha256(canon.encode("utf-8")).hexdigest()
assert fp == prereg["fingerprint_sha256"], "预注册指纹不符, 禁止跑批"
assert prereg["frozen_date"] == "20261205", "预注册未冻结"
print("[prereg] 指纹校验通过:", fp[:16], "…", flush=True)

t0 = time.time()


def ro(path):
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)


# ── 1. 数据加载 ──
con = ro(QFQ)
df = pd.read_sql(
    "SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
    "WHERE date >= '20150101' ORDER BY code, date", con)
con.close()
df = df[df["code"].str[:2].isin(("60", "00", "30"))].copy()   # 主板+创业板
df["code"] = df["code"].astype(str)
print("[data] rows=%d stocks=%d load %.0fs" % (len(df), df["code"].nunique(), time.time() - t0), flush=True)

# ── 2. ST 过滤(历史口径 st_daily_v2) ──
con = ro(STDB)
st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2 WHERE is_st=1", con)
con.close()
stset = set(zip(st["code"], st["date"]))
df["is_st"] = [True if (c, int(d)) in stset else False
               for c, d in zip(df["code"], df["date"])]
df = df[~df["is_st"]].drop(columns=["is_st"])
print("[st] 剔除ST行后 rows=%d" % len(df), flush=True)

# ── 3. 行业映射(申万一级, 当前快照; 历史行业变迁为已知局限) ──
con = ro(META)
ind = pd.read_sql("SELECT code, sector_name FROM stock_sector_sw1", con)
con.close()
ind["code6"] = ind["code"].str[-6:]
ind_map = dict(zip(ind["code6"], ind["sector_name"]))
df["ind"] = df["code"].map(ind_map)
df = df[df["ind"].notna()]
print("[ind] 有行业映射 rows=%d stocks=%d industries=%d" %
      (len(df), df["code"].nunique(), df["ind"].nunique()), flush=True)

df = df.sort_values(["code", "date"]).reset_index(drop=True)
g = df.groupby("code", sort=False)
df["prev_close"] = g["close"].shift(1)
df["ret1"] = df["close"] / df["prev_close"] - 1.0
df["ret5"] = df["close"] / g["close"].shift(5) - 1.0
df["vol5"] = g["volume"].rolling(5, min_periods=5).mean().reset_index(drop=True)
df["vol60"] = g["volume"].rolling(60, min_periods=60).mean().reset_index(drop=True)
df["pos250"] = g["close"].rolling(250, min_periods=200).rank(pct=True).reset_index(drop=True)
df["bars"] = g.cumcount()

# 涨停价与涨停判定(主板10%; 创业板2020-08-24起20%)
def limit_rate(code, date):
    if code.startswith("30"):
        return 0.20 if int(date) >= 20200824 else 0.10
    return 0.10

df["limit_rate"] = [limit_rate(c, d) for c, d in zip(df["code"], df["date"])]
df["limit_px"] = np.round(df["prev_close"] * (1 + df["limit_rate"]), 2)
df["is_limit_up"] = df["close"] >= df["limit_px"] - 0.001

# ── 4. 行业日收益(等权成员均值) ──
ind_ret = df.dropna(subset=["ret1"]).groupby(["ind", "date"])["ret1"].mean()
ind_ret.name = "ind_ret"
df = df.join(ind_ret, on=["ind", "date"])

# ── 5. 基准: 每格 open→+20bar close 收益, 按入场日汇总等权 ──
df["close20"] = g["close"].shift(-20)
df["ret_open20"] = df["close20"] / df["open"] - 1.0
bench_map = (df.dropna(subset=["ret_open20"])
             .groupby("date")["ret_open20"].mean().to_dict())
df["date_i"] = df["date"].astype(int)

# ── 6. 信号扫描 ──
sig_mask = (
    (df["date_i"] >= WSTART) & (df["date_i"] <= WEND)
    & (df["ind_ret"] >= 0.03)
    & (df["pos250"] <= 0.30)
    & (df["vol5"] / df["vol60"] <= 0.70)
    & (df["ret5"].abs() <= 0.05)
    & (~df["is_limit_up"])
    & df[["pos250", "vol5", "vol60", "ret5"]].notna().all(axis=1)
    & (df["bars"] >= 60)
)
sigs = df[sig_mask][["code", "date", "ind", "bars", "date_i"]].copy()
print("[scan] 信号(股,日)=%d 覆盖交易日=%d" % (len(sigs), sigs["date"].nunique()), flush=True)

# ── 7. 入场/出场(next-bar + 未成交过滤) ──
by_stock = {c: (gi.reset_index(drop=True)) for c, gi in df.groupby("code", sort=False)}
results = []
n_no_entry, n_unfillable, n_no_exit = 0, 0, 0
for row in sigs.itertuples(index=False):
    sub = by_stock[row.code]
    j = row.bars + 1
    if j >= len(sub):
        n_no_entry += 1
        continue
    e = sub.iloc[j]
    if int(e["date"]) - row.date_i > GAP_MAX:
        n_no_entry += 1
        continue
    if (e["open"] >= e["limit_px"] - 0.001) and (e["open"] >= e["high"] - 0.001):
        n_unfillable += 1
        continue                     # 全天封死涨停, 买不到
    x = j + 20
    if x >= len(sub):
        n_no_exit += 1
        continue
    xrow = sub.iloc[x]
    gross = xrow["close"] / e["open"] - 1.0
    bench = bench_map.get(e["date"], np.nan)
    results.append((row.code, row.date, e["date"], gross, gross - COST_RT, bench,
                    row.ind, int(xrow["date"]) - int(e["date"])))

r = pd.DataFrame(results, columns=["code", "sig_date", "entry_date", "gross", "net", "bench",
                                   "ind", "exit_gap"])
r["excess"] = r["net"] - r["bench"]
r = r.dropna(subset=["bench"])
print("[trade] 入场=%d 未成交剔除=%d 无入场=%d 无出场=%d" %
      (len(r), n_unfillable, n_no_entry, n_no_exit), flush=True)

# ── 8. 判据 ──
import math


def tstat(x):
    x = np.asarray(x, dtype=float)
    if len(x) < 2:
        return 0.0, float("nan")
    m = x.mean()
    se = x.std(ddof=1) / math.sqrt(len(x))
    return m, m / se if se > 0 else float("nan")


# G1: 按事件日聚类(同日同板块信号相关性) → cohort t
coh = r.groupby("sig_date").agg(ex=("excess", "mean"), n=("excess", "size")).reset_index()
m_all, t_all = tstat(r["excess"])
m_coh, t_coh = tstat(coh["ex"])
wr = float((r["excess"] > 0).mean())

# G2: 分年
r["year"] = r["sig_date"].str[:4]
yearly = r.groupby("year")["excess"].agg(["mean", "count"])
yr_pos_ratio = float((yearly["mean"] > 0).mean())
ex_best = r[r["year"] != yearly["mean"].idxmax()]
m_exbest, t_exbest = tstat(ex_best["excess"])

# G3: 2018
y18 = r[r["year"] == "2018"]
g3_ex = float(y18["excess"].mean()) if len(y18) else float("nan")
g3_wr = float((y18["excess"] > 0).mean()) if len(y18) else float("nan")

# G4a: BOX 重放重叠(忠实常量 LOW_POS=0.35/BOX_AMP=0.25/VOL_X=1.2/c<=30)
box_sig = set()
for code, sub in df.groupby("code", sort=False):
    c = sub["close"].to_numpy()
    v = sub["volume"].to_numpy()
    d = sub["date"].to_numpy()
    prev = np.concatenate([[np.nan], c[:-1]])
    mn250 = pd.Series(prev).rolling(250, min_periods=200).min().to_numpy()
    mx250 = pd.Series(prev).rolling(250, min_periods=200).max().to_numpy()
    box_mx = pd.Series(prev).rolling(60, min_periods=60).max().to_numpy()
    box_mn = pd.Series(prev).rolling(60, min_periods=60).min().to_numpy()
    vma20 = pd.Series(v).shift(1).rolling(20, min_periods=20).mean().to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        pos = (c - mn250) / np.where(mx250 > mn250, mx250 - mn250, np.nan)
        amp = box_mx / box_mn - 1.0
        m = (pos <= 0.35) & (amp <= 0.25) & (c > box_mx) & (v >= 1.2 * vma20) & (c <= 30.0)
        m &= ~np.isnan(pos) & ~np.isnan(box_mx)
    di = sub["date"].astype(int).to_numpy()
    for i in np.where(m)[0]:
        if WSTART <= di[i] <= WEND:
            box_sig.add((code, int(d[i])))
ov_box = len(set(zip(r["code"], r["sig_date"].astype(int))) & box_sig) / max(len(r), 1)
ov_box_sig = len(set(zip(sigs["code"], sigs["date"].astype(int))) & box_sig) / max(len(sigs), 1)

# G4b: SCOUT 结构互斥实证(本信号T日全部非涨停 → 与scout信号日(涨停日)同股同日重叠=0)
ov_scout_sameday = float((~sigs.merge(df[["code", "date", "is_limit_up"]],
                                      left_on=["code", "date"], right_on=["code", "date"])
                          ["is_limit_up"].any()) if len(sigs) else 1.0)

g1_pass = (m_coh >= 0) and (t_coh >= 2.0)
g2_pass = (yr_pos_ratio >= 0.5) and (m_exbest >= 0)
g3_pass = (g3_ex > -0.02) and (g3_wr > 0.40)
g4_pass = (ov_box < 0.30) and (ov_scout_sameday == 1.0)

verdict = {f"G{i}": p for i, p in enumerate([g1_pass, g2_pass, g3_pass, g4_pass], start=1)}
all_pass = all(verdict.values())

# ── 9. 报告 ──
lines = [
    "# 缩量潜伏型 v1 事件研究（预注册冻结版）",
    "",
    "- 预注册指纹: %s (frozen 20261205)" % prereg["fingerprint_sha256"],
    "- 窗口: %d~%d | 成本: 双边千三 | 基准: 同宇宙等权 open→+20bar" % (WSTART, WEND),
    "- 事件=%d(聚日=%d) 交易=%d | 散点胜率=%.1f%%" % (len(sigs), len(coh), len(r), wr * 100),
    "",
    "## 判据",
    "- G1 全体超额=%.2f%%(t=%.2f) | 聚日超额=%.2f%%(t=%.2f) → %s" % (m_all*100, t_all, m_coh*100, t_coh, "PASS" if g1_pass else "FAIL"),
    "- G2 正超额年=%d/%d(%.0f%%) 剔最佳年超额=%.2f%%(t=%.2f) → %s" % (
        int((yearly["mean"] > 0).sum()), len(yearly), yr_pos_ratio*100, m_exbest*100, t_exbest,
        "PASS" if g2_pass else "FAIL"),
    "- G3 2018: 超额=%.2f%% 胜率=%.1f%%(n=%d) → %s" % (g3_ex*100 if not math.isnan(g3_ex) else float("nan"), g3_wr*100 if not math.isnan(g3_wr) else float("nan"), len(y18), "PASS" if g3_pass else "FAIL"),
    "- G4 BOX信号日重叠=%.1f%%(入场重叠=%.1f%%) SCOUT同股同日重叠=%s → %s" % (
        ov_box*100, ov_box_sig*100, "0%" if ov_scout_sameday == 1.0 else "有", "PASS" if g4_pass else "FAIL"),
    "",
    "## 分年明细",
    "| 年 | 超额均值 | n |",
    "|---|---|---|",
]
for y, row in yearly.iterrows():
    lines.append("| %s | %.2f%% | %d |" % (y, row["mean"]*100, row["count"]))
lines += ["", "## 结论: " + ("**PASS_CANDIDATE**（不等于接线, 须主人裁决+wfa_gate）" if all_pass
                          else "**FAIL → FALSIFIED 登记, trial_budget=1 关闭禁复活**")]
open(OUT_MD, "w", encoding="utf-8").write("\n".join(lines))
json.dump({"prereg_fp": prereg["fingerprint_sha256"], "gates": {k: bool(v) for k, v in verdict.items()},
           "all_pass": all_pass, "n_signals": len(sigs), "n_trades": len(r),
           "cohort_mean": m_coh, "cohort_t": t_coh, "yearly": yearly["mean"].to_dict(),
           "overlap_box": ov_box, "overlap_scout": 0.0 if ov_scout_sameday == 1.0 else None},
          open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
print("[done] %s | 判据 %s | 全量耗时 %.0fs" % (OUT_MD, verdict, time.time() - t0), flush=True)
