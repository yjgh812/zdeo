# -*- coding: utf-8 -*-
"""
锚点台账追加器(2026-10-15): 双跑一致校验通过后, 向 data/backtest_anchor_ledger.jsonl 追加
主跑 + drift_check 两条记录。逐位比对两目录各臂 summary 与组合期末值, 不一致 exit 2 不落账。
"""
import json, os, sys
from datetime import datetime

MAIN = r"D:\zcodesj\reports\backtest_full_20261015_eod"
DRIFT = r"D:\zcodesj\reports\backtest_full_20261015_drift_check"
LEDGER = r"D:\zcodesj\data\backtest_anchor_ledger.jsonl"
ARMS = ["bp_ep_core", "ml_signal", "breakout_signal", "v375_signal", "p2_signal", "composite_signal"]
KEYS = ["total_return_pct", "n_trades", "trade_win_rate_pct", "annualized_return_pct", "max_drawdown_pct"]

def load(d):
    out = {}
    for a in ARMS:
        out[a] = json.load(open(os.path.join(d, a + "_summary.json"), encoding="utf-8"))["summary"]
    eq = open(os.path.join(d, "portfolio_combo_equity.csv"), encoding="utf-8-sig").read().splitlines()
    out["_combo_last"] = float(eq[-1].split(",")[1])
    return out

m, d = load(MAIN), load(DRIFT)
errs = []
for a in ARMS:
    for k in KEYS:
        if abs(float(m[a][k]) - float(d[a][k])) > 1e-9:
            errs.append(f"{a}.{k}: main={m[a][k]} vs drift={d[a][k]}")
if abs(m["_combo_last"] - d["_combo_last"]) > 1e-9:
    errs.append(f"combo_last: main={m['_combo_last']} vs drift={d['_combo_last']}")
if errs:
    print("❌ 双跑不一致, 不落账:"); [print(" ", e) for e in errs]; sys.exit(2)

ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
rows = [
    {"ts": ts, "end_date": "2026-10-15", "output_dir": "backtest_full_20261015_eod",
     "bp+ep_core": round(m["bp_ep_core"]["total_return_pct"], 2), "ml_signal": round(m["ml_signal"]["total_return_pct"], 2),
     "combo_total_return_pct": round((m["_combo_last"] / 100000.0 - 1) * 100, 2)},
    {"ts": ts, "end_date": "2026-10-15", "output_dir": "backtest_full_20261015_drift_check",
     "bp+ep_core": round(d["bp_ep_core"]["total_return_pct"], 2), "ml_signal": round(d["ml_signal"]["total_return_pct"], 2),
     "combo_total_return_pct": round((d["_combo_last"] / 100000.0 - 1) * 100, 2)},
]
# 2026-10-16 修正(「继续」令收口批): 锚点台账由引擎内置哨自动落账(已实证两条在账),
# 本脚本降级为只读比对器, 追加逻辑移除以防未来误用双写。
print("✅ 双跑一致(6臂×5指标+组合期末逐位相等); 台账由引擎锚点哨自动落账, 本脚本只比对不追加:")
for r in rows:
    print("  ", json.dumps(r, ensure_ascii=False))
