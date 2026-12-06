# 2026-09-23 垃圾审计归档

来源报告：D:\zcodesj\reports\garbage_audit_20260923.md（T1 分级清理）

## panel_v4_full.pkl（4.97GB）
v4 线已被 v5/v6 取代。引用方（如需跑以下脚本，先把它移回 portrait_agent/cache/）：
- portrait_agent/data_enrich_v5.py（v4→v5 构建脚本）
- portrait_agent/v6_research/fast_backtest_v4.py
- portrait_agent/v6_research/retrain_v4_full.py

## ag_panel_v2.parquet（585MB）
仅两个一次性脚本引用：
- alphalens_factor_diagnosis.py
- ag_second_gate_20260816.py

归档日期：2026-09-23。恢复方式：mv 回原路径即可。
