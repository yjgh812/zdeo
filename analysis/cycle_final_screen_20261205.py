# -*- coding: utf-8 -*-
"""用 v7 最终口径筛选 + 复核此前三只票（只读）。全部带股票名称。"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v7.parquet"
WATCH = ["603260", "000301", "600521"]


def main():
    d = pd.read_parquet(CACHE)
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    names = pd.read_sql("SELECT code, name FROM stock_info", con)
    sh = pd.read_sql(
        "SELECT code, report_date, total_shares, basic_eps FROM stock_financial "
        "WHERE report_date>='20150101'", con)
    con.close()
    names["code"] = names["code"].astype(str).str.zfill(6)
    nmap = names.drop_duplicates("code").set_index("code")["name"]
    sh["code"] = sh["code"].astype(str).str.zfill(6)
    sh["rd"] = sh["report_date"].astype(str).str.zfill(8)
    sh = sh.drop_duplicates(["code", "rd"]).sort_values(["code", "rd"])
    sh["eps_p1"] = sh.groupby("code")["basic_eps"].shift(1)
    shi = sh.set_index(["code", "rd"])[["total_shares", "basic_eps", "eps_p1"]]

    d = d[d.pb.notna() & (d.pb > 0) & (d.pb < 100) & d.行业.notna()].copy()
    d = d.merge(shi, left_on=["code", "rd"], right_index=True, how="left")
    d["mcap"] = d.raw_close * d.total_shares / 1e8

    cur_ym = d.ym.max()
    cur = d[d.ym == cur_ym].copy()
    print(f"截面 {cur_ym} | 股票 {len(cur)} 只\n")
    cur["pb_in"] = cur.groupby("行业")["pb"].rank(pct=True) * 100
    pg_win = cur.profit_growth.clip(-200, 300)
    pgp_win = cur.profit_growth_p1.clip(-200, 300)
    cur["pg_imp"] = pg_win > pgp_win
    cur["roe_up"] = (cur.roe > cur.roe_p1) & (cur.roe_p1 >= cur.roe_p2)
    cur["name"] = cur["code"].map(nmap)

    print("=" * 100)
    print("一、此前选出的三只票：按最终口径逐条核")
    print("=" * 100)
    print(f"{'代码':<8}{'名称':<10}{'行业':<10}{'现价':>7}{'PB':>6}{'行业PB分位':>10}"
          f"{'ROE':>7}{'利润增速':>9}{'市值亿':>8}{'过':>4}")
    for code in WATCH:
        r = cur[cur.code == code]
        if len(r) == 0:
            print(f"{code:<8}{nmap.get(code, '?'):<10} 无当期数据")
            continue
        r = r.iloc[0]
        ok_pb = r.pb_in <= 30
        ok_roe = bool(r.roe_up)
        ok_pg = bool(r.pg_imp)
        n_ok = sum([ok_pb, ok_roe, ok_pg])
        print(f"{code:<8}{str(r['name']):<10}{str(r['行业']):<10}{r.raw_close:>7.2f}{r.pb:>6.2f}"
              f"{r.pb_in:>9.1f}%{r.roe:>7.2f}{r.profit_growth:>8.1f}%"
              f"{r.mcap if pd.notna(r.mcap) else 0:>8.0f}{n_ok:>4}")
        print(f"          PB后30%={ok_pb}  ROE连续回升={ok_roe}  利润增速改善={ok_pg}")

    print("\n" + "=" * 100)
    print("二、按最终口径全市场筛选（行业内PB后30% + ROE连续回升 + 利润增速改善）")
    print("=" * 100)
    sel = cur[(cur.pb_in <= 30) & cur.roe_up & cur.pg_imp
              & (cur.raw_close >= 3) & (cur.raw_close <= 30)
              & (cur.basic_eps > 0) & (cur.eps_p1 > 0)].copy()
    sel = sel.sort_values("pb_in")
    out = sel[["code", "name", "行业", "raw_close", "pb", "pb_in", "roe", "roe_p1",
               "profit_growth", "profit_growth_p1", "mcap"]].copy()
    out.columns = ["代码", "名称", "行业", "现价", "PB", "行业PB分位", "ROE", "ROE上期",
                   "利润增速%", "增速上期%", "市值亿"]
    print(out.head(30).round(2).to_string(index=False))
    print(f"\n命中 {len(sel)} 只")

    import os
    p = rf"D:\zcodesj\data\cycle_final_screen_{cur_ym}.csv"
    out.to_csv(p, index=False, encoding="utf-8-sig")
    print(f"→ {p}")


if __name__ == "__main__":
    main()
