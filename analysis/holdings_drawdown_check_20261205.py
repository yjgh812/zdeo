# -*- coding: utf-8 -*-
"""持仓体检：186 只模拟盘持仓的「峰值回撤 + 阶段」分布（只读，零交易动作）。

背景：第三批外部材料核验发现，5 只真赢家从峰值回撤 21%~72% 才被注意到。
本脚本对当前全部持仓做同样体检：
  · 从一年（250交易日）最高收盘的回撤
  · 峰值出现在多久之前
  · 是否仍在 MA150（30周线）上方
  · 与"兆易创新剧本"（峰值后回撤 ≥20%）的匹配度

数据：westock MCP 实时持仓（2026-12-05 拉取）+ qfq 收盘（唯一价格真源）。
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
OUT = r"D:\zcodesj\reports\holdings_drawdown_check_20261205.md"

# 2026-12-05 westock MCP 实时持仓的 186 只代码
CODES = """601728 601939 600900 601288 601328 601006 601985 601988 002127 300017
601919 300131 000100 601668 002936 601916 600926 601169 000983 000001
601800 600928 600694 600035 600018 600020 600704 002011 600626 600737
601118 002966 601077 600000 600380 605338 600015 600685 000560 300059
601601 601166 000007 000011 600887 601997 600739 300015 002086 600012
601390 601816 600019 600027 600406 601669 600585 601818 601665 600350
600820 000778 002807 000728 600023 601156 600688 600098 603697 002690
600320 601577 002223 603939 600016 601528 601598 002958 600028 603233
003816 600371 601880 600566 600201 002091 601000 002099 000429 001965
600886 000900 000895 600674 600377 603899 603858 601766 600977 603323
000415 603311 603408 601117 601098 601658 601998 002948 601128 601825
601860 002946 603279 601188 600998 600529 600919 601838 600872 000623
601717 600521 300761 002351 300122 002003 600233 002270 002608 600285
002727 002164 603871 000888 600648 600834 603466 600410 600156 000598
002638 002033 300498 600007 000828 600398 600741 600750 600993 603587
003010 002588 601518 000902 600908 002839 601018 000999 600258 600754
601187 603317 000039 600496 301107 603336 300719 002036 600025 300561
603766 000883 000521 002340 000786 002372 605158 000026 600729 000860
300940 603928 600765 600859 000995 003029""".split()

MA_WIN = 150
PEAK_WIN = 250


def main():
    con = sqlite3.connect("file:%s?mode=ro" % MAIN, uri=True)
    info = pd.read_sql("SELECT code, name FROM stock_info", con)
    con.close()
    info["code"] = info["code"].astype(str).str.zfill(6)
    nmap = dict(zip(info.code, info.name))

    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    q = pd.read_sql("SELECT date, code, close FROM stock_daily_meta_qfq "
                    "WHERE (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])

    latest = q.date.max()
    rows = []
    missing = []
    for c in CODES:
        g = q[q.code == c]
        if len(g) < 60:
            missing.append(c)
            continue
        s = g.set_index("date").close.astype(float)
        cur = float(s.iloc[-1])
        w = s.iloc[-PEAK_WIN:]
        pk = float(w.max())
        pk_d = w.idxmax()
        days_since_pk = len(s) - 1 - s.index.get_loc(pk_d)
        dd = (cur / pk - 1) * 100
        ma = s.rolling(MA_WIN).mean().iloc[-1]
        above = bool(cur > ma) if pd.notna(ma) else None
        # 从峰值回撤 ≥20% 且峰值出现在近15个月内 = 「兆易创新剧本」
        pattern = bool(dd <= -20 and days_since_pk <= 320)
        rows.append(dict(code=c, name=nmap.get(c, ""), 现价=round(cur, 2),
                         峰值=round(pk, 2), 峰值日=pk_d, 峰值距今交易日=days_since_pk,
                         距峰值=round(dd, 1), 在MA150上=above,
                         兆易剧本=pattern))
    df = pd.DataFrame(rows)
    print(f"持仓 {len(CODES)} 只，可分析 {len(df)} 只，缺数据 {len(missing)} 只：{missing}")
    print(f"价格截止 {latest}\n")

    n_pat = int(df.兆易剧本.sum())
    n_above = int((df.在MA150上 == True).sum())
    deep = df[df.距峰值 <= -30]
    print("=== 分布 ===")
    print(f"距峰值回撤 ≥20%（兆易剧本）：{n_pat} 只 / {len(df)}")
    print(f"距峰值回撤 ≥30%：{len(deep)} 只")
    print(f"仍在 MA150 上方：{n_above} 只（{n_above/len(df)*100:.1f}%）—— 全市场是 12.2%")
    print(f"回撤中位数：{df.距峰值.median():.1f}%\n")

    print("=== 回撤最深的 20 只 ===")
    cols = ["code", "name", "现价", "峰值", "峰值日", "峰值距今交易日", "距峰值", "在MA150上"]
    print(df.sort_values("距峰值").head(20)[cols].to_string(index=False))

    print("\n=== 仍在 MA150 上方的（强势保留区）===")
    strong = df[df.在MA150上 == True].sort_values("距峰值", ascending=False)
    print(strong.head(15)[cols].to_string(index=False))

    # 写报告
    L = []
    L.append("# 持仓峰值回撤体检（%s，价格截至 %s）\n" % (
        pd.Timestamp.today().strftime("%Y-%m-%d"), latest))
    L.append("> 只读体检，零交易动作。背景：第三批外部材料核验发现 5 只真赢家从峰值回撤 21%~72%；")
    L.append("> 本表对全部 186 只持仓做同样检查。「兆易剧本」= 距峰值回撤≥20% 且峰值出现在近15个月内。\n")
    L.append("## 总览\n")
    L.append("| 指标 | 数值 |")
    L.append("|---|---|")
    L.append(f"| 持仓 | {len(df)} 只 |")
    L.append(f"| 距峰值回撤 ≥20%（兆易剧本） | **{n_pat} 只** |")
    L.append(f"| 距峰值回撤 ≥30% | {len(deep)} 只 |")
    L.append(f"| 仍在 MA150 上方 | {n_above} 只（{n_above/len(df)*100:.1f}%）vs 全市场 12.2% |")
    L.append(f"| 回撤中位数 | {df.距峰值.median():.1f}% |\n")
    L.append("## 回撤最深 30 只\n")
    L.append("| 代码 | 名称 | 现价 | 峰值 | 峰值日 | 峰值距今(交易日) | 距峰值 | MA150上 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in df.sort_values("距峰值").head(30).itertuples():
        L.append(f"| {r.code} | {r.name} | {r.现价} | {r.峰值} | {r.峰值日} | "
                 f"{r.峰值距今交易日} | **{r.距峰值}%** | {'是' if r.在MA150上 else '否'} |")
    L.append("\n## 仍在 MA150 上方的持仓\n")
    L.append("| 代码 | 名称 | 现价 | 距峰值 | MA150上 |")
    L.append("|---|---|---|---|---|")
    for r in strong.itertuples():
        L.append(f"| {r.code} | {r.name} | {r.现价} | {r.距峰值}% | 是 |")
    L.append("\n> 注意：①卖出决策必须逐只走 executor 与主人裁决，本表只描述状态不构成卖出建议；")
    L.append("> ②「距峰值」描述的是**股价**从一年高点的回落，不是您的盈亏——多数深回撤票是峰值之后才买入的，")
    L.append("> 您的浮盈浮亏一律以 westock 实时持仓为准；③峰值距今按交易日计。")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"\n→ {OUT}")


if __name__ == "__main__":
    main()
