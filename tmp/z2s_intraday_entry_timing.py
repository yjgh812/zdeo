# -*- coding: utf-8 -*-
r"""z2s_intraday_entry_timing.py — Z2s strict 信号股日内执行时点验证【侦察级,零交易权】
问题: 信号日收盘确认后,次日盘中何时执行最优(9:35/10:30/14:00/尾盘)? T1只测过日粒度(即时>次开>次收)。
事件: data/bs_zone_event_study_20260929.json z2s_strict_events, 取20260107起(vipdoc分钟窗内)且t+20在窗内。
数据: vipdoc fzline lc5(5分钟,不复权) + lday .day(日收盘); arm间共用同一退出价→arm比较不受复权影响。
口径: 退出=事件日t+20个交易日收盘(canonical settle同构); 各arm入场=次日日内5分钟bar收盘; 另测当日open臂。
用法: python tmp/z2s_intraday_entry_timing.py
"""
from __future__ import annotations
import json, os, struct, sys
import numpy as np

sys.path.insert(0, r"D:\zcodesj")
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

VIP = r"D:\anzhuang\tdx\vipdoc"
REC5 = struct.Struct("<HH5fII")           # lc5同lc1: 32B
RECD = struct.Struct("<IIIIIfII")         # .day: date,open,high,low,close(int分),amount,vol,resv

def dec(d16):
    y = d16 // 2048 + 2004; rem = d16 % 2048
    m, d = rem // 100, rem % 100
    return (y, m, d) if 1 <= m <= 12 and 1 <= d <= 31 else None

def calendar():
    raw = open(os.path.join(VIP, "sh", "minline", "sh000001.lc1"), "rb").read()
    days = sorted({dec(REC5.unpack_from(raw, off)[0]) for off in range(0, len(raw)-31, 32)})
    days = [d for d in days if d]
    key = ["%04d%02d%02d" % d for d in days]
    return days, key

def load_lc5_day(code, mkt, ymd):
    p = os.path.join(VIP, mkt, "fzline", f"{mkt}{code}.lc5")
    if not os.path.exists(p): return None
    raw = open(p, "rb").read()
    out = {}
    for off in range(0, len(raw)-31, 32):
        d16, t16, o, h, l, c, a, v, _ = REC5.unpack_from(raw, off)
        dd = dec(d16)
        if dd and c > 0:
            k = "%04d%02d%02d" % dd
            if k == ymd:
                out[t16] = (o, c)
    return out or None

def day_close(code, mkt, ymd):
    p = os.path.join(VIP, mkt, "lday", f"{mkt}{code}.day")
    if not os.path.exists(p): return None
    raw = open(p, "rb").read()
    for off in range(0, len(raw)-31, 32):
        d, o, h, l, c, a, v, _ = RECD.unpack_from(raw, off)
        if "%08d" % d == ymd:
            return c / 100.0    # .day价格统一×100存储(股/指数同)
    return None

def run():
    evs = json.load(open(r"D:\zcodesj\data\bs_zone_event_study_20260929.json", encoding="utf-8"))["z2s_strict_events"]
    days, key = calendar()
    kidx = {k: i for i, k in enumerate(key)}
    n0, n1 = len(key), len(evs)
    arms = {"open": [], "t0935": [], "t1030": [], "t1400": [], "t1500": []}
    drift = []
    used = 0
    for e in evs:
        d = e["date"]
        if d not in kidx: continue
        ti = kidx[d]
        if ti + 20 >= n0: continue               # 退出日超窗
        code = e["code"]
        mkt = "sh" if code[0] == "6" else "sz"
        entry_ymd, exit_ymd = key[ti+1], key[ti+20]
        bars = load_lc5_day(code, mkt, entry_ymd)
        xc = day_close(code, mkt, exit_ymd)
        if not bars or not xc or xc <= 0: continue
        px = {}
        first_t = min(bars)
        px["open"] = bars[first_t][0]
        for arm, tt in (("t0935", 575), ("t1030", 630), ("t1400", 840), ("t1500", 900)):
            b = bars.get(tt) or (bars[min(bars, key=lambda x: abs(x-tt))] if bars else None)
            if b: px[arm] = b[1]
        if any(p is None or p <= 0 for p in px.values()): continue
        used += 1
        for arm, p in px.items():
            arms[arm].append(xc/p - 1)
        drift.append(px["t1500"]/px["open"] - 1)
    print(f"[Z2S-IT] 事件总{n1} 窗内可用={used} (2026-01-07起,退出在窗内)")
    base = np.asarray(arms["open"])
    print(f"  open臂(=现行次开): n={len(base)} mean={base.mean()*100:+.2f}% med={np.median(base)*100:+.2f}% win={(base>0).mean()*100:.1f}%")
    for arm in ("t0935", "t1030", "t1400", "t1500"):
        a = np.asarray(arms[arm])
        gap = (a.mean() - base.mean()) * 100
        print(f"  {arm}臂: mean={a.mean()*100:+.2f}% med={np.median(a)*100:+.2f}% win={(a>0).mean()*100:.1f}%  Δvs开={gap:+.2f}pp")
    dr = np.asarray(drift)
    print(f"  信号次日日内漂移(open→收): mean={dr.mean()*100:+.2f}% med={np.median(dr)*100:+.2f}% "
          f"win={(dr>0).mean()*100:.1f}%  → {'开盘后走低=晚执行优' if dr.mean()<0 else '开盘后走高=早执行优'}")

if __name__ == "__main__":
    run()
