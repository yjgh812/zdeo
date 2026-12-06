# PREREG_QLIB_ARMS_STAGE2_20261118 — qlib 对照臂 stage-2 生产级协议逐模型调参（跑前冻结）

> **2026-11-18 主人「继续。……要一次性跑完」令确认协议并批准一次性长跑；授权链更新：草案经主人过目确认。**

- **授权链**：2026-11-18 主人「b」令批准大规模立项。翻案闭合：QLIB-ARMS-STAGE1 处置条款明文要求「翻案须新指纹+新前提（qlibAssistant 式全模型网格逐模型调参，属大规模立项）」——本立项=该条款的直接执行。
- **问题**：现役 MASTER/HIST 之外，qlib 精选模型在「valid 小网格选优 + 5-seed 集成」生产级协议下，能否在 2026 段产生 ≥ MASTER 5-seed 基线（日 RankIC +0.0390）的独立信号——为多模型融合臂提供候选。
- **研究层零接线零交易权**：本立项全程不碰 MASTER/HIST 现役链路，结果不产生任何买卖行为。

## 1. 新前提声明（翻案条款闭合，防"换个名字复活被否路线"）

| 维度 | stage-1（已证伪口径，禁复活） | stage-2 新前提 |
|---|---|---|
| 超参 | contrib 默认超参 + MSE + 单 seed | **valid(2025) 小网格选优**（调参面跑前冻结） |
| 集成 | 单 seed | **最优配置 5-seed 训练集成**（对齐 MASTER 生产形态） |
| 数据/宇宙/label/切分 | qlib_bin csi300 屠龙300宇宙 + Alpha158 + SPLITS 真源 | **完全同款，零漂移** |
| 闸门 | mean≥0.0390 且 t≥2（对 MASTER 基线） | **同款数值，不放宽** |
| trial_budget | stage-1 已耗 | **=1：本立项为 stage-1 翻案唯一窗口，FAIL 即终局归档** |

- **禁改判据**：闸门数值跑前冻结，跑后无论结果不得调整。
- **递进规则（跑前冻结）**：批次1 两臂全 FAIL → **不跑批次2/3**（期望值已被证明低，防失控烧卡）；批次1 任一臂 PASS → 才跑批次2。

## 2. 候选臂批次表（网格轴跑前冻结，其余参数=qlib 源码默认）

| 批次 | 臂 | 族 | 网格轴（其余参数=源码默认） | 构造器可控性 |
|---|---|---|---|---|
| 1 | TCTS | 树形循环注意力（qlib contrib） | hidden_size {256,128} × num_layers {3,2} = 4 格；dropout=0.1 固定 | ✅ 已验证（n_epochs/batch/early_stop/seed/GPU 全可控） |
| 1 | Localformer | 局部注意力 transformer 变体 | d_model {64,128} × dropout {0.0,0.1} = 4 格 | ✅ 标准 fit 接口；参数名组装时逐字核对 |
| 2 | IGMTF、GATs | 图网络族 | 组装批次2时冻结，同样 ≤4 格 | fit 标准接口，组装时复核 |
| 3 | ADARNN、KRNN、SFM | 特化 RNN 族 | 组装批次3时冻结，同样 ≤4 格 | fit 标准接口，组装时复核 |

- **签名不符结构化处置**：任何臂构造器/fit 签名与预期不符 → 该臂剔除并如实登记（把 Transformer 臂剔除从 stage-1 的"跑前意外"变成预注册内的结构化处置，不再是意外）。
- **黑名单核查**：候选均不在已否定路线（DBD-GRU/自研 LSTM 升级/Kronos/RL/树模型终审/rankloss 族/LSTM 日频单步信号均不涉）。Localformer 属 qlib 第三方 transformer 族实现，非「自研 LSTM 升级」族，边界判断如实登记。

## 3. 冻结协议

- **数据**：qlib_bin（`D:\workbuddyspace\qlib_data\qlib_bin`，qfq，calendar 至 2026-11-16）；Alpha158 特征；宇宙=qlib_bin `instruments/csi300.txt`（屠龙300宇宙）；label=Alpha158 默认 `Ref($close,-2)/Ref($close,-1)-1`（qfq 次日收益）。**与 stage-1 完全同款**。
- **切分（复用生产真源）**：`from tulong_dataset import SPLITS`——train 2017-01-01~2024-12-31 / valid 2025 / test 2026-01-01~2026-11-16。无任何漂移。
- **valid 选优规则（防 test 窥探）**：每格配置在 valid(2025) 窗算日频 RankIC mean（每交易日截面 Spearman，截面<5 只剔除），取最大者为最优配置；并列取网格序号小者。**test 窗不参与选优**。
- **5-seed 集成**：seeds = {42,43,44,45,46}，同一最优配置训练 5 次，推理取均值；5-seed 方差如实报告。
- **闸门（跑前冻结，跑后禁改）**：5-seed 均值预测在 test 窗日频 RankIC **mean ≥ 0.0390 且 t ≥ 2** = PASS；否则 FAIL。
- **副口径**：月末交易日截面 Fwd20 RankIC（复用 stage-1 probe 口径）。
- **双跑确定性**：最优配置 5-seed 训练+预测全流程重跑一次，规范化 md5 比对；不一致 = 如实登记「训练非确定」（合法收口态，同 stage-1 先例）。
- **基线锚**：不重训 MASTER。复用 9/29 归档预测重算口径（stage-1 同款）：日 RankIC +0.0390（n=161, t=2.49~3.36）。n 差异注记沿用 stage-1（基线窗 161 截面 vs 臂 198 截面，归档窗差异不影响量级结论）。
- **清洗**：learn_processors=[DropnaProcessor()]（stage-1 修复同款，数据清洗非判据变更）。

## 4. 时长预算（RTX 3070 8GB）

- 单臂 = 网格 4 格 × ~30min + 5-seed × ~30min ≈ **2.7~4.5h**
- 批次1（2 臂）≈ **5.5~9h GPU**，分 2-3 晚跑或一次长跑
- **预算上限：批次1 总时长 >12h 即中止归档**（防失控）；批次2/3 仅在批次1 触发递进规则后启动，各自 ≤8h。

## 5. 三段式计划

1. **草案确认**（本轮）：主人过目协议要点 → 确认后去 DRAFT 后缀、冻结指纹（md5 写入运行器）。
2. **m1 供数冒烟**：数据集构建复核（Alpha158 + SPLITS，与 stage-1 产物对账零漂移）。
3. **m2 跑批次1**：组装运行器 `analysis/qlib_arms_stage2_20261118.py`（指纹校验+网格循环+valid选优+5-seed+双跑）→ 跑 TCTS/Localformer → 出报告 `reports/QLIB_ARMS_STAGE2_20261118.md`（无论 PASS/FAIL 全归档）。
4. **m7 校验官放行**：B1-B6 逐条核对 → 证伪档案登记 `QLIB-ARMS-STAGE2` 条目 → SOP 回写。

## 6. 边界

- 研究层零接线零交易权；不碰 MASTER/HIST 现役链路；产物按 reports 白名单处置。
- 本草案为跑前冻结文本；冻结后运行器校验指纹（md5），不一致 exit 2。
