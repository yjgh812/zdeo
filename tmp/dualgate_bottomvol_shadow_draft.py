# -*- coding: utf-8 -*-
r"""dualgate_bottomvol_shadow.py — 双票×底区爆量前向影子引擎【DRAFT·待主人批准后转正】
证据链: reports/dualgate_bottomvol_20261003.md + data/PREREG_DUALGATE_BOTTOMVOL_DRAFT_20261003.json
规则: 市场门(erp_pct_5y≥80∧低区占比≥60, erp_low_gate_daily同款) × 个股底区爆量
(月位PIT≤30∧量≥2×VMA20∧涨≥3%∧去重5日), 次开入场T20。
判据(草案,LOCKED时以prereg为准): 前向≥30事件或12个月, 无止损med≥+2%∧win≥55%维持。
结算双口径: fwd20(无止损,主判据)+fwd20_stop(-8%收盘止损,呈报不判FAIL)。
用法: --fingerprint / --backfill YYYYMMDD / --scan[--date] / --settle / --report
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys
from collections import defaultdict
import importlib.util
import numpy as np

ROOT = r"D:\zcodesj"
LEDGER = os.path.join(ROOT, "data", "dualgate_bottomvol_ledger.jsonl")
SIG_FROM = "20160101"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

CFG = dict(erp_thr=80, low_share_thr=60, low_pos_thr=40, mon_pos_thr=30,
           vol_mult=2.0, chg_min=0.03, dedup=5, hold=20, stop=0.92,
           mon_anchor="daily_close_running36_v2",
           gate_src="erp_low_gate_daily_v1", universe="qfq_allA_ex_st_kcb_bj")

def fingerprint(): return hashlib.sha256(json.dumps(CFG, sort_keys=True).encode()).hexdigest()[:16]

def _mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

import sqlite3
_QFQ = r"file:D:/zcodesj/data/dragon_quant_qfq.db?mode=ro"

def load_panel(fetch_from="20120101"):
    """自建panel加载(10/3解耦: 原依赖月顶区引擎含END=20260930硬顶,10/8后scan会停在旧日期;
    且宪法§5禁依赖已证伪档案件)。无上限=永远取到库内最新。"""
    con = sqlite3.connect(_QFQ, uri=True)
    rows = con.execute("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
        "WHERE date>=? AND (substr(code,1,1) IN ('0','3','6')) ORDER BY code, date",
        (fetch_from,)).fetchall()
    con.close()
    panel = {}
    for code, d, o, h, low, c, v in rows:
        if code[:3] in ("688","689") or code[:1] in ("4","8"): continue
        p = panel.setdefault(code, ([],[],[],[],[],[]))
        p[0].append(str(d)); p[1].append(o); p[2].append(h); p[3].append(low); p[4].append(c); p[5].append(v)
    return panel

def build_all():
    g = _mod("gate", os.path.join(ROOT, "erp_low_gate_daily.py"))
    from stock_name_lookup import get_name
    # 市场门亮日(erp int日期已str规范化于load_erp)
    erp = g.load_erp()
    erp_by_d = {r[0]: r[3] for r in erp if r[3] is not None}
    share = g.low_share_series()
    lit = {d for d, s in share.items()
           if d in erp_by_d and erp_by_d[d] >= CFG["erp_thr"] and s >= CFG["low_share_thr"]}
    panel = load_panel()
    st = {c for c in panel if "ST" in (get_name(c) or "").upper() or "退" in (get_name(c) or "")}
    events = []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 300 or code in st: continue
        c = np.asarray(closes, float); o = np.asarray(opens, float); v = np.asarray(vols, float)
        prev_c = np.concatenate([[np.nan], c[:-1]]); chg = c/prev_c-1
        def ma(x, w):
            out = np.full(n, np.nan)
            if n >= w:
                cs = np.cumsum(np.insert(x,0,0.0)); out[w-1:] = (cs[w:]-cs[:-w])/w
            return out
        vma20 = ma(v, 20)
        completed, cur_ym, cur_last = [], None, None
        pos_d = {}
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
        for i in range(260, n-1):
            if dates[i] < SIG_FROM: continue
            if not (vma20[i] > 0 and v[i] >= CFG["vol_mult"]*vma20[i] and chg[i] >= CFG["chg_min"]): continue
            if i - last < CFG["dedup"]: continue
            p = pos_d.get(i)
            if p is None or p > CFG["mon_pos_thr"]: continue
            if not o[i+1] or o[i+1] <= 0: continue
            last = i   # 去重对全部爆量日推进(与侦察口径一致), 仅亮日入账
            if dates[i] in lit:
                events.append(dict(code=code, date=dates[i], t=i, mon_pos=round(p, 1)))
    return panel, events, lit

def _load():
    if not os.path.exists(LEDGER): return []
    with open(LEDGER, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def _save(rows):
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    os.replace(tmp, LEDGER)

def cmd_backfill(from_date):
    _, events, _ = build_all()
    ev = [e for e in events if e["date"] >= from_date]
    rows = _load()
    merged = {r["date"]+r["code"]: r for r in rows if r.get("warmup") and r["date"] >= from_date}
    keep = [r for r in rows if not r.get("warmup")]
    for e in ev:
        merged.setdefault(e["date"]+e["code"], dict(
            date=e["date"], code=e["code"], t=e["t"], mon_pos=e["mon_pos"], warmup=1,
            fwd20=None, fwd20_stop=None, stopped=None, engine="dualgate_bottomvol", fp=fingerprint()))
    _save(list(merged.values()) + keep)
    print(f"[DG-BACKFILL] {from_date} 起 {len(ev)} 事件(warmup=1) 总={len(list(merged.values())+keep)}")

def cmd_scan(target=None, warmup=False):
    panel, events, lit = build_all()
    # 🔴scan默认目标=qfq最新交易日(10/3修复: 原默认最大事件日期=历史亮灯日,
    # 门灭期会把该日backfill的warmup行重登为前向样本污染J判据,实弹复现54条)
    if target:
        td = target
    else:
        td = max((p[0][-1] for p in panel.values() if p[0]), default="0")
    td_events = [e for e in events if e["date"] == td]
    rows = [r for r in _load() if not (r["date"] == td and not r.get("warmup"))]
    for e in td_events:
        rows.append(dict(date=e["date"], code=e["code"], t=e["t"], mon_pos=e["mon_pos"],
                         warmup=1 if warmup else 0, fwd20=None, fwd20_stop=None, stopped=None,
                         engine="dualgate_bottomvol", fp=fingerprint()))
    _save(rows)
    # 心跳: 数据新鲜度+门状态(防静默断链, 10/1 LU教训)
    qfq_max = td
    erp_max = max((r[0] for r in _mod("gate", os.path.join(ROOT, "erp_low_gate_daily.py")).load_erp()), default="0")
    gate_on = td in lit
    print(f"[DG-SCAN] qfq最新={qfq_max} erp最新={erp_max} 门={'亮' if gate_on else '灭'} "
          f"当日事件={len(td_events)} (台账={len(rows)}, 前向={sum(1 for r in rows if not r.get('warmup'))}, "
          f"fp={fingerprint()}) [门灭日=0事件属正常; qfq/erp日期悬殊>2交易日=数据链断须查]")

def cmd_settle():
    panel, _, _ = build_all()
    rows = _load(); changed = 0
    for r in rows:
        if r.get("fwd20") is not None: continue
        dts, o, _, _, c, _ = panel.get(r["code"], ([],[],[],[],[],[]))
        if not dts or r["t"] >= len(dts) or dts[r["t"]] != r["date"]: continue
        t, n = r["t"], len(dts)
        if t+21 >= n: continue
        entry = o[t+1]
        if not entry or entry <= 0: continue
        ex = None
        for j in range(t+1, t+21):
            if c[j] <= entry*CFG["stop"]: ex = c[j]; r["stopped"] = True; break
        r["fwd20_stop"] = round((ex if ex is not None else c[t+20])/entry-1.0, 5)
        if "stopped" not in r: r["stopped"] = False
        r["fwd20"] = round(c[t+20]/entry-1.0, 5)
        changed += 1
    _save(rows)
    print(f"[DG-SETTLE] 回填 {changed} (总 {len(rows)})")

def cmd_report():
    rows = _load()
    fwd = [r for r in rows if not r.get("warmup")]
    print(f"[DG-REPORT] 台账={len(rows)} 前向={len(fwd)} (fp={fingerprint()})")
    pool = fwd if fwd else rows
    vals = [r["fwd20"] for r in pool if r.get("fwd20") is not None]
    if vals:
        a = np.asarray(vals)
        sv = np.asarray([r["fwd20_stop"] for r in pool if r.get("fwd20_stop") is not None])
        j1 = np.median(a)*100 >= 2; j2 = (a>0).mean()*100 >= 55
        print(f"  主口径(无止损): n={len(a)} mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% win={(a>0).mean()*100:.1f}%")
        print(f"    J1_med≥2%={'PASS' if j1 else 'FAIL'} J2_win≥55%={'PASS' if j2 else 'FAIL'} (正式须前向≥30事件)")
        if len(sv):
            print(f"  止损口径(呈报不判FAIL): med={np.median(sv)*100:+.2f}% win={(sv>0).mean()*100:.1f}% stop率={sum(1 for r in pool if r.get('stopped'))/len(pool)*100:.0f}%")
    else:
        print("  无已结算事件")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fingerprint", action="store_true")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--date", default="")
    ap.add_argument("--settle", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--backfill", default="")
    a = ap.parse_args()
    if a.fingerprint: print(fingerprint())
    elif a.backfill: cmd_backfill(a.backfill)
    elif a.scan: cmd_scan(a.date or None)
    elif a.settle: cmd_settle()
    elif a.report: cmd_report()
    else: print(__doc__)
