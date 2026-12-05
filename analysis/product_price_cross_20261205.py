# -*- coding: utf-8 -*-
"""产品 × 行业 全交叉 IC，以及"连续3月改善"vs"3月动量"两种定义谁更好。

动机：上一轮"产品→行业"按直觉映射（玻璃/纯碱→建材）测出无效甚至反向，
而水泥正是靠这两个品种做代理。必须全交叉找真正有效的配对，而不是沿用直觉映射。

输出：
  A 每个产品对每个申万一级的 12 个月前瞻超额 IC（Spearman），标出最强配对
  B 建筑材料这一列：哪个产品预测力最强（水泥需求代理该选谁）
  C 两种信号定义对比：3月均价动量 vs 连续3月环比改善（前者连续值，后者0/1）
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
CDB = r"D:\zcodesj\data\commodity_price.db"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"

NAMES = {"RB0": "螺纹钢", "HC0": "热卷", "J0": "焦炭", "JM0": "焦煤", "FG0": "玻璃",
         "SA0": "纯碱", "UR0": "尿素", "MA0": "甲醇", "CU0": "铜", "BU0": "沥青", "ZC0": "动力煤"}
TARGETS = ["钢铁", "建筑材料", "基础化工", "煤炭", "有色金属", "石油石化",
           "机械设备", "建筑装饰", "房地产", "汽车"]


def main():
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20150101' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    q["ym"] = q["date"].str[:6]
    m = q.groupby(["code", "ym"]).tail(1)[["code", "ym", "close"]].sort_values(["code", "ym"])
    m["ret"] = m.groupby("code")["close"].pct_change()

    con = sqlite3.connect("file:%s?mode=ro" % IND, uri=True)
    im = pd.read_sql("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    m["l1"] = m.code.map(dict(zip(im.code, im.l1)))

    mkt = m.groupby("ym").ret.mean()
    indret = m[m.l1.notna()].groupby(["ym", "l1"]).ret.mean().unstack()
    ex = indret.sub(mkt, axis=0)

    con = sqlite3.connect("file:%s?mode=ro" % CDB, uri=True)
    d = pd.read_sql("SELECT symbol, date, close FROM fut_daily ORDER BY symbol, date", con)
    con.close()
    d["ym"] = d.date.astype(str).str[:6]
    mm = d.groupby(["symbol", "ym"]).tail(1)[["symbol", "ym", "close"]]
    prods = {}
    for sym, g in mm.groupby("symbol"):
        s = g.set_index("ym").close.astype(float).sort_index()
        mom3 = s.rolling(3).mean() / s.shift(3).rolling(3).mean() - 1
        # 连续3月环比改善（材料口径）：月度涨跌连续为正的月数
        up = (s.diff() > 0).astype(int)
        run = up * 0
        cur = 0
        for i, v in enumerate(up.values):
            cur = cur + 1 if v == 1 else 0
            run.iloc[i] = cur
        prods[sym] = pd.DataFrame({"mom3": mom3, "run_up": run})

    # ---------- A 全交叉 IC（12个月前瞻超额）----------
    print("=" * 130)
    print("A 产品动量 × 行业 12个月前瞻超额 IC（Spearman；|IC|越大越有预测力）")
    print("=" * 130)
    hdr = f"{'产品':<8}" + "".join([f"{t:<10}" for t in TARGETS])
    print(hdr)
    best = []
    for sym, nm in NAMES.items():
        if sym not in prods:
            continue
        line = f"{nm:<8}"
        for t in TARGETS:
            if t not in ex.columns:
                line += f"{'—':<10}"
                continue
            j = pd.concat([prods[sym].mom3.rename("p"), ex[t].rename("e")], axis=1).dropna()
            if len(j) < 40:
                line += f"{'—':<10}"
                continue
            fwd = (1 + j.e).rolling(12).apply(np.prod, raw=True).shift(-12) - 1
            ic = j.p.corr(fwd, method="spearman")
            line += f"{ic:>9.3f} "
            if pd.notna(ic):
                best.append((abs(ic), ic, nm, t, len(j)))
        print(line)
    best.sort(reverse=True)
    print("\n最强 8 个配对：")
    for a, ic, nm, t, n in best[:8]:
        print(f"  {nm:<6}→{t:<8} IC={ic:+.3f}  (n={n})")
    worst = sorted(best)[:5]
    print("最弱/反向 5 个配对：")
    for a, ic, nm, t, n in worst:
        print(f"  {nm:<6}→{t:<8} IC={ic:+.3f}  (n={n})")

    # ---------- B 建筑材料这一列 ----------
    print("\n" + "=" * 130)
    print("B 谁最适合做「建筑材料」的代理（水泥需求代理）")
    print("=" * 130)
    if "建筑材料" in ex.columns:
        rows = []
        for sym, nm in NAMES.items():
            if sym not in prods:
                continue
            j = pd.concat([prods[sym].mom3.rename("p"), ex["建筑材料"].rename("e")],
                          axis=1).dropna()
            if len(j) < 40:
                continue
            fwd = (1 + j.e).rolling(12).apply(np.prod, raw=True).shift(-12) - 1
            ic = j.p.corr(fwd, method="spearman")
            pos, neg = fwd[j.p > 0], fwd[j.p < 0]
            rows.append(dict(产品=nm, 月数=len(j), IC_12m=round(ic, 3),
                             涨时超额=round(pos.mean() * 100, 1),
                             跌时超额=round(neg.mean() * 100, 1),
                             差=round((pos.mean() - neg.mean()) * 100, 1)))
        print(pd.DataFrame(rows).sort_values("IC_12m", ascending=False).to_string(index=False))

    # ---------- C 两种定义对比 ----------
    print("\n" + "=" * 130)
    print("C 信号定义对比：3月均价动量（连续值） vs 连续3月环比改善（0/1，材料口径）")
    print("=" * 130)
    print(f"{'产品':<8}{'行业':<10}{'动量IC':>9}{'改善IC':>9}{'动量涨时超额':>13}{'改善触发时超额':>15}")
    for sym, nm, t in [("RB0", "螺纹钢", "钢铁"), ("HC0", "热卷", "钢铁"),
                       ("JM0", "焦煤", "煤炭"), ("CU0", "铜", "有色金属"),
                       ("FG0", "玻璃", "建筑材料"), ("SA0", "纯碱", "建筑材料")]:
        if sym not in prods or t not in ex.columns:
            continue
        j = pd.concat([prods[sym], ex[t].rename("e")], axis=1).dropna()
        if len(j) < 40:
            continue
        fwd = (1 + j.e).rolling(12).apply(np.prod, raw=True).shift(-12) - 1
        ic_m = j.mom3.corr(fwd, method="spearman")
        ic_r = j.run_up.corr(fwd, method="spearman")
        trig = j.run_up >= 3
        m_pos = fwd[j.mom3 > 0].mean() * 100
        m_trig = fwd[trig].mean() * 100 if trig.sum() >= 5 else np.nan
        print(f"{nm:<8}{t:<10}{ic_m:>9.3f}{ic_r:>9.3f}{m_pos:>12.1f}%"
              f"{('%.1f%% (n=%d)' % (m_trig, trig.sum())) if pd.notna(m_trig) else '—':>15}")


if __name__ == "__main__":
    main()
