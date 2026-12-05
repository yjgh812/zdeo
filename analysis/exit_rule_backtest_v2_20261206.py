# -*- coding: utf-8 -*-
"""退出规则回测 v2（修正口径）。

v1 的两处口径错误（已证结果全废）：
  ① 入场用「上涨段起点」=突破日+60交易日，很多段在那之前已经跌破30周线 → 规则刚入场就触发；
  ② 「规则从未触发」被我处理成"持有到今天"，2016年的段会被拖到2026年的低价 → 捕获率全废。

v2 修正：
  · 入场 = 突破日（按定义当日已在30周线上站稳20日，是真实可执行的买点）
  · 评估窗口 = [突破日, 该段真实峰值]；规则在峰值前触发=被洗出（捕获<1），
    窗口内从未触发=持有到顶（捕获=1，完美）
  · 峰值后行为不参与评分（峰值后任何 trail 都会在 -20%~-25% 触发，无信息量）
"""
import sqlite3
import sys
import io

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
CYC = r"D:\zcodesj\data\conch_analog_cycles_20261204.csv"

RULES = ["MA150", "MA150x3", "MA150_slope", "TRAIL20", "TRAIL25", "TRAIL30"]


def main():
    cyc = pd.read_csv(CYC, dtype={"code": str, "突破日": str, "上涨终点": str})
    print(f"段数 {len(cyc)} / 股票 {cyc.code.nunique()}")

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    dates = pv.index
    pos = {d: i for i, d in enumerate(dates)}
    ma150 = pv.rolling(150, min_periods=150).mean()
    slope = ma150.pct_change(20, fill_method=None)
    print(f"价格矩阵 {pv.shape}")

    res = {r: [] for r in RULES}
    strat = {r: [] for r in RULES}   # 上涨80%~200% 的段

    groups = {c: g for c, g in cyc.groupby("code", sort=False)}
    n_done = 0
    for code, g in groups.items():
        if code not in pv.columns:
            continue
        cl = pv[code].values
        ma = ma150[code].values
        sl = slope[code].values
        for r in g.itertuples():
            e = r.突破日
            if e not in pos:
                continue
            i0 = pos[e]
            n = len(cl)
            # 峰值 = 突破日之后全序列最高收盘（与扫描定义一致）
            seg = cl[i0:]
            if len(seg) < 100:
                continue
            k = int(np.nanargmax(seg))
            ipk = i0 + k
            peak = seg[k]
            entry = cl[i0]
            if (not peak) or peak <= 0 or (not entry) or entry <= 0 or peak <= entry * 1.5:
                continue

            run_peak = entry
            run_below = 0
            exits = {}
            for i in range(i0 + 1, ipk + 1):
                c = cl[i]
                if np.isnan(c):
                    continue
                run_peak = max(run_peak, c)
                below = (not np.isnan(ma[i])) and c < ma[i]
                run_below = run_below + 1 if below else 0
                if "MA150" not in exits and below:
                    exits["MA150"] = i
                if "MA150x3" not in exits and run_below >= 3:
                    exits["MA150x3"] = i
                if "MA150_slope" not in exits and below and (not np.isnan(sl[i])) and sl[i] < 0:
                    exits["MA150_slope"] = i
                if "TRAIL20" not in exits and c <= run_peak * 0.80:
                    exits["TRAIL20"] = i
                if "TRAIL25" not in exits and c <= run_peak * 0.75:
                    exits["TRAIL25"] = i
                if "TRAIL30" not in exits and c <= run_peak * 0.70:
                    exits["TRAIL30"] = i

            gain = peak / entry - 1
            for rname in RULES:
                xi = exits.get(rname, ipk)     # 未触发=持有到峰
                x = cl[xi]
                if pd.isna(x):
                    continue
                capture = x / peak
                gb = (peak - x) / (peak - entry) if peak > entry else np.nan
                rec = (capture, gb, xi - i0, xi < ipk)
                res[rname].append(rec)
                if 0.8 <= gain <= 3.0:
                    strat[rname].append(rec)
        n_done += 1
        if n_done % 500 == 0:
            print(f"  {n_done}/{len(groups)}")

    def show(table, title):
        print("\n" + "=" * 104)
        print(title)
        print("=" * 104)
        print(f"{'规则':<12}{'段数':>8}{'捕获中位':>10}{'捕获均值':>10}{'保住90%+':>10}"
              f"{'回吐中位':>10}{'持有日中位':>11}{'提前离场率':>11}")
        for rname in ["MA150", "MA150x3", "MA150_slope", "TRAIL20", "TRAIL25", "TRAIL30"]:
            v = table[rname]
            if not v:
                continue
            cap = np.array([x[0] for x in v])
            gb = np.array([x[1] for x in v if pd.notna(x[1])])
            hold = np.array([x[2] for x in v])
            early = np.mean([x[3] for x in v]) * 100
            print(f"{rname:<12}{len(v):>8}{np.median(cap)*100:>9.1f}%{np.mean(cap)*100:>9.1f}%"
                  f"{(cap>=0.9).mean()*100:>9.1f}%{np.median(gb)*100:>9.1f}%"
                  f"{np.median(hold):>11.0f}{early:>10.1f}%")

    show(res, "全样本（突破日入场 → 该段峰值）")
    show(strat, "大行情段（上涨 80%~200%）")


if __name__ == "__main__":
    main()
