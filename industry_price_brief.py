#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""industry_price_brief.py -- 「产品价格拐点 × 市场宽度」双闸监测简报（零交易权）。

五轮证据链表明海螺式行情的先行量是行业产品价格与市场宽度，不是个股会计指标。
本脚本用新浪期货主连（akshare，项目既有模式）补上产品价格维度。

判定口径（先冻结）：
  产品拐点 = 最近 3 个自然月均价逐月环比 > 0（连续 3 个月改善）
  宽度闸   = 市场宽度 ≥ 40%（海螺突破日 66.2% 为参照）
  双闸全开 = 产品拐点成立 ∧ 宽度环境成立 → 才进入「海螺式候选」讨论

用法：python industry_price_brief.py   （数据采集由 commodity_price_update.py 完成）
"""
import sqlite3
import sys
import os
import time
import json
import traceback

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\zcodesj\analysis")

DB = r"D:\zcodesj\data\commodity_price.db"
OUT_MD = r"D:\zcodesj\reports\industry_price_brief_latest.md"
MA_WIN = 150
BREADTH_GATE = 40.0
TRIGGER_MONTHS = 3

# (期货主连代码, 名称, 关联行业, 关联标的)
PRODUCTS = [
    ("RB0", "螺纹钢", "建筑/基建需求", "海螺/华新（需求代理）"),
    ("HC0", "热轧卷板", "机械制造", "三一重工/潍柴动力"),
    ("FG0", "玻璃", "建材", "水泥链代理"),
    ("SA0", "纯碱", "建材/光伏", "建材链"),
    ("UR0", "尿素", "煤化工", "华鲁恒升"),
    ("MA0", "甲醇", "煤化工", "华鲁恒升"),
    ("CU0", "阴极铜", "有色/机械", "机械/有色链"),
    ("BU0", "石油沥青", "基建", "基建链"),
    ("J0", "焦炭", "黑色成本", "黑色链"),
    ("JM0", "焦煤", "黑色成本", "黑色链"),
    ("ZC0", "动力煤", "能源", "能源链（数据止于2022-12）"),
]

# 2026-12-05 实测（product_price_lead / product_price_cross）：产品动量对行业12个月
# 前瞻超额的 Spearman IC，只有下面 4 条方向站得住（IC ≥ 0.20 且语义有因果）。
# 其余方向要么无效（建材/基础化工），要么反向（纯碱→建材 -0.29、尿素→建材 -0.31），
# 要么是多重检验噪声（动力煤→建筑装饰 0.66 仅82个月且期货受限、玻璃→煤炭 0.38 无语义因果）。
# **建材/水泥：11 个品种里没有任何一个能代理，此闸对水泥方向不成立。**
VALID = {
    "RB0": ("钢铁", 0.262),
    "HC0": ("钢铁", 0.302),
    "JM0": ("煤炭", 0.226),
    "CU0": ("有色金属", 0.281),
}
INVALID_NOTE = {
    "FG0": "对建材 IC=-0.03，无效",
    "SA0": "对建材 IC=-0.29，反向",
    "UR0": "对基础化工 IC=0.06，无效",
    "MA0": "对基础化工 IC=0.12，偏弱",
    "J0": "对钢铁 IC=0.14，偏弱",
    "BU0": "对石油石化 IC=0.05，无效",
    "ZC0": "期货受限，不作判据",
}


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def load_products():
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    d = pd.read_sql("SELECT symbol, date, close FROM fut_daily ORDER BY symbol, date", con)
    con.close()
    meta = pd.DataFrame(PRODUCTS, columns=["symbol", "name", "industry", "linked"])
    return d.merge(meta, on="symbol", how="inner")


def product_stats(sym, name, industry, linked, close):
    """单品种：月度均价环比链 + 技术状态。"""
    s = pd.Series(close, index=pd.to_datetime(close.index if hasattr(close, "index") else None))
    return None  # placeholder


def compute_one(g):
    s = g.set_index("date")["close"]
    s.index = pd.to_datetime(s.index, format="%Y%m%d")
    s = s.sort_index()
    if len(s) < 90:
        return None
    last_d, last_c = s.index[-1], float(s.iloc[-1])
    ym = s.index.strftime("%Y%m")
    mmean = s.groupby(ym).mean()
    streak = 0
    for i in range(len(mmean) - 1, 0, -1):
        if mmean.iloc[i] > mmean.iloc[i - 1]:
            streak += 1
        else:
            break
    ma20 = s.rolling(20).mean().iloc[-1]
    ma60 = s.rolling(60).mean().iloc[-1]
    r20 = (last_c / s.iloc[-21] - 1) * 100
    hi250 = float(s.iloc[-250:].max())
    lo250 = float(s.iloc[-250:].min())
    return dict(symbol=g.symbol.iloc[0], name=g.name.iloc[0], industry=g.industry.iloc[0],
                linked=g.linked.iloc[0], last_date=last_d.strftime("%Y%m%d"),
                last=round(last_c, 2), streak=int(streak),
                ma20_60=float(ma20 / ma60 - 1) * 100, r20=float(r20),
                off_hi=round(last_c / hi250 * 100 - 100, 1),
                off_lo=round(last_c / lo250 * 100 - 100, 1),
                trigger=bool(streak >= TRIGGER_MONTHS))


def compute_breadth():
    import market_breadth_signal_20261205 as MB
    pv = MB.build_pivot()
    ma = pv.rolling(MA_WIN, min_periods=MA_WIN).mean()
    above = pv > ma
    nv = (ma.notna() & pv.notna()).sum(axis=1)
    b = (above.sum(axis=1) / nv.where(nv >= 500)).dropna()
    return b


def main():
    log("=== 产品价格拐点 × 市场宽度 双闸监测（零交易权）===")
    d = load_products()
    stats = [r for r in (compute_one(g) for _, g in d.groupby("symbol")) if r]
    df = pd.DataFrame(stats)
    log("品种状态 %d 个" % len(df))

    log("计算市场宽度…")
    b = compute_breadth()
    cur_b = float(b.iloc[-1] * 100)
    min60 = float(b.tail(60).min() * 100)
    log("宽度 %.1f%% / 近60日最低 %.1f%%" % (cur_b, min60))

    gate_open = cur_b >= BREADTH_GATE
    # 产品闸只在"已验证有效的配对"上判定，不用全部品种凑数
    df["有效配对"] = df.symbol.map(lambda x: VALID.get(x, (None, None))[0])
    df["配对IC"] = df.symbol.map(lambda x: VALID.get(x, (None, None))[1])
    df["无效原因"] = df.symbol.map(lambda x: INVALID_NOTE.get(x, ""))
    valid_trig = df[df["有效配对"].notna() & df.trigger]
    n_trig = len(valid_trig)

    # 机器可读状态（晨报等展示层唯一取数口；本脚本是双闸状态的计算唯一 owner）
    status = dict(
        updated=time.strftime("%Y-%m-%d %H:%M"),
        price_date=str(d.date.max()),
        breadth=round(cur_b, 1),
        breadth_min60=round(min60, 1),
        breadth_threshold=BREADTH_GATE,
        breadth_gate=bool(gate_open),
        valid_pairs_total=int(df["有效配对"].notna().sum()),
        valid_pairs_triggered=int(n_trig),
        product_gate=bool(n_trig > 0),
        triggered=[f"{r.name}→{r.有效配对}" for r in valid_trig.itertuples()],
        both_gates_open=bool(gate_open and n_trig > 0),
    )
    try:
        with open(r"D:\zcodesj\data\conch_gate_status_latest.json", "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)
        log("状态 JSON → data/conch_gate_status_latest.json")
    except Exception as e:
        log("[WARN] 状态 JSON 落盘失败: %s" % e)

    L = []
    L.append("# 产品价格拐点 × 市场宽度 双闸监测（%s 生成）\n" % time.strftime("%Y-%m-%d %H:%M"))
    L.append("> 零交易权监测。口径冻结：**拐点=最近3个自然月均价逐月环比>0**；"
             "宽度闸=宽度≥40%（海螺突破日 66.2%）。双闸全开才进入「海螺式候选」讨论。\n")

    L.append("## 一、总闸状态\n")
    L.append("| 闸门 | 当前 | 状态 |")
    L.append("|---|---|---|")
    L.append(f"| 宽度闸（≥40%） | {cur_b:.1f}% | {'开启' if gate_open else '关闭'} |")
    L.append(f"| 产品拐点闸（仅**已验证有效的4个配对**） | {n_trig}/4 个配对触发 | "
             f"{'开启' if n_trig > 0 else '关闭'} |")
    both = gate_open and n_trig > 0
    L.append(f"\n**双闸全开 = {'是' if both else '否'}**。"
             f"宽度距 40% 门槛 {BREADTH_GATE - cur_b:+.1f}pp；近60日最低 {min60:.1f}%。\n")
    L.append("**产品闸只认 2026-12-05 实测有效的 4 个配对**"
             "（螺纹钢/热卷→钢铁、焦煤→煤炭、铜→有色，IC 0.23~0.30）。"
             "其余品种对各自行业的 IC 不显著或反向，只作展示不作判据。\n")

    L.append("## 二、各品种状态\n")
    L.append("| 品种 | 最新日 | 最新价 | 连续改善月数 | 20日涨幅 | MA20/MA60 | 距一年高 | 距一年低 | 拐点 | 配对有效性 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in df.itertuples():
        if pd.notna(r.配对IC):
            valid = f"✔ →{r.有效配对} IC={r.配对IC:+.2f}"
        else:
            valid = "✘ " + (r.无效原因 if r.无效原因 else "无有效配对")
        L.append(f"| {r.name}({r.symbol}) | {r.last_date} | {r.last} | **{r.streak}** | "
                 f"{r.r20:+.1f}% | {r.ma20_60:+.1f}% | {r.off_hi:+.1f}% | {r.off_lo:+.1f}% | "
                 f"{'✔' if r.trigger else '—'} | {valid} |")
    L.append("\n注：动力煤期货 2022-12 后受限，数据止于该日；纯碱/尿素自 2019 年上市起。")
    L.append("主连换月跳价不影响月度均价环比。")
    L.append("\n**水泥/建材方向没有任何可用代理**：玻璃 IC=-0.03、纯碱 IC=-0.29、"
             "螺纹钢对建材 IC=+0.00、焦炭 IC=-0.01。本闸对水泥不成立，水泥只能靠行业数据人工跟踪。")

    L.append("\n## 三、结论\n")
    if not gate_open:
        L.append(f"- 宽度闸关闭（{cur_b:.1f}% < 40%）：**环境闸未开，任何产品信号暂不可执行**")
    if n_trig:
        L.append("- 已触发的有效配对：" + ", ".join(
            "%s→%s" % (r.name, r.有效配对) for r in valid_trig.itertuples()))
    else:
        L.append("- 4 个有效配对均未满足「连续3月环比改善」：产品闸关闭")
    L.append("- 相关标的名单见 conch_analog_active / shadow_cycle_pbv1_latest（记录用，非买入理由）")

    md = "\n".join(L)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    log("→ %s" % OUT_MD)
    print(md)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
