#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""main_roe_consumer_audit_20261126.py — 主库 stock_factors_fundamental.roe 与因子库 roe 列的消费端只读审计
================================================================================
背景(SOP 三百六十九/三百七十一/三百七十二): 主库 dragon_quant.db 的 stock_factors_fundamental.roe 自 2026-07-02 起
被夜间更新程序(tulong_daily_update.py Phase4 L1221)按百分数口径原样写入(此前为小数口径), 因子库 factor_pit.db
按报告期快照继承了这两期。改根因前必须先查清: 谁在读这两张表的 roe 列、各自假设什么口径、是否在计划任务链内。

本件全程只读: Python os.walk 遍历两个根目录(本机 grep -r 输出带反斜杠路径, 接管道会静默返回空, 故不用 shell 管道),
对每个 .py 判定: 是否引用主库表 / 因子库表、含 roe 的代码行、口径线索(阈值/÷100/×100 的正则, 仅作提示)、
是否被计划任务链引用(任务动作 → 启动器 .cmd → 脚本 → 脚本内静态引用的 .py, 两层)。
产物 reports/MAIN_ROE_CONSUMER_AUDIT_20261126.json。用法: python -I analysis/main_roe_consumer_audit_20261126.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ZC, WB = r"D:\zcodesj", r"D:\workbuddyspace"
OUT = os.path.join(ZC, "reports", "MAIN_ROE_CONSUMER_AUDIT_20261126.json")
SKIP = {".git", ".zcode", "__pycache__", "node_modules", "archive", "strategy_libs", "site-packages", ".cache",
        ".pytest_cache", "backup", ".mypy_cache", ".ruff_cache", "dist", "build"}
SKIP_PREFIX = (".venv", "venv", ".tox")
MAIN_RE = re.compile(r"stock_factors_fundamental(?!_pit)")      # 主库表(排除因子库的 _pit / _pit_v2 表)
PIT_RE = re.compile(r"stock_factors_fundamental_pit|get_pit_factor")
ROE_LINE = re.compile(r"\broe\b", re.I)
THR_DEC = re.compile(r"roe\w*\]?\s*(?:>|>=|<|<=)\s*0\.\d+|ROE[A-Z_]*\s*=\s*0\.\d+", re.I)       # 小数口径阈值(如 >0.10)
THR_INT = re.compile(r"roe\w*\]?\s*(?:>|>=|<|<=)\s*-?[1-9]\d*(?:\.\d+)?\b|ROE[A-Z_]*\s*=\s*-?[1-9]\d*(?:\.\d+)?\b", re.I)  # 整数阈值(如 >10)
DIV100 = re.compile(r"\broe\w*\s*\]?\s*/\s*100", re.I)
MUL100 = re.compile(r"\broe\w*\s*\]?\s*\*\s*100\b", re.I)
PYREF = re.compile(r"[A-Za-z0-9_\-./\\:]+\.py\b")


def walk_py(root, cap=80000):
    n = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP and not d.startswith(SKIP_PREFIX)]
        for fn in fns:
            if fn.endswith(".py"):
                n += 1
                if n > cap:
                    return
                yield os.path.join(dp, fn)


def scheduled_py():
    """计划任务可达的 .py(两层静态引用), 返回 {小写文件名: [任务名]} 与 {小写文件名: 完整路径}。"""
    ps = ('[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-ScheduledTask | ForEach-Object { '
          '$_.TaskName + "|" + (($_.Actions | ForEach-Object { $_.Execute + " " + $_.Arguments + " " + $_.WorkingDirectory }) -join " ; ") }')
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)
    by_name, task_of, launcher_txt = {}, {}, []
    for line in r.stdout.decode("utf-8", errors="replace").splitlines():
        if "|" not in line:
            continue
        task, action = line.split("|", 1)
        refs = [m for m in re.findall(r'[A-Za-z]:\\[^\s"&|;]+\.(?:cmd|bat|py)', action)]
        refs += [m for m in re.findall(r'(?<![\w/\\])[^\s"&|;\\/]+\.py\b', action)]
        for ref in refs:
            base = os.path.basename(ref).lower()
            task_of.setdefault(base, set()).add(task)
            if ref.lower().endswith((".cmd", ".bat")) and os.path.isfile(ref):
                launcher_txt.append((task, open(ref, encoding="utf-8", errors="replace").read()))
            elif os.path.isfile(ref):
                by_name.setdefault(base, ref)
    for task, txt in launcher_txt:
        for m in re.findall(r'[A-Za-z]:\\[^\s"&|;]+\.py\b', txt):
            base = os.path.basename(m).lower()
            task_of.setdefault(base, set()).add(task)
            by_name.setdefault(base, m)
        for m in re.findall(r'(?<![\w/\\])[^\s"&|;\\/]+\.py\b', txt):
            task_of.setdefault(os.path.basename(m).lower(), set()).add(task)
    first = dict(by_name)
    for base, path in first.items():          # 第二层: 被调度脚本静态引用的 .py
        try:
            txt = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in PYREF.findall(txt):
            b2 = os.path.basename(m.replace("\\", "/")).lower()
            if b2 != base:
                task_of.setdefault(b2, set()).update(task_of.get(base, set()))
    return {k: sorted(v) for k, v in task_of.items()}, first


