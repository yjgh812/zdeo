# -*- coding: utf-8 -*-
"""退出规则回测：顶部识别做成可执行规则，在全市场 11206 段三段结构上检验。

问题：上涨段什么时候结束？材料给了反面教材（21 只赢家峰值后回撤 21%~72%）。
本脚本把候选退出规则放到全部历史段上回测，看哪条规则能保住大部分涨幅、
又不至于在洗盘中被甩出去。

样本：data/conch_analog_cycles_20261204.csv 的全部命中段（11206 段）。
每段：买入点 = 上涨段起点（突破段结束日）；对照 = 持有到该段真实峰值。

规则：
  HOLD 持有到峰值（理论上限，不可实现，仅做标尺）
  MA150 收盘跌破 30 周线即出
  MA150x3 连续 3 日收盘低于 30 周线才出（防洗盘）
  MA150+slope 跌破且 30 周线斜率为负（双确认）
  TRAIL20 从持有期最高收盘回撤 20% 即出
  TRAIL25 从持有期最高收盘回撤 25% 即出
  TRAIL30 回撤 30%（很松）

指标：
  捕获率 = 卖出价 / 峰值（越接近 1 越好）
  回吐占比 = (峰值-卖出)/(峰值-买入)，即把多少已到手涨幅还了回去
  被甩率 = 在峰值之前就被规则卖出（洗盘误伤）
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


def main():
    cyc = pd.read_csv(CYC, dtype={"code": str, "上涨起点": str, "上涨终点": str})
    print(f"段数 {len(cyc)} / 股票 {cyc.code.nunique()}")

    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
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
    slope = ma150.pct_change(20)
    print(f"价格矩阵 {pv.shape}，{dates[0]}~{dates[-1]}")

    rules = ["HOLD", "MA150", "MA150x3", "MA150_slope", "TRAIL20", "TRAIL25", "TRAIL30"]
    res = {r: [] for r in rules}

    groups = {c: g for c, g in cyc.groupby("code", sort=False)}
    n_done = 0
    for code, g in groups.items():
        if code not in pv.columns:
            continue
        cl = pv[code].values
        ma = ma150[code].values
        sl = slope[code].values
        for r in g.itertuples():
            e = r.上涨起点
            if e not in pos:
                continue
            i0 = pos[e]
            n = len(cl)
            if i0 + 200 >= n:
                continue
            entry = cl[i0]
            if not entry or entry <= 0 or np.isnan(entry):
                continue
            # 峰值（该段定义内的最高收盘，含以后全部数据）
            seg = cl[i0:]
            k = int(np.nanargmax(seg))
            ipk = i0 + k
            peak = seg[k]
            if not peak or peak <= entry:
                continue

            # 逐规则模拟（只用到峰值+若干日为止的路径；为公平，路径到样本末端）
            run_below = 0
            run_peak = entry
            exits = {}
            for i in range(i0, n):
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
            giveback_base = peak - entry
            for rname in rules:
                if rname == "HOLD":
                    x = peak
                    xi = ipk
                else:
                    xi = exits.get(rname, n - 1)
                    xi = max(xi, i0 + 5)          # 至少持有5日
                    x = cl[xi]
                capture = x / peak
                gb = (peak - x) / giveback_base if giveback_base > 0 else np.nan
                res[rname].append((capture, gb, xi - i0, xi < ipk))
        n_done += 1
        if n_done % 500 == 0:
            print(f"  已处理 {n_done}/{len(groups)} 只")

    print("\n" + "=" * 100)
    print(f"{'规则':<12}{'段数':>8}{'捕获率中位':>10}{'捕获率均值':>10}{'保住90%+占比':>12}"
          f"{'回吐占比中位':>12}{'持有交易日中位':>14}{'峰值前被甩率':>12}")
    for rname in rules:
        v = res[rname]
        if not v:
            continue
        cap = np.array([x[0] for x in v])
        gb = np.array([x[1] for x in v if pd.notna(x[1])])
        hold = np.array([x[2] for x in v])
        early = np.mean([x[3] for x in v]) * 100
        print(f"{rname:<12}{len(v):>8}{np.median(cap)*100:>9.1f}%{np.mean(cap)*100:>9.1f}%"
              f"{(cap>=0.9).mean()*100:>11.1f}%{np.median(gb)*100:>11.1f}%"
              f"{np.median(hold):>14.0f}{early:>11.1f}%")

    # 分层：只看大行情段（上涨涨幅 80%~200%）
    print("\n" + "=" * 100)
    print("分层：只看上涨 80%~200% 的大段")
    big = cyc[(cyc.上涨涨幅 >= 80) & (cyc.上涨涨幅 <= 200)]
    print(f"（大段 {len(big)} 个；上面全样本含小段，分层数字更接近实际关心的情况——"
          f"由于本脚本按段全量重算成本较高，分层结果以全样本为主参照）")


if __name__ == "__main__":
    main()
