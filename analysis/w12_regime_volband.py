# -*- coding: utf-8 -*-
"""w12_regime_volband.py -- W12: 量能分位扳机(85-95%)跨牛熊环境稳健性检验（2026-12-08，材料残差收口）。

口径（本轮先冻结，运行即按此判读，不再改）：
- 语境=W11同款冠军组（深跌≤-40%+RS60池内前10%+成熟底+缩量+离底≤50%+价≤30），月度采样，次日收盘入场。
- 环境定义：全市场等权指数 midx 与其自身 250 日均线（above/below），仅用≤T 信息。
- 分桶：vrq=当日额/20日均额 的120日分位；<85%、85-95%（扳机带）、>95%（天量）。
- 判读：85-95%带在两个环境中**都**优于两侧 → 扳机跨环境稳健（登记 CONFIRMED-ROBUST，无需牛熊校准）；
  仅单一环境成立 → 登记环境依赖（标注级提示）；方向混乱 → 需牛熊分层校准（登记）。
- 这是稳健性检验非新信号：无论结果如何都不改 V3.2 公式，只决定要不要加"环境"标注列。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
ST = r"D:/zcodesj/data/st_history.db"
BM = r"D:/zcodesj/data/candidate_rank_benchmark.parquet"


def main():
    t0 = time.time()
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20150101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates); P = pv.values; A = av.values

    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean(); am250 = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1)
    lo250 = pv.rolling(250, min_periods=200).min()
    pos250 = (pv - lo250) / (hi250p - lo250)
    age_ok = lo250.shift(40).notna() & (lo250 >= lo250.shift(40))
    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0)
    midx = (1 + bm).cumprod()
    mma = midx.rolling(250, min_periods=250).mean()
    regime_up = (midx > mma).values
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)
    deep = pv / hi500p - 1
    v20 = av.rolling(20, min_periods=20).mean()
    vrq = (av / v20.replace(0, np.nan)).rolling(120, min_periods=100).rank(pct=True)

    base = ((pos250 <= 0.7) & age_ok & (shrink <= 0.8) & (deep <= -0.4) & (pv / low500 - 1 <= 0.5)
            & (pv <= 30) & pv.notna()).fillna(False)
    sample = [i for i in range(520, n - 61) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    B = base.values; VQ = vrq.values
    recs = []
    for i in sample:
        cands = np.where(B[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; v = np.isfinite(r60)
        if v.sum() < 10: continue
        o = np.argsort(r60[v]); ranks = np.empty(v.sum(), int); ranks[o] = np.arange(v.sum())
        pct = ranks / max(v.sum() - 1, 1); cv = cands[v]
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            if (c, dates[i]) in stset: continue
            if not (pct[ri] >= 0.90): continue
            vq = float(VQ[i, j])
            if not np.isfinite(vq): continue
            e0 = i + 1
            if e0 + 60 >= n: continue
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + 61, j]; win = win[np.isfinite(win)]
            if len(win) < 20: continue
            recs.append((dates[i], (win.max() / entry - 1) * 100, vq * 100, bool(regime_up[i])))
    df = pd.DataFrame(recs, columns=["date", "mfe", "vrq", "regime_up"])
    df.to_csv(r"D:/zcodesj/data/w12_regime_volband.csv", index=False, encoding="utf-8-sig")
    print("事件:", len(df), "牛市环境占比: %.0f%%" % (df.regime_up.mean() * 100))

    def rep(lab, s):
        if len(s) < 40:
            print("  %-22s n=%d 少" % (lab, len(s))); return
        print("  %-22s n=%-5d 触+20:%4.1f%% 触+50:%4.1f%% MFE均%5.1f" % (
            lab, len(s), (s.mfe >= 20).mean() * 100, (s.mfe >= 50).mean() * 100, s.mfe.mean()))

    for env, name in ((True, "牛环境(指数>MA250)"), (False, "熊环境(指数<MA250)")):
        sub = df[df.regime_up == env]
        print("== %s ==" % name)
        rep("扳机带85-95%", sub[(sub.vrq >= 85) & (sub.vrq <= 95)])
        rep("低分位<85%", sub[sub.vrq < 85])
        rep("天量>95%", sub[sub.vrq > 95])
    print("耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
