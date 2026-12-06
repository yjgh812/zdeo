# -*- coding: utf-8 -*-
"""外部材料个股事实断言核验工具（数据源降级链 + 通用原语 + CLI）。

背景：外部材料核验已至第十七批，「个股K线事实断言」反复出现。本工具沉淀
material17_factcheck_20261206.py（台账四百九十四）的通用原语与数据源降级链，
后续批次核验直接调用，不再逐批手写一次性脚本。

数据源降级链（含 2026-12-06 实测坑位记录，台账四百九十四/四百九十五）：
  adjust=qfq（结构与回撤类断言，默认）:
    1. qfq 库 dragon_quant_qfq.db（2016-01 起；百亚 sz003006 等部分票不在库内）
    2. baostock 前复权（在线兜底；复权健康，海螺 600585 2014-2017 实测通过）
  adjust=raw（绝对价位类断言）:
    1. 本地 tdx vipdoc .day（不复权；2026-12-06 实测 sz003006.day 存在——
       台账四百九十四所记「vipdoc 无百亚」系当时误用错误代码 003967 查询所致，本轮修正）
    2. baostock 不复权（在线兜底）
  westock MCP：复权与月K聚合对高分红老股失真（出现负价格），不进入本降级链；
  MCP-only 通道由核验 agent 在会话层手工调用，不固化进脚本。

原语（对齐四百九十四实测口径）：
  mdd          区间最大回撤（先高后低）
  range        区间高低点与振幅
  cross_ma250  窗口内首次收盘上穿年线（MA250 需前置数据，自动多拉 400 日）
  stand_days   窗口内最长连续收盘站上某价位的天数与起始日

用法：
  python analysis/material_factcheck_lib.py <code> mdd         --start YYYYMMDD --end YYYYMMDD [--adjust qfq|raw]
  python analysis/material_factcheck_lib.py <code> range       --start YYYYMMDD --end YYYYMMDD [--adjust qfq|raw]
  python analysis/material_factcheck_lib.py <code> cross_ma250 --start YYYYMMDD --end YYYYMMDD [--adjust qfq|raw]
  python analysis/material_factcheck_lib.py <code> stand_days  --start YYYYMMDD --end YYYYMMDD --price X [--adjust qfq|raw]
  python analysis/material_factcheck_lib.py --selftest   # 用台账四百九十四 5 个已核验断言做回归
"""
import argparse
import os
import sqlite3
import sys

import numpy as np
import pandas as pd

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
VIPDOC = r"D:\anzhuang\tdx\vipdoc"
PRE_MA250 = 400  # cross_ma250 前置数据余量（MA250 完整窗口 + 缓冲）

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _market(code: str) -> str:
    code = str(code).zfill(6)
    return "sh" if code[0] == "6" else "bs_sz"[int(code[0] in "03") * 3:][:2]


def _fmt_code(code: str) -> str:
    return str(code).zfill(6)


# ---------------------------------------------------------------- 数据源 1：qfq 库
def _load_qfq_db(code: str, start: str, end: str):
    if not os.path.exists(QFQ_DB):
        return None
    try:
        con = sqlite3.connect(f"file:{QFQ_DB}?mode=ro", uri=True)
        df = pd.read_sql(
            "SELECT date, close FROM stock_daily_meta_qfq WHERE code=? AND date>=? AND date<=? ORDER BY date",
            con, params=(_fmt_code(code), start, end))
        con.close()
    except Exception:
        return None
    if df.empty:
        return None
    s = df.set_index("date")["close"].astype(float)
    s.index = s.index.astype(str)
    return s


# ---------------------------------------------------------------- 数据源 2：tdx vipdoc（不复权）
def _load_vipdoc_ohlc(code: str, start: str, end: str):
    """vipdoc OHLC 全价（真不复权）。返回 DataFrame[open,high,low,close] 或 None。"""
    m = _market(code)
    path = os.path.join(VIPDOC, m, "lday", f"{m}{_fmt_code(code)}.day")
    if not os.path.exists(path):
        return None
    raw = np.fromfile(path, dtype=np.dtype([
        ("date", "<u4"), ("open", "<u4"), ("high", "<u4"),
        ("low", "<u4"), ("close", "<u4"), ("amount", "<f4"),
        ("volume", "<u4"), ("_", "<u4")]))
    df = pd.DataFrame({
        "date": raw["date"].astype(str),
        "open": raw["open"] / 100.0,   # .day 价格=整数×0.01 元
        "high": raw["high"] / 100.0,
        "low": raw["low"] / 100.0,
        "close": raw["close"] / 100.0,
        "amount": raw["amount"],       # 原始单位（量比=比率，量纲抵消）
    })
    df = df[(df.date >= start) & (df.date <= end) & (df.close > 0)]
    if df.empty:
        return None
    return df.set_index("date")


