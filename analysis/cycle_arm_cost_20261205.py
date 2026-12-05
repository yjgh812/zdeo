# -*- coding: utf-8 -*-
"""三臂稳健性补充：分年度收益、样本前后半段、换手率与成本敏感性。

不做成本统计的月度策略结果不可用于决策——15 只月月换仓，双边成本按 0.3%/0.5%/1.0% 三档测。
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
PIT = r"D:\zcodesj\factor_pit.db"
STDB = r"D:\zcodesj\data\st_history.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v7.parquet"
STALE = 400


def perf(s):
    s = s.dropna()
    if len(s) < 12:
        return None
    nav = (1 + s).cumprod()
    yrs = len(s) / 12.0
    return dict(total=(nav.iloc[-1] - 1) * 100,
                cagr=(nav.iloc[-1] ** (1 / yrs) - 1) * 100,
                sharpe=(s.mean() * 12) / (s.std() * np.sqrt(12)) if s.std() > 0 else np.nan,
                mdd=(nav / nav.cummax() - 1).min() * 100)


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.pb.notna() & (d.pb > 0) & (d.pb < 100) & d.行业.notna()].copy()
    d = d.sort_values(["code", "ym"]).reset_index(drop=True)
    pct = np.full(len(d), np.nan)
    for _, gg in d.groupby("code", sort=False):
        v, idx = gg["pb"].values, gg.index.values
        for i in range(len(v)):
            h = v[:i]
            h = h[~np.isnan(h)]
            if len(h) >= 12 and not np.isnan(v[i]):
                pct[idx[i]] = (h < v[i]).mean() * 100
    d["pb_in"] = d.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    eps = pd.read_sql("SELECT code, report_date, basic_eps FROM stock_financial "
                      "WHERE report_date>='20150101'", con)
    con.close()
    eps["code"] = eps["code"].astype(str).str.zfill(6)
    eps["rd"] = eps["report_date"].astype(str).str.zfill(8)
    eps = eps.drop_duplicates(["code", "rd"]).sort_values(["code", "rd"])
    eps["eps_p1"] = eps.groupby("code")["basic_eps"].shift(1)
    d = d.merge(eps[["code", "rd", "basic_eps", "eps_p1"]], on=["code", "rd"], how="left")

    con = sqlite3.connect(f"file:{PIT}?mode=ro", uri=True)
    f = pd.read_sql("""SELECT code, report_date, pit_avail_date, ep, bp, ref_close
                       FROM stock_factors_fundamental_pit_v2
                       WHERE report_date>=20150101 AND ep IS NOT NULL AND bp IS NOT NULL""", con)
    con.close()
    f["code"] = f["code"].astype(str).str.zfill(6)
    f["rd"] = f["report_date"].astype(str).str.zfill(8)
    f["avail"] = f["pit_avail_date"].astype(str).str.zfill(8)
    f = f[(f.avail.str.len() == 8) & (f.ref_close > 0)].drop_duplicates(["code", "rd"])
    f["eps_abs"] = f.ep * f.ref_close
    f["bps_abs"] = f.bp * f.ref_close
    f = f.sort_values(["code", "avail", "rd"])

    rows = []
    for ym, me in d.groupby("ym").date.max().items():
        f_m = f[f.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1)
        st = (pd.to_datetime(str(me), format="%Y%m%d")
              - pd.to_datetime(last.rd, format="%Y%m%d")).dt.days
        last = last[st <= STALE][["code", "eps_abs", "bps_abs"]].copy()
        last["ym"] = ym
        rows.append(last)
    d = d.merge(pd.concat(rows, ignore_index=True), on=["code", "ym"], how="left")
    d = d[d.eps_abs.notna() & d.bps_abs.notna()].copy()
    d["ep_t"] = d.eps_abs / d.raw_close
    d["bp_t"] = d.bps_abs / d.raw_close

    con = sqlite3.connect(f"file:{STDB}?mode=ro", uri=True)
    stt = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2", con)
    con.close()
    stt["code"] = stt["code"].astype(str).str.zfill(6)
    stt["ym"] = stt["date"].astype(str).str[:6]
    stg = stt.groupby(["code", "ym"])["is_st"].max()
    d = d.merge(stg.rename("stf"), left_on=["code", "ym"], right_index=True, how="left")
    d["is_st"] = d.stf.fillna(0).astype(int)
    d.drop(columns=["stf"], inplace=True)

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("""SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20160101'
                       AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')""", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q["ym"] = q["date"].str[:6]
    qm = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "close"]].sort_values(["code", "ym"])
    qm["ret1m"] = qm.groupby("code")["close"].shift(-1) / qm["close"] - 1
    d = d.merge(qm[["code", "ym", "ret1m"]], on=["code", "ym"], how="left")

    pg = d.profit_growth.clip(-200, 300)
    pgp = d.profit_growth_p1.clip(-200, 300)
    d["sig"] = ((d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
                & (pg > pgp) & (d.basic_eps > 0) & (d.eps_p1 > 0))

    u = d[(d.raw_close <= 30) & (d.raw_close >= 3) & (d.is_st == 0)
          & d.ret1m.notna() & (d.ym >= "201606")].copy()
    u["r_ep"] = u.groupby("ym")["ep_t"].rank(pct=True)
    u["r_bp"] = u.groupby("ym")["bp_t"].rank(pct=True)
    u["bpep"] = (u.r_ep + u.r_bp) / 2

    series = {k: [] for k in ["A", "B", "C", "D", "BM"]}
    hold = {k: {} for k in ["A", "B", "C", "D"]}
    turnover = {k: [] for k in ["A", "B", "C", "D"]}

    for ym, g in u.groupby("ym"):
        g = g.sort_values("bpep", ascending=False)
        if len(g) < 50:
            continue
        picks = {}
        picks["A"] = list(g.head(15).code)
        pool = g.head(60)
        p = list(pool[pool.sig].head(15).code)
        if len(p) < 15:
            p += list(pool[~pool.code.isin(p)].head(15 - len(p)).code)
        picks["B"] = p
        picks["C"] = list(g[g.sig].sort_values("pb_in").head(15).code)
        picks["D"] = list(g[g.sig].head(15).code)
        for k, cs in picks.items():
            prev = hold[k].get("last", set())
            cur = set(cs)
            if prev:
                turnover[k].append(1 - len(cur & prev) / max(len(cur), 1))
            hold[k]["last"] = cur
            sub = g[g.code.isin(cs)]
            series[k].append((ym, sub.ret1m.mean() if len(sub) else np.nan))
        series["BM"].append((ym, g.ret1m.mean()))

    S = {k: pd.Series(dict(v)).sort_index() for k, v in series.items()}

    print("=== 分年度收益（%）===")
    yrs = sorted(set(i[:4] for i in S["A"].index))
    print(f"{'年':<6}{'A生产':>8}{'B生产+信号':>11}{'C只信号':>9}{'D交集':>8}{'基准':>8}")
    for y in yrs:
        row = [S[k][S[k].index.str[:4] == y] for k in ["A", "B", "C", "D", "BM"]]
        val = [((1 + x).prod() - 1) * 100 if len(x) else np.nan for x in row]
        print(f"{y:<6}{val[0]:>8.1f}{val[1]:>11.1f}{val[2]:>9.1f}{val[3]:>8.1f}{val[4]:>8.1f}")

    print("\n=== 样本前后半段 ===")
    mid = "202103"
    for k in ["A", "B", "C", "D", "BM"]:
        f1 = perf(S[k][S[k].index < mid])
        f2 = perf(S[k][S[k].index >= mid])
        print(f"  {k:<3} 2016-2020: 年化{f1['cagr']:>6.2f}% 夏普{f1['sharpe']:>5.2f} 回撤{f1['mdd']:>6.1f}%"
              f" | 2021-2026: 年化{f2['cagr']:>6.2f}% 夏普{f2['sharpe']:>5.2f} 回撤{f2['mdd']:>6.1f}%")

    print("\n=== 换手率与成本敏感性 ===")
    print(f"{'臂':<4}{'月均换手':>10}{'  无成本年化':>12}{'0.3%双边':>11}{'0.5%双边':>11}{'1.0%双边':>11}{'  0.5%夏普':>11}")
    for k in ["A", "B", "C", "D"]:
        to = np.nanmean(turnover[k]) if turnover[k] else np.nan
        row = []
        for c in [0.0, 0.003, 0.005, 0.010]:
            net = S[k] - to * c
            row.append(perf(net)["cagr"])
        sh = perf(S[k] - to * 0.005)["sharpe"]
        print(f"{k:<4}{to*100:>9.1f}%{row[0]:>12.2f}{row[1]:>11.2f}{row[2]:>11.2f}{row[3]:>11.2f}{sh:>11.2f}")


if __name__ == "__main__":
    main()
