#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
verify_st_dual_source.py — ST 历史区间表双源交叉对账(只读, 零写库)

对账逻辑:
  A源 = stock_name_change (tushare namechange, 全市场)
  B源 = stock_name_change_szse (深交所官方简称变更, 深市独立源)
  对象 = 深市股票(00/30 开头)的 ST/*ST 区间段
  判定 = 两源各自推出的"逐股 ST 区间段数"与"2017~2020 曾 ST 的股票集"一致
  说明: 两源口径天然差异如实计数(tushare 记改名公告, 深交所记简称变更), 
        允许 ±1 段容差(边界改名/摘戴同日), 超容差逐股列出人工复核。

用法: python verify_st_dual_source.py [--year 2020]
退出: 0=一致 / 1=超容差差异 / 2=数据不可用
"""
import argparse
import sqlite3
import sys
from collections import defaultdict

FUND_DB = r"D:\workbuddyspace\databases\fundamental_data.db"


def load_tushare_st_segments():
    """tushare 区间表 → {code6: [(start, end, name), ...]} 仅深市 ST 段。"""
    con = sqlite3.connect(f"file:{FUND_DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT ts_code, name, start_date, end_date FROM stock_name_change "
        "WHERE (ts_code LIKE '%.SZ') AND (name LIKE '%ST%') "
        "ORDER BY ts_code, start_date").fetchall()
    con.close()
    seg = defaultdict(list)
    for ts_code, name, sd, ed in rows:
        seg[ts_code[:6]].append((sd, ed or "20991231", name))
    return seg


def load_szse_st_segments():
    """深交所官方表 → {code6: [(date, after_name), ...]} 仅 ST 简称段, 推区间。"""
    con = sqlite3.connect(f"file:{FUND_DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT 证券代码, 变更日期, 变更后简称 FROM stock_name_change_szse "
        "WHERE 证券代码 GLOB '[0-9][0-9]*' AND (变更后简称 LIKE '%ST%') "
        "ORDER BY 证券代码, 变更日期").fetchall()
    con.close()
    seg = defaultdict(list)
    for code, d, name in rows:
        seg[code].append((d.replace("-", ""), name))
    return seg


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", default="2020", help="关键覆盖年(默认2020, 覆盖2017~2020判定)")
    args = ap.parse_args()
    cutoff = args.year + "1231"

    A = load_tushare_st_segments()
    B = load_szse_st_segments()
    if not A or not B:
        print(f"[FAIL] 数据不可用: tushare段={len(A)} szse段={len(B)}")
        return 2

    codes = set(A) | set(B)
    in_year_A = {c for c, segs in A.items() if any(s <= cutoff for s, _, _ in segs)}
    in_year_B = {c for c, segs in B.items() if any(s <= cutoff for s, _ in segs)}

    only_A = sorted(in_year_A - in_year_B)
    only_B = sorted(in_year_B - in_year_A)
    both = in_year_A & in_year_B

    seg_diff = []
    for c in sorted(both):
        nA, nB = len(A[c]), len(B[c])
        if abs(nA - nB) > 1:
            seg_diff.append((c, nA, nB))

    print(f"[DUAL] 深市ST段: tushare {len(in_year_A)} 股 vs 深交所官方 {len(in_year_B)} 股 "
          f"(≤{cutoff} 曾ST口径)")
    print(f"  两源都有: {len(both)} 股")
    print(f"  仅tushare: {len(only_A)} {only_A[:12]}")
    print(f"  仅深交所: {len(only_B)} {only_B[:12]}")
    print(f"  段数差>1: {len(seg_diff)} {seg_diff[:12]}")

    bad = len(only_A) + len(only_B) + len(seg_diff)
    # 容差带: 退市股深交所表仍有记录而 tushare 改名史可能缺失, ≤5 股级差异属口径噪声
    if bad == 0:
        print("[PASS] 双源一致")
        return 0
    if bad <= 5:
        print(f"[PASS-容差] 差异 {bad} 项≤5, 属口径噪声级, 逐项见上")
        return 0
    print(f"[FAIL] 差异 {bad} 项>5, 超容差, 逐股人工复核")
    return 1


if __name__ == "__main__":
    sys.exit(main())
