#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""holdings_volume_scale.py -- 持仓量能标尺（每日，零交易权，2026-12-08 接入）。

对每只持仓算"量能标尺"= 当日成交量/20日均量 的 120 日分位（W9 实证的分位标尺，85-95%=显著放量扳机带），
并生成近 8 个月的月度分层时间线（六级标尺：地量<10%/缩量10-30%/平量30-70%/温和70-85%/显著85-95%/天量>95%）。

预警旗标（描述性，非买卖信号）：
  🔵 扳机   = 当前量分位 ∈ [85%,95%]（显著放量带，V3.2 同款扳机）
  ⚠️ 天量   = 当前量分位 > 95%（天量见顶风险，判死档案实锤）
  🔇 缩量   = 当前量分位 < 30%（蓄势或阴跌，结合价格位置判读）
持仓真值 = westock（westock_client）；量能真值 = qfq volume 列。
产出：data/holdings_volume_scale_latest.json；失败 fail-loud，挂链按"失败不阻断"调用。
"""
import json
import os
import sqlite3
import sys
import time
import traceback

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\workbuddyspace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
OUT_JSON = r"D:\zcodesj\data\holdings_volume_scale_latest.json"
HIST_START = "20250101"


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def fetch_positions():
    from westock_client import WeStockClient
    ws = WeStockClient()
    r = ws.positions()
    d = r.get("data") or {}
    pos = d.get("positions") or []
    return pos


def level(x):
    if x < 0.6: return "地量"
    if x < 0.9: return "缩量"
    if x < 1.2: return "平量"
    if x < 1.8: return "温和放量"
    if x < 3.0: return "显著放量"
    return "天量"


def main():
    log("=== 持仓量能标尺（零交易权）===")
    pos = fetch_positions()
    if not pos:
        log("无持仓")
        json.dump(dict(updated=time.strftime("%Y-%m-%d %H:%M"), n=0, rows=[], flags=[]),
                  open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return 0
    codes = sorted({str(p["code"])[-6:] for p in pos})
    names = {str(p["code"])[-6:]: p.get("name", "") for p in pos}
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    qmarks = ",".join("?" * len(codes))
    q = pd.read_sql("SELECT date,code,volume,close FROM stock_daily_meta_qfq WHERE date>=? AND code IN (%s)" % qmarks,
                    con, params=[HIST_START] + codes)
    con.close()
    q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.volume > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])

    rows, flags = [], []
    for c in codes:
        g = q[q.code == c]
        if len(g) < 130:
            continue
        s = g.set_index("date")["close"].astype(float)
        v = g.set_index("date")["volume"].astype(float)
        ma20 = v.rolling(20, min_periods=20).mean()
        vr = v / ma20.replace(0, np.nan)
        vrq = (vr.rolling(120, min_periods=100).rank(pct=True) * 100)
        # 六阶段实时标签(只用T日可知信息, W10实证口径)
        ma250 = s.rolling(250, min_periods=250).mean()
        slope = ma250 / ma250.shift(20) - 1
        hi250 = s.rolling(250, min_periods=250).max()
        lo250 = s.rolling(250, min_periods=200).min()
        dd = s / hi250 - 1.0
        box = (hi250 - lo250) / lo250
        age_ok = lo250.shift(40).notna() & (lo250 >= lo250.shift(40))
        pos = (s - lo250) / (hi250 - lo250)
        above = (s > ma250).where(ma250.notna(), False)
        stand20 = above.rolling(20, min_periods=20).min() == 1
        first20 = stand20 & ~stand20.shift(1).fillna(False)
        brk_recent = first20.rolling(60, min_periods=1).max().fillna(0).astype(bool)
        lo60 = s.rolling(60, min_periods=60).min()
        stage = "横盘"
        if bool(brk_recent.iloc[-1]) and bool(above.iloc[-1]):
            stage = "突破"
        elif bool(s.iloc[-1] > ma250.iloc[-1]) and bool(slope.iloc[-1] > 0) and float(dd.iloc[-1]) >= -0.15:
            stage = "上涨"
        elif float(dd.iloc[-1]) <= -0.20:
            stage = "顶部回撤"
        elif bool(s.iloc[-1] < ma250.iloc[-1]) and bool(slope.iloc[-1] < 0) and float(s.iloc[-1]) <= float(lo60.iloc[-1]):
            stage = "下跌"
        elif bool(age_ok.iloc[-1]) and float(pos.iloc[-1]) <= 0.5 and bool(s.iloc[-1] < ma250.iloc[-1]):
            stage = "底部"
        elif float(box.iloc[-1]) <= 0.30 and abs(float(s.iloc[-1] / ma250.iloc[-1] - 1)) <= 0.05:
            stage = "横盘"
        # 月度时间线：每月首个交易日，取近 8 个月
        seen, timeline = set(), []
        idx = list(v.index)
        for d in idx:
            ym = d[:6]
            if ym in seen: continue
            seen.add(ym)
            i = idx.index(d)
            if i < 120: continue
            x = float(vr.iloc[i]); qv = float(vrq.iloc[i])
            if not (np.isfinite(x) and np.isfinite(qv)): continue
            timeline.append(dict(date=d, close=round(float(s.iloc[i]), 2),
                                 vrq=round(qv), level=level(x)))
        timeline = timeline[-8:]
        cur_q = float(vrq.iloc[-1]) if np.isfinite(vrq.iloc[-1]) else None
        cur_lvl = level(float(vr.iloc[-1])) if np.isfinite(vr.iloc[-1]) else "?"
        flag = ""
        if cur_q is not None:
            if 85 <= cur_q <= 95:
                flag = "🔵扳机(显著放量带)"
            elif cur_q > 95:
                flag = "⚠️天量(见顶风险)"
            elif cur_q < 30:
                flag = "🔇缩量(蓄势/阴跌)"
        # 切换事件：上月样本 <30 且 当前 ≥85
        if timeline and cur_q is not None and timeline[-1]["vrq"] < 30 and 85 <= cur_q <= 95:
            flag += "+切换(缩量→显著)"
        rec = dict(code=c, name=names.get(c, ""), 现价=round(float(s.iloc[-1]), 2),
                   阶段=stage,
                   量分位=round(cur_q) if cur_q is not None else None,
                   量级=cur_lvl, 旗标=flag, timeline=timeline)
        rows.append(rec)
        if flag:
            flags.append(rec)
    rows.sort(key=lambda r: -(r["量分位"] or 0))
    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), n=len(rows),
                  n_flag=len(flags), rows=rows)
    json.dump(status, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("持仓量能标尺 %d 只，带旗标 %d 只 → %s" % (len(rows), len(flags), OUT_JSON))
    for r in flags:
        log("  %s %-6s 量分位%d%% %s" % (r["code"], r["name"], r["量分位"] or 0, r["旗标"]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
