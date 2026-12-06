# -*- coding: utf-8 -*-
"""conch_bloodline_backtest_20261207.py -- 突破"血统"统一严尺事件回测（主人 2026-12-07 批准口径，零交易权）。

回答一个问题：年线站稳确认（旧判死 T+120 约 -3.7pp）叠加三道底部血统后，超额能否转正；
并把并行会话 V3.1"箱顶突破"放进同一把尺子，避免路线各说各话。

=== 统一严尺（纠正 V3 validation 两硬伤）===
1) 无前视：信号在确认日 i 收盘后成立 → 入场价=次日(i+1)收盘；T+h 自入场价起算。
   （V3 用确认日当日收盘作入场价=含 1 天前视）
2) 月度聚类 + Newey-West(Bartlett, lag=6)：事件按入场年月等权成月度组合，
   对月度超额序列做 HAC t。（V3 按 2042 个交易日朴素 t，20/60/120 重叠窗自相关致 t 虚高；
   本地实锤 f20 自相关 0.75，朴素 t 虚高约 2.9 倍）
纯持有无止损（与判死口径一致）；基准=全市场 00/30/60 等权（剔 ST 同项目历史口径）；
事件侧剔 ST、剔银行（主人硬约束）、入场价≤30；同票相邻事件冷却 60 交易日；事件期 2016~end-120。

=== 臂 ===
年线派(锚 MA250，确认=站稳20首次达成 firstN，u=ic-19 上穿日)：
  MA0    基线=站稳20+假上穿<2+回吐(ic收盘≥u收盘)+转弱(ic收盘≥u..ic最高×0.90)+距年线0~30%（=生产V1.5）
  MA1    MA0+三道血统@u：深跌(收盘≤前500日高×0.75)+长期承压(前250日年线下占比≥0.60)+刚离底(收盘≥前500日低×1且涨幅≤45%)
  分解   MA_D/MA_B/MA_R 单条件；MA_DB/MA_DR/MA_BR 两两
  MA_FX  MA1 血统但放开假上穿（回答裁决2：深底多假穿是否豁免）
  MA_BX  MA0 非血统 + 箱体(箱宽≤45%+年线缠绕0.15~0.75+离低点≤60%)
箱顶派(V3.1 HOLD 照搬)：120日箱体+深跌35%+base_age40~250，放量1.5破箱顶×1.01+非250日新高+
  未延伸≤8%，突破后3~20日守住箱顶×0.98（事件日=首个确认日）。
"""
import sqlite3, sys, time, traceback
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
ST_DB = r"D:/zcodesj/data/st_history.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
H = (20, 60, 120)
COOL = 60
START = "20160101"
DEEP, BELOW, NEARLO = -0.25, 0.60, 0.45
BOX_RNG, BOX_LO, BOX_HI, BOX_RISE = 0.45, 0.15, 0.75, 0.60
# V3.1 箱顶常量
BWIN, MAWIN = 120, 250
V3_DECLINE, V3_AMP, V3_AGE_MIN, V3_AGE_MAX = -0.35, 0.35, 40, 250
V3_BO_MARGIN, V3_VOL, V3_NEWHI, V3_EXT, V3_HOLD, V3_KMIN, V3_KMAX = 0.01, 1.5, 0.98, 0.08, 0.98, 3, 20


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def nw_t(x, lag=6):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 8:
        return np.nan, n
    e = x - x.mean()
    g0 = np.dot(e, e) / n
    avar = g0
    for l in range(1, lag + 1):
        gl = np.dot(e[l:], e[:-l]) / n
        avar += (1 - l / (lag + 1)) * 2 * gl
    if avar <= 0:
        return np.nan, n
    return x.mean() / np.sqrt(avar / n), n


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20140101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    scon = sqlite3.connect(f"file:%s?mode=ro" % ST_DB, uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", scon); scon.close()
    icon = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    bank = set(c for c, l in icon.execute("SELECT code,l1 FROM l1_member") if l == "银行"); icon.close()
    q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    dates = sorted(q.date.unique()); N = len(dates)
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float64").reindex(dates)
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float64").reindex(dates)
    codes = list(pv.columns)
    log("矩阵 %s %s~%s" % (pv.shape, dates[0], dates[-1]))

    P = pv.values
    ma = pv.rolling(MAWIN, min_periods=MAWIN).mean()
    M = ma.values
    above = (pv > ma).where(ma.notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    stand20 = above.rolling(20, min_periods=20).min() == 1
    firstN = stand20 & ~stand20.shift(1).fillna(True)
    # 假上穿计数
    fail_x = cross & ~(above.rolling(10, min_periods=1).min().shift(-9).fillna(0).astype(bool))
    fb = fail_x.fillna(False).values
    fc = np.zeros(P.shape, dtype="int32")
    for i in range(N):
        fc[i] = (fc[i - 1] if i > 0 else 0) + fb[i] - (fb[i - 90] if i >= 90 else 0)
    # 年线血统向量
    below250 = (pv < ma).where(ma.notna(), False).rolling(250, min_periods=200).mean().values
    hi500pre = pv.rolling(500, min_periods=400).max().shift(1).values
    lo500 = pv.rolling(500, min_periods=400).min().values
    # V3 箱顶特征
    box_lo = pv.rolling(BWIN, min_periods=BWIN // 2).min()
    box_hi = pv.rolling(BWIN, min_periods=BWIN // 2).max()
    prior_hi = pv.rolling(MAWIN, min_periods=MAWIN).max().shift(BWIN)
    decline = (box_lo / prior_hi - 1).values
    amp = ((box_hi - box_lo) / box_lo).values
    rm250 = pv.rolling(MAWIN, min_periods=MAWIN).min()
    is_low = (pv <= rm250 * 1.0005) & rm250.notna()
    idxm = np.arange(N, dtype="int32")[:, None]
    last_hit = np.maximum.accumulate(np.where(is_low.values, idxm, -1), axis=0)
    base_age = np.where(last_hit >= 0, idxm - last_hit, 10 ** 6)
    valid250 = (pv.notna().rolling(MAWIN, min_periods=MAWIN).count() >= MAWIN).values
    box_hi_prev = box_hi.shift(1).values
    max250_prev = pv.rolling(MAWIN, min_periods=MAWIN).max().shift(1).values
    amt20 = av.rolling(20, min_periods=20).mean().shift(1).values
    box_base = valid250 & (base_age >= V3_AGE_MIN) & (base_age <= V3_AGE_MAX) \
        & (decline <= V3_DECLINE) & (amp <= V3_AMP) & np.isfinite(box_lo.values) & np.isfinite(box_hi.values)
    CROSS = cross.values
    FN = firstN.fillna(False).values
    ABOVE = above.fillna(False).values

    # 基准：全市场等权前瞻（矩阵层）
    fwd_mkt = {}
    for h in H:
        fwd_mkt[h] = (pv.shift(-h) / pv - 1).mean(axis=1).values

    start_i = next(i for i, d in enumerate(dates) if d >= START)
    end_i = N - 1 - max(H)
    recs = []

    def settle(i, j, arm, cool_map):
        """i=确认日；入场 i+1 收盘。返回 True 若采用。"""
        c = codes[j]
        e = i + 1
        if e > end_i:
            return False
        entry = P[e, j]
        if not np.isfinite(entry) or entry <= 0 or entry > 30:
            return False
        if (c, dates[e]) in stset or c in bank:
            return False
        if e - cool_map.get((arm, c), -10 ** 9) < COOL:
            return False
        cool_map[(arm, c)] = e
        rec = dict(arm=arm, date=dates[e], code=c)
        for h in H:
            k = e + h
            r = P[k, j] / entry - 1 if k < N and np.isfinite(P[k, j]) else np.nan
            rec["r%d" % h] = r
            rec["x%d" % h] = r - fwd_mkt[h][e] if np.isfinite(r) and np.isfinite(fwd_mkt[h][e]) else np.nan
        recs.append(rec)
        return True

    cool_map = {}
    ncol = len(codes)
    for j in range(ncol):
        col = P[:, j]
        fns = np.where(FN[:, j])[0]
        for ic in fns:
            if ic < start_i or ic > end_i:
                continue
            u = ic - 19
            if u < 499:
                continue
            entry_px = P[ic + 1, j] if ic + 1 < N else np.nan
            mac = M[ic, j]
            if not np.isfinite(mac) or mac <= 0:
                continue
            # MA0 条件
            f90 = int(fc[ic - 1, j]) if ic > 0 else 0
            up_close = col[u]
            seg_hi = np.nanmax(col[u:ic + 1])
            fall = entry_px >= up_close
            weak = entry_px >= seg_hi * 0.90
            dist = (entry_px / mac - 1) * 100 if np.isfinite(entry_px) else np.nan
            ma0 = (f90 < 2) and fall and weak and np.isfinite(dist) and (0 <= dist <= 30)
            # 血统@u
            ddh = col[u] / hi500pre[u, j] - 1
            rl = col[u] / lo500[u, j] - 1
            br = below250[u, j]
            cD = np.isfinite(ddh) and ddh <= DEEP
            cB = np.isfinite(br) and br >= BELOW
            cR = np.isfinite(rl) and rl <= NEARLO
            blood = cD and cB and cR
            # 箱宽@u(用120日)
            blo = np.nanmin(col[u - 119:u + 1]); bhi = np.nanmax(col[u - 119:u + 1])
            rng = (bhi - blo) / np.nanmedian(col[u - 119:u + 1])
            if ma0:
                settle(ic, j, "MA0", cool_map)
                if blood:
                    settle(ic, j, "MA1", cool_map)
                if cD:
                    settle(ic, j, "MA_D", cool_map)
                if cB:
                    settle(ic, j, "MA_B", cool_map)
                if cR:
                    settle(ic, j, "MA_R", cool_map)
                if cD and cB:
                    settle(ic, j, "MA_DB", cool_map)
                if cD and cR:
                    settle(ic, j, "MA_DR", cool_map)
                if cB and cR:
                    settle(ic, j, "MA_BR", cool_map)
                if (not blood) and np.isfinite(rng) and rng <= BOX_RNG and BOX_LO <= br <= BOX_HI and np.isfinite(rl) and rl <= BOX_RISE:
                    settle(ic, j, "MA_BX", cool_map)
            # MA_FX：血统 + 放开假上穿（其余同MA0）
            if blood and fall and weak and np.isfinite(dist) and (0 <= dist <= 30):
                settle(ic, j, "MA_FX", cool_map)

    # ---- 箱顶派 V3.1 HOLD（向量化突破矩阵，仅遍历稀疏突破点）----
    box_base_prev = np.zeros_like(box_base)
    box_base_prev[1:, :] = box_base[:-1, :]
    with np.errstate(invalid="ignore"):
        bo_mat = (box_base_prev
                  & np.isfinite(box_hi_prev) & np.isfinite(amt20) & (amt20 > 0)
                  & (P > box_hi_prev * (1 + V3_BO_MARGIN))
                  & (av.values >= V3_VOL * amt20)
                  & (box_hi_prev < max250_prev * V3_NEWHI)
                  & (P <= box_hi_prev * (1 + V3_EXT)))
    bi, bj = np.where(bo_mat)
    log("箱顶突破原始触发点 %d" % len(bi))
    for b, j in zip(bi, bj):
        if b < start_i or b > end_i:
            continue
        top = box_hi_prev[b, j]; colj = P[:, j]
        kf = None
        for k in range(b + V3_KMIN, min(b + V3_KMAX, end_i) + 1):
            if colj[k] >= top * V3_HOLD and colj[k] <= top * 1.15:
                kf = k; break
        if kf is not None:
            settle(kf, int(j), "BOX_HOLD", cool_map)

    df = pd.DataFrame(recs)
    log("事件总数 %d，臂分布 %s" % (len(df), df.arm.value_counts().to_dict() if len(df) else {}))

    order = ["MA0", "MA1", "MA_D", "MA_B", "MA_R", "MA_DB", "MA_DR", "MA_BR", "MA_FX", "MA_BX", "BOX_HOLD"]
    rows = []
    for arm in order:
        sub = df[df.arm == arm] if len(df) else df
        if not len(sub):
            rows.append(dict(arm=arm, n=0)); continue
        row = dict(arm=arm, n=len(sub), n_month=sub.date.str[:6].nunique())
        for h in H:
            v = sub["x%d" % h].dropna()
            mser = sub.groupby(sub.date.str[:6])["x%d" % h].mean().dropna()
            t, nm = nw_t(mser.values, lag=6)
            row["x%d_mean" % h] = round(v.mean() * 100, 2)
            row["x%d_med" % h] = round(v.median() * 100, 2)
            row["x%d_win" % h] = round((v > 0).mean() * 100, 1)
            row["x%d_nwt" % h] = round(t, 2)
        rows.append(row)
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print("\n=== 统一严尺：入场=确认次日收盘 / 纯持有 / 超额=全市场等权 / 月度NW(lag6) ===")
    print(out.to_string(index=False))
    out.to_csv(r"D:/zcodesj/data/conch_bloodline_backtest_20261207.csv", index=False, encoding="utf-8-sig")
    df.to_csv(r"D:/zcodesj/data/conch_bloodline_events_20261207.csv", index=False, encoding="utf-8-sig")

    # 稳健性1：逐年 x60/x120（防单期行情撑起均值）
    print("\n=== 逐年超额均值pp（MA1/MA_BR/BOX_HOLD；看是否靠单一年份）===")
    df["year"] = df.date.str[:4]
    piv = {}
    for arm in ("MA0", "MA1", "MA_BR", "MA_FX", "BOX_HOLD"):
        s = df[df.arm == arm]
        piv[arm] = s.groupby("year")[["x60", "x120"]].mean() * 100
    ytab = pd.concat({k: v for k, v in piv.items()}, axis=1)
    print(ytab.round(2).to_string())

    # 稳健性2：t 对聚类/lag 的敏感性（朴素月 t vs NW3 vs NW6）
    print("\n=== t 敏感性（MA1 / BOX_HOLD）===")
    for arm in ("MA1", "BOX_HOLD"):
        s = df[df.arm == arm]
        for h in H:
            m = s.groupby(s.date.str[:6])["x%d" % h].mean().dropna().values * 100
            t_naive = m.mean() / (m.std(ddof=1) / np.sqrt(len(m)))
            t3, _ = nw_t(m / 100, lag=3)
            t6, _ = nw_t(m / 100, lag=6)
            print("  %-8s x%-3d 月数%3d 均值%+.2fpp | 朴素月t %+.2f | NW3 %+.2f | NW6 %+.2f"
                  % (arm, h, len(m), m.mean(), t_naive, t3, t6))
    log("→ data/conch_bloodline_backtest_20261207.csv + events.csv")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc(); sys.exit(1)
