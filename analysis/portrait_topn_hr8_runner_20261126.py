#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_topn_hr8_runner_20261126.py — H-R8 家族内 Top-N 排序·预注册验证 runner
================================================================================
PREREG: data/PREREG_PORTRAIT_TOPN_HR8_V1_20261126.json (指纹 727eaaf6ee6e4088 跑前冻结)
设问: 在已验证家族(H-R6 规则8: pos60==b3 ∧ vola20==b0)内部按某候选排序取 Top-N, 其未来20日
      超额(对同日全市场 fwd20 中位)是否显著高于家族整体, 且样本内外方向一致。
候选(冻结): C1 turn_pctl60 升序 / C2 amt20 降序 / C3 pos60 升序 / C4 vola20 升序; N∈{10,20}; 共 8 假设。
流程: 全量日线(>=20160101 有效行, 不降采样) -> 19 特征(H-R6 compute_feats19 只读复用) + amt20
      + fwd20 + 同日全市场 fwd20 中位基准 -> 超额 -> 家族掩码
      -> IS(2016-2022)/OOS(2024-最新) 逐日: 在「家族命中 ∧ 候选分数有效 ∧ 超额有效」的股票里
         按分数最优取 Top-N, 当日有效数>=2N 才纳入; x_t=Top-N 等权超额均值,
         f_t=当日全部有效家族命中超额均值, d_t=x_t-f_t -> NW(20) t
      -> G1 主判据/verdict(PREREG verdict_rule 逐字) + G2/G3/G4 次要指标(只呈现)。
家族口径(主人 2026-11-26 会话内裁决「H-R6 原始精确边界」): 家族 = H-R6 规则8 的精确桶
      (runner 按 H-R6 同程序在 IS 降采样行重算全精度五分位边, 校验其 6dp 值 == H-R6/PREREG 冻结值,
      再按 H-R6 digitize 语义分桶)。PREREG 的 6dp 阈值是 H-R6 发布的舍入显示值; 作字面阈值会少 42 行
      (全样本家族约 42.6 万行)且无法复现锚点 -> 字面口径结果作为敏感性对照披露(只呈现, 不参与判定)。
锚点(fail-closed, 不一致 exit 4): OOS 家族行数 207673 / 行级超额均值 +2.302%(±0.01pp) / NW(20) t=3.870(±0.01);
      口径 = H-R6 OOS 窗 20230101~20261119 且 fwd20 可计算性截止 20261119(H-R6 运行时库末日)。
验收(fail-closed, 自检不过 exit 6, 不落盘):
      双跑   run1/run2 两份 JSON 剔除顶层 run_info 后逐字节一致(run_info.body_sha256 = 剔除后正文 sha256);
      独立复算 纯 pandas 另路(不走主代码路径)重算 IS/OOS 各 1 个交易日 4 候选 x 2 档 N 的 Top-N 成员与 x_t/f_t;
      自检   Top-N 成员全部满足家族条件; d_t 天数 == x_t 天数 == f_t 天数; 纳入日有效数 >= 2N; 日内代码升序。
