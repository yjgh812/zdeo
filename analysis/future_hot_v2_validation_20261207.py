# -*- coding: utf-8 -*-
"""future_hot_v2_validation_20261207.py -- 「未来热点」第二判据：概念预增广度（预注册验证）。

第一判据（资金先至+动量拐点）已被验证否定（月度 -0.20pp t=-0.46，追热对照 t=0.32）：
A 股概念层面靠价格动量猜未来热点不成立。

第二判据（本条）改为**基本面转暖领先股价**，用有独立正边际证据的预告数据（预告确认 +1.21pp t2.56）：
  T 日概念预增广度 = 该概念成分中「过去 180 天内发布过 预增/略增/扭亏 公告」的只数占比
  判据：广度 ≥ 当日全概念横截面 80 分位（转暖最广的 20%）∧ 概念 20 日涨幅分位 ≤ 0.60（还没热透）
  验证：候选概念未来 20 日指数收益 − 全概念均值；按采样点（月末）聚类 NW lag6
  判定（冻结）：超额 > 0 且 t ≥ 2 → 判据有效；否则否定，个股不标「未来热点」

## 已知局限（如实标注，不掩盖）
- 概念成分用 concept_map 当前快照（2026-12-04），回放历史存在**成分前视**（现在的成分不等于当时）；
- 预告历史用 fundamental_data.forecast（2016-01~2026-04，老源，用于历史验证）；
  当前标注用 yjyg_forecast.db（PD-057 新源）。
- 因此即使 t≥2，也只能作「线索」进标注，不得作买入依据。
"""
import sqlite3, sys
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FDB = r"D:/workbuddyspace/databases/fundamental_data.db"
SDB = r"D:/zcodesj/data/ths_sector.db"
OUT = r"D:/zcodesj/data/future_hot_v2_validation_20261207.csv"
Q_BREADTH = 0.80
Q_NOT_HOT = 0.60
FWD = 20
WIN = 180  # 预告回溯自然日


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
    # 概念成分（当前快照，局限已声明）
    c1 = sqlite3.connect(f"file:{FDB}?mode=ro", uri=True)
    cm = pd.read_sql("SELECT code,concept FROM concept_map", c1)
    f = pd.read_sql("SELECT ts_code,ann_date,type FROM forecast "
                    "WHERE type IN ('预增','略增','扭亏')", c1)
    c1.close()
    cm["code"] = cm["code"].astype(str).str.zfill(6)
    cm = cm.dropna(subset=["concept"])
    f["code"] = f.ts_code.astype(str).str[:6].str.zfill(6)
    f["ann_date"] = f.ann_date.astype(str)
    f = f[f.ann_date.str.len() == 8]
    print("概念映射 %d 行 / 预告历史 %d 行 (%s~%s)" % (len(cm), len(f), f.ann_date.min(), f.ann_date.max()))

    # 概念指数
    c2 = sqlite3.connect(f"file:{SDB}?mode=ro", uri=True)
    b = pd.read_sql("SELECT ths_code,ths_name FROM ths_boards WHERE module='concept'", c2)
    k = pd.read_sql("SELECT ths_code,trade_date,close FROM ths_kline", c2)
    c2.close()
    k["ths_code"] = k.ths_code.astype(str); k["trade_date"] = k.trade_date.astype(str)
    name2code = dict(zip(b.ths_name.astype(str), b.ths_code.astype(str)))
    piv = k.pivot_table(index="trade_date", columns="ths_code", values="close", aggfunc="last").sort_index()
    r20 = (piv / piv.shift(20) - 1)
    q20 = r20.rank(axis=1, pct=True)
    fwd = piv.shift(-FWD) / piv - 1

    # 概念→成分数
    cnt = cm.groupby("concept")["code"].nunique().to_dict()
    cm_by_c = cm.groupby("concept")["code"].apply(lambda s: set(s)).to_dict()

    # 采样：每 20 个交易日取一个点（约月频）
    dates = list(piv.index)
    samples = [d for i, d in enumerate(dates) if i >= 60 and i + FWD < len(dates) and i % 20 == 0]
    samples = [d for d in samples if "20160101" <= d.replace("-", "") <= "20260401"]
    print("采样点 %d 个" % len(samples))

    rows = []
    for d in samples:
        dz = d.replace("-", "")
        lo = str((pd.Timestamp(dz) - pd.Timedelta(days=WIN)).strftime("%Y%m%d"))
        act = f[(f.ann_date >= lo) & (f.ann_date <= dz)]
        act_codes = set(act.code)
        breadth = {}
        for cname, codes in cm_by_c.items():
            tc = name2code.get(cname)
            if not tc or tc not in piv.columns or cnt.get(cname, 0) < 5:
                continue
            breadth[tc] = len(codes & act_codes) / cnt[cname]
        if len(breadth) < 30:
            continue
        bs = pd.Series(breadth)
        qb = bs.rank(pct=True)
        cand = set(qb[qb >= Q_BREADTH].index) & set(q20.loc[d][q20.loc[d] <= Q_NOT_HOT].index)
        fv = fwd.loc[d]
        allm = float(fv.mean())
        if not cand:
            rows.append(dict(date=d, n_cand=0, cand=np.nan, allm=allm))
            continue
        rows.append(dict(date=d, n_cand=len(cand),
                         cand=float(fv[list(cand)].mean()), allm=allm))
    df = pd.DataFrame(rows)
    df["ex"] = (df["cand"] - df["allm"]) * 100
    s = df["ex"].dropna()
    print(f"\n=== 候选(预增广度前20% ∧ 20日涨幅未热透)：未来{FWD}日超额 ===")
    print("  采样点 %d（有候选 %d）｜ 日均 %+.2fpp 中位 %+.2fpp 胜率 %.0f%% ｜ NW t=%+.2f ｜ 候选日均 %.1f 只"
          % (len(df), len(s), s.mean(), s.median(), (s > 0).mean() * 100, nw_t(s.values, lag=6),
             df.n_cand.mean()))
    print("\n=== 逐年 ===")
    y = df.assign(year=df.date.str[:4]).groupby("year")["ex"].agg(
        ["mean", "median", "count"]).round(2)
    print(y.to_string())
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print("\n→ %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
