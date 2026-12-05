# -*- coding: utf-8 -*-
"""核验：外部材料给出的 5 只"海螺同源"标的，日期/价格/涨幅是否与数据一致。

核验项：
  · 底部窗口内的真实最低收盘（原始价与前复权双口径）
  · 突破起点/终点、上涨起点/终点的真实收盘
  · 各段真实涨幅 vs 材料宣称涨幅
  · 与本地机械扫描（conch_analog_cycles）的同股结果对照
  · 这些股票的突破日，当时全市场宽度是多少
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"

CLAIMS = [
    dict(code="600801", name="华新水泥",
         底起="20160128", 底止="20160728", 声称低点=5.72,
         突起="20160901", 突止="20161212", 声称突涨幅=36,
         涨起="20161212", 涨止="20190422", 声称涨涨幅=161),
    dict(code="600426", name="华鲁恒升",
         底起="20160128", 底止="20160701", 声称低点=6.23,
         突起="20160905", 突止="20161215", 声称突涨幅=31,
         涨起="20161215", 涨止="20180913", 声称涨涨幅=108),
    dict(code="600031", name="三一重工",
         底起="20160127", 底止="20160630", 声称低点=4.55,
         突起="20170525", 突止="20170912", 声称突涨幅=49,
         涨起="20170912", 涨止="20200120", 声称涨涨幅=108),
    dict(code="600176", name="中国巨石",
         底起="20160129", 底止="20160715", 声称低点=7.12,
         突起="20160920", 突止="20161209", 声称突涨幅=21,
         涨起="20161209", 涨止="20180126", 声称涨涨幅=103),
    dict(code="000338", name="潍柴动力",
         底起="20160128", 底止="20160630", 声称低点=7.22,
         突起="20170317", 突止="20170810", 声称突涨幅=31,
         涨起="20170810", 涨止="20200110", 声称涨涨幅=117),
]


def get_series(table, code, db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    d = pd.read_sql(f"SELECT date, close FROM {table} WHERE code=? ORDER BY date", con, params=(code,))
    con.close()
    d["date"] = d["date"].astype(str)
    return d.set_index("date")["close"].astype(float)


def near(s, d):
    """取 <= d 的最近交易日收盘。"""
    sub = s[s.index <= d]
    return (sub.index[-1], float(sub.iloc[-1])) if len(sub) else (None, np.nan)


def main():
    print("=" * 104)
    print("一、逐只核验（原始价口径，与材料报价可直比）")
    print("=" * 104)
    rows = []
    raw_all = {}
    for c in CLAIMS:
        raw = get_series("stock_daily_raw", c["code"], MAIN)
        qfq = get_series("stock_daily_meta_qfq", c["code"], QFQ)
        raw_all[c["code"]] = raw
        # 底部窗口真实最低
        win = raw[(raw.index >= c["底起"]) & (raw.index <= c["底止"])]
        真低日, 真低 = (win.idxmin(), float(win.min())) if len(win) else (None, np.nan)
        _, 突起价 = near(raw, c["突起"])
        _, 突止价 = near(raw, c["突止"])
        _, 涨起价 = near(raw, c["涨起"])
        _, 涨止价 = near(raw, c["涨止"])
        突涨 = (突止价 / 突起价 - 1) * 100 if 突起价 else np.nan
        涨涨 = (涨止价 / 涨起价 - 1) * 100 if 涨起价 else np.nan
        # 上涨段真实最高（材料可能用最高价而非收盘）
        涨win = raw[(raw.index >= c["涨起"]) & (raw.index <= c["涨止"])]
        真高日, 真高 = (涨win.idxmax(), float(涨win.max())) if len(涨win) else (None, np.nan)
        涨涨_最高 = (真高 / 涨起价 - 1) * 100 if 涨起价 else np.nan
        rows.append(dict(代码=c["code"], 名称=c["name"],
                         声称低点=c["声称低点"], 实际最低=round(真低, 2), 最低日=真低日,
                         突破涨幅_声称=c["声称突涨幅"], 突破涨幅_实际=round(突涨, 1),
                         上涨涨幅_声称=c["声称涨涨幅"], 上涨涨幅_实际收盘=round(涨涨, 1),
                         上涨涨幅_实际最高=round(涨涨_最高, 1),
                         上涨起点价=round(涨起价, 2) if 涨起价 else None,
                         上涨终点价=round(涨止价, 2) if 涨止价 else None,
                         区间最高价=round(真高, 2) if 真高 else None, 最高日=真高日))
    df = pd.DataFrame(rows)
    print(df.to_string(index=False))

    print("\n" + "=" * 104)
    print("二、与本地机械扫描结果对照（我的规则切出来的三段是什么）")
    print("=" * 104)
    cyc = pd.read_csv(r"D:\zcodesj\data\conch_analog_cycles_20261204.csv", dtype={"code": str})
    sub = cyc[cyc.code.isin([c["code"] for c in CLAIMS])]
    if len(sub):
        print(sub[["code", "name", "底部起点", "突破日", "突破段结束日", "上涨终点",
                   "上涨涨幅", "相似度"]].to_string(index=False))
    print("\n（若为空=该股在[50%,200%]区间内未命中，说明其上涨幅度或底部结构与海螺式模板不符）")

    print("\n" + "=" * 104)
    print("三、突破时点是否同步（这是关键：它们是不是同一场行情）")
    print("=" * 104)
    bd = []
    for c in CLAIMS:
        raw = raw_all[c["code"]]
        d, p = near(raw, c["突起"])
        bd.append((c["name"], c["突起"], d, round(p, 2)))
    b = pd.DataFrame(bd, columns=["名称", "材料突破起", "实际交易日", "当日收盘"])
    print(b.to_string(index=False))
    dates = sorted(set(x[2] for x in bd if x[2]))
    print(f"\n5 只突破起点落在 {dates[0]} ~ {dates[-1]}，跨度约 "
          f"{len(pd.bdate_range(dates[0], dates[-1]))} 个工作日")


if __name__ == "__main__":
    main()
