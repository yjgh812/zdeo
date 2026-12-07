# -*- coding: utf-8 -*-
"""六阶段防抖双臂实证（决策支持材料，非生产改动；v1.2 状态机照旧=2日确认）。

问题（开放拍板项）：判定防抖=连续2日确认（现合同，偏准确率）vs 1日确认（偏灵敏度）哪个好？
方法：全市场分别按 CONFIRM_N=2 与 CONFIRM_N=1 生成标签矩阵，对比：
  ①标签一致率与切换次数 ②顶部/下跌切换在1日臂提前多少天 ③卖出预警质量：
  同一冻结判据（PREREG_SIX_STAGE_EXIT §二）下，两臂的"切入即卖 vs 死扛"配对差。
如实声明：两臂都为实验对照，生产标签=v1.2 冻结口径（2日），本材料只供主人拍板防抖参数。
规则真源=six_stage_rules（单一真源）；worker 内临时置 CONFIRM_N=1（spawn 进程内生效）。
输出: data/six_stage_debounce_compare_20261208.json + stdout
"""
import io
import json
import multiprocessing as mp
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
sys.path.insert(0, r"D:\zcodesj")
import six_stage_rules as SR  # noqa: E402
from six_stage_universe_stats_20261208 import load_universe, work_one  # noqa: E402
from six_stage_fwd_study import load_pivots, build_bm, nw_t, LNPZ, START  # noqa: E402
from six_stage_exit_study import run_study  # noqa: E402

OUT_JSON = r"D:\zcodesj\data\six_stage_debounce_compare_20261208.json"


def work_one_n1(args):
    """1日确认臂 worker：进程内置 CONFIRM_N=1（spawn 隔离下有效）。"""
    SR.CONFIRM_N = 1
    return work_one(args)


def build_matrix(results, keep):
    """并集日期轴 × 票 int8 标签矩阵（与宇宙统计同款）。"""
    all_dates = set()
    for r in results:
        all_dates.update(r["dates"])
    gaxis = sorted(all_dates)
    gpos = {d: i for i, d in enumerate(gaxis)}
    mat = np.full((len(gaxis), len(keep)), -1, dtype=np.int8)
    for j, r in enumerate(keep):
        for d, v in zip(r["dates"], r["labels"]):
            mat[gpos[d], j] = v
    return gaxis, mat


def switch_stats(mat):
    """切换次数统计（prev 有 bar 且≥1）。返回总数与分阶段计数。"""
    prev = np.full_like(mat, -2, dtype=np.int8)
    prev[1:] = mat[:-1]
    sw = (mat != prev) & (mat >= 0) & (prev >= 1)
    per = {}
    for lab, key in ((3, "顶部回撤"), (2, "下跌"), (4, "突破"), (5, "上涨")):
        per[key] = int((sw & (mat == lab)).sum())
    return int(sw.sum()), per


def lead_days(b_mat, a_mat):
    """B(1日)臂的顶部回撤切换比 A(2日)臂提前几天（中位）。"""
    leads = []
    n_cols = a_mat.shape[1]
    prev_a = np.full_like(a_mat, -2, dtype=np.int8)
    prev_a[1:] = a_mat[:-1]
    sw_a_top = (a_mat == 3) & (prev_a != 3) & (prev_a >= 1)
    prev_b = np.full_like(b_mat, -2, dtype=np.int8)
    prev_b[1:] = b_mat[:-1]
    sw_b_top = (b_mat == 3) & (prev_b != 3) & (prev_b >= 1)
    for c in range(n_cols):
        pa = np.where(sw_a_top[:, c])[0]
        pb = np.where(sw_b_top[:, c])[0]
        if len(pb) == 0:
            continue
        k = np.searchsorted(pa, pb)
        for j, t in enumerate(pb):
            if k[j] < len(pa):
                leads.append(int(pa[k[j]] - t))
    leads = np.array(leads)
    return int(np.median(leads)) if len(leads) else None, len(leads)


def arm_stats(cohorts, dates16):
    rows = []
    for name in ("甲_顶部回撤卖出", "乙_顶部回撤或下跌卖出"):
        sig_idx, diff = cohorts[name]
        diff = np.asarray(diff, dtype=np.float64)
        n = len(diff)
        if n < 30:
            rows.append({"arm": name, "n_pairs": n, "verdict": "样本不足"})
            continue
        dmap = {}
        for u, v in zip(sig_idx, diff):
            dmap.setdefault(dates16[u], []).append(v)
        ds = pd.Series({kk: float(np.mean(vv)) for kk, vv in dmap.items()}).sort_index()
        med_c, t_c = nw_t(ds)
        med_p = float(np.median(diff))
        rows.append({"arm": name, "n_pairs": n, "n_days": int(len(ds)),
                     "paired_median_pp": round(med_p * 100, 2),
                     "nw_t": round(float(t_c), 2) if t_c is not None and pd.notna(t_c) else None})
    return rows


def main():
    t0 = time.time()
    universe, n_all, n_st = load_universe()
    arms = {}
    for name, worker in (("N2", work_one), ("臂B", work_one_n1)):
        with mp.Pool(8) as pool:
            results = list(pool.imap_unordered(worker, universe, chunksize=16))
        ok = [r for r in results if "error" not in r and not r.get("short_hist")]
        errs = [r for r in results if "error" in r]
        ok = sorted(ok, key=lambda r: r["code"])  # 双臂列对齐关键
        gaxis, mat = build_matrix(ok, ok)
        arms[name] = {"gaxis": gaxis, "mat": mat, "n_err": len(errs), "n": len(ok),
                      "codes": [r["code"] for r in ok]}
        print(name, mat.shape, "%.0fs" % (time.time() - t0))
    A, B = arms["N2"]["mat"], arms["臂B"]["mat"]
    gaxis = arms["N2"]["gaxis"]
    valid = (A >= 0) & (B >= 0)
    agree = float((A[valid] == B[valid]).mean())
    sw_a, per_a = switch_stats(A)
    sw_b, per_b = switch_stats(B)
    lead, n_lead = lead_days(B, A)
    # 卖出预警质量：同一冻结判据下两臂对比
    idx0 = min(i for i, x in enumerate(gaxis) if x >= START)
    dates16 = gaxis[idx0:]
    codes = arms["N2"]["codes"]
    piv = load_pivots()
    Pc = piv["close"].reindex(columns=codes).reindex(dates16).values
    del piv
    bm_cum = build_bm(dates16)
    resA = run_study(A[idx0:, :], dates16, Pc, bm_cum)
    resB = run_study(B[idx0:, :], dates16, Pc, bm_cum)
    statsA = arm_stats(resA[0], dates16)
    statsB = arm_stats(resB[0], dates16)
    out = {
        "asof": time.strftime("%Y%m%d %H:%M:%S"),
        "universe_analyzed": arms["N2"]["n"], "errors": arms["N2"]["n_err"],
        "label_agreement_pct": round(agree * 100, 2),
        "switches_N2": {"total": sw_a, "per": per_a},
        "switches_N1": {"total": sw_b, "per": per_b},
        "top_switch_lead_days_median": lead, "n_top_switch_pairs": n_lead,
        "exit_study_N2": statsA, "exit_study_N1": statsB,
        "runtime_sec": round(time.time() - t0, 1),
    }
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
