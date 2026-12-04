# -*- coding: utf-8 -*-
"""第九轮公共函数 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r9_design.md): 日线数据的读取、同日基准、按日等权的事件研究.
 供 law_r9_*.py 导入 (只定义函数, 不执行读写). 复用第六轮 law_r6_lib (Newey-West t、篮子统计、分档、秩回归).
 超额 = 个股 - 同日全体可比股票等权平均 (基准由调用方显式传入, 不用事件样本自身 —— 第六轮的教训)."""
import os, re
import numpy as np, pandas as pd
import law_r6_lib as L
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
PQ = os.path.join(TMP, "law_r9_daily.parquet")
HS_D = (1, 5, 20, 60, 120)
def h_of(col):
    """列名里的持有期: f20 -> 20, fo120 -> 120."""
    m = re.search(r"(\d+)$", col); return int(m.group(1)) if m else 0
def load_daily(cols):
    D = pd.read_parquet(PQ, columns=list(dict.fromkeys(["code", "date"] + list(cols))))
    D["date"] = pd.to_datetime(D["date"]); return D
def bench_by_date(D, cols):
    """基准: 每个日期上 D 全部行 (调用方须保证 D 就是基准宇宙) 的等权平均. 返回 {列名: 按日期的序列}."""
    g = D.groupby("date")
    return {c: g[c].mean() for c in cols}
def ev_stats(D, ev, cols, B, lag_mult=1.0):
    """事件研究. ev: 与 D 对齐的布尔序列 (事件行); cols: 收益列 (如 f5); B: bench_by_date 的结果.
    按日等权口径: 每个日期先算事件行的平均收益减同日基准, 再对日期平均; t 用 Newey-West, 滞后 = 持有期交易日数 x lag_mult.
    个股口径: 每个事件行的收益减同日基准后平均 (事件多的日期权重大). 金额单位: 个点."""
    z = D[ev.fillna(False).values if hasattr(ev, "values") else ev]
    g = z.groupby("date"); out = {}
    for c in cols:
        if c not in z or len(z) == 0: out[c] = None; continue
        s = (g[c].mean() - B[c].reindex(g[c].mean().index)).dropna()
        ex = z[c].to_numpy(float) - z["date"].map(B[c]).to_numpy(float); ex = ex[np.isfinite(ex)]
        out[c] = dict(n=int(len(ex)), days=len(s), mean=s.mean() * 100, t=L.nw_t(s.values, max(int(round(h_of(c) * lag_mult)), 0)), win=(s > 0).mean() * 100,
                      smean=ex.mean() * 100 if len(ex) else np.nan, swin=(ex > 0).mean() * 100 if len(ex) else np.nan)
    return out
def show_ev(rows, cols, title, note=""):
    """rows: [(名称, {列名: 统计})] -> 一张表: 名称 | 事件数 | 各持有期: 按日等权均值(t)/日胜率% | 个股均值."""
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8 + (("  " + note) if note else ""))
    print("  " + "事件".ljust(30) + "事件数".rjust(9) + "".join(("持%d日 均值(t)/胜率%%" % h_of(c)).rjust(24) for c in cols) + "个股均值".rjust(34))
    for nm, st in rows:
        cells = []; ind = []
        for c in cols:
            s = st.get(c) if st else None
            cells.append(("%+.2f(%+.1f)/%2.0f" % (s["mean"], s["t"], s["win"])).rjust(24) if s else "-".rjust(24))
            ind.append(("%+.2f" % s["smean"]).rjust(8) if s else "-".rjust(8))
        n = (st[cols[0]]["n"] if st and st.get(cols[0]) else 0)
        print("  " + nm.ljust(30) + ("{:,}".format(n)).rjust(9) + "".join(cells) + "".join(ind))
def by_year(D, ev, col, B):
    """事件在某列上的按年: 按日等权均值 (个点) / 事件数."""
    z = D[ev.fillna(False).values if hasattr(ev, "values") else ev]
    if len(z) == 0: return {}
    s = (z.groupby("date")[col].mean() - B[col].reindex(z.groupby("date")[col].mean().index)).dropna()
    return {int(y): (v * 100) for y, v in s.groupby(s.index.year).mean().items()}
def show_years(rows, col, B_by, title):
    print("\n  " + title + " (按日等权均值, 个点):")
    ys = sorted({y for _, st in rows for y in st})
    print("  " + "事件".ljust(30) + "".join(str(y).rjust(8) for y in ys))
    for nm, st in rows: print("  " + nm.ljust(30) + "".join(("%+.2f" % st[y]).rjust(8) if y in st else "-".rjust(8) for y in ys))
