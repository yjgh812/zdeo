# -*- coding: utf-8 -*-
"""偶特慢慢两条可结构化主张检验. 只读研究, 零交易权. 20261010.
A: "旧龙见顶前后1个交易日, 往往就是新龙首板的时间窗口" -> 窗口首板 vs 邻域非窗口首板的成龙率(10日内连续走出3板)/f5/f10.
   旧龙定义: 连板>=5的streak收束(顶日E), 且streak期间至少一日为市场最高板.
B: "7板是短线重要压力坎, 6板之后进入警戒" -> 连板晋级率按板数曲线 P(boards==k+1 | boards==k).
"""
import sqlite3, statistics as st
from collections import defaultdict

ZT = r'D:/zcodesj/data/zt_pool_history.db'
QFQ = r'D:/zcodesj/data/dragon_quant_qfq.db'

con = sqlite3.connect(ZT)
cur = con.cursor()
rows = cur.execute("select date, code, boards from zt_pool where zt_stat='zt' order by date").fetchall()
con.close()
by_date = defaultdict(dict)   # date -> {code: boards}
for d, c, b in rows:
    by_date[d][c] = b
dates = sorted(by_date)
didx = {d: i for i, d in enumerate(dates)}
D0, DN = dates[0], dates[-1]

# qfq 收盘价 (前复权) 供 f5/f10
con = sqlite3.connect(QFQ)
cur = con.cursor()
close = {}
for d, c, cl in cur.execute("select date,code,close from stock_daily_meta_qfq where date>=? and date<=?", (D0, DN)):
    close[(d, c)] = cl
con.close()

# ---------- 检验A: 旧龙见顶窗口 ----------
# streak 收束日: (d,c,b) 满足 d+1 无该股涨停(或 d 为样本末日), 且 b>=5
# streak 期间为市场最高板: streak 内存在某日 boards == 当日市场 max
old_dragon_tops = []   # (E, code, top_board)
date_list = dates
for i, d in enumerate(date_list):
    nxt = date_list[i + 1] if i + 1 < len(date_list) else None
    for c, b in by_date[d].items():
        if b < 5:
            continue
        ended = (nxt is None) or (c not in by_date[nxt])
        if not ended:
            continue
        if d >= date_list[-6]:
            continue  # 顶日太靠近样本末端, 前瞻窗口不完整
        # streak 起点回溯
        j, start = i - 1, i
        while j >= 0 and c in by_date[date_list[j]] and by_date[date_list[j]][c] == b - (i - j):
            start = j
            j -= 1
        # streak 期间是否为市场最高板
        was_max = False
        for k in range(start, i + 1):
            dd = date_list[k]
            if by_date[dd][c] == max(by_date[dd].values()):
                was_max = True
                break
        if was_max:
            old_dragon_tops.append((d, c, b))
print(f'旧龙顶事件(连板>=5收束且曾为市场最高板): {len(old_dragon_tops)} 个')

# 首板事件索引: (d,c) boards==1, 且前一日无该股涨停(保证串首)
first_boards = {}
for i, d in enumerate(date_list):
    prev = date_list[i - 1] if i > 0 else None
    for c, b in by_date[d].items():
        if b == 1 and (prev is None or c not in by_date[prev]):
            first_boards[(d, c)] = i

def window_of(E):
    i = didx[E]
    return set(date_list[j] for j in range(max(0, i - 1), min(len(date_list), i + 2)))

def reached3(d, c):
    """首板后连续走出3板: 存在 k=1..9 使 (d+k, c) boards==k+1"""
    i = didx[d]
    for k in range(1, 10):
        if i + k >= len(date_list):
            return False
        dd = date_list[i + k]
        if by_date[dd].get(c) == k + 1:
            return True
        if c in by_date[dd]:
            return False  # 串断
    return False

def fwd(d, c, n):
    i = didx[d]
    if i + n >= len(date_list):
        return None
    p0, p1 = close.get((d, c)), close.get((date_list[i + n], c))
    return (p1 / p0 - 1) * 100 if (p0 and p1) else None

# 窗口首板 vs 邻域对照(顶日±10日内非窗口日首板; 同一顶事件邻域)
win, ctrl = [], []
used = set()
for E, S, tb in old_dragon_tops:
    W = window_of(E)
    iE = didx[E]
    for j in range(max(0, iE - 10), min(len(date_list), iE + 11)):
        d = date_list[j]
        for c in by_date[d]:
            if c == S or (d, c) not in first_boards:
                continue
            key = (d, c, E)
            if key in used:
                continue
            used.add(key)
            r3 = reached3(d, c)
            f5, f10 = fwd(d, c, 5), fwd(d, c, 10)
            item = (d, c, E, r3, f5, f10)
            if d in W:
                win.append(item)
            else:
                ctrl.append(item)

def summary(name, arr):
    if not arr:
        print(f'  {name}: n=0')
        return
    p3 = sum(1 for x in arr if x[3]) / len(arr) * 100
    f5 = [x[4] for x in arr if x[4] is not None]
    f10 = [x[5] for x in arr if x[5] is not None]
    print(f'  {name}: n={len(arr)} 成龙率(10日内走出3板)={p3:.1f}% f5中位={st.median(f5):+.2f}% f10中位={st.median(f10):+.2f}%')

print('\n=== 检验A: 窗口首板 vs 邻域对照 ===')
summary('窗口首板(旧龙顶E-1/E/E+1)', win)
summary('对照首板(顶日±10日非窗口)', ctrl)
# 分年
years = sorted(set(x[0][:4] for x in win + ctrl))
for y in years:
    w = [x for x in win if x[0].startswith(y)]
    cc = [x for x in ctrl if x[0].startswith(y)]
    p3w = sum(1 for x in w if x[3]) / len(w) * 100 if w else float('nan')
    p3c = sum(1 for x in cc if x[3]) / len(cc) * 100 if cc else float('nan')
    print(f'  {y}: 窗口n={len(w):3d} 成龙率{p3w:5.1f}% | 对照n={len(cc):5d} 成龙率{p3c:5.1f}%')

# ---------- 检验B: 连板晋级率曲线 ----------
print('\n=== 检验B: 连板晋级率曲线 P(k+1板 | k板) ===')
cont = defaultdict(int)
total = defaultdict(int)
for i, d in enumerate(date_list[:-1]):
    nxt = date_list[i + 1]
    for c, b in by_date[d].items():
        if b < 2 or b > 10:
            continue
        total[b] += 1
        if by_date[nxt].get(c) == b + 1:
            cont[b] += 1
for k in sorted(total):
    print(f'  {k}板→{k+1}板: n={total[k]:5d} 晋级率={cont[k]/total[k]*100:.1f}%')
