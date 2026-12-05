# -*- coding: utf-8 -*-
"""核验第三批外部材料：5 只 2024-2026 年"三段式"标的。

这批是近期案例（数据覆盖最好），除常规核数外，额外加三项：
  · 上涨段的峰值是否真在材料标注的终点日（终点的时点准确性）
  · 峰值之后到今天的回撤（材料没提的那部分）
  · 当前所处阶段（是否还在上涨）
"""
import sqlite3
import sys
import io

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"

CLAIMS = [
    dict(code="000933", name="神火股份", b0="20240205", b1="20241011", low=7.82,
         q0="20241021", q1="20250122", qg=26, u0="20250122", u1="20251212", ug=67),
    dict(code="603986", name="兆易创新", b0="20240118", b1="20241028", low=78.5,
         q0="20241101", q1="20250325", qg=42, u0="20250325", u1="20260618", ug=81),
    dict(code="601100", name="恒立液压", b0="20240131", b1="20241101", low=42.8,
         q0="20241108", q1="20250228", qg=36, u0="20250228", u1="20251225", ug=104),
    dict(code="002812", name="恩捷股份", b0="20240422", b1="20241220", low=28.6,
         q0="20250102", q1="20250522", qg=35, u0="20250522", u1="20261012", ug=100),
    dict(code="603993", name="洛阳钼业", b0="20240115", b1="20240923", low=4.12,
         q0="20241008", q1="20250218", qg=40, u0="20250218", u1="20251128", ug=193),
]


def series(table, code, db):
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    d = pd.read_sql("SELECT date, close FROM %s WHERE code=? ORDER BY date" % table,
                    con, params=(code,))
    con.close()
    d["date"] = d["date"].astype(str)
    return d.set_index("date")["close"].astype(float)


def near(s, d):
    x = s[s.index <= d]
    return float(x.iloc[-1]) if len(x) else np.nan


def main():
    rows = []
    for c in CLAIMS:
        raw = series("stock_daily_raw", c["code"], MAIN)
        qfq = series("stock_daily_meta_qfq", c["code"], QFQ)
        lb = raw[(raw.index >= c["b0"]) & (raw.index <= c["b1"])]
        r_low = float(lb.min()) if len(lb) else np.nan
        r_low_d = lb.idxmin() if len(lb) else None
        q0q, q1q = near(qfq, c["q0"]), near(qfq, c["q1"])
        u0q, u1q = near(qfq, c["u0"]), near(qfq, c["u1"])
        qg = (q1q / q0q - 1) * 100 if q0q else np.nan
        ug = (u1q / u0q - 1) * 100 if u0q else np.nan
        # 上涨区间真实峰值
        uw = qfq[(qfq.index >= c["u0"]) & (qfq.index <= c["u1"])]
        pk_d, pk = (uw.idxmax(), float(uw.max())) if len(uw) else (None, np.nan)
        ug_peak = (pk / u0q - 1) * 100 if u0q else np.nan
        # 峰值后到最新
        after = qfq[qfq.index >= pk_d] if pk_d else pd.Series(dtype=float)
        dd_since = (qfq.iloc[-1] / pk - 1) * 100 if pd.notna(pk) else np.nan
        # 突破日是否创250日新高
        prev = raw[raw.index < c["q0"]]
        h250 = float(prev.iloc[-250:].max()) if len(prev) >= 250 else np.nan
        cur = near(raw, c["q0"])
        # 当前是否仍在材料所述上涨段顶部附近
        rows.append(dict(
            代码=c["code"], 名称=c["name"],
            声称低点=c["low"], 实际最低=round(r_low, 2), 最低日=r_low_d,
            突破涨幅_声称=c["qg"], 突破涨幅_实际=round(qg, 1),
            上涨涨幅_声称=c["ug"], 上涨涨幅_终点=round(ug, 1), 上涨涨幅_区间峰=round(ug_peak, 1),
            峰值日=pk_d, 峰值后至今=round(dd_since, 1),
            突破日收盘=round(cur, 2), 高250日=round(h250, 2) if pd.notna(h250) else None,
            创高250=bool(cur > h250) if pd.notna(h250) else None,
            占高250=round(cur / h250, 2) if pd.notna(h250) and h250 else None,
        ))
    df = pd.DataFrame(rows)
    print("=" * 135)
    print("一、逐条核数（价格均为前复权，涨幅口径可比；低点用原始价可比材料报价）")
    print("=" * 135)
    print(df.to_string(index=False))

    print("\n" + "=" * 135)
    print("二、关键读数解读")
    print("=" * 135)
    for r in df.itertuples():
        print(f"\n{r.名称} {r.代码}")
        print(f"  低点：声称 {r.声称低点} / 实际 {r.实际最低} @ {r.最低日}"
              f"  → {'吻合' if abs(r.实际最低 - r.声称低点) / r.声称低点 < 0.05 else '不符'}")
        print(f"  突破：声称 +{r.突破涨幅_声称}% / 实际 +{r.突破涨幅_实际}%"
              f"  → {'吻合' if abs(r.突破涨幅_实际 - r.突破涨幅_声称) < 10 else '偏差大'}")
        print(f"  上涨：声称 +{r.上涨涨幅_声称}% / 到标注终点 +{r.上涨涨幅_终点}% / 区间峰值 +{r.上涨涨幅_区间峰}%"
              f"（峰值 {r.峰值日}）")
        print(f"  峰值之后至今：{r.峰值后至今}%")
        print(f"  突破日相对250日高：{r.占高250} 倍 → {'创新高' if r.创高250 else '未创新高'}")


if __name__ == "__main__":
    main()
