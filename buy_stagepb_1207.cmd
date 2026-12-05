@echo off
rem StagePb v1 method validation buy batch (owner order 2026-12-05). ASCII only.
rem Three picks = dual-system consensus (zone pool C-pullback AND stage_pb_v1 8-layer filter).
rem Emotion gate (R37) NOT bypassed: re-judges with live Monday data; weak day = no new buys.
set PYTHONUTF8=1
"C:\Program Files\Python313\python.exe" -u "D:\zcodesj\buy_stagepb_1207.py" >> "D:\zcodesj\data\stagepb_buy_batch.log" 2>&1
echo done >> "D:\zcodesj\data\stagepb_buy_batch.log"
