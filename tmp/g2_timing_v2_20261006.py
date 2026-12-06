# -*- coding: utf-8 -*-
"""G2卡位时序验证 v2 (2026-10-06): 龙二首触 vs 龙头首触 → 龙头次日晋级率
数据: qfq精确涨停价自算连板 + vipdoc lc1分钟线(首触涨停价分钟)
样本: 2026全年, 每日龙头(最高连板>=3) × 龙二(连板次高>=2)
"""
import sqlite3, sys, struct, statistics, datetime
from collections import defaultdict
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
QFQ = "file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
VIP = Path(r"D:\anzhuang\tdx\vipdoc")
PREFIX = ("600","601","603","605","000","001","002","003","300","301","302")

# ---- 1) qfq 派生: 逐票逐日 is_lu/streak + 前收 ----
con = sqlite3.connect(QFQ, uri=True)
rows = con.execute(
    "SELECT code, date, change_pct, close FROM stock_daily_meta_qfq "
    "WHERE date>='20260101' AND substr(code,1,3) IN (%s) ORDER BY code, date"
    % ",".join("'%s'" % p for p in PREFIX)).fetchall()
con.close()
by_code = defaultdict(list)
for code, d, chg, cl in rows:
    if chg is None or cl is None or cl <= 0:
        continue
    by_code[code].append((d, chg, cl))

lu = {}          # code -> {date: boards}
lim_map = {}     # (code,date) -> 涨停价
streak = {}
for code, seq in by_code.items():
    lim = 0.20 if code.startswith("3") else 0.10
    st = 0
    for d, chg, cl in seq:
        pc = cl / (1 + chg / 100.0)
        lp = round(pc * (1 + lim), 2)
        lim_map[(code, d)] = lp
        if cl >= lp - 0.005:
            st += 1
            lu.setdefault(code, {})[d] = st
        else:
            st = 0

# 每日结构
day_lu = defaultdict(list)
for code, m in lu.items():
    for d, b in m.items():
        day_lu[d].append((b, code))
for d in day_lu:
    day_lu[d].sort(reverse=True)

alld = sorted(day_lu.keys())

# ---- 2) 逐日找 (龙头, 龙二) 对 ----
pairs = []
for i, d in enumerate(alld[:-1]):
    dnext = alld[i + 1]
    lst = day_lu[d]
    lst = sorted(lst, reverse=True)
    if len(lst) < 2 or lst[0][0] < 3:
        continue
    lb, lc_ = lst[0]
    sec = [(b, c) for b, c in lst[1:] if b >= 2 and c != lc_]
    if not sec:
        continue
    sb, sc = sec[0]
    # 龙头次日晋级: dnext 该票连板数 == 今日+1
    lu_next = lu.get(lc_, {})
    promo = lu_next.get(dnext, 0) == lb + 1
    pairs.append({"date": d, "leader": (lc_, lb), "second": (sc, sb), "promo": promo})
print(f"事件对: {len(pairs)} (龙头≥3板 且 有龙二≥2板)")

# ---- 3) lc1 首触分钟 ----
def first_touch_min(code, d8):
    mkt = "sh" if code.startswith("6") else "sz"
    p = VIP / mkt / "minline" / f"{mkt}{code}.lc1"
    if not p.exists():
        return None
    lp = lim_map.get((code, d8))
    if lp is None:
        return None
    data = p.read_bytes()
    for i in range(len(data) // 32):
        b = data[i*32:(i+1)*32]
        dw, tw = struct.unpack("<HH", b[0:4])
        y = 2004 + (dw >> 11); m = (dw % 2048) // 100; dd = (dw % 2048) % 100
        if f"{y:04d}{m:02d}{dd:02d}" != d8:
            continue
        hh, mm = tw // 60, tw % 60
        if hh < 9 or (hh == 9 and mm < 30) or hh >= 15:
            continue
        h = struct.unpack("<f", b[8:12])[0]
        if h >= lp - 0.005:
            return hh * 60 + mm
    return None

# ---- 4) 分组统计 ----
stat = defaultdict(lambda: {"n": 0, "promo": 0, "break_next": 0})
detail = []
for pr in pairs:
    d = pr["date"]
    i = alld.index(d)
    if i + 1 >= len(alld):
        continue
    lm = first_touch_min(pr["leader"][0], d)
    sm = first_touch_min(pr["second"][0], d)
    if lm is None or sm is None:
        continue
    order = "second_first" if sm < lm else ("tie" if sm == lm else "leader_first")
    g = stat[(pr["second"][1] if pr["second"][1] < 6 else 6, order)]
    g["n"] += 1
    g["promo"] += (1 if pr["promo"] else 0)
    detail.append({**pr, "leader_touch": lm, "second_touch": sm, "order": order})

print("\n=== G2卡位时序: 龙二首触时序 → 龙头次日晋级率 ===")
for (sb, order), g in sorted(stat.items()):
    if g["n"] < 3:
        continue
    print(f"[龙二{sb}板×{order}] n={g['n']} 龙头次日晋级={g['promo']}({g['promo']/g['n']*100:.0f}%)")
agg = defaultdict(lambda: [0, 0])
for (sb, order), g in stat.items():
    agg[order][0] += g["n"]; agg[order][1] += g["promo"]
for order, (n, p_) in agg.items():
    if n:
        print(f"[汇总 {order}] n={n} 龙头晋级率={p_/n*100:.0f}%")

# 落盘明细
import json
out = Path(r"D:\zcodesj\tmp\g2_timing_v2_detail_20261006.json")
out.write_text(json.dumps({"pairs": pairs, "detail": detail}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"明细 -> {out}")
