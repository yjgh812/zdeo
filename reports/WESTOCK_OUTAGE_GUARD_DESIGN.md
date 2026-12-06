# A1 westock 断供降级守护设计稿（2026-09-06）

> **裁决边界**（主人 9/6）：腾讯自选股模拟盘非实盘，可以买卖测试；断供自动兜底=告警+自动直跑。
> **物理约束**（不可违反）：westock API 断供期间无法下单（API 不可用）；"自动兜底"只能在**恢复后**执行。
> **铁律不变**：一切买卖走 trade_executor 唯一入口（双层防线）；-8% 硬止损 S-5 触发即执行（宪法 §10.2 本就自动）。本守护不绕过 executor，而是补齐"断供→恢复→执行"链。

## 目的
断供期间止损保护不裸奔；恢复后累积止损清单一次性 flush，不隔夜、不遗漏。

## 五状态机
```
[OK] westock 真值可读
  └─health 探针每 30 分钟（或挂 14:30）探测 → 真
[OUTAGE_DETECT] 探针失败
  ├─ notify 强告警（level=error，重复 3 次防吞）
  ├─ 生成本地止损清单：qfq 最新收盘 × data/positions_latest.json 持仓快照 → 逐只算 -8% 触发线 → 列出当前浮亏≤-8% 的清单（如有）
  └─ 自动尝试 token refresh（westock_oauth.py 的 refresh_token 路径，非 PKCE 交互）
[REFRESH_OK] refresh 成功 → 真值恢复 → flush 累积清单（见下）
[OUTAGE_HOLD] refresh 失败 → 持续告警 + 等待人工重签（PKCE 交互）→ 恢复后 flush
[RECOVERY_FLUSH] 真值恢复
  ├─ 重新读 westock 真实持仓（对账本地快照差异，如实标注）
  ├─ 对累积清单中仍触发 -8% 的标的 → trade_executor sell --source stop_loss_s5（双层防线走完）
  ├─ notify 汇报 flush 结果（成交/未成交/对账差异）
  └─ 回到 [OK]
```

## 接口设计
- 新脚本 `westock_outage_guard.py`（D:\zcodesj，生产路径）
  - `--probe`：单次探测+状态机推进（挂 14:30 cron 或独立 schtasks 每 30 分钟）
  - `--dry-run`：模拟断供（token 置空）走完整链路验证（模拟盘授权可测）
  - 状态持久化：`data/westock_outage_state.json`（last_probe_at/status/pending_stoploss_list/recovery_attempts）
  - fail-closed：qfq 不可读或持仓快照缺失 → notify 标注"无法生成本地清单"，不伪造

## 验收（模拟盘可买卖测试）
1. `--dry-run` 模拟断供：token 置空 → 探测失败 → notify → 本地止损清单生成（基于真实持仓+qfq）→ refresh 尝试
2. 恢复模拟：手动 refresh 成功 → flush 累积清单 → executor 执行 → 台账落库
3. 全链 exit 0 + 对账零差异

## 边界与停止
- 本地止损清单**仅 -8% 硬止损 S-5**（铁律自动执行类）；其他卖出（趋势/R5 周期）仍须主人裁决，不在自动 flush 范围
- 连续 2 日无法恢复 → 升级人工介入，不蛮干
- 守护脚本失败不得影响主链（fail-open 不阻断 14:30 其他步骤）

## 依赖
- qfq 库（独立于 westock，断供时仍可读）✓
- data/positions_latest.json（09:10 链每日写）✓
- westock_oauth.py refresh 路径（既有，验证是否可无人化）
- trade_executor sell --source stop_loss_s5（既有，双层防线）
