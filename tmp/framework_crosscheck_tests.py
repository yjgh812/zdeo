# -*- coding: utf-8 -*-
r"""framework_crosscheck_tests.py — 买卖点框架文档未测断言本地验证【侦察级,零交易权】
对象文档: 主人10/3下发《买卖点与买卖区域·深度完整版》
本件只测本地未测的两条可证伪断言(已证伪/已证实的走对照表,不重测):
  T-A 周线买点: 周线MACD金叉+5周均线上穿10周 → 文档称"胜率比日线高10-15%"
     (对照: WEEKLY-FILTER-CHAN12/3 周线MA过滤负增量已证伪——但那是过滤器,本测入场信号)
  T-B 第一档试探信号: 支撑位(MA60带/低区)缩量长下影、阳包阴 → 文档称胜率≈60%
口径: qfq全A(剔688/689/4/8/ST), 事件日收盘判定, 次开入场, fwd20/fwd60收盘口径, 去重5日;
基线=全样本日 fwd20。PIT: 周线信号只用已完成周(信号日=下周首个交易日)。
用法: python tmp/framework_crosscheck_tests.py
"""
from __future__ import annotations
import sys
from collections import Counter
from datetime import datetime
import numpy as np

sys.path.insert(0, r"D:\zcodesj")
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

import sqlite3
QFQ = r"file:D:/zcodesj/data/dragon_quant_qfq.db?mode=ro"
FROM = "20160101"

def load_panel():
    from stock_name_lookup import get_name
    con = sqlite3.connect(QFQ, uri=True)
    cur = con.execute("SELECT code, date, open, high, low, close, volume FROM stock_daily_meta_qfq "
                      "WHERE date>=? AND (substr(code,1,1) IN ('0','3','6')) ORDER BY code, date", ("20140101",))
    panel = {}
    while True:
        chunk = cur.fetchmany(500000)
        if not chunk: break
        for code, d, o, h, l, c, v in chunk:
            if code[:3] in ("688","689") or code[:1] in ("4","8"): continue
            p = panel.setdefault(code, ([],[],[],[],[],[]))
            p[0].append(str(d)); p[1].append(o); p[2].append(h); p[3].append(l); p[4].append(c); p[5].append(v)
    con.close()
    st = {k for k in panel if "ST" in (get_name(k) or "").upper() or "退" in (get_name(k) or "")}
    return {k: v for k, v in panel.items() if k not in st}

def ema(x, win):
    a = 2/(win+1); out = np.full(len(x), np.nan); e = None
    for i, xv in enumerate(x):
        e = xv if e is None else a*xv + (1-a)*e
        out[i] = e
    return out

def stats(vals):
    a = np.asarray(vals)
    if len(a) == 0: return "n=0"
    return (f"n={len(a)} win20={(a>0).mean()*100:.1f}% mean20={a.mean()*100:+.2f}% "
            f"med20={np.median(a)*100:+.2f}%")

