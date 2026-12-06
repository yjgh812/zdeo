# 选股类 Skill 全量测试报告（2026-09-04）

> 指令：主人「全部测试一遍」。执行顺序 = 宪法铁律8：先证伪档案比对 → 撞车免测 →
> 幸存/边界者预注册钉死后跑无前视回测。
> 预注册：`reports/PREREG_SKILL_SWEEP_20260904.md`（跑前钉死）
> 脚本：`skill_rules_prescreen_20260904.py`（复用 9/2 合规尺子）
> 数据：dragon_quant_qfq.db（20150401 暖机~20260904），宇宙 4414 只（主板+创业板，剔 ST/科创/北交所）
> 尺子：信号日收盘确认 → t+1 开盘买（停牌/开盘涨停作废），持有 N∈{5,10,20}，
> 跌停拦卖重试≤10，名义 1 万整手，佣金 max(万2.5,5元)+印花税 0.05%。
> 自检：SC1 历史切片重算 / SC3 手工对账 / SC4 持有期 sanity / SC5 next-bar 全 PASS（冒烟+全量）。

## 1. 总览：32 个候选的处置

| 处置 | 数量 | 明细 |
|---|---|---|
| **免测·撞证伪档案** | 9 | 缠论×5（缠论择时全频段判死）、a-share-intraday-breakout-engine、ths-hot-rank、ashare-short-term-trading（打板/放量新高子集）、stock-analysis-23 的 M003/M022/M006/M007/M009 子集 |
| **免测·无规则可测（数据工具/接口/工厂）** | 10 | macd、niuniu-quant、eastmoney-quant-stock-screening、a-stock-kline-analyzer、stock-analyzer、a-stock-analysis、aistockresearcher、advanced-financial-ml、skill-quant-factor-skill-factory、iwencai-data-extractor |
| **免测·决策框架无可编码信号** | 3 | stock-breakout-analyzer、six-dimension-quant、trend-following-workflow（自称胜率~64% 自注"理想成交模型"，不作数） |
| **免测·禁用平台/黑盒** | 3 | zhangle-a-share-paper-trading、zhangle-query-indicator（涨乐族，唯一模拟盘=westock practice_190）、lingxi-smartstockselection（需授权+云端黑盒回测过不了 qfq/PIT 对账） |
| **非第三方测试对象（屠龙内部组件）** | — | trend-win-pattern-analysis≈trend-filter-stock-selection（已在 v375 管线）、strong-stock-dip-scan、limit-up-continuation-morning-deploy、a-share-trading-playbook、dragon-*/tulong-* 全系；23 策略 M001/M005 均线择时撞 VBT S7（12 组全亏） |
| **回测（幸存/边界规则包）** | 5 包 | 详 §2 |

**撞车引用明细**（重测须先过铁律8）：
- 缠论×5 → PROJECT_BOUNDARY §3「缠论择时全频段」
- 突破/涨停/热度 → §3「横盘突破 ML 独立选股(8/23)」「hotspot(8/29)」「打板次日开盘买」「VBT 45 组 OAT 全负」
- 筹码（M003/M022）→ CHIP_FACTOR_IC_VERDICT_20260827
- 形态（M006）→ PREREG_CLASSICAL_PATTERNS_20260902（9/2 第四次证伪总档案）

## 2. 五个规则包回测结果（全量 4411 只 · 52.03 万信号 · 51.20 万笔成交 · 114s）

**主窗（2016-01~2026-09）判定门禁 n≥500 & mean>0 & t≥3：**

| 包（源 skill） | N5 均值/t | N10 均值/t | N20 均值/t | N20 胜率 | 主窗判定 | 近5年窗（2021-08 起）交叉验证 |
|---|---|---|---|---|---|---|
| trend_quality（stockanalysispro） | -0.15%/-8.64 | -0.02%/-0.88 | **+0.14%/+4.03** | 43.9% | N20 candidate | N20 **-0.09%/t-2.08 反号** → 旧段漂移 |
| dip_pullback（trend-dip-checker） | +0.08%/+1.21 | +0.17%/+1.83 | +0.35%/+2.56 | 45.9% | 全 falsified | N5 **+0.35%/t+3.89 转正**（如实记录，判定仍以主窗 FAIL 为准） |
| second_buy（a-share-second-buy-research） | -0.37%/-2.05 | -0.11%/-0.43 | -0.39%/-1.22 | 43.4% | 全 falsified | 全负持续 |
| factor_invest（factor-investment） | -0.11%/-5.82 | +0.02%/+0.67 | **+0.14%/+3.85** | 44.2% | N20 candidate | N20 **+0.01%/t0.11 消失** → 旧段漂移 |
| macd_flow（23策略 M010+M004） | -0.13%/-5.14 | -0.04%/-1.07 | **+0.28%/+5.67** | 45.1% | N20 candidate | N20 **+0.50%/t+7.09 存活且更强** |

