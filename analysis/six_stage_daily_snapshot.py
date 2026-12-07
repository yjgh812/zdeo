# -*- coding: utf-8 -*-
"""六阶段每日快照（呈现层接线，零交易权，只读）。

合同 v1.1（已冻结）+ 预注册裁决的应用：阶段标签=定位标注证据（非入场信号），
每晚输出三段：①全市场六阶段分布 ②持仓票阶段标签（westock MCP 实时真值）
③自选票阶段标签（watchlist_codes_latest.json，152只）。
挂链=daily_attribution_run.cmd 尾步（22:35 归因链，失败不阻断）。
规则真源=analysis/six_stage_rules.py（单一真源，不复制语义）；
全市场管线=复用 six_stage_universe_stats_20261208（load_universe/work_one）；
持仓真值=复用 stage_holdings_daily.fetch_positions。
输出: reports/six_stage_daily_YYYYMMDD.md + _latest.md + data/six_stage_snapshot_ledger.jsonl
"""
import io
import json
import multiprocessing as mp
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta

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
from stage_holdings_daily import fetch_positions  # imports guarded by __main__

WATCHLIST_JSON = r"D:\zcodesj\data\watchlist_codes_latest.json"
OUT_LEDGER = r"D:\zcodesj\data\six_stage_snapshot_ledger.jsonl"
OUT_DIR = r"D:\zcodesj\reports"
PHASES = ["底部区域", "下跌区域", "顶部回撤阶段", "突破阶段", "上涨阶段", "横盘震荡区域"]

UNLOCK_DB = r"D:\zcodesj\event_calendar.db"
LHB_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
VOL_HEAVY = 1.5  # 派发画像量线（与合同 §2.2 一致）


def volume_grade(vr1d, distorted):
    """合同 v1.2 §七 六级分级（标注口径）。"""
    if distorted:
        return "N/A(失真)"
    if vr1d is None or pd.isna(vr1d):
        return "N/A"
    if vr1d < 0.5:
        return "深度缩量"
    if vr1d < 0.8:
        return "缩量"
    if vr1d < 1.2:
        return "平量"
    if vr1d < 2.5:
        return "温和放量"
    if vr1d < 3.0:
        return "放量"
    return "天量"


def load_event_maps(since="20261015"):
    """解禁/龙虎榜事件地图（code -> [date...]），窗口内一次性装载。"""
    out = {"unlock": {}, "lhb": {}}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % UNLOCK_DB.replace(chr(92), "/"), uri=True)
        for c, d in con.execute("SELECT code, float_date FROM restricted_release_hist_em WHERE float_date>=?", (since,)):
            out["unlock"].setdefault(str(c).zfill(6), []).append(str(d))
        con.close()
    except sqlite3.Error as e:
        print("unlock map N/A: %r" % (e,))
    try:
        con = sqlite3.connect("file:%s?mode=ro" % LHB_DB.replace(chr(92), "/"), uri=True)
        rows = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='lhb_data'").fetchall()
        if rows:
            cols = [d[1] for d in con.execute("PRAGMA table_info(lhb_data)")]
            dcol = "trade_date" if "trade_date" in cols else ("date" if "date" in cols else cols[1])
            for c, d in con.execute("SELECT code, %s FROM lhb_data WHERE %s>=?" % (dcol, dcol), (since,)):
                out["lhb"].setdefault(str(c).zfill(6), []).append(str(d))
        con.close()
    except sqlite3.Error as e:
        print("lhb map N/A: %r" % (e,))
    return out


def event_note(code, bar_date, maps):
    """事件嫌疑标注（合同 §三.6：标注不拦截）。窗口=bar_date前7后2自然日（解禁）/前3后0（龙虎榜）。"""
    tags = []
    if bar_date:
        bd = datetime.strptime(bar_date, "%Y%m%d")
        for d in maps["unlock"].get(code, []):
            try:
                dd = datetime.strptime(d, "%Y%m%d")
            except ValueError:
                continue
            if timedelta(-7) <= dd - bd <= timedelta(days=2):
                tags.append("解禁")
                break
        for d in maps["lhb"].get(code, []):
            try:
                dd = datetime.strptime(d, "%Y%m%d")
            except ValueError:
                continue
            if timedelta(-3) <= dd - bd <= timedelta(days=0):
                tags.append("龙虎榜")
                break
    return "、".join(tags)


