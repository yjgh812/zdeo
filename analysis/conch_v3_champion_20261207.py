# -*- coding: utf-8 -*-
"""conch_v3_champion_20261207.py — V3 抓大涨冠军选股器（主人2026-12-07定: 要能大涨非胜率）。

冠军公式（W7a/b 2015-2026 实证，2727事件）：
  ① 距500日前高跌幅 ≤ -40%（深度超卖: 便宜有反弹空间）
  ② 60日相对强度RS 进全市场前 10%（开始转强: 有资金进场）
  ③ 成熟底(250日低点40日未新低)+缩量(20/250均额≤0.8)+离底≤50%（继承B区风控）
  ④ 价≤30 剔ST剔银行剔科创北交
回测: 60日触+20%=36.7%/+50%=10.1%, 收均+7.04%
止损建议-15%(-8%砍52%右尾),须主人单独裁决(宪法铁律变更)。
产出: data/conch_v3_champion_latest.json
"""
import json, os, sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST = r"D:/zcodesj/data/st_history.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
FDB = r"D:/workbuddyspace/databases/fundamental_data.db"
OUT = r"D:/zcodesj/data/conch_v3_champion_latest.json"
PRICE_CAP = 30.0
DEEP_MAX = -0.40     # 距前高≤-40%
RS_Q = 0.90          # RS60前10%
NEAR_MAX = 0.50      # 距500日低点≤50%
SHRINK_MAX = 0.80


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20140101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    coni = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code,name FROM stock_info", coni); coni.close()
    cons = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", cons); cons.close()
    coni2 = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    ind = dict(pd.read_sql("SELECT code,l1 FROM l1_member", coni2).itertuples(index=False, name=None)); coni2.close()

    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    vv = av   # qfq库无volume列，用amount代理（成交额，量比口径等价）
    dates = list(pv.index); T = len(dates) - 1; pdate = dates[T]
    log("矩阵 %s %s" % (pv.shape, pdate))

    low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean(); am250 = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1)
    pos250 = (pv - low250) / (hi250p - low250)
    # 大盘RS
    bm = pd.read_parquet(r"D:/zcodesj/data/candidate_rank_benchmark.parquet"); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0); midx = (1 + bm).cumprod()
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)
    chg20 = pv / pv.shift(20) - 1
    # 量能标尺 V3.2: 当日成交额/20日均额 的120日分位（W9回测:85-95%分位带右尾最优
    # 触+20%=42.7%/+50%=13.7%/MFE27.3, 优于固定比值最优档38.3/24.8/13.4; 天量>95%最差=见顶;
    # 大盘量比校准被证伪不采用。量级划分源自外部量能标尺框架,经本地冠军组3107事件实证）
    v20 = av.rolling(20, min_periods=20).mean()
    vr20 = av / v20.replace(0, np.nan)
    vrq = vr20.rolling(120, min_periods=100).rank(pct=True)
    # 周线量能状态标注(W11: 周线节奏=近5日均额/前20日均额; 周线缩量<0.8组触+20%=38.1%优于活跃组32.0%,
    # 方向成立但差距中等单标尺→只标注不设闸, 判死档案WEEKLY-RESONANCE-SHRINK-CONFIRMED)
    w5 = av.rolling(5, min_periods=5).mean().shift(1)
    w20b = av.rolling(20, min_periods=20).mean().shift(1)
    wkr = (w5 / w20b.replace(0, np.nan))

    # 候选池: 成熟底+缩量+深跌+离底+价≤30
    pool = ((pos250 <= 0.7) & low250.shift(40).notna() & (low250 >= low250.shift(40))
            & (shrink <= SHRINK_MAX) & (pv / hi500p - 1 <= DEEP_MAX) & (pv / low500 - 1 <= NEAR_MAX)
            & (pv <= PRICE_CAP) & pv.notna()).fillna(False)
    rowT = pool.values[T]
    cands = np.where(rowT)[0]
    log("候选池(深跌+缩量+成熟底) %d 只" % len(cands))

    # RS截面分位(全宇宙)
    rs_now = rs60.iloc[T]
    rs_valid = rs_now[np.isfinite(rs_now.values)]
    rs_thresh = float(rs_valid.quantile(RS_Q))
    log("RS60前10%%阈值=%+.3f" % rs_thresh)

    out = []
    # 与W7a回测一致: RS用【深跌池内】分位前10%(深跌票普遍弱于大盘,用全市场分位几乎无票)
    pool_rows = []
    for j in cands:
        c = pv.columns[j]; nm = nmap.get(c, "")
        if "ST" in str(nm).upper() or (c, pdate) in stset: continue
        px0 = float(pv.iloc[T, j])
        if px0 <= 0 or px0 > PRICE_CAP: continue
        rsv = float(rs_now.iloc[j])
        if not np.isfinite(rsv): continue
        vr0 = float(vrq.iloc[T, j])
        # V3.2 量能门槛: 120日分位85-95%(显著放量带;W9实测右尾最优;天量>95%=见顶不采,<85%=未启动不采)
        if not (np.isfinite(vr0) and 0.85 <= vr0 <= 0.95):
            continue
        pool_rows.append((j, c, nm, px0, rsv, vr0))
    pr = pd.DataFrame(pool_rows, columns=["j", "code", "nm", "px", "rs", "vr"])
    if len(pr):
        pr["pct"] = pr.rs.rank(pct=True)
        top = pr[pr.pct >= 0.90]
        # 换手%排序列(W10d): 自由流通换手=amount/(流通市值万元*1e4)*100, daily_basic 命中98%
        fdb = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
        frows = fdb.execute(
            "SELECT ts_code,circ_mv FROM daily_basic WHERE trade_date=?", (pdate,)).fetchall()
        fdb.close()
        cmv = {str(t)[:6].zfill(6): float(m or 0) for t, m in frows}
        for _, r in top.iterrows():
            j = int(r.j); c = r.code; px = float(r.px)
            cm = cmv.get(c, 0)
            to = float(av.values[T, j] / (cm * 1e4) * 100) if cm > 0 and np.isfinite(av.values[T, j]) else 0.0
            rec = dict(code=c, name=r.nm, 行业=ind.get(c, ""), 现价=round(px, 2),
                       距前高=round(float((pv / hi500p).iloc[T, j] - 1) * 100, 1),
                       距低点=round(float((pv / low500).iloc[T, j] - 1) * 100, 1),
                       RS60=round(float(r.rs) * 100, 1), RS池内分位=round(float(r.pct) * 100, 0),
                       缩量比=round(float(shrink.iloc[T, j]), 2),
                       量能分位=round(float(r.vr) * 100, 0),
                       近20日涨跌=round(float(chg20.iloc[T, j]) * 100, 1))
            rec["换手%"] = round(to, 2)
            wkv = float(wkr.iloc[T, j]) if np.isfinite(wkr.iloc[T, j]) else None
            rec["周线量能"] = ("缩量<0.8" if wkv is not None and wkv < 0.8
                              else "活跃≥1.2" if wkv is not None and wkv >= 1.2
                              else "平量") if wkv is not None else "N/A"
            out.append(rec)
    out.sort(key=lambda x: -(x["RS60"] + x.get("换手%", 0) * 0.1))  # W10d: 换手率作排序加分(小盘高换手右尾放大器,不设硬门槛)
    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=pdate,
                  方法="CONCH-V3.2(深跌40%+RS前10%+量能分位85-95%)",
                  回测="W9分位标尺85-95%带触+20%=42.7%/+50%=13.7%/MFE27.3(优于固定比值与天量/缩量);大盘量比校准被证伪;止损-15%待裁",
                  候选池=int(len(cands)), 池内有效=int(len(pr)), n=len(out), 名单=out)
    json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 前向台账（防过拟合证据链，与 conch_v21_daily_ledger 同构，按数据日幂等）
    LEDGER = r"D:/zcodesj/data/conch_v3_champion_ledger.jsonl"
    prev_d = None
    if os.path.exists(LEDGER):
        try:
            _lines = [x for x in open(LEDGER, encoding="utf-8") if x.strip()]
            if _lines:
                prev_d = json.loads(_lines[-1]).get("date")
        except Exception:
            pass
    if prev_d != pdate:
        with open(LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(date=pdate, updated=status["updated"], n=len(out),
                                    picks=[dict(code=x["code"], name=x["name"], price=x["现价"]) for x in out]),
                               ensure_ascii=False) + "\n")
        log("前向台账追加 %s（%d 只上榜价）" % (pdate, len(out)))
    log("V3冠军组 %d 只 → %s" % (len(out), OUT))
    for x in out:
        print("  %s %-6s %s 现价%.2f 距前高%.0f%% 量能分位%.0f%% 20日%+.1f%%" % (
            x["code"], x["name"], x["行业"], x["现价"], x["距前高"], x.get("量能分位", 0), x["近20日涨跌"]))


if __name__ == "__main__":
    main()