用法: python -I -B analysis/portrait_topn_hr8_runner_20261126.py [run2]
零交易权; 数据只读; 结果不自动接线; 除本 runner 与结果 JSON 外不新建/不改任何文件。
"""
import os

# 单线程 BLAS: 数值确定性(run1/run2 逐字节一致的前提之一; 必须在 import numpy 前)
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import hashlib
import json
import sqlite3
import sys
import time

# 零副作用: 本 runner 之外不新建/更新任何文件(含 analysis/__pycache__ 的 .pyc)
sys.dont_write_bytecode = True

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PREREG_PATH = r"D:\zcodesj\data\PREREG_PORTRAIT_TOPN_HR8_V1_20261126.json"
HR6_REPORT = r"D:\zcodesj\reports\HR6_COMBO_RESULT_20261120.json"
QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
FUND_DB = r"D:\workbuddyspace\databases\fundamental_data.db"
OUT1 = r"D:\zcodesj\reports\HR8_TOPN_RESULT_20261126.json"
OUT2 = OUT1.replace(".json", "_run2.json")

D_LO = 20160101                      # qfq 载入下限(特征在 >=2016 截断序列上计算, 同 H-R6)
IS_LO, IS_HI = 20160101, 20221231    # IS 全量, 不降采样
OOS_LO, OOS_HI = 20240101, 99991231  # OOS = 20240101 ~ 最新
HOLD = 20                            # fwd20
NW_LAG = 20
T_PASS = 2.75
T_BOUND_LO = 2.0
G3_MIN_N = 5                         # G3 分 5 组: 当日有效数 >=5 才纳入(保证 5 组均非空)
IND_FROM = 20220901                  # 独立复算载入起点(须早于 IS 校验日 >=60 个交易日)
IND_TOL = 1e-6                       # 独立复算 x_t/f_t 容差(主路径超额为 float32 存储)

# H-R6 复现口径(仅用于 精确桶边重算 + 家族锚点校验; 与 HR8 自身 IS/OOS 窗无关)
HR6_DS_MOD = 4
HR6_OOS_LO, HR6_OOS_HI = 20230101, 20261119
HR6_DATA_END = 20261119              # H-R6 运行时库末日(=其 OOS_HI; 其 meta.date_max=20261022 恰为其前第 20 个交易日)
HR6_EDGES_POS_6DP = [0.108414, 0.283654, 0.51, 0.769076]
HR6_EDGES_VOL_6DP = [0.015339, 0.020613, 0.026529, 0.034471]
ANCHOR_N_ROWS = 207673
ANCHOR_MEAN_PCT, ANCHOR_MEAN_TOL_PP = 2.302, 0.01
ANCHOR_NW_T, ANCHOR_NW_TOL = 3.870, 0.01

T0 = time.time()


def log(msg):
    print("[%8.1fs] %s" % (time.time() - T0, msg), flush=True)


def fnum(x):
    """float -> JSON 安全值(非有限 -> None)。"""
    x = float(x)
    return x if np.isfinite(x) else None


def _import_readonly_modules():
    """只读复用: H-R6 特征/滚动原语/NW t/换手对齐 + 名称接口。导入后恢复 sys.path(防误遮蔽)。"""
    added = []
    for p in (r"D:\zcodesj", r"D:\zcodesj\analysis"):
        if p not in sys.path:
            sys.path.insert(0, p)
            added.append(p)
    try:
        import portrait_combo_hr6_runner_20261120 as hr6
        import stock_name_lookup as snl
    finally:
        for p in added:
            sys.path.remove(p)
    return hr6, snl


HR6, SNL = _import_readonly_modules()
if HR6.HOLD != HOLD or HR6.NW_LAG != NW_LAG:
    print("[FAIL-CLOSED] H-R6 模块常量与 PREREG nw_spec/HOLD 不一致")
    sys.exit(3)


def verify_prereg():
    """PREREG 指纹校验(fail-closed exit 3): fingerprint 置空后 json.dumps(ensure_ascii=False, indent=1)
    的 sha256 前 16 位须等于 fingerprint。"""
    with open(PREREG_PATH, "rb") as fh:
        prereg = json.loads(fh.read().decode("utf-8"))
    fp_claim = prereg["fingerprint"]
    prereg["fingerprint"] = ""
    body = json.dumps(prereg, ensure_ascii=False, indent=1)
    fp_calc = hashlib.sha256(body.encode()).hexdigest()[:16]
    if fp_calc != fp_claim:
        print("[FAIL-CLOSED] PREREG指纹不符: calc=%s claim=%s" % (fp_calc, fp_claim))
        sys.exit(3)
    print("PREREG指纹校验通过: %s" % fp_claim, flush=True)
    return fp_claim, prereg


def load_main(turn_map):
    """主载入(行集合与 H-R6 同式): qfq >=20160101 有效行, 逐股 19 特征(H-R6 compute_feats19) + amt20 + fwd20。
    fwd 为 float32(同 H-R6 存储); 排序特征保留全精度 float64; ok6 = 该行在 H-R6 运行时数据下 fwd20 可计算
    (第 20 根后续有效日 <= 20261119), 用于 H-R6 行集/降采样复现与锚点窗。"""
    con = HR6.ro_connect(QFQ_DB)
    total = con.execute(
        "SELECT COUNT(*) FROM stock_daily_meta_qfq "
        "WHERE close>0 AND volume>0 AND CAST(date AS INTEGER)>=%d" % D_LO).fetchone()[0]
    db_last = int(HR6.safe_dint(con.execute(
        "SELECT MAX(date) FROM stock_daily_meta_qfq WHERE close>0 AND volume>0").fetchone()[0]))
    log("qfq 有效行(>=%d) = %d (库最新有效日 %d), 预分配数组" % (D_LO, total, db_last))
    a = {
        "date": np.empty(total, np.int32), "code": np.empty(total, np.int32),
        "fwd": np.empty(total, np.float32), "close": np.empty(total, np.float64),
        "pos64": np.empty(total, np.float64), "vol64": np.empty(total, np.float64),
        "turn": np.empty(total, np.float64), "amt": np.empty(total, np.float64),
        "ok6": np.zeros(total, bool),
    }
    cur = con.execute(
        "SELECT code,date,open,high,low,close,volume,amount FROM stock_daily_meta_qfq "
        "WHERE close>0 AND volume>0 AND CAST(date AS INTEGER)>=%d ORDER BY code,date" % D_LO)
    code_ids = {}
    st = {"pos": 0, "stocks": 0, "stocks_stored": 0, "stocks_too_short": 0,
          "rows_dropped_nonfinite_fwd": 0, "bad_ohlc_rows": 0}

    def flush(code_raw, rows):
        m = len(rows)
        st["stocks"] += 1
        if m <= HOLD:
            st["stocks_too_short"] += 1
            return
        c6 = HR6.code6(code_raw)
        cid = code_ids.setdefault(c6, len(code_ids))
        dint = np.fromiter((HR6.safe_dint(r[1]) for r in rows), np.int64, m)
        o = np.fromiter(((r[2] if r[2] is not None else np.nan) for r in rows), np.float64, m)
        h = np.fromiter(((r[3] if r[3] is not None else np.nan) for r in rows), np.float64, m)
        l = np.fromiter(((r[4] if r[4] is not None else np.nan) for r in rows), np.float64, m)
        c = np.fromiter(((r[5] if r[5] is not None else np.nan) for r in rows), np.float64, m)
        v = np.fromiter(((r[6] if r[6] is not None else np.nan) for r in rows), np.float64, m)
        amt = np.fromiter(((r[7] if r[7] is not None else np.nan) for r in rows), np.float64, m)
        st["bad_ohlc_rows"] += int(np.count_nonzero((h < l) | (h <= 0) | (l <= 0)))
        turn = HR6.align_turn(dint, turn_map.get(c6))
        f = HR6.compute_feats19(o, h, l, c, v, turn)
        amt20 = HR6.ma_cumsum(amt, 20) / 1e6          # 与 v2/v4 amt20 同式(百万元; 排序与单位无关)
        nh = m - HOLD
        fwd = c[HOLD:] / c[:-HOLD] - 1.0
        kept = np.isfinite(fwd)
        k = int(np.count_nonzero(kept))
        if k == 0:
            st["rows_dropped_nonfinite_fwd"] += nh
            return
        st["rows_dropped_nonfinite_fwd"] += nh - k
        sl = slice(st["pos"], st["pos"] + k)
        a["date"][sl] = dint[:nh][kept]
        a["code"][sl] = cid
        a["fwd"][sl] = fwd[kept]
        a["close"][sl] = c[:nh][kept]
        a["pos64"][sl] = f["pos60"][:nh][kept]
        a["vol64"][sl] = f["vola20"][:nh][kept]
        a["turn"][sl] = f["turn_pctl60"][:nh][kept]
        a["amt"][sl] = amt20[:nh][kept]
        a["ok6"][sl] = (dint[HOLD:] <= HR6_DATA_END)[kept]
        st["pos"] += k
        st["stocks_stored"] += 1
        if st["stocks_stored"] % 1000 == 0:
            log("进度 %d 只 / %d 行" % (st["stocks_stored"], st["pos"]))

    cur_code = None
    buf = []
    while True:
        rows = cur.fetchmany(50000)
        if not rows:
            break
        for row in rows:
            if row[0] != cur_code:
                if buf:
                    flush(cur_code, buf)
                buf = []
                cur_code = row[0]
            buf.append(row)
    if buf:
        flush(cur_code, buf)
    con.close()
    n = st["pos"]
    return {k: v[:n] for k, v in a.items()}, code_ids, st, int(total), db_last


def benchmark_excess(dates, fwd, mask):
    """H-R6 基准算法(逐语句同式): 同日全市场(qfq 库全部有效行) fwd20 等权中位 -> 超额(float32)。"""
    d = dates[mask]
    f = fwd[mask]
    ud, inv = np.unique(d, return_inverse=True)
    counts = np.bincount(inv, minlength=len(ud))
    o2 = np.argsort(inv, kind="stable")
    fs = f[o2].astype(np.float64)
    bnds = np.concatenate(([0], np.cumsum(counts)))
    med = np.empty(len(ud))
    for i in range(len(ud)):
        med[i] = np.median(fs[int(bnds[i]):int(bnds[i + 1])])
    del fs, o2
    exc = (f.astype(np.float64) - med[inv]).astype(np.float32)
    return ud, counts, exc


def rule_oos_stats(mask, date_a, exc):
    """H-R6 OOS 规则统计(逐语句同式): 行级超额均值 + 日度聚合均值序列的 NW(20) t。"""
    idx = np.flatnonzero(mask)
    n = int(len(idx))
    if n == 0:
        return {"n_rows": 0, "excess_mean_row": float("nan"), "daily_mean": float("nan"),
                "nw_t": float("nan"), "days_covered": 0, "first_hit_date": None, "last_hit_date": None}
    e = exc[idx].astype(np.float64)
    d_hit = date_a[idx]
    udh, invh = np.unique(d_hit, return_inverse=True)
    sums = np.bincount(invh, weights=e, minlength=len(udh))
    cnts = np.bincount(invh, minlength=len(udh))
    daily = sums / np.maximum(cnts, 1)
    t_nw, _dm = HR6.nw_tstat(daily, NW_LAG)
    return {"n_rows": n, "excess_mean_row": float(e.mean()), "daily_mean": float(daily.mean()),
            "nw_t": float(t_nw), "days_covered": int(len(udh)),
            "first_hit_date": int(udh[0]), "last_hit_date": int(udh[-1])}


def build_day_index(date_a, code_a):
    """按日分组索引: ORDER_D=按日期稳定排序的行号(日内保持载入序=股票代码升序), DAY_UD=升序交易日, DAY_BNDS=日边界。"""
    order_d = np.argsort(date_a, kind="stable")
    d_sorted = date_a[order_d]
    day_ud, starts = np.unique(d_sorted, return_index=True)
    day_bnds = np.append(starts, len(date_a)).astype(np.int64)
    c_sorted = code_a[order_d]
    new_day = np.empty(len(d_sorted), bool)
    new_day[0] = True
    new_day[1:] = d_sorted[1:] != d_sorted[:-1]
    inner = ~new_day
    within_day_code_ascending = bool(np.all(np.diff(c_sorted)[inner[1:]] > 0)) if inner.any() else True
    return (order_d, day_ud, day_bnds), within_day_code_ascending


def eval_topn(day_lo, day_hi, fam, exc, score_arr, cands, ns_list, ctx, univ=None, with_g3=False):
    """逐日 Top-N 评估(PREREG day_rule 逐字实现)。
    某候选在某交易日纳入 <=> 当日「家族命中 ∧ 该候选分数有效 ∧ 超额有效」的股票数 >= 2N;
    x_t = Top-N 等权超额均值(同分按股票代码升序), f_t = 当日全部「家族命中 ∧ 超额有效」超额均值, d_t = x_t - f_t。
    with_g3: 家族内按分数最优..最差分 5 组(当日有效数>=G3_MIN_N 才纳入), 累加各组日均值。"""
    order_d, day_ud, day_bnds = ctx
    i0 = int(np.searchsorted(day_ud, day_lo, "left"))
    i1 = int(np.searchsorted(day_ud, day_hi, "right"))
    acc = {(ck, n): {"days": [], "x": [], "f": [], "d": [], "members": [],
                     "min_valid": None, "tie_days": 0} for ck in cands for n in ns_list}
    g3 = {ck: {"days": 0, "sum": np.zeros(5, np.float64)} for ck in cands}
    for i in range(i0, i1):
        rows = order_d[day_bnds[i]:day_bnds[i + 1]]
        fm = fam[rows]
        if univ is not None:
            fm = fm & univ[rows]
        fm = fm & np.isfinite(exc[rows])
        F = rows[fm]
        if F.size == 0:
            continue
        day = int(day_ud[i])
        eF = exc[F].astype(np.float64)
        f_t = float(eF.mean())
        for ck in cands:
            sc = score_arr[cands[ck]["feature"]][F]
            valid = np.isfinite(sc)
            nv = int(np.count_nonzero(valid))
            if nv == 0:
                continue
            V = F[valid]
            ev = eF[valid]
            scv = sc[valid]
            key = -scv if cands[ck]["order"] == "desc" else scv
            ord_ = np.argsort(key, kind="stable")     # 稳定排序: 同分保持日内代码升序
            if with_g3 and nv >= G3_MIN_N:
                q = np.minimum(np.arange(nv, dtype=np.int64) * 5 // nv, 4)
                gs = np.bincount(q, weights=ev[ord_], minlength=5)
                gc = np.bincount(q, minlength=5)
                g3[ck]["sum"] += gs / gc
                g3[ck]["days"] += 1
            for n in ns_list:
                if nv < 2 * n:
                    continue
                top = ord_[:n]
                x_t = float(ev[top].mean())
                a = acc[(ck, n)]
                a["days"].append(day)
                a["x"].append(x_t)
                a["f"].append(f_t)
                a["d"].append(x_t - f_t)
                a["members"].append(V[top])
                a["min_valid"] = nv if a["min_valid"] is None else min(a["min_valid"], nv)
                if nv > n and key[ord_[n - 1]] == key[ord_[n]]:
                    a["tie_days"] += 1
    return acc, g3


def summarize(a):
    """日度序列 -> 指标: mean(x)/NW(20)t(x)/mean(f)/mean(d)/NW(20)t(d)/纳入天数。"""
    d = np.asarray(a["d"], np.float64)
    n = int(d.size)
    if n == 0:
        return {"days": 0, "mean_x": None, "nw_t_x": None, "mean_f": None, "mean_d": None,
                "nw_t_d": None, "first_day": None, "last_day": None,
                "min_valid_n": None, "boundary_tie_days": 0}
    x = np.asarray(a["x"], np.float64)
    f = np.asarray(a["f"], np.float64)
    t_x, _m1 = HR6.nw_tstat(x, NW_LAG)
    t_d, _m2 = HR6.nw_tstat(d, NW_LAG)
    return {"days": n, "mean_x": fnum(x.mean()), "nw_t_x": fnum(t_x), "mean_f": fnum(f.mean()),
            "mean_d": fnum(d.mean()), "nw_t_d": fnum(t_d),
            "first_day": int(a["days"][0]), "last_day": int(a["days"][-1]),
            "min_valid_n": int(a["min_valid"]), "boundary_tie_days": int(a["tie_days"])}


def g1_pass(rec):
    """G1 主判据: OOS mean(d)>0 且 NW(20) t(d)>=2.75 且 IS mean(d)>0。"""
    oi, ii = rec["OOS"], rec["IS"]
    return bool(oi["mean_d"] is not None and oi["nw_t_d"] is not None and ii["mean_d"] is not None
                and oi["mean_d"] > 0 and oi["nw_t_d"] >= T_PASS and ii["mean_d"] > 0)


def boundary_cond(rec):
    """BOUNDARY 三条件(对单个假设): OOS mean(d)>0 且 t(d)∈[2.0,2.75) 且 IS mean(d)>0。"""
    oi, ii = rec["OOS"], rec["IS"]
    return bool(oi["mean_d"] is not None and oi["nw_t_d"] is not None and ii["mean_d"] is not None
                and oi["mean_d"] > 0 and T_BOUND_LO <= oi["nw_t_d"] < T_PASS and ii["mean_d"] > 0)


def apply_verdict(recs, rule_verbatim, g1_verbatim):
    """PREREG verdict_rule 逐字: PASS=G1 满足; BOUNDARY=未 PASS 但最优者 OOS mean(d)>0 且 t(d)∈[2.0,2.75)
    且 IS mean(d)>0; FAIL=其余。
    最优者 = OOS NW(20) t(d) 最大者(t 有限; 并列取 PREREG 顺序在前者)。另披露「若按 OOS mean(d) 取最优」的结论,
    供读者判断判定对『最优者』定义是否敏感(只呈现)。"""
    g1_ids = [r["id"] for r in recs if g1_pass(r)]
    fin = [r for r in recs if r["OOS"]["nw_t_d"] is not None]
    best = max(fin, key=lambda r: r["OOS"]["nw_t_d"]) if fin else None
    if g1_ids:
        verdict = "PASS"
    elif best is not None and boundary_cond(best):
        verdict = "BOUNDARY"
    else:
        verdict = "FAIL"
    finm = [r for r in recs if r["OOS"]["mean_d"] is not None]
    best_m = max(finm, key=lambda r: r["OOS"]["mean_d"]) if finm else None
    if g1_ids:
        v_alt = "PASS"
    elif best_m is not None and boundary_cond(best_m):
        v_alt = "BOUNDARY"
    else:
        v_alt = "FAIL"
    return {
        "rule_verbatim": rule_verbatim,
        "G1_main_verbatim": g1_verbatim,
        "G1_pass_hypotheses": g1_ids,
        "main_gate_passed": bool(g1_ids),
        "best_hypothesis_id": best["id"] if best else None,
        "best_selection": "最优者 = 8 个假设中 OOS NW(20) t(d) 最大者(仅取 t 有限者; 并列取 PREREG 顺序在前者)",
        "best_oos_nw_t_d": best["OOS"]["nw_t_d"] if best else None,
        "best_oos_mean_d": best["OOS"]["mean_d"] if best else None,
        "best_is_mean_d": best["IS"]["mean_d"] if best else None,
        "best_satisfies_boundary_conditions": boundary_cond(best) if best else False,
        "boundary_condition_holders_any": [r["id"] for r in recs if boundary_cond(r)],
        "best_by_oos_mean_d_id": best_m["id"] if best_m else None,
        "best_by_oos_mean_d_satisfies_boundary_conditions": boundary_cond(best_m) if best_m else False,
        "verdict_if_best_by_mean_d": v_alt,
        "verdict": verdict,
    }


def g3_summary(g3):
    """G3: 各组按日等权平均超额 + 组序(Q1=1..Q5=5)与平均超额的 Spearman 秩相关。"""
    out = {}
    order_idx = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    for ck, g in g3.items():
        nd = int(g["days"])
        if nd == 0:
            out[ck] = {"days": 0, "group_means_Q1_to_Q5": None, "spearman_rho": None,
                       "strictly_monotonic_decreasing": None, "n_adjacent_violations": None}
            continue
        means = g["sum"] / nd
        if float(np.ptp(means)) > 0:
            rho = float(pd.Series(means).corr(order_idx, method="spearman"))
        else:
            rho = float("nan")
        out[ck] = {"days": nd,
                   "group_means_Q1_to_Q5": [fnum(x) for x in means],
                   "spearman_rho": fnum(rho),
                   "strictly_monotonic_decreasing": bool(np.all(np.diff(means) < 0)),
                   "n_adjacent_violations": int(np.count_nonzero(np.diff(means) >= 0))}
    return out


def build_prod_universe(code_ids, code_a, close_a, fam, in_oos):
    """生产宇宙口径(PREREG G4 逐字): 代码前缀 60/00/30 且非 688、品种 stock、名称不含 ST/退、当日收盘<=30 元。
    名称/品种查不到 = 无法验证 = 剔除(fail-closed)。收盘价取 qfq 库前复权收盘。"""
    ok = np.zeros(len(code_ids), bool)
    why = {"code_prefix_not_60_00_30_or_688": 0, "instrument_type_not_stock": 0,
           "name_missing": 0, "name_has_ST_or_tui": 0, "kept_codes": 0}
    for c6, cid in code_ids.items():
        if c6[:2] not in ("60", "00", "30") or c6.startswith("688"):
            why["code_prefix_not_60_00_30_or_688"] += 1
            continue
        if SNL.get_instrument_type(c6) != "stock":
            why["instrument_type_not_stock"] += 1
            continue
        name = SNL.get_name(c6)
        if name is None:
            why["name_missing"] += 1
            continue
        if ("ST" in name.upper()) or ("退" in name):
            why["name_has_ST_or_tui"] += 1
            continue
        ok[cid] = True
        why["kept_codes"] += 1
    code_ok = ok[code_a]
    price_ok = close_a <= 30.0
    base = fam & in_oos
    step1 = base & code_ok
    step2 = step1 & price_ok
    detail = {
        "code_level_counts": why,
        "oos_family_rows": int(np.count_nonzero(base)),
        "oos_family_rows_removed_by_code_filters": int(np.count_nonzero(base) - np.count_nonzero(step1)),
        "oos_family_rows_removed_by_price_gt_30": int(np.count_nonzero(step1) - np.count_nonzero(step2)),
        "oos_family_rows_prod": int(np.count_nonzero(step2)),
    }
    return (code_ok & price_ok), detail


def independent_recompute(check_days, lookup, e_pos, e_vol, cands, ns_list):
    """验收用独立复算: 纯 pandas 另路(不走主代码路径; 自行读库/自行算特征), 重算校验日的
    Top-N 成员与 x_t/f_t, 与主结果逐只比对。特征独立实现(pandas rolling/shift):
      pos60=(close-min60)/(max60-min60); vola20=ret1 的 20 日总体标准差; amt20=amount 的 20 日均值/1e6;
      turn_pctl60=60 日窗内 <= 当日值的占比; fwd20=第 20 根后续收盘/当日收盘-1;
      基准=当日全市场 fwd20 中位; 家族=H-R6 规则8 精确桶(同主路径精度约定: float32 量化后与精确边比较);
      同分按股票代码升序。"""
    con = sqlite3.connect("file:" + QFQ_DB + "?mode=ro", uri=True)
    try:
        df = pd.read_sql_query(
            "SELECT code, date, close, amount FROM stock_daily_meta_qfq "
            "WHERE close>0 AND volume>0 AND CAST(date AS INTEGER)>=%d ORDER BY code, date" % IND_FROM,
            con)
    finally:
        con.close()
    con = sqlite3.connect("file:" + FUND_DB + "?mode=ro", uri=True)
    try:
        db = pd.read_sql_query(
            "SELECT ts_code, trade_date, turnover_rate FROM daily_basic WHERE trade_date>='%d'" % IND_FROM,
            con)
    finally:
        con.close()
    df["date"] = df["date"].astype("int64")
    db["code"] = db["ts_code"].str[:6]
    db["date"] = db["trade_date"].astype("int64")
    db = db.drop_duplicates(subset=["code", "date"], keep="last")
    df = df.merge(db[["code", "date", "turnover_rate"]], on=["code", "date"], how="left")
    del db
    df = df.sort_values(["code", "date"], kind="mergesort").reset_index(drop=True)
    df["code"] = df["code"].astype("category")
    n_codes = int(df["code"].nunique())
    grp = df.groupby("code", sort=False, observed=True)
    close = df["close"]
    prev_close = grp["close"].shift(1)
    first = prev_close.isna().to_numpy()
    prev_close.loc[first] = close.loc[first]       # H-R6 约定: 首行前收=自身收盘
    ret1 = close / prev_close - 1.0
    rmin = grp["close"].transform(lambda s: s.rolling(60, min_periods=60).min())
    rmax = grp["close"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["pos60"] = (close - rmin) / (rmax - rmin)
    df["vola20"] = ret1.groupby(df["code"], sort=False, observed=True).transform(
        lambda s: s.rolling(20, min_periods=20).std(ddof=0))
    df["amt20"] = grp["amount"].transform(lambda s: s.rolling(20, min_periods=20).mean()) / 1e6
    df["fwd20"] = grp["close"].shift(-20) / close - 1.0
    df["turn_pctl60"] = grp["turnover_rate"].transform(
        lambda s: s.rolling(60, min_periods=60).apply(lambda w: float((w <= w[-1]).mean()), raw=True))
    p32 = df["pos60"].to_numpy().astype(np.float32).astype(np.float64)
    v32 = df["vola20"].to_numpy().astype(np.float32).astype(np.float64)
    fam_ind = (p32 >= e_pos[2]) & (p32 < e_pos[3]) & (v32 < e_vol[0])
    dates = df["date"].to_numpy()
    uniq_days = np.unique(dates)
    checks = []
    for win, day in check_days.items():
        day = int(day)
        n_before = int(np.count_nonzero(uniq_days < day))
        if n_before < 60:
            return {"all_pass": False,
                    "error": "独立复算载入起点 %d 距校验日 %d 仅 %d 个交易日(<60)" % (IND_FROM, day, n_before)}
        sub_idx = np.flatnonzero(dates == day)
        sub = df.loc[sub_idx]
        valid = sub[sub["fwd20"].notna()]
        med = float(valid["fwd20"].median())
        exc = sub["fwd20"] - med
        F = sub[fam_ind[sub_idx] & exc.notna().to_numpy()]
        eF = exc[F.index]
        f_ind = float(eF.mean()) if len(F) else None
        for ck in cands:
            feat = cands[ck]["feature"]
            asc = cands[ck]["order"] == "asc"
            V = F[F[feat].notna()]
            nv = int(len(V))
            srt = V.sort_values(feat, ascending=asc, kind="mergesort")
            ev = exc[srt.index]
            for n in ns_list:
                main = lookup.get((day, ck, n))
                inc_main = main is not None
                inc_ind = nv >= 2 * n
                item = {"window": win, "day": day, "candidate": ck, "feature": feat,
                        "order": cands[ck]["order"], "N": n, "n_valid": nv,
                        "included_main": inc_main, "included_independent": inc_ind}
                ok = inc_main == inc_ind
                if inc_main and inc_ind:
                    top = srt.head(n)
                    codes_ind = [str(x) for x in top["code"]]
                    x_ind = float(ev.iloc[:n].mean())
                    eq = codes_ind == main["codes"]
                    dx = abs(x_ind - main["x"])
                    df_ = abs(f_ind - main["f"])
                    ok = bool(eq and dx <= IND_TOL and df_ <= IND_TOL)
                    item.update({
                        "members_equal_ordered": bool(eq), "n_members": n,
                        "x_t_main": main["x"], "x_t_independent": x_ind, "abs_diff_x": dx,
                        "f_t_main": main["f"], "f_t_independent": f_ind, "abs_diff_f": df_,
                    })
                else:
                    item.update({"members_equal_ordered": None, "n_members": 0})
                item["pass"] = bool(ok)
                checks.append(item)
    return {
        "method": ("纯 pandas 另路(不走主代码路径): pandas.read_sql_query 自行读 qfq/daily_basic, "
                   "groupby+rolling/shift 独立实现 pos60/vola20/amt20/turn_pctl60/fwd20 与同日中位基准; "
                   "家族判定同主路径精度约定(float32 量化后与精确边比较); 同分按代码升序"),
        "load_from": IND_FROM, "rows_loaded": int(len(df)), "stocks_loaded": n_codes,
        "tolerance_abs": IND_TOL,
        "check_days": {k: int(v) for k, v in check_days.items()},
        "n_checks": len(checks),
        "n_member_comparisons": sum(1 for c in checks if c["included_main"] and c["included_independent"]),
        "max_abs_diff_x": fnum(max((c["abs_diff_x"] for c in checks if "abs_diff_x" in c), default=float("nan"))),
        "max_abs_diff_f": fnum(max((c["abs_diff_f"] for c in checks if "abs_diff_f" in c), default=float("nan"))),
        "all_pass": bool(all(c["pass"] for c in checks)),
        "checks": checks,
    }


def hr6_json_crosscheck(anc, e_pos6, e_vol6, n_S, n_ds, bench_days_S):
    """信息性对照: 与 H-R6 已发布 JSON(6dp/4dp 发布精度)逐项比对; 文件缺失则如实标注(不作闸)。"""
    if not os.path.exists(HR6_REPORT):
        return {"available": False, "note": "H-R6 结果 JSON 不存在, 未做发布值对照(锚点闸以 PREREG 文字为准)"}
    with open(HR6_REPORT, encoding="utf-8") as fh:
        rep = json.load(fh)
    rule8 = next((r for r in rep["OOS"]["rules"] if r["rule_text"] == "pos60==b3 AND vola20==b0"), None)
    out = {"available": True,
           "edges_6dp_equal": bool(e_pos6 == rep["IS"]["bucket_edges"]["pos60"]
                                   and e_vol6 == rep["IS"]["bucket_edges"]["vola20"]),
           "rows_fwd_valid_equal": bool(n_S == rep["meta"]["rows_fwd_valid"]),
           "IS_rows_ds_equal": bool(n_ds == rep["meta"]["IS_rows_ds"]),
           "benchmark_days_equal": bool(bench_days_S == rep["meta"]["benchmark_days"])}
    if rule8 is not None:
        out["rule8"] = {
            "published": {"n_rows": rule8["n_rows"], "excess_mean_row": rule8["excess_mean_row"],
                          "nw_t": rule8["nw_t"], "days_covered": rule8["days_covered"]},
            "n_rows_equal": bool(anc["n_rows"] == rule8["n_rows"]),
            "excess_mean_row_6dp_equal": bool(round(anc["excess_mean_row"], 6) == rule8["excess_mean_row"]),
            "nw_t_4dp_equal": bool(round(anc["nw_t"], 4) == rule8["nw_t"]),
            "days_covered_equal": bool(anc["days_covered"] == rule8["days_covered"]),
        }
    else:
        out["rule8"] = "未找到规则8行"
    return out


def main():
    fp, prereg = verify_prereg()

    # ---- PREREG 结构核对(runner 冻结预期; 不符 exit 3) ----
    cands = prereg["candidate_rankings_frozen"]
    cand_keys = list(cands)
    ns_list = [int(x) for x in prereg["N"]]
    pos_lo6 = float(prereg["family"]["pos60"][0])
    pos_hi6 = float(prereg["family"]["pos60"][1])
    vol_max6 = float(prereg["family"]["vola20_max"])
    struct_ok = (ns_list == [10, 20] and len(cand_keys) == 4 and int(prereg["n_hypotheses"]) == 8
                 and [pos_lo6, pos_hi6, vol_max6] == [0.51, 0.769076, 0.015339]
                 and set(cands[k]["order"] for k in cand_keys) <= {"asc", "desc"}
                 and all(t in prereg["anchor_check"] for t in ("207673", "2.302", "3.870")))
    if not struct_ok:
        print("[FAIL-CLOSED] PREREG 结构与 runner 冻结预期不符")
        sys.exit(3)
    hyps = [(ck, n) for ck in cand_keys for n in ns_list]

    # ---- 1. 换手率源 + 主载入 ----
    turn_map = HR6.load_daily_basic()
    log("daily_basic 覆盖 %d 只(turnover_rate)" % len(turn_map))
    a, code_ids, st, total, db_last = load_main(turn_map)
    N = st["pos"]
    if N == 0:
        print("[FAIL-CLOSED] 无有效 fwd 行")
        sys.exit(5)
    date_a = a["date"]
    code_a = a["code"]
    fwd_a = a["fwd"]
    close_a = a["close"]
    code_str_by_id = {cid: c6 for c6, cid in code_ids.items()}
    log("装配完成: %d 行(fwd20 有效) / %d 只 / %d~%d; too_short %d, bad_ohlc %d, 非有限fwd剔除 %d"
        % (N, st["stocks_stored"], int(date_a.min()), int(date_a.max()),
           st["stocks_too_short"], st["bad_ohlc_rows"], st["rows_dropped_nonfinite_fwd"]))

    # ---- 2. H-R6 行集复现 + 精确桶边重算(H-R6 同程序) + 6dp 核对(fail-closed exit 4) ----
    S = a["ok6"]
    p32 = a["pos64"].astype(np.float32).astype(np.float64)     # float32 量化值(= H-R6 存储口径)
    v32 = a["vol64"].astype(np.float32).astype(np.float64)
    rank6 = np.cumsum(S, dtype=np.int64) - 1
    ds = S & (rank6 % HR6_DS_MOD == 0) & (date_a >= IS_LO) & (date_a <= IS_HI)
    vals = p32[ds]
    e_pos = np.percentile(vals[np.isfinite(vals)], [20, 40, 60, 80])
    vals = v32[ds]
    e_vol = np.percentile(vals[np.isfinite(vals)], [20, 40, 60, 80])
    del vals, rank6
    e_pos6 = [round(float(x), 6) for x in e_pos]
    e_vol6 = [round(float(x), 6) for x in e_vol]
    n_S = int(np.count_nonzero(S))
    n_ds = int(np.count_nonzero(ds))
    log("H-R6 复现: 行集 %d 行, IS 降采样 %d 行; 重算精确桶边 pos60=%s vola20=%s"
        % (n_S, n_ds, [float(x) for x in e_pos], [float(x) for x in e_vol]))
    if not (e_pos6 == HR6_EDGES_POS_6DP and e_vol6 == HR6_EDGES_VOL_6DP):
        print("[FAIL-CLOSED] 重算桶边 6dp 值与 H-R6/PREREG 冻结值不一致: pos60=%s vola20=%s" % (e_pos6, e_vol6))
        sys.exit(4)

    # ---- 3. 基准 -> 超额 (现行数据全量; 另算 H-R6 行集口径供锚点) ----
    ud, counts, exc = benchmark_excess(date_a, fwd_a, np.ones(N, bool))
    ud6, counts6, exc6_s = benchmark_excess(date_a, fwd_a, S)
    exc6 = np.full(N, np.nan, np.float32)
    exc6[S] = exc6_s
    del exc6_s
    log("基准: 现行 %d 个交易日(最小日样本 %d 行); H-R6 行集口径 %d 个交易日"
        % (len(ud), int(counts.min()), len(ud6)))

    # ---- 4. 家族掩码 (主口径 = H-R6 规则8 精确桶; 字面阈值仅作敏感性对照) ----
    bkt_pos = np.full(N, -1, np.int8)
    finp = np.isfinite(p32)
    bkt_pos[finp] = np.digitize(p32[finp], e_pos)
    bkt_vol = np.full(N, -1, np.int8)
    finv = np.isfinite(v32)
    bkt_vol[finv] = np.digitize(v32[finv], e_vol)
    fam = (bkt_pos == 3) & (bkt_vol == 0)
    fam_direct = (p32 >= e_pos[2]) & (p32 < e_pos[3]) & (v32 < e_vol[0])
    fam_mask_equals_direct = bool(np.array_equal(fam, fam_direct))
    fam_lit = ((a["pos64"] >= pos_lo6) & (a["pos64"] < pos_hi6) & (a["vol64"] < vol_max6))      # 字面 6dp, float64
    fam_lit32 = ((p32 >= pos_lo6) & (p32 < pos_hi6) & (v32 < vol_max6))                           # 字面 6dp, float32
    in_is = (date_a >= IS_LO) & (date_a <= IS_HI)
    in_oos = date_a >= OOS_LO
    W6 = S & (date_a >= HR6_OOS_LO) & (date_a <= HR6_OOS_HI)
    # 排序特征(全精度 float64)
    score_arr = {"pos60": a["pos64"], "vola20": a["vol64"], "turn_pctl60": a["turn"], "amt20": a["amt"]}

    # ---- 5. 家族锚点校验(fail-closed exit 4) ----
    anc = rule_oos_stats(W6 & fam, date_a, exc6)
    anc_lit = rule_oos_stats(W6 & fam_lit, date_a, exc6)
    anc_lit32 = rule_oos_stats(W6 & fam_lit32, date_a, exc6)
    n_eq = anc["n_rows"] == ANCHOR_N_ROWS
    mean_ok = abs(anc["excess_mean_row"] * 100.0 - ANCHOR_MEAN_PCT) <= ANCHOR_MEAN_TOL_PP
    t_ok = abs(anc["nw_t"] - ANCHOR_NW_T) <= ANCHOR_NW_TOL
    anchor_ok = bool(n_eq and mean_ok and t_ok)
    log("家族锚点(H-R6 窗 %d~%d, 数据截止 %d): 行数=%d(期望 %d) 行级超额均值=%.4f%%(期望 %.3f%%±%.2fpp) "
        "NW(20)t=%.4f(期望 %.3f±%.2f) -> %s"
        % (HR6_OOS_LO, HR6_OOS_HI, HR6_DATA_END, anc["n_rows"], ANCHOR_N_ROWS,
           anc["excess_mean_row"] * 100.0, ANCHOR_MEAN_PCT, ANCHOR_MEAN_TOL_PP,
           anc["nw_t"], ANCHOR_NW_T, ANCHOR_NW_TOL, "一致" if anchor_ok else "不一致"))
    xcheck = hr6_json_crosscheck(anc, e_pos6, e_vol6, n_S, n_ds, int(len(ud6)))
    if not anchor_ok:
        print("[FAIL-CLOSED] 家族锚点不一致, 终止(exit 4)")
        print(json.dumps({"exact": anc, "literal_float64": anc_lit, "literal_float32": anc_lit32,
                          "hr6_json_crosscheck": xcheck}, ensure_ascii=False, indent=1))
        sys.exit(4)

    # ---- 6. 逐日 Top-N 评估 (IS / OOS 全量不降采样) ----
    ctx, within_day_code_ascending = build_day_index(date_a, code_a)
    acc_is, _ = eval_topn(IS_LO, IS_HI, fam, exc, score_arr, cands, ns_list, ctx)
    acc_oos, g3 = eval_topn(OOS_LO, OOS_HI, fam, exc, score_arr, cands, ns_list, ctx, with_g3=True)
    log("逐日 Top-N 评估完成 (IS %d~%d, OOS %d~最新 %d)"
        % (IS_LO, IS_HI, OOS_LO, int(date_a.max())))

    results = []
    for ck, n in hyps:
        rec = {"id": "%s_N%d" % (ck, n), "candidate": ck, "feature": cands[ck]["feature"],
               "order": cands[ck]["order"], "N": n,
               "IS": summarize(acc_is[(ck, n)]), "OOS": summarize(acc_oos[(ck, n)])}
        rec["direction_consistent"] = bool(
            rec["IS"]["mean_d"] is not None and rec["OOS"]["mean_d"] is not None
            and rec["IS"]["mean_d"] > 0 and rec["OOS"]["mean_d"] > 0)
        rec["G2_is_t_d_ge_2.0"] = bool(rec["IS"]["nw_t_d"] is not None and rec["IS"]["nw_t_d"] >= T_BOUND_LO)
        rec["G1_pass"] = g1_pass(rec)
        results.append(rec)

    # ---- 7. verdict ----
    vb = apply_verdict(results, prereg["verdict_rule"], prereg["gates"]["G1_main"])
    verdict = vb["verdict"]
    G3 = g3_summary(g3)

    # ---- 8. G4: 生产宇宙口径下重算 OOS ----
    univ_rows, prod_detail = build_prod_universe(code_ids, code_a, close_a, fam, in_oos)
    acc_prod, _ = eval_topn(OOS_LO, OOS_HI, fam, exc, score_arr, cands, ns_list, ctx, univ=univ_rows)
    G4 = {
        "status": "次要指标, 只呈现, 不参与判定",
        "definition": "生产宇宙=代码前缀 60/00/30 且非 688、品种 stock、名称不含 ST/退(名称/品种取 stock_name_lookup 现名)、当日收盘<=30 元(qfq 前复权收盘); "
                      "在该宇宙内按 PREREG day_rule 重算 OOS: Top-N 取自 生产宇宙∩家族∩分数有效∩超额有效, "
                      "f_t=当日生产宇宙∩家族∩超额有效的超额均值; 超额基准仍为同日全市场中位",
        "universe": prod_detail,
        "hypotheses": [{"id": "%s_N%d" % (ck, n), "candidate": ck, "N": n,
                        "OOS_prod": summarize(acc_prod[(ck, n)])} for ck, n in hyps],
    }

    # ---- 9. 字面 6dp 阈值敏感性对照 (只呈现, 不参与判定) ----
    acc_is_l, _ = eval_topn(IS_LO, IS_HI, fam_lit, exc, score_arr, cands, ns_list, ctx)
    acc_oos_l, _ = eval_topn(OOS_LO, OOS_HI, fam_lit, exc, score_arr, cands, ns_list, ctx)
    recs_l = []
    for ck, n in hyps:
        rec = {"id": "%s_N%d" % (ck, n), "IS": summarize(acc_is_l[(ck, n)]), "OOS": summarize(acc_oos_l[(ck, n)])}
        rec["G1_pass"] = g1_pass(rec)
        recs_l.append(rec)
    vb_l = apply_verdict(recs_l, prereg["verdict_rule"], prereg["gates"]["G1_main"])
    sens = {
        "status": "敏感性对照, 只呈现, 不参与判定",
        "why": ("PREREG 的 6dp 阈值是 H-R6 发布的舍入显示值; 主人 2026-11-26 裁决家族按 H-R6 规则8 精确桶认定。"
                "此处披露: 若按 6dp 字面阈值(全精度 float64 特征, 与影子跟踪脚本同精度)认定家族, 结果如何。"),
        "thresholds": {"pos60": [pos_lo6, pos_hi6], "vola20_max": vol_max6},
        "anchor_window_literal_float64": {
            "n_rows": anc_lit["n_rows"], "excess_mean_pct": anc_lit["excess_mean_row"] * 100.0,
            "nw_t": anc_lit["nw_t"], "n_rows_equal_to_anchor": bool(anc_lit["n_rows"] == ANCHOR_N_ROWS)},
        "anchor_window_literal_float32": {
            "n_rows": anc_lit32["n_rows"], "excess_mean_pct": anc_lit32["excess_mean_row"] * 100.0,
            "nw_t": anc_lit32["nw_t"], "n_rows_equal_to_anchor": bool(anc_lit32["n_rows"] == ANCHOR_N_ROWS)},
        "family_rows": {
            "primary_exact": {"total": int(np.count_nonzero(fam)), "IS": int(np.count_nonzero(fam & in_is)),
                              "OOS": int(np.count_nonzero(fam & in_oos))},
            "literal_float64": {"total": int(np.count_nonzero(fam_lit)), "IS": int(np.count_nonzero(fam_lit & in_is)),
                                "OOS": int(np.count_nonzero(fam_lit & in_oos))},
            "literal_float32": {"total": int(np.count_nonzero(fam_lit32)), "IS": int(np.count_nonzero(fam_lit32 & in_is)),
                                "OOS": int(np.count_nonzero(fam_lit32 & in_oos))},
            "exact_only_vs_literal_float64": int(np.count_nonzero(fam & ~fam_lit)),
            "literal_float64_only_vs_exact": int(np.count_nonzero(fam_lit & ~fam)),
        },
        "hypotheses": [{"id": r["id"],
                        "IS": {k: r["IS"][k] for k in ("mean_d", "nw_t_d", "days")},
                        "OOS": {k: r["OOS"][k] for k in ("mean_d", "nw_t_d", "days")},
                        "G1_pass": r["G1_pass"]} for r in recs_l],
        "verdict_if_literal": vb_l["verdict"],
        "same_verdict_as_primary": bool(vb_l["verdict"] == verdict),
    }

    # ---- 10. 自检 ----
    def member_check(acc, extra_univ=None):
        members_checked = 0
        violations = 0
        dayset_mismatch = 0
        inclusion_viol = 0
        for (ck, n), a_ in acc.items():
            if len({len(a_[k]) for k in ("days", "x", "f", "d", "members")}) != 1:
                dayset_mismatch += 1
            if a_["days"]:
                x = np.asarray(a_["x"], np.float64)
                f = np.asarray(a_["f"], np.float64)
                d = np.asarray(a_["d"], np.float64)
                if not np.array_equal(d, x - f):
                    violations += 1
                if a_["min_valid"] is None or a_["min_valid"] < 2 * n:
                    inclusion_viol += 1
                idx = np.concatenate(a_["members"])
                if not all(len(m) == n for m in a_["members"]):
                    violations += 1
                cond = (p32[idx] >= e_pos[2]) & (p32[idx] < e_pos[3]) & (v32[idx] < e_vol[0])
                violations += int(np.count_nonzero(~cond))
                if extra_univ is not None:
                    violations += int(np.count_nonzero(~extra_univ[idx]))
                members_checked += int(len(idx))
        return {"hypotheses": len(acc), "members_checked": members_checked,
                "family_condition_and_size_violations": violations,
                "day_set_mismatch_hypotheses": dayset_mismatch,
                "inclusion_rule_violations": inclusion_viol,
                "passed": bool(violations == 0 and dayset_mismatch == 0 and inclusion_viol == 0)}

    checks_int = {"IS": member_check(acc_is), "OOS": member_check(acc_oos),
                  "OOS_prod_G4": member_check(acc_prod, extra_univ=univ_rows)}
    fam_idx = np.flatnonzero(fam)
    boundary_stats = {
        "family_rows": int(len(fam_idx)),
        "rows_pos60_exactly_at_lower_edge": int(np.count_nonzero(p32[fam_idx] - e_pos[2] == 0)),
        "rows_pos60_within_1e-7_of_upper_edge": int(np.count_nonzero(e_pos[3] - p32[fam_idx] <= 1e-7)),
        "rows_vola20_within_1e-7_of_upper_edge": int(np.count_nonzero(e_vol[0] - v32[fam_idx] <= 1e-7)),
        "note": "边界行数披露: pos60 恰在下边界的行在 float64 下略小于 0.51(约 1e-16), H-R6 的 float32 存储口径把它们计入 b3",
    }

    # ---- 11. 独立复算 (纯 pandas 另路; 校验日 = C2/N=最大档 在 IS/OOS 的最后一个纳入日) ----
    ck_ref = "C2" if "C2" in cand_keys else cand_keys[-1]
    n_ref = max(ns_list)
    if not acc_is[(ck_ref, n_ref)]["days"] or not acc_oos[(ck_ref, n_ref)]["days"]:
        print("[FAIL-CLOSED] 参照假设 %s/N%d 在 IS 或 OOS 无纳入日, 无法选取独立复算校验日, 终止(exit 6)" % (ck_ref, n_ref))
        sys.exit(6)
    check_days = {"IS": int(acc_is[(ck_ref, n_ref)]["days"][-1]), "OOS": int(acc_oos[(ck_ref, n_ref)]["days"][-1])}
    lookup = {}
    for acc in (acc_is, acc_oos):
        for (ck, n), a_ in acc.items():
            for day, mem, x, f in zip(a_["days"], a_["members"], a_["x"], a_["f"]):
                lookup[(int(day), ck, n)] = {"codes": [code_str_by_id[int(c)] for c in code_a[mem]], "x": x, "f": f}
    ind = independent_recompute(check_days, lookup, e_pos, e_vol, cands, ns_list)
    log("独立复算: %d 项比对, 成员比对 %d 项, 全部通过=%s"
        % (ind.get("n_checks", 0), ind.get("n_member_comparisons", 0), ind.get("all_pass")))

    self_check = {
        "protocol": {
            "double_run": ("run1(默认) 与 run2(参数 run2, 输出文件名加 _run2) 各跑一次; 两份 JSON 顶层 run_info 剔除后须逐字节一致。"
                           "本文件 run_info.body_sha256 = 剔除 run_info 后正文(UTF-8/LF)的 sha256, 两份文件该值须相等"),
            "independent_recompute": ("纯 pandas 另路(不走主代码路径; 自行读库、自行算特征/基准/家族/排序), "
                                      "在 IS/OOS 各 1 个交易日上重算 4 候选 x 2 档 N 的 Top-N 成员与 x_t/f_t, 与主结果逐只比对"),
            "internal": ("Top-N 成员全部满足家族条件(按 float32 量化特征与精确边重判)且成员数==N; "
                         "d_t 天数==x_t 天数==f_t 天数且 d_t==x_t-f_t; 纳入日有效数>=2N; 日内行序=代码升序; 家族掩码==直接条件式"),
            "fail_closed": "任一自检不过 -> exit 6, 不落盘结果",
        },
        "within_day_code_ascending": within_day_code_ascending,
        "family_mask_equals_direct_condition": fam_mask_equals_direct,
        "topn": checks_int,
        "boundary_stats": boundary_stats,
        "independent_recompute": ind,
    }
    self_all = bool(within_day_code_ascending and fam_mask_equals_direct
                    and all(v["passed"] for v in checks_int.values()) and ind.get("all_pass") is True)
    self_check["all_pass"] = self_all
    if not self_all:
        print("[FAIL-CLOSED] 自检未通过, 终止(exit 6), 不落盘")
        print(json.dumps(self_check, ensure_ascii=False, indent=1))
        sys.exit(6)

    # ---- 12. 落盘 + 控制台摘要 ----
    def win_info(mask):
        d = date_a[mask]
        if d.size == 0:
            return None
        return {"rows": int(d.size), "days": int(len(np.unique(d))),
                "date_first": int(d.min()), "date_last": int(d.max())}

    out = {
        "name": "PREREG_PORTRAIT_TOPN_HR8_V1 — H-R8 家族内 Top-N 排序预注册验证",
        "prereg_path": PREREG_PATH,
        "prereg_fp": fp,
        "script": "analysis/portrait_topn_hr8_runner_20261126.py",
        "verdict": verdict,
        "verdict_basis": vb,
        "meta": {
            "purpose": "H-R8 家族内 Top-N 排序预注册验证(零交易权, 数据只读, 结果不自动接线)",
            "fingerprint": fp,
            "hypothesis_verbatim": prereg["hypothesis"],
            "gates_verbatim": prereg["gates"],
            "threshold_rationale_verbatim": prereg["threshold_rationale"],
            "boundary_verbatim": prereg["boundary"],
            "params": {
                "D_LO": D_LO, "IS": "%d-%d 全量不降采样" % (IS_LO, IS_HI),
                "OOS": "%d-最新 全量不降采样" % OOS_LO, "HOLD": HOLD, "NW_LAG": NW_LAG,
                "T_PASS": T_PASS, "T_BOUND_LO": T_BOUND_LO, "N": ns_list,
                "candidates": cands,
                "universe_verbatim": prereg["sample"]["universe"],
                "excess_def_verbatim": prereg["excess"],
                "day_rule_verbatim": prereg["day_rule"],
                "nw_spec_verbatim": prereg["nw_spec"],
                "tie_break": "同分按股票代码升序(日内行序; 确定性)",
                "f_t_scope": "当日全部「家族命中 ∧ 超额有效」的股票(不要求该候选分数有效)",
                "g3_day_rule": "按分数最优..最差分 5 组: 组号=min(floor(名次*5/当日有效数),4); 当日有效数>=%d 才纳入" % G3_MIN_N,
                "feature_precision": "排序特征用全精度 float64; 家族判定用 float32 量化值(与 H-R6 存储口径一致)",
                "amt20_def": "20 日日均成交额 = ma_cumsum(amount,20)/1e6 (与 v2/v4 amt20 同式; 窗含当日, 不足 20 根为 NaN; >=2016 截断序列上计算)",
                "anchor_window": "H-R6 OOS 窗 %d~%d 且 fwd20 可计算性截止 %d(H-R6 运行时库末日)" % (HR6_OOS_LO, HR6_OOS_HI, HR6_DATA_END),
            },
            "sample": {
                "all_rows": win_info(np.ones(N, bool)),
                "IS_all_rows": win_info(in_is), "OOS_all_rows": win_info(in_oos),
                "qfq_db_last_valid_date": db_last,
                "fwd20_valid_last_date": int(date_a.max()),
                "benchmark_days": int(len(ud)), "benchmark_min_day_rows": int(counts.min()),
                "load_stats": st,
            },
            "family": {
                "definition": "H-R6 规则8 精确桶: digitize(pos60, e_pos)==3 且 digitize(vola20, e_vol)==0 (H-R6 同式; float32 量化特征)",
                "owner_ruling": ("主人 2026-11-26 会话内裁决(三选一实答「H-R6 原始精确边界」): 预注册 6dp 阈值与"
                                 "「行数须精确等于 207673」的锚点无法同时满足时, 家族按 H-R6 规则8 精确桶认定; "
                                 "预注册文件未改动"),
                "edges_exact": {"pos60": [float(x) for x in e_pos], "vola20": [float(x) for x in e_vol]},
                "edges_6dp": {"pos60": e_pos6, "vola20": e_vol6},
                "prereg_6dp_values": {"pos60": [pos_lo6, pos_hi6], "vola20_max": vol_max6},
                "hr6_replication": {"row_set_rows": n_S, "IS_downsample_rows": n_ds,
                                    "row_set_benchmark_days": int(len(ud6))},
                "rows": {"total": int(np.count_nonzero(fam)),
                         "IS": win_info(fam & in_is), "OOS": win_info(fam & in_oos),
                         "HR6_anchor_window": int(np.count_nonzero(fam & W6))},
                "hr6_json_crosscheck": xcheck,
            },
            "anchor_check": {
                "verbatim": prereg["anchor_check"],
                "window": "H-R6 OOS 窗 %d~%d, fwd20 可计算性截止 %d" % (HR6_OOS_LO, HR6_OOS_HI, HR6_DATA_END),
                "expected": {"n_rows": ANCHOR_N_ROWS, "excess_mean_pct": ANCHOR_MEAN_PCT,
                             "tol_pp": ANCHOR_MEAN_TOL_PP, "nw_t": ANCHOR_NW_T, "tol_t": ANCHOR_NW_TOL},
                "observed": {"n_rows": anc["n_rows"], "excess_mean_pct": anc["excess_mean_row"] * 100.0,
                             "nw_t": anc["nw_t"], "days_covered": anc["days_covered"],
                             "first_hit_date": anc["first_hit_date"], "last_hit_date": anc["last_hit_date"]},
                "n_rows_equal": bool(n_eq), "mean_within_tol": bool(mean_ok), "t_within_tol": bool(t_ok),
                "passed": anchor_ok,
            },
            "contamination_disclosure": prereg["contamination_disclosure"],
            "self_check": self_check,
            "notes": [
                "锚点的『OOS』= H-R6 的 OOS 窗(2023-01-01~2026-11-19, 数据截止 2026-11-19), 与 HR8 自身 OOS 窗(2024-01-01~最新)不同; HR8 的 OOS 是其子集后半段",
                "现行库已更新到 %d, 故 H-R6 锚点须按其运行时数据截止复现(第 20 根后续有效日 <= %d 的行才计入); HR8 自身 IS/OOS 用现行全量数据" % (db_last, HR6_DATA_END),
                "超额 = fwd20 - 同日全市场(qfq 库全部有效行, 含退市/科创/北交) fwd20 等权中位(与 H-R6 同式)",
                "C1(turn_pctl60)依赖 daily_basic(2020-01-02 起), 2016~2020-04 无值 -> IS 内仅 2020 年起有纳入日",
                "6dp 字面阈值口径与 H-R6 精确桶的差异见 sensitivity_literal_thresholds(只呈现)",
            ],
        },
        "results": results,
        "G3": {"status": "次要指标, 只呈现, 不参与判定",
               "definition": "OOS 家族内按候选分数最优..最差分 5 组(Q1 最优..Q5 最差), 各组按日等权平均超额; "
                             "秩相关 = 组序(1..5)与 5 个组均值的 Spearman rho(负值=越靠前超额越高); "
                             "当日有效数>=%d 才纳入" % G3_MIN_N,
               "by_candidate": G3},
        "G4": G4,
        "sensitivity_literal_thresholds": sens,
    }
    body = json.dumps(out, ensure_ascii=False, indent=1)
    body_sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    out["run_info"] = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "runtime_sec": round(time.time() - T0, 1),
        "argv": list(sys.argv[1:]),
        "numpy": np.__version__, "pandas": pd.__version__, "python": sys.version.split()[0],
        "body_sha256": body_sha,
        "body_sha256_note": "= 剔除顶层 run_info 后正文(UTF-8/LF)的 sha256; run1/run2 须相等",
    }
    path = OUT2 if (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT1
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    # ---- 控制台紧凑摘要 ----
    def _t(s):
        return "   N/A" if s["nw_t_d"] is None else "%6.3f" % s["nw_t_d"]

    def _fmt(s):
        if not s["days"] or s["mean_d"] is None:
            return "days=0 (N/A)"
        return "d=%+.4f%% t=%s days=%d x=%+.4f%% f=%+.4f%%" % (
            s["mean_d"] * 100.0, _t(s), s["days"], s["mean_x"] * 100.0, s["mean_f"] * 100.0)

    print("\n== H-R8 结果 (fingerprint %s) ==" % fp)
    print("家族锚点: 行数=%d(期望 %d) 行级超额均值=%.4f%%(期望 %.3f±%.2f) NW(20)t=%.4f(期望 %.3f±%.2f) -> %s"
          % (anc["n_rows"], ANCHOR_N_ROWS, anc["excess_mean_row"] * 100.0, ANCHOR_MEAN_PCT,
             ANCHOR_MEAN_TOL_PP, anc["nw_t"], ANCHOR_NW_T, ANCHOR_NW_TOL, "一致" if anchor_ok else "不一致"))
    print("家族行数(精确桶): 全样本 %d / IS %d / OOS(2024+) %d ; 字面6dp口径(float64): %d / %d / %d"
          % (int(np.count_nonzero(fam)), int(np.count_nonzero(fam & in_is)), int(np.count_nonzero(fam & in_oos)),
             int(np.count_nonzero(fam_lit)), int(np.count_nonzero(fam_lit & in_is)),
             int(np.count_nonzero(fam_lit & in_oos))))
    print("家族有命中的交易日: IS %d 日 / OOS(2024+) %d 日"
          % (int(len(np.unique(date_a[fam & in_is]))), int(len(np.unique(date_a[fam & in_oos])))))
    print("%-9s %-12s %-4s | %-52s | %-52s | %-3s %-3s" % (
        "假设", "特征", "N", "IS: mean(d) / NW20t / 天数 / mean(x) / mean(f)",
        "OOS: mean(d) / NW20t / 天数 / mean(x) / mean(f)", "G1", "G2"))
    for r in results:
        print("%-9s %-12s %-4d | %-52s | %-52s | %-3s %-3s" % (
            r["id"], r["feature"], r["N"], _fmt(r["IS"]), _fmt(r["OOS"]),
            "是" if r["G1_pass"] else "否", "是" if r["G2_is_t_d_ge_2.0"] else "否"))
    print("G1 通过的假设: %s" % (vb["G1_pass_hypotheses"] if vb["G1_pass_hypotheses"] else "无"))
    print("最优者(按 OOS NW(20)t): %s  OOS mean(d)=%s  t=%s  IS mean(d)=%s"
          % (vb["best_hypothesis_id"],
             "N/A" if vb["best_oos_mean_d"] is None else "%+.4f%%" % (vb["best_oos_mean_d"] * 100.0),
             "N/A" if vb["best_oos_nw_t_d"] is None else "%.3f" % vb["best_oos_nw_t_d"],
             "N/A" if vb["best_is_mean_d"] is None else "%+.4f%%" % (vb["best_is_mean_d"] * 100.0)))
    print("满足 BOUNDARY 三条件的假设(不论是否最优): %s"
          % (vb["boundary_condition_holders_any"] if vb["boundary_condition_holders_any"] else "无"))
    print("VERDICT: %s" % verdict)
    print("G3 (OOS 家族内 5 组按日等权平均超额, Q1最优..Q5最差; Spearman rho):")
    for ck in cand_keys:
        g = G3[ck]
        if g["days"] == 0:
            print("  %s %-12s days=0 (N/A)" % (ck, cands[ck]["feature"]))
        else:
            print("  %s %-12s days=%d %s rho=%s 单调递减=%s" % (
                ck, cands[ck]["feature"], g["days"],
                " ".join("%+.3f%%" % (x * 100.0) for x in g["group_means_Q1_to_Q5"]),
                "N/A" if g["spearman_rho"] is None else "%+.3f" % g["spearman_rho"],
                "是" if g["strictly_monotonic_decreasing"] else "否"))
    print("G4 (生产宇宙口径重算 OOS): " + "; ".join(
        "%s d=%s t=%s days=%d" % (h["id"],
                                  "N/A" if h["OOS_prod"]["mean_d"] is None else "%+.4f%%" % (h["OOS_prod"]["mean_d"] * 100.0),
                                  "N/A" if h["OOS_prod"]["nw_t_d"] is None else "%.3f" % h["OOS_prod"]["nw_t_d"],
                                  h["OOS_prod"]["days"]) for h in G4["hypotheses"]))
    print("字面6dp口径对照(只呈现): 锚点窗行数 float64=%d float32=%d; 若按该口径 verdict=%s(与主口径%s)"
          % (anc_lit["n_rows"], anc_lit32["n_rows"], vb_l["verdict"],
             "一致" if sens["same_verdict_as_primary"] else "不一致"))
    print("自检: 全部通过=%s (日内代码升序=%s 家族掩码==直接条件=%s 独立复算 %d 项全部通过=%s)"
          % (self_all, within_day_code_ascending, fam_mask_equals_direct,
             ind.get("n_checks", 0), ind.get("all_pass")))
    print("落盘: %s (%.1fs) body_sha256=%s" % (path, time.time() - T0, body_sha[:16]))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] not in ("run2",):
        print("用法: python -I -B analysis/portrait_topn_hr8_runner_20261126.py [run2]")
        sys.exit(2)
    sys.exit(main())
