# -*- coding: utf-8 -*-
"""第七轮 D2 的事后探索 (2026-11-29, **设计之外**, 看到 law_r7_pattern.py 的结果之后才加; 结论只能当线索): 八个单日形态在之后 20 / 60 日全部为负,
 这里检验它是不是"当天波动大的股票之后跑输"的翻版, 再把形态拆成"跳空"与"日内涨跌", 并排除"近期涨跌"这个已知因素.
 当日振幅 = 上影 + 下影 + |收盘 - 开盘| / 昨收 (由 parquet 里的列拼出); 之前 20 日波动 = T 日之前 20 个交易日日收益的标准差; 近 20 日涨幅 = parquet 的 ret20.
 分层基准: 每个日期上把全体股票按若干变量各分五档拼成格, 事件行的基准 = 同日同格全体股票的平均收益 (按日等权序列的 Newey-West t, 滞后 = 持有期交易日数).
 只读系统临时目录 parquet; 只打印."""
import time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
C = ["f5", "f20", "f60"]
D = R.load_daily(["gap", "clv", "ush", "lsh", "lu", "ld", "is_st", "cal_ok", "unb", "nbrk60", "pbrk6", "close", "age", "stk_up", "stk_dn", "ret1", "ret20"] + C)
D = D[D["cal_ok"] & ~D["unb"] & (D["nbrk60"] == 0) & (D["pbrk6"] == 0) & ~D["is_st"] & (D["age"] >= 240) & (D["date"] >= "2017-01-01") & (D["date"] <= "2025-12-31")].reset_index(drop=True)
U = D[np.isfinite(D["f20"])].reset_index(drop=True); del D
prev = U.groupby("code")["ret1"].shift(1)
U["vol20"] = prev.groupby(U["code"]).transform(lambda s: s.rolling(20, min_periods=15).std())
U["amp"] = U["ush"] + U["lsh"] + (U["ret1"] - U["gap"]).abs()
B = R.bench_by_date(U, C)
gap, clv, ush, lsh, lu, ld, r20 = (U[c].to_numpy() for c in ("gap", "clv", "ush", "lsh", "lu", "ld", "ret20"))
E = {"E1 低开高走": (gap <= -0.02) & (clv >= 0.8), "E2 高开低走": (gap >= 0.02) & (clv <= 0.2), "E3 收在日内最高附近": clv >= 0.95, "E4 收在日内最低附近": clv <= 0.05,
     "E5 长上影": ush >= 0.03, "E6 长下影": lsh >= 0.03, "E7 连涨>=5日": U["stk_up"].to_numpy() >= 5, "E8 连跌>=5日": U["stk_dn"].to_numpy() >= 5}
intra = U["ret1"].to_numpy() - gap                                                   # 日内涨跌 = 收盘/开盘 - 1
I = {"I1 日内涨 >= 3%": intra >= 0.03, "I2 日内涨 >= 5%": intra >= 0.05, "I3 日内跌 <= -3%": intra <= -0.03, "I4 跳空 >= +2% (不论收盘位置)": gap >= 0.02,
     "I5 跳空 <= -2% (不论收盘位置)": gap <= -0.02, "I6 日内涨 >= 3% 且 低开 >= 2%": (intra >= 0.03) & (gap <= -0.02), "I7 日内涨 >= 3% 且 平开或高开": (intra >= 0.03) & (gap >= 0),
     "I8 日内涨 >= 3% 且 收在日内上方 80%": (intra >= 0.03) & (clv >= 0.8)}
E = {k: m & ~lu & ~ld for k, m in E.items()}; I = {k: m & ~lu & ~ld for k, m in I.items()}        # 都剔除当日涨停 / 跌停
lap(f"样本 {len(U):,} 股票-日")
def head(title):
    print("\n" + "=" * 8 + " " + title + " " + "=" * 8)
    print("  " + "事件".ljust(30) + "事件数".rjust(9) + "".join(("持%d日 均值(t)/胜率%%" % R.h_of(c)).rjust(24) for c in C) + "个股均值".rjust(24))
def line(k, st):
    print("  " + k.ljust(30) + ("{:,}".format(st[C[0]]["n"])).rjust(9) + "".join(("%+.2f(%+.1f)/%2.0f" % (st[c]["mean"], st[c]["t"], st[c]["win"])).rjust(24) for c in C) + "".join(("%+.2f" % st[c]["smean"]).rjust(8) for c in C))
def plain(masks, title):
    head(title)
    for k, m in masks.items(): line(k, R.ev_stats(U, m, C, B))
def quint(col, q=5):
    """每个日期上按 col 分 q 档 (第 1 档最低); 缺失记第 1 档并返回'是否有效'."""
    b = np.minimum(np.ceil(U.groupby("date")[col].rank(pct=True, method="first") * q), q); ok = np.isfinite(b.to_numpy(float))
    return b.fillna(1).astype(int).to_numpy(), ok
def cells_of(cols):
    return np.array(["-".join(map(str, p)) for p in zip(*[quint(c)[0] for c in cols])], dtype=object)
