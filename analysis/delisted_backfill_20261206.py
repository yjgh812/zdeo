# -*- coding: utf-8 -*-
"""delisted_backfill_20261206.py -- 退市/长期停牌票前复权行情回填（幸存者偏差修复第一步）。

清单 = baostock_daily.db 中最后交易日 ∈[2016-01, 2026-11) 的 249 只（含真退市+长期停牌——
对回测池完整性两者都该在）。数据源 = 既有 BaoStockClient（adjust='1' 前复权，基准=拉取日）。
落库 = dragon_quant_delisted.db 新表 stock_daily_delisted_qfq，幂等 REPLACE(code,date)。
"""
import sqlite3, sys, time, traceback
from pathlib import Path

import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:/workbuddyspace/tools/data_clients")
from baostock_client import BaoStockClient  # noqa: E402

BS_DB = r"D:/workbuddyspace/data/baostock/baostock_daily.db"
DEL_DB = r"D:/workbuddyspace/factor_engine/data/dragon_quant_delisted.db"
LOG_EVERY = 20


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def main():
    con = sqlite3.connect(f"file:{BS_DB}?mode=ro", uri=True)
    rows = con.execute("SELECT code, MAX(date) AS last FROM daily GROUP BY code "
                       "HAVING last>='2016-01-01' AND last<'2026-11-01'").fetchall()
    con.close()
    codes = [r[0] for r in rows]
    log("清单 %d 只" % len(codes))

    con = sqlite3.connect(DEL_DB, timeout=60)
    con.execute("""CREATE TABLE IF NOT EXISTS stock_daily_delisted_qfq (
        code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL,
        volume REAL, amount REAL, PRIMARY KEY(code, date))""")
    done = set(x[0] for x in con.execute("SELECT DISTINCT code FROM stock_daily_delisted_qfq").fetchall())
    todo = [c for c in codes if c not in done]
    log("已回填 %d, 待拉 %d" % (len(done), len(todo)))

    cli = BaoStockClient()
    cli.login()
    ok = fail = 0
    t0 = time.time()
    try:
        for i, c in enumerate(todo, 1):
            try:
                df = cli.get_daily(c, "2015-01-01", "2026-12-31", adjust="1")
            except Exception as e:
                log("拉取失败 %s: %s" % (c, str(e)[:60]))
                fail += 1
                continue
            if df is None or len(df) == 0:
                fail += 1
                continue
            df = df.rename(columns=str.lower)
            need = [x for x in ("date", "open", "high", "low", "close", "volume", "amount") if x not in df.columns]
            if need:
                log("字段缺失 %s: %s" % (c, need))
                fail += 1
                continue
            # 2026-12-06 修复: baostock 日期为 YYYY-MM-DD 带横线, 与主库 YYYYMMDD 不一致会破坏并池
            df["date"] = df["date"].astype(str).str.replace("-", "", regex=False)
            recs = [(c, r.date, float(r.open), float(r.high), float(r.low), float(r.close),
                     float(r.volume or 0), float(r.amount or 0)) for r in df.itertuples()]
            con.executemany("INSERT OR REPLACE INTO stock_daily_delisted_qfq VALUES (?,?,?,?,?,?,?,?)", recs)
            con.commit()
            ok += 1
            if i % LOG_EVERY == 0:
                log("%d/%d ok=%d fail=%d %.0fs" % (i, len(todo), ok, fail, time.time() - t0))
    finally:
        try:
            cli.logout()
        except Exception:
            pass
    total = con.execute("SELECT COUNT(DISTINCT code), COUNT(*) FROM stock_daily_delisted_qfq").fetchone()
    con.close()
    log("完成 ok=%d fail=%d | 库内 %d 票 %d 行 (%.0fs)" % (ok, fail, total[0], total[1], time.time() - t0))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
