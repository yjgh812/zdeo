# -*- coding: utf-8 -*-
"""breakout_v11_daily.py -- 突破确认区每日扫描（CONCH-BREAKOUT-METHOD-V1.5，零交易权）。

口径=V1.1→V1.5 迭代链（V1.2~V1.5 全部由主人质疑触发，台账四百九十一~四百九十三-C）：
上穿年线 MA250 + 连续20日年线上首次达成=确认（V1.3，确认≤60td）；
守线（确认后未跌回年线）；
涨幅回吐排雷（V1.2：现价<上穿日收盘剔除，上穿日=站稳窗口首日 ic-(stand_d-1)）；
转弱排雷（V1.5：确认后高点回撤≥10%剔除）；前90日假上穿<2（V1.1）；
量比仅披露列不设门槛（V1.4 数据反转：温和上穿优于爆量）；距年线0~30%；
ST/科创北交/价>30/上市<400td 排除。
产出：data/breakout_v11_daily_latest.json + 前向台账（幂等）。
"""
import json, os, sqlite3, sys, time, traceback
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
ST_DB = r"D:/zcodesj/data/st_history.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
IND = r"D:/zcodesj/data/industry_group_map_snapshot.db"
OUT = r"D:/zcodesj/data/breakout_v11_daily_latest.json"
LEDGER = r"D:/zcodesj/data/breakout_v11_daily_ledger.jsonl"


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    con2 = sqlite3.connect(f"file:{ST_DB}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code, date FROM st_daily_v2 WHERE is_st=1", con2)
    con2.close()
    info = pd.read_sql("SELECT code, name FROM stock_info", sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True))
    q = pd.read_sql("SELECT date, code, close, volume FROM stock_daily_meta_qfq WHERE date>='20140601' "
                    "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str); q["code"] = q["code"].astype(str).str.zfill(6)
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    dates = sorted(q.date.unique()); n = len(dates); T = n - 1
    dpos = {d: i for i, d in enumerate(dates)}
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").astype("float32").reindex(dates)
    ma250 = pv.rolling(250, min_periods=250).mean()
    above = (pv > ma250).where(ma250.notna(), False)
    cross = above & ~above.shift(1).fillna(True)
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").astype("float32").reindex(dates)
    # V1.4(2026-12-06 数据反转): 量比阈值实验显示温和上穿优于爆量上穿(量比>=1.5 T60 -4.36pp vs 无要求 -3.88pp)
    # → 突破确认不再要求上穿日放量, 上穿日量比作为披露列并按温和优先排序
    volr_mat = vv / vv.rolling(20, min_periods=20).mean()
    stand_d = 20                                            # V1.3: 站稳20日(数据支持最优:跌回率79.5→60.9%/超额-5.67→-4.52pp)
    aboveN = above.rolling(stand_d, min_periods=stand_d).min() == 1
    firstN = aboveN & ~aboveN.shift(1).fillna(True)          # 首次达成连续stand_d日=确认日
    confirm = firstN                                          # V1.4: 量能不再作为确认条件(温和上穿优于爆量,数据反转)
    fail_x = cross & ~(above.rolling(10, min_periods=1).min().shift(-9).fillna(0).astype(bool))
    fb = fail_x.fillna(False).values
    fc = np.zeros(pv.shape, dtype="int32")
    for i in range(len(dates)):
        fc[i] = (fc[i-1] if i > 0 else 0) + fb[i] - (fb[i-90] if i >= 90 else 0)
    fail_90 = pd.DataFrame(fc, index=pv.index, columns=pv.columns)
    valid_counts = pv.notna().sum()
    ok, drop_break, drop_fall, drop_weak = [], 0, 0, 0
    cb = confirm.fillna(False).values
    A = above.fillna(False).values
    M = ma250.values
    for j, c in enumerate(pv.columns):
        nm = nmap.get(c, "")
        if "ST" in str(nm).upper() or (c, dates[T]) in stset: continue
        if valid_counts.get(c, 0) < 400: continue
        px = float(pv.iloc[T, j])
        if px <= 0 or px > 30: continue
        idxs = np.where(cb[:, j])[0]
        recent = [i for i in idxs if T - 60 <= i <= T]
        if not recent: continue
        ic = recent[-1]
        ma_c = float(M[ic, j])
        if not np.isfinite(ma_c) or ma_c <= 0: continue
        dist = (px / ma_c - 1) * 100
        if not (0 <= dist <= 30): continue
        volr = float(vv.iloc[ic, j] / max(float(vv[c].rolling(20, min_periods=20).mean().iloc[ic]), 1e-9))
        # V1.4: 量能不再作为排雷条件(数据反转:温和上穿优于爆量,量比仅作披露列)
        f90 = int(fail_90[c].iloc[ic - 1]) if ic > 0 else 0
        if f90 >= 2:
            continue
        days_since = T - ic
        seg = pv[c].iloc[ic:T + 1].dropna()
        seg_ma = ma250[c].iloc[ic:T + 1].reindex(seg.index)
        if len(seg_ma) == 0 or seg_ma.isna().any() or not bool((seg.values > seg_ma.values).all()):
            drop_break += 1
            continue
        # V1.2 新增排雷（2026-12-06 主人指正百亚股份）: 涨幅回吐剔除——
        # 现价已跌回上穿日收盘下方 = 突破行情失败（无论期间曾涨多少）, 剔除。
        # 2026-12-07 基准修复: V1.3 站稳 3→20 日时, "上穿日=ic-2" 的隐含假设静默漂移
        # 成 "确认日前2日"(基准变严, 无依据), 修回原认可语义: 上穿日=站稳窗口首日。
        up_close = float(pv[c].iloc[ic - (stand_d - 1)])
        if px < up_close:
            drop_fall += 1
            continue
        # V1.5 新增排雷（2026-12-06 主人指正四川成渝）: 转弱剔除——
        # 确认后高点回撤≥10% = 突破段已走完转弱（四川成渝型）, 移出确认区
        if len(seg) and px < float(seg.max()) * 0.90:
            drop_weak += 1
            continue
        # V1.3.1 语义修正（2026-12-06）: 确认后不足20td = 观察中（站稳检验未到期, 非淘汰）
        state = "观察中(站稳检验%d/20天)" % min(days_since, 20) if days_since < 20 else "已满20天检验"
        ok.append(dict(code=c, name=nm, 行业="", 现价=round(px, 2), 确认日=dates[ic],
                       距年线=round(dist, 1), 突破量比=round(volr, 2),
                       前90日假上穿=f90, 突破后天数=int(T - ic), 状态=state,
                       高点回撤=round((px / float(seg.max()) - 1) * 100, 1)))
    ok.sort(key=lambda x: (x["前90日假上穿"], x["距年线"]))
    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=dates[T],
                  方法="CONCH-BREAKOUT-METHOD-V1.5(迭代链V1.1假上穿排雷→V1.2涨幅回吐排雷→V1.3站稳20日→V1.4去量能门槛→V1.5转弱排雷,五轮全部由主人质疑触发)",
                  性质="阶段标注工具非买入依据(四百八十六:严选组T+120超额-3.74pp判死)",
                  n_ok=len(ok), n_drop_break=drop_break, n_drop_fall=drop_fall, n_drop_weak=drop_weak, 合格=ok)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)
    prev_d = None
    if os.path.exists(LEDGER):
        try:
            lines = [x for x in open(LEDGER, encoding="utf-8") if x.strip()]
            if lines:
                prev_d = json.loads(lines[-1]).get("date")
        except Exception:
            pass
    if prev_d != dates[T]:
        with open(LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(date=dates[T], n_ok=len(ok),
                                    codes=[x["code"] for x in ok]), ensure_ascii=False) + "\n")
    log("V1.5 合格 %d 只（守线剔除 %d / 涨幅回吐剔除 %d / 转弱剔除 %d）→ %s" % (len(ok), drop_break, drop_fall, drop_weak, OUT))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
