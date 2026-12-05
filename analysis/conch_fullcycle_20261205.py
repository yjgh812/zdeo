# -*- coding: utf-8 -*-
"""海螺水泥全周期量化拆解（只读研究）。

按主人给定节点:
  底部 2016-02-04 | 突破 2016-08-25~12-08 | 主升 2016-12-08~2020-08-07 | 下跌 2020-08-07~今
输出: 各阶段价格/涨跌幅/回撤/PE/PB/EPS/ROE/毛利率 + 戴维斯双击拆解
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
CODE = "600585"

NODES = [
    ("20160204", "底部区域"),
    ("20160825", "突破起点"),
    ("20161208", "主升起点"),
    ("20200807", "主升终点"),
    ("20261204", "当前"),
]


def load():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql(
        "SELECT date, close, amount, volume FROM stock_daily_meta_qfq WHERE code=? AND date>='20140101' "
        "ORDER BY date", con, params=(CODE,))
    con.close()
    px["date"] = px["date"].astype(str)

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    fin = pd.read_sql(
        "SELECT report_date, basic_eps, bps, roe, gross_margin, net_margin, "
        "revenue_growth, profit_growth, pe, pb, debt_ratio, total_shares FROM stock_financial "
        "WHERE code=? AND report_date>='20131231' ORDER BY report_date", con, params=(CODE,))
    con.close()
    fin["report_date"] = fin["report_date"].astype(str)
    return px, fin


def stat_phase(px, a, b):
    s = px[(px.date >= a) & (px.date <= b)]
    if len(s) == 0:
        return None
    c0, c1 = s.close.iloc[0], s.close.iloc[-1]
    cum = s.close / s.close.iloc[0]
    dd = (cum / cum.cummax() - 1).min()
    return {
        "起价": round(c0, 2), "终价": round(c1, 2),
        "涨跌幅%": round((c1 / c0 - 1) * 100, 1),
        "最大回撤%": round(dd * 100, 1),
        "交易日": len(s),
        "日均成交亿元": round((s.amount / 1e8).mean(), 2),
    }


def fin_at(fin, date):
    """取 date 之前最近一期财报（季度累计口径）。"""
    d = fin[fin.report_date <= date]
    if len(d) == 0:
        return None
    return d.iloc[-1]


def main():
    px, fin = load()
    print(f"海螺水泥 价格 {len(px)} 行 {px.date.min()}~{px.date.max()} | 财报 {len(fin)} 期\n")

    print("=" * 96)
    print("一、四阶段量化铺底")
    print("=" * 96)
    segs = [
        ("20140101", "20160204", "下跌段(至底部)"),
        ("20160204", "20160825", "底部→突破"),
        ("20160825", "20161208", "突破段"),
        ("20161208", "20200807", "主升段"),
        ("20200807", "20261204", "下跌段(至今)"),
    ]
    rows = []
    for a, b, lab in segs:
        st = stat_phase(px, a, b)
        if st:
            st["阶段"] = lab
            st["区间"] = f"{a[:6]}~{b[:6]}"
            rows.append(st)
    df = pd.DataFrame(rows)[["阶段", "区间", "起价", "终价", "涨跌幅%", "最大回撤%", "交易日", "日均成交亿元"]]
    print(df.to_string(index=False))

    print("\n" + "=" * 96)
    print("二、关键节点财务与估值")
    print("=" * 96)
    print(f"{'节点':<12}{'价格':>7}{'EPS':>8}{'BPS':>8}{'PE':>8}{'PB':>7}{'ROE%':>7}{'毛利率%':>8}{'净利率%':>8}{'营收增速%':>10}{'利润增速%':>10}")
    for dt, lab in NODES:
        p = px[px.date <= dt]
        if len(p) == 0:
            continue
        price = p.close.iloc[-1]
        f = fin_at(fin, dt)
        if f is None:
            continue
        print(f"{lab:<12}{price:>7.2f}{f.basic_eps:>8.2f}{f.bps:>8.2f}"
              f"{f.pe if pd.notna(f.pe) else 0:>8.2f}{f.pb if pd.notna(f.pb) else 0:>7.2f}"
              f"{f.roe:>7.2f}{f.gross_margin:>8.2f}{f.net_margin:>8.2f}"
              f"{f.revenue_growth:>10.1f}{f.profit_growth:>10.1f}")

    print("\n" + "=" * 96)
    print("三、戴维斯双击拆解（主升段 2016-12-08 → 2020-08-07）")
    print("=" * 96)
    p0 = px[px.date <= "20161208"].close.iloc[-1]
    p1 = px[px.date <= "20200807"].close.iloc[-1]
    f0 = fin_at(fin, "20161208")
    f1 = fin_at(fin, "20200807")
    eps0 = f0.basic_eps if pd.notna(f0.basic_eps) else np.nan
    eps1 = f1.basic_eps if pd.notna(f1.basic_eps) else np.nan
    pe0 = p0 / eps0 if eps0 and eps0 > 0 else np.nan
    pe1 = p1 / eps1 if eps1 and eps1 > 0 else np.nan
    print(f"  起点 2016-12-08: 价格 {p0:.2f} | EPS(累计) {eps0:.2f} | 隐含PE {pe0:.1f}")
    print(f"  终点 2020-08-07: 价格 {p1:.2f} | EPS(累计) {eps1:.2f} | 隐含PE {pe1:.1f}")
    print(f"  价格涨幅 {(p1/p0-1)*100:+.1f}%  =  EPS涨幅 {(eps1/eps0-1)*100:+.1f}%  ×  PE变化 {(pe1/pe0-1)*100:+.1f}%")
    chg = (p1 / p0 - 1)
    eps_c = (eps1 / eps0 - 1)
    pe_c = (pe1 / pe0 - 1)
    tot = eps_c + pe_c + eps_c * pe_c
    if abs(tot) > 1e-9:
        print(f"  贡献拆解: 业绩贡献 {eps_c/tot*100:.0f}% | 估值贡献 {pe_c/tot*100:.0f}%")

    # 年度EPS/ROE轨迹（看业绩兑现节奏）
    print("\n  年度业绩轨迹（主升期）:")
    ann = fin[fin.report_date.str.endswith("1231") & (fin.report_date >= "20141231") & (fin.report_date <= "20241231")]
    for r in ann.itertuples():
        print(f"    {r.report_date[:4]}: EPS {r.basic_eps:5.2f} | ROE {r.roe:5.2f}% | "
              f"毛利率 {r.gross_margin:5.2f}% | 利润增速 {r.profit_growth:+7.1f}% | PE {r.pe if pd.notna(r.pe) else 0:5.1f}")

    print("\n" + "=" * 96)
    print("四、估值分位（PE/PB 在历史区间的位置）")
    print("=" * 96)
    for dt, lab in NODES:
        d = fin[fin.report_date <= dt]
        if len(d) == 0:
            continue
        cur = d.iloc[-1]
        hist = fin[(fin.report_date <= dt)]
        for col in ["pe", "pb"]:
            v = cur[col]
            if pd.isna(v):
                continue
            pct = (hist[col].dropna() < v).mean() * 100
            print(f"  {lab:<10} {col.upper()}={v:6.2f}  处于历史 {pct:5.1f}% 分位 (样本{len(hist[col].dropna())}期)")

    print("\n" + "=" * 96)
    print("五、见顶信号核查（2020-08-07 前后）")
    print("=" * 96)
    f_peak = fin_at(fin, "20200807")
    f_after = fin_at(fin, "20220630")
    print(f"  见顶时(2020中报): ROE {f_peak.roe:.2f}% | 毛利率 {f_peak.gross_margin:.2f}% | 利润增速 {f_peak.profit_growth:+.1f}%")
    print(f"  两年后(2022中报): ROE {f_after.roe:.2f}% | 毛利率 {f_after.gross_margin:.2f}% | 利润增速 {f_after.profit_growth:+.1f}%")


if __name__ == "__main__":
    main()
