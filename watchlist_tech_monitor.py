#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""watchlist_tech_monitor.py -- 科技观察名单每日监控（零交易权）。

背景：四百三十四按主人转来的 §四 量化规则筛出 10 只"底部区域中"观察名单 +
1 只新鲜信号（长电科技）。名单是静态的，但底盘每天都在变：
  · 创新低 → R1 失效，应移出
  · 放量突破年线站稳 → R2 信号，应提示
本脚本每日重算名单状态，落 JSON（晨报取数口）+ jsonl 台账（漂移）。

名单来源：data/tech_screen_candidates_20261206.csv（建仓日 2026-12-04）。
失效判据：自建仓日起创 400 日新低（R1"震荡≥2月且未创新低"被打破）。
信号判据：建仓日后出现 收盘上穿年线(MA250) 且量≥1.5×20日均额 且站稳3日（R2）。
零交易权：只提示，不产生买卖判定；任何买入仍走闸门+主人裁决。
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

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
CAND = r"D:\zcodesj\data\tech_screen_candidates_20261206.csv"
OUT_JSON = r"D:\zcodesj\data\tech_watchlist_status_latest.json"
LEDGER = r"D:\zcodesj\data\tech_watchlist_ledger.jsonl"
BASELINE_DATE = "20261204"     # 名单建仓日
R2_VOL_MULT = 1.5
R2_STAND_DAYS = 3


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    d = pd.read_csv(CAND, dtype={"代码": str})
    d = d[d.代码.notna() & (d.代码.astype(str).str.len() == 6)].copy()
    d["代码"] = d.代码.astype(str).str.zfill(6)
    codes = d.代码.unique().tolist()
    log("名单载入 %d 只（建仓日 %s）" % (len(codes), BASELINE_DATE))

    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])

    name_map = dict(zip(d.代码, d.名称))
    prev_status = {}
    if os.path.exists(LEDGER):
        try:
            with open(LEDGER, encoding="utf-8") as f:
                lines = [ln for ln in f if ln.strip()]
            if lines:
                prev_status = json.loads(lines[-1])
        except Exception:
            pass
    prev_failed = set(prev_status.get("failed") or [])
    prev_signals = set(prev_status.get("signal_codes") or [])

    rows = []
    failed, signals, watching = [], [], []
    for c in codes:
        g = q[q.code == c]
        if len(g) < 400:
            continue
        s = g.set_index("date")
        cl = s.close.astype(float)
        vol = s.volume.astype(float)
        ma250 = cl.rolling(250).mean()
        v20 = vol.rolling(20).mean()
        idx = list(cl.index)
        n = len(idx)
        cur = float(cl.iloc[-1])
        w250 = cl.iloc[-250:]
        lo250, hi250 = float(w250.min()), float(w250.max())
        pos250 = (cur - lo250) / (hi250 - lo250) if hi250 > lo250 else np.nan
        lo_date = w250.idxmin()
        low_days = n - 1 - cl.index.get_loc(lo_date)
        new_low_since = bool(str(lo_date) > BASELINE_DATE)
        ma150 = float(cl.rolling(150).mean().iloc[-1])
        above150 = bool(cur > ma150)
        above250 = bool(cur > ma250.iloc[-1])

        # R2 信号：建仓日后 出现 上穿年线 且 量≥1.5×20日均额 且随后站稳3日
        sig_d = None
        for i in range(max(250, n - 30), n - 3):
            if str(idx[i]) <= BASELINE_DATE:
                continue
            crossed = (cl.iloc[i] > ma250.iloc[i]) and (cl.iloc[i - 1] <= ma250.iloc[i - 1])
            if crossed and v20.iloc[i] > 0 and vol.iloc[i] / v20.iloc[i] >= R2_VOL_MULT:
                if all(cl.iloc[k] > ma250.iloc[k] for k in range(i, i + 3)):
                    sig_d = idx[i]
                    break

        rec = dict(code=c, name=name_map.get(c, ""), 现价=round(cur, 2),
                   距低点=round((cur / lo250 - 1) * 100, 1),
                   低点日=lo_date, 低点距今交易日=int(low_days),
                   分位250=round(pos250, 2), 创新低_失效=new_low_since,
                   底盘成熟_失效=bool(low_days < 40),      # 材料 R1：底部震荡≥2个月(40交易日)
                   年线上=above250, MA150上=above150, 信号日=sig_d or "")
        rows.append(rec)
        if new_low_since or low_days < 40:
            failed.append(c)
        elif sig_d:
            signals.append(c)
        else:
            watching.append(c)

    df = pd.DataFrame(rows)
    newly_failed = sorted(set(failed) - prev_failed)
    new_signals = sorted(set(signals) - prev_signals)

    status = dict(
        updated=time.strftime("%Y-%m-%d %H:%M"),
        price_date=q.date.max(),
        baseline_date=BASELINE_DATE,
        n_watch=len(watching), n_failed=len(failed), n_signal=len(signals),
        watching=sorted(watching), failed=sorted(failed), signal_codes=sorted(signals),
        signals_detail=[dict(code=c, name=name_map.get(c, ""),
                             date=next(r.信号日 for r in rows if r.code == c)) for c in signals],
        newly_failed=[dict(code=c, name=name_map.get(c, "")) for c in newly_failed],
        new_signals=[dict(code=c, name=name_map.get(c, "")) for c in new_signals],
        rows=rows,
    )
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(date=status["price_date"], updated=status["updated"],
                                n_watch=len(watching), n_failed=len(failed),
                                n_signal=len(signals), failed=sorted(failed),
                                signal_codes=sorted(signals)), ensure_ascii=False) + "\n")

    log("观察 %d ｜ 失效 %d ｜ 信号 %d" % (len(watching), len(failed), len(signals)))
    if signals:
        for x in status["signals_detail"]:
            log("  ★ 信号：%s(%s) @ %s" % (x["name"], x["code"], x["date"]))
    if newly_failed:
        log("  ✗ 新增失效：%s" % ", ".join("%s(%s)" % (name_map[c], c) for c in newly_failed))
    log("→ %s" % OUT_JSON)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
