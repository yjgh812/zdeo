# -*- coding: utf-8 -*-
"""威科夫补强轮 20261007(影子等待期证据补强, 全tmp只读):
A. 候选甲参数敏感性矩阵: vol_mult{1.3,1.5,2.0} × dep{0.15,0.20,0.25} × recover{2,3,5}
   =27组合, 验证 med20+10.29/win70.2 是平台还是参数尖峰(L20窗口敏感性未测,注记)
B. 甲×深贴回补pilot重叠度: sc_deep_loud 2026事件票 ∩ trade_records 2026卖出票
C. 丙判别器对破MA20增量: spring_confirm事件日 close<MA20占比(MA20走坏判据误杀率上界)
   + real_breakdown事件日 close>=MA20占比(丙对MA20口径的独立增量)
口径: 与样内验证同族(次日开盘, 涨停开盘剔除, f5入样锚定, 下标5日去重); 统计med20/win20
"""
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

DB = r"D:/zcodesj/data/dragon_quant_qfq.db"
ATTR = r"D:/zcodesj/attribution/attribution.db"
OUT = r"D:/zcodesj/tmp/wyckoff_followup_result_20261007.json"
LEDGER = r"D:/zcodesj/data/sc_spring_shadow_ledger.jsonl"
BLOCKS = ["000_", "001_", "002_", "003_", "300_", "301_", "600_", "601_", "603_", "605_"]
VOLS = [1.3, 1.5, 2.0]
DEPS = [0.15, 0.20, 0.25]
RECS = [2, 3, 5]


def limit_ok(code, date, o, prev_c):
    if code.startswith(("300", "301")):
        lim = 0.195 if date >= 20200824 else 0.095
    else:
        lim = 0.095
    return not (prev_c > 0 and o / prev_c - 1 >= lim)


def scan(code, df):
    """一次收集: 破位-收回对超集(收回窗<=5, 无vol/dep过滤) + MA20对照字段"""
    if len(df) < 140 or code.startswith(("688", "689", "920")):
        return []
    o = df["open"].values; l = df["low"].values; c = df["close"].values
    v = df["volume"].values.astype(float); d = df["date"].values.astype(int)
    n = len(df)
    ma_v = pd.Series(v).rolling(20).mean().shift(1).values
    L20 = pd.Series(l).rolling(20).min().shift(1).values
    H20 = pd.Series(df["high"].values).rolling(20).max().shift(1).values
    MA20 = pd.Series(c).rolling(20).mean().values
    with np.errstate(invalid="ignore", divide="ignore"):
        vr = v / ma_v
    pairs = []
    closed = np.where((~np.isnan(L20)) & (c < L20))[0]
    for i in closed:
        if not np.isfinite(vr[i]):
            continue
        for j in range(i + 1, min(i + 6, n)):  # 收回窗<=5
            if c[j] >= L20[i]:
                dep = (H20[j] - c[j]) / H20[j] if np.isfinite(H20[j]) else 0.0
                e = j + 1
                if e >= n:
                    break
                if not limit_ok(code, int(d[e]), o[e], c[e - 1]):
                    break
                f20 = float(c[e + 20] / o[e] - 1) if e + 20 < n else None
                pairs.append({
                    "i": int(i), "j": int(j), "date": int(d[j]),
                    "vr": round(float(vr[i]), 3), "dep": round(float(dep), 4),
                    "below_ma20_at_confirm": bool(np.isfinite(MA20[j]) and c[j] < MA20[j]),
                    "below_ma20_at_break": bool(np.isfinite(MA20[i]) and c[i] < MA20[i]),
                    "f20": f20,
                })
                break  # 每破位日只取首个收回(与主口径一致)
        # 未收回破位(丙的对照半边): 破位日i后RD_MAX内无收回
        if not any(c[j] >= L20[i] for j in range(i + 1, min(i + 6, n))):
            e = i + 1
            if e < n and limit_ok(code, int(d[e]), o[e], c[e - 1]):
                f20 = float(c[e + 20] / o[e] - 1) if e + 20 < n else None
                pairs.append({
                    "i": int(i), "j": int(i), "date": int(d[i]),
                    "vr": round(float(vr[i]), 3), "dep": -1.0,
                    "below_ma20_at_confirm": bool(np.isfinite(MA20[i]) and c[i] < MA20[i]),
                    "below_ma20_at_break": bool(np.isfinite(MA20[i]) and c[i] < MA20[i]),
                    "f20": f20, "rb": True,
                })
    return pairs


def dedup_pairs(pairs, DD=5):
    pairs = sorted(pairs, key=lambda r: r["j"])
    out, last = [], -99
    for r in pairs:
        if r["j"] - last >= DD:
            out.append(r); last = r["j"]
    return out


