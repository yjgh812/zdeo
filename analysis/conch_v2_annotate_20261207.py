# -*- coding: utf-8 -*-
"""conch_v2_annotate_20261207.py -- V2.0 全池标注层（概念双源+热点行业/动量+全池独立校验）。"""
import json, sqlite3, sys
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
FDB = r"D:/workbuddyspace/databases/fundamental_data.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
SCAN = r"D:/zcodesj/data/conch_v2_scan_20261207.json"
OUT = r"D:/zcodesj/data/conch_v2_annotated_20261207.json"

d = json.load(open(SCAN, encoding="utf-8"))
pdate = d["price_date"]

# 概念双源
cf = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
cm = pd.read_sql("SELECT code,concept FROM concept_map", cf)
try:
    cm = pd.concat([cm, pd.read_sql("SELECT code,concept FROM concept_map_ths_archive_20261205", cf)], ignore_index=True)
except Exception:
    pass
cf.close()
cm["code"] = cm["code"].astype(str).str.zfill(6)
concepts = cm.groupby("code")["concept"].apply(lambda s: sorted(set(s.dropna()))).to_dict()

# 行业+全市场动量
coni = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
ind = dict(coni.execute("SELECT code,l1 FROM l1_member").fetchall()); coni.close()
con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
q = pd.read_sql("SELECT date,code,close FROM stock_daily_meta_qfq WHERE date>='20140101' "
                "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
con.close()
q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
T = list(pv.index).index(pdate)
chg20 = pv.iloc[T] / pv.iloc[T - 20] - 1
mom_pct = chg20.rank(pct=True)
s = pd.Series(ind)
inddf = pd.DataFrame({"code": s.index, "l1": s.values}).set_index("code").join(pd.DataFrame({"m20": chg20}), how="inner")
ind_mom = inddf.groupby("l1")["m20"].mean().sort_values(ascending=False)
ind_rank = {k: i + 1 for i, k in enumerate(ind_mom.index)}
ind_n = len(ind_mom)


def annotate(x):
    c = x["code"]
    cs = concepts.get(c, [])
    x["概念"] = "、".join(cs[:10]) if cs else "N/A(本地映射无)"
    l1 = x.get("行业") or ind.get(c, "")
    rk = ind_rank.get(l1)
    mp = float(mom_pct.get(c, np.nan)) if c in mom_pct.index else np.nan
    tags = []
    if rk:
        tags.append("行业热度%d/%d(%s20日%+.1f%%)" % (rk, ind_n, l1, ind_mom[l1] * 100))
        if rk <= 5:
            tags.append("★热点行业")
        elif rk > ind_n - 5:
            tags.append("冷门行业")
    if np.isfinite(mp):
        tags.append("个股动量%.0f%%" % (mp * 100))
        if mp >= 0.9:
            tags.append("★短期强势")
        elif mp <= 0.2:
            tags.append("短期弱势")
    x["热点"] = "+".join(tags)
    return x


for key in ("A底部突破", "A2箱体突破", "B底部埋伏", "B底部埋伏全池"):
    if key in d:
        d[key] = [annotate(dict(x)) for x in d[key]]

# 观察席2只(假穿边界)
obs = [
    dict(code="002351", name="漫步者", 行业=ind.get("002351", ""), 上穿日="20261102", 前90日假上穿=2,
         距前高=-41.3, 距前低=24.9, 线下占比=0.99,
         排除原因="假上穿恰好2次卡在V1.1边界;深底筑底假反弹是否豁免待裁"),
    dict(code="600398", name="海澜之家", 行业=ind.get("600398", ""), 上穿日="20261009", 前90日假上穿=4,
         距前高=-25.2, 距前低=26.8, 线下占比=0.89,
         排除原因="假上穿4次;深底筑底假反弹是否豁免待裁"),
]
for x in obs:
    c = x["code"]; cs = concepts.get(c, [])
    x["概念"] = "、".join(cs[:10]) if cs else "N/A"
    x = annotate(x)
d["C观察席_血统合格假穿待裁"] = obs

# 全池独立校验: 每只重算血统(全新切片)
P = pv.astype("float64")
mav = P.rolling(250, min_periods=250).mean()
fails = []
for x in d["B底部埋伏全池"]:
    c = x["code"]
    if c not in P.columns:
        continue
    ss = P[c].dropna()
    if len(ss) < 500:
        fails.append((c, "行数不足")); continue
    ma = mav[c].reindex(ss.index)
    _pos = ss.index.get_indexer([pdate])[0]
    if _pos < 0:
        continue
    ic = int(_pos)
    px = float(ss.iloc[ic])
    below = px < float(ma.iloc[ic])
    pre = ss.iloc[max(0, ic - 500):ic]
    ddh = px / float(pre.max()) - 1; rl = px / float(pre.min()) - 1
    w = ss.iloc[ic - 250:ic]; mw = ma.iloc[ic - 250:ic]
    br = float((w < mw).mean())
    streak = 0; k = ic - 1; abv = (ss > ma).values
    while k >= 249 and not abv[k]:
        streak += 1; k -= 1
    ok = below and ddh <= -0.25 and rl <= 0.50 and (br >= 0.60 or streak >= 60) and px <= 30
    if not ok:
        fails.append((c, "below%s ddh%.2f rl%.2f br%.2f streak%d" % (below, ddh, rl, br, streak)))
d["校验_B全池血统失败数"] = len(fails)
d["校验_B全池血统失败明细"] = fails[:20]

# 行业交叉统计
from collections import Counter
indcnt = Counter(x["行业"] or "(空)" for x in d["B底部埋伏全池"])
d["B全池行业分布"] = indcnt.most_common()
hot_ind = set(list(ind_rank)[:5])
d["B全池_热点行业票数"] = [(k, v) for k, v in indcnt.most_common() if k in hot_ind]

json.dump(d, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("标注完成:", OUT)
print("A底部", d["n_A_bottom"], "A2箱体", d["n_A_box"], "B全池", len(d["B底部埋伏全池"]),
      "观察席", len(d["C观察席_血统合格假穿待裁"]))
print("B全池独立校验失败数:", d["校验_B全池血统失败数"])
print("B全池行业分布:", d["B全池行业分布"])
print("B全池落在当下热点行业(前5)的票:", d["B全池_热点行业票数"])
