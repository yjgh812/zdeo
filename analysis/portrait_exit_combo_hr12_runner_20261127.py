#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_exit_combo_hr12_runner_20261127.py — H-R12 退出组合规则预注册验证 runner
================================================================================
PREREG: data/PREREG_PORTRAIT_EXIT_COMBO_HR12_V1_20261127.json (指纹 4c0f610373de0f6e)
组合规则=逐日扫描: -8%止损 → 触及+10%后峰值回撤5%追踪 → 60日到期。对照=固定持有20/60与单止损。
IS(2016-2022)方向确认 + OOS(2023-20261022)主判据 + 聚类bootstrap(seed 20261127)。
锚点: 家族OOS 4项 + 探索件锚点(R3_trail10_then5/SL_stop8_hard, 容差 n±200/mean±0.05pp/win±0.5pp)。
双跑: argv[1]=='run2'。零交易权, 只读。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import time

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PREREG = r"D:\zcodesj\data\PREREG_PORTRAIT_EXIT_COMBO_HR12_V1_20261127.json"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT1 = r"D:\zcodesj\reports\HR12_EXIT_COMBO_RESULT_20261127.json"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]
H = 60


def nw_t(x, lag=20):
    x = np.asarray(x, float)
    n = len(x)
    m = x.mean()
    e = x - m
    s = (e * e).sum() / n
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def cluster_boot(daily, rng, n_iter=1000):
    days = sorted(daily.keys())
    vals = np.array([daily[d] for d in days], float)
    boots = np.array([vals[rng.integers(0, len(days), len(days))].mean() for _ in range(n_iter)])
    return float(vals.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def main():
    t0 = time.time()
    pre = json.load(open(PREREG, encoding="utf-8"))
    fp = hashlib.md5(json.dumps({k: v for k, v in pre.items() if k != "fingerprint"},
                                ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    if fp != pre["fingerprint"]:
        print("[FAIL-CLOSED] PREREG指纹不符: calc=%s claim=%s" % (fp, pre["fingerprint"]))
        return 2
    print("PREREG指纹校验通过: %s" % fp)
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=300)
    df = pd.read_sql_query("SELECT code, date, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
                           "AND CAST(date AS INTEGER)>=20150101 ORDER BY code, date", con)
    con.close()
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    df = df.reset_index(drop=True)
    g = df.groupby("code", sort=False)
    df["ret1"] = (df["close"] / g["close"].shift(1) - 1.0).fillna(0.0)
    df["vola20"] = df.groupby("code", sort=False)["ret1"].transform(lambda s: s.rolling(20, min_periods=20).std(ddof=0))
    lo = g["close"].transform(lambda s: s.rolling(60, min_periods=60).min())
    hi = g["close"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["pos60"] = (df["close"] - lo) / (hi - lo)
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    fam = df[(df["date"] >= 20160101) & (df["date"] <= cutoff) & df["fam"]]
    closes = {c: s.to_numpy(float) for c, s in df.groupby("code", sort=False)["close"]}
    pos_of = {c: {int(d): i for i, d in enumerate(s.to_numpy())} for c, s in df.groupby("code", sort=False)["date"]}
    # 逐行模拟四类退出: combo / hold20 / hold60 / sl8
    days_c, days_h20, days_h60, days_sl = {}, {}, {}, {}
    by_win_c, by_win_h20 = {("IS", 1): [], ("OOS", 1): []}, {("IS", 1): [], ("OOS", 1): []}
    stats = {"combo": {}, "hold20": {}, "hold60": {}, "sl8": {}, "combo8": {}}
    raw = {"combo": {"IS": [], "OOS": []}, "hold20": {"IS": [], "OOS": []}, "hold60": {"IS": [], "OOS": []},
           "sl8": {"IS": [], "OOS": []}, "combo8": {"IS": [], "OOS": []}}
    n_rows, n_short = 0, 0
    for code, d0 in zip(fam["code"].to_numpy(), fam["date"].to_numpy()):
        arr = closes.get(code)
        i0 = pos_of.get(code, {}).get(int(d0))
        if arr is None or i0 is None or i0 + 11 > len(arr):
            n_short += 1
            continue
        win = "IS" if d0 <= 20221231 else "OOS"
        if win == "OOS" and d0 > cutoff:
            continue
        if win == "IS" and d0 > 20221231:
            continue
        path = arr[i0 + 1:i0 + 1 + H]
        entry = arr[i0]
        if len(path) < 20:
            n_short += 1
            continue
        n_rows += 1
        # combo (5% 追踪)
        def run_combo(trail):
            h10_seen = False
            peak10 = np.nan
            for k in range(len(path)):
                c = path[k]
                if c <= entry * 0.92:
                    return c / entry - 1.0, k + 1
                if not h10_seen and c >= entry * 1.10:
                    h10_seen = True
                    peak10 = c
                elif h10_seen:
                    peak10 = max(peak10, c)
                    if c <= peak10 * (1 - trail):
                        return c / entry - 1.0, k + 1
            return path[-1] / entry - 1.0, len(path)
        rc, kc = run_combo(0.05)
        rc8, _ = run_combo(0.08)
        rh20 = path[19] / entry - 1.0
        rh60 = (path[H - 1] if len(path) >= H else path[-1]) / entry - 1.0
        hsl = np.where(path / entry - 1.0 <= -0.08)[0]
        rsl = path[hsl[0]] / entry - 1.0 if len(hsl) else ((path[H - 1] if len(path) >= H else path[-1]) / entry - 1.0)
        for key, val in (("combo", rc), ("combo8", rc8), ("hold20", rh20), ("hold60", rh60), ("sl8", rsl)):
            raw[key][win].append(val)
            days = {"combo": days_c, "hold20": days_h20, "hold60": days_h60, "sl8": days_sl}.get(key)
            if days is not None:
                days.setdefault((win, d0), []).append(val)
    res = {"prereg_fp": fp, "n_rows": n_rows, "skipped_short": n_short}
    # 锚点: 家族 OOS 行数(路径>=20 可算口径, 与探索件 n 容差) + 探索件 R3/SL 锚点
    n_oos = len(raw["combo"]["OOS"])
    if abs(n_oos - 207872) > 200:
        print("[FAIL-CLOSED] 锚点不符: OOS n=%d vs 探索件 207872" % n_oos)
        return 4
    m_h20 = float(np.mean(raw["hold20"]["OOS"])) * 100
    w_h20 = float(np.mean(np.array(raw["hold20"]["OOS"]) > 0)) * 100
    m_sl = float(np.mean(raw["sl8"]["OOS"])) * 100
    w_sl = float(np.mean(np.array(raw["sl8"]["OOS"]) > 0)) * 100
    # 同口径锚点: hold20(右尾件 family.fwd20 mean=0.560/win=48.2) 与 SL(探索件 0.804/38.5); R3 为不同口径(纯追踪无止损), 不作锚点
    if abs(m_h20 - 0.560) > 0.05 or abs(w_h20 - 48.2) > 0.5 or abs(m_sl - 0.804) > 0.05 or abs(w_sl - 38.5) > 0.5:
        print("[FAIL-CLOSED] 锚点不符: hold20 mean=%.3f win=%.1f | sl mean=%.3f win=%.1f" % (m_h20, w_h20, m_sl, w_sl))
        return 4
    res["anchors_ok"] = True
    res["anchors"] = {"oos_n": n_oos, "hold20_mean": round(m_h20, 3), "hold20_win": round(w_h20, 1),
                      "sl_mean": round(m_sl, 3), "sl_win": round(w_sl, 1)}
    rng = np.random.default_rng(20261127)
    # OOS 主判据: combo vs hold20 差值
    diff_daily, c_daily, h_daily = {}, {}, {}
    for (win, d), vals in days_c.items():
        if win == "OOS":
            c_daily[d] = float(np.mean(vals))
    for (win, d), vals in days_h20.items():
        if win == "OOS":
            h_daily[d] = float(np.mean(vals))
    for d in c_daily:
        if d in h_daily:
            diff_daily[d] = c_daily[d] - h_daily[d]
    dm, dlo, dhi = cluster_boot(diff_daily, rng)
    # IS 方向
    c_is = {d: float(np.mean(v)) for (win, d), v in days_c.items() if win == "IS"}
    h_is = {d: float(np.mean(v)) for (win, d), v in days_h20.items() if win == "IS"}
    is_diff = float(np.mean([c_is[d] - h_is[d] for d in c_is if d in h_is]))
    oos_c = float(np.mean(raw["combo"]["OOS"]))
    oos_h20 = float(np.mean(raw["hold20"]["OOS"]))
    oos_h60 = float(np.mean(raw["hold60"]["OOS"]))
    oos_sl = float(np.mean(raw["sl8"]["OOS"]))
    g1 = (dm > 0 and dlo > 0 and is_diff > 0 and oos_c >= 0)
    bound = (dm > 0 and dhi >= 0 and dlo <= 0 and is_diff > 0)
    res["verdict"] = "PASS" if g1 else ("BOUNDARY" if bound else "FAIL")
    res["oos"] = {"combo": round(oos_c * 100, 3), "hold20": round(oos_h20 * 100, 3),
                  "hold60": round(oos_h60 * 100, 3), "sl8": round(oos_sl * 100, 3),
                  "combo8": round(float(np.mean(raw["combo8"]["OOS"])) * 100, 3)}
    res["oos"]["diff_vs_hold20"] = {"mean": round(dm * 100, 3), "ci": [round(dlo * 100, 3), round(dhi * 100, 3)]}
    res["is_diff_vs_hold20_pct"] = round(is_diff * 100, 3)
    res["run_info"] = {"built_at": time.strftime("%F %T"), "runtime_sec": round(time.time() - t0, 1), "argv": sys.argv[1:]}
    out = OUT1 if not (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT1.replace(".json", "_run2.json")
    body = json.dumps({k: v for k, v in res.items() if k != "run_info"}, ensure_ascii=False, indent=1, sort_keys=True)
    res["run_info"]["body_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("VERDICT: %s | OOS行 %d | 耗时 %.0fs" % (res["verdict"], n_oos, time.time() - t0))
    print("OOS: 组合 %+.3f%% | hold20 %+.3f%% | hold60 %+.3f%% | 单止损 %+.3f%% | 8%%追踪变体 %+.3f%%" % (
        res["oos"]["combo"], res["oos"]["hold20"], res["oos"]["hold60"], res["oos"]["sl8"], res["oos"]["combo8"]))
    print("组合-hold20 差值: %+.3fpp CI%s | IS 同一差值: %+.3fpp" % (
        res["oos"]["diff_vs_hold20"]["mean"], res["oos"]["diff_vs_hold20"]["ci"], res["is_diff_vs_hold20_pct"]))
    print("落 %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