def _load_vipdoc(code: str, start: str, end: str):
    """兼容接口：vipdoc 收盘序列。"""
    df = _load_vipdoc_ohlc(code, start, end)
    if df is None:
        return None
    return df["close"]


# ---------------------------------------------------------------- 数据源 3：baostock
def _load_baostock(code: str, start: str, end: str, adjust: str, fields: str = "date,close"):
    import baostock as bs
    m = _market(code)
    c = f"{m}.{_fmt_code(code)}"
    flag = "2" if adjust == "qfq" else "3"
    lg = bs.login()
    if lg.error_code != "0":
        raise RuntimeError(f"baostock login 失败: {lg.error_msg}")
    try:
        rs = bs.query_history_k_data_plus(c, fields, start_date=f"{start[:4]}-{start[4:6]}-{start[6:]}",
                                          end_date=f"{end[:4]}-{end[4:6]}-{end[6:]}",
                                          frequency="d", adjustflag=flag)
        rows = []
        while rs.error_code == "0" and rs.next():
            rows.append(rs.get_row_data())
    finally:
        bs.logout()
    cols = fields.split(",")
    df = pd.DataFrame(rows, columns=cols)
    if df.empty:
        return None
    for cnum in cols[1:]:
        df[cnum] = pd.to_numeric(df[cnum], errors="coerce")
    df = df.dropna().set_index("date")
    df.index = df.index.str.replace("-", "")
    return df[cols[1:]].astype(float) if len(cols) > 2 else df[cols[1]]


# ---------------------------------------------------------------- v2 新增：盘中极值与单日涨幅（第十八批口径）
def _load_ohlc_any(code: str, start: str, end: str, adjust: str = "raw"):
    """OHLC 数据源降级链：vipdoc（仅 raw）→ baostock。返回 (DataFrame, source_tag)。"""
    if adjust == "raw":
        df = _load_vipdoc_ohlc(code, start, end)
        if df is not None:
            return df, "vipdoc_raw"
    df = _load_baostock(code, start, end, adjust, fields="date,high,low,close")
    if df is not None:
        return df, f"baostock_{adjust}"
    raise RuntimeError(f"{code} OHLC 全数据源无数据")


def extreme(code: str, start: str, end: str, kind: str = "high", adjust: str = "raw"):
    """区间盘中极值（材料核验常用口径=盘中最高/最低价+不复权；台账四百九十七）。"""
    col = {"high": "high", "low": "low"}[kind]
    df, src = _load_ohlc_any(code, start, end, adjust)
    if kind == "high":
        d = df[col].idxmax()
    else:
        d = df[col].idxmin()
    return dict(price=float(df.loc[d, col]), date=d, source=src)


def day_pct(code: str, date: str, adjust: str = "raw"):
    """单日收盘涨幅（较前一交易日收盘）。"""
    ts = pd.Timestamp(date)
    pre = (ts - pd.Timedelta(days=10)).strftime("%Y%m%d")
    df, src = _load_ohlc_any(code, pre, date, adjust)
    if date not in df.index or len(df) < 2:
        raise RuntimeError(f"{code} {date}: 单日数据不足")
    i = df.index.get_loc(date)
    pc = float(df["close"].iloc[i - 1])
    c = float(df["close"].iloc[i])
    return dict(pct=(c / pc - 1) * 100, close=c, prev_close=pc, source=src)