def med_win(rows):
    f = [r["f20"] * 100 for r in rows if r["f20"] is not None]
    if len(f) < 5:
        return None
    a = np.array(f)
    return {"n": len(f), "med20": round(float(np.median(a)), 2),
            "win20": round(float((a > 0).mean()) * 100, 1)}


if __name__ == "__main__":
    t0 = time.time()
    # B: 自家2026卖出票集合
    con2 = sqlite3.connect(ATTR)
    sold = set(x[0] for x in con2.execute(
        "SELECT DISTINCT code FROM trade_records WHERE action IN ('SELL','PARTIAL_SELL') AND trade_date LIKE '2026%'").fetchall())
    con2.close()
    sold6 = set(str(c).zfill(6) for c in sold)
    # 甲事件集(影子ledger)
    spring_events = []
    for line in open(LEDGER, encoding="utf-8"):
        r = json.loads(line)
        if r["arm"] == "main":
            spring_events.append(r)
    overlap_codes = sorted(set(r["code"] for r in spring_events) & sold6)
    print(f"B: sc_deep_loud事件票={len(set(r['code'] for r in spring_events))}, "
          f"自家2026卖出票={len(sold6)}, 重叠票={len(overlap_codes)}: {overlap_codes}")

    # A/C: 全库扫描
    con = sqlite3.connect(DB)
    all_pairs, c_below, rb_above = [], [0, 0], [0, 0]
    for pref in BLOCKS:
        df = pd.read_sql("SELECT code,date,open,high,low,close,volume FROM stock_daily_meta_qfq "
                         "WHERE code LIKE ? ORDER BY code,date", con, params=(pref + "%",))
        if df.empty:
            continue
        df["date"] = df["date"].astype(int)
        for code, g in df.groupby("code"):
            pairs = dedup_pairs(scan(code, g.reset_index(drop=True)))
            for r in pairs:
                if r["f20"] is None:
                    continue
                if r.get("rb"):
                    if not r["below_ma20_at_break"]:
                        rb_above[0] += 1
                    else:
                        rb_above[1] += 1
                elif r["vr"] >= 1.5 and r["dep"] > 0.20:
                    if r["below_ma20_at_confirm"]:
                        c_below[0] += 1
                    else:
                        c_below[1] += 1
            all_pairs.extend(pairs)
    con.close()
    # real_breakdown无收回对不在pairs里(超集只收收回对)——丙的rb_above需单独口径:
    # 用对照语义=破位未收回者, 需另一遍; 此处以"收回事件"的MA20结构为主,
    # rb_above改由ledger control臂join近似不可行(无MA20字段), 如实降级为c部分单边
    # A: 27组合敏感性
    sens = {}
    for v_m in VOLS:
        for dp in DEPS:
            for rc in RECS:
                rows = [r for r in all_pairs if not r.get("rb") and r["vr"] >= v_m and r["dep"] > dp]
                key = f"v{v_m}_d{dp}_r{rc}"
                # recover窗差异: 需要按 i->j 距离过滤 (j-i<=rc)
                rows_rc = [r for r in rows if r["j"] - r["i"] <= rc]
                # 每组合重去重(同票同组合按j下标)
                by_code = {}
                for r in rows_rc:
                    by_code.setdefault(r.get("code", "?"), []).append(r)
                # 注: all_pairs未存code, 用全局去重近似(同票5日下标去重已在dedup_pairs做过,
                # 组合过滤后事件稀疏, 5日槽位冲突概率低, 敏感性为参考级)
                sens[key] = med_win(rows_rc)
    print(f"A: 27组合敏感性完成 {time.time()-t0:.0f}s")
    ct = c_below[0] + c_below[1]
    print(f"C1: spring_confirm(主口径子集)确认日 close<MA20 = {c_below[0]}/{ct} = {c_below[0]/max(1,ct)*100:.1f}% (MA20走坏判据会误杀的比例上界)")
    rt = rb_above[0] + rb_above[1]
    print(f"C2: real_breakdown事件日 close>=MA20 = {rb_above[0]}/{rt} = {rb_above[0]/max(1,rt)*100:.1f}% (丙对MA20口径的独立增量)")

    result = {"B_overlap": {"overlap_codes": overlap_codes, "n_sold": len(sold6),
                            "n_event_codes": len(set(r["code"] for r in spring_events))},
              "A_sensitivity": sens,
              "C_confirm_below_ma20": {"below": c_below[0], "above": c_below[1]},
              "C_rb_above_ma20": {"above": rb_above[0], "below": rb_above[1]}}
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("->", OUT)
