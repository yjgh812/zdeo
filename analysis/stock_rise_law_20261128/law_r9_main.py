# -*- coding: utf-8 -*-
"""第九轮 D1+D2+D3 (2026-11-30, 设计见 reports/stock_rise_law_20261128/law_r9_design.md): 偏度 / 市场 beta / 上行波动占比.
 D1 偏度 (彩票偏好假设: 过去 250 行日收益偏度最高的股票之后跑输; 预注册预期=最高档负);
 D2 市场 beta (过去 250 行对全市场等权日收益的回归斜率; 无强预期);
 D3 上行波动占比 (过去 250 行上行日波动 / 总波动; 无预期; 与分时域判死的 INTRADAY-UPVOL 区分=日线域、波动方向结构而非水平).
 口径: 月末面板 (r9 日线的月末行, 次日买得到, 非 ST, 断点邻域外, 上市满 240 天), 2017-01 ~ 2026-10;
 超额 = 个股 f_h - 当月全体可买股票等权平均; 月均超额的 NW t 滞后 = h/20-1; 分档 = 每月横截面五档.
 控制 (逐月秩回归): 对数成交额、对数流通市值 (2020 起)、20 日涨幅、波动水平 (vol250). 只读; 只打印."""
import os, sqlite3, time, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
import law_r6_lib as L, law_r9_lib as R
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
t0_ = time.time()
def lap(m): print(f"[{time.time() - t0_:6.1f}s] {m}", flush=True)
HS = (20, 60, 120, 250); F = [f"f{h}" for h in HS]
P = pd.read_parquet(os.path.join(TMP, "law_r9_daily.parquet"),
                    columns=["code", "date", "me", "cal_ok", "unb", "nbrk120", "is_st", "age", "close", "amt20", "ret20", "cyb",
                             "skew250", "skew120", "beta250", "beta120", "upvol250", "upvol120", "vol250", "vol120"] + F)
U = P[P["me"] & P["cal_ok"] & ~P["unb"] & (P["nbrk120"] == 0) & ~P["is_st"] & (P["age"] >= 240) & (P["date"] >= "2017-01-01") & (P["date"] <= "2026-10-31")].reset_index(drop=True); del P
U = U.rename(columns={c: f"fwd{h}" for h, c in zip(HS, F)})
for h in HS: U[f"ex{h}"] = U[f"fwd{h}"] - U.groupby("date")[f"fwd{h}"].transform("mean")
UM = {h: U.groupby("date")[f"fwd{h}"].mean() for h in HS}
U["lamt"] = np.log(U["amt20"].clip(lower=1))
lap(f"月末面板宇宙 {len(U):,} 股票-月, {U['date'].nunique()} 个月 ({U['date'].min().date()} ~ {U['date'].max().date()})")
nm5 = {1: "1 最低", 2: "2 偏低", 3: "3 中等", 4: "4 偏高", 5: "5 最高"}
# 2020 起流通市值
c = sqlite3.connect("file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro", uri=True)
BB = pd.read_sql("select ts_code, trade_date, circ_mv from daily_basic where trade_date>='20191201'", c); c.close()
BB["code"] = BB["ts_code"].astype(str).str[:6]; BB["date"] = pd.to_datetime(BB["trade_date"].astype(str), format='%Y%m%d', errors='coerce')
for k_ in ("circ_mv",): BB[k_] = pd.to_numeric(BB[k_], errors="coerce")
U = U.merge(BB[["code", "date", "circ_mv"]], on=["code", "date"], how="left"); del BB
U["lmv"] = np.log(U["circ_mv"].clip(lower=1))
def run_dim(col, w, lab, hs=(20, 60, 120, 250), extra_ctrl=None):
    ok = U[col].notna()
    V = U[ok].copy()
    q = np.ceil(V.groupby("date")[col].rank(pct=True).mul(5).clip(upper=4.999)).to_numpy()  # 每月横截面五档 (v2.14 第一版误用全样本池化 qcut, 虚增价差 ~18%, 校验员甲乙对照暴露后改正)
    V["档"] = pd.Series(q, index=V.index).map(lambda x: nm5[int(x)])
    UMV = {h: V.groupby("date")[f"fwd{h}"].mean() for h in HS}
    for h in HS: V[f"ex{h}"] = V[f"fwd{h}"] - V["date"].map(UMV[h])
    T = pd.concat([L.basket(V, (V["档"] == v).to_numpy(), f"{lab} {v}", UM=UMV) for v in nm5.values()], ignore_index=True)
    L.show(T, f"{lab}: 按过去 {w} 行 {col} 五档 (每月横截面; 基准 = 当月该维度可算股票自身) —— 之后 {hs} 的月均超额 (个点)", hs=hs, cols=("月均超额", "校正t", "月度胜率%", "个股胜率%"))
    print(f"  各档股票-月: {int((V['档'] == '1 最低').sum())} ~ {int((V['档'] == '5 最高').sum())}; 各档切点中位数:", V.groupby('date')[col].quantile([0.2, 0.4, 0.6, 0.8]).unstack().median().round(3).to_dict())
    hi = V["档"] == "5 最高"; lo = V["档"] == "1 最低"
    for h in (20, 60):
        a = V[hi].groupby("date")[f"fwd{h}"].mean(); b = V[lo].groupby("date")[f"fwd{h}"].mean(); dd = (a - b).dropna()
        print(f"    最高减最低 持 {h} 日: 月均 {dd.mean() * 100:+.2f} 个点, t {L.nw_t(dd.values, max(h // 20 - 1, 0)):+.2f}, 月度胜率 {(dd > 0).mean() * 100:.0f}%, {len(dd)} 个月; 逐年: " + " ".join(f"{y}:{v * 100:+.2f}" for y, v in dd.groupby(dd.index.year).mean().items()))
    p1 = (V["date"] <= "2020-12-31").to_numpy()
    for h in (20, 60):
        a1 = V[hi & p1].groupby("date")[f"fwd{h}"].mean(); b1 = V[lo & p1].groupby("date")[f"fwd{h}"].mean(); d1 = (a1 - b1).dropna()
        a2 = V[hi & ~p1].groupby("date")[f"fwd{h}"].mean(); b2 = V[lo & ~p1].groupby("date")[f"fwd{h}"].mean(); d2 = (a2 - b2).dropna()
        print(f"    两段 最高减最低 持 {h} 日: 2017~2020 {d1.mean() * 100:+.2f} (t {L.nw_t(d1.values, max(h // 20 - 1, 0)):+.2f}, {len(d1)} 月) | 2021起 {d2.mean() * 100:+.2f} (t {L.nw_t(d2.values, max(h // 20 - 1, 0)):+.2f}, {len(d2)} 月)")
    c30 = (V["close"] <= 30).to_numpy()
    U30 = V[c30].copy(); UM30 = {h: U30.groupby("date")[f"fwd{h}"].mean() for h in HS}
    for h in HS: U30[f"ex{h}"] = U30[f"fwd{h}"] - U30["date"].map(UM30[h])
    T = pd.concat([L.basket(U30, (U30["档"] == v).to_numpy(), f"{lab} {v}", UM=UM30) for v in nm5.values()], ignore_index=True)
    L.show(T, f"  同上, 只看 30 元以下 (基准换成 30 元以下股票自身)", hs=(20, 60), cols=("月均超额", "校正t", "月度胜率%"))
    return V
