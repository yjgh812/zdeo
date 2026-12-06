# -*- coding: utf-8 -*-
r"""monthly_top_z2s_portfolio_verify.py — 月顶区 Z2s 组合级验证件【研究件, 引擎DRAFT不动】
目的: 引擎--report只出事件级J1/J2; 组合级+222.79%原实验件已清理。
本件复用 tmp/monthly_top_z2s_shadow_draft.py 的 build_all() 同一事件流+同一CFG,
按 reports/monthly_top_z2s_deep_20261002.md §二 冻结参数复现组合模拟,
使 PD-029 影子期终审时可用同一规则自足回答"组合级如何"。
规则冻结(与报告§五一致): 10槽等权含费0.003/边, 次开入场, T20或-8%止损(close判定),
同日多事件按代码序, 槽满跳过, A股整手(100股)。验证口径: 期末偏离<5pp视为复现一致。
用法: python tmp/monthly_top_z2s_portfolio_verify.py
"""
from __future__ import annotations
import bisect, importlib.util, os, sys
import numpy as np

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

_spec = importlib.util.spec_from_file_location(
    "mtop_engine", os.path.join(ROOT, "tmp", "monthly_top_z2s_shadow_draft.py"))
eng = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eng)

FEE = 0.003
SLOTS = 10
INIT = 100_000.0

def last_close(panel, code, idx_map, d):
    dts = panel[code][0]
    i = idx_map[code].get(d)
    if i is None:
        i = bisect.bisect_right(dts, d) - 1  # 停牌日回退最近一根
    return panel[code][4][i] if i >= 0 else 0.0

def run():
    panel, events = eng.build_all()
    events = [e for e in events if e["date"] >= eng.SIG_FROM]
    print(f"[VERIFY] fp={eng.fingerprint()} 事件={len(events)} (SIG_FROM={eng.SIG_FROM})")

    idx_map = {code: {d: i for i, d in enumerate(p[0])} for code, p in panel.items()}
    cal = sorted({d for p in panel.values() for d in p[0]})
    # 事件按入场日(信号次日)分组——消除信号日记账的时序前视
    ev_by_entry = {}
    for e in events:
        dts = panel[e["code"]][0]
        if e["t"] + 21 >= len(dts): continue
        entry_day = dts[e["t"] + 1]
        ev_by_entry.setdefault(entry_day, []).append(e)
    for d in ev_by_entry:
        ev_by_entry[d].sort(key=lambda x: x["code"])

    cash = INIT
    open_pos, closed, eq_curve = [], [], []
    for d in cal:
        # 1) 持仓退出(先卖后买; stop按当日close, 与引擎 j∈[t+1,t+20] 口径一致)
        still = []
        for p in open_pos:
            closes = panel[p["code"]][4]
            j = idx_map[p["code"]].get(d)
            if j is None:
                still.append(p); continue
            exit_px, reason = None, None
            if closes[j] <= p["entry"] * eng.CFG["stop"]:
                exit_px, reason = closes[j], "stop"
            elif j >= p["exit_j"]:
                exit_px, reason = closes[j], "t20"
            if exit_px is not None:
                cash += p["shares"] * exit_px * (1 - FEE)
                closed.append(dict(code=p["code"], entry_date=p["entry_date"], exit_date=d,
                                   ret=p["shares"] * exit_px * (1 - FEE) /
                                       (p["shares"] * p["entry"] * (1 + FEE)) - 1.0,
                                   reason=reason))
            else:
                still.append(p)
        open_pos = still

        # 2) 新开仓(今日=入场日, 买在今日开盘=opens[t+1])
        for e in ev_by_entry.get(d, []):
            if len(open_pos) >= SLOTS: break
            code, t = e["code"], e["t"]
            dts, opens, _, _, closes, _ = panel[code]
            entry = opens[t + 1]
            if not entry or entry <= 0: continue
            equity = cash + sum(pp["shares"] * last_close(panel, pp["code"], idx_map, d)
                                for pp in open_pos)
            shares = int(equity / SLOTS / (entry * (1 + FEE)) / 100) * 100
            if shares <= 0: continue
            cash -= shares * entry * (1 + FEE)
            open_pos.append(dict(code=code, entry=entry, shares=shares,
                                 entry_date=d, exit_j=t + 20))

        eq = cash + sum(pp["shares"] * last_close(panel, pp["code"], idx_map, d)
                        for pp in open_pos)
        eq_curve.append((d, eq))

    eqs = np.asarray([v for _, v in eq_curve])
    mdd = float((eqs / np.maximum.accumulate(eqs) - 1).min())
    rets = np.asarray([c["ret"] for c in closed])
    print(f"[VERIFY] 期末={eqs[-1]:,.0f} ({eqs[-1]/INIT-1:+.2%}) MDD={mdd:.2%} "
          f"笔数={len(closed)} win={(rets>0).mean()*100:.1f}% med={np.median(rets)*100:+.2f}% "
          f"stop占比={(np.asarray([c['reason'] for c in closed])=='stop').mean()*100:.0f}%")
    yr_end = {}
    for d, v in eq_curve: yr_end[d[:4]] = v
    prev = INIT
    for y in sorted(yr_end):
        print(f"  {y}: {yr_end[y]:,.0f} (YoY {yr_end[y]/prev-1:+.1%})")
        prev = yr_end[y]
    gap = eqs[-1] / INIT - 1 - 2.2279
    print(f"  报告对照: 期末322,792(+222.79%) MDD-2.5% win85% → "
          f"{'复现一致' if abs(gap) < 0.05 else f'⚠偏离{gap:+.1%} 需报告差异'}")

if __name__ == "__main__":
    run()
