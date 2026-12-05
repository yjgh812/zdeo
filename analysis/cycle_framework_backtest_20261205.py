# -*- coding: utf-8 -*-
"""框架回测：验证「低PB + ROE连续回升 + 利润增速改善」是否真能选出大级别上涨股。

标的：全A股 2018-2026（财报+价格双全的区间）
口径：
  · PB 用 收盘价/每股净资产（自算，避开脏字段）
  · 财报按 pit_avail_date（可用日）对齐，避免前视；无 pit 则用 report_date+90天滞后
  · 前瞻收益 120/250 日，相对全市场等权基准
分组：
  A 满足全部三条（低PB分位 + ROE回升 + 利润增速改善）
  B 仅低PB
  C 仅ROE回升
  D 仅利润增速改善
  E 全市场基准
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"


def main():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT code, report_date, pit_avail_date, roe, profit_growth, bps FROM stock_financial "
        "WHERE report_date >= '20170101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin["report_date"].astype(str)
    # 可用日：优先 pit_avail_date，缺失则 report_date + 90 天
    pa = fin["pit_avail_date"].astype(str)
    fallback = (pd.to_datetime(fin["rd"], format="%Y%m%d") + pd.Timedelta(days=90)).dt.strftime("%Y%m%d")
    fin["avail"] = np.where(pa.str.len() == 8, pa, fallback)
    fin = fin.dropna(subset=["avail"])
    print(f"财报 {len(fin)} 行 | 可用日范围 {fin.avail.min()}~{fin.avail.max()}")

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql(
        "SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20180101' "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    px["date"] = px["date"].astype(str)
    px["code"] = px["code"].astype(str).str.zfill(6)
    px = px.sort_values(["code", "date"])
    g = px.groupby("code")
    px["f120"] = g["close"].transform(lambda z: z.shift(-120) / z - 1)
    px["f250"] = g["close"].transform(lambda z: z.shift(-250) / z - 1)
    print(f"价格 {len(px)} 行")

    # 每月末取一个截面
    px["ym"] = px["date"].str[:6]
    monthly = px.groupby(["code", "ym"]).tail(1).copy()

    # 把财报按 avail 映射到"之后第一个月末"（避免前视）
    months = sorted(monthly["ym"].unique())
    month_end = {m: monthly[monthly.ym == m]["date"].max() for m in months}

    # 每个 (code, 月) 找 avail <= 月末 的最近一期财报
    fin_av = fin[["code", "avail", "roe", "profit_growth", "bps"]].sort_values(
        ["code", "avail"]).reset_index(drop=True)
    fin_av["roe_p1"] = fin_av.groupby("code")["roe"].shift(1)
    fin_av["roe_p2"] = fin_av.groupby("code")["roe"].shift(2)
    fin_av["pg_p1"] = fin_av.groupby("code")["profit_growth"].shift(1)
    res = []
    for m in months:
        me = month_end[m]
        f_m = fin_av[fin_av.avail <= me]
        if len(f_m) == 0:
            continue
        last = f_m.groupby("code").tail(1).set_index("code")
        snap = monthly[monthly.ym == m].set_index("code")[["close", "f120", "f250"]]
        d = snap.join(last[["roe", "roe_p1", "roe_p2", "profit_growth", "pg_p1", "bps"]],
                      how="inner")
        d.rename(columns={"roe_p1": "roe_prev", "roe_p2": "roe_prev2", "pg_p1": "pg_prev"},
                 inplace=True)
        d["pb"] = d["close"] / d["bps"].replace(0, np.nan)
        d["ym"] = m
        res.append(d.reset_index())

    allm = pd.concat(res, ignore_index=True)
    print(f"月度截面样本 {len(allm)} 行 / {allm.ym.nunique()} 个月")

    # PB 分位：按 code 全历史
    allm["pb_pct"] = allm.groupby("code")["pb"].rank(pct=True) * 100
    allm["low_pb"] = allm["pb_pct"] <= 30
    allm["roe_up"] = (allm.roe > allm.roe_prev) & (allm.roe_prev >= allm.roe_prev2)
    allm["pg_improve"] = allm.profit_growth > allm.pg_prev
    allm["all3"] = allm.low_pb & allm.roe_up & allm.pg_improve

    d = allm.dropna(subset=["f120"])
    print(f"可评估样本 {len(d)} 行\n")

    base120 = d.f120.mean() * 100
    base250 = d.f250.mean() * 100
    print(f"{'分组':<26}{'n':>8}{'未来120日':>11}{'超额':>9}{'未来250日':>11}{'超额':>9}")
    print(f"{'全市场基准':<26}{len(d):>8}{base120:>10.2f}%{0:>8.2f}pp"
          f"{base250:>10.2f}%{0:>8.2f}pp")
    for lab, mask in [
        ("低PB(后30%分位)", d.low_pb),
        ("ROE连续回升", d.roe_up),
        ("利润增速改善", d.pg_improve),
        ("★三条全满足", d.all3),
    ]:
        s = d[mask]
        if len(s) < 1000:
            continue
        m120, m250 = s.f120.mean() * 100, s.f250.mean() * 100
        print(f"{lab:<26}{len(s):>8}{m120:>10.2f}%{m120-base120:>8.2f}pp"
              f"{m250:>10.2f}%{m250-base250:>8.2f}pp")

    # 分年度稳定性
    print("\n=== 三条全满足 分年度（未来120日超额）===")
    d["年"] = d.ym.str[:4]
    for y, gg in d.groupby("年"):
        s = gg[gg.all3]
        if len(s) < 200:
            continue
        print(f"  {y}: n={len(s):5d} 超额={s.f120.mean()*100-gg.f120.mean()*100:+6.2f}pp")


if __name__ == "__main__":
    main()
