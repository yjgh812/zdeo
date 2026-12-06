# 第三方库/指标前视审查清单（真源）

> **创建**：2026-08-29 | **真源层级**：规则库（kb/rules/）| **准则依据**：个人交易行为修正准则 47（第四轮自省 E81 物化）
> **起源案例**：smartmoneyconcepts==0.0.27 `swing_highs_lows` 内含 `shift(-(swing_length//2))` 未来函数，污染穿过研究层直达生产信号源 smc_s2_roe（档案 `reports/SMC_LOOKAHEAD_BIAS_DISCOVERY_20260829.md`，8/29 主人裁决 A 方案退役）
> **效力**：任何外部库/技术指标/新信号源接入研究层或生产前，必须完成本清单审查并在 §4 附表登记；未登记审查记录的源不得进入白名单。违反记 violation_log（type=constitution / data_snooping）。

---

## 0. 为什么需要本清单

前视污染的可怕之处：**它能造出骗过一切胜率门槛的假信号**（SMC 案：per-trade +16~20%、胜率 92-97%），且日期价格全部真实（抽查无法发现），只有读源码才能定位。第三方库"被广泛使用"不等于"无未来函数"——库作者往往为了图形绘制的美观（摆动点居中显示）牺牲因果性。本清单把审查从"凭感觉"变成"可执行的固定动作"。

---

## 1. 四类前视模式（逐类检查，全部 grep + 语义确认）

| 编号 | 模式 | 特征代码 | 检测方法 | 已知案例 |
|---|---|---|---|---|
| **F1** | 负向位移 | `shift(-k)` / `shift(-(expr))` | `grep -n "shift(-" *.py`；任何负数位移=未来 k 根进入当前行 | SMC `swing_highs_lows` shift(-8) |
| **F2** | 居中窗口 | `rolling(n, center=True)` / 手写居中聚合（对 i 取 [i-m, i+m] 均值） | `grep -n "center=True" *.py`；检查窗口边界是否越过当前时刻 | 平滑/包络类指标高发 |
| **F3** | 时序对齐方向 | `pd.merge_asof(..., direction=...)` / join 键错位（未来事件表匹配到过去信号日） | `grep -n -A3 "merge_asof" *.py`；PIT 必须 `direction="backward"` 且右键=披露日（avail/pit_avail），禁 forward/nearest | 正例：`factor_loader.load_pit_factors` backward+avail_num；违反即财报前视 |
| **F4** | 确认点时移 | 摆动高低点/分形/极值/背驰/突破"确认"类判定——**判定成立本身需要未来数据**（如"当前 bar 是摆动高点"需其后 k 根不创新高） | 语义审查（grep 防不住）：问"这个判定最早在哪个时刻能成立？成立时刻=可用时刻，信号必须后移到该时刻" | SMC ob()/liquidity() 消费带未来的 swing 点；缠论分型需后 2 根确认 |

## 2. 接入流程（新库/新指标/新信号源）

1. **F1-F3 grep 扫描**：对候选库源码（pip 包则读安装目录源码）与本项目接线脚本执行 §1 三类 grep。
2. **F4 语义审查**：读核心判定函数，确认每个"确认类"判定的成立时刻，信号生成时刻必须 ≥ 判定成立时刻。
3. **红旗测试**（结果侧反查）：接入后首次回放若出现 **胜率>90% / 单笔收益远超同族策略 / 回测实盘 gap 巨大**——第一动作=泄漏排查，不是报喜。AB 对照（去掉关键条件看结果是否塌缩到正常区间）是快速定位手段。
4. **登记**：审查通过后在 §4 附表登记（源名/脚本路径/四类结论/审查日期/证据），才允许进白名单/回测。

## 3. 红旗线（结果侧，独立于代码侧）

- 胜率 >90% 且样本 >30：默认怀疑前视，除非有可解释的结构性原因（如极端筛选条件——仍须证明筛选条件本身无未来信息）。
- per-trade 收益超过同族策略 3 倍以上：AB 对照优先。
- 回测 vs 实盘 gap 不收敛：泄漏嫌疑与过拟合嫌疑并列排查（参考 `kb/learning/walk-forward-validation.md`）。

