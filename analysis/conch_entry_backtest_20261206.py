# -*- coding: utf-8 -*-
"""海螺式入场系统历史回测（PREREG_CONCH_ENTRY_BACKTEST_20261206.md 冻结口径）。

入场：上穿年线+量能1.5x+站稳3日的确认日收盘买入，入场时 R1 须成立。
卖出：-8% 硬止损（收盘口径），无止盈无再入场。
对照：上穿年线但不满足 R1/量能 的入场（同日聚类）。
指标：T+60/120/250 收盘收益、止损命中率、聚类超额 t。
"""
import sqlite3
import sys
import io
import os

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
ST_DB = r"D:\zcodesj\data\st_history.db"

HORIZONS = (60, 120, 250)
STOP = 0.92
COOLDOWN = 60
POS_MAX = 0.70
START = "20160101"


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE date>='20140101' AND (code LIKE '00%' OR code LIKE '30%' "
                    "OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))

    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
    dates = pv.index
    n_all = len(dates)
    dpos = {d: i for i, d in enumerate(dates)}
    print(f"矩阵 {pv.shape}，{dates[0]}~{dates[-1]}")

    ma250 = pv.rolling(250, min_periods=250).mean()
    above = (pv > ma250).where(ma250.notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    v20 = vv.rolling(20, min_periods=20).mean()
    volok = vv >= 1.5 * v20

    # 全市场等权前瞻收益（基准）
    ret1 = pv.pct_change(fill_method=None)
    mkt = ret1.mean(axis=1)
    nav = (1 + mkt).cumprod()
    fwd_mkt = {h: (nav.shift(-h) / nav - 1) for h in HORIZONS}

    entries = []   # (date, code, entry, qualified)
    groups = {c: g for c, g in q.groupby("code", sort=False)}
    last_i_by_code = {}
    for c in groups:
        if c not in pv.columns:
            continue
        above_c = above[c].values
        cross_c = cross[c].values
        volok_c = volok[c].values
        ma_c = ma250[c].values
        cl = pv[c].values
        n = len(cl)
        first_valid = int(np.argmax(~np.isnan(cl)))
        for i in range(250, n - 3):
            d = dates[i]
            if not (cross_c[i] and volok_c[i]):
                continue
            if not (above_c[i] and above_c[i + 1] and above_c[i + 2]):
                continue
            if pd.isna(ma_c[i]):
                continue
            if (d, c) in stset:
                continue
            if i - first_valid < 250:
                continue
            if i - last_i_by_code.get(c, -10 ** 9) < COOLDOWN:
                continue
            # R1（用 T 日信息）
            w = cl[max(0, i - 249): i + 1]
            lo = float(np.nanmin(w))
            lo_i = int(np.nanargmin(w))            # 窗口内低点位置
            lo_days_from_end = len(w) - 1 - lo_i   # 低点距今
            hi = float(np.nanmax(w))
            pos = (cl[i] - lo) / (hi - lo) if hi > lo else np.nan
            r1_ok = (lo_days_from_end >= 40) and (pos <= POS_MAX)
            last_i_by_code[c] = i
            e = i + 2                              # 站稳第3日 = 确认日
            if e >= n:
                continue
            entry = cl[e]
            if not entry or entry <= 0 or np.isnan(entry):
                continue
            entries.append(dict(date=str(dates[e]), code=c, entry=float(entry),
                                r1=bool(r1_ok), cross_day=str(d)))

    df = pd.DataFrame(entries)
    print(f"总信号（确认入场）{len(df)} ｜ R1合格 {int(df.r1.sum())} ｜ 不合格 {int((~df.r1).sum())}")

    # 逐条结算：-8%止损 + 固定期限
    pos_map = {}
    recs = []
    for r in df.itertuples():
        if r.code not in pv.columns:
            continue
        cl = pv[r.code].values
        i0 = dpos[r.date]
        entry = r.entry
        # 止损：入场后首个收盘 <= entry*STOP
        stop_i = None
        for j in range(i0 + 1, min(i0 + 250, len(cl))):
            cc = cl[j]
            if not np.isnan(cc) and cc <= entry * STOP:
                stop_i = j
                break
        rec = dict(date=r.date, code=r.code, r1=r.r1, entry=entry)
        for h in HORIZONS:
            j = i0 + h
            if j < len(cl) and not np.isnan(cl[j]):
                ret = cl[j] / entry - 1
                if stop_i is not None and stop_i <= j:
                    ret = cl[stop_i] / entry - 1
                rec[f"r{h}"] = ret
            else:
                rec[f"r{h}"] = np.nan
        rec["stop_hit"] = bool(stop_i is not None)
        rec["stop_day"] = (stop_i - i0) if stop_i is not None else np.nan
        recs.append(rec)
    out = pd.DataFrame(recs)
    out["date"] = out["date"].astype(str)

    def report(sub, title):
        sub = sub.dropna(subset=["r120"])
        if len(sub) < 30:
            print(f"{title}: 样本不足({len(sub)})")
            return
        # 按信号日聚类
        g = sub.groupby("date")[["r60", "r120", "r250"]].mean()
        print(f"\n{title}")
        print(f"  入场数 {len(sub)} / 信号日 {g.shape[0]}")
        for h in HORIZONS:
            col = f"r{h}"
            v = sub[col].dropna()
            gd = g[col].dropna() * 100
            t = gd.mean() / (gd.std() / np.sqrt(len(gd))) if gd.std() > 0 else np.nan
            bm = fwd_mkt[h].reindex(g.index).dropna() * 100
            ex = gd - bm
            te = ex.mean() / (ex.std() / np.sqrt(len(ex))) if ex.std() > 0 else np.nan
            print(f"  T+{h}: 胜率{(v>0).mean()*100:.1f}% 均值{v.mean()*100:+.1f}% "
                  f"中位{v.median()*100:+.1f}% ｜ 聚类超额{ex.mean():+.2f}pp (t={te:+.2f})")
        sh = sub.stop_hit.mean() * 100
        print(f"  -8%止损命中率 {sh:.1f}%")
        b120 = (sub.r120 > 0.5).mean() * 100
        b200 = (sub.r120 > 2.0).mean() * 100
        print(f"  T+120 涨≥50%: {b120:.1f}% ｜ 涨≥200%: {b200:.1f}%")

    report(out[out.r1], "R1 合格入场（本系统的真实信号）")
    report(out[~out.r1], "对照：上穿年线但不满足 R1/量能")
    print("\n（口径冻结于 reports/PREREG_CONCH_ENTRY_BACKTEST_20261206.md；成本未计；无再入场口径）")


if __name__ == "__main__":
    main()
