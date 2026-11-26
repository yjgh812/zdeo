#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_family_shadow_20261125.py — 画像家族(H-R6 PASS)影子跟踪日更·Stage 1
================================================================================
立项: data/WIRING_PROPOSAL_PORTRAIT_FAMILY_20261125.md (Stage 1 影子跟踪, 主人批准)
家族规则(冻结, 真源=reports/HR6_COMBO_RESULT_20261120.json 规则8 rule_id=627,
         OOS nw_t=3.8697, verdict=PASS):
    pos60 == b3  即 pos60 ∈ [e60=0.51, e80=0.769076)
    vola20 == b0 即 vola20 <  e20=0.015339
每日收盘后: 扫描 qfq 库最新交易日 T → 三层命中(raw/生产宇宙/小阳精化) → 落台账
    data/portrait_family_ledger.jsonl (幂等按 date) → 旧日 fwd20 事后回填 →
    统计 data/portrait_family_shadow_stats.json (加权均值 + NW(20) t)。
边界: 零交易权; 数据只读; 结果不自动接线; 本脚本 + data/ 两产物外不改任何文件。
用法: python -I analysis/portrait_family_shadow_20261125.py [--selftest]
     --selftest = 阈值校验闸实弹测试(篡改常量调用校验函数, 预期 exit 3),
                  不触碰任何写路径与数据库。
