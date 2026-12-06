# -*- coding: utf-8 -*-
"""威科夫量价体系·本地事件研究实证 20261007
真源: dragon_quant_qfq.db (唯一回测价格源) 表 stock_daily_meta_qfq
宇宙: A股全市场剔688/689(科创)/920(北交所); ST未滤(注记); 次新由rolling窗满天然排除
口径: 事件t触发 -> 入场=次日开盘; fwd5/10/20/60 = close(t+k)/entry-1 (毛收益)
     涨停开盘不可成交剔除(主板10%/创业板20%按2020-08-24分界)
     附-8%硬止损路径模拟(PEAD教训: 侦察必须自带止损模拟)
对照: 臂3a=裸突破精确复现methodology_crosscheck突破三臂口径
零交易权: 只读研究, 输出json+控制台表
"""
import sqlite3, json, sys, time
import numpy as np
import pandas as pd

DB = r'D:/zcodesj/data/dragon_quant_qfq.db'
OUT = r'D:/zcodesj/tmp/wyckoff_arms_result_20261007.json'
BLOCKS = ['000_','001_','002_','003_','300_','301_','600_','601_','603_','605_']

def limit_rate(code, date):
    # 返回涨停开盘判定阈值
    if code.startswith(('300','301')):
        return 0.195 if date >= 20200824 else 0.095
    return 0.095

def process_stock(code, df):
    """df已按date升序, 返回 dict[arm] -> list[(event_idx, entry_idx, fwd_rets, stop_ret)]"""
    if len(df) < 140:
        return {}
    o = df['open'].values; h = df['high'].values; l = df['low'].values
    c = df['close'].values; v = df['volume'].values.astype(float)
    d = df['date'].values
    s = pd.Series(c)
    pct = (c / np.roll(c, 1) - 1) * 100; pct[0] = 0.0
    ma20v = pd.Series(v).rolling(20).mean().shift(1).values
    L20 = pd.Series(l).rolling(20).min().shift(1).values
    H20 = pd.Series(h).rolling(20).max().shift(1).values
    H60 = pd.Series(h).rolling(60).max().shift(1).values
    L120 = pd.Series(l).rolling(120).min().shift(1).values
    H15 = pd.Series(h).rolling(15).max().shift(1).values
    L15 = pd.Series(l).rolling(15).min().shift(1).values
    A15v = pd.Series(v).rolling(15).mean().shift(1).values
    A60v = pd.Series(v).rolling(60).mean().shift(1).values
    n = len(df)
    with np.errstate(invalid='ignore', divide='ignore'):
        vr = v / ma20v
    events = {}
    for i in range(n):
        if not np.isfinite(L20[i]) or L20[i] <= 0: continue
        # 臂1 Spring 盘中版
        pen = (L20[i] - l[i]) / L20[i]
        if l[i] < L20[i] and pen <= 0.03 and c[i] >= L20[i] and np.isfinite(vr[i]):
            tag = 'spring'
            if vr[i] < 1.0: tag = 'spring_quiet'
            elif vr[i] > 1.5: tag = 'spring_loud'
            events.setdefault(tag, []).append(i)
            if c[i] >= H20[i] * 0.85:
                events.setdefault('spring_narrow', []).append(i)
        # 臂1b 破位/收回在后面单独扫描(需要前瞻)
        # 臂2 UTAD
        if h[i] > H20[i] and c[i] < H20[i] and np.isfinite(H60[i]) and c[i] >= H60[i] * 0.9 and np.isfinite(vr[i]):
            events.setdefault('utad', []).append(i)
            if vr[i] >= 1.5:
                events.setdefault('utad_loud', []).append(i)
        # 臂3 SOS 区间前提
        if np.isfinite(H15[i]) and np.isfinite(L15[i]) and L15[i] > 0 and np.isfinite(A15v[i]) and np.isfinite(A60v[i]) and A60v[i] > 0:
            rng_ok = (H15[i] / L15[i] - 1) <= 0.15
            shrink = A15v[i] < 0.85 * A60v[i]
            if rng_ok and shrink and c[i] > H20[i] and vr[i] >= 1.5:
                events.setdefault('sos_range', []).append(i)
        # 臂3a 裸突破(对照, 复现突破三臂)
        if c[i] > H20[i] and np.isfinite(vr[i]) and vr[i] >= 1.5:
            events.setdefault('bare_breakout', []).append(i)
        # 臂4 努力结果
        if np.isfinite(H60[i]) and c[i] >= H60[i] * 0.95 and vr[i] >= 2.0 and pct[i] <= 1.0:
            events.setdefault('hi_stall', []).append(i)
            body = (c[i] - l[i]) / (h[i] - l[i]) if h[i] > l[i] else 0.5
            if body < 0.4:
                events.setdefault('hi_stall_strong', []).append(i)
        if np.isfinite(L120[i]) and c[i] <= L120[i] * 1.05 and vr[i] >= 2.0 and pct[i] > -1.0:
            events.setdefault('lo_stopping', []).append(i)
        # 臂5 地量
        if np.isfinite(vr[i]) and vr[i] <= 0.4:
            if np.isfinite(L120[i]) and c[i] <= L120[i] * 1.15:
                events.setdefault('lo_dryup', []).append(i)
            if np.isfinite(H60[i]) and c[i] >= H60[i] * 0.95:
                events.setdefault('hi_dryup', []).append(i)
    # 臂1b: 收盘破位 -> 3日内收回(确认spring) vs 未收回(真跌破对照)
    closed = np.where((~np.isnan(L20)) & (c < L20))[0]
    for i in closed:
        ok = False
        for j in range(i + 1, min(i + 4, n)):
            if c[j] >= L20[i]:
                events.setdefault('spring_confirm', []).append(j)
                ok = True
                break
        if not ok:
            events.setdefault('real_breakdown', []).append(i)
    # 5日去重(同臂内)
    out = {}
    for tag, idxs in events.items():
        idxs = sorted(idxs)
        last = -99; keep = []
        for i in idxs:
            if i - last >= 5:
                keep.append(i); last = i
        out[tag] = keep
    # 收益计算
    res = {}
    for tag, idxs in out.items():
        recs = []
        for i in idxs:
            e = i + 1
            if e >= n: continue
            lim = limit_rate(code, d[e])
            prev = c[e - 1]
            if prev > 0 and o[e] / prev - 1 >= lim:  # 涨停开盘买不进
                continue
            entry = o[e]
            f = {}
            for k in (5, 10, 20, 60):
                if e + k < n:
                    f[k] = c[e + k] / entry - 1
            if not f: continue
            # -8%止损路径(60日内)
            stop = None
            for j in range(e, min(e + 61, n)):
                if l[j] <= entry * 0.92:
                    stop = -0.08; break
            recs.append((int(d[i]), f, stop))
        if recs:
            res[tag] = recs
    return res

