#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_daily_picks_20261127.py — 每日候选清单工具(零交易权, 只读输出清单不下单)
================================================================================
四视角合成当日候选(2026-11-27 主人批准"绿柱排雷"为防御性交叉条件后的固化工具):
  ①已验证家族(低波+中高位, H-R6) ②当日小阳加分(H-R7 正式口径)
  ③MACD 绿柱排雷(H-R10 BOUNDARY, 主人批准的防御性交叉; 绿柱死叉股剔除到"排雷区")
  ④历史相似走势个案参考(描述性, 未经验证, 仅标注)
用法: python -I analysis/portrait_daily_picks_20261127.py [--date 20261126]
产物: reports/PORTRAIT_DAILY_PICKS_<date>.md
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\zcodesj")
from stock_name_lookup import get_name

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
TECH = "D:/zcodesj/data/portrait_tech.db"
E_POS = [0.10841424018144608, 0.2836538553237915, 0.5099999904632568, 0.7690762877464294]
E_VOL = [0.015339021570980549, 0.02061324566602707, 0.026528751477599144, 0.034471042454242706]


def macd_state(c):
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    hist = (dif - dea) * 2.0
    return float(dif.iloc[-1]), float(dea.iloc[-1]), float(hist.iloc[-1]), bool(hist.iloc[-1] > 0)


def sim_hist(s, label_hi):
    """该股自身历史相似段后20日中位(z-score 30日欧氏 Top20, 步长5)。"""
    c = s["close"].to_numpy(float)
    if len(c) < 120:
        return None
    ds = s["date"].to_numpy()
    idx = int(np.searchsorted(ds, label_hi, side="right"))
    if idx < 80:
        return None
    qz = (c[idx - 30:idx] - c[idx - 30:idx].mean()) / (c[idx - 30:idx].std() + 1e-12)
    sims = []
    for e in range(29, len(s)):
        if s["date"].iloc[e] > label_hi or (e + 1) % 5 != 0 or e + 20 >= len(c):
            continue
        wc = c[e - 29:e + 1]
        if wc.std() < 1e-12:
            continue
        wz = (wc - wc.mean()) / (wc.std() + 1e-12)
        sims.append((float(np.sqrt(((wz - qz) ** 2).sum())), e))
    if len(sims) < 10:
        return None
    sims.sort()
    fwd = np.array([c[e + 20] / c[e] - 1.0 for _, e in sims[:20]])
    return {"sim_median_pct": round(float(np.median(fwd)) * 100, 1), "sim_win_pct": round(float((fwd > 0).mean()) * 100, 0)}


