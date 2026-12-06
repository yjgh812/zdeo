# A4 cron 派发失败告警+自动直跑兜底设计稿（2026-09-06）

> **裁决**（主人 9/6）：告警+自动直跑兜底（模拟盘环境，非实盘无风险）。
> **现状**：22:00 链已有首验任务（automation-2207413d，9/5 建），检测到未触发时告警+提示补齐命令待主人确认；本设计推广到 09:10/14:30，且升级为"告警+自动直跑"。

## 目的
派发静默失败（9/3-9/4 事件多次）当日发现+当日补齐，不隔夜。

## 设计

### 检测点
挂 08:00 盘前二合一（automation-db794e97）末尾新增"昨日 cron 健康核对"段：
1. CronList 取昨日应触发的三任务 runCount/lastRunAt：
   - 09:10（automation-b1a67387）
   - 14:30（automation-0acd37ab）
   - 22:00（automation-462607b7）
2. 判定：lastRunAt 不在昨日对应时段（±30 分钟）=派发失败
3. 失败处理：
   - notify 强告警（title="cron 派发失败：<任务名>"）
   - **自动直跑兜底**：对失败任务，立即执行其等价命令（不重派 LLM 会话，直接 subprocess 跑脚本——22:00=daily_chain_update、09:10=盘前十一合一分解后关键脚本、14:30=stop_loss+holding_period_check）

### 自动直跑的边界
- 22:00 链兜底=直跑 `python daily_chain_update.py`（幂等，9/6 实弹验证过 9 分钟全绿）
- 09:10 兜底=直跑关键子环节（health_check + 白名单生成 + 闸门扫描），**不重演 LLM 盘前简报**（那是会话产物，直跑只补数据层）
- 14:30 兜底=直跑 `stop_loss_executor.py --execute` + `holding_period_check.py --execute`（模拟盘授权可买卖）
- 直跑结果 notify 汇报，不替代当日正常会话（会话仍按 cron 跑，直跑只是补数据）

### 失败模式与降级
- CronList API 不可用 → notify 标注"cron 健康核对未执行"，不伪造
- 直跑脚本失败 → exit 非零如实上报，不重试蛮干
- 多任务同失败 → 按依赖序直跑（22:00 链先于次日 09:10）

## 验收
1. 人为禁用 09:10 任务一日 → 次日 08:00 告警命中+直跑补齐+台账对账
2. 22:00 未触发 → 次日 08:00 告警+直跑 daily_chain_update+验证块 19/19

## 边界
- 只兜底"派发失败"（lastRunAt 缺失），不兜底"派发成功但脚本失败"（那是脚本侧 fail-closed 的事）
- 直跑不绕过任何闸门（stop_loss/holding_period 都走 executor 双层防线）
- 连续 3 日同任务派发失败 → 升级主人人工排查 cron 系统
