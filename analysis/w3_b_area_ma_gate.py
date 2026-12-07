# -*- coding: utf-8 -*-
"""w3_b_area_ma_gate.py — W3: B区"年线下"门槛去留四臂回测（主人2026-12-07令）。

欠账: 并行V3曾测年线下埋伏基线 x60 -2.61pp t=-3.33，但从未测过去掉年线会怎样。
统一严尺（与所有前序回测一致）：
- qfq全宇宙00/30/60 剔ST剔银行 价≤30
- 月频截面（每月最后交易日采样，约月频）
- 入场=信号日次日收盘，持有60/120交易日
- 收益=个股qfq-全市场等权指数(共用benchmark parquet)
- 月度聚类+Newey-West lag6 t
四臂(唯一变量=年线相关条件):
  B_FULL   现行: 成熟底+现价<MA250+缩量+深跌+承压(线下≥60%)+离底≤50%
  B_NOBELOW 去掉"现价<MA250"
  B_NOPRESS 去掉"承压(线下≥60%)"
  B_PURE    两个年线条件全去: 成熟底+缩量+深跌+离底(纯位置/量能)
另报胜率(正超额占比)，因主人目标=胜率越高越好。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST = r"D:/zcodesj/data/st_history.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
BM = r"D:/zcodesj/data/candidate_rank_benchmark.parquet"
OUT = r"D:/zcodesj/data/w3_b_area_ma_gate.csv"
H = (60, 120)
PRICE_CAP = 30.0


def nw_t(x, lag=6):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    if len(x) < 8: return np.nan
    e = x - x.mean(); av = np.dot(e, e) / len(x)
    for l in range(1, lag + 1):
        av += (1 - l / (lag + 1)) * 2 * np.dot(e[l:], e[:-l]) / len(x)
    return x.mean() / np.sqrt(av / len(x)) if av > 0 else np.nan


def main():
    t0 = time.time()
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,volume,amount FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code,name FROM stock_info", con); con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    ind = dict(pd.read_sql("SELECT code,l1 FROM l1_member", con).itertuples(index=False, name=None)); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates)
    print("矩阵", pv.shape, dates[0], dates[-1])

    ma250 = pv.rolling(250, min_periods=250).mean()
    low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean()
    am250 = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250.replace(0, np.nan)
    below_mat = (pv < ma250).where(ma250.notna(), False)
    below250 = below_mat.rolling(250, min_periods=200).mean()
    pos250 = (pv - low250) / (pv.rolling(250, min_periods=200).max().shift(1) - low250)
    below = (pv < ma250).astype("float32")
    streak_d, run = {}, 0
    for i in range(n):
        col = below.values[i]; k = col.astype(np.int32); fc = np.zeros_like(k)
        run = (run + 1) * k
        streak_d[i] = run
    streak = pd.DataFrame(np.stack(list(streak_d.values())), index=dates, columns=pv.columns)

    # 月频采样点
    sample_idx = []
    for i in range(500, n - 2):
        if i == n - 1 or dates[i + 1][:6] != dates[i][:6]:
            sample_idx.append(i)
    print("月频样本点", len(sample_idx))

    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date")
    bm["idx"] = (1 + bm.ret.astype(float).fillna(0)).cumprod()
    bm = bm.set_index("date")["idx"]

    # 基础条件矩阵（各臂差异=年线相关）
    base = (
        (pos250 <= 0.7)
        & (low250.shift(40).notna())
        & (low250 >= low250.shift(40))
        & (shrink <= 0.80)
        & (pv / hi500p - 1.0 <= -0.25)
        & (pv / low500 - 1.0 <= 0.50)
        & (pv <= PRICE_CAP)
        & pv.notna()
    ).fillna(False)
    below_cond = (pv < ma250).where(ma250.notna(), False)
    pressure = (below250 >= 0.60) | (streak >= 60)

    arms = {
        "B_FULL": base & below_cond & pressure,
        "B_NOBELOW": base & pressure,
        "B_NOPRESS": base & below_cond,
        "B_PURE": base,
    }

    def fwd_ret(c, i0, h):
        k = i0 + h
        if k >= n: return np.nan
        v0, v1 = pv[c].iloc[i0], pv[c].iloc[k]
        d0, d1 = dates[i0], dates[k]
        if not (np.isfinite(v0) and np.isfinite(v1)) or v0 <= 0: return np.nan
        e0, e1 = bm.get(d0), bm.get(d1)
        if e0 is None or e1 is None: return np.nan
        return (v1 / v0 - 1) * 100 - (e1 / e0 - 1) * 100

    P, code_set = pv.values, set(pv.columns)
    out = []
    for arm, mask in arms.items():
        M = mask.values
        for i in sample_idx:
            cands = np.where(M[i])[0]
            for j in cands:
                c = pv.columns[j]
                if (c, dates[i]) in stset or "ST" in str(nmap.get(c, "")).upper(): continue
                if str(ind.get(c, "")) == "银行": continue
                for h in H:
                    ex = fwd_ret(c, i, h)
                    if np.isfinite(ex): out.append((arm, dates[i], c, h, ex))
    df = pd.DataFrame(out, columns=["arm", "date", "code", "h", "ex"])
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print("事件总数", len(df), "→", OUT)

    print("\n=== W3 四臂（月频NW t；超额pp；胜率=正超额占比）===")
    for arm in arms:
        sub = df[df.arm == arm]
        line = "  %-10s n=%d" % (arm, len(sub))
        for h in H:
            s = sub[sub.h == h]
            if len(s) < 20:
                line += " | h%d n少" % h; continue
            g = s.groupby(s.date.str[:6]).ex.mean().dropna()
            win = (s.ex > 0).mean() * 100
            line += " | h%d 均%+.2f t%+.2f 胜率%.0f%%(月%d)" % (h, s.ex.mean(), nw_t(g.values), win, len(g))
        print(line)
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