if __name__ == '__main__':
    t0 = time.time()
    con = sqlite3.connect(DB)
    all_events = []
    for pref in BLOCKS:
        q = "SELECT code,date,open,high,low,close,volume FROM stock_daily_meta_qfq WHERE code LIKE ? ORDER BY code,date"
        df = pd.read_sql(q, con, params=(pref + '%',))
        if df.empty: continue
        df['date'] = df['date'].astype(int)
        for code, g in df.groupby('code'):
            r = process_stock(code, g.reset_index(drop=True))
            for tag, recs in r.items():
                for (dt, f, stop) in recs:
                    all_events.append({'arm': tag, 'code': code, 'date': dt,
                                       **{f'f{k}': f.get(k) for k in (5,10,20,60)}, 'stop': stop})
        print(f'block {pref} done, cum events={len(all_events)}, {time.time()-t0:.0f}s', flush=True)
    con.close()
    ev = pd.DataFrame(all_events)
    ev['year'] = ev['date'] // 10000
    summary = {}
    for tag, g in ev.groupby('arm'):
        s = {'n': int(len(g))}
        for k in (5,10,20,60):
            x = g[f'f{k}'].dropna()
            if len(x):
                s[f'med{k}'] = round(float(x.median()) * 100, 3)
                s[f'mean{k}'] = round(float(x.mean()) * 100, 3)
                if k == 20: s['win20'] = round(float((x > 0).mean()) * 100, 1)
        st = g['stop'].dropna()
        s['stop_rate'] = round(float((st < 0).mean()) * 100, 1)
        # 止损后净收益: 触发= -8%否则f60
        net = g.apply(lambda r: r['stop'] if (r['stop'] is not None and r['stop'] < 0) else (r['f60'] if r['f60'] is not None else np.nan), axis=1).dropna()
        if len(net):
            s['net_mean'] = round(float(net.mean()) * 100, 3)
            s['net_med'] = round(float(net.median()) * 100, 3)
        by_year = {}
        for y, gy in g.groupby('year'):
            x = gy['f20'].dropna()
            if len(x):
                by_year[int(y)] = f"{round(float(x.median())*100,2)}%(n={len(x)})"
        s['by_year_med20'] = by_year
        summary[tag] = s
    with open(OUT, 'w', encoding='utf-8') as fp:
        json.dump(summary, fp, ensure_ascii=False, indent=1)
    print('=== 汇总 ===')
    order = ['spring','spring_quiet','spring_loud','spring_narrow','spring_confirm','real_breakdown',
             'utad','utad_loud','sos_range','bare_breakout','hi_stall','hi_stall_strong','lo_stopping',
             'lo_dryup','hi_dryup']
    print(f"{'臂':18s} {'n':>7s} {'med5':>7s} {'med10':>7s} {'med20':>7s} {'med60':>7s} {'win20':>6s} {'停损率':>6s} {'净均值':>7s} {'净中位':>7s}")
    for tag in order:
        s = summary.get(tag)
        if not s: continue
        print(f"{tag:18s} {s['n']:>7d} {s.get('med5',0):>7.2f} {s.get('med10',0):>7.2f} {s.get('med20',0):>7.2f} {s.get('med60',0):>7.2f} {s.get('win20',0):>6.1f} {s.get('stop_rate',0):>6.1f} {s.get('net_mean',0):>7.2f} {s.get('net_med',0):>7.2f}")
    print(f'total {time.time()-t0:.0f}s -> {OUT}')
