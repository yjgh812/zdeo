# -*- coding: utf-8 -*-
"""第七轮 D1 的补充 (2026-11-29, **设计之外**): 次新股回避规则在模拟盘真实买入里能拦住多少.
 读归因库的买入成交记录 (2026-07-22 起), 按买入当天的真实上市天数分档, 看各档的笔数、金额占比, 以及买入日收盘起 20 个交易日的收益
 (个股: 行情库前复权收盘价; 基准: 同日全体主板+创业板股票同口径的等权平均). 只读; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
con = sqlite3.connect("file:D:/zcodesj/attribution/attribution.db?mode=ro", uri=True)
tr = pd.read_sql("select trade_date, code, name, price, amount, volume from trade_records where upper(action)='BUY'", con); con.close()
tr["code"] = tr["code"].astype(str).str.extract(r"(\d{6})$", expand=False); tr["d"] = pd.to_datetime(tr["trade_date"].astype(str), format="%Y%m%d", errors="coerce")
tr = tr.dropna(subset=["d", "code"]).sort_values(["d", "code"]).reset_index(drop=True)
dup = tr.duplicated(["d", "code", "price", "volume"], keep="first"); tr = tr[~dup].reset_index(drop=True)
ci = sqlite3.connect("file:D:/workbuddyspace/factor_engine/data/dragon_quant.db?mode=ro", uri=True)
I = pd.read_sql("select code, list_date from stock_info where lower(trim(instrument_type))='stock'", ci); ci.close()
I["code"] = I["code"].astype(str).str[-6:].str.zfill(6); I = I[I["code"].str[:2].isin(["60", "00", "30"])].drop_duplicates("code")
I["ld"] = pd.to_datetime(I["list_date"].astype(str), format="%Y%m%d", errors="coerce")
D = R.load_daily(["close"]).sort_values(["code", "date"]).reset_index(drop=True)
g = D.groupby("code", sort=False); D["c20"] = g["close"].shift(-20) / D["close"] - 1                      # 当日收盘 -> 之后第 20 行收盘
bench = D.groupby("date")["c20"].mean()                                                                 # 同日全体主板+创业板股票同口径的等权平均
X = tr.merge(I[["code", "ld"]], on="code", how="left").merge(D[["code", "date", "c20", "close"]].rename(columns={"date": "d"}), on=["code", "d"], how="left")
X["age"] = (X["d"] - X["ld"]).dt.days; X["ex20"] = X["c20"] - X["d"].map(bench)
lap(f"买入成交 {len(tr):,} 笔 ({tr['d'].min().date()} ~ {tr['d'].max().date()}), 去掉同日同股同价同量的重复 {int(dup.sum())} 笔; 能对上行情与上市日的 {int(X['age'].notna().sum()):,} 笔, 其中 20 日收益已出来的 {int(X['c20'].notna().sum()):,} 笔")
cuts = [-1, 59, 239, 364, 547, 729, 10 ** 7]; labs = ["<60天", "60~239天", "240~364天", "365~547天", "548~729天", ">=730天"]
X["档"] = pd.cut(X["age"], cuts, labels=labs).astype(str)
tot_amt = X["amount"].sum()
print("\n  按买入当天的真实上市天数:")
print("  " + "档".ljust(12) + "笔数".rjust(6) + "金额占比".rjust(9) + "有20日结果".rjust(10) + "20日收益 均值/中位%".rjust(24) + "相对同日全体 均值/中位(个点)".rjust(30) + "上涨比例".rjust(9))
for k in labs + ["合计"]:
    z = X if k == "合计" else X[X["档"] == k]
    if len(z) == 0: continue
    zz = z[z["c20"].notna()]
    print("  " + k.ljust(12) + f"{len(z):>6}" + f"{z['amount'].sum() / tot_amt * 100:>8.1f}%" + f"{len(zz):>10}" +
          (f"{zz['c20'].mean() * 100:>+12.2f} / {zz['c20'].median() * 100:>+7.2f}" if len(zz) else "-".rjust(22)) +
          (f"{zz['ex20'].mean() * 100:>+14.2f} / {zz['ex20'].median() * 100:>+7.2f}" if len(zz) else "-".rjust(22)) + (f"{(zz['c20'] > 0).mean() * 100:>8.0f}%" if len(zz) else ""))
y = X[X["age"] < 548]; print(f"\n  上市不满一年半的买入合计 {len(y)} 笔 ({len(y) / max(len(X), 1) * 100:.1f}%), 金额占 {y['amount'].sum() / tot_amt * 100:.1f}%; 其中上市不满一年的 {int((X['age'] < 365).sum())} 笔")
print("  买入日各档的成交均价中位 (元):", {k: round(float(v), 2) for k, v in X.groupby("档")["price"].median().items()})
print("EXIT=0")