## 4. 已审查源登记表（滚动维护）

| 源/库 | 脚本 | F1 | F2 | F3 | F4 | 结论 | 审查日 | 证据 |
|---|---|---|---|---|---|---|---|---|
| mass_scan | `tulong_universe_scanner.py` | ✅无 | ✅无 | N/A | ✅无（纯当日截面：东财当日事件池+THS 即时/5日资金流+腾讯实时行情；5日净流入=过去窗口聚合） | **PASS** | 2026-08-29 | grep 零命中+语义确认（本轮 #6b） |
| bp_ep / full_market | `multifactor/bp_ep_monthly_picks.py` + `multifactor/factor_loader.py` | ✅无 | ✅无 | ✅ `load_pit_factors` merge_asof **direction="backward"** 右键=avail_num（披露日） | ✅无 | **PASS** | 2026-08-29 | 代码 462-463 行实证+PIT v2 重建断言（8/24 中位比 1.014）+8/28 公式翻转重刷 |
| smc_s2_roe | `smc_signal_daily.py`（库 smartmoneyconcepts 0.0.27） | 🔴 **shift(-8)** | — | — | 🔴 swing/ob/liquidity 全部消费未来点 | **FAIL 已退役** | 2026-08-29 | `SMC_LOOKAHEAD_BIAS_DISCOVERY_20260829.md`；主人裁决 A；PROJECT_BOUNDARY §3 禁复活 |
| master_hist | `daily_signal_production_v4.py` + `strategy_libs/MASTER/tulong_build_data.py` + `hist_daily_update.py` + `hist_model_build.py`（qlib MASTER/HIST 全链） | ✅ `Ref($close,-2)` 仅为训练标签；推理路径 LABEL0 显式清零（v4:175）且排除在特征/gate 列外，无旁路 | ✅ 无（build_market 63 列全 trailing rolling/shift(1)） | ✅ 三文件 merge_asof 零命中；市场缓存=精确日期 merge+reindex 截断 | ✅ 滑窗末窗止于 T 日、信号次日消费；权重固化仅前向；MASTER/HIST 同构三段切分 train 2017~2024-12-31 / valid 2025 / test 2026-01-01 起 **零重叠=严格样本外** | **PASS**（原观察项已闭合 2026-08-29：两侧重训入口已加重叠闸门——`hist_model_build.py` TRAIN/TEST_START + `tulong_dataset.py` SPLITS，import 即断言 exit 2，负向触发实测通过；重训改窗必须保 train 尾日 < test 首日）。**9/1 独立交叉复核一致 PASS**（自省专项会话，不经意间双源验证）：F1-F3 grep 四文件（含 tulong_build_data.py）零命中 + 语义三层复验（LABEL0 不进 gate_input=x[:,:,158:221]、Alpha158/D.features end_time=target_date 截断、RobustZScoreNorm 固定 fit tr≤2024-12-31 无推理期泄漏）+ 重叠闸门在位（hist_model_build.py:45-49 SystemExit） | 2026-08-29（9/1 复核注记） | F1-F3 grep 三文件零命中 + v4:175 清零实证 + `tulong_dataset.py:17`/`hist_model_build.py:42-44` 切分常量实证；9/1 独立复核=第二证据源同向 |
| hotspot_breakout | `tulong_hotspot_breakout_picker.py` | （前视无关，另因三证据链证伪退役） | — | — | — | **RETIRED** | 2026-08-29 | `VBT_HOTSPOT_PRESCREEN_20260828.md` §7 |

**防混淆注记**：根目录 `full_market_scan.py`（81 行，硬编码 8 月中旬持仓列表）是早期一次性扫描器，**不是**白名单 full_market 源的上游；真正上游=`multifactor/bp_ep_monthly_picks.py`（picks -n 5000 全市场 PIT 打分）。

## 5. 与既有规则的衔接

