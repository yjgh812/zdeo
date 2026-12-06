# PREREG · 选股类 Skill 全量测试（2026-09-04，跑前钉死）

> 指令来源：主人 2026-09-04「全部测试一遍」。
> 任务：对本地全部选股类 skill 做胜率测试。铁律8 顺序 = 先证伪档案比对，撞车免测，
> 幸存/边界者以本预注册钉死物化定义后跑无前视回测。
> 引用档案：`PROJECT_BOUNDARY.md §3`、`data/falsified_rules.json`、
> `reports/PULLBACK_ENTRY_SPEC_20260826.md`（BT-FAIL-005）、
> `reports/VBT_HOTSPOT_PRESCREEN_20260828.md`（45 组 OAT + S7 MA 交叉 12 组全亏）、
> `reports/CHIP_FACTOR_IC_VERDICT_20260827.md`（筹码选股证伪）、
> `reports/PREREG_CLASSICAL_PATTERNS_20260902.md`（尺子与判定门禁口径来源）。

## 1. 盘点结论（28 个候选 + 屠龙内部组件）

### 1a. 免测·直接撞证伪档案（9 个）
| skill | 撞车条目 |
|---|---|
| chan-signal | 缠论择时全频段（§3 黑名单） |
| chan-theory | 同上 |
| chan-theory-analysis | 同上 |
| chanlun-stock-analysis | 同上（主框架缠论） |
| chanlun-technical-analysis | 同上 |
| a-share-intraday-breakout-engine | 横盘突破ML独立选股判死(8/23)+hotspot判死(8/29)+打板次日开盘买判死 |
| ths-hot-rank | hotspot「追当日最强主线=最大亏损源」(8/29)+打板族 |
| ashare-short-term-trading | S00 放量新高/S 涨停打板子集撞 hotspot+打板+追高（R7 同机理）；28 条规则中另有低吸/二买子集归入 PACK-B/C 口径覆盖 |
| stock-analysis-23 的 M003/M022/M006/M007/M009 | 筹码选股证伪(8/27)+经典形态判死(9/2)+平台突破判死(8/23+9/4)+涨停板分析撞打板 |

### 1b. 免测·无规则可测（10 个数据工具/接口/工厂）
macd、niuniu-quant、eastmoney-quant-stock-screening（查询工具，6 示例配方中「放量突破」撞 hotspot 族）、
a-stock-kline-analyzer、stock-analyzer、a-stock-analysis、aistockresearcher（内置 RSI/MACD 仅为 demo）、
advanced-financial-ml（ML 工程 SOP，已 disable）、skill-quant-factor-skill-factory（元工具）、iwencai-data-extractor（爬虫）

### 1c. 免测·决策框架类无可编码信号（3 个）
stock-breakout-analyzer、six-dimension-quant、trend-following-workflow（信号在外部 config，文档内仅仓位约束；其自称「胜率~64%/年化200%+」自注「理想成交模型」不作数）

### 1d. 免测·禁用平台/黑盒（3 个）
zhangle-a-share-paper-trading、zhangle-query-indicator（涨乐族，主人明令唯一模拟盘=westock practice_190）、
lingxi-smartstockselection（需扫码授权+云端黑盒回测，过不了 qfq/PIT 对账）

### 1e. 非第三方测试对象（屠龙内部组件，已有自身验证体系）
trend-win-pattern-analysis ≈ trend-filter-stock-selection（规则已在 v375 管线内落地）、
strong-stock-dip-scan、limit-up-continuation-morning-deploy、a-share-trading-playbook（决策框架）、
dragon-*/tulong-* 全系。23 策略剩余指标中 M001/M005 均线择时撞 VBT S7（MA 交叉 12 组全亏），
M004/M010/M021 量价资金子集并入 PACK-E。

## 2. 幸存/边界候选 → 5 个规则包（物化定义，跑前钉死）

**统一语义**：全部条件只用截至信号日 t 的历史（rolling 后 shift(1) 语义或天然滞后项）；
信号日收盘确认 → t+1 开盘买入；持有 N∈{5,10,20}。冷却 10 bar/包。

