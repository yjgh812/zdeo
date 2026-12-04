# -*- coding: utf-8 -*-
"""第七轮 D1 的事后探索 (2026-11-29, **设计之外**, 看到 law_r7_young.py 的结果之后才加): 上市 240~364 天的股票持 60 日月均超额约 -6 个点、十年年年为负,
 这里检验它 (a) 是不是解禁造成的, (b) 排除市值 / 估值 / 成交额的差别之后还在不在, (c) 分板块、分段的分布, (d) 上市后逐月的超额路径.
 只读系统临时目录 parquet、daily_basic、解禁表; 只打印."""
import sqlite3, time
import numpy as np, pandas as pd
import law_r6_lib as L, law_r7_lib as R
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
HS = (20, 60, 120)
D = R.load_daily(["me", "cal_ok", "unb", "is_st", "age", "cyb", "close", "amt20", "nbrk120", "f20", "f60", "f120"])
D = D[D["me"] & D["cal_ok"] & ~D["unb"] & (D["nbrk120"] == 0) & ~D["is_st"] & (D["date"] >= "2017-01-01") & (D["date"] <= "2026-10-31") & (D["age"] >= 0)].reset_index(drop=True)
D = D.rename(columns={"f20": "fwd20", "f60": "fwd60", "f120": "fwd120"}); del D["me"]
BK = {"60~239天": (60, 240), "240~364天": (240, 365), "365~729天": (365, 730)}
def bmask(lo, hi): return ((D["age"] >= lo) & (D["age"] < hi)).to_numpy()
def series(z, ex, h): return pd.Series(ex, index=z["date"].to_numpy()).dropna().groupby(level=0).mean()
def cell_line(name, z, ex_of):
    cells = ["%+.2f(%+.1f)/%2.0f%%" % ((s := series(z, ex_of[f"fwd{h}"], h)).mean() * 100, L.nw_t(s.values, max(h // 20 - 1, 0)), (s > 0).mean() * 100) if len(z) else "  -"
             for h in HS]
    print("    " + name.ljust(30) + (f"{len(z):>7,}").rjust(9) + "   ".join(c.rjust(22) for c in cells))
HEAD = "[持 20 / 60 / 120 日: 月均超额 (括号内 t) / 月度胜率]"
UM = {h: D[D["age"] >= 730].groupby("date")[f"fwd{h}"].mean() for h in HS}
# ---------- A. 解禁 ----------
c = sqlite3.connect("file:D:/zcodesj/event_calendar.db?mode=ro", uri=True)
Rl = pd.read_sql("select float_date, code, type, ratio from restricted_release_hist_em", c); c.close()
Rl["code"] = Rl["code"].astype(str).str.zfill(6); Rl["fd"] = pd.to_datetime(Rl["float_date"].astype(str), errors="coerce")
Rl["ratio"] = pd.to_numeric(Rl["ratio"], errors="coerce"); Rl = Rl.dropna(subset=["fd", "ratio"]); Rl = Rl[Rl["ratio"] > 0]
Rl = Rl.groupby(["code", "fd"], as_index=False).agg(ratio=("ratio", "max"), type=("type", "first")); Rl["首发"] = Rl["type"].astype(str).str.contains("首发")
def flag(sub, col):
    """对每个 (代码, 月末日), 其后 91 个自然日内 (约 60 个交易日) 是否有 sub 里的事件. 返回与 D 行序对齐的布尔数组
    (merge_asof 的结果按左表排序后的顺序返回, 必须先按原行号排回来 —— 第一版忘了这一步, 标记整体错位, 表 A 作废后重跑)."""
    left = D[["code", "date"]].sort_values("date")
    E = sub[["code", "fd"]].rename(columns={"fd": "date"}).assign(**{col: 1}).sort_values("date")
    m = pd.merge_asof(left, E, on="date", by="code", direction="forward", tolerance=pd.Timedelta(days=91))
    out = m[col].fillna(0); out.index = left.index
    return out.sort_index().to_numpy() > 0
has = flag(Rl, "_n"); hasi = flag(Rl[Rl["首发"]], "_i"); big = flag(Rl[Rl["ratio"] >= 0.03], "_b")           # 表里的比例是小数 (0.03 = 3%)
# 自检: 老股票在'上市满一年'那几个月应有约九成命中首发类解禁
chk = D[D["age"] >= 730].assign(age_young=0)
D["m"] = (D["age"] / 30.44).astype(int) + 1                                # 上市后第 N 个整月: N = floor(上市天数 / 30.44) + 1 (第一版忘了 +1, 标签整体错了一位、漏掉第 1 个月, 2026-11-29 独立校验员指出后改正; 定义在这里, 下面 D 节直接用)
print("解禁表 (代码, 解禁日) 事件 %d 个, 其中首发类 %d 个、比例 >= 3%% 的 %d 个; '有解禁' = 月末之后 91 个自然日内 (约 60 个交易日) 有解禁日" % (len(Rl), int(Rl["首发"].sum()), int((Rl["ratio"] >= 0.03).sum())))
print("\n  A. 各上市天数档里'之后 60 个交易日内有解禁'的比例, 以及有 / 无解禁时的超额 " + HEAD)
for k, (lo, hi) in BK.items():
    m = bmask(lo, hi); print("    " + k.ljust(30) + "有解禁 %5.1f%% (其中首发类 %4.1f%%, 比例>=3%% 的 %4.1f%%)" % ((m & has).sum() / m.sum() * 100, (m & hasi).sum() / m.sum() * 100, (m & big).sum() / m.sum() * 100))
    for lab, mm in (("  其中 有解禁", m & has), ("  其中 无解禁", m & ~has), ("    有首发类解禁", m & hasi), ("    有解禁但无首发类", m & has & ~hasi), ("    有比例>=3%的解禁", m & big)):
        z = D[mm]; cell_line(k + lab, z, {f"fwd{h}": (z[f"fwd{h}"] - z["date"].map(UM[h])).to_numpy() for h in HS})
mo = (D["age"] >= 730).to_numpy(); print("    " + "老股票(>=730天)".ljust(30) + "有解禁 %5.1f%% (其中首发类 %4.1f%%)" % ((mo & has).sum() / mo.sum() * 100, (mo & hasi).sum() / mo.sum() * 100))
lap("解禁对照完成")
print("\n  A2. 自检: 按上市后第 N 个整月看'之后 91 天内有首发类解禁'的比例 (首发原股东 12 个月锁定期到期, 应在第 10~12 个整月前后命中):",
      {int(n): "%.0f%%" % (hasi[(D["m"] == n).to_numpy()].mean() * 100) for n in (2, 4, 6, 8, 9, 10, 11, 12, 13, 14)})
# ---------- B. 2020 年起: 按流通市值 x 市净率 x 成交额 分格对照 ----------
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
BB = pd.read_sql("select ts_code, trade_date, circ_mv, pb from daily_basic where trade_date>='20191201'", c); c.close()
for k_ in ("circ_mv", "pb"): BB[k_] = pd.to_numeric(BB[k_], errors="coerce")                   # 表里混有空字符串
BB["code"] = BB["ts_code"].astype(str).str[:6]; BB["date"] = pd.to_datetime(BB["trade_date"].astype(str), format='%Y%m%d', errors='coerce')
Z = D.merge(BB[["code", "date", "circ_mv", "pb"]], on=["code", "date"], how="inner"); del BB
Z = Z[(Z["date"] >= "2020-01-01") & (Z["pb"] > 0) & (Z["circ_mv"] > 0) & (Z["amt20"] > 0)].reset_index(drop=True); Z["lamt"] = np.log(Z["amt20"])
def q(col, k=5):
    r = np.minimum(np.ceil(Z.groupby("date")[col].rank(pct=True, method="first") * k), k); return r.fillna(1).astype(int).astype(str).to_numpy()
Z["格"] = q("circ_mv") + "-" + q("pb") + "-" + q("lamt"); gcol = Z["格"].to_numpy()
G = Z.groupby(["date", "格"])[[f"fwd{h}" for h in HS]].mean()
UMZ = {h: Z[Z["age"] >= 730].groupby("date")[f"fwd{h}"].mean() for h in HS}
print("\n  2020 年起 %d 股票-月; 每月按 流通市值 x 市净率 x 成交额 各五档分成 125 格" % len(Z))
def zm(lo, hi): return ((Z["age"] >= lo) & (Z["age"] < hi)).to_numpy()
print("\n  B1. 不分格, 相对老股票 " + HEAD)
for k, (lo, hi) in BK.items():
    z = Z[zm(lo, hi)]; cell_line(k, z, {f"fwd{h}": (z[f"fwd{h}"] - z["date"].map(UMZ[h])).to_numpy() for h in HS})
print("\n  B2. 相对'同月、同格'股票 (已排除市值 / 估值 / 成交额的差别) " + HEAD)
for k, (lo, hi) in BK.items():
    m = zm(lo, hi); z = Z[m]; idx = pd.MultiIndex.from_arrays([z["date"].to_numpy(), gcol[m]])
    cell_line(k, z, {f"fwd{h}": (z[f"fwd{h}"].to_numpy() - G[f"fwd{h}"].reindex(idx).to_numpy()) for h in HS})
print("    240~364 天档在各 流通市值 / 市净率 / 成交额 档里的占比 (%), 对应老股票:")
y2 = Z[zm(240, 365)]; o_ = Z[Z["age"] >= 730]
for i, c_ in enumerate(["流通市值", "市净率", "成交额"]):
    print("      " + c_ + ": " + "  ".join("第%d档 %.1f (老 %.1f)" % (k, (y2["格"].str.split("-").str[i] == str(k)).mean() * 100, (o_["格"].str.split("-").str[i] == str(k)).mean() * 100) for k in range(1, 6)))
lap("分格对照完成")
# ---------- C. 分板块 x 分段 ----------
print("\n  C. 分板块 x 分段, 持 60 日 [月均超额 (t) / 月度胜率]")
for k, (lo, hi) in BK.items():
    for bn, bm in (("主板", ~Z["cyb"].to_numpy()), ("创业板", Z["cyb"].to_numpy())):
        for pn, pm in (("2017~2020", (Z["date"] <= "2020-12-31").to_numpy()), ("2021起", (Z["date"] > "2020-12-31").to_numpy())):
            m = zm(lo, hi) & bm & pm; z = Z[m]
            s = series(z, (z["fwd60"] - z["date"].map(UMZ[60])).to_numpy(), 60) if len(z) else None
            print("    " + f"{k} {bn} {pn}".ljust(30) + (f"{len(z):>7,}").rjust(9) + (("   %+.2f(%+.1f)/%2.0f%%" % (s.mean() * 100, L.nw_t(s.values, 2), (s > 0).mean() * 100)).rjust(22) if s is not None else "-"))
print("\n  D. 上市后第 N 个整月 (月末买入、持 20 / 60 日): 月均超额相对老股票 (个点, 括号内 t); 末行为各月股票-月")
for h in (20, 60):
    out = []; ns = []
    for n in range(1, 37):
        z = D[D["m"] == n]
        if len(z) < 150: continue
        s = series(z, (z[f"fwd{h}"] - z["date"].map(UM[h])).to_numpy(), h)
        out.append("%d:%+.2f(%+.1f)" % (n, s.mean() * 100, L.nw_t(s.values, max(h // 20 - 1, 0)))); ns.append("%d:%s" % (n, f"{len(z):,}"))
    print(f"    持 {h} 日: " + "  ".join(out)); print("             " + "  ".join(ns))
lap("ALL DONE"); print("EXIT=0")
