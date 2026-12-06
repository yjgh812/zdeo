# -*- coding: utf-8 -*-
r"""monthly_top_z2s_shadow.py — 月顶区 Z2s 前向影子引擎【DRAFT·待 PD-029 批准后转正】
证据链: reports/monthly_top_z2s_20261002.md + monthly_top_z2s_deep_20261002.md
判据(PD-029): 前向≥30事件或12个月, 事件级med≥+8%∧win≥70%维持; FAIL归档。
用法: --fingerprint / --scan[--date] / --settle / --report / --backfill YYYYMMDD
"""
from __future__ import annotations
import argparse, hashlib, json, os, sqlite3, sys
from collections import defaultdict
import numpy as np

ROOT = r"D:\zcodesj"
QFQ_DB = r"file:D:/zcodesj/data/dragon_quant_qfq.db?mode=ro"
LEDGER = os.path.join(ROOT, "data", "monthly_top_z2s_ledger.jsonl")
FETCH_FROM, SIG_FROM, END = "20120601", "20160101", "20260930"
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

CFG = dict(mon_pos_thr=85, mon_win=36, stop=0.92, hold=20, fee=0.003, dedup=5,
           st_filter="name_ST_or_退",
           # 10/3 v2: 月线门锚点修正——旧版用「当月月末收盘」在回测中构成前视
           # (月中信号取未来月末收盘), 对齐 stock_dossier.py 实时口径:
           # 锚=信号日当日收盘, 窗=35个已完成月末收盘+当前运行月运行收盘(=当日收盘)
           mon_anchor="daily_close_running36_v2")

def fingerprint(): return hashlib.sha256(json.dumps(CFG, sort_keys=True).encode()).hexdigest()[:16]

def load_panel():
    con = sqlite3.connect(QFQ_DB, uri=True)
    rows = con.execute("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
        "WHERE date>=? AND date<=? AND (substr(code,1,1) IN ('0','3','6')) ORDER BY code, date",
        (FETCH_FROM, END)).fetchall()
    con.close()
    panel = {}
    for code, d, o, h, low, c, v in rows:
        if code[:3] in ("688","689") or code[:1] in ("4","8"): continue
        p = panel.setdefault(code, ([],[],[],[],[],[]))
        p[0].append(d); p[1].append(o); p[2].append(h); p[3].append(low); p[4].append(c); p[5].append(v)
    return panel

def ma(x, win):
    out = np.full(len(x), np.nan)
    if len(x) >= win:
        cs = np.cumsum(np.insert(np.asarray(x,float),0,0.0)); out[win-1:] = (cs[win:]-cs[:-win])/win
    return out

def build_all():
    from stock_name_lookup import get_name
    panel = load_panel()
    st = {c for c in panel if "ST" in (get_name(c) or "").upper() or "退" in (get_name(c) or "")}
    # 月线36月位置 v2(PIT, 对齐 stock_dossier.py): 按日增量维护
    # 已完成月末收盘序列; 信号日 pos = (当日收盘-lo)/(hi-lo)*100,
    # 窗 = 最近35个已完成月末收盘 + 当日收盘(当前运行月的运行值)
    daily_pos = {}
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        completed = []          # 已完成月的月末收盘(时间序)
        cur_ym, cur_last = None, None
        d_ = {}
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
                w = completed[-35:] + [closes[i]]     # 36值窗(含当前运行月)
                lo, hi = min(w), max(w)
                if hi > lo:
                    d_[d] = (closes[i]-lo)/(hi-lo)*100
        daily_pos[code] = d_
    events = []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 260 or code in st: continue
        low_ = np.asarray(lows, float); c = np.asarray(closes, float); v = np.asarray(vols, float)
        prev_c = np.concatenate([[np.nan], c[:-1]]); chg = c/prev_c-1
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
        last_su = np.full(n, -1)
        for i in range(n):
            last_su[i] = i if startup[i] else (last_su[i-1] if i>0 else -1)
        startup40 = np.convolve(startup.astype(np.int8), np.ones(40,dtype=np.int8),mode="full")[:n]>0
        pop = (pos250<=50)&(c>ma20)&(ma20>ma60)&(c/low250-1<=0.35)&big60&(c<=30)
        pop_strict = pop & startup40
        last = -99
        for t in range(260, n):
            if not (SIG_FROM <= dates[t] <= END): continue
            ma20_up = ma20[t]>ma20_prev5[t]
            mp = daily_pos.get(code, {}).get(dates[t])
            if (pop_strict[t] and not np.isnan(ma10[t]) and low_[t]<=ma10[t]<=c[t] and ma20_up
                    and not np.isnan(vma5[t]) and v[t]<vma5[t] and t-last>=5
                    and mp is not None and mp >= CFG["mon_pos_thr"]):
                last = t
                events.append(dict(code=code, date=dates[t], t=t, mon_pos=round(mp,1),
                                   fresh=bool(0 <= t-last_su[t] <= 5) if last_su[t]>=0 else False))
    return panel, events

