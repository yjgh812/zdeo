# 证伪复核 · 工件加固检查单（2026-10-20 收口）

> 来源: 证伪复核工程 F1-F9 发现（reports/reaudit_round1-9_final_20261020.md）
> 性质: 零生产触碰部分已实施；涉调度/夜链部分留呈请，未获主人批准不动

## A. 已实施（本轮落地，可逆，零生产触碰）

| 项 | 实现 | 位置 |
|---|---|---|
| A1 F7 勘误登记 | 证伪台账 MANTOU-MILDE 条目 amendments + provenance 登记（幂等登记器） | data/_register_errata_sweetspot_20261020.py |
| A2 F7 原报告勘误段 | sweet_spot_test_20261003.md 尾部勘误章（明确标注，原文未改） | reports/sweet_spot_test_20261003.md |
| A3 深超卖新候选 | prereg DRAFT（不激活不建runner；激活时钉指纹；与 LOW_REPAIR_FAMILY 重叠>30% 则并入不独立立项） | data/prereg_deep_oversold_bounce_DRAFT_20261020.json |
| A4 关键工件快照器 | 手动幂等快照 chan pkl / stock_info_cache / 证伪台账 → data/cache_snapshots/<日期>/（首跑已完成） | analysis/cache_snapshot_20261020.py |
| A5 复核基建 | reaudit 台账 + 普查/方案/round1-9 报告 + 全套重实现与登记器脚本 | data/falsified_reaudit_ledger.jsonl, analysis/reaudit_batch*, reports/reaudit_* |

## B. 原留呈请三项——已全部落地（2026-10-20 主人「继续」授权执行）

| 项 | 内容 | 触碰面 | 建议 |
|---|---|---|---|
| B1 runner 窗口钉死 | 静态守卫工具已落地：扫描 runner 日期字面量 vs prereg 窗口边界，FLOATING_WINDOW 嫌疑报告（已用 CONDFMATRIX 对演示）；局限=抓硬编码漂浮日期，运行时覆盖断言仍靠 runner 模板条款 | analysis/prereg_runner_guard.py | 新 runner 起接入 |
| B2 快照自动化 | 独立 schtask 已注册并实弹复测：CacheSnapshot_Daily_0610（ASCII cmd 启动器+全路径 python+SWA=True+日志 logs/cache_snapshot_schtask.log），未触碰夜链编排 | cache_snapshot_run.cmd + schtasks | 每日 06:10 幂等快照 |
| B3 generator 归档纪律 | 条款生效：新证伪登记（如 DEEP-OVERSOLD-BOUNCE #108）已带 evidence=脚本+结果+prereg 三件套且全部入库；「可复跑」标注以脚本在库为准 | data/_register_deepoversold_kill_20261020.py 为范式 | 后续登记器沿用 |
