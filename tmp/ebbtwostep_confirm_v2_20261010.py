# -*- coding: utf-8 -*-
"""退潮两步确认法检验 v2 (口径修正版). 只读研究, 零交易权. 20261010.
v1 缺陷: 高位股集合取自池内日(当日必涨停+10%), "高位核心大跌<=-5"永假 → 预警日恒0.
v2 口径(冻结):
- mret(d) = 全市场 qfq change_pct 等权均值.
- 近期高位股 H_recent(d) = [d-3, d-1] 内出现过 boards>=5 的股票 (断板日后其当日收益可为大负).
- 预警日 W: mret(W) <= -2 且 存在 c in H_recent(W) 使 ret(W,c) <= -5.
- 活口 S(W) = W 当日 boards>=5 的股票 (崩盘日仍封板的抗跌活口).
- 确认日 C: (W, W+10] 内最后一个 S(W) 成员首次录得 <=-5 的日子 (此后 H 全补跌完成); S(W)=空则无确认.
- 结果: 市场 f5/f10 after W vs after C (等权口径); 附三案例日期核对.
隐含主张: 确认日后的市场环境优于预警日后 (确认=出清尾声/新周期酝酿).
"""
import sqlite3, statistics as st
from collections import defaultdict

QFQ = r'D:/zcodesj/data/dragon_quant_qfq.db'
ZT = r'D:/zcodesj/data/zt_pool_history.db'

con = sqlite3.connect(QFQ); cur = con.cursor()
m = defaultdict(list)
pret = {}
for d, c, p in cur.execute("select date,code,change_pct from stock_daily_meta_qfq where date>='20200101' and change_pct is not null"):
    p = float(p)
    m[d].append(p)
    pret[(d, c)] = p
con.close()
dates = sorted(m)
mret = {d: sum(v) / len(v) for d, v in m.items()}

con = sqlite3.connect(ZT); cur = con.cursor()
rows = cur.execute("select date,code,boards from zt_pool where zt_stat='zt' order by date").fetchall()
con.close()
by_date = defaultdict(dict)
for d, c, b in rows:
    by_date[d][c] = b
dl = [d for d in dates if d in by_date]
didx = {d: i for i, d in enumerate(dl)}

# 近期高位股索引: date -> codes that had boards>=5 in [d-3, d-1]
recent_high = defaultdict(set)
for i, d in enumerate(dl):
    for k in range(max(0, i - 3), i):
        recent_high[d] |= {c for c, b in by_date[dl[k]].items() if b >= 5}

warns = []
for i, d in enumerate(dl):
    if mret.get(d, 0) > -2.0:
        continue
    if any(pret.get((d, c)) is not None and pret[(d, c)] <= -5 for c in recent_high[d]):
        warns.append(d)
warns_f = []
for w in warns:
    if not warns_f or didx[w] - didx[warns_f[-1]] > 10:
        warns_f.append(w)
print(f'预警日事件: {len(warns_f)} 个: {warns_f}')

def market_fwd(d, n):
    i = didx[d]
    if i + n >= len(dl):
        return None
    v = m.get(dl[i + n])
    return sum(v) / len(v) if v else None

resW5, resW10, resC5, resC10, cdays, noc = [], [], [], [], [], []
for W in warns_f:
    S = set(by_date[W])  # 崩盘日仍封板的活口
    if not S:
        noc.append((W, None, None)); continue
    C = None
    for j in range(didx[W] + 1, min(didx[W] + 11, len(dl))):
        t = dl[j]
        alive = [c for c in S if not any(pret.get((tk, c)) is not None and pret[(tk, c)] <= -5 for tk in dl[didx[W] + 1:j + 1])]
        if not alive:
            C = t
            break
    w5, w10 = market_fwd(W, 5), market_fwd(W, 10)
    if w5 is not None: resW5.append(w5)
    if w10 is not None: resW10.append(w10)
    if C:
        gap = didx[C] - didx[W]
        cdays.append((W, C, gap))
        c5, c10 = market_fwd(C, 5), market_fwd(C, 10)
        if c5 is not None: resC5.append(c5)
        if c10 is not None: resC10.append(c10)
    else:
        noc.append((W, None, None))

print(f'有确认日: {len(cdays)} / 无确认(10日内活口未全补跌): {len(noc)}')
if resW5:
    print(f'预警日后: f5={st.median(resW5):+.2f}% f10={st.median(resW10):+.2f}% (n={len(resW5)})')
if resC5:
    print(f'确认日后: f5={st.median(resC5):+.2f}% f10={st.median(resC10):+.2f}% (n={len(resC5)})')
print('\n事件明细 (W=预警, C=确认, gap=交易日):')
for W, C, gap in cdays:
    print(f'  W={W} C={C} gap={gap}')
for W, C, gap in noc:
    print(f'  W={W} C=无(10日内活口未全补跌)')
