# -*- coding: utf-8 -*-
"""六阶段卖出侧研究（预注册 PREREG_SIX_STAGE_EXIT_20261208.md §二判据冻结后运行）。

问题：持有期间进入"顶部回撤阶段"/"下跌区域"后，先退出 vs 继续持有120根bar，哪个更好。
队伍=切换进入{突破,上涨}的入场事件（次根bar收盘买入，无前视）；持有臂=+120根bar结算；
卖出臂甲=首次切入顶部回撤之次根bar卖出；卖出臂乙=首次切入{顶部回撤,下跌区域}之次根bar卖出；
同终点比较（卖出后视为空仓）。判定=配对差（持有−卖出）聚日NW t阈值±2。
零交易权：结果不接线闸门/卖出链。复用 six_stage_fwd_study 的装载与NW实现（单一真源）。
输出: stdout + data/six_stage_exit_study_20261208.json
"""
import io
import json
import sys
import time

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, r"D:\zcodesj\analysis")
from six_stage_fwd_study import load_pivots, build_bm, nw_t, LNPZ, START  # noqa: E402

OUT_JSON = r"D:\zcodesj\data\six_stage_exit_study_20261208.json"
HORIZON = 120


def run_study(labels16, dates16, Pc, bm_cum):
    """逐列事件走查：入场=切入{4,5}，两臂配对。返回 {组名: (信号日数组, 配对差数组)}。"""
    n_days, n_cols = labels16.shape
    out = {"甲_顶部回撤卖出": ([], []), "乙_顶部回撤或下跌卖出": ([], [])}
    n_entries = 0
    for c in range(n_cols):
        b = np.where(labels16[:, c] >= 0)[0]
        if len(b) < HORIZON + 2:
            continue
        lo = labels16[b, c]
        prev = np.full(len(lo), -2, dtype=np.int8)
        prev[1:] = lo[:-1]
        is_top = (lo == 3) & (prev != 3)
        is_tdr = ((lo == 2) | (lo == 3)) & (prev != 2) & (prev != 3) & (prev >= 1)
        pos_top = np.where(is_top)[0]
        pos_tdr = np.where(is_tdr)[0]
        ent = np.where((lo == 4) | (lo == 5))[0]
        for i in ent:
            if i == 0 or i + HORIZON >= len(lo):
                continue
            pv = prev[i]
            if pv < 1 or pv == 4 or pv == 5:
                continue
            n_entries += 1
            u = b[i]
            e0 = float(Pc[u, c])
            b0 = float(bm_cum[u])
            if not (e0 > 0) or not (b0 > 0):
                continue
            t_settle = b[i + HORIZON]
            hold = Pc[t_settle, c] / e0 - float(bm_cum[t_settle]) / b0
            k = np.searchsorted(pos_top, i, side="right")
            if k < len(pos_top):
                j = pos_top[k]
                if j + 1 <= i + HORIZON:
                    s = b[j + 1]
                    ex = Pc[s, c] / e0 - float(bm_cum[s]) / b0
                    out["甲_顶部回撤卖出"][0].append(u)
                    out["甲_顶部回撤卖出"][1].append(hold - ex)
            k = np.searchsorted(pos_tdr, i, side="right")
            if k < len(pos_tdr):
                j = pos_tdr[k]
                if j + 1 <= i + HORIZON:
                    s = b[j + 1]
                    ex = Pc[s, c] / e0 - float(bm_cum[s]) / b0
                    out["乙_顶部回撤或下跌卖出"][0].append(u)
                    out["乙_顶部回撤或下跌卖出"][1].append(hold - ex)
    return out, n_entries


def main():
    t0 = time.time()
    d = np.load(LNPZ, allow_pickle=False)
    dates_all = [str(x) for x in d["dates"]]
    idx0 = min(i for i, x in enumerate(dates_all) if x >= START)
    dates16 = dates_all[idx0:]
    labels16 = d["labels"][idx0:, :]
    piv = load_pivots()
    Pc = piv["close"].reindex(columns=[str(x) for x in d["codes"]]).reindex(dates16).values
    del piv
    bm_cum = build_bm(dates16)
    print("matrix %d x %d, %.0fs" % (labels16.shape[0], labels16.shape[1], time.time() - t0))
    cohorts, n_entries = run_study(labels16, dates16, Pc, bm_cum)
    rows = []
    for name in ("甲_顶部回撤卖出", "乙_顶部回撤或下跌卖出"):
        sig_idx, diff = cohorts[name]
        diff = np.asarray(diff, dtype=np.float64)
        n = len(diff)
        if n < 30:
            rows.append({"arm": name, "n_pairs": n, "verdict": "样本不足不判定"})
            continue
        dmap = {}
        for u, v in zip(sig_idx, diff):
            dmap.setdefault(dates16[u], []).append(v)
        ds = pd.Series({kk: float(np.mean(vv)) for kk, vv in dmap.items()}).sort_index()
        med_c, t_c = nw_t(ds)
        med_p = float(np.median(diff))
        if t_c is None or pd.isna(t_c):
            verdict = "无退出价值(统计不可判)"
        elif t_c >= 2 and med_p > 0:
            verdict = "有真实退出价值(持有优于被预警卖出)"
        elif t_c <= -2 and med_p < 0:
            verdict = "预警应当跟随(卖出臂更优=预警有真实警示力)"
        elif t_c <= -2 and med_p >= 0:
            verdict = "方向矛盾如实报告"
        elif t_c >= 2 and med_p <= 0:
            verdict = "方向矛盾如实报告"
        else:
            verdict = "无退出价值(预警仅提示位)"
        rows.append({"arm": name, "n_pairs": n, "n_days": int(len(ds)),
                     "paired_median_pp": round(med_p * 100, 2),
                     "cluster_median_pp": round(med_c * 100, 2) if med_c is not None else None,
                     "nw_t": round(float(t_c), 2) if t_c is not None and pd.notna(t_c) else None,
                     "verdict": verdict})
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    print("entries=%d runtime %.0fs -> %s" % (n_entries, time.time() - t0, OUT_JSON))
    return 0


if __name__ == "__main__":
    sys.exit(main())
