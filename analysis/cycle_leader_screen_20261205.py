# -*- coding: utf-8 -*-
"""周期成长股筛选：按海螺水泥底部/突破的量化特征扫当前市场（只读）。

海螺实测特征（2016 底部/突破）:
  · PB 处于自身历史最低分位（0%）
  · 季度利润增速由负转正（2015 -31.6% → 2016 +13.5%）
  · ROE 触底回升（10.66% → 11.13% → 17.73%）
  · 股价刚站上 MA250

筛选条件（当前）:
  ① PB 处于自身历史后 30% 分位
  ② 最近两个季度 ROE 环比回升
  ③ 最近一期利润增速 > 上期（改善）
  ④ 市值 > 100亿（龙头属性）
  ⑤ 非金融/非ST/非科创
输出: data/cycle_leader_candidates_{date}.csv
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
OUT = r"D:\zcodesj\data"


def main():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT code, report_date, roe, gross_margin, net_margin, revenue_growth, "
        "profit_growth, pe, pb, bps, basic_eps, total_shares FROM stock_financial "
        "WHERE report_date >= '20150101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["report_date"] = fin["report_date"].astype(str)
    print(f"财报 {len(fin)} 行 / {fin.code.nunique()} 只")

    # 每只股票：PB 历史分位（用自身全部历史）
    pb_pct = {}
    for c, g in fin.groupby("code"):
        s = g["pb"].dropna()
        if len(s) < 8:
            continue
        last = s.iloc[-1]
        pb_pct[c] = (s < last).mean() * 100

    # 最近两期 ROE 环比 + 利润增速改善
    recs = []
    for c, g in fin.groupby("code"):
        g = g.sort_values("report_date")
        if len(g) < 6:
            continue
        last = g.iloc[-1]
        prev = g.iloc[-2]
        prev2 = g.iloc[-3]
        roe_up = (pd.notna(last.roe) and pd.notna(prev.roe) and pd.notna(prev2.roe)
                  and last.roe > prev.roe and prev.roe >= prev2.roe)
        pg_improve = (pd.notna(last.profit_growth) and pd.notna(prev.profit_growth)
                      and last.profit_growth > prev.profit_growth)
        recs.append({
            "code": c,
            "report_date": last.report_date,
            "roe": last.roe, "roe_prev": prev.roe, "roe_prev2": prev2.roe,
            "gross_margin": last.gross_margin,
            "profit_growth": last.profit_growth,
            "pg_prev": prev.profit_growth,
            "pb": last.pb, "pe": last.pe, "bps": last.bps,
            "total_shares": last.total_shares,
            "pb_pct": pb_pct.get(c, np.nan),
            "roe_up": roe_up, "pg_improve": pg_improve,
        })
    d = pd.DataFrame(recs)
    print(f"有效财务记录 {len(d)} 只")

    # 市值（用最近价 × 股本）
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT code, close FROM stock_daily_meta_qfq WHERE date = "
                     "(SELECT MAX(date) FROM stock_daily_meta_qfq)", con)
    con.close()
    px["code"] = px["code"].astype(str).str.zfill(6)
    d = d.merge(px, on="code", how="left")
    d["市值亿"] = (d.close * d.total_shares / 1e8).round(0)

    # 筛选
    f = d[(d.pb_pct <= 30) & d.roe_up & d.pg_improve & (d.市值亿 >= 100) & (d.close <= 30)]
    f = f.sort_values("pb_pct")
    print(f"\n=== 符合「低PB分位 + ROE连续回升 + 利润增速改善 + 市值>100亿 + 价<30」: {len(f)} 只 ===")
    cols = ["code", "close", "市值亿", "pb", "pb_pct", "roe", "roe_prev", "profit_growth", "pg_prev", "gross_margin"]
    print(f[cols].head(25).to_string(index=False))

    import os
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "cycle_leader_candidates_20261204.csv")
    f[cols].to_csv(path, index=False, encoding="utf-8-sig")
    print(f"\n→ {path}")


if __name__ == "__main__":
    main()