def phase_today(code):
    """单票今日阶段+量能注记+前置预警（复用冻结规则，不复制语义）。"""
    df = SR.load_bars(code)
    if len(df) < SR.MIN_HIST + 5:
        return {"code": code, "phase": "暂无阶段", "note": "次新<270td", "grade": "N/A", "warn": "", "vr1d": None, "date": None}
    f = SR.compute_features(df, SR.load_turnover(code))
    raw, fresh = SR.raw_states(f)
    stable = SR.stable_states(raw)
    labels, event = SR.final_labels(stable, fresh)
    i = len(df) - 1
    note = SR.volume_note(str(labels[-1]), df, f, i, i, event, labels)
    warn = pre_warn(str(labels[-1]), df, f)
    return {"code": code, "phase": str(labels[-1]), "note": note, "warn": warn,
            "grade": volume_grade(f["vr_1d"].iloc[-1], bool(f["distorted"].iloc[-1])),
            "vr1d": float(f["vr_1d"].iloc[-1]) if pd.notna(f["vr_1d"].iloc[-1]) else None,
            "date": str(df["date"].iloc[-1])}


def pre_warn(phase, df, f):
    """合同 v1.2 §八 转换前置预警（标注口径，零交易权）。"""
    w = []
    n = len(df)
    if phase == "底部区域" and n >= 25:
        v5 = f["vr_1d"].iloc[-5:]
        mild = int(((v5 >= 1.5) & (v5 <= 2.5)).sum())
        not_new_low = df["close"].iloc[-1] > float(df["close"].rolling(20).min().iloc[-1])
        if mild >= 2 and not_new_low:
            w.append("底部量能试盘前置")
    elif phase == "上涨阶段" and n >= 70:
        near_high = float(f["hi250_dist"].iloc[-1]) <= 0.10
        volma5 = df["volume"].shift(1).rolling(5).mean()
        heavy = (df["volume"] > VOL_HEAVY * volma5) & ((df["chg"] < 0) | (df["chg"].abs() < 1.0))
        new60 = df["close"] > df["close"].shift(1).rolling(60).max()
        no_vol_high = new60 & (f["vr_1d"] < SR.QUIET_VR)
        recent = slice(n - 5, n)
        if near_high and bool(heavy.iloc[recent].any() or no_vol_high.iloc[recent].any()):
            w.append("顶部前置预警")
    return "；".join(w)


def fetch_watchlist():
    """自选票名单（asof 超过 7 天=如实标注陈旧）。返回 (items, asof, stale) 或 (None, None, False)。"""
    try:
        with io.open(WATCHLIST_JSON, encoding="utf-8") as fh:
            d = json.load(fh)
        asof = str(d.get("asof", ""))
        stale = bool(asof) and (time.time() - time.mktime(time.strptime(asof, "%Y%m%d")) > 7 * 86400)
        return list(d.get("items") or []), asof, stale
    except Exception as e:  # noqa: BLE001  结构化不可用
        print("watchlist N/A: %r" % (e,))
        return None, None, False


def run_market():
    """全市场六阶段分布（复用宇宙统计管线，只取聚合数字）。"""
    universe, n_all, n_st = load_universe()
    with mp.Pool(8) as pool:
        results = list(pool.imap_unordered(work_one, universe, chunksize=16))
    ok = [r for r in results if "error" not in r and not r.get("short_hist")]
    errs = [r for r in results if "error" in r]
    counts = {p: 0 for p in PHASES}
    counts["暂无阶段"] = 0
    for r in ok:
        counts[r["today_phase"]] += 1
    short = sum(1 for r in results if r.get("short_hist"))
    return {"analyzed": len(ok), "short_hist": short, "errors": len(errs),
            "counts": counts, "universe_non_st": len(universe)}


def run_group(items):
    """给一组 (code,name) 跑阶段标签，返回行列表。名称冲突时如实标注。"""
    rows = []
    for code, name in items:
        try:
            r = phase_today(code)
            r["name"] = name
            rows.append(r)
        except Exception as e:  # 持续保证单票失败不拖垮整组
            rows.append({"code": code, "name": name, "phase": "ERROR", "note": repr(e)})
    return rows


def run_group_universe_names(items):
    """自选票组（名单自带名称）。"""
    return run_group([(str(it["code"]).zfill(6), it.get("name", "")) for it in items])


