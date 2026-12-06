# -*- coding: utf-8 -*-
"""future_hot_validation_20261207.py -- 「未来热点」判据预注册验证（主人 2026-12-07 要求标注未来热点）。

不能拍脑袋估热点。本脚本先在**概念指数层面**冻结判据并做历史验证，验过了才允许给个股打「未来热点」标。

## 判据（T 日，概念指数，预注册，不做事后阈值扫描）
1. 不热：20 日涨幅在当日全概念横截面分位 ≤ 0.40
2. 拐点：r5 > 0 且 r5 > r20 × 0.4（近 5 日动能好于 20 日折算）
3. 资金先至：近 5 日均成交额 / 近 60 日均额 ≥ 1.15

## 验证
- 对每个交易日：候选概念集合未来 20 日收益均值 − 全概念未来 20 日均值 = 当日超额
- 统计：按月聚类（月内日均值）→ Newey-West(lag=6) t（重叠窗口必须 HAC，不用朴素 t）
- 对照臂：追热（r20 分位 ≥ 0.90）同样口径
- 判定（冻结）：候选相对全概念的超额 > 0 且 NW t ≥ 2 → 判据有效可用；
                      否则如实否定，个股不标「未来热点」
数据：data/ths_sector.db（376 concept + 90 industry，2020-01-02~2026-12-04 指数K线）
"""
import sqlite3, sys
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DB = r"D:/zcodesj/data/ths_sector.db"
OUT = r"D:/zcodesj/data/future_hot_validation_20261207.csv"
NOT_HOT_Q = 0.40
ACCEL_K = 0.40
AMT_MULT = 1.15
HOT_Q = 0.90
FWD = 20


def nw_t(x, lag=6):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    n = len(x)
    if n < 8:
        return np.nan
    e = x - x.mean()
    avar = np.dot(e, e) / n
    for l in range(1, lag + 1):
        gl = np.dot(e[l:], e[:-l]) / n
        avar += (1 - l / (lag + 1)) * 2 * gl
    return x.mean() / np.sqrt(avar / n) if avar > 0 else np.nan


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    b = pd.read_sql("SELECT ths_code,ths_name,module FROM ths_boards", con)
    k = pd.read_sql("SELECT ths_code,trade_date,close,amount FROM ths_kline", con)
    con.close()
    cmap = dict(zip(b.ths_code.astype(str), b.ths_name))
    concepts = set(b[b.module == "concept"].ths_code.astype(str))
    k["ths_code"] = k.ths_code.astype(str)
    k = k[k.ths_code.isin(concepts)]
    k["trade_date"] = k.trade_date.astype(str)
    piv = k.pivot_table(index="trade_date", columns="ths_code", values="close", aggfunc="last").sort_index()
    amt = k.pivot_table(index="trade_date", columns="ths_code", values="amount", aggfunc="last").reindex(
        index=piv.index, columns=piv.columns)
    print("概念指数矩阵 %s %s~%s" % (piv.shape, piv.index[0], piv.index[-1]))

    r5 = piv / piv.shift(5) - 1
    r20 = piv / piv.shift(20) - 1
    amt5 = amt.rolling(5, min_periods=5).mean()
    amt60 = amt.rolling(60, min_periods=60).mean()
    q20 = r20.rank(axis=1, pct=True)
    fwd = piv.shift(-FWD) / piv - 1

    cand = ((q20 <= NOT_HOT_Q) & (r5 > 0) & (r5 > r20 * ACCEL_K)
            & (amt5 / amt60 >= AMT_MULT)).fillna(False)
    hot = (q20 >= HOT_Q).fillna(False)

    valid = fwd.notna().sum(axis=1) >= 50        # 当日至少 50 个概念有前瞻值
    days = [d for d in piv.index if valid.loc[d]]

    rows = []
    for d in days:
        f = fwd.loc[d]
        allm = float(f.mean())
        c = cand.loc[d]; h = hot.loc[d]
        rows.append(dict(date=d, n_all=int(f.notna().sum()),
                         n_cand=int((c & f.notna()).sum()),
                         cand=float(f[c].mean()) if c.any() else np.nan,
                         hot=float(f[h].mean()) if h.any() else np.nan,
                         allm=allm))
    df = pd.DataFrame(rows)
    df["ex_cand"] = (df["cand"] - df["allm"]) * 100
    df["ex_hot"] = (df["hot"] - df["allm"]) * 100
    df["ym"] = df.date.str[:6]

    print("\n=== 逐日超额（未来%d日收益 − 全概念均值），按月聚类 NW lag6 ===" % FWD)
    for col, name in (("ex_cand", "未来热点候选(不热+拐点+资金)"), ("ex_hot", "对照:追热(r20前10%)")):
        s = df[col].dropna()
        m = df.groupby("ym")[col].mean().dropna()
        t = nw_t(m.values / 100 * 100, lag=6)
        print("  %-28s 日均 %+.2fpp 中位 %+.2fpp 胜率 %.0f%% ｜ 月度均值 %+.2fpp NW t=%+.2f (月数%d)"
              % (name, s.mean(), s.median(), (s > 0).mean() * 100, m.mean(), t, len(m)))

    print("\n=== 逐年（防单期撑起）ex_cand ===")
    y = df.assign(year=df.date.str[:4]).groupby("year").apply(
        lambda g: pd.Series({"日均pp": g.ex_cand.mean(), "候选日均数": g.n_cand.mean(),
                             "月数": g.ym.nunique()}), include_groups=False)
    print(y.round(2).to_string())

    print("\n=== 每日候选数 ===")
    print("  中位 %d 只 / 均值 %.1f（概念总数约 %d）" % (df.n_cand.median(), df.n_cand.mean(), piv.shape[1]))

    df.drop(columns=["ym"]).to_csv(OUT, index=False, encoding="utf-8-sig")
    print("\n→ %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
