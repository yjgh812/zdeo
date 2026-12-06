# 证伪复核 批次4 Round-4 报告
> 生成: analysis/reaudit_batch4_20261020/writeback_round4.py (数字工件直出) | 2026-10-20
> 累计: 19+4=23条已结, 主判翻案 0 条, 原档计算bug 1起(F7), 谱系/工件缺陷 F1-F9
## 逐条裁决
| id | 裁决 | 要点 |
|---|---|---|
| BREAKOUT-MIDPOS | verified | 三带事件日聚簇t: low -5.54 / mid -9.47 / high -5.88 (原-5.85/-8.86/-6.16); mid n=90564 win 43.7%/mean +0.10% (原87,548/44.0%/+0.27%); 同带增量 -1.85pp/t-16.4 (原-0.235pp/t-16.56, t吻合幅度差=对照日定义微差caveat); 三带全负+无位置甜点复现 |
| EMOTION-PHASE-V2-NEXTDAY | verified | ebbing n=115/healing n=216 (原112/209); 次日上证 -0.02% vs +0.10%, MW-U双侧p=0.19=无判别力复现; 次日炸板率 ebbing 31.13%(与原31.13%逐位同) vs healing 29.79%, p=0.16 方向正确未过线复现 |
| ENGINE-B-HIGHPOS-BREAKOUT | not_reproducible | evidence字段全空=事件池(RISING-STOCK-PLAN)定义未存档, 无从独立重实现; M3登记; 高带突破方向已被本批次BREAKOUT-MIDPOS三带全景独立覆盖(high带t-5.88负) |
| TEXTBOOK-BS-POINTS-20261003 | verified_with_caveat | 三断言FAIL方向全复现: 周线MACD金叉+5上10 win 42.3%(n=20619, 原n=19,171/42.8%)低于基线47.1%; 支撑缩量长下影 win 45.6% 无边际(原47.2%); 低位阳包阴 win 49.2% vs 基线47.1%=零alpha级(原50.3%/49.0%); caveat=子断言n谱系差异大(F9原档跑在已失考本地副本+共享去重变量+本测未剔ST), 方向判定不受影响 |

## 审计发现 F9: 教材条目原跑数据源失考
- tmp/framework_crosscheck_tests.py 指向 D:/zcodesj/data/dragon_quant_qfq.db 本地副本, 该件已在qfq单一真源合并清理中删除 -> 原档数据快照不可考
- 本测改用wb单一真源重实现, 三断言FAIL方向全部复现; 子断言n差异(长下影6.6x/阳包阴6.9x)归因=副本 vintage+共享去重变量+未剔ST, 不影响方向判定

## 纪律声明
- 零交易权零接线; 生产闸门语义不变
