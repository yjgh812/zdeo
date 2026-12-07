# -*- coding: utf-8 -*-
"""六阶段×前瞻收益研究（预注册 PREREG_SIX_STAGE_FWD_20261208.md §二判据冻结后运行）。

回答：进入某阶段之后 N 日，主动买入的超额收益含义。标签=six_stage_labels_20261208.npz。
判定只看冻结判据（§二）：T+120 聚日（按信号日合票）NW t 阈值 ±2。
零交易权：判定结果不接线任何闸门，呈现层引用须主人另裁。
用法: python analysis/six_stage_fwd_study.py
输出: stdout 表 + data/six_stage_fwd_study_20261208.json
"""
import io
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, r"D:\zcodesj")
from candidate_rank_settle import universe_daily_returns  # noqa: E402  基准唯一真源

LNPZ = r"D:\zcodesj\data\six_stage_labels_20261208.npz"
QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
HORIZONS = (20, 60, 120)
START = "20160101"
PHASE_NAMES = {1: "底部区域", 2: "下跌区域", 3: "顶部回撤阶段", 4: "突破阶段", 5: "上涨阶段", 6: "横盘震荡区域"}
OUT_JSON = r"D:\zcodesj\data\six_stage_fwd_study_20261208.json"


def load_pivots():
    con = sqlite3.connect("file:%s?mode=ro" % QFQ_DB, uri=True)
    q = pd.read_sql("SELECT date, code, open, high, low, close FROM stock_daily_meta_qfq WHERE date>='20150601' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q["close"] > 0].drop_duplicates(["code", "date"])
    piv = {}
    for col in ("open", "high", "low", "close"):
        piv[col] = q.pivot_table(index="date", columns="code", values=col, aggfunc="last").astype("float32")
    return piv


def build_bm(dates_axis):
    bm = universe_daily_returns()
    m = dict(zip(bm["date"].astype(str), bm["ret"].astype(float)))
    rets = []
    for d in dates_axis:
        v = m.get(str(d))
        rets.append(v if (v is not None and np.isfinite(v)) else 0.0)
    rets = np.array(rets, dtype=np.float64)
    return np.cumprod(1 + rets)


def extract_events(labels16):
    """切换日事件：当日=Y 且前一日 X≥1 且 X≠Y（前一日有bar由X≥1保证）。"""
    prev = np.full_like(labels16, -2, dtype=np.int8)
    prev[1:] = labels16[:-1]
    ev = {}
    for y in range(1, 7):
        m = (labels16 == y) & (prev >= 1) & (prev != y)
        tt, cc = np.where(m)
        ev[y] = (tt.astype(np.int64), cc.astype(np.int64))
    return ev


def settle_all(ev, labels16, dates16, Pc, O, H, L, bm_cum):
    """逐事件结算：own-calendar 下一根bar入场（T+1收盘口径），一字剔除，own N日bar后结算。"""
    n_rows, n_cols = labels16.shape
    bars = [np.where(labels16[:, c] >= 0)[0] for c in range(n_cols)]
    out = {}
    for y, (tt, cc) in ev.items():
        e = {k: [] for k in HORIZONS}
        sig = {k: [] for k in HORIZONS}
        n_skip_limit, n_uncompleted = 0, 0
        for t, c in zip(tt, cc):
            b = bars[c]
            p = int(np.searchsorted(b, t, side="right"))
            if p >= len(b) - 1:
                n_uncompleted += 1
                continue
            u = b[p]
            if O[u, c] == H[u, c] == L[u, c]:
                n_skip_limit += 1
                continue
            e0 = float(Pc[u, c])
            b0 = float(bm_cum[u])
            if not (e0 > 0) or not (b0 > 0):
                n_uncompleted += 1
                continue
            for k in HORIZONS:
                s_pos = p + k
                if s_pos < len(b):
                    s = b[s_pos]
                    e[k].append(float(Pc[s, c]) / e0 - float(bm_cum[s]) / b0)
                    sig[k].append(t)
        out[y] = (e, {kk: np.array(sig[kk], dtype=np.int64) for kk in HORIZONS}, n_skip_limit, n_uncompleted)
    return out


def nw_t(ds):
    """聚日序列 NW t（与四阶段组合回测同款实现：lag=min(6, n/3)）。"""
    n = len(ds)
    if n < 20:
        return None, None
    lag = max(1, min(6, n // 3))
    d_ = ds - ds.mean()
    var = (d_ ** 2).sum() / n
    for L in range(1, lag + 1):
        var += 2 * (1 - L / (lag + 1)) * (d_.values[L:] * d_.values[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return ds.median(), (ds.mean() / se if se > 0 else np.nan)


def main():
    t0 = time.time()
    d = np.load(LNPZ, allow_pickle=False)
    dates_all = [str(x) for x in d["dates"]]
    codes = [str(x) for x in d["codes"]]
    labels = d["labels"]
    idx0 = min(i for i, x in enumerate(dates_all) if x >= START)
    dates16 = dates_all[idx0:]
    labels16 = labels[idx0:, :]
    # 价格矩阵与基准（列对齐=关键：透视表含ST/退市遗留列，必须按标签矩阵列对齐）
    piv = load_pivots()
    for k in piv:
        piv[k] = piv[k].reindex(columns=codes)
    Pc = piv["close"].reindex(dates16).values
    O = piv["open"].reindex(dates16).values
    H = piv["high"].reindex(dates16).values
    L = piv["low"].reindex(dates16).values
    del piv
    bm_cum = build_bm(dates16)
    print("matrix %d days x %d stocks, %.0fs" % (labels16.shape[0], labels16.shape[1], time.time() - t0))
    ev = extract_events(labels16)
    res = settle_all(ev, labels16, dates16, Pc, O, H, L, bm_cum)
    rows = []
    for y in range(1, 7):
        e, sigmap, n_skip, n_unc = res[y]
        for k in HORIZONS:
            exc = np.asarray(e[k], dtype=np.float64)
            sdates = sigmap[k]
            n = len(exc)
            if n == 0:
                continue
            scat = dict(n=n,
                        median_pp=round(float(np.median(exc)) * 100, 2),
                        win_pct=round(float((exc > 0).mean()) * 100, 1))
            dmap = {}
            for tt, v in zip(sdates, exc):
                dmap.setdefault(dates16[tt], []).append(v)
            ds = pd.Series({kk: float(np.mean(vv)) for kk, vv in dmap.items()}).sort_index()
            med_c, t_c = nw_t(ds)
            rows.append({
                "phase_code": y, "phase": PHASE_NAMES[y], "horizon": k,
                "scatter": scat,
                "cluster": {"n_days": int(len(ds)),
                            "median_pp": round(med_c * 100, 2) if med_c is not None else None,
                            "nw_t": round(float(t_c), 2) if t_c is not None and pd.notna(t_c) else None},
                "skip_limit": n_skip, "uncompleted": n_unc,
            })
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    for r in rows:
        if r["horizon"] == 120:
            tc = r["cluster"]["nw_t"]
            mc = r["cluster"]["median_pp"]
            verdict = ("无区分力" if tc is None or abs(tc) < 2 else ("正边际" if tc > 0 else "负边际"))
            print("%s T+120 聚日: n日=%d 中位=%+.2fpp t=%s 散点n=%d 中位=%+.2fpp 胜率=%.1f%% -> %s" % (
                r["phase"], r["cluster"]["n_days"], mc, tc, r["scatter"]["n"], r["scatter"]["median_pp"],
                r["scatter"]["win_pct"], verdict))
    print("runtime %.0fs -> %s" % (time.time() - t0, OUT_JSON))
    return 0


if __name__ == "__main__":
    sys.exit(main())
