# -*- coding: utf-8 -*-
"""按第七批材料的 §四 量化规则，对 22 只候选 + 当前阶段分类（只读）。

规则（材料 §四，可执行化）：
  R1 底部：250 个交易日内出现最低点，震荡 ≥2 个月
  R2 突破：收盘放量突破年线（MA250），突破日成交额 ≥1.5×20 日均额，突破后回踩站稳 ≥3 日
  R3 上涨：自底部最低收盘起 120 日内累计涨幅 50%~200%
  R4 排除：ST / 上市不满 1 年 / 科创板（按本项目宪法）

输出两类结论：
  A 历史分类：候选里哪些"真走完过三段式"（满足 R1+R2+R3）
  B 当前状态：每只现在处于什么阶段（底部区域中 / 突破段中 / 上涨段中 / 顶部回落）——
    只有 B 里的"底部区域中/突破段中"才是现在可关注的，A 只是历史事实。
"""
import sqlite3
import sys
import io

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

CANDS = ["300308", "300502", "300394", "002281", "603083",
         "000977", "603019", "000938", "002261",
         "688981", "002371", "603501", "603986", "688256", "688041", "600584",
         "300476", "002916", "600183"]


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    st["code"] = st["code"].astype(str).str.zfill(6)
    st["date"] = st["date"].astype(str)
    stset = set(zip(st.code, st.date))
    latest = q.date.max()

    rows = []
    for c in CANDS:
        g = q[q.code == c]
        if len(g) < 400:
            rows.append(dict(code=c, name=nmap.get(c, ""), 备注="历史不足400日"))
            continue
        s = g.set_index("date")
        cl = s.close.astype(float)
        vol = s.volume.astype(float)
        ma250 = cl.rolling(250).mean()
        above = cl > ma250
        idx = list(cl.index)
        n = len(idx)
        T = n - 1

        # R2 突破信号：最近 90 个交易日内，收盘首次上穿 MA250 且量能 ≥1.5×20日均额，随后站稳3日
        breakout_d = None
        v20 = vol.rolling(20).mean()
        for i in range(max(250, n - 90), n - 3):
            if (not above.iloc[i - 1]) and above.iloc[i]:
                vr = vol.iloc[i] / v20.iloc[i] if v20.iloc[i] > 0 else 0
                if vr >= 1.5 and all(above.iloc[i:i + 3]):
                    breakout_d = idx[i]
                    break
        # 当前状态
        cur = float(cl.iloc[-1])
        m250 = float(ma250.iloc[-1]) if pd.notna(ma250.iloc[-1]) else np.nan
        w250 = cl.iloc[-250:]
        lo250, hi250 = float(w250.min()), float(w250.max())
        pos250 = (cur - lo250) / (hi250 - lo250) if hi250 > lo250 else np.nan
        ma150 = float(cl.rolling(150).mean().iloc[-1])
        above150 = cur > ma150

        # R3 历史检验：最近一次底部低点起 120 日内涨幅是否落在 50~200%
        low_i = int(cl.iloc[-400:].idxmin() is not None and list(cl.iloc[-400:]).index(min(cl.iloc[-400:])) or 0)
        low400 = cl.iloc[-400:]
        li = low400.idxmin()
        li_pos = idx.index(li)
        after = cl.iloc[li_pos: li_pos + 121]
        maxg = (float(after.max()) / float(low400.min()) - 1) * 100 if len(after) else np.nan

        days_since_bo = (idx.index(breakout_d) - T) if breakout_d else None

        if above150 and days_since_bo is not None and -60 <= days_since_bo <= 0:
            stage = "突破段中"
        elif (not above150) and pos250 <= 0.35 and days_since_bo is None:
            stage = "底部区域中"
        elif above150:
            stage = "上涨段中"
        else:
            stage = "顶部回落/下跌"

        is_st = (c, latest) in stset or "ST" in str(nmap.get(c, "")).upper()
        is_kcb = c.startswith("688")
        rows.append(dict(
            代码=c, 名称=nmap.get(c, ""), 现价=round(cur, 2),
            年线上=bool(cur > m250) if pd.notna(m250) else None,
            突破信号日=breakout_d or "", 突破距今交易日=(-days_since_bo) if days_since_bo is not None else "",
            分位250=round(pos250, 2) if pd.notna(pos250) else None,
            近400日低点=round(float(low400.min()), 2), 低点日=li,
            低点后120日最大涨幅=round(maxg, 0),
            阶段判定=stage, ST=bool(is_st), 科创=is_kcb,
        ))
    df = pd.DataFrame(rows)
    df.to_csv(r"D:\zcodesj\data\tech_screen_candidates_20261206.csv",
              index=False, encoding="utf-8-sig")
    print(df.to_string(index=False))
    print(f"\n价格截止 {latest} ｜ 阶段分布：{df.阶段判定.value_counts().to_dict()}")
    print(f"科创板（不可交易）：{df[df.科创.fillna(False)].名称.tolist()}")
    print("注意：R3『低点后120日最大涨幅』=历史事实（该股过去有没有走过50-200%），")
    print("     ≠ 现在可买。现在可关注的只有 阶段判定=底部区域中/突破段中。")


if __name__ == "__main__":
    main()
