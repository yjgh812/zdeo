# -*- coding: utf-8 -*-
"""conch_v2_scan_20261207.py -- 海螺双法 V2.0 全市场扫描（主人 2026-12-07 令：区分底部突破/箱体突破，零交易权）。

V1.x 体检实锤（本脚本审计结论）：V1.5 的 33 只"突破确认"中仅 5 只(15%)是真底部突破——
12 只年线缠绕箱体上穿、3 只高位再上穿(距前低+110%/+122%/+75%)、4 只强势年线上、9 只中间型；
B 区 Top20 中 6 只已从最低点反弹 75%~160%，"埋伏在低位"前提不成立。

=== V2.0 口径（本文件预注册，不做事后阈值扫描迁就数量）===
【A区 底部突破 CONCH-BREAKOUT-V2.0】= V1.5 全部原条件 + 底部血统三条件（上穿日时点）：
  V1.5 原条件：上穿MA250+连续20日站稳首次达成(确认≤60td)+守线+回吐排雷(现价≥上穿日收盘)
              +转弱排雷(确认后高点回撤<10%)+前90日假上穿<2+距年线0~30%+价≤30
  血统①深跌 DEEP   ：上穿日收盘 ≤ 此前500日最高价×0.75（距前高≥-25%；海螺原型-40%，此为放宽下限）
  血统②长期承压    ：上穿日前250交易日中收盘<MA250占比≥0.60
  血统③刚离底部    ：上穿日收盘 ≤ 此前500日最低价×1.45（距前低涨幅≤45%，没涨透）
  排除：申万L1=银行（主人四条硬约束：银行票无alpha，非银行+4.9pp）
【A2区 箱体突破（单列标注，非买入依据）】满足 V1.5 原条件但不满足底部血统，且：
  前250日箱宽(最高-最低)/中位≤45% ∧ 年线缠绕(below_ratio∈[0.15,0.75]) ∧ 距前低≤60%
  警示：BOXHIGH-250 判死=创250日新高箱体追入T60 -9.10pp/跌回率99.9%；本区=未创新高箱体上穿，同样无正超额证据
【B区 底部埋伏 CONCH-METHOD-V2.0】= 4j成熟底(250日低点≥40td未创新低∧年线下∧分位≤0.7)+缩量(均额比≤0.8)+
  深跌(现价距500日前高≤-25%)+长期承压(前250日below_ratio≥0.60 或 连续年线下≥60td)
  +未涨离底部(距500日低点≤50%)+价≤30+非银行；排序=缩量比/行业内PB分位/利润改善 pct-rank等权→Top20

产出：data/conch_v2_scan_20261207.json（不含概念/热点，标注层另跑）
"""
import json, sqlite3, sys, time, traceback
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST_DB = r"D:/zcodesj/data/st_history.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
SCAN4J = r"D:/zcodesj/data/market_bottom_scan_latest.json"
OUT = r"D:/zcodesj/data/conch_v2_scan_20261207.json"
DEEP = -0.25          # 距前高跌幅下限
BELOW_R = 0.60        # 前250日年线下占比
NEAR_LO = 0.45        # 上穿日距前低涨幅上限
BOX_RNG = 0.45        # 箱体宽度上限
BOX_RISE = 0.60       # 箱体距前低上限
B_RISE = 0.50         # 埋伏距前低上限
B_STREAK = 60         # 埋伏连续年线下天数(与below_ratio或)


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    con2 = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con2); con2.close()
    info = pd.read_sql("SELECT code, name FROM stock_info", sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True))
    coni = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    ind = dict(coni.execute("SELECT code, l1 FROM l1_member").fetchall()); coni.close()
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq WHERE date>='20140101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    dates = sorted(q.date.unique()); n = len(dates); T = n - 1
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32").reindex(dates)
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32").reindex(dates)
    log("矩阵 %s" % (pv.shape,))

    ma250 = pv.rolling(250, min_periods=250).mean()
    above = (pv > ma250).where(ma250.notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    stand_d = 20
    aboveN = above.rolling(stand_d, min_periods=stand_d).min() == 1
    firstN = aboveN & ~aboveN.shift(1).fillna(True)
    # 假上穿计数(同4m)
    fail_x = cross & ~(above.rolling(10, min_periods=1).min().shift(-9).fillna(0).astype(bool))
    fb = fail_x.fillna(False).values
    fc = np.zeros(pv.shape, dtype="int32")
    for i in range(n):
        fc[i] = (fc[i-1] if i > 0 else 0) + fb[i] - (fb[i-90] if i >= 90 else 0)
    fail_90 = pd.DataFrame(fc, index=pv.index, columns=pv.columns)
    # 血统向量
    below_mat = (pv < ma250).where(ma250.notna(), False)
    below250 = below_mat.rolling(250, min_periods=200).mean()          # 前250日年线下占比
    hi500pre = pv.rolling(500, min_periods=400).max().shift(1)         # 不含当日的前500日高
    lo500 = pv.rolling(500, min_periods=400).min()                     # 含当日500日低
    med250 = pv.rolling(250, min_periods=200).median().shift(1)
    hi250pre = pv.rolling(250, min_periods=200).max().shift(1)
    lo250pre = pv.rolling(250, min_periods=200).min().shift(1)
    box_rng = (hi250pre - lo250pre) / med250
    dd_hi = pv / hi500pre - 1.0                                        # 距前高(负=跌过)
    rise_lo = pv / lo500 - 1.0                                         # 距前低涨幅
    # 涨跌幅
    chg1 = pv / pv.shift(1) - 1.0
    chg20 = pv / pv.shift(20) - 1.0

    valid_counts = pv.notna().sum()
    cbA = firstN.fillna(False).values
    Ab = above.fillna(False).values
    M = ma250.values
    A_bottom, A_box, drops = [], [], {"守线": 0, "回吐": 0, "转弱": 0, "银行": 0, "血统不符非箱": 0}
    for j, c in enumerate(pv.columns):
        nm = nmap.get(c, "")
        if "ST" in str(nm).upper() or (c, dates[T]) in stset:
            continue
        if valid_counts.get(c, 0) < 500:
            continue
        px = float(pv.iloc[T, j])
        if px <= 0 or px > 30:
            continue
        idxs = np.where(cbA[:, j])[0]
        recent = [i for i in idxs if T - 60 <= i <= T]
        if not recent:
            continue
        ic = recent[-1]; ui = ic - (stand_d - 1)                     # 确认日/上穿日(站稳窗口首日)
        ma_c = float(M[ic, j])
        if not np.isfinite(ma_c) or ma_c <= 0:
            continue
        dist = (px / ma_c - 1) * 100
        if not (0 <= dist <= 30):
            continue
        f90 = int(fail_90[c].iloc[ic - 1]) if ic > 0 else 0
        if f90 >= 2:
            continue
        seg = pv[c].iloc[ic:T + 1].dropna()
        seg_ma = ma250[c].iloc[ic:T + 1].reindex(seg.index)
        if len(seg_ma) == 0 or seg_ma.isna().any() or not bool((seg.values > seg_ma.values).all()):
            drops["守线"] += 1; continue
        up_close = float(pv[c].iloc[ui])
        if px < up_close:
            drops["回吐"] += 1; continue
        if px < float(seg.max()) * 0.90:
            drops["转弱"] += 1; continue
        # 血统(在上穿日时点取值)
        br = float(below250.iloc[ui, j]); ddh = float(dd_hi.iloc[ui, j]); rl = float(rise_lo.iloc[ui, j])
        rng = float(box_rng.iloc[ui, j])
        if any(not np.isfinite(x) for x in (br, ddh, rl, rng)):
            continue
        is_bank = str(ind.get(c, "")) == "银行"
        rec = dict(code=c, name=nm, 行业=ind.get(c, ""), 现价=round(px, 2),
                   确认日=dates[ic], 上穿日=dates[ui], 距年线=round(dist, 1),
                   前90日假上穿=f90, 突破后天数=int(T - ic),
                   距前高=round(ddh * 100, 1), 距前低=round(rl * 100, 1),
                   线下占比=round(br, 2), 箱宽=round(rng * 100, 0),
                   当日涨跌=round(float(chg1.iloc[T, j]) * 100, 2),
                   近20日涨跌=round(float(chg20.iloc[T, j]) * 100, 1),
                   高点回撤=round((px / float(seg.max()) - 1) * 100, 1))
        bottom = (ddh <= DEEP) and (br >= BELOW_R) and (rl <= NEAR_LO)
        boxlike = (rng <= BOX_RNG) and (0.15 <= br <= 0.75) and (rl <= BOX_RISE)
        if bottom:
            if is_bank:
                drops["银行"] += 1; rec["排除原因"] = "银行(硬约束)"
            else:
                A_bottom.append(rec); continue
        elif boxlike:
            rec["警示"] = "箱体上穿:BOXHIGH-250判死-9.10pp/跌回率99.9%"
            if is_bank:
                rec["警示"] += ";银行(硬约束)"
            A_box.append(rec); continue
        else:
            drops["血统不符非箱"] += 1
    A_bottom.sort(key=lambda x: (x["前90日假上穿"], x["距前高"]))
    A_box.sort(key=lambda x: (x["前90日假上穿"], x["距年线"]))
    log("A底部突破 %d 只 / A2箱体 %d 只 / 剔除 %s" % (len(A_bottom), len(A_box), drops))

    # ===== B区 底部埋伏 V2.0 =====
    scan = json.load(open(SCAN4J, encoding="utf-8"))
    pool = [r for r in scan.get("bottom_all", []) if r.get("缩量合格") is True]
    Abv = below_mat.values
    B_all = []
    for r in pool:
        c = r["code"]
        if c not in pv.columns or valid_counts.get(c, 0) < 500:
            continue
        j = list(pv.columns).index(c)
        px = float(pv.iloc[T, j])
        if px <= 0 or px > 30:
            continue
        if str(ind.get(c, "")) == "银行":
            continue
        ddh = float(dd_hi.iloc[T, j]); rl = float(rise_lo.iloc[T, j]); br = float(below250.iloc[T, j])
        if not all(np.isfinite(x) for x in (ddh, rl, br)):
            continue
        if ddh > DEEP or rl > B_RISE:
            continue
        if not (br >= BELOW_R):
            # 或:连续年线下≥60td
            streak = 0; k = T - 1
            col = Abv[:, j]
            while k >= 0 and not bool(col[k]):
                streak += 1; k -= 1
            if streak < B_STREAK:
                continue
        B_all.append(dict(code=c, name=r["name"], 行业=ind.get(c, ""), 现价=round(px, 2),
                          缩量比=r.get("缩量比"), 分位250=r.get("分位250"),
                          距前高=round(ddh * 100, 1), 距前低=round(rl * 100, 1), 线下占比=round(br, 2),
                          当日涨跌=round(float(chg1.iloc[T, j]) * 100, 2),
                          近20日涨跌=round(float(chg20.iloc[T, j]) * 100, 1)))
    log("B血统+缩量池 %d 只(4j缩量池 %d)" % (len(B_all), len(pool)))

    # PIT 排序(复用4k口径: 缩量比/行业内PB分位/利润改善 等权)
    topB = []
    allB = []
    if B_all:
        codes = [x["code"] for x in B_all]
        con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
        fin = pd.read_sql("SELECT code, report_date, pit_avail_date, bps, profit_growth FROM stock_financial "
                          "WHERE pit_avail_date<=20261207", con); con.close()
        fin["code"] = fin["code"].astype(str).str.zfill(6)
        g = fin.sort_values(["code", "pit_avail_date"]).groupby("code")
        last = g.tail(1).set_index("code")
        prev = g.tail(2).groupby("code").head(1).set_index("code")
        rows = []
        for x in B_all:
            c = x["code"]; bps = last.bps.get(c)
            if bps is None or not pd.notna(bps) or bps <= 0:
                continue
            pb = x["现价"] / float(bps)
            pgl = last.profit_growth.get(c); pgp = prev.profit_growth.get(c) if c in prev.index else np.nan
            imp = float(np.clip(float(pgl) - float(pgp), -100, 100)) if pd.notna(pgl) and pd.notna(pgp) else np.nan
            rows.append(dict(x, PB=pb, 改善=imp))
        df = pd.DataFrame(rows)
        df["_pbpct"] = df.groupby("行业")["PB"].rank(pct=True)
        df.loc[df["行业"] == "", "_pbpct"] = np.nan
        df["_r1"] = 1 - df["缩量比"].astype(float).rank(pct=True)
        df["_r2"] = 1 - df["_pbpct"].rank(pct=True)
        df["_r3"] = df["改善"].astype(float).rank(pct=True)
        df["score"] = df[["_r1", "_r2", "_r3"]].mean(axis=1, skipna=True)
        df = df.sort_values("score", ascending=False)
        allB = []
        for k, (_, z) in enumerate(df.iterrows(), 1):
            allB.append(dict(rank=k, code=z["code"], name=z["name"], 行业=z["行业"], 现价=z["现价"],
                             缩量比=z["缩量比"], 距前高=z["距前高"], 距前低=z["距前低"], 线下占比=z["线下占比"],
                             行业内PB分位=round(float(z["_pbpct"]), 2) if pd.notna(z["_pbpct"]) else None,
                             利润改善=round(float(z["改善"]), 1) if pd.notna(z["改善"]) else None,
                             score=round(float(z["score"]), 3),
                             当日涨跌=z["当日涨跌"], 近20日涨跌=z["近20日涨跌"]))
        topB = allB[:20]

    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=dates[T],
                  版本="CONCH-V2.0(底部突破/箱体突破区分;血统阈值预注册DEEP-25%/BELOW0.60/NEARLO45%)",
                  性质="阶段标注工具非买入依据(四百八十六判死:突破类入场T+120 -3.74pp);介入=宽度≥40%+主人裁决",
                  n_A_bottom=len(A_bottom), n_A_box=len(A_box), n_B=len(topB), n_B_pool=len(B_all),
                  n_B_ranked=len(allB),
                  drops=drops, A底部突破=A_bottom, A2箱体突破=A_box, B底部埋伏=topB,
                  B底部埋伏全池=allB)
    json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("→ %s" % OUT)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc(); sys.exit(1)
