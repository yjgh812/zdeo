# -*- coding: utf-8 -*-
"""验证"产品价格领先"这个断言（此前只是推断，未检验）。

三个问题：
  Q1 产品价格的方向，能不能预测对应行业股票的**未来超额收益**？
  Q2 产品价格的方向，能不能预测对应行业**未来利润增速**？领先几个季度？
  Q3 "连续3个月环比改善"这个拐点定义，比单纯动量更好还是更差？

口径：
  · 产品：fut_daily 主连月末收盘；月度动量 = 近3月均价 / 前3月均价 - 1
  · 行业：申万一级等权月度收益（前复权），超额 = 行业收益 - 全市场等权收益
  · 利润：行业成员 PIT 门槛后的利润增速中位数
  · 统计：月频，Newey-West lag = 前瞻月数（重叠窗口）
产品→行业映射（诚实标注：一对多是稀释项）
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
CDB = r"D:\zcodesj\data\commodity_price.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"

# 产品 → 申万一级（SHR: 对应度说明）
PAIRS = [
    ("RB0", "螺纹钢", "钢铁"),
    ("HC0", "热卷", "钢铁"),
    ("J0", "焦炭", "钢铁"),
    ("JM0", "焦煤", "煤炭"),
    ("FG0", "玻璃", "建筑材料"),
    ("SA0", "纯碱", "建筑材料"),
    ("UR0", "尿素", "基础化工"),
    ("MA0", "甲醇", "基础化工"),
    ("CU0", "铜", "有色金属"),
    ("BU0", "沥青", "石油石化"),
]


def nw_t(x, lag):
    s = pd.Series(x).dropna().values
    n = len(s)
    if n < 15:
        return np.nan
    lag = max(1, min(lag, n // 3))
    mu = s.mean()
    d = s - mu
    var = (d ** 2).sum() / n
    for L in range(1, lag + 1):
        var += 2 * (1 - L / (lag + 1)) * (d[L:] * d[:-L]).sum() / n
    se = np.sqrt(max(var, 1e-18) / n)
    return mu / se if se > 0 else np.nan


def monthly_prices():
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20150101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    q["ym"] = q["date"].str[:6]
    m = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "date", "close"]]
    m = m.sort_values(["code", "ym"])
    m["ret"] = m.groupby("code")["close"].pct_change()
    return m


def industry_map():
    con = sqlite3.connect("file:%s?mode=ro" % IND, uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    return dict(zip(im.code, im.l1))


def product_panel():
    con = sqlite3.connect("file:%s?mode=ro" % CDB, uri=True)
    d = pd.read_sql("SELECT symbol, date, close FROM fut_daily ORDER BY symbol, date", con)
    con.close()
    d["ym"] = d.date.astype(str).str[:6]
    m = d.groupby(["symbol", "ym"]).tail(1)[["symbol", "ym", "close"]]
    out = {}
    for sym, g in m.groupby("symbol"):
        s = g.set_index("ym").close.astype(float).sort_index()
        mom3 = s.rolling(3).mean() / s.shift(3).rolling(3).mean() - 1
        m2 = s.pct_change()
        out[sym] = pd.DataFrame({"mom3": mom3, "mom1": m2, "close": s})
    return out


def main():
    print("=== 载入 ===")
    m = monthly_prices()
    ind = industry_map()
    m["l1"] = m.code.map(ind)
    m = m[m.l1.notna()]
    mkt = m.groupby("ym").ret.mean().rename("mkt_ret")
    indret = m.groupby(["ym", "l1"]).ret.mean().unstack()
    print(f"月度行情 {m.ym.nunique()} 个月 / 行业 {indret.shape[1]} 个")

    # 行业利润增速中位数（PIT）
    con = sqlite3.connect("file:%s?mode=ro" % MAIN, uri=True)
    fin = pd.read_sql("SELECT code, report_date, pit_avail_date, profit_growth "
                      "FROM stock_financial WHERE report_date>='20150101'", con)
    con.close()
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    fin["rd"] = fin.report_date.astype(str).str.zfill(8)
    fin["avail"] = fin.pit_avail_date.astype(str).str.zfill(8)
    fin = fin[fin.avail.str.len() == 8].drop_duplicates(["code", "rd"])
    fin["l1"] = fin.code.map(ind)
    fin = fin[fin.l1.notna()]
    # 每月末取当时可得的最新一期，算行业增速中位数
    months = sorted(m.ym.unique())
    pg = {}
    for ym in months:
        me = ym + "31"
        f = fin[fin.avail <= me]
        if f.empty:
            continue
        last = f.groupby("code").tail(1)
        pg[ym] = last.groupby("l1").profit_growth.median()
    pg = pd.DataFrame(pg).T.sort_index()
    print(f"行业利润增速面板 {pg.shape[0]} 个月 × {pg.shape[1]} 个行业")

    # 行业超额收益（相对全市场）
    ex = indret.sub(mkt, axis=0)

    prods = product_panel()
    rows = []
    for sym, name, l1 in PAIRS:
        if sym not in prods or l1 not in ex.columns:
            continue
        p = prods[sym]["mom3"].rename("p_mom3")
        df = pd.concat([p, ex[l1].rename("ex")], axis=1, join="inner").dropna()
        if len(df) < 30:
            rows.append(dict(产品=name, 行业=l1, 月数=len(df), 说明="样本不足"))
            continue
        rec = dict(产品=name, 行业=l1, 月数=len(df))
        for h, lag in [(6, 6), (12, 12)]:
            fwd = (1 + df.ex).rolling(h).apply(np.prod, raw=True).shift(-h) - 1
            ex_ret = fwd
            ic = df.p_mom3.corr(ex_ret, method="spearman")
            # 分档：产品动量>0 vs <0 的未来超额
            pos = ex_ret[df.p_mom3 > 0]
            neg = ex_ret[df.p_mom3 < 0]
            rec[f"IC_{h}m"] = round(ic, 3) if pd.notna(ic) else np.nan
            rec[f"涨时超额_{h}m"] = round(pos.mean() * 100, 1) if len(pos) else np.nan
            rec[f"跌时超额_{h}m"] = round(neg.mean() * 100, 1) if len(neg) else np.nan
            rec[f"差_{h}m"] = round((pos.mean() - neg.mean()) * 100, 1) if len(pos) and len(neg) else np.nan
        rows.append(rec)
    df = pd.DataFrame(rows)
    print("\n" + "=" * 120)
    print("Q1 产品价格动量 → 行业未来超额收益")
    print("=" * 120)
    print(df.to_string(index=False))

    print("\n" + "=" * 120)
    print("Q2 产品价格动量 → 行业利润增速（找领先季度数）")
    print("=" * 120)
    print(f"{'产品':<8}{'行业':<8}" + "".join([f"{'lag' + str(k) + 'q':>9}" for k in range(0, 6)]))
    for sym, name, l1 in PAIRS:
        if sym not in prods or l1 not in pg.columns:
            continue
        p = prods[sym]["mom3"].rename("p")
        p.index = pd.to_datetime(p.index + "01")
        p = p.resample("QE").mean()          # 产品月度→季度
        g = pg[l1].copy()
        g.index = pd.to_datetime(g.index + "01")
        g = g.resample("QE").last()
        line = f"{name:<8}{l1:<8}"
        for k in range(0, 6):
            gg = g.shift(-k)
            j = pd.concat([p, gg.rename("g")], axis=1).dropna()
            c = j.p.corr(j.g, method="spearman") if len(j) >= 12 else np.nan
            line += f"{c:>9.3f}" if pd.notna(c) else f"{'—':>9}"
        print(line)
    print("\n（lag0=同季，lag2=领先2个季度；相关系数为 Spearman）")


if __name__ == "__main__":
    main()
