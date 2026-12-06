# -*- coding: utf-8 -*-
r"""framework_crosscheck_tiers2.py — 三档确认表补测【侦察级,零交易权】
补齐《买卖点与买卖区域·深度完整版》§3.1 剩余未测断言(第一档已测FAIL,本轮补二/三档买卖四条):
  T-C 第二档买入: 站上MA5+放量上涨 → 文档称≈70%
  T-D 第三档买入: MA5金叉MA10(当日收上方) → 文档称≈75%
  T-E 第二档卖出: 跌破MA5+MACD死叉 → 隐含主张=卖出正确(此后应弱于基线)
  T-F 第一档卖出: 高位阴包阳 → 同上
口径与上轮一致: qfq全A剔ST/科创/北交, 次开入场fwd20, 去重5日, 基线=抽样win49.0%/mean+1.14%。
用法: python tmp/framework_crosscheck_tiers2.py
"""
from __future__ import annotations
import importlib.util, sys
import numpy as np

sys.path.insert(0, r"D:\zcodesj")
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

spec = importlib.util.spec_from_file_location(
    "fc1", r"D:\zcodesj\tmp\framework_crosscheck_tests.py")
fc1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc1)   # 复用 load_panel/stats

def ema(x, win):
    a = 2/(win+1); out = np.full(len(x), np.nan); e = None
    for i, xv in enumerate(x):
        e = xv if e is None else a*xv + (1-a)*e
        out[i] = e
    return out

def run():
    panel = fc1.load_panel()
    print(f"[LOAD] 宇宙={len(panel)}只")
    tc, td, te, tf = [], [], [], []
    for code, (dates, opens, highs, lows, closes, vols) in panel.items():
        n = len(dates)
        if n < 300: continue
        c = np.asarray(closes, float); o = np.asarray(opens, float)
        h = np.asarray(highs, float); l = np.asarray(lows, float); v = np.asarray(vols, float)
        def ma(x, w):
            out = np.full(len(x), np.nan)
            if len(x) >= w:
                cs = np.cumsum(np.insert(x,0,0.0)); out[w-1:] = (cs[w:]-cs[:-w])/w
            return out
        ma5, ma10 = ma(c,5), ma(c,10)
        vma5 = ma(v,5)
        dif = ema(c,12) - ema(c,26)
        dea = ema(dif,9)
        sw = np.lib.stride_tricks.sliding_window_view(c, 250)
        pos250 = np.concatenate([np.full(249,np.nan),(sw[:,-1]-sw.min(axis=1))/(sw.max(axis=1)-sw.min(axis=1))*100])
        last_c, last_d, last_e, last_f = -99, -99, -99, -99
        for i in range(260, n-21):
            if dates[i] < "20160101": continue
            if np.isnan(ma5[i]) or np.isnan(ma10[i]) or np.isnan(vma5[i]) or vma5[i] <= 0:
                continue
            # T-C 站上MA5+放量上涨
            if c[i] > ma5[i] and c[i-1] <= ma5[i-1] and v[i] >= 1.5*vma5[i] and c[i] > o[i]:
                if i - last_c >= 5: last_c = i; tc.append((code, i))
            # T-D MA5金叉MA10(当日收于MA5上方)
            if ma5[i-1] <= ma10[i-1] and ma5[i] > ma10[i] and c[i] > ma5[i]:
                if i - last_d >= 5: last_d = i; td.append((code, i))
            # T-E 跌破MA5+MACD死叉
            if (not np.isnan(dif[i])) and not np.isnan(dea[i]) and \
               c[i] < ma5[i] and c[i-1] >= ma5[i-1] and dif[i-1] >= dea[i-1] and dif[i] < dea[i]:
                if i - last_e >= 5: last_e = i; te.append((code, i))
            # T-F 高位阴包阳(pos250≥85)
            if (not np.isnan(pos250[i])) and pos250[i] >= 85 and \
               c[i-1] > o[i-1] and c[i] < o[i] and o[i] > c[i-1] and c[i] < o[i-1]:
                if i - last_f >= 5: last_f = i; tf.append((code, i))
    def settle(evs):
        f20 = []
        for code, i in evs:
            dts, oo, _, _, cc, _ = panel[code]
            if i+21 >= len(dts) or not oo[i+1] or oo[i+1] <= 0: continue
            f20.append(cc[i+20]/oo[i+1]-1)
        return f20
    print(f"\n[T-C] 第二档买入·站上MA5+放量上涨(文档≈70%):")
    print(f"  {fc1.stats(settle(tc))}")
    print(f"\n[T-D] 第三档买入·MA5金叉MA10(文档≈75%):")
    print(f"  {fc1.stats(settle(td))}")
    print(f"\n[T-E] 第二档卖出·跌破MA5+MACD死叉(若卖对→此后应弱于基线49%/+1.14%):")
    print(f"  {fc1.stats(settle(te))}")
    print(f"\n[T-F] 第一档卖出·高位阴包阳pos250≥85(若卖对→此后应为负):")
    print(f"  {fc1.stats(settle(tf))}")

if __name__ == "__main__":
    run()
