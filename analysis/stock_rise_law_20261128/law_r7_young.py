# -*- coding: utf-8 -*-
"""第七轮 D1 (2026-11-29, 设计见 reports/stock_rise_law_20261128/law_r7_design.md §2): 次新股 (上市年限).
 问题: 上市不满一年、一到两年的股票, 之后的超额是否系统性不同于老股票? 次新股里哪些特征能区分好坏?
 分组: 真实上市天数 (月末日 - 身份表上市日): <60 (规则不允许买, 只作描述) / 60~119 / 120~239 / 240~364 / 365~729 / >=730. 月末信号, 次日开盘买入, 持 20 / 60 / 120 日.
 基准: 同月老股票 (上市 >=730 天、次日买得到、非 ST、之后 120 行内无复权断点) 等权平均 (主口径); 另报'全体可买股票 (>=60 天)'基准.
 月份 2017-01 ~ 2026-10. 只读系统临时目录 parquet 与 daily_basic; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
HS = (20, 60, 120)
D = R.load_daily(["me", "cal_ok", "unb", "is_st", "age", "cyb", "close", "amt20", "ret20", "ret60", "gain", "nbrk120", "f20", "f60", "f120", "f250", "lu"])
D = D[D["me"] & D["cal_ok"] & ~D["unb"] & (D["nbrk120"] == 0) & ~D["is_st"] & (D["date"] >= "2017-01-01") & (D["date"] <= "2026-10-31") & (D["age"] >= 0)].reset_index(drop=True)
D = D.rename(columns={"f20": "fwd20", "f60": "fwd60", "f120": "fwd120", "f250": "fwd250"}); del D["me"]
HS_B = HS + (250,)                                                   # 250 日只给公共函数的篮子统计用 (其窗口内是否含复权断点没有核对, 不作结论)
cuts = [-1, 59, 119, 239, 364, 729, 10 ** 7]; labs = ["<60天(不可买)", "60~119天", "120~239天", "240~364天", "365~729天", ">=730天(老股票)"]
D["档"] = pd.cut(D["age"], cuts, labels=labs).astype(str)
old = (D["age"] >= 730).to_numpy(); allb = (D["age"] >= 60).to_numpy()
UM_old = {h: D[old].groupby("date")[f"fwd{h}"].mean() for h in HS_B}; UM_all = {h: D[allb].groupby("date")[f"fwd{h}"].mean() for h in HS_B}
for h in HS_B: D[f"ex{h}"] = D[f"fwd{h}"] - D["date"].map(UM_old[h])                       # 个股超额 (相对老股票; basket 的个股口径列要用)
lap(f"月末行 (次日买得到, 非 ST) {len(D):,}; 月份 {D['date'].nunique()} 个 ({D['date'].min().date()} ~ {D['date'].max().date()})")
print("  各档股票-月 / 股票数:", {k: (int(v), int(D.loc[D['档'] == k, 'code'].nunique())) for k, v in D['档'].value_counts().sort_index().items()})
print("  上市以来涨幅可算的股票-月 (首行即上市日的股票): 60~364 天档里 %s / %s" % (f"{int(D.loc[(D['age'] >= 60) & (D['age'] < 365), 'gain'].notna().sum()):,}", f"{int(((D['age'] >= 60) & (D['age'] < 365)).sum()):,}"))
# ---------- A. 按上市天数分档 ----------
T = pd.concat([L.basket(D, (D["档"] == k).to_numpy(), k, UM=UM_old) for k in labs], ignore_index=True)
L.show(T, "A1. 按真实上市天数分组, 之后的超额 (个点) —— 基准 = 同月老股票 (>=730 天)", hs=HS, cols=("月均超额", "校正t", "月度胜率%", "个股胜率%"))
T = pd.concat([L.basket(D, (D["档"] == k).to_numpy(), k, UM=UM_all) for k in labs], ignore_index=True)
L.show(T, "A2. 同上 —— 基准换成'全体可买股票 (>=60 天)'", hs=HS, cols=("月均超额", "校正t", "月度胜率%"))
# ---------- B. 逐年 ----------
young = (D["age"] >= 60) & (D["age"] < 240); y1 = (D["age"] >= 240) & (D["age"] < 365); y2 = (D["age"] >= 365) & (D["age"] < 730)
for h in (20, 60):
    print(f"\n  B. 持 {h} 日月均超额 (相对老股票) 逐年:")
    for nm, m in (("60~239天", young), ("240~364天", y1), ("365~729天", y2)):
        s = (D[m].groupby("date")[f"fwd{h}"].mean() - UM_old[h]).dropna()
        print("    " + nm.ljust(12) + " ".join(f"{y}:{v * 100:+.2f}" for y, v in s.groupby(s.index.year).mean().round(4).items()) + f"   (股票-月 {int(m.sum()):,})")
# ---------- C. 次新股内部拆分 (60~364 天; 各档在当月次新股内排) ----------
Y = D[(D["age"] >= 60) & (D["age"] < 365)].copy()
UMY = {h: UM_old[h] for h in HS_B}
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}; nm3 = ["低", "中", "高"]
Y["lamt"] = np.log(Y["amt20"].clip(lower=1))
G = Y.dropna(subset=["gain"]).copy(); G["上市以来涨幅"] = L.quint(G, "gain", 5, lambda x: nm5[x])
T = pd.concat([L.basket(G, (G["上市以来涨幅"] == v).to_numpy(), "上市以来涨幅 " + v, UM=UMY) for v in nm5.values()], ignore_index=True)
L.show(T, "C1. 次新股 (60~364 天) 内部: 按上市以来涨幅 (月末收盘 / 上市首日收盘 - 1) 分五档", hs=HS, cols=("月均超额", "校正t", "月度胜率%"))
print("  各档切点中位数 (涨幅):", G.groupby("date")["gain"].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(3).to_dict())
Y["近20日"] = L.tercile_label(Y, "ret20", nm3); Y["成交额"] = L.tercile_label(Y, "amt20", nm3)
T = pd.concat([L.basket(Y, (Y["近20日"] == x).to_numpy(), "近 20 日涨幅 " + x, UM=UMY) for x in nm3] + [L.basket(Y, (Y["成交额"] == x).to_numpy(), "20 日日均成交额 " + x, UM=UMY) for x in nm3] +
              [L.basket(Y, (~Y["cyb"]).to_numpy(), "主板", UM=UMY), L.basket(Y, Y["cyb"].to_numpy(), "创业板", UM=UMY)], ignore_index=True)
L.show(T, "C2. 次新股 (60~364 天) 内部: 近 20 日涨幅三档 / 成交额三档 / 板块", hs=HS, cols=("月均超额", "校正t", "月度胜率%"))
print("\n  C3. 按上市年份 (同一年上市的公司作为一个批次; 相对老股票, 持 60 日月均超额 / 股票-月):")
Y["上市年"] = (Y["date"] - pd.to_timedelta(Y["age"], unit="D")).dt.year
s = (Y.groupby(["上市年", "date"])["fwd60"].mean() - UM_old[60]).dropna().groupby(level=0).mean() * 100
print("    " + " ".join(f"{int(y)}:{v:+.2f}" for y, v in s.items())); print("    股票-月:", {int(k): int(v) for k, v in Y.groupby("上市年").size().items()})
# ---------- D. 2020 年起: 流通市值与换手率 ----------
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
BB = pd.read_sql("select ts_code, trade_date, circ_mv, turnover_rate from daily_basic where trade_date>='20191201'", c); c.close()
BB["code"] = BB["ts_code"].astype(str).str[:6]; BB["date"] = pd.to_datetime(BB["trade_date"].astype(str), format='%Y%m%d', errors='coerce')
for k_ in ("circ_mv", "turnover_rate"): BB[k_] = pd.to_numeric(BB[k_], errors="coerce")          # 表里混有空字符串, 必须显式转数值, 否则排名会按字符串排
Z = Y.merge(BB[["code", "date", "circ_mv", "turnover_rate"]], on=["code", "date"], how="left"); del BB
Z = Z[Z["date"] >= "2020-01-01"].copy(); Z["流通市值"] = L.tercile_label(Z, "circ_mv", nm3); Z["换手率"] = L.tercile_label(Z, "turnover_rate", nm3)
lap(f"2020 年起次新股股票-月 {len(Z):,}, 其中能取到流通市值的 {int(Z['circ_mv'].notna().sum()):,}、换手率的 {int(Z['turnover_rate'].notna().sum()):,}")
for h in HS_B: Z[f"ex{h}"] = Z[f"fwd{h}"] - Z.groupby("date")[f"fwd{h}"].transform("mean")    # 这里基准是同期全体次新股自身
T = pd.concat([L.basket(Z, (Z["流通市值"] == x).to_numpy(), "流通市值 " + x) for x in nm3] + [L.basket(Z, (Z["换手率"] == x).to_numpy(), "换手率 " + x) for x in nm3] +
              [L.basket(Z, ((Z["流通市值"] == "低") & (Z["换手率"] == "低")).to_numpy(), "小市值 & 低换手"), L.basket(Z, ((Z["流通市值"] == "高") & (Z["换手率"] == "高")).to_numpy(), "大市值 & 高换手")], ignore_index=True)
L.show(T, "D. 2020 年起, 次新股 (60~364 天) 内部: 流通市值三档 / 换手率三档 (基准换成同期全体次新股自身)", hs=(20, 60), cols=("月均超额", "校正t", "月度胜率%"))
# ---------- E. 更细的上市天数 (持 60 日, 相对老股票) ----------
cuts2 = [59, 119, 179, 239, 299, 364, 499, 729, 1094, 1824, 10 ** 7]; labs2 = ["60~119", "120~179", "180~239", "240~299", "300~364", "365~499", "500~729", "730~1094", "1095~1824", ">=1825"]
b2 = pd.cut(D["age"], cuts2, labels=labs2).astype(str)
print("\n  E. 更细的上市天数分档, 持 20 / 60 / 120 日月均超额 (相对老股票 >=1825 天, 括号内 t) / 月度胜率:")
UM_o2 = {h: D[D["age"] >= 1825].groupby("date")[f"fwd{h}"].mean() for h in HS}
for k in labs2:
    z = D[b2 == k]; cells = []
    for h in HS:
        s = (z.groupby("date")[f"fwd{h}"].mean() - UM_o2[h]).dropna(); cells.append(f"{s.mean() * 100:+.2f}({L.nw_t(s.values, max(h // 20 - 1, 0)):+.1f})/{(s > 0).mean() * 100:.0f}%")
    print(f"    {k:>10} 天: {int(len(z)):>7,} 股票-月  " + "   ".join(cells))
lap("ALL DONE"); print("EXIT=0")