**信号数**：trend_quality 230,946 / factor_invest 179,663 / macd_flow 97,333 / dip_pullback 10,157 / second_buy 2,205。
作废：开盘涨停 2,766、次日无bar 268、不足一手 5,274。

## 3. 胜率宣称 vs 实测对照

| skill 自称 | 实测（屠龙口径，主窗） |
|---|---|
| a-share-second-buy-research「胜率 46.12%→50.66%（OBV 53.15%）」 | **41.4~44.5%，全持有期均值全负** —— 第 5 例胜率宣称夸大（前四例：形态学 80-85%→41-45%） |
| trend-following「胜率~64%/年化200%+」 | 未测（框架类，信号在外部 config；其自注「理想成交模型」） |
| 23 策略 FAQ「概率优势非确定预测」 | M010+M004 子集=macd_flow：N5/N10 负、N20 双窗正（见 §4） |
| 其余 12 个规则类/边界 skill | 无胜率宣称 |

## 4. 结论

1. **12/15 判定 falsified，3 个主窗 candidate 中 2 个被近 5 年窗击穿**（factor_invest 消失、trend_quality 反号）——与 9/2 形态档案「N20 弱正在近 5 年窗消失=旧牛市漂移影子」完全同形态。这三包共同特征：N5 显著负（追高买入短期回落）、中位数全负、胜率<46%——均值靠右尾与长期市场漂移，非选股 alpha。
2. **唯一双窗存活：macd_flow（MACD 金叉 + 量>1.5×均量，持有 20 日）**：主窗 +0.28%/t5.67，近 5 年 +0.50%/t7.09。按 prereg §4 多重比较诚实条款（15 判定同批挑 1），仅登记 pass_candidate 待主人裁决，**禁接线生产**。若立项，下一步必须先做 vs 动量因子（ret20 同桶残差）正交增量检验——金叉+放量本质是趋势动量代理，与圆弧底「动量载体」教训（9/2）同险。
3. **dip_pullback 主窗 FAIL 但近 5 年 N5 转正（t3.89）**：按 prereg 判定以主窗为准 = falsified；翻案需新预注册（近 5 年窗单独钉死），本次不做（防事后挑窗）。
4. **second_buy 与 BT-FAIL-005「追确认即追高」预测一致**：三确认再启动 = 同族负贡献，预注册预判兑现。
5. **免测 25 个的处置依据**见 §1；其中 ashare-short-term-trading 的低吸/二买子集已被 PACK-B/C 口径覆盖，不重复立项。

**登记**：`data/falsified_rules.json` → `SKILL-SWEEP-STAGE1`（status=falsified(4/5包; macd_flow双窗pass_candidate待主人裁决)）。

## 5. stage-2 · macd_flow 动量正交增量（主人 9/4 裁决「可以继续」后续批）

预注册 `reports/PREREG_MACDFLOW_STAGE2_20260904.md`（跑前钉死），脚本 `attribution/macdflow_stage2_20260904.py`，
97,333 信号与 stage-1 逐位一致，聚类单位=信号日。

| 判据 | 主窗 | 近 5 年 | 门禁（两窗 t≥2 且均值>0） |
|---|---|---|---|
| ret20 同日五分位桶内 fwd20 残差 | **-0.424%/t-9.94** | **-0.389%/t-6.16** | ❌ 两窗显著**负** |
| ret60 桶敏感性 | -0.483%/t-10.39 | -0.490%/t-6.60 | 同向显著负 |
| 信号桶分布 | Q4+Q5 合计 58%（29.1%+28.9%） | — | 偏聚强动量桶 |

**判决：FALSIFIED_MOMENTUM_CARRIER（动量载体证伪，比预期更彻底）**。
stage-1 的双窗正收益**全部来自动量暴露**（买 Q4/Q5 强动量股，强动量股整体 N20 为正）；
控制动量后信号在**同桶内是负选择**（-0.4%/20日）——金叉+放量追确认=买在动量段顶端，
比同动量水平的其他股票更差。与 BT-FAIL-005「追确认即追高」、圆弧底「动量载体」
同族第三例，桶内负贡献形态与 S2B「纸面 alpha 集中在买不进的票」互补印证。

**选股类 skill 全量测试两阶段终态：32 候选零信号级幸存者。**
5 包 12/15 直接证伪 + factor_invest/trend_quality 旧段漂移 + macd_flow 动量载体（stage-2）。

## 5. stage-2 续批 · dip_pullback 翻案门禁（主人裁决「接入选股中，看是否能提高模拟盘胜率」）

