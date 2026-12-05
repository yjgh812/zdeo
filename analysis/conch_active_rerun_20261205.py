# -*- coding: utf-8 -*-
"""只重跑「当前阶段」判定（周期结果不变），用于修正"失败突破被当成突破"的问题。

修正点：突破段中必须**当前仍站在 MA150 上方**。
同时输出市场宽度（多少股票在 MA150 上方），作为"这套结构现在是否普遍成立"的对照。
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

# 复用 v2 扫描器的阶段判定与序列拼接（同一份规则，避免两处实现漂移）
sys.path.insert(0, r"D:\zcodesj\analysis")
import conch_analog_scan_v2_20261205 as M   # noqa: E402  (该模块会自行设置 stdout 为 UTF-8)

QFQ = M.QFQ
MAIN = M.MAIN
ST_DB = M.ST_DB
IND = M.IND
OUT = M.OUT


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq "
                     "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    raw = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_raw "
                      "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    info = pd.read_sql("SELECT code, name, instrument_type, status FROM stock_info", con)
    con.close()
    for d in (px, raw):
        d["date"] = d["date"].astype(str)
        d["code"] = d["code"].astype(str).str.zfill(6)
    px = px[~px.code.str.startswith("688")].drop_duplicates(["code", "date"])
    raw = raw[~raw.code.str.startswith("688")].drop_duplicates(["code", "date"])
    info["code"] = info["code"].astype(str).str.zfill(6)
    nmap = dict(zip(info.code, info.name))
    latest = px.date.max()
    # 只保留真股票（剔指数/基金/ETF），且当前仍在交易（剔退市/长期停牌）
    real_stock = set(info[info.instrument_type == "stock"].code)
    last_date = px.groupby("code")["date"].max()
    trading_now = set(last_date[last_date == latest].index)

    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    indmap = dict(zip(im.code, im.l1))

    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con)
    con.close()
    st["code"] = st["code"].astype(str).str.zfill(6)
    st["date"] = st["date"].astype(str)
    st_any = {}
    for c, d in zip(st.code, st.date):
        st_any.setdefault(c, set()).add(d)

    qg = {c: g for c, g in px.groupby("code", sort=False)}
    rg = {c: g for c, g in raw.groupby("code", sort=False)}

    act = []
    n_above = n_tot = 0
    for c in qg:
        if c not in real_stock or c not in trading_now:
            continue
        s, v = M.build_series(qg[c], rg.get(c, pd.DataFrame()))
        if s is None or len(s) < M.MA_WIN + 60:
            continue
        ma = s.rolling(M.MA_WIN).mean().iloc[-1]
        if pd.notna(ma):
            n_tot += 1
            if s.iloc[-1] > ma:
                n_above += 1
        r = M.current_stage(c, s, v)
        if r:
            r["name"] = nmap.get(c, "")
            r["行业"] = indmap.get(c, "")
            # ST 当期剔除（未来函数无关，只用于"现在能不能买"）
            if latest in st_any.get(c, set()):
                continue
            if "ST" in str(r["name"]).upper():
                continue
            act.append(r)

    da = pd.DataFrame(act)
    if da.empty:
        print("无当前阶段命中")
        return
    # 底部区域中：必须已离开低点 ≥5%（仍在创新低的不算盘底），且低点形成 ≥40 个交易日
    da["_lod"] = da.近期低点日.astype(str).str.replace("-", "", regex=False)
    da = da[~((da.阶段 == "底部区域中") & (da.距低点涨幅 < 5))]
    da = da[~((da.阶段 == "底部区域中") & (da._lod > "20261001"))]
    da = da.drop(columns=["_lod"])
    order = {"突破段中": 0, "底部区域中": 1, "上涨段中": 2}
    da["_o"] = da["阶段"].map(order).fillna(9)
    da = da.sort_values(["_o", "距低点涨幅"]).drop(columns=["_o"])
    p = f"{OUT}\\conch_analog_active_{latest}.csv"
    da.to_csv(p, index=False, encoding="utf-8-sig")

    print(f"市场宽度：{n_above}/{n_tot} = {n_above/n_tot*100:.1f}% 的股票站在 MA150 上方")
    print(f"当前阶段命中 {len(da)} 只 → {p}")
    print(da["阶段"].value_counts().to_dict())
    for st_ in ["突破段中", "底部区域中"]:
        sub = da[da.阶段 == st_]
        print(f"\n=== {st_}（{len(sub)} 只）前 15 ===")
        cols = ["code", "name", "行业", "现价", "近期低点日", "突破日", "突破至今交易日",
                "距低点涨幅", "距一年高点"]
        cols = [x for x in cols if x in sub.columns]
        print(sub.head(15)[cols].to_string(index=False))


if __name__ == "__main__":
    main()
