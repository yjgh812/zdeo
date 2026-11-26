#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_pure_trail_hr13_runner_20261127.py — H-R13 纯追踪止盈预注册验证 runner
================================================================================
PREREG: data/PREREG_PORTRAIT_PURE_TRAIL_HR13_V1_20261127.json (指纹 e5e0d69344191e0e)
纯追踪(触及+10%后峰值回撤5%离场, 未触及持有60日, 无止损) vs hold20 基准, IS+OOS 双窗。
锚点: 探索件 R3_trail10_then5(OOS n=207872/1.188/53.5) + hold20(207674/0.560/48.2)。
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

PREREG = r"D:\zcodesj\data\PREREG_PORTRAIT_PURE_TRAIL_HR13_V1_20261127.json"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT1 = r"D:\zcodesj\reports\HR13_PURE_TRAIL_RESULT_20261127.json"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]
H = 60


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
    raw = {"trail": {"IS": [], "OOS": []}, "hold20": {"IS": [], "OOS": []}, "hold60": {"IS": [], "OOS": []},
           "trail8": {"IS": [], "OOS": []}}
    days_t, days_h = {}, {}
    n_rows, n_short = 0, 0

    def run_trail(path, entry, trail):
        h10_seen = False
        peak = np.nan
        for k in range(len(path)):
            c = path[k]
            if not h10_seen and c >= entry * 1.10:
                h10_seen = True
                peak = c
            elif h10_seen:
                peak = max(peak, c)
                if c <= peak * (1 - trail):
                    return c / entry - 1.0
        return (path[H - 1] if len(path) >= H else path[-1]) / entry - 1.0

    for code, d0 in zip(fam["code"].to_numpy(), fam["date"].to_numpy()):
        arr = closes.get(code)
        i0 = pos_of.get(code, {}).get(int(d0))
        if arr is None or i0 is None or i0 + 11 > len(arr):
            n_short += 1
            continue
        win = "IS" if d0 <= 20221231 else "OOS"
        path = arr[i0 + 1:i0 + 1 + H]
        entry = arr[i0]
        if len(path) < 20:
            n_short += 1
            continue
        n_rows += 1
        rt = run_trail(path, entry, 0.05)
        rt8 = run_trail(path, entry, 0.08)
        rh20 = path[19] / entry - 1.0
        rh60 = (path[H - 1] if len(path) >= H else path[-1]) / entry - 1.0
        raw["trail"][win].append(rt)
        raw["trail8"][win].append(rt8)
        raw["hold20"][win].append(rh20)
        raw["hold60"][win].append(rh60)
        if win == "OOS":
            days_t[d0] = rt
            days_h[d0] = rh20
    # 锚点
    n_oos = len(raw["trail"]["OOS"])
    m_t = float(np.mean(raw["trail"]["OOS"])) * 100
    w_t = float(np.mean(np.array(raw["trail"]["OOS"]) > 0)) * 100
    m_h = float(np.mean(raw["hold20"]["OOS"])) * 100
    w_h = float(np.mean(np.array(raw["hold20"]["OOS"]) > 0)) * 100
    bad = []
    if abs(n_oos - 207872) > 200:
        bad.append("n=%d" % n_oos)
    if abs(m_t - 1.188) > 0.05:
        bad.append("trail_mean=%.3f" % m_t)
    if abs(w_t - 53.5) > 0.5:
        bad.append("trail_win=%.1f" % w_t)
    if abs(m_h - 0.560) > 0.05:
        bad.append("hold20_mean=%.3f" % m_h)
    if abs(w_h - 48.2) > 0.5:
        bad.append("hold20_win=%.1f" % w_h)
    if bad:
        print("[FAIL-CLOSED] 锚点不符: %s" % bad)
        return 4
    res = {"prereg_fp": fp, "n_oos": n_oos, "n_is": len(raw["trail"]["IS"]), "anchors_ok": True,
           "anchors": {"trail_mean": round(m_t, 3), "trail_win": round(w_t, 1),
                       "hold20_mean": round(m_h, 3), "hold20_win": round(w_h, 1)}}
    diff_daily = {d: days_t[d] - days_h[d] for d in days_t if d in days_h}
    dm, dlo, dhi = cluster_boot(diff_daily, np.random.default_rng(20261127))
    c_is = float(np.mean(raw["trail"]["IS"]))
    h_is = float(np.mean(raw["hold20"]["IS"]))
    is_diff = (c_is - h_is) * 100
    oos_t = m_t
    oos_h = m_h
    g1 = (dm > 0 and dlo > 0 and is_diff > 0)
    bound = (dm > 0 and dhi >= 0 and dlo <= 0 and is_diff > 0)
    res["verdict"] = "PASS" if g1 else ("BOUNDARY" if bound else "FAIL")
    res["oos"] = {"trail": round(oos_t, 3), "hold20": round(oos_h, 3),
                  "hold60": round(float(np.mean(raw["hold60"]["OOS"])) * 100, 3),
                  "trail8": round(float(np.mean(raw["trail8"]["OOS"])) * 100, 3),
                  "diff": {"mean": round(dm * 100, 3), "ci": [round(dlo * 100, 3), round(dhi * 100, 3)]}}
    res["is"] = {"trail": round(c_is * 100, 3), "hold20": round(h_is * 100, 3), "diff": round(is_diff, 3)}
    res["run_info"] = {"built_at": time.strftime("%F %T"), "runtime_sec": round(time.time() - t0, 1), "argv": sys.argv[1:]}
    out = OUT1 if not (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT1.replace(".json", "_run2.json")
    body = json.dumps({k: v for k, v in res.items() if k != "run_info"}, ensure_ascii=False, indent=1, sort_keys=True)
    res["run_info"]["body_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("VERDICT: %s | OOS %d 行 / IS %d 行 | 耗时 %.0fs" % (res["verdict"], n_oos, res["n_is"], time.time() - t0))
    print("OOS: 纯追踪 %+.3f%% | hold20 %+.3f%% | hold60 %+.3f%% | 8%%追踪变体 %+.3f%% | 差值 %+.3fpp CI%s" % (
        res["oos"]["trail"], res["oos"]["hold20"], res["oos"]["hold60"], res["oos"]["trail8"],
        res["oos"]["diff"]["mean"], res["oos"]["diff"]["ci"]))
    print("IS: 纯追踪 %+.3f%% | hold20 %+.3f%% | 差值 %+.3fpp" % (res["is"]["trail"], res["is"]["hold20"], res["is"]["diff"]))
    print("落 %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
