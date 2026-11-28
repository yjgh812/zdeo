#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""cold_basket_shadow_v2.py — “小而冷”等权篮子（剔除真 ST）前瞻影子 第二版

出处: data/PREREG_COLD_BASKET_SHADOW_V2_NONST_20261128.json（语义合同与判据跑前冻结，指纹封存）
      reports/STOCK_RISE_LAW_LEDGER_20261128.md §6.1
性质: 研究层影子跟踪。零交易权、零接线；只读行情库、身份库与逐日 ST 源；只写自己的台账、摘要与判决文件。

与第一版 cold_basket_shadow.py 的差别（第一版继续运行，自身行为不改；本文件复用它的公共函数）:
  1. 剔除真 ST: 以逐日 ST 源 baostock_daily.db 表 daily 的 isST 在信号日 T 当天的取值为准（历史时点数据，
     每个交易日早上更新）。
     - 前瞻登记（信号日 >= 20261130，严格模式）: T 日在逐日源里没有行的代码视为“ST 状态未知”，一并剔除并计数；
       T 日逐日源整表无数据、或对候选宇宙的覆盖率低于 90% => 报错退出，不登记任何记录。
     - 参照记录（信号日 2021-01 ~ 2026-10，宽松模式）: 状态未知的按非 ST 保留并计数——2026-08 之前逐日源对创业板
       只覆盖约三分之一（300490 以前的代码），剔除会系统性改变篮子；代价是参照里残留少量未识别的创业板 ST。
     （身份表 stock_info.is_st 是 2026-08-08 的静态快照、无人刷新，本版不使用；第一版的价格行为规则也不使用。）
  2. 出场按全市场交易日历: T 后第 20 个交易日收盘；当日停牌的按停牌前最后一个收盘价估值（与实盘对停牌股的
     估值方式一致），到第 20 个交易日即结算、不推迟；结算结果只取决于行情，不取决于运行时点。
  3. 第一条前瞻记录换手按 1.0（从现金建仓）。
  4. 迟登记的前瞻记录不参与判定，只有事前登记的记录才算数。
  5. 判决落盘: 事前登记的已结算记录首次不少于 12、24 条时各算一次并写入 data/cold_basket_shadow_v2_verdicts.json，
     之后只复述，补登记或后结算的记录不能翻转它；判决文件记录预注册编号与指纹，不一致即报错。
  6. 终判三分: PASS / FAIL_KILL / UNPROVEN（均值为正但不显著 => 未证实，不判死）。
  7. 影子结束: FAIL_KILL 或终判落盘后不再登记新的前瞻记录（只结算已登记的并复述判决）；登记证伪库是人工步骤，
     工具只提示。
运行节奏: 月末 T 之后的头几个交易日内登记成员。行情库是夜间更新的（T 之后第一个交易日的行要到 T+1 夜里才有），
          逐日 ST 源的 T 日数据也是 T+1 早间才有，所以登记要在 T+2 早上 8:30 之后运行；太早运行时工具会打印“[待登记]”并提示。
          登记后请确认输出为“新登记 1 条”。T 之后第 20 个交易日过后的任意一天再运行一次即结算。
          登记时 T 之后已有的交易日数 >= 20 的记录标 registered_late（迟登记）。

用法:
  python analysis/stock_rise_law_20261128/cold_basket_shadow_v2.py                     # 登记新月末 + 结算到期记录 + 评估 + 写台账
  python analysis/stock_rise_law_20261128/cold_basket_shadow_v2.py --backfill-reference  # 另写入 2021-01~2026-10 的参照记录（永不参与判定）
  python analysis/stock_rise_law_20261128/cold_basket_shadow_v2.py --dry-run            # 只计算打印，不写任何文件
  python analysis/stock_rise_law_20261128/cold_basket_shadow_v2.py --seal               # 打印语义合同指纹（封存预注册用）
  可选 --asof YYYYMMDD 把数据截到该日（复核/校验用；只截行情不截台账；带 --asof 时始终不写文件）。