def main():
    t0 = time.time()
    mkt = run_market()
    # 持仓（westock MCP 实时真值；失败=结构化 N/A 不造假）
    hold_err = None
    try:
        pos = fetch_positions()
        hold_rows = run_group([(p["code"], p.get("name", "")) for p in pos])
    except Exception as e:  # noqa: BLE001  结构化 N/A
        hold_rows = []
        hold_err = repr(e)
    # 自选
    wl_items, wl_asof, wl_stale = fetch_watchlist()
    wl_rows = run_group_universe_names(wl_items) if wl_items is not None else []
    maps = load_event_maps()
    # 台账
    today = time.strftime("%Y%m%d")
    led = {
        "date": today, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "market": {p: mkt["counts"].get(p, 0) for p in PHASES + ["暂无阶段"]},
        "market_errors": mkt["errors"],
        "holdings": {p: sum(1 for r in hold_rows if r["phase"] == p) for p in PHASES},
        "holdings_total": len(hold_rows), "holdings_err": hold_err,
        "holdings_warn": sum(1 for r in hold_rows if r.get("warn")),
        "watchlist_warn": sum(1 for r in wl_rows if r.get("warn")),
        "watchlist": {p: sum(1 for r in wl_rows if r["phase"] == p) for p in PHASES},
        "watchlist_total": len(wl_rows), "watchlist_asof": wl_asof, "watchlist_stale": wl_stale,
        "runtime_sec": round(time.time() - t0, 1),
    }
    with io.open(OUT_LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(led, ensure_ascii=False) + "\n")
    # 报告
    lines = []
    lines.append("# 六阶段每日快照 " + today)
    lines.append("")
    lines.append("规则=六阶段合同 v1.1（已冻结）；阶段标签=定位标注证据非入场信号（预注册裁决：进入各阶段追买 T+120 全负边际）；呈现层零交易权。")
    lines.append("")
    lines.append("## 一、全市场六阶段分布（非ST %d 只，分析 %d，错误 %d）" % (
        mkt["universe_non_st"], mkt["analyzed"], mkt["errors"]))
    lines.append("")
    lines.append("| 阶段 | 只数 | 占比 |")
    lines.append("|---|---|---|")
    tot = max(sum(mkt["counts"].values()), 1)
    for p in PHASES + ["暂无阶段"]:
        n = mkt["counts"].get(p, 0)
        lines.append("| %s | %d | %.1f%% |" % (p, n, n / tot * 100))
    lines.append("")
    lines.append("## 二、持仓票阶段（%d 只）" % len(hold_rows))
    lines.append("")
    if hold_err:
        lines.append("持仓真值不可用（结构化原因）：%s" % hold_err[:160])
    else:
        lines.append("分布：" + "，".join("%s %d" % (p, led["holdings"][p]) for p in PHASES))
    lines.append("")
    lines.append("| 代码 | 名称 | 今日阶段 | 量能等级 | 前置预警 | 量能注记 | 数据日 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in hold_rows:
        ev = event_note(r["code"], r.get("date"), maps)
        note = r.get("note", "") + ("；事件嫌疑(" + ev + ")" if ev else "")
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r["code"], r.get("name", ""), r["phase"], r.get("grade", ""), r.get("warn", ""),
            note, r.get("date") or "N/A"))
    lines.append("")
    lines.append("## 三、自选票阶段（%d 只，名单asof %s%s）" % (
        len(wl_rows), wl_asof or "N/A", "，已超7天陈旧" if wl_stale else ""))
    lines.append("")
    if wl_items is None:
        lines.append("自选名单不可用（结构化原因）：watchlist_codes_latest.json 缺失或损坏")
    else:
        lines.append("| 代码 | 名称 | 今日阶段 | 量能等级 | 前置预警 | 量能注记 | 数据日 |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in wl_rows:
            ev = event_note(r["code"], r.get("date"), maps)
            note = r.get("note", "") + ("；事件嫌疑(" + ev + ")" if ev else "")
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                r["code"], r.get("name", ""), r["phase"], r.get("grade", ""), r.get("warn", ""),
                note, r.get("date") or "N/A"))
    lines.append("")
    lines.append("数据日=各票qfq最新bar日。名称格式=名(码)；本报告零交易权，不构成买卖建议。")
    content = "\n".join(lines) + "\n"
    with io.open(os.path.join(OUT_DIR, "six_stage_daily_%s.md" % today), "w", encoding="utf-8") as fh:
        fh.write(content)
    with io.open(os.path.join(OUT_DIR, "six_stage_daily_latest.md"), "w", encoding="utf-8") as fh:
        fh.write(content)
    print("六阶段每日快照完成 %.0fs -> reports/six_stage_daily_%s.md" % (time.time() - t0, today))
    return 0


if __name__ == "__main__":
    sys.exit(main())