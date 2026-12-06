# -*- coding: utf-8 -*-
"""yjyg_collector_daily.py -- 业绩预告采集器复活（PD-057 主人 2026-12-07『继续』批准，零交易权）。

背景：fundamental_data.db.forecast（tushare 老链路）止 2026-04-01；earnings_yjyg 仅有 2026 中报一期且止 08-19。
业绩预告是海螺法"业绩拐点"确认的关键维度（四百四十六实证：预增公告无止损 T+60 +1.21pp t2.56 MARGINAL_PASS，
十批材料中首个方向为正的入场信号；当前仅作排序/确认因子，非触发器）。

数据源：akshare.stock_yjyg_em(date=报告期)，东财公开接口（2026-12-07 实测 2.4s/期可达，含最新公告）。
落点：本地独立库 D:/zcodesj/data/yjyg_forecast.db（不写 workbuddyspace 老 PIT 库，零污染既有链路），
     表 forecast_v2 按 (code,end_date,indicator) UPSERT 幂等；每期每票多行(归母净利/扣非/营收)，
     消费方取"归母净利润"行做预增标记。
回填/日常：默认采最近 4 个已结束报告期（年报/一季报/中报/三季报），重跑即刷新同键。
失败：单期失败记录 fetch_log 不阻断其余期；网络全断退出码 1（夜链失败不阻断主链）。
"""
import json, os, sqlite3, sys, time, traceback

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\zcodesj")
from event_data_tools import norm_code, parse_forecast_text, _to_f  # 复用既有解析(绝不编造)

DB = r"D:/zcodesj/data/yjyg_forecast.db"
FETCH_DATE = time.strftime("%Y-%m-%d %H:%M")


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def last_periods(n=4):
    from datetime import datetime, date
    today = date.today(); out = []
    for yy in (today.year, today.year - 1):
        for md in ("1231", "0930", "0630", "0331"):
            d = datetime.strftime(datetime(yy, int(md[:2]), int(md[2:])), "%Y%m%d")
            if d < today.strftime("%Y%m%d"):
                out.append(d)
    return sorted(set(out), reverse=True)[:n]


def init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS forecast_v2(
        code TEXT NOT NULL, name TEXT, end_date TEXT NOT NULL, ann_date TEXT,
        indicator TEXT NOT NULL, type TEXT, change_pct REAL,
        growth_min REAL, growth_max REAL,
        np_min REAL, np_max REAL, summary TEXT,
        source TEXT, fetch_date TEXT,
        PRIMARY KEY(code,end_date,indicator))""")
    con.execute("""CREATE TABLE IF NOT EXISTS fetch_log(
        end_date TEXT, fetch_date TEXT, status TEXT, rows INTEGER, ann_min TEXT, ann_max TEXT, err TEXT)""")
    con.commit()


def collect_period(period):
    import akshare as ak
    df = ak.stock_yjyg_em(date=period)
    con = sqlite3.connect(DB)
    init(con)
    n = 0; ann = []
    for _, r in df.iterrows():
        code = norm_code(r.get("股票代码"))
        if not code or not (code.startswith(("00", "30", "60"))):
            continue
        indicator = str(r.get("预测指标") or "")
        text = r.get("业绩变动")
        parsed = parse_forecast_text(text)
        # 净利润金额：仅归母净利润行取（扣非/营收行 np 置空，避免串指标）
        is_parent_np = ("净利润" in indicator) and ("扣除" not in indicator)
        npmin = parsed["value_min"] if is_parent_np else None
        npmax = parsed["value_max"] if is_parent_np else None
        ann_raw = str(r.get("公告日期") or "")
        ann_d = ann_raw.replace("-", "") if ann_raw and ann_raw != "nan" else None
        if ann_d:
            ann.append(ann_d)
        con.execute(
            "INSERT OR REPLACE INTO forecast_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (code, r.get("股票简称"), period, ann_d, indicator, r.get("预告类型"),
             _to_f(r.get("业绩变动幅度")),
             parsed["growth_min"], parsed["growth_max"], npmin, npmax,
             text if isinstance(text, str) else None,
             "akshare_em", FETCH_DATE))
        n += 1
    con.execute("INSERT INTO fetch_log VALUES (?,?,?,?,?,?,?)",
                (period, FETCH_DATE, "OK", n, min(ann) if ann else "", max(ann) if ann else "", None))
    con.commit(); con.close()
    return n, (min(ann) if ann else ""), (max(ann) if ann else "")


def main():
    periods = sys.argv[1:] or last_periods(4)
    log("业绩预告采集 periods=%s" % periods)
    ok = 0
    for p in periods:
        t0 = time.time()
        try:
            n, amin, amax = collect_period(p)
            log("  %s OK rows=%d ann=%s~%s %.0fs" % (p, n, amin, amax, time.time() - t0))
            ok += 1
        except Exception as e:
            err = str(e)[:200]
            log("  %s FAILED %s" % (p, err))
            try:
                con = sqlite3.connect(DB); init(con)
                con.execute("INSERT INTO fetch_log VALUES (?,?,?,?,?,?,?)",
                            (p, FETCH_DATE, "FAILED", 0, "", "", err)); con.commit(); con.close()
            except Exception:
                pass
    log("完成 %d/%d 期 → %s" % (ok, len(periods), DB))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc(); sys.exit(1)