产物: data/cold_basket_shadow_v2_ledger.jsonl（每行一个信号日，按信号日幂等覆盖）
      reports/COLD_BASKET_SHADOW_V2_LATEST.json（摘要）
      data/cold_basket_shadow_v2_verdicts.json（只在首次到达判定点时写）
审计痕迹: 每条记录写入登记/结算时两个源码的哈希（tool_sha256 = 本文件，base_tool_sha256 = 第一版文件）、
          当次 ST 规则的统计、结算时找不到行情的成员数，只留痕不强制校验。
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cold_basket_shadow as base  # noqa: E402  第一版的公共函数: 装载/指纹/成员/换手/统计/JSON 安全化

ZCODESJ = base.ZCODESJ
PREREG = os.path.join(ZCODESJ, "data", "PREREG_COLD_BASKET_SHADOW_V2_NONST_20261128.json")
LEDGER = os.path.join(ZCODESJ, "data", "cold_basket_shadow_v2_ledger.jsonl")
SUMMARY = os.path.join(ZCODESJ, "reports", "COLD_BASKET_SHADOW_V2_LATEST.json")
VERDICTS = os.path.join(ZCODESJ, "data", "cold_basket_shadow_v2_verdicts.json")
ST_DB = r"D:\workbuddyspace\data\baostock\baostock_daily.db"     # 逐日 ST 源: daily(code, date 'YYYY-MM-DD', ..., isST)
REF_FIRST, FORWARD_FROM = "20210129", "20261130"                 # 参照记录的最早信号日（逐日 ST 源自 2021 年起才有数据）；第一条前瞻信号日
REF_ARM, FWD_ARM = "in_sample_reference", "forward"
HOLD, MIN_ST_COVER = base.HOLD, 0.90                            # 持有期；前瞻登记时逐日 ST 源覆盖率下限
COST_RATE = base.COST_RATE
CAPITAL, COMM_RATE, COMM_MIN, STAMP = 770000.0, 0.00025, 5.0, 0.0005   # westock 模拟盘实测费率（2026-11-28 由成交记录反推）
KILL_REGISTRY_KEY = "COLD-BASKET-SHADOW-V2-NONST"
PIN_KEYS = ("status", "gates", "checkpoint", "finalized", "judged_signal_dates", "judged_window")


def fail(msg: str) -> None:
    """FAIL-CLOSED: 打印原因并以退出码 2 终止, 不写任何文件。"""
    base.fail(msg)


def tool_sha256() -> str:
    """本文件源码的短哈希, 写进每条记录留痕; 不做强制校验。"""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


TOOL_SHA = tool_sha256()


def st_daily_sets(dates) -> dict:
    """逐日 ST 源: 返回 {'YYYY-MM-DD': {'flagged': {T 日 isST=1 的代码}, 'covered': {T 日有行的代码}}}。
    源库打不开 => fail-closed; 某个日期整表无行 => 该日期不出现在返回值里（调用方决定报错还是跳过）。"""
    if not os.path.exists(ST_DB):
        fail("逐日 ST 源不存在: %s" % ST_DB)
    ds = sorted({pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates})
    con = sqlite3.connect("file:%s?mode=ro" % ST_DB.replace("\\", "/"), uri=True)
    try:
        ph = ",".join("?" * len(ds))
        rows = con.execute("SELECT date, code, isST FROM daily WHERE date IN (%s)" % ph, ds).fetchall()
    finally:
        con.close()
    out = {}
    for d, c, f in rows:
        v = out.setdefault(str(d), {"flagged": set(), "covered": set()})
        v["covered"].add(str(c))
        if f == 1:
            v["flagged"].add(str(c))
    return out


