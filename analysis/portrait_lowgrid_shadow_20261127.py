#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_lowgrid_shadow_20261127.py — 低位低波格(H-R11 PASS)影子跟踪日更·独立版(零交易权)
================================================================================
背景: H-R11 预注册 PASS(指纹 5c2d8fc0e21a5bd3; 低位低波=pos60∈第1桶(最低,<0.108414)∧
vola20∈第2桶(低,[0.015339,0.020613)); OOS 超额 t=5.46/触及10% 33.9%)。本件为该格的影子
跟踪独立版(模式照 portrait_family_shadow_20261125 简化): 每次运行扫描 qfq 最新交易日 →
宇宙过滤(前缀60/00/30+名称无ST)命中 → 落台账 data/portrait_lowgrid_ledger.jsonl(幂等按
date+code) → 旧日行 fwd20 事后回填 → 滚动统计(原始 fwd20 均值/胜率/触及10%率) →
data/portrait_lowgrid_shadow_stats.json。
接线: 本独立版不接夜链(接线须主人批准另立项); 手动或定时调用均可, 幂等可重跑。
用法: python -I analysis/portrait_lowgrid_shadow_20261127.py
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\zcodesj")
from stock_name_lookup import get_name

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
LEDGER = r"D:\zcodesj\data\portrait_lowgrid_ledger.jsonl"
STATS = r"D:\zcodesj\data\portrait_lowgrid_shadow_stats.json"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]


def in_universe(code, name):
    return code[:2] in ("60", "00", "30") and "ST" not in (name or "").upper()


def main():
    t0 = time.time()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ.replace("\\", "/"), uri=True, timeout=300)
    df = pd = __import__("pandas").read_sql_query(
        "SELECT code, date, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
        "AND CAST(date AS INTEGER)>=20220801 ORDER BY code, date", con)
    con.close()
    import pandas as pd
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    df = df.reset_index(drop=True)
    g = df.groupby("code", sort=False)
    df["ret1"] = (df["close"] / g["close"].shift(1) - 1.0).fillna(0.0)
    df["vola20"] = df.groupby("code", sort=False)["ret1"].transform(lambda s: s.rolling(20, min_periods=20).std(ddof=0))
    lo = g["close"].transform(lambda s: s.rolling(60, min_periods=60).min())
    hi = g["close"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["pos60"] = (df["close"] - lo) / (hi - lo)
    df["fwd20"] = (g["close"].shift(-20) / df["close"] - 1.0).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    pb = np.digitize(df["pos60"].to_numpy(), E_POS)
    vb = np.digitize(df["vola20"].to_numpy(), E_VOL)
    last = int(df["date"].max())
    w = df[df["date"] == last]
    sel = w[(pb[(df["date"] == last)] == 0) & (vb[(df["date"] == last)] == 1)]
    # 读既有台账
    ledger = []
    if __import__("os").path.exists(LEDGER):
        for ln in __import__("io").open(LEDGER, encoding="utf-8"):
            try:
                ledger.append(json.loads(ln))
            except json.JSONDecodeError:
                continue
    have = {(r["date"], r["code"]) for r in ledger}
    new_rows = []
    for _, r in sel.iterrows():
        name = get_name(r["code"]) or ""
        if not in_universe(r["code"], name):
            continue
        key = (int(r["date"]), r["code"])
        if key in have:
            continue
        new_rows.append({"date": int(r["date"]), "code": r["code"], "name": name,
                         "close": round(float(r["close"]), 3), "pos60": round(float(r["pos60"]), 4),
                         "vola20": round(float(r["vola20"]), 5), "fwd20": None,
                         "added": time.strftime("%F %T")})
    # 旧行 fwd20 回填
    closes = {c: s.to_numpy(float) for c, s in df.groupby("code", sort=False)["close"]}
    dates_of = {c: d.to_numpy() for c, d in df.groupby("code", sort=False)["date"]}
    for r in ledger + new_rows:
        if r["fwd20"] is not None:
            continue
        arr = closes.get(r["code"])
        ds = dates_of.get(r["code"])
        if arr is None or ds is None:
            continue
        i = int(np.searchsorted(ds, r["date"]))
        if i + 20 < len(arr) and ds[i] == r["date"]:
            r["fwd20"] = round(float(arr[i + 20] / arr[i] - 1.0), 5)
    if new_rows:
        ledger.extend(new_rows)
        with __import__("io").open(LEDGER, "a", encoding="utf-8") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    filled = sum(1 for r in ledger if r["fwd20"] is not None)
    ok = [r["fwd20"] for r in ledger if r["fwd20"] is not None]
    arr = np.array(ok, float)
    stats = {"built_at": time.strftime("%F %T"), "last_date": last, "ledger_rows": len(ledger),
             "fwd20_filled": filled, "new_today": len(new_rows),
             "roll_fwd20_mean_pct": round(float(arr.mean()) * 100, 3) if len(arr) else None,
             "roll_win_pct": round(float((arr > 0).mean()) * 100, 1) if len(arr) else None,
             "roll_mfe_proxy_ge10": None,
             "anchor_hr11_oos": {"excess_t": 5.46, "p_mfe10_pct": 33.9,
                                 "note": "触及10%概率与超额需全市场基准, 影子版只跟踪原始收益; 与H-R11锚点口径不同属如实简化"},
             "note": "独立影子版, 不接夜链"}
    json.dump(stats, __import__("io").open(STATS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("信号日 %d | 新增命中 %d | 台账 %d 行(fwd20 已回填 %d) | 滚动: 均值 %s 胜率 %s | 耗时 %.0fs" % (
        last, len(new_rows), len(ledger), filled,
        ("%+.2f%%" % stats["roll_fwd20_mean_pct"]) if stats["roll_fwd20_mean_pct"] is not None else "待回填",
        ("%s%%" % stats["roll_win_pct"]) if stats["roll_win_pct"] is not None else "待回填",
        time.time() - t0))
    print("落 %s 与 %s | 独立影子版(不接夜链)" % (LEDGER, STATS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
