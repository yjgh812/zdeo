# -*- coding: utf-8 -*-
"""阶段切分规则校准（只在海螺 600585 上做）。

主人给的锚点：
  底部区域起点 2016-02-04（阶段最低点）
  突破 2016-08-25 ~ 2016-12-08
  上涨 2016-12-08 ~ 2020-08-07
  下跌 2020-08-07 ~ 今

本脚本只做一件事：把「MA250 收复 + 斜率转正」「创 250 日新高」等候选规则套到海螺上，
看哪条能复现 2016-08-25 和 2016-12-08 这两个日子。校准通过后规则才允许拿去做全市场搜索。
"""
import sqlite3
import sys
import io

import pandas as pd
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
CODE = "600585"


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    px = pd.read_sql("SELECT date, close, volume FROM stock_daily_meta_qfq "
                     "WHERE code=? AND date>='20130101' ORDER BY date", con, params=(CODE,))
    con.close()
    px["date"] = px["date"].astype(str)
    s = px.set_index("date")["close"]
    v = px.set_index("date")["volume"]

    ma250 = s.rolling(250).mean()
    slope20 = ma250.pct_change(20) * 100
    hi250 = s.rolling(250).max()
    below_run = (s < ma250).astype(int)

    df = pd.DataFrame({"close": s, "ma250": ma250.round(2), "slope20": slope20.round(3),
                       "hi250": hi250.round(2)})
    df["above"] = df.close > df.ma250
    df["new250"] = df.close >= df.hi250

    print("=" * 100)
    print("一、2016 全年细看：MA250 收复日与 250 日新高日")
    print("=" * 100)
    w = df[(df.index >= "20151201") & (df.index <= "20170301")]
    print(f"{'日期':<10}{'收盘':>8}{'MA250':>9}{'斜率20d%':>10}{'250日高':>9}{'上MA':>6}{'新高':>6}")
    for d, r in w.iterrows():
        flag = ""
        if r.above and not w.loc[:d].iloc[-2].above if len(w.loc[:d]) > 1 else False:
            flag += " ←收复"
        if r.new250:
            flag += " ★250日新高"
        print(f"{d:<10}{r.close:>8.2f}{r.ma250:>9.2f}{r.slope20:>10.3f}"
              f"{r.hi250:>9.2f}{'是' if r.above else '否':>6}{'是' if r.new250 else '否':>6}{flag}")

    print("\n" + "=" * 100)
    print("二、候选规则命中日 vs 主人锚点")
    print("=" * 100)

    # 规则R1: 阶段低点(250日内最低)之后, 首次 close>MA250 且 MA250 20日斜率>0
    low_d = s.loc["20160101":"20160930"].idxmin()
    low_p = s.loc[low_d]
    print(f"底部低点：{low_d} 收盘 {low_p:.2f}")

    after = df.loc[low_d:]
    cand1 = after[(after.close > after.ma250) & (after.slope20 > 0)]
    hit1 = cand1.index[0] if len(cand1) else None
    print(f"R1 收复MA250且斜率>0 首次：{hit1}  （锚点 20160825，差 "
          f"{len(s.loc[hit1 if hit1 else low_d: '20160825']) if hit1 else '?'} 个交易日）")

    # 规则R2: 低点后首次创250日新高
    cand2 = after[after.new250]
    hit2 = cand2.index[0] if len(cand2) else None
    print(f"R2 首次创250日新高：{hit2}  （锚点 20161208，差 "
          f"{len(s.loc['20161208':hit2]) if hit2 else '?'} 个交易日）")

    # 规则R3: 低点后 收盘价首次超过 低点前 250 日的最高收盘
    pre_hi = s.loc[:low_d].iloc[-250:].max()
    cand3 = after[after.close > pre_hi]
    hit3 = cand3.index[0] if len(cand3) else None
    print(f"R3 首次超过低点前250日最高收盘({pre_hi:.2f})：{hit3}  （锚点 20161208）")

    # 规则R4: 首次站上年线且年线走平/上翘, 且距低点涨幅>20%
    cand4 = after[(after.close / low_p - 1 > 0.20) & (after.slope20 > 0)]
    hit4 = cand4.index[0] if len(cand4) else None
    print(f"R4 距低点>+20% 且 MA250斜率>0 首次：{hit4}")

    print("\n" + "=" * 100)
    print("三、锚点处的实际数值（供规则阈值参考）")
    print("=" * 100)
    for d in ["20160204", "20160825", "20161208", "20200807"]:
        if d in df.index:
            r = df.loc[d]
            print(f"  {d}: 收盘{r.close:7.2f}  MA250 {r.ma250:7.2f}  "
                  f"距MA250 {(r.close/r.ma250-1)*100:+6.2f}%  斜率 {r.slope20:+6.3f}%  "
                  f"250日高 {r.hi250:7.2f}  距高 {(r.close/r.hi250-1)*100:+6.2f}%")

    # 各段起止价与涨幅
    print("\n" + "=" * 100)
    print("四、按主人锚点复核各段")
    print("=" * 100)
    for a, b, lab in [("20160204", "20160825", "底部区域"),
                      ("20160825", "20161208", "突破"),
                      ("20161208", "20200807", "上涨"),
                      ("20200807", "20261204", "下跌")]:
        if a in s.index and b in s.index:
            print(f"  {lab:<6} {a}~{b}  {s[a]:7.2f} → {s[b]:7.2f}  "
                  f"{(s[b]/s[a]-1)*100:+7.1f}%")


if __name__ == "__main__":
    main()
