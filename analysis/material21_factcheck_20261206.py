# -*- coding: utf-8 -*-
"""第二十一批材料核验·结构类案例批量实测（2026-12-06，只读零交易）。

断言：浪潮/北方华创 2023-2024「底部抬高箱体」；兆易/长电 2023-2024「收敛箱体」；百亚「9月回踩22」。
口径：vipdoc 真不复权；低点抬高=分季度/分段 low 序列；收敛=年振幅对比。
"""
import sys
sys.path.insert(0, r"D:\zcodesj\analysis")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from material_factcheck_lib import _load_vipdoc_ohlc
import pandas as pd

def lows_by_quarter(code, d0, d1):
    """按自然季度输出盘中低点序列，判断是否逐步抬高。"""
    df = _load_vipdoc_ohlc(code, d0, d1)
    if df is None:
        return None
    df = df.copy()
    df["q"] = [f"{d[:4]}Q{(int(d[4:6])-1)//3+1}" for d in df.index]
    return df.groupby("q")["low"].min().round(2)

def yearly_amp(code, y0, y1):
    """各年盘中高低振幅，判断收敛/发散。"""
    df = _load_vipdoc_ohlc(code, f"{y0}0101", f"{y1}1231")
    if df is None:
        return None
    df = df.copy()
    df["y"] = [d[:4] for d in df.index]
    g = df.groupby("y").agg(hi=("high", "max"), lo=("low", "min"))
    g["amp%"] = ((g.hi / g.lo - 1) * 100).round(1)
    return g.round(2)

print("A1 浪潮 000977 2023-08~2024-09 季度低点序列（材料：底部抬高箱体）")
print(lows_by_quarter("000977", "20230801", "20240930").to_string())

print()
print("A2 北方华创 002371 2023-07~2024-09 季度低点序列（材料：底部抬升结构）")
print(lows_by_quarter("002371", "20230701", "20240930").to_string())

print()
print("A3 兆易创新 603986 各年振幅（材料：2024 年底收敛箱体）")
print(yearly_amp("603986", 2022, 2024).to_string())

print()
print("A4 长电科技 600584 各年振幅（材料：2023-2024 收敛结构）")
print(yearly_amp("600584", 2022, 2024).to_string())

print()
print("A5 百亚 003006 2024-08~09 月度收盘区间（材料：9月缩量回踩22元附近）")
df = _load_vipdoc_ohlc("003006", "20240801", "20240930")
df = df.copy()
df["m"] = [d[:6] for d in df.index]
print(df.groupby("m").agg(close_lo=("close", "min"), close_hi=("close", "max"),
                          low_min=("low", "min")).round(2).to_string())
print("[第二十一批核验完毕，全程只读]")