def run():
    panel = load_panel()
    print(f"[LOAD] 宇宙={len(panel)}只 (剔ST/科创/北交)")

    # ---------- T-A 周线MACD金叉 + 5周上穿10周 ----------
    ta_ev, tb_long, tb_eng, base = [], [], [], []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 300: continue
        c = np.asarray(closes, float); o = np.asarray(opens, float)
        h = np.asarray(highs, float); l = np.asarray(lows, float); v = np.asarray(vols, float)
        prev_c = np.concatenate([[np.nan], c[:-1]])
        # 日线指标
        def ma(x, w):
            out = np.full(len(x), np.nan)
            if len(x) >= w:
                cs = np.cumsum(np.insert(x,0,0.0)); out[w-1:] = (cs[w:]-cs[:-w])/w
            return out
        ma5v = ma(v,5); ma60 = ma(c,60)
        # 周线合成(ISO周)
        wk_close, wk_end_idx = [], []
        cur_wk, last = None, None
        for i, d in enumerate(dates):
            wk = datetime.strptime(d, "%Y%m%d").isocalendar()
            key = (wk[0], wk[1])
            if key != cur_wk:
                if cur_wk is not None:
                    wk_close.append(last); wk_end_idx.append(i-1)
                cur_wk = key
            last = c[i]
        wk_close.append(last); wk_end_idx.append(n-1)
        wc = np.asarray(wk_close, float)
        if len(wc) < 40: continue
        wdif = ema(wc,12) - ema(wc,26)
        wdea = ema(wdif, 9)
        wma5, wma10 = ma(wc,5), ma(wc,10)
        last_ev = -99
        for wi in range(1, len(wc)-1):
            if wdif[wi-1] <= wdea[wi-1] and wdif[wi] > wdea[wi] and wma5[wi] > wma10[wi] and wma5[wi-1] <= wma10[wi-1]:
                sig_i = wk_end_idx[wi] + 1     # 信号生效=下周首交易日(只用已完成周=PIT)
                if sig_i >= n or dates[sig_i] < FROM: continue
                if sig_i - last_ev < 5: continue
                last_ev = sig_i
                ta_ev.append((code, sig_i))
        # ---------- T-B 第一档信号(逐日) ----------
        for i in range(260, n-21):
            if dates[i] < FROM: continue
            body = abs(c[i]-o[i]); rng = h[i]-l[i]
            lower = min(o[i],c[i]) - l[i]
            at_support = (not np.isnan(ma60[i])) and abs(c[i]/ma60[i]-1) <= 0.03
            shrink = (not np.isnan(ma5v[i])) and v[i] < ma5v[i]
            if at_support and shrink and rng > 0 and lower >= 2*body and lower/rng >= 0.5:
                if i - last_ev >= 5:
                    last_ev = i
                    tb_long.append((code, i))
            # 阳包阴
            if (not np.isnan(prev_c[i-1])) and prev_c[i-1] < (np.concatenate([[np.nan],o[:-1]])[i-1] if i-1>0 else np.nan) \
               and c[i] > o[i-1] and o[i] < c[i-1] and c[i] > o[i]:
                pos_ok = False
                sw_lo = np.nanmin(c[i-249:i+1]) if i>=250 else np.nan
                if not np.isnan(sw_lo) and c[i]/sw_lo-1 <= 0.35: pos_ok = True  # 低位/近启动区
                if pos_ok and i - last_ev >= 5:
                    last_ev = i
                    tb_eng.append((code, i))
            base.append(i)
    # 结算
    def settle(evs):
        f20 = []
        for code, i in evs:
            dts, o, _, _, c, _ = panel[code]
            if i+21 >= len(dts) or not o[i+1] or o[i+1] <= 0: continue
            f20.append(c[i+20]/o[i+1]-1)
        return f20
    # 基线(抽样每50日1点防膨胀)
    base_s = settle([(code, i) for code in panel for i in []])  # placeholder
    bl = []
    for code, (dts, o, _, _, c, _) in panel.items():
        nn = len(dts)
        for i in range(260, nn-21, 50):
            if dts[i] >= FROM and o[i+1] and o[i+1] > 0:
                bl.append(c[i+20]/o[i+1]-1)
    print(f"\n[T-A] 周线MACD金叉+5周上穿10周(文档称胜率高于日线10-15%):")
    print(f"  事件={len(ta_ev)} → {stats(settle(ta_ev))}")
    print(f"\n[T-B1] 支撑位(MA60带±3%)缩量长下影(文档称≈60%):")
    print(f"  事件={len(tb_long)} → {stats(settle(tb_long))}")
    print(f"\n[T-B2] 低位阳包阴(文档称≈60%):")
    print(f"  事件={len(tb_eng)} → {stats(settle(tb_eng))}")
    print(f"\n[基线] 全样本抽样fwd20: {stats(bl)}")

if __name__ == "__main__":
    run()
