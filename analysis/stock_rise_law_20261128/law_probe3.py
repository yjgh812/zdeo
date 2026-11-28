# -*- coding: utf-8 -*-
"""只读摸底三 (2026-11-28): 大库里还没用过的因子/事件表的日期覆盖 (给下一轮列候选维度用). 只读, 只打印; 每条查询设 15 秒上限."""
import sqlite3, time
DBS = {"dq": r"D:\workbuddyspace\factor_engine\data\dragon_quant.db", "meta": r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db",
       "min": r"D:\workbuddyspace\factor_engine\data\tulong_phase1_minute.db"}
TABLES = [("dq", "long_term_reversal", "trade_date"), ("dq", "residual_momentum", "trade_date"), ("dq", "sue_oaccrual", "trade_date"), ("dq", "factor_ami_beta", "date"),
          ("dq", "mv_daily_smart_money", "date"), ("dq", "mv_daily_top_momentum", "date"), ("dq", "stock_factors", "date"), ("dq", "regime_features_daily", "date"),
          ("dq", "buy_tracker", "buy_date"), ("dq", "sell_tracker", "sell_date"), ("dq", "trades", "buy_date"), ("dq", "factor_horizontal_breakout", "date"),
          ("dq", "stock_financial", "report_date"), ("dq", "finance_daily", "report_date"), ("dq", "northbound_flow", "date"),
          ("meta", "smart_money_factors", "date"), ("meta", "daily_market_stats", "date"), ("meta", "stock_minute_5", "date"), ("meta", "stock_minute_1", "date"),
          ("min", "stock_minute", "date")]
cons = {}
def conn(k):
    if k not in cons:
        cons[k] = sqlite3.connect("file:%s?mode=ro" % DBS[k], uri=True, timeout=5)
    return cons[k]
for k, t, dc in TABLES:
    try:
        c = conn(k); t0 = time.time(); c.set_progress_handler(lambda: 1 if time.time() - t0 > 15 else 0, 100000)
        try:
            idx = [r[1] for r in c.execute('pragma index_list("%s")' % t)]
            mn = c.execute('select min("%s") from "%s"' % (dc, t)).fetchone()[0]
            mx = c.execute('select max("%s") from "%s"' % (dc, t)).fetchone()[0]
            n = c.execute('select count(*) from "%s"' % t).fetchone()[0]
            print(f"{k}:{t:28s} {dc}={str(mn)[:19]} ~ {str(mx)[:19]}  rows={n:,}  索引={idx}  ({time.time() - t0:.1f}s)")
        except sqlite3.OperationalError as e:
            print(f"{k}:{t:28s} 超时或失败 ({time.time() - t0:.1f}s): {str(e)[:60]}  索引={idx}")
    except Exception as e:
        print(f"{k}:{t:28s} 打开失败: {str(e)[:80]}")
for c in cons.values(): c.close()
print("EXIT=0")
