# Mimosa 完整深扫分诊注记（2026-10-11，欠账 12+ 次首次补跑）

> 扫描：deep / static-only，scanId `scan-2026-10-11T10-51-46.066Z-6247a721eb37`，封印 `sha256:05fd5457…be19544`。
> 产物目录：`~\.mimosa\security-scans\project-9356f8213c4d9143b8d326ea\scan-…-6247a721eb37\`（findings.json/report.md/seal.json/coverage.json）。
> **状态如实：run status = inconclusive**（部分分析阶段未完整覆盖，即每次 commit 钩子提示的 python_ast_unavailable），verdictEffect=none。**本注记不构成"项目安全"结论。**

## §一 总量与分布（2,321 条：HIGH 1,902 / MEDIUM 334 / LOW 85；业务逻辑候选 0）

| 顶层目录 | 条数 | 定性 |
|---|---|---|
| strategy_libs/*（panda_factor/QuantByQlib/finhack/aurumq-rl 等） | ~670+ | **第三方/厂商研究库**（含 panda_web 前端 JS bundle 单文件 132 条），非生产路径 |
| archive/ | 240 | 已归档孤儿研究脚本（exec 参数网格等历史模式），隔离存放 |
| qlib/、tmp/、reports/、portrait_agent/、attribution/、analysis/、stock_myhhub/、mcp_servers/ 等 | 其余 | 研究脚本/第三方/报告产物；高危种类=代码注入(exec)/SQL拼接/命令拼接/弱随机/SSRF——离线研究脚本典型形态 |

## §二 生产链命中（9 文件 19 条 HIGH，逐一对照威胁模型）

| 文件:行 | 类别 | 本地单机威胁模型下判定 |
|---|---|---|
| guarded_trade_executor.py:435/608/819、db_backup.py:113、health_check_daily.py:1072/1872/1874、naked_trade_audit.py:326、westock_outage_guard.py:65、westock_reconcile.py:201 | 路径穿越 | 输入源=本地 CLI 参数/配置文件，无外部用户 → 本地信任域内，接受 |
| daily_chain_update.py:936、health_check_daily.py:315/1024 | SQL 注入 | f-string SQL 但变量=本地白名单/枚举，无外部输入面 → 接受（与 §7 SQLite 白名单口径一致） |
| daily_chain_update.py:389、guarded_trade_executor.py:56/75、pre_trade_check_v2.py:654 | SSRF | 请求目标=固定本地/已知端点（westock 本地、vipdoc），无用户可控 URL → 接受 |
| daily_signal_production_v4.py:222 | 不安全反序列化 | 本地模型工件（torch/pickle）加载 → 信任域内；**唯一可选加固点**（如 torch.load 加 weights_only=True，属生产改动须主人批准，观察级呈请） |

## §三 结论与处置

1. **无对外攻击面命中**：项目威胁模型=本地单机、无 web 服务对外（panda_web 为厂商库自带 UI，从未部署对外）；19 条生产链 HIGH 全部为本地信任域内静态模式，无一处用户可控输入路径。
2. 处置：本注记落盘归档=欠账关闭；扫描产物含封印可复核查验。三项观察级遗留：①daily_signal_production_v4 反序列化加固（生产改动待批）；②Mimosa python_ast 覆盖缺口修复后**重跑完整扫描**再下终局结论；③strategy_libs 厂商库如未来对外部署须单独评估（当前无此计划）。
3. 边界：inconclusive 状态下静态扫描对动态行为/依赖链运行时风险盲区未知；本注记只覆盖静态证据边界（evidenceBoundary=static_only_no_runtime_execution）。
