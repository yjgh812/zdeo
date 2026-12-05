# -*- coding: utf-8 -*-
"""海螺式三段结构全市场扫描。

规则来源：威科夫/温斯坦阶段分析（Stage 1 盘底 → Stage 2 突破 → 主升 → Stage 4 下跌），
在 600585 上校准通过：
    突破日(收盘上穿 MA150) 机械 = 2016-08-11 vs 主人手标 2016-08-25 （差 10 个交易日）
    底部区域起点 机械 = 2016-02-01（阶段最低收盘） vs 主人手标 2016-02-04
    周期峰值     机械 = 2020-07-20 vs 主人手标 2020-08-07 （差 13 个交易日）

四个阶段（全部机械可复现）：
  底部区域 = 阶段最低收盘日 dL → 突破日 B
  突破     = B → B+60 个交易日（约3个月，匹配海螺 08-25→12-08 的 74 日）
  上涨     = B+60 → 周期峰值 P（P = 从最高收盘回撤 ≥25% 确认的顶）
  下跌     = P → 至今

筛选：
  · 底部区域 ≥ 30 个交易日（真盘底，不是趋势中继）
  · 底部前有 ≥25% 的下跌（真周期，不是横盘）
  · 上涨段涨幅落在 [50%, 200%]
  · 剔除 科创板/北交所/ST(当期)
  · 剔除 2016 年前无数据者（前复权库仅 2016-01-04 起）

输出：
  data/conch_analog_cycles_{date}.csv   全部命中周期（含三段日期）
  data/conch_analog_active_{date}.csv   当前正处于底部区域或突破段的（可关注）
"""
import sqlite3
import sys
import io
import os

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
ST_DB = r"D:\zcodesj\data\st_history.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
OUT = r"D:\zcodesj\data"

MA_WIN = 150          # 30 周线
BREAKOUT_TD = 60      # 突破段长度(交易日)
BASE_MIN_TD = 30      # 底部区域最短
PRIOR_DECLINE = 0.25  # 底部前最小跌幅
PEAK_DD = 0.25        # 峰值确认回撤
GAIN_LO, GAIN_HI = 0.50, 2.00
COOLDOWN = 180        # 同一次突破后 180 交易日内不重复计数


