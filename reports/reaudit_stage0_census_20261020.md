# 证伪结论全量复核 · 阶段0 普查报告
> 生成: analysis/falsified_reaudit_census_20261020.py (脚本直出) | 源台账 md5=`eb333466f5d21635242cb1f4c3bf1ead`
> 分层规则/嫌疑度定义见 reports/falsified_conclusion_reaudit_plan_20261020.md §5; 嫌疑/影响为启发式初判, 批次1前人工复核
## 总览
- 台账行: 113 (rules 107 + retired 6) -> data/falsified_reaudit_ledger.jsonl
- 族分布: {'hard_falsified': 63, 'no_status': 24, 'observation': 8, 'fail_route_open': 5, 'other': 7, 'retired_strategies': 6}
- 硬证伪族分层: {'A': 5, 'B': 55, 'C': 2, 'D': 1}
- 证据存活: {'n/a': 760, 'relinked': 79, 'relink_ambiguous': 4, 'partial_missing': 1}
- 风险旗标: {'single_source_like': 96, 'no_quant': 23, 'no_ci': 87, 'pre_sep09': 3, 'evidence_missing': 1}
## A层候选(影响H x 嫌疑高, 按日期升序)
| id | date | flags | subject |
|---|---|---|---|
| S-4 | 2026-08-28 | pre_sep09,single_source_like,no_ci | ATR(14)×2.5 全局替换固定止损：bp_ep +138.2%→+39.9%（MDD 22.5→31.4）、ml +250.8%→+1 |
| S-3 | 2026-09-02 | single_source_like,no_quant,no_ci | TopN 20→15 孤峰证伪：Δ+25.3pp 但六点邻域扫描(10/12/18/25)实证 15 为参数曲面孤立尖峰（12→15 跳+5 |
| B4-TURNOVER-TILT | 2026-09-04 | single_source_like,no_quant,no_ci | 换手率/成交额tilt池内无增量(三闸两过一拦):stage-1全截面IC-0.0788/t-5.95(121月,11年全负)+stage- |
| REGIME-ADAPT-STAGE1 | 2026-09-04 | single_source_like,no_quant | regime自适应训练机制在LightGBM/highwin载体无增量(96折全完成):24月短窗B1配对ΔRankIC-0.0039/t- |
| S3-REOPEN-STAGE1 | 2026-09-05 | single_source_like,no_quant | S3环境权重重开stage-1(主人L-1重开条款裁决兑现,预注册PREREG_S3_REOPEN_20260905跑前钉死):规格逐字恢复 |

## D层候选(证据失配, 待人工确认真失存)
| id | date | missing evidence |
|---|---|---|
| MANTOU-X1-COMPOSITE-UNCONDITIONAL | 2026-10-03 | x1_industry_relative_20261003.csv |

