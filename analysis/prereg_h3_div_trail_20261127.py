# -*- coding: utf-8 -*-
# 预注册 H3：底背离 x H-R13同款纯追踪退出 —— 时间留出窗验证（20160101~20211113）
import sys, sqlite3, hashlib, time

import numpy as np
import pandas as pd

sys.path.insert(0, r'D:\zcodesj')
from stock_name_lookup import get_name

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
COST = 0.004
SPEC = (
    "预注册H3-20261127: 底背离(真背离条件,pivot窗5,间隔<=60) x H-R13同款纯追踪退出"
    "(收盘触及入场价110%后, 收盘自峰值回撤>=5%当日收盘离场; 60个交易日未触及按第60日收盘离场; 无止损); "
    "入场=确认日(pivot+5)次日开盘, 0.4%往返; "
    "宇宙同H2(沪深主板+创业板前缀, 剔除ST/退市现名快照, 每票>=600根且entry+60<=len); "
    "留出窗=20160101~20211113; "
    "主假设=事件净均值 >= 同窗基线(每10日开盘入场x同款退出x0.4%)均值+2.0pp 且净均值>0 => PASS 否则FAIL归档禁止调参复活; "
    "次级=触发率/平均持有天数/hold60对照; "
    "纪律=全市场一次跑完, 双跑一致"
)
FPRINT = hashlib.sha256(SPEC.encode("utf-8")).hexdigest()[:16]
print(f"预注册H3指纹: {FPRINT}")
print(f"冻结时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")

conn = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
alldf = pd.read_sql_query(
    "SELECT code, date, open, high, close FROM stock_daily_meta_qfq "
    "WHERE date >= '20160101' AND date < '20211114' ORDER BY code, date",
    conn)
conn.close()
alldf["date"] = alldf["date"].astype(str)


def ema(c, n):
    out = np.empty(len(c)); out[:] = np.nan
    out[0] = c[0]
    k = 2.0 / (n + 1)
    for i in range(1, len(c)):
        out[i] = k * c[i] + (1 - k) * out[i - 1]
    return out


def pivots(x, k, mode):
    pts = []
    for i in range(k, len(x) - k):
        seg = x[i - k:i + k + 1]
        if mode == "low" and x[i] == seg.min():
            pts.append(i)
        elif mode == "high" and x[i] == seg.max():
            pts.append(i)
    dedup = []
    for p in pts:
        if dedup and p - dedup[-1] <= k:
            continue
        dedup.append(p)
    return dedup


def trail_exit(c, e, entry_px):
    """H-R13 同款纯追踪: 收盘触及 entry*1.10 后, 收盘自峰值回撤>=5% 当日收盘离场; 60日未触及按第60日收盘离场"""
    end = min(e + 60, len(c))
    if end <= e:
        return None
    peak = None
    for j in range(e, end):
        cx = c[j]
        if peak is None:
            if cx >= entry_px * 1.10:
                peak = cx
        else:
            if cx > peak:
                peak = cx
            if cx <= peak * 0.95:
                return c[j] / entry_px - 1.0 - COST, j - e + 1, True
    return c[end - 1] / entry_px - 1.0 - COST, end - e, False


groups = []
for code, g in alldf.groupby("code", sort=True):
    if len(code) != 6 or not code.isdigit():
        continue
    if code[:3] not in ('600', '601', '603', '605', '000', '001', '002', '003', '300', '301'):
        continue
    if len(g) < 600:
        continue
    nm = get_name(code) or ""
    if "ST" in nm or "退" in nm:
        continue
    groups.append((code, g))
alldf = None
print(f"留出窗有效股票: {len(groups)}只")

rows = []
base = []
t0 = time.time()
for code, g in groups:
    o = g["open"].to_numpy(dtype=np.float64)
    c = g["close"].to_numpy(dtype=np.float64)
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    pl = pivots(c, 5, "low")
    bottoms = []
    for a, p in zip(pl, pl[1:]):
        if 0 < p - a <= 60 and c[p] < c[a] and dif[p] > dif[a]:
            bottoms.append(p)
    for p in bottoms:
        e = p + 6
        if e + 60 <= len(c) and o[e] > 0:
            r = trail_exit(c, e, o[e])
            if r:
                rows.append(r)
    for i in range(30, len(c) - 60, 10):
        e = i + 1
        if e + 60 <= len(c) and o[e] > 0:
            r = trail_exit(c, e, o[e])
            if r:
                base.append(r)
print(f"完成: {len(groups)}只 事件{len(rows)} 基线{len(base)} 耗时{time.time()-t0:.0f}秒")

ev = np.array([r[0] for r in rows])
bs = np.array([r[0] for r in base])
m_ev = float(ev.mean())
m_bs = float(bs.mean())
excess = m_ev - m_bs
trig_ev = float(np.mean([r[2] for r in rows]))
trig_bs = float(np.mean([r[2] for r in base]))
hold_ev = float(np.mean([r[1] for r in rows]))
hold_bs = float(np.mean([r[1] for r in base]))
print(f"基线: n={len(bs)}  净均值{m_bs*100:+.2f}%/胜率{(bs>0).mean()*100:.0f}%  触发率{trig_bs*100:.0f}%  平均持有{hold_bs:.1f}天")
print(f"H3事件: n={len(ev)}  净均值{m_ev*100:+.2f}%/胜率{(ev>0).mean()*100:.0f}%  触发率{trig_ev*100:.0f}%  平均持有{hold_ev:.1f}天")
print(f"超额: {excess*100:+.2f}pp")
ok = (excess >= 0.020) and (m_ev > 0)
print(f"判定(指纹{FPRINT}): {'PASS' if ok else 'FAIL'}（阈值: 超额>=+2.0pp 且净均值>0）")
print("\n[口径] 底背离 x H-R13同款纯追踪退出, 留出窗2016-01~2021-11; 0.4%往返; ST现名快照过滤/幸存者偏差为已知局限; 退出规则先验来自已PASS的H-R13(组合验证非完全独立,如实披露)。")
