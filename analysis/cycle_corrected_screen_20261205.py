# -*- coding: utf-8 -*-
"""用修正后的口径复核此前选出的三只票 + 全市场重筛（只读）。

修正后唯一成立的组合：
  行业内相对便宜（PB 在所属申万一级后 30%）∧ 利润增速改善（缩尾，上年净利≥1000万）
  且仅对中小市值有效（上年净利 < 10 亿）
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v6.parquet"
WATCH = {"603260": "合盛硅业", "000301": "东方盛虹", "600521": "华海药业"}


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.pb.notna() & (d.pb > 0) & d.行业.notna()].copy()

    # 最近一期截面
    last_ym = d[d.f120.notna()].ym.max()
    print(f"最新可用截面：{last_ym}（f120 需前瞻120日，故非当月）")
    # 当前（用另一份：不带 f120 的最新月）
    cur_ym = d.ym.max()
    cur = d[d.ym == cur_ym].copy()
    print(f"当前月截面：{cur_ym}  股票数 {len(cur)}\n")

    # 行业内 PB 分位（当前截面，横截面排名，无前视）
    cur["pb_in"] = cur.groupby("行业")["pb"].rank(pct=True) * 100

    # 上年净利
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    npf = pd.read_sql(
        "SELECT code, report_date, net_profit FROM finance_daily WHERE report_date >= 20140101", con)
    con.close()
    npf["code"] = npf["code"].astype(str).str.zfill(6)
    npf["rd"] = npf["report_date"].astype(str)
    npf = npf.dropna(subset=["net_profit"]).drop_duplicates(["code", "rd"])
    npf["rd_ly"] = (npf.rd.str[:4].astype(int) - 1).astype(str) + npf.rd.str[4:]
    m = npf.merge(npf[["code", "rd", "net_profit"]].rename(
        columns={"rd": "rd_ly", "net_profit": "np_ly"}), on=["code", "rd_ly"], how="left")
    m["pg"] = np.where(m.np_ly.notna() & (m.np_ly.abs() > 0),
                       (m.net_profit - m.np_ly) / m.np_ly.abs() * 100, np.nan)
    cur = cur.merge(m[["code", "rd", "np_ly", "pg"]], on=["code", "rd"], how="left")
    cur["pg_win"] = cur.pg.clip(-200, 300)

    # 价格与名称核对
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT code, close FROM stock_daily_meta_qfq WHERE date = "
                     "(SELECT MAX(date) FROM stock_daily_meta_qfq)", con)
    con.close()
    px["code"] = px["code"].astype(str).str.zfill(6)
    cur = cur.merge(px, on="code", how="left")

    print("=== 一、此前选出的三只票：按修正后规则复核 ===")
    print(f"{'代码':<8}{'名称':<10}{'行业':<10}{'现价':>7}{'PB':>7}{'行业内PB分位':>12}"
          f"{'利润增速':>10}{'上年净利(亿)':>13}{'判据':>10}")
    for code, name in WATCH.items():
        r = cur[cur.code == code]
        if len(r) == 0:
            print(f"{code:<8}{name:<10}  未取到当期截面")
            continue
        r = r.iloc[0]
        pct = r.pb_in
        pgl = r.pg
        npl = r.np_ly / 1e8 if pd.notna(r.np_ly) else np.nan
        ok_pb = "✓" if pct <= 30 else "✗"
        ok_pg = "✓" if (pd.notna(pgl) and r.pg_win > 0) else "✗"
        size = "中小" if (pd.notna(npl) and abs(npl) < 10) else "大市值(框架无效)"
        print(f"{code:<8}{name:<10}{str(r.行业):<10}{r.close:>7.2f}{r.pb:>7.2f}"
              f"{pct:>11.1f}%{pgl if pd.notna(pgl) else 0:>9.1f}%"
              f"{npl if pd.notna(npl) else 0:>12.2f}{'':>4}"
              f" PB{ok_pb} 利润{ok_pg} {size}")

    print("\n=== 二、按修正后规则全市场重筛 ===")
    sel = cur[(cur.pb_in <= 30) & (cur.pg_win > 0) & (cur.np_ly.abs() >= 1e7)
              & (cur.np_ly.abs() < 1e9) & (cur.close <= 30) & (cur.close >= 3)
              & cur.f120.notna()].copy()
    # 若当前月无 f120，则改用最近有 f120 的截面
    if len(sel) == 0:
        base = d[d.ym == last_ym].copy()
        base["pb_in"] = base.groupby("行业")["pb"].rank(pct=True) * 100
        base = base.merge(m[["code", "rd", "np_ly", "pg"]], on=["code", "rd"], how="left")
        base["pg_win"] = base.pg.clip(-200, 300)
        base["pg_p1_win"] = base.profit_growth_p1.clip(-200, 300)
        px2 = px.copy()
        base = base.merge(px2, on="code", how="left")
        sel = base[(base.pb_in <= 30) & (base.pg_win > base.pg_p1_win)
                   & (base.np_ly.abs() >= 1e7) & (base.np_ly.abs() < 1e9)
                   & (base.close <= 30) & (base.close >= 3)].copy()
        cur_use, tag = base, last_ym
    else:
        sel["pg_p1_win"] = sel.profit_growth_p1.clip(-200, 300)
        cur_use, tag = cur, cur_ym

    print(f"截面 {tag} | 命中 {len(sel)} 只")
    ind_n = cur_use.groupby("行业").size()
    sel["行业内公司数"] = sel["行业"].map(ind_n)
    sel = sel.sort_values("pb_in")
    cols = ["code", "行业", "close", "pb", "pb_in", "pg", "np_ly", "行业内公司数"]
    out = sel[cols].copy()
    out["np_ly"] = (out.np_ly / 1e8).round(2)
    out.columns = ["代码", "行业", "现价", "PB", "行业内PB分位", "利润增速%", "上年净利亿", "行业公司数"]
    print(out.head(25).round(2).to_string(index=False))

    import os
    p = rf"D:\zcodesj\data\cycle_corrected_screen_{tag}.csv"
    out.to_csv(p, index=False, encoding="utf-8-sig")
    print(f"\n→ {p}")


if __name__ == "__main__":
    main()
