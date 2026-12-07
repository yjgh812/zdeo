# -*- coding: utf-8 -*-
"""阶段突破扫描器 — 按「行业周期 + 个股阶段」选股（零交易权，呈现层）。

主人框架（2026-12-05 口述，海螺水泥 600585 为范例）:
  底部区域 → 突破 → 上涨阶段 → 下跌阶段，要的是「进入上涨阶段」

历史验证（842万样本，2014-2026，未来120日）:
  全市场基准                +4.34%
  行业250日动量>20% + 个股刚突破MA250   +6.06%  (+1.72pp)  ← 最优
  行业动量 15%/10%/5% + 突破            +5.81/+5.46/+5.12%
  ↑ 行业向下 + 个股突破                  +1.71%  (-2.63pp)  ← 假突破陷阱

阶段定义（沿用范例的口径）:
  下跌阶段   收盘<MA250 且 MA250 下行
  底部/修复  收盘<MA250 但 MA250 走平/上行
  突破       收盘刚站上 MA250（1.00<close/MA250<=1.15）
  上涨阶段   收盘>MA250 且 MA250 上行 且 close/MA250>1.15
  顶部/滞涨  收盘>MA250 但 MA250 走平/下行

用法:
  python stage_breakout_scan.py                 # 默认最新交易日
  python stage_breakout_scan.py --date 20261204
  python stage_breakout_scan.py --mom-min 0.10  # 放宽行业动量门槛
产出:
  data/stage_breakout_{date}.csv
  data/stage_breakout_brief_latest.txt
"""
import os
import sys
import time

sys.path.insert(0, r"D:\zcodesj")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
OUT_DIR = r"D:\zcodesj\data"
LOOKBACK_YEARS = 2          # 取2年数据足够算250日动量
MA_WIN = 250
BREAK_MAX_RATIO = 1.15      # 刚突破上限
MA_SLOPE_WIN = 60


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def load_px(target: str) -> pd.DataFrame:
    import sqlite3
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    try:
        df = pd.read_sql(
            "SELECT date, code, close, amount FROM stock_daily_meta_qfq "
            "WHERE date >= ? AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')",
            con, params=(str(int(target) - LOOKBACK_YEARS * 10000),))
    finally:
        con.close()
    df["date"] = df["date"].astype(str)
    return df.sort_values(["code", "date"])


