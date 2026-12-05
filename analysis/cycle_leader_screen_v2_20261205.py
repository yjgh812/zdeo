# -*- coding: utf-8 -*-
"""周期龙头筛选 v2：自算 PB = 收盘价 / 每股净资产，避开 stock_financial.pb 近期缺失。

海螺水泥实测基准（2016 底部/突破）:
  · PB 1.29 → 1.08（自身历史最低分位 0%）
  · 利润增速 -31.6%(2015) → +13.5%(2016) 转正
  · ROE 10.66% → 11.13% → 17.73% 连续回升
  · 股价刚站上 MA250

筛选:
  ① 自算 PB 处于自身 5 年历史后 30% 分位
  ② ROE 连续两期回升
  ③ 利润增速环比改善
  ④ 市值 ≥ 100 亿
  ⑤ 价格 ≤ 30 元
"""
import sqlite3
import sys
import io
import os

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
OUT = r"D:\zcodesj\data"


def main():
    # 财报
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT code, report_date, roe, gross_margin, net_margin, revenue_growth, "
        "profit_growth, bps, basic_eps, total_shares FROM stock_financial "
        "WHERE report_date >= '20180101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["report_date"] = fin["report_date"].astype(str)

    # 价格
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql(
        "SELECT date, code, close FROM stock_daily_meta_qfq WHERE date >= '20180101' "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    px["date"] = px["date"].astype(str)
    px["code"] = px["code"].astype(str).str.zfill(6)

    # 行业
    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    ind_map = im.drop_duplicates("code").set_index("code")["l1"]

    # 自算 PB = 收盘 / bps（bps 按财报期向后 ffill 到日频）
    fin_pb = fin[["code", "report_date", "bps"]].dropna().copy()
    # 最新价与最新bps
    last_px = px[px.date == px.date.max()][["code", "close"]]
    latest_fin = fin.sort_values("report_date").groupby("code").tail(1)[
        ["code", "report_date", "bps", "roe", "gross_margin", "revenue_growth",
         "profit_growth", "total_shares"]]
    cur = last_px.merge(latest_fin, on="code", how="inner")
    cur["pb_calc"] = cur["close"] / cur["bps"].replace(0, np.nan)
    cur["市值亿"] = (cur["close"] * cur["total_shares"] / 1e8).round(0)

    # PB 历史分位：用各期 bps × 各期均价
    px["月"] = px["date"].str[:6]
    mpx = px.groupby(["code", "月"])["close"].mean().reset_index()
    mpx = mpx.sort_values(["code", "月"])
    fin_s = fin.sort_values(["code", "report_date"])
    pb_hist = {}
    for c, g in fin_s.groupby("code"):
        gp = g[["report_date", "bps"]].dropna()
        if len(gp) < 6:
            continue
        m = mpx[mpx.code == c]
        if len(m) == 0:
            continue
        # 每个财报期 bps 对应到其后的月份均价
        vals = []
        for _, row in gp.iterrows():
            rd_int = int(row.report_date)
            following = m[m["月"].astype(int) > rd_int // 100 * 100 + 12 * 0]
            following = m[m["月"].astype(int) >= rd_int // 100]
            if len(following) and row.bps and row.bps > 0:
                vals.append(following["close"].iloc[0] / row.bps)
        if len(vals) >= 6:
            pb_hist[c] = vals

    cur["pb_pct"] = cur["code"].map(
        lambda c: (np.array(pb_hist[c]) < cur.loc[cur.code == c, "pb_calc"].iloc[0]).mean() * 100
        if c in pb_hist and pd.notna(cur.loc[cur.code == c, "pb_calc"].iloc[0]) else np.nan)

    # ROE 与利润增速改善
    g_last = fin_s.groupby("code").tail(1)[["code", "roe", "profit_growth"]]
    g_prev = fin_s.groupby("code").apply(
        lambda x: x.iloc[-2][["roe", "profit_growth"]] if len(x) >= 2 else pd.Series(
            {"roe": np.nan, "profit_growth": np.nan})).reset_index()
    g_prev.columns = ["code", "roe_prev", "pg_prev"]
    g_prev2 = fin_s.groupby("code").apply(
        lambda x: x.iloc[-3][["roe"]] if len(x) >= 3 else pd.Series({"roe": np.nan})).reset_index()
    g_prev2.columns = ["code", "roe_prev2"]
    cur = cur.merge(g_prev, on="code", how="left").merge(g_prev2, on="code", how="left")
    cur["roe_up"] = (cur.roe > cur.roe_prev) & (cur.roe_prev >= cur.roe_prev2)
    cur["pg_improve"] = cur.profit_growth > cur.pg_prev
    cur["行业"] = cur["code"].map(ind_map)

    # 筛选
    f = cur[(cur.pb_pct <= 30) & cur.roe_up & cur.pg_improve
            & (cur.市值亿 >= 100) & (cur.close <= 30) & (cur.close >= 3)].copy()
    f = f.sort_values("pb_pct")
    cols = ["code", "行业", "close", "市值亿", "pb_calc", "pb_pct",
            "roe", "roe_prev", "profit_growth", "pg_prev", "gross_margin"]
    print(f"=== 符合条件: {len(f)} 只 ===")
    print(f[cols].head(30).round(2).to_string(index=False))

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "cycle_leader_candidates_20261204.csv")
    f[cols].to_csv(path, index=False, encoding="utf-8-sig")
    print(f"\n→ {path}")


if __name__ == "__main__":
    main()
