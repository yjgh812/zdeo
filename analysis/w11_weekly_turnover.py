# -*- coding: utf-8 -*-
"""w11_weekly_turnover.py -- W11: 外部量能标尺材料最后两主张核验（2026-12-08，冠军组语境）。

主张① 周线共振: 日线底部结构 + 周线同步缩量 = 高可信底。
  操作化: 冠军组(深跌≤-40%+RS90)入场日, 周线量能状态 = 近5日均额/前20日均额(周线节奏)。
  分组: 周线缩量<0.8 vs 周线活跃≥0.8 → 比较60日右尾。
主张② 市值档位换手率阈值表: 按材料三档市值×三区换手(地量/温和/天量)核验方向
  (材料含义: 温和档=资金关注最健康, 天量档=拐点风险)。
  换手% = amount/(circ_mv万元×1e4)×100（自算口径，daily_basic circ_mv 命中98%）。
严尺: 次日收盘入场, 60日MFE/收益, 剔ST银行≤30元。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
FDB = r"D:/workbuddyspace/databases/fundamental_data.db"
ST = r"D:/zcodesj/data/st_history.db"
BM = r"D:/zcodesj/data/candidate_rank_benchmark.parquet"


def main():
    t0 = time.time()
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates); P = pv.values; A = av.values

    ma250 = pv.rolling(250, min_periods=250).mean()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean(); am250 = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1)
    lo250 = pv.rolling(250, min_periods=200).min()
    pos250 = (pv - lo250) / (hi250p - lo250)
    age_ok = lo250.shift(40).notna() & (lo250 >= lo250.shift(40))
    # 周线节奏量能 = 近5日均额/前20日均额（不含当日的5日/前20日）
    w5 = av.rolling(5, min_periods=5).mean().shift(1)
    w20 = av.rolling(20, min_periods=20).mean().shift(1)
    wkr = w5 / w20.replace(0, np.nan)
    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0); midx = (1 + bm).cumprod()
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)
    deep = pv / hi500p - 1
    base = ((pos250 <= 0.7) & age_ok & (shrink <= 0.8) & (deep <= -0.4) & (pv / low500 - 1 <= 0.5)
            & (pv <= 30) & pv.notna()).fillna(False)
    # 换手%(自算): daily_basic circ_mv 日频 → 广播到矩阵太大; 只取入场日所需(codes,date)查询
    con = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
    cmv_all = pd.read_sql("SELECT ts_code,trade_date,circ_mv FROM daily_basic WHERE trade_date>='20200102'", con)
    con.close()
    cmv_all["code"] = cmv_all.ts_code.astype(str).str[:6].str.zfill(6)
    cmv_all["date"] = cmv_all.trade_date.astype(str)
    cmvmap = {(r.code, r.date): float(r.circ_mv or 0) for r in cmv_all.itertuples(index=False)}

    sample = [i for i in range(520, n - 61) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    B = base.values; WR = wkr.values
    recs = []
    for i in sample:
        cands = np.where(B[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; v = np.isfinite(r60)
        if v.sum() < 10: continue
        o = np.argsort(r60[v]); ranks = np.empty(v.sum(), int); ranks[o] = np.arange(v.sum()); pct = ranks / max(v.sum() - 1, 1); cv = cands[v]
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            if (c, dates[i]) in stset: continue
            if not (pct[ri] >= 0.90): continue
            e0 = i + 1
            if e0 + 60 >= n: continue
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + 61, j]; win = win[np.isfinite(win)]
            if len(win) < 20: continue
            mfe = (win.max() / entry - 1) * 100
            wk = float(WR[i, j]) if np.isfinite(WR[i, j]) else np.nan
            cm = cmvmap.get((c, dates[i]), 0)
            to = float(A[i, j] / (cm * 1e4) * 100) if cm > 0 and np.isfinite(A[i, j]) else np.nan
            recs.append((dates[i], mfe, wk if np.isfinite(wk) else np.nan, to, cm))
    df = pd.DataFrame(recs, columns=["date", "mfe", "wkr", "to", "cmv"])
    df["cmv_yi"] = df.cmv / 1e4   # 亿元
    df.to_csv(r"D:/zcodesj/data/w11_weekly_turnover.csv", index=False, encoding="utf-8-sig")
    print("冠军组事件:", len(df))

    def rep(lab, s):
        if len(s) < 50:
            print("  %-18s n=%d 少" % (lab, len(s))); return
        print("  %-18s n=%-5d 触+20:%4.1f%% 触+50:%4.1f%% MFE均%5.1f" % (
            lab, len(s), (s.mfe >= 20).mean() * 100, (s.mfe >= 50).mean() * 100, s.mfe.mean()))

    print("\n=== 主张① 周线共振（日线底+周线量能状态）===")
    rep("周线缩量<0.8", df[df.wkr < 0.8])
    rep("周线平量0.8-1.2", df[(df.wkr >= 0.8) & (df.wkr < 1.2)])
    rep("周线活跃≥1.2", df[df.wkr >= 1.2])
    print("\n=== 主张② 市值档位×换手率分区（材料阈值表）===")
    tiers = [("千亿≥", df[df.cmv_yi >= 1000], ((0.2, 0.5, 1.0, 2.0))),
             ("百亿-千亿", df[(df.cmv_yi >= 100) & (df.cmv_yi < 1000)], ((0.5, 1.5, 3.0, 5.0))),
             ("小盘<100亿", df[df.cmv_yi < 100], ((1.0, 3.0, 6.0, 10.0)))]
    for tl, tdf, (dl, wl, sl, tl2) in tiers:
        if len(tdf) < 100:
            print("  %s n=%d 少" % (tl, len(tdf))); continue
        print("  -- %s档 (n=%d, 换手中位%.2f%%) 材料阈值: 地量<%s 温和%s-%s 天量>%s" % (
            tl, len(tdf), tdf["to"].median(), dl, wl, sl, tl2))
        for zl, lo, hi in (("地量", 0, dl), ("低换", dl, wl), ("温和", wl, sl), ("高换", sl, tl2), ("天量", tl2, 9999)):
            rep("  " + zl, tdf[(tdf["to"] >= lo) & (tdf["to"] < hi)])
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
