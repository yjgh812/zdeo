# -*- coding: utf-8 -*-
"""框架回测 v5：统一为「月度等权」口径（策略实际口径），补逐月胜率与分年度稳定性。

v3/v4 口径缺陷：超额用混合行均值（大样本月份权重高），t 值却用月度等权序列 → 符号会打架。
v5 全部改成月度等权：每组每月算一次平均超额，再对月序列做 NW 检验。
这才是"每月调仓买入该组"的真实读数。
"""
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

CACHE = r"D:\zcodesj\data\_cycle_fw_cache_v3.parquet"


def nw_t(s, lag):
    s = pd.Series(s).dropna().values
    n = len(s)
    if n < 20:
        return np.nan
    lag = max(1, min(lag, n // 3))
    mu = s.mean()
    d = s - mu
    var = (d ** 2).sum() / n
    for L in range(1, lag + 1):
        var += 2 * (1 - L / (lag + 1)) * (d[L:] * d[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se if se > 0 else np.nan


def main():
    d = pd.read_parquet(CACHE)
    d = d[d.f120.notna()].copy()
    d["low_pb"] = d.pb_pct <= 30
    d["pb_record"] = d.pb_pct <= 10
    d["pb_in"] = d.groupby(["ym", "行业"])["pb"].rank(pct=True) * 100
    d["low_pb_in"] = d.pb_in <= 30
    d["roe_up"] = (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
    d["pg_improve"] = d.profit_growth > d.pg_p1
    d["pg_turn"] = (d.profit_growth > 0) & (d.pg_p1 <= 0)

    base = d.groupby("ym")[["f120", "f250"]].mean()

    def rep(title, mask, show_year=False):
        s = d[mask]
        if len(s) < 300:
            print(f"  {title:<28} 样本不足({len(s)})")
            return
        monthly = s.groupby("ym")[["f120", "f250"]].mean()
        e1 = (monthly.f120 - base.f120).dropna()
        e2 = (monthly.f250 - base.f250).dropna()
        t1, t2 = nw_t(e1.values, 6), nw_t(e2.values, 12)
        win = (e1 > 0).mean() * 100
        print(f"  {title:<28} n={len(s):>7} 月数={len(e1):>3}"
              f" 120日超额={e1.mean()*100:>+6.2f}pp t={t1:>+5.2f} 胜月={win:>4.0f}%"
              f" | 250日={e2.mean()*100:>+6.2f}pp t={t2:>+5.2f}")
        if show_year:
            for y, gg in s.groupby(s.ym.str[:4]):
                if len(gg) < 150:
                    continue
                dy = gg.groupby("ym").f120.mean()
                by = base.f120.reindex(dy.index)
                ex = (dy - by).dropna()
                print(f"      {y}: n={len(gg):5d} 超额={ex.mean()*100:+6.2f}pp "
                      f"胜月={(ex>0).mean()*100:3.0f}%")

    print(f"样本 {len(d)} 行 / {d.ym.nunique()} 个月")
    print(f"月频基准：120日 {base.f120.mean()*100:.2f}% | 250日 {base.f250.mean()*100:.2f}%\n")

    print("=== A. 单条件（月度等权口径）===")
    rep("绝对低PB(≤30分位)", d.low_pb)
    rep("PB创新低(≤10分位)", d.pb_record)
    rep("行业内低PB(≤30)", d.low_pb_in)
    rep("ROE连续回升", d.roe_up)
    rep("利润增速改善", d.pg_improve)
    rep("利润增速由负转正", d.pg_turn)

    print("\n=== B. 组合（海螺框架三条件逐个剔除）===")
    rep("★原框架三条全满足", d.low_pb & d.roe_up & d.pg_improve)
    rep("去ROE：低PB∧利润改善", d.low_pb & d.pg_improve)
    rep("去ROE去利润：只低PB", d.low_pb)
    rep("★★行业内低PB∧利润改善", d.low_pb_in & d.pg_improve, show_year=True)
    rep("行业内低PB∧利润转正", d.low_pb_in & d.pg_turn, show_year=True)
    rep("行业内低PB∧ROE回升", d.low_pb_in & d.roe_up)

    print("\n=== C. ROE回升的反向证据（250日）===")
    rep("ROE回升 ∧ PB高(≥70)", d.roe_up & (d.pb_pct >= 70))
    rep("ROE回升 ∧ PB低(≤30)", d.roe_up & d.low_pb)


if __name__ == "__main__":
    main()
