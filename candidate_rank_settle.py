# -*- coding: utf-8 -*-
"""candidate_rank_settle.py -- 候选榜单前向结算器（零交易权，失败不阻断）。

读 candidate_rank_ledger.jsonl（每晚 Top20+上榜价），对已满 60/120 交易日的 cohort 结算：
个股 qfq 收盘收益 vs 全市场等权基准收益（与历史回测同口径：00/30/60 剔ST）→ 超额。
基准=等权日收益序列累乘的指数（缓存在 parquet，每日增量追加最后一日）。
本脚本只如实结算报告，不做采纳/判死判定（判定须未来预注册）。
"""
import json, os, sqlite3, sys, time, traceback
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
LEDGER = r"D:\zcodesj\data\candidate_rank_ledger.jsonl"
BM_CACHE = r"D:\zcodesj\data\candidate_rank_benchmark.parquet"
OUT = r"D:\zcodesj\data\candidate_rank_settle_latest.json"

H1, H2 = 60, 120


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def universe_daily_returns():
    """全宇宙(00/30/60,剔ST)日收益均值序列（缓存增量）。"""
    if os.path.exists(BM_CACHE):
        bm = pd.read_parquet(BM_CACHE)
    else:
        bm = pd.DataFrame(columns=["date", "ret"])
    last_d = str(bm["date"].max()) if len(bm) else "0"
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>?"
                    " AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con, params=(last_d,))
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"])
    q = q[~q.apply(lambda r: (r.code, r.date) in stset or "ST" in str(nmap.get(r.code, "")).upper(), axis=1)]
    if q.empty:
        idx = (1 + bm["ret"].astype(float)).cumprod()
        bm = bm.assign(idx=idx.values)
        return bm
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    ret = pv.pct_change().mean(axis=1, skipna=True).dropna()
    new = pd.DataFrame({"date": ret.index, "ret": ret.values})
    new = new[~new["date"].isin(set(bm["date"].astype(str)))]
    if len(new):
        bm = pd.concat([bm, new], ignore_index=True).sort_values("date").reset_index(drop=True)
        bm.to_parquet(BM_CACHE)
    idx = (1 + bm["ret"].astype(float)).cumprod()
    bm = bm.assign(idx=idx.values)
    return bm


def main():
    rows = [json.loads(x) for x in open(LEDGER, encoding="utf-8") if x.strip()]
    if not rows:
        log("台账空")
        return 0
    bm = universe_daily_returns()
    dpos = {d: i for i, d in enumerate(bm["date"].astype(str))}
    dates = bm["date"].astype(str).tolist()

    # 个股收盘序列按需查询
    need_codes = sorted({it["code"] for r in rows for it in r.get("top20", [])})
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = {}
    for i in range(0, len(need_codes), 400):
        ch = need_codes[i:i + 400]
        ph = ",".join("?" * len(ch))
        d = pd.read_sql("SELECT code, date, close FROM stock_daily_meta_qfq WHERE code IN (%s)" % ph, con, params=ch)
        for c, g in d.groupby("code"):
            g = g.sort_values("date")
            px[str(c).zfill(6)] = dict(zip(g.date.astype(str), g.close.astype(float)))
    con.close()

    def fwd(code, d0, h):
        s = px.get(code)
        if not s:
            return None
        i0 = dpos.get(d0)
        if i0 is None or i0 + h >= len(dates):
            return None
        d1 = dates[i0 + h]
        v0, v1 = s.get(d0), s.get(d1)
        if not v0 or not v1:
            return None
        return (v1 / v0 - 1) * 100, d1

    def bm_fwd(d0, h):
        i0 = dpos.get(d0)
        if i0 is None or i0 + h >= len(dates):
            return None
        e0, e1 = bm["idx"].iloc[i0], bm["idx"].iloc[i0 + h]
        return (e1 / e0 - 1) * 100

    settle = []
    for r in rows:
        d0 = str(r.get("date") or "")
        for h, key in ((H1, "r60"), (H2, "r120")):
            b = bm_fwd(d0, h)
            if b is None:
                continue
            exs, abs_ = [], []
            for it in r.get("top20", []):
                f = fwd(it["code"], d0, h)
                if f:
                    a, _ = f
                    abs_.append(a)
                    exs.append(a - b)
            if exs:
                settle.append(dict(date=d0, horizon=key, n=len(exs),
                                   bm=round(b, 2),
                                   med_abs=round(float(np.median(abs_)), 2),
                                   med_ex=round(float(np.median(exs)), 2),
                                   win=float(np.mean([e > 0 for e in exs]))))

    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), n_cohorts=len(rows),
                  n_settled=len(settle), settle=settle,
                  note="结算=个股qfq收盘收益-全市场等权收益(剔ST); 判定须未来预注册")
    with open(OUT, "w", encoding="utf-8") as fo:
        json.dump(status, fo, ensure_ascii=False, indent=2)
    log("结算: %d 期台账 → 已满窗口 %d 项 → %s" % (len(rows), len(settle), OUT))
    for s in settle[-6:]:
        log("  %s %sd: n=%d 中位超额 %+.2fpp 胜率%.0f%%" % (s["date"], s["horizon"][1:], s["n"], s["med_ex"], s["win"] * 100))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
