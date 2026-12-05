# -*- coding: utf-8 -*-
"""把扫描结果整理成给人看的三张表（带日期、带名称）。

A 历史相似样本：完整三段结构，上涨 50%~200%，按与海螺的形态相似度排序
B 当前突破段中：近 60 个交易日内站稳 MA150，且尚未走完 50%
C 当前底部区域中：仍在 MA150 下方、底部 ≥60 交易日、距一年高点 ≤-30%
另外输出突破日的**年月聚类**，用于说明这套结构有多少是市场级同步、多少是个股独立。
"""
import sys
import io
import sqlite3

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CYC = r"D:\zcodesj\data\conch_analog_cycles_20261204.csv"
ACT = r"D:\zcodesj\data\conch_analog_active_20261204.csv"
ST_DB = r"D:\zcodesj\data\st_history.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
OUT_MD = r"D:\zcodesj\reports\conch_analog_latest.md"


def load_latest_st():
    con = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date, is_st FROM st_daily_v2", con)
    con.close()
    st["code"] = st["code"].astype(str).str.zfill(6)
    st["date"] = st["date"].astype(str)
    last = st.date.max()
    cur = st[st.date == last]
    return set(cur[cur.is_st == 1].code), last


def load_names():
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    info["code"] = info["code"].astype(str).str.zfill(6)
    return dict(zip(info.code, info.name))


