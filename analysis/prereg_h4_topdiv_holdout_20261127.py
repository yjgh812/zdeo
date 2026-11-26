# -*- coding: utf-8 -*-
# 预注册 H4：顶背离回避价值 —— 时间留出窗复现（20160101~20211113）
import sys, sqlite3, hashlib, time

import numpy as np
import pandas as pd

sys.path.insert(0, r'D:\zcodesj')
from stock_name_lookup import get_name

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
COST = 0.004
SPEC = (
    "预注册H4-20261127: 顶背离回避价值的时间留出窗复现; "
    "信号=顶背离(真背离条件: 相邻摆动高点价创新高而DIF不创新高, pivot窗5, 间隔<=60), 确认日=pivot+5; "
    "度量=确认日次日开盘起20日毛收益(双臂同口径,卖向不扣费); "
    "宇宙同H2/H3(沪深主板+创业板前缀, 剔除ST/退市现名快照, 每票>=600根且entry+20<len); "
    "留出窗=20160101~20211113; "
    "主假设=事件20日毛收益均值 <= 同窗基线(每10日开盘入场)毛均值-1.0pp 且事件胜率 <= 基线胜率-5pp "
    "=> PASS(跨窗稳健) 否则FAIL(结论降级为仅近年窗口); "
    "次级(不判定)=净5日/净40日(0.4%往返)/分年切片; "
    "纪律=全市场一次跑完, 双跑一致"
)
FPRINT = hashlib.sha256(SPEC.encode("utf-8")).hexdigest()[:16]
print(f"预注册H4指纹: {FPRINT}")
print(f"冻结时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")

conn = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
alldf = pd.read_sql_query(
    "SELECT code, date, open, close FROM stock_daily_meta_qfq "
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
byyear = {}
t0 = time.time()
for code, g in groups:
    o = g["open"].to_numpy(dtype=np.float64)
    c = g["close"].to_numpy(dtype=np.float64)
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    ph = pivots(c, 5, "high")
    tops = []
    for a, p in zip(ph, ph[1:]):
        if 0 < p - a <= 60 and c[p] > c[a] and dif[p] < dif[a]:
            tops.append(p)
    dates = g["date"].tolist()
    for p in tops:
        e = p + 6
        if e + 20 < len(c) and o[e] > 0:
            f20 = c[e + 20] / o[e] - 1.0
            f5 = c[e + 5] / o[e] - 1.0 - COST
            f40 = c[e + 40] / o[e] - 1.0 - COST if e + 40 < len(c) else None
            rows.append((f20, f5, f40))
            y = dates[e][:4]
            byyear.setdefault(y, []).append(f20)
    for i in range(30, len(c) - 21, 10):
        e = i + 1
        if o[e] > 0:
            base.append(c[e + 20] / o[e] - 1.0)
print(f"完成: {len(groups)}只 事件{len(rows)} 基线{len(base)} 耗时{time.time()-t0:.0f}秒")

v20 = np.array([r[0] for r in rows])
b20 = np.array(base)
m_ev = float(v20.mean())
m_bs = float(b20.mean())
w_ev = float((v20 > 0).mean())
w_bs = float((b20 > 0).mean())
print(f"基线: n={len(b20)}  20日毛均值{m_bs*100:+.2f}%/胜率{w_bs*100:.1f}%")
print(f"H4事件: n={len(v20)}  20日毛均值{m_ev*100:+.2f}%/胜率{w_ev*100:.1f}%")
print(f"事件-基线: 均值差{(m_ev-m_bs)*100:+.2f}pp  胜率差{(w_ev-w_bs)*100:+.1f}pp")
v5 = np.array([r[1] for r in rows if r[1] is not None])
v40 = np.array([r[2] for r in rows if r[2] is not None])
print(f"次级: 净5日{float(v5.mean())*100:+.2f}%  净40日{float(v40.mean())*100:+.2f}%")
for y in sorted(byyear):
    a = np.array(byyear[y])
    print(f"  {y}: n={len(a)}  20日毛均值{a.mean()*100:+.2f}%/胜率{(a>0).mean()*100:.0f}%")
gap_m = m_ev - m_bs
gap_w = w_ev - w_bs
ok = (gap_m <= -0.010) and (gap_w <= -0.05)
print(f"判定(指纹{FPRINT}): {'PASS' if ok else 'FAIL'}（阈值: 均值差<=-1.0pp 且 胜率差<=-5pp）")
print("\n[口径] 顶背离回避价值留出窗复现(2016-01~2021-11); 毛收益双臂同口径; ST现名快照过滤/幸存者偏差为已知局限。")
