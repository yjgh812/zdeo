#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""decile_amount_check.py — 成交额十分位等权组合独立复核（2026-11-28）

出处: reports/STOCK_RISE_LAW_LEDGER_20261128.md §3.3（个股上涨规律总账 v2.1）
目的: 回答"越冷门的股票是否越容易涨"。每月末把全市场非 ST 股票按过去 20 个交易日
      平均成交额从低到高分十档, 每档等权买入、持约 20 个交易日、下次月末换仓,
      对比全市场等权基准。
写法: 长表 groupby 路径（逐只股票按自身行序计算）, 刻意不同于总账主实现的宽表矩阵路径,
      两者互为校验。
口径: 主板+创业板; 用项目身份表(stock_info.instrument_type='stock')剔除非股票代码——qfq 行情表 code 不带市场后缀,
      沪市指数与深市股票共用号段, 仅按前缀筛会混进约 100 个指数序列; 剔除 ST 类（近 250 行内单日涨跌幅从未
      超过 5.2% 的视为 ST, 行情库无历史名称）; 剔除上市不满一年; T+1 开盘买入, 持至该股第 20 行收盘;
      T+1 一字涨停（买不到）剔除; 换手费 = 费率 × 换手率（换手率按股票代码重合度计算）。
用法: python analysis/stock_rise_law_20261128/decile_amount_check.py [--end 20261001] [--cost 0.003]
只读: 仅以 mode=ro 打开 qfq 行情库与身份库; 只向标准输出打印, 不写任何文件, 零交易权。
验证: 2026-11-28 实跑 --end 20261001 --cost 0.003: 剔除非股票代码 251,007 行, 117 次调仓, 基准年化 +6.40%,
      最冷档年化 +16.38%, 最热档年化 -9.08%, 十档逐级单调。
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
IDENT_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"   # stock_info = 项目唯一股票身份表
PREFIXES = ("000", "001", "002", "003", "300", "301", "600", "601", "603", "605")
LOAD_FROM = "20150601"
START = "2017-01-01"
ST_ABS_RET = 0.052          # 近 250 行内 |单日涨跌幅| 最大值不超过它 => 视为 ST 类（5% 涨跌停）
MIN_HISTORY_ROWS = 240      # 近 250 行里至少要有这么多行有成交
UNBUYABLE_SLACK = 0.003     # T+1 开盘涨幅 >= 涨停线 - 0.003 => 一字涨停, 买不到


def real_stock_codes() -> set:
    """项目身份表里 instrument_type='stock' 的代码。
    qfq 行情表的 code 不带市场后缀, 沪市指数（如 000300、000022）与深市股票共用号段,
    仅按前缀筛会混进约 100 个指数序列（它们日成交额几十到几百亿, 会落进最热档）, 必须用身份表剔除。
    身份表打不开时 fail-closed: 宁可不算, 也不把指数当股票。"""
    con = sqlite3.connect("file:%s?mode=ro" % IDENT_DB, uri=True)
    try:
        rows = con.execute("SELECT code FROM stock_info WHERE lower(trim(instrument_type))='stock'").fetchall()
    finally:
        con.close()
    if not rows:
        raise RuntimeError("[FAIL-CLOSED] stock_info 未返回任何股票代码: %s" % IDENT_DB)
    return {str(r[0]) for r in rows}


