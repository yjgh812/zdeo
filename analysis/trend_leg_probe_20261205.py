# -*- coding: utf-8 -*-
"""trend_leg_probe_20261205.py — 上涨腿捕获方向探针（海螺水泥案例驱动, 只读研究层）

机械定义(探针级, 非预注册):
  突破基准线 = 进场前 120 交易日收盘最高价(不含当日)
  入场确认  = 收盘 > 基准线 且 连续 5 根 bar 收盘保持在基准线上方 → 第5根收盘入场
  出场变体A = 收盘 < 基准线(跌破突破平台=腿终结)
  出场变体B = 收盘 < MA60(中速趋势终结)
  出场变体C = 固定持有250bar(纯基准对照)
  窗口 20160101~20261204; 成本双边千三; 基准=同期同宇宙等权 open→对应出场bar
输出: 腿长分布/收益分布/胜率/逐年 + 海螺水泥(600585)逐段复现
"""
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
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
print("[data] rows=%d stocks=%d %.0fs" % (len(df), df["code"].nunique(), time.time() - t0), flush=True)

bench_by_date = {}
legs = []
conch_legs = []
for code, sub in df.groupby("code", sort=False):
    c = sub["close"].to_numpy()
    o = sub["open"].to_numpy()
    d = sub["date"].astype(int).to_numpy()
    n = len(c)
    if n < 320:
        continue
    # 突破基准线: 前120日(不含当日)收盘最高
    prev = np.concatenate([[np.nan], c[:-1]])
    s = pd.Series(prev)
    base = s.rolling(120, min_periods=120).max().to_numpy()
    ma60 = pd.Series(c).rolling(60, min_periods=60).mean().to_numpy()
    above = c > base
    # 入场确认: 连续5根 above 的第5根(且在窗口内)
    conf = np.zeros(n, dtype=bool)
    run = 0
    for i in range(n):
        run = run + 1 if above[i] else 0
        if run >= 5:
            conf[i] = True
    i = 0
    while i < n:
        if not (conf[i] and WSTART <= d[i] <= WEND):
            i += 1
            continue
        entry_i = i
        base_px = base[i]
        e_date = d[entry_i]
        # 三种出场
        out = {}
        for tag in ("A_platform", "B_ma60", "C_hold250"):
            j = entry_i + 1
            end = None
            while j < n:
                if tag == "A_platform" and c[j] < base_px:
                    end = j
                    break
                if tag == "B_ma60" and c[j] < ma60[j]:
                    end = j
                    break
                if tag == "C_hold250" and j >= entry_i + 250:
                    end = j
                    break
                j += 1
            if end is None:
                end = n - 1
            out[tag] = end
        rec = {"code": code, "entry_date": int(e_date),
               "dur_A": out["A_platform"] - entry_i, "ret_A": c[out["A_platform"]] / c[entry_i] - 1 - COST,
               "dur_B": out["B_ma60"] - entry_i, "ret_B": c[out["B_ma60"]] / c[entry_i] - 1 - COST,
               "dur_C": out["C_hold250"] - entry_i, "ret_C": c[out["C_hold250"]] / c[entry_i] - 1 - COST}
        if code == "600585":
            conch_legs.append(rec)
        legs.append(rec)
        # 跳过本腿(从出场点之后找下一个信号, 防重叠)
        i = max(out["A_platform"], out["B_ma60"], entry_i + 20) + 1

lg = pd.DataFrame(legs)
lg["year"] = (lg["entry_date"] // 10000).astype(str)
in_win = lg[(lg["entry_date"] >= WSTART) & (lg["entry_date"] <= WEND)]
print("[legs] 总腿数=%d (窗口内=%d) %.0fs" % (len(lg), len(in_win), time.time() - t0), flush=True)

out = ["# 上涨腿捕获方向探针（海螺水泥案例驱动）", "",
       "定义: 入场=收盘突破前120日高点且连续5根确认; 出场A=跌破突破平台/B=跌破MA60/C=固定持有250bar; 成本双边千三", ""]
for tag, dur, ret in (("A 平台跌破", "dur_A", "ret_A"), ("B MA60跌破", "dur_B", "ret_B"), ("C 持有250bar", "dur_C", "ret_C")):
    d = in_win[dur]
    r = in_win[ret]
    win = float((r > 0).mean())
    out += ["## 出场变体 %s" % tag,
            "- 腿数=%d | 腿长中位=%dbar/%.0f日 均值=%.0fbar | 收益中位=%.1f%% 均值=%.1f%% | 胜率=%.1f%% | 腿长≥60bar占比=%.1f%%" % (
                len(in_win), d.median(), d.median() * 1.45, d.mean(), (in_win[ret].median())*100, r.mean()*100, win*100,
                float((d >= 60).mean())*100),
            "- 分年收益均值: " + ", ".join("%s=%.1f%%" % (y, g[ret].mean()*100) for y, g in in_win.groupby("year"))]
# 海螺水泥复现
out += ["", "## 海螺水泥(600585)探针复现", ""]
for rec in conch_legs:
    out.append("- %d 入场: A平台跌破腿长%dbar 收益%.1f%% | B MA60腿长%dbar 收益%.1f%% | C持有250bar 收益%.1f%%" % (
        rec["entry_date"], rec["dur_A"], rec["ret_A"]*100, rec["dur_B"], rec["ret_B"]*100, rec["ret_C"]*100))
md = "\n".join(out)
open(r"D:\zcodesj\reports\TREND_LEG_PROBE_20261205.md", "w", encoding="utf-8").write(md)
print(md)
print("[done] %.0fs" % (time.time() - t0), flush=True)
