# 屠龙 A 股量化交易系统 · GitHub 异地备份镜像

> 本仓库 = 本地真源 D:\zcodesj（git 仓库）的已提交快照镜像，仅作异地备份。真源永远在本地；GitHub 只读镜像、禁止回写。

## 当前基线（2026-12-06）
- 本地 HEAD = 41189f5a 台账五百零九（CRLF事故闭环+tr净化流程）
- 快照 = git archive 全量覆盖导出：**15,613 文件** / 777MB（13 大件已排除）
- **口径注（2026-12-06 修正）**：文件数以 `git ls-files` 为准（=主仓跟踪数 15,626 − 13 大件）；2026-12-06 前两次同步的 16,333/16,334 为含 .git 的错误口径，且此前 `git add -A` 被主仓带来的 .gitignore 拦截 532 个正式跟踪文件（reports/tmp/data 产物），本次 `git add -A -f` 强制对齐补齐。**后续同步一律 `git add -A -f`。**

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
本地收口后：archive 导出覆盖镜像目录（保留 .git 与本 README）-> **`tr -d '\r' < /d/zcodesj/data/_mirror_excludes_20261206.txt | xargs rm -f` 删大件（清单工作树为 CRLF——autocrlf 检出转换，直接 xargs 会把 \r 并入路径致 rm 静默跳过 12 条，引发 2026-12-06 大件残留+GitHub 100MB 拒收事故；另勿手打列表——同日曾手打幽灵路径零损失但暴露风险）** -> `git add -A -f` -> 对齐验证 `git ls-files` 数 = 主仓 `ls-tree -r HEAD` 数 − 13 -> commit -> push（ServerAliveInterval=15 保活；SSH 真实 IP 已钉死 ~/.ssh/config）。
