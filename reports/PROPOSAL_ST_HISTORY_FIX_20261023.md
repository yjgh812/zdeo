# ST 历史时点数据合同立项提案（三段式材料，待主人批准）

> 日期：2026-10-23 | 提案人：ZCode 会话（审计流九段）| 状态：**已批准执行中**（PD-049）
> 证据链：`reports/AUDIT_EXTERNAL_TDX_PIPELINE_20261023.md` §六-§十（发现 A 实锤 + 供应源端到端验证）
> 性质：数据合同变更（宪法 §12 必走三段式）+ 闸门消费面改造
>
> **⚠️ 来源变更注记（2026-10-23 主人令「没有 ftshare API Key，找替代」）**：m1 源由 ftshare
> **替代定案 = baostock `query_history_k_data_plus` 的 `isST` 披露字段**（日频面板，非价格启发式；
> baostock 为 PROJECT_BOUNDARY L89 在册取数适配层，零 Key）。验证锚=三源互证：sh.600079 isST
> 于 20251216 翻转 0→1，与 ftshare 区间 start_date、本地原始日线 ±5% 板签名切换日逐日一致。
> 下文 §二 采集/§六 前置中涉及 ftshare/Key 的条目据此作废，以本注记为准；m1 面板
> （`data/st_history.db st_daily`，5475 票 × 20160101 起）后台构建中。
>
> **⚠️ 来源层级补充（2026-10-23 主人问「每天更新数据是否能用到」→ 能，且早已在用）**：
> 现有管线 `baostock_daily_update.py`（schtasks TulongBaostockDaily2040 每日 20:40）的
> `baostock_daily.db daily` 表**默认字段即含 isST**（baostock_client.py:159），已覆盖
> **2015-01-05~2026-10-22、581 万行、4,862 票、671 票曾 ST**，锚点四源验证通过。据此：
> **日常增量零新管线**（20:40 任务天然维护）；m4 数据源层级 = 主源 `baostock_daily.db`
> （自动日更）∪ 补源 `st_history.db`（m1 面板：约 600 只退市股覆盖 + 2015-2020 年度
> 深度补齐——baostock_daily 该段回填稀疏）。审计盲区如实记录：§七 供应探针只查了
> dragon 系列表，漏查了现成的 baostock_daily.db。

---

## 一、提请事项（一段话）

建立 **ST 历史时点区间表**（外部单源 ftshare `ft_v1_stock_st_history`，供应源已双源验证），消除枢纽1/枢纽2 共 13+9 个消费面的「当前快照 ST 套历史窗」前视，并对受影响的 PASS/观察类裁决按同协议新指纹复核。

## 二、m1 供数设计（数据合同）

- **新库**：`data/st_history.db`（独立库，主库 dragon_quant*.db 零改动）
- **表契约** `st_intervals`：
  `symbol TEXT, st_type TEXT, st_name TEXT, start_date INT, publish_date INT, end_date INT NULL, delist_end INT, reason TEXT, source TEXT DEFAULT 'ftshare', fetched_at TEXT`
  PK=(symbol, start_date)；写入一律 UPSERT 幂等
- **双 PIT 口径字段预钉**（消费方按用途选，禁混用）：
  - `publish_date`（公告日）→ 信号/选股可用性口径：**公告日次一交易日**起该票按 ST 处理（与项目 factor_pit 纪律同构）
  - `start_date`（实施日）→ 涨跌幅板限/交易规则口径：实施日起按 ST 板限处理
- **采集**：一次性全市场（约 5400 票 × 1 次，**须 API Key**，串行+限速）→ 增量=每日对 `stock_info` 快照 ST 并集（约 340 票）增量拉取，挂夜链或 schtasks（新增任务须主人批 + 纯 ASCII cmd 启动器纪律）
- **验收 T-S1**：抽样 20 票，区间实施日与本地日线 ±5% 板签名切换日逐票对齐（方法=§十 600079 同款）；对齐率 100% 才入合同

## 三、m4 消费面改造设计（两枢纽，接口兼容）

- **枢纽1** `factor_combo_walkforward.load_st_codes()` → 新增 `st_codes_at(date)`：无参调用保持今日快照语义（生产/单截面消费者零改动），带 `date` 即按区间表判时点归属
- 13 消费者逐一改传 `date`（12 个历史窗应用；`bp_ep_pit_shadow` 清白不动）
- **枢纽2** `classical_pattern_prescreen.load_universe()` → `load_universe(date=None)` 同构（当前名称快照语义保持默认）
- **验收 T-S2**：改造后 `tulong_wfa_gate.py --combo bp_ep` 冒烟跑通 + 13+9 消费者 grep 清单归零 + py_compile/契约测试全绿

## 四、复核判据预钉（跑前冻结）

- **只复核 PASS/观察类**：圆弧底无条件 PASS_candidate（含 11-20 复核点）、chip_manual_3gate、lhb_inst_stock_wfa、skill_rules_prescreen 观察层、枢纽1 walkforward 族历史 PASS 读数；**FAIL 类一律不重跑**（a fortiori 有效）
- 复核 = 原协议判据不变、仅宇宙口径修正；按 wfa 一票制，**「ST 历史源落地」构成新前提 → 新指纹**（非违禁重跑）
- 预期方向：数字下修（剔除利好偏差）；若复核后 PASS 判据不再满足 → 按原协议归档处置
- trial_budget：每裁决复核 1 次，耗尽即闭

## 五、边界与不做什么

1. 不动生产当日宇宙（快照在决策时点有效，合法无前视）
2. 不复活任何已证伪策略（重跑仅限上列 PASS/观察类，新指纹）
3. 不改主库合同、不动 hsj/qfq 真源
4. 匿名配额不做批量拉取（500/日共享额度，全市场必须 Key）

## 六、主人侧前置（两项）

1. **ftai.chat 注册并获取 API Key**（我无法代办），配置 `FTSHARE_API_KEY` 后告知
2. 本提案批准（回复「批准」或「继续」即视同按本提案执行三段式）

## 七、执行顺序（批准后）

m1 建库+全市场拉取+T-S1 验收 → m4 两枢纽改造+T-S2 验收 → m7 校验官 B1-B6 → 复核批（四判据预钉自动执行）→ 台账/报告回写。预计：m1 半天、m4 半天、复核批按算力另计。
