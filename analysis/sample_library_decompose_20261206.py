# -*- coding: utf-8 -*-
"""基准样本库：全量四段深度拆解（统一机械口径 + 四维特征 + PIT 基本面）。

样本 = 主人锚定的海螺水泥 + 十批材料中通过/部分通过核验的科技与周期样本。
口径 = 标准V1（MA150站稳20日=突破；突破段=+60td；上涨=突破后全序列最高收盘）。
所有涨幅前复权收盘口径；量能用 qfq volume；基本面用 stock_financial PIT 门槛。

输出：每只样本的四段结构表 + 跨样本分布（标准画像的量化版）。后视拆解，非预测。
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

SAMPLES = [
    # (code, name, 板块标签)
    ("600585", "海螺水泥", "周期·水泥"),
]
# 成名轮次锚定（底部低点必须落在该月±60td 窗口内）：主人手标海螺 2016-02；批九材料核验锚定工业富联 AI 轮次 2025-04。
ANCHOR = {"600585": "201602", "601138": "202504"}
SAMPLES += [
    ("601088", "中国神华", "周期·煤炭"),
    ("600019", "宝钢股份", "周期·钢铁"),
    ("002078", "太阳纸业", "周期·造纸"),
    ("000951", "中国重汽", "周期·重卡"),
    ("000786", "北新建材", "周期·建材"),
    ("600801", "华新水泥", "周期·水泥"),
    ("600426", "华鲁恒升", "周期·煤化工"),
    ("600031", "三一重工", "周期·机械"),
    ("600176", "中国巨石", "周期·玻纤"),
    ("000338", "潍柴动力", "周期·机械"),
    ("601100", "恒立液压", "科技·机械液压"),
    ("002812", "恩捷股份", "科技·锂电材料"),
    ("603993", "洛阳钼业", "周期·铜钴"),
    ("000933", "神火股份", "周期·电解铝"),
    ("300308", "中际旭创", "科技·光模块"),
    ("300502", "新易盛", "科技·光模块"),
    ("300394", "天孚通信", "科技·光器件"),
    ("002281", "光迅科技", "科技·光器件"),
    ("601138", "工业富联", "科技·AI服务器"),
    ("000977", "浪潮信息", "科技·AI服务器"),
    ("603986", "兆易创新", "科技·存储"),
    ("300223", "北京君正", "科技·车载存储"),
    ("600584", "长电科技", "科技·封测"),
    ("002156", "通富微电", "科技·封测"),
    ("002371", "北方华创", "科技·半导体设备"),
    ("002463", "沪电股份", "科技·AI PCB"),
    ("002916", "深南电路", "科技·PCB基板"),
    ("300476", "胜宏科技", "科技·AI PCB"),
    ("600183", "生益科技", "科技·覆铜板"),
    ("300440", "运达科技", "科技·轨交仿真"),
    ("603501", "豪威集团", "科技·CIS芯片"),
]


def q_series(code):
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    d = pd.read_sql("SELECT date, close, volume FROM stock_daily_meta_qfq "
                    "WHERE code=? ORDER BY date", con, params=(code,))
    con.close()
    d["date"] = d["date"].astype(str)
    s = d.set_index("date")
    return s.close.astype(float), s.volume.astype(float)


def pit_fundamental(code, asof):
    """突破日当时可得（pit_avail_date<=asof）的最新一期营收/利润增速与 ROE。"""
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    d = pd.read_sql("SELECT report_date, pit_avail_date, revenue_growth, profit_growth, roe "
                    "FROM stock_financial WHERE code=? AND pit_avail_date<=? "
                    "ORDER BY pit_avail_date DESC LIMIT 1", con, params=(code, int(asof)))
    con.close()
    if d.empty:
        return None
    r = d.iloc[0]
    return dict(rd=str(r.report_date), rg=r.revenue_growth, pg=r.profit_growth, roe=r.roe)


def decompose(code, name, sector):
    cl, vol = q_series(code)
    n = len(cl)
    if n < 600:
        return None
    dates = cl.index.values
    c = cl.values
    v = vol.values
    ma150 = pd.Series(c).rolling(150, min_periods=150).mean().values
    above = (c > ma150) & ~np.isnan(ma150)

    # 突破：上穿后连续站稳20日（冷却120td，一次一段）
    runs = 0
    bo_list = []
    for i in range(150, n):
        runs = runs + 1 if above[i] else 0
        if runs == 20 and i - (bo_list[-1] if bo_list else -300) >= 120:
            bo_list.append(i)
    if not bo_list:
        return None
    # 主升轮次 v3 选择：从最近往回找，守卫=尾段假收复(<60td)/适用域(>1000td)/全程往返(假突破轮次)；
    # ANCHOR 锚定主人/材料点名的成名轮次（海螺2016-02、工业富联2025-04 底部低点窗口）。
    peak_i0 = int(np.nanargmax(c))
    pre = [b for b in bo_list if b < peak_i0]
    anch = ANCHOR.get(code)
    a_lo = a_hi = None
    if anch:
        ai = int(np.searchsorted(dates, anch + "01"))
        a_lo, a_hi = max(0, ai - 60), min(n - 1, ai + 60)
    i_bo = None
    for b in reversed(pre):
        gap = peak_i0 - b
        if gap > 1000:
            break
        if gap < 60:
            continue
        w0 = c[max(0, b - 400): b]
        if len(w0) < 100:
            continue
        lo0 = float(np.nanmin(w0))
        if float(np.nanmin(c[b:peak_i0 + 1])) <= lo0:
            continue
        if anch is not None:
            il = max(0, b - 400) + int(np.nanargmin(w0))
            if not (a_lo <= il <= a_hi):
                continue
        i_bo = b
        break
    if i_bo is None:
        # 兜底：慢爬山型（如浪潮）真实突破确认后 bo→peak<60td，被守卫排除时退回「最高点前最近突破」
        if not pre:
            return None
        i_bo = pre[-1]
    d_bo = dates[i_bo]
    p_bo = c[i_bo]

    # 底部低点：突破前400日窗口最低收盘
    w = c[max(0, i_bo - 400): i_bo]
    if len(w) < 100:
        return None
    i_low = max(0, i_bo - 400) + int(np.nanargmin(w))
    p_low = c[i_low]
    base_td = i_bo - i_low
    if base_td < 40:
        return None
    # 底部前高与跌入底部的回撤
    pre = c[max(0, i_low - 250): i_low]
    pre_hi = float(pre.max()) if len(pre) else np.nan
    dd_into_low = (p_low / pre_hi - 1) * 100 if pre_hi > 0 else np.nan

    # 峰值：突破后全序列最高收盘（= 主升轮次的顶部）
    peak_i = i_bo + int(np.nanargmax(c[i_bo:]))
    p_peak = c[peak_i]
    uptrend_td = peak_i - i_bo
    ongoing = (n - 1 - peak_i) < 20          # 距今不足20td≈顶部未确认
    gain_trend = (p_peak / p_bo - 1) * 100          # 趋势涨幅（主口径：突破日→峰）
    gain_from_low = (p_peak / p_low - 1) * 100      # 自底部（参考口径）
    # 上涨段最大回撤（从突破日到峰值之间的滚动峰回撤）
    run = c[i_bo]
    max_dd_up = 0.0
    for j in range(i_bo, peak_i + 1):
        run = max(run, c[j])
        max_dd_up = min(max_dd_up, (c[j] / run - 1) * 100)
    # 现价与峰值回撤
    cur = c[-1]
    dd_now = (cur / p_peak - 1) * 100

    # 量能特征
    v = pd.Series(v)
    amt_proxy = v                                    # qfq volume（股数）；比率同构
    a20 = amt_proxy.rolling(20, min_periods=20).mean()
    a250 = amt_proxy.rolling(250, min_periods=250).mean()
    shrink_ratio = float((a20 / a250).iloc[i_low]) if a250.iloc[i_low] else np.nan
    vol_ratio_bo = float(v[i_bo] / a20.iloc[i_bo]) if a20.iloc[i_bo] > 0 else np.nan

    fund = pit_fundamental(code, d_bo.replace("-", ""))

    return dict(code=code, name=name, sector=sector,
                底低日=str(dates[i_low]), 底价=round(float(p_low), 2),
                底部时长td=int(base_td),
                跌入底部=round(float(dd_into_low), 1),
                底部缩量比=round(float(shrink_ratio), 2) if pd.notna(shrink_ratio) else None,
                突破日=str(d_bo), 突破价=round(float(p_bo), 2),
                突破量比=round(float(vol_ratio_bo), 2) if pd.notna(vol_ratio_bo) else None,
                底部至突破=round(float(p_bo / p_low - 1) * 100, 1),
                上涨起点日=str(dates[i_bo]),
                峰值日=str(dates[peak_i]), 峰值=round(float(p_peak), 2),
                趋势涨幅=round(float(gain_trend), 1),
                自底涨幅=round(float(gain_from_low), 1),
                上涨时长td=int(uptrend_td),
                上涨段最大回撤=round(float(max_dd_up), 1),
                现价=round(float(cur), 2), 距峰=round(float(dd_now), 1),
                状态="进行中" if ongoing else "已回撤",
                突破时财报期=fund["rd"] if fund else "",
                突破时营收增速=round(float(fund["rg"]), 1) if fund and pd.notna(fund["rg"]) else None,
                突破时利润增速=round(float(fund["pg"]), 1) if fund and pd.notna(fund["pg"]) else None,
                突破时ROE=round(float(fund["roe"]), 2) if fund and pd.notna(fund["roe"]) else None)


def main():
    rows = []
    for code, name, sector in SAMPLES:
        r = decompose(code, name, sector)
        if r:
            r["板块"] = sector
            rows.append(r)
        else:
            rows.append(dict(code=code, name=name, sector=sector, 备注="结构不足"))
    df = pd.DataFrame(rows)

    print("=" * 118)
    print("一、基准样本库：四段结构总表（统一机械口径，趋势涨幅=突破日收盘→峰值收盘）")
    print("=" * 118)
    cols = ["code", "name", "板块", "底低日", "底价", "底部时长td", "跌入底部",
            "底部缩量比", "突破日", "突破量比", "底部至突破", "峰值日", "峰值", "趋势涨幅",
            "自底涨幅", "上涨时长td", "上涨段最大回撤", "现价", "距峰", "状态"]
    have = [c_ for c_ in cols if c_ in df.columns]
    print(df[have].to_string(index=False))

    print("\n" + "=" * 118)
    print("二、突破时基本面（PIT：突破日当时可得最新财报）")
    print("=" * 118)
    fcols = ["code", "name", "突破时财报期", "突破时营收增速", "突破时利润增速", "突破时ROE"]
    fhave = [c_ for c_ in fcols if c_ in df.columns]
    print(df[fhave].to_string(index=False))

    print("\n" + "=" * 118)
    print("三、跨样本分布（n=%d 只成功样本的量化画像）" % len(df.dropna(subset=["趋势涨幅"])))
    print("=" * 118)
    ok = df.dropna(subset=["趋势涨幅"])
    for col, lab in [("底部时长td", "底部时长(td)"), ("跌入底部", "跌入底部(%)"),
                     ("底部缩量比", "底部缩量比"), ("突破量比", "突破量比"),
                     ("底部至突破", "底部→突破(%)"), ("趋势涨幅", "趋势涨幅(%)"),
                     ("自底涨幅", "自底涨幅(%)"), ("上涨时长td", "上涨时长(td)"),
                     ("上涨段最大回撤", "上涨段最大回撤(%)")]:
        v = pd.to_numeric(ok[col], errors="coerce").dropna()
        if len(v) < 5:
            continue
        print(f"  {lab:<16} 中位 {v.median():>8.1f}  均值 {v.mean():>8.1f}  "
              f"最小 {v.min():>8.1f}  最大 {v.max():>8.1f}")

    print("\n四、共同结构画像（中位数样本的形状）：")
    print(f"  底部磨底约 {ok['底部时长td'].median():.0f} 个交易日（≈{ok['底部时长td'].median()/21:.0f} 个月），"
          f"此前从高点跌 {abs(ok['跌入底部'].median()):.0f}%；")
    print(f"  底部期成交额缩至常态的 {ok['底部缩量比'].median():.2f} 倍；")
    print(f"  突破日量比 {ok['突破量比'].median():.1f} 基准，突破段涨幅 {ok['底部至突破'].median():+.0f}%；")
    print(f"  主升持续 {ok['上涨时长td'].median():.0f} 个交易日（≈{ok['上涨时长td'].median()/21:.0f} 个月），"
          f"趋势涨幅中位 {ok['趋势涨幅'].median():+.0f}%；")
    print(f"  主升途中最大回撤 {abs(ok['上涨段最大回撤'].median()):.0f}%（所以 -8% 止损必然被打）；")
    print(f"  见顶后至今回撤中位 {abs(ok['距峰'].median()):.0f}%。")

    out = r"D:\zcodesj\data\conch_sample_library_20261206.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n→ {out}")


if __name__ == "__main__":
    main()
