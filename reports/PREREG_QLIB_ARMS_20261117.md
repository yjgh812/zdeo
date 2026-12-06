# PREREG_QLIB_ARMS_20261117 — qlib 对照臂 stage-1（跑前冻结）

- **授权链**：2026-11-17 主人「继续」令（GitHub 深度学习案例调研修正清单 #1 推进）。研究层零接线。
- **问题**：AI 家族现役 MASTER/HIST（10/1 以来 12 只 +3.17%，AI 组唯一在盈）之外，qlib 自带模型在**相同数据、相同宇宙、相同切分**下能否产生独立可用信号——为后续"多模型投票/融合臂"提供候选臂。
- **数据**：qlib_bin（`D:\workbuddyspace\qlib_data\qlib_bin`，qfq 根重建，calendar 至 2026-11-16）。Alpha158 特征。宇宙=qlib_bin `instruments/csi300.txt`（屠龙 300 股宇宙，与 MASTER 现役同宇宙）。label=Alpha158 默认 `Ref($close,-2)/Ref($close,-1)-1`（qfq 次日收益）。
- **臂（3 条）**：ALSTM / GRU / TCN（qlib contrib 实现，GPU 单卡）。Transformer 臂剔除（构造器无 n_epochs/early_stop/seed 参数，不可控）；TRA 臂剔除（需额外状态数调参，防过拟合面）。
- **冻结超参**（qlib 默认 + 仅覆盖时长与种子，禁止调参）：
  - ALSTM/GRU：d_feat=158, hidden=64, layers=2, dropout=0.0, lr=1e-3, batch=2000, n_epochs=30（默认200→仅截断防耗时）, early_stop=10, seed=42。
  - TCN：d_feat=158, n_chans=128, kernel=5, layers=5, dropout=0.5, lr=1e-4, batch=2000, n_epochs=30, early_stop=10, seed=42。
- **切分（复用生产真源，零漂移）**：`from tulong_dataset import SPLITS`——train 2017-01-01~2024-12-31 / valid 2025 / test 2026-01-01~2026-11-16。无任何调参（默认超参一次性冻结）。
- **评估口径**：
  - 主口径=全 test 窗（2026 段）**日频 RankIC**（每交易日截面 Spearman，截面<5 只剔除）：mean/t/ICIR。
  - 副口径=**月末交易日截面 Fwd20 RankIC**（close→+20 交易日收益，复用 probe_pred_ic_by_month 口径）。
- **同协议基线**：MASTER 5-seed 归档预测 `strategy_libs/MASTER/data/tulong/pred_test_20260929_seed{0-4}.pkl`，在同 test 窗同 label 下逐 seed 计算日频 RankIC，基线=5-seed mean±sd。**不重训 MASTER**。
- **闸门（跑前冻结）**：臂 PASS = mean 日 RankIC ≥ MASTER 5-seed mean **且** t ≥ 2。
- **对照锚点（参考）**：现役 MASTER 8/18 gate eval 日 RankIC +0.0189（t=+3.14，判 FAIL，基线 0.060）。
- **双跑**：全流程重跑两次，results 规范化 md5 比对。预期 GPU 训练存在非确定性风险：①md5 一致=机械可复现；②不一致=如实登记"训练非确定"，评估取 run1，并登记 run1/run2 各臂 IC 差值作为漂移幅度证据。两种态均为合法收口态。
- **边界**：研究层零接线（结果不直接产生任何买卖行为）；不撞证伪档案（缠论/Kronos/突破族不涉）；零交易权；产物按 reports 白名单处置。预计单臂 10-40 分钟，3 臂总时长 <2 小时（GPU 单卡）。
