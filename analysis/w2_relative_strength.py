# -*- coding: utf-8 -*-
"""w2_relative_strength.py — W2: 相对强度RS因子能否提高胜率（主人2026-12-07令：胜率越高越好）。

CANSLIM/Minervini SEPA灵魂=买"强中强"(相对大盘强、板块内强)，不接飞刀。
海螺法缺这块。W3已证年线条件对胜率无影响(全42-43%)。
底池=B_PURE(W3最干净:成熟底+缩量+深跌+离底,不含年线)，叠加RS分组。
RS定义: 个股N日收益 - 全市场等权N日收益(信号日截面分位)。
严尺同W3: 月频截面/次日收盘入场/60+120日/月度NW/剔ST银行≤30元。
臂:
  PURE     底池全体
  RS60≥50/70/80/90  60日RS截面分位门槛
  RS_IMPROVE        RS60 > RS120 (强度在改善=拐头向上)
目标指标=胜率(正超额占比)+均值+t。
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
OUT = r"D:/zcodesj/data/w2_relative_strength.csv"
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
    print("矩阵", pv.shape)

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

    # RS: 个股N日收益 - 大盘N日收益（.sub axis=0 按日期行广播，否则Series按列对齐→全NaN）
    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str); bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0)
    midx = (1 + bm).cumprod()
    mkt60 = midx / midx.shift(60) - 1
    mkt120 = midx / midx.shift(120) - 1
    rs60 = (pv / pv.shift(60) - 1).sub(mkt60, axis=0)
    rs120 = (pv / pv.shift(120) - 1).sub(mkt120, axis=0)

    sample_idx = [i for i in range(500, n - 2) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]

    def fwd(c, i0, h):
        k = i0 + h
        if k >= n: return np.nan
        v0, v1 = pv[c].iloc[i0], pv[c].iloc[k]
        e0, e1 = midx.iloc[i0], midx.iloc[k]
        if not (np.isfinite(v0) and np.isfinite(v1)) or v0 <= 0: return np.nan
        return (v1 / v0 - 1) * 100 - (e1 / e0 - 1) * 100

    out = []
    B = base.values
    for i in sample_idx:
        cands = np.where(B[i])[0]
        if len(cands) == 0: continue
        # RS60 截面分位(只在底池内排名)
        r60 = rs60.values[i][cands]
        valid = np.isfinite(r60)
        if valid.sum() < 10: continue
        order = np.argsort(r60[valid])
        ranks = np.empty(valid.sum(), int); ranks[order] = np.arange(valid.sum())
        pct = ranks / max(valid.sum() - 1, 1)
        cand_valid = cands[valid]
        r60v = r60[valid]; r120v = rs120.values[i][cand_valid]
        for rank_i, j in enumerate(cand_valid):
            c = pv.columns[j]
            if (c, dates[i]) in stset or "ST" in str(nmap.get(c, "")).upper(): continue
            if str(ind.get(c, "")) == "银行": continue
            p = pct[rank_i]; improve = np.isfinite(r120v[rank_i]) and r60v[rank_i] > r120v[rank_i]
            for h in H:
                ex = fwd(c, i, h)
                if np.isfinite(ex): out.append((dates[i], c, h, ex, p, int(improve)))
    df = pd.DataFrame(out, columns=["date", "code", "h", "ex", "rs60pct", "improve"])
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print("事件", len(df))

    def report(name, sub):
        line = "  %-12s n=%d" % (name, len(sub))
        for h in H:
            s = sub[sub.h == h]
            if len(s) < 20: line += " | h%d 样本少" % h; continue
            g = s.groupby(s.date.str[:6]).ex.mean().dropna()
            line += " | h%d 均%+.2f t%+.2f 胜率%.0f%%" % (h, s.ex.mean(), nw_t(g.values), (s.ex > 0).mean() * 100)
        print(line)

    print("\n=== W2 RS分组（底池=B_PURE）===")
    report("PURE全体", df)
    for th in (0.50, 0.70, 0.80, 0.90):
        report("RS60≥%d%%" % (th * 100), df[df.rs60pct >= th])
    report("RS改善(60>120)", df[df.improve == 1])
    report("RS≥80%且改善", df[(df.rs60pct >= 0.80) & (df.improve == 1)])
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
