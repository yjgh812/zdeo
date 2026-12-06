# 外部 AI《通达信本地数据清洗与预处理最终流程》只读审计报告

> 日期：2026-10-23 | 性质：只读审计 + 主人「继续」令按推荐收口（两项裁决闭合）| 零代码、零接线、零交易权
> 审计对象：外部 AI 提供的七步 TDX 数据清洗 SOP（tdx2db + duckdb + rustdx + v_stock_qfq 工具链）
> 审计方法：宪法 §2 真源优先——全部条款对照本项目在案定谳与源码行号逐条核对，外部制度性声明另行多源核实。

---

## 一、审计底座（本轮实际查证）

| 证据 | 结果 |
|---|---|
| `command -v tdx2db` / `command -v rustdx` | **均未安装**（文档工具链在本机不存在）；duckdb 1.5.5 可 import |
| `DATA_LOCATIONS.md` | qfq 库单一真源 **2026-10-13 翻转定谳**：`D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db`；`zcodesj\data` 旧路径 fail-loud、回置即违规 |
| `PROJECT_BOUNDARY.md` L77-89 | 回测唯一价格源=qfq 库；财务必须 PIT（factor_pit.db+法定披露滞后三档）；**本地 TDX 读取单一真源 = tdx_reader.py**，禁再写内联解析 |
| `tdx_reader.py` L8-20 | `.day <IIIIIfII`（int32×100）/`.lc1/.lc5 <HHfffffII`（**高16位=当日分钟数，575=09:35**）；2026-08-31 全量验证与 mootdx/akshare 三方对拍一致；防回归扫描 `tdx_format_sweep.py` |
| `_common.py` L123-172 | `get_price_limit`：主板 ST 2026-07-06 分段（<→5%、≥→10%，缺省今日）；300/301/688/689 恒 20%；北交前缀 **`8`/`920`/`430`**（非只滤 92）；`limit_prices` 整数分 half-up 舍入 |
| `attribution_patterns_backfill.py` L106 | `ST_LIMIT_RULE_CHANGE = 20260706`，与文档主板 ST 分段一致 |
| 散点脚本 | 创业板 2020-08-24 断点在 `sell_signal_recon_20260919.py` / `strong_sell_watch.py` / `vbt_ashare_adapter.py` 各自处理（未进统一 owner） |
| WebSearch 多源（新华网/证券时报/中证报） | 北交所 2025-10-09 存量股票切换 920 代码**属实**；2024-04-22 起新增上市公司用 920 号段 |
| `_common.py` L41 | 生产宇宙资格层：非 ST/非科创北交/**上市≥60 交易日**/≤30 元/20 日均额≥2 亿 |

## 二、逐条判定

| 文档条款 | 项目现状 | 判定 |
|---|---|---|
| 股票池入口不按当前 ST 剔除 | 生产宇宙=剔当前 ST（宪法 §10）：实时场景决策时点已知 ST 状态，无前视、合法 | 语境区分非冲突；该警告仅对「历史回测池用当前 ST 快照」成立 |
| 次新 N=60 须标注日径 | 生产宇宙已用 60 **交易日**口径（_common.py:41） | 已满足 |
| 北交所过滤不以 92 前缀一刀切 | 项目前缀 `8/920/430` 已覆盖 2025-10-09 前后两段 | 文档正确，项目已满足 |
| 第1步 tdx2db 入库 | 本机未安装；已有 tdx-local/tdx_reader 链 | 不采纳为 owner |
| 第2步 rustdx 解析（不重复÷100） | `tdx_reader.py` 单一真源（Python struct，自÷100，三方对拍固化） | 不采纳；该条对项目无操作意义 |
| 第3步 tdx2db `v_stock_qfq` 作主回测源 | qfq 真源 10/13 定谳；tdx2db 自认"可能写出bug" | **硬冲突，拒绝**（见 §四-1） |
| 第4步 主板 ST 5%→10%（2026-07-06） | 两处在案（_common.py:139-141 + limit_sanity_filter:106） | 已满足 |
| 第4步 创业板 ST 5%→20%（2020-08-24） | 散点脚本已处理；**统一 owner 无此断点** | **真实缺口**（见 §四-2） |
| 第4步 退市整理期首日申报价格范围（开盘 900%/50%、连续±10%） | 宇宙剔 ST→退整票不进池；引擎有涨停拦截（10/23 五用例） | 领域知识正确，当前作用域外 |
| 第5步 PIT 外部单源+先确认计算时点 | factor_pit.db + 三档滞后已制度化 | 已满足；"收盘/盘后口径混用才是bug"提醒与项目纪律同构 |
| 第6步 `.lc5` 时间码 +5 重标 | 本机实测存储码即收盘分钟（575=09:35，三方对拍），**无需重标**；文档"开始时间→重标"分支与本机数据不符 | 已定谳；文档"先验证再动"方法论正确且项目已执行 |
| 第7步 退市股保留/历史时点池/数据快照 | `delisted_segments_baostock.db` 在库；项目以 prereg/wfa_gate 指纹承担快照角色 | 精神一致，已有对应物 |