## B层全表(硬证伪族, 重跑+断言对拍)
| id | date | susp | impact | flags |
|---|---|---|---|---|
| M-1 | 2026-08-29 | high | M | pre_sep09,single_source_like,no_quant,no_ci |
| BOX-BREAKOUT-LOWPOS | 2026-09-04 | med | H | no_ci |
| MAINLINE-STAGE2 | 2026-09-04 | med | H | no_ci |
| MAINLINE-STAGE2-S2B-LOWPOS | 2026-09-04 | med | H | single_source_like,no_ci |
| SKILL-SWEEP-STAGE1 | 2026-09-04 | med | H | single_source_like,no_ci |
| SKILL-SWEEP-STAGE2 | 2026-09-04 | med | H | single_source_like,no_ci |
| CHIP-MANUAL-3GATE | 2026-09-05 | med | H | single_source_like,no_ci |
| SKILL-SWEEP2-STAGE1 | 2026-09-05 | med | H | no_ci |
| TIMING-PANIC-STAGE1 | 2026-09-05 | med | H | no_ci |
| BREAKOUT-SCOUT-TRADEABLE | 2026-09-06 | low | H |  |
| BREAKOUT-CLUSTER-FILTER | 2026-09-09 | med | M | single_source_like |
| L2-LHB-SEAT-INST-STAGE1 | 2026-09-09 | med | H | single_source_like |
| M2-UNLOCK-FILTER | 2026-09-09 | med | H | single_source_like,no_ci |
| SENTIMENT-CYCLE-DAILY-ALPHA | 2026-09-09 | med | M | single_source_like |
| BREAKOUT-CONFIRM-FILTER | 2026-09-11 | low | H |  |
| BREAKOUT-MIDPOS | 2026-09-11 | med | H | single_source_like |
| BREAKOUT-PULLBACK-ENTRY | 2026-09-11 | med | H | single_source_like |
| TIMING-CONDMATRIX-STAGE1 | 2026-09-14 | med | M | single_source_like,no_ci |
| TIMING-VOLTARGET-STAGE1 | 2026-09-14 | med | H | no_ci |
| TIMING-VOLTARGET-STAGE2 | 2026-09-14 | med | H | single_source_like,no_ci |
| PORTRAIT-REGIME-GATE | 2026-09-15 | med | H | single_source_like |
| PEAD-PREG | 2026-09-17 | med | H | single_source_like |
| SELECTION-CHECKLIST | 2026-09-17 | med | H | single_source_like,no_ci |
| PEAK-CLUSTER-AS-SIGNAL | 2026-09-19 | med | H | no_ci |
| PULLBACK-DEPTH-TRADEABLE | 2026-09-19 | med | H | single_source_like,no_ci |
| UP-BUCKET-UNCOND | 2026-09-19 | high | M | single_source_like,no_quant |
| SENTIMENT-CYCLE-V1 | 2026-09-20 | med | H | single_source_like,no_ci |
| CB-DOUBLELOW-L3 | 2026-09-25 | med | H | no_ci |
| ETF-MOM-ROTATION-L3 | 2026-09-25 | med | H | no_ci |
| REGIME-MOM-IDENT | 2026-09-25 | med | M | single_source_like,no_ci |
| WINNER-MOMENTUM-Q10 | 2026-09-25 | med | H | no_ci |
| EMOTION-PHASE-V2-NEXTDAY | 2026-09-29 | med | M | single_source_like,no_ci |
| MANTOU-CHASE-LIMITUP | 2026-10-03 | med | H | no_ci |
| MANTOU-MILDE-MOMENTUM-STANDALONE | 2026-10-03 | med | M | single_source_like,no_ci |
| MANTOU-SHRINK-BREAKOUT-FOLK | 2026-10-03 | med | M | single_source_like,no_ci |
| MANTOU-TEMPLATE-MATCH-DAILY | 2026-10-03 | high | M | single_source_like,no_quant,no_ci |
| MANTOU-WEEKLY-SIGNAL | 2026-10-03 | med | M | single_source_like,no_ci |
| MONTHLY-TOP-Z2S-LOOKAHEAD | 2026-10-03 | med | M | single_source_like,no_ci |
| TEXTBOOK-BS-POINTS-20261003 | 2026-10-03 | med | H | single_source_like,no_ci |
| SHALLOW-DIP-BAN-UNIVERSAL | 2026-10-06 | med | H | single_source_like |
| EBB-SIGNAL-NO-EDGE | 2026-10-08 | med | H | single_source_like,no_ci |
| ENTRY-DAY-CONFIRM-GATE | 2026-10-08 | med | H | single_source_like |
| HAISHI-BOARD-WIDTH-THRESHOLD-FALSIFIED | 2026-10-08 | med | M | single_source_like,no_ci |
| DIP-CARRY-ROUND-END-NO-EDGE | 2026-10-11 | med | H | single_source_like,no_ci |
| LIMITUP-UNDERWATER-OPEN-SELL-NO-EDGE | 2026-10-11 | med | H | single_source_like,no_ci |
| ZT-NEXTOPEN-SHORT-HOLD-NO-EDGE | 2026-10-12 | med | H | no_ci |
| ENGINE-B-HIGHPOS-BREAKOUT | ? | med | M | single_source_like |
| ENGINE-B2-PULLBACK-R31 | ? | low | H |  |
| OUTEMAN-SEVEN-BOARD-CLIFF-FALSE | ? | med | M | single_source_like,no_ci |
| OUTEMAN-TOP-WINDOW-NO-EDGE | ? | med | H | single_source_like,no_ci |
| PROFILE-STARTUP-COND | ? | med | H | single_source_like |
| SECTOR-FILTER-CHAN12 | ? | med | M | single_source_like,no_ci |
| WEEKLY-FILTER-CHAN12 | ? | med | H | single_source_like |
| WEEKLY-FILTER-CHAN3 | ? | med | H | single_source_like |
| WINRATE-RANK-TOP10 | ? | med | M | single_source_like,no_ci |

## C层全表(影响L, 口径复核不重算)
| id | date | reason |
|---|---|---|
| S-1 | ? | v375_signal 已退役（PROJECT_BOUNDARY §3），优化退役策略违反宪法 §10-8 |
| S-2 | ? | p2_signal 已退役（PROJECT_BOUNDARY §3），优化退役策略违反宪法 §10-8 |

