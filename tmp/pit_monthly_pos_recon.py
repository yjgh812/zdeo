# -*- coding: utf-8 -*-
r"""pit_monthly_pos_recon.py — 月线位置分层框架 PIT 侦察【立项侦察级,零交易权】
背景: 月顶区Z2s因月线门前视证伪(falsified#72)。本侦察按证伪档案复活条款,
用PIT干净口径(当日收盘锚+35已完成月末+运行月, 与stock_dossier逐位一致)重问框架问题:
「月线位置是否分层重构爆量信号的含义」(旧口径称月底区爆量-4.06%逃命/月顶区+4.54%主升,已随污染流作废)。
事件: big = 量≥2×VMA20 ∧ 当日涨≥3% (引擎同款日线条件, PIT天然)。
结果: fwd20 = 次日开盘→第20日收盘 (与旧发现口径一致, 无止损)。
分层: 月位PIT pos≤30底区 / ≥85顶区 / 其余中位。
判读(侦察级): 三层中位/均值出现旧称的对称结构(底区显著差于顶区≥5pp且顶区中位>0)→框架存活可走grilling;
否则框架证伪扩展, 全线归档。
用法: python tmp/pit_monthly_pos_recon.py
"""
from __future__ import annotations
import importlib.util, os, sys
from collections import Counter
import numpy as np

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

spec = importlib.util.spec_from_file_location(
    "eng", os.path.join(ROOT, "tmp", "monthly_top_z2s_shadow_draft.py"))
eng = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eng)

FROM, END = "20160101", "20260930"

def run():
    from stock_name_lookup import get_name
    panel, _ = eng.build_all()  # 复用同一加载/ST过滤
    tiers = {"底区(pos≤30)": [], "中位": [], "顶区(pos≥85)": []}
    yr_tier = {"底区(pos≤30)": Counter(), "中位": Counter(), "顶区(pos≥85)": Counter()}
    n_ev = 0
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        # 日期窗过滤
        idx = [i for i, d in enumerate(dates) if FROM <= d <= END]
        if len(idx) < 260: continue
        n = len(dates)
        c = np.asarray(closes, float); v = np.asarray(vols, float)
        o = np.asarray(opens, float)
        prev_c = np.concatenate([[np.nan], c[:-1]]); chg = c/prev_c-1
        def ma(x, win):
            out = np.full(n, np.nan)
            if n >= win:
                cs = np.cumsum(np.insert(x,0,0.0)); out[win-1:] = (cs[win:]-cs[:-win])/win
            return out
        vma20 = ma(v,20)
        # PIT 月位(逐日增量, 与引擎v2同款)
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
        # 爆量事件(去重5日)
        last = -99
        for i in idx:
            if i < 260 or i+21 >= n: continue
            if not (vma20[i] > 0 and v[i] >= 2.0*vma20[i] and chg[i] >= 0.03): continue
            if i - last < 5: continue
            last = i
            p = pos_d.get(i)
            if p is None: continue
            if not o[i+1] or o[i+1] <= 0: continue
            fwd = c[i+20]/o[i+1] - 1.0
            tier = "底区(pos≤30)" if p <= 30 else ("顶区(pos≥85)" if p >= 85 else "中位")
            tiers[tier].append(fwd)
            yr_tier[tier][dates[i][:4]] += 1
            n_ev += 1
    print(f"[RECON] PIT月位×爆量 事件={n_ev} (2016-2026, fwd20次开→20日收, 无止损)")
    for t, vals in tiers.items():
        if not vals:
            print(f"  {t}: n=0"); continue
        a = np.asarray(vals)
        print(f"  {t}: n={len(a)} mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% "
              f"win={(a>0).mean()*100:.1f}%")
    for t in ("底区(pos≤30)", "顶区(pos≥85)"):
        print(f"  {t} 年分布top: {dict(sorted(yr_tier[t].items(), key=lambda x:-x[1])[:5])}")
    b, top = np.asarray(tiers["底区(pos≤30)"]), np.asarray(tiers["顶区(pos≥85)"])
    if len(b) > 100 and len(top) > 100:
        gap = np.median(top) - np.median(b)
        sym = gap * 100 >= 5 and np.median(top) > 0
        print(f"  判读: 顶-底中位差={gap*100:+.2f}pp 顶区中位={np.median(top)*100:+.2f}% → "
              f"{'对称结构存活→可走grilling' if sym else '对称结构不成立→框架证伪扩展,归档'}")
    else:
        print("  判读: 样本不足(<100/层), 不出结论")

if __name__ == "__main__":
    run()
