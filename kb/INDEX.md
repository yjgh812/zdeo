# 屠龙知识库索引（MOC）

> **创建**：2026-08-23 | **维护**：每次新增知识文件后更新本索引
> **用途**：知识库入口，按主题导航到所有知识文件
> **检索**：`python kb/search.py "关键词"` 全文检索

---

## 1. 规则库（rules/）

长期维护的规则标准，是系统行为的权威定义。

| 文件 | 描述 | 状态 |
|------|------|------|
| [terminology.md](rules/terminology.md) | 量化术语标准（合并自 6 个历史文件，单一真源） | ✅ 完成 |
| [trading-rules.md](rules/trading-rules.md) | 买卖规则（入场/出场/止损/止盈） | ✅ 完成 |
| [risk-rules.md](rules/risk-rules.md) | 风控规则（仓位/回撤/集中度/>30 元禁买） | ✅ 合并到 trading-rules |
| [gate-system.md](rules/gate-system.md) | 闸门体系（R1-R18 闸门层 + C1-C9 卖出层） | ✅ 完成 |
| [anti-hallucination.md](rules/anti-hallucination.md) | 反臆想五层体系 | ✅ 完成 |
| [wfa-boundary-rules.md](rules/wfa-boundary-rules.md) | WFA 验证门禁边界规则（B1-B6 禁止 / A1-A5 允许 / 一票制） | ✅ 完成（载体 tulong_wfa_gate.py） |
| [data-field-semantics.md](rules/data-field-semantics.md) | 数据底座字段语义与使用纪律（volume 多期口径混合/change_pct 陷阱/三库角色/污染防护现状） | ✅ 完成 |
| [db-access-discipline.md](rules/db-access-discipline.md) | 数据库接入纪律（路径真源=禁自造候选链/外部调用超时上界/副本测试禁 journal_mode=OFF+ROLLBACK） | ✅ 完成（2026-08-31 三实证坑沉淀） |

### 宪法真源（不在 kb/，指向根目录）
- [AGENTS.md](../AGENTS.md) — 屠龙宪法（18 章 + 6 适配块）
- [PROJECT_BOUNDARY.md](../PROJECT_BOUNDARY.md) — 项目边界（做什么/不做什么/已否定路线）
- [CONSTITUTION_SELF_CHECK.md](../CONSTITUTION_SELF_CHECK.md) — 宪法执行自检（A1-A6/B1-B6）
- [DAILY_WORKFLOW_SOP.md](../DAILY_WORKFLOW_SOP.md) — 运营 SOP
- [TULONG_ANTI_HALLUCINATION_FRAMEWORK.md](../TULONG_ANTI_HALLUCINATION_FRAMEWORK.md) — 反臆想总纲

---

## 2. 范式库（patterns/）

案例沉淀，涨停范式 + 风险标签 + 归因案例。

| 文件 | 描述 | 状态 |
|------|------|------|
| [limit-up-patterns.md](patterns/limit-up-patterns.md) | 涨停范式库（封单/开板/连板特征标签） | ✅ 完成 |
| [risk-flags.md](patterns/risk-flags.md) | 大跌风险库（断头铡刀/高位放量等验证信号） | ✅ 完成 |
| [attribution-cases.md](patterns/attribution-cases.md) | 盈亏归因案例库 | ✅ 完成 |
| [event-driven.md](patterns/event-driven.md) | 事件驱动框架（业绩预告/解禁/分红 CAR） | ✅ 桥接完成 |
| [limit-board-ecology.md](patterns/limit-board-ecology.md) | 涨停板生态学（封单量/开板次数/连板高度分布） | ✅ 桥接完成 |

### 已有实证（在 reports/）
- [涨停特征验证](../reports/verify_report_limitup_features_20260818.md) — 封单成交比 3~10x 次日高开≥6%
- [下跌特征验证](../reports/verify_report_downdrop_features_20260818.md) — 炸板次日-0.45%/断头铡刀-0.39%

---

## 3. 策略库（strategies/）

策略档案 + 回测归档 + 优化记录。