def load_close(code: str, start: str, end: str, adjust: str = "qfq"):
    """按降级链取收盘序列；返回 (Series, source_tag)。全链失败抛 RuntimeError。"""
    code = _fmt_code(code)
    if adjust == "qfq":
        s = _load_qfq_db(code, start, end)
        if s is not None:
            return s, "qfq_db"
        s = _load_baostock(code, start, end, "qfq")
        if s is not None:
            return s, "baostock_qfq"
    elif adjust == "raw":
        s = _load_vipdoc(code, start, end)
        if s is not None:
            return s, "vipdoc_raw"
        s = _load_baostock(code, start, end, "raw")
        if s is not None:
            return s, "baostock_raw"
    raise RuntimeError(f"{code} {adjust}: 全数据源无数据（qfq库/vipdoc/baostock 均未命中）")


# ---------------------------------------------------------------- 原语
def max_drawdown(s: pd.Series):
    """区间内先高后低的最大回撤。返回 dict。"""
    peak = float("nan")
    peak_d = trough_d = None
    peak_v = trough_v = float("nan")
    mdd = 0.0
    cur_peak_d = None
    cur_peak = float("-inf")
    for d, v in s.items():
        v = float(v)
        if v > cur_peak:
            cur_peak, cur_peak_d = v, d
        dd = 1 - v / cur_peak
        if dd > mdd:
            mdd, peak_d, trough_d = dd, cur_peak_d, d
            peak_v, trough_v = cur_peak, v
    return dict(mdd=mdd, peak_date=peak_d, peak=peak_v, trough_date=trough_d, trough=trough_v)


def range_stats(s: pd.Series):
    hi, lo = float(s.max()), float(s.min())
    return dict(high=hi, high_date=s.idxmax(), low=lo, low_date=s.idxmin(),
                amplitude=hi / lo - 1 if lo > 0 else float("nan"))


def first_cross_above_ma250(s: pd.Series, d0: str, d1: str):
    """窗口 [d0,d1] 内首次收盘上穿年线（前日<=MA250 且当日>MA250）。
    守卫：窗口首日之前数据不足 250 行时返回 None（MA250 截断偏差，需换全史源）。"""
    if s.index.get_loc(d0) < 250:
        print("[警告] 窗口首日前数据不足 250 行，MA250 截断偏差——请用全史源（如 baostock）重跑")
        return None
    ma = s.rolling(250, min_periods=250).mean()
    above = (s > ma) & ma.notna()
    cross = above & ~above.shift(1).fillna(True).astype(bool)
    win = cross.loc[d0:d1]
    win = win[win]  # 只保留 True——否则 index[0] 会无条件返回窗口首日（2026-12-06 自测揪出）
    return win.index[0] if len(win) else None


def longest_stand_above(s: pd.Series, d0: str, d1: str, price: float):
    """窗口 [d0,d1] 内最长连续收盘站上 price 的天数与起始日（按交易日相邻计连续）。
    中断（收盘≤price）必须清零——否则"最长连续"会变成链式累加的总站上天数
    （2026-12-06 十九批核验揪出：百亚 2024 夏段 bug 值 54 日 → 修复后真值见 selftest 4）。"""
    win = s.loc[d0:d1]
    best = cur = 0
    best_start = cur_start = None
    prev_d = None
    for d, v in win.items():
        ok = float(v) > price
        adjacent = prev_d is not None and (pd.Timestamp(d) - pd.Timestamp(prev_d)).days <= 6
        if ok:
            cur = cur + 1 if (ok and adjacent and cur) else 1
            if cur == 1:
                cur_start = d
            if cur > best:
                best, best_start = cur, cur_start
        else:
            cur = 0
            cur_start = None
        prev_d = d
    return dict(days=best, start_date=best_start)