def apply_st_rule(by_date: dict, st_daily: dict, strict_from: pd.Timestamp) -> tuple[dict, dict]:
    """对每个月末的合格行表应用 ST 规则: 剔除 T 日 isST=1 的代码。
    信号日 >= strict_from 的日期(前瞻)用严格模式: T 日在逐日源里没有行(状态未知)的代码一并剔除;
    之前的日期(参照)用宽松模式: 状态未知的按非 ST 保留并计数。
    逐日源整表无数据的日期不出现在返回的表里, 统计里记 missing_source=True。
    返回 (过滤后的表, {信号日: 统计})。"""
    out, stats = {}, {}
    for T, g in by_date.items():
        key = T.strftime("%Y-%m-%d")
        v = st_daily.get(key)
        if not v or not v["covered"]:
            stats[T] = {"st_source_date": key, "missing_source": True}
            continue
        codes = g["code"].astype(str)
        covered = codes.isin(v["covered"])
        st_flag = covered & codes.isin(v["flagged"])
        unknown = ~covered
        strict = bool(T >= strict_from)
        keep = (~unknown if strict else True) & ~st_flag
        stats[T] = {"st_source_date": key, "candidates": int(len(g)), "excluded_isST": int(st_flag.sum()),
                    "unknown": int(unknown.sum()), "unknown_kept_as_nonst": int(unknown.sum()) if not strict else 0,
                    "coverage": float(covered.mean()), "mode": "strict" if strict else "lenient"}
        out[T] = g[keep.to_numpy()]
    return out, stats


def build(df: pd.DataFrame):
    """与第一版同一套成员规则, 只是不使用价格行为 ST 规则; 再逐月应用逐日 ST 源的剔除。"""
    cal, S, by_date = base.build(df, st_abs_ret=-1.0)
    by_date, st_stats = apply_st_rule(by_date, st_daily_sets(list(by_date.keys())), pd.Timestamp(FORWARD_FROM))
    if not by_date:
        fail("应用 ST 规则后没有任何月末合格行")
    return cal, S, by_date, st_stats


def make_record(T: pd.Timestamp, sub: pd.DataFrame, cal: pd.DatetimeIndex, S: dict, arm: str, st_stat: dict) -> dict:
    rec = base.make_record(T, sub, cal, S, arm)
    days = len(cal) - 1 - cal.get_loc(T)                      # 登记时 T 之后已有的交易日数
    rec["base_tool_sha256"] = rec.pop("tool_sha256")
    rec["tool_sha256"] = TOOL_SHA
    rec["days_after_signal_at_registration"] = int(days)
    rec["registered_late"] = bool(days >= HOLD)                # 持有期走完才登记 => 迟登记, 不参与判定
    rec["st_rule"] = st_stat
    return rec


def period_returns(codes, T: pd.Timestamp, cal: pd.DatetimeIndex, S: dict) -> tuple[float, int, int]:
    """入场 = T 后第 1 个交易日开盘; 出场 = T 后第 HOLD 个交易日(市场日历)收盘。
    出场日停牌的成员按停牌前最后一个收盘价估值(与实盘对停牌股的估值方式一致), 计入 suspended。
    返回 (等权平均毛收益 | None, suspended, missing)。成员为空或全部无法定位 => None。missing: 行情库里定位不到的成员数(库被改写/删除)。"""
    pT = cal.get_loc(T)
    pe = pT + HOLD
    tn, en = T.to_datetime64(), cal[pe].to_datetime64()
    rets, suspended, missing = [], 0, 0
    for c in codes:
        s = S.get(c)
        if s is None:
            missing += 1
            continue
        i = int(np.searchsorted(s["d"], tn))
        n = len(s["c"])
        if i >= n or s["d"][i] != tn or i + 1 >= n:
            missing += 1
            continue
        k = int(np.searchsorted(s["d"], en))                   # 出场日或之后的第一行
        if k < n and s["d"][k] == en:
            exit_px = s["c"][k]
        else:
            exit_px = s["c"][k - 1]                             # 出场日停牌: 停牌前最后一个收盘价
            suspended += 1
        rets.append(exit_px / s["o"][i + 1] - 1.0)
    return (float(np.mean(rets)) if rets else None), suspended, missing


