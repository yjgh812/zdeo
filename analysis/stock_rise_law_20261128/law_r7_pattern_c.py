# -*- coding: utf-8 -*-
"""第七轮 D2 的补充 (2026-11-29, **设计之外**): 日线形态的回避标签在模拟盘真实买入里对应多少笔.
 对每笔买入 (买入日 d), 看它前一个交易日 (d 的前一行) 的形态 —— 研究口径是"T 日收盘可知、T+1 开盘买入", 所以买入前一天就是 T 日:
   A 低开 >= 2% (不论收盘位置); B 低开高走 (低开 >= 2% 且收在日内上方 80%); C 低开 >= 2% 且盘中涨 >= 3%;
   D 前一天为止的近 20 日涨幅处于当日全市场最高 20%; E = D 且 A.
 结果 = 买入日收盘起 20 个交易日的收益 (个股: 前复权收盘价; 基准: 同日全体主板+创业板股票同口径等权平均). 只读; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
con = sqlite3.connect("file:D:/zcodesj/attribution/attribution.db?mode=ro", uri=True)
tr = pd.read_sql("select trade_date, code, name, price, amount, volume from trade_records where upper(action)='BUY'", con); con.close()
tr["code"] = tr["code"].astype(str).str.extract(r"(\d{6})$", expand=False); tr["d"] = pd.to_datetime(tr["trade_date"].astype(str), format="%Y%m%d", errors="coerce")
tr = tr.dropna(subset=["d", "code"]).drop_duplicates(["d", "code", "price", "volume"]).reset_index(drop=True)
D = R.load_daily(["close", "gap", "clv", "ret1", "ret20", "cal_ok"]).sort_values(["code", "date"]).reset_index(drop=True)
D = D[D["date"] >= "2026-06-01"].reset_index(drop=True)
g = D.groupby("code", sort=False); D["c20"] = g["close"].shift(-20) / D["close"] - 1; D["pdate"] = g["date"].shift(1)
for c in ("gap", "clv", "ret1", "ret20"): D["p_" + c] = g[c].shift(1)
D["p_intra"] = D["p_ret1"] - D["p_gap"]
U = D[D["p_ret20"].notna()].copy(); U["p_q"] = U.groupby("date")["p_ret20"].rank(pct=True)             # 买入日 d 上, "前一天近 20 日涨幅"在全体股票里的百分位
D = D.merge(U[["code", "date", "p_q"]], on=["code", "date"], how="left"); del U
bench = D.groupby("date")["c20"].mean()
X = tr.merge(D[["code", "date", "c20", "pdate", "p_gap", "p_clv", "p_intra", "p_q", "cal_ok"]].rename(columns={"date": "d"}), on=["code", "d"], how="left")
X["ex20"] = X["c20"] - X["d"].map(bench); X = X[X["cal_ok"].fillna(False).astype(bool)].reset_index(drop=True)
tot = X["amount"].sum(); ok = X["c20"].notna()
lap(f"买入 {len(X):,} 笔; 前一交易日形态可取的 {int(X['p_gap'].notna().sum()):,} 笔; 20 日收益已出来的 {int(ok.sum()):,} 笔")
EV = {"A 前一天低开 >= 2%": X["p_gap"] <= -0.02, "B 前一天低开高走": (X["p_gap"] <= -0.02) & (X["p_clv"] >= 0.8), "C 前一天低开 >= 2% 且盘中涨 >= 3%": (X["p_gap"] <= -0.02) & (X["p_intra"] >= 0.03),
      "D 前一天近 20 日涨幅在最高 20%": X["p_q"] >= 0.8, "E = D 且 A": (X["p_q"] >= 0.8) & (X["p_gap"] <= -0.02),
      "对照: 前一天高开 >= 2%": X["p_gap"] >= 0.02, "对照: 其余 (不满足 A~E)": ~((X["p_gap"] <= -0.02) | (X["p_q"] >= 0.8))}
print("\n  " + "买入前一天的特征".ljust(34) + "笔数".rjust(6) + "占比".rjust(7) + "金额占比".rjust(9) + "有20日结果".rjust(10) + "20日收益 均值/中位%".rjust(22) + "相对同日全体 均值/中位".rjust(22) + "上涨比例".rjust(9))
for k, m in list(EV.items()) + [("全部买入", np.ones(len(X), bool))]:
    z = X[pd.Series(m, index=X.index).fillna(False).to_numpy()]; zz = z[z["c20"].notna()]
    print("  " + k.ljust(34) + f"{len(z):>6}" + f"{len(z) / len(X) * 100:>6.1f}%" + f"{z['amount'].sum() / tot * 100:>8.1f}%" + f"{len(zz):>10}" +
          (f"{zz['c20'].mean() * 100:>+11.2f} / {zz['c20'].median() * 100:>+7.2f}" if len(zz) else "-".rjust(20)) +
          (f"{zz['ex20'].mean() * 100:>+13.2f} / {zz['ex20'].median() * 100:>+6.2f}" if len(zz) else "-".rjust(20)) + (f"{(zz['c20'] > 0).mean() * 100:>8.0f}%" if len(zz) else ""))
print("EXIT=0")
