# -*- coding: utf-8 -*-
"""第十八批材料核验·细节断言实测（2026-12-06，只读零交易）。

断言清单（全部来自第十八批材料《底部突破真假鉴别+介入方法+实战案例全解》）：
  B1 运达300440：2024-02-06 大底 3.88 元（工具 close 口径实测谷 2024-02-07=4.15，需查盘中低价）
  B2 运达300440：2025-04-09 放量 +11.62% 突破 8.8 元连站 3 日
  B3 运达300440：第一波涨至 15.46 元；2026-07 见顶 22.50 元
  B4 百亚003006：2024-02-05 二次探底 11.80 元；箱体 8-21 元；2025-05 见顶 34.99 元
  B5 海螺600585：2016-02-04 探明最低点；2016-12-08 站稳平台；涨至 2020-08 涨幅超 200%
  B6 浪潮000977：2024-02-05 低 26.62；2024-09-30 放量突破 41.5 连站 4 日；2026-07 顶 96.37
"""
import sys
sys.path.insert(0, r"D:\zcodesj\analysis")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import numpy as np
import pandas as pd
from material_factcheck_lib import _load_vipdoc, _load_qfq_db, _load_baostock

def vipdoc_ohlc(code, d0, d1):
    """vipdoc OHLC（真不复权）。"""
    m = "sh" if str(code).zfill(6)[0] == "6" else "sz"
    path = rf"D:\anzhuang\tdx\vipdoc\{m}\lday\{m}{str(code).zfill(6)}.day"
    raw = np.fromfile(path, dtype=np.dtype([
        ("date", "<u4"), ("open", "<u4"), ("high", "<u4"),
        ("low", "<u4"), ("close", "<u4"), ("amount", "<f4"),
        ("volume", "<u4"), ("_", "<u4")]))
    df = pd.DataFrame({
        "date": raw["date"].astype(str), "open": raw["open"] / 100.0,
        "high": raw["high"] / 100.0, "low": raw["low"] / 100.0,
        "close": raw["close"] / 100.0})
    df = df[(df.date >= d0) & (df.date <= d1) & (df.close > 0)].set_index("date")
    return df

print("=" * 70)
print("B1/B2/B3 运达科技 300440（vipdoc 真不复权）")
oh = vipdoc_ohlc("300440", "20240201", "20240229")
print("B1 2024-02 大底段 OHLC（材料：02-06 大底 3.88）：")
print(oh.round(2).to_string())
oh2 = vipdoc_ohlc("300440", "20250407", "20250411")
print("\nB2 2025-04-07~11 单日 OHLC（材料：04-09 +11.62% 突破 8.8）：")
prev_close = vipdoc_ohlc("300440", "20250403", "20250404")["close"]
print(oh2.round(2).to_string())
if len(prev_close):
    pc = float(prev_close.iloc[-1])
    for d, row in oh2.iterrows():
        pct = (row.close / pc - 1) * 100
        print(f"  {d}: 收 {row.close:.2f}，较前收 {pc:.2f} 涨幅 {pct:+.2f}%")
        pc = row.close
r = _load_vipdoc("300440", "20250409", "20261231")
import material_factcheck_lib as lib
hi = r.loc["20250409":"20251231"].max(); hi_d = r.loc["20250409":"20251231"].idxmax()
hi26 = r.loc["20260101":"20261231"]
print(f"B3 突破后区间（raw close）：2025 段最高 {hi:.2f}（{hi_d}）；2026 年最高 {hi26.max():.2f}（{hi26.idxmax()}）")

print("=" * 70)
print("B4 百亚 003006（vipdoc 真不复权）")
lo24 = vipdoc_ohlc("003006", "20240125", "20240229")
lo_row = lo24["low"].idxmin()
print(f"B4a 2024-01-25~02-29 最低 low={lo24['low'].min():.2f}（{lo_row}）；close 谷 {lo24['close'].min():.2f}（{lo24['close'].idxmin()}）——材料：2024-02-05 二次探底 11.80")
s23 = _load_vipdoc("003006", "20221001", "20240229")
print(f"B4b 2022-10~2024-02 箱体区间：{s23.min():.2f} ~ {s23.max():.2f}——材料：8-21 元")
s25 = _load_vipdoc("003006", "20250101", "20251231")
print(f"B4c 2025 全年最高 {s25.max():.2f}（{s25.idxmax()}）——材料：2025-05 见顶 34.99")

print("=" * 70)
print("B5 海螺 600585（baostock qfq）")
s5 = _load_baostock("600585", "20151001", "20170131", "qfq")
feb = s5.loc["20160201":"20160229"]
print(f"B5a 2016-02 close 最低 {feb.min():.2f}（{feb.idxmin()}）——材料：2016-02-04 探明最低点")
d8 = s5.loc["20161201":"20161231"]
print(f"B5b 2016-12 段 close {d8.min():.2f}~{d8.max():.2f}；12-08 收 {s5.get('20161208'):.2f}；2016-04 平台高点 11.23——材料：12-08 站稳平台")
s20 = _load_qfq_db("600585", "20161201", "20200831")
if s20 is None:
    s20 = _load_baostock("600585", "20161201", "20200831", "qfq")
print(f"B5c 突破位 12-08 收 {s5.get('20161208'):.2f} → 2020-08 前最高 {s20.loc[:'20200831'].max():.2f}"
      f"（{s20.loc[:'20200831'].idxmax()}）涨幅 {((s20.loc[:'20200831'].max()/s5.get('20161208')-1)*100):.0f}%——材料：超 200%")

print("=" * 70)
print("B6 浪潮信息 000977（qfq 库）")
s6 = _load_qfq_db("000977", "20240101", "20261231")
if s6 is None:
    print("  qfq 库无 000977，改 baostock")
    s6 = _load_baostock("000977", "20240101", "20261231", "qfq")
feb6 = s6.loc["20240125":"20240229"]
print(f"B6a 2024-02 段 close 最低 {feb6.min():.2f}（{feb6.idxmin()}）——材料：2024-02-05 低 26.62")
sep6 = s6.loc["20240924":"20241010"]
print(f"B6b 2024-09-24~10-10 收盘序列：")
print(sep6.round(2).to_string())
hi26_ = s6.loc["20260101":"20261231"]
print(f"B6c 2026 年最高 {hi26_.max():.2f}（{hi26_.idxmax()}）——材料：2026-07 顶 96.37")
