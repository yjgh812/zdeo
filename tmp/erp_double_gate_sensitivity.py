# -*- coding: utf-8 -*-
r"""erp_double_gate_sensitivity.py — PD-015 敏感性补充【呈请材料,侦察级】
背景: reports/verify_erp_double_gate_20261003.md §局限-3 承诺"接线前补70/50、90/70敏感性"。
原验证脚本被清理,本件按报告口径重建并当日入库(教训:研究件必须当日-f入库)。
口径校准锚=报告头条: 双票(ERP分位≥80∧低区占比≥60) n=345日 f60mean+9.08% win20 70.1%。
低区占比定义候选扫描(pos250≤X的X)先校准再出网格; f60/f20=erp库index_close口径(与报告一致)。
网格: ERP∈{70,80,90} × 低区∈{50,60,70}, 另报单票臂与全样本基线。
用法: python tmp/erp_double_gate_sensitivity.py
"""
from __future__ import annotations
import json, sqlite3, sys
import numpy as np

ROOT = r"D:\zcodesj"
QFQ_DB = r"file:D:/zcodesj/data/dragon_quant_qfq.db?mode=ro"
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
sys.path.insert(0, ROOT)

def load_erp():
    con = sqlite3.connect(r"file:D:/zcodesj/erp_history.db?mode=ro", uri=True)
    rows = con.execute("SELECT date, index_close, erp_pct_5y FROM erp_daily ORDER BY date").fetchall()
    con.close()
    return rows  # 升序

def load_low_share(pos_thr_list):
    """全A(剔688/689/4/8/ST)逐日低区占比, 对每个候选阈值X=1天一次计数。"""
    from stock_name_lookup import get_name
    con = sqlite3.connect(QFQ_DB, uri=True)
    cur = con.execute("SELECT code, date, close FROM stock_daily_meta_qfq "
        "WHERE date>='20140101' AND (substr(code,1,1) IN ('0','3','6')) ORDER BY code, date")
    by_code = {}
    while True:
        chunk = cur.fetchmany(500000)
        if not chunk: break
        for code, d, c in chunk:
            by_code.setdefault(code, ([], []))
            by_code[code][0].append(d); by_code[code][1].append(c)
    con.close()
    st = {c for c in by_code if "ST" in (get_name(c) or "").upper() or "退" in (get_name(c) or "")}
    daily_cnt = {}   # date -> [total, cnt_x for each thr]
    for code, (dates, closes) in by_code.items():
        if code in st or len(closes) < 250: continue
        # 🔴键规范化: erp_history.db date=INTEGER(全库唯一int日期库), qfq/归因库=date TEXT——
        # 跨库join不统一str则交集恒空静默失败(10/3实测: qfq 11,673,659行100% text)
        c = np.asarray(closes, float)
        if len(c) < 250:
            continue
        sw = np.lib.stride_tricks.sliding_window_view(c, 250)
        pos = np.concatenate([np.full(249, np.nan),
                              (sw[:, -1]-sw.min(axis=1))/(sw.max(axis=1)-sw.min(axis=1))*100])
        for i, d in enumerate(dates):
            d = str(d)
            p = pos[i]
            if np.isnan(p): continue
            rec = daily_cnt.setdefault(d, [0, [0]*len(pos_thr_list)])
            rec[0] += 1
            for k, x in enumerate(pos_thr_list):
                if p <= x: rec[1][k] += 1
    share = {d: [cnt[k]/tot*100 if tot else 0.0 for k in range(len(pos_thr_list))]
             for d, (tot, cnt) in daily_cnt.items()}
    return share  # date -> [share@X...]

def fwd_stats(idx_close_by_date, days):
    """date -> (f20, f60) 按库内index_close序列。"""
    ds = sorted(idx_close_by_date)
    px = np.asarray([idx_close_by_date[d] for d in ds])
    f20, f60 = {}, {}
    for i, d in enumerate(ds):
        if i+60 < len(px):
            f60[d] = px[i+60]/px[i]-1
        if i+20 < len(px):
            f20[d] = px[i+20]/px[i]-1
    return f20, f60

def cell_stats(days, f20, f60):
    v60 = np.asarray([f60[d] for d in days if d in f60])
    v20 = np.asarray([f20[d] for d in days if d in f20])
    if len(v60) == 0: return None
    return dict(n=len(v60), f60_mean=round(v60.mean()*100, 2),
                f60_med=round(float(np.median(v60))*100, 2),
                win20=round((v20 > 0).mean()*100, 1) if len(v20) else None)

def main():
    erp = load_erp()
    erp_by_d = {str(d): pct for d, _, pct in erp if pct is not None}
    px_by_d = {str(d): px for d, px, _ in erp if px is not None}
    f20, f60 = fwd_stats(px_by_d, None)
    dmin = min(min(f20), min(f60))
    thr_list = [30, 35, 40, 45]  # 40=门A口径 低区(pos<40), portrait_gate_shadow.py
    share = load_low_share(thr_list)
    print(f"[CAL] 低区定义校准: 目标=报告头条(ERP≥80∧低区≥60 → n=345 f60+9.08% win20 70.1%)")
    best = None
    for k, x in enumerate(thr_list):
        days = [d for d, sh in share.items()
                if d in erp_by_d and d >= dmin and erp_by_d[d] >= 80 and sh[k] >= 60]
        st = cell_stats(days, f20, f60)
        if st:
            print(f"  X=pos250≤{x}: n={st['n']} f60mean={st['f60_mean']:+.2f}% med={st['f60_med']:+.2f}% win20={st['win20']}%")
            err = abs(st['n']-345)/345 + abs(st['f60_mean']-9.08)/9.08 + abs(st['win20']-70.1)/70.1
            if best is None or err < best[0]: best = (err, x, st)
    assert best, "校准失败"
    err, X, st_best = best
    print(f"[CAL] 选定 X=pos250≤{X} (误差{err:.3f}; n={st_best['n']} vs 345)")
    k = thr_list.index(X)
    # 网格
    print(f"\n[GRID] ERP阈值 × 低区阈值(pos250≤{X}口径) | f60均值 / f60中位 / win20 / n")
    hdr = "ERP\\低区 " + "".join(f"{'≥'+str(t):>22}" for t in (50, 60, 70))
    print(hdr)
    for et in (70, 80, 90):
        row = f"{et:^8}"
        for lt in (50, 60, 70):
            days = [d for d, sh in share.items()
                    if d in erp_by_d and d >= dmin and erp_by_d[d] >= et and sh[k] >= lt]
            st = cell_stats(days, f20, f60)
            if st:
                txt = f"{st['f60_mean']:+.1f}%/{st['f60_med']:+.1f}%/{st['win20']:.0f}%/{st['n']}"
            else:
                txt = "n/a"
            row += f"{txt:>24}"
        print(row)
    # 单票臂+基线
    for name, cond in (("仅ERP≥80", lambda d: erp_by_d[d] >= 80),
                       ("仅低区≥60", lambda d: share[d][k] >= 60),
                       ("全样本", lambda d: True)):
        days = [d for d in share if d in erp_by_d and d >= dmin and cond(d)]
        st = cell_stats(days, f20, f60)
        print(f"  {name}: n={st['n']} f60={st['f60_mean']:+.2f}% med={st['f60_med']:+.2f}% win20={st['win20']}%")

if __name__ == "__main__":
    main()
