# -*- coding: utf-8 -*-
"""candidate_rank_daily.py -- 每日候选榜单（零交易权，失败不阻断）。

管线: 4j 全市场成熟底部池 → 缩量合格子集 → PIT 排序层 → Top20 落盘 + 前向台账。
因子全部为本地已验证排序证据: 缩量V2(+1.96pp t=+4.62) / 行业内相对低PB(+3.22pp t=4.55) /
利润改善(+0.88pp t=7.56) / 预告确认(+1.21pp T+60, 仅作标记列；2026-12-07 数据源切至
yjyg_forecast.db，老 forecast 表止 2026-04 曾致该列静默全空两个月)。
排序 = 三因子 pct-rank 等权均值（透明不拍权重）；排雷 = 现价>30 剔除（铁律3）。
前向台账 jsonl 记录上榜价，未来 T+60/120 结算 = 防过拟合的前向证据链。
"""
import json, os, sqlite3, sys, time, traceback
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
SCAN = r"D:\zcodesj\data\market_bottom_scan_latest.json"
IND = r"D:\zcodesj\data\industry_group_map_snapshot.db"
FDB = r"D:\workbuddyspace\databases\fundamental_data.db"
YJYG_DB = r"D:\zcodesj\data\yjyg_forecast.db"
OUT = r"D:\zcodesj\data\candidate_rank_latest.json"
LEDGER = r"D:\zcodesj\data\candidate_rank_ledger.jsonl"
PRICE_CAP = 30.0
TOP_N = 20


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    scan = json.load(open(SCAN, encoding="utf-8"))
    pdate = str(scan.get("price_date") or "")
    pool = [r for r in scan.get("bottom_all", []) if r.get("缩量合格") is True]
    if not pool:
        log("池空（4j 无缩量合格底）→ 空榜单")
        status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=pdate,
                      n_universe=0, top20=[], note="池空")
        json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return 0

    codes = [r["code"] for r in pool]
    cset = set(codes)

    con = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    rawpx = {}
    for i in range(0, len(codes), 400):
        ch = codes[i:i + 400]
        q = "?" * len(ch)
        rows_ = con.execute("SELECT code, close FROM stock_daily_raw WHERE date=(SELECT MAX(date) FROM stock_daily_raw) "
                            "AND code IN (%s)" % ",".join(q), ch).fetchall()
        for c, px in rows_:
            rawpx[c] = float(px)
    fin = pd.read_sql("SELECT code, report_date, pit_avail_date, bps, profit_growth FROM stock_financial "
                      "WHERE pit_avail_date<=20261206", con)
    con.close()

    con = sqlite3.connect(f"file:{IND}?mode=ro", uri=True)
    ind = dict(con.execute("SELECT code, l1 FROM l1_member").fetchall())
    con.close()

    fmark = {}
    try:
        import datetime as _dt
        cutoff = (_dt.date.today() - _dt.timedelta(days=180)).strftime("%Y%m%d")
        # 2026-12-07 切源(PD-057 落地): 老 fundamental_data.forecast 止 2026-04-01，
        # 180 天窗口内自 2026-06 起恒 0 行=本列静默失效两个月；改读 yjyg_forecast.db
        # (akshare 东财源，每晚 4n 第0步刷新)。只取归母净利润行，避免扣非/营收串指标。
        con = sqlite3.connect(f"file:{YJYG_DB}?mode=ro", uri=True)
        f = pd.read_sql("SELECT code, type, change_pct, growth_max, ann_date FROM forecast_v2 "
                        "WHERE type IN ('预增','略增','扭亏') AND ann_date>=? "
                        "AND indicator LIKE '%净利润%' AND indicator NOT LIKE '%扣除%'",
                        con, params=(cutoff,))
        con.close()
        log("预告标记窗口: ann_date>=%s (yjyg_forecast.db, 命中%d行)" % (cutoff, len(f)))
        for _, r in f.iterrows():
            c = str(r["code"]).zfill(6)
            pct = r["change_pct"] if pd.notna(r["change_pct"]) else r["growth_max"]
            pct = float(pct) if pd.notna(pct) else 0.0
            if c in cset and (c not in fmark or pct > fmark[c][0]):
                fmark[c] = (pct, str(r["type"]))
    except Exception as e:
        log("预告库不可用(%s) → 标记列空" % str(e)[:50])

    # H-B: 大周期低点（500 交易日窗口）批量查询
    lo500 = {}
    try:
        con_q = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
        cutoff_row = con_q.execute("SELECT date FROM stock_daily_meta_qfq ORDER BY date DESC LIMIT 1 OFFSET 499").fetchone()
        cutoff = str(cutoff_row[0]) if cutoff_row else "20240101"
        all_codes = [r["code"] for r in pool]
        for i in range(0, len(all_codes), 200):
            ch = all_codes[i:i + 200]
            ph = ",".join("?" * len(ch))
            dd = pd.read_sql("SELECT code, MIN(close) AS lo FROM stock_daily_meta_qfq "
                             "WHERE code IN (%s) AND date>=? GROUP BY code" % ph,
                             con_q, params=ch + [cutoff])
            for _, rr in dd.iterrows():
                lo500[str(rr.code).zfill(6)] = float(rr.lo)
        con_q.close()
        log("大周期低点(500日窗口,自%s)已加载 %d 票" % (cutoff, len(lo500)))
    except Exception as e:
        log("大周期低点加载失败(%s) → 列空" % str(e)[:50])

    recs = []
    for r in pool:
        c = r["code"]
        px = rawpx.get(c)
        if px is None or px > PRICE_CAP:
            continue
        recs.append(dict(code=c, name=r["name"], 现价=px, 行业=ind.get(c, ""),
                         缩量比=r.get("缩量比"), 分位250=r.get("分位250"),
                         qfq_code=c))

    # PIT 两期利润增速与最新 bps（逐票小循环）
    fin["code"] = fin["code"].astype(str).str.zfill(6)
    g = fin.sort_values(["code", "pit_avail_date"]).groupby("code")
    last = g.tail(1).set_index("code")
    prev = g.tail(2).groupby("code").head(1).set_index("code")

    base = []
    for r in recs:
        c = r["code"]
        bps = last.bps.get(c)
        if bps is None or not pd.notna(bps) or bps <= 0:
            continue
        pb = r["现价"] / float(bps)
        pg_l = last.profit_growth.get(c)
        pg_p = prev.profit_growth.get(c) if c in prev.index else np.nan
        imp = (float(pg_l) - float(pg_p)) if pd.notna(pg_l) and pd.notna(pg_p) else np.nan
        imp = float(np.clip(imp, -100, 100)) if pd.notna(imp) else np.nan
        base.append(dict(r, PB=round(pb, 2), 利润增速=round(float(pg_l), 1) if pd.notna(pg_l) else None,
                         改善=round(imp, 1) if pd.notna(imp) else None,
                         预增标记=fmark.get(c),
                         大周期低点涨幅=round((r["现价"] / lo500[c] - 1) * 100, 1) if c in lo500 and lo500[c] > 0 else None))

    df = pd.DataFrame(base)
    if df.empty:
        log("排序层空（缺 PIT bps）→ 空榜单")
        json.dump(dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=pdate,
                       n_universe=0, top20=[], note="缺PIT"), open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return 0

    # 行业内 PB 分位
    df["_pbpct"] = df.groupby("行业")["PB"].rank(pct=True)
    df.loc[df["行业"] == "", "_pbpct"] = np.nan

    def pr(s, higher_better):
        return 1 - s.rank(pct=True, ascending=not higher_better)

    df["_r1"] = pr(df["缩量比"].astype(float), higher_better=False)   # 越缩量越好
    df["_r2"] = pr(df["_pbpct"], higher_better=False)                 # 行业内 PB 分位越低越好
    df["_r3"] = pr(df["改善"].astype(float), higher_better=True)      # 改善越大越好
    df["score"] = df[["_r1", "_r2", "_r3"]].mean(axis=1, skipna=True)
    df = df.sort_values("score", ascending=False)
    top = df.head(TOP_N)

    items = []
    for k, (_, r) in enumerate(top.iterrows(), 1):
        items.append(dict(rank=k, code=r["code"], name=r["name"], 现价=r["现价"], 行业=r["行业"],
                          缩量比=r["缩量比"], 行业内PB分位=round(float(r["_pbpct"]), 2) if pd.notna(r["_pbpct"]) else None,
                          利润增速=r["利润增速"], 利润改善=r["改善"], 预增标记=r["预增标记"],
                          大周期低点涨幅=r["大周期低点涨幅"],
                          score=round(float(r["score"]), 3)))

    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), price_date=pdate,
                  n_pool=len(pool), n_universe=len(df),
                  method=dict(
                      版本="CONCH-METHOD-V1(2026-12-06)",
                      步骤=[
                          "①排雷: 非ST/非科创北交/上市≥400交易日/现价≤30元(宪法铁律)",
                          "②底部成熟R1: 250日低点形成≥40td未创新低 ∧ 现价<MA250 ∧ 250日分位≤0.7 (标准V1)",
                          "③缩量合格V2: 20日均额/250日均额≤0.8 (预注册采纳: 配对差+1.96pp t=+4.62)",
                          "④三因子排序(pct-rank等权): 缩量比升/行业内PB分位升/利润改善(两期PIT差,±100缩尾)降",
                          "⑤输出Top20+前向台账(60/120日自动结算,36cohort终审)",
                      ],
                      边界="排序证据非买入信号; 介入=宽度≥40%环境闸+主人裁决; 持有+-8%入场保护; 因子成色=缩量已复核复现通过/低PB+3.22pp(池无偏)",
                  ),
                  n_ind_lowpb=int((df["_pbpct"] <= 0.3).sum()),
                  n_profit_improve=int((df["改善"] > 0).sum()),
                  n_forecast_mark=int(df["预增标记"].notna().sum()),
                  top20=items)
    with open(OUT, "w", encoding="utf-8") as fo:
        json.dump(status, fo, ensure_ascii=False, indent=2)
    _last_d = None
    if os.path.exists(LEDGER):
        try:
            with open(LEDGER, encoding="utf-8") as fl:
                _lines = [x for x in fl if x.strip()]
            if _lines:
                _last_d = json.loads(_lines[-1]).get("date")
        except Exception:
            pass
    if _last_d == pdate:
        log("台账已有 %s 行（幂等跳过追加）" % pdate)
    else:
        with open(LEDGER, "a", encoding="utf-8") as fo:
            fo.write(json.dumps(dict(date=pdate, updated=status["updated"],
                                     top20=[dict(code=i["code"], name=i["name"], price=i["现价"]) for i in items]),
                                ensure_ascii=False) + "\n")
    log("候选榜: 池%d → 排序域%d → Top20 落盘 (%s)" % (len(pool), len(df), OUT))
    for i in items[:5]:
        log("  #%d %s(%s) %s 缩量%s 低PB分位%s 改善%s" % (i["rank"], i["name"], i["code"], i["行业"],
                                                       i["缩量比"], i["行业内PB分位"], i["利润改善"]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
