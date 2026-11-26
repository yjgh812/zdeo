# -*- coding: utf-8 -*-
# MACD/BBI 全量测试：全市场 x 全信号 x 可执行口径（信号/确认后次日开盘 + 0.4%往返）
# 性质: 验证性描述统计(非预注册判定); 预注册判定见 prereg_div_resonance.py(FAIL已归档)
import sys, sqlite3, time

import numpy as np
import pandas as pd

sys.path.insert(0, r'D:\zcodesj')
from stock_name_lookup import get_name

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
COST = 0.004

print(f"全量测试开始: {time.strftime('%Y-%m-%d %H:%M:%S')}")

conn = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
alldf = pd.read_sql_query(
    "SELECT code, date, open, high, close FROM stock_daily_meta_qfq ORDER BY code, date",
    conn)
conn.close()
alldf["date"] = alldf["date"].astype(str)

groups = []
for code, g in alldf.groupby("code", sort=True):
    if len(code) != 6 or not code.isdigit():
        continue
    if code[:3] not in ('600', '601', '603', '605', '000', '001', '002', '003', '300', '301'):
        continue
    if len(g) < 800:
        continue
    nm = get_name(code) or ""
    if "ST" in nm or "退" in nm:
        continue
    groups.append((code, g))
alldf = None
print(f"有效股票: {len(groups)}只")

smap = {}
for code, g in groups[:400]:
    ps = pd.Series(g["close"].to_numpy(dtype=np.float64),
                   index=pd.to_datetime(g["date"], format="%Y%m%d"))
    smap[code] = ps / ps.iloc[0]
px = pd.DataFrame(smap).ffill()
proxy = px.mean(axis=1)
ratio = proxy / proxy.rolling(120).mean()
regime = pd.Series("震荡", index=proxy.index)
regime[ratio > 1.02] = "多头"
regime[ratio < 0.98] = "空头"
reg_map = {d.strftime("%Y%m%d"): r for d, r in regime.items()}
vc = regime.value_counts()
print(f"行情代理: 多头{vc.get('多头', 0)}日 空头{vc.get('空头', 0)}日 震荡{vc.get('震荡', 0)}日")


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


def net(c, o, e, k):
    if e + k >= len(c):
        return None
    return c[e + k] / o[e] - 1.0 - COST


def mfe(h, o, e, span=21):
    if e + span > len(h):
        return None
    return h[e:e + span].max() / o[e] - 1.0


rows = []
base = []
shrink = []
t0 = time.time()
for code, g in groups:
    o = g["open"].to_numpy(dtype=np.float64)
    h = g["high"].to_numpy(dtype=np.float64)
    c = g["close"].to_numpy(dtype=np.float64)
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    bar = 2.0 * (dif - dea)
    s = pd.Series(c)
    b = ((s.rolling(3).mean() + s.rolling(6).mean()
          + s.rolling(12).mean() + s.rolling(24).mean()).to_numpy() / 4.0)
    dt = pd.to_datetime(g["date"], format="%Y%m%d")
    wk = pd.DataFrame({"dt": dt, "close": c}).set_index("dt").resample("W-FRI").last().dropna()
    wc = wk["close"].to_numpy(dtype=np.float64)
    wd = np.array([d.strftime("%Y%m%d") for d in wk.index])
    if len(wc) < 60:
        continue
    difw = ema(wc, 12) - ema(wc, 26)
    dates = g["date"].tolist()

    def add(sig, g1, g2, e):
        rows.append((sig, g1, g2, reg_map.get(dates[e], "-"),
                     net(c, o, e, 5), net(c, o, e, 20), net(c, o, e, 40), mfe(h, o, e)))

    gld, dtd, upx, dnx = [], [], [], []
    for i in range(30, len(c)):
        if dif[i-1] <= dea[i-1] and dif[i] > dea[i]:
            gld.append(i)
        elif dif[i-1] >= dea[i-1] and dif[i] < dea[i]:
            dtd.append(i)
        if not np.isnan(b[i]) and not np.isnan(b[i-1]):
            if c[i-1] <= b[i-1] and c[i] > b[i]:
                upx.append(i)
            elif c[i-1] >= b[i-1] and c[i] < b[i]:
                dnx.append(i)
    ph = pivots(c, 5, "high")
    pl = pivots(c, 5, "low")
    tops = []
    for a, p in zip(ph, ph[1:]):
        if 0 < p - a <= 60 and c[p] > c[a] and dif[p] < dif[a]:
            tops.append(p)
    bottoms = []
    for a, p in zip(pl, pl[1:]):
        if 0 < p - a <= 60 and c[p] < c[a] and dif[p] > dif[a]:
            bottoms.append(p)

    for i in gld:
        e = i + 1
        if e + 40 < len(c) and o[e] > 0:
            add("MACD金叉", "零上" if dif[i] > 0 else "零下", "价>BBI" if c[i] > b[i] else "价<BBI", e)
    for i in dtd:
        e = i + 1
        if e + 40 < len(c) and o[e] > 0:
            add("MACD死叉", "零上" if dif[i] > 0 else "零下", "价>BBI" if c[i] > b[i] else "价<BBI", e)
        if dif[i] > 0:
            j = i - 1
            cnt = 0
            while j >= 1 and bar[j] > 0 and bar[j] < bar[j - 1]:
                cnt += 1
                j -= 1
            shrink.append(cnt)
    for i in upx:
        e = i + 1
        if e + 40 < len(c) and o[e] > 0:
            add("BBI上穿", "-", "-", e)
    for i in dnx:
        e = i + 1
        if e + 40 < len(c) and o[e] > 0:
            add("BBI下穿", "-", "-", e)
    for p in tops:
        e = p + 6
        if e + 40 < len(c) and o[e] > 0:
            jj = max(int(np.searchsorted(wd, dates[e])), 1) - 1
            add("顶背离(确认)", "周DIF>0" if difw[jj] > 0 else "周DIF<=0", "-", e)
    for p in bottoms:
        e = p + 6
        if e + 40 < len(c) and o[e] > 0:
            jj = max(int(np.searchsorted(wd, dates[e])), 1) - 1
            add("底背离(确认)", "周DIF>0" if difw[jj] > 0 else "周DIF<=0", "-", e)
    for i in range(30, len(c) - 21, 10):
        e = i + 1
        if e + 20 < len(c):
            base.append(c[e + 20] / o[e] - 1.0)

