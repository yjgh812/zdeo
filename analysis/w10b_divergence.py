# -*- coding: utf-8 -*-
"""w10b_divergence.py -- W10b: 量价背离顶部预警回测（2026-12-08, 零交易权）。

主人六阶段框架的"上涨阶段→顶部回撤"预警腿：
  假设: 上涨阶段中, 价格创新高但量能分位递减(量价背离)=拉升资金衰竭, 后续回撤概率大。
信号(只用T日可知信息):
  新高事件 = 当日收盘 > 前20日最高收盘(不含当日)
  背离分组 = 按当日量能120日分位(vrq)五档: <20/20-40/40-60/60-80/>=80
结算(自信号日收盘起60日):
  回撤DD = 期间最低/信号日收盘 - 1 (负值)
  触-10%/-20%回撤概率(核心预警KPI), 触+10/+20概率, 60日收益
对照: 背离(低量分位新高) vs 健康(高量分位新高) —— 单调性成立则预警可用。
"""
import sqlite3, sys, time
import numpy as np, pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

QFQ = r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
MAIN = r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST = r"D:/zcodesj/data/st_history.db"
H = 60


def main():
    t0 = time.time()
    con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    q = pd.read_sql("SELECT date,code,close,volume,amount FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    info = pd.read_sql("SELECT code,name FROM stock_info", con); con.close()
    con = sqlite3.connect(f"file:{ST}?mode=ro", uri=True)
    st = pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1", con); con.close()
    q["date"] = q.date.astype(str); q["code"] = q.code.astype(str).str.zfill(6)
    stset = set(zip(st.code.astype(str).str.zfill(6), st.date.astype(str)))
    nmap = dict(zip(info.code.astype(str).str.zfill(6), info.name))
    q = q[q.close > 0].drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    pv = q.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index().astype("float32")
    vv = q.pivot_table(index="date", columns="code", values="volume", aggfunc="last").reindex(pv.index, columns=pv.columns).astype("float32")
    dates = list(pv.index); n = len(dates); P = pv.values
    ma = vv.rolling(20, min_periods=20).mean()
    vrq = (vv / ma.replace(0, np.nan)).rolling(120, min_periods=100).rank(pct=True)
    prevhi = pv.shift(1).rolling(20, min_periods=20).max()
    newhi = pv > prevhi                      # 创20日新高(收盘)
    NH = newhi.fillna(False).values
    VQ = vrq.values
    rows = []
    for i in range(520, n - H - 1):
        idxs = np.where(NH[i])[0]
        if len(idxs) == 0: continue
        d = dates[i]
        for j in idxs:
            c = pv.columns[j]
            if (c, d) in stset: continue
            if "ST" in str(nmap.get(c, "")).upper(): continue
            vq = VQ[i, j]
            if not np.isfinite(vq): continue
            base = P[i, j]
            if not np.isfinite(base) or base <= 0: continue
            win = P[i + 1:i + H + 1, j]
            win = win[np.isfinite(win)]
            if len(win) < 20: continue
            dd = (win.min() / base - 1) * 100
            mfe = (win.max() / base - 1) * 100
            ret = (win[-1] / base - 1) * 100
            band = 0 if vq < 0.2 else 1 if vq < 0.4 else 2 if vq < 0.6 else 3 if vq < 0.8 else 4
            rows.append((d, c, band, dd, mfe, ret))
    df = pd.DataFrame(rows, columns=["date", "code", "band", "dd", "mfe", "ret"])
    df.to_csv(r"D:/zcodesj/data/w10b_divergence.csv", index=False, encoding="utf-8-sig")
    print("新高事件总数:", len(df))
    print("\n=== 新高时量能分位五档 → 未来60日回撤/上行（背离=低分位新高）===")
    print("%-14s %7s %8s %8s %8s %8s %8s" % ("量分位档", "n", "回撤≥10%", "回撤≥20%", "触+10%", "触+20%", "60日收"))
    labs = ["<20%(深背离)", "20-40%", "40-60%", "60-80%", "≥80%(量价齐升)"]
    for b in range(5):
        s = df[df.band == b]
        print("%-14s %7d %7.1f%% %7.1f%% %7.1f%% %7.1f%% %+7.2f%%" % (
            labs[b], len(s), (s.dd <= -10).mean() * 100, (s.dd <= -20).mean() * 100,
            (s.mfe >= 10).mean() * 100, (s.mfe >= 20).mean() * 100, s.ret.mean()))
    # 剧情化对照
    div = df[df.band == 0]; hlth = df[df.band >= 3]
    print("\n背离新高(<20分位) vs 量价齐升(≥80分位):")
    print("  回撤≥20%%: %.1f%% vs %.1f%%  | 60日收: %+.2f%% vs %+.2f%%" % (
        (div.dd <= -20).mean() * 100, (hlth.dd <= -20).mean() * 100, div.ret.mean(), hlth.ret.mean()))
    print("\n耗时 %.0fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
