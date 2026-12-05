#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""holdings_stage_monitor.py -- 持仓阶段体检（每日，零交易权）。

背景：第三批材料核验发现 5 只真赢家从峰值回撤 21%~72%；186 只持仓里有 74 只在走同一剧本。
本脚本把这件一次性体检变成每日监控：
  · 持仓唯一真值 = westock MCP（经 westock_client，宪法铁律）
  · 价格真值 = qfq 主库
  · 逐只算：距 250 交易日峰值回撤、峰值距今、是否在 MA150 上方
  · 「顶部剧本」= 距峰值回撤≥20% 且峰值在近 320 个交易日内
  · 落 JSON 供晨报展示 + 落 jsonl 台账看漂移（新增进入剧本的票）

零交易权：只描述状态，不产生任何买卖判定；卖出仍须逐只走 executor + 主人裁决。
失败 fail-loud（exit 2），挂链时按"失败不阻断"调用。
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
OUT_JSON = r"D:\zcodesj\data\holdings_stage_status_latest.json"
LEDGER = r"D:\zcodesj\data\holdings_stage_ledger.jsonl"

MA_WIN = 150
PEAK_WIN = 250
PATTERN_DD = -20.0
PATTERN_LOOKBACK = 320


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def fetch_positions():
    from westock_client import WeStockClient
    ws = WeStockClient()
    r = ws.positions()
    d = r.get("data") or {}
    pos = d.get("positions") or []
    pf = (ws.portfolio().get("data") or {}).get("portfolio") or {}
    return pos, d, pf


def main():
    log("=== 持仓阶段体检（零交易权）===")
    pos, agg, pf = fetch_positions()
    if not pos:
        log("✗ westock 未返回持仓")
        return 2
    log("持仓 %d 只 ｜ 总市值 %s ｜ 总浮盈 %s"
        % (len(pos), agg.get("totalMarketValue"), agg.get("totalProfit")))

    codes = []
    meta = {}
    for p in pos:
        c = str(p.get("code") or "")
        c6 = "".join(ch for ch in c if ch.isdigit())[-6:]
        if len(c6) != 6:
            continue
        codes.append(c6)
        meta[c6] = dict(name=p.get("name", ""), qty=p.get("quantity"),
                        cost=p.get("costPrice"), cur=p.get("currentPrice"),
                        mv=p.get("marketValue"), profit=p.get("profit"),
                        rate=p.get("profitRate"))

    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"])
    groups = {c: g for c, g in q[q.code.isin(codes)].groupby("code", sort=False)}
    price_date = q.date.max()

    rows = []
    for c in codes:
        g = groups.get(c)
        m = meta[c]
        if g is None or len(g) < 60:
            rows.append(dict(code=c, name=m["name"], 缺数据=True))
            continue
        s = g.sort_values("date").set_index("date").close.astype(float)
        cur = float(s.iloc[-1])
        w = s.iloc[-PEAK_WIN:]
        pk = float(w.max())
        pk_d = w.idxmax()
        days_since = len(s) - 1 - s.index.get_loc(pk_d)
        dd = (cur / pk - 1) * 100
        ma = s.rolling(MA_WIN).mean().iloc[-1]
        rows.append(dict(
            code=c, name=m["name"], 现价=round(cur, 2), 峰值=round(pk, 2), 峰值日=pk_d,
            峰值距今交易日=int(days_since), 距峰值=round(dd, 1),
            在MA150上=bool(cur > ma) if pd.notna(ma) else None,
            顶部剧本=bool(dd <= PATTERN_DD and days_since <= PATTERN_LOOKBACK),
            浮盈=m.get("profit"), 盈亏率=m.get("rate"), 市值=m.get("mv")))

    df = pd.DataFrame(rows)
    ok = df[~df.get("缺数据", pd.Series(False, index=df.index)).fillna(False)]
    n = len(ok)
    n_pat = int(ok.顶部剧本.sum())
    n_above = int((ok.在MA150上 == True).sum())
    med_dd = float(ok.距峰值.median())
    deep = ok[ok.距峰值 <= -30]

    # 漂移：与上一日台账比，新增进入剧本的票
    prev_pat = set()
    if os.path.exists(LEDGER):
        try:
            with open(LEDGER, encoding="utf-8") as f:
                lines = [ln for ln in f if ln.strip()]
            if lines:
                prev = json.loads(lines[-1])
                prev_pat = set(prev.get("pattern_codes") or [])
        except Exception:
            pass
    cur_pat = set(ok[ok.顶部剧本].code)
    newly = sorted(cur_pat - prev_pat) if prev_pat else []
    left = sorted(prev_pat - cur_pat) if prev_pat else []

    total_assets = float(pf.get("totalAssets") or 0)
    mv = float(pf.get("marketValue") or 0)
    position_ratio = (mv / total_assets * 100) if total_assets > 0 else None

    status = dict(
        updated=time.strftime("%Y-%m-%d %H:%M"),
        price_date=str(price_date),
        n_holdings=n,
        n_pattern=n_pat,
        n_deep30=int(len(deep)),
        n_above_ma150=n_above,
        pct_above_ma150=round(n_above / n * 100, 1) if n else None,
        median_drawdown=round(med_dd, 1),
        position_ratio=round(position_ratio, 1) if position_ratio is not None else None,
        total_profit=agg.get("totalProfit"),
        total_profit_rate=agg.get("totalProfitRate"),
        newly_entered_pattern=[dict(code=c, name=meta[c]["name"]) for c in newly],
        left_pattern=[dict(code=c, name=meta.get(c, {}).get("name", "")) for c in left],
        pattern_codes=sorted(cur_pat),
        deepest=[dict(code=r.code, name=r.name, dd=r.距峰值, peak=r.峰值日)
                 for r in ok.sort_values("距峰值").head(10).itertuples()],
    )
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(date=str(price_date), updated=status["updated"],
                                n=n, n_pattern=n_pat, n_deep30=int(len(deep)),
                                n_above_ma150=n_above, median_drawdown=round(med_dd, 1),
                                position_ratio=status["position_ratio"],
                                pattern_codes=sorted(cur_pat)), ensure_ascii=False) + "\n")

    log("体检完成：%d 只 ｜ 顶部剧本 %d 只（%.0f%%）｜ ≥30%%回撤 %d 只 ｜ MA150上 %d 只（%.1f%%）"
        % (n, n_pat, n_pat / n * 100 if n else 0, len(deep), n_above,
           n_above / n * 100 if n else 0))
    log("回撤中位 %.1f%% ｜ 仓位 %.1f%% ｜ 浮盈 %s (%s%%)"
        % (med_dd, position_ratio or 0, agg.get("totalProfit"), agg.get("totalProfitRate")))
    if not prev_pat:
        log("新增进入顶部剧本：首日无对照（下一交易日起可看漂移）")
    elif newly:
        log("新增进入顶部剧本 %d 只：%s" % (len(newly),
            ", ".join("%s(%s)" % (meta[c]["name"], c) for c in newly[:10])))
    else:
        log("新增进入顶部剧本：0 只（与上一期持平）")
    log("→ %s" % OUT_JSON)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
