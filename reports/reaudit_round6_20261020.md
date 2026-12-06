# 证伪复核 批次6 Round-6 报告
> 生成: analysis/reaudit_batch6_20261020/writeback_round6.py (数字工件直出) | 2026-10-20
> 累计: 26+4=30条已结, 主判翻案 0 条, 原档计算bug 1起(F7), M3脚本失存3起, 审计发现 F1-F9
## 逐条裁决
| id | 裁决 | 要点 |
|---|---|---|
| ENGINE-B2-PULLBACK-R31 | verified_with_caveat | 核心经济学四项复现: 事件均值 +0.41%(原+0.37%)/胜率 44.7%(原43.9%)/全池基准 +0.88%(原+0.86%)/超额 -0.47pp(原-0.49pp); 中位 -1.34%(原-1.74%); 分年正占比 64%(原43%); caveat=事件数 131201 vs 原16,706(8x), R31提示器含未存档额外口径(M3注记), 口径差不翻转'无超额增量'结论 |
| ETF-MOM-ROTATION-L3 | not_reproducible | 原档标注'可复跑'的 tmp/l3_etf_quicktest_20260925.py 已被tmp清理删除(M3实锤第2起); 数据源(vipdoc ETF日线)仍在库, 轮动规则(ETF宇宙/动量窗/再平衡)未在档案存档, 重建须先从报告反推; 留批次7+ |
| MONTHLY-TOP-Z2S-LOOKAHEAD | verified | 该条本身即前视缺陷自纠档案; v2脚本内'锚=信号日当日收盘,窗=35已完成月末+运行月运行收盘'代码与档案描述逐字对应, PIT修正工件在库; 75->12事件蒸发+J1J2双FAIL的数字属已登记结论 |
| REGIME-MOM-IDENT | not_reproducible | tmp/regime_disp_recon.py 已删(M3第3起); '四个事前变量'定义未存档, 无法重实现; 原档判词(56样本=多重检验噪声域)本身已含自我否定, 复测价值低 |

## M3 脚本失存台账(累计)
- #1 PD-034 原脚本(历史); #2 l3_etf_quicktest_20260925.py(本轮); #3 regime_disp_recon.py(本轮); 另 S-4 generator(批次1)、EBB/ENTRY-DAY 事件集未存档若干
- 模式: tmp/ 目录清理是失存主因; '可复跑'标注不等于脚本在库

## 纪律声明
- 零交易权零接线; 生产闸门语义不变
