# -*- coding: utf-8 -*-
"""stage_age_sq_test_20261208.py -- 外部材料终验：阶段内位置判定 + 横盘缩量收窄变盘（2026-12-08）。

判据真源 = reports/PREREG_STAGEAGE_SQUEEZE_20261208.md（运行前指纹自验，不一致拒绝运行）。
标签矩阵 data/six_stage_labels_20261208.npz（0暂无/1底部/2下跌/3顶撤/4突破/5上涨/6横盘）。
观测：次日收盘入场 60日超额（个股-全市场等权）；聚日=每日合票中位，NW lag6。
"""
import hashlib
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
BM = r"D:/zcodesj/data/candidate_rank_benchmark.parquet"
NPZ = r"D:/zcodesj/data/six_stage_labels_20261208.npz"
PREREG = r"D:/zcodesj/reports/PREREG_STAGEAGE_SQUEEZE_20261208.md"
FROZEN = r"D:/zcodesj/data/PREREG_STAGEAGE_SQUEEZE_FROZEN_20261208.json"
OUT = r"D:/zcodesj/data/stage_age_sq_result_20261208.json"


def log(m):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), m), flush=True)


def nw_t(x, lag=6):
    x = pd.Series(x).dropna()
    n = len(x)
    if n < 30:
        return float("nan")
    e = x - x.mean()
    s = (e * e).sum()
    for L in range(1, lag + 1):
        g = (e.iloc[L:] * e.iloc[:-L]).sum()
        s += 2 * (1 - L / (lag + 1)) * g
    v = s / n
    return float(x.mean() / np.sqrt(v / n)) if v > 0 else float("nan")