def vol_ratio(code: str, date: str, adjust: str = "raw"):
    """单日量比 = 当日成交额 ÷ 含当日的前 20 个交易日均额（对齐项目冻结口径，台账四百八十七）。
    数据源：vipdoc amount（元）→ baostock amount。"""
    ts = pd.Timestamp(date)
    pre = (ts - pd.Timedelta(days=40)).strftime("%Y%m%d")
    if adjust == "raw":
        df = _load_vipdoc_ohlc(code, pre, date)
        if df is not None:
            # 量比=比率：分子分母同源同量纲（vipdoc amount=f4 原始单位），量纲抵消
            am = df["amount"]
            i = df.index.get_loc(date)
            win = am.iloc[max(0, i - 19):i + 1]
            return dict(ratio=float(am.iloc[i] / win.mean()), source="vipdoc_raw",
                        day_amount=float(am.iloc[i]), win_mean=float(win.mean()))
    import baostock as bs
    m = _market(code)
    lg = bs.login()
    if lg.error_code != "0":
        raise RuntimeError(f"baostock login 失败: {lg.error_msg}")
    try:
        rs = bs.query_history_k_data_plus(f"{m}.{_fmt_code(code)}", "date,amount",
                                          start_date=f"{pre[:4]}-{pre[4:6]}-{pre[6:]}",
                                          end_date=f"{date[:4]}-{date[4:6]}-{date[6:]}",
                                          frequency="d", adjustflag="3")
        rows = []
        while rs.error_code == "0" and rs.next():
            rows.append(rs.get_row_data())
    finally:
        bs.logout()
    df = pd.DataFrame(rows, columns=["date", "amount"])
    if df.empty:
        raise RuntimeError(f"{code} {date}: 量比数据源无数据")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = df.dropna().set_index("date")
    df.index = df.index.str.replace("-", "")
    i = df.index.get_loc(date)
    win = df["amount"].iloc[max(0, i - 19):i + 1]
    return dict(ratio=float(df["amount"].iloc[i] / win.mean()), source="baostock_raw",
                day_amount=float(df["amount"].iloc[i]), win_mean=float(win.mean()))


# ---------------------------------------------------------------- v2.1 新增：结构类断言原语（低点序列/周期振幅，源自五百零四）
def _period_key(d: str, freq: str) -> str:
    if freq == "Y":
        return d[:4]
    if freq == "M":
        return d[:6]
    return f"{d[:4]}Q{(int(d[4:6]) - 1) // 3 + 1}"  # Q


def lows_by_period(code: str, d0: str, d1: str, freq: str = "Q", adjust: str = "raw"):
    """按周期分段的盘中低点序列——核验「底部抬高/降低」类结构断言。
    返回 DataFrame[period, low]（按周期升序）。"""
    df = _load_ohlc_any(code, d0, d1, adjust)[0]
    df = df.copy()
    df["p"] = [_period_key(d, freq) for d in df.index]
    return df.groupby("p")["low"].min().to_frame()


def amp_by_period(code: str, d0: str, d1: str, freq: str = "Y", adjust: str = "raw"):
    """按周期分段的振幅序列——核验「收敛/发散」类结构断言。
    返回 DataFrame[period, hi, lo, amp_pct]（amp_pct=(hi/lo-1)*100）。"""
    df = _load_ohlc_any(code, d0, d1, adjust)[0]
    df = df.copy()
    df["p"] = [_period_key(d, freq) for d in df.index]
    g = df.groupby("p").agg(hi=("high", "max"), lo=("low", "min"))
    g["amp_pct"] = ((g["hi"] / g["lo"] - 1) * 100).round(1)
    return g.round(2)


