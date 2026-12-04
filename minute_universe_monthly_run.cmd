@echo off
rem Monthly minute-universe refresh launcher (pure ASCII only - cmd.exe parses by GBK).
rem Fires 04:00 on day 1 monthly. Idempotent; toast+notifications.log on failure only.
cd /d D:\zcodesj
call D:\zcodesj\py_run.cmd minute_universe_refresh.py --execute --backfill-added >> D:\zcodesj\reports\minute_universe_monthly.log 2>&1
