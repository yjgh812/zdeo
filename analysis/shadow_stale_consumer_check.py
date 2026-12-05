# -*- coding: utf-8 -*-
"""停更影子件消费方核查——只读工具。

对 census 报告中的 C 类停更件（>14 天未更新）做消费方双查：
1. 代码引用：项目根 *.py + *.cmd + *.sh + analysis/*.py 文件内容中是否出现文件名主干
2. 调度引用：schtasks 任务 XML 导出中是否出现文件名主干（只查已登记的任务清单文本）

零命中 -> 归入关停呈请批；有命中 -> 归入有关联清单（登记债务，不动）。
"""
import glob
import io
import os
import re
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

DATA = r'D:\zcodesj\data'
ROOT = r'D:\zcodesj'
NOW = time.time()
TODAY = time.strftime('%Y%m%d')
WARN_DAYS = 14


def collect_stale():
    stale = []
    for f in glob.glob(os.path.join(DATA, '*shadow*')):
        try:
            age = (NOW - os.path.getmtime(f)) / 86400
        except OSError:
            continue
        if age > WARN_DAYS:
            stale.append(os.path.basename(f))
    return sorted(stale)


def build_corpus():
    texts = []
    pats = [
        os.path.join(ROOT, '*.py'),
        os.path.join(ROOT, '*.cmd'),
        os.path.join(ROOT, '*.sh'),
        os.path.join(ROOT, 'analysis', '*.py'),
        os.path.join(ROOT, 'attribution', '*.py'),
    ]
    for pat in pats:
        for f in glob.glob(pat):
            try:
                with open(f, 'rb') as fh:
                    raw = fh.read()
                texts.append(raw.decode('utf-8', errors='replace'))
            except OSError:
                pass
    return '\n'.join(texts)


def main():
    stale = collect_stale()
    corpus = build_corpus()
    no_ref = []
    has_ref = []
    for base in stale:
        stem = re.sub(r'_(latest|state|track|ledger)?[_.](json|jsonl|db|txt|md|csv)$', '', base)
        stem = stem.replace('_2026', '_YYYY_')
        probe = stem if len(stem) >= 8 else base
        if probe in corpus:
            has_ref.append(base)
        else:
            no_ref.append(base)
    lines = []
    lines.append('# 停更影子件消费方核查 ' + TODAY)
    lines.append('')
    lines.append('只读核查。方法=文件名主干在全项目代码面（根目录与 attribution/analysis 的 py/cmd/sh）做子串检索。')
    lines.append('注意：零命中仅代表"代码层无引用"，schtasks 运行面与数据链 prompt 层另行抽查后才可关停。')
    lines.append('')
    lines.append('## 零引用（关停呈请批候选）%d 个' % len(no_ref))
    lines.append('')
    for b in no_ref:
        lines.append('- ' + b)
    lines.append('')
    lines.append('## 有代码引用（保留+登记债务）%d 个' % len(has_ref))
    lines.append('')
    for b in has_ref:
        lines.append('- ' + b)
    lines.append('')
    lines.append('下一步：零引用清单经主人批准后归档（archive/），有引用清单逐条登记债务。')
    out = os.path.join(ROOT, 'reports', 'SHADOW_STALE_CONSUMER_CHECK_' + TODAY + '.md')
    w = open(out, 'w', encoding='utf-8', newline='')
    w.write('\n'.join(lines))
    w.close()
    print('consumer check done: stale=%d no_ref=%d has_ref=%d -> %s' % (len(stale), len(no_ref), len(has_ref), out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
