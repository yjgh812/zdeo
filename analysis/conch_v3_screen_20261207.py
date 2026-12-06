# -*- coding: utf-8 -*-
"""海螺式 V3.1 双法全市场扫描 + 历史验证（2026-12-07，研究件零交易权）。

## V3.1 相对 V3.0（同日 bugfix）的关键修正（主人 12-07 令："几千只没有一只符合突破确认，不可能，说明你错了"）
诊断漏斗：近20天放量破顶+非新高166次 → 底部成熟99 → 深跌79 → 箱体17 → 缩量0.8剩1 → 收敛0.75剩0。
病根：V3.0 把"底部埋伏法"的安静条件（缩量≤0.8+波动收敛≤0.75）错套到"突破确认法"上，
等于要求股票"一边安静一边要放量突破"，自相矛盾。
修正：两个方法分开前提——
  - 底部埋伏法：保留缩量+收敛（要安静，还在箱体内）
  - 突破确认法：只要"之前是箱体"（底部成熟+深跌+振幅），不要求突破前缩量/收敛；
    突破日本身就要放量（≥1.5×20日均额）。
确认条件放宽：突破后3~20日收盘价守住箱顶×0.98 + 未过度延伸(≤箱顶×1.15)。

## V3.0 相对 V2.0（2026-12-06）的三处修正
1) 底部埋伏剔除"远古沉睡股"：V2 底部天数只设下限(≥40)不设上限，混入底部形成于
   683/994/693 天前的躺平弱股。V3 加 BASE_AGE_MAX=250：底部须为近一年内形成。
2) 突破确认窗口与深度学习对齐：V2 要求突破后 2~10 日内回踩到位，假确认多。
   V3 改为突破后 3~20 日守住箱顶（深度学习已证"站稳越久跌回率越低"）。
3) 箱体质量标注：窗口内贴近箱顶/箱底天数（真箱体=两侧反复被触碰），只标注不硬剔。

## 已判死边界（继承，不复活）
- 250日新高追入（BOXHIGH-250-BREAKOUT，60日跌回率99.9%）。
- 年线上穿+站稳类追涨（21,987入场实证 T+120 超额 -4.93pp）。

## V3.0 两法（箱体/底部突破口径）
共同前提（底部箱体）：
  - 前期深跌：箱体前 250 日最高收盘 → 箱体最低收盘 ≤ -35%
  - 箱体窗口 120 日，振幅 (箱顶-箱底)/箱底 ≤ 35%
  - 底部成熟：250 日最低点形成于 40~250 个交易日前（不创新低，且为近一年内的底）
  - 缩量：20日均额/250日均额 ≤ 0.8
  - 波动收敛：20日收益标准差/120日 ≤ 0.75

A. 海螺式底部埋伏法（仍在箱体内，未突破）：
   - 箱内位置 5%~65%（箱体下半区，不追高）
   - 现价高于箱底 ≥3%（未破位）
   - 现价 < 箱顶×0.99（还没突破）
   - 现价 < 年线×1.02（底部区域，不在高位）
B. 海螺式突破确认法（突破箱顶 + 守住箱顶确认）：
   - 突破日：收盘 > 前120日箱顶×1.01，成交额 ≥1.5×20日均额
   - 不是250日新高：箱顶 < 前250日最高收盘×0.98（避开已判死追高）
   - 确认：突破后 3~20 日内全程收盘最低 ≥ 箱顶×0.97，期间均额 ≤ 突破日×0.85，
     现价在箱顶 ×0.98~1.08 之间（未追高）

## 输出
  data/conch_v3_screen_{date}.csv      当前双法清单（含行业/概念/热点/结构指标）
  data/conch_v3_validation_{date}.json 历史验证（2016-2026，月度截面）
"""
from __future__ import annotations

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
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
IND_DB = r"D:\zcodesj\data\industry_group_map_snapshot.db"
SECTOR_DB = r"D:\zcodesj\eastmoney_quant\sector\sector_data.db"
ZT_DB = r"D:\zcodesj\data\zt_pool_history.db"
OUT_DIR = r"D:\zcodesj\data"

START = "20140101"          # 2016 验证需 250 日预热
BOX_WIN = 120
MA_WIN = 250
BASE_AGE_MIN = 40
BASE_AGE_MAX = 250          # V3：底部须为近一年内形成（剔除远古沉睡股）
DECLINE_MAX = -0.35
AMP_MAX = 0.35
SHRINK_MAX = 0.80
CONTRACT_MAX = 0.75
POS_LO, POS_HI = 0.05, 0.65
ABOVE_LOW_MIN = 0.03
NEWHIGH_GUARD = 0.98
BO_MARGIN = 0.01
BO_VOL_MULT = 1.5
RETEST_MIN, RETEST_MAX = 3, 20     # V3：确认窗口放宽到突破后20日内
HOLD_TOL = 0.98
HOLD_LOOSE = 0.97           # V3：突破后全程收盘最低守住箱顶×0.97
MAX_EXT = 0.08
PRICE_MAX = 30.0
STOP = 0.92
HORIZONS = (20, 60, 120)


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


CACHE = os.path.join(OUT_DIR, "_conch_v2_cache.npz")


