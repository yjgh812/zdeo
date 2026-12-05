# -*- coding: utf-8 -*-
"""主人选股验收筛选（2026-12-05，只读呈现，零交易动作）。

判据全部来自当日体系实证（每条标注出处）：
  1) 上涨段：close>MA250 且 MA250 20日斜率>0          —— 阶段识别侦察（839d62dd）
  2) 回调买点区：距250日高点回撤 8%~35%               —— 不追新高（追热必输 K2）；回调不破位
  3) 偏离MA20温和：bias20 ∈ (-15%, +6%)              —— 偏离20日线负向规律（K4 单调线）
  4) 非次新：上市满 400 交易日                        —— 次新负向规律（K20 最硬 t=-7.9）
  5) 价格 ≤30 元                                      —— 宪法铁律
  6) 中温带流动性：近20日均额 ∈ 全市场 P20~P80        —— 避开最热档（K2）与死水
  7) 近5日温和：5日累计涨跌 ∈ (-8%, +6%)              —— 不在加速段追入（回踩法黄金带思路）
排序：回调适中度（15~25% 最优）+ 近5日接近零轴，取前列人工终选 3 只。
"""
import io
import sqlite3
import sys

import numpy as np
import pandas as pd

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, r'D:\zcodesj')
sys.path.insert(0, r'D:\zcodesj\multifactor')
DB = r'file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro'


def main():
    con = sqlite3.connect(DB, uri=True)
    df = pd.read_sql_query(
        'SELECT code, date, close, amount FROM stock_daily_meta_qfq '
        'WHERE date >= "20230101" ORDER BY code, date', con)
    con.close()

    rows = []
    for code, g in df.groupby('code', sort=False):
        # 宇宙纪律：剔除科创板(688/689)与北交所(4/8开头)
        if code.startswith('688') or code.startswith('689') or code[0] in ('4', '8'):
            continue
        close = g['close'].to_numpy(dtype=float)
        amt = g['amount'].to_numpy(dtype=float)
        dates = g['date'].to_numpy()
        n = len(close)
        if n < 500:
            continue
        s = pd.Series(close)
        ma250 = s.rolling(250).mean().to_numpy()
        ma20 = s.rolling(20).mean().to_numpy()
        slope = np.full(n, np.nan)
        slope[250:] = (ma250[250:] - ma250[230:-20]) / 20.0
        c_now, m250, sl = close[-1], ma250[-1], slope[-1]
        # 1) 上涨段
        if not (c_now > m250 and sl > 0):
            continue
        hi250 = float(np.nanmax(close[-250:]))
        dd = c_now / hi250 - 1.0
        # 2) 回调买点区
        if not (-0.35 <= dd <= -0.08):
            continue
        m20 = ma20[-1]
        bias20 = c_now / m20 - 1.0
        # 3) 偏离温和
        if not (-0.15 < bias20 < 0.06):
            continue
        # 4) 非次新
        if n < 400 + 250:
            continue
        # 5) 价格
        if not (c_now <= 30.0):
            continue
        # 6) 中温带（后置：先用均额初值，全局分位后再滤）
        amt20 = float(np.nanmean(amt[-20:]))
        ret5 = c_now / close[-6] - 1.0
        # 7) 近5日温和
        if not (-0.08 < ret5 < 0.06):
            continue
        # 8) 企稳：近20日未创60日新低（假确认防御——侦察Q2 62.7%失败族的对症过滤）
        lo20 = float(np.nanmin(close[-20:]))
        lo60 = float(np.nanmin(close[-60:]))
        if lo20 <= lo60 * 1.02:
            continue
        rows.append({
            'code': code, 'last_date': dates[-1], 'close': round(float(c_now), 2),
            'dd250': round(100 * dd, 1), 'bias20': round(100 * bias20, 1),
            'ret5': round(100 * ret5, 1), 'amt20': amt20,
            'amt_rank_ready': True,
        })

    res = pd.DataFrame(rows)
    if res.empty:
        print('EMPTY')
        return
    p20, p80 = res['amt20'].quantile(0.20), res['amt20'].quantile(0.80)
    res = res[(res['amt20'] >= p20) & (res['amt20'] <= p80)].copy()
    # 排名：回调适中度（|dd+20|越小越好）+ 近5日接近零轴
    res['score'] = (res['dd250'] + 20).abs() + res['ret5'].abs() * 100 * 0.5
    res = res.sort_values('score')
    # 名称 + ST 过滤
    import stock_name_lookup as nlu
    out = []
    for _, r in res.head(40).iterrows():
        try:
            nm = nlu.get_name(r['code'])
        except Exception:
            nm = ''
        if not nm or 'ST' in nm.upper() or '退' in nm:
            continue
        out.append({**r.to_dict(), 'name': nm})
    lines = []
    lines.append('# 主人选股验收筛选 2026-12-05')
    lines.append('')
    lines.append('判据出处：上涨段（阶段侦察）/ 回调区+偏离温和+非次新+中温带（规律库 K2/K4/K20）/ 30元铁律。')
    lines.append('')
    lines.append('| 代码 | 名称 | 收盘 | 距250日高点 | 偏离MA20 | 近5日 | 20日均额(亿) |')
    lines.append('|---|---|---|---|---|---|---|')
    for r in out[:20]:
        lines.append('| %s | %s | %.2f | %.1f%% | %.1f%% | %.1f%% | %.2f |' % (
            r['code'], r['name'], r['close'], r['dd250'], r['bias20'], r['ret5'], r['amt20'] / 1e8))
    p = r'D:\zcodesj\reports\SCREEN_FOR_MASTER_20261205.md'
    w = open(p, 'w', encoding='utf-8', newline='')
    w.write('\n'.join(lines))
    w.close()
    print('通过过滤 %d 只，输出前 %d -> %s' % (len(res), len(out[:20]), p))
    for r in out[:20]:
        print('%s %s 收盘%.2f 回撤%.1f%% 偏离MA20 %.1f%% 近5日 %.1f%%' % (
            r['code'], r['name'], r['close'], r['dd250'], r['bias20'], r['ret5']))


if __name__ == '__main__':
    main()
