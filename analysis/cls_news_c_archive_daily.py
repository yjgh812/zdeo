# -*- coding: utf-8 -*-
"""cls_news_c_archive_daily.py — 财联社电报 C 级全流归档器（2026-12-05 第十道继续令落地）

背景: 题材根源溯源审计实锤"起点事件可见性缺口"——A/B 级档案(SOP 364补记六,
  20261011 prereg 冻结集)约 74 条/日, 11-27 量子行情起点事件两档档案均失明
  (reports/theme_root_cause_analysis_20261204.md §八)。C 级电报为全量快讯流,
  前向归档后 S1 里程碑积累/S6 公告窗/题材源头回溯的词面可见性大幅提升。
边界(重要): 本件只写**独立新文件** data/cls_news_c_archive.jsonl,
  **不触碰** A/B 档案与其 prereg 判读集(cls_news_archive.jsonl 一字不动);
  签名语义唯一 owner=cls_news_mcp._cls_request(复用不复制, 同 A/B 先例);
  历史回填已证不可行(cls_more 无日期寻址), 本件 forward-only。
输出: data/cls_news_c_archive.jsonl (append, 按 id 幂等去重;
  每行=id/ctime/dt/level/title/brief[截500])
挂载: cls_news_run.cmd 第二行(ClsNewsArchive_Hourly 每小时)。
自检: 写后读回核行数; 新增 0=合法幂等态; 结构化错误 exit 1。
"""
import os
import sys
import json
from datetime import datetime

sys.path.insert(0, r"D:\zcodesj")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from cls_news_mcp import _cls_request  # 签名语义单一 owner, 禁复制

ARCHIVE = r"D:\zcodesj\data\cls_news_c_archive.jsonl"
RN = 50         # 单页上限(实测 rn=50 可用, 80/100 返回空, 与 A/B 先例一致)
# 如实限制: 翻页参数实测无效(last_time 两页完全重叠), 本件=单页 50 条/次靠每小时增量累积,
# 极端高密度时段(>50条/时)会有间隙——前向观测集非全量真相, 消费方按此边界使用。
MAX_PAGES = 1   # 翻页无效, 仅取最新一页


def main():
    seen = set()
    n_exist = 0
    if os.path.exists(ARCHIVE):
        with open(ARCHIVE, encoding="utf-8") as f:
            for line in f:
                try:
                    seen.add(json.loads(line)["id"])
                    n_exist += 1
                except Exception:
                    continue
    collected, last_ct, pages = {}, None, 0
    while pages < MAX_PAGES:
        extra = {"rn": RN}
        if last_ct is not None:
            extra["last_time"] = last_ct
        items = _cls_request("/v1/roll/get_roll_list", extra)
        if not items:
            break
        pages += 1
        hit_old = False
        for it in items:
            iid = it.get("id")
            ct = it.get("ctime")
            if iid in seen:
                hit_old = True
                continue
            if iid is not None and iid not in collected:
                collected[iid] = {
                    "id": iid,
                    "ctime": ct,
                    "dt": datetime.fromtimestamp(ct or 0).strftime("%Y-%m-%d %H:%M"),
                    "level": it.get("level"),
                    "title": (it.get("title") or "")[:120],
                    "brief": (it.get("brief") or it.get("content") or "")[:500],
                }
            if isinstance(ct, int) and (last_ct is None or ct < last_ct):
                last_ct = ct
        if hit_old:
            break
    rows = sorted(collected.values(), key=lambda r: r["ctime"] or 0)
    if rows:
        with open(ARCHIVE, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    n_after = 0
    if os.path.exists(ARCHIVE):
        with open(ARCHIVE, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    n_after += 1
    assert n_after == n_exist + len(rows), "读回核数失败 %d != %d+%d" % (n_after, n_exist, len(rows))
    ab = [str(r["level"]) + ":" + (r["title"] or r["brief"])[:20] for r in rows[-3:]]
    print("[cls_c_archive] pages=%d 存量=%d 新增=%d 总=%d 最新样例=%s" % (
        pages, n_exist, len(rows), n_after, ab if ab else "无"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("[cls_c_archive] FAIL %s: %s" % (type(e).__name__, e))
        sys.exit(1)
