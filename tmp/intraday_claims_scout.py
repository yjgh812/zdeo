# -*- coding: utf-8 -*-
r"""intraday_claims_scout.py — 分时口诀指数级侦察【侦察级,零交易权】
对象: 《买卖点与买卖区域》§3.2 分时口诀三条(此前唯一未测面):
  A 尾盘跳水→次日大概率继续跌: 14:30→收 跌≥0.5% → 次日收盘涨跌
  B 早盘急跌不抄底: 9:30→10:00 跌≥0.5% → 当日剩余时段(10:00收→收盘)收益
  C 早盘冲高不追涨(诱多): 9:30→10:00 涨≥0.5% → 当日剩余时段收益
数据: vipdoc lc1 1分钟线(2026-01-07起约179交易日, 指数级), 上证sh000001+深成sz399001。
⚠ 侦察级: 样本≈179天/事件约10-40个, 只出方向读数不做定谳。
用法: python tmp/intraday_claims_scout.py
"""
from __future__ import annotations
import struct, sys
from collections import defaultdict
import numpy as np

try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

FILES = {
    "上证指数": r"D:\anzhuang\tdx\vipdoc\sh\minline\sh000001.lc1",
    "深证成指": r"D:\anzhuang\tdx\vipdoc\sz\minline\sz399001.lc1",
}
REC = struct.Struct("<HH5fII")   # 32B: date,time,o,h,l,c,amount,vol,resv

def decode_date(u16):
    y = u16 // 2048 + 2004; rem = u16 % 2048; m = rem // 100; d = rem % 100
    return (y, m, d) if 1 <= m <= 12 and 1 <= d <= 31 else None

def load(path):
    raw = open(path, "rb").read()
    days = defaultdict(list)   # (y,m,d) -> [(time_min, close)]
    for off in range(0, len(raw) - 31, 32):
        d16, t16, o, h, l, c, amt, vol, _ = REC.unpack_from(raw, off)
        dd = decode_date(d16)
        if dd is None or c <= 0: continue
        days[dd].append((t16, c, o))   # t16=日内分钟(571=9:31 ~ 900=15:00)
    return days

def run():
    for name, path in FILES.items():
        days = load(path)
        keys = sorted(days)
        print(f"\n[{name}] 天数={len(keys)} 首={keys[0]} 末={keys[-1]}")
        # 逐日: 开盘价(9:31第一根)、10:00价、14:30价、收盘价
        day_stats = []
        for k in keys:
            bars = sorted(days[k])
            if len(bars) < 200: continue
            o = bars[0][2]
            c10 = next((c for t, c, _ in bars if t >= 600), None)      # 10:00
            c1430 = next((c for t, c, _ in reversed(bars) if t <= 870), None)  # 14:30
            cl = bars[-1][1]
            if o and c10 and c1430 and cl:
                day_stats.append(dict(key=k, o=o, c10=c10, c1430=c1430, cl=cl))
        n = len(day_stats)
        print(f"  有效日={n}")
        # A 尾盘跳水→次日
        evA, evB, evC = [], [], []
        for i, d in enumerate(day_stats):
            late = d["cl"]/d["c1430"] - 1
            rest = d["cl"]/d["c10"] - 1
            early = d["c10"]/d["o"] - 1
            if late <= -0.005 and i+1 < n:
                evA.append(day_stats[i+1]["cl"]/d["cl"] - 1)
            if early <= -0.005:
                evB.append(rest)
            if early >= 0.005:
                evC.append(rest)
        a = lambda v: (f"n={len(v)} win={(np.mean([x>0 for x in v])*100 if v else 0):.0f}% "
                       f"mean={(np.mean(v)*100 if v else 0):+.2f}%") if v else "n=0"
        print(f"  A 尾盘跳水(14:30→收≤-0.5%)→次日: {a(evA)}   [口诀:次日继续跌→均值应为负]")
        print(f"  B 早盘急跌(开→10:00≤-0.5%)→当日剩余: {a(evB)}   [口诀:不抄底→剩余应弱]")
        print(f"  C 早盘冲高(开→10:00≥+0.5%)→当日剩余: {a(evC)}   [口诀:诱多→剩余应弱]")

if __name__ == "__main__":
    run()
