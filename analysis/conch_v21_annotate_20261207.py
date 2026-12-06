# -*- coding: utf-8 -*-
"""conch_v21_annotate_20261207.py -- V2.1 全池标注层（概念双源+热点行业/动量+全池独立校验）。"""
import json, os, sqlite3, sys, datetime
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
FDB = r"D:/workbuddyspace/databases/fundamental_data.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
SCAN = os.environ.get("CONCH_V21_SCAN_OUT") or r"D:/zcodesj/data/conch_v21_scan_20261207.json"
OUT = os.environ.get("CONCH_V21_ANNOT_OUT") or r"D:/zcodesj/data/conch_v21_annotated_20261207.json"

d = json.load(open(SCAN, encoding="utf-8"))
pdate = d["price_date"]

# 业绩预告（PD-057：yjyg_forecast.db，akshare 东财源；取价格数据日前180天内最新一期归母净利润预告）
POS_TYPES = ("预增", "略增", "扭亏", "续盈", "减亏")
forecast_mark = {}
try:
    cut = (datetime.datetime.strptime(pdate, "%Y%m%d") - datetime.timedelta(days=180)).strftime("%Y%m%d")
    yc = sqlite3.connect(r"file:D:/zcodesj/data/yjyg_forecast.db?mode=ro", uri=True)
    yf = pd.read_sql(
        "SELECT code,end_date,ann_date,type,change_pct,growth_min,growth_max FROM forecast_v2 "
        "WHERE indicator LIKE '%净利润%' AND indicator NOT LIKE '%扣除%' AND ann_date>=? "
        "ORDER BY code,ann_date", yc, params=(cut,))
    yc.close()
    for code, g in yf.groupby("code"):
        r = g.iloc[-1]   # 最新公告一条
        t = str(r["type"])
        if t in POS_TYPES:
            pct = r["change_pct"]
            if pd.isna(pct) and pd.notna(r["growth_max"]):
                pct = r["growth_max"]
            forecast_mark[code] = dict(type=t, pct=(round(float(pct), 0) if pd.notna(pct) else None),
                                       ann=str(r["ann_date"]), end=str(r["end_date"]))
except Exception as e:
    print("业绩预告标记不可用(%s)" % str(e)[:80])

cf = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
cm = pd.read_sql("SELECT code,concept FROM concept_map", cf)
try:
    cm = pd.concat([cm, pd.read_sql("SELECT code,concept FROM concept_map_ths_archive_20261205", cf)], ignore_index=True)
except Exception:
    pass
cf.close()
cm["code"] = cm["code"].astype(str).str.zfill(6)
concepts = cm.groupby("code")["concept"].apply(lambda s: sorted(set(s.dropna()))).to_dict()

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
    fm = forecast_mark.get(c)
    if fm:
        x["业绩预告"] = "%s%s%%(%s公告,期%s)" % (
            fm["type"], ("%+.0f" % fm["pct"] if fm["pct"] is not None else ""),
            fm["ann"][4:], fm["end"][4:6] + "月")
    else:
        x["业绩预告"] = ""
    # 未来热点线索（2026-12-07 主人要求；【线索非预测】）
    # 定义：个股有近180天正向业绩预告 ∧ 所在行业20日涨幅排名在后50%（行业还没热）
    # 依据：预告确认个股层面 +1.21pp(t2.56) 有正边际；行业未热=还没被资金发现。
    # 注意：概念层面两种「猜未来热点」判据已双双证伪（FUTURE-HOT-MOMENTUM /
    #       FUTURE-HOT-BREADTH），故此处只做「基本面转暖+未热」线索，不做动量预测。
    if fm and rk and rk > ind_n / 2:
        x["未来热点"] = "【线索非预测】预告%s%s%%+行业未热(第%d/%d)" % (
            fm["type"], ("%+.0f" % fm["pct"] if fm["pct"] is not None else ""), rk, ind_n)
    else:
        x["未来热点"] = ""
    return x


for key in ("A底部突破", "A2箱体突破", "B底部埋伏", "B底部埋伏全池"):
    if key in d:
        d[key] = [annotate(dict(x)) for x in d[key]]

# B全池独立校验（V2.0口径：年线下+深跌+离底+承压/连下）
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
    ic = int(_pos); px = float(ss.iloc[ic])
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

# A区独立校验（V2.1：承压+离底，无深跌；假穿豁免）
afails = []
for x in d["A底部突破"]:
    c = x["code"]
    ss = P[c].dropna(); ma = mav[c].reindex(ss.index)
    ui = ss.index.get_indexer([x["上穿日"]])[0]
    if ui < 0:
        afails.append((c, "无上穿日")); continue
    pre500 = ss.iloc[max(0, ui - 500):ui]
    rl = float(ss.iloc[ui] / pre500.min() - 1)
    w = ss.iloc[ui - 250:ui]; mw = ma.iloc[ui - 250:ui]
    br = float((w < mw).mean())
    if not (br >= 0.60 and rl <= 0.45):
        afails.append((c, "br%.2f rl%.2f" % (br, rl)))
d["校验_A底部V21失败数"] = len(afails)
d["校验_A底部V21失败明细"] = afails

from collections import Counter
indcnt = Counter(x["行业"] or "(空)" for x in d["B底部埋伏全池"])
d["B全池行业分布"] = indcnt.most_common()

json.dump(d, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("标注完成:", OUT)
print("A底部", d["n_A_bottom"], "A2箱体", d["n_A_box"], "B全池", len(d["B底部埋伏全池"]),
      "假穿豁免候选", d.get("n_fx_waived"))
print("B全池校验失败", d["校验_B全池血统失败数"], "| A底部V2.1校验失败", d["校验_A底部V21失败数"])
print("A底部清单:", [(x["code"], x["name"], "假穿%d" % x["前90日假上穿"]) for x in d["A底部突破"]])
