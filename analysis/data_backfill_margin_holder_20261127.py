#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""data_backfill_margin_holder_20261127.py — 数据补源: 两融明细(沪/深) + 股东增减持(沪/深) 历史回填
================================================================================
计划(2026-11-27 主人批准, reports/DATA_BACKFILL_PLAN_20261127.md; 北向持仓除外)。落库:
fundamental_data.db 新表 margin_daily / holder_change。幂等(INSERT OR REPLACE)、断点续传
(backfill_progress 表)、限速、失败重试; 连续失败 10 次中止(fail-closed 报告)。
交易日历 = 主库 qfq 的 date 集合(权威)。用法: python -I analysis/data_backfill_margin_holder_20261127.py [--limit N]
(--limit N=只回填最近 N 个交易日, 用于快速试点)。零交易权。
"""
from __future__ import annotations

import sqlite3
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAIN = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
DB = "D:/workbuddyspace/databases/fundamental_data.db"
START = "20100101"


def trade_days():
    c = sqlite3.connect("file:%s?mode=ro" % MAIN, uri=True, timeout=60)
    days = [r[0] for r in c.execute(
        "SELECT DISTINCT CAST(date AS TEXT) FROM stock_daily_meta_qfq WHERE CAST(date AS INTEGER)>=20100101 ORDER BY 1")]
    c.close()
    return days


def conn():
    c = sqlite3.connect(DB, timeout=120, isolation_level=None)
    c.execute("PRAGMA busy_timeout=120000")
    return c


def ensure_schema(c):
    c.execute("CREATE TABLE IF NOT EXISTS margin_daily ("
              "code TEXT, date INTEGER, exchange TEXT, rzye REAL, rz_mre REAL, rz_che REAL, rqyl REAL, rq_mcl REAL, "
              "PRIMARY KEY(exchange, code, date))")
    c.execute("CREATE TABLE IF NOT EXISTS holder_change ("
              "exchange TEXT, code TEXT, name TEXT, person TEXT, duty TEXT, stock_type TEXT, currency TEXT, "
              "hold_before REAL, change_qty REAL, hold_after REAL, change_ratio REAL, change_date TEXT, "
              "ann_date TEXT, reason TEXT, PRIMARY KEY(exchange, code, person, change_date))")
    c.execute("CREATE TABLE IF NOT EXISTS backfill_progress (task TEXT PRIMARY KEY, last_key TEXT, done_rows INTEGER, "
              "updated TEXT)")


def margin_fetch(ak, exchange, d):
    fn = ak.stock_margin_detail_sse if exchange == "sh" else ak.stock_margin_detail_szse
    df = fn(date=d)
    if df is None or len(df) == 0:
        return []
    code_key = "标的证券代码" if exchange == "sh" else "证券代码"   # 沪深列名不同(2026-11-27 深市全0垃圾行事故)
    rows = []
    for _, r in df.iterrows():
        try:
            rows.append((str(r.get(code_key, "")).zfill(6), int(d), exchange,
                         float(r.get("融资余额", 0)), float(r.get("融资买入额", 0)),
                         float(r.get("融资偿还额", 0)), float(r.get("融券余量", 0)),
                         float(r.get("融券卖出量", 0))))
        except (ValueError, TypeError):
            continue
    return rows


def run_margin(ak, c, days, limit, sz_only=False):
    task = "margin_daily_sz" if sz_only else "margin_daily"
    done = {r[0] for r in c.execute("SELECT last_key FROM backfill_progress WHERE task=?", (task,))}
    todo = [d for d in days if (d not in done)]
    if limit:
        todo = todo[-limit:]
    fail = 0
    for i, d in enumerate(todo, 1):
        for exchange in (("sz",) if sz_only else ("sh", "sz")):
            for attempt in range(3):
                try:
                    rows = margin_fetch(ak, exchange, d)
                    if rows:
                        c.executemany("INSERT OR REPLACE INTO margin_daily VALUES (?,?,?,?,?,?,?,?)", rows)
                        c.execute("UPDATE backfill_progress SET done_rows=done_rows+? WHERE task=?",
                                  (len(rows), task))
                    fail = 0
                    break
                except Exception as e:
                    fail += 1
                    msg = str(e)[:80]
                    time.sleep(min(5 * (attempt + 1), 30))
            else:
                print("[两融] %s %s 3次失败: %s" % (exchange, d, msg))
            time.sleep(0.3)
        if fail >= 10:
            print("[STOP] 两融连续失败 %d 次, 中止(已回填 %d 天)" % (fail, i))
            return False
        c.execute("INSERT OR REPLACE INTO backfill_progress VALUES (?,?,?,?)", (task, d, i, time.strftime("%F %T")))
        if i % 50 == 0:
            print("[两融sz] 进度 %d/%d (%s)" % (i, len(todo), d))
    print("[两融sz] 完成 %d 个交易日" % len(todo))
    return True


def run_holder(ak, c):
    task = "holder_change"
    if c.execute("SELECT 1 FROM backfill_progress WHERE task=? AND last_key=?", (task, "done")).fetchone():
        print("[增减持] 已回填过, 跳过")
        return True
    for exchange, fn in (("sh", ak.stock_share_hold_change_sse), ("sz", ak.stock_share_hold_change_szse)):
        for attempt in range(3):
            try:
                df = fn(symbol="全部")
                rows = []
                for _, r in df.iterrows():
                    try:
                        rows.append((exchange, str(r.get("公司代码", "")).zfill(6), str(r.get("公司名称", "")),
                                     str(r.get("姓名", "")), str(r.get("职务", "")), str(r.get("股票种类", "")),
                                     str(r.get("货币种类", "")), float(r.get("本次变动前持股数", 0) or 0),
                                     float(r.get("变动数", 0) or 0), float(r.get("本次变动后持股数", 0) or 0),
                                     float(r.get("变动比例", 0) or 0), str(r.get("变动日期", "")), str(r.get("公告日期", "")),
                                     str(r.get("变动原因", ""))))
                    except (ValueError, TypeError):
                        continue
                c.executemany("INSERT OR REPLACE INTO holder_change VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                print("[增减持] %s 市写入 %d 行" % (exchange, len(rows)))
                break
            except Exception as e:
                print("[增减持] %s 市失败: %s" % (exchange, str(e)[:100]))
                time.sleep(30)
        else:
            print("[STOP] 增减持 %s 市 3 次失败" % exchange)
            return False
    c.execute("INSERT OR REPLACE INTO backfill_progress VALUES (?,?,?,?)", (task, "done", 0, time.strftime("%F %T")))
    return True


def main():
    import akshare as ak
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    sz_only = "--sz-only" in sys.argv
    c = conn()
    ensure_schema(c)
    tasks = ["margin_daily_sz", "holder_change"] if sz_only else ["margin_daily", "holder_change"]
    for task in tasks:
        if not c.execute("SELECT 1 FROM backfill_progress WHERE task=?", (task,)).fetchone():
            c.execute("INSERT OR REPLACE INTO backfill_progress VALUES (?,?,?,?)", (task, "", 0, ""))
    days = trade_days()
    print("交易日历 %d 天(%s~%s)" % (len(days), days[0], days[-1]))
    t0 = time.time()
    if sz_only:
        n = c.execute("SELECT COUNT(*) FROM margin_daily WHERE exchange='sz'").fetchone()[0]
        if n:
            print("[清垃圾] 删除 sz 既有行 %d (列名映射事故)" % n)
            c.execute("DELETE FROM margin_daily WHERE exchange='sz'")
        ok = run_margin(ak, c, days, limit, sz_only=True)
        n1 = c.execute("SELECT COUNT(*) FROM margin_daily WHERE exchange='sz'").fetchone()[0]
        print("[sz-only] 完成: sz 行数 %d | 耗时 %.0f 分钟" % (n1, (time.time() - t0) / 60))
        c.close()
        return 0 if ok else 3
    ok1 = run_margin(ak, c, days, limit)
    ok2 = run_holder(ak, c)
    n1 = c.execute("SELECT COUNT(*) FROM margin_daily").fetchone()[0]
    n2 = c.execute("SELECT COUNT(*) FROM holder_change").fetchone()[0]
    print("总表行数: margin_daily=%d holder_change=%d | 耗时 %.0f 分钟" % (n1, n2, (time.time() - t0) / 60))
    c.close()
    return 0 if (ok1 and ok2) else 3


if __name__ == "__main__":
    sys.exit(main())
