# -*- coding: utf-8 -*-
r"""pit_variant_diag.py — PIT修正后两核验【只读诊断】
A) 引擎daily_pos vs stock_dossier实时口径交叉验证(实现正确性)
B) 变体B: 仅月末交易日可为信号日, 月末收盘锚36月末窗(PIT合法)回测统计
用法: python tmp/pit_variant_diag.py
"""
from __future__ import annotations
import importlib.util, os, sys
import numpy as np

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

spec = importlib.util.spec_from_file_location(
    "eng", os.path.join(ROOT, "tmp", "monthly_top_z2s_shadow_draft.py"))
eng = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eng)

def part_a():
    panel, _ = eng.build_all()
    # 引擎内 daily_pos 不导出——重算一份同逻辑(独立验证实现)
    for code in ("300622", "603010"):
        dates, opens, highs, lows, closes, vols = panel[code]
        completed, cur_ym, cur_last, d_ = [], None, None, {}
        for i, d in enumerate(dates):
            ym = d[:6]
            if ym != cur_ym:
                if cur_ym is not None:
                    completed.append(cur_last)
                    if len(completed) > 400: completed = completed[-36:]
                cur_ym, cur_last = ym, closes[i]
            else:
                cur_last = closes[i]
            if len(completed) >= 35:
                w = completed[-35:] + [closes[i]]
                lo, hi = min(w), max(w)
                if hi > lo: d_[d] = (closes[i]-lo)/(hi-lo)*100
        last_d = dates[-1]
        from stock_name_lookup import get_name
        print(f"[A] {code} {get_name(code)} 最新日{last_d} 引擎口径pos36={d_.get(last_d, float('nan')):.1f}")
        # dossier 同口径独立重算
        out = {}
        for d, c in zip(dates, closes): out[d[:6]] = c
        vals = [out[k] for k in sorted(out)][-36:]
        lo, hi = min(vals), max(vals)
        pos36 = (closes[-1]-lo)/(hi-lo)*100 if hi > lo else float("nan")
        print(f"    dossier口径(36月末窗含运行月+当日收盘锚)={pos36:.1f}  "
              f"{'一致' if abs(pos36-d_.get(last_d,0)) < 1e-6 else '⚠不一致'}")

def part_b():
    """变体B: 仅月末交易日为信号日; 锚=该日收盘=月末收盘; 窗=36个月末收盘(含当月)。PIT合法。"""
    from stock_name_lookup import get_name
    panel, _ = eng.build_all()  # 顺带得到panel; 事件流另行计算
    events = []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 260: continue
        # ST过滤
        nm = get_name(code) or ""
        if "ST" in nm.upper() or "退" in nm: continue
        c = np.asarray(closes, float); v = np.asarray(vols, float)
        low_ = np.asarray(lows, float)
        prev_c = np.concatenate([[np.nan], c[:-1]]); chg = c/prev_c-1
        def ma(x, win):
            out = np.full(len(x), np.nan)
            if len(x) >= win:
                cs = np.cumsum(np.insert(x,0,0.0)); out[win-1:] = (cs[win:]-cs[:-win])/win
            return out
        ma10, ma20, ma60 = ma(c,10), ma(c,20), ma(c,60)
        ma20_prev5 = np.full(n, np.nan); ma20_prev5[5:] = ma20[:-5]
        vma5, vma20, v250 = ma(v,5), ma(v,20), ma(v,250)
        sw = np.lib.stride_tricks.sliding_window_view(c, 250)
        pos250 = np.concatenate([np.full(249,np.nan),(sw[:,-1]-sw.min(axis=1))/(sw.max(axis=1)-sw.min(axis=1))*100])
        low250 = np.concatenate([np.full(249,np.nan), sw.min(axis=1)])
        big = (vma20>0)&(v>=2.0*vma20)&(chg>=0.03)
        big60 = np.convolve(big.astype(np.int8), np.ones(60,dtype=np.int8),mode="full")[:n]>0
        dd60 = np.full(n, np.nan)
        sw60 = np.lib.stride_tricks.sliding_window_view(c, 60)
        dd60[59:] = (sw60.max(axis=1)-sw60.min(axis=1))/sw60.max(axis=1)
        pre_sh = np.full(n, np.nan); okv = v250>0
        pre_sh[okv] = vma20[okv]/v250[okv]
        startup = big & (dd60>=0.25) & (pre_sh<=0.95)
        startup40 = np.convolve(startup.astype(np.int8), np.ones(40,dtype=np.int8),mode="full")[:n]>0
        pop = (pos250<=50)&(c>ma20)&(ma20>ma60)&(c/low250-1<=0.35)&big60&(c<=30)
        pop_strict = pop & startup40
        # 月末交易日: 下一日跨月
        is_month_end = np.zeros(n, dtype=bool)
        for i in range(n-1):
            if dates[i][:6] != dates[i+1][:6]: is_month_end[i] = True
        # 36月末窗pos(含当月, 锚=当日收盘=月末收盘)
        out = {}
        for d, cc in zip(dates, closes): out[d[:6]] = cc
        yms = sorted(out); cs_m = [out[y] for y in yms]
        mon_pos = {}
        for i in range(35, len(yms)):
            w = cs_m[i-35:i+1]; hi, lo = max(w), min(w)
            mon_pos[yms[i]] = (cs_m[i]-lo)/(hi-lo)*100 if hi > lo else 50.0
        last = -99
        for t in range(260, n):
            if not (eng.SIG_FROM <= dates[t] <= eng.END): continue
            if not is_month_end[t]: continue
            mp = mon_pos.get(dates[t][:6])
            if (pop_strict[t] and not np.isnan(ma10[t]) and low_[t]<=ma10[t]<=c[t] and ma20[t]>ma20_prev5[t]
                    and not np.isnan(vma5[t]) and v[t]<vma5[t] and t-last>=eng.CFG["dedup"]
                    and mp is not None and mp >= eng.CFG["mon_pos_thr"]):
                last = t
                events.append(dict(code=code, date=dates[t], t=t))
    # 结算: 次开入场, T20或-8%止损
    from collections import Counter
    vals, rows = [], []
    for e in events:
        dts, opens, highs, lows, closes, vols = panel[e["code"]]
        t, n = e["t"], len(dts)
        if t+21 >= n: continue
        entry = opens[t+1]
        if not entry or entry <= 0: continue
        c = closes
        ex = None
        for j in range(t+1, t+21):
            if c[j] <= entry*eng.CFG["stop"]: ex = c[j]; break
        ex = ex if ex is not None else c[t+20]
        vals.append(ex/entry-1.0)
        rows.append((e["date"], e["code"]))
    a = np.asarray(vals)
    print(f"\n[B] 变体B(仅月末交易日信号, PIT合法): 事件={len(events)} 可结算={len(a)}")
    if len(a):
        print(f"    mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% win={(a>0).mean()*100:.1f}% "
              f"stop率={(a<= -0.08).mean()*100:.0f}%")
        print(f"    年分布: {dict(sorted(Counter(d[:4] for d,_ in rows).items()))}")
        print(f"    J1_med≥8%={'PASS' if np.median(a)*100>=8 else 'FAIL'} "
              f"J2_win≥70%={'PASS' if (a>0).mean()*100>=70 else 'FAIL'}")

if __name__ == "__main__":
    part_a()
    part_b()
