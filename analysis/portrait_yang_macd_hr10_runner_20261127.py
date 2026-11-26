#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_yang_macd_hr10_runner_20261127.py — H-R10 小阳×MACD动能交叉·预注册验证 runner
================================================================================
PREREG: data/PREREG_PORTRAIT_YANG_MACD_HR10_V1_20261127.json (指纹 c45615b8d4a38354 跑前冻结)
设问(主人 2026-11-27 指正方法论): 家族(低波+中高位)内当日小阳(H-R7正式口径)的子集上, 叠加 MACD
动能状态条件(红柱/近3日金叉/零轴上多头/红柱∧DIF>0) 是否显著提高 OOS 收益性与空间; 绿柱反向披露。
流程: qfq 2015年起 -> 家族/小阳/MACD(12/26/9) -> fwd20超额/mfe20/mae20 -> IS(2016-2022)/OOS(2023~
20261022) -> 小阳基线 + 每条件叠加统计 + 锚点校验(不符exit 4) + 聚类bootstrap(seed 20261127) -> verdict。
双跑: argv[1]=='run2' 写 _run2.json, 剔除 run_info 后逐字节一致。零交易权, 只读。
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

PREREG = r"D:\zcodesj\data\PREREG_PORTRAIT_YANG_MACD_HR10_V1_20261127.json"
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT1 = r"D:\zcodesj\reports\HR10_YANG_MACD_RESULT_20261127.json"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]
IS_LO, IS_HI = 20160101, 20221231
OOS_LO = 20230101


def nw_t(x, lag=20):
    x = np.asarray(x, float)
    n = len(x)
    m = x.mean()
    e = x - m
    s = float((e * e).sum() / n)
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * float((e[l:] * e[:-l]).sum() / n)
    return m, m / (max(s, 1e-18) / n) ** 0.5