def load_industry() -> pd.DataFrame:
    import sqlite3
    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    try:
        im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    finally:
        con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    return im.drop_duplicates("code").set_index("code")["l1"]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--mom-min", type=float, default=0.10, help="行业250日动量门槛，默认0.10")
    ap.add_argument("--price-min", type=float, default=3.0)
    ap.add_argument("--price-max", type=float, default=30.0)
    ap.add_argument("--amount-min", type=float, default=1e8, help="成交额下限，默认1亿")
    args = ap.parse_args()

    # 构造性死亡路径修复(2026-12-08实锤): 不传--date时load_px("20991231")查2097+数据恒空=0行,
    # 12-05接线后定时段从未成功过。改为主流程先从库内取最新日期再取数, 默认=最新交易日, 库空fail-loud。
    import sqlite3
    _con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    _row = _con.execute("SELECT MAX(date) FROM stock_daily_meta_qfq WHERE "
                        "(code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')").fetchone()
    _con.close()
    if _row and _row[0]:
        target = str(int(_row[0]))
        px = load_px(target)
    else:
        log("qfq库空, 无法定目标日, fail-loud退出")
        sys.exit(2)
    px = px[px["date"] <= target]
    log(f"目标日 {target} | 数据 {len(px)} 行")

    ind_map = load_industry()
    px["行业"] = px["code"].map(ind_map)

    g = px.groupby("code", group_keys=False)
    px["ma250"] = g["close"].transform(lambda z: z.rolling(MA_WIN, min_periods=200).mean())
    px["ma250_ago"] = g["ma250"].shift(MA_SLOPE_WIN)
    px["low250"] = g["close"].transform(lambda z: z.rolling(MA_WIN, min_periods=200).min())
    px["ratio"] = px["close"] / px["ma250"]
    px["ma_slope"] = px["ma250"] / px["ma250_ago"] - 1

    # 行业 250 日动量（行业等权收盘的累计收益）
    ind_close = px.groupby(["date", "行业"])["close"].mean().reset_index()
    ind_close["ret"] = ind_close.groupby("行业")["close"].pct_change()
    ind_close["mom250"] = ind_close.groupby("行业")["ret"].transform(
        lambda z: (1 + z).rolling(MA_WIN, min_periods=200).apply(np.prod, raw=True) - 1)
    mom_today = ind_close[ind_close["date"] == target].set_index("行业")["mom250"].dropna()

    today = px[px["date"] == target].copy()
    today["行业动量"] = today["行业"].map(mom_today)
    today["距低点%"] = (today["close"] / today["low250"] - 1) * 100

    def stage(r):
        if pd.isna(r["ratio"]) or pd.isna(r["ma_slope"]):
            return "数据不足"
        if r["ratio"] <= 1.0:
            return "下跌阶段" if r["ma_slope"] < 0 else "底部/修复"
        if r["ratio"] <= BREAK_MAX_RATIO:
            return "突破"
        return "上涨阶段" if r["ma_slope"] > 0 else "顶部/滞涨"

    today["阶段"] = today.apply(stage, axis=1)

    # 候选: 强行业 + 突破 + 价格/流动性
    f = today[
        (today["行业动量"] > args.mom_min)
        & (today["阶段"] == "突破")
        & today["close"].between(args.price_min, args.price_max)
        & (today["amount"] >= args.amount_min)
    ].copy()
    f["成交亿"] = (f["amount"] / 1e8).round(1)
    f["价/MA250"] = f["ratio"].round(3)
    f = f.sort_values(["行业动量", "成交亿"], ascending=[False, False])
    cols = ["code", "行业", "阶段", "close", "价/MA250", "行业动量", "距低点%", "成交亿"]

    os.makedirs(OUT_DIR, exist_ok=True)
    out_csv = os.path.join(OUT_DIR, f"stage_breakout_{target}.csv")
    f[cols].to_csv(out_csv, index=False, encoding="utf-8-sig")

    # 简报
    lines = [f"[阶段突破扫描] {target}"]
    lines.append(f"行业动量门槛={args.mom_min:.0%} | 价格{args.price_min:.0f}~{args.price_max:.0f} | "
                 f"成交≥{args.amount_min/1e8:.0f}亿")
    lines.append("")
    lines.append("== 行业250日动量排名 ==")
    for k, v in mom_today.sort_values(ascending=False).head(10).items():
        lines.append(f"  {k:8s} {v*100:+7.1f}%")
    lines.append("")
    lines.append(f"== 候选（强行业 ∧ 突破 ∧ 价格/流动性）：{len(f)} 只 ==")
    if len(f):
        for _, r in f.head(20).iterrows():
            lines.append(
                f"  {r['code']} {r['行业']:8s} 价{r['close']:6.2f} "
                f"价/MA250={r['价/MA250']:.3f} 距低点{r['距低点%']:.0f}% "
                f"成交{r['成交亿']:5.1f}亿")
    else:
        lines.append("  无候选（当前无行业跨过动量门槛，或个股未处于突破阶段）")
    lines.append("")
    lines.append("口径提示: 历史验证 行业动量>20%+突破 → 未来120日超额+1.72pp；")
    lines.append("          行业向下+突破 → -2.63pp（假突破陷阱）。若行业动量全为负，属整体弱势。")

    brief = os.path.join(OUT_DIR, "stage_breakout_brief_latest.txt")
    with open(brief, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))

    log(f"候选 {len(f)} 只 → {out_csv}")
    log(f"简报 → {brief}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
