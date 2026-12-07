# -*- coding: utf-8 -*-
"""六阶段全市场统计（合同 v1.1 冻结后的待办①，零交易权，只读）。

目的：全市场跑一遍六阶段判定，产出三份证据：
  1) 次新/失真日规模（合同 §三 失真清单的全市场占比）
  2) 阶段天数分布（2016 以来全市场 stock-day 份额，各阶段常见度基线）
  3) 今日全市场六阶段分布（每阶段计数+例证票名，呈现层素材）
同时落盘标签矩阵（npz）供下一步"阶段×前瞻收益"预注册研究复用，避免二次计算。
规则真源=data/six_stage_contract_draft_20261208.md（已冻结 v1.1，指纹在案）。
实现=直接 import analysis/six_stage_rules.py 的状态机函数（单一真源，不复制语义）。
用法: python analysis/six_stage_universe_stats_20261208.py [--limit 40] [--workers 8]
输出: data/six_stage_universe_stats_20261208.json + data/six_stage_labels_20261208.npz
"""
import argparse
import io
import json
import multiprocessing as mp
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, r"D:\zcodesj\analysis")
sys.path.insert(0, r"D:\zcodesj")
import six_stage_rules as SR  # noqa: E402  规则唯一真源

OUT_STATS = r"D:\zcodesj\data\six_stage_universe_stats_20261208.json"
OUT_LABELS = r"D:\zcodesj\data\six_stage_labels_20261208.npz"
MAIN_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"

LABEL_TO_INT = {p: i for i, p in enumerate(SR.PHASES)}
INT_TO_LABEL = {i: p for p, i in LABEL_TO_INT.items()}


def load_universe():
    """00/30/60 段 + 剔除当前 ST。返回 [(code, name)], 全量数, 当前ST数。"""
    con = sqlite3.connect("file:%s?mode=ro" % MAIN_DB, uri=True)
    rows = con.execute("SELECT code, name FROM stock_info").fetchall()
    con.close()
    pairs = []
    for c, n in rows:
        z = str(c).zfill(6)
        if z.startswith(("00", "30", "60")):
            pairs.append((z, str(n)))
    con = sqlite3.connect("file:%s?mode=ro" % ST_DB, uri=True)
    st_now = set(str(r[0]).zfill(6) for r in con.execute(
        "SELECT DISTINCT code FROM st_daily_v2 WHERE is_st=1 AND date=(SELECT MAX(date) FROM st_daily_v2)"
    ))
    con.close()
    out = [(c, n) for c, n in pairs if c not in st_now]
    return out, len(pairs), len(st_now)


def work_one(args):
    code, name = args
    try:
        df = SR.load_bars(code)
        if len(df) < SR.MIN_HIST + 5:
            return {"code": code, "name": name, "short_hist": True, "bars": len(df)}
        f = SR.compute_features(df, {})
        raw, fresh = SR.raw_states(f)
        stable = SR.stable_states(raw)
        labels, event = SR.final_labels(stable, fresh)
        dates = df["date"].astype(str).tolist()
        mask2016 = np.array([d >= "20160101" for d in dates])
        lab = np.asarray(labels, dtype=object)
        dist = {}
        for p in SR.PHASES:
            dist[p] = int((lab[mask2016] == p).sum())
        yizi = int(((df["high"] == df["low"]) & mask2016).sum())
        thr = 19.8 if str(code).startswith(("300", "301", "302")) else 9.8
        zt = int(((df["chg"] >= thr) & (df["close"] >= df["high"] * 0.999) & mask2016).sum())
        dtc = int(((df["chg"] <= -thr) & (df["close"] <= df["low"] * 1.001) & mask2016).sum())
        abn = int(((f["vr_1d"] > SR.VOL_ABNO_1D) & mask2016).sum())
        res = int((f["after_resume120"] & mask2016).sum())
        return {
            "code": code, "name": name,
            "dist": dist, "yizi": yizi, "zt": zt, "dtc": dtc, "abn": abn, "res": res,
            "today_phase": str(labels[-1]),
            "labels": [LABEL_TO_INT[x] for x in labels],
            "dates": dates,
        }
    except Exception as e:  # noqa: BLE001  结构化失败如实上报
        return {"code": code, "name": name, "error": repr(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只跑前N只（冒烟用）")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    t0 = time.time()
    universe, n_all, n_st = load_universe()
    if a.limit > 0:
        universe = universe[: a.limit]
    print("universe=%d (全量%d, 当前ST剔除%d) workers=%d" % (len(universe), n_all, n_st, a.workers))
    sys.stdout.flush()
    with mp.Pool(a.workers) as pool:
        results = []
        for i, r in enumerate(pool.imap_unordered(work_one, universe, chunksize=16)):
            results.append(r)
            if (i + 1) % 200 == 0:
                print("progress %d/%d %.0fs" % (i + 1, len(universe), time.time() - t0))
                sys.stdout.flush()
    ok = [r for r in results if "error" not in r]
    short = [r for r in ok if r.get("short_hist")]
    good = [r for r in ok if not r.get("short_hist")]
    errs = [r for r in results if "error" in r]
    phase_days = {p: 0 for p in SR.PHASES}
    dist_total = {"一字板日": 0, "涨停收盘日": 0, "跌停收盘日": 0, "异常量日": 0, "复牌污染窗口": 0}
    stock_days = 0
    today_counts = {p: 0 for p in SR.PHASES}
    today_examples = {p: [] for p in SR.PHASES}
    all_dates = set()
    for r in good:
        for p, n in r["dist"].items():
            phase_days[p] += n
        stock_days += sum(r["dist"].values())
        for k, j in zip(("一字板日", "涨停收盘日", "跌停收盘日", "异常量日", "复牌污染窗口"),
                        ("yizi", "zt", "dtc", "abn", "res")):
            dist_total[k] += r[j]
        today_counts[r["today_phase"]] += 1
        if len(today_examples[r["today_phase"]]) < 3:
            today_examples[r["today_phase"]].append("%s(%s)" % (r["name"], r["code"]))
        all_dates.update(r["dates"])
    # 标签矩阵组装（pop 前），供下一步阶段×前瞻收益预注册研究复用
    gaxis = sorted(all_dates)
    gpos = {d: i for i, d in enumerate(gaxis)}
    labmat = np.full((len(gaxis), len(good)), -1, dtype=np.int8)
    for j, r in enumerate(good):
        for d, v in zip(r["dates"], r["labels"]):
            labmat[gpos[d], j] = v
    np.savez_compressed(OUT_LABELS, dates=np.array(gaxis), codes=np.array([r["code"] for r in good]), labels=labmat)
    for r in good:
        r.pop("labels")
        r.pop("dates")
    stats = {
        "asof": time.strftime("%Y%m%d %H:%M:%S"),
        "rule_source": "data/six_stage_contract_draft_20261208.md (FROZEN v1.1, fp=54f82d3b...ac778)",
        "universe_non_st": len(universe), "universe_all": n_all, "st_excluded": n_st,
        "analyzed": len(good), "short_hist": len(short), "errors": len(errs),
        "errors_detail": errs[:10],
        "phase_day_share_2016": {p: round(phase_days[p] / max(stock_days, 1) * 100, 2) for p in SR.PHASES},
        "distortion_days_2016": dist_total,
        "stock_days_2016": stock_days,
        "today_counts": today_counts,
        "today_examples": today_examples,
        "runtime_sec": round(time.time() - t0, 1),
    }
    with io.open(OUT_STATS, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False)[:600])
    if errs:
        print("errors=%d -> exit 2" % len(errs))
        return 2
    print("done -> %s" % OUT_STATS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
