# -*- coding: utf-8 -*-
"""trend_leg_gate_split_20261205.py — 突破腿 × ERP门状态 分层探针（方向研究, 只读）

问题: 突破捕获长持有(死扛250bar)的收益是否由 ERP×低区开仓门 的状态决定?
口径: 门开 = erp_pct_5y>=80 且 全A剔ST pos250<40占比>=60 (PD-039/门A同口径);
      腿 = 收盘突破前120日高点连续5根确认, 出场变体 A平台跌破/B_MA60/C死扛250bar(与探针一致)。
"""
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
ERP = r"D:\zcodesj\erp_history.db"
STDB = r"D:\zcodesj\data\st_history.db"
WSTART, WEND = 20160101, 20261204
COST = 0.002
t0 = time.time()

con = sqlite3.connect("file:" + QFQ.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)
df = pd.read_sql("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
                 "WHERE date >= '20140101' ORDER BY code, date", con)
con.close()
df = df[df["code"].str[:2].isin(("60", "00", "30"))].copy()
con = sqlite3.connect("file:" + STDB.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)
st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2 WHERE is_st=1", con)
con.close()
stset = set(zip(st["code"], st["date"]))
df = df[[not ((c, int(d)) in stset) for c, d in zip(df["code"], df["date"])]].copy()
df = df.sort_values(["code", "date"]).reset_index(drop=True)

# 低区占比序列(全A剔ST, len>=250, pos250<40)
g = df.groupby("code", sort=False)
df["pos250_pct"] = g["close"].rolling(250, min_periods=250).rank(pct=True).reset_index(drop=True) * 100
low_daily = (df.dropna(subset=["pos250_pct"])
             .groupby("date")["pos250_pct"].apply(lambda s: float((s < 40).mean()) * 100))
print("[low-share] days=%d %.0fs" % (len(low_daily), time.time() - t0), flush=True)

# ERP 门状态
con = sqlite3.connect("file:" + ERP.replace("\\", "/") + "?mode=ro", uri=True, timeout=30)
erp_rows = con.execute("SELECT date, erp_pct_5y FROM erp_daily WHERE erp_pct_5y IS NOT NULL ORDER BY date").fetchall()
con.close()
erp_pct = {str(d): float(p) for d, p in erp_rows}
dates_all = sorted(set(low_daily.index.astype(str)) & set(erp_pct.keys()))
gate_open = {}
for d in dates_all:
    di = int(d)
    gate_open[di] = bool(erp_pct[d] >= 80 and low_daily.loc[d] >= 60)
open_days = sum(gate_open.values())
print("[gate] 双票同开天数=%d / %d (%.1f%%)" % (open_days, len(gate_open), open_days/len(gate_open)*100), flush=True)

# 腿识别(与探针一致)
legs = []
for code, sub in df.groupby("code", sort=False):
    c = sub["close"].to_numpy()
    d = sub["date"].astype(int).to_numpy()
    n = len(c)
    if n < 320:
        continue
    prev = np.concatenate([[np.nan], c[:-1]])
    base = pd.Series(prev).rolling(120, min_periods=120).max().to_numpy()
    above = c > base
    conf = np.zeros(n, dtype=bool)
    run = 0
    for i in range(n):
        run = run + 1 if above[i] else 0
        if run >= 5:
            conf[i] = True
    i = 0
    while i < n:
        if not (conf[i] and WSTART <= d[i] <= WEND and d[i] in gate_open):
            i += 1
            continue
        entry_i = i
        base_px = base[i]
        j = entry_i + 1
        end = None
        while j < n:
            if c[j] < base_px:
                end = j
                break
            if j >= entry_i + 250:
                end = j
                break
            j += 1
        if end is None:
            end = n - 1
        st_gate = gate_open[d[entry_i]]
        legs.append({"code": code, "entry": int(d[entry_i]), "gate": st_gate,
                     "dur": end - entry_i, "ret": c[end]/c[entry_i] - 1 - COST})
        i = max(end, entry_i + 20) + 1

lg = pd.DataFrame(legs)
o = lg[lg["gate"]]
cl = lg[~lg["gate"]]
print("[legs] 总=%d 门开=%d 门关=%d" % (len(lg), len(o), len(cl)), flush=True)

lines = ["# 突破腿 × ERP×低区门状态 分层（方向研究）", "",
         "腿定义=突破120日高点5根确认→死扛250bar或跌破平台; 成本双边千三; 门=PD-039双票同开", "",
         "| 组 | 腿数 | 收益中位 | 收益均值 | 胜率 | 腿长中位 | ≥60bar占比 |",
         "|---|---|---|---|---|---|---|"]
for nm, s in (("门开(趋势市)", o), ("门关(非趋势)", cl)):
    if len(s):
        lines.append("| %s | %d | %.1f%% | %.1f%% | %.1f%% | %.0fbar | %.1f%% |" % (
            nm, len(s), s["ret"].median()*100, s["ret"].mean()*100, (s["ret"]>0).mean()*100,
            s["dur"].median(), (s["dur"]>=60).mean()*100))
# C变体=死扛250bar 口径单独看(与探针C一致): 用 dur>=200 的子集近似
oC, clC = o[o["dur"]>=200], cl[cl["dur"]>=200]
lines += ["", "### 死扛满250bar子集", ""]
for nm, s in (("门开", oC), ("门关", clC)):
    if len(s):
        lines.append("- %s: n=%d 收益中位=%.1f%% 均值=%.1f%% 胜率=%.1f%%" % (
            nm, len(s), s["ret"].median()*100, s["ret"].mean()*100, (s["ret"]>0).mean()*100))
md = "\n".join(lines)
open(r"D:\zcodesj\reports\TREND_LEG_GATE_SPLIT_20261205.md", "w", encoding="utf-8").write(md)
print(md, flush=True)
print("[done] %.0fs" % (time.time()-t0))