def _load():
    if not os.path.exists(LEDGER): return []
    with open(LEDGER, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def _save(rows):
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False, separators=(",",":")) + "\n")
    os.replace(tmp, LEDGER)

def cmd_scan(target=None, warmup=False):
    _, events = build_all()
    td = target or (max(e["date"] for e in events) if events else "0")
    rows = [r for r in _load() if r["date"] != td]
    for e in events:
        if e["date"] != td: continue
        rows.append(dict(date=e["date"], code=e["code"], t=e["t"], mon_pos=e["mon_pos"],
                         fresh=e["fresh"], warmup=1 if warmup else 0,
                         fwd20=None, stopped=None, engine="mtop_z2s", fp=fingerprint()))
    _save(rows)
    print(f"[MTOP-SCAN] {td} 事件={sum(1 for r in rows if r['date']==td)} (台账={len(rows)}, fp={fingerprint()})")
    return 0

def cmd_settle():
    panel, _ = build_all()
    rows = _load(); changed = 0
    for r in rows:
        if r.get("fwd20") is not None: continue
        dts, opens, highs, lows, closes, vols = panel.get(r["code"], ([],[],[],[],[],[]))
        if not dts or dts[r["t"]] != r["date"]: continue
        t, n = r["t"], len(dts)
        if t+21 >= n: continue
        entry = opens[t+1]
        if not entry or entry <= 0: continue
        ex = None
        mfe = -1.0; dd_from_peak = 0.0; peak_px = entry
        for j in range(t+1, t+21):
            px = closes[j]
            mfe = max(mfe, px/entry-1.0)
            if px >= peak_px: peak_px = px
            else: dd_from_peak = min(dd_from_peak, px/peak_px-1.0)
            if px <= entry*CFG["stop"]: ex = px; break
        ex = ex if ex is not None else closes[t+20]
        r["fwd20"] = round(ex/entry-1.0, 5)
        r["stopped"] = bool(ex <= entry*CFG["stop"])
        # 收盘口径浮盈回撤轨迹(10/3加: T20不锁浮盈的MDD归因=博士眼镜+153%回吐;
        # 前向攒样本后另行裁决是否加锁定规则, 本字段不入J1/J2判据)
        r["mfe_close"] = round(mfe, 5)
        r["max_dd_from_peak_close"] = round(dd_from_peak, 5)
        changed += 1
    _save(rows)
    print(f"[MTOP-SETTLE] 回填 {changed} (总 {len(rows)})")
    return 0

def cmd_report():
    rows = _load()
    fwd = [r for r in rows if not r.get("warmup")]
    print(f"[MTOP-REPORT] 台账={len(rows)} 前向={len(fwd)} (fp={fingerprint()})")
    if not fwd: fwd = rows
    vals = [r["fwd20"] for r in fwd if r.get("fwd20") is not None]
    if vals:
        a = np.asarray(vals)
        j1 = np.median(a)*100 >= 8; j2 = (a>0).mean()*100 >= 70
        print(f"  n={len(a)} mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% win={(a>0).mean()*100:.1f}%")
        print(f"  J1_med≥8%={'PASS' if j1 else 'FAIL'} J2_win≥70%={'PASS' if j2 else 'FAIL'} (正式须前向≥30事件)")
    else: print("  无已结算事件")
    return 0

def cmd_backfill(from_date):
    _, events = build_all()
    ev = [e for e in events if e["date"] >= from_date]
    rows = _load()
    merged = {r["date"]+r["code"]: r for r in rows if r.get("warmup") and r["date"] >= from_date}
    keep = [r for r in rows if not r.get("warmup")]
    for e in ev:
        key = e["date"]+e["code"]
        if key not in merged:
            merged[key] = dict(date=e["date"], code=e["code"], t=e["t"], mon_pos=e["mon_pos"],
                               fresh=e["fresh"], warmup=1, fwd20=None, stopped=None,
                               engine="mtop_z2s", fp=fingerprint())
    _save(list(merged.values()) + keep)
    print(f"[MTOP-BACKFILL] {from_date} 起 {len(ev)} 事件(warmup=1) 总={len(list(merged.values())+keep)}")
    return 0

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
    elif a.scan: cmd_scan(a.date or None, warmup=False)
    elif a.settle: cmd_settle()
    elif a.report: cmd_report()
    else: print(__doc__)