# ---------------------------------------------------------------- CLI
def main():
    if "--selftest" in sys.argv:
        return selftest()
    ap = argparse.ArgumentParser(description="外部材料个股事实断言核验工具")
    ap.add_argument("code")
    ap.add_argument("action", choices=["mdd", "range", "cross_ma250", "stand_days", "extreme", "day_pct", "vol_ratio", "lows_seq", "amp_seq"])
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--price", type=float, default=None)
    ap.add_argument("--kind", choices=["high", "low"], default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--freq", choices=["Q", "M", "Y"], default="Q")
    ap.add_argument("--adjust", choices=["qfq", "raw"], default="qfq")
    a = ap.parse_args()
    if a.action == "extreme":
        if a.kind is None:
            ap.error("extreme 需要 --kind high|low")
        r = extreme(a.code, a.start, a.end, a.kind, a.adjust)
        print(f"[数据源] {r['source']} | 区间盘中{a.kind}: {r['price']:.2f}（{r['date']}）")
        return
    if a.action == "day_pct":
        if a.date is None:
            ap.error("day_pct 需要 --date YYYYMMDD")
        r = day_pct(a.code, a.date, a.adjust)
        print(f"[数据源] {r['source']} | {a.date} 收盘 {r['close']:.2f}，较前收 {r['prev_close']:.2f} 涨幅 {r['pct']:+.2f}%")
        return
    if a.action == "vol_ratio":
        if a.date is None:
            ap.error("vol_ratio 需要 --date YYYYMMDD")
        r = vol_ratio(a.code, a.date, a.adjust)
        print(f"[数据源] {r['source']} | {a.date} 量比 {r['ratio']:.2f}（当日额 {r['day_amount']/1e8:.3f}亿 ÷ 含当日前20日均 {r['win_mean']/1e8:.3f}亿）")
        return
    if a.action == "lows_seq":
        print(f"[数据源] vipdoc/baostock | {a.code} {a.start}~{a.end} 按{a.freq}分段盘中低点序列：")
        print(lows_by_period(a.code, a.start, a.end, a.freq, a.adjust).to_string())
        return
    if a.action == "amp_seq":
        print(f"[数据源] vipdoc/baostock | {a.code} {a.start}~{a.end} 按{a.freq}分段振幅序列：")
        print(amp_by_period(a.code, a.start, a.end, a.freq, a.adjust).to_string())
        return
    need_pre = a.action == "cross_ma250"
    s, src = load_close(a.code, (a.start if not need_pre else _shift_back(a.start, PRE_MA250)),
                        a.end, a.adjust)
    print(f"[数据源] {src} | {a.code} {a.start}~{a.end} adjust={a.adjust} n={len(s)}")
    if a.action == "mdd":
        r = max_drawdown(s)
        print(f"最大回撤 {r['mdd']*100:.1f}%  峰 {r['peak_date']}={r['peak']:.2f} → 谷 {r['trough_date']}={r['trough']:.2f}")
    elif a.action == "range":
        r = range_stats(s)
        print(f"高 {r['high']:.2f}（{r['high_date']}）/ 低 {r['low']:.2f}（{r['low_date']}）/ 振幅 {r['amplitude']*100:.1f}%")
    elif a.action == "cross_ma250":
        d = first_cross_above_ma250(s, a.start, a.end)
        print(f"首次收盘上穿年线：{d if d else '窗口内无上穿'}")
    elif a.action == "stand_days":
        if a.price is None:
            ap.error("stand_days 需要 --price")
        r = longest_stand_above(s, a.start, a.end, a.price)
        print(f"最长连续收盘站上 {a.price}：{r['days']} 个交易日（始 {r['start_date']}）")


def _shift_back(d: str, n: int) -> str:
    ts = pd.Timestamp(d) - pd.Timedelta(days=int(n * 1.6))
    return ts.strftime("%Y%m%d")


# ---------------------------------------------------------------- 回归验收（对照台账四百九十四实测值）
def selftest():
    import math
    ok_all = True

    def chk(name, cond, detail=""):
        nonlocal ok_all
        ok_all = ok_all and bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")

    print("自测 1/9：运达 300440 mdd 2018-2024（qfq）— 期望 ≈65.4%，峰 20200422/谷 20240207（真运达，四百九十七自纠后口径）")
    s, src = load_close("300440", "20180101", "20241231", "qfq")
    r = max_drawdown(s)
    chk("mdd≈65.4%", abs(r["mdd"] * 100 - 65.4) < 0.5, f"实测 {r['mdd']*100:.1f}% src={src}")
    chk("谷 20240207", r["trough_date"] == "20240207", f"实测 谷{r['trough_date']} 峰{r['peak_date']}")

    print("自测 2/9：海螺 600585 cross_ma250 2016H2（baostock qfq 全史）— 期望 2016-07-25 首次上穿（08-08 为二次站稳）")
    s2 = _load_baostock("600585", "20141001", "20161231", "qfq")
    d = first_cross_above_ma250(s2, "20160701", "20161231")
    chk("上穿日存在", d is not None, f"实测 {d} src=baostock_qfq")
    chk("上穿日=20160725", d == "20160725", f"实测 {d}")

    print("自测 3/9：百亚 003006 range 2023（raw=vipdoc 真不复权）— 期望最高≈20.01")
    s, src = load_close("003006", "20230101", "20231231", "raw")
    r = range_stats(s)
    chk("2023 最高≈20.01", abs(r["high"] - 20.01) < 0.15, f"实测 {r['high']:.2f} src={src}")

    print("自测 4/9：百亚 003006 stand_days 2024 夏（raw）— 期望最长连续站上 21.12 =35 日（始 20240603，十九批修复后真值）")
    s, src = load_close("003006", "20240601", "20240901", "raw")
    r = longest_stand_above(s, "20240601", "20240901", 21.12)
    chk("连续=35 日", abs(r["days"] - 35) <= 1, f"实测 {r['days']} 日 始 {r['start_date']} src={src}")

    print("自测 5/9：百亚 003006 mdd 2022 年内（raw 收盘口径）— 期望 ≈55.2%（峰 20220104 → 谷 20221011）")
    s, src = load_close("003006", "20220101", "20221231", "raw")
    r = max_drawdown(s)
    chk("mdd≈55.2%", abs(r["mdd"] * 100 - 55.2) < 1.0, f"实测 {r['mdd']*100:.1f}% src={src}")
    chk("谷=20221011", str(r["trough_date"]) == "20221011", f"实测 {r['trough_date']}")

    print("自测 6/9：运达 300440 盘中最高 2026-06-25~07-10（raw）— 期望 22.50@20260702（台账四百九十七）")
    r = extreme("300440", "20260625", "20260710", "high", "raw")
    chk("顶=22.50", abs(r["price"] - 22.50) < 0.02, f"实测 {r['price']:.2f}@{r['date']} src={r['source']}")
    chk("日期 20260702", r["date"] == "20260702", f"实测 {r['date']}")

    print("自测 7/9：百亚 003006 盘中最高 2025-05（raw）— 期望 34.99@20250520")
    r = extreme("003006", "20250501", "20250531", "high", "raw")
    chk("顶=34.99", abs(r["price"] - 34.99) < 0.02, f"实测 {r['price']:.2f}@{r['date']} src={r['source']}")

    print("自测 8/9：浪潮 000977 盘中最低 2024-02（raw）— 期望 26.62@20240205")
    r = extreme("000977", "20240201", "20240229", "low", "raw")
    chk("低=26.62", abs(r["price"] - 26.62) < 0.02, f"实测 {r['price']:.2f}@{r['date']} src={r['source']}")

    print("自测 9/9：运达 300440 单日涨幅+量比 2025-04-09（raw）— 期望涨幅 +11.62%、量比 ≈1.49（材料称超2倍，实测不符）")
    r = day_pct("300440", "20250409", "raw")
    chk("涨幅 +11.62%", abs(r["pct"] - 11.62) < 0.05, f"实测 {r['pct']:+.2f}% src={r['source']}")
    r2 = vol_ratio("300440", "20250409", "raw")
    chk("量比 ≈1.49", abs(r2["ratio"] - 1.49) < 0.05, f"实测 {r2['ratio']:.2f} src={r2['source']}")

    print("附测：三一重工 600031 盘中最高 2021-02-18（raw）— 期望 50.30（二十批唯一成立案例，历史大顶）")
    r = extreme("600031", "20210215", "20210222", "high", "raw")
    chk("高=50.30", abs(r["price"] - 50.30) < 0.02, f"实测 {r['price']:.2f}@{r['date']} src={r['source']}")

    print("自测 10（结构低点序列）：浪潮 000977 2023-08~2024-09 季度低点 — 期望 2024Q1=26.62（五百零四实测，V型底非抬高）")
    seq = lows_by_period("000977", "20230801", "20240930", "Q", "raw")
    v = float(seq.loc["2024Q1", "low"])
    chk("2024Q1 低=26.62", abs(v - 26.62) < 0.05, f"实测 {v:.2f}")
    chk("序列首值 2023Q3=34.33", abs(float(seq.iloc[0, 0]) - 34.33) < 0.05, f"实测 {seq.iloc[0, 0]:.2f}")

    print("自测 11（周期振幅序列）：兆易 603986 2024 年振幅 — 期望 ≈112.9%（五百零四实测，发散非收敛）")
    g = amp_by_period("603986", "20240101", "20241231", "Y", "raw")
    chk("2024 振幅≈112.9%", abs(float(g.loc["2024", "amp_pct"]) - 112.9) < 0.5, f"实测 {g.loc['2024', 'amp_pct']}%")

    print("SELFTEST:", "ALL PASS" if ok_all else "FAIL — 禁止用于核验，先修")


if __name__ == "__main__":
    main()