## 三、正向信号（文档与项目互证项）

1. 主板 ST 2026-07-06 分段、创业板 2020-08-24 断点、退整首日不设涨跌幅——制度规则与项目已验证实现/公开依据一致。
2. 北交所 920 两步切换（2024-04-22 增量 / 2025-10-09 存量）经多源核实属实；项目前缀覆盖恰好印证其"不能只滤92"结论。
3. 分钟线"先交叉验证语义再重标"方法论与项目 2026-08-31 三方对拍实践同构；PIT 单源原则与 factor_pit 体系同构。

## 四、反向信号（冲突与缺口）

1. **硬冲突：tdx2db/duckdb/rustdx 平行工具链 + `v_stock_qfq` 作主源**。与三条在案定谳冲突：①宪法 §7「回测唯一价格源 = qfq 库」+ 10/13 翻转定谳（`data\` 旧路径回置即违规）；②PROJECT_BOUNDARY L89「本地 TDX 读取统一走 tdx_reader.py，禁再写内联 struct」——rustdx 属第二解析器 owner；③tdx2db 自认 v_stock_qfq "可能写出bug"，只能作备源无资格作主源。项目现有交叉验证面（tdx_reader `--verify-mootdx` 三方对拍、qfq 与新浪/baostock 校验）已覆盖 T1 想解决的问题。
2. **真实缺口：创业板 2020-08-24 断点（5%→20%）未进统一 owner**。`get_price_limit`（_common.py:123）对 300/301 恒返 20%，pre-2020-08-24 创业板 ST 应为 5%。触发条件苛刻（跨断点历史回测 + 含创业板 ST 行），生产宇宙剔 ST 使该分支死代码、当前无害——但制度规则本身正确。
3. **文档自身瑕疵**：伪代码 `round(prev_close × (1±rate), 2)` 直译 Python 是银行家舍入，`.xx5` 边界差一分；项目 `_common.py:146-151` 整数分 half-up 为正确实现，照抄文档反而引入回归。

## 五、裁决结果（主人「继续」令按推荐闭合，2026-10-23）

1. **tdx2db/rustdx 工具链：不采纳，维持现状，零代码动作。** 重提前置条件=现链对拍失效（tdx_reader 三方对拍 bad>0 或 qfq 库校验异常）且须主人显式立项；任何会话不得以本文档为据重提接入。
2. **创业板 2020-08-24 断点：登记为低优先级债务。** 触发条件=出现真实的跨断点、含创业板 ST 行的历史回测需求；后续入口=按宪法三段式另轮立项（改 `price_limits.py` 完整版 + 同步 `_common.py get_price_limit`；涉回测标尺须 wfa_gate 新指纹）。在触发前任何脚本不得以"补断点"为由改动统一 owner。

**置信度：高**（≥3 条独立数据源互证：宪法/边界文件、多份源码行号、本周提交记录、外部多源新闻核实）。

Sources（北交所 920 存量切换）：[新华网](https://www.news.cn/fortune/20250915/c18023100f924bd8aea433e5378672f1/c.html) · [证券时报](https://www.stcn.com/article/detail/3338048.html) · [中国证券报](https://www.cs.com.cn/ssgs/gsxw/202509/t20250915_6512635.html)

---

## 六、补充核验（2026-10-23 续令，回应 §二 首行"语境区分"中未逐一核验项）

文档"入口不按当前 ST 剔除"警告在本项目**研究层回测**的落地核验（只读，未改任何代码）：

### 发现 A（确证前视——walkforward 研究族）

`factor_combo_walkforward.py:79-84` 一次性加载 `stock_info` **当前快照** ST 集（`is_st=1 OR name LIKE '%ST%'`），`:372` 载入一次后在 `:293` 历史调仓日循环内经 `:456/:491` 逐日套用。量化（dragon_quant.db stock_info，只读）：快照 ST=339 只（is_st=1 共 220 + 仅名称 ST 119），其中 **203 只在 2023 前历史段有行情**却被整段剔除——"最终成为 ST 的票"从其健康年份即被排除，方向=系统性**抬高**历史回测收益（长阴跌票被剔除）。同快照复用面：factor_ml_walkforward v1/v2/v3、bt_wficir_realistic_recheck、factor_qfq_recheck、factor_picklist_screen、aurumq_alpha101_spotcheck、factor_methodology_tools 等 ≥7 脚本。影响=研究层 wfa/ML 组合证据，**非生产信号链**。

### 发现 B（宇宙口径失配——bp_ep 全史核心证据）

`bt_bp_ep_realistic_backtest.py` 选股（:73-93）仅按 `close>0/close≤30/ep·bp 非空`，底表 `stock_factors_fundamental`（5565 只 distinct，1995~20261022）**入库层零过滤**（实测含科创 617 只、北交 8/4/92 号段 338 只；当前快照 ST 339 只中 217 只在底表、203 只在 2023 前历史段）→ 该全史回测**实际交易了 ST/科创/北交的历史**，与宪法 §0 投资域（沪深主板+创业板，剔 ST/科创/北交/次新）失配。定性=**非前视**（未用未来信息），但 bp_ep 全史收益数字（含 ATR 研究等 gate 引用的 +138%/+250% 族）包含生产不可交易标的（北交低估值票、科创 20% 板票、ST 票 5% 板历史），证据解读须带此口径。

### 发现 C（清白面确认）

生产信号链（当日宇宙，快照在决策时点有效=无前视）；`bp_ep_pit_shadow.py`、`production_combo_monthly.py`（单截面=最近交易日选股，快照有效）。

### 发现 D（开放项——prereg/wfa harness 逐一核验清单）

wfa 闸无中央引擎、逐研究自建宇宙。抽查在役观察项骨架 `classical_pattern_prescreen.py:63-71 load_universe`（圆弧底 wfa 复用，复核点 2026-11-20）= `board_ok`（科创/北交已剔 ✓）+ **当前快照 `name_ok`**（name 含 ST 即剔）套全历史窗 → 与发现 A 同形态前视。全部历史 gate harness 的 ST 口径逐一核验=开放清单。

### 处置（均须主人裁决，本轮未动代码）

1. 发现 A 修复=建历史 ST 时点源（tushare namechange / 交易所 ST 历史区间 / baostock isST）入数据合同，walkforward 族改按调仓日取池——属数据合同变更，**三段式**。
2. 发现 B 处置三选一呈主人：①仅标注口径（最快）②加过滤重跑 bp_ep 全史（会动已定谳数字，须主人令）③维持现状登记债务。
3. 发现 D：在役 harness 重跑/复核前先核其宇宙 ST 口径（圆弧底 11-20 复核点在册）。

---

## 七、补充核验 II（2026-10-23 续令三段）：发现 B 材料度定量 + 发现 A 数据源探针

### 发现 B 材料度定量（可复现：`analysis/st_universe_materiality_20261023.py` → `reports/st_universe_materiality_20261023.json`）

逐月重放 bt_bp_ep_realistic_backtest.py:73-93 选股（常量对齐 20180101~20260814 / Top20 / close≤30 / ep·bp 非空 / rank(pct) 平均法；industry cap 不复刻=只影响行业内替换；零 P&L 零改判）：102 个月度截面、2040 笔选股、112 只 distinct：

| 类别 | 命中 | 占比 |
|---|---|---|
| 科创（688/689） | **0** | 0.00% |
| 北交（8/4/92 前缀） | **0** | 0.00% |
| 当前快照 ST（339 只，历史真实 ST 的下界） | **4** | **0.20%**（2018 年 1 笔 + 2026 年 3 笔） |

机理：`close≤30 + EP/BP 双高估值分位` 天然筛掉低 EP 的科创成长股与北交票；ST 混入为下界（曾 ST 已摘帽/退市票不在集内），但正值 EP 硬筛下预期同量级。**结论：发现 B 的宇宙失配为文档级瑕疵而非数字级失真，支持处置①（标注口径），重跑（②）不必要**——裁决权在主人。注记：2026 年 3 笔 ST 命中多为"选股时点尚未 ST、之后恶化"（选股时点未 ST=生产行为正确），真实失配上限 ≤4 笔。

### 发现 A 数据源探针（供应段，三候选全部权限/额度门控）

| 源 | 探针结果 |
|---|---|
| 本地 dragon_quant*.db | sqlite_master 全扫：**无 ST 历史表**（stock_info 仅当前快照） |
| tushare `namechange` | 可访问但限频 **1 次/小时**（40203）→ 全市场批量不可行 |
| tushare `stock_st`（按日 ST 列表） | **无接口权限**（40203，需积分升级——与 PD-043 同族呈请） |
| ftshare `ft_v1_stock_st_history`（ST 区间，最贴合修复形态） | 匿名日额度耗尽（429，约 1h17m 后重置；**注册 API Key 不受限**）；即便匿名恢复，单票接口 ×5000+ 票 > 500 次/日 → 匿名路径需 10+ 天不现实 |

供应段结论：**修复的数据源存在、当前均不可达，被小额成本决策门控**。解锁路径（主人择一）：①注册 ftshare API Key（一次拉取全市场 ST 区间+日增量，最贴合）②tushare 积分升级（PD-043 并案）③两者皆缓=发现 A 维持债务登记不动。已排除路径：以 5% 涨跌幅价格特征反推 ST 状态——启发式非披露真源，违反真源优先，不入方案。

---

## 八、补充核验 III（2026-10-23 续令四段）：发现 B 处置①落地 + 发现 D 普查收口 + wfa 闸波及定谳

### 发现 B 处置①落地（口径标注，纯 docstring 零行为变更）

三个已验证同形态脚本头部加宇宙口径注记（材料度 0.20% 实测 + "含科创/北交/ST 历史"解读口径 + 修复前置条件）：`bt_bp_ep_realistic_backtest.py`（本尊）、`bt_bp_ep_r2_2016_100k.py`（同核心复制，2016 窗）、`bt_bp_ep_full_machine.py`（直接 import realistic 的 build_signals，:27-30 传递实锤）。

### 发现 D 普查（枢纽分类法：两枢纽覆盖 23 消费者）

| 枢纽 | 消费者数 | 分类明细 |
|---|---|---|
| **枢纽1** `factor_combo_walkforward.load_st_codes`（stock_info 当前快照） | 14 | **历史窗应用（A 型前视）**：`tulong_wfa_gate.py`（**wfa 闸本体**，L279-284 载入→L245-265 OOS 逐调仓日套用，本役最重实锤）、factor_combo_walkforward、factor_ml_walkforward v1/v2/v3、factor_ml_signal（日历逐日）、factor_pit_recheck（日度 IC）、bt_wficir_realistic_recheck、factor_qfq_recheck、factor_picklist_screen、aurumq_alpha101_spotcheck、factor_methodology_tools；**清白（单截面）**：bp_ep_pit_shadow；**待分类**：strategy_test_harness（自有快照源，上下文未裁） |
| **枢纽2** `classical_pattern_prescreen.load_universe`（industry_map_ths 当前名称快照，name_ok 剔 ST） | 9 | roundbottom 五件（wfa/orth/hybrid_fm/zhongtai/verify，含在役圆弧底观察 11-20 复核点）、chip_manual_3gate、lhb_inst_stock_wfa、skill_rules_prescreen、data/_audit_silent_except（审计脚本非 harness） |
| 残差（自建宇宙） | 未逐一裁 | breakout_scout 事件研究（无 ST 标记=B 型自建）等，修复接线时逐核 |

**修复范围收敛：两枢纽各改一处（快照集→按调仓日取池）即覆盖 23 个消费者**；具体接线属数据合同变更，与 §七 ST 历史源同门三段式。

### wfa 闸波及的不对称性（本轮关键结论）

快照 ST 前视的方向=从全部历史 OOS 窗剔除"终将 ST 的长阴跌票"→抬高 OOS 组合收益→**系统性利好候选**。由此：

1. **全部 FAIL 裁决依然有效**（box_breakout/rankloss/regime_adapt/kronos/panic/mainline/skill-sweep 等）：带利好偏差的数字尚且 FAIL，剔除偏差后更 FAIL——a fortiori 稳健，无须复核。
2. **全部 PASS / PASS_candidate 裁决数字为上界**（round-bottom 无条件 PASS_candidate、M2-unlock 事件层 PASS_CANDIDATE 等）：须待 ST 历史源到位后复核方可引为接线依据；在复核前，这些 PASS 的"候选"地位不升级、不接线（与既有的"PASS_candidate 非放行"纪律自然衔接）。
3. 生产信号链无波及（当日宇宙，快照在决策时点有效）。

**置信度：高**（源码行号直证 + 两枢纽 23 消费者 grep 交叉 + 材料度 2040 笔重放实测；发现 B 降级与 wfa 闸波及两结论相互独立成立）。

---

## 九、补充核验 IV（2026-10-23 续令六段）：D 残差分类 + 上界裁决名单勘正（收窄）

### 残差 harness 分类（自建宇宙族）

| harness | ST/板块机制 | 定类 |
|---|---|---|
| m2_unlock_filter/fullmkt/sizecheck 三件 | `ev["sys"]=前缀 60/00/30`（fullmkt:71）+ close≤30，**全流程无任何 ST 剔除** | 非 A 型（无快照 ST 前视）；亦非生产宇宙口径（含 ST 历史），与其档案既有 caveat（池内早停 FAIL/选股层 FAIL/生产禁接线）独立 |
| breakout_scout | 自建宇宙（主板+创业板，688 感知标注），无 ST 过滤 | 非 A 型；其 FAIL 裁决 a fortiori 有效 |

### 上界裁决名单勘正（复核面收窄）

§八第 2 点将「M2-unlock 事件层 PASS_CANDIDATE」列入上界类——**表述过宽，勘正**：M2-unlock 无 ST 过滤机制，不携带快照 ST 前视，其 PASS_CANDIDATE 不因本审计加码（既有档案 caveat 维持）。**受快照 ST 前视影响的 PASS/观察类裁决实际只剩 prescreen 骨架族**（圆弧底无条件 PASS_candidate + chip_manual_3gate/lhb_inst_stock_wfa/skill_rules_prescreen 的观察层）及枢纽 1 walkforward 族的历史 PASS 读数。ST 历史源到位后的复核范围据此收窄：**两枢纽消费者 + prescreen 派生族**，M2-unlock 除外。

### 计数勘正

枢纽 1 消费者 §八写 14，实数 **13**（历史窗应用 12 + 清白 1），strategy_test_harness 归入历史窗应用后定稿（其 fail-open 静默兜底另行记录为 §9 反模式实例）。

**本轮无新增数据源调用**（ftshare 单票验证探针顺延至匿名窗口重置后，或随主人解锁裁决一并执行）。

---

## 十、补充核验 V（2026-10-23 09:52）：ftshare 供应源端到端验证通过——解锁路径①完全去风险

匿名滚动窗口排空后（09:42 首试仍 429 等待 8m23s → 09:52 成功，消耗 1 次配额），单票探针 `ft_v1_stock_st_history(600079.SH)` 成功返回：

| 字段 | 值 |
|---|---|
| st_type / st_name | ST / ST人福（与项目库 stock_info 交叉一致 ✓） |
| start_date（实施日） | 20251216 |
| publish_date（公告日） | 20251213 |
| end_date | null（在途 ST） |
| reason | 完整监管文本（湖北证监局行政处罚事先告知书 → 上交所上市规则 9.8.1 → 其他风险警示） |

**本地双源交叉验证**（dragon_quant_meta stock_daily_meta 原始日线）：20251216 起日涨跌精确切换 ±5% 板签名（**-5.01% / +4.99% / +5.03%**），20251215 缺席（风险警示实施前惯例停牌）；此前 12/08-12/12 为正常 10% 板小波动——**外部区间 start_date 与本地价格行为逐日吻合**。

**供应段终局结论（升级）**：修复管线已端到端去风险——ftshare 源的 schema（连续区间+起止日）、PIT 双口径（公告日/实施日可任选，与项目 PIT 纪律兼容）、数据质量（监管原因全文+与本地行情互证）全部实证可用。**主人解锁路径①（注册 ftshare API Key）现为完全去风险的推荐项**：一次性全市场区间拉取（约 5000+ 次，需 Key）+ 每日增量 → PIT ST 区间表入数据合同 → 两枢纽改按调仓日取池（三段式）。②tushare 路径仍受积分门控；③皆缓则维持债务登记。本轮探针仅消耗匿名配额 1 次，未建任何管道。
