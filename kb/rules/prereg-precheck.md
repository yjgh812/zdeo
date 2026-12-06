# 预注册前置核查清单（prereg-precheck）

> 来源：2026-09-07 圆弧底 FM 正交化事故——ARCHIVE 判据与 9/2 verify PASS 冲突，根因=prereg 前只查了 reports 层未查 SOP 台账（真源优先级违反）。主人授权第三设计（混合 FM）后了结。本清单固化该教训，**每次写 prereg 前逐条过，任何一条命中即先停下对齐状态**。

## 四台账必查（写 prereg 之前）

| # | 查什么 | 在哪 | 查什么内容 |
|---|---|---|---|
| 1 | 运营裁决现状 | `DAILY_WORKFLOW_SOP.md`（grep 主题词） | 该候选/信号是否已有在途裁决（如 PASS_candidate、真窗验证点、处置限定） |
| 2 | 验证点台账 | `SELF_REVIEW_ACTIONS`（SOP 内引用）/ 相关 **.md 报告的"后续边界"节** | 是否已登记到期复核点（如 11/20 圆弧底三件套） |
| 3 | 证伪档案 | `data/falsified_rules.json`（grep 主题词） | 同主题/同族是否已有判定（含"同族判定"引用，如"反转暴露载体"家族） |
| 4 | 试验台账 | `data/wfa_trials.jsonl`（grep fingerprint/trial 名） | 是否已有同指纹历史试验与结论 |

## 三条纪律

1. **reports/ 不是候选状态真源**：报告只反映"当时那轮"的结论，候选的**当前状态**以 SOP 台账 + falsified_rules + wfa_trials 为准。报告里"疑共线/待复验"字样 ≠ 候选还停在待复验（可能已被后续批次推进）。
2. **在途 PASS_candidate 不可被新实验归档**：新证据若与在途裁决冲突（如控制变量口径不同），新实验降格为"方法敏感冲突证据登记"，是否改判由主人裁决；禁止据单轮新实验封路（9/5 纠正令"测后不越权封路"）。
3. **控制变量口径必须写进 prereg**：正交化/对照类实验须明写对照组构造与控制变量清单（如"同深跌匹配 vs rev5 线性"是不同命题），并在 prereg 里与既有同主题实验逐一对照口径差异。

## 工具

- 防前视静态审计：`data/_audit_lookahead_sweep_20260907.py`（core/extra，见 lookahead-review-checklist §7）
- 静默吞错审计：`data/_audit_silent_except_20260907.py`（ast ExceptHandler 分级；已知局限=无法静态识别 `%` 格式化错误消息与 dict 结构化标注以外的模式，命中须人工定性，SILENT_RETURN 探针/结构化 fail-open 标注为合法模式）
