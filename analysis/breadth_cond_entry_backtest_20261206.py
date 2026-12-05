# -*- coding: utf-8 -*-
"""宽度条件化入场回测（预注册 PREREG_BREADTH_COND_AND_FORECAST_20261206.md 回测一）。

假设：全时段 R1+R2 突破入场负超额（已判死），但宽度≥40% 时的同款入场可能转正。
分组唯一变量 = 入场日宽度 ≥40% 与否。双退出臂（-8% 止损 / 无止损）。
"""
import sys
import io
import os

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\zcodesj")
sys.path.insert(0, r"D:\zcodesj\analysis")

from market_breadth_signal_20261205 import build_pivot   # noqa: E402

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
COOLDOWN = 60
HORIZONS = (60, 120, 250)
STOPS = {"stop8": 0.92, "nostop": None}


def nw_t(x):
    s = pd.Series(x).dropna().values
    n = len(s)
    if n < 15:
        return np.nan
    mu = s.mean()
    se = s.std(ddof=1) / np.sqrt(n)
    return mu / se if se > 0 else np.nan


def main():
    pv_src = build_pivot()                     # 拼接序列（宽度用，2014+）
    ma_b = pv_src.rolling(150, min_periods=150).mean()
    above_b = pv_src > ma_b
    nv = (ma_b.notna() & pv_src.notna()).sum(axis=1)
    breadth = (above_b.sum(axis=1) / nv.where(nv >= 500)).dropna()
    breadth.index = breadth.index.astype(str)
    print(f"宽度序列 {len(breadth)} 天，{breadth.index[0]}~{breadth.index[-1]}")

    # 价格/成交量主矩阵（qfq，2016+）
    import sqlite3
    con = sqlite3.connect(f"file:{QFQ_DB}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' "
                    "OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
    dates = pv.index.astype(str)
    n = len(dates)
    ma250 = pv.rolling(250, min_periods=250).mean()
    above = (pv > ma250).fillna(False).astype(bool)     # NaN>NaN 本身即 False
    cross = above & ~above.shift(1).fillna(True)
    volok = vv >= 1.5 * vv.rolling(20, min_periods=20).mean()
    stand3 = above.rolling(3, min_periods=3).min() == 1
    min40 = pv.rolling(40, min_periods=40).min()
    min250 = pv.rolling(250, min_periods=250).min()
    max250 = pv.rolling(250, min_periods=250).max()

    # 每日 R1 成熟 + 分位（向量化）
    mature = (min250 < min40) & min40.notna()
    pos = (pv - min250) / (max250 - min250)
    r1_ok_mat = mature & (pos <= 0.7)

    # 市场等权前瞻基准
    ret1 = pv.pct_change(fill_method=None)
    mkt = ret1.mean(axis=1)
    nav = (1 + mkt).cumprod()
    fwd_mkt = {h: (nav.shift(-h) / nav - 1) for h in HORIZONS}

    entries = []
    last_i = {}
    arr_cross = cross.values
    arr_volok = volok.values
    arr_stand = stand3.values
    arr_r1 = r1_ok_mat.values
    arr_above = above.values
    arr_pos_na = pos.isna().values
    pos_arr = pos.values
    b_arr = breadth.reindex(dates).values

    n_rows, n_cols = pv.shape
    for cj in range(n_cols):
        col_cross = arr_cross[:, cj]
        col_volok = arr_volok[:, cj]
        col_stand = arr_stand[:, cj]
        col_r1 = arr_r1[:, cj]
        col_cl = pv.values[:, cj]
        col_above = arr_above[:, cj]
        fv = int(np.argmax(~np.isnan(col_cl)))
        li = -10 ** 9
        for i in range(250, n - 3):
            if not (col_cross[i] and col_volok[i]):
                continue
            if not (col_above[i] and col_above[i + 1] and col_above[i + 2]):
                continue
            if not col_r1[i]:
                continue
            if np.isnan(col_cl[i]) or i - fv < 250:
                continue
            if i - li < COOLDOWN:
                continue
            li = i
            e = i + 2
            entries.append((dates[e], dates[i], col_cl[e], cj, e, i))

    print(f"信号入场 {len(entries)} 个")

    # 结算
    recs = []
    pv_arr = pv.values
    for d_e, d_sig, entry, cj, e, i_sig in entries:
        col = pv_arr[:, cj]
        b = b_arr[e]
        qual = bool(b >= 0.40) if not np.isnan(b) else False   # breadth 存的是 0~1 分数
        rec = dict(date=d_e, code=int(cj), qual=qual)
        stop_i = {k: None for k in STOPS}
        for k, thr in STOPS.items():
            if thr is None:
                continue
            for j in range(e + 1, min(e + 250, n_rows)):
                cc = col[j]
                if not np.isnan(cc) and cc <= entry * thr:
                    stop_i[k] = j
                    break
        for h in HORIZONS:
            j = min(e + h, n_rows - 1)
            for k, thr in STOPS.items():
                si = stop_i[k]
                if thr is None:
                    v = col[j] / entry - 1 if not np.isnan(col[j]) else np.nan
                else:
                    jj = j
                    if si is not None and si <= j:
                        jj = si
                    v = col[jj] / entry - 1
                rec[f"{k}_r{h}"] = v
        recs.append(rec)
    out = pd.DataFrame(recs)
    out["date"] = out["date"].astype(str)

    # 基准
    def cluster_ex(sub, h, stop):
        col = f"{stop}_r{h}"
        g = sub.groupby("date")[col].mean().dropna()
        bm = fwd_mkt[h].reindex(g.index).dropna() * 100
        ex = g - bm
        return ex.mean(), nw_t(ex.values), (ex > 0).mean() * 100

    for stop in ["stop8", "nostop"]:
        print(f"\n=== {stop} 臂 ===")
        for arm, mask in [("条件臂(宽度≥40%)", out.qual), ("对照臂(宽度<40%)", ~out.qual)]:
            sub = out[mask.fillna(False)]
            if len(sub) < 30:
                print(f"  {arm}: 样本不足({len(sub)})")
                continue
            line = f"  {arm} n={len(sub)}"
            for h in HORIZONS:
                ex, t, wr = cluster_ex(sub, h, stop)
                raw = sub[f"{stop}_r{h}"]
                line += f" ｜ T+{h} {raw.mean()*100:+.1f}%/超额{ex:+.1f}pp(t={t:+.1f})"
            print(line)

    print("\n判定标准（冻结）：条件臂 T+120 聚类超额>0 且 t≥2 → 假设成立；否则机械入场整体终结。")


if __name__ == "__main__":
    main()