def load_matrices():
    """返回 pv(close qfq), av(amount qfq), cv(change_pct), dates, codes。带当日缓存。"""
    if os.path.exists(CACHE) and time.strftime("%Y%m%d") in time.strftime("%Y%m%d", time.localtime(os.path.getmtime(CACHE))):
        z = np.load(CACHE, allow_pickle=True)
        return (pd.DataFrame(z["pv"], index=z["dates"], columns=z["codes"]),
                pd.DataFrame(z["av"], index=z["dates"], columns=z["codes"]),
                pd.DataFrame(z["cv"], index=z["dates"], columns=z["codes"]),
                list(z["dates"]), list(z["codes"]))
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql(
        "SELECT date, code, close, amount, change_pct FROM stock_daily_meta_qfq "
        "WHERE date>=? AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')",
        con, params=(START,))
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"])
    dates = sorted(q.date.unique())
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").reindex(dates).astype("float32")
    codes = list(pv.columns)
    av = q.pivot_table(index="date", columns="code", values="amount", aggfunc="last").reindex(index=dates, columns=codes).astype("float32")
    cv = q.pivot_table(index="date", columns="code", values="change_pct", aggfunc="last").reindex(index=dates, columns=codes).astype("float32")
    np.savez(CACHE, pv=pv.values, av=av.values, cv=cv.values,
             dates=np.array(dates, dtype=object), codes=np.array(list(pv.columns), dtype=object))
    return pv, av, cv, dates, list(pv.columns)