print(f"计算完成: {len(groups)}只 事件{len(rows)} 基线{len(base)} 耗时{time.time()-t0:.0f}秒")

barr = np.array(base)
bmean = float(barr.mean())
print(f"基线: n={len(barr)}  20日毛均值{bmean*100:+.2f}%/胜率{(barr>0).mean()*100:.0f}%")


def agg(sub):
    v20 = np.array([r[5] for r in sub if r[5] is not None])
    if not len(v20):
        return "样本0"
    line = f"n={len(v20)}  净20日{v20.mean()*100:+.2f}%/胜率{(v20>0).mean()*100:.0f}%"
    v5 = np.array([r[4] for r in sub if r[4] is not None])
    if len(v5):
        line += f"  净5日{v5.mean()*100:+.2f}%"
    v40 = np.array([r[6] for r in sub if r[6] is not None])
    if len(v40):
        line += f"  净40日{v40.mean()*100:+.2f}%"
    vm = np.array([r[7] for r in sub if r[7] is not None])
    if len(vm):
        line += f"  MFE20>=10%:{(vm>=0.10).mean()*100:.0f}%"
    return line


print("\nT1 全信号主表（全部可执行口径+0.4%往返）")
for sig in ("MACD金叉", "MACD死叉", "BBI上穿", "BBI下穿", "顶背离(确认)", "底背离(确认)"):
    sub = [r for r in rows if r[0] == sig]
    print(f"  {sig}: {agg(sub)}")

print("\nT2 金叉分组（零轴 x BBI状态）")
for z in ("零上", "零下"):
    for bs in ("价>BBI", "价<BBI"):
        sub = [r for r in rows if r[0] == "MACD金叉" and r[1] == z and r[2] == bs]
        print(f"  {z}+{bs}: {agg(sub)}")

print("\nT3 死叉分组")
for z in ("零上", "零下"):
    sub = [r for r in rows if r[0] == "MACD死叉" and r[1] == z]
    print(f"  {z}死叉: {agg(sub)}")

print("\nT4 背离 x 周线DIF状态（可执行口径）")
for sig in ("顶背离(确认)", "底背离(确认)"):
    for w in ("周DIF>0", "周DIF<=0"):
        sub = [r for r in rows if r[0] == sig and r[1] == w]
        print(f"  {sig}+{w}: {agg(sub)}")

print("\nT5 关键信号 x 行情（可执行口径）")
for sig in ("MACD金叉", "BBI上穿", "底背离(确认)", "顶背离(确认)"):
    parts = []
    for rg in ("多头", "震荡", "空头"):
        sub = [r for r in rows if r[0] == sig and r[3] == rg]
        v20 = np.array([r[5] for r in sub if r[5] is not None])
        if len(v20):
            parts.append(f"{rg}: n={len(v20)} 20日{v20.mean()*100:+.2f}%/{(v20>0).mean()*100:.0f}%")
    if parts:
        print(f"  {sig}: " + " | ".join(parts))

if shrink:
    arr = np.array(shrink)
    print(f"\n柱体先行: 零上死叉前红柱连续缩短 中位数{int(np.median(arr))}天 均值{arr.mean():.1f}天 n={len(arr)}")

print("\n[性质] 全市场可执行口径描述统计(非预注册判定); 入场=信号/确认后次日开盘, 0.4%往返; 未含滑点。")
