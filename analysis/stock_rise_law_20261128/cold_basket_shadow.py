#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""cold_basket_shadow.py — “小而冷”等权篮子前瞻影子（PREREG_COLD_BASKET_SHADOW_V1_20261128）

出处: data/PREREG_COLD_BASKET_SHADOW_V1_20261128.json（语义合同与判据跑前冻结，指纹封存）
      reports/STOCK_RISE_LAW_LEDGER_20261128.md §3.3/§3.4/§6
性质: 研究层影子跟踪。零交易权、零接线；只读行情库与身份库；只写自己的台账与摘要。
口径: 每月末 T 收盘后，在宇宙内取“过去 20 个交易日平均成交额最低 20%”的股票等权买入（T+1 开盘），
      持到该股第 20 行收盘；对比同一宇宙等权。宇宙/剔除/费用定义以预注册为准。
判决: 只在已结算前瞻记录数到达预注册判定点（12、24）时输出；其余时点只输出 running 与描述统计。
      终判（24 期）之后每次运行都用最早的 24 条复述终判，不再回到 running。
运行节奏: 月末后头几个交易日内运行一次（登记当月成员，此时结局还没出来）；满 21 个交易日后再运行
      一次（结算）。持有期走完才登记的记录会标 registered_late（迟登记），照常结算但单独计数。

用法:
  python analysis/stock_rise_law_20261128/cold_basket_shadow.py            # 登记新月末 + 结算到期记录 + 评估 + 写台账
  python analysis/stock_rise_law_20261128/cold_basket_shadow.py --backfill  # 另把 2017-01~2026-09 写成“样本内参照”记录
  python analysis/stock_rise_law_20261128/cold_basket_shadow.py --dry-run   # 只计算打印，不写任何文件
  python analysis/stock_rise_law_20261128/cold_basket_shadow.py --seal      # 打印语义合同指纹（封存预注册用）
  可选 --asof YYYYMMDD 把数据截到该日（复核/校验用；带 --asof 时始终不写文件）。
产物: data/cold_basket_shadow_ledger.jsonl（每行一个信号日，按信号日幂等覆盖）
      reports/COLD_BASKET_SHADOW_LATEST.json（摘要）
调度: 直跑制，不挂定时任务；接入夜间链须主人另行批准并同步 SOP。
审计痕迹: 每条记录写入登记/结算时工具源码的哈希（tool_sha256 / settled_tool_sha256），只留痕不强制校验。
复用: 第二版 cold_basket_shadow_v2.py（剔除真 ST）导入本文件的装载、指纹、成员、换手、统计函数；
      build() 的 st_abs_ret、load_prereg() 的 path 是为它加的带默认值参数，本文件（第一版）的行为不变。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

ZCODESJ = r"D:\zcodesj"
PREREG = os.path.join(ZCODESJ, "data", "PREREG_COLD_BASKET_SHADOW_V1_20261128.json")
LEDGER = os.path.join(ZCODESJ, "data", "cold_basket_shadow_ledger.jsonl")
SUMMARY = os.path.join(ZCODESJ, "reports", "COLD_BASKET_SHADOW_LATEST.json")
QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IDENT_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
PREFIXES = ("000", "001", "002", "003", "300", "301", "600", "601", "603", "605")
CYB = ("300", "301")
CYB_20PCT_FROM = pd.Timestamp("2020-08-24")
LOAD_FROM, SIGNAL_FROM = "20150601", "20170101"      # 载入起点；有效样本起点（行情库 2016 年前仅约 210 只）
IN_SAMPLE_LAST, FORWARD_FROM = "20260930", "20261030"  # 发现者已看过结局的最后一个信号日；前瞻起点
CONTRACT_KEYS = ("universe", "basket", "entry_and_return", "benchmark", "cost", "criteria",
                 "anti_peeking", "secondary_arms")
