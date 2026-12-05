# -*- coding: utf-8 -*-
"""框架回测 v4：测海螺式真实触发条件 + 解释 ROE 回升为何是负信号。

v3 已证（429842 样本，扩张窗口 PB 分位，月频 NW）：
  · 绝对低PB        +5.34pp/120日  t=0.60  不显著
  · 行业内低PB      +3.05pp/120日  t=2.93  显著  ★
  · ROE连续回升     -1.31pp/120日  t=-0.84 ；250日 t=-2.15 显著为负
  · 利润增速改善     +0.93pp       不显著
  · 低PB∧利润改善   +6.59pp/120日  t=2.16  显著  ★

v4 追问三件事：
  ① 海螺真触发 = 利润增速**由负转正**（不是"环比改善"），单独测
  ② PB **创新低**（≤10分位）而非≤30分位
  ③ ROE 回升为何负？检验假设：财报滞后，等 ROE 回升可见时股价已涨完
"""
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v3.parquet"


def nw_t(series, lag):
    s = pd.Series(series).dropna().values
    n = len(s)
    if n < 20:
        return np.nan
    lag = max(1, min(lag, n // 3))
    mu = s.mean()
    d = s - mu
    var = (d ** 2).sum() / n
    for L in range(1, lag + 1):
        w = 1 - L / (lag + 1)
        var += 2 * w * (d[L:] * d[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se if se > 0 else np.nan


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.f120.notna()].copy()
    base = d.groupby("date")[["f120", "f250"]].mean()
    b120, b250 = d.f120.mean() * 100, d.f250.mean() * 100

    d["low_pb"] = d.pb_pct <= 30
    d["pb_record"] = d.pb_pct <= 10
    d["pb_in"] = d.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100
    d["low_pb_in"] = d.pb_in <= 30
    d["roe_up"] = (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
    d["pg_improve"] = d.profit_growth > d.pg_p1
    # 海螺真触发：利润增速由负转正
    d["pg_turn"] = (d.profit_growth > 0) & (d.pg_p1 <= 0)
    # 上一期还在加速下滑（<-20%）→ 本期转正 = 更陡的拐点
    d["pg_turn_deep"] = d.pg_turn & (d.pg_p1 < -20)

    def rep(title, mask):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<26} 样本不足({len(s)})")
            return
        daily = s.groupby("date")[["f120", "f250"]].mean()
        e1 = (daily.f120 - base.f120).dropna()
        e2 = (daily.f250 - base.f250).dropna()
        print(f"  {title:<26} n={len(s):>7} 120日={s.f120.mean()*100:>6.2f}% "
              f"超额={(s.f120.mean()*100-b120):>+6.2f}pp t={nw_t(e1.values,6):>+6.2f} | "
              f"250日={s.f250.mean()*100:>6.2f}% 超额={(s.f250.mean()*100-b250):>+6.2f}pp "
              f"t={nw_t(e2.values,12):>+6.2f}")

    print(f"样本 {len(d)} | 基准 120日 {b120:.2f}% / 250日 {b250:.2f}%\n")

    print("=== ① 海螺式触发：利润增速由负转正 ===")
    rep("利润增速由负转正", d.pg_turn)
    rep("由负转正(上期<-20%)", d.pg_turn_deep)
    rep("PB创新低(≤10分位)", d.pb_record)
    rep("PB创新低 ∧ 由负转正", d.pb_record & d.pg_turn)
    rep("PB后30% ∧ 由负转正", d.low_pb & d.pg_turn)

    print("\n=== ② 加行业约束（行业内低PB）===")
    rep("行业内低PB ∧ 由负转正", d.low_pb_in & d.pg_turn)
    rep("行业内低PB ∧ 利润改善", d.low_pb_in & d.pg_improve)

    print("\n=== ③ ROE回升为何是负信号？按「过去120日涨幅」分层 ===")
    d = d.sort_values(["code", "ym"])
    px_cols = None
    # 用 f120 反推过去涨幅不可行，直接看 ROE回升 分组在「不同 f120 环境下」的差异
    # → 改看 ROE回升 与 当前 PB 分位 的交互
    for lab, mask in [
        ("ROE回升 ∧ PB低(≤30)", d.roe_up & d.low_pb),
        ("ROE回升 ∧ PB高(≥70)", d.roe_up & (d.pb_pct >= 70)),
        ("ROE不升 ∧ PB低(≤30)", (~d.roe_up) & d.low_pb),
    ]:
        rep(lab, mask)

    print("\n=== ④ 三条全满足 vs 只低PB：增量贡献 ===")
    all3 = d.low_pb & d.roe_up & d.pg_improve
    rep("★三条全满足", all3)
    rep("只低PB(不含另两条)", d.low_pb & ~d.roe_up & ~d.pg_improve)
    rep("★★低PB∧利润改善(去ROE)", d.low_pb & d.pg_improve)


if __name__ == "__main__":
    main()
