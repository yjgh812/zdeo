# -*- coding: utf-8 -*-
# 预注册 H2：零下MACD金叉 x 价<BBI —— 时间留出窗验证（20160101~20211113）
import sys, sqlite3, hashlib, time

import numpy as np
import pandas as pd

sys.path.insert(0, r'D:\zcodesj')
from stock_name_lookup import get_name

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
COST = 0.004
SPEC = (
    "预注册H2-20261127: 零下MACD金叉且价<BBI(全市场事后候选的时间留出验证); "
    "宇宙=沪深主板+创业板前缀, 剔除ST/退市/科创/北交所(现名快照过滤,已知局限); "
    "样本窗=20160101~20211113(留出窗,每票>=600根); "
    "可执行口径=金叉日次日开盘入场,0.4%往返; "
    "主假设=20日净均值>=同窗基线(每10日开盘,毛)+2.0pp 且净均值>0 => PASS 否则FAIL归档禁止复活; "
    "单一假设不做分组挑优"
)
FPRINT = hashlib.sha256(SPEC.encode("utf-8")).hexdigest()[:16]
print(f"预注册H2指纹: {FPRINT}")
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


def net(c, o, e, k):
    if e + k >= len(c):
        return None
    return c[e + k] / o[e] - 1.0 - COST


def mfe(h, o, e, span=21):
    if e + span > len(h):
        return None
    return h[e:e + span].max() / o[e] - 1.0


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
    h = g["high"].to_numpy(dtype=np.float64)
    c = g["close"].to_numpy(dtype=np.float64)
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    s = pd.Series(c)
    b = ((s.rolling(3).mean() + s.rolling(6).mean()
          + s.rolling(12).mean() + s.rolling(24).mean()).to_numpy() / 4.0)
    for i in range(30, len(c)):
        if dif[i-1] <= dea[i-1] and dif[i] > dea[i] and dif[i] <= 0 and c[i] < b[i]:
            e = i + 1
            if e + 40 < len(c) and o[e] > 0:
                rows.append((net(c, o, e, 5), net(c, o, e, 20), net(c, o, e, 40), mfe(h, o, e)))
    for i in range(30, len(c) - 21, 10):
        e = i + 1
        if e + 20 < len(c):
            base.append(c[e + 20] / o[e] - 1.0)
print(f"完成: {len(groups)}只 事件{len(rows)} 基线{len(base)} 耗时{time.time()-t0:.0f}秒")

v20 = np.array([r[1] for r in rows if r[1] is not None])
barr = np.array(base)
bmean = float(barr.mean())
print(f"基线: n={len(barr)}  20日毛均值{bmean*100:+.2f}%/胜率{(barr>0).mean()*100:.0f}%")
if len(v20):
    v5 = np.array([r[0] for r in rows if r[0] is not None])
    v40 = np.array([r[2] for r in rows if r[2] is not None])
    vm = np.array([r[3] for r in rows if r[3] is not None])
    m20 = float(v20.mean())
    excess = m20 - bmean
    print(f"H2事件: n={len(v20)}  净20日{m20*100:+.2f}%/胜率{(v20>0).mean()*100:.0f}%"
          f"  净5日{float(v5.mean())*100:+.2f}%  净40日{float(v40.mean())*100:+.2f}%"
          f"  MFE20>=10%:{(vm >= 0.10).mean()*100:.0f}%")
    print(f"超额: {excess*100:+.2f}pp")
    ok = (excess >= 0.020) and (m20 > 0)
    print(f"判定(指纹{FPRINT}): {'PASS' if ok else 'FAIL'}（阈值: 超额>=+2.0pp 且净均值>0）")
else:
    print(f"判定(指纹{FPRINT}): FAIL（样本0）")
print("\n[口径] 时间留出窗验证(2016-01~2021-11); ST按现名过滤为已知局限; 未含滑点; 幸存者偏差未处理。")
