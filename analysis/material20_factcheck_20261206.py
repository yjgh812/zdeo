# -*- coding: utf-8 -*-
"""第二十批材料核验·七类假突破案例批量实测（2026-12-06，只读零交易）。

断言来源：《7类常见假突破形态》七案例（紫光/全志/蓝思/韦尔/中免/三一/兆易）。
口径：材料作者惯用盘中极值+不复权（十八/十九批验证），全部用 vipdoc raw。
"""
import sys
sys.path.insert(0, r"D:\zcodesj\analysis")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from material_factcheck_lib import _load_vipdoc_ohlc, extreme, vol_ratio, range_stats, _load_vipdoc
import pandas as pd

def day(code, d):
    df = _load_vipdoc_ohlc(code, d, d)
    return df.iloc[0] if df is not None else None

def seg_extreme(code, d0, d1, kind="high"):
    df = _load_vipdoc_ohlc(code, d0, d1)
    col = df[kind]
    return float(col.max() if kind == "high" else col.min()), col.idxmax() if kind == "high" else col.idxmin()

print("=" * 72)
print("案例1 紫光股份 000938：2024-09-12 盘中高28.7/收27.6/量比1.09；2025 低14.2")
d = day("000938", "20240912")
print(f"  20240912: high={d['high']:.2f} close={d['close']:.2f} —— 材料高28.7/收27.6")
vr = vol_ratio("000938", "20240912", "raw")
print(f"  量比（含当日20日均）={vr['ratio']:.2f} —— 材料自给分子分母 12.3/11.2=1.09")
lo, lo_d = seg_extreme("000938", "20250101", "20251231", "low")
print(f"  2025 盘中最低 {lo:.2f}@{lo_d} —— 材料：最低跌至 14.2")
h, h_d = seg_extreme("000938", "20230801", "20240901", "high")
l, l_d = seg_extreme("000938", "20230801", "20240901", "low")
print(f"  箱体期(2023.08~2024.09) 盘中高 {h:.2f}@{h_d} / 低 {l:.2f}@{l_d} —— 材料箱顶28.5/箱底17.5")

print("=" * 72)
print("案例2 全志科技 300458：2023-08-01 高35.2/收涨2.3%/量比3.2；2024 低16.5")
d = day("300458", "20230801")
pc = _load_vipdoc_ohlc("300458", "20230731", "20230731")["close"].iloc[0]
print(f"  20230801: high={d['high']:.2f} close={d['close']:.2f} 收涨{(d['close']/pc-1)*100:.1f}% 上影{(d['high']-d['close'])/d['close']*100:.1f}% —— 材料高35.2/涨2.3%/上影12%+")
vr = vol_ratio("300458", "20230801", "raw")
print(f"  量比={vr['ratio']:.2f} —— 材料 3.2")
lo, lo_d = seg_extreme("300458", "20240101", "20241231", "low")
print(f"  2024 盘中最低 {lo:.2f}@{lo_d} —— 材料：16.5")

print("=" * 72)
print("案例3 蓝思科技 300433：03-04/05 收>11.6；03-07 收10.8；2024-10 低7.8")
df = _load_vipdoc_ohlc("300433", "20240301", "20240312")
print(df[["low", "close"]].round(2).to_string())
lo, lo_d = seg_extreme("300433", "20240901", "20241231", "low")
print(f"  2024-09~12 盘中最低 {lo:.2f}@{lo_d} —— 材料：2024-10 最低 7.8")

print("=" * 72)
print("案例4 韦尔股份 603501：2023-03-07 高105；2024 低70.78")
d = day("603501", "20230307")
print(f"  20230307: high={d['high']:.2f} close={d['close']:.2f} —— 材料高 105")
lo, lo_d = seg_extreme("603501", "20240101", "20241231", "low")
print(f"  2024 盘中最低 {lo:.2f}@{lo_d} —— 材料：70.78")

print("=" * 72)
print("案例5 中国中免 601888：2021-12-13 高402；箱顶380；低至80附近")
d = day("601888", "20211213")
print(f"  20211213: high={d['high']:.2f} close={d['close']:.2f} —— 材料高 402")
h, h_d = seg_extreme("601888", "20210601", "20211231", "high")
print(f"  高位箱体期(2021.06~12) 盘中高 {h:.2f}@{h_d} —— 材料箱顶约 380")
lo, lo_d = seg_extreme("601888", "20220101", "20261204", "low")
print(f"  2022 至今盘中最低 {lo:.2f}@{lo_d} —— 材料：最低跌至 80 附近")

print("=" * 72)
print("案例6 三一重工 600031：2021-02-18 高50.3；此前涨超200%")
d = day("600031", "20210218")
print(f"  20210218: high={d['high']:.2f} close={d['close']:.2f} —— 材料高 50.3")
c0 = _load_vipdoc_ohlc("600031", "20200102", "20200102")["close"].iloc[0]
h, h_d = seg_extreme("600031", "20200101", "20210218", "high")
print(f"  2020-01-02 收 {c0:.2f} → 2021-02-18 前盘中高 {h:.2f}@{h_d}，涨幅 {(h/c0-1)*100:.0f}% —— 材料涨超200%")

print("=" * 72)
print("案例7 兆易创新 603986：2023-02-13 破115；2023 高126；大箱顶130")
d = day("603986", "20230213")
print(f"  20230213: high={d['high']:.2f} close={d['close']:.2f} —— 材料突破小箱顶 115")
h, h_d = seg_extreme("603986", "20230101", "20231231", "high")
print(f"  2023 全年盘中最高 {h:.2f}@{h_d} —— 材料：涨到 126 遇大箱顶回落")
lo, lo_d = seg_extreme("603986", "20220101", "20241231", "low")
h2, h2_d = seg_extreme("603986", "20220101", "20241231", "high")
print(f"  大箱体期(2022~2024) 盘中高 {h2:.2f}@{h2_d} / 低 {lo:.2f}@{lo_d} —— 材料大箱顶约 130")
print()
print("[第二十批核验完毕，全程只读]")
