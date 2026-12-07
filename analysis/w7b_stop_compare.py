# -*- coding: utf-8 -*-
"""w7b_stop_compare.py — 五种止损在冠军组(深跌<=40%+RS60前10%)的实际表现。

主人目标=抓大涨(MFE右尾)。W7a已证固定-8%砍掉52%的后续大涨。
逐日路径模拟(信号次日收盘入场,持有60日):
  stop-8/12/15: 收盘触及阈值当日按阈值价止损(简化:按阈值价,保守)
  ATR-2: 止损=入场-2×ATR20(20日真实波幅均值,用日收益std×close近似,数据无high/low)
  time-20: 不看价格,持有满20日平仓(避开阴跌,放弃右尾)
  hold: 不止损,持有满60日(基准)
输出(60日/或止损): 平均收益、胜率、止损率、+20/+30右尾保留率、期望盈亏比。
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
    ret1 = pv.pct_change()
    atr20 = (ret1.rolling(20, min_periods=20).std() * pv)   # 日收益std×价格≈日均波幅
    ma250 = pv.rolling(250, min_periods=250).mean(); low250 = pv.rolling(250, min_periods=200).min()
    hi500p = pv.rolling(500, min_periods=400).max().shift(1); low500 = pv.rolling(500, min_periods=400).min()
    am20 = av.rolling(20).mean(); am250 = av.rolling(250).mean(); shrink = am20 / am250.replace(0, np.nan)
    hi250p = pv.rolling(250, min_periods=200).max().shift(1); pos250 = (pv - low250) / (hi250p - low250)
    base = ((pos250 <= 0.7) & low250.shift(40).notna() & (low250 >= low250.shift(40))
            & (shrink <= 0.80) & (pv / hi500p - 1 <= -0.25) & (pv / low500 - 1 <= 0.50)
            & (pv <= 30) & pv.notna()).fillna(False)
    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str); bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0)
    midx = (1 + bm).cumprod()
    rs60 = (pv / pv.shift(60) - 1).sub(midx / midx.shift(60) - 1, axis=0)
    deep = pv / hi500p - 1
    sample = [i for i in range(500, n - H - 1) if i == n - 1 or dates[i + 1][:6] != dates[i][:6]]
    B = base.values; ATR = atr20.values
    recs = []
    for i in sample:
        cands = np.where(B[i])[0]
        if len(cands) < 10: continue
        r60 = rs60.values[i][cands]; v = np.isfinite(r60)
        if v.sum() < 10: continue
        o = np.argsort(r60[v]); ranks = np.empty(v.sum(), int); ranks[o] = np.arange(v.sum()); pct = ranks / max(v.sum() - 1, 1); cv = cands[v]
        for ri, j in enumerate(cv):
            c = pv.columns[j]
            if (c, dates[i]) in stset or "ST" in str(nmap.get(c, "")).upper() or str(ind.get(c, "")) == "银行": continue
            if not (pct[ri] >= 0.90 and float(deep.values[i][j]) <= -0.40): continue
            e0 = i + 1
            if e0 + H >= n: continue
            entry = P[e0, j]
            if not np.isfinite(entry) or entry <= 0: continue
            win = P[e0 + 1:e0 + H + 1, j]
            atr = ATR[e0, j]
            atr_stop = entry - 2 * atr if np.isfinite(atr) and atr > 0 else entry * 0.92
            # 各策略路径
            def run(stop_pct=None, stop_price=None, max_hold=H):
                for t in range(min(max_hold, len(win))):
                    px = win[t]
                    if not np.isfinite(px): continue
                    if stop_pct is not None and px <= entry * (1 + stop_pct):
                        return (stop_pct * 100, True)
                    if stop_price is not None and px <= stop_price:
                        return ((stop_price / entry - 1) * 100, True)
                last = win[min(max_hold, len(win)) - 1]
                return ((last / entry - 1) * 100 if np.isfinite(last) else np.nan, False)
            r8 = run(stop_pct=-0.08); r12 = run(stop_pct=-0.12); r15 = run(stop_pct=-0.15)
            ratr = run(stop_price=atr_stop); rtime = run(max_hold=20); rhold = run()
            recs.append((r8[0], r8[1], r12[0], r12[1], r15[0], r15[1], ratr[0], ratr[1], rtime[0], rtime[1], rhold[0]))
    df = pd.DataFrame(recs, columns=["r8", "s8", "r12", "s12", "r15", "s15", "ratr", "satr", "rtime", "stime", "rhold"])
    df.to_csv(r"D:/zcodesj/data/w7b_stop_compare.csv", index=False, encoding="utf-8-sig")
    n = len(df); print("冠军组事件 n=%d" % n)
    print("%-12s %8s %7s %8s %10s" % ("止损方案", "平均收益", "胜率", "止损率", "盈亏均(赢/输)"))
    def show(name, r, s):
        wins, losses = r[r > 0], r[r < 0]
        aw = wins.mean() if len(wins) else 0; al = losses.mean() if len(losses) else 0
        print("%-12s %+7.2f%% %6.1f%% %7.1f%%  赢均%+.1f/输均%.1f 比值%.2f" % (
            name, r.mean(), (r > 0).mean() * 100, s.mean() * 100, aw, al, abs(aw / al) if al else 0))
    show("固定-8%", df.r8, df.s8.astype(int))
    show("固定-12%", df.r12, df.s12.astype(int))
    show("固定-15%", df.r15, df.s15.astype(int))
    show("ATR-2", df.ratr, df.satr.astype(int))
    show("时间20日", df.rtime, df.stime.astype(int))
    show("持有60日", df.rhold, pd.Series([0] * n))
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
