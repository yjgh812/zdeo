#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""market_bottom_scan_daily.py -- 全市场「底部区域成熟」每日扫描（零交易权）。

背景：观察名单（watchlist_tech_monitor）只覆盖材料点名的 17 只；
本脚本按同一 §四 R1 标准**扫描全市场**，让名单外新形成的底部自动浮出。

R1（材料 §四 量化，向量化实现）：
  成熟 = min(近250日) < min(近40日)   ← 250日最低点形成于 40 个交易日前（即已震荡≥2个月未创新低）
  底部区域中 = 成熟 ∧ 现价 < 年线(MA250) ∧ 250日分位 ≤ 0.7
R2 信号 = 近 5 个交易日内出现 上穿年线 + 量≥1.5×20日均 + 站稳3日

排除：ST（当期）、上市 <400 交易日、科创板/北交所（qfq 表不含 688）。
产出：data/market_bottom_scan_latest.json + 漂移台账。每日约 1-2 分钟。
"""
import json
import os
import sqlite3
import sys
import time
import traceback

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
OUT_JSON = r"D:\zcodesj\data\market_bottom_scan_latest.json"
LEDGER = r"D:\zcodesj\data\market_bottom_scan_ledger.jsonl"

R2_VOL_MULT = 1.5


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' "
                    "OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw_amt = pd.read_sql("SELECT date, code, amount FROM stock_daily_raw "
                          "WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' "
                          "OR code LIKE '60%')", con)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()

    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    raw_amt["date"] = raw_amt["date"].astype(str)
    raw_amt["code"] = raw_amt["code"].astype(str).str.zfill(6)
    raw_amt = raw_amt[raw_amt["amount"] > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    dates = sorted(q.date.unique())
    dpos = {d: i for i, d in enumerate(dates)}
    latest = dates[-1]

    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32")
    am = raw_amt.pivot_table(index="date", columns="code", values="amount", aggfunc="last").astype("float32")
    pv = pv.reindex(dates)
    vv = vv.reindex(dates)
    am = am.reindex(index=pv.index, columns=pv.columns)
    log("矩阵 %s" % (pv.shape,))

    ma250 = pv.rolling(250, min_periods=250).mean()
    min40 = pv.rolling(40, min_periods=40).min()
    min250 = pv.rolling(250, min_periods=250).min()
    max250 = pv.rolling(250, min_periods=250).max()
    mature = (min250 < min40) & min40.notna() & min250.notna()
    pos250 = (pv - min250) / (max250 - min250)
    below_ma = pv < ma250
    bottom_now = mature & below_ma & (pos250 <= 0.7) & (pos250.notna())

    # 缩量标记（2026-12-06 预注册采纳：底部成熟∧缩量(ratio≤0.8) 前瞻超额显著优于不缩量，
    # 证据 = bottom_shrink_volume_test_20261206 组内差 r120 +1.96pp t=+4.62）
    am20 = am.rolling(20, min_periods=20).mean()
    am250m = am.rolling(250, min_periods=250).mean()
    amt_ratio = am20 / am250m
    shrink_ok = (amt_ratio <= 0.8) & amt_ratio.notna()

    # R2 信号：上穿年线 + 量能 + 站稳3日（确认在 T+2；只报近 5 个交易日内确认的）
    above = (pv > ma250).where(ma250.notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    volok = vv >= R2_VOL_MULT * vv.rolling(20, min_periods=20).mean()
    stand3 = above.rolling(3, min_periods=3).min() == 1      # T-2..T 连续站稳
    r2_now = cross.shift(2).fillna(False) & volok.shift(2).fillna(False) & stand3
    r2_recent = bool(r2_now.tail(5).any().any())

    T = len(dates) - 1
    cur = pv.iloc[T]
    last40 = pv.iloc[T - 39: T + 1]
    lo250_s = pv.iloc[T - 249: T + 1].min()
    lo40_s = last40.min()
    hi250_s = pv.iloc[T - 249: T + 1].max()
    mature_T = (lo250_s < lo40_s) & lo250_s.notna() & lo40_s.notna()
    pos_T = (cur - lo250_s) / (hi250_s - lo250_s)
    below_T = cur < ma250.iloc[T]
    age_lo = None  # 距低点交易日：向量化复杂，用 min40 比较（<40 则 min40==min250）
    base_ok = mature_T & (pos_T <= 0.7) & below_T

    cand = base_ok[base_ok & cur.notna()]
    codes = list(cand.index)
    # ST 剔除
    codes = [c for c in codes if (c, latest) not in stset
             and "ST" not in str(nmap.get(c, "")).upper()]
    # 上市 <400td 剔除
    valid_counts = pv.notna().sum()
    codes = [c for c in codes if valid_counts.get(c, 0) >= 400]

    rows = []
    for c in codes:
        shrink_flag = bool(shrink_ok.iloc[T][c]) if shrink_ok is not None and c in shrink_ok.columns else None
        _r_val = amt_ratio.iloc[T][c] if c in amt_ratio.columns else None
        rows.append(dict(code=c, name=str(nmap.get(c, "")),
                         现价=round(float(cur[c]), 2),
                         距250日低点=round((float(cur[c]) / float(lo250_s[c]) - 1) * 100, 1),
                         分位250=round(float(pos_T[c]), 2),
                         距年线=round((float(ma250.iloc[T][c]) / float(cur[c]) - 1) * 100, 1),
                         缩量合格=shrink_flag,
                         缩量比=round(float(_r_val), 2) if _r_val is not None and pd.notna(_r_val) else None))
    dfb = pd.DataFrame(rows).sort_values(["缩量合格", "分位250"], ascending=[False, True])
    n_shrink = int(dfb["缩量合格"].fillna(False).sum()) if "缩量合格" in dfb.columns else 0
    log("底部区域成熟（全市场）：%d 只 ｜ 缩量合格 %d 只" % (len(dfb), n_shrink))

    # R2 信号（近5个交易日确认的，全市场）
    sigs = []
    if r2_recent:
        last5 = dates[-5:]
        sig_codes = []
        for d in last5:
            r = r2_now.loc[d]
            sig_codes += list(r[r].index)
        sig_codes = sorted(set(sig_codes))
        for c in sig_codes:
            if c in stset:
                continue
            if "ST" in str(nmap.get(c, "")).upper():
                continue
            g = q[q.code == c].set_index("date")
            clc = g.close.astype(float)
            vlc = g.volume.astype(float)
            m = clc.rolling(250, min_periods=250).mean()
            v20 = vlc.rolling(20, min_periods=20).mean()
            ab = clc > m
            sd = None
            for i in range(max(250, len(ab) - 30), len(ab) - 2):
                if ab.iloc[i] and not ab.iloc[i - 1] and v20.iloc[i] > 0 \
                        and vlc.iloc[i] / v20.iloc[i] >= R2_VOL_MULT \
                        and all(ab.iloc[k] for k in range(i, i + 3)):
                    sd = clc.index[i]
                    break
            if sd:
                sigs.append(dict(code=c, name=str(nmap.get(c, "")), 信号日=sd,
                                 现价=round(float(clc.iloc[-1]), 2)))

    # 漂移
    prev = None
    if os.path.exists(LEDGER):
        try:
            with open(LEDGER, encoding="utf-8") as f:
                lines = [x for x in f if x.strip()]
            if lines:
                prev = json.loads(lines[-1])
        except Exception:
            pass
    prev_set = set(prev.get("bottom_codes") or []) if prev else None
    newly = None
    if prev_set is not None:
        newly = sorted(set(c["code"] for c in rows) - prev_set)

    n_shrink = int(dfb["缩量合格"].fillna(False).sum()) if "缩量合格" in dfb.columns else 0
    status = dict(
        updated=time.strftime("%Y-%m-%d %H:%M"),
        price_date=latest,
        n_bottom=len(dfb),
        n_shrink_ok=n_shrink,
        bottom_codes=[c["code"] for c in rows],
        bottom_sample=dfb.head(40).to_dict("records"),
        bottom_all=dfb.to_dict("records"),
        n_r2_signals=len(sigs),
        r2_signals=sigs,
        newly_bottom=[dict(code=c, name=nmap.get(c, "")) for c in (newly or [])][:30],
    )
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(date=latest, updated=status["updated"], n_bottom=len(dfb),
                                n_r2=len(sigs), bottom_codes=status["bottom_codes"]),
                           ensure_ascii=False) + "\n")

    log("全市场底部成熟 %d 只 ｜ 近5日 R2 信号 %d 只" % (len(dfb), len(sigs)))
    if sigs:
        for x in sigs[:10]:
            log("  ★ %s(%s) %s" % (x["name"], x["code"], x["信号日"]))
    if newly:
        log("  新增成熟：%s" % ", ".join("%s(%s)" % (nmap.get(c, ""), c) for c in newly[:10]))
    log("→ %s" % OUT_JSON)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
