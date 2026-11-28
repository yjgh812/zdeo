# -*- coding: utf-8 -*-
"""
EXP2 持有期扩展研究（2026-11-28）— 响应主人目标定调：买入后能涨、最好大涨、持有 3-5 天以上。
复用 ev1c_robustness_20261114 的事件检测（日线收盘封住 + 分钟线炸板回封 + 回封前开板价保守口径），
扩展持有期：T+2 开盘（原口径，对照）、T+6 开盘（5日，主人目标口径）、T+21 开盘（20日，长持有观察）。
先锋=当日同行业封板票首封位次<=20% 或独苗（历史代理池=收盘封住票，与观察臂语义近似，声明近似）。
窗口=分钟库覆盖 20260107~20261113；T+21 出口超出日线边界的事件自然缺失（如实声明）。
零交易权零接线。输出 analysis/exp2_horizon_extension_20261128_result.json + stdout。
"""
import json
import os
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

META = "file:" + r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db" + "?mode=ro"
MINDB = "file:" + r"D:\zcodesj\data\minute_archive.db" + "?mode=ro"
FUND = "file:" + r"D:\workbuddyspace\databases\fundamental_data.db" + "?mode=ro"
OUT = r"D:\zcodesj\analysis\exp2_horizon_extension_20261128_result.json"
WIN_START, WIN_END = 20260107, 20261113
FB_MIN_BARS = 60
FEE = 0.0045

t0 = time.time()


def log(m):
    print(f"[{time.time()-t0:7.1f}s] {m}", flush=True)


def load_daily():
    con = sqlite3.connect(META, uri=True, timeout=60)
    df = pd.read_sql(
        "SELECT code,date,open,high,low,close,volume FROM stock_daily_meta WHERE date>=20250901", con)
    con.close()
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["close", "open", "high", "low"])
    df = df[(df["close"] > 0) & (df["open"] > 0)]
    df = df[~df["code"].astype(str).str.startswith(("4", "8", "92", "68"))]
    df["date"] = df["date"].astype(int)
    df = df.sort_values(["code", "date"]).reset_index(drop=True)
    g = df.groupby("code", sort=False)
    df["pc"] = g["close"].shift(1)
    df["o2"] = g["open"].shift(-2)
    df["o6"] = g["open"].shift(-6)
    df["o21"] = g["open"].shift(-21)
    df["o61"] = g["open"].shift(-61)
    df["o101"] = g["open"].shift(-101)
    df["nb"] = g.cumcount()
    df["age_ok"] = df["nb"] >= FB_MIN_BARS
    df["thr"] = np.where(df["code"].str.startswith("30"), 0.198, 0.1)
    df["limit_price"] = np.round(df["pc"] * (1 + df["thr"]), 2)
    df["sealed"] = (df["close"] >= df["limit_price"] - 0.001) & df["pc"].notna()
    return df


def minute_ev(code, day, limit_price, mcon):
    """返回 None 或 dict: EV1C_price(开板价保守口径)/reseal_tmin(分钟)/n_open/first_tmin(首封分钟)。"""
    rows = mcon.execute(
        "SELECT tmin,c FROM bars1 WHERE code=? AND day=? ORDER BY tmin", (code, day)).fetchall()
    if not rows or len(rows) < 100:
        return None
    c = np.array([r[1] for r in rows])
    t = np.array([r[0] for r in rows])
    seal = c >= limit_price - 0.001
    if not seal.any():
        return None
    first_idx = int(np.where(seal)[0][0])
    first_tmin = int(t[first_idx] - 570)
    d = np.diff(seal.astype(int))
    n_open = int((d == -1).sum())
    idx_reseal = np.where(d == 1)[0]
    if n_open < 1 or len(idx_reseal) == 0:
        return {"first_tmin": first_tmin, "n_open": n_open}  # 封板但无炸板回封：仅供先锋池
    last = int(idx_reseal[-1]) + 1
    return {"first_tmin": first_tmin, "n_open": n_open,
            "EV1C_price": float(c[last - 1]), "reseal_tmin": int(t[last] - 570)}


