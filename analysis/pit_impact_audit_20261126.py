#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""pit_impact_audit_20261126.py — 财务因子库(factor_pit.db)受影响列的生产影响面审计（只读）
================================================================================
背景(2026-11-25 发现): factor_pit.db 的 v2 表在 2026 中报/三季报两期存在数据缺陷:
  roe 列单位混用(写成百分数)、lev/pm/ato 几乎全空、三季报 droe 整列为空。
本件回答: 哪些「计划任务 → 启动器 → 脚本(传递闭包)」会读到 factor_pit 库的受影响列。
方法: PowerShell 列全部非微软计划任务 → 解析启动器(.cmd/.bat)与直接调用的 .py →
      在脚本正文里找被调用的其他 .py(最多 3 层) → 逐脚本判定是否引用 factor_pit 库
      以及是否用到受影响列(roe/droe/lev/pm/ato 整词)。
只用 Python 做遍历: 本机 grep -r 输出的路径带反斜杠, 经 xargs/read 会被当转义符吃掉而
静默返回空(2026-11-26 实证), 故不用 shell 管道。
只读、零写入源库、零交易权。输出 reports/PIT_IMPACT_AUDIT_20261126.json + 控制台摘要。
用法: python -I analysis/pit_impact_audit_20261126.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = r"D:\zcodesj\reports\PIT_IMPACT_AUDIT_20261126.json"
ZC = r"D:\zcodesj"
ROOTS = (ZC, r"D:\workbuddyspace", r"D:\reasonix")
SUBDIRS = ("", "analysis", "tools_tb", "tools", "tmp", "portrait_agent", "attribution", "scripts")
AFFECTED = ("roe", "droe", "lev", "pm", "ato")
WORD = re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(AFFECTED))
TOKEN_PY = re.compile(r"([A-Za-z]:\\[\w\\.\-]+\.py|[\w][\w\\./\-]*\.py)")
TOKEN_CMD = re.compile(r"[A-Za-z]:\\[\w\\.\-]+\.(?:cmd|bat)")
QUOTED_PY = re.compile(r"[\"']([\w\\./\-]+\.py)[\"']")


def read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def resolve(token, base_dir):
    tok = token.replace("\\", "/")
    cands = []
    if re.match(r"^[A-Za-z]:/", tok):
        cands.append(tok)
    else:
        cands.append(os.path.join(base_dir, tok))
        for r in ROOTS:
            cands.append(os.path.join(r, tok))
            for sd in SUBDIRS:
                cands.append(os.path.join(r, sd, os.path.basename(tok)))
    for c in cands:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return None


def list_tasks():
    cmd = ("Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' } | ForEach-Object { "
           "'{0}{1} :: {2}' -f $_.TaskPath, $_.TaskName, "
           "($_.Actions | ForEach-Object { \"$($_.Execute) $($_.Arguments)\" }) -join ' | ' }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    txt = r.stdout.decode("gbk", errors="replace")
    tasks = []
    for line in txt.splitlines():
        if " :: " in line:
            name, actions = line.split(" :: ", 1)
            tasks.append((name.strip(), actions.strip()))
    return tasks


def closure(entry_tokens, base_dir, max_depth=3):
    """返回 {脚本路径: (深度, 被谁调用)}"""
    seen = {}
    frontier = [(t, 1, "<task>") for t in entry_tokens]
    while frontier:
        tok, depth, parent = frontier.pop()
        path = resolve(tok, base_dir)
        if not path or path in seen or depth > max_depth:
            continue
        seen[path] = (depth, parent)
        src = read(path)
        for m in list(TOKEN_PY.findall(src)) + list(QUOTED_PY.findall(src)) + list(TOKEN_CMD.findall(src)):
            if os.path.normpath(m.replace("\\", "/")) != path.replace("\\", "/"):
                frontier.append((m, depth + 1, os.path.basename(path)))
    return seen


def profile(path):
    src = read(path)
    hits = []
    if "factor_pit" in src:
        for i, line in enumerate(src.splitlines(), 1):
            cols = sorted(set(c.lower() for c in WORD.findall(line)))
            if cols:
                hits.append((i, cols, line.strip()[:160]))
    return hits


def main():
    t0 = time.time()
    tasks = list_tasks()
    task_rows, all_scripts = [], {}
    for name, actions in tasks:
        toks = TOKEN_CMD.findall(actions) + [m for m in TOKEN_PY.findall(actions)]
        base = os.path.dirname(toks[0]) if toks else ZC
        scripts = closure(toks, base)
        row = dict(task=name, actions=actions[:200], n_scripts=len(scripts), consumers=[])
        for p, (d, parent) in sorted(scripts.items()):
            all_scripts[p] = min(all_scripts.get(p, 9), d)
            hits = profile(p)
            if hits:
                row["consumers"].append(dict(script=p, depth=d, via=parent,
                                             columns=sorted({c for _, cs, _ in hits for c in cs}),
                                             n_lines=len(hits), sample=hits[:6]))
        row["affected"] = bool(row["consumers"])
        task_rows.append(row)

    # 全目录直接消费方(不论是否被调度)
    direct = []
    for root in ROOTS[:1]:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in (".git", ".zcode", "archive", "__pycache__", "node_modules", ".venv_ml")]
            for f in fn:
                if f.endswith(".py"):
                    p = os.path.join(dp, f)
                    hits = profile(p)
                    if hits:
                        direct.append(dict(script=os.path.relpath(p, root),
                                           columns=sorted({c for _, cs, _ in hits for c in cs}),
                                           n_lines=len(hits),
                                           scheduled=os.path.normpath(p) in all_scripts))
    direct.sort(key=lambda r: (not r["scheduled"], r["script"]))
    out = dict(built_at=time.strftime("%F %T"),
               defect="factor_pit v2: 2026中报/三季报 roe 单位混用, lev/pm/ato 缺失, 三季报 droe 为空",
               affected_columns=list(AFFECTED), n_tasks=len(tasks),
               n_tasks_affected=sum(1 for r in task_rows if r["affected"]),
               tasks_affected=[r for r in task_rows if r["affected"]],
               tasks_clean=[r["task"] for r in task_rows if not r["affected"]],
               direct_consumers=direct, n_direct=len(direct),
               n_direct_scheduled=sum(1 for r in direct if r["scheduled"]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"计划任务 {len(tasks)} 个 | 触达 factor_pit 受影响列的任务 {out['n_tasks_affected']} 个 "
          f"| 目录内直接消费脚本 {len(direct)} 个(其中被调度 {out['n_direct_scheduled']} 个) | {time.time()-t0:.1f}s")
    for r in out["tasks_affected"]:
        print(f"\n[任务] {r['task']}")
        for c in r["consumers"]:
            print(f"    {'  ' * c['depth']}← {c['script'].replace(ZC + os.sep, '')}  列={c['columns']}  命中行={c['n_lines']}")
            for ln, cols, txt in c["sample"][:3]:
                print(f"    {'  ' * c['depth']}     L{ln} {txt[:130]}")
    print(f"\n落 {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
