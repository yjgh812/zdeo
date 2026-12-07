# -*- coding: utf-8 -*-
"""conch_v21_scan_20261207.py -- 海螺双法 V2.1 全市场扫描（主人 2026-12-07『继续』批准 PD-063/064，零交易权）。

相对 V2.0 的两处裁决变更（回测 reports/PREREG_CONCH_BLOODLINE_20261207.md 实证）：
  PD-063 去掉「深跌≥25%」硬阈值——统一严尺回测 6705 事件实测仅深跌单条件 x120 配对 -1.37pp
          (t=-2.88 显著负，深跌池多价值陷阱/下跌中继)；有效血统=长期承压+刚离底 (MA_BR t1.22/1.21)。
  PD-064 深底票豁免「前90日假上穿<2」——放开假上穿配对增量 -0.10/+0.39 (t≈0 中性)；
          语义=深底筑底途中假反弹≠箱体惯犯。假上穿次数改为披露列，不再剔除。
  注：B 区底部埋伏口径保持 V2.0 不变（深跌有害证据仅覆盖突破入场语境，埋伏不擅改）。

=== V2.1 口径 ===
【A区 底部突破 CONCH-BREAKOUT-V2.1】= V1.5 排雷 + 底部血统两条件（上穿日时点）：
  V1.5 排雷：上穿MA250+连续20日站稳首次达成(确认≤60td)+守线+回吐(现价≥上穿日收盘)
            +转弱(确认后高点回撤<10%)+距年线0~30%+价≤30（假上穿已豁免，仅披露）
  血统①长期承压：上穿日前250交易日收盘<MA250占比≥0.60
  血统②刚离底部：上穿日收盘距此前500日最低价涨幅≤45%（没涨透）
  排除：申万L1=银行（主人四条硬约束：银行票无alpha）
【A2区 箱体突破（单列标注，非买入依据）】过 V1.5 排雷但不满足底部血统，且：
  前250日箱宽(最高-最低)/中位≤45% ∧ 年线缠绕(below_ratio∈[0.15,0.75]) ∧ 距前低≤60%
  警示：破箱顶追入 V3.1 已判死(BOX-BOXTOP-V31-CONFIRM, x20 -1.18pp t-2.49)
【B区 底部埋伏 CONCH-METHOD-V2.0】沿用 V2.0：4j成熟底+缩量≤0.8+深跌(距前高≤-25%)
  +长期承压(线下≥0.60 或 连下≥60td)+未涨离底部(距前低≤50%)+价≤30+非银行；三因子排序全池。

产出：data/conch_v21_scan_20261207.json（不含概念/热点，标注层另跑）
"""
import json, os, sqlite3, sys, time, traceback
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
# 生产(conch_v21_daily.py 经环境变量)落 latest+前向台账；研究直接跑落 20261207 快照
OUT = os.environ.get("CONCH_V21_SCAN_OUT") or r"D:/zcodesj/data/conch_v21_scan_20261207.json"
LEDGER = r"D:/zcodesj/data/conch_v21_daily_ledger.jsonl"
_PROD = bool(os.environ.get("CONCH_V21_SCAN_OUT"))
BELOW_R = 0.60        # 前250日年线下占比
NEAR_LO = 0.45        # 上穿日距前低涨幅上限
BOX_RNG = 0.45        # 箱体宽度上限
BOX_RISE = 0.60       # 箱体距前低上限
DEEP = -0.25          # 仅B区埋伏沿用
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
    # 假上穿计数（V2.1 仅披露不再剔除, PD-064）
    fail_x = cross & ~(above.rolling(10, min_periods=1).min().shift(-9).fillna(0).astype(bool))
    fb = fail_x.fillna(False).values
    fc = np.zeros(pv.shape, dtype="int32")
    for i in range(n):
        fc[i] = (fc[i-1] if i > 0 else 0) + fb[i] - (fb[i-90] if i >= 90 else 0)
    fail_90 = pd.DataFrame(fc, index=pv.index, columns=pv.columns)
    # 血统向量
    below_mat = (pv < ma250).where(ma250.notna(), False)
    below250 = below_mat.rolling(250, min_periods=200).mean()
    hi500pre = pv.rolling(500, min_periods=400).max().shift(1)
    lo500 = pv.rolling(500, min_periods=400).min()
    med250 = pv.rolling(250, min_periods=200).median().shift(1)
    hi250pre = pv.rolling(250, min_periods=200).max().shift(1)
    lo250pre = pv.rolling(250, min_periods=200).min().shift(1)
    box_rng = (hi250pre - lo250pre) / med250
    dd_hi = pv / hi500pre - 1.0
    rise_lo = pv / lo500 - 1.0
    chg1 = pv / pv.shift(1) - 1.0
    chg20 = pv / pv.shift(20) - 1.0

    valid_counts = pv.notna().sum()
    cbA = firstN.fillna(False).values
    M = ma250.values
    A_bottom, A_box, drops = [], [], {"守线": 0, "回吐": 0, "转弱": 0, "银行": 0, "血统不符非箱": 0, "距20日高>-2%": 0}
    n_fx_waived = 0
    # 业绩预告(PD-057): yjyg_forecast.db forecast_v2, 归母行, 价格日前180天内
    import sqlite3 as _sq
    try:
        fc = _sq.connect(r"file:%s?mode=ro" % r"D:/zcodesj/data/yjyg_forecast.db", uri=True)
        frows = pd.read_sql("SELECT code,ann_date,type,p_change_max,p_change_min FROM forecast_v2", fc)
        fc.close()
        frows["code"] = frows.code.astype(str).str.zfill(6)
        fmap = {}
        for _, r in frows.iterrows():
            if str(r.type) in ("预增", "略增", "扭亏", "续盈", "减亏"):
                fmap[r.code] = "%s(%+g%%)" % (r.type, r.p_change_max if pd.notna(r.p_change_max) else 0)
    except Exception:
        fmap = {}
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
        ic = recent[-1]; ui = ic - (stand_d - 1)
        ma_c = float(M[ic, j])
        if not np.isfinite(ma_c) or ma_c <= 0:
            continue
        dist = (px / ma_c - 1) * 100
        if not (0 <= dist <= 30):
            continue
        f90 = int(fail_90[c].iloc[ic - 1]) if ic > 0 else 0
        if f90 >= 2:
            n_fx_waived += 1          # PD-064: 豁免，仅在 rec 披露
        seg = pv[c].iloc[ic:T + 1].dropna()
        seg_ma = ma250[c].iloc[ic:T + 1].reindex(seg.index)
        if len(seg_ma) == 0 or seg_ma.isna().any() or not bool((seg.values > seg_ma.values).all()):
            drops["守线"] += 1; continue
        up_close = float(pv[c].iloc[ui])
        if px < up_close:
            drops["回吐"] += 1; continue
        if px < float(seg.max()) * 0.90:
            drops["转弱"] += 1; continue
        br = float(below250.iloc[ui, j]); ddh = float(dd_hi.iloc[ui, j]); rl = float(rise_lo.iloc[ui, j])
        rng = float(box_rng.iloc[ui, j])
        if any(not np.isfinite(x) for x in (br, ddh, rl, rng)):
            continue
        is_bank = str(ind.get(c, "")) == "银行"
        rec = dict(code=c, name=nm, 行业=ind.get(c, ""), 现价=round(px, 2),
                   确认日=dates[ic], 上穿日=dates[ui], 距年线=round(dist, 1),
                   前90日假上穿=f90, 假穿豁免=(f90 >= 2), 突破后天数=int(T - ic),
                   距前高=round(ddh * 100, 1), 距前低=round(rl * 100, 1),
                   线下占比=round(br, 2), 箱宽=round(rng * 100, 0),
                   当日涨跌=round(float(chg1.iloc[T, j]) * 100, 2),
                   近20日涨跌=round(float(chg20.iloc[T, j]) * 100, 1),
                   高点回撤=round((px / float(seg.max()) - 1) * 100, 1),
                   业绩预告=fmap.get(c, ""))
        # V2.2 门槛: 距20日高≥-2%(刚突破,非已大幅回撤;主人2026-12-07令加)
        hi20 = float(pv[c].iloc[T-19:T+1].max()) if T >= 19 else np.nan
        if np.isfinite(hi20) and hi20 > 0 and px < hi20 * 0.98:
            drops["距20日高>-2%"] += 1; continue
        # V2.2 标注列（不筛选，只标注，供人工+模拟盘二次筛）
        ma_now = float(ma250.iloc[T, j]) if np.isfinite(float(ma250.iloc[T, j])) else np.nan
        # 二次确认状态=现价是否仍在年线上方（站上去没掉下来）
        if np.isfinite(ma_now) and ma_now > 0:
            confirm2 = "站上年线" if px > ma_now else "已跌回年线下"
        else:
            confirm2 = "年线数据缺失"
        # 上穿事件距今
        up_age = int(T - ui)
        # 箱体/突破备注（血统不符的也要标注）
        note = "上穿距今%dd | 现价%sMA250(%.2f) | 距年线%.1f%% | 距低点%+.0f%%" % (
            int(up_age), ">" if (np.isfinite(ma_now) and px > ma_now) else "<=",
            float(ma_now), float(dist), float(rl * 100))
        rec.update({"二次确认": confirm2, "上穿距今": int(up_age), "标注": note})
        # V2.1 血统=长期承压∧刚离底（去深跌, PD-063）
        bottom = (br >= BELOW_R) and (rl <= NEAR_LO)
        boxlike = (rng <= BOX_RNG) and (0.15 <= br <= 0.75) and (rl <= BOX_RISE)
        if bottom:
            if is_bank:
                drops["银行"] += 1; rec["排除原因"] = "银行(硬约束)"
            else:
                A_bottom.append(rec); continue
        elif boxlike:
            rec["警示"] = "箱体上穿:破箱顶V3.1判死x20-1.18pp t-2.49"
            if is_bank:
                rec["警示"] += ";银行(硬约束)"
            A_box.append(rec); continue
        else:
            drops["血统不符非箱"] += 1
    A_bottom.sort(key=lambda x: (x["前90日假上穿"], x["距前低"]))
    A_box.sort(key=lambda x: (x["前90日假上穿"], x["距年线"]))
    log("A底部突破 %d 只 / A2箱体 %d 只(假穿豁免放行候选%d) / 剔除 %s"
        % (len(A_bottom), len(A_box), n_fx_waived, drops))

    # ===== B区 底部埋伏（V2.0 口径不变）=====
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

    topB = []
    allB = []
    if B_all:
        con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
        fin = pd.read_sql("SELECT code, report_date, pit_avail_date, bps, profit_growth FROM stock_financial "
                          "WHERE pit_avail_date<=?", con, params=(dates[T],)); con.close()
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
        for k, (_, z) in enumerate(df.iterrows(), 1):
            allB.append(dict(rank=k, code=z["code"], name=z["name"], 行业=z["行业"], 现价=z["现价"],
                             缩量比=z["缩量比"], 距前高=z["距前高"], 距前低=z["距前低"], 线下占比=z["线下占比"],
                             行业内PB分位=round(float(z["_pbpct"]), 2) if pd.notna(z["_pbpct"]) else None,
                             利润改善=round(float(z["改善"]), 1) if pd.notna(z["改善"]) else None,
                             score=round(float(z["score"]), 3),
                             当日涨跌=z["当日涨跌"], 近20日涨跌=z["近20日涨跌"]))
        topB = allB[:20]

    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=dates[T],
                  版本="CONCH-V2.1(PD-063去深跌阈值:血统=长期承压0.60+刚离底0.45;PD-064深底豁免假上穿改披露;B区埋伏沿用V2.0)",
                  性质="阶段标注工具非买入依据(血统回测月度超额+1pp但t<2未达标);介入=宽度≥40%+主人裁决",
                  n_A_bottom=len(A_bottom), n_A_box=len(A_box), n_B=len(topB), n_B_pool=len(B_all),
                  n_B_ranked=len(allB), n_fx_waived=n_fx_waived,
                  drops=drops, A底部突破=A_bottom, A2箱体突破=A_box, B底部埋伏=topB,
                  B底部埋伏全池=allB)
    json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if _PROD:   # 前向台账幂等（每日一行，保住上榜价供未来 T+60/120 结算）
        prev_d = None
        if os.path.exists(LEDGER):
            try:
                lines = [x for x in open(LEDGER, encoding="utf-8") if x.strip()]
                if lines:
                    prev_d = json.loads(lines[-1]).get("date")
            except Exception:
                pass
        if prev_d != dates[T]:
            with open(LEDGER, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(
                    date=dates[T], updated=status["updated"],
                    n_A_bottom=len(A_bottom), n_A_box=len(A_box),
                    n_B=len(allB),
                    A_bottom=[x["code"] for x in A_bottom],
                    A_box=[x["code"] for x in A_box],
                    B=[dict(code=x["code"], price=x["现价"]) for x in allB]),
                    ensure_ascii=False) + "\n")
    log("→ %s" % OUT)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc(); sys.exit(1)
