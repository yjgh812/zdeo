# -*- coding: utf-8 -*-
"""只读诊断 (2026-11-30, D2 实施时的伪象定位): PIT v2 的 pit_avail_date 每个报告期只有一个日期 —— 诊断并留证. 只打印."""
import sqlite3, pandas as pd
c = sqlite3.connect("file:D:/zcodesj/factor_pit.db?mode=ro", uri=True)
A = pd.read_sql("select report_date, pit_avail_date, count(*) n from stock_factors_fundamental_pit_v2 where report_date>='20150331' and pit_avail_date is not null group by 1,2", c); c.close()
g = A.groupby("report_date").agg(dates=("pit_avail_date", "nunique"), rows=("n", "sum"), top1=("n", lambda s: int(s.max())))
g["top1_share"] = g["top1"] / g["rows"]
print("报告期数 %d; 不同披露日数 == 1 的报告期 %d (%.1f%%); top1 占比中位 %.4f" % (len(g), int((g["dates"] == 1).sum()), (g["dates"] == 1).mean() * 100, g["top1_share"].median()))
print("\n各报告期明细 (前 12 期):"); print(g.head(12).to_string())
print("\n几个报告期的唯一可见日:", {rd: A[A["report_date"] == rd]["pit_avail_date"].iloc[0] for rd in ("20171231", "20180331", "20211231", "20240331") if (A["report_date"] == rd).any()})
print("EXIT=0")
