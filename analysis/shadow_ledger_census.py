# -*- coding: utf-8 -*-
"""影子台账全量盘点（census）——只读工具。

扫描 data/ 下 *shadow* 文件，按新鲜度分类并输出盘点报告到 reports/。
不动任何台账；关停处置走"消费方核查→呈请"流程，本工具只盘点。
"""
import glob
import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

DATA = r'D:\zcodesj\data'
NOW = time.time()
TODAY = time.strftime('%Y%m%d')

rows = []
for f in glob.glob(os.path.join(DATA, '*shadow*')):
    base = os.path.basename(f)
    try:
        age = (NOW - os.path.getmtime(f)) / 86400
    except OSError:
        continue
    n = 0
    if f.endswith('.jsonl'):
        fh = open(f, 'rb')
        for _ in fh:
            n += 1
        fh.close()
    rows.append((base, os.path.getsize(f), n, age))

rows.sort(key=lambda r: r[3])
active = [r for r in rows if r[3] <= 2]
mid = [r for r in rows if 2 < r[3] <= 14]
stale = [r for r in rows if r[3] > 14]

lines = []
lines.append('# 影子台账全量盘点（census）' + TODAY)
lines.append('')
lines.append('只读盘点，未动任何台账。处置纪律：关停前必查消费方（grep+schtasks 双查）。')
lines.append('')
lines.append('| 分类 | 数量 | 处置 |')
lines.append('|---|---|---|')
lines.append('| A 活跃（<=2天） | %d | 5 组有 prereg 判据已注册 SLA（12-05 补注册双共识/HIST20日，注册表现 6 项） |' % len(active))
lines.append('| B 中间带（2-14天） | %d | 随产线会话逐个归类 |' % len(mid))
lines.append('| C 停更>14天（僵尸候选） | %d | 消费方核查批 -> 关停呈请批 |' % len(stale))
lines.append('')
lines.append('总文件数 %d，停更>14天 %d 个。' % (len(rows), len(stale)))
lines.append('')
lines.append('## 有判据在跑的 5 组')
lines.append('')
lines.append('| 影子 | 判据 | 进度 | SLA 注册 |')
lines.append('|---|---|---|---|')
lines.append('| 双共识 | fwd5 日度聚类 t>=2 且 >=100 信号日 | 59/100 t=0.70 | 已注册 12-05 |')
lines.append('| HIST 20日标签 | 累积 100 信号日比对新旧 Top20 前瞻收益 | 12-05 接入 | 已注册 12-05 |')
lines.append('| 冷门篮子 | locked_active（COLD_BASKET_V1/V2） | 前向在跑 | prereg 锚在，窗口待产线确认 |')
lines.append('| 双闸 V1/V2 | 三门+样本门；V2=J1/J2 | 11-26 asof 全 False | prereg 锚在 |')
lines.append('| 低位低波格 | H-R11 滚动检验 t=5.46 | 1134 行 | 独立影子版不接夜链 |')
lines.append('')
lines.append('## C 类停更清单')
lines.append('')
for base, sz, n, age in stale:
    lines.append('- %s | 停更 %d 天 | %dB | %d 行' % (base, int(age), int(sz), n))
lines.append('')
lines.append('推荐规则化处置：消费方双查（grep+schtasks）零命中即入关停呈请批，呈请后批量执行。')

report = '\n'.join(lines)
out = os.path.join(r'D:\zcodesj\reports', 'SHADOW_LEDGER_CENSUS_' + TODAY + '.md')
w = open(out, 'w', encoding='utf-8', newline='')
w.write(report)
w.close()
print('census done: total=%d active=%d mid=%d stale=%d -> %s' % (len(rows), len(active), len(mid), len(stale), out))
