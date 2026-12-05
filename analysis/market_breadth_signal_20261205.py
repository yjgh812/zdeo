# -*- coding: utf-8 -*-
"""市场宽度信号量化：宽度从深谷回升到多少，才算「海螺式起点」。

口径（先冻结后计算，全部变体透明列出，不挑最好的报）：
  宽度 = 当日收盘价站稳 MA150(30周线) 的股票数 / 有有效 MA150 的股票数
  序列 = 原始价×k ⊕ 前复权 拼接（同海螺扫描的地基，2016 年前分红未复权、老价略偏低）
  市场收益 = 全宇宙等权日收益累乘（日度再平衡的等权指数）

  信号 = 宽度上穿阈值 T，且此前 60 个交易日内宽度最低曾低于 D（保证是"从深谷回升"）
  变体：(T,D) ∈ {(25,15),(25,20),(30,15),(30,20),(40,20),(40,25)}

  出场 = 宽度跌破 20%（事后回看每次信号的持有区间收益与最大回撤）

产出：
  · 宽度序列关键读数（海螺突破日 2016-08-08、2019-03、2024-10、2026-06-30、最新）
  · 每个变体的全部历史信号事件表（入场日/出场日/持有收益/持有期最大回撤）
  · 与"任意一天买入"基线的对比
"""
import sqlite3
import sys
import io
import os

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
OUT_MD = r"D:\zcodesj\reports\market_breadth_signal_20261205.md"

MA_WIN = 150
START = "20140601"          # 拼接序列起点（保证 2016 年起宽度有 150 日历史）
VARIANTS = [(25, 15), (25, 20), (30, 15), (30, 20), (40, 20), (40, 25)]
EXIT_THR = 20
MIN_UNIVERSE = 500          # 当日有效 MA150 股票数下限，低于则宽度不可信


def build_pivot():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT date, code, close FROM stock_daily_raw "
                      "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%') "
                      "AND date >= " + START.replace("-", ""), con)
    con.close()
    for d in (q, raw):
        d["date"] = d["date"].astype(str)
        d["code"] = d["code"].astype(str).str.zfill(6)
        d["close"] = d["close"].astype("float32")
    q = q[~q.code.str.startswith("688")].drop_duplicates(["code", "date"])
    raw = raw[~raw.code.str.startswith("688")].drop_duplicates(["code", "date"])
    dates = sorted(d for d in q.date.unique() if d >= START)
    codes = sorted(q.code.unique())
    print(f"日历 {len(dates)} 天 ({dates[0]}~{dates[-1]}) / 股票 {len(codes)}")

    qg = {c: g for c, g in q.groupby("code", sort=False)}
    rg = {c: g for c, g in raw.groupby("code", sort=False)}
    mat = {}
    for i, c in enumerate(qg):
        g = qg[c].sort_values("date")
        first = g.date.iloc[0]
        s = pd.Series(g.close.values, index=g.date.values)
        r = rg.get(c)
        if r is not None and len(r) and first in set(r.date):
            r0 = float(r[r.date == first].close.iloc[0])
            if r0 > 0:
                k = float(s.iloc[0]) / r0
                pre = r[r.date < first]
                pre = pre[pre.date >= START]
                if len(pre):
                    s = pd.concat([pd.Series(pre.close.values * k, index=pre.date.values), s])
        s = s[~s.index.duplicated(keep="last")].astype("float32")
        mat[c] = s.reindex(dates).values
        if (i + 1) % 1000 == 0:
            print(f"  拼接 {i+1}/{len(qg)}")
    pv = pd.DataFrame(mat, index=dates, columns=sorted(mat))
    return pv