| 文件 | 描述 | 状态 |
|------|------|------|
| [bp-ep.md](strategies/bp-ep.md) | bp_ep 策略档案（60% 生产仓位） | ✅ 完成 |
| [master-hist.md](strategies/master-hist.md) | MASTER/HIST 模型档案（qlib Alpha158/360） | ✅ 完成 |
| [backtest-archive.md](strategies/backtest-archive.md) | 已判死策略归档（禁复活清单） | ✅ 完成 |
| [optimization-log.md](strategies/optimization-log.md) | 优化方案记录 | ✅ 完成 |
| [wfa-gate-results.md](strategies/wfa-gate-results.md) | WFA 门禁验证结果总览（bp_ep PASS/ep PASS/bp WARN/droe_roa FAIL + 口径对账） | ✅ 完成 |

### 已有报告（在 reports/）
- [全域回测终版 V5](../reports/TULONG_BACKTEST_ROUND7_FINAL_20260823.md) — bp_ep +281.2%
- [多模型回测](../reports/TULONG_MULTI_MODEL_BACKTEST_2016_2026.md)

---

## 4. 市场知识库（market/）

板块档案 + 宏观政策 + 个股基本面。

| 文件 | 描述 | 状态 |
|------|------|------|
| [hog-cycle.md](market/hog-cycle.md) | 猪周期底部判定（能繁母猪/猪粮比/自繁自养利润） | ✅ 完成 |
| [macro-transmission.md](market/macro-transmission.md) | 宏观政策传导路径（社融领先 6-9 月） | ✅ 完成 |
| [sector-rotation.md](market/sector-rotation.md) | 申万行业轮动量化判定 | ✅ 完成 |
| [agri-policy-cycle.md](market/agri-policy-cycle.md) | 农业政策周期与种业振兴 | ✅ 桥接完成 |
| [flow-multi-source.md](market/flow-multi-source.md) | 资金流多口径对比（东财 vs 同花顺）+ 筹码/机构建仓 | ✅ 完成 |
| [institutional-detection.md](market/institutional-detection.md) | 筹码分布/机构建仓判别 | ✅ 桥接完成 |

---

## 5. 学习沉淀（learning/）

全网学习成果，已验证的知识。

| 文件 | 描述 | 来源 |
|------|------|------|
| [quantitative-gaps.md](learning/quantitative-gaps.md) | 9 项量化缺口补齐（猪周期/连板/资金流等） | [报告](../reports/QUANT_KNOWLEDGE_GAPS_LEARNING_20260823.md) |
| [price-action.md](learning/price-action.md) | 价格行为学（支撑阻力/动量/数据窥探批评） | [报告](../reports/PRICE_ACTION_DEEP_LEARNING_20260823.md) |
| [smc-learning.md](learning/smc-learning.md) | SMC 聪明钱（资金流因子 vs ICT 流派辨析） | [报告](../reports/SMC_LEARNING_20260823.md) |
| [knowledge-base-guide.md](learning/knowledge-base-guide.md) | 知识库建设方法论（Zettelkasten/PARA/RAG） | ✅ 完成 |
| [walk-forward-validation.md](learning/walk-forward-validation.md) | WFV/滚动向前验证完整知识体系（六模块+代码工程+诊断实操） | [报告](../reports/WALK_FORWARD_LEARNING_20260825.md) |
| [kell-methodology.md](learning/kell-methodology.md) | Kell 941%冠军方法论与屠龙映射（重入/退出锚/追高三缺环，K1-K4） | [计划书](../reports/KELL_METHOD_UPGRADE_PLAN_20260828.md) |
| [guandongsheng-ai-quant-books.md](learning/guandongsheng-ai-quant-books.md) | 关东升 AI 量化书系评估（零接入；外部内容可信度五维过滤器） | [报告](../reports/AI_QUANT_BOOKS_DEEP_LEARNING_20260830.md) |
| [huatai-ai100-evolution-map.md](learning/huatai-ai100-evolution-map.md) | 华泰 AI 量化百篇演进地图 + 国盛量价指纹 WPE 勘误（零接入；卖方自家跟踪自证样本外衰减；Kronos 互证） | [报告](../reports/EXTERNAL_FRONTIER_REVIEW_HUATAI_CHIP_WPE_LLMROUTER_20260905.md) |
| [timeseries-full-test-map.md](learning/timeseries-full-test-map.md) | 时间序列知识体系全量实测图谱（四轮 50+ 实验臂；陷阱三件套闭环/归一化真红线=分位数型/A股无任何期限动量/利好披露=卖出事件/层间不传导元规律） | [报告](../reports/TIMESERIES_CURRICULUM_FULL_TEST_20260905.md) |

