# -*- coding: utf-8 -*-
"""第七轮 D2 (2026-11-29, 设计见 reports/stock_rise_law_20261128/law_r7_design.md §3): 日线形态 —— 分时线索的十年检验.
 事件 (与 2026 年分时研究 law_intraday_test.py 同阈值): 跳空 = 开盘/昨收 - 1; 日内位置 = (收盘-最低)/(最高-最低).
   E1 低开高走 (跳空 <= -2% 且位置 >= 0.8), E2 高开低走 (跳空 >= +2% 且位置 <= 0.2), E3 收在日内最高附近 (位置 >= 0.95), E4 收在日内最低附近 (位置 <= 0.05);
   补充: E5 长上影 (上影线/昨收 >= 3%), E6 长下影 (下影线/昨收 >= 3%), E7 连涨 >= 5 日, E8 连跌 >= 5 日.
 样本: 2017-01 ~ 2025-12, 主板+创业板, 上市满 240 天, 非 ST (2021 年起), 次日是下一交易日且买得到, 复权断点邻域外. T+1 开盘买入.
 超额 = 个股 - 同日全体样本股票等权平均; 按日等权序列的 Newey-West t (滞后 = 持有期交易日数). 2026 年单独算一张表, 与分时研究对照.
 定位: 无条件的单日形态描述统计, 不是证伪档案里那些带条件策略的复活. 只读系统临时目录 parquet; 只打印."""
import time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
C = ["f1", "f5", "f20", "f60"]
D = R.load_daily(["gap", "clv", "ush", "lsh", "lu", "ld", "is_st", "cal_ok", "unb", "nbrk60", "pbrk6", "close", "age", "stk_up", "stk_dn"] + C)
n0 = len(D)
D = D[D["cal_ok"] & ~D["unb"] & (D["nbrk60"] == 0) & (D["pbrk6"] == 0) & ~D["is_st"] & (D["age"] >= 240) & (D["date"] >= "2017-01-01")].reset_index(drop=True)
U = D[D["date"] <= "2025-12-31"].reset_index(drop=True); U26 = D[D["date"] >= "2026-01-01"].reset_index(drop=True); del D
lap(f"日线 {n0:,} 行 -> 2017~2025 样本 {len(U):,} 股票-日 ({U['code'].nunique()} 只, {U['date'].nunique()} 个交易日); 2026 年 {len(U26):,} 行 ({U26['date'].nunique()} 个交易日)")
B = R.bench_by_date(U, C); B26 = R.bench_by_date(U26, ["f5", "f20"])
gap, clv, ush, lsh, lu, ld = (U[c].to_numpy() for c in ("gap", "clv", "ush", "lsh", "lu", "ld"))
E = {"E1 低开高走": (gap <= -0.02) & (clv >= 0.8), "E2 高开低走": (gap >= 0.02) & (clv <= 0.2), "E3 收在日内最高附近": clv >= 0.95, "E4 收在日内最低附近": clv <= 0.05,
     "E5 长上影": ush >= 0.03, "E6 长下影": lsh >= 0.03, "E7 连涨>=5日": U["stk_up"].to_numpy() >= 5, "E8 连跌>=5日": U["stk_dn"].to_numpy() >= 5}
def run(masks, cols=C, base=None, BB=None):
    base = U if base is None else base; BB = B if BB is None else BB
    return [(k, R.ev_stats(base, m, list(cols), BB)) for k, m in masks.items()]
# ---------- A. 全样本 ----------
rows = run(E)
R.show_ev(rows, C, "A. 八个单日形态之后 1 / 5 / 20 / 60 日的超额 (2017~2025, 全价位)", "均值(按日等权, t)/日胜率% | 末四列 = 个股口径均值")
print("  当日收盘涨停 / 跌停的股票-日占各事件的比例:", {k: "%.1f%% / %.1f%%" % ((m & lu).sum() / m.sum() * 100, (m & ld).sum() / m.sum() * 100) for k, m in E.items()})
# ---------- B. 剔除当日涨停 / 跌停 ----------
rowsB = run({k: m & ~lu & ~ld for k, m in E.items()})
R.show_ev(rowsB, C, "B. 同上, 剔除当日收盘涨停或跌停的股票-日")
# ---------- C. 分段 ----------
p1 = (U["date"] <= "2020-12-31").to_numpy(); p2 = ~p1
R.show_ev(run({k + " 2017~2020": m & p1 for k, m in E.items()}), ["f5", "f20"], "C1. 2017~2020 段 (那几年 ST 基本未剔除)")
R.show_ev(run({k + " 2021~2025": m & p2 for k, m in E.items()}), ["f5", "f20"], "C2. 2021 起段")
# ---------- D. 30 元以下 ----------
c30 = (U["close"] <= 30).to_numpy()
U30 = U[c30].reset_index(drop=True); B30 = R.bench_by_date(U30, C)
E30 = {k: m[c30] for k, m in E.items()}
R.show_ev(run(E30, base=U30, BB=B30), ["f5", "f20"], "D. 只看 30 元以下 (基准换成 30 元以下股票自身)", "占样本 %.1f%%" % (c30.mean() * 100))
# ---------- E. 2026 年对照 ----------
gap2, clv2, ush2, lsh2 = (U26[c].to_numpy() for c in ("gap", "clv", "ush", "lsh"))
E26 = {"E1 低开高走": (gap2 <= -0.02) & (clv2 >= 0.8), "E2 高开低走": (gap2 >= 0.02) & (clv2 <= 0.2), "E3 收在日内最高附近": clv2 >= 0.95, "E4 收在日内最低附近": clv2 <= 0.05,
       "E5 长上影": ush2 >= 0.03, "E6 长下影": lsh2 >= 0.03, "E7 连涨>=5日": U26["stk_up"].to_numpy() >= 5, "E8 连跌>=5日": U26["stk_dn"].to_numpy() >= 5}
c302 = (U26["close"] <= 30).to_numpy(); U2630 = U26[c302].reset_index(drop=True); B2630 = R.bench_by_date(U2630, ["f5", "f20"])
R.show_ev(run({k: m[c302] for k, m in E26.items()}, cols=["f5", "f20"], base=U2630, BB=B2630), ["f5", "f20"], "E. 2026-01 ~ 2026-11, 30 元以下 (对照上一轮分时研究: E1 -2.67 / -5.55, E2 -0.40 / -0.91, E3 -0.93 / -2.07, E4 -0.23 / -0.44)")
R.show_ev(run(E26, cols=["f5", "f20"], base=U26, BB=B26), ["f5", "f20"], "E2. 2026-01 ~ 2026-11, 全价位")
# ---------- F. 逐年 ----------
for c in ("f5", "f20"):
    R.show_years([(k, R.by_year(U, m, c, B)) for k, m in E.items()], c, B, "F. 各事件持 %d 日超额逐年" % R.h_of(c))
# ---------- G. 逐年 (剔除当日涨停 / 跌停) ----------
for c in ("f5", "f20"):
    R.show_years([(k, R.by_year(U, m & ~lu & ~ld, c, B)) for k, m in E.items()], c, B, "G. 剔除当日涨停 / 跌停后, 各事件持 %d 日超额逐年" % R.h_of(c))
# ---------- H. 事件在持有期内的极端表现 (个股口径, 持 20 日) ----------
lap("ALL DONE"); print("EXIT=0")