预注册 `reports/PREREG_DIP_STAGE2_20260904.md`（近 5 年窗 + fwd5 跑前钉死，事后观察→新假设验证模式）。
**判决 FAIL_CLOSE**：近 5 年 ret20 桶内 fwd5 残差 +0.114%/**t0.18**（门禁 t≥2），
ret60 敏感性 t0.35，fwd10 视图转负（t-1.49）——stage-1 的近 5 年表面 t3.89 在控制动量后
**完全消失**，dip_pullback 亦为动量暴露载体（58% 聚 Q3/Q4），活口关闭。

**接线终态：合法可接线候选清零。** macd_flow/dip_pullback 接线均需主人显式覆盖裁决；
证据相悖不推荐（macd_flow 同桶 -0.4%/20日，接线方向与「提高胜率」目标相反）。
当前系统内真正待裁决的胜率提升项 = 排序目标函数 stage-2 PASS_CANDIDATE
（推荐路径 A：与 ml M-3 复活衔接进 wfa_gate + A/B，见该档案）。

## 6. 优点萃取清单（主人裁决「其他的留下优点」）

> 萃取基于 SKILL.md 文档层评审（未验证实现质量）。**信号价值全数证伪，以下仅留
> 观测/流程/展示价值**；标注「屠龙已有」的不重复引入。

### A. 观测与取数价值（可留作辅助源）
| skill | 留下什么 | 与屠龙现状关系 |
|---|---|---|
| ths-hot-rank | 同花顺热榜数据接入 | 屠龙已有 hithink 热榜 MCP 等价，**不引入**；追热作信号已证伪，仅情绪观测定位不变 |
| iwencai-data-extractor | 问财自然语言→涨停数据（连板数/涨停时间/题材字段） | 屠龙涨停池走 hithink（akshare 日期错位坑已教训），**备用源登记**，主源不变 |
| eastmoney-quant-stock-screening | 多条件即时筛选工具（价格/PE/量比/换手/人气） | 取数工具，选股会话可直接用，无信号风险 |
| a-stock-analysis | 分时量能观察阈值（早盘30分成交占比>30%抢筹/>40%强势） | **观测提示**价值，可入盘口观察参考，禁作买卖触发 |
| a-stock-kline-analyzer | 指标+K线形态自动报告输出 | 数据工具，按需使用 |

### B. 流程与纪律价值
| skill | 留下什么 | 说明 |
|---|---|---|
| a-share-intraday-breakout-engine | 「量比/涨幅阈值要求 walk-forward 不硬编码」的方法论自觉 | 与屠龙 wfa_gate 同构的好实践，外部 skill 中罕见 |
| a-share-second-buy-research | 文档诚实度：自注「80% 胜率目标无法实现」，自测 46-53% 与屠龙实测 41-44% 最接近 | 评估外部材料时的可信度样板（对照：形态学宣称 80-85% 实测 41-45%） |
| six-dimension-quant | 基本面排雷 8 条清单（净利润为负/商誉>净资产50%等） | 与 R1-R18 对照：商誉/风险标签已部分入闸门（M-2），无发现缺口，**留档备查** |
| trend-dip-checker | 低吸核对清单的条目结构（多头+回调深度+缩量+企稳四段式） | 其近 5 年 N5 t3.89 转正记录在案，未来若新预注册可复用此结构 |
| a-share-trading-playbook | 屠龙自有框架 | 本就在用，非外部萃取 |

### C. 展示与输出价值
| skill | 留下什么 | 说明 |
|---|---|---|
| stock-analysis-23 | 多指标共振评分卡输出格式（-100~+100 + 分项信号表） | **展示模板**价值，可借鉴于持仓诊断报告的可读性，评分不作信号 |
| stockanalysispro | S/A/B/C 评分分级配仓（20%/10%/5%）思想 | 与屠龙 core-satellite/实验票≤10% 同构，无增量，仅登记 |
| chanlun 系 | 自动 PNG/MD 报告产出结构 | 展示形式参考（缠论信号本身已证伪不留） |

### D. 明确不留
- **一切信号价值**（两阶段全数证伪，见 §2/§5）
- lingxi-smartstockselection（云端黑盒回测，过不了 qfq/PIT 对账）
- zhangle×2（禁用平台，唯一模拟盘=westock practice_190）
- niuniu-quant（策略黑盒无规则）

## 7. 产物清单

- 预注册 stage-1：reports/PREREG_SKILL_SWEEP_20260904.md
- 预注册 stage-2：reports/PREREG_MACDFLOW_STAGE2_20260904.md
- 脚本 stage-1：skill_rules_prescreen_20260904.py
- 脚本 stage-2：attribution/macdflow_stage2_20260904.py
- 结果 JSON：_cache/skill_sweep_20260904.json + _cache/macdflow_stage2_20260904.json
- 证据日志：_cache/skill_sweep_20260904_evidence.log
- 全量运行日志：_cache/skill_sweep_full_20260904.log
- 证伪登记：SKILL-SWEEP-STAGE1 + SKILL-SWEEP-STAGE2（data/falsified_rules.json）
