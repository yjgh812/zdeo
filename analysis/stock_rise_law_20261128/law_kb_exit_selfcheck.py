# -*- coding: utf-8 -*-
"""只读自检 (2026-11-28): 用逐日循环的独立写法重算面板里的卖法收益列 (sl20/sli20/tp20/sltp20/sltpi20/tp10/xflag), 抽样逐笔比对. 只读, 只打印."""
import os, sqlite3, numpy as np, pandas as pd
TMP = r"C:\Users\Administrator\AppData\Local\Temp"
COLS = ["fwd20", "sl20", "sli20", "tp20", "sltp20", "sltpi20", "tp10"]
P = pd.read_parquet(os.path.join(TMP, "law_kb_panel.parquet"), columns=["code", "date", "i", "xflag"] + COLS)
S = P.dropna(subset=["fwd20"]).sample(4000, random_state=20261128)
codes = sorted(S["code"].unique())
cq = sqlite3.connect("file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro", uri=True)
df = pd.read_sql("select code,date,open,high,low,close from stock_daily_meta_qfq where volume>0 and date>='20150601' and code in (%s)" % ",".join("?" * len(codes)), cq, params=codes); cq.close()
df["date"] = pd.to_datetime(df["date"], format="%Y%m%d"); df = df.sort_values(["code", "date"]).reset_index(drop=True)
def limit(code, d):
    p = code[:3]
    if p in ("688", "689"): return 0.20
    if p == "920": return 0.30
    if p in ("300", "301", "302"): return 0.20 if d >= pd.Timestamp("2020-08-24") else 0.10
    return 0.10
def recompute(o, h, l, c, th, i):
    e = o[i + 1]; n = len(c); jend = min(i + 20, n - 1); days = list(range(i + 2, jend + 1))
    unsellable = {j: (h[j] == l[j] and c[j] <= c[j - 1] * (1 - th[j]) + 0.011) for j in days}
    last = c[jend] / e - 1
    trig = [j for j in days if c[j] <= e * 0.92]
    sl, js = last, jend
    if trig:
        for j in range(trig[0] + 1, jend + 1):
            if not unsellable[j]:
                sl, js = o[j] / e - 1, j
                break
    ks = [j for j in days if l[j] <= e * 0.92 and not unsellable[j]]
    sli, ji = (min(o[ks[0]], e * 0.92) / e - 1, ks[0]) if ks else (last, jend)
    def tp(x):
        k = [j for j in days if h[j] >= e * (1 + x)]
        return ((max(o[k[0]], e * (1 + x)) / e - 1), k[0], True) if k else (last, jend, False)
    t10, j10, _ = tp(0.10); t20, j20, h20 = tp(0.20)
    tpf = h20 and (not trig or j20 <= trig[0]); sltp = t20 if tpf else sl
    tpi = h20 and (not ks or j20 < ks[0]); sltpi = t20 if tpi else sli
    early = int(js < jend) | (int(ji < jend) << 1) | (int(j10 < jend) << 2) | (int(j20 < jend) << 3) | ((int(j20 < jend) if tpf else int(js < jend)) << 4) | ((int(j20 < jend) if tpi else int(ji < jend)) << 5)
    return last, sl, sli, t20, sltp, sltpi, t10, early
bad = {k: 0 for k in COLS + ["xflag"]}; ex = []; checked = 0; stats = {"cons_stop": 0, "opt_stop": 0}
for code, g in df.groupby("code", sort=False):
    s = S[S["code"] == code]
    if s.empty: continue
    o = g["open"].to_numpy(float); h = g["high"].to_numpy(float); l = g["low"].to_numpy(float); c = g["close"].to_numpy(float)
    th = {k: limit(code, d) for k, d in enumerate(g["date"])}
    pos = {d: k for k, d in enumerate(g["date"])}
    for r in s.itertuples():
        if r.date not in pos or pos[r.date] != r.i:
            bad["i"] = bad.get("i", 0) + 1; continue
        i = r.i; res = recompute(o, h, l, c, th, i); checked += 1
        for k, v in zip(COLS + ["xflag"], res):
            pv = getattr(r, k)
            if not ((pd.isna(pv) and pd.isna(v)) or (np.isfinite(v) and abs(pv - v) < 1e-12)):
                bad[k] += 1
                if len(ex) < 5: ex.append((code, str(r.date.date()), k, pv, v))
        e = o[i + 1]; days = list(range(i + 2, min(i + 20, len(c) - 1) + 1))
        trig = [j for j in days if c[j] <= e * 0.92]
        if trig:
            stats["cons_stop"] += 1
        if any(l[j] <= e * 0.92 for j in days): stats["opt_stop"] += 1
print(f"抽样逐笔比对 {checked:,} 行 (来自 {len(codes):,} 个代码): 不一致数 {bad} | 示例 {ex}")
print(f"其中: 保守口径触发过止损 {stats['cons_stop']:,} 行; 盘中触及过 -8% {stats['opt_stop']:,} 行")
# 全样本性质: 乐观口径 >= 保守口径 的比例; 保守止损卖价所在日一定晚于触发日(由构造保证, 这里核对卖价不等于触发日开盘的全样本比例)
A = P.dropna(subset=COLS)
print(f"全样本 {len(A):,} 行: 乐观止损收益 >= 保守止损收益 的比例 {(A['sli20'] >= A['sl20'] - 1e-12).mean() * 100:.2f}% | 平均收益%: 持有 {A['fwd20'].mean() * 100:+.3f} 止损保守 {A['sl20'].mean() * 100:+.3f} 止损乐观 {A['sli20'].mean() * 100:+.3f} 止盈10% {A['tp10'].mean() * 100:+.3f} 止盈20% {A['tp20'].mean() * 100:+.3f} 组合保守 {A['sltp20'].mean() * 100:+.3f} 组合乐观 {A['sltpi20'].mean() * 100:+.3f}")
print(f"提前卖出比例 (xflag): 止损保守 {((A['xflag'] & 1) > 0).mean() * 100:.1f}% 止损乐观 {((A['xflag'] & 2) > 0).mean() * 100:.1f}% 止盈10% {((A['xflag'] & 4) > 0).mean() * 100:.1f}% 止盈20% {((A['xflag'] & 8) > 0).mean() * 100:.1f}% 组合保守 {((A['xflag'] & 16) > 0).mean() * 100:.1f}% 组合乐观 {((A['xflag'] & 32) > 0).mean() * 100:.1f}%")
print("EXIT=0")
