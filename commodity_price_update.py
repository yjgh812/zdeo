#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""commodity_price_update.py -- 商品期货主力连续日线采集（海螺式框架的"产品价格"腿）。

数据源：新浪期货主连（经 akshare `futures_main_sina`），项目内 40 个脚本已在用 akshare，
属既有模式。用途 = 海螺框架明确的"行业产品价格拐点"监测，本地此前完全缺失该维度。

设计：
  · 库 data/commodity_price.db，表 fut_daily(symbol, date, ohlc, volume, oi, settle)
  · 幂等增量：每品种从已存最大日期起重取并 UPSERT（首次回填 2015-01-01 起）
  · 失败 fail-loud：任一品种失败 → exit 2（挂链时按"失败不阻断"调用）
  · 主连换月跳价不影响环比/趋势判读（月度均价口径），报告侧会声明

用法：python commodity_price_update.py            # 增量更新
      python commodity_price_update.py --init     # 强制从 2015 年回填
"""
import argparse
import os
import sqlite3
import sys
import time
import traceback

import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DB = r"D:\zcodesj\data\commodity_price.db"
START_DEFAULT = "20150101"

# (新浪主连代码, 中文名, 关联行业/标的)
PRODUCTS = [
    ("RB0", "螺纹钢", "建筑/基建需求（海螺·水泥需求代理）"),
    ("HC0", "热轧卷板", "机械制造（三一/潍柴链）"),
    ("FG0", "玻璃", "建材（水泥链代理）"),
    ("SA0", "纯碱", "建材/光伏玻璃"),
    ("UR0", "尿素", "煤化工（华鲁恒升）"),
    ("MA0", "甲醇", "煤化工（华鲁恒升）"),
    ("CU0", "阴极铜", "有色/机械"),
    ("BU0", "石油沥青", "基建"),
    ("J0", "焦炭", "黑色链成本"),
    ("JM0", "焦煤", "黑色链成本"),
    ("ZC0", "动力煤", "能源"),
]

DDL = """
CREATE TABLE IF NOT EXISTS fut_daily (
    symbol TEXT NOT NULL,
    date   TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL,
    volume REAL, oi REAL, settle REAL,
    PRIMARY KEY (symbol, date)
);
CREATE INDEX IF NOT EXISTS idx_fut_symbol_date ON fut_daily(symbol, date);
"""


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true", help="强制从 2015-01-01 回填")
    a = ap.parse_args()

    import akshare as ak

    con = sqlite3.connect(DB)
    con.executescript(DDL)
    ok, fail = [], []
    for sym, name, _ind in PRODUCTS:
        try:
            last = con.execute("SELECT MAX(date) FROM fut_daily WHERE symbol=?", (sym,)).fetchone()[0]
            if a.init or not last:
                start = START_DEFAULT
            else:
                start = last  # 含当日重取，UPSERT 幂等
            start = pd.Timestamp(start).strftime("%Y%m%d")
            end = pd.Timestamp.today().strftime("%Y%m%d")
            df = ak.futures_main_sina(symbol=sym, start_date=start, end_date=end)
            if df is None or df.empty:
                log("[FAIL] %s %s: 无数据返回" % (sym, name))
                fail.append(sym)
                continue
            df = df.rename(columns={"日期": "date", "开盘价": "open", "最高价": "high",
                                    "最低价": "low", "收盘价": "close", "成交量": "volume",
                                    "持仓量": "oi", "动态结算价": "settle"})
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
            df = df[["date", "open", "high", "low", "close", "volume", "oi", "settle"]]
            df.insert(0, "symbol", sym)
            n0 = con.execute("SELECT COUNT(*) FROM fut_daily WHERE symbol=?", (sym,)).fetchone()[0]
            con.executemany(
                "INSERT OR REPLACE INTO fut_daily(symbol,date,open,high,low,close,volume,oi,settle) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                list(df.itertuples(index=False, name=None)))
            con.commit()
            n1 = con.execute("SELECT COUNT(*) FROM fut_daily WHERE symbol=?", (sym,)).fetchone()[0]
            log("[OK] %s %s: %s~%s 共 %d 行（库内 %d→%d）"
                % (sym, name, df.date.min(), df.date.max(), len(df), n0, n1))
            ok.append(sym)
        except Exception as e:
            log("[FAIL] %s %s: %s" % (sym, name, type(e).__name__ + " " + str(e)[:120]))
            fail.append(sym)
    con.close()

    log("成功 %d / 失败 %d：%s" % (len(ok), len(fail), ",".join(fail) if fail else "无"))
    return 2 if fail else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
