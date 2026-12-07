# -*- coding: utf-8 -*-
"""w10ad_stage_volume.py -- W10a余量+W10d: 六阶段量能签名/底部U型/换手率分档（2026-12-08，描述性验证零交易权）。

阶段标签（T日可知信息，事后描述用）:
  底部   base_age≥40td未创新低 ∧ 现价<MA250 ∧ 分位≤0.5
  突破   近60日内出现20日站稳首次确认
  上涨   现价>MA250 ∧ MA250斜率向上 ∧ 距250日高≤15%
  顶部回撤 距250日高≥20% ∧ 250日高点出现在近120td内
  下跌   现价<MA250 ∧ MA250斜率向下 ∧ 近10td内创60日新低
  横盘   250日箱宽≤30% ∧ 距年线±5%内（其余阶段都不满足时）
签名指标: 当日量能120日分位(vrq)/缩量比(shrink)/自由流通换手率(turnover_rate_f, daily_basic)。
U型: 首次进入底部状态前后120日的量能分位轨迹。
W10d: 冠军组(深跌40+RS90)入场日按自由流通换手率三档→60日右尾。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST = r"D:/zcodesj/data/st_history.db"
FDB = r"D:/workbuddyspace/databases/fundamental_data.db"


def main():
    t0 = time.time()
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount,volume FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code,name FROM stock_info", con); con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates)
    P = pv.values
    print("tof sanity: daily_basic行数样例见下")

    ma250 = pv.rolling(250, min_periods=250).mean()
    slope = ma250 / ma250.shift(20) - 1
    hi250 = pv.rolling(250, min_periods=250).max()
    low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean(); am250v = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250v.replace(0, np.nan)
    vr20 = av / am20.replace(0, np.nan)
    vrq = vr20.rolling(120, min_periods=100).rank(pct=True)
    lo60 = pv.rolling(60, min_periods=60).min()
    dd = pv / hi250 - 1.0
    box = (hi250 - low250) / low250
    age_ok = low250.shift(40).notna() & (low250 >= low250.shift(40))
    pos = (pv - low250) / (hi250 - low250)
    ma_l = pv.rolling(250, min_periods=250).mean()
    above = (pv > ma250).where(ma250.notna(), False)
    stand20 = above.rolling(20, min_periods=20).min() == 1
    first20 = stand20 & ~stand20.shift(1).fillna(False)
    brk_recent = first20.rolling(60, min_periods=1).max().fillna(0).astype(bool)

    st_bottom = age_ok & (pv < ma250) & (pos <= 0.5)
    st_break = brk_recent & (pv > ma250)
    st_up = (pv > ma250) & (slope > 0) & (dd >= -0.15)
    st_top = (dd <= -0.20) & (hi250.notna())
    st_down = (pv < ma250) & (slope < 0) & (pv <= lo60)
    st_side = (box <= 0.30) & ((pv / ma250 - 1).abs() <= 0.05)

    # 换手率/流通市值(daily_basic)：turnover_rate_f 列实测84%为零值(20241220抽样4531/5373)不可用，
    # 改用 circ_mv 自算: 换手% = amount(元) / (流通市值万元×1e4) × 100（实测中位2.01%符合A股常识）
    con = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
    db = pd.read_sql("SELECT ts_code,trade_date,circ_mv FROM daily_basic WHERE trade_date>='20200102'", con)
    con.close()
    db["code"] = db.ts_code.astype(str).str[:6].str.zfill(6)
    db["date"] = db.trade_date.astype(str)
    cmv = db.pivot_table(index="date", columns="code", values="circ_mv", aggfunc="last").reindex(pv.index, columns=pv.columns)
    CMV = cmv.values.astype("float32") if cmv is not None else None
    with np.errstate(divide="ignore", invalid="ignore"):
        tof = np.where(CMV > 0, av.values.astype("float64") / (CMV * 1e4) * 100.0, np.nan)
    tof = pd.DataFrame(tof, index=pv.index, columns=pv.columns)
    print("自算换手率 sanity(2020后): ", float(np.nanmedian(tof.values[tof.values.size // 2:])) if np.isfinite(tof.values).any() else "NA")

    stage_defs = [("底部", st_bottom), ("突破", st_break), ("上涨", st_up),
                  ("顶部回撤", st_top), ("下跌", st_down), ("横盘", st_side)]

    sample = [i for i in range(520, n - 130, 10)]
    acc = {s: {"vrq": [], "shr": [], "tof": []} for s, _ in stage_defs}
    counts = {s: 0 for s, _ in stage_defs}
    VQ, SH, TOF, CM = vrq.values, shrink.values, tof.values if tof is not None else None, cmv.values if cmv is not None else None
    if TOF is not None:
        si = sample[5]
        print("tof sanity @%s: finite %d/%d, 中位 %.2f, p90 %.2f" % (
            dates[si], np.isfinite(TOF[si]).sum(), len(TOF[si]),
            np.nanmedian(TOF[si]), np.nanquantile(TOF[si], 0.9)))
    for i in sample:
        assigned = np.full(pv.shape[1], -1, dtype=np.int8)
        order = ["突破", "上涨", "顶部回撤", "下跌", "底部", "横盘"]
        dm = dict(stage_defs)
        for k, sname in enumerate(order):
            m = dm[sname].values[i]
            assigned[m & (assigned == -1)] = k
        for k, sname in enumerate(order):
            jj = np.where(assigned == k)[0]
            jj = [j for j in jj if (pv.columns[j], dates[i]) not in stset]
            counts[sname] += len(jj)
            for j in jj:
                a = VQ[i, j]; b = SH[i, j]; t = TOF[i, j] if TOF is not None else np.nan
                if np.isfinite(a): acc[sname]["vrq"].append(a)
                if np.isfinite(b): acc[sname]["shr"].append(b)
                if t is not None and np.isfinite(t): acc[sname]["tof"].append(t)

    print("=== 六阶段量能签名（描述性，事后标签） ===")
    print("%-8s %8s %10s %10s %12s" % ("阶段", "样本日票次", "量分位中位", "缩量比中位", "自由换手中位%"))
    for s, _ in stage_defs:
        vrq_m = np.median(acc[s]["vrq"]) * 100 if acc[s]["vrq"] else np.nan
        shr_m = np.median(acc[s]["shr"]) if acc[s]["shr"] else np.nan
        tof_m = np.median(acc[s]["tof"]) if acc[s]["tof"] else np.nan
        print("%-8s %8d %10.0f %10.2f %12.2f" % (s, counts[s], vrq_m, shr_m, tof_m))

    # U型: 首次进入底部状态前后量能轨迹
    BM_ = st_bottom.values
    trigs = []
    for j in range(BM_.shape[1]):
        col = BM_[:, j]
        prev = False
        for i in range(520, n - 130):
            if col[i] and not prev:
                trigs.append((i, j)); break   # 每股只取首次
            prev = col[i]
    traj = {o: [] for o in (-120, -90, -60, -30, 0, 30, 60)}
    for i0, j in trigs:
        for o in traj:
            k = i0 + o
            if 0 <= k < n and np.isfinite(VQ[k, j]):
                traj[o].append(VQ[k, j])
    print("\n=== 底部U型: 首次进入底部状态前后量能分位轨迹 (n=%d 只首次触底) ===" % len(trigs))
    for o in sorted(traj):
        a = traj[o]
        if len(a) >= 30:
            print("  T%+4d: 量分位中位 %.0f%% (n=%d)" % (o, np.median(a) * 100, len(a)))

    # W10d: 冠军组入场按自由流通换手率分档 → 60日右尾
    bm = pd.read_parquet(r"D:/zcodesj/data/candidate_rank_benchmark.parquet"); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0); midx = (1 + bm).cumprod()
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)
    deep = pv / hi500p - 1
    sample2 = [i for i in range(520, n - 61) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    base = (age_ok & (pos <= 0.7) & (shrink <= 0.8) & (deep <= -0.4) & (pv / low500 - 1 <= 0.5) & (pv <= 30) & pv.notna()).fillna(False)
    recs = []
    for i in sample2:
        cands = np.where(base.values[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; v = np.isfinite(r60)
        if v.sum() < 10: continue
        o = np.argsort(r60[v]); ranks = np.empty(v.sum(), int); ranks[o] = np.arange(v.sum()); pct = ranks / max(v.sum() - 1, 1); cv = cands[v]
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            nm2 = info.set_index("code").name.get(c, "") if False else ""
            if (c, dates[i]) in stset: continue
            if not (pct[ri] >= 0.90): continue
            e0 = i + 1
            if e0 + 60 >= n: continue
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + 61, j]; win = win[np.isfinite(win)]
            if len(win) < 20: continue
            mfe = (win.max() / entry - 1) * 100
            t = TOF[i, j] if TOF is not None else np.nan
            cm = CM[i, j] if CM is not None else np.nan
            recs.append((mfe, t, cm))
    df = pd.DataFrame(recs, columns=["mfe", "tof", "cmv"])
    print("\n=== W10d 冠军组按自由流通换手率三档(n=%d) ===" % len(df))
    d2 = df[df.tof.notna()]
    caps = [("小盘(<50亿)", d2[d2.cmv < 50 * 10 ** 4]), ("中盘(50-200亿)", d2[(d2.cmv >= 50 * 10 ** 4) & (d2.cmv < 200 * 10 ** 4)]), ("大盘(>200亿)", d2[d2.cmv >= 200 * 10 ** 4])]
    for lab, capdf in caps:
        if len(capdf) < 100:
            print("  %-12s n=%d 少" % (lab, len(capdf))); continue
        t1, t2 = capdf.tof.quantile([1 / 3, 2 / 3])
        for tl, lo, hi in (("低换手", -1, t1), ("中换手", t1, t2), ("高换手", t2, 999)):
            s = capdf[(capdf.tof >= lo) & (capdf.tof < hi)]
            if len(s) < 80: continue
            print("  %s-%s n=%-5d 触+20%%:%4.1f%% 触+50%%:%4.1f%% MFE均%5.1f" % (
                lab, tl, len(s), (s.mfe >= 20).mean() * 100, (s.mfe >= 50).mean() * 100, s.mfe.mean()))
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