def cluster_boot(daily, rng, n_iter=1000):
    """日度序列按交易日聚类重采样取均值, 返回 (mean, CI_lo, CI_hi)。"""
    days = sorted(daily.keys())
    vals = np.array([daily[d] for d in days], float)
    boots = []
    for _ in range(n_iter):
        idx = rng.integers(0, len(days), len(days))
        boots.append(vals[idx].mean())
    boots = np.array(boots)
    return float(vals.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def stat(sub, label):
    d = sub.groupby("date")["excess"].mean()
    m, t = nw_t(d.to_numpy())
    return {label + ".n_rows": int(len(sub)), label + ".n_days": int(sub["date"].nunique()),
            label + ".excess_daily_mean": round(float(m) * 100, 4), label + ".nw_t": round(float(t), 4),
            label + ".excess_row_mean": round(float(sub["excess"].mean()) * 100, 4),
            label + ".p_mfe10": round(float(sub["m10"].mean()) * 100, 2),
            label + ".share_pos": round(float((sub["fwd20"] > 0).mean()) * 100, 2),
            label + ".mae20_mean": round(float(sub["mae20"].mean()) * 100, 2)}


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
    df = pd.read_sql_query("SELECT code, date, open, high, low, close FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 "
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
    # MACD 12/26/9 (ewm adjust=False, 柱=(DIF-DEA)*2)
    df["dif"] = g["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean()) - \
                g["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    df["dea"] = df.groupby("code", sort=False)["dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    df["hist"] = (df["dif"] - df["dea"]) * 2.0
    cross = (df["dif"] > df["dea"]) & (df["dif"].shift(1) <= df["dea"].shift(1)) & (df["code"] == df["code"].shift(1))
    df["M1"] = df["hist"] > 0
    # M2 近3日金叉: 当日或前1/前2日发生金叉(带跨股防护)
    df["M2"] = cross | (cross.shift(1, fill_value=False) & (df["code"] == df["code"].shift(1))) | \
               (cross.shift(2, fill_value=False) & (df["code"] == df["code"].shift(2)))
    df["M3"] = (df["dif"] > 0) & (df["dea"] > 0)
    df["M4"] = df["M1"] & (df["dif"] > 0)
    df["M5"] = df["hist"] < 0
    df["fwd20"] = (g["close"].shift(-20) / df["close"] - 1.0).astype("float32")
    mfe = g["high"].transform(lambda s: s.rolling(20, min_periods=20).max()).shift(-20)
    mae = g["low"].transform(lambda s: s.rolling(20, min_periods=20).min()).shift(-20)
    df["mfe20"] = (mfe / df["close"] - 1.0).astype("float32")
    df["mae20"] = (mae / df["close"] - 1.0).astype("float32")
    df["m10"] = (df["mfe20"] >= 0.10).astype("float32")
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    rng = df["high"] - df["low"] + 1e-9
    doji = ((df["close"] - df["open"]).abs() / rng < 0.1) & (df["ret1"].abs() < 0.01)
    df["yang"] = ~doji & (df["ret1"] > 0) & (df["ret1"] < 0.02)
    alldays = sorted(df["date"].unique())
    cutoff = [d for d in alldays if d <= 20261119][-21]
    w = df[(df["date"] >= IS_LO) & (df["date"] <= cutoff) & df["fwd20"].notna()].copy()
    med = w.groupby("date")["fwd20"].transform("median")
    w["excess"] = w["fwd20"] - med
    fam = w[w["fam"]]
    yang = fam[fam["yang"]]
    # 锚点校验
    oos = fam[fam["date"] >= OOS_LO]
    anchor = {
        "family_oos_rows": (len(oos), 207674), "family_p_mfe10": (float(oos["m10"].mean()), 0.226),
        "family_excess_mean": (float(oos["excess"].mean()), 0.02302),
        "family_nw_t": (nw_t(oos.groupby("date")["excess"].mean().to_numpy())[1], 3.8697),
        "yang_oos_rows": (len(yang[yang["date"] >= OOS_LO]), 79396)}
    tol = {"family_oos_rows": 0, "family_p_mfe10": 0.003, "family_excess_mean": 0.0005, "family_nw_t": 0.05, "yang_oos_rows": 0}
    bad = [k for k, (got, want) in anchor.items() if abs(got - want) > tol[k]]
    if bad:
        print("[FAIL-CLOSED] 锚点不符: %s" % {k: anchor[k] for k in bad})
        return 4
    res = {"verdict": None, "prereg_fp": fp, "anchors_ok": True,
           "anchors": {k: {"got": v[0], "anchor": v[1], "ok": True} for k, v in anchor.items()}}
    # 小阳基线与条件统计
    y_IS, y_OOS = yang[yang["date"] <= IS_HI], yang[yang["date"] >= OOS_LO]
    res["yang_baseline_IS"] = stat(y_IS, "IS")
    res["yang_baseline_OOS"] = stat(y_OOS, "OOS")
    bl_ex = y_OOS.groupby("date")["excess"].mean()
    bl_m10 = y_OOS.groupby("date")["m10"].mean()
    rng_r = np.random.default_rng(20261127)
    conds = [("M1_red_hist", "M1"), ("M2_golden_3d", "M2"), ("M3_above_zero", "M3"), ("M4_red_and_above", "M4"),
             ("M5_green_hist", "M5")]
    for cname, col in conds:
        subIS = y_IS[y_IS[col]]
        subOOS = y_OOS[y_OOS[col]]
        st = {"cond": cname, "IS": stat(subIS, "IS"), "OOS": stat(subOOS, "OOS")}
        d_ex = subOOS.groupby("date")["excess"].mean() - bl_ex
        d_m10 = subOOS.groupby("date")["m10"].mean() - bl_m10
        m_ex, lo_ex, hi_ex = cluster_boot(d_ex.dropna().to_dict(), rng_r)
        m_m10, lo_m10, hi_m10 = cluster_boot(d_m10.dropna().to_dict(), rng_r)
        st["diff_excess_daily"] = {"mean": round(m_ex * 100, 3), "ci": [round(lo_ex * 100, 3), round(hi_ex * 100, 3)]}
        st["diff_m10_daily"] = {"mean": round(m_m10 * 100, 3), "ci": [round(lo_m10 * 100, 3), round(hi_m10 * 100, 3)]}
        # G1/G2
        o = st["OOS"]
        g1 = (o["OOS.excess_daily_mean"] >= res["yang_baseline_OOS"]["OOS.excess_daily_mean"] and o["OOS.nw_t"] >= 4.0
              and o["OOS.p_mfe10"] >= 22.5
              and ((m_ex > 0 and lo_ex > 0) or (m_m10 > 0 and lo_m10 > 0)))
        g2 = (st["IS"]["IS.excess_daily_mean"] >= res["yang_baseline_IS"]["IS.excess_daily_mean"]
              and o["OOS.n_rows"] >= 300 and st["IS"]["IS.n_days"] >= 100 and o["OOS.n_days"] >= 100)
        st["G1"] = bool(g1); st["G2"] = bool(g2)
        res["cond_" + cname] = st
    passed = [c for c in ("M1", "M2", "M3", "M4") if res.get("cond_%s" % c.replace("M", "M"), {}).get("G1")]
    # M1-M4 判 verdict
    g1_pass = [n for n, col in conds[:4] if res["cond_%s" % n].get("G1")]
    bound = [n for n, col in conds[:4] if res["cond_%s" % n].get("G2")
             and res["cond_%s" % n]["OOS"]["OOS.excess_daily_mean"] >= res["yang_baseline_OOS"]["OOS.excess_daily_mean"]
             and res["cond_%s" % n]["OOS"]["OOS.nw_t"] >= 3.5 and res["cond_%s" % n]["OOS"]["OOS.p_mfe10"] >= 22.5]
    res["verdict"] = "PASS" if g1_pass else ("BOUNDARY" if bound else "FAIL")
    res["run_info"] = {"built_at": time.strftime("%F %T"), "runtime_sec": round(time.time() - t0, 1),
                       "argv": sys.argv[1:], "numpy": np.__version__, "pandas": pd.__version__}
    out = OUT1 if not (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT1.replace(".json", "_run2.json")
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    body = json.dumps({k: v for k, v in res.items() if k != "run_info"}, ensure_ascii=False, indent=1, sort_keys=True)
    res["run_info"]["body_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("VERDICT: %s | 耗时 %.0fs | 落 %s" % (res["verdict"], time.time() - t0, out))
    print("小阳基线 OOS: 行%d 日度超额%+.3f%% NWt=%.3f m10=%.1f%% | 基线IS: 日度超额%+.3f%%" % (
        res["yang_baseline_OOS"]["OOS.n_rows"], res["yang_baseline_OOS"]["OOS.excess_daily_mean"],
        res["yang_baseline_OOS"]["OOS.nw_t"], res["yang_baseline_OOS"]["OOS.p_mfe10"],
        res["yang_baseline_IS"]["IS.excess_daily_mean"]))
    for cname, col in conds:
        s = res["cond_%s" % cname]
        print("  %s: OOS行%d 日度超额%+.3f%% NWt=%.3f m10=%.1f%% | 超额差%+.3f CI[%+.2f,%+.2f] | m10差%+.3f CI[%+.2f,%+.2f] | G1=%s G2=%s" % (
            cname, s["OOS"]["OOS.n_rows"], s["OOS"]["OOS.excess_daily_mean"], s["OOS"]["OOS.nw_t"], s["OOS"]["OOS.p_mfe10"],
            s["diff_excess_daily"]["mean"], *s["diff_excess_daily"]["ci"], s["diff_m10_daily"]["mean"],
            *s["diff_m10_daily"]["ci"], s["G1"], s["G2"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