ST_ABS_RET, MIN_ROWS, HOLD = 0.052, 240, 20
PRICE_CAP, COLD_PCT, HOT_PCT, COST_RATE = 30.0, 0.20, 0.10, 0.003
ONEWORD_SLACK, BREAK_PAD, BREAK_SLACK = 0.003, 60, 0.02
ARM_FLOOR = 3e7                                      # 次要臂 B 的成交额下限
CAPITAL_FOR_MIN_COMM, MIN_COMM, COMM_RATE = 770000.0, 5.0, 0.00025
ARMS = ("A_anti_hot_cold", "B_floor_3000w", "C_coldest_10pct", "D_exclude_hottest")


def tool_sha256() -> str:
    """工具自身源码的短哈希。写进每条记录, 留下“这条记录是哪一版代码登记/结算的”的痕迹; 不做强制校验。"""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


TOOL_SHA = tool_sha256()


def fail(msg: str) -> None:
    print("[FAIL-CLOSED] %s" % msg, file=sys.stderr)
    raise SystemExit(2)


def contract_fingerprint(pre: dict) -> str:
    body = {k: pre[k] for k in CONTRACT_KEYS}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def load_prereg(path: str = PREREG) -> dict:
    if not os.path.exists(path):
        fail("预注册文件不存在: %s" % path)
    with open(path, encoding="utf-8") as f:
        pre = json.load(f)
    missing = [k for k in CONTRACT_KEYS if k not in pre]
    if missing:
        fail("预注册缺少语义合同键: %s" % missing)
    fp = contract_fingerprint(pre)
    if not pre.get("fingerprint"):
        fail("预注册指纹未封存: 先运行 --seal 并把指纹写回 %s" % path)
    if pre["fingerprint"] != fp:
        fail("预注册语义合同指纹不符 (登记=%s 实算=%s): 合同被改动或指纹错误, 拒绝运行" % (pre["fingerprint"], fp))
    return pre


def real_stock_codes() -> set:
    """项目身份表里 instrument_type='stock' 的代码。qfq 表 code 不带市场后缀, 沪市指数与深市股票共用号段。"""
    con = sqlite3.connect("file:%s?mode=ro" % IDENT_DB, uri=True)
    try:
        rows = con.execute("SELECT code FROM stock_info WHERE lower(trim(instrument_type))='stock'").fetchall()
    finally:
        con.close()
    if not rows:
        fail("身份表未返回任何股票代码: %s" % IDENT_DB)
    return {str(r[0]) for r in rows}


def load_rows(asof: str | None) -> pd.DataFrame:
    con = sqlite3.connect("file:%s?mode=ro" % QFQ_DB, uri=True)
    try:
        ph = ",".join("?" * len(PREFIXES))
        sql = ("SELECT code, date, open, close, volume, amount FROM stock_daily_meta_qfq "
               "WHERE date >= ? AND length(code)=6 AND substr(code,1,3) IN (%s)" % ph)
        params: list = [LOAD_FROM] + list(PREFIXES)
        if asof:
            sql += " AND date <= ?"
            params.append(asof)
        df = pd.read_sql(sql, con, params=params)
    finally:
        con.close()
    if df.empty:
        fail("行情库没有返回任何行")
    df = df[df["code"].isin(real_stock_codes())]
    if df.empty:
        fail("按身份表过滤后没有股票行")
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    return df.sort_values(["code", "date"]).reset_index(drop=True)


