# -*- coding: utf-8 -*-
"""持仓阶段哨（每日，只读呈现层，零交易权）。

主人例证驱动（海螺水泥四段划分 2026-12-05）：识别每只持仓处于底部/突破/上涨/下跌哪个阶段，
输出持有端排雷参考。持仓真值=westock MCP 实时（宪法铁律，禁本地缓存）。
判定口径与立项侦察一致：上涨段=close>MA250 且 MA250 20日斜率>0；下跌段=close<MA250 且斜率<0；其余=过渡带。
挂链：daily_attribution_run.cmd（22:35 归因链尾部）。
"""
import io
import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

DB = r'file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.qfq.db'.replace('.qfq.db', '.db')
LOG = r'D:\zcodesj\data\stage_holdings_ledger.jsonl'
LATEST_MD = r'D:\zcodesj\path_placeholder'.replace('path_placeholder', r'reports\stage_holdings_latest.md')


def fetch_positions():
    sys.path.insert(0, r'D:\workbuddyspace')
    from westock_client import WeStockClient
    resp = WeStockClient().call('portfolio_paper_positions', {})
    if not resp or not resp.get('ok'):
        raise RuntimeError('westock positions fetch failed: %r' % (resp,))
    data = resp.get('data') or {}
    positions = data.get('positions') or []
    if not positions:
        raise RuntimeError('westock positions empty (unexpected)')
    rows = []
    for p in positions:
        code = str(p.get('code', ''))[-6:]
        rows.append({
            'code': code,
            'name': p.get('name', ''),
            'cost': float(p.get('costPrice') or 0),
            'price': float(p.get('currentPrice') or 0),
            'qty': int(float(p.get('quantity') or 0)),
        })
    return rows


def stage_of(close_arr):
    if len(close_arr) < 300:
        return '数据不足'
    ma = pd.Series(close_arr).rolling(250).mean().to_numpy()
    slope = np.full(len(close_arr), np.nan)
    slope[250:] = (ma[250:] - ma[230:-20]) / 20.0
    c, m, s = close_arr[-1], ma[-1], slope[-1]
    if c > m and s > 0:
        return '上涨段'
    if c < m and s < 0:
        return '下跌段'
    return '过渡带'


def main():
    t0 = time.time()
    pos = fetch_positions()
    codes = [r['code'] for r in pos]
    con = sqlite3.connect(DB, uri=True)
    qmarks = ','.join('?' * len(codes))
    df = pd.read_sql_query(
        'SELECT code, date, close FROM stock_daily_meta_qfq WHERE code IN (%s) AND date >= "20140101" ORDER BY code, date' % qmarks,
        con, params=codes)
    con.close()
    stage_map = {}
    dd_map = {}
    for code, g in df.groupby('code', sort=False):
        arr = g['close'].to_numpy(dtype=float)
        stage_map[code] = stage_of(arr)
        if len(arr) >= 250:
            hi250 = float(np.nanmax(arr[-250:]))
            dd_map[code] = round(100.0 * (arr[-1] / hi250 - 1.0), 1)
        else:
            dd_map[code] = None

    up, dn, mid = [], [], []
    for r in pos:
        st = stage_map.get(r['code'], '数据不足')
        pnl = round(100.0 * (r['price'] / r['cost'] - 1.0), 1) if r['cost'] else None
        row = {**r, 'stage': st, 'pnl_pct': pnl, 'dd250': dd_map.get(r['code'])}
        if st == '上涨段':
            up.append(row)
        elif st == '下跌段':
            dn.append(row)
        else:
            mid.append(row)

    today = time.strftime('%Y%m%d')
    ledger_row = {
        'date': today,
        'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
        'total': len(pos),
        'up': len(up),
        'mid': len(mid),
        'down': len(dn),
        'down_codes': [r['code'] for r in dn],
    }
    with open(LOG, 'a', encoding='utf-8', newline='') as f:
        f.write(json.dumps(ledger_row, ensure_ascii=False) + '\n')

    lines = []
    lines.append('# 持仓阶段哨 ' + today)
    lines.append('')
    lines.append('口径=MA250+20日斜率（立项侦察同款）；持仓=westock MCP 实时真值。呈现层零交易权。')
    lines.append('')
    lines.append('总持仓 %d：上涨段 %d / 过渡带 %d / 下跌段 %d（耗时 %.0fs）' % (
        len(pos), len(up), len(mid), len(dn), time.time() - t0))
    for title, group in (('下跌段（趋势走坏维度参考）', dn), ('上涨段（持有依据参考）', up), ('过渡带', mid)):
        lines.append('')
        lines.append('## %s（%d 只）' % (title, len(group)))
        lines.append('')
        lines.append('| 代码 | 名称 | 成本 | 现价 | 盈亏% | 距250日高点回撤% |')
        lines.append('|---|---|---|---|---|---|')
        for r in sorted(group, key=lambda x: (x['dd250'] if x['dd250'] is not None else 0)):
            lines.append('| %s | %s | %.3f | %.2f | %s | %s |' % (
                r['code'], r['name'], r['cost'], r['price'],
                ('%.1f' % r['pnl_pct']) if r['pnl_pct'] is not None else '-',
                ('%.1f' % r['dd250']) if r['dd250'] is not None else '-'))
    with open(LATEST_MD, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(lines))
    print('[stage-holdings] %s total=%d up=%d mid=%d down=%d -> %s' % (
        today, len(pos), len(up), len(mid), len(dn), LATEST_MD))
    return 0


if __name__ == '__main__':
    sys.exit(main())
