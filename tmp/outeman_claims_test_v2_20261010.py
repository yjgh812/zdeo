# -*- coding: utf-8 -*-
"""偶特慢慢主张检验 v2 (勘误版): 修复 v1 两缺陷 —— ①reached3 真走出3板口径(v1 在次日2板即返回真, 实测为晋级2板率) ②首板事件跨顶事件全局去重(v1 按(d,c,E)键跨顶重复计数, n 虚增至 68,161). 只读研究, 零交易权. 20261010."""
import sqlite3, statistics as st
from collections import defaultdict

ZT = r'D:/zcodesj/data/zt_pool_history.db'
QFQ = r'D:/zcodesj/data/dragon_quant_qfq.db'

con = sqlite3.connect(ZT); cur = con.cursor()
rows = cur.execute("select date,code,boards from zt_pool where zt_stat='zt' order by date").fetchall(); con.close()
by_date = defaultdict(dict)
for d, c, b in rows:
    by_date[d][c] = b
dates = sorted(by_date); didx = {d: i for i, d in enumerate(dates)}; dl = dates

con = sqlite3.connect(QFQ); cur = con.cursor()
close = {}
for d, c, cl in cur.execute("select date,code,close from stock_daily_meta_qfq where date>=? and date<=?", (dl[0], dl[-1])):
    close[(d, c)] = cl
con.close()

# 旧龙顶: 连板>=5 收束且 streak 期间曾为市场最高板
tops = []
for i, d in enumerate(dl):
    nxt = dl[i + 1] if i + 1 < len(dl) else None
    for c, b in by_date[d].items():
        if b < 5:
            continue
        if nxt and c in by_date[nxt]:
            continue
        if d >= dl[-7]:
            continue
        j, start = i - 1, i
        while j >= 0 and c in by_date[dl[j]] and by_date[dl[j]][c] == b - (i - j):
            start = j; j -= 1
        if any(by_date[dl[k]][c] == max(by_date[dl[k]].values()) for k in range(start, i + 1)):
            tops.append((d, c))

def reached(d, c, k_target):
    """首板后连续走到 k_target 板: d+1..d+k_target-1 每日连板, 第 k_target-1 距离处 boards==k_target"""
    i = didx[d]
    for k in range(1, k_target):
        if i + k >= len(dl):
            return False
        if by_date[dl[i + k]].get(c) != k + 1:
            return False
    return True

def fwd(d, c, n):
    i = didx[d]
    if i + n >= len(dl):
        return None
    p0, p1 = close.get((d, c)), close.get((dl[i + n], c))
    return (p1 / p0 - 1) * 100 if (p0 and p1) else None

win2, ctrl2, win3, ctrl3, winr, ctrlr = [], [], [], [], [], []
seen = set()
for E, S in tops:
    iE = didx[E]
    W = set(dl[j] for j in range(max(0, iE - 1), min(len(dl), iE + 2)))
    for j in range(max(0, iE - 10), min(len(dl), iE + 11)):
        d = dl[j]; prev = dl[j - 1] if j > 0 else None
        for c in by_date[d]:
            if c == S or (d, c) in seen:
                continue
            if by_date[d][c] != 1 or (prev and c in by_date[prev]):
                continue
            seen.add((d, c))
            r2, r3 = reached(d, c, 2), reached(d, c, 3)
            f5, f10 = fwd(d, c, 5), fwd(d, c, 10)
            item = (d, r2, r3, f5, f10)
            if d in W:
                win2.append(r2); win3.append(r3); winr.append(item)
            else:
                ctrl2.append(r2); ctrl3.append(r3); ctrlr.append(item)

def rep(name, a2, a3, ar):
    f5 = [x[3] for x in ar if x[3] is not None]; f10 = [x[4] for x in ar if x[4] is not None]
    print(f'{name}: n={len(a2)} 成2板率={sum(a2)/len(a2)*100:.1f}% 成3板率={sum(a3)/len(a3)*100:.1f}% '
          f'f5中位={st.median(f5):+.2f}% f10中位={st.median(f10):+.2f}%')

print('=== 检验A v2(真3板口径+全局去重) ===')
rep('窗口首板(顶日±1)', win2, win3, winr)
rep('对照首板(±10日非窗口)', ctrl2, ctrl3, ctrlr)
for y in sorted(set(x[0][:4] for x in winr + ctrlr)):
    w = [x for x in winr if x[0].startswith(y)]; cc = [x for x in ctrlr if x[0].startswith(y)]
    p3w = sum(x[2] for x in w) / len(w) * 100 if w else float('nan')
    p3c = sum(x[2] for x in cc) / len(cc) * 100 if cc else float('nan')
    print(f'  {y}: 窗口n={len(w):4d} 成3板率{p3w:5.1f}% | 对照n={len(cc):5d} 成3板率{p3c:5.1f}%')
