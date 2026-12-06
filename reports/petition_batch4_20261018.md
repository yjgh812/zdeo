# 第四批呈请整合件（2026-10-18，DeepSeek外部审计收尾批）

> 性质：呈请件零交易权。以下六项均已按推荐完成「可单方落地部分」，本文只收**须主人裁决的剩余动作**，每项带推荐方向。

## 一、registry CURATED 补登（已重跑生成器，UNKNOWN=5 待补登裁决语义）

生成器按其自身合同重跑完成（`python gen_gate_registry.py`）：entries 32→37，counts = ACTIVE 21 / RETIRED 10 / SHADOW 1 / **UNKNOWN 5**（R36/R37/R38/R39/R41 以诚实空白入册，头注铁律「再现 UNKNOWN 即新闸未同步登记」如期点亮）。

**呈请**：批准以下 5 条 CURATED 补登（裁决出处均为文档可指认项），补登后重跑生成器即 UNKNOWN 归零：

| 编号 | 拟登记状态 | 裁决出处 |
|---|---|---|
| R36 高位缩量接货 WARN | SHADOW | PD-030① 主人「十项全部落地」（10/3，git e1231f1）；影子判据 fwd20 中位≤-2% 且 win≤42% ≥60 交易日 |
| R37 情绪档门 | ACTIVE | PD-036 主人 AskUserQuestion 批①②③（10/7，git 6f7aac5）：弱档<40 家 REJECT / 中档 WARN / 强档 clear，fail-open |
| R38 期望闸 | ACTIVE | 主人令「修复优化迭代」批准（10/8，SOP 九十六，git 90b21e1）：组级 T20E 中位<0×LOW_VOL→REJECT |
| R39 落刀闸 | ACTIVE | 同上（git 90b21e1）：开盘跳空≤-3% / 现价深跌≤-5%，腾讯真实行情源 |
| R41 主线对齐 WARN | ACTIVE | 同日第三项（SOP 九十七，git 5960c72）：候选申万 L1 ∉ 方向层 C1 → WARN 不拦截 |

另六缺号（R2/R9/R11/R21/R29/R40）：主闸文件与全库 gate 形态均无定义痕迹，登记簿 entries 亦未收录。**推荐**：登记为 RETIRED-UNASSIGNED（「历史编号无文档裁决，永久占位防复用」），同样待主人确认后补登。

## 二、退市段回填立项（P1）——方案设计呈请

**事实链**（10/18 定谳，详见 wb-qfq-no-delisted-segments 记忆 + analysis/apool_baseline_recheck_20261018_out.md）：wb qfq 主库 5,913 码零退市段；旧副本 312 只退市段仅存 backups。

**规模探测（本轮 tushare list_status=D 实查）**：全市场退市约 260 只（含北交/科创剔除域）；宪法定义域（沪深主板+创业板）2016-2026 回测窗内约 **120-150 只**。

**方案 A（推荐）——独立退市段表，不并入主表**：
- 新表 `stock_daily_delisted`（wb 库或独立 research 库）存 baostock **不复权原始价 + baostock 复权因子**，口径字段显式标注 `source='baostock'`；
- **口径铁律**：baostock 用涨跌幅复权算法，与新浪口径不同（10/9 备源铁律在案：严禁用于修正主库）——退市段**整段自洽使用，禁止与 sina 段跨源拼接**；事件研究在退市段域内用 baostock 因子自算 fwd 收益；
- 数据源：baostock（10/11 评估 6/6 退市股完整保留实测，唯一可行批量源）；规模约 120-150 只 × 全史，一次回填约 1-2 小时量级；
- 影响面：仅研究侧新表，主表/生产读路径零改动；完成后重跑 V4/V9 复核件确认反例面不变。

**方案 B（不推荐）**：并入主表——口径冲突且污染唯一真源，违反 §7 数据合同。

**呈请**：批准方案 A 立项（建议 prereg 式登记：回填完成→V4/V9 复跑→对比报告呈主人）。

> **【2026-10-18 执行更新】方案 A 已立项并完成首轮回填**（主人「继续」按推荐）：`analysis/delisted_segment_backfill_20261018.py` → `data/delisted_segments_baostock.db`（独立研究库，wb 主表零改动）：254/254 码成功、**428,775 条退市段日线**、843 条复权因子、口径自洽声明入库（source=baostock 禁跨源拼接）。过程抓修三缺陷：①API 签名 start→start_date（本机版本）②end 越过退市日 baostock 静默返回空→逐码钳 outDate ③turnover 字段报 10004012→弃用+K 线错误码从静默忽略改 fail-closed 入 failed 清单。**下一步（待主人勾选）**：V4/V9 复核件接退市段库重跑（整段自洽口径），出幸存者敞口对比报告。

## 三、V14 三段式流水线触发条件表（宪法相邻，只呈草案不应用）

宪法 §12 修正案草案（供主人裁夺后由主人或授权会话落入 AGENTS.md）：

> 三段式流水线（m1 供数→m2/m4/m6 分析→m7 校验）**必走**条件：策略立项/复活、回测验收、数据合同变更、卖出链动作、闸门语义修改。**可单 agent 直跑**条件：纯呈现报告、只读巡检、既定 tool 调用、已批准批量落地执行（m7 事后抽查补位）。

## 四、V15 basis 闸 ack 一次性登记（边界文档草案）

PROJECT_BOUNDARY §6 追加条款草案：

> 跨域重建 basis 闸的每次主人 ack **仅对当次重建有效**，禁止作为先例复用；ack 台账须登记 {日期, 触发原因, 主人令原文}，`--require-fresh-ack` 语义=每次重建现场呈请。落点建议：PROJECT_BOUNDARY §6 覆盖记录（owner=主人）。

## 五、V16 三个新 prereg 提案（E-5，建议 DRAFT 立项不激活）

按 10/17 低位枯竭族 DRAFT 先例（PREREG 固化不激活不建 runner），三条候选（DeepSeek E-5 提案+红线审查后）：
1. **vr120×w_stage 退潮末期**（低位缩量×情绪冰点双重低位；与已激活低位枯竭族同象限增量归因，独立 prereg）——**推荐第一顺位**；
2. **w_zt10 无板 × w_pop 未上榜**（情绪未激活干净样本，追高族镜像假设）——可选；
3. **bias20 低乖离 × vol20 低波动**——**邻近黑名单「低波×趋势」**（PROJECT_BOUNDARY §3），立项须先引用该证伪档案论证条件不同，优先级最低。
呈请：批准哪几条立 DRAFT（各 0.5 天固化成本 + 60 交易日影子并行）。

## 六、证伪库 4 条零引用处置建议（V8）

GEAR-STRONG-PULLBACK-SCOUT / MAINLINE-STAGE2-S2B-LOWPOS / WYCKOFF-CAUSE-WIDTH-CHASE-FALSE / WYCKOFF-TEST-QUIET-NO-EDGE：**推荐全部保留**（零引用≠无用——其存在即封锁复活路径；引用率扫描已可季度复跑，遗忘风险由扫描机制兜底）。可选增强：批准后由立项脚本回写 last_cited_at 字段（V8 的 phase 2）。
