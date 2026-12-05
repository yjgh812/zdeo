# -*- coding: utf-8 -*-
"""核验第二批外部材料：5 只"2016 供给侧改革同源"标的。

核验项：
  1 底部低点（原始/前复权双口径）
  2 突破段涨幅（声称 vs 实际，双口径）——注意送转/分红会让原始价不可跨期比
  3 上涨段涨幅（声称 vs 实际）
  4 "放量突破长期平台"是否成立（当日是否创 250/500 日新高）
  5 突破日的市场宽度
  6 事后挑选难度：2016-09 起一年半内翻倍的股票有多少只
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
    dict(code="601088", name="中国神华", b0="20160127", b1="20160729", low=11.38,
         q0="20160801", q1="20161213", qg=25, u0="20161213", u1="20180205", ug=66),
    dict(code="600019", name="宝钢股份", b0="20160127", b1="20160801", low=3.88,
         q0="20160802", q1="20161212", qg=26, u0="20161212", u1="20180903", ug=76),
    dict(code="002078", name="太阳纸业", b0="20160128", b1="20160715", low=4.12,
         q0="20160901", q1="20161214", qg=27, u0="20161214", u1="20180124", ug=125),
    dict(code="000951", name="中国重汽", b0="20160128", b1="20160729", low=8.15,
         q0="20161010", q1="20170317", qg=35, u0="20170317", u1="20180112", ug=106),
    dict(code="000786", name="北新建材", b0="20160127", b1="20160720", low=7.05,
         q0="20160905", q1="20161212", qg=25, u0="20161212", u1="20190419", ug=143),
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


def check(sl):
    w = sl[(sl.index >= sl_b0) & (sl.index <= sl_b1)] if False else None
    return w


def main():
    rows = []
    for c in CLAIMS:
        raw = series("stock_daily_raw", c["code"], MAIN)
        qfq = series("stock_daily_meta_qfq", c["code"], QFQ)
        global sl_b0, sl_b1
        sl_b0, sl_b1 = c["b0"], c["b1"]
        win_raw = raw[(raw.index >= c["b0"]) & (raw.index <= c["b1"])]
        win_q = qfq[(qfq.index >= c["b0"]) & (qfq.index <= c["b1"])]
        r_low = float(win_raw.min()) if len(win_raw) else np.nan
        r_low_d = win_raw.idxmin() if len(win_raw) else None
        q_low = float(win_q.min()) if len(win_q) else np.nan

        q0r, q1r = near(raw, c["q0"]), near(raw, c["q1"])
        q0q, q1q = near(qfq, c["q0"]), near(qfq, c["q1"])
        u0r, u1r = near(raw, c["u0"]), near(raw, c["u1"])
        u0q, u1q = near(qfq, c["u0"]), near(qfq, c["u1"])
        qg_r = (q1r / q0r - 1) * 100 if q0r else np.nan
        qg_q = (q1q / q0q - 1) * 100 if q0q else np.nan
        ug_r = (u1r / u0r - 1) * 100 if u0r else np.nan
        ug_q = (u1q / u0q - 1) * 100 if u0q else np.nan

        # 送转/分红导致的复权系数跳变（跨越 q0~u1 区间则原始价不可比）
        common = [d for d in qfq.index if d in raw.index]
        ratio = (qfq.reindex(common) / raw.reindex(common))
        jump = (ratio / ratio.shift(1) - 1).abs()
        big = jump[(jump > 0.05) & (jump.index >= c["b0"]) & (jump.index <= c["u1"])]

        # 突破当日是否创新高
        prev_raw = raw[raw.index < c["q0"]]
        h250 = float(prev_raw.iloc[-250:].max()) if len(prev_raw) >= 250 else np.nan
        h500 = float(prev_raw.iloc[-500:].max()) if len(prev_raw) >= 500 else np.nan
        cur = near(raw, c["q0"])

        rows.append(dict(
            代码=c["code"], 名称=c["name"],
            声称低点=c["low"], 实际最低_raw=round(r_low, 2), 最低日=r_low_d,
            实际最低_qfq=round(q_low, 2),
            突破涨幅_声称=c["qg"], 突破涨幅_raw=round(qg_r, 1), 突破涨幅_qfq=round(qg_q, 1),
            上涨涨幅_声称=c["ug"], 上涨涨幅_raw=round(ug_r, 1), 上涨涨幅_qfq=round(ug_q, 1),
            复权跳变次数=len(big),
            突破日收盘=round(cur, 2),
            高250日=round(h250, 2) if pd.notna(h250) else None,
            创高250=bool(cur > h250) if pd.notna(h250) else None,
            距高250倍=round(cur / h250, 2) if pd.notna(h250) and h250 else None,
        ))
    df = pd.DataFrame(rows)
    print("=" * 120)
    print("一、逐条核数")
    print("=" * 120)
    print(df.to_string(index=False))

    print("\n" + "=" * 120)
    print("二、事后挑选难度：2016-09-01 买入、2018-01-31 卖出，涨幅≥100% 的股票有多少")
    print("=" * 120)
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq "
                    "WHERE date IN ('20160901','20180131') AND (code LIKE '00%' OR code LIKE "
                    "'30%' OR code LIKE '60%')", con)
    con.close()
    q["code"] = q["code"].astype(str).str.zfill(6)
    pv = q.pivot_table(index="code", columns="date", values="close")
    pv = pv.dropna()
    pv["r"] = pv["20180131"] / pv["20160901"] - 1
    for thr in (0.50, 1.00, 1.50):
        n = int((pv.r >= thr).sum())
        print(f"  涨幅 ≥ {int(thr*100)}%：{n} 只 / {len(pv)} 只 = {n/len(pv)*100:.1f}%")
    print(f"  这 5 只的实际涨幅：")
    for c in CLAIMS:
        r = pv.reindex([c["code"]])
        if len(r) and pd.notna(r.r.iloc[0]):
            print(f"    {c['name']}: {r.r.iloc[0]*100:+.0f}%")
    print(f"\n  中位数涨幅 {pv.r.median()*100:+.0f}%，均值 {pv.r.mean()*100:+.0f}%")


if __name__ == "__main__":
    main()
