# -*- coding: utf-8 -*-
# 预注册验证：MACD日底背离 x 周线DIF>0 共振（全市场一次跑完，2026-11-27 立项）
import sys, sqlite3, hashlib, time

import numpy as np
import pandas as pd

sys.path.insert(0, r'D:\zcodesj')
from stock_name_lookup import get_name

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
SPEC = (
    "预注册20261127: 宇宙=沪深主板+创业板(代码前缀600/601/603/605/000/001/002/003/300/301, "
    "剔除ST/退市/科创/北交所, 近1200根>=800根); "
    "信号=日底背离(pivot窗5,间隔<=60,基于收盘与DIF)且入场日前最后一根完成周线DIF>0; "
    "可执行口径=确认日(pivot+5根)次日开盘价入场; "
    "主假设=20日净收益(扣0.4%往返)均值 >= 无条件基线(每10日开盘入场,毛收益)毛均值+2.0pp 且净均值>0; "
    "判定=成立PASS否则FAIL归档禁止调参复活; "
    "敏感性(预冻结)=pivot3对照+学术口径(pivot次日入场)辅助; "
    "次级(不判定)=净5日/净40日/胜率/MFE20>=10%命中率; "
    "纪律=全市场一次跑完不挑样本不调参重跑"
)
FPRINT = hashlib.sha256(SPEC.encode("utf-8")).hexdigest()[:16]
COST = 0.004

print(f"预注册指纹: {FPRINT}")
print(f"冻结时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")

print("加载全表...")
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
nstocks = 0
t0 = time.time()
for code, g in groups:
    o = g["open"].to_numpy(dtype=np.float64)
    h = g["high"].to_numpy(dtype=np.float64)
    c = g["close"].to_numpy(dtype=np.float64)
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    dt = pd.to_datetime(g["date"], format="%Y%m%d")
    wk = pd.DataFrame({"dt": dt, "close": c}).set_index("dt").resample("W-FRI").last().dropna()
    wc = wk["close"].to_numpy(dtype=np.float64)
    wd = np.array([d.strftime("%Y%m%d") for d in wk.index])
    if len(wc) < 60:
        continue
    difw = ema(wc, 12) - ema(wc, 26)
    nstocks += 1
    for kk in (5, 3):
        bottoms = pivots(c, kk, "low")
        for p in bottoms:
            e = p + kk + 1
            if e + 40 >= len(c) or o[e] <= 0:
                continue
            jj = int(np.searchsorted(wd, g["date"].iloc[e]))
            jj = max(jj, 1) - 1
            arm = "DIF>0" if difw[jj] > 0 else "DIF<=0"
            if kk == 5:
                rows.append((arm, net(c, o, e, 5), net(c, o, e, 20), net(c, o, e, 40), mfe(h, o, e)))
                pa = p + 1
                if pa + 20 < len(c):
                    rows.append((arm + "学术", None, c[pa + 20] / o[pa] - 1.0 - COST, None, None))
            else:
                rows.append((arm + "k3", None, net(c, o, e, 20), None, None))
    for i in range(30, len(c) - 21, 10):
        e = i + 1
        if e + 20 < len(c):
            base.append(c[e + 20] / o[e] - 1.0)
print(f"计算完成: {nstocks}只 事件{len(rows)} 基线点{len(base)} 耗时{time.time()-t0:.0f}秒")

barr = np.array(base)
bmean = float(barr.mean())
print(f"基线: n={len(barr)}  20日毛均值{bmean*100:+.2f}%/胜率{(barr>0).mean()*100:.0f}%")


def rep(arm):
    sub = [r for r in rows if r[0] == arm]
    v20 = np.array([r[2] for r in sub if r[2] is not None])
    if not len(v20):
        print(f"  {arm}: 样本0")
        return None
    line = f"  {arm}: n={len(v20)}  净20日{v20.mean()*100:+.2f}%/胜率{(v20>0).mean()*100:.0f}%"
    v5 = np.array([r[1] for r in sub if r[1] is not None])
    if len(v5):
        line += f"  净5日{v5.mean()*100:+.2f}%/{(v5>0).mean()*100:.0f}%"
    v40 = np.array([r[3] for r in sub if r[3] is not None])
    if len(v40):
        line += f"  净40日{v40.mean()*100:+.2f}%"
    vm = np.array([r[4] for r in sub if r[4] is not None])
    if len(vm):
        line += f"  MFE20>=10%: {(vm>=0.10).mean()*100:.0f}%"
    print(line)
    return float(v20.mean())


m_main = rep("DIF>0")
rep("DIF<=0")
rep("DIF>0k3")
rep("DIF>0学术")
rep("DIF<=0学术")
if m_main is not None:
    excess = m_main - bmean
    print(f"\n主假设: 共振净均值{m_main*100:+.2f}% vs 基线毛均值{bmean*100:+.2f}% -> 超额{excess*100:+.2f}pp")
    ok = (excess >= 0.020) and (m_main > 0)
    print(f"判定(指纹{FPRINT}): {'PASS' if ok else 'FAIL'}（阈值: 超额>=+2.0pp 且净均值>0）")
print("\n[口径] 全市场一次跑完(预注册纪律); 可执行口径=确认日次日开盘+0.4%往返; 未含滑点与分年切片。")
