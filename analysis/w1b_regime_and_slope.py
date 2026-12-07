# -*- coding: utf-8 -*-
"""w1b_regime_and_slope.py — W1补: 市场宽度环境 + 年线斜率 对胜率的影响。

W2证RS只提均值不提胜率(卡42%)。本脚本测两个可能打开胜率天花板的因子:
1) 市场宽度=当日全市场close>MA250占比, 闸≥40%(海螺环境闸) vs <40%
2) 年线斜率=MA250[今]-MA250[20日前], 向上 vs 走平/向下(温斯坦:只买年线拐头向上)
底池=B_PURE; 在最佳RS臂(RS60≥80%)与全体上分环境/斜率报胜率。
严尺同前。目标=胜率。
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
H = (60, 120); PRICE_CAP = 30.0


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
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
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

    ma250 = pv.rolling(250, min_periods=250).mean()
    low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20, min_periods=20).mean(); am250 = av.rolling(250, min_periods=250).mean()
    shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1)
    pos250 = (pv - low250) / (hi250p - low250)
    base = ((pos250 <= 0.7) & low250.shift(40).notna() & (low250 >= low250.shift(40))
            & (shrink <= 0.80) & (pv / hi500p - 1 <= -0.25) & (pv / low500 - 1 <= 0.50)
            & (pv <= PRICE_CAP) & pv.notna()).fillna(False)

    # 市场宽度=全宇宙close>MA250占比（剔除空MA；前250日分母为0时记NaN）
    above = (pv > ma250).where(ma250.notna())
    n_valid = ma250.notna().sum(axis=1).replace(0, np.nan)
    breadth = above.sum(axis=1) / n_valid
    # 年线斜率（个股）= MA250今/20日前-1
    slope = ma250 / ma250.shift(20) - 1

    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str); bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0)
    midx = (1 + bm).cumprod()
    mkt60 = midx / midx.shift(60) - 1
    rs60 = (pv / pv.shift(60) - 1).sub(mkt60, axis=0)

    sample_idx = [i for i in range(500, n - 2) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    out = []
    B = base.values
    for i in sample_idx:
        cands = np.where(B[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; valid = np.isfinite(r60)
        if valid.sum() < 10: continue
        order = np.argsort(r60[valid]); ranks = np.empty(valid.sum(), int); ranks[order] = np.arange(valid.sum())
        pct = ranks / max(valid.sum() - 1, 1)
        cv = cands[valid]
        br_i = float(breadth.iloc[i])
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            if (c, dates[i]) in stset or "ST" in str(nmap.get(c, "")).upper(): continue
            if str(ind.get(c, "")) == "银行": continue
            sl = float(slope.values[i][j]); sl_up = np.isfinite(sl) and sl > 0
            for h in H:
                k = i + h
                if k >= n: continue
                v0, v1 = pv[c].iloc[i], pv[c].iloc[k]
                e0, e1 = midx.iloc[i], midx.iloc[k]
                if not (np.isfinite(v0) and np.isfinite(v1)) or v0 <= 0: continue
                ex = (v1 / v0 - 1) * 100 - (e1 / e0 - 1) * 100
                out.append((dates[i], c, h, ex, pct[ri], br_i, int(br_i >= 0.40), int(sl_up)))
    df = pd.DataFrame(out, columns=["date", "code", "h", "ex", "rs", "breadth", "wide", "slope_up"])
    df.to_csv(r"D:/zcodesj/data/w1b_regime_slope.csv", index=False, encoding="utf-8-sig")
    print("事件", len(df))

    def rep(name, sub):
        for h in H:
            s = sub[sub.h == h]
            if len(s) < 20: continue
            g = s.groupby(s.date.str[:6]).ex.mean().dropna()
            print("  %-22s h%-3d n=%-6d 均%+.2f t%+.2f 胜率%.0f%%(月%d)" % (
                name, h, len(s), s.ex.mean(), nw_t(g.values), (s.ex > 0).mean() * 100, len(g)))

    print("\n=== 市场宽度环境（全体底池）===")
    rep("宽度<40%(弱市)", df[df.wide == 0])
    rep("宽度≥40%(强市)", df[df.wide == 1])
    print("\n=== RS60≥80% 分环境 ===")
    d80 = df[df.rs >= 0.80]
    rep("RS80+宽度<40%", d80[d80.wide == 0])
    rep("RS80+宽度≥40%", d80[d80.wide == 1])
    print("\n=== 年线斜率（全体底池）===")
    rep("年线走平/向下", df[df.slope_up == 0])
    rep("年线拐头向上", df[df.slope_up == 1])
    print("\n=== 三重共振: RS80+宽度≥40%+年线向上 ===")
    rep("三重共振", d80[(d80.wide == 1) & (d80.slope_up == 1)])
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