def build(df: pd.DataFrame, st_abs_ret: float = ST_ABS_RET) -> tuple[pd.DatetimeIndex, dict, dict]:
    """返回 (交易日历, 每只股票的行数组 S[code]={d,o,c}, 月末合格行表 {信号日: DataFrame})。
    st_abs_ret: 价格行为 ST 规则的阈值（近 250 行单日涨跌幅最大值不超过它 => 剔除）；传 -1 表示不使用该规则。"""
    cal = pd.DatetimeIndex(df["date"].unique()).sort_values()
    calpos = {d: i for i, d in enumerate(cal)}
    mk = cal.year * 100 + cal.month
    me_set = set(cal[np.r_[mk[1:] != mk[:-1], True]])
    S, rows = {}, []
    for code, g in df.groupby("code", sort=False):
        d = g["date"].values
        o, c = g["open"].to_numpy(float), g["close"].to_numpy(float)
        v, a = g["volume"].to_numpy(float), g["amount"].to_numpy(float)
        ok = (v > 0) & np.isfinite(c) & np.isfinite(o)          # 只保留有成交的行: “行”=该股自己的交易日
        if ok.sum() < MIN_ROWS:
            continue
        d, o, c, a = d[ok], o[ok], c[ok], a[ok]
        n = len(c)
        S[code] = {"d": d, "o": o, "c": c}
        dd = pd.DatetimeIndex(d)
        thr = np.where((code[:3] in CYB) & (dd >= CYB_20PCT_FROM), 0.20, 0.10)
        cp = cal.searchsorted(dd)
        r1 = np.r_[np.nan, c[1:] / c[:-1] - 1.0]
        absr = np.abs(r1)
        consecutive = np.r_[False, (cp[1:] - cp[:-1]) == 1]
        brk = consecutive & (absr > thr + BREAK_SLACK)         # 复权断点: 连续交易日之间越过涨跌停线
        near = pd.Series(brk.astype(float)).rolling(2 * BREAK_PAD + 1, center=True, min_periods=1).max().to_numpy() > 0
        mx = pd.Series(absr).rolling(250, min_periods=200).max().to_numpy()
        amt20 = pd.Series(a).rolling(20, min_periods=20).mean().to_numpy()
        ma20 = pd.Series(c).rolling(20, min_periods=20).mean().to_numpy()
        lu = np.where(np.isnan(r1), False, r1 >= thr - 0.002)
        lu20prev = pd.Series(lu.astype(float)).rolling(20, min_periods=15).sum().shift(1).to_numpy()
        gap_next = np.r_[o[1:] / c[:-1] - 1.0, np.nan]
        thr_next = np.r_[thr[1:], np.nan]
        next_is_next_day = np.r_[(cp[1:] - cp[:-1]) == 1, False]
        elig = ((np.arange(n) >= MIN_ROWS - 1) & (mx > st_abs_ret) & np.isfinite(amt20) & (c <= PRICE_CAP) & ~near
                & next_is_next_day & ~(gap_next >= thr_next - ONEWORD_SLACK) & (dd >= pd.Timestamp(SIGNAL_FROM)))
        sel = elig & np.asarray(dd.isin(me_set))
        if sel.any():
            ii = np.flatnonzero(sel)
            rows.append(pd.DataFrame({"code": code, "date": dd[ii], "i": ii, "close": c[ii], "amt20": amt20[ii],
                                     "bias20": c[ii] / ma20[ii] - 1.0, "lu20prev": lu20prev[ii]}))
    if not rows:
        fail("没有任何月末合格行: 检查行情库覆盖或 --asof")
    L = pd.concat(rows, ignore_index=True)
    return cal, S, {d: g for d, g in L.groupby("date")}


def make_record(T: pd.Timestamp, sub: pd.DataFrame, cal: pd.DatetimeIndex, S: dict, arm: str) -> dict:
    rk = sub["amt20"].rank(pct=True, method="first").to_numpy()     # 当日只有一个截面, 直接对 amt20 排名
    cold = sub[rk <= COLD_PCT]
    floored = sub[sub["amt20"] > ARM_FLOOR]                          # 次要臂 B: 加下限后的子宇宙内再取最冷 20%
    rk_f = floored["amt20"].rank(pct=True, method="first").to_numpy()
    rec = {
        "signal_date": T.strftime("%Y%m%d"),
        "entry_date": cal[cal.get_loc(T) + 1].strftime("%Y%m%d"),
        "arm": arm,
        "universe_n": int(len(sub)),
        "universe": sub["code"].tolist(),
        "basket": cold["code"].tolist(),
        "entry_open_recorded": [float(S[c]["o"][i + 1]) for c, i in zip(cold["code"], cold["i"])],  # 与 basket 同序, 仅作审计对照
        "arms": {
            "A_anti_hot_cold": cold[(cold["bias20"] < 0.05) & (cold["lu20prev"] < 1)]["code"].tolist(),
            "B_floor_3000w": floored[rk_f <= COLD_PCT]["code"].tolist(),
            "C_coldest_10pct": sub[rk <= HOT_PCT]["code"].tolist(),
            "D_exclude_hottest": sub[rk <= 1 - HOT_PCT]["code"].tolist(),
        },
        "recorded_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tool_sha256": TOOL_SHA,
        "settled": False,
    }
    return rec