def matched(masks, title, cells, dmask=None, split=None):
    """事件相对'同日同格'股票的超额. cells: 每行的格标签; dmask: 日期范围; split: (名称, 每行的档位数组) -> 每个事件再按它拆五行."""
    G = U.groupby([U["date"], pd.Series(cells, index=U.index)])[C].mean(); head(title)
    items = list(masks.items())
    if split is not None: items = [(k + " | %s第%d档" % (split[0], q), m & (split[1] == q)) for k, m in items for q in range(1, 6)]
    for k, m in items:
        mm = m if dmask is None else (m & dmask)
        z = U[mm]; idx = pd.MultiIndex.from_arrays([z["date"].to_numpy(), cells[mm]]); st = {}
        for c in C:
            ex = pd.Series(z[c].to_numpy(float) - G[c].reindex(idx).to_numpy(float), index=z["date"].to_numpy()).dropna(); s = ex.groupby(level=0).mean()
            st[c] = dict(n=int(len(ex)), mean=s.mean() * 100, t=L.nw_t(s.values, R.h_of(c)), win=(s > 0).mean() * 100, smean=ex.mean() * 100)
        line(k, st)
# ---------- A. 事件行的波动特征 ----------
amp = U["amp"].to_numpy(); v20 = U["vol20"].to_numpy()
print("\n" + "=" * 8 + " A. 各事件当天的振幅与之前 20 日波动 (中位数; 全体股票-日作对照; 已剔除当日涨停 / 跌停) " + "=" * 8)
print("  " + "事件".ljust(30) + "事件数".rjust(9) + "当日振幅中位%".rjust(14) + "之前20日波动中位%".rjust(18) + "振幅>=5%占比".rjust(13) + "近20日涨幅中位%".rjust(16))
def aline(k, m): print("  " + k.ljust(30) + ("{:,}".format(int(m.sum()))).rjust(9) + ("%.2f" % (np.nanmedian(amp[m]) * 100)).rjust(14) + ("%.2f" % (np.nanmedian(v20[m]) * 100)).rjust(18) + ("%.1f" % ((amp[m] >= 0.05).mean() * 100)).rjust(13) + ("%+.2f" % (np.nanmedian(r20[m]) * 100)).rjust(16))
aline("全体股票-日", np.ones(len(U), bool))
for k, m in E.items(): aline(k, m)
for k, m in I.items(): aline(k, m)
# ---------- B. 振幅本身当事件 ----------
plain({"当日振幅 >= 5%": amp >= 0.05, "当日振幅 >= 8%": amp >= 0.08, "当日振幅 < 2% (对照)": amp < 0.02}, "B. 当日振幅本身当事件 (相对同日全体)")
# ---------- C. 不分层 与 单变量分层 ----------
plain(E, "C0. 八个形态相对同日全体 (不分层; 与 law_r7_pattern.py 的 B 表同口径, 但去掉了远期收益缺失的行)")
c_amp = cells_of(["amp"]); c_vol = cells_of(["vol20"]); c_av = cells_of(["amp", "vol20"]); c_avr = cells_of(["amp", "vol20", "ret20"])
matched(E, "C1. 相对'同日、同振幅档'股票", c_amp); lap("振幅分层")
matched(E, "C2. 相对'同日、同波动档'股票", c_vol); lap("波动分层")
matched(E, "C3. 相对'同日、同振幅档、同波动档'股票 (25 格)", c_av); lap("振幅x波动")
# ---------- D. 25 格分层下: 分段 与 拆解 ----------
p1 = (U["date"] <= "2020-12-31").to_numpy(); p2 = ~p1
matched(E, "D1. 25 格分层, 2017~2020 段 (那几年 ST 基本未剔除)", c_av, p1)
matched(E, "D2. 25 格分层, 2021~2025 段", c_av, p2)
matched(I, "D3. 拆解: 用'日内涨跌'与'跳空'当事件 (25 格分层, 全样本)", c_av)
matched(I, "D4. 同上, 2021~2025 段", c_av, p2)
# ---------- E. 再排除"近 20 日涨幅" ----------
matched(E, "E1. 相对'同日、同振幅档、同波动档、同近 20 日涨幅档'股票 (125 格)", c_avr)
matched(I, "E2. 拆解事件, 同上 125 格", c_avr)
q20 = quint("ret20")[0]
matched({k: I[k] for k in ("I5 跳空 <= -2% (不论收盘位置)", "I1 日内涨 >= 3%", "I6 日内涨 >= 3% 且 低开 >= 2%")}, "E3. 25 格分层下, 再按近 20 日涨幅分五档 (第 1 档跌得最多, 第 5 档涨得最多)", c_av, None, ("近20日涨幅", q20))
matched({k: E[k] for k in ("E1 低开高走", "E6 长下影", "E3 收在日内最高附近")}, "E4. 同上, 三个形态事件", c_av, None, ("近20日涨幅", q20))
lap("ALL DONE"); print("EXIT=0")