---

## 6. 运营记忆（operations/）

自省报告 + 违规日志 + cron SOP。

| 文件 | 描述 | 状态 |
|------|------|------|
| [self-reviews.md](operations/self-reviews.md) | 自省报告索引（8/13→8/23 演进） | ✅ 完成 |
| [violation-log.md](operations/violation-log.md) | Agent 违规日志 | ✅ 索引完成 |
| [cron-sop.md](operations/cron-sop.md) | cron 运营 SOP（16 条 cron 清单） | ✅ 完成 |

### 已有报告（在 reports/）
- [全维度自省](../reports/FULL_DIMENSION_SELF_REVIEW_20260823.md) — E24-E30 + S7-S12 优化
- [模拟盘复盘 V2](../reports/PAPER_REVIEW_20260823_V2.md) — 27 笔卖出回头看

---

## 知识覆盖范围（8/24 更新）

| 数据源 | 文件数 | 说明 |
|--------|--------|------|
| memory/ | 263+ | 跨会话记忆全文 |
| reports/ | 260 | 全部报告 |
| kb/ | 29 | 知识库自身 |
| 根目录宪法 | 21 | AGENTS/BOUNDARY/SOP 等 |
| attribution/ | 18 | 归因库 |
| trade_plans/ | 12 | 交易计划 |
| **自研 skill** | **55** | 战法方法论（dragon/a-share 等 SKILL.md） |
| 其他 | 16 | references/reviews/tulong_review |
| **合计** | **674** | 5700 个向量块 |

**已排除**：node_modules/strategy_libs/qlib/tickflow 等第三方噪音 + 外部安装 skill（__skillhub 后缀）。

---

## 检索指南

### 三种检索方式（按场景选择）
```bash
# 1. 全文检索（快速精确匹配，零依赖）
python kb/search.py "止损规则"              # 搜索 kb/ 内
python kb/search.py "涨停" --scope patterns  # 限定范式库
python kb/search.py "bp_ep" --detail         # 显示匹配行
python kb/search.py "筹码" --no-kb            # 搜索全项目（含 reports/）

# 2. AI 语义检索（rg 召回 + LLM 摘要，日常主力）
python kb/ai_search.py "止损规则是什么"      # 自然语言提问
python kb/ai_search.py "涨停次日规律" --scope patterns --top-k 10

# 3. 向量语义检索（bge + LanceDB，解决关键词不匹配）
python kb/semantic_search.py "止损规则是什么" --top-k 5
python kb/semantic_search.py "qfq前复权" --detail
```

### 工程化工具
```bash
python kb/kb_ingest.py --dry-run           # 预览增量更新
python kb/kb_ingest.py --since 20260824     # 增量入库
python kb/kb_ingest.py --log-only           # 建立 hash 基线
python kb/kb_stale_check.py                # 过时检测
python kb/kb_conflict_scan.py              # 冲突检测
python kb/kb_quality_check.py              # 健康检查（覆盖率/冗余/新鲜度/索引）
python kb/kb_mcp_server.py --test "问题"    # MCP 测试（4 tool）
python kb/semantic_rerank.py "问题"         # 向量 + Reranker 精排
python kb/eval.py --top-k 5                # Phase 1.5 评估
python kb/eval_semantic.py --top-k 5       # Phase 2 向量评估（含内容命中率）
python kb/eval_hybrid.py --top-k 5         # 混合检索评估
```

### 索引维护
```bash
python kb/index_builder.py                 # 全量重建（幂等，先 drop 再 create）
python kb/index_builder.py --rebuild       # 强制重建
```

### 按主题导航
- 交易规则 → `rules/`
- 历史案例 → `patterns/`
- 策略档案 → `strategies/`
- 市场知识 → `market/`
- 学习沉淀 → `learning/`
- 运营记录 → `operations/`

### 宪法真源
权威真源不在 kb/，在根目录：AGENTS.md / PROJECT_BOUNDARY.md / CONSTITUTION_SELF_CHECK.md。
kb/ 是知识沉淀层，不替代宪法文件。

---

*本索引是知识库入口。新增知识文件后更新此索引。*