def main():
    t0 = time.time()
    sched, sched_paths = scheduled_py()
    hits, n_files = [], 0
    for root in (ZC, WB):
        for p in walk_py(root):
            n_files += 1
            try:
                if os.path.getsize(p) > 3_000_000:
                    continue
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            uses_main, uses_pit = bool(MAIN_RE.search(txt)), bool(PIT_RE.search(txt))
            if not (uses_main or uses_pit):
                continue
            lines = [(i + 1, s.strip()[:170]) for i, s in enumerate(txt.split("\n")) if ROE_LINE.search(s)]
            if not lines:
                continue
            code = "\n".join(s for _, s in lines)
            hits.append(dict(
                root="zcodesj" if root == ZC else "workbuddyspace", path=p, rel=os.path.relpath(p, root),
                uses_main_table=uses_main, uses_pit_table=uses_pit, n_roe_lines=len(lines), roe_lines=lines[:14],
                hints=dict(decimal_threshold=bool(THR_DEC.search(code)), integer_threshold=bool(THR_INT.search(code)),
                           divide_by_100=bool(DIV100.search(code)), multiply_by_100=bool(MUL100.search(code))),
                scheduled_tasks=sched.get(os.path.basename(p).lower(), [])))
    main_c = [h for h in hits if h["uses_main_table"]]
    pit_c = [h for h in hits if h["uses_pit_table"]]
    json.dump(dict(built_at=time.strftime("%F %T"), n_py_scanned=n_files, n_scheduled_py=len(sched),
                   main_table_roe_consumers=main_c, pit_roe_consumers=[dict(path=h["path"], n_roe_lines=h["n_roe_lines"], hints=h["hints"],
                                                                           scheduled_tasks=h["scheduled_tasks"]) for h in pit_c]),
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("扫描 .py %d 个 | 计划任务可达 .py %d 个 | 耗时 %.0fs" % (n_files, len(sched), time.time() - t0))
    print("引用主库表 stock_factors_fundamental 且代码含 roe 的脚本: %d 个 | 引用因子库表/取数函数且含 roe 的: %d 个" % (len(main_c), len(pit_c)))
    print("\n主库表 roe 消费脚本(根目录 | 是否调度链内 | 口径线索 D=小数阈值 I=整数阈值 /=÷100 x=×100 | roe 行数 | 路径):")
    for h in sorted(main_c, key=lambda x: (not x["scheduled_tasks"], x["root"], x["rel"])):
        f = h["hints"]
        print("  %-14s | %-4s | %s%s%s%s | %3d | %s" % (h["root"], "是" if h["scheduled_tasks"] else "否",
              "D" if f["decimal_threshold"] else ".", "I" if f["integer_threshold"] else ".", "/" if f["divide_by_100"] else ".", "x" if f["multiply_by_100"] else ".",
              h["n_roe_lines"], h["rel"]))
    sch = [h for h in main_c if h["scheduled_tasks"]]
    print("\n其中在调度链内的 %d 个:" % len(sch))
    for h in sch:
        print("  %s | 任务 %s" % (h["rel"], h["scheduled_tasks"]))
    print("\n落", OUT)


if __name__ == "__main__":
    sys.exit(main())
