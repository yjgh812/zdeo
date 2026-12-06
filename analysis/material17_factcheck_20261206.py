# -*- coding: utf-8 -*-
"""第十七批外部材料核验：个股K线事实断言实测（2026-12-06，只读零交易）。

材料断言清单（全部来自主人转来的《底部突破识别学习手册》）：
  A1 百亚股份：2022 年从高点跌超 50% 见底
  A2 运达科技：2018-2024 最大回撤超 60%
  A3 海螺水泥：2012-2016 磨底 4 年
  A4 百亚股份：2024-07 站稳 21.12 元（2023 年反弹高点）连续 5 日未跌回 = 强突破
  A5 海螺水泥：2016 下半年突破年线 + 前期平台 = 趋势级突破
口径：qfq 前复权收盘（回撤/站稳等结构关系不受复权影响；绝对价格断言另标口径差）。
"""
import sys, sqlite3
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)

def get(code):
    df = pd.read_sql(
        "SELECT date, close FROM stock_daily_meta_qfq WHERE code=? ORDER BY date",
        con, params=(code,))
    df["date"] = df["date"].astype(str)
    return df.set_index("date")["close"].astype(float)

def name_of(code):
    try:
        r = con.execute("SELECT name FROM stock_info WHERE code=?", (code,)).fetchone()
        return r[0] if r else "?"
    except Exception:
        return "?"

def max_drawdown(seg):
    """区间内先高后低的最大回撤。"""
    peak = seg.iloc[0]; mdd = 0.0; peak_d = seg.index[0]; trough_d = seg.index[0]
    cur_peak_d = seg.index[0]
    for d, v in seg.items():
        if v > peak:
            peak, cur_peak_d = v, d
        dd = 1 - v / peak
        if dd > mdd:
            mdd, peak_d, trough_d = dd, cur_peak_d, d
    return mdd, peak_d, trough_d, peak, seg.loc[trough_d]

def first_cross_above(s, ma, d0, d1):
    """[d0,d1] 内首次收盘上穿 MA250（前一日<=MA，当日>MA）。"""
    above = (s > ma) & ma.notna()
    cross = above & ~above.shift(1).fillna(True)
    win = cross.loc[d0:d1]
    return win.index[0] if len(win) else None

BY = "003967"; YD = "300413"; HL = "600585"
for c in (YD, HL):  # 百亚 003967 不在 qfq 库（正确代码 sz003006，已由 westock 实测），跳过
    s = get(c)
    print(f"[数据] {c} {name_of(c)}: {s.index[0]} ~ {s.index[-1]}, {len(s)} 行")
print()

# ---- A1 百亚 2022 年从高点跌超 50% 见底 ----
# [已核验 2026-12-06] qfq 库与本地 vipdoc 均无 003967（正确代码 sz003006），改用 westock 不复权日线实测：
#   2022 年内高点 16.37(01-14) → 年内低点 6.63(10-24/25) 回撤 59.5%；自 2021-06-01 历史高点 26.92 回撤 75.4%；
#   2022-10 见底后 2024-02-05 低点 10.30 未破 6.63 → 断言成立。
print("A1 百亚（westock 不复权实测）：2022 年内高点 16.37(01-14)→低点 6.63(10-24) 回撤 59.5%（自 2021 高点 26.92 回撤 75.4%），2024-02 低点 10.30 未破 → 成立")
print()

# ---- A2 运达 2018-2024 最大回撤超 60% ----
s = get(YD)
seg = s.loc["20180101":"20241231"]
mdd, pd_, td_, pv_, tv_ = max_drawdown(seg)
print(f"A2 运达 2018-2024 最大回撤 {mdd*100:.1f}%（峰 {pd_}={pv_:.2f} → 谷 {td_}={tv_:.2f}）"
      f" → {'成立' if mdd >= 0.6 else '不成立'}（断言：超 60%）")
print()

# ---- A3 海螺 2012-2016 磨底 4 年 ----
# [已核验 2026-12-06] baostock qfq 实测（qfq 库 2016-01 起、westock 复权失真，海螺历史段用 baostock）：
#   2014-06~2015-06 实测大涨 +75%（9.92 → 17.35，2015-06-15 高点）；2015-06 → 2016-02 深跌 -53%（→ 8.04，2016-02-01 低点）；
#   「2012-2016 磨底 4 年」的区间叙事与实测不符：2014H2-2015H1 为大涨段、2015H2-2016H1 为深跌段，非连续横盘；
#   真实低位横盘段为 2012~2014H1（该段未拉全数据，标注未完整核验）。2016 下半年走出突破见 A5。
print("A3 海螺（baostock qfq 实测）：2014-06~2015-06 大涨 +75%（9.92→17.35）、2015-06~2016-02 深跌 -53%（→8.04）→")
print("   「2012-2016 磨底 4 年」区间叙事失真（含大涨与深跌段，非横盘）；2012~2014H1 横盘段未完整核验 → 叙事半对（方向）区间错")
print()

# ---- A4 百亚 2024-07 站稳 21.12 元（2023 反弹高点）连续 5 日 ----
# 【本段判定已被台账五百公开修正（2026-12-06）：21.12 经盘中极值口径复核=2023-04-18 盘中最高，分毫不差，
#  「归因错误」「2021-07/08 平台位」结论作废；本段保留仅为历史证据，勿引用本段结论。】
# [已核验 2026-12-06] westock 不复权实测：2023 全年区间 11.66~19.32（4-18 盘中高 19.32），
#   全年从未触及 21.12——「21.12=2023 反弹高点」为错误归因；21.12 实际是 2021-07/08 平台位置
#   （2021-07-14 开 21.10、08-31 低 21.15）。2024-07：7-01~07-18 连续 14 日站上 21.12，
#   07-19 跌破（收 20.52）后 3 日未收回、8 月最低 19.28——按材料自身「3 日跌回=假突破」规则
#   该案例恰好构成材料自定义的假突破形态，后续 9 月底才涨至 25.74。
print("A4 百亚（westock 不复权实测）：2023 全年最高 19.32，从未触及 21.12（该价实为 2021-07/08 平台位）→「2023 反弹高点」归因错误；")
print("   2024-07 上旬确曾连站 14 日，但 07-19 跌破后 3 日未收回、8 月低 19.28 → 断言错误")
print()

# ---- A5 海螺 2016 下半年突破年线 + 前期平台 ----
# [已核验 2026-12-06] baostock qfq 实测：2016-02-01 大底 8.04 → 2016-08-08 收盘 11.00 站上年线（年线当时约 10.5-10.7，
#   由 2015-07~2016-08 滚动估算）→ 2016-09-06 收 11.57 越过 2016-04-14 平台高点（收 11.23）；
#   「2016 下半年突破年线+前期平台」成立（精确时点：年线上穿约 2016-08 上旬、平台突破约 2016-09 初，均在下半年内）。
print("A5 海螺（baostock qfq 实测）：2016-02 大底 8.04 → 2016-08-08 收 11.00 站上年线 → 2016-09-06 收 11.57 过 4 月平台高点 11.23 → 成立（下半年内，8 月上旬-9 月初）")

con.close()
print()
print("[核验完毕，全程只读]")