"""
from __future__ import annotations

import bisect
import itertools
import json
import os
import sqlite3
import sys
import time
from collections import defaultdict, deque

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, r"D:\zcodesj")
from stock_name_lookup import get_name, get_instrument_type  # noqa: E402

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
UNIV_DB = r"D:\zcodesj\data\universe_portrait_fullseries.db"
HR6_JSON = r"D:\zcodesj\reports\HR6_COMBO_RESULT_20261120.json"
LEDGER = r"D:\zcodesj\data\portrait_family_ledger.jsonl"
STATS = r"D:\zcodesj\data\portrait_family_shadow_stats.json"

# ---- 冻结阈值(真源: reports/HR6_COMBO_RESULT_20261120.json 规则8 pos60==b3 ∧ vola20==b0) ----
# 启动时若该 JSON 存在则重新提取 IS.bucket_edges 比对, 不一致 exit 3 (fail-closed)。
CONST_POS60_LO = 0.51        # IS.bucket_edges.pos60[2]  (b3 下界 e60, 含)
CONST_POS60_HI = 0.769076    # IS.bucket_edges.pos60[3]  (b3 上界 e80, 不含)
CONST_VOLA20_HI = 0.015339   # IS.bucket_edges.vola20[0] (b0 上界 e20, 不含)
RULE_TEXT_FROZEN = "pos60==b3 AND vola20==b0"   # 冻结规则文本(防规则漂移)

MAX_PRICE = 30.0     # >30 元不买不交易只研究(铁律3), 影子跟踪同步过滤
MIN_HIST = 60        # 全历史有效行 >=60 才参与
HOLD = 20            # fwd20 前向窗口
NW_LAG = 20          # Newey-West HAC lag
BATCH_IN = 500       # IN 查询分批大小


def nw_tstat(x, lag=NW_LAG):
    """Newey-West HAC t 值。实现与 analysis/portrait_regime_hr1_runner.py nw_tstat
    逐行一致(只读参考), 对日度均值序列计算。样本 < lag+5 返回 nan。"""
    x = np.asarray(x, float)
    n = len(x)
    if n < lag + 5:
        return float("nan")
    m = float(x.mean())
    e = x - m
    g0 = float((e * e).sum() / n)
    s = g0
    for l in range(1, min(lag, n - 1) + 1):
        gl = float((e[l:] * e[:-l]).sum() / n)
        s += 2.0 * (1.0 - l / (lag + 1.0)) * gl
    se = (max(s, 1e-18) / n) ** 0.5
    return m / se if se > 0 else float("nan")


def _norm_code(c) -> str:
    """代码归一为 6 位字符串(防御 int 型 code, 与 stock_dim 对齐口径一致)。"""
    return c if isinstance(c, str) else str(c).zfill(6)


def _close_to(a, b) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) < 1e-12


def verify_frozen_thresholds(fake=None) -> None:
    """阈值校验闸: HR6 结果 JSON 存在时重新提取 edges 与内置冻结常量比对,
    任一不一致(含规则文本漂移) → 打印 FAIL-CLOSED 并 exit 3。
    fake = 仅 --selftest 使用: 人为篡改的内置常量三元组, 验证不一致路径确实 exit 3。
    JSON 缺失时打印 WARN 放行(使用内置冻结常量, 不伪造校验通过)。"""
    lo, hi, vh = fake if fake is not None else (
        CONST_POS60_LO, CONST_POS60_HI, CONST_VOLA20_HI)
    if not os.path.exists(HR6_JSON):
        print(f"[WARN] HR6 结果文件缺失({HR6_JSON}), 无法复核, 使用内置冻结常量放行")
        return
    with open(HR6_JSON, encoding="utf-8") as f:
        hr6 = json.load(f)
    edges_p = hr6["IS"]["bucket_edges"]["pos60"]    # [e20, e40, e60, e80]
    edges_v = hr6["IS"]["bucket_edges"]["vola20"]
    src = (edges_p[2], edges_p[3], edges_v[0])      # 规则8: b3=[e60,e80), b0=<e20
    reasons = []
    if not (_close_to(src[0], lo) and _close_to(src[1], hi) and _close_to(src[2], vh)):
        reasons.append(f"edges 不一致: 内置(pos60∈[{lo},{hi}), vola20<{vh}) vs 文件{src}")
    rule_txt = hr6.get("verdict_basis", {}).get("best_rule_text")
    if rule_txt is not None and rule_txt != RULE_TEXT_FROZEN:
        reasons.append(f"规则漂移: 文件 best_rule_text={rule_txt!r} ≠ 冻结 {RULE_TEXT_FROZEN!r}")
    if reasons:
        for r in reasons:
            print(f"[FAIL-CLOSED] {r}")
        print("[FAIL-CLOSED] 冻结阈值校验失败 → exit 3 (禁止以漂移口径生产台账)")
        sys.exit(3)
    print(f"阈值校验闸通过: pos60∈[{lo},{hi}) ∧ vola20<{vh} "
          f"← {os.path.basename(HR6_JSON)} 规则8 (rule_id=627)")


def fetch_window(conn: sqlite3.Connection, codes: list, d0: int) -> dict:
    """一次窗口查询(分批 IN): 各成员在 [d0, ...] 的 (date, close) 有效行序列。"""
    win: dict = defaultdict(list)
    for i in range(0, len(codes), BATCH_IN):
        batch = codes[i:i + BATCH_IN]
        q = ("SELECT code, date, close FROM stock_daily_meta_qfq "
             "WHERE date >= ? AND close>0 AND volume>0 AND code IN ("
             + ",".join("?" * len(batch)) + ") ORDER BY code, date")
        for c6, d, c in conn.execute(q, [d0] + batch):
            win[_norm_code(c6)].append((d, c))
    return win


def backfill_fwd(rows: list, conn: sqlite3.Connection, dates_sorted: list) -> int:
    """fwd20 事后回填: 对 fwd_done=false 且 T 距其 date 已有 >=HOLD 个全局有效
    交易日的行, 载入成员在 [date, T] 收盘, 逐成员取 date 之后第 HOLD 个该股自身
    有效交易日收盘算 fwd20 (= c[after20]/c[date当日] - 1, 与 H-R6/HOLD=20 口径
    一致: 信号日为第0根); 不足 HOLD+1 根 → null 计数。返回本次回填行数。"""
    n_done = 0
    for row in rows:
        if row.get("fwd_done"):
            continue
        d0 = row.get("date")
        pos = bisect.bisect_left(dates_sorted, d0)
        if pos >= len(dates_sorted) or dates_sorted[pos] != d0:
            continue  # 防御: 非全局有效日(理论不发生), 不回填不误标
        if pos + HOLD > len(dates_sorted) - 1:
            continue  # 距 date 不足 HOLD 个全局有效交易日
        codes = [m["code"] for m in row.get("members_prod", [])]
        fwd_vals, n_null = [], 0
        if codes:
            win = fetch_window(conn, codes, d0)
            for c6 in codes:
                rr = win.get(c6)
                if not rr or rr[0][0] != d0 or len(rr) < HOLD + 1:
                    n_null += 1  # 当日根缺失/不足 20 根后续有效日 → null
                    continue
                fwd_vals.append(rr[HOLD][1] / rr[0][1] - 1.0)
        row["fwd20_daily_mean"] = round(float(np.mean(fwd_vals)), 6) if fwd_vals else None
        row["fwd_n"] = len(fwd_vals)
        row["fwd_null"] = n_null
        row["fwd_done"] = True
        n_done += 1
    return n_done


def main() -> int:
    t0 = time.time()

    # ---- 0) --selftest: 阈值校验闸实弹测试(篡改值 → 预期 exit 3), 不触碰写路径 ----
    if "--selftest" in sys.argv:
        print("== selftest: 篡改 pos60 上界(+1e-6) 调用校验函数 ==")
        verify_frozen_thresholds(fake=(CONST_POS60_LO, CONST_POS60_HI + 1e-6,
                                       CONST_VOLA20_HI))
        print("[SELFTEST-FAIL] 未触发 exit 3 —— 校验闸失效!")
        return 5
    verify_frozen_thresholds()

    sc = sqlite3.connect(f"file:{QFQ_DB}?mode=ro", uri=True)

    # ---- 1) T 与全局有效交易日表 ----
    T = sc.execute("SELECT MAX(date) FROM stock_daily_meta_qfq "
                   "WHERE close>0 AND volume>0").fetchone()[0]
    dates_sorted = [r[0] for r in sc.execute(
        "SELECT DISTINCT date FROM stock_daily_meta_qfq "
        "WHERE close>0 AND volume>0 ORDER BY date")]
    print(f"T={T} 全局有效交易日 {len(dates_sorted)} 个 {time.time()-t0:.1f}s")

    # ---- 2) 行业映射(stock_dim: code 为整数, zfill(6) 对齐) ----
    ind: dict = {}
    uc = sqlite3.connect(f"file:{UNIV_DB}?mode=ro", uri=True)
    for c, iname in uc.execute("SELECT code, industry_name FROM stock_dim"):
        ind[_norm_code(c)] = iname
    uc.close()

    # ---- 3) 逐股流式扫描(qfq ORDER BY code,date; 每股只保留末 61 根有效收盘) ----
    cur = sc.execute(
        "SELECT code, date, close FROM stock_daily_meta_qfq "
        "WHERE close>0 AND volume>0 ORDER BY code, date")
    n_stk = n_raw = 0
    members = []
    buf: deque = deque(maxlen=MIN_HIST + 1)
    for code_raw, grp in itertools.groupby(cur, key=lambda r: r[0]):
        code = _norm_code(code_raw)
        buf.clear()
        cnt = 0
        for r in grp:
            buf.append(r[2])
            cnt += 1
        n_stk += 1
        if cnt < MIN_HIST:
            continue
        closes = np.asarray(buf, dtype=np.float64)
        c_t = float(closes[-1])
        w = closes[-MIN_HIST:]
        lo60, hi60 = float(w.min()), float(w.max())
        pos60 = (c_t - lo60) / (hi60 - lo60 + 1e-9)
        ret1 = closes[1:] / closes[:-1] - 1.0
        vola20 = float(np.std(ret1[-HOLD:], ddof=0))
        # 层1: 家族命中(冻结阈值)
        if not (CONST_POS60_LO <= pos60 < CONST_POS60_HI and vola20 < CONST_VOLA20_HI):
            continue
        n_raw += 1
        # 层2: 生产宇宙过滤(铁律3: 沪深主板+创业板, 剔除ST/科创/北交所/次新由
        # 有效行数>=60近似承接; >30元剔除)
        if code[:2] not in ("60", "00", "30") or code.startswith("688"):
            continue
        if get_instrument_type(code) != "stock":   # None/指数/债券/基金 → 剔除(品种闸)
            continue
        name = get_name(code)
        if name is None or "ST" in name or "退" in name:
            continue
        if c_t > MAX_PRICE:
            continue
        ret1_t = float(ret1[-1])
        # 层3: 小阳精化(0 < ret1_T < 0.02)
        small_yang = bool(0.0 < ret1_t < 0.02)
        members.append({
            "code": code,
            "name": name,
            "industry": ind.get(code),
            "close": round(c_t, 2),
            "ret1_pct": round(ret1_t * 100.0, 4),
            "pos60": round(pos60, 6),
            "vola20": round(vola20, 6),
            "small_yang": small_yang,
        })
    sc.close()
    members.sort(key=lambda m: m["code"])
    n_prod = len(members)
    n_ref = sum(1 for m in members if m["small_yang"])
    print(f"扫描 {n_stk} 只 {time.time()-t0:.1f}s | hits_raw={n_raw} "
          f"hits_prod={n_prod} hits_refined={n_ref}")

    # ---- 4) 台账: 读入 → 旧日 fwd20 回填 → 幂等 upsert T 行 → 写回 ----
    rows = []
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    sc2 = sqlite3.connect(f"file:{QFQ_DB}?mode=ro", uri=True)
    n_backfilled = backfill_fwd(rows, sc2, dates_sorted)
    sc2.close()

    new_row = {
        "date": T,
        "built_at": time.strftime("%F %T"),
        "hits_raw": n_raw,
        "hits_prod": n_prod,
        "hits_refined": n_ref,
        "members_prod": members,
        "fwd_done": False,
        "fwd20_daily_mean": None,
        "fwd_n": 0,
        "fwd_null": 0,
    }
    out_rows = [r for r in rows if r.get("date") != T] + [new_row]   # 幂等: 剔同 date 旧行
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in out_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, LEDGER)
    print(f"台账 {LEDGER} 共 {len(out_rows)} 行 (本次回填 {n_backfilled} 行) "
          f"{time.time()-t0:.1f}s")

    # ---- 5) 影子统计 ----
    done_rows = [r for r in out_rows if r.get("fwd_done")]
    n_days_done = len(done_rows)
    n_members_total = sum(int(r.get("fwd_n") or 0) for r in done_rows)
    mean_pct = None
    t_stat = None
    if n_days_done and n_members_total:
        weighted = sum(float(r["fwd20_daily_mean"] or 0.0) * int(r["fwd_n"] or 0)
                       for r in done_rows)
        mean_pct = weighted / n_members_total * 100.0
        daily_means = [float(r["fwd20_daily_mean"]) for r in done_rows
                       if r.get("fwd20_daily_mean") is not None]
        tt = nw_tstat(daily_means)
        t_stat = round(float(tt), 4) if np.isfinite(tt) else None
    stats = {
        "asof": T,
        "n_days_done": n_days_done,
        "n_members_total": n_members_total,
        "fwd20_mean_pct": round(mean_pct, 4) if mean_pct is not None else None,
        "nw_t": t_stat,
        "latest_summary": {"date": T, "hits_prod": n_prod, "hits_refined": n_ref},
    }
    with open(STATS, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)

    # ---- 6) 控制台摘要 ----
    print("\n== 影子跟踪日更摘要 ==")
    print(f"T={T} | hits_raw={n_raw} hits_prod={n_prod} hits_refined={n_ref}")
    print(f"fwd20 回填: 本次 {n_backfilled} 行, 累计已回填 {n_days_done} 行, "
          f"成员(非null)累计 {n_members_total}")
    print(f"影子统计: fwd20_mean_pct={stats['fwd20_mean_pct']} nw_t={t_stat} "
          f"(NW(20) 日度聚合, 需 ≥{NW_LAG+5} 日才能出 t)")
    if members:
        print("样例成员(前5, code升序):")
        for m in members[:5]:
            print(f"  {m['code']} {m['name']} [{m['industry']}] close={m['close']} "
                  f"pos60={m['pos60']} vola20={m['vola20']} 小阳={m['small_yang']}")
    print(f"落 {STATS} | 总耗时 {time.time()-t0:.1f}s | 零交易权, 结果不自动接线")
    return 0


if __name__ == "__main__":
    sys.exit(main())
