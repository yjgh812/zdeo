# 屠龙 A 股量化交易系统 · GitHub 异地备份镜像

> 本仓库 = 本地真源 D:\zcodesj（git 仓库）的已提交快照镜像，仅作异地备份。真源永远在本地；GitHub 只读镜像、禁止回写。

## 当前基线（2026-12-06）
- 本地 HEAD = e97f8d04 台账四百九十三+四百九十四（七条标准对照收口+第十七批材料核验）
- 快照 = git archive 全量覆盖导出：16,333 文件 / 777MB（13 大件已排除）

## 排除清单（13 个 >20MB 数据大件，本地自备份）
每次快照前重新核对大件清单：git ls-tree -r -l HEAD | sort -rn | head -16
- analysis/ggcg_raw_akshare_20261020.csv
- data/ggcg_stage_full.csv
- data/portrait_scores_history.jsonl
- data/swing_10y_daily_events_20261029.jsonl
- data/swing_10y_m60_events_20261029.jsonl
- data/swing_labels.db
- data/swing_m60_fullsurvey2_20261029.jsonl
- data/swing_model_dataset_20261029.npz
- data/swing_model_live_scores_20261029.npy
- data/yjyg_stage_2016_2026.csv
- reports/x1_industry_relative_events_20261003.csv
- reports/x1_predictive_check_events_20261003.csv
- reports/zone_engine_events_20261003.csv

## 同步方式
本地收口后：archive 导出覆盖镜像目录 -> commit -> push（ServerAliveInterval=15 保活；SSH 真实 IP 已钉死 ~/.ssh/config）。