def encode(rec: dict) -> dict:
    """落盘形态: 成员列表改为空格分隔字符串(每条记录约 3000 个代码, 省体积)。"""
    out = dict(rec)
    out["universe"] = " ".join(rec["universe"])
    out["basket"] = " ".join(rec["basket"])
    out["arms"] = {k: " ".join(v) for k, v in rec["arms"].items()}
    return out


def decode(rec: dict) -> dict:
    if isinstance(rec.get("universe"), str):
        rec["universe"] = rec["universe"].split()
        rec["basket"] = rec["basket"].split()
        rec["arms"] = {k: (v.split() if isinstance(v, str) else v) for k, v in rec["arms"].items()}
    return rec


def gross_return(codes, T: pd.Timestamp, S: dict) -> tuple[float, int]:
    """等权毛收益: 入场=T 后第 1 行开盘, 出场=T 后第 20 行收盘(不足 20 行取最后可得收盘, 计入 early)。两端同一时点读取。
    行号不落盘, 结算时按信号日在该股自己的行里定位(T 当日无行则该股跳过并计数)。"""
    rets, early, missing = [], 0, 0
    tn = T.to_datetime64()
    for c in codes:
        s = S.get(c)
        if s is None:
            missing += 1
            continue
        i = int(np.searchsorted(s["d"], tn))
        if i >= len(s["c"]) or s["d"][i] != tn or i + 1 >= len(s["c"]):
            missing += 1
            continue
        j = min(i + HOLD, len(s["c"]) - 1)
        early += int(i + HOLD > len(s["c"]) - 1)
        rets.append(s["c"][j] / s["o"][i + 1] - 1.0)
    if missing:
        print("  [WARN] 信号日 %s: %d 只在结算时于行情库中无法定位(库被改写/删除), 已跳过" % (T.strftime("%Y%m%d"), missing), file=sys.stderr)
    return (float(np.mean(rets)) if rets else float("nan")), early


def turnover(prev, cur) -> float:
    if not prev or not cur:          # 首期, 或某期篮子为空(如 2017 年初合格股票过少): 换手按 1.0
        return 1.0
    a, b = set(prev), set(cur)
    return 0.5 * ((len(b) - len(a & b)) / len(b) + (len(a) - len(a & b)) / len(a))


