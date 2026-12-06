# -*- coding: utf-8 -*-
r"""double_gate_x_bottom_explosion.py — 双票×底区爆量合取侦察【侦察级,零交易权】
假设: 市场层双票亮(ERP分位≥80∧低区占比≥60, f60+9.08%存活发现) × 个股层底区爆量
(月位PIT≤30 ∧ 量≥2×VMA20 ∧ 涨≥3%, PIT侦察唯一正层 mean+2.44%/win50%尾部驱动)
→ 合取是否把底区爆量从"尾部驱动不可交易"提升为可交易(中位转正/win≥55%)?
两臂对照: 双票亮日内事件 vs 非亮日事件(同一定义); 另报"亮灯区间内"放宽口径。
口径: fwd20=次开→t+20收盘(qfq), 2016-2026, 去重5日/股(事件定义内)。
用法: python tmp/double_gate_x_bottom_explosion.py
"""
from __future__ import annotations
import importlib.util, os, sys
import numpy as np

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def run():
    g = _load("gate", os.path.join(ROOT, "erp_low_gate_daily.py"))
    eng = _load("eng", os.path.join(ROOT, "tmp", "monthly_top_z2s_shadow_draft.py"))

    # ① 市场层: 双票亮日集合 + 亮灯区间(7日聚合, 与gate reader同构)
    erp = g.load_erp()   # [(date, index_close, erp, erp_pct_5y), ...]
    erp_by_d = {r[0]: r[3] for r in erp if r[3] is not None}
    share = g.low_share_series()
    lit = {d for d, s in share.items() if d in erp_by_d and erp_by_d[d] >= g.ERP_THR and s >= g.LOW_THR}
    segs = []
    for d in sorted(lit):
        if segs and int(d) <= int(segs[-1][1]) + 7:
            segs[-1][1] = max(segs[-1][1], d)
        else:
            segs.append([d, d])
    in_win = set()
    for a, b in segs:
        for d in share:
            if a <= d <= b: in_win.add(d)
    print(f"[GATE] 双票亮日={len(lit)} 区间内日={len(in_win)} (区间{len(segs)}个)")

    # ② 个股层: 底区爆量事件(与 pit_monthly_pos_recon 同款PIT月位)
    panel, _ = eng.build_all()
    FROM = "20160101"
    ev_lit, ev_win, ev_dark = [], [], []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 300: continue
        c = np.asarray(closes, float); o = np.asarray(opens, float); v = np.asarray(vols, float)
        prev_c = np.concatenate([[np.nan], c[:-1]]); chg = c/prev_c-1
        def ma(x, w):
            out = np.full(n, np.nan)
            if n >= w:
                cs = np.cumsum(np.insert(x,0,0.0)); out[w-1:] = (cs[w:]-cs[:-w])/w
            return out
        vma20 = ma(v,20)
        completed, cur_ym, cur_last, pos_d = [], None, None, {}
        for i in range(n):
            ym = dates[i][:6]
            if ym != cur_ym:
                if cur_ym is not None:
                    completed.append(cur_last)
                    if len(completed) > 400: completed = completed[-36:]
                cur_ym, cur_last = ym, c[i]
            else:
                cur_last = c[i]
            if len(completed) >= 35:
                w = completed[-35:] + [c[i]]
                lo, hi = min(w), max(w)
                if hi > lo: pos_d[i] = (c[i]-lo)/(hi-lo)*100
        last = -99
        for i in range(260, n-21):
            if dates[i] < FROM: continue
            if not (vma20[i] > 0 and v[i] >= 2.0*vma20[i] and chg[i] >= 0.03): continue
            if i - last < 5: continue
            p = pos_d.get(i)
            if p is None or p > 30: continue
            if not o[i+1] or o[i+1] <= 0: continue
            fwd = c[i+20]/o[i+1]-1
            last = i
            if dates[i] in lit: ev_lit.append(fwd)
            elif dates[i] in in_win: ev_win.append(fwd)
            else: ev_dark.append(fwd)

    def rep(name, vals):
        a = np.asarray(list(vals)) if len(list(vals)) else np.array([])
        if len(a) == 0: print(f"  {name}: n=0"); return
        print(f"  {name}: n={len(a)} mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% win={(a>0).mean()*100:.1f}%")
    print(f"\n[RESULT] 底区爆量(PIT月位≤30) 按市场双票状态分层:")
    rep("双票亮日", ev_lit)
    rep("亮灯区间内(非亮日)", ev_win)
    rep("区间外(其余全部)", ev_dark)
    tot = np.asarray(ev_lit + ev_win + ev_dark)
    rep("全体(对照PIT侦察≈+2.44%/50%)", tot)
    lit_a, dark_a = np.asarray(ev_lit), np.asarray(ev_dark)
    if len(lit_a) >= 30:
        gap = np.median(lit_a) - np.median(dark_a) if len(dark_a) else 0
        ok = np.median(lit_a) > 0 and (lit_a > 0).mean() >= 0.55
        print(f"  判读: 亮日med-暗日med={gap*100:+.2f}pp → {'合取提升成立→prereg候选' if ok else '无提升→归档'}")
    else:
        print(f"  判读: 亮日样本不足({len(lit_a)}<30), 侦察级观察")

if __name__ == "__main__":
    run()
