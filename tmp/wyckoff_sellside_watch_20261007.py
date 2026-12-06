# -*- coding: utf-8 -*-
"""候选乙(强中卖机械化)持仓域回看 20261007 (全tmp只读零接线):
口径: 2026年trade_records出现过的票(买+卖=实盘交易域), 对每票qfq日线计算三卖侧信号
  hi_stall  = close>=H60*0.95 & vr>=2.0 & pct<=1.0 (高位放量滞涨)
  utad_loud = high>H20 & close<H20 & close>=H60*0.9 & vr>=1.5 (高位放量上冲回落)
  nd        = close>open & vr<=0.7 & body<=1% & close>=H60*0.9 (上涨中缩量窄阳无需求)
统计: 触发次数/触发后fwd20(含-8%止损路径)/信号日 vs 实际最后卖出日(提前天数)
目的: 「若9月装有卖侧哨会提示什么」的实证演练, 供候选乙呈请包
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

DB = r"D:/zcodesj/data/dragon_quant_qfq.db"
ATTR = r"D:/zcodesj/attribution/attribution.db"
OUT = r"D:/zcodesj/tmp/wyckoff_sellside_watch_result_20261007.json"


def main():
    t0 = time.time()
    con2 = sqlite3.connect(ATTR)
    domain = set()
    for (c,) in con2.execute("SELECT DISTINCT code FROM trade_records WHERE trade_date LIKE '2026%'"):
        domain.add(str(c).zfill(6))
    # 实际卖出日(每票最后卖出)
    last_sell = {}
    for c, dt in con2.execute("SELECT code, MAX(trade_date) FROM trade_records "
                              "WHERE action IN ('SELL','PARTIAL_SELL') AND trade_date LIKE '2026%' GROUP BY code"):
        last_sell[str(c).zfill(6)] = int(dt)
    con2.close()
    print(f"持仓交易域: {len(domain)}票, 有2026卖出记录: {len(last_sell)}票")

    con = sqlite3.connect(DB)
    ev_rows, per_stock = [], {}
    for code in sorted(domain):
        df = pd.read_sql("SELECT date,open,high,low,close,volume FROM stock_daily_meta_qfq "
                         "WHERE code=? AND date>=20250601 ORDER BY date", con, params=(code,))
        if len(df) < 80:
            continue
        df["date"] = df["date"].astype(int)
        g = df.reset_index(drop=True)
        o = g["open"].values; h = g["high"].values; l = g["low"].values
        c = g["close"].values; v = g["volume"].values.astype(float); d = g["date"].values
        n = len(g)
        ma_v = pd.Series(v).rolling(20).mean().shift(1).values
        H20 = pd.Series(h).rolling(20).max().shift(1).values
        H60 = pd.Series(h).rolling(60).max().shift(1).values
        with np.errstate(invalid="ignore", divide="ignore"):
            vr = v / ma_v
        pct = np.zeros(n)
        pct[1:] = (c[1:] / c[:-1] - 1) * 100
        for i in range(60, n):
            if not np.isfinite(vr[i]) or d[i] < 20260101:
                continue
            tags = []
            if np.isfinite(H60[i]) and c[i] >= H60[i] * 0.95 and vr[i] >= 2.0 and pct[i] <= 1.0:
                tags.append("hi_stall")
            if (np.isfinite(H20[i]) and np.isfinite(H60[i]) and h[i] > H20[i]
                    and c[i] < H20[i] and c[i] >= H60[i] * 0.9 and vr[i] >= 1.5):
                tags.append("utad_loud")
            if c[i] > o[i] and vr[i] <= 0.7 and c[i] - o[i] <= 0.01 * c[i - 1] and np.isfinite(H60[i]) and c[i] >= H60[i] * 0.9:
                tags.append("nd")
            for tag in tags:
                entry = o[i + 1] if i + 1 < n else None
                f20 = None
                stop_hit = None
                if entry is not None:
                    if i + 21 < n:
                        f20 = c[i + 21] / entry - 1
                    for jj in range(i + 1, min(i + 22, n)):
                        if l[jj] <= entry * 0.92:
                            stop_hit = True
                            break
                    stop_hit = bool(stop_hit)
                ls = last_sell.get(code)
                lead = None
                if ls is not None and int(ls) >= int(d[i]):
                    ds, tsl = str(int(d[i])), str(ls)
                    lead = int(np.busday_count(
                        np.datetime64(f"{ds[:4]}-{ds[4:6]}-{ds[6:]}", "D"),
                        np.datetime64(f"{tsl[:4]}-{tsl[4:6]}-{tsl[6:]}", "D")))
                ev_rows.append({"code": code, "tag": tag, "date": int(d[i]),
                                "f20": f20, "stop_hit": stop_hit, "_lead": lead})
    con.close()
    # 汇总
    summary = {}
    for tag in ("hi_stall", "utad_loud", "nd"):
        rows = [r for r in ev_rows if r["tag"] == tag]
        f = [r["f20"] * 100 for r in rows if r["f20"] is not None]
        leads = [r["_lead"] for r in rows if r["_lead"] is not None and r["_lead"] > 0]
        stops = [r for r in rows if r["f20"] is not None and r["stop_hit"]]
        summary[tag] = {
            "n_events": len(rows),
            "n_settled": len(f),
            "med20": round(float(np.median(f)), 2) if f else None,
            "win20": round(float((np.array(f) > 0).mean()) * 100, 1) if f else None,
            "stop_rate": round(len(stops) / len(f) * 100, 1) if f else None,
            "n_before_last_sell": len(leads),
            "med_lead_busdays": int(np.median(leads)) if leads else None,
        }
    by_stock = {}
    for r in ev_rows:
        by_stock.setdefault(r["code"], []).append((r["tag"], r["date"]))
    result = {"domain": {"n_codes": len(domain), "n_with_sell": len(last_sell)},
              "signals": summary,
              "elapsed_s": round(time.time() - t0, 1)}
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({k: v[:40] for k, v in by_stock.items()},
              open(OUT.replace(".json", "_bystock.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"-> {OUT}  {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
