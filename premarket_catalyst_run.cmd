@echo off
rem 2026-12-05: premarket catalyst scan schtasks runner (ASCII only, cmd.exe parses by GBK)
rem Scans overnight news for mainline themes, writes data\premarket_catalyst_latest.json
cd /d D:\zcodesj
set PYTHONUTF8=1
call D:\zcodesj\py_run.cmd analysis\premarket_catalyst_schtask.py >> data\premarket_catalyst_run.log 2>&1
