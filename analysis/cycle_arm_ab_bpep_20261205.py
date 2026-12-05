# -*- coding: utf-8 -*-
"""三臂 A/B：按生产实际形态模拟，判断我的信号能否改进 bp_ep Top15。

生产口径（config strategies.bp+ep_core）：EP+BP等权排名 Top15 / 月度22日调仓 / 价格≤30
宇宙：沪深主板+创业板（00/30/60），剔ST（st_daily_v2）、剔科创板北交所、上市≥250交易日

四臂（月度月末调仓，等权，持有一个月）：
  A 生产原样      = bp_ep 排名 Top15
  B 生产+信号过滤 = bp_ep 排名前60名中，取命中信号的，按 bp_ep 顺序补足15只
  C 只用我的信号  = 命中信号者，按行业内PB分位升序取15只
  D 交集优先      = 命中信号者按 bp_ep 排序取15只（不保证补满）

基准：等权全宇宙（同宇宙同月份所有合格股票的等权月收益）

仅统计验证，零交易动作。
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


def perf(series):
    s = series.dropna()
    if len(s) < 12:
        return None
    nav = (1 + s).cumprod()
    yrs = len(s) / 12.0
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
    vol = s.std() * np.sqrt(12) * 100
    sharpe = (s.mean() * 12) / (s.std() * np.sqrt(12)) if s.std() > 0 else np.nan
    dd = (nav / nav.cummax() - 1).min() * 100
    return dict(total=(nav.iloc[-1] - 1) * 100, cagr=cagr, vol=vol,
                sharpe=sharpe, mdd=dd, win=(s > 0).mean() * 100)


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.pb.notna() & (d.pb > 0) & (d.pb < 100) & d.行业.notna()].copy()

    # 我的信号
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
    eps = pd.read_sql(
        "SELECT code, report_date, basic_eps, total_shares FROM stock_financial "
        "WHERE report_date>='20150101'", con)
    con.close()
    eps["code"] = eps["code"].astype(str).str.zfill(6)
    eps["rd"] = eps["report_date"].astype(str).str.zfill(8)
    eps = eps.drop_duplicates(["code", "rd"]).sort_values(["code", "rd"])
    eps["eps_p1"] = eps.groupby("code")["basic_eps"].shift(1)
    d = d.merge(eps[["code", "rd", "basic_eps", "eps_p1", "total_shares"]],
                on=["code", "rd"], how="left")

    # PIT bp/ep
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
        stale = (pd.to_datetime(str(me), format="%Y%m%d")
                 - pd.to_datetime(last.rd, format="%Y%m%d")).dt.days
        last = last[stale <= STALE][["code", "eps_abs", "bps_abs"]].copy()
        last["ym"] = ym
        rows.append(last)
    d = d.merge(pd.concat(rows, ignore_index=True), on=["code", "ym"], how="left")
    d = d[d.eps_abs.notna() & d.bps_abs.notna()].copy()
    d["ep_t"] = d.eps_abs / d.raw_close
    d["bp_t"] = d.bps_abs / d.raw_close

    # ST 标记
    st = pd.DataFrame()
    try:
        con = sqlite3.connect(f"file:{STDB}?mode=ro", uri=True)
        st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2", con)
        con.close()
    except Exception as e:
        print(f"[WARN] st_daily_v2 读取失败({e})，本轮不剔ST")
    d["is_st"] = 0
    if len(st):
        st["code"] = st["code"].astype(str).str.zfill(6)
        st["ym"] = st["date"].astype(str).str[:6]
        stg = st.groupby(["code", "ym"])["is_st"].max()
        d = d.merge(stg.rename("st_flag"), left_on=["code", "ym"], right_index=True, how="left")
        d["is_st"] = d.st_flag.fillna(0).astype(int)
        d.drop(columns=["st_flag"], inplace=True)

    # 月度收益（下月月末 / 本月月末 - 1），用 qfq
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("""SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20160101'
                       AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')""", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q["ym"] = q["date"].str[:6]
    qm = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "close"]]
    qm = qm.sort_values(["code", "ym"])
    qm["ret1m"] = qm.groupby("code")["close"].shift(-1) / qm["close"] - 1
    d = d.merge(qm[["code", "ym", "ret1m"]], on=["code", "ym"], how="left")

    # 信号
    pg = d.profit_growth.clip(-200, 300)
    pgp = d.profit_growth_p1.clip(-200, 300)
    d["sig"] = ((d.pb_in <= 30) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
                & (pg > pgp) & (d.basic_eps > 0) & (d.eps_p1 > 0))

    # 宇宙过滤：价格≤30、非ST、有下月收益
    u = d[(d.raw_close <= 30) & (d.raw_close >= 3) & (d.is_st == 0)
          & d.ret1m.notna() & (d.ym >= "201606")].copy()
    u["r_ep"] = u.groupby("ym")["ep_t"].rank(pct=True)
    u["r_bp"] = u.groupby("ym")["bp_t"].rank(pct=True)
    u["bpep"] = (u.r_ep + u.r_bp) / 2

    print(f"宇宙样本 {len(u)} | 月份 {u.ym.nunique()} | 平均每月 {len(u)/u.ym.nunique():.0f} 只\n")

    arms = {"A_生产原样_top15": [], "B_生产前60内信号优先": [],
            "C_只用信号_15只": [], "D_交集按bpep取15": [], "基准_等权全宇宙": []}
    detail = []

    for ym, g in u.groupby("ym"):
        g = g.sort_values("bpep", ascending=False)
        if len(g) < 50:
            continue
        a = g.head(15)
        pool60 = g.head(60)
        pick = pool60[pool60.sig].head(15)
        if len(pick) < 15:
            rest = pool60[~pool60.index.isin(pick.index)].head(15 - len(pick))
            pick = pd.concat([pick, rest])
        b = pick
        c = g[g.sig].sort_values("pb_in").head(15)
        dd = g[g.sig].head(15)

        arms["A_生产原样_top15"].append((ym, a.ret1m.mean()))
        arms["B_生产前60内信号优先"].append((ym, b.ret1m.mean()))
        arms["C_只用信号_15只"].append((ym, c.ret1m.mean() if len(c) else np.nan))
        arms["D_交集按bpep取15"].append((ym, dd.ret1m.mean() if len(dd) else np.nan))
        arms["基准_等权全宇宙"].append((ym, g.ret1m.mean()))
        detail.append(dict(ym=ym, 信号可用=len(g[g.sig]), D实际只数=len(dd),
                           A_含信号数=int(a.sig.sum())))

    print(f"{'臂':<26}{'累计%':>10}{'年化%':>9}{'波动%':>8}{'夏普':>7}{'最大回撤%':>10}{'月胜率%':>9}")
    res = {}
    for k, v in arms.items():
        s = pd.Series(dict(v)).sort_index()
        p = perf(s)
        res[k] = (s, p)
        if p:
            print(f"{k:<26}{p['total']:>10.1f}{p['cagr']:>9.2f}{p['vol']:>8.1f}"
                  f"{p['sharpe']:>7.2f}{p['mdd']:>10.1f}{p['win']:>9.1f}")

    # 相对基准
    print(f"\n{'臂':<26}{'相对基准年化差':>16}{'月度超额t':>12}")
    bmk = res["基准_等权全宇宙"][0]
    for k in ["A_生产原样_top15", "B_生产前60内信号优先", "C_只用信号_15只", "D_交集按bpep取15"]:
        s = res[k][0]
        idx = s.index.intersection(bmk.index)
        ex = (s.reindex(idx) - bmk.reindex(idx)).dropna()
        if len(ex) < 12:
            continue
        t = ex.mean() / (ex.std() / np.sqrt(len(ex)))
        print(f"{k:<26}{(s.mean()-bmk.mean())*12*100:>15.2f}pp{t:>12.2f}")

    dt = pd.DataFrame(detail)
    print(f"\n信号可用只数（每月）：中位 {dt['信号可用'].median():.0f} "
          f"最少 {dt['信号可用'].min()} 最多 {dt['信号可用'].max()}")
    print(f"D臂实际取到只数：中位 {dt['D实际只数'].median():.0f}（<15 表示信号不够）")
    print(f"A臂(生产Top15)中含信号股数：中位 {dt['A_含信号数'].median():.0f}/15")


if __name__ == "__main__":
    main()