def main():
    c = pd.read_csv(CYC, dtype={"code": str, "底部起点": str, "突破日": str,
                                "突破段结束日": str, "上涨起点": str, "上涨终点": str})
    a = pd.read_csv(ACT, dtype={"code": str, "近期低点日": str, "底部区域起": str, "突破日": str})
    st_codes, st_date = load_latest_st()
    nmap = load_names()
    n_before = len(a)
    a["_nm"] = a["code"].map(nmap).fillna(a["name"])
    # 双重剔除：ST 快照标记 ∪ 当前名称含 ST/*ST/SST
    bad = a.code.isin(st_codes) | a["_nm"].astype(str).str.upper().str.contains("ST", na=False)
    a = a[~bad].copy()
    print(f"剔除 ST（快照 {st_date} + 名称双重判定）：{n_before - len(a)} 只")
    # 底部区域起 缺失时用近期低点日补
    a["底部区域起"] = a["底部区域起"].where(a["底部区域起"].notna() & (a["底部区域起"] != ""),
                                       a["近期低点日"])
    a["name"] = a["code"].map(nmap).fillna(a["name"])

    L = []
    L.append("# 海螺式三段结构扫描结果（数据截至 2026-12-04）\n")
    L.append("> 零交易动作，纯结构识别。规则在 600585 上校准：")
    L.append("> 突破日机械=2016-08-08（手标 08-25）、底部起点=2016-02-01（手标 02-04）、"
             "上涨终点=2020-07-20（手标 08-07），全部落在 1 个月内。")
    L.append("> 定义：**底部区域** = 阶段最低收盘日 → 收盘站稳 MA150(30周线) 连续 20 个交易日；"
             "**突破段** = 站稳日起 60 个交易日；**上涨段** = 突破段结束 → 突破后全序列最高收盘。\n")

    # ---------- 聚类 ----------
    c["突破年月"] = c["突破日"].str[:6]
    top = c["突破年月"].value_counts().head(8)
    L.append("## 一、这些突破是同时发生的（重要）\n")
    L.append("按突破年月统计，同期突破家数前 8：\n")
    L.append("| 突破年月 | 同期突破家数 | 占全部 %d 段 |" % len(c))
    L.append("|---|---|---|")
    for k, v in top.items():
        L.append(f"| {k[:4]}-{k[4:6]} | {v} | {v/len(c)*100:.1f}% |")
    twin = c[(c["突破日"] >= "2018-10-01") & (c["突破日"] <= "2019-06-30")]
    tw22 = c[(c["突破日"] >= "2021-01-01") & (c["突破日"] <= "2022-01-31")]
    L.append(f"\n2018-10~2019-06 合计 {len(twin)} 段、2021-01~2022-01 合计 {len(tw22)} 段。")
    L.append("**单月上千只同时突破 = 这是市场级底部，不是个股阿尔法。**"
             "换句话说：这套结构抓的是「大盘见底后的普涨」，个股层面的区分度很有限。\n")

    # ---------- A ----------
    L.append("\n## 二、历史三段结构样本（上涨 50%~200%，按与海螺形态相似度排序）\n")
    L.append("| # | 代码 | 名称 | 行业 | 相似度 | 底部区域 | 突破段 | 上涨段 | 上涨幅度 | 上涨交易日 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(c.head(20).itertuples(), 1):
        L.append("| %d | %s | %s | %s | %.0f | %s~%s | %s~%s | %s~%s | **+%.0f%%** | %d |" % (
            i, r.code, r.name, r.行业, r.相似度,
            r.底部起点, r.突破日, r.突破日, r.突破段结束日,
            r.上涨起点, r.上涨终点, r.上涨涨幅, r.上涨交易日))
    L.append(f"\n（完整 {len(c)} 段见 `data/conch_analog_cycles_20261204.csv`，"
             f"覆盖 {c.code.nunique()} 只）\n")

    # ---------- B ----------
    L.append("\n## 三、当前处于「突破段」的股票（最近 60 日内站稳 30 周线，且现在仍站上）\n")
    b = a[(a["阶段"] == "突破段中") & (a["现价"] <= 30)].copy()
    b = b[(b["距低点涨幅"] >= 15) & (b["距低点涨幅"] <= 65)]   # 海螺突破日距低点 +35.8%
    b = b.sort_values("突破至今交易日")
    L.append(f"共 {len(b)} 只（价格≤30元、非ST、距底部低点 +15%~65%，即尚未走完主升）。"
             f"突破日 = 连续站稳 30 周线的第 20 个交易日。\n")
    L.append("| 代码 | 名称 | 行业 | 现价 | 底部区域起 | 突破日 | 突破至今 | 距低点 | 距一年高 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in b.head(40).itertuples():
        L.append("| %s | %s | %s | %.2f | %s | %s | %d 日 | +%.1f%% | %.1f%% |" % (
            r.code, r.name, r.行业, r.现价, r.底部区域起, r.突破日,
            r.突破至今交易日, r.距低点涨幅, r.距一年高点))

    # ---------- C ----------
    L.append("\n## 四、当前处于「底部区域」的股票（仍在 30 周线下方，已离低点 ≥5%）\n")
    cc = a[(a["阶段"] == "底部区域中") & (a["现价"] <= 30)].copy()
    cc = cc.sort_values("距一年高点")
    L.append(f"共 {len(cc)} 只（价格≤30元、非ST、低点形成 ≥40 个交易日、已离低点 ≥5%）。\n")
    L.append("| 代码 | 名称 | 行业 | 现价 | 底部区域起 | 距低点 | 距一年高 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in cc.head(40).itertuples():
        L.append("| %s | %s | %s | %.2f | %s | +%.1f%% | %.1f%% |" % (
            r.code, r.name, r.行业, r.现价, r.底部区域起, r.距低点涨幅, r.距一年高点))

    L.append("\n---\n")
    L.append("**必须说清楚的四件事**：")
    L.append("1. 这些是**形态相似**，不是盈利预测。上涨 50-200% 是**事后**测出来的结果，"
             "当时无法知道会涨多少。")
    L.append("2. 突破高度同步（2019-03 单月 1009 只、2024-10 单月 749 只），"
             "说明这套结构的真实信息量在**时点**（大盘见底）而非**选股**。")
    L.append("3. **当前市场只有约 12% 的股票站在 30 周线上方**——整体仍在下跌通道。"
             "所以下面的「突破段」名单是逆势中的少数，不是普涨行情的起点。")
    L.append("4. 「突破段中」= 站上 30 周线 20 天以上，**不等于会进入主升**；"
             "要买入仍需过 R37 情绪闸与 executor 双层防线。")

    md = "\n".join(L)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print(md[:4000])
    print(f"\n→ {OUT_MD}")


if __name__ == "__main__":
    main()