def load_rows() -> pd.DataFrame:
    con = sqlite3.connect("file:%s?mode=ro" % QFQ_DB, uri=True)
    try:
        ph = ",".join("?" * len(PREFIXES))
        df = pd.read_sql(
            "SELECT code, date, open, close, volume, amount FROM stock_daily_meta_qfq "
            "WHERE date >= ? AND length(code)=6 AND substr(code,1,3) IN (%s)" % ph,
            con, params=(LOAD_FROM,) + PREFIXES)
    finally:
        con.close()
    n0 = len(df)
    stocks = real_stock_codes()
    df = df[df["code"].isin(stocks)]
    print("[身份表] 剔除非股票代码 %d 行 (剩 %s 行)" % (n0 - len(df), format(len(df), ",")))
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    return df.sort_values(["code", "date"]).reset_index(drop=True)


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("code", sort=False)
    df["r1"] = df["close"] / g["close"].shift(1) - 1
    traded = (df["volume"] > 0).astype(float)
    df["n_traded"] = traded.groupby(df["code"], sort=False).rolling(250, min_periods=250).sum().reset_index(level=0, drop=True)
    df["max_abs_r"] = g["r1"].apply(lambda s: s.abs().rolling(250, min_periods=200).max()).reset_index(level=0, drop=True)
    df["amt20"] = g["amount"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["fwd20"] = g["close"].shift(-20) / g["open"].shift(-1) - 1
    df["gap_open1"] = g["open"].shift(-1) / df["close"] - 1
    lim = np.where(df["code"].str[:3].isin(["300", "301"]).values
                   & (df["date"] >= pd.Timestamp("2020-08-24")).values, 0.20, 0.10)
    df["unbuyable"] = df["gap_open1"].values >= lim - UNBUYABLE_SLACK
    return df


def filter_universe(df: pd.DataFrame, start: str) -> pd.DataFrame:
    m = ((df["date"] >= pd.Timestamp(start)) & (df["n_traded"] >= MIN_HISTORY_ROWS)
         & (df["max_abs_r"] > ST_ABS_RET) & df["amt20"].notna() & df["fwd20"].notna() & ~df["unbuyable"])
    return df[m].copy()


def month_ends(dates: np.ndarray, end: str | None) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(pd.unique(dates))
    if end:
        idx = idx[idx <= pd.Timestamp(end)]
    s = pd.Series(idx)
    return pd.DatetimeIndex(s.groupby([s.dt.year, s.dt.month]).max().values)


def backtest(df: pd.DataFrame, cost: float) -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    """月末等权组合; 返回 (基准净值序列, {十分位: 净值序列})。"""
    rows, prev = [], None
    for dt, z in df.groupby("date"):
        cur = set(z["code"])
        turn = _turnover(prev, cur)
        rows.append((dt, z["fwd20"].mean() - cost * turn, len(z), np.nan, np.nan, np.nan))
        prev = cur
    base = pd.DataFrame(rows, columns=["date", "net", "n", "med", "win", "amt"]).set_index("date")
    ports = {}
    for k in range(1, 11):
        rows, prev = [], None
        for dt, z in df[df["dec"] == k].groupby("date"):
            cur = set(z["code"])
            turn = _turnover(prev, cur)
            rows.append((dt, z["fwd20"].mean() - cost * turn, len(z), z["fwd20"].median(),
                         (z["fwd20"] > 0).mean(), np.median(z["amount"])))
            prev = cur
        ports[k] = pd.DataFrame(rows, columns=["date", "net", "n", "med", "win", "amt"]).set_index("date")
    return base, ports


def _turnover(prev: set | None, cur: set) -> float:
    if not prev:
        return 1.0
    common = len(cur & prev)
    return 0.5 * ((len(cur) - common) / len(cur) + (len(prev) - common) / len(prev))


def _stats(p: pd.DataFrame) -> dict:
    eq = (1 + p["net"]).cumprod()
    return {"月数": len(p), "平均持股": int(p["n"].mean()), "总收益%": (eq.iloc[-1] - 1) * 100,
            "年化%": (eq.iloc[-1] ** (12 / len(p)) - 1) * 100, "最大回撤%": (eq / eq.cummax() - 1).min() * 100}


def _yearly(p: pd.DataFrame) -> pd.Series:
    return (1 + p["net"]).groupby(p.index.year).prod() - 1


def main() -> int:
    ap = argparse.ArgumentParser(description="成交额十分位等权组合独立复核（只读, 只打印）")
    ap.add_argument("--end", default="20261001", help="最后一次调仓的月末不晚于该日 (YYYYMMDD)")
    ap.add_argument("--cost", type=float, default=0.003, help="单位换手的费率")
    args = ap.parse_args()
    t0 = time.time()

    df = add_features(load_rows())
    print("[%.0fs] 载入 %s 行" % (time.time() - t0, format(len(df), ",")))
    df = filter_universe(df, START)
    me = month_ends(df["date"].values, args.end)
    df = df[df["date"].isin(me)]
    if df["date"].empty:
        print("[FAIL-CLOSED] 调仓月末为空: 检查 --end 与行情库覆盖", file=sys.stderr)
        return 2
    df["dec"] = np.ceil(df.groupby("date")["amt20"].rank(pct=True) * 10).clip(upper=10).astype(int)
    print("[%.0fs] 有效样本 %s 行, 调仓月末 %d 个 (%s ~ %s)"
          % (time.time() - t0, format(len(df), ","), len(me), me[0].date(), me[-1].date()))

    base, ports = backtest(df, args.cost)
    print("\n基准(全市场等权): " + "  ".join("%s=%s" % kv for kv in _stats(base).items()))
    rows = []
    for k in range(1, 11):
        p = ports[k]
        ex = (p["net"] - base["net"]).dropna()
        rel = (_yearly(p) - _yearly(base)) * 100
        rows.append({"十分位(1冷)": k, **_stats(p), "日成交额中位(万元)": p["amt"].median() / 1e4,
                     "月均收益%": p["net"].mean() * 100, "月度中位收益%": p["med"].median() * 100,
                     "月上涨概率%": p["win"].mean() * 100, "月超额": ex.mean() * 100,
                     "月超额t": ex.mean() / ex.std() * np.sqrt(len(ex)), "跑赢基准年数": int((rel > 0).sum()),
                     **{str(y): v for y, v in rel.items()}})
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 40)
    print("\n成交额十分位等权组合 (费率 %.3f; 逐年列为相对基准的差值%%):" % args.cost)
    print(pd.DataFrame(rows).set_index("十分位(1冷)").round(2).to_string())
    print("\n逐年%% (全市场 | 最冷 | 最热): " + " | ".join(
        "%d:%+.1f/%+.1f/%+.1f" % (y, a * 100, b * 100, c * 100) for y, a, b, c in
        zip(_yearly(base).index, _yearly(base).values, _yearly(ports[1]).reindex(_yearly(base).index).values,
            _yearly(ports[10]).reindex(_yearly(base).index).values)))
    print("\n[%.0fs] DONE" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