def compute_features(pv, av):
    """全部只用 t 及以前数据，无前视。"""
    c = pv
    ret = c.pct_change(fill_method=None)
    f = {}
    f["valid250"] = c.notna().rolling(MA_WIN, min_periods=MA_WIN).count() >= MA_WIN
    f["ma250"] = c.rolling(MA_WIN, min_periods=MA_WIN).mean()

    box_lo = c.rolling(BOX_WIN, min_periods=BOX_WIN // 2).min()
    box_hi = c.rolling(BOX_WIN, min_periods=BOX_WIN // 2).max()
    f["box_lo"], f["box_hi"] = box_lo, box_hi
    f["amp"] = (box_hi - box_lo) / box_lo
    f["pos"] = (c - box_lo) / (box_hi - box_lo)

    # 前期高点：箱体窗口之前的 250 日最高收盘（shift BOX_WIN 实现）
    prev_hi = c.rolling(MA_WIN, min_periods=MA_WIN).max().shift(BOX_WIN)
    f["prior_hi"] = prev_hi
    f["decline"] = box_lo / prev_hi - 1

    # 250 日最低点距今交易日：用 rolling min 命中 + 最近一次命中索引
    rm250 = c.rolling(MA_WIN, min_periods=MA_WIN).min()
    is_low = (c <= rm250 * 1.0005) & rm250.notna()
    idx = np.arange(len(c), dtype="int32")[:, None]
    last_hit = np.maximum.accumulate(np.where(is_low.values, idx, -1), axis=0)
    days_since_low = np.where(last_hit >= 0, idx - last_hit, 10 ** 6)
    f["base_age"] = pd.DataFrame(days_since_low, index=c.index, columns=c.columns)

    amt20 = av.rolling(20, min_periods=20).mean()
    amt250 = av.rolling(MA_WIN, min_periods=MA_WIN).mean()
    f["amt20"], f["amt250"] = amt20, amt250
    f["shrink"] = amt20 / amt250.replace(0, np.nan)

    sd20 = ret.rolling(20, min_periods=20).std()
    sd120 = ret.rolling(120, min_periods=60).std()
    f["contract"] = sd20 / sd120.replace(0, np.nan)

    f["max250"] = c.rolling(MA_WIN, min_periods=MA_WIN).max()
    f["box_hi_prev"] = box_hi.shift(1)
    f["max250_prev"] = f["max250"].shift(1)

    # V3 箱体质量标注：窗口内贴近箱顶/箱底的天数（真箱体=两侧反复被触碰）
    f["top_touch"] = (c >= box_hi * 0.95).rolling(BOX_WIN, min_periods=1).sum()
    f["bot_touch"] = (c <= box_lo * 1.05).rolling(BOX_WIN, min_periods=1).sum()
    return f


def base_ok(f, t_mask=None):
    """底部箱体共同前提（逐日矩阵）。V3 加底部天数上界。
    用于【底部埋伏法】：要求股票安静（缩量+波动收敛）。"""
    ok = (
        f["valid250"]
        & (f["base_age"] >= BASE_AGE_MIN)
        & (f["base_age"] <= BASE_AGE_MAX)
        & (f["decline"] <= DECLINE_MAX)
        & (f["amp"] <= AMP_MAX)
        & (f["shrink"] <= SHRINK_MAX)
        & (f["contract"] <= CONTRACT_MAX)
        & f["box_lo"].notna() & f["box_hi"].notna()
    )
    return ok.fillna(False)


def base_box_only(f):
    """【突破确认法】专用前提：只要求"之前是箱体"，不要"安静"。
    修正：V3 把埋伏法的"缩量≤0.8+收敛≤0.75"套到突破法上，
    等于要求股票"一边安静一边要放量突破"，自相矛盾致近20天0只。
    突破本身意味着量能放大、波动起来，故这两条只用于埋伏法。"""
    ok = (
        f["valid250"]
        & (f["base_age"] >= BASE_AGE_MIN)
        & (f["base_age"] <= BASE_AGE_MAX)
        & (f["decline"] <= DECLINE_MAX)
        & (f["amp"] <= AMP_MAX)
        & f["box_lo"].notna() & f["box_hi"].notna()
    )
    return ok.fillna(False)


def ambush_state(pv, f):
    base = base_ok(f)
    c = pv
    amb = (
        base
        & (f["pos"] >= POS_LO) & (f["pos"] <= POS_HI)
        & (c >= f["box_lo"] * (1 + ABOVE_LOW_MIN))
        & (c < f["box_hi"] * 0.99)
        & (c < f["ma250"] * 1.02)
    )
    return amb.fillna(False)


def confirm_events(pv, av, f):
    """V3.1 突破 + 守住确认（逐日矩阵，事件日=确认日）。
    修正：base 改用 base_box_only（只要"之前是箱体"，不要求突破前缩量/收敛）。
    确认条件放宽：突破后 k=3..20 日内，收盘价还站在箱顶×0.98 上方（守住了），
    且未过度延伸（≤箱顶×1.15）。不再要求"全程最低≥0.97 + 缩量0.85"。"""
    base_prev = base_box_only(f).shift(1, fill_value=False)
    c = pv
    box_hi_prev = f["box_hi_prev"]
    amt20_prev = f["amt20"].shift(1)
    bo = (
        base_prev
        & (box_hi_prev.notna()) & (amt20_prev.notna())
        & (c > box_hi_prev * (1 + BO_MARGIN))
        & (av >= BO_VOL_MULT * amt20_prev)
        & (box_hi_prev < f["max250_prev"] * NEWHIGH_GUARD)
        & (c <= box_hi_prev * (1 + MAX_EXT))
    ).fillna(False)

    out = pd.DataFrame(False, index=c.index, columns=c.columns)
    for k in range(RETEST_MIN, RETEST_MAX + 1):
        bo_k = bo.shift(k).fillna(False)
        top_k = box_hi_prev.shift(k)
        # 突破后 k 日：当前收盘价仍站在箱顶上方（守住），且未过度延伸
        held = (c >= top_k * HOLD_TOL)
        not_ext = (c <= top_k * 1.15)
        out |= (bo_k & top_k.notna() & held & not_ext).fillna(False)
    return out, bo


def confirm_strong(pv, av, f, bo):
    """强势横盘确认 B：突破后连续 k+1 日收盘全在箱顶×1.01 上方、量缩、未过度延伸。保留对照。"""
    out = pd.DataFrame(False, index=pv.index, columns=pv.columns)
    for k in range(3, RETEST_MAX + 1):
        bo_k = bo.shift(k).fillna(False).astype(bool)
        top_k = f["box_hi_prev"].shift(k)
        bo_amt = av.shift(k)
        low_since = pv.rolling(k + 1, min_periods=k + 1).min()
        mean_amt = av.rolling(k + 1, min_periods=k + 1).mean()
        ok = (bo_k & top_k.notna()
              & (low_since >= top_k * 1.01)
              & (pv <= top_k * (1 + MAX_EXT))
              & (mean_amt <= bo_amt * 0.8))
        out |= ok.fillna(False)
    return out


def fwd_ret(pv, h):
    """T+h 收盘相对 T 收盘。"""
    return pv.shift(-h) / pv - 1.0


def validate(pv, av, f, amb, conf, dates, codes, conf_b=None):
    """2016-2026 月度截面 + 事件回测。"""
    dpos = {d: i for i, d in enumerate(dates)}
    start_i = dpos.get("20160101")
    if start_i is None:
        start_i = next(i for i, d in enumerate(dates) if d >= "20160101")
    end_i = len(dates) - 1 - max(HORIZONS)
    sample = list(range(start_i, end_i + 1, 20))   # 约每月
    log(f"验证截面 {len(sample)} 个（每20交易日），事件期至 {dates[end_i]}")

    mkt = {}
    for h in HORIZONS:
        fr = fwd_ret(pv, h)
        mkt[h] = fr.mean(axis=1)  # 等权全市场

    # 旧 V1.3 基线（年线+站稳20+量1.5+R1），仅用于同口径对照
    above = (pv > f["ma250"]).where(f["ma250"].notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    v20 = av.rolling(20, min_periods=20).mean()
    volok = av >= 1.5 * v20
    stand20 = above.rolling(20, min_periods=20).min() == 1
    first20 = stand20 & ~stand20.shift(1).fillna(True)
    lo250 = pv.rolling(250, min_periods=250).min()
    hi250 = pv.rolling(250, min_periods=250).max()
    pos250 = (pv - lo250) / (hi250 - lo250)
    r1 = (f["base_age"] >= 40) & (pos250 <= 0.7)
    v13 = (first20 & volok.shift(19).fillna(False) & r1).fillna(False)

    recs = []
    for i in sample:
        d = dates[i]
        a_row = amb.iloc[i].values
        v_row = v13.iloc[i].values
        for name, row in (("AMBUSH", a_row), ("V13", v_row)):
            idxs = np.where(row)[0]
            for j in idxs:
                px = pv.iloc[i, j]
                if not np.isfinite(px) or px <= 0 or px > PRICE_MAX:
                    continue
                rec = dict(date=d, kind=name, code=codes[j])
                for h in HORIZONS:
                    fv = pv.iloc[i + h, j] if i + h < len(dates) else np.nan
                    rec[f"r{h}"] = (fv / px - 1) if np.isfinite(fv) else np.nan
                    rec[f"x{h}"] = rec[f"r{h}"] - mkt[h].iloc[i] if np.isfinite(rec[f"r{h}"]) else np.nan
                j60 = min(i + 60, len(dates) - 1)
                rec["conv60"] = bool(conf.iloc[i + 1:j60 + 1, j].any())
                lo = f["box_lo"].iloc[i, j]
                seg = pv.iloc[i + 1:j60 + 1, j]
                rec["breakdown60"] = bool((seg < lo * 0.95).any()) if np.isfinite(lo) else np.nan
                recs.append(rec)
    df_amb = pd.DataFrame(recs)

    # 突破确认事件（全期）
    ev = []
    cpos = np.where(conf.values)
    for i, j in zip(*cpos):
        if dates[i] < "20160101":
            continue
        px = pv.iloc[i, j]
        if not np.isfinite(px) or px <= 0 or px > PRICE_MAX:
            continue
        rec = dict(date=dates[i], code=codes[j])
        for h in HORIZONS:
            fv = pv.iloc[i + h, j] if i + h < len(dates) else np.nan
            rec[f"r{h}"] = (fv / px - 1) if np.isfinite(fv) else np.nan
            rec[f"x{h}"] = rec[f"r{h}"] - mkt[h].iloc[i] if np.isfinite(rec[f"r{h}"]) else np.nan
        top = f["box_hi_prev"].iloc[i, j]
        seg = pv.iloc[i + 1:min(i + 21, len(dates)), j]
        rec["failback20"] = bool((seg < top * HOLD_TOL).any()) if np.isfinite(top) else np.nan
        seg250 = pv.iloc[i + 1:min(i + 251, len(dates)), j]
        rec["stop250"] = bool((seg250 <= px * STOP).any())
        ev.append(rec)
    df_conf = pd.DataFrame(ev)

    # 强势横盘确认 B
    df_confb = pd.DataFrame()
    if conf_b is not None:
        evb = []
        for i, j in zip(*np.where(conf_b.values)):
            if dates[i] < "20160101":
                continue
            px = pv.iloc[i, j]
            if not np.isfinite(px) or px <= 0 or px > PRICE_MAX:
                continue
            rec = dict(date=dates[i], code=codes[j])
            for h in HORIZONS:
                fv = pv.iloc[i + h, j] if i + h < len(dates) else np.nan
                rec[f"r{h}"] = (fv / px - 1) if np.isfinite(fv) else np.nan
                rec[f"x{h}"] = rec[f"r{h}"] - mkt[h].iloc[i] if np.isfinite(rec[f"r{h}"]) else np.nan
            top = f["box_hi_prev"].iloc[i, j]
            seg = pv.iloc[i + 1:min(i + 21, len(dates)), j]
            rec["failback20"] = bool((seg < top * HOLD_TOL).any()) if np.isfinite(top) else np.nan
            seg250 = pv.iloc[i + 1:min(i + 251, len(dates)), j]
            rec["stop250"] = bool((seg250 <= px * STOP).any())
            evb.append(rec)
        df_confb = pd.DataFrame(evb)

    # 旧 V1.3 突破确认事件（同口径前瞻，仅对照）
    ev13 = []
    for i, j in zip(*np.where(v13.values)):
        if dates[i] < "20160101":
            continue
        px = pv.iloc[i, j]
        if not np.isfinite(px) or px <= 0 or px > PRICE_MAX:
            continue
        rec = dict(date=dates[i], code=codes[j])
        for h in HORIZONS:
            fv = pv.iloc[i + h, j] if i + h < len(dates) else np.nan
            rec[f"r{h}"] = (fv / px - 1) if np.isfinite(fv) else np.nan
            rec[f"x{h}"] = rec[f"r{h}"] - mkt[h].iloc[i] if np.isfinite(rec[f"r{h}"]) else np.nan
        ma = f["ma250"].iloc[i, j]
        seg = pv.iloc[i + 1:min(i + 21, len(dates)), j]
        rec["failback20"] = bool((seg < ma * 0.98).any()) if np.isfinite(ma) else np.nan
        seg250 = pv.iloc[i + 1:min(i + 251, len(dates)), j]
        rec["stop250"] = bool((seg250 <= px * STOP).any())
        ev13.append(rec)
    df_v13c = pd.DataFrame(ev13)

    def summ(df, kind):
        out = {"kind": kind, "n": int(len(df)), "n_dates": int(df.date.nunique()) if len(df) else 0}
        if len(df) == 0:
            return out
        for h in HORIZONS:
            g = df.groupby("date")[f"x{h}"].mean().dropna()
            v = df[f"x{h}"].dropna()
            out[f"x{h}_mean_pp"] = round(float(v.mean() * 100), 2) if len(v) else None
            out[f"x{h}_median_pp"] = round(float(v.median() * 100), 2) if len(v) else None
            out[f"x{h}_win_pct"] = round(float((v > 0).mean() * 100), 1) if len(v) else None
            if len(g) > 2 and g.std() > 0:
                out[f"x{h}_t"] = round(float(g.mean() / (g.std() / np.sqrt(len(g)))), 2)
            out[f"r{h}_mean_pct"] = round(float(df[f"r{h}"].dropna().mean() * 100), 2)
        if "conv60" in df:
            out["conv60_pct"] = round(float(df.conv60.mean() * 100), 1)
            out["breakdown60_pct"] = round(float(df.breakdown60.mean() * 100), 1)
        if "failback20" in df:
            out["failback20_pct"] = round(float(df.failback20.mean() * 100), 1)
            out["stop250_pct"] = round(float(df.stop250.mean() * 100), 1)
        return out

    res = [summ(df_amb[df_amb.kind == "AMBUSH"], "AMBUSH_V3"),
           summ(df_amb[df_amb.kind == "V13"], "V13_AMBUSH_BASELINE"),
           summ(df_conf, "CONFIRM_V3_HOLD"),
           summ(df_confb, "CONFIRM_V3_STRONG") if len(df_confb) else {"kind": "CONFIRM_V3_STRONG", "n": 0},
           summ(df_v13c, "V13_CONFIRM_BASELINE")]

    def by_year(df):
        if df.empty:
            return {}
        d = df.copy()
        d["year"] = d.date.str[:4]
        return {y: round(float(g[f"x60"].mean() * 100), 2) for y, g in d.groupby("year") if len(g) >= 20}
    res.append({"kind": "BY_YEAR_x60_pp",
                "ambush": by_year(df_amb[df_amb.kind == "AMBUSH"]),
                "v13": by_year(df_amb[df_amb.kind == "V13"]),
                "confirm": by_year(df_conf)})
    return res


def load_labels():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code, name, industry FROM stock_info", con)
    con.close()
    info["code"] = info.code.astype(str).str.zfill(6)
    nmap = dict(zip(info.code, info.name))
    imap = dict(zip(info.code, info.industry))

    con = sqlite3.connect(f"file:{IND_DB}?mode=ro", uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im.code.astype(str).str.zfill(6)
    l1map = dict(zip(im.code, im.l1))

    con = sqlite3.connect(f"file:{SECTOR_DB}?mode=ro", uri=True)
    sb = pd.read_sql("SELECT sector_code, sector_name, sector_type FROM sector_basic", con)
    sm = pd.read_sql("SELECT sector_code, stock_code FROM sector_member", con)
    con.close()
    sm["stock_code"] = sm.stock_code.astype(str).str.zfill(6)
    sm = sm.drop_duplicates(["sector_code", "stock_code"])
    return nmap, imap, l1map, sb, sm


def sector_strength(cv, dates, sb, sm):
    """概念/行业板块等权 5/20 日强度（qfq change_pct，百分数）。"""
    T = len(dates) - 1
    codes = list(cv.columns)
    cmap = {c: i for i, c in enumerate(codes)}
    rows = []
    for r in sb.itertuples():
        mem = sm[sm.sector_code == r.sector_code].stock_code
        js = [cmap[c] for c in mem if c in cmap]
        if len(js) < 5 or T < 21:
            continue
        sub = cv.iloc[T - 20:T + 1, js]
        r5 = float(np.nanmean(sub.iloc[-5:].values))
        r20 = float(np.nanmean(sub.values))
        rows.append(dict(sector_code=r.sector_code, sector_name=r.sector_name,
                         sector_type=r.sector_type, n=len(js), r5=r5, r20=r20))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for col in ("r5", "r20"):
        df[col + "_rank"] = df[col].rank(pct=True)
    df["hot"] = (
        (((df.r5_rank >= 0.90) & (df.r5 > 0)) | ((df.r20_rank >= 0.90) & (df.r5 > 0)))
    )
    return df


def heat_flags(cv, dates, sb, sm, zt):
    """个股热点标记：所属板块热 / 近5日涨停 / 个股近5日涨幅≥15%。"""
    T = len(dates) - 1
    sec = sector_strength(cv, dates, sb, sm)
    hot_codes = set()
    sec_map = {}
    if not sec.empty:
        sdict = {r.sector_code: (r.sector_name, r.sector_type, float(r.r5), float(r.r20), bool(r.hot))
                 for r in sec.itertuples()}
        for r in sm.itertuples():
            if r.sector_code in sdict:
                sec_map.setdefault(r.stock_code, []).append(sdict[r.sector_code])
        for c, lst in sec_map.items():
            if any(x[4] for x in lst):
                hot_codes.add(c)
    zt_codes = set()
    if zt is not None and not zt.empty:
        recent = zt[zt.date >= dates[max(0, T - 5)]]
        zt_codes = set(recent.code.astype(str).str.zfill(6))
    r5s = (cv.iloc[T - 4:T + 1].sum()).to_dict()
    return sec, hot_codes, sec_map, zt_codes, r5s


def main():
    t0 = time.time()
    pv, av, cv, dates, codes = load_matrices()
    log(f"矩阵 {pv.shape}  {dates[0]}~{dates[-1]}  用时{time.time()-t0:.0f}s")
    f = compute_features(pv, av)
    amb = ambush_state(pv, f)
    conf, bo = confirm_events(pv, av, f)
    conf_b = confirm_strong(pv, av, f, bo)
    log(f"当前 埋伏={int(amb.iloc[-1].sum())} 只 / 守住确认={int(conf.iloc[-1].sum())} 只 / 强势确认={int(conf_b.iloc[-1].sum())} 只 / 突破事件={int(bo.iloc[-1].sum())} 只")

    # 当前清单 + 标签
    nmap, imap, l1map, sb, sm = load_labels()
    con = sqlite3.connect(f"file:{ZT_DB}?mode=ro", uri=True)
    zt = pd.read_sql("SELECT date, code FROM zt_pool", con)
    con.close()
    zt["code"] = zt.code.astype(str).str.zfill(6)
    zt["date"] = zt.date.astype(str)
    sec, hot_codes, sec_map, zt_codes, r5s = heat_flags(cv, dates, sb, sm, zt)

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    latest = dates[-1]
    T = len(dates) - 1
    valid_cnt = pv.notna().sum()

    # 漏斗诊断（严格版底部埋伏逐条件剩余数）
    v = pv.iloc[T].notna() & (valid_cnt.reindex(pv.columns) >= 250) & (av.iloc[T] > 0)
    st_now = np.array([not ("ST" in str(nmap.get(c, "")).upper() or (c, latest) in stset) for c in codes])
    valid = v.values & st_now
    fun = [("上市≥250日且非ST", int(valid.sum()))]
    m = valid & (f["base_age"].iloc[T].values >= BASE_AGE_MIN)
    fun.append(("底部成熟(低点≥40td)", int(m.sum())))
    m &= (f["base_age"].iloc[T].values <= BASE_AGE_MAX)
    fun.append(("底部近一年内(≤250td)", int(m.sum())))
    m &= (f["decline"].iloc[T].values <= DECLINE_MAX)
    fun.append(("前期深跌≤-35%", int(m.sum())))
    m &= (f["amp"].iloc[T].values <= AMP_MAX)
    fun.append(("120日箱体振幅≤35%", int(m.sum())))
    m &= (f["shrink"].iloc[T].values <= SHRINK_MAX)
    fun.append(("缩量≤0.8", int(m.sum())))
    m &= (f["contract"].iloc[T].values <= CONTRACT_MAX)
    fun.append(("波动收敛≤0.75", int(m.sum())))
    m &= (f["pos"].iloc[T].values >= POS_LO) & (f["pos"].iloc[T].values <= POS_HI)
    fun.append(("箱内位置5%-65%", int(m.sum())))
    m &= (pv.iloc[T].values >= f["box_lo"].iloc[T].values * (1 + ABOVE_LOW_MIN))
    fun.append(("未破箱底(高于3%)", int(m.sum())))
    m &= (pv.iloc[T].values < f["box_hi"].iloc[T].values * 0.99)
    fun.append(("未突破箱顶", int(m.sum())))
    m &= (pv.iloc[T].values < f["ma250"].iloc[T].values * 1.02)
    fun.append(("在年线附近/下方", int(m.sum())))
    m &= (pv.iloc[T].values <= PRICE_MAX)
    fun.append(("价格≤30元", int(m.sum())))
    log("漏斗: " + " → ".join(f"{k}:{n}" for k, n in fun))

    # 真实价格与当日涨跌幅（不复权，与行情软件一致）
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT code,date,close FROM stock_daily_raw WHERE date IN (?,?)",
                      con, params=(int(latest), int(dates[-2])))
    con.close()
    raw["code"] = raw.code.astype(str).str.zfill(6)
    rp = raw.pivot_table(index="code", columns="date", values="close", aggfunc="last")
    rp_now = rp[int(latest)] if int(latest) in rp.columns else pd.Series(dtype=float)
    rp_prev = rp[int(dates[-2])] if int(dates[-2]) in rp.columns else pd.Series(dtype=float)
    raw_chg = (rp_now / rp_prev - 1) * 100
    raw_px = dict(rp_now)

    STYLE_STOP = {"基金重仓", "基金增仓", "基金减仓", "社保重仓", "保险重仓", "券商重仓", "QFII重仓",
                  "大盘股", "中盘股", "小盘股", "微盘股", "消费风格", "成长风格", "价值风格",
                  "先进制造风格", "昨日涨停", "昨日涨停_含一字", "昨日连板", "昨日炸板", "昨日触板",
                  "昨日高振幅", "昨日换手前十", "最近多板", "破增发价股", "破净股", "低价股",
                  "高市盈率", "低市盈率", "融资融券", "沪股通", "深股通", "标普道琼斯A股",
                  "MSCI中国", "富时罗素", "转债标的", "行业龙头", "超级品牌", "预盈预增",
                  "2026三季报预增", "2026中报预增", "2026中报扭亏", "2026中报首亏", "连续亏损",
                  "股权集中", "密集调研", "机构调研", "高送转", "次新股",
                  "小盘成长", "中盘成长", "大盘成长", "小盘价值", "中盘价值", "大盘价值",
                  "金融地产风格", "医药医疗风格", "周期股", "趋势股", "上证180_", "上证50_",
                  "沪深300_", "中证500_", "创业成份", "深证100_", "券商金股", "信托重仓",
                  "私募新进", "保险新进", "社保新进", "QFII新进", "破发股", "近期新高",
                  "百日新高", "历史新高", "昨日首板", "昨日二板", "昨日三板", "昨日四板",
                  "连板", "高振幅", "高换手", "机构专用", "融资融券标的", "转融券标的",
                  "权重股", "低市净率", "2026中报预减", "2026一季报预增", "2026三季报预减",
                  "2026年报预增", "2026年报预减", "业绩预增", "业绩预减"}

    def mkrow(method, j, e=None, extra=None, top_override=None):
        c = codes[j]
        qpx = float(pv.iloc[T, j])
        px = float(raw_px.get(c, qpx)) if np.isfinite(raw_px.get(c, np.nan)) else qpx
        name = str(nmap.get(c, ""))
        if not np.isfinite(px) or px <= 0 or px > PRICE_MAX:
            return None
        if "ST" in name.upper() or (c, latest) in stset or valid_cnt.get(c, 0) < 250:
            return None
        if not np.isfinite(av.iloc[T, j]) or av.iloc[T, j] <= 0:
            return None
        i = T if e is None else e
        chg = float(raw_chg.get(c, np.nan)) if np.isfinite(raw_chg.get(c, np.nan)) else (
            float(cv.iloc[T, j]) if np.isfinite(cv.iloc[T, j]) else np.nan)
        box_lo = float(f["box_lo"].iloc[i, j])
        box_hi = float(f["box_hi_prev"].iloc[i, j]) if method.startswith("突破") or method.startswith("今日破顶") \
            else float(f["box_hi"].iloc[i, j])
        if top_override is not None and np.isfinite(top_override):
            box_hi = float(top_override)
        if not np.isfinite(box_hi) or box_hi <= 0:
            box_hi = float(f["box_hi"].iloc[i, j])
        lst = sec_map.get(c, [])
        concepts = [x[0] for x in sorted([y for y in lst if y[1] == "concept" and y[0] not in STYLE_STOP],
                                        key=lambda z: -z[2])][:3]
        hot_sec_names = [x[0] for x in sorted([y for y in lst if y[4]], key=lambda z: -z[2])][:3]
        is_hot = bool(c in hot_codes or c in zt_codes or (r5s.get(c, 0) or 0) >= 15)
        r5 = float(cv.iloc[T - 4:T + 1, j].sum()) if T >= 4 else np.nan
        r20 = float(cv.iloc[T - 19:T + 1, j].sum()) if T >= 19 else np.nan
        row = dict(
            代码=c, 名称=name, 方法=method,
            行业=l1map.get(c) or imap.get(c, ""),
            概念="/".join(concepts) if concepts else "",
            现价=round(px, 2), 涨跌幅=round(chg, 2) if np.isfinite(chg) else None,
            近5日涨幅=round(r5, 1) if np.isfinite(r5) else None,
            近20日涨幅=round(r20, 1) if np.isfinite(r20) else None,
            低价风险=("是" if px < 2 else ""),
            热点=("是" if is_hot else "否"), 热点板块="/".join(hot_sec_names),
            箱底=round(box_lo, 2), 箱顶=round(box_hi, 2),
            箱体振幅=round((box_hi - box_lo) / box_lo * 100, 1),
            距箱底=round((px / box_lo - 1) * 100, 1),
            距箱顶=round((px / box_hi - 1) * 100, 1),
            前期跌幅=round(float(f["decline"].iloc[i, j]) * 100, 1),
            底部天数=int(f["base_age"].iloc[i, j]),
            触顶天数=int(f["top_touch"].iloc[i, j]),
            触底天数=int(f["bot_touch"].iloc[i, j]),
            缩量比=round(float(f["shrink"].iloc[i, j]), 2) if np.isfinite(f["shrink"].iloc[i, j]) else None,
            波动收敛=round(float(f["contract"].iloc[i, j]), 2) if np.isfinite(f["contract"].iloc[i, j]) else None,
            箱内位置=round(float(f["pos"].iloc[i, j]), 2),
            年线=round(float(f["ma250"].iloc[i, j]), 2),
            确认日="", 确认后交易日="", 确认后涨幅="", 原因="",
        )
        if extra:
            row.update(extra)
        return row

    # 优先级：突破确认 > 底部埋伏 > 底部观察
    picked = {}
    # 1) 近60日已确认、且当前仍守住箱顶的突破确认池
    for j, c in enumerate(codes):
        ev = np.where(conf.values[:, j])[0]
        if len(ev) == 0:
            continue
        ev = ev[ev >= T - 60]
        if len(ev) == 0:
            continue
        e = int(ev[-1])
        top = float(f["box_hi_prev"].iloc[e, j])
        if not np.isfinite(top) or pv.iloc[T, j] < top * HOLD_TOL:
            continue
        r = mkrow("突破确认", j, e=e, extra=dict(
            确认日=dates[e], 确认后交易日=int(T - e),
            确认后涨幅=round((float(pv.iloc[T, j]) / float(pv.iloc[e, j]) - 1) * 100, 1)))
        if r:
            picked[c] = r
    # 1b) 强势横盘确认 B（近60日、仍守住箱顶）
    for j, c in enumerate(codes):
        if c in picked:
            continue
        ev = np.where(conf_b.values[:, j])[0]
        if len(ev) == 0:
            continue
        ev = ev[ev >= T - 60]
        if len(ev) == 0:
            continue
        e = int(ev[-1])
        top = float(f["box_hi_prev"].iloc[e, j])
        if not np.isfinite(top) or pv.iloc[T, j] < top * HOLD_TOL:
            continue
        r = mkrow("突破确认(强势)", j, e=e, extra=dict(
            确认日=dates[e], 确认后交易日=int(T - e),
            确认后涨幅=round((float(pv.iloc[T, j]) / float(pv.iloc[e, j]) - 1) * 100, 1)))
        if r:
            picked[c] = r
    # 2) 当前仍在箱体内的底部埋伏
    for j in np.where(amb.iloc[T].values)[0]:
        c = codes[j]
        if c in picked:
            continue
        r = mkrow("底部埋伏", j)
        if r:
            picked[c] = r
    # 3) 观察池（放宽一档，明确标注未达严格标准）
    watch = (
        valid & (f["base_age"].iloc[T].values >= BASE_AGE_MIN)
        & (f["base_age"].iloc[T].values <= 600)
        & (f["decline"].iloc[T].values <= -0.30)
        & (f["amp"].iloc[T].values <= 0.40)
        & (f["shrink"].iloc[T].values <= 0.90)
        & (f["contract"].iloc[T].values <= 0.85)
        & (f["pos"].iloc[T].values >= POS_LO) & (f["pos"].iloc[T].values <= 0.75)
        & (pv.iloc[T].values >= f["box_lo"].iloc[T].values * 1.02)
        & (pv.iloc[T].values < f["box_hi"].iloc[T].values * 0.99)
        & (pv.iloc[T].values < f["ma250"].iloc[T].values * 1.05)
    )
    for j in np.where(watch)[0]:
        c = codes[j]
        if c in picked:
            continue
        r = mkrow("底部观察", j)
        if r:
            picked[c] = r

    # 4) 今日破顶股：区分「突破初启(等确认)」与「结构不合格」
    nh = np.where(pv.iloc[T].values > f["box_hi_prev"].iloc[T].values * 1.01)[0]
    for j in nh:
        c = codes[j]
        if c in picked:
            continue
        age = f["base_age"].iloc[T - 1, j]; dec = f["decline"].iloc[T - 1, j]
        amp = f["amp"].iloc[T - 1, j]; shr = f["shrink"].iloc[T - 1, j]
        con_ = f["contract"].iloc[T - 1, j]; top = f["box_hi_prev"].iloc[T, j]
        volr = float(av.iloc[T, j] / f["amt20"].iloc[T - 1, j]) if f["amt20"].iloc[T - 1, j] > 0 else np.nan
        reasons = []
        if not (age >= BASE_AGE_MIN): reasons.append("底部未成熟")
        if not (age <= BASE_AGE_MAX): reasons.append("底部过于久远")
        if not (dec <= DECLINE_MAX): reasons.append("前期跌幅不足")
        if not (amp <= AMP_MAX): reasons.append("箱体振幅过大(急跌反弹)")
        if not (shr <= SHRINK_MAX): reasons.append("未缩量")
        if not (con_ <= CONTRACT_MAX): reasons.append("波动未收敛")
        if not (volr >= BO_VOL_MULT): reasons.append("放量不足")
        if not (top < f["max250_prev"].iloc[T, j] * NEWHIGH_GUARD): reasons.append("属250日新高追入(已判死)")
        if not (pv.iloc[T, j] <= top * (1 + MAX_EXT)): reasons.append("突破日已过度延伸")
        method = "突破初启(等确认)" if not reasons else "今日破顶(不合格)"
        r = mkrow(method, j, e=T - 1, top_override=top)
        if not r:
            continue
        r["原因"] = "；".join(reasons) if reasons else "突破日成立，守住确认未完成"
        picked[c] = r

    rows = list(picked.values())
    df = pd.DataFrame(rows)
    if not df.empty:
        order = {"突破确认": 0, "突破确认(强势)": 0, "突破初启(等确认)": 1, "底部埋伏": 2,
                 "底部观察": 3, "今日破顶(不合格)": 4}
        df["_o"] = df["方法"].map(order)
        df = df.sort_values(["_o", "热点", "箱内位置"], ascending=[True, False, True]).drop(columns=["_o"])
    p1 = os.path.join(OUT_DIR, f"conch_v3_screen_{latest}.csv")
    df.to_csv(p1, index=False, encoding="utf-8-sig")
    vc = df.方法.value_counts().to_dict() if len(df) else {}
    log(f"当前清单 {len(df)} 行 {vc} → {p1}")

    # 验证
    res = validate(pv, av, f, amb, conf, dates, codes, conf_b=conf_b)
    vj = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=latest,
              n_current_ambush=int((df.方法 == "底部埋伏").sum()) if len(df) else 0,
              n_current_confirm=int((df.方法.isin(["突破确认", "突破确认(强势)"])).sum()) if len(df) else 0,
              n_current_watch=int((df.方法 == "底部观察").sum()) if len(df) else 0,
              n_current_reject=int((df.方法 == "今日破顶(不合格)").sum()) if len(df) else 0,
              funnel=fun,
              params=dict(BOX_WIN=BOX_WIN, BASE_AGE=(BASE_AGE_MIN, BASE_AGE_MAX), DECLINE_MAX=DECLINE_MAX,
                          AMP_MAX=AMP_MAX, SHRINK_MAX=SHRINK_MAX, CONTRACT_MAX=CONTRACT_MAX,
                          POS=(POS_LO, POS_HI), BO_VOL_MULT=BO_VOL_MULT, CONFIRM_WIN=(RETEST_MIN, RETEST_MAX),
                          HOLD_LOOSE=HOLD_LOOSE, MAX_EXT=MAX_EXT, NEWHIGH_GUARD=NEWHIGH_GUARD),
              results=res)
    p2 = os.path.join(OUT_DIR, f"conch_v3_validation_{latest}.json")
    with open(p2, "w", encoding="utf-8") as fh:
        json.dump(vj, fh, ensure_ascii=False, indent=2)
    log(f"验证 → {p2}")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
