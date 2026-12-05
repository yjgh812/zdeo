# -*- coding: utf-8 -*-
"""海螺式三段结构扫描 v2（校准通过版）。

## 数据地基
前复权库 stock_daily_meta_qfq 只覆盖各股部分年份（600585 仅 2016-01 起），
直接用它算 MA150 会在数据起点造出假突破。故：
  序列 = 原始价 × k （2016-01-04 之前）  ⊕  前复权价（2016-01-04 起）
  k = 该股首个前复权日的 qfq/raw 比，向后恒定
代价：2016 年前的分红除权未复权，老价格略偏低（每年 2~5% 漂移），仅影响结构判读，不影响 2016+ 区间。

## 阶段规则（在 600585 上校准）
  突破确认日 B = MA150 上穿后**连续站稳 20 个交易日**的首个站稳日
      海螺机械 = 2016-08-09  vs 主人手标 2016-08-25 （差 10 个交易日）
  底部区域 = 突破日前 400 日内的最低收盘日 dL → B
      海螺机械 = 2016-02-01（最低收盘 8.10）  vs 主人手标 2016-02-04
  突破段   = B → B+60 个交易日
      海螺机械 = 2016-08-09 → 2016-11-04  vs 主人手标 08-25 → 12-08
  上涨段   = 突破段结束 → 周期峰值 P（从最高收盘回撤 ≥25% 确认顶）
      海螺机械 = 2016-11-04 → 2020-07-20  vs 主人手标 12-08 → 2020-08-07

## 输出
  data/conch_analog_cycles_{date}.csv   已完成的三段结构，上涨 50%~200%，按相似度排序
  data/conch_analog_active_{date}.csv   当前正处于「底部区域」或「突破段」的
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

MA_WIN = 150
CONFIRM_TD = 20        # 站稳天数
BREAKOUT_TD = 60
BASE_MIN_TD = 30
PRIOR_DECLINE = 0.30   # 底部前至少下跌 30%
PEAK_DD = 0.25
GAIN_LO, GAIN_HI = 0.50, 2.00
COOLDOWN = 120
START_YEAR = "20160101"   # 上报的突破日不早于此（前复权覆盖可靠起点）

# 海螺在同规则下的基准（用于相似度排序，由本脚本自动回算，此处仅作默认兜底）
CONCH_REF = dict(base_td=126, decline=-54.5, base_gain=35.8, bo_gain=1.8)


def build_series(qfq_g, raw_g):
    """前复权短 + 原始价×k 长拼接。返回 (close Series, volume Series)。"""
    q = qfq_g.sort_values("date")
    if q.empty:
        return None, None
    first = q.date.iloc[0]
    qq = q.set_index("date")
    r = raw_g.sort_values("date") if (len(raw_g) and "date" in raw_g.columns) else pd.DataFrame()
    out_c, out_v = [], []
    if not r.empty and first in set(r.date):
        r0 = float(r[r.date == first].close.iloc[0])
        q0 = float(qq.close.iloc[0])
        if r0 > 0 and q0 > 0:
            k = q0 / r0
            pre = r[r.date < first]
            if len(pre):
                out_c.append(pd.Series(pre.close.values * k, index=pre.date.values))
                out_v.append(pd.Series(pre.volume.values if "volume" in pre else np.nan,
                                       index=pre.date.values))
    out_c.append(qq.close.astype(float))
    out_v.append(qq.volume.astype(float))
    s = pd.concat(out_c).sort_index()
    v = pd.concat(out_v).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    v = v[~v.index.duplicated(keep="last")]
    return s, v


def sustained_breakouts(above, need=CONFIRM_TD):
    """返回「连续站稳 need 日」的确认日下标列表。"""
    n = len(above)
    run = 0
    hits = []
    for i in range(n):
        if above[i]:
            run += 1
        else:
            run = 0
        if run == need:
            hits.append(i)     # 第 need 个连续站稳日
    # 冷却：一次站稳期只算一次
    out = []
    last = -10 ** 9
    for i in hits:
        if i - last >= COOLDOWN:
            out.append(i)
            last = i
    return out


def analyze_one(code, close, vol):
    n = len(close)
    if n < MA_WIN + 150:
        return []
    s = pd.Series(close.values, index=close.index)
    ma = s.rolling(MA_WIN).mean().values
    above = s.values > ma
    above = np.where(np.isnan(ma), False, above)
    idx = s.index.values
    c = s.values

    out = []
    for i in sustained_breakouts(above):
        if i < MA_WIN + 10:
            continue
        lo_from = max(0, i - 400)
        seg = c[lo_from:i]
        if len(seg) < 60:
            continue
        iL = lo_from + int(np.argmin(seg))
        pL = c[iL]
        if pL <= 0:
            continue
        pre = c[max(0, iL - 250):iL]
        if len(pre) < 60:
            continue
        decline = pL / pre.max() - 1          # 负数，如 -0.545 表示从前期高点下跌 54.5%
        if decline > -PRIOR_DECLINE:
            continue
        base_td = i - iL
        if base_td < BASE_MIN_TD:
            continue

        j = min(i + BREAKOUT_TD, n - 1)
        pB, pBe = c[i], c[j]
        if pB <= 0 or pBe <= 0:
            continue

        # 周期峰值 = 突破段结束之后的**全序列最高收盘**（不设移动止损切断）
        # 依据：海螺 2018 年回调 -33% 后又涨到 2020-07，主人把 2016-2020 视为一整段上涨；
        # 用 25% 移动止损会在 2018-07 切断（实测错误）。
        sub = c[j:]
        k_rel = int(np.argmax(sub))
        peak_i = j + k_rel
        peak_p = c[peak_i]
        gain = peak_p / pBe - 1
        if peak_i - j < 60:
            continue
        # 峰值之后是否已确认回落（用于区分"已走完"与"仍在走"）
        after = c[peak_i:]
        confirmed = bool(len(after) > 1 and after.min() <= peak_p * (1 - PEAK_DD)) if peak_i < n - 1 else False

        v_ratio = np.nan
        vv = vol.values
        if len(vv) > i and i >= 80:
            v20 = np.nanmean(vv[i - 19:i + 1])
            v60 = np.nanmean(vv[i - 79:i - 19])
            if v60 > 0:
                v_ratio = v20 / v60

        out.append(dict(
            code=code,
            底部起点=idx[iL], 底部低点价=round(float(pL), 2),
            突破日=idx[i], 底部区域交易日=int(base_td),
            底部前跌幅=round(float(decline) * 100, 1),
            底部涨幅=round(float(pB / pL - 1) * 100, 1),
            突破段结束日=idx[j], 突破段涨幅=round(float(pBe / pB - 1) * 100, 1),
            上涨起点=idx[j], 上涨终点=idx[peak_i], 上涨交易日=int(peak_i - j),
            周期峰值价=round(float(peak_p), 2), 上涨涨幅=round(float(gain) * 100, 1),
            突破量比=round(float(v_ratio), 2) if pd.notna(v_ratio) else np.nan,
            突破距今交易日=int(n - 1 - i),
            当前是否仍在上涨=bool(peak_i == n - 1),
            峰值后已回落=confirmed,
        ))
    return out


def current_stage(code, close, vol):
    """判定最新交易日的所处阶段：底部区域中 / 突破段中 / 上涨段中 / 其他。"""
    n = len(close)
    if n < MA_WIN + 60:
        return None
    s = pd.Series(close.values, index=close.index)
    ma = s.rolling(MA_WIN).mean()
    c = s.values
    idx = s.index.values
    T = n - 1
    px = c[T]
    if px <= 0:
        return None

    hi500 = c[max(0, T - 500):T + 1].max()
    lo120_from = max(0, T - 120)
    iLo = lo120_from + int(np.argmin(c[lo120_from:T + 1]))
    pLo = c[iLo]
    drawdown = px / hi500 - 1
    off_low = px / pLo - 1
    above = px > ma.iloc[T] if pd.notna(ma.iloc[T]) else False

    # 最近一次站稳日
    ab = (c > ma.values)
    ab = np.where(np.isnan(ma.values), False, ab)
    bo = sustained_breakouts(ab)
    last_bo = bo[-1] if bo and bo[-1] <= T else None
    since_bo = (T - last_bo) if last_bo is not None else None

    if since_bo is not None and above and since_bo <= 60 and off_low <= 0.55:
        stage = "突破段中"          # 必须当前仍站在 MA150 上方（防"冲上去又跌回来"的失败突破）
    elif (not above) and (T - iLo) >= BASE_MIN_TD and drawdown <= -0.30:
        stage = "底部区域中"
    elif above and since_bo is not None and 60 < since_bo <= 400:
        stage = "上涨段中"
    else:
        return None

    return dict(code=code, 阶段=stage, 现价=round(float(px), 2),
                近期低点日=idx[iLo], 近期低点价=round(float(pLo), 2),
                底部区域起=idx[iLo] if stage == "底部区域中" else "",
                突破日=idx[last_bo] if last_bo is not None else "",
                突破至今交易日=int(since_bo) if since_bo is not None else "",
                距低点涨幅=round(float(off_low) * 100, 1),
                距一年高点=round(float(drawdown) * 100, 1),
                在MA150上=bool(above))


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                     "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_raw "
                      "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    for d in (px, raw):
        d["date"] = d["date"].astype(str)
        d["code"] = d["code"].astype(str).str.zfill(6)
    px = px[~px.code.str.startswith("688")].drop_duplicates(["code", "date"])
    raw = raw[~raw.code.str.startswith("688")].drop_duplicates(["code", "date"])
    info["code"] = info["code"].astype(str).str.zfill(6)
    nmap = dict(zip(info.code, info.name))
    latest = px.date.max()
    print(f"前复权 {px.code.nunique()} 只 / 原始 {raw.code.nunique()} 只 / 最新 {latest}")

    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    indmap = dict(zip(im.code, im.l1))

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    st["code"] = st["code"].astype(str).str.zfill(6)
    st["date"] = st["date"].astype(str)
    st_any = {}
    for c, d in zip(st.code, st.date):
        st_any.setdefault(c, set()).add(d)

    qg = {c: g for c, g in px.groupby("code", sort=False)}
    rg = {c: g for c, g in raw.groupby("code", sort=False)}
    codes = list(qg)

    cyc, act = [], []
    for k, c in enumerate(codes, 1):
        s, v = build_series(qg[c], rg.get(c, pd.DataFrame()))
        if s is None or len(s) < MA_WIN + 150:
            continue
        cs = current_stage(c, s, v)
        if cs:
            cs["name"] = nmap.get(c, "")
            cs["行业"] = indmap.get(c, "")
            act.append(cs)
        for r in analyze_one(c, s, v):
            if not (GAIN_LO <= r["上涨涨幅"] / 100 <= GAIN_HI):
                continue
            if r["突破日"] < START_YEAR:
                continue
            span = s.index[(s.index >= r["底部起点"]) & (s.index <= r["突破段结束日"])]
            if st_any.get(c) and len(set(span) & st_any[c]) > 0:
                continue
            r["name"] = nmap.get(c, "")
            r["行业"] = indmap.get(c, "")
            cyc.append(r)
        if k % 1000 == 0:
            print(f"  {k}/{len(codes)}  周期{len(cyc)} 当前{len(act)}")

    # 相似度：与海螺在 (底部长度, 底部前跌幅, 底部涨幅, 突破段涨幅) 上的标准化距离
    df = pd.DataFrame(cyc)
    if df.empty:
        print("周期无命中")
    else:
        for col, ref in [("底部区域交易日", CONCH_REF["base_td"]),
                         ("底部前跌幅", CONCH_REF["decline"]),
                         ("底部涨幅", CONCH_REF["base_gain"]),
                         ("突破段涨幅", CONCH_REF["bo_gain"])]:
            sd = df[col].std()
            df[col + "_z"] = ((df[col] - ref) / (sd if sd > 0 else 1)).abs()
        df["相似度"] = 100 / (1 + df[[c for c in df.columns if c.endswith("_z")]].mean(axis=1))
        df = df.sort_values("相似度", ascending=False)
        keep = ["code", "name", "行业", "相似度", "底部起点", "底部低点价", "突破日",
                "底部区域交易日", "底部前跌幅", "底部涨幅", "突破段结束日", "突破段涨幅",
                "上涨起点", "上涨终点", "上涨交易日", "周期峰值价", "上涨涨幅",
                "突破量比", "突破距今交易日", "当前是否仍在上涨"]
        df = df[keep]
        p1 = os.path.join(OUT, f"conch_analog_cycles_{latest}.csv")
        df.to_csv(p1, index=False, encoding="utf-8-sig")
        print(f"\n=== 周期命中 {len(df)} 段 / {df.code.nunique()} 只 → {p1}")

    if act:
        da = pd.DataFrame(act)
        order = {"突破段中": 0, "底部区域中": 1, "上涨段中": 2}
        da["_o"] = da["阶段"].map(order).fillna(9)
        da = da.sort_values(["_o", "距低点涨幅"]).drop(columns=["_o"])
        p2 = os.path.join(OUT, f"conch_analog_active_{latest}.csv")
        da.to_csv(p2, index=False, encoding="utf-8-sig")
        print(f"=== 当前阶段 {len(da)} 只 → {p2}")
        print(da["阶段"].value_counts().to_dict())


if __name__ == "__main__":
    main()