def main():
    pv = build_pivot()
    ma = pv.rolling(MA_WIN, min_periods=MA_WIN).mean()
    above = pv > ma
    valid = ma.notna() & pv.notna()
    n_valid = valid.sum(axis=1)
    breadth = above.sum(axis=1) / n_valid.where(n_valid >= MIN_UNIVERSE)
    breadth = breadth.dropna()
    print(f"\n宽度序列 {len(breadth)} 天，{breadth.index[0]} ~ {breadth.index[-1]}")

    # 等权日收益与前瞻累计
    ret = pv.pct_change(fill_method=None).mean(axis=1)
    nav = (1 + ret).cumprod()
    fwd = {}
    for h in (60, 120, 250):
        fwd[h] = (nav.shift(-h) / nav - 1).reindex(breadth.index)

    # 关键日期读数
    L = []
    L.append("# 市场宽度信号量化（数据截至 %s）\n" % breadth.index[-1])
    L.append("> 宽度 = 收盘站稳 30 周线(MA150)的股票占比；序列为「原始价×k ⊕ 前复权」拼接，")
    L.append("> 2016 年前分红未复权（老价略偏低），仅影响 2017 年前的绝对读数，不影响信号时点。")
    L.append("> 口径先冻结：信号 = 宽度上穿 T 且此前 60 日最低曾低于 D；六组 (T,D) 全部列出，不挑最好。\n")

    L.append("## 一、关键日期的宽度读数\n")
    L.append("| 日期 | 宽度 | 说明 |")
    L.append("|---|---|---|")
    notes = [("20160808", "海螺机械突破日"), ("20161208", "海螺突破段结束(主人手标)"),
             ("20190329", "突破最密集月份的月末"), ("20241031", "第二密集月"),
             ("20260630", "多数股票的近期低点日"), (breadth.index[-1], "最新")]
    for d, note in notes:
        if d in breadth.index:
            L.append(f"| {d} | {breadth[d]*100:.1f}% | {note} |")
    L.append(f"\n当前宽度 **{breadth.iloc[-1]*100:.1f}%**；"
             f"近 60 日最低 {breadth.tail(60).min()*100:.1f}%，"
             f"2026 年内最低 {breadth[breadth.index >= '2026'].min()*100:.1f}%（@{breadth[breadth.index >= '2026'].idxmin()}）。\n")

    # 年度极值
    L.append("\n各年度宽度区间：\n")
    L.append("| 年 | 最低 | 最高 | 年末 |")
    L.append("|---|---|---|---|")
    for y, g in breadth.groupby(breadth.index.str[:4]):
        L.append(f"| {y} | {g.min()*100:.1f}% | {g.max()*100:.1f}% | {g.iloc[-1]*100:.1f}% |")

    # 基线：任意一天买入
    L.append("\n## 二、基线：不管宽度、任意一天买入等权组合的前瞻收益\n")
    L.append("| 前瞻期 | 均值 | 中位 |")
    L.append("|---|---|---|")
    for h in (60, 120, 250):
        v = fwd[h].dropna()
        L.append(f"| {h} 日 | {v.mean()*100:+.1f}% | {v.median()*100:+.1f}% |")

    # 信号事件
    L.append("\n## 三、信号事件（宽度从深谷回升）\n")
    b = breadth
    for T, D in VARIANTS:
        deep = b.rolling(60, min_periods=30).min() * 100 < D
        cross = (b * 100 >= T) & (b.shift(1) * 100 < T)
        sig = b[deep & cross]
        # 同一回升过程去重：信号后 40 个交易日内的重复信号丢弃
        keep, last_i = [], -10 ** 9
        idx_map = {d: i for i, d in enumerate(b.index)}
        for d in sig.index:
            i = idx_map[d]
            if i - last_i > 40:
                keep.append(d)
                last_i = i
        L.append(f"\n### 触发阈值 T={T}%（要求此前 60 日内宽度曾低于 {D}%）\n")
        if not keep:
            L.append("历史上无信号。\n")
            continue
        L.append("| 入场日 | 入场时宽度 | 60日 | 120日 | 250日 | 出场日(宽度<20%) | 持有收益 | 持有期最大回撤 |")
        L.append("|---|---|---|---|---|---|---|---|")
        rows60, rows120, rows250 = [], [], []
        for d in keep:
            r60 = fwd[60].get(d, np.nan)
            r120 = fwd[120].get(d, np.nan)
            r250 = fwd[250].get(d, np.nan)
            # 出场：信号后首个宽度<20% 的日子
            exit_d, hold_ret, hold_dd = "未触发", np.nan, np.nan
            i = idx_map[d]
            seg = b.iloc[i + 1:]
            hit = seg[seg < EXIT_THR / 100]
            if len(hit):
                exit_d = hit.index[0]
                j = idx_map[exit_d]
                rr = nav.iloc[i + 1:j + 1]
                if len(rr) > 1:
                    hold_ret = (rr.iloc[-1] / rr.iloc[0] - 1) * 100
                    hold_dd = (rr / rr.cummax() - 1).min() * 100
            if pd.notna(r60):
                rows60.append(r60 * 100)
            if pd.notna(r120):
                rows120.append(r120 * 100)
            if pd.notna(r250):
                rows250.append(r250 * 100)
            fmt = lambda x: ("%+.1f%%" % (x * 100)) if pd.notna(x) else "—"
            L.append(f"| {d} | {b[d]*100:.1f}% | {fmt(r60)} | {fmt(r120)} | {fmt(r250)} | "
                     f"{exit_d} | "
                     f"{'%+.1f%%' % hold_ret if pd.notna(hold_ret) else '—'} | "
                     f"{'%.1f%%' % hold_dd if pd.notna(hold_dd) else '—'} |")
        base60 = fwd[60].dropna().mean() * 100
        base120 = fwd[120].dropna().mean() * 100
        base250 = fwd[250].dropna().mean() * 100
        L.append(f"\n信号均值 vs 基线：60日 {np.mean(rows60) if rows60 else float('nan'):+.1f}% vs {base60:+.1f}% ｜ "
                 f"120日 {np.mean(rows120) if rows120 else float('nan'):+.1f}% vs {base120:+.1f}% ｜ "
                 f"250日 {np.mean(rows250) if rows250 else float('nan'):+.1f}% vs {base250:+.1f}%"
                 f"（事件数 {len(keep)}，样本少仅作方向参考）\n")

    L.append("\n## 四、现在离触发还有多远\n")
    cur = b.iloc[-1] * 100
    min60 = b.tail(60).min() * 100
    L.append(f"- 当前宽度 {cur:.1f}%，近 60 日最低 {min60:.1f}%")
    for T, D in VARIANTS:
        need = (cur < T)
        deep_ok = min60 < D
        L.append(f"- T={T}%/D={D}%：{'距离阈值 %+.1fpp' % (T-cur) if need else '已站上阈值'}；"
                 f"深谷条件{'已满足' if deep_ok else '未满足(近60日未低于 %d%%)' % D}")
    L.append("\n**结论口径**：宽度信号是「等大盘」的工具，不是选股工具；")
    L.append("事件样本少（每个变体 <10 次），任何接线都须先走影子前向验证。")

    md = "\n".join(L)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print("\n".join(L[:80]))
    print(f"\n→ {OUT_MD}")


if __name__ == "__main__":
    main()
