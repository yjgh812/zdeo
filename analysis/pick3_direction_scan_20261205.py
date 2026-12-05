# -*- coding: utf-8 -*-
"""pick3_direction_scan_20261205.py — 方向检验考: 当前市场"海螺式起点"候选扫描（观察层零交易权）"""
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
STDB = r"D:\zcodesj\data\st_history.db"
t0 = time.time()

con = sqlite3.connect("file:" + QFQ.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)
df = pd.read_sql("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
                 "WHERE date >= '20240101' ORDER BY code, date", con)
con.close()
df = df[df["code"].str[:2].isin(("60", "00", "30"))].copy()
con = sqlite3.connect("file:" + STDB.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)
st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2 WHERE is_st=1", con)
con.close()
recent_st = set(st[st["date"] >= 20261101]["code"])
df = df[~df["code"].isin(recent_st)].copy()
df = df.sort_values(["code", "date"]).reset_index(drop=True)

con = sqlite3.connect(r"file:D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db?mode=ro", uri=True, timeout=10)
ind = pd.read_sql("SELECT code, sector_name FROM stock_sector_sw1", con)
con.close()
ind_map = dict(zip(ind["code"].str[-6:], ind["sector_name"]))

rows = []
for code, sub in df.groupby("code", sort=False):
    if len(sub) < 200:
        continue
    c = sub["close"].to_numpy()
    v = sub["volume"].to_numpy()
    o = sub["open"].to_numpy()
    h = sub["high"].to_numpy()
    d = sub["date"].astype(int).to_numpy()
    n = len(c)
    prev = np.concatenate([[np.nan], c[:-1]])
    base = pd.Series(prev).rolling(120, min_periods=100).max().to_numpy()
    s = pd.Series(prev)
    base_mn = s.rolling(120, min_periods=100).min().to_numpy()
    vma20 = pd.Series(v).shift(1).rolling(20, min_periods=20).mean().to_numpy()
    ma20 = pd.Series(c).rolling(20, min_periods=20).mean().to_numpy()
    # 最近10根内的确认突破: 连续5根 above 且第1根 above 在近10根内
    above = c > base
    for i in range(n - 9, n):
        if i < 130 or np.isnan(base[i]):
            continue
        if not above[i]:
            continue
        run0 = i
        k = i
        while k > 0 and above[k - 1]:
            k -= 1
        run_start = k
        confirmed_at = run_start + 4
        if confirmed_at < n - 9 or not above[confirmed_at:i + 1].all():
            continue
        # 平台质量: 120日窗口振幅
        amp = base[i] / base_mn[i] - 1 if base_mn[i] else np.nan
        # 突破日量比
        volr = v[run_start] / vma20[run_start] if vma20[run_start] else np.nan
        # 距平台
        ext = c[i] / base[i] - 1
        # 行业动量(自身20日作为代理+行业名)
        r20 = c[i] / c[i - 20] - 1 if i >= 20 else np.nan
        rows.append({"code": code, "date": int(d[i]), "close": c[i], "base": base[i],
                     "amp": amp, "volr": volr, "ext": ext, "r20": r20,
                     "base_days": 120, "ind": ind_map.get(code, "?"),
                     "above_run": i - run_start + 1, "max60": float(np.nanmax(c[-60:]))})
        break

r = pd.DataFrame(rows)
print("[scan] 近10日确认突破候选=%d %.0fs" % (len(r), time.time() - t0), flush=True)
# 过滤: 价格<=30, 平台振幅<=35%(窄而久), 突破日放量>=1.5, 未过度追高 ext<=25%, 20日动量>0, 距离60日高点不过度
f = r[(r["close"] <= 30) & (r["amp"] <= 0.35) & (r["volr"] >= 1.5) &
      (r["ext"] <= 0.25) & (r["r20"] > 0) & (r["close"] >= r["max60"] * 0.97)].copy()
f["quality"] = f["volr"] * (1 / f["amp"].clip(0.05)) * (1.25 - f["ext"].clip(0, 1.25))
f = f.sort_values("quality", ascending=False)
print("[filter] 质量过滤后=%d" % len(f), flush=True)
cols = ["code", "date", "close", "amp", "volr", "ext", "r20", "ind", "quality"]
print(f[cols].head(20).to_string(index=False))
f.head(20).to_csv(r"D:\zcodesj\data\pick3_candidates_20261205.csv", index=False, encoding="utf-8-sig")
print("[done] %.0fs" % (time.time() - t0), flush=True)
