# PREREG · 选股类 Skill 补测批（2026-09-05，跑前钉死）

> 指令来源：主人 2026-09-05「不能按经验武断的判断，要全部测试后再说结论」。
> 纠偏对象：stage-1 的 25 个免测中，9 个"撞证伪档案"系先例推断非实测；
> 工具类里藏有可编码规则被略过（macd 脚本 crossover、aistockresearcher 内置 RSI、东财 4 配方）。
> 本批 = 全部物化实测；档案结论与新实测并列呈现，实测为二次实证而非复活依据。
> 尺子逐位复用 `skill_rules_prescreen_20260904.py`（t+1 开盘买、涨跌停/停牌作废、
> 持有 N∈{5,10,20}、名义 1 万整手、费用、冷却 10 bar、宇宙 4414 只、SC1/3/4/5）。

## 判定门禁（跑前钉死）
- 全史包（主窗 20160101 起）：n≥500 且 mean>0 且 t≥3 → candidate。
- **限窗包**（依赖 daily_basic 日度密集，20240101 起）：n≥300 且 mean>0 且 t≥3 → candidate(限窗)，必须标注"无全史证据"。
- 分钟抽样包：n≥300 同上，标注抽样口径。
- 近 5 年窗作稳定性视图。多重比较条款同 stage-1：candidate 仅登记待裁决，禁接线。

## 结构性不可测（数据/授权硬约束，非经验判断）
lingxi（需主人扫码授权+云端黑盒口径）；zhangle×2（平台铁律+纯接口无规则）；
trend-following（signal config 文件在 skill 目录与 D:\zcodesj 均不存在，结构性无信号）；
niuniu-quant（策略黑盒 CLI 无规则文档）；纯取数/绘图/工厂/爬虫类（无买卖规则的文档事实）。

## A. 缠论×5（此前撞「缠论择时全频段」档案免测——本批实测）
| 包 | 源 skill | 物化 |
|---|---|---|
| chan_1buy / chan_2buy / chan_3buy | chan-signal | 复用其 887 行引擎（包含处理/分型/笔 MIN_BI=4/中枢容忍 1%/MACD 背驰），qfq 数据喂入，一/二/三类买点分包统计 |
| chan_theory_bi5 | chan-theory | 同引擎 min_bi_length=5（其「笔≥5 根不共用 K 线」定义），三类买点合并 |
| chan_jing | chan-theory-analysis | 井论：下跌段 5 摆动低点 p1..p5，p5>p3 且 p5>p1=大井（一买）；否则 p5>p1 或 p5>p3=小井（二买），合并包 |
| chanlun_resonance | chanlun-stock-analysis | 多指标共振：KDJ(9,3,3) K 上穿 D 且 K<20 + RSI(14)<40 + CCI(14)<-100 + ADX(14)>25 |
| chanlun_areadiv | chanlun-technical-analysis | MACD 柱面积背驰：摆动低点对 (b,c) c 更低，|Σhist[c-5:c]| < 0.7×|Σhist[b-5:b]|（c 段面积小于 b 段） |

## B. ashare-short-term S00-S07（此前仅测低吸/二买子集）
| 包 | 物化（数据不可得项剔除声明） |
|---|---|
| st_R00 放量新高 | C2 巨量(3 日内 1 日 vol>2×vol20 或 3 日均量>1.5×vol20) + C3 连 3 日 close>MA5 + C4 3 日额>24 亿 + C6 创 52 周新高；C1-ST 宇宙内置；**C5 换手≤50% 限窗 2024 起加入（全史期剔除声明）** |
| st_R01 量能验证突破 | vol≥1.5×vol5 + close 破 10 日高 + 涨幅 3-8% + **换手≥3% 限窗** |
| st_R02 均线回踩 | 30 日涨幅>0 + close 距 MA20 ±2% + 5 日均量<0.7×vol20 + close≥MA20 |
| st_R03 涨停次日 | 当日涨停(≥9.8%) + 非一字板(open<涨停价)；封板时间/板块配合剔除声明 |
| st_R04 强势回调 | 10 日涨幅≥15% + 当日回调 1-3% + vol<0.7×vol5 + close>MA5 |
| st_R05 尾盘异动 | **分钟级批次**（14:30 后涨≥2%+尾量占 20%） |
| st_R06 缩量蓄势 | 5 日振幅≤5% + vol5<0.6×vol60 + close>MA20 + close 距 26 周低<20% |
| st_R07 板块补涨 | 当日申万 L1 涨幅前 10% 行业内：个股涨幅<行业均值一半 + close>MA20（行业日线 sw_industry.db.industry_kline_ths） |