def main():
    t0 = time.time()
    # 指纹自验
    frz = json.load(open(FROZEN, encoding="utf-8"))
    fp = hashlib.sha256(open(PREREG, "rb").read()).hexdigest()
    if fp != frz["sha256"]:
        log("指纹不一致, 拒绝运行"); return 2
    log("指纹自验 MATCH %s..." % fp[:12])

    z = np.load(NPZ, allow_pickle=True)
    dates = z["dates"].astype(str); codes = z["codes"].astype(str)
    lab = z["labels"]  # int8
    n, m = lab.shape
    log("标签矩阵 %d日 x %d只" % (n, m))

    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20140101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last")
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last")
    pv = pv.reindex(index=dates, columns=codes).astype("float32").values
    av = av.reindex(index=dates, columns=codes).astype("float32").values

    bm = pd.read_parquet(BM); bm["date"] = bm.date.astype(str)
    bm = bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0)
    midx = (1 + bm).cumprod().values

    # ex60: 入场=次日收盘, 持有60td: P[i+61]/P[i+1]-1 - 市场同窗
    P, A = pv, av
    with np.errstate(invalid="ignore", divide="ignore"):
        # 向量化: 用 shift 思路
        e60 = np.full((n, m), np.nan, dtype="float32")
    P1 = np.vstack([P[1:], np.full((1, m), np.nan, dtype="float32")])      # P[i+1]
    P61 = np.vstack([P[61:], np.full((61, m), np.nan, dtype="float32")])   # P[i+61]
    ret60 = P61 / P1 - 1
    mm = pd.Series(midx).shift(-61) / pd.Series(midx).shift(-1) - 1
    e60 = (ret60 - mm.values.reshape(-1, 1)).astype("float32")
    valid = np.isfinite(e60)
    log("ex60 有效 %.1f%%" % (valid.mean() * 100))

    # MFE: max(P[i+1..i+61])/P[i+1] 用滚动max的逆序近似太绕, 直接切片太贵; 用触+20%近似=ret路径max
    # 简化: 用后续60日内最高价滑动窗口 max: rolling max forward via reversed rolling
    Pref = np.vstack([P, np.full((61, m), np.nan, dtype="float32")])
    dfP = pd.DataFrame(Pref)
    fwd_max = dfP.iloc[::-1].rolling(61, min_periods=20).max().iloc[::-1].shift(-1).values
    mfe20 = (fwd_max[:n] / P1 - 1 >= 0.20)

    # 测试A: stage-age 分桶
    def runlen(mat, s):
        same = mat == s
        out = np.zeros_like(mat, dtype=np.int32)
        for t in range(1, n):
            out[t] = np.where(same[t], out[t - 1] + 1, 0)
        return out, same

    age_bot, is_bot = runlen(lab, 1)
    age_up, is_up = runlen(lab, 5)
    log("底部日 %d, 上涨日 %d" % (is_bot.sum(), is_up.sum()))

    def bucket_stats(ages, mask, name):
        res = []
        masks = [("初期1-10", (ages >= 1) & (ages <= 10)), ("中期11-30", (ages >= 11) & (ages <= 30)),
                 ("尾声31+", (ages >= 31))]
        base = mask & valid
        for bl, bm_ in masks:
            sel = base & bm_
            vals = e60[sel]
            if len(vals) < 1000:
                res.append(dict(bucket=bl, n=int(sel.sum()), med=None)); continue
            # 聚日: 每日中位
            day = {}
            for d_ in range(n):
                v = e60[d_][sel[d_]]
                if len(v):
                    day[d_] = float(np.nanmedian(v))
            ser = pd.Series(day).sort_index()
            res.append(dict(bucket=bl, n=int(sel.sum()), med=float(np.nanmedian(vals)),
                            hit20=float(mfe20[sel].mean()), days=len(ser),
                            day_med=float(ser.median())))
        return res

    def diff_t(selA, selB):
        da, db = {}, {}
        for d_ in range(n):
            va = e60[d_][selA[d_]]; vb = e60[d_][selB[d_]]
            if len(va) >= 5: da[d_] = float(np.nanmedian(va))
            if len(vb) >= 5: db[d_] = float(np.nanmedian(vb))
        k = sorted(set(da) & set(db))
        if len(k) < 30:
            return None
        diff = pd.Series([da[x] - db[x] for x in k])
        return dict(days=len(k), med_pp=float(diff.median() * 100), t=float(nw_t(diff)))

    out = {}
    for tag, ages, mask in (("底部", age_bot, is_bot), ("上涨", age_up, is_up)):
        st = bucket_stats(ages, mask, tag)
        # 尾声 vs 初期 + 中期 vs 初期
        base = mask & valid
        d31 = diff_t(base & (ages >= 31), base & ((ages >= 1) & (ages <= 10)))
        d11 = diff_t(base & ((ages >= 11) & (ages <= 30)), base & ((ages >= 1) & (ages <= 10)))
        out["A_" + tag] = dict(buckets=st, 尾声vs初期=d31, 中期vs初期=d11)
        log("%s 分桶: %s" % (tag, json.dumps(st, ensure_ascii=False)[:200]))

    # 测试B: 横盘末段缩量+收窄
    age_box, is_box = runlen(lab, 6)
    log("横盘age>=20日 %d" % ((is_box & (age_box >= 20)).sum()))
    w5 = pd.DataFrame(av).rolling(5, min_periods=5).mean().shift(1).values
    w20 = pd.DataFrame(av).rolling(20, min_periods=20).mean().shift(1).values
    shrink_ok = np.where(w20 > 0, w5 / np.where(w20 > 0, w20, 1), np.nan)
    R = pd.DataFrame(P).pct_change().values
    s10 = pd.DataFrame(R).rolling(10, min_periods=8).std().values
    s50 = pd.DataFrame(R).shift(10).rolling(50, min_periods=40).std().values
    sq = np.where(s50 > 0, s10 / np.where(s50 > 0, s50, 1), np.nan)
    selq = is_box & (age_box >= 20) & valid
    quiet = selq & (shrink_ok < 0.8) & (sq < 0.7)
    other = selq & ~((shrink_ok < 0.8) & (sq < 0.7))
    dB = diff_t(quiet, other)
    out["B_横盘末段"] = dict(n_quiet=int(quiet.sum()), n_other=int(other.sum()),
                            quiet_med=float(np.nanmedian(e60[quiet])) if quiet.sum() else None,
                            other_med=float(np.nanmedian(e60[other])) if other.sum() else None,
                            diff=dB)
    # 变盘方向(描述层): 20td内切到{4,5} / 切到{2}
    def switch_prob(sel, targets):
        hits = 0; tot = 0
        for d_ in range(n - 21):
            idx = np.where(sel[d_])[0]
            if not len(idx): continue
            fut = lab[d_ + 1:d_ + 21]
            sw = np.isin(fut, targets).any(axis=0)[idx]
            hits += int(sw.sum()); tot += len(idx)
        return (hits / tot * 100) if tot else None
    out["B_变盘方向"] = dict(末段向好=switch_prob(quiet, [4, 5]), 末段向坏=switch_prob(quiet, [2]),
                            对照向好=switch_prob(other, [4, 5]), 对照向坏=switch_prob(other, [2]))
    log("B: %s" % json.dumps(out["B_横盘末段"], ensure_ascii=False))
    log("B变盘: %s" % json.dumps(out["B_变盘方向"], ensure_ascii=False))

    # 判据
    verdicts = {}
    candA = []
    for tag in ("底部", "上涨"):
        for nm, d_ in (("尾声vs初期", out["A_" + tag]["尾声vs初期"]), ("中期vs初期", out["A_" + tag]["中期vs初期"])):
            if d_: candA.append((tag + nm, d_))
    bestA = max(candA, key=lambda kv: kv[1]["med_pp"]) if candA else None
    verdicts["A"] = ("CONFIRMED", bestA[0], bestA[1]) if bestA and bestA[1]["med_pp"] >= 1.0 and abs(bestA[1]["t"]) >= 2 else ("FAIL", None, None)
    dB_ = out["B_横盘末段"]["diff"]
    verdicts["B"] = ("CONFIRMED", dB_) if dB_ and dB_["med_pp"] >= 1.0 and abs(dB_["t"]) >= 2 else ("FAIL", None)
    out["verdicts"] = {k: v[0] for k, v in verdicts.items()}
    out["elapsed"] = time.time() - t0
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    log("verdict A=%s B=%s → %s" % (out["verdicts"]["A"], out["verdicts"]["B"], OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
