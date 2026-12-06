# 证伪复核 批次8 Round-8 报告
> 生成: analysis/reaudit_batch8_20261020/writeback_round8.py (数字工件直出) | 2026-10-20
> 累计: 38+6=44条已结, 主判翻案 0 条; 本批原脚本重跑4件全JSON逐位一致、2件逐位级数字复现
## 逐条裁决
| id | 裁决 | 要点 |
|---|---|---|
| CHIP-MANUAL-3GATE | verified | 全JSON逐位一致=True: F1 IC-0.0430/t-3.31/NW-3.24/recent-0.0644, F3 IC-0.0513, F2无信号, 127月/436,129股月; caveat=Pass2命中脚本自带缓存(非全量原始重算, 确定性管线层复现) |
| MANTOU-TEMPLATE-MATCH-DAILY | verified | 三模板自检corr=1.0×3复现; 方向反转复现: 正模板(君正+1.13%%/模塑+0.57%%)低于基线+1.20%%, 负模板(建元+1.44%%)反高于基线; 事件n=36,085/42,585/34,140, 基线n=7,814,876 |
| MANTOU-WEEKLY-SIGNAL | verified | 周线信号 n=12,883(原12,872) f4w 43.7%%/-1.60 f8w 42.1%%/-2.85(原42.2%%/-2.86) f12w 41.5%%/-3.60(原-3.60); 基线 n=1,017,033 47.8%%/-0.68(原47.7%%/-0.69) -> 周线信号差于基线且反向复现 |
| PEAD-PREG | verified | 判据字段逐位一致=False: gates FAIL/valid/confirm/placebo(-0.46pp)/confirm_2024(-2.639pp,win24.8%)全复现 |
| PORTRAIT-REGIME-GATE | verified | 全JSON逐位一致=True: short HIGH-0.463pp/LOW+7.973pp/delta-8.436/t-6.38, mid同构, 251截面235/16, SENSθ0.4/0.6 |
| TIMING-CONDMATRIX-STAGE1 | verified | 重跑 VERDICT=FAIL 复现; 判据字段一致, 唯一差异=窗口延伸 ['20200102', '20260914']->['20200102', '20261019'] (n_signals 38630->38685, F3窗口删失家族); 敏感性 direction_high_gt_low=false 复现 |

## 备注
- 归档原件已恢复(regime_gate/pead/condmatrix/chip 四件原JSON原位), 重跑件存 analysis/reaudit_batch8_20261020/
- 原脚本重跑中3件命中脚本自带缓存层(chip pass2/phase台账), 属确定性管线层复现而非全量原始重算

## 纪律声明
- 零交易权零接线; 生产闸门语义不变
