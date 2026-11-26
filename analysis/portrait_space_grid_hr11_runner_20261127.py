#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_space_grid_hr11_runner_20261127.py — H-R11 家族外候选格预注册验证 runner
================================================================================
PREREG: data/PREREG_PORTRAIT_SPACE_GRID_HR11_V1_20261127.json (指纹 c5ffafdb1580b61d 跑前冻结)
两个候选格(低位低波=pb0∧vb1; 创新高低波=pb4∧vb1)的 IS/OOS 超额+空间验证, 与家族基线对照。
锚点: 家族 OOS 4 项 + 两格描述性锚点(来自 reports/PORTRAIT_GRID_SPACE_20261127.json), 不符 exit 4。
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

PREREG = r"D:\zcodesj\data\PREREG_PORTRAIT_SPACE_GRID_HR11_V1_20261127.json"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT1 = r"D:\zcodesj\reports\HR11_GRID_RESULT_20261127.json"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]
IS_LO, IS_HI, OOS_LO = 20160101, 20221231, 20230101


def nw_t(x, lag=20):
    x = np.asarray(x, float)
    n = len(x)
    if n < 30:
        return np.nan, np.nan
    m = x.mean()
    e = x - m
    s = float((e * e).sum() / n)
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def cluster_boot(daily, rng, n_iter=1000):
    days = sorted(daily.keys())
    vals = np.array([daily[d] for d in days], float)
    boots = np.array([vals[rng.integers(0, len(days), len(days))].mean() for _ in range(n_iter)])
    return float(vals.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def stat(sub, label):
    m, t = nw_t(sub.groupby("date")["excess"].mean().to_numpy())
    return {label + ".n_rows": int(len(sub)), label + ".n_days": int(sub["date"].nunique()),
            label + ".excess_daily_mean": round(float(m) * 100, 4), label + ".nw_t": round(float(t), 4),
            label + ".excess_row_mean": round(float(sub["excess"].mean()) * 100, 4),
            label + ".m10_pct": round(float(sub["m10"].mean()) * 100, 2),
            label + ".m20_pct": round(float(sub["m20"].mean()) * 100, 2),
            label + ".share_pos": round(float((sub["fwd20"] > 0).mean()) * 100, 2)}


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
    df = pd.read_sql_query("SELECT code, date, high, low, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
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
    df["fwd20"] = (g["close"].shift(-20) / df["close"] - 1.0).astype("float32")
    mfe = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max()).shift(-20)
    df["mfe20"] = (mfe / df["close"] - 1.0).astype("float32")
    df["m10"] = (df["mfe20"] >= 0.10).astype("float32")
    df["m20"] = (df["mfe20"] >= 0.20).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    pb = np.digitize(df["pos60"].to_numpy(), E_POS)
    vb = np.digitize(df["vola20"].to_numpy(), E_VOL)
    df["pb"] = pb
    df["vb"] = vb
    df["fam"] = (pb == 3) & (vb == 0)
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    w = df[(df["date"] >= IS_LO) & (df["date"] <= cutoff) & df["fwd20"].notna()].copy()
    med = w.groupby("date")["fwd20"].transform("median")
    w["excess"] = w["fwd20"] - med
    fam = w[w["fam"]]
    oos_fam = fam[fam["date"] >= OOS_LO]
    # 锚点: 家族 4 项 + 两格描述性
    a_fam = {"rows": (len(oos_fam), 207674, 0), "excess": (float(oos_fam["excess"].mean()), 0.02302, 0.0005),
             "nw_t": (nw_t(oos_fam.groupby("date")["excess"].mean().to_numpy())[1], 3.8697, 0.05),
             "m10": (float(oos_fam["m10"].mean()), 0.226, 0.003)}
    bad = [k for k, (got, want, tol) in a_fam.items() if abs(got - want) > tol]
    grids = {"G_low_lowvol": (0, 1, {"n": (215910, 100), "excess": (0.0197, 0.0003), "nw_t": (5.46, 0.15), "m10": (33.9, 0.5)}),
             "G_high_lowvol": (4, 1, {"n": (169257, 100), "excess": (0.0241, 0.0003), "nw_t": (2.99, 0.15), "m10": (35.4, 0.5)})}
    res = {"prereg_fp": fp, "verdicts": {}, "anchors_family": {k: {"got": v[0], "anchor": v[1]} for k, v in a_fam.items()}}
    for gname, (pbv, vbv, desc) in grids.items():
        sub_all = w[(w["pb"] == pbv) & (w["vb"] == vbv)]
        s_oos = sub_all[sub_all["date"] >= OOS_LO]
        s_is = sub_all[sub_all["date"] <= IS_HI]
        a_g = {"n": (len(s_oos), desc["n"][0], desc["n"][1]),
               "excess": (float(s_oos["excess"].mean()), desc["excess"][0], desc["excess"][1]),
               "nw_t": (nw_t(s_oos.groupby("date")["excess"].mean().to_numpy())[1], desc["nw_t"][0], desc["nw_t"][1]),
               "m10": (float(s_oos["m10"].mean()) * 100, desc["m10"][0], desc["m10"][1])}
        bad += ["%s.%s" % (gname, k) for k, (got, want, tol) in a_g.items() if abs(got - want) > tol]
        res["anchors_family"]["anchor_%s" % gname] = {k: {"got": v[0], "anchor": v[1]} for k, v in a_g.items()}
        d_m10 = s_oos.groupby("date")["m10"].mean() - oos_fam.groupby("date")["m10"].mean()
        m10m, m10lo, m10hi = cluster_boot(d_m10.dropna().to_dict(), np.random.default_rng(20261127))
        st = {"IS": stat(s_is, "IS"), "OOS": stat(s_oos, "OOS"),
              "m10_diff_vs_family_pp": {"mean": round(m10m * 100, 3), "ci": [round(m10lo * 100, 3), round(m10hi * 100, 3)]}}
        o = st["OOS"]
        g1 = (o["OOS.nw_t"] >= 3.0 and o["OOS.m10_pct"] - 22.6 >= 5.0 and m10lo > 0
              and st["IS"]["IS.nw_t"] >= 3.0)
        bound = (o["OOS.nw_t"] >= 2.5 and st["IS"]["IS.nw_t"] >= 2.5 and
                 (o["OOS.m10_pct"] - 22.6 >= 5.0 or o["OOS.nw_t"] >= 3.0))
        st["G1"] = bool(g1)
        st["verdict"] = "PASS" if g1 else ("BOUNDARY" if bound else "FAIL")
        res["verdicts"][gname] = st["verdict"]
        res["grid_" + gname] = st
    if bad:
        print("[FAIL-CLOSED] 锚点不符: %s" % bad)
        return 4
    res["anchors_ok"] = True
    res["run_info"] = {"built_at": time.strftime("%F %T"), "runtime_sec": round(time.time() - t0, 1), "argv": sys.argv[1:]}
    out = OUT1 if not (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT1.replace(".json", "_run2.json")
    body = json.dumps({k: v for k, v in res.items() if k != "run_info"}, ensure_ascii=False, indent=1, sort_keys=True)
    res["run_info"] = {"built_at": time.strftime("%F %T"), "runtime_sec": round(time.time() - t0, 1), "argv": sys.argv[1:],
                       "body_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest()}
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("VERDICTS: %s | 锚点全过 | 耗时 %.0fs" % (res["verdicts"], time.time() - t0))
    for gname in grids:
        s = res["grid_" + gname]
        print("  %s: IS 超额%+.3f%%/t=%.3f | OOS 超额%+.3f%%/t=%.3f m10=%.1f%% m20=%.1f%% | m10差%+.2fpp CI%s | %s" % (
            gname, s["IS"]["IS.excess_daily_mean"], s["IS"]["IS.nw_t"],
            s["OOS"]["OOS.excess_daily_mean"], s["OOS"]["OOS.nw_t"], s["OOS"]["OOS.m10_pct"], s["OOS"]["OOS.m20_pct"],
            s["m10_diff_vs_family_pp"]["mean"], s["m10_diff_vs_family_pp"]["ci"], s["verdict"]))
    print("落 %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