def main():
    date = None
    if "--date" in sys.argv:
        date = int(sys.argv[sys.argv.index("--date") + 1])
    # 宇宙过滤(宪法: 沪深主板+创业板, 剔除北交所/科创/ST; 北交所=4/8/92开头, 科创=688/689, ST按名称)
    def in_universe(code, name):
        return code[:2] in ("60", "00", "30") and "ST" not in (name or "").upper()
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=120)
    df = pd.read_sql_query("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
                           "WHERE close>0 AND volume>0 AND CAST(date AS INTEGER)>=20220801 ORDER BY code, date", con)
    con.close()
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    g = df.groupby("code", sort=False)
    df["ret1"] = (df["close"] / g["close"].shift(1) - 1.0).fillna(0.0)
    df["vola20"] = df.groupby("code", sort=False)["ret1"].transform(lambda s: s.rolling(20, min_periods=20).std(ddof=0))
    lo = g["close"].transform(lambda s: s.rolling(60, min_periods=60).min())
    hi = g["close"].transform(lambda s: s.rolling(60, min_periods=60).max())
    df["pos60"] = (df["close"] - lo) / (hi - lo)
    df["vr5"] = df["volume"] / g["volume"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    for k in ("vola20", "pos60"):
        df[k] = df[k].astype("float32").astype("float64")
    df["fam"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 3) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 0)
    df["lowgrid"] = (np.digitize(df["pos60"].to_numpy(), E_POS) == 0) & (np.digitize(df["vola20"].to_numpy(), E_VOL) == 1)  # H-R11 PASS 低位低波格
    last = date or int(df["date"].max())
    w = df[df["date"] == last].copy()
    w["name"] = w["code"].map(lambda c: get_name(c) or "")
    w = w[[in_universe(c, n) for c, n in zip(w["code"], w["name"])]]   # 宇宙过滤
    t = sqlite3.connect("file:%s?mode=ro" % TECH.replace("\\", "/"), uri=True, timeout=60)
    tmap = {str(r[0]).zfill(6): (float(r[1]), float(r[2])) for r in
            t.execute("SELECT code, bbi, hist FROM tech_daily WHERE date=?", (last,)).fetchall()}
    t.close()
    fam = w[w["fam"]]
    lowg = w[w["lowgrid"]]
    rng = fam["high"] - fam["low"] + 1e-9
    doji = ((fam["close"] - fam["open"]).abs() / rng < 0.1) & (fam["ret1"].abs() < 0.01)
    fam = fam.assign(yang=~doji & (fam["ret1"] > 0) & (fam["ret1"] < 0.02))   # H-R7 正式口径: 非十字星∧0<ret1<0.02
    rows = []
    for _, r in fam.iterrows():
        s = df[df["code"] == r["code"]].reset_index(drop=True)
        dif, dea, hist, red = macd_state(s["close"].astype(float))
        bbi, _h = tmap.get(r["code"], (float("nan"), 0.0))
        bbi_above = bool(r["close"] > bbi) if np.isfinite(bbi) else None        # 收盘>BBI=多头, <BBI=空头
        ds = sorted(s["date"].to_numpy())
        prior = [d for d in ds if d < last]
        label_hi = prior[-20] if len(prior) >= 20 else (prior[-1] if prior else last)   # 信号日前第20个交易日
        sm = sim_hist(s, label_hi)
        rows.append({"code": r["code"], "name": get_name(r["code"]) or "?", "close": round(float(r["close"]), 2),
                     "pos60": round(float(r["pos60"]), 2), "vola20": round(float(r["vola20"]), 4),
                     "ret1_pct": round(float(r["ret1"]) * 100, 2), "yang": bool(r["yang"]),
                     "macd_red": red, "macd_hist": round(hist, 4),
                     "bbi": round(bbi, 2) if np.isfinite(bbi) else None, "bbi_above": bbi_above,
                     "sim": sm or {"sim_median_pct": None, "sim_win_pct": None}})
    # 低位低波区(H-R11 PASS): 整格呈现(验证结论=全格), 附防御标注; 绿柱标排雷建议
    lowrows = []
    for _, r in lowg.iterrows():
        s = df[df["code"] == r["code"]].reset_index(drop=True)
        dif, dea, hist, red = macd_state(s["close"].astype(float))
        bbi, _h = tmap.get(r["code"], (float("nan"), 0.0))
        bbi_above = bool(r["close"] > bbi) if np.isfinite(bbi) else None
        sm = sim_hist(s, last)
        rng2 = r["high"] - r["low"] + 1e-9
        is_yang = bool(not (((r["close"] - r["open"]) / rng2) ** 2 < 0.01 and abs(r["ret1"]) < 0.01) and 0 < r["ret1"] < 0.02)
        lowrows.append({"code": r["code"], "name": get_name(r["code"]) or "?", "close": round(float(r["close"]), 2),
                        "pos60": round(float(r["pos60"]), 2), "vola20": round(float(r["vola20"]), 4),
                        "ret1_pct": round(float(r["ret1"]) * 100, 2), "yang": is_yang, "macd_red": red,
                        "bbi_above": bbi_above,
                        "sim": sm or {"sim_median_pct": None, "sim_win_pct": None}})
    passed = [r for r in rows if r["yang"] and r["macd_red"] and r["close"] <= 30]
    green = [r for r in rows if not r["macd_red"]]
    out = {"built_at": time.strftime("%F %T"), "signal_date": last,
           "passed": sorted(passed, key=lambda r: -(r["sim"]["sim_median_pct"] or -99)),
           "red_not_yang": [r for r in rows if r["macd_red"] and not r["yang"]],
           "green_rejected": sorted(green, key=lambda r: -r["pos60"]),
           "lowgrid": sorted(lowrows, key=lambda r: -(r["sim"]["sim_median_pct"] or -99))}
    fn = "reports/PORTRAIT_DAILY_PICKS_%d.md" % last
    L = ["# 每日候选清单（信号日 %d，四视角合成）" % last, "",
         "①家族(低波+中高位,H-R6) ②当日小阳(H-R7) ③MACD绿柱排雷(H-R10,主人批准的防御交叉) ④历史相似走势(描述性参考)", "",
         "## 通过全部条件的候选（家族∧小阳∧红柱∧≤30元）", ""]
    if passed:
        L.append("| 股票 | 收盘 | BBI多空 | 位置 | 波动 | 当日 | 相似历史后20日中位/胜率 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in out["passed"]:
            L.append("| %s %s | %.2f | %s | %.2f | %.4f | %+.2f%% | %s |" % (
                r["code"], r["name"], r["close"], "多头" if r["bbi_above"] else ("空头" if r["bbi_above"] is False else "?"),
                r["pos60"], r["vola20"], r["ret1_pct"],
                ("%+.1f%% / %.0f%%" % (r["sim"]["sim_median_pct"], r["sim"]["sim_win_pct"]))
                if r["sim"]["sim_median_pct"] is not None else "不足"))
    else:
        L.append("（今日无全部通过的候选）")
    L += ["", "## 红柱但非小阳（观察区）", ""]
    for r in out["red_not_yang"]:
        L.append("- %s %s 收%.2f 当日%+.2f%%" % (r["code"], r["name"], r["close"], r["ret1_pct"]))
    L += ["", "## 低位低波区（H-R11 预注册 PASS：OOS 超额 t=5.46、触及+10%概率 33.9%=比家族高 12.2pp；整格呈现，绿柱标排雷建议）", ""]
    if out["lowgrid"]:
        L.append("| 股票 | 收盘 | 当日 | MACD | BBI | 相似历史中位/胜率 | 防御标注 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in out["lowgrid"]:
            guard = []
            if not r["macd_red"]:
                guard.append("绿柱-建议排雷")
            if r["close"] > 30:
                guard.append(">30元-铁律只研究")
            sm = r["sim"]
            L.append("| %s %s | %.2f | %+.2f%% | %s | %s | %s | %s |" % (
                r["code"], r["name"], r["close"], r["ret1_pct"],
                "红柱" if r["macd_red"] else "绿柱",
                "多头" if r["bbi_above"] else ("空头" if r["bbi_above"] is False else "?"),
                ("%+.1f%% / %.0f%%" % (sm["sim_median_pct"], sm["sim_win_pct"])) if sm["sim_median_pct"] is not None else "不足",
                "、".join(guard) or "—"))
    else:
        L.append("（今日低位低波格无命中）")
    L += ["", "## 绿柱排雷区（家族命中但 MACD 死叉/绿柱，按主人批准条件剔除）", ""]
    for r in out["green_rejected"]:
        L.append("- %s %s 收%.2f 当日%+.2f%% 位置%.2f" % (r["code"], r["name"], r["close"], r["ret1_pct"], r["pos60"]))
    L += ["", "性质：零交易权清单工具；通过≠推荐买入，下单须走 trade_executor 闸门。"]
    open(fn, "w", encoding="utf-8").write("\n".join(L))
    json.dump(out, open(fn.replace(".md", ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("信号日 %d | 家族 %d | 全部通过 %d | 绿柱排雷 %d | 落 %s" % (
        last, len(fam), len(passed), len(green), fn))
    for r in out["passed"]:
        sm = r["sim"]
        print("  %s %s 收%.2f 当日%+.2f%% | 相似历史 %s" % (
            r["code"], r["name"], r["close"], r["ret1_pct"],
            ("%+.1f%%/%.0f%%胜率" % (sm["sim_median_pct"], sm["sim_win_pct"])) if sm["sim_median_pct"] is not None else "不足"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
