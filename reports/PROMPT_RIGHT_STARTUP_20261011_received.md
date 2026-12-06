# PROMPT-RIGHT-STARTUP-20261011（原文归档·操作性章节全文照录）

> 🔴 归档注记(2026-10-11 zcode): 本件为主人对话内联粘贴(无附件文件), v1.1 完整自包含版。本归档照录全部操作性章节(定义代码/统计方法/输出物/验收/红线/执行命令/速查); 叙述性段落以摘要保留, 完整原文见主人 2026-10-11 消息。
> 配套审计=reports/PORTRAIT_ZONE_IDENTIFY_audit_20261011.md §七(到件补审)。

## 提示词头
```
提示词编号：PROMPT-RIGHT-STARTUP-20261011 | 版本：v1.1 | 生成日期：2026-10-11
适用对象：zcode / 任何接入屠龙画像系统的 AI agent | 工作目录：D:\zcodesj
前置阅读：portrait_system_brief_for_ai_20261011.md、PORTRAIT-AUDIT-20261011-SINGLE、PORTRAIT-PROB-LEARN-20261011-V2、PORTRAIT-ZONE-IDENTIFY-20261011-V2
状态：正式交付，可直接执行
```

## 任务(§一)
> 在 A 股全宇宙(2012-01-01 至今)，寻找"右侧启动买点"，结合画像系统全部特征做条件概率统计，产出可用于构建"可介入买卖点体系"的数据依据报告。**这不是建模任务，是统计任务。** 不训练新模型，不复活已证伪特征面。

## 硬约束(§二)
- 数据: 全宇宙含已退市(防幸存者偏差); 价格源=dragon_quant_qfq.db 只读; 画像源=universe_portrait_latest.json/winner5; 财务=portrait_pit_dims_daily.db(PIT铁律, 禁factor_daily)。
- PIT 六条: T日信号只用T收盘前数据/结算T+1起/概念板块PIT/财务PIT/退市保留/上市<60日单列。
- 质量闸: qfq_max_date==expected 否则SKIP; 停牌剔留痕; 除权失真单标; 维度缺失>5%整批SKIP。

## 右侧启动操作化定义(§三, 与 ZONE-IDENTIFY-V2 §3.2 逐字同源)
```
右侧启动 = 底部结构 ∧ 趋势转折 ∧ 量能确认 ∧ 价格突破 ∧ 非禁区
def is_right_startup(row):
    return (
        row["trend"] in ("空头", "震荡") and row["pos250"] < 50
        and row["ma20_up"] and row["close"] > row["ma20"]
        and (row["ma20"] > row["ma5"] or row["close"] > row["ma60"])
        and 1.0 <= row["vr120"] < 1.5
        and row["vol"] > row["vol_ma5"]
        and 0 < row["ret20_pct"] < 20
        and row["bias20_pct"] < 15
        and not row["blowoff"]
        and row["bias20_pct"] < 20
    )
```
六子类型: R1底首(pos250<30)/R2中位(30-50)/R3缩量(vr<1.2)/R4放量(1.2-1.5)/R5涨停启动(w_zt_today)/R6主线(w_mainline>=2)。**铁律: 分开统计禁混池。**

## 特征映射(§四)
线B 12维(trend/ma20_up/pos250/off250_lo/vr120/vol20_pct/fresh/blowoff/price_band/ret20_pct/bias20_pct/px) + winner5 五维(w_mainline/w_stage/w_posband/w_zt10/w_pop; **只作呈现分组禁参与定义或筛选**) + 环境维(gate_A/gate_C/四格/market_pos40_ratio/market_up20_ratio/market_amount_pct)。

## 统计方法(§五)
七元组统一口径: 绝对+超额双报/阈值>0,5,10%/窗fwd5-10-20-60/毛净双版/全样本+分年+OOS两窗/T+1开盘结算。基准先行(无条件+分层)。稳定性五关(n>=30/跨窗2同向/跨年3不反号/跨市值一致/参数±10%不变)。可交易化九步(剔一字板/停牌/ST/次新<60日/额<5000万, 扣费0.1+0.1+滑点0.2小票0.5)。多重比较: Bonferroni+FDR q=0.05, 未过=待验证禁入体系。块bootstrap: 日期聚类block5×1000, lift 95%CI 跨0不显著。

## 输出物(§六)
data/right_startup_signals.parquet + stats/stability/tradability 三个json + reports/right_startup_stats_20261011.md(15节含买卖点体系建议与已证伪红线对照)。

## 验收(§七)与红线(§八)
验收十项(PIT/定义可复现/基准全/统计全/五关/FDR后显著/净lift>0/OOS同向/不触证伪清单/可复现)。
已证伪禁复活12条(线A v1 falsified#49/五维收紧OOS FAIL/POS域G1反转/四维收紧/裸回踩-0.69pp/爆量追涨中位-8%/乖离20%/急追裸突破接飞刀/线A影子分消费/五维标签做闸/DBD-GRU自研LSTM Kronos/筹码面情绪面终审前禁)。
纪律红线8条(前视/幸存者/样本内当结论/无多重比较/无可交易化/手改画像生成物/画像产物接交易链/影子期当结论)。
输出红线3条(名称(代码)紧邻式/verify_stock_names必过/七元组缺失禁入报告)。

## 执行步骤(§九)
```
python analysis/right_startup_data_prep.py --start 2012-01-01 --end 2026-10-11
python analysis/right_startup_base_rate.py --start 2012-01-01
python analysis/right_startup_mark.py --output data/right_startup_signals.parquet
python analysis/right_startup_stats.py --input data/right_startup_signals.parquet
python analysis/right_startup_stability.py --five-gates
python analysis/right_startup_tradability.py --exclude-limit-up --exclude-suspended --exclude-st --cost 0.4
python analysis/right_startup_multiple_testing.py --method fdr --alpha 0.05
python analysis/right_startup_bootstrap.py --block 5 --n 1000
python analysis/right_startup_report.py --output reports/right_startup_stats_20261011.md
python tools/check_portrait_permissions.py && python verify_stock_names.py reports/right_startup_stats_20261011.md
```

## 交付标准(§十)与速查(§十一/§十二)
一句话交付=全史全宇宙PIT合规可交易化多重比较五关的条件概率报告; 七元组/五关/可交易概率/仓位映射(<50不介入…>65满仓40%)/五禁区表。
