# -*- coding: utf-8 -*-
r"""mdd_attribution.py — 引擎流组合 MDD 归因诊断【只读研究件】
复用 monthly_top_z2s_portfolio_verify 的模拟逻辑(同参数), 输出:
1) 最大回撤窗口(峰日→谷日→修复日)与深度
2) 谷日持仓明细(浮亏贡献排行)
3) 引擎流75事件年度分布(对照实验流"2024-09/10批20事件"披露)
4) 前5深回撤窗口排行
用法: python tmp/mdd_attribution.py
"""
from __future__ import annotations
import bisect, importlib.util, os, sys
from collections import Counter
import numpy as np

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

_spec = importlib.util.spec_from_file_location(
    "verify", os.path.join(ROOT, "tmp", "monthly_top_z2s_portfolio_verify.py"))
vf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vf)

def last_close(panel, code, idx_map, d):
    dts = panel[code][0]
    i = idx_map[code].get(d)
    if i is None:
        i = bisect.bisect_right(dts, d) - 1
    return panel[code][4][i] if i >= 0 else 0.0

def run():
    panel, events = vf.eng.build_all()
    events = [e for e in events if e["date"] >= vf.eng.SIG_FROM]
    # 年度分布(对照实验流: 报告披露2024-09/10大反攻批=20事件)
    yr = Counter(e["date"][:4] for e in events)
    ym_2024 = Counter(e["date"][:6] for e in events if e["date"][:4] == "2024")
    print(f"[DIST] 引擎流 n={len(events)} 年分布: {dict(sorted(yr.items()))}")
    print(f"       2024月度: {dict(sorted(ym_2024.items()))}  (实验流披露=2024-09/10批20事件,剔后n=44)")

    idx_map = {code: {d: i for i, d in enumerate(p[0])} for code, p in panel.items()}
    cal = sorted({d for p in panel.values() for d in p[0]})
    ev_by_entry = {}
    for e in events:
        dts = panel[e["code"]][0]
        if e["t"] + 21 >= len(dts): continue
        ev_by_entry.setdefault(dts[e["t"] + 1], []).append(e)
    for d in ev_by_entry:
        ev_by_entry[d].sort(key=lambda x: x["code"])

    cash, open_pos, curve = vf.INIT, [], []   # (date, equity, open snapshot)
    for d in cal:
        still = []
        for p in open_pos:
            closes = panel[p["code"]][4]
            j = idx_map[p["code"]].get(d)
            if j is None:
                still.append(p); continue
            if closes[j] <= p["entry"] * vf.eng.CFG["stop"]:
                cash += p["shares"] * closes[j] * (1 - vf.FEE)
            elif j >= p["exit_j"]:
                cash += p["shares"] * closes[j] * (1 - vf.FEE)
            else:
                still.append(p)
        open_pos = still
        for e in ev_by_entry.get(d, []):
            if len(open_pos) >= vf.SLOTS: break
            code, t = e["code"], e["t"]
            dts, opens, _, _, closes, _ = panel[code]
            entry = opens[t + 1]
            if not entry or entry <= 0: continue
            equity = cash + sum(pp["shares"] * last_close(panel, pp["code"], idx_map, d) for pp in open_pos)
            shares = int(equity / vf.SLOTS / (entry * (1 + vf.FEE)) / 100) * 100
            if shares <= 0: continue
            cash -= shares * entry * (1 + vf.FEE)
            open_pos.append(dict(code=code, entry=entry, shares=shares, entry_date=d, exit_j=t + 20))
        eq = cash + sum(pp["shares"] * last_close(panel, pp["code"], idx_map, d) for pp in open_pos)
        curve.append((d, eq, [dict(pp) for pp in open_pos]))

    eqs = np.asarray([v for _, v, _ in curve])
    peak = np.maximum.accumulate(eqs)
    dd = eqs / peak - 1
    # 全部回撤窗口(峰→谷): 取前5深的谷点
    order = np.argsort(dd)[:5]
    seen = set()
    print(f"\n[MDD] 前5深回撤窗口:")
    shown = 0
    for k in order:
        tr_d, tr_v = curve[k][0], eqs[k]
        # 找峰: k之前最后一个 peak==eqs 的点
        pk_i = int(np.where(eqs[:k + 1] == peak[k])[0][-1])
        pk_d = curve[pk_i][0]
        key = (pk_d, tr_d)
        if key in seen: continue
        seen.add(key); shown += 1
        print(f"  {shown}. 峰{pk_d}({peak[k]:,.0f}) → 谷{tr_d}({tr_v:,.0f}) = {dd[k]:.2%}")
        if shown == 1:
            # 谷日持仓明细
            print(f"     谷日持仓({len(curve[k][2])}只):")
            rows = []
            for pp in curve[k][2]:
                px = last_close(panel, pp["code"], idx_map, tr_d)
                pnl = pp["shares"] * (px * (1 - 0.003) - pp["entry"] * (1 + 0.003))
                rows.append((pnl, pp))
            for pnl, pp in sorted(rows):
                from stock_name_lookup import get_name
                print(f"       {pp['code']} {get_name(pp['code'])} 入{pp['entry_date']}@{pp['entry']:.2f} "
                      f"现{px:.2f} 浮盈亏{pnl:+,.0f}")
            if not rows: print("       (空仓)")
    # 回撤>3%的谷点年份分布
    deep_years = Counter(curve[k][0][:4] for k in range(len(dd)) if dd[k] < -0.03)
    print(f"\n[MDD] 回撤>3%谷点年份分布: {dict(sorted(deep_years.items()))}")

if __name__ == "__main__":
    run()
