# -*- coding: utf-8 -*-
"""个股上涨阶段识别·立项侦察（只读，2026-12-05）。

主人例证：海螺水泥 2016 底部 -> 2016.08~12 突破 -> 2016.12~2020.08 上涨(+283%) -> 之后下跌。
侦察回答两问（第三问持仓排雷另跑）：
Q1 滞后成本：趋势确认信号相对真值上涨段起点的滞后天数与滞后期间涨幅占比
Q2 假突破率：信号触发后前向收益分布与回落失败率

真值上涨段定义（事后标注，仅统计用）：
  L = 滚动250日收盘价最低点（局部低点）
  H = L 之后 750 个交易日内最高收盘点
  若 close[H]/close[L] - 1 >= 0.8 且跨度>=120交易日 => 一个真值上涨段 (L, H)
信号定义（侦察版）：
  确认日 = L 之后首个满足 [close > MA250 且 MA250 的20日斜率>0] 连续成立 5 个交易日 的日期
"""
import io
import sqlite3
import sys

import numpy as np
import pandas as pd

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

DB = r'file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro'
MIN_GAIN = 0.8
MIN_SPAN = 120
CONFIRM_DAYS = 5


def load_all():
    con = sqlite3.connect(DB, uri=True)
    df = pd.read_sql(
        "SELECT code, date, close FROM stock_daily_meta_qfq WHERE date>='20140101' ORDER BY code, date",
        con)
    con.close()
    return df


def analyze_stock(g):
    """返回 (滞后列表, 信号事件列表)。g 已按日期排序。"""
    close = g['close'].to_numpy(dtype=float)
    n = len(close)
    if n < 500:
        return [], []
    dates = g['date'].to_numpy()
    ma = pd.Series(close).rolling(250).mean().to_numpy()
    slope = np.full(n, np.nan)
    slope[250:] = (ma[250:] - ma[230:-20]) / 20.0
    ok = (close > ma) & (slope > 0)

    # 信号确认日：ok 连续 CONFIRM_DAYS 天的首日
    confirm = np.zeros(n, dtype=bool)
    run = 0
    for i in range(n):
        run = run + 1 if ok[i] else 0
        if run == CONFIRM_DAYS:
            confirm[i - CONFIRM_DAYS + 1] = True

    # 真值上涨段
    segs = []
    # 局部低点：close[i] 是前后各250日(前看后看窗口)最低的近似 => 用滚动min位置
    s = pd.Series(close)
    roll_min = s.rolling(250).min()
    is_low = (close == roll_min.to_numpy()) & (np.arange(n) >= 250)
    low_idx = np.where(is_low)[0]
    # 去重相邻低点（保留首个）
    filtered = []
    for i in low_idx:
        if not filtered or i - filtered[-1] > 60:
            filtered.append(int(i))
    for li in filtered:
        end = min(n, li + 750)
        if end - li < MIN_SPAN + 1:
            continue
        seg_close = close[li:end]
        hi_rel = int(np.argmax(seg_close))
        hi = li + hi_rel
        if hi - li < MIN_SPAN:
            continue
        gain = close[hi] / close[li] - 1.0
        if gain >= MIN_GAIN:
            # 段内首个确认日
            seg_confirm = np.where(confirm[li:hi])[0]
            lag_days = int(seg_confirm[0]) if len(seg_confirm) else None
            lag_pct = (close[li + seg_confirm[0]] / close[li] - 1.0) if lag_days is not None else None
            segs.append((dates[li], dates[hi], gain, lag_days, lag_pct))

    # 信号事件（全部确认日，用于假突破统计），去密：同一连续确认块只取首个
    events = np.where(confirm)[0]
    dedup = []
    for i in events:
        if not dedup or i - dedup[-1] > 20:
            dedup.append(int(i))
    evs = []
    for i in dedup:
        if i + 120 >= n:
            continue
        f120 = close[i + 120] / close[i] - 1.0
        below = close[i + 1:i + 121] < ma[i] * 0.97
        fail = bool(below.any())
        evs.append((dates[i], f120, fail))
    return segs, evs


