# 全维度系统测试汇总 + qlib_bin 跨域重建事件呈请（2026-10-12 00:xx）

## §一 测试矩阵（10 项）

| # | 项 | 结果 |
|---|---|---|
| 1 | health_check_daily | **WARN 通过**（数据/闸门/备份/守卫/宪法段全线 OK；2 良性 WARN：cron 簿记滞留 5 条——同报告内产物探针全 OK 证为纯簿记层；死链锁自愈） |
| 2 | l0_system_health | **10/10 ALL PASS** |
| 3 | tests/test_constitution_mechanism | **T1-T5 ALL PASS** |
| 4 | naked_trade_audit 20261009 | **gated=1 naked=0 合规 100%** |
| 5 | check_portrait_permissions | **PASS rc0**（三源 asof=20261009 互差 0；manifest 防手改过） |
| 6 | check_db_freshness | **✅** |
| 7 | v4 --date=20261009 端到端 | **exit 2 = basis 闸拦截**（见 §二，闸 fail-closed 工作正常=发现事件，非回归） |
| 8 | 今日新件核验 | cls 归档 5 条+幂等✓；ClsNewsArchive_Hourly 注册+/run 实弹✓；盘前情报 v2 在位✓ |
| 9 | 文档回写 | change_sync_checklist(hist_pred_seed) 补跑=现行文档零 .pkl 残留 ✓ |
| 10 | parquet 换轨预验（三代码块） | 前轮已 PASS；v4 端到端因 §二事件未达 hist 段，**活体读方验证顺延至事件关闭后** |

## §二 🔴 事件呈请：qlib_bin 跨域重建卡 basis 闸（须主人裁决）

**事实链**：`D:\workbuddyspace\qlib_data\qlib_bin\REBUILD_INFO.txt` mtime=**2026-10-11 17:37**，内容=rebuilt source=**D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db**（workbuddyspace 域用其自有 qfq 副本重建，自带备份 qlib_bin.bak_rebuild_20261011_173638），未写 REBUILD_ACKNOWLEDGED.txt。MASTER 模型 mtime=2026-09-29 < 重建时刻 → v4 basis 闸按 2026-08-23 协议 fail-closed 拒绝出信号（本轮全部改动均未触 workbuddyspace，**非本轮回归**）。

**等价性验证（本测实弹）**：新 qlib_bin vs 项目 qfq 库抽样 3 票×5 日 close **15/15 逐位一致**（首版探针码剥前缀 bug 自纠后），日历 2604 日 2016-01-04..2026-10-09、insts=5547。

**影响**：不处理则周一链 v4 持续拒绝出信号（安全方向正确，双信号缺 HIST/MASTER 均拒）。

**三选项**：
1. **（推荐）ack 放行**：主人确认本次重建为"数据修正类"（训练窗特征未变）后，于 qlib_bin 写 `REBUILD_ACKNOWLEDGED.txt`（mtime≥重建时刻即可）——依据=抽样等价+原 bin 备份在案+协议明文通道；
2. 重训 MASTER 5 seeds（量大，非必要）；
3. 回滚 backup 恢复旧 bin（若认定跨域重建越权）。

**附加边界呈请**：重建源=workbuddyspace 自有 qfq 副本，而 owner map 数据链 owner=D:\zcodesj——两条 qfq 源并喂一个 qlib_bin 属 **owner 边界事件**，建议主人裁决：factor_engine 改读 D:\zcodesj\data\dragon_quant_qfq.db，或明确双源同步协议。本轮 agent 不擅动任何一侧。

## §三 处置

本件=测试汇总+事件呈请落盘；不写 ack、不回滚、不重训——三选项均待主人裁决。git=本件；测试产物 v4 日志 tmp/v4_test_20261012.log、naked 审计 reports/naked_audit_20261009.md、l0 报告 reports/system_health_20261012_0052.json。


## §四 处置落地（2026-10-12 01:26，选项①已执行）

主人「按推荐继续」=批准选项①。已写 `REBUILD_ACKNOWLEDGED.txt`（内容含批准令/证据链/边界注记，mtime 1791739496 ≥ 重建时刻 1791711436）；v4 复测 **exit 0 全链通过**：日志 `[basis OVERRIDE] 重建为数据修正已人工确认...放行旧 qfq 基准模型`（协议留痕）→ MASTER 推理 299 样本 → **[hist] 从 parquet 读入 299（换轨读方活体首验完成，§一 #10 顺延项就此关闭）** → 自检 OK（20 只信号升序合法）落盘 reports/daily_signals/。

**仍未决（呈请维持）**：双 qfq 源 owner 边界问题——ack 只放行了本次重建，下次 workbuddyspace 侧再重建会再次触发 basis 闸；根治须 factor_engine 改读 D:\zcodesj 主库或主人定同步协议。


## §五 深挖修正（2026-10-12 01:4x，差异定性终局）

全量对比修正此前"等价"的粗抽样理解：wb 副本 = 主库 **+ 208,481 对超集行**，归属=**352 只北交所 920 段股票**（2020-07~2026-10，宪法剔除域；wb 侧 factor_engine 不剔北交）。**主库无 wb 所缺**（此前脚本标签写反，已纠）。

- **生产影响=零**：北交码不在 csi300 成员，v4/宽研究各自剔除层已覆盖；抽样等价 15/15 在共享域成立。
- **ack 放行依据升级**：bin 由更富源重建（主库+北交段），对生产宇宙完全等价；ack 维持有效。
- **QFQ_DB 切主库的推荐修正为条件推荐**：切源=重建源回归宪法宇宙（bin 纯净化）+owner 对齐，对 csi300 生产零影响；但**非紧急**（现状无害），下次全量重建时顺手执行即可，执行后按协议需新 ack（重建时刻>旧 ack mtime，属正常流程）。
- **owner 边界终局建议**：双库差异=宪法宇宙口径差（北交段），非数据质量差。可接受现状（bin 层超集无害+各研究层自剔），或统一口径（factor_engine 加剔除/主库收北交段需修宪）。倾向：**接受现状+QFQ_DB 切主库**（一次变更同时达成 owner 对齐与 bin 纯净），呈请维持待主人追认。
