# -*- coding: utf-8 -*-
"""关键检验：材料里那套"选股标准"，在 2016-09-01 当天能筛出几只？

要点：如果同一时点有几百只股票都满足条件，那么这 5 只不是"筛出来的"，是"事后挑出来的"。
做法（严格只用当天可得数据）：
  A 估值：PB 处于自身可得历史（≥24个月）后 20% 分位
  B 业绩：最近一期利润增速 > 0（转正）且 > 上期
  C 平台突破：当日收盘 > 此前 500 个交易日（约2年）最高收盘
  D 附加：价格 3~30 元、非 ST、非科创板/北交所
逐条与组合分别统计通过家数，并计算它们的未来 250/500 日收益分布（用前复权）。
"""
import sqlite3
import sys
import io

import numpy as np
import pandas as pd

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
DATE = "20160901"
TARGETS = {"600801": "华新水泥", "600426": "华鲁恒升", "600031": "三一重工",
           "600176": "中国巨石", "000338": "潍柴动力"}


def main():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT code, date, close FROM stock_daily_raw WHERE date>=20120101 "
                      "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    fin = pd.read_sql("SELECT code, report_date, pit_avail_date, bps, profit_growth "
                      "FROM stock_financial WHERE report_date>=20120101", con)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    for d in (raw, fin):
        d["code"] = d["code"].astype(str).str.zfill(6)
    raw["date"] = raw["date"].astype(str)
    raw = raw[raw.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    fin["rd"] = fin.report_date.astype(str).str.zfill(8)
    fin["avail"] = fin.pit_avail_date.astype(str).str.zfill(8)
    fin = fin[fin.avail.str.len() == 8].drop_duplicates(["code", "rd"])
    fin = fin.sort_values(["code", "avail", "rd"])
    fin["pg_p1"] = fin.groupby("code")["profit_growth"].shift(1)
    nmap = dict(zip(info.code, info.name))

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql(f"SELECT code FROM st_daily_v2 WHERE date={DATE} AND is_st=1", con)
    con.close()
    st_codes = set(st.code.astype(str).str.zfill(6))

    T = DATE
    # --- C 平台突破：当日收盘 > 此前 500 日最高（不含当日）
    piv = {}
    rows = []
    for c, g in raw.groupby("code", sort=False):
        s = g.set_index("date").close
        if T not in s.index or len(s[s.index < T]) < 500:
            continue
        prev = s[s.index < T].iloc[-500:]
        cur = s[T]
        rows.append(dict(code=c, close=cur, hi500=prev.max(), n=len(prev)))
    px = pd.DataFrame(rows)
    px["C_平台突破"] = px.close > px.hi500
    px["D_价格"] = (px.close >= 3) & (px.close <= 30)
    px["D_非ST"] = ~px.code.isin(st_codes)
    px["D_非科创"] = ~px.code.str.startswith("688")
    px["name"] = px.code.map(nmap)

    # --- A 估值分位（用 2012 起可得 bps 与当日价还原，扩张窗口）
    f_t = fin[fin.avail <= T]
    last = f_t.groupby("code").tail(1).set_index("code")
    # 价格按股票预分组，避免逐只全表过滤（O(n^2) 会卡死）
    px_by_code = {c: g.set_index("date").close for c, g in raw.groupby("code", sort=False)}
    pbh = {}
    for c, g in f_t.groupby("code", sort=False):
        gp = g[["rd", "bps"]].dropna()
        if len(gp) < 8:
            continue
        s = px_by_code.get(c)
        if s is None:
            continue
        s = s[s.index <= T]
        if len(s) < 250:
            continue
        vals = []
        for rd, bps in zip(gp.rd, gp.bps):
            if not bps or bps <= 0:
                continue
            after = s[s.index >= rd]
            if len(after):
                vals.append(after.iloc[0] / bps)
        if len(vals) >= 8:
            pbh[c] = vals
    pb_now = {}
    for c in last.index:
        s = px_by_code.get(c)
        if s is None:
            continue
        s = s[s.index <= T]
        if not len(s):
            continue
        bps = last.loc[c, "bps"]
        if pd.notna(bps) and bps > 0:
            pb_now[c] = s.iloc[-1] / bps
    pct = {}
    for c, v in pb_now.items():
        h = pbh.get(c)
        if h and len(h) >= 8:
            pct[c] = (np.array(h) < v).mean() * 100
    px["A_估值低分位"] = px.code.map(lambda c: (pct.get(c, np.nan) <= 20) if pd.notna(pct.get(c, np.nan)) else False)

    # --- B 业绩转正且改善
    bmap = {}
    for c, r in last.iterrows():
        pg, pgp = r.profit_growth, r.pg_p1
        bmap[c] = bool(pd.notna(pg) and pd.notna(pgp) and pg > 0 and pg > pgp)
    px["B_业绩转正改善"] = px.code.map(bmap).fillna(False)

    base = px[px.D_价格 & px.D_非ST & px.D_非科创].copy()
    print(f"=== {T} 时点 ===")
    print(f"通过基础过滤（价格3-30/非ST/非科创）: {len(base)} 只")
    for k in ["C_平台突破", "A_估值低分位", "B_业绩转正改善"]:
        print(f"  单独 {k}: {int(base[k].sum())} 只")
    combos = [("C_平台突破",), ("C_平台突破", "A_估值低分位"), ("C_平台突破", "B_业绩转正改善"),
              ("C_平台突破", "A_估值低分位", "B_业绩转正改善")]
    for cb in combos:
        m = np.ones(len(base), dtype=bool)
        for k in cb:
            m &= base[k].values
        print(f"  组合 {'+'.join(cb)}: {int(m.sum())} 只")

    m3 = base["C_平台突破"] & base["A_估值低分位"] & base["B_业绩转正改善"]
    hit = base[m3]
    print(f"\n三条件全满足的 {len(hit)} 只中，材料点名的 5 只命中情况：")
    for c, n in TARGETS.items():
        row = base[base.code == c]
        if len(row) == 0:
            print(f"  {c} {n}: 未通过基础过滤（可能无数据）")
            continue
        r = row.iloc[0]
        print(f"  {c} {n}: 平台突破={bool(r.C_平台突破)} 估值后20%={bool(r.A_估值低分位)} "
              f"业绩转正改善={bool(r.B_业绩转正改善)} | 三条件={bool(m3[base.code == c].iloc[0])}")

    # --- 未来收益（用前复权）
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>=20160101 "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q.drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    dates = sorted(q.date.unique())
    i0 = dates.index(T) if T in dates else None
    if i0:
        for h in (250, 500):
            j = i0 + h
            if j >= len(dates):
                continue
            qq = q[q.date.isin([T, dates[j]])].pivot_table(index="code", columns="date", values="close")
            if qq.shape[1] < 2:
                continue
            qq["r"] = qq[dates[j]] / qq[T] - 1
            ret = qq["r"].dropna()
            allr = ret
            sub = ret.reindex(hit.code).dropna()
            print(f"\n未来 {h} 交易日收益：")
            print(f"  三条件命中股 n={len(sub)} 均值 {sub.mean()*100:+.1f}% 中位 {sub.median()*100:+.1f}%")
            print(f"  全市场      n={len(allr)} 均值 {allr.mean()*100:+.1f}% 中位 {allr.median()*100:+.1f}%")
            tsub = ret.reindex(list(TARGETS)).dropna()
            print(f"  材料5只     n={len(tsub)} 均值 {tsub.mean()*100:+.1f}% 明细: "
                  + ", ".join(f"{TARGETS[c]} {v*100:+.0f}%" for c, v in tsub.items()))


if __name__ == "__main__":
    main()
