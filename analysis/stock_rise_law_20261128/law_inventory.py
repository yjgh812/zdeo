# -*- coding: utf-8 -*-
"""只读摸底 (2026-11-28): 本地各数据库的表清单 + 行情/日期覆盖概况; 以及边界文档里与"止损/止盈/择时/风格/行业/事件"相关的历史记录定位. 只读, 只打印."""
import os, re, sqlite3, time, glob
t0 = time.time()
DBS = [r"D:\workbuddyspace\databases\fundamental_data.db", r"D:\workbuddyspace\factor_engine\data\dragon_quant.db", r"D:\workbuddyspace\data\baostock\baostock_daily.db",
       r"D:\workbuddyspace\data\baostock\baostock_finance.db", r"D:\workbuddyspace\databases\sw_industry.db", r"D:\zcodesj\event_calendar.db", r"D:\zcodesj\attribution.db",
       r"D:\zcodesj\erp_history.db", r"D:\zcodesj\gate_track.db", r"D:\zcodesj\pit_shadow_track.db", r"D:\zcodesj\tulong_production_paper.db", r"D:\zcodesj\factor_pit.db",
       r"D:\zcodesj\factor_alpha015.db", r"D:\zcodesj\factor_gpoa.db", r"D:\zcodesj\factor_idvol.db", r"D:\zcodesj\factor_pv.db",
       r"D:\workbuddyspace\factor_engine\data\dragon_quant_meta.db", r"D:\workbuddyspace\factor_engine\data\tulong_phase1_minute.db", r"D:\workbuddyspace\factor_engine\data\dragon_quant_delisted.db",
       r"D:\workbuddyspace\factor_engine\data\financials.db", r"D:\workbuddyspace\factor_engine\data\paper_trading.db", r"D:\workbuddyspace\factor_engine\data\tulong_minute_data.db"]
DATECOLS = ("trade_date", "date", "ann_date", "end_date", "cal_date", "list_date", "ts", "datetime", "day", "report_date", "pit_avail_date", "asof_date")
NOCOUNT = {"dragon_quant_meta.db", "tulong_phase1_minute.db", "dragon_quant.db"}      # 超大库只列表名与字段, 不数行数
def cols(ci, t):
    return [r[1] for r in ci.execute('pragma table_info("%s")' % t)]
for db in DBS:
    if not os.path.exists(db) or os.path.getsize(db) == 0:
        continue
    try:
        ci = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        tabs = [r[0] for r in ci.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]
        print(f"\n==== {db}  ({os.path.getsize(db) / 1e6:,.0f} MB, {len(tabs)} 张表)")
        for t in tabs:
            try:
                cs = cols(ci, t)
                if os.path.basename(db) in NOCOUNT:
                    print(f"  {t:38s} (未数行数) | {', '.join(cs[:16])}{' …' if len(cs) > 16 else ''}")
                    continue
                dc = next((c for c in DATECOLS if c in cs), None)
                info = ""
                if dc is not None:
                    r = ci.execute('select count(*), min("%s"), max("%s") from "%s"' % (dc, dc, t)).fetchone()
                    info = f"rows={r[0]:,} {dc}: {str(r[1])[:10]}~{str(r[2])[:10]}"
                else:
                    r = ci.execute('select count(*) from "%s"' % t).fetchone(); info = f"rows={r[0]:,}"
                print(f"  {t:38s} {info}  | {', '.join(cs[:14])}{' …' if len(cs) > 14 else ''}")
            except Exception as e:
                print(f"  {t:38s} (读取失败: {str(e)[:60]})")
        ci.close()
    except Exception as e:
        print(f"\n==== {db}: 打开失败 {str(e)[:80]}")
print(f"\n[{time.time() - t0:.0f}s] 清单完成")
