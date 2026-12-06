# 全量测试报告(2026-10-23, 主人「全量测试」令)
====================================================================
范围=本流(十段「继续」令)全部改动 + 系统在役验收命令全件。零代码改动, 纯验收。

## A组: 本流自建测试(全绿)
| 项 | 结果 |
|---|---|
| 本流触及文件 py_compile 组检(10文件) | ✅ 10/10 |
| 回灌ST板限过滤器(日期分段)回归 | ✅ 10/10 |
| dsr_gate gate_verdict(含相对模式+R0锚) | ✅ 8/8 |
| 引擎 get_price_limit 规则单测 | ✅ 13/13 |
| 引擎 selfcheck 全链路(workbuddyspace) | ✅ run_ok/run_signal_ok/three_perspective 全True |

## B组: health_check_daily 系统巡检 → **结论 ERROR(1) + WARN(3), 其余全OK**
- ✅ 全绿面: attribution_closed_loop/verification_feedback/limit_up_patterns(patterns_max=20261022)/闸门冒烟10PASS/westock真值21只/宪法三文件✅/PIT弃用隔离PASS/qfq写库守卫全绿(脏行率0)/磁盘528GB/链锁无锁
- ❌ **ERROR schtasks失败18(近7天)**: 时间戳全部集中于**已知事故窗**——10/22 22:56 补跑波拒绝×3(0x800710E0: AddPositionWatch_1400/LimitDownBackfill_2235/LowConsolSignal_2230=机器恢复窗StartWhenAvailable被拒)+ActExclShadow_2320 23:20(0xC000013A控制台关闭)+10/18 ArtifactFreshness_SUN2030 rc=1——**非本流改动引入**(本流触及文件均非这些任务载荷)
- ⚠️ WARN: cron漏派发6(应用未运行窗, 同事故夜)/AddPositionWatch路径引号(已在案报备)/panel_v6截面落后1d
- **实锚数据缺口1项**: limit_down_risks MAX=20261021(qfq MAX=20261022)——10/22 大跌回填被 22:56 拒绝波吞掉; **自愈路径在案**(SOP169②区间语义: 今晚22:35槽 MAX+1→qfq MAX 幂等续补, 无需人工), 明晨 health 复检应清除

## C组: 在役验收命令(全绿)
- l0_system_health: **PASS 10/FAIL 0**(三层链路全部正常)
- check_db_freshness: ✅ 全部副本白名单+qfq冻结副本零引用
- tests/test_constitution_mechanism: **ALL PASS 5/5**

## 汇总
- 本流改动回归: **零失败**(33+用例+10文件编译+引擎selfcheck)
- 系统在役: l0/新鲜度/宪法机制全绿; health_check 唯一ERROR=10/22事故夜残留(已知签名+自愈路径在案+非本流引入), 今晚22:30/22:35/23:20自然槽重跑后明晨应转绿; limit_down 10/22 缺口今晚自愈
- 待观测: 明晨 health_check_daily 复检=本报告判定的自然A/B