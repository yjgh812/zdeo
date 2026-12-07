@echo off
rem Daily attribution pipeline runner (owner order 2026-11-06).
rem Runs after the 22:00 chain so qfq data is fresh. ASCII only.
rem Output: log + data\daily_attribution_YYYYMMDD.json + theme_catalyst_attribution_YYYYMMDD.json/md
set PYTHONUTF8=1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\log_rotate.py" "D:\zcodesj\data\daily_attribution_run.log" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\analysis\daily_attribution_pipeline.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
rem 2026-12-05: daily full name refresh (stale-rename root fix, SOP 364 bu-17)
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\analysis\name_full_refresh_daily.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
rem 2026-12-05: theme catalyst attribution (theme label to news evidence chain, zero trade rights)
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\analysis\theme_catalyst_attribution_daily.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
rem 2026-12-05: same-root candidate screener (lateral extrapolation, zero trade rights)
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\analysis\same_root_screener.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\dip_scan_20261106.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\nextday_buy_list.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\shadow_track_20261109.py" --update >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\experiment_scorecard.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
rem 2026-12-05: holdings stage sentinel (MA250 stage watch, read-only, zero trade rights)
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\stage_holdings_daily.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
rem 2026-12-08: six-stage phase daily snapshot (market distribution + holdings + watchlist labels, read-only, zero trade rights)
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\analysis\six_stage_daily_snapshot.py" >> "D:\zcodesj\data\daily_attribution_run.log" 2>&1
