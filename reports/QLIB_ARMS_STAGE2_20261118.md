# QLIB_ARMS_STAGE2_20261118 — qlib 对照臂 stage-2 收口报告

- **预注册**：[PREREG_QLIB_ARMS_STAGE2_20261118.md](PREREG_QLIB_ARMS_STAGE2_20261118.md)（指纹 `24bf9c631be3cf4ef7c0e7478ff7d912`，跑前冻结）
- **授权链**：2026-11-18 主人「b」令批准大规模立项 +「继续, 一次性跑完」令确认协议与长跑方式
- **运行器**：`analysis/qlib_arms_stage2_20261118.py`（冒烟实证 TCTS 臂剔除 → Localformer 单臂一次性长跑）
- **结果 jsonl**：`analysis/qlib_arms_stage2_20261118.jsonl`（arm_drop/grid×4/select/fiveseed×2/double/final 全链记录）
- **判定**：**FAIL** — Localformer 生产级协议下未达标，批次1 递进规则触发 → 批次2/3 不跑，**stage-2 立项终局归档**

## 1. TCTS 臂剔除登记（预注册§2 结构化处置条款执行）

冒烟第一单元即崩：qlib TCTS 实现 `np.squeeze(y_train.values)` 将 Alpha158 单列 label 压成 1D → `train_epoch` 内 `label.transpose(0,1)` IndexError（冒烟栈实证）。实现内部假设 5 列 label（论文多目标 output_dim=5），与单列 label 结构性不兼容；构造器参数不可修复（需改 qlib 库源码或改 label 数据合同，两者均被冻结条款禁止）。**臂剔除，证据链留档**（冒烟栈+shape 实证+源码 130-155 行）。

## 2. Localformer 结果

**valid 网格选优失效（如实登记）**：4 格中 3 格（g0/g1/g3）valid 预测**完全塌缩为常数**（71887 行预测全局唯一值=1，每截面唯一值数=1）→ 截面相关度无定义 → n=0；唯一可算的 g2（d_model=128）n=5、mean +0.0038 ≈ 零信号。选优规则在 NaN 下退化为"取首格"（g0 被选为最优）——**选优规则 NaN 缺陷如实登记，结论对缺陷不敏感**（g2 valid 本身 ≈+0.004 也是零信号水平；5-seed test 集成与选优无关，独立 FAIL）。

**5-seed 集成 test(2026) 闸门评估**（seeds 42-46，d_model=64/dropout=0.0）：

| 口径 | n | mean | t | ICIR | 判定 |
|---|---|---|---|---|---|
| test 日频 RankIC 集成 | 199 | **+0.0083** | +0.70 | 0.05 | **FAIL**（闸门 mean≥0.0390 且 t≥2） |
| 月末 Fwd20 副口径 | 11 | **-0.2537** | -4.17 | -1.26 | 强负相关=反转暴露（塌缩形态下解读有限，如实登记） |

- 双跑 md5 逐字节一致（`3e127bb8...`）→ 训练确定性成立
- 单格实测 13-17s/epoch × 30 epochs，总时长约 37 分钟，远低于 12h 熔断线

## 3. 机理归因（如实）

1. **信号不在模型形式，在协议**——与 stage-1 三臂结论同向互证：qlib contrib 开箱模型（默认超参 stage-1 / 生产级 valid 选优+5-seed stage-2）对次日收益截面信号 ≈0，而现役 MASTER（5-seed+市场特征门控+生产协议）+0.0390 差一个数量级。
2. **模型塌缩现象（新机理证据）**：qlib naive transformer 把 158 个特征当 158 步序列（每步 1 维），在该形态下 seed42/30epochs 直接塌缩为常数输出；不同 seed 可解除塌缩，但解除后信号仍 ≈0。
3. **TCTS 结构性不兼容**：5 列 label 假设 vs 单列 label 数据合同——说明 qlib contrib 特化模型的输入假设与横截面单列 label 管线存在系统错位，不是个例。

## 4. 处置（按冻结条款）

- **QLIB-ARMS-STAGE2 FAIL 终局归档，trial_budget=1 已耗**；批次1 递进规则触发（唯一臂 FAIL + TCTS 剔除）→ **批次2/3（图网络族/特化 RNN 族）不跑**，防失控烧卡条款生效
- 翻案须新指纹+新前提（属大规模立项，未经预注册不做）
- 研究层零接线零交易权；产物按 reports 白名单处置
- 证伪档案登记 `QLIB-ARMS-STAGE2` 条目；SOP 补记三百四十七