def settle(rec: dict, prev: dict | None, cal: pd.DatetimeIndex, S: dict) -> None:
    """按合同结算一条记录。结果只取决于行情, 不取决于运行时点。"""
    T = pd.Timestamp(rec["signal_date"])
    first_forward = rec["arm"] == FWD_ARM and rec["signal_date"] == FORWARD_FROM
    lists = {"primary": rec["basket"]}
    lists.update(rec["arms"])
    lists["universe"] = rec["universe"]
    res = {}
    for k, codes in lists.items():
        g, suspended, missing = period_returns(codes, T, cal, S)
        if missing:
            print("  [WARN] 信号日 %s %s: %d 只成员在结算时于行情库中无法定位(库被改写/删除), 已跳过并计数" % (rec["signal_date"], k, missing), file=sys.stderr)
        if k in ("primary", "universe") and (g is None or not np.isfinite(g)):
            fail("信号日 %s 的 %s 收益无法计算(成员为空或全部无法定位): 数据不可用, 拒绝写入台账" % (rec["signal_date"], k))
        if k == "universe":
            prev_list = prev["universe"] if prev else None
        else:
            prev_list = None if prev is None else (prev["basket"] if k == "primary" else prev["arms"].get(k))
        turn = 1.0 if first_forward else base.turnover(prev_list, codes)
        res[k] = {"n": len(codes), "gross": g, "turnover": turn, "net": None if g is None else g - COST_RATE * turn,
                  "suspended_at_exit": suspended, "missing": missing}
    res["primary"]["excess"] = res["primary"]["net"] - res["universe"]["net"]
    d = res["D_exclude_hottest"]
    d["excess"] = None if d["net"] is None else d["net"] - res["universe"]["net"]
    rec["result"], rec["settled"] = res, True
    rec["settled_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rec["settled_tool_sha256"] = TOOL_SHA


def evaluate(records: list, pre: dict) -> dict:
    """只有前瞻记录里“事前登记”(非迟登记)且已结算的参与判定。
    记录数首次不少于 12 条时出主判(用最早的 12 条), 首次不少于 24 条时出终判(用最早的 24 条);
    判决只在首次到达时计算, 之后由 reconcile_verdicts 复述已落盘的结论。未到主判只返回 running。"""
    fwd = sorted((r for r in records if r["arm"] == FWD_ARM and r.get("settled")), key=lambda r: r["signal_date"])
    pool = [r for r in fwd if not r.get("registered_late")]
    n = len(pool)
    cp = pre["criteria"]["checkpoints"]
    out = {"n_forward_settled": n, "n_forward_settled_registered_late_excluded": len(fwd) - n,
           "n_forward_pending": sum(1 for r in records if r["arm"] == FWD_ARM and not r.get("settled")),
           "status": "running", "checkpoints": cp}
    if n == 0:
        return out
    out.update(base._forward_stats(pool))
    if n < cp["main"]:
        return out
    main = n < cp["final"]
    k = cp["main"] if main else cp["final"]
    judged = pool if len(pool) == k else pool[:k]
    st = out if len(judged) == n else base._forward_stats(judged)
    mean, t, dd, ratio = st["mean_monthly_excess_pp"], st["t"], st["max_excess_drawdown_pct"], st["stress_ratio"]
    g = {"G1_direction": bool(mean > 0), "G2_significance": bool(np.isfinite(t) and t >= (1.5 if main else 1.645)),
         "G3_magnitude": bool(mean >= (0.30 if main else 0.20))}
    g5a = dd >= -15
    g5b = True if ratio is None else ratio <= 1.3
    g["G5_risk"] = {"drawdown_ok": bool(g5a), "stress_ok": bool(g5b), "stress_N/A": ratio is None}
    passed = g["G1_direction"] and g["G2_significance"] and g["G3_magnitude"] and g5a and g5b
    kill = bool(mean <= -0.30 or (np.isfinite(t) and t <= -1.0))
    if main:
        verdict = "PASS_PROVISIONAL" if passed else ("FAIL_KILL" if kill else "INCONCLUSIVE")
    else:
        verdict = "PASS" if passed else ("FAIL_KILL" if kill else "UNPROVEN")
    out.update({"status": verdict, "gates": g, "checkpoint": k, "finalized": not main,
                "judged_signal_dates": [r["signal_date"] for r in judged],
                "judged_window": "最早的 %d 条事前登记的已结算前瞻记录（描述统计覆盖全部 %d 条）" % (k, n)})
    return out


def load_verdicts(pre: dict) -> dict:
    """读判决文件; 里面的预注册编号或指纹与当前预注册不一致 => fail-closed(预注册被重新封存过, 旧判决不能复述)。"""
    if not os.path.exists(VERDICTS):
        return {}
    with open(VERDICTS, encoding="utf-8") as f:
        stored = json.load(f)
    for key, v in stored.items():
        if v.get("prereg_id") != pre["meta"]["id"] or v.get("fingerprint") != pre["fingerprint"]:
            fail("判决文件第 %s 期的预注册编号/指纹(%s/%s)与当前预注册(%s/%s)不一致: 拒绝复述旧判决" % (key, v.get("prereg_id"), v.get("fingerprint"), pre["meta"]["id"], pre["fingerprint"]))
    return stored


def shadow_end(stored: dict) -> dict | None:
    """影子是否已结束: 已落盘 FAIL_KILL, 或终判已落盘。返回 {status, checkpoint, decided_at} 或 None。"""
    if not stored:
        return None
    for key in sorted(stored, key=int):
        v = stored[key]
        if v["evaluation"]["status"] == "FAIL_KILL" or v["evaluation"].get("finalized"):
            return {"status": v["evaluation"]["status"], "checkpoint": v["evaluation"]["checkpoint"], "decided_at": v["decided_at"]}
    return None


def reconcile_verdicts(ev: dict, pre: dict, dry: bool, stored: dict) -> dict:
    """判决落盘: 每个判定点的判决只在首次到达时计算并写入判决文件; 之后每次运行只复述已落盘的判决, 不重算
    (补登记的记录、后结算的记录都不能翻转已落盘的判决)。终判落盘之前, 显示已落盘的主判结论而不是 running。"""
    cp = ev["checkpoints"]
    if cp["main"] >= cp["final"]:
        fail("预注册判定点配置异常: main=%s final=%s" % (cp["main"], cp["final"]))
    stored = dict(stored)
    new_key = None
    if ev["status"] != "running" and str(ev["checkpoint"]) not in stored:
        new_key = str(ev["checkpoint"])
        if dry:
            return ev
        stored[new_key] = {"evaluation": {x: ev[x] for x in PIN_KEYS}, "decided_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                           "prereg_id": pre["meta"]["id"], "fingerprint": pre["fingerprint"]}
        tmp = VERDICTS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(base.json_safe(stored), f, ensure_ascii=False, indent=1, allow_nan=False)
        os.replace(tmp, VERDICTS)
    key = new_key or (str(cp["final"]) if str(cp["final"]) in stored else str(cp["main"]))
    if key not in stored:
        return ev
    out = dict(ev)
    out.update(stored[key]["evaluation"])
    out["verdict_decided_at"] = stored[key]["decided_at"]
    out["verdict_pinned"] = new_key is None
    return out


def fee_drag_estimate(records: list) -> dict | None:
    """按 westock 实测费率估算最低佣金的年化拖累(仅呈现, 不入判): 用最近一条已结算前瞻记录的持股数与换手率。"""
    done = [r for r in records if r["arm"] == FWD_ARM and r.get("settled")]
    if not done:
        return None
    r = max(done, key=lambda x: x["signal_date"])
    n, turn = r["result"]["primary"]["n"], r["result"]["primary"]["turnover"]
    v = CAPITAL / n
    buy = max(COMM_MIN, COMM_RATE * v) / v
    return {"capital": CAPITAL, "signal_date": r["signal_date"], "names": n, "per_name_value": round(v), "turnover": turn,
            "buy_fee_rate": buy, "sell_fee_rate": buy + STAMP, "round_trip_fee_rate": buy + buy + STAMP,
            "annual_drag_pct_est": turn * (2 * buy + STAMP) * 12 * 100}


def _pct(x):
    return None if x is None else x * 100


def write_outputs(records: list, pre: dict, ev: dict, dry: bool, asof: str, db_last: str, new_verdict: bool, ended: dict | None) -> None:
    records.sort(key=lambda r: r["signal_date"])
    ref_ex = [r["result"]["primary"]["excess"] for r in records if r["arm"] == REF_ARM and r.get("settled")]
    fwd = []
    for r in records:
        if r["arm"] != FWD_ARM:
            continue
        item = {"signal_date": r["signal_date"], "settled": bool(r.get("settled")), "n": len(r["basket"]),
                "registered_late": bool(r.get("registered_late")), "days_after_signal_at_registration": r.get("days_after_signal_at_registration"),
                "st_rule": r.get("st_rule")}
        if r.get("settled"):
            item.update({"basket_net_pct": _pct(r["result"]["primary"]["net"]), "universe_net_pct": _pct(r["result"]["universe"]["net"]),
                         "excess_pp": _pct(r["result"]["primary"]["excess"]), "arm_D_excess_pp": _pct(r["result"]["D_exclude_hottest"]["excess"]),
                         "suspended_at_exit": r["result"]["primary"]["suspended_at_exit"],
                         "missing_at_settle_basket": r["result"]["primary"]["missing"], "missing_at_settle_universe": r["result"]["universe"]["missing"]})
        fwd.append(item)
    n_ref = sum(1 for r in records if r["arm"] == REF_ARM)
    n_ref_pending = sum(1 for r in records if r["arm"] == REF_ARM and not r.get("settled"))
    fee = fee_drag_estimate(records)
    summary = {"generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "prereg_id": pre["meta"]["id"], "fingerprint": pre["fingerprint"],
               "tool_sha256": TOOL_SHA, "base_tool_sha256": base.TOOL_SHA, "asof": asof or "(latest)", "db_last_date": db_last,
               "st_source": ST_DB, "n_reference": n_ref, "n_reference_pending": n_ref_pending,
               "reference_mean_monthly_excess_pp": (float(np.mean(ref_ex) * 100) if ref_ex else None), "reference_n_settled": len(ref_ex),
               "n_forward_recorded": len(fwd), "evaluation": ev, "shadow_end": ended, "fee_drag_estimate": fee, "forward_records": fwd}
    print("\n==== 冷门篮子前瞻影子 第二版（剔除真 ST）====")
    print("预注册 %s 指纹 %s | 工具 %s (公共函数 %s) | 行情截至 %s" % (pre["meta"]["id"], pre["fingerprint"], TOOL_SHA, base.TOOL_SHA, db_last))
    print("参照记录 %d 条（永不参与判定；已结算 %d 条，月超额 %s 个点；待结算 %d 条） | 前瞻记录 %d 条（已结算且事前登记 %d，迟登记不计入 %d，待结算 %d）"
          % (n_ref, len(ref_ex), "%+.3f" % (np.mean(ref_ex) * 100) if ref_ex else "N/A", n_ref_pending, len(fwd), ev["n_forward_settled"],
             ev["n_forward_settled_registered_late_excluded"], ev["n_forward_pending"]))
    for r in fwd[-6:]:
        if r["settled"]:
            print("  信号日 %s: 篮子 %+.2f%%  宇宙 %+.2f%%  超额 %+.2f 个点  (%d 只)  [次要臂D 剔除最热十分位 超额 %+.2f 个点]%s"
                  % (r["signal_date"], r["basket_net_pct"], r["universe_net_pct"], r["excess_pp"], r["n"], r["arm_D_excess_pp"],
                     "  [迟登记: 不参与判定]" if r["registered_late"] else ""))
        else:
            print("  信号日 %s: 已登记 %d 只（登记时 T 后已有 %s 个交易日）, 待结算%s"
                  % (r["signal_date"], r["n"], r["days_after_signal_at_registration"], "，迟登记" if r["registered_late"] else ""))
    if ev.get("n_forward_settled"):
        tt = ev.get("t")
        print("前瞻累计（事前登记的已结算记录）: 篮子 %+.2f%%  宇宙 %+.2f%%  月超额 %+.3f 个点 (t=%s)  正月占比 %.0f%%  超额回撤 %.2f%%"
              % (ev["basket_cum_pct"], ev["universe_cum_pct"], ev["mean_monthly_excess_pp"],
                 "N/A" if tt is None or not np.isfinite(tt) else "%.2f" % tt, ev["positive_months_pct"], ev["max_excess_drawdown_pct"]))
    if ev["status"] != "running":
        print("状态: %s (判定点 %s；判决依据 %s)%s" % (ev["status"], ev["checkpoint"], ev["judged_window"],
                                                    "  [已落盘 %s]" % ev["verdict_decided_at"] if ev.get("verdict_decided_at") else ""))
    else:
        print("状态: running")
    if fee:
        print("最低佣金估算(仅呈现, westock 实测费率): %.0f 元本金持 %d 只(每只约 %d 元), 月换手 %.0f%%, 一次买+卖 %.2f%%, 一年约拖累 %.2f 个点"
              % (fee["capital"], fee["names"], fee["per_name_value"], fee["turnover"] * 100, fee["round_trip_fee_rate"] * 100, fee["annual_drag_pct_est"]))
    if ended:
        print("影子已结束（%s，判定点 %s，落盘于 %s）: 不再登记新的前瞻记录, 只结算已登记的并复述判决。%s"
              % (ended["status"], ended["checkpoint"], ended["decided_at"],
                 ("按合同应登记 data/falsified_rules.json 键 %s (人工步骤, 工具不自动改写证伪库)。" % KILL_REGISTRY_KEY) if ended["status"] == "FAIL_KILL" else ""))
    if dry:
        print("(%s: 未写任何文件)" % ("--asof 复核" if asof else "--dry-run"))
        return
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(base.json_safe(base.encode(r)), ensure_ascii=False, allow_nan=False) + "\n")   # 台账每行都是严格 JSON
    os.replace(tmp, LEDGER)
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(base.json_safe(summary), f, ensure_ascii=False, indent=1, allow_nan=False)
    print("已写 %s 与 %s%s" % (LEDGER, SUMMARY, "；判决已落盘 %s" % VERDICTS if new_verdict else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description="“小而冷”等权篮子（剔除真 ST）前瞻影子 第二版（零交易权）")
    ap.add_argument("--backfill-reference", action="store_true", help="另写入 2021-01~2026-10 的参照记录（永不参与判定）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--asof", default="", help="数据截到该日 YYYYMMDD")
    ap.add_argument("--seal", action="store_true", help="打印语义合同指纹后退出")
    args = ap.parse_args()
    if args.seal:
        with open(PREREG, encoding="utf-8") as f:
            print(base.contract_fingerprint(json.load(f)))
        return 0
    t0 = time.time()
    pre = base.load_prereg(PREREG)
    cal, S, by_date, st_stats = build(base.load_rows(args.asof or None))
    db_last = cal[-1].strftime("%Y%m%d")
    mk = cal.year * 100 + cal.month
    me = cal[np.r_[mk[1:] != mk[:-1], True]]
    existing = {}
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = base.decode(json.loads(line))
                    existing[r["signal_date"]] = r
    records = list(existing.values())
    for r in records:                                         # 旧台账没有登记标记的, 按登记时间补推
        if "registered_late" not in r:
            r["registered_late"] = base.late_by_record_time(r, cal)
    stored = load_verdicts(pre)
    ended = shadow_end(stored)
    lo = pd.Timestamp(REF_FIRST) if args.backfill_reference else pd.Timestamp(FORWARD_FROM)   # 参照记录只有带参数时才写入
    new = 0
    for T in me:
        if T < lo or T.strftime("%Y%m%d") in existing:
            continue
        if cal[-1] <= T:
            # 行情库夜间更新: T 之后第一个交易日的行要到 T+1 夜里才有; 逐日 ST 源的 T 日数据 T+1 早间才有。
            # 行情库的最后一天总会被当成“月末”, 只有它确实是当月最后一个工作日时才提示。
            if T == cal[-1] and (T + pd.offsets.BDay(1)).month != T.month:
                print("  [待登记] 信号日 %s 是月末: 行情库还没有该日之后的数据, 现在不能登记 —— 请在 T+2 早上 8:30 之后运行, 并确认输出为“新登记 1 条”" % T.date())
            continue
        arm = FWD_ARM if T >= pd.Timestamp(FORWARD_FROM) else REF_ARM
        if arm == FWD_ARM and ended:
            print("  [不登记] 信号日 %s: 影子已结束(%s), 不再登记新的前瞻记录" % (T.date(), ended["status"]))
            continue
        st_stat = st_stats.get(T)
        if not st_stat or st_stat.get("missing_source"):
            if arm == FWD_ARM:
                fail("信号日 %s 的逐日 ST 源当日无数据(源可能尚未更新, T 日数据 T+1 早间才有): 未登记任何记录, 请更新后重跑" % T.date())
            print("  [不登记] 参照月 %s: 逐日 ST 源当日无数据" % T.date())
            continue
        if arm == FWD_ARM and st_stat["coverage"] < MIN_ST_COVER:                           # 前瞻登记: 逐日 ST 源覆盖率过低 => fail-closed
            fail("信号日 %s 逐日 ST 源对候选宇宙的覆盖率 %.1f%% 低于 %.0f%%: 源可能不完整, 拒绝登记" % (T.date(), st_stat["coverage"] * 100, MIN_ST_COVER * 100))
        rec = make_record(T, by_date[T], cal, S, arm, st_stat)
        records.append(rec)
        existing[rec["signal_date"]] = rec
        new += 1
    dry = args.dry_run or bool(args.asof)                     # --asof 是复核口径, 始终不写文件
    print("[%.0fs] 载入并计算完毕; 月末合格行 %s; 新登记 %d 条; 台账共 %d 条" % (time.time() - t0, format(sum(len(g) for g in by_date.values()), ","), new, len(records)))
    records.sort(key=lambda r: r["signal_date"])
    settled_now = 0
    for k, rec in enumerate(records):
        T = pd.Timestamp(rec["signal_date"])
        if T not in cal:
            print("  [WARN] 信号日 %s 不在当前行情日历内, 跳过结算" % rec["signal_date"], file=sys.stderr)
            continue
        if rec.get("settled") or cal.get_loc(T) + HOLD > len(cal) - 1:
            continue                                           # 已结算, 或第 20 个交易日还没到
        settle(rec, records[k - 1] if k > 0 else None, cal, S)
        settled_now += 1
    print("[%.0fs] 本次结算 %d 条" % (time.time() - t0, settled_now))
    ev = reconcile_verdicts(evaluate(records, pre), pre, dry, stored)
    write_outputs(records, pre, ev, dry, args.asof, db_last, ev.get("verdict_pinned") is False and "verdict_decided_at" in ev, ended)
    return 0


if __name__ == "__main__":
    sys.exit(main())