def main():
    df = load_all()
    print('rows=%d codes=%d' % (len(df), df['code'].nunique()))
    all_segs = []
    all_evs = []
    n_proc = 0
    for code, g in df.groupby('code', sort=False):
        segs, evs = analyze_stock(g)
        all_segs.extend(segs)
        all_evs.extend(evs)
        n_proc += 1
    print('processed=%d segments=%d events=%d' % (n_proc, len(all_segs), len(all_evs)))

    lines = []
    lines.append('# 个股上涨阶段识别·立项侦察 2026-12-05')
    lines.append('')
    lines.append('只读侦察。真值段=滚动250日低点->其后750日内高点，涨幅>=80%% 且跨度>=120交易日；')
    lines.append('确认信号=收盘>MA250 且 MA250 20日斜率>0，连续5日成立的首日。')
    lines.append('')
    sd = pd.DataFrame(all_segs, columns=['low_date', 'high_date', 'gain', 'lag_days', 'lag_pct'])
    if len(sd):
        n_lag = sd['lag_days'].notna().sum()
        lines.append('## Q1 滞后成本（真值段 %d 个，其中确认信号覆盖 %d 段=%.0f%%）' % (len(sd), n_lag, 100.0 * n_lag / max(1, len(sd))))
        lines.append('')
        if n_lag:
            lag = sd.loc[sd['lag_days'].notna(), 'lag_days']
            lagp = sd.loc[sd['lag_days'].notna(), 'lag_pct']
            lines.append('| 指标 | 读数 |')
            lines.append('|---|---|')
            lines.append('| 滞后交易日 中位/均值/P25/P75 | %d / %.0f / %d / %d |' % (
                lag.median(), lag.mean(), int(lag.quantile(0.25)), int(lag.quantile(0.75))))
            lines.append('| 滞后期间涨幅占全段涨幅比例 中位/均值 | %.1f%% / %.1f%% |' % (
                100 * lagp.median(), 100 * lagp.mean()))
            lines.append('| 滞后<=30日 的段占比 | %.1f%% |' % (100 * (lag <= 30).mean()))
            lines.append('| 滞后>90日 的段占比 | %.1f%% |' % (100 * (lag > 90).mean()))
            lines.append('')
            lines.append('信号未覆盖段（%d 个）= 全程未满足确认条件的上涨段，为该框架天然漏单。' % (len(sd) - n_lag))
    ed = pd.DataFrame(all_evs, columns=['date', 'f120', 'fail'])
    if len(ed):
        lines.append('')
        lines.append('## Q2 信号触发后前向表现（事件 %d 个）' % len(ed))
        lines.append('')
        lines.append('| 指标 | 读数 |')
        lines.append('|---|---|')
        lines.append('| fwd120 中位/均值 | %.2f%% / %.2f%% |' % (100 * ed['f120'].median(), 100 * ed['f120'].mean()))
        lines.append('| fwd120>0 占比 | %.1f%% |' % (100 * (ed['f120'] > 0).mean()))
        lines.append('| fwd120>20%% 占比 | %.1f%% |' % (100 * (ed['f120'] > 0.2).mean()))
        lines.append('| 120日内收盘跌破确认日MA250×0.97 的比例（失败率） | %.1f%% |' % (100 * ed['fail'].mean()))
    lines.append('')
    lines.append('## 结论待读（供立项呈请）')
    lines.append('')
    lines.append('Q1 若滞后占比中位显著低于 100%%，说明确认滞后值得付（吃到主升段大部分）。')
    lines.append('Q2 若 fwd120 中位显著为正且失败率可接受，说明"确认后买入"有统计基础；')
    lines.append('买入端接线仍须 prereg 新指纹（趋势域三条判死档案的边界声明）。持有端（排雷）不受此限。')
    out = r'D:\zcodesj\reports\STAGE_ANALYSIS_RECON_20261205.md'
    w = open(out, 'w', encoding='utf-8', newline='')
    w.write('\n'.join(lines))
    w.close()
    print('report -> %s' % out)
    print('\n'.join(lines[:40]))


if __name__ == '__main__':
    main()