### PACK-A `trend_quality`（源：stockanalysispro，GMMA+一目+ADX）
- A1 流动性：amount_ma20 ≥ 1.0 亿元（amount 原始口径，非 qfq 复权价折算）
- A2 ADX(14) > 20 且 DI+ (14) > DI- (14)
- A3 GMMA 多头：min(MA3,MA5,MA8,MA10,MA12,MA15) > max(MA30,MA35,MA40,MA45,MA50,MA60)
- A4 一目：close > max(senkou_a, senkou_b)（云值天然滞后 26 期，无前视）且 tenkan(9) > kijun(26)
- 撞车声明：与 VBT S7「MA 交叉择时 12 组全亏」条件不同（S7=交叉驱动买卖时序；本包=多头排列作选股过滤器），引用作反向先验。

### PACK-B `dip_pullback`（源：trend-dip-checker，强势回调低吸）
- B1 MA20 上行：MA20 > MA20[5 bars ago]
- B2 多头排列：MA5>MA10>MA20 且 close 距 MA20 偏离 ≤ +20%
- B3 回调窗：close / max(high,20) - 1 ∈ [-15%, -5%]
- B4 缩量：vol_ma5 ≤ vol_ma60 × 0.60
- B5 企稳（无前视代理）：close ≥ min(low, 5)（不创 5 日新低）
- 撞车声明：BT-FAIL-005（回踩确认入场 fwd10≈-196bp）证伪的是「突破后回踩确认追高」；本包无突破事件前提、买点为趋势中缩量回调企稳。引用作反向先验，若结果为负即并入同族关闭。

### PACK-C `second_buy`（源：a-share-second-buy-research，二买再启动）
- C1 前置段：过去 20 bar 内存在 bar j 满足 close[j]/close[j-1]-1 ≥ +8% 且 vol[j] > 1.5×vol_ma20[j] 且 close[j]>open[j]
- C2 缩量回调：close / max(high, 自 j 以来) - 1 ∈ [-10%, -0%]，且 vol_ma5 ≤ vol_ma20 × 0.75
- C3 再启动（信号日）：close > MA20 且 MACD 金叉（DIF 上穿 DEA，即 dif>dea 且 dif[-1]≤dea[-1]）且 vol > 1.1×vol[-1]
- 撞车声明：与 BT-FAIL-005「三确认参数越严越差=追确认即追高」同族风险最高的一包（三条件确认再启动），如实标注；测出负即归档。

### PACK-D `factor_invest`（源：factor-investment，日线五条件）
- D1 MA5>MA10>MA20；D2 close>MA60；D3 vol > 1.5×vol_ma20；D4 close>MA5；D5 RSI(14)∈[40,75]
- 剔除声明：原 skill 含竞价条件（日内数据），日线尺子不可测，prereg 声明剔除，仅测日线子集。
- 撞车声明：均线多头与 S7 反向先验同 PACK-A 声明。

### PACK-E `macd_flow`（源：stock-analysis-23 的 M010+M004 量价子集）
- E1 MACD 金叉（DIF(12,26) 上穿 DEA(9)）
- E2 放量：vol > 1.5×vol_ma20
- 剔除声明：资金流维度（主力净额）日线库无该字段，剔除；本包仅代表「金叉+放量」共振。

## 3. 尺子（逐位复用 classical_pattern_prescreen.py）
宇宙=industry_map_ths∩board_ok∩name_ok（主板+创业板，剔 ST/科创/北交所/次新由 name_ok/board_ok 语义承载）；
数据=dragon_quant_qfq.db stock_daily_meta_qfq（20151001 暖机 ~ 20260904 终点）；
t+1 开盘买入（停牌/开盘涨停=作废）；跌停拦卖次 bar 重试≤10；单笔名义 1 万元整手；
佣金 max(万2.5, 5元)+卖印花税 0.05%。自检 SC1/SC3/SC4/SC5 同源（SC1 对本批=全部 rolling 条件 shift(1) 结构断言+SC3 手工对账 3 笔+SC4 持有期 sanity+SC5 入场 bar=t+1）。

## 4. 判定门禁（跑前钉死，主窗 2016-01~2026-09）
每包×N：n≥500 且 mean>0 且 t≥3.0 → `candidate`；否则 `falsified`。
近 5 年窗（20210828 起）作稳定性视图不参与判定。
**多重比较诚实条款**：5 包×3N=15 个判定同批产出，任何 candidate 需在报告中标注多重比较风险，
不直接立项、不接线生产；翻案/立项需独立预注册。

## 5. 免责边界
本测试为研究层否决器结论；不改变生产组合、白名单、闸门。负结果按 skill 族归档，
正结果仅登记 candidate 待主人裁决。
