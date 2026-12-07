# -*- coding: utf-8 -*-
"""w7_right_tail.py — 目标=抓大涨(右尾), 非胜率（主人2026-12-07定: 选股要能涨能大涨, -8%硬止损）。

指标（信号日次日收盘入场）:
  MFE60/120 = 入场后60/120日内 个股最大浮盈%（(区间最高/入场价-1)*100，相对市场的右尾另报）
  触及率: MFE≥10/20/30/50% 的事件占比 = "抓到大涨的概率"（核心KPI）
  -8%止损: 60日内最低≤-8%即触发（个股原始收益），触发率
  期望: 用-8%截断亏损 + MFE简化止盈的粗盈亏比（参考非精确）
因子切法(底池=B_PURE):
  PURE全体 / RS60≥80% / RS60≥90% / 深度超卖(deep≤-40%) / 缩量极致(≤0.6) /
  小市值 / 低离底(≤30%) / 业绩预告预增(如有)
严尺: 月频截面,剔ST银行≤30元。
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
H = 60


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
    dates = list(pv.index); n = len(dates); P = pv.values

    ma250 = pv.rolling(250, min_periods=250).mean()
    low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1)
    low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20).mean(); am250 = av.rolling(250).mean(); shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1); pos250 = (pv - low250) / (hi250p - low250)
    base = ((pos250 <= 0.7) & low250.shift(40).notna() & (low250 >= low250.shift(40))
            & (shrink <= 0.80) & (pv / hi500p - 1 <= -0.25) & (pv / low500 - 1 <= 0.50)
            & (pv <= 30) & pv.notna()).fillna(False)
    deep = pv / hi500p - 1
    near = pv / low500 - 1
    # 60日RS
    bm = pd.read_parquet(r"D:/zcodesj/data/candidate_rank_benchmark.parquet"); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0); midx = (1 + bm).cumprod()
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)

    sample = [i for i in range(500, n - H - 1) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    B = base.values
    rows = []
    for i in sample:
        cands = np.where(B[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; v = np.isfinite(r60)
        o = np.argsort(r60[v]); ranks = np.empty(v.sum(), int); ranks[o] = np.arange(v.sum())
        pct = ranks / max(v.sum() - 1, 1); cv = cands[v]
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            if (c, dates[i]) in stset or "ST" in str(nmap.get(c, "")).upper() or str(ind.get(c, "")) == "银行": continue
            e0 = i + 1
            if e0 + H >= n: continue
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + H + 1, j]
            win = win[np.isfinite(win)]
            if len(win) < 20: continue
            mfe = (win.max() / entry - 1) * 100
            mae = (win.min() / entry - 1) * 100
            end60 = (P[e0 + H, j] / entry - 1) * 100 if np.isfinite(P[e0 + H, j]) else np.nan
            rows.append((dates[i], c, float(deep.values[i][j]), float(near.values[i][j]),
                         float(shrink.values[i][j]), float(pct[ri]), mfe, mae, end60))
    df = pd.DataFrame(rows, columns=["date", "code", "deep", "near", "shrink", "rs", "mfe60", "mae60", "ret60"])
    df.to_csv(r"D:/zcodesj/data/w7_right_tail.csv", index=False, encoding="utf-8-sig")
    print("事件", len(df))

    def rep(name, s):
        n = len(s)
        if n < 100: print("  %-16s n少(%d)" % (name, n)); return
        hit10 = (s.mfe60 >= 10).mean() * 100; hit20 = (s.mfe60 >= 20).mean() * 100
        hit30 = (s.mfe60 >= 30).mean() * 100; hit50 = (s.mfe60 >= 50).mean() * 100
        stop8 = (s.mae60 <= -8).mean() * 100
        print("  %-16s n=%-6d | MFE均%5.1f | 触+10:%4.1f%% +20:%4.1f%% +30:%4.1f%% +50:%4.1f%% | -8%%止损:%4.1f%% | 60日收均%+.2f" % (
            name, n, s.mfe60.mean(), hit10, hit20, hit30, hit50, stop8, s.ret60.mean()))

    print("\n=== 右尾触及率（60日内最大浮盈）===")
    rep("PURE全体", df)
    rep("RS60≥80%", df[df.rs >= 0.80])
    rep("RS60≥90%", df[df.rs >= 0.90])
    rep("深度超卖deep≤-40%", df[df.deep <= -0.40])
    rep("deep≤-40+RS80", df[(df.deep <= -0.40) & (df.rs >= 0.80)])
    rep("缩量极致≤0.6", df[df.shrink <= 0.60])
    rep("离底近≤20%", df[df.near <= 0.20])
    rep("离底≤20+RS80", df[(df.near <= 0.20) & (df.rs >= 0.80)])
    rep("RS90+deep≤-40", df[(df.rs >= 0.90) & (df.deep <= -0.40)])
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