def main():
    df = load_daily()
    win = df[(df["date"] >= WIN_START) & (df["date"] <= WIN_END)]
    dom = win[win["sealed"] & win["age_ok"]].copy()
    log(f"封板域 n={len(dom)}")
    con = sqlite3.connect(FUND, uri=True)
    ind = pd.read_sql("SELECT code, substr(industry,1,instr(industry,'-')-1) AS l1 FROM industry_map_ths", con)
    con.close()
    l1map = dict(zip(ind["code"], ind["l1"]))
    mcon = sqlite3.connect(MINDB, uri=True, timeout=120)
    recs, sealed_pool = [], []
    for i, r in enumerate(dom[["code", "date", "limit_price", "o2", "o6", "o21", "o61", "o101"]].values.tolist()):
        if i % 3000 == 0:
            log(f"进度 {i}/{len(dom)}")
        code, day = str(r[0]), int(r[1])
        ev = minute_ev(code, day, float(r[2]), mcon)
        if ev is None or ev.get("first_tmin") is None:
            continue
        sealed_pool.append({"code": code, "date": day, "l1": l1map.get(code),
                            "first_tmin": ev["first_tmin"]})
        if ev.get("EV1C_price") is None:
            continue
        recs.append({"code": code, "date": day,
                     "o2": float(r[3]), "o6": float(r[4]), "o21": float(r[5]),
                     "o61": float(r[6]), "o101": float(r[7]), **ev})
    mcon.close()
    log(f"封板池(含无回封) {len(sealed_pool)}, 回封事件 {len(recs)}")

    # 先锋：当日同行业封板池内首封位次<=20% 或独苗（历史代理池=收盘封住票）
    pool = pd.DataFrame(sealed_pool)
    pool = pool[pool["l1"].notna() & (pool["first_tmin"] > 0)]
    pool["rank"] = pool.groupby(["date", "l1"])["first_tmin"].rank(method="min")
    pool["cnt"] = pool.groupby(["date", "l1"])["first_tmin"].transform("size")
    pool["pct"] = pool["rank"] / pool["cnt"]
    pool["pioneer"] = (pool["pct"] <= 0.2) | (pool["cnt"] == 1)
    pmap = pool.set_index(["date", "code"])["pioneer"].to_dict()
    ed = pd.DataFrame(recs)
    ed["pioneer"] = [pmap.get((d, c), False) for c, d in zip(ed["code"], ed["date"])]

    # 持有期收益（保守开板价入场，开盘价卖出，单边费）
    for lab, col in [("T2", "o2"), ("T6", "o6"), ("T21", "o21"), ("T60", "o61"), ("T100", "o101")]:
        ed[f"r_{lab}"] = (ed[col] - FEE) / ed["EV1C_price"] - 1

    def stats(sub, col, need=30):
        s = sub.dropna(subset=[col])
        if len(s) < need:
            return None
        return {"n": int(len(s)), "mean": round(float(s[col].mean()) * 100, 3),
                "med": round(float(s[col].median()) * 100, 3),
                "win": round(float((s[col] > 0).mean()) * 100, 1),
                "ge10": round(float((s[col] >= 0.10).mean()) * 100, 1),
                "ge20": round(float((s[col] >= 0.20).mean()) * 100, 1)}

    subsets = {"全部回封": ed, "秒回封<=30分": ed[ed["reseal_tmin"] <= 30],
               "回封<=120分": ed[ed["reseal_tmin"] <= 120],
               "先锋×秒回封": ed[ed["pioneer"] & (ed["reseal_tmin"] <= 30)],
               "先锋×回封<=120分": ed[ed["pioneer"] & (ed["reseal_tmin"] <= 120)]}
    res = {"meta": {"window": f"{WIN_START}~{WIN_END}", "fee": FEE,
                    "entry": "回封前一根分钟收盘价(开板状态,保守可执行)",
                    "exit": "T+2/T+6/T+21/T+60/T+100 开盘（T60/T100 受日线边界自然截断，n 递减为如实口径）",
                    "pioneer_pool_note": "历史代理池=收盘封住票(观察臂=涨停池+炸板池,近似声明)",
                    "generated_at": "2026-11-28"},
           "subsets": {}}
    HORIZONS = ["T2", "T6", "T21", "T60", "T100"]
    for name, sub in subsets.items():
        res["subsets"][name] = {lab: stats(sub, f"r_{lab}") for lab in HORIZONS}
        log(f"{name}: " + "; ".join(
            f"{lab}={stats(sub, f'r_{lab}') and stats(sub, f'r_{lab}')['mean']:+.2f}%({stats(sub, f'r_{lab}') and stats(sub, f'r_{lab}')['n']})"
            for lab in HORIZONS))
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    log(f"结果已写 {OUT}")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
