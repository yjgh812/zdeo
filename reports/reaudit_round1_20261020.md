# 证伪复核 批次1 Round-1 报告
> 生成: analysis/reaudit_batch1_20261020/writeback_round1.py (数字全部从工件直出) | 2026-10-20
> 方案: reports/falsified_conclusion_reaudit_plan_20261020.md | 普查: reports/reaudit_stage0_census_20261020.md
## 结果总览
- 批次1受理 12 条: verified 7 / verified_with_caveat 2 / deferred_batch2 3 / in-flight 0
- 翻案(overturned): **0 条**
## 逐条裁决
| id | 裁决 | 方式 | 要点 |
|---|---|---|---|
| BREAKOUT-PULLBACK-ENTRY | verified_with_caveat | original_rerun_pinned_window | 窗口钉死20160904-20260910重跑, 逐位一致=False; 差异=前视删失边缘效应(原跑数据止于20260910, 末端事件fwd20不可观测被删失: 事件 291628->294930); 全部判据保持: 配对增量 2.656->2.646pp(t48.9->49.1), 回踩臂 +0.46%->+0.42%/日聚t -2.17->-2.29 |
| M2-UNLOCK-FILTER | verified | independent_reimpl | 四维复现: Q1 -0.116%/Q5 -2.218%/日聚t {'n_days': 1190, 't': -7.82, 'mean': -2.201}/Spearman -0.1063 vs 原档 -0.16%/-2.27%/t-8.46(1356日)/-0.101; n=18144(宇宙前缀微差) |
| MANTOU-CHASE-LIMITUP | verified | independent_reimpl | n=130030 涨停日收盘追入fwd20中位 -3.33%/hit 0.420; 次日开盘追入中位 -5.34%; 负期望中位域命题复现(mean +3.02%=右尾, 与已知右尾结构一致) |
| S-4 | verified | claim_vs_artifact | 四个声明数字与工件逐位吻合: bp_ep +138.2%/MDD-22.5 -> atr25 +39.9%/MDD-31.4; ml +250.8% -> atr25 +164.8%; generator脚本全库失存(工件发现F4), artifact-vs-data级重跑留批次2 |
| SECTOR-FILTER-CHAN12 | verified | original_rerun_current_cache | claim级复现: rerun inc -0.28pp/t-2.09(n=3696) vs 原 inc +0.03pp/t+0.28 -> '无正增量'判死成立; chan缓存谱系漂移=原数字不可逐位复现(工件发现F2) |
| TIMING-VOLTARGET-STAGE1 | verified | original_rerun_extended_window | claim级复现: rerun P1 sharpe_diff -0.273 FAIL + P2双半负 FAIL vs 原 P1 -0.222 FAIL; runner窗口随数据尾漂浮(eval 1296->1371天,prereg终点未被钉死)=工件发现F3; 逐位一致=False |
| TIMING-VOLTARGET-STAGE2 | verified | original_rerun_extended_window | claim级复现: grid[0] uplift -0.221->-0.231(仍负); 窗口漂浮同F3(eval 1307->1382天); 逐位一致=False |
| WEEKLY-FILTER-CHAN12 | verified | original_rerun_current_cache | claim级复现: rerun inc -0.67pp/t-3.32(n=1726) vs 原 inc -0.10pp/t-0.75 -> '无正增量'判死成立; chan缓存谱系漂移=原数字不可逐位复现(工件发现F2) |
| WEEKLY-FILTER-CHAN3 | verified_with_caveat | original_rerun_current_cache | 主判据(过滤无显著增量)复现: rerun inc +0.11pp/t+0.47 ns(n=2102) vs 原 inc -0.43pp/t-0.53(n=125); 新缓存下绝对档翻正(h5 filtered +1.66% vs 原-2.51%)=chan缓存谱系漂移(9/9原pkl失存,现pkl为10/20夜链重建), 非判死依据; 另'chan3脚本失 |
| B4-TURNOVER-TILT | deferred_batch2 | - | stage-1 IC-0.0788/t-5.95系121月大n多年稳健统计; 重测需换手因子历史矩阵重建 |
| PULLBACK-DEPTH-TRADEABLE | deferred_batch2 | - | R2三口径侦察判死; 重测需swing枢轴识别口径逐字重建 |
| SENTIMENT-CYCLE-DAILY-ALPHA | deferred_batch2 | - | 双prereg判死结构完整(v2指纹f679a9da/v3指纹eee84e6b)+样本外反转在案; 重跑需重建250日情绪台账管线 |

## 审计发现(独立于单条裁决)
- F1 复测纪律自证: M2 独立重实现首跑即犯日期格式错位(解禁表YYYY-MM-DD vs qfq YYYYMMDD), 由自检指标异常(聚类日=11天)暴露后修复——复现测试价值再实证
- F2 chan 缓存谱系漂移: chan_signals_v2.pkl 由夜链滚动重建(现件=10/20 02:26), 9/9 原件失存 → 缠论三条证伪的原数字不可逐位复现, claim 级可验且全部成立
- F3 窗口/删失家族缺陷(两例): voltarget runner 窗口随数据尾部漂浮(eval 1296->1371/1307->1382天, prereg 终点未被 executor 钉死); breakout 窗口虽钉死但末端事件 fwd20 前视删失随数据延伸解除(事件 291628->294930)——两例均不改变判据方向, 但'原数字逐位复现'需要数据快照冻结
- F4 S-4 的 AB generator 脚本全库失存(工件 CSV/JSON 在), artifact-vs-data 级重跑需先重建 harness
- F5 'chan3 脚本失存'疑云解除: weekly/chan3 = 同一 runner 的 --types buy3 参数化, census 的 M3 嫌疑降级为路径漂移
- F6 系统性缺口维持: 87/113 条证伪无 CI/置信表述(FDR 纪律晚于大多数证伪), 复核报告中 t 值均为日度/月度聚类口径

## 对生产链的含义
- 零翻案 + 全部 claim 级复现 = 批次1 未发现'错杀', 现行闸门/判死语义不变, 无任何接线动作
- F2/F3/F4 属工件谱系缺陷(不影响结论方向), 修复呈请: ①prereg runner 窗口钉死检查 ②关键缓存 pkl 按日期快照存档 ③证伪档案补 generator 脚本归档
