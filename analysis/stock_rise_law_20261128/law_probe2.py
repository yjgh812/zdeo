# -*- coding: utf-8 -*-
"""只读摸底二 (2026-11-28): 本轮候选新维度的数据可用性 —— 商誉 / 业绩增速 / baostock 换手与估值 / 龙虎榜席位 / 模拟盘买入单来源. 只读, 只打印."""
import sqlite3, os, glob
import pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 60)
FUND = r"D:\workbuddyspace\databases\fundamental_data.db"; BSD = r"D:\workbuddyspace\data\baostock\baostock_daily.db"; BSF = r"D:\workbuddyspace\data\baostock\baostock_finance.db"
EVT = r"D:\zcodesj\event_calendar.db"
def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p, uri=True)
print("==== 1. 商誉 goodwill_stock_hist")
c = ro(EVT)
g = pd.read_sql("select * from goodwill_stock_hist limit 5", c); print(g.to_string())
g = pd.read_sql("select substr(report_date,1,4) y, count(*) n, count(distinct code) codes, sum(gw_to_net_assets is not null) has_ratio, min(notice_date) mn, max(notice_date) mx, min(pit_avail_date) pmn, max(pit_avail_date) pmx from goodwill_stock_hist group by 1 order by 1", c); print(g.to_string(index=False))
g = pd.read_sql("select substr(report_date,5,4) md, count(*) n from goodwill_stock_hist group by 1 order by 1", c); print(g.to_string(index=False))
g = pd.read_sql("select gw_to_net_assets, goodwill_scale, net_profit_scale, trade_board from goodwill_stock_hist where report_date='20251231' order by gw_to_net_assets desc limit 5", c); print(g.to_string(index=False))
print("   notice_date 与 pit_avail_date 的关系 (抽样):"); print(pd.read_sql("select report_date, notice_date, pit_avail_date, count(*) n from goodwill_stock_hist where report_date>='20240101' group by 1,2,3 order by 1,2 limit 12", c).to_string(index=False))
c.close()
print("\n==== 2. 业绩增速 baostock finance_growth / finance_profit")
c = ro(BSF)
for t in ("finance_growth", "finance_profit"):
    x = pd.read_sql(f"select substr(pubDate,1,4) y, count(*) n, count(distinct code) codes from {t} group by 1 order by 1", c); print(t); print(x.to_string(index=False))
    x = pd.read_sql(f"select * from {t} order by pubDate desc limit 3", c); print(x.to_string(index=False))
    x = pd.read_sql(f"select * from {t} where code in (select code from {t} group by code having count(*)>=30 limit 1) order by pubDate limit 6", c); print(x.to_string(index=False))
c.close()
print("\n==== 3. baostock daily: turn / peTTM / pbMRQ 逐年覆盖")
c = ro(BSD)
x = pd.read_sql("select substr(date,1,4) y, count(*) n, sum(turn is not null and turn<>0) has_turn, sum(peTTM is not null) has_pe, sum(pbMRQ is not null and pbMRQ<>0) has_pb, sum(isST=1) st, count(distinct code) codes from daily where date>='2015-01-01' group by 1 order by 1", c)
x["turn%"] = (x.has_turn / x.n * 100).round(1); x["pe%"] = (x.has_pe / x.n * 100).round(1); x["pb%"] = (x.has_pb / x.n * 100).round(1); print(x.to_string(index=False))
print(pd.read_sql("select * from daily where code='sh.600000' and date>='2026-11-20'", c).to_string(index=False))
c.close()
print("\n==== 4. 龙虎榜席位明细 lhb_seat_detail")
c = ro(FUND)
x = pd.read_sql("select * from lhb_seat_detail where trade_date>='2026-11-20' limit 6", c); print(x.to_string())
x = pd.read_sql("select substr(trade_date,1,4) y, count(*) n, count(distinct trade_date||ts_code) events, count(distinct operate_dept_name) depts from lhb_seat_detail group by 1 order by 1", c); print(x.to_string(index=False))
x = pd.read_sql("select operate_dept_name, count(*) n, sum(net) net from lhb_seat_detail group by 1 order by 2 desc limit 15", c); print(x.to_string(index=False))
x = pd.read_sql("select explanation, count(*) n from lhb_seat_detail group by 1 order by 2 desc limit 12", c); print(x.to_string(index=False))
print(pd.read_sql("select * from lhb_seat_detail where ts_code='000001.SZ' and trade_date>='2024-01-01' order by trade_date, seat_rank limit 12", c).to_string())
c.close()
print("\n==== 5. 模拟盘买入单: 本地台账文件定位")
for pat in (r"D:\zcodesj\data\*ledger*", r"D:\zcodesj\data\*order*", r"D:\zcodesj\attribution\*.db", r"D:\zcodesj\trade_state\*"):
    for f in sorted(glob.glob(pat))[:40]:
        print("  ", f, os.path.getsize(f) if os.path.isfile(f) else "")