- 回测侧防前视由 `kb/rules/wfa-boundary-rules.md`（WFA 门禁）与 PIT 铁律（宪法 §7/§10.6）承担——那是"验证段"的纪律；本清单是"**接入段**"的纪律，两者互补：接入不审，验证白做（SMC 案的 SSL 主网格三档 K 全 PASS 就是被污染信号骗过的 WFA）。
- 退役源复活（含无前视重写）须引用 PROJECT_BOUNDARY §3 对应判死档案。

## 6. 实测增补红线（2026-09-05 时序知识体系全量实测物化）

> 依据：四轮 50+ 实验臂全量实测（`reports/TIMESERIES_CURRICULUM_FULL_TEST_20260905.md`，主人「全部测试后再说结论」纪律产物）。以下三条为**方法使用段**的实测红线/精确化，与 §1 接入段四模式互补。

| 编号 | 红线/精确化 | 实测证据 | 规则 |
|---|---|---|---|
| **M1** | 归一化真红线=**全样本分位数/CDF 型变换**（逐点编码全期位置信息）；z-score 型全样本统计（仅 μ/σ 两个标量）对 GBDT（单调变换不变）与 NN（仿射等变）**实测均无虚增**（MLP 三 seed fullz 全低于 rank） | 报告 §B2/§十一 T2 | z-score 全样本归一化从红线降级为「推荐滚动式」；分位数型保持红线 |
| **M2** | 状态空间模型（卡尔曼等）**只许 filtered 形态，禁 smoothed/KS 平滑**——平滑斜率「预测力」全部来自未来（全样本平滑 IC +0.149 vs 因果滤波 -0.010，泄露 +0.16，与 HP 端点同构） | 报告 §十二 U2/§二 E1 | 凡引入状态空间趋势/信号，代码审查必须核对滤波形态 |
| **M3** | **双向序列模型按任务形态判定**：逐步预测（seq2seq/标注式）任务=结构性前视（BiLSTM 介于单向与最优之间=部分前视）；整窗 many-to-one=无泄露（窗口内全为过去） | 报告 §C1（R2 修正定量锚点） | 审查双向模型时先问任务形态，再下前视结论 |

## 7. 静态审计基线工具化（2026-09-07 TradingAgents-astock 同构视角）

> 依据：主人裁决"③都要"触发的专项审计（astock lookahead_guard 三层测试同构视角）。工具=只读静态扫描，不替代 §1 接入段人工审查与 WFA 验证段纪律，作**基线复跑**用：新增管线代码后重跑，C1 应持续为 0，C2/C3 新增行须按报告口径人工归档。

- 工具：`data/_audit_lookahead_sweep_20260907.py`（默认 core=核心管线 57 文件基线；`--extra`=扩展全项目 651 文件）
- 报告：`reports/anti_lookahead_audit_20260907.md`（core）/ `..._full.md`（extra，含归档口径）
- 首跑结论（2026-09-07）：C1 死日期参数 **0 真缺陷**（唯一命中 cond_st=统一签名合法）；C2 now/today 全部"当下语义"合法（登记主机=北京时区前提）；C3 最新值模式全归档合法。与 9/6 全链路深挖 17 项不变量交叉印证。
- 债务处置（2026-09-07 主人令"修复"）：3 个语法坏死脚本已归档 archive/（check_pit_ic/crossval_dsr_wrapper/fix_exit_v2，末者为已否定时间型退出残影）；stop_loss_executor.py 死常量 TIME_BASED_STOP/MIN_HOLD_DAYS 已删（原位留注释痕）。裸 except ×2 已结构化（scan_market/pre_trade_check_v2 R22）。🆕东财 clist 改版致 scan_market/full_market_scan/scan_all_a 三脚本 diff 解析失效——已修（统一加 np=1 + list/dict 双形态兼容，依据=attribution/zt_flow_leading.py 九月在跑的 np=1 已验证模式）；**逻辑级验证 PASS**（list/dict/None 三形态+旧代码 dict 形态复现一字不差炸点 `'str' object has no attribute 'get'`=根因实证）；实弹确认因取证触发 IP 临时限流未完成，限流解除后重跑 scan_market 仅剩形式确认。
