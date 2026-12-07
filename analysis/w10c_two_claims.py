# -*- coding: utf-8 -*-
"""w10c_two_claims.py -- 外部量能材料最后两个可测主张（2026-12-08，零交易权）。

主张A（突破后回踩层）: 放量突破后缩量回踩不破=有效确认，缩量回踩后续强于放量回踩。
  事件=年线突破确认(first20)；T+5~T+30内首个回踩日(收盘<确认日收盘且回撤≥3%)；
  分组=回踩日量比(vr20)缩量<0.8 vs 放量≥1.2；结算=回踩日收盘入场后60日收益/触+20%。
主张B（下跌末期恐慌放量层）: 创60日新低时放量≥1.5x=恐慌赶底"最后一跌"，其后反弹强于缩量新低。
  事件=创60日新低；分组=当日量比≥1.5 vs ≤0.8；结算=次日收盘入场后60日收益/触+10%/+20%。
严尺: 全市场00/30/60剔ST银行30元, 月度NW t。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST = r"D:/zcodesj/data/st_history.db"
BM = r"D:/zcodesj/data/candidate_rank_benchmark.parquet"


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
    q = pd.read_sql("SELECT date,code,close,volume FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code,name FROM stock_info", con); con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates); P = pv.values
    ma250 = pv.rolling(250, min_periods=250).mean()
    ma20 = vv.rolling(20, min_periods=20).mean()
    vr20 = vv / ma20.replace(0, np.nan)
    lo60 = pv.rolling(60, min_periods=60).min()
    above = (pv > ma250).where(ma250.notna(), False)
    stand20 = above.rolling(20, min_periods=20).min() == 1
    first20 = stand20 & ~stand20.shift(1).fillna(False)
    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0); midx = (1 + bm).cumprod()

    def fwd60(c, i0):
        k = i0 + 60
        if k >= n: return np.nan
        v0, v1 = P[i0, j_idx.get((c, i0), np.nan)] if False else (None, None)
        return None

    # 用矩阵结算更快
    VR = vr20.values
    recsA, recsB = [], []
    cols = list(pv.columns)
    for j in range(pv.shape[1]):
        c = cols[j]
        nm = nmap.get(c, "")
        colA = first20.values[:, j]
        idxsA = np.where(colA)[0]
        for t in idxsA:
            if t < 520 or t + 90 >= n: continue
            d0 = dates[t]
            if (c, d0) in stset or "ST" in str(nm).upper(): continue
            conf_close = P[t, j]
            if not np.isfinite(conf_close) or conf_close <= 0: continue
            # 主张A: 找 T+5..T+30 内首个回踩日(收盘<确认日收盘×0.97)
            pb = None
            for k in range(t + 5, min(t + 31, n)):
                if np.isfinite(P[k, j]) and P[k, j] < conf_close * 0.97:
                    pb = k; break
            if pb is None or pb + 60 >= n: continue
            d1 = dates[pb]
            if (c, d1) in stset: continue
            v = VR[pb, j]
            if not np.isfinite(v) or ma20.values[pb, j] <= 0: continue
            e = P[pb, j]
            win = P[pb + 1:pb + 61, j]; win = win[np.isfinite(win)]
            if len(win) < 20: continue
            mfe = (win.max() / e - 1) * 100; ret = (win[-1] / e - 1) * 100
            e0, e1 = midx.iloc[pb], midx.iloc[pb + 60]
            ex = ret - (e1 / e0 - 1) * 100
            grp = "SHRINK" if v < 0.8 else ("VOL" if v >= 1.2 else "MID")
            recsA.append((d1, grp, ex, mfe, (mfe >= 20)))
        # 主张B: 创60日新低日
        lows = np.where(P[:, j] <= lo60.values[:, j])[0]
        lastl = -999
        for t in lows:
            if t < 520 or t + 61 >= n: continue
            if t - lastl < 10: continue
            lastl = t
            d0 = dates[t]
            if (c, d0) in stset or "ST" in str(nm).upper(): continue
            v = VR[t, j]
            if not np.isfinite(v): continue
            if not (v >= 1.5 or v <= 0.8): continue
            e0 = t + 1
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + 61, j]; win = win[np.isfinite(win)]
            if len(win) < 20: continue
            mfe = (win.max() / entry - 1) * 100; ret = (win[-1] / entry - 1) * 100
            e0b, e1b = midx.iloc[e0], midx.iloc[e0 + 60]
            ex = ret - (e1b / e0b - 1) * 100
            grp = "PANIC" if v >= 1.5 else "QUIET"
            recsB.append((d0, grp, ex, mfe, (mfe >= 20)))
    dfa = pd.DataFrame(recsA, columns=["date", "grp", "ex60", "mfe", "hit20"])
    dfb = pd.DataFrame(recsB, columns=["date", "grp", "ex60", "mfe", "hit20"])
    dfa.to_csv(r"D:/zcodesj/data/w10c_claimA_pullback.csv", index=False, encoding="utf-8-sig")
    dfb.to_csv(r"D:/zcodesj/data/w10c_claimB_capitulation.csv", index=False, encoding="utf-8-sig")

    print("=== 主张A: 突破后回踩 缩量vs放量（回踩日收盘入场, 60日）===")
    for grp in ("SHRINK", "MID", "VOL"):
        s = dfa[dfa.grp == grp]
        if len(s) < 50: continue
        g = s.groupby(s.date.str[:6]).ex60.mean().dropna()
        print("  %-7s n=%-6d 超60均%+.2fpp t%+.2f 触+20%%:%4.1f%%" % (
            grp, len(s), s.ex60.mean(), nw_t(g.values), (s.mfe >= 20).mean() * 100))
    print("\n=== 主张B: 创60日新低 恐慌放量vs缩量阴跌（次日收盘入场, 60日）===")
    for grp in ("QUIET", "PANIC"):
        s = dfb[dfb.grp == grp]
        if len(s) < 50: continue
        g = s.groupby(s.date.str[:6]).ex60.mean().dropna()
        print("  %-7s n=%-6d 超60均%+.2fpp t%+.2f 触+10%%:%4.1f%% 触+20%%:%4.1f%%" % (
            grp, len(s), s.ex60.mean(), nw_t(g.values), (s.mfe >= 10).mean() * 100, (s.mfe >= 20).mean() * 100))
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