## REG族(登记+口径复核, 不重算)
| id | family | date | subject |
|---|---|---|---|
| TIMING-DDPROTECT-STAGE1 | fail_route_open | 2026-09-14 | 回撤保护覆盖层stage-1(PREREG-DRAWDOWN-PROTECT-V3指纹9c6198e42dfd5242跑 |
| TIMING-DDPROTECT-STAGE2 | fail_route_open | 2026-09-14 | 组合C本体载体回撤保护覆盖层(PREREG-DDPROTECT-V4指纹89688de9dfc92763跑前钉死, 主人 |
| TIMING-DDPROTECT-STAGE3 | fail_route_open | 2026-09-14 | 组合C载体×门控信号外生化(PREREG-DDPROTECT-V5指纹3d7d4c6047c71252跑前钉死, 主人9 |
| TIMING-DDPROTECT-STAGE4 | fail_route_open | 2026-09-14 | 门控降鞭挞变体验证(PREREG-DDPROTECT-V6指纹b411db6294b5144a跑前钉死, 主人9/14第 |
| GEAR-STRONG-PULLBACK-SCOUT | fail_route_open | 2026-10-08 | pool_pullback_event_study_20261007 §四⑤预留候选: 强档∧池内回踩子集达独立立项线( |
| L2-SELFLOSS-FILTER | no_status | 2026-09-13 | L2-SELFLOSS-FILTER |
| M2-GOODWILL-FILTER | no_status | 2026-09-13 | M2-GOODWILL-FILTER |
| NEG-TURNOVER-POOL-TOP500 | no_status | 2026-09-13 | NEG-TURNOVER-POOL-TOP500 |
| Y-REALIZABLE-LABEL-VARIANT | no_status | 2026-09-13 | Y-REALIZABLE-LABEL-VARIANT |
| PULLBACK-FORM-ENTRY-2026 | no_status | 2026-09-15 | FAIL |
| STOP-ATR2-VS-FIXED8 | no_status | 2026-09-15 | FAIL |
| FIRST-BOARD-CHASE-NO-EDGE | no_status | 2026-10-03 | FIRST-BOARD-CHASE-NO-EDGE |
| FRACTAL-EFF-MOMO-FILTER | no_status | 2026-10-07 | FRACTAL-EFF-MOMO-FILTER |
| INDEX-SURGE-THEMETOP-REVERSED | no_status | 2026-10-07 | INDEX-SURGE-THEMETOP-REVERSED |
| KAIZEN-WEEKLY-EDGE-1.7X | no_status | 2026-10-07 | KAIZEN-WEEKLY-EDGE-1.7X |
| LUOFEI-WARMUP-CONFIRM-NO-EDGE | no_status | 2026-10-07 | LUOFEI-WARMUP-CONFIRM-NO-EDGE |
| RSRS-LONG-FILTER | no_status | 2026-10-07 | RSRS-LONG-FILTER |
| TIMESTOP-MECH-5D | no_status | 2026-10-07 | TIMESTOP-MECH-5D |
| WYCKOFF-CAUSE-WIDTH-CHASE-FALSE | no_status | 2026-10-07 | WYCKOFF-CAUSE-WIDTH-CHASE-FALSE |
| WYCKOFF-DRYUP-BUY-FALSIFIED | no_status | 2026-10-07 | WYCKOFF-DRYUP-BUY-FALSIFIED |
| WYCKOFF-TEST-QUIET-NO-EDGE | no_status | 2026-10-07 | WYCKOFF-TEST-QUIET-NO-EDGE |
| WYCKOFF-VOLUME-SEMANTIC-REVERSED | no_status | 2026-10-07 | WYCKOFF-VOLUME-SEMANTIC-REVERSED |
| BREAKBOARD-SHRINK-REBOUND-NO-EDGE | no_status | 2026-10-17 | BREAKBOARD-SHRINK-REBOUND-NO-EDGE |
| INTRADAY-DIP-RECOVER-FOLLOW-NO-EDGE | no_status | 2026-10-17 | INTRADAY-DIP-RECOVER-FOLLOW-NO-EDGE |
| INTRADAY-LATER-VOL-WEAKER-NO-DANGER | no_status | 2026-10-17 | INTRADAY-LATER-VOL-WEAKER-NO-DANGER |
| INTRADAY-TAIL-VOLUME-MOMENTUM-NO-EDGE | no_status | 2026-10-17 | INTRADAY-TAIL-VOLUME-MOMENTUM-NO-EDGE |
| INTRADAY-UPVOL-HEALTHY-REVERSED | no_status | 2026-10-17 | INTRADAY-UPVOL-HEALTHY-REVERSED |
| LIANBAN-MIDVOL-WANGDAO-FALSIFIED | no_status | 2026-10-17 | LIANBAN-MIDVOL-WANGDAO-FALSIFIED |
| MA60-CROSS-VOLUME-RESONANCE-NO-EDGE | no_status | 2026-10-17 | MA60-CROSS-VOLUME-RESONANCE-NO-EDGE |
| KRONOS-ZS-STAGE1 | observation | 2026-09-04 | Kronos-base零样本A股截面三次独立研究一致FAIL:①8/15沪深300+Fwd20三关全FAIL(meanI |
| MAINLINE-CONSTRAINT-STAGE1 | observation | 2026-09-04 | 会话选股主线约束stage-1(指纹71b5b6c7bf8fefa2,预注册20260904跑前写死):臂B低估值池20 |
| RANKLOSS-STAGE1 | observation | 2026-09-04 | 排序目标函数stage-1(同号不强):L2回归C1 vs 在产二分类A0配对ΔRankIC+0.0107/t+1.41 |
| STYLE-GATE-STAGE4 | observation | 2026-09-04 | 风格三闸画像组合级验证(指纹见json,预注册跑前写死):三闸组(mv≤70亿+mom20≤+2%+换手≤3%)年化25 |
| HOLDING-DECAY-OBSERVATION | observation | 2026-09-05 | 8月fwd5+0.86%转fwd10-0.89%的持有期衰减线索:专项核验发现fwd10可得样本仅个位数(8/21后买入 |
| MOM-GATE-FULLHIST | observation | 2026-09-05 | 不追高闸2016-2023八年补测(指纹14c64fec7ee50071,预注册跑前写死,触发=主人二度纠偏「要全部测试 |
| STYLE-GATE-STAGE5 | observation | 2026-09-05 | 不追高单闸日度功效增强验证(指纹d9cae4933bc681f1,预注册跑前写死):570日度截面(2024-2026) |
| COMBOC-CHAN-LOOKAHEAD | observation | 2026-09-06 | P2源码级审计(fractal.py:24自注释'中间K线'+chan_batch.py:36映射)=chan_buy1 |
| M-4 | other | 2026-08-28 | 卖出防线 C6/C7/pre_sell 前置已物化；提案前核对 DAILY_WORKFLOW_SOP 卖出链现状 |
| M-3 | other | 2026-09-02 | 移动止盈仅 ml 侧合法（bp_ep 侧严禁：-1.6%，1841 次止盈截断长线复利）；模板『全策略』范围与证伪档案冲 |
| MOM-GATE-REPRODUCIBILITY-FIX | other | 2026-09-05 | 主人指令「研究脚本逐一复跑」发现s2b三脚本(main_inds set迭代)受PYTHONHASHSEED随机化影响: |
| L-1 | other | ? | S3 regime_weights 已落地（现纯观测，8/29 切纯 bpep 随单腿关闭）；重开=regime 判据+ |
| L-2 | other | ? | 归因经验库（experience_library）已运行并接入防线；增量提案须指名具体缺口 |
| M-2 | other | ? | 解禁过滤已物化为 R19 闸门、商誉/风险标签已部分入 R1-R18 与 label 体系；提案前须核对 R1-R18  |
| S-5 | other | ? | 时间止损对 bp_ep（及月频策略）显式禁用（round8『bp_ep 禁时间止损』逻辑族：bp_ep 盈利笔中位持仓  |
| RETIRED-1 | retired_strategies | ? |  |
| RETIRED-2 | retired_strategies | ? |  |
| RETIRED-3 | retired_strategies | ? |  |
| RETIRED-4 | retired_strategies | ? |  |
| RETIRED-5 | retired_strategies | ? |  |
| RETIRED-6 | retired_strategies | ? |  |

## 批次1翻案判据模板(DRAFT, 待主人批准后逐条实例化)
```text
对每条A层条目, 翻案(overturned)须同时满足:
  1) 独立重实现(不复用原代码路径)在当前单一真源数据(qfq wb/PIT)上复现该命题检验;
  2) 原判据指标方向反转, 且 95% CI(块bootstrap)不含0;
  3) 分年稳健: 多数年份方向一致, 非单一regime产物;
  4) 差异可归因到 M1-M12 某一类(归因不清不判翻案, 判 not_reproducible 或 verified-with-caveat)。
输出: verified / overturned / not_reproducible 三分法, 逐条写入 reaudit 台账。
```

---

## 批次1人工复核名单（本段为人工复核，非脚本直出；2026-10-20）

对启发式分层做人工校准后的批次1名单（12条）。特殊处置先行：

| 处置 | 条目 | 理由 |
|---|---|---|
| 降级 A→C | S-3（TopN 孤峰证伪） | 主人 2026-09-24 名单制终局裁决已使 TopN 维度整体失效，无活链路依赖该统计结论；只做口径复核 |
| 冻结 | L2-LHB-SEAT-INST-STAGE1 | 有在役 OOS 影子（PREREG_L2_SEAT_COND_RANK_FWALK，Stage B 首评 2026-12-31）；现在复测会与在跑前向验证撞车，冻结至影子收官 |
| D→B 抢救 | MANTOU-X1-COMPOSITE-UNCONDITIONAL | 失配 csv 可由在库 analysis/x1_industry_relative_20261003.py 再生，非真失存 |
| 永不复测 | S-1 / S-2 | 「优化已退役策略违反宪法」系纪律裁决非经验命题，登记为 owner-boundary |
| 批次2 | REGIME-ADAPT-STAGE1 / S3-REOPEN-STAGE1 | 重算成本高（LightGBM 96 折）或涉主人 L-1 重开条款裁决，不进批次1 |

**批次1名单**（排序=复测方式优先级；翻案判据为草案骨架，启动时先逐条读原档案实例化并按 Q4 报主人）：

| # | id | 层 | 原结论摘要 | 复测方式 | 翻案判据草案 |
|---|---|---|---|---|---|
| 1 | S-4 | A | ATR(14)×2.5 替换固定止损：bp_ep +138.2%→+39.9%，MDD 恶化 | 独立重实现双规则对比回测 | ATR 版两腿收益改善且 MDD 不恶化、分年多数为正 → 翻案候选 |
| 2 | M2-UNLOCK-FILTER | B(升) | 解禁过滤无判别力 | 独立重实现解禁窗事件研究 | 解禁后窗负超额消失或不显著 → 翻案候选；注意 R19 系活闸，翻案也不自动动闸 |
| 3 | B4-TURNOVER-TILT | A | 换手率/成交额 tilt 池内无增量（stage-1 IC-0.0788/t-5.95） | 独立重实现池内增量检验 | tilt 增量转正且 CI 不含 0、分年多数为正 → 翻案候选 |
| 4 | TIMING-VOLTARGET-STAGE1 | B | 波动率目标覆盖层未过双阈 | 原脚本重跑（v6_research 在库）+防御断言 | 重跑与档案数字逐位一致→verified；不一致→升级 A 归因 |
| 5 | TIMING-VOLTARGET-STAGE2 | B | 同上 stage-2 | 同上 | 同上 |
| 6 | WEEKLY-FILTER-CHAN12 | B | 周线缠论过滤 FAIL | 原脚本重跑+防御断言 | 同 4 |
| 7 | WEEKLY-FILTER-CHAN3 | B | 同族 | 同上 | 同 4 |
| 8 | SECTOR-FILTER-CHAN12 | B | 板块缠论过滤 FAIL | 原脚本重跑+防御断言 | 同 4 |
| 9 | SENTIMENT-CYCLE-DAILY-ALPHA | B | 情绪周期日度 alpha 侦察阴性 | 原脚本重跑+防御断言 | 同 4 |
| 10 | BREAKOUT-PULLBACK-ENTRY | B | 突破回踩买点无独立正期望 | 独立重实现事件研究 | 回踩带 fwd 转正且 CI 不含 0、分年多数为正 → 翻案候选 |
| 11 | PULLBACK-DEPTH-TRADEABLE | B | 回踩深度档无判别 | 独立重实现事件研究 | 深度档单调性反转且分年稳健 → 翻案候选 |
| 12 | MANTOU-CHASE-LIMITUP | B | 涨停追入 standalone 无正期望 | 独立重实现事件研究 | 追入域 fwd20 中位转正且分年稳健 → 翻案候选 |

**阶段1 数据地基对拍结论**（2026-10-20，check_db_freshness 只读）：qfq 主库 1192.6 万行 MAX=20261019 ✅；stock_daily_meta 1730 万行 ✅；stock_minute_5 1.043 亿行 ✅；vipdoc 沪/深/北三市最新 20261019 ✅；factor_pit v2 最新期 20260630=法定披露滞后正常态；全库零 ❌。**复测可在当前单一真源上执行，无需先修数据层。**

**批次1启动条件**：待主人批准名单与判据草案（方案 Q4：判据跑前主人可见）；批准后每条先读原证伪档案实例化判据再跑，跑完逐条三分法回写 reaudit 台账。