def settle(rec: dict, prev: dict | None, S: dict) -> None:
    T = pd.Timestamp(rec["signal_date"])
    res = {}
    lists = {"primary": rec["basket"]}
    lists.update(rec["arms"])
    for k, codes in lists.items():
        g, early = gross_return(codes, T, S)
        prev_list = None if prev is None else (prev["basket"] if k == "primary" else prev["arms"].get(k))
        turn = turnover(prev_list, codes)
        res[k] = {"n": len(codes), "gross": g, "turnover": turn, "net": g - COST_RATE * turn, "early_exit": early}
    gu, early_u = gross_return(rec["universe"], T, S)
    tu = turnover(prev["universe"] if prev else None, rec["universe"])
    res["universe"] = {"n": len(rec["universe"]), "gross": gu, "turnover": tu, "net": gu - COST_RATE * tu, "early_exit": early_u}
    res["primary"]["excess"] = res["primary"]["net"] - res["universe"]["net"]
    res["D_exclude_hottest"]["excess"] = res["D_exclude_hottest"]["net"] - res["universe"]["net"]
    rec["result"], rec["settled"] = res, True
    rec["settled_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rec["settled_tool_sha256"] = TOOL_SHA


def late_by_record_time(rec: dict, cal: pd.DatetimeIndex) -> bool:
    """台账里没有登记标记的旧记录, 用登记时间推断: 登记日不早于该信号日的第 20 个交易日 => 迟登记(保守)。
    样本内参照记录是事后回填的, 一律按迟登记。"""
    if rec.get("arm") != "forward":
        return True
    p = cal.get_loc(pd.Timestamp(rec["signal_date"]))
    due = cal[min(p + HOLD, len(cal) - 1)].strftime("%Y%m%d")
    return str(rec.get("recorded_at", ""))[:10].replace("-", "") >= due


def _forward_stats(fwd: list) -> dict:
    """已结算前瞻记录的描述统计。超额回撤从起点净值 1.0 起算: 第一期的亏损同样计入回撤。"""
    ex = np.array([r["result"]["primary"]["excess"] for r in fwd])
    mean = float(ex.mean())
    se = float(ex.std(ddof=1) / np.sqrt(len(ex))) if len(ex) > 1 else float("nan")
    t = mean / se if np.isfinite(se) and se > 1e-12 else float("nan")
    eq = np.cumprod(1.0 + np.r_[0.0, ex])
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    stress = [r for r in fwd if r["result"]["universe"]["net"] <= -0.05]
    ratio = (float(np.mean([r["result"]["primary"]["net"] for r in stress]) / np.mean([r["result"]["universe"]["net"] for r in stress]))
             if len(stress) >= 3 else None)
    return {"mean_monthly_excess_pp": mean * 100, "t": t, "positive_months_pct": float((ex > 0).mean() * 100),
            "cumulative_excess_pct": float((eq[-1] - 1) * 100), "max_excess_drawdown_pct": dd * 100,
            "stress_months": len(stress), "stress_ratio": ratio,
            "basket_cum_pct": float((np.prod([1 + r["result"]["primary"]["net"] for r in fwd]) - 1) * 100),
            "universe_cum_pct": float((np.prod([1 + r["result"]["universe"]["net"] for r in fwd]) - 1) * 100),
            "arm_D_mean_monthly_excess_pp": float(np.mean([r["result"]["D_exclude_hottest"]["excess"] for r in fwd]) * 100)}


def evaluate(records: list, pre: dict) -> dict:
    """只对前瞻记录评估; 未到判定点只返回 running。
    终判(24 期)之后, 每次运行都用最早的 final 条前瞻记录复述终判, 状态不再回到 running。"""
    fwd = sorted((r for r in records if r["arm"] == "forward" and r.get("settled")), key=lambda r: r["signal_date"])
    n = len(fwd)
    cp = pre["criteria"]["checkpoints"]
    out = {"n_forward_settled": n, "n_forward_registered_late": sum(1 for r in fwd if r.get("registered_late")),
           "status": "running", "checkpoints": cp}
    if n == 0:
        return out
    out.update(_forward_stats(fwd))                       # 描述统计: 全部已结算前瞻记录
    if n < cp["main"] or cp["main"] < n < cp["final"]:    # 未到主判, 或主判与终判之间: 只输出 running
        return out
    judged = fwd if n <= cp["final"] else fwd[:cp["final"]]
    st = out if len(judged) == n else _forward_stats(judged)
    main = n == cp["main"]
    mean, t, dd, ratio = st["mean_monthly_excess_pp"], st["t"], st["max_excess_drawdown_pct"], st["stress_ratio"]
    g = {"G1_direction": bool(mean > 0), "G2_significance": bool(np.isfinite(t) and t >= (1.5 if main else 1.645)),
         "G3_magnitude": bool(mean >= (0.30 if main else 0.20))}
    g5a = dd >= -15
    g5b = True if ratio is None else ratio <= 1.3
    g["G5_risk"] = {"drawdown_ok": bool(g5a), "stress_ok": bool(g5b), "stress_N/A": ratio is None}
    passed = g["G1_direction"] and g["G2_significance"] and g["G3_magnitude"] and g5a and g5b
    if main:
        verdict = "PASS_PROVISIONAL" if passed else ("FAIL_KILL" if (mean <= -0.30 or (np.isfinite(t) and t <= -1.0)) else "INCONCLUSIVE")
    else:
        verdict = "PASS" if passed else "FAIL"
    out.update({"status": verdict, "gates": g, "checkpoint": cp["main"] if main else cp["final"], "finalized": n >= cp["final"]})
    return out


def json_safe(o):
    """NaN/Infinity 改成 null, numpy 标量转成 Python 标量: 摘要必须是合法 JSON。"""
    if isinstance(o, dict):
        return {k: json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [json_safe(v) for v in o]
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if np.isfinite(o) else None
    return o


def min_commission_drag(records: list) -> dict:
    """按每笔 5 元最低佣金估算年化拖累(仅呈现)。优先用前瞻记录, 没有则用样本内参照。"""
    fwd = [r for r in records if r.get("settled") and r["arm"] == "forward"] or [r for r in records if r.get("settled")]
    if not fwd:
        return {}
    n = float(np.mean([r["result"]["primary"]["n"] for r in fwd]))
    turn = float(np.mean([r["result"]["primary"]["turnover"] for r in fwd]))
    comm = max(MIN_COMM, COMM_RATE * CAPITAL_FOR_MIN_COMM / n)
    return {"capital": CAPITAL_FOR_MIN_COMM, "avg_names": n, "avg_turnover": turn, "commission_per_ticket": comm,
            "annual_drag_pct_est": 2 * turn * n * comm / CAPITAL_FOR_MIN_COMM * 12 * 100, "basis": "forward" if fwd[0]["arm"] == "forward" else "in_sample_reference"}


def write_outputs(records: list, pre: dict, ev: dict, dry: bool, asof: str, db_last: str) -> None:
    records.sort(key=lambda r: r["signal_date"])
    n_ref = sum(1 for r in records if r["arm"] == "in_sample_reference")
    latest = []
    for r in records:
        if r["arm"] != "forward":
            continue
        item = {"signal_date": r["signal_date"], "settled": r["settled"], "n": len(r["basket"]), "registered_late": bool(r.get("registered_late"))}
        if r.get("settled"):
            item.update({"basket_net_pct": r["result"]["primary"]["net"] * 100, "universe_net_pct": r["result"]["universe"]["net"] * 100,
                         "excess_pp": r["result"]["primary"]["excess"] * 100, "arm_D_excess_pp": r["result"]["D_exclude_hottest"]["excess"] * 100})
        latest.append(item)
    summary = {"generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "prereg_id": pre["meta"]["id"],
               "fingerprint": pre["fingerprint"], "tool_sha256": TOOL_SHA, "asof": asof or "(latest)", "db_last_date": db_last,
               "n_in_sample_reference": n_ref, "n_forward_recorded": len(latest), "evaluation": ev,
               "min_commission_drag_estimate": min_commission_drag(records), "forward_records": latest}
    print("\n==== 冷门篮子前瞻影子 ====")
    print("预注册 %s 指纹 %s | 工具 %s | 行情截至 %s" % (pre["meta"]["id"], pre["fingerprint"], TOOL_SHA, db_last))
    print("样本内参照记录 %d 条 | 前瞻记录 %d 条（已结算 %d，其中迟登记 %d）"
          % (n_ref, len(latest), ev.get("n_forward_settled", 0), ev.get("n_forward_registered_late", 0)))
    for r in latest[-6:]:
        if r["settled"]:
            print("  信号日 %s: 篮子 %+.2f%%  宇宙 %+.2f%%  超额 %+.2f 个点  (%d 只)  [次要臂D 剔除最热十分位 超额 %+.2f 个点]%s"
                  % (r["signal_date"], r["basket_net_pct"], r["universe_net_pct"], r["excess_pp"], r["n"], r["arm_D_excess_pp"],
                     "  [迟登记: 登记时持有期已走完]" if r["registered_late"] else ""))
        else:
            print("  信号日 %s: 已登记 %d 只, 待结算" % (r["signal_date"], r["n"]))
    if ev.get("n_forward_settled"):
        print("前瞻累计: 篮子 %+.2f%%  宇宙 %+.2f%%  月超额 %+.3f 个点 (t=%s)  正月占比 %.0f%%  超额回撤 %.2f%%"
              % (ev["basket_cum_pct"], ev["universe_cum_pct"], ev["mean_monthly_excess_pp"],
                 ("%.2f" % ev["t"]) if np.isfinite(ev["t"]) else "N/A", ev["positive_months_pct"], ev["max_excess_drawdown_pct"]))
    print("状态: %s%s" % (ev["status"], "" if ev["status"] == "running" else " (判定点 %s)" % ev.get("checkpoint")))
    ref = [r["result"]["primary"]["excess"] for r in records if r["arm"] == "in_sample_reference" and r.get("settled")]
    if ref:
        print("样本内参照(不构成证据): 月超额 %+.3f 个点, %d 条" % (np.mean(ref) * 100, len(ref)))
    d = summary["min_commission_drag_estimate"]
    if d:
        print("最低佣金估算(%s): %.0f 元本金持 %d 只, 每月换手 %.0f%%, 一年约拖累 %.2f 个点"
              % (d["basis"], d["capital"], d["avg_names"], d["avg_turnover"] * 100, d["annual_drag_pct_est"]))
    if dry:
        print("(%s: 未写任何文件)" % ("--asof 复核" if asof else "--dry-run"))
        return
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(encode(r), ensure_ascii=False) + "\n")
    os.replace(tmp, LEDGER)
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(json_safe(summary), f, ensure_ascii=False, indent=1, allow_nan=False)
    print("已写 %s 与 %s" % (LEDGER, SUMMARY))


def main() -> int:
    ap = argparse.ArgumentParser(description="“小而冷”等权篮子前瞻影子（零交易权）")
    ap.add_argument("--backfill", action="store_true", help="另写入 2017-01~2026-09 的样本内参照记录")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--asof", default="", help="数据截到该日 YYYYMMDD")
    ap.add_argument("--seal", action="store_true", help="打印语义合同指纹后退出")
    args = ap.parse_args()
    if args.seal:
        with open(PREREG, encoding="utf-8") as f:
            print(contract_fingerprint(json.load(f)))
        return 0
    t0 = time.time()
    pre = load_prereg()
    df = load_rows(args.asof or None)
    cal, S, by_date = build(df)
    del df
    db_last = cal[-1].strftime("%Y%m%d")
    mk = cal.year * 100 + cal.month
    me = cal[np.r_[mk[1:] != mk[:-1], True]]
    existing = {}
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = decode(json.loads(line))
                    existing[r["signal_date"]] = r
    records = list(existing.values())
    for r in records:                                     # 旧台账没有登记标记的, 按登记时间补推
        if "registered_late" not in r:
            r["registered_late"] = late_by_record_time(r, cal)
    lo = pd.Timestamp(SIGNAL_FROM) if args.backfill else pd.Timestamp(FORWARD_FROM)
    new = 0
    for T in me:
        if T < lo or T not in by_date or cal[-1] <= T or T.strftime("%Y%m%d") in existing:
            continue
        rec = make_record(T, by_date[T], cal, S, "in_sample_reference" if T <= pd.Timestamp(IN_SAMPLE_LAST) else "forward")
        rec["registered_late"] = bool(cal.get_loc(T) + HOLD <= len(cal) - 1)   # 登记时第 20 个交易日已有数据: 结局已可算
        records.append(rec)
        existing[rec["signal_date"]] = rec
        new += 1
    dry = args.dry_run or bool(args.asof)                 # --asof 是复核口径, 始终不写文件
    print("[%.0fs] 载入并计算完毕; 月末合格行 %s; 新登记 %d 条; 台账共 %d 条" % (time.time() - t0, format(sum(len(g) for g in by_date.values()), ","), new, len(records)))
    records.sort(key=lambda r: r["signal_date"])
    settled_now = 0
    for k, rec in enumerate(records):
        if rec.get("settled") or cal.get_loc(pd.Timestamp(rec["signal_date"])) + HOLD > len(cal) - 1:
            continue                                   # 已结算, 或 20 个交易日还没走完
        settle(rec, records[k - 1] if k > 0 else None, S)
        settled_now += 1
    print("[%.0fs] 本次结算 %d 条" % (time.time() - t0, settled_now))
    write_outputs(records, pre, evaluate(records, pre), dry, args.asof, db_last)
    return 0


if __name__ == "__main__":
    sys.exit(main())
