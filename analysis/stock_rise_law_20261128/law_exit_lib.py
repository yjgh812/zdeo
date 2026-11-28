# -*- coding: utf-8 -*-
"""任务书续篇公共函数 (2026-11-28): 卖出路径 / 行情加载 / 跌停线. 供 law_sl_b.py、law_sl_c.py 导入 (本文件只定义函数, 不执行任何读写)."""
import sqlite3
import numpy as np, pandas as pd
QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"; IDENT = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
CYB20 = np.datetime64("2020-08-24")
def zc(s):
    return str(s).split(".")[0].zfill(6)
def limit_thr(code, dates):
    """各日涨跌停线: 科创板 20%; 创业板 2020-08-24 起 20%、之前 10%; 其余 10%."""
    p = code[:3]
    if p in ("688", "689"): return np.full(len(dates), 0.20)
    if p in ("300", "301", "302"): return np.where(dates >= CYB20, 0.20, 0.10)
    return np.full(len(dates), 0.10)
def load_qfq(codes, start="20150601"):
    """只读打开 qfq 行情库, 取指定代码; 与面板构建同一过滤 (有成交、开收盘价有限), 按代码+日期排序."""
    cq = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True)
    codes = list(codes); parts = []
    for k in range(0, len(codes), 400):
        ch = codes[k:k + 400]
        parts.append(pd.read_sql("select code,date,open,high,low,close,volume from stock_daily_meta_qfq where date>='%s' and code in (%s)" % (start, ",".join("?" * len(ch))), cq, params=ch))
    cq.close()
    d = pd.concat(parts, ignore_index=True)
    d = d[(d["volume"] > 0) & np.isfinite(d["close"]) & np.isfinite(d["open"])].copy()
    d["date"] = pd.to_datetime(d["date"], format="%Y%m%d")
    return d.sort_values(["code", "date"]).reset_index(drop=True)
def path(o, h, l, c, th, e, i, j_end, stops=(0.05, 0.08, 0.10, 0.15), opt=0.08, tps=(0.10, 0.20)):
    """入场价 e = 买入日 (下标 i) 开盘; 持有到下标 j_end (不足则截断, 不足 2 个可卖日返回 None). 全部卖法从买入次日起算 (T+1 当日不能卖).
    一字跌停日 (最高=最低 且 收盘 <= 昨收 x (1-跌停线) + 0.011) 视为卖不出、顺延.
    止损·保守 sl{x}: 收盘 <= e x (1-x) 当日确认, 其后第一个可卖日开盘卖出; 止损·乐观 sli: 盘中最低价触及即按 min(开盘, 触发价) 成交;
    止盈 tp{x}: 盘中最高价触及即按 max(开盘, 触发价) 成交. 返回 dict."""
    j_end = min(j_end, len(c) - 1)
    if j_end < i + 2:
        return None
    pc = c[i:j_end]; cl = c[i + 1:j_end + 1]; hi = h[i + 1:j_end + 1]; lo = l[i + 1:j_end + 1]; op = o[i + 1:j_end + 1]; t_ = th[i + 1:j_end + 1]
    lwd = (hi == lo) & (cl <= pc * (1 - t_) + 0.011)
    hold = cl[-1] / e - 1
    out = {"hold": hold}
    for s in stops:
        k0 = np.flatnonzero(cl <= e * (1 - s)); sl = hold
        for j in range(int(k0[0]) + 1, len(cl)) if len(k0) else ():
            if not lwd[j]:
                sl = op[j] / e - 1
                break
        out["sl%s" % s] = sl
    ks0 = np.flatnonzero((lo <= e * (1 - opt)) & ~lwd)
    out["sli%s" % opt] = min(op[ks0[0]], e * (1 - opt)) / e - 1 if len(ks0) else hold
    for tp in tps:
        kk = np.flatnonzero(hi >= e * (1 + tp))
        out["tp%s" % tp] = (max(op[kk[0]], e * (1 + tp)) / e - 1) if len(kk) else hold
    return out
