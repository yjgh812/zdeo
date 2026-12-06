# -*- coding: utf-8 -*-
"""独立检验V2.0: 全新逐票路径, 不用扫描器中间量。反向漏检+守线/回吐/转弱复核。"""
import json, sqlite3, numpy as np, pandas as pd

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
STDB = r"D:/zcodesj/data/st_history.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"

con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
stcon = sqlite3.connect(f"file:{STDB}?mode=ro", uri=True)
std = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", stcon); stcon.close()
stset = set(zip(std.code.astype(str).str.zfill(6), std.date.astype(str)))
q = pd.read_sql("SELECT date,code,close FROM stock_daily_meta_qfq WHERE date>='20140101' "
                "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
con.close()
q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
dates = sorted(q.date.unique()); T = len(dates) - 1; pdate = dates[T]
pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float64").reindex(dates)
P = pv.values
mav = pv.rolling(250, min_periods=250).mean().values
coni = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
ind = dict(coni.execute("SELECT code,l1 FROM l1_member").fetchall()); coni.close()

found = []
nrow, ncol = P.shape
for j in range(ncol):
    col = P[:, j]; macol = mav[:, j]; c = pv.columns[j]
    pxT = col[T]
    if not np.isfinite(pxT) or pxT <= 0 or pxT > 30:
        continue
    if (c, pdate) in stset:
        continue
    # 近60日内寻找上穿日u: u日站上/u-1日线下, 且u..u+19连续20日站上
    pick = None
    for u in range(max(250, T - 79), T - 18):
        if not np.isfinite(macol[u]) or not np.isfinite(macol[u - 1]):
            continue
        if not (col[u] > macol[u] and col[u - 1] <= macol[u - 1]):
            continue
        win = col[u:u + 20]; maw = macol[u:u + 20]
        if np.isnan(win).any() or not bool((win > maw).all()):
            continue
        pick = u
        break
    if pick is None:
        continue
    u = pick; ic = u + 19
    if ic < T - 60:
        continue
    pre = col[max(0, u - 500):u]
    if len(pre) < 400:
        continue
    hi, lo = float(np.nanmax(pre)), float(np.nanmin(pre))
    pxu = float(col[u])
    ddh = pxu / hi - 1; rl = pxu / lo - 1
    w = col[u - 250:u]; mw = macol[u - 250:u]
    br = float(np.mean(w < mw))
    is_blood = (ddh <= -0.25) and (br >= 0.60) and (rl <= 0.45)
    seg = col[ic:T + 1]; segm = macol[ic:T + 1]
    keep_line = bool((seg > segm).all())
    no_fall = pxT >= col[u]
    no_weak = pxT >= float(np.nanmax(seg)) * 0.90
    found.append(dict(code=c, up=dates[u], ddh=round(ddh * 100, 1), rl=round(rl * 100, 1),
                      br=round(br, 2), blood=is_blood, bank=ind.get(c, "") == "银行",
                      keep=keep_line, fall=no_fall, weak=no_weak))

sel = set(x["code"] for x in json.load(open("data/conch_v2_annotated_20261207.json", encoding="utf-8"))["A底部突破"])
blood = [f for f in found if f["blood"]]
print("近60日确认的(站稳20)上穿票总数:", len(found), "| 血统合格:", len(blood))
miss = 0
for f in blood:
    intag = "✓在V2.0清单" if f["code"] in sel else "✗漏检!"
    bank = "(银行)" if f["bank"] else ""
    ok3 = f["keep"] and f["fall"] and f["weak"]
    if f["code"] not in sel:
        miss += 1
        print("  %s 上穿%s 距前高%.1f 距前低%.1f 线下%.2f %s%s 守线%s回吐%s转弱%s"
              % (f["code"], f["up"], f["ddh"], f["rl"], f["br"], intag, bank, f["keep"], f["fall"], f["weak"]))
    else:
        print("  %s 上穿%s 距前高%.1f 距前低%.1f 线下%.2f %s%s 守线%s回吐%s转弱%s"
              % (f["code"], f["up"], f["ddh"], f["rl"], f["br"], intag, bank, f["keep"], f["fall"], f["weak"]))
print("漏检数:", miss, "| V2.0清单多出:", sel - {f["code"] for f in blood})