## C. 23 策略剩余子集（此前撞档案免测）
| 包 | 物化 |
|---|---|
| s23_chip 筹码 | **限窗 2024 起**：换手率衰减模型自算筹码分布（daily_basic total_share+turnover_rate），获利盘<25% 且 70% 筹码价格宽度<20% |
| s23_kpattern K 线形态 | 锤子线(下影≥2×实体且上影≤实体) / 看涨吞没 / 启明星，任一成立（注意：与 9/2 档案的图表形态不同族，K 线棒形态未测过） |
| s23_qilong M007 平台突破 | 20 日箱体振幅<15% + 当日 vol>2×vol20 + close 创 20 日新高（与 9/4 box-breakout 参数差异实测，二次实证） |
| s23_ztnext M009 涨停次日 | 当日涨停→信号，t+1 开盘买（撞「打板次日开盘买」档案，二次实证） |

## D. 其余规则类/工具类藏规则
| 包 | 源 | 物化 |
|---|---|---|
| hotrank_tech | ths-hot-rank | MA5>MA10>MA20 + KDJ J<20 金叉 + volume_ratio>1.5（**限窗**；热榜历史数据不可得，∩热榜部分声明剔除） |
| brk_support | stock-breakout-analyzer | 破位确认：close 破 20 日最低且次日未收复（信号=回避；测信号后 N 日表现，**预期负=回避价值成立**，判定方向反转注明） |
| sixdim_excl | six-dimension-quant | 排雷反向对照：PIT ep<0（净利为负）组 fwd20 vs 全市场（**对照型判定：被排除组显著差=排雷价值成立**；商誉维度 factor_pit 不可得声明剔除） |
| aistock_rsi | aistockresearcher 内置 | RSI(14)<30 |
| macd_cross | macd skill 脚本 | MACD 金叉（无放量条件，与 macd_flow 区分） |
| em_volbreak / em_lowpe / em_strong / em_oversold | eastmoney-quant-stock-screening 4 配方 | **限窗**：涨幅≥3+量比≥2+PE≤50 / PE≤15+PB≤1.5+市值≥500 亿 / 涨幅≥5+换手≥10+市值≤100 亿 / 跌幅≤-5+换手≥2+PE≤30 |

## E. 分钟级批次（tdx vipdoc .lc1，抽样口径）
| 包 | 源 | 物化与抽样 |
|---|---|---|
| m_st_R05 | short-term R05 | 14:30 后涨幅≥2% 且尾盘量占全天≥20% → 次日开盘买 |
| m_intraday_break | a-share-intraday-breakout-engine | 9:35/10:00/10:30 分钟收盘破当日前高且量比>2 → 当日收盘确认次日开盘买（日线代理确认） |
| m_astock_morning | a-stock-analysis | 早盘 30 分成交额占全天≥30% → 次日开盘买 |
| 抽样钉死 | | 全宇宙每 5 只抽 1（按代码排序取模 5==0，约 880 只），窗口 20240101 起（分钟库覆盖探测后取最近可得），冷却 10 bar |

## F. 跑前修订（2026-09-05 运行中钉死，未出任何结果前修订）
1. **分钟窗口**：.lc5 本地实测深度=20260112~20260904（159 交易日），为硬约束非选择；分钟包 n≥300 & t≥3，标注"短窗单 regime=弱证据"。
2. **Part2 缠论参数**：单票实测引擎 90ms/次×470 次/票×1100 票≈13 小时不可行 → 修订为
   LOOKBACK=200、STEP=10、抽样 1/8（约 550 票）、4 进程并行（≈55 分钟）。
   偏差方向声明：步长 10 相对信号冷却 10 存在漏检（漏检减少样本量、不引入方向偏差=保守）；
   抽样 1/8 后 n 门禁降为 300。
3. **同日超额分解**（bench 脚本，判定纪律延伸）：全部包追加"信号 fwd − 同日全宇宙均值"
   的信号日聚类 t。candidate 判定升级为双门禁：尺子门禁 AND 超额门禁（ex>0 且 t≥2）。
   依据=stage-1/stage-2 教训（纸面正收益可被漂移与动量暴露解释）。

## 免责
零生产改动；全部为 skill 级研究否决器结论。撞档案包的实测结果与档案结论并列，不构成复活依据。
