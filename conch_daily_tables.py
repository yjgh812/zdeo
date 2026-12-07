#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""conch_daily_tables.py -- 海螺双法每日全表报告（夜链 4n 第6步，零交易权，失败不阻断）。

把当晚三个桶+冠军组的 JSON 产物渲染成一张主人可读的 markdown 全表：
  reports/conch_daily_tables_latest.md
覆盖主人原始要求「全A股选出所有股票，标注选股方法/行业/概念/现价/涨跌幅/热点，用表格让我看到」——
此前全表只在会话里手工渲染（一次性文件），本脚本使其成为每晚自动产物。

数据真源 = data/conch_v21_annotated_latest.json + data/conch_v3_champion_latest.json（只读渲染，零计算）。
"""
import json
import os
import sys
import time
import traceback

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = r"D:\zcodesj"
ANNOT = os.path.join(ROOT, "data", "conch_v21_annotated_latest.json")
CHAMP = os.path.join(ROOT, "data", "conch_v3_champion_latest.json")
OUT = os.path.join(ROOT, "reports", "conch_daily_tables_latest.md")


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return ("%.1f" % v)
    return str(v)


def table(rows, cols, headers):
    if not rows:
        return "_（今日无）_\n"
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(fmt(r.get(c)) for c in cols) + " |")
    return "\n".join(lines) + "\n"


def main():
    a = json.load(open(ANNOT, encoding="utf-8"))
    c = json.load(open(CHAMP, encoding="utf-8"))
    # 名称唯一接口强制校准（宪法 §8 LANGUAGE：出现 ❌ 禁止发布；XD/ST 等实时状态以接口为准）
    try:
        import stock_name_lookup as snl
        for sec in ("A底部突破", "A2箱体突破", "B底部埋伏", "B底部埋伏全池"):
            for r in a.get(sec) or []:
                try:
                    r["name"] = snl.get_name(str(r.get("code", "")))
                except Exception:
                    pass
        for r in c.get("名单") or []:
            try:
                r["name"] = snl.get_name(str(r.get("code", "")))
            except Exception:
                pass
    except ImportError:
        log("⚠ stock_name_lookup 不可用，按 JSON 原名渲染（发布前仍须过 verify_stock_names）")
    pd_ = a.get("price_date") or c.get("price_date") or "?"
    upd = a.get("updated") or c.get("updated") or time.strftime("%F %H:%M")
    L = []
    L.append("# 海螺双法每日全表（数据日 %s，生成 %s）" % (pd_, upd))
    L.append("")
    L.append("> 性质：阶段标注工具，非买入依据。介入唯一依据=市场宽度≥40%%+主人裁决+执行闸门；持有=+-8%%硬止损。")
    L.append("")
    L.append("全市场宽度状态与介入开关见晨报第1行；本表=当晚三桶+冠军组全量清单。")
    L.append("")
    # 0) 冠军组（抓大涨专用）
    ch = c.get("名单") or []
    L.append("## 〇、V3.2 抓大涨冠军组（%d 只）——深跌40%%+RS前10%%+量能分位85-95%%扳机" % len(ch))
    L.append("")
    L.append(table(ch, ["code", "name", "行业", "现价", "RS60", "量能分位", "周线量能", "换手%", "距前高", "距低点", "近20日涨跌"],
                   ["代码", "名称", "行业", "现价", "RS60", "量能分位%", "周线量能", "换手%", "距前高%", "距低点%", "20日%"]))
    L.append("")
    # 1) A 底部突破
    A = a.get("A底部突破") or []
    L.append("## 一、A区·底部突破（V2.2，%d 只）——长期承压+刚离底+上穿年线站稳+距20日高≥-2%%" % len(A))
    L.append("")
    L.append(table(A, ["code", "name", "行业", "现价", "距年线", "突破后天数", "距前高", "距前低", "当日涨跌", "近20日涨跌", "概念", "热点", "业绩预告"],
                   ["代码", "名称", "行业", "现价", "距年线%", "突破后天数", "距前高%", "距低点%", "当日%", "20日%", "概念", "热点", "业绩预告"]))
    L.append("")
    # 2) A2 箱体
    A2 = a.get("A2箱体突破") or []
    L.append("## 二、A2区·箱体突破（%d 只）" % len(A2))
    L.append("")
    L.append(table(A2, ["code", "name", "行业", "现价", "距年线", "箱宽", "突破后天数", "距前高", "当日涨跌", "近20日涨跌", "概念", "热点", "警示"],
                   ["代码", "名称", "行业", "现价", "距年线%", "箱宽%", "突破后天数", "距前高%", "当日%", "20日%", "概念", "热点", "警示"]))
    L.append("")
    # 3) B 埋伏 Top20
    B = a.get("B底部埋伏") or []
    L.append("## 三、B区·底部埋伏 Top20（排序榜）")
    L.append("")
    L.append(table(B, ["rank", "code", "name", "行业", "现价", "缩量比", "距前高", "距前低", "行业内PB分位", "利润改善", "当日涨跌", "近20日涨跌", "概念", "热点", "业绩预告", "未来热点"],
                   ["名次", "代码", "名称", "行业", "现价", "缩量比", "距前高%", "距低点%", "行业PB分位", "利润改善", "当日%", "20日%", "概念", "热点", "业绩预告", "未来热点"]))
    L.append("")
    # 4) B 全池
    BP = a.get("B底部埋伏全池") or []
    L.append("## 四、B区·底部埋伏全池（%d 只）" % len(BP))
    L.append("")
    L.append(table(BP, ["rank", "code", "name", "行业", "现价", "缩量比", "距前低", "行业内PB分位", "近20日涨跌", "概念", "热点", "业绩预告", "未来热点"],
                   ["名次", "代码", "名称", "行业", "现价", "缩量比", "距低点%", "行业PB分位", "20日%", "概念", "热点", "业绩预告", "未来热点"]))
    L.append("")
    # 5) 校验与排雷摘要
    fx = a.get("校验_B全池血统失败数")
    fa = a.get("校验_A底部V21失败数")
    drops = a.get("drops") or {}
    L.append("## 五、校验与排雷")
    L.append("")
    L.append("- B全池血统独立校验失败：%s 项%s" % (fx, "（明细见 data/conch_v21_annotated_latest.json）" if fx else ""))
    L.append("- A底部V2.1校验失败：%s 项" % (fa,))
    if drops:
        L.append("- 今日排雷（任一维度淘汰数）：%s" % "，".join("%s %s" % (k, v) for k, v in list(drops.items())[:12]))
    L.append("")
    text = "\n".join(L)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    log("每日全表 → %s（%d 字符，冠军%d/A%d/A2%d/B榜%d/全池%d）" % (
        OUT, len(text), len(ch), len(A), len(A2), len(B), len(BP)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