# ---------- 三维度 ----------
print("#" * 20 + " D1 收益偏度 (彩票偏好假设; 预注册预期 = 最高档之后跑输) " + "#" * 20)
V1 = run_dim("skew250", 250, "偏度250")
print("\n  D1 与其他维度的秩相关 (全样本合并):")
print("    skew250 vs beta250:", round(U[["skew250", "beta250"]].corr(method='spearman').iloc[0, 1], 3), "| skew250 vs upvol250:", round(U[["skew250", "upvol250"]].corr(method='spearman').iloc[0, 1], 3), "| skew250 vs vol250:", round(U[["skew250", "vol250"]].corr(method='spearman').iloc[0, 1], 3))
Fm = L.fm(U[U["skew250"].notna() & U["circ_mv"].notna()], [f"ex{h}" for h in HS], ["skew250", "lamt", "lmv", "ret20", "vol250"])
L.show_fm(Fm, "D1 逐月秩回归 (含波动水平控制): 远期超额的秩 ~ 秩(偏度) + 秩(对数成交额) + 秩(对数流通市值) + 秩(20日涨幅) + 秩(vol250)")
print("#" * 20 + " D2 市场 beta " + "#" * 20)
V2 = run_dim("beta250", 250, "beta250")
print("\n  D2 beta250 vs vol250 秩相关:", round(U[["beta250", "vol250"]].corr(method='spearman').iloc[0, 1], 3), "(若 > 0.8, beta 单独解读无意义)")
Fm = L.fm(U[U["beta250"].notna() & U["circ_mv"].notna()], [f"ex{h}" for h in HS], ["beta250", "lamt", "lmv", "ret20", "vol250"])
L.show_fm(Fm, "D2 逐月秩回归 (含波动水平控制): 远期超额的秩 ~ 秩(beta) + 秩(对数成交额) + 秩(对数流通市值) + 秩(20日涨幅) + 秩(vol250)")
print("#" * 20 + " D3 上行波动占比 (无方向预期) " + "#" * 20)
V3 = run_dim("upvol250", 250, "上行波动占比250")
print("\n  D3 upvol250 vs vol250 秩相关:", round(U[["upvol250", "vol250"]].corr(method='spearman').iloc[0, 1], 3))
Fm = L.fm(U[U["upvol250"].notna() & U["circ_mv"].notna()], [f"ex{h}" for h in HS], ["upvol250", "lamt", "lmv", "ret20", "vol250"])
L.show_fm(Fm, "D3 逐月秩回归 (含波动水平控制): 远期超额的秩 ~ 秩(上行波动占比) + 秩(对数成交额) + 秩(对数流通市值) + 秩(20日涨幅) + 秩(vol250)")
# ---------- 120 日敏感性 (每维度只报主表) ----------
print("#" * 20 + " 120 日窗口敏感性 (各维度主表, 持 20 / 60 日) " + "#" * 20)
for col, lab in (("skew120", "偏度120"), ("beta120", "beta120"), ("upvol120", "上行波动占比120")):
    ok = U[col].notna(); V = U[ok].copy()
    q = np.ceil(V.groupby("date")[col].rank(pct=True).mul(5).clip(upper=4.999)).to_numpy()
    V["档"] = pd.Series(q, index=V.index).map(lambda x: nm5[int(x)])
    UMV = {h: V.groupby("date")[f"fwd{h}"].mean() for h in HS}
    for h in HS: V[f"ex{h}"] = V[f"fwd{h}"] - V["date"].map(UMV[h])
    T = pd.concat([L.basket(V, (V["档"] == v).to_numpy(), f"{lab} {v}", UM=UMV) for v in nm5.values()], ignore_index=True)
    L.show(T, f"{lab}: 五档 (120 行窗口敏感性)", hs=(20, 60), cols=("月均超额", "校正t"))
lap("ALL DONE"); print("EXIT=0")