def analyze_one(code, s, v):
    """对一个升序收盘序列做阶段切分，返回周期列表。"""
    n = len(s)
    if n < MA_WIN + 120:
        return []
    ma = s.rolling(MA_WIN).mean()
    above = (s > ma).values
    idx = s.index.values
    close = s.values
    vol = v.values if v is not None else None

    out = []
    last_break = -10 ** 9
    for i in range(MA_WIN + 1, n - 1):
        if np.isnan(ma.iloc[i]) or np.isnan(ma.iloc[i - 1]):
            continue
        # 上穿 MA150
        if not (above[i] and not above[i - 1]):
            continue
        if i - last_break < COOLDOWN:
            continue

        # 底部低点：突破日前 400 个交易日内的最低收盘
        lo_from = max(0, i - 400)
        seg = close[lo_from:i]
        if len(seg) < 60:
            continue
        k = int(np.argmin(seg))
        iL = lo_from + k
        dL, pL = idx[iL], close[iL]
        if pL <= 0:
            continue

        # 底部前跌幅：低点前 250 日最高收盘 → 低点
        pre = close[max(0, iL - 250):iL]
        if len(pre) < 60:
            continue
        pHi = pre.max()
        decline = pHi / pL - 1
        if decline < PRIOR_DECLINE:
            continue

        # 底部区域长度
        base_td = i - iL
        if base_td < BASE_MIN_TD:
            continue

        # 突破段结束
        j = min(i + BREAKOUT_TD, n - 1)
        if j <= i:
            continue
        pB = close[i]
        pBe = close[j]

        # 峰值：从 j 起追踪，回撤 >= PEAK_DD 确认顶（用收盘）
        peak_p, peak_i = close[j], j
        end_i = n - 1
        for m in range(j, n):
            if close[m] > peak_p:
                peak_p, peak_i = close[m], m
            elif close[m] <= peak_p * (1 - PEAK_DD):
                end_i = m
                break

        gain = peak_p / pBe - 1 if pBe > 0 else np.nan
        if not (GAIN_LO <= gain <= GAIN_HI):
            continue
        if peak_i - j < 60:          # 上涨段至少 3 个月
            continue

        last_break = i

        # 突破日量能（20日均量 / 前60日均量）
        vol_ratio = np.nan
        if vol is not None and i >= 80:
            v20 = np.nanmean(vol[i - 19:i + 1])
            v60 = np.nanmean(vol[i - 79:i - 19])
            if v60 > 0:
                vol_ratio = v20 / v60

        out.append(dict(
            底部起点=idx[iL], 底部低点价=round(float(pL), 2),
            底部区间=idx[iL], 突破日=idx[i], 底部区域交易日=int(base_td),
            底部前跌幅=round(float(decline) * 100, 1),
            底部涨幅=round(float(pB / pL - 1) * 100, 1),
            突破段结束日=idx[j],
            突破段涨幅=round(float(pBe / pB - 1) * 100, 1),
            上涨起点=idx[j], 上涨终点=idx[peak_i],
            上涨交易日=int(peak_i - j),
            周期峰值价=round(float(peak_p), 2),
            上涨涨幅=round(float(gain) * 100, 1),
            突破量比=round(float(vol_ratio), 2) if pd.notna(vol_ratio) else np.nan,
            回撤确认日=idx[end_i],
            当前是否仍在上涨=(peak_i == n - 1),
            突破距今交易日=int(n - 1 - i),
        ))
    return out


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                     "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    px["date"] = px["date"].astype(str)
    px["code"] = px["code"].astype(str).str.zfill(6)
    px = px[~px.code.str.startswith("688")]
    px = px.drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    print(f"前复权样本 {len(px)} 行 / {px.code.nunique()} 只 / {px.date.min()}~{px.date.max()}")

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    info["code"] = info["code"].astype(str).str.zfill(6)
    nmap = dict(zip(info.code, info.name))

    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    indmap = dict(zip(im.code, im.l1))

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2", con)
    con.close()
    st["code"] = st["code"].astype(str).str.zfill(6)
    st["date"] = st["date"].astype(str)
    stset = set(zip(st[st.is_st == 1].code, st[st.is_st == 1].date))
    st_any = {}
    for c, d in stset:
        st_any.setdefault(c, set()).add(d)

    rows = []
    groups = {c: g for c, g in px.groupby("code", sort=False)}
    codes = list(groups)
    for n, c in enumerate(codes, 1):
        g = groups[c]
        if len(g) < MA_WIN + 120:
            continue
        s = pd.Series(g.close.values, index=g.date.values)
        v = pd.Series(g.volume.values, index=g.date.values)
        for r in analyze_one(c, s, v):
            # 若底部/突破期间处于 ST，剔除
            span = set(s.index[(s.index >= r["底部起点"]) & (s.index <= r["突破段结束日"])])
            if st_any.get(c) and len(span & st_any[c]) > 0:
                continue
            r["code"] = c
            r["name"] = nmap.get(c, "")
            r["行业"] = indmap.get(c, "")
            rows.append(r)
        if n % 800 == 0:
            print(f"  已处理 {n}/{len(codes)} 只，命中 {len(rows)} 段")

    df = pd.DataFrame(rows)
    if df.empty:
        print("无命中")
        return
    cols = ["code", "name", "行业", "底部起点", "底部低点价", "突破日", "底部区域交易日",
            "底部前跌幅", "底部涨幅", "突破段结束日", "突破段涨幅", "上涨起点", "上涨终点",
            "上涨交易日", "周期峰值价", "上涨涨幅", "突破量比", "回撤确认日",
            "当前是否仍在上涨", "突破距今交易日"]
    df = df[cols].sort_values("上涨涨幅", ascending=False)

    os.makedirs(OUT, exist_ok=True)
    latest = px.date.max()
    p1 = os.path.join(OUT, f"conch_analog_cycles_{latest}.csv")
    df.to_csv(p1, index=False, encoding="utf-8-sig")
    print(f"\n=== 命中 {len(df)} 段 / {df.code.nunique()} 只 ===")
    print(f"→ {p1}")

    # 当前仍在底部或突破段内的
    act = df[(df.突破距今交易日 <= BREAKOUT_TD + 40)].copy()
    if len(act):
        p2 = os.path.join(OUT, f"conch_analog_active_{latest}.csv")
        act.to_csv(p2, index=False, encoding="utf-8-sig")
        print(f"\n=== 近期突破（{BREAKOUT_TD+40} 交易日内）{len(act)} 段 ===")
        print(act.head(30).to_string(index=False))
        print(f"→ {p2}")


if __name__ == "__main__":
    main()
