# -*- coding: utf-8 -*-
"""name_full_refresh_daily.py — 全量名称表日刷新（名称滞后根修复, 2026-12-05 第十四道继续令）

背景: stock_info 静态快照滞后更名(603838 *ST四通 vs 实时四通股份, SOP 364补记十六),
  逐例人工 override 随发现随修=治标。本件=根修复: 每日拉免费全量名称表
  (akshare stock_info_a_code_name, 5582 只, 实测含全部 11 只滞后更名正确现名),
  落盘 data/name_full_latest.json。
消费: stock_name_lookup.py 第三源(优先级 overrides > name_full > bj92 > stock_info)。
边界: 接口若挂(本机封控家族风险), 保留上一日产物+日志结构化错误 exit 1; 全量拉取
  ~12 秒; 名称仅用于展示/校验, 非交易字段。
"""
import json
import os
import sys
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

OUT = r"D:\zcodesj\data\name_full_latest.json"


def main():
    import akshare as ak
    df = ak.stock_info_a_code_name()
    if df is None or df.empty or "code" not in df.columns:
        print("[name_full][ERROR] 全量名称表拉取空")
        return 1
    mapping = {str(r["code"]).zfill(6): str(r["name"]).strip()
               for _, r in df.iterrows()}
    prev_n = 0
    if os.path.exists(OUT):
        try:
            prev_n = len(json.load(open(OUT, encoding="utf-8")).get("names") or {})
        except Exception:
            prev_n = 0
    doc = {"updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "count": len(mapping), "names": mapping}
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(tmp, OUT)
    print("[name_full][OK] %d 只(上日 %d) -> name_full_latest.json" % (len(mapping), prev_n))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        print("[name_full][ERROR] %s: %s" % (type(e).__name__, str(e)[:120]))
        sys.exit(1)
