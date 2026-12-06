# TULONG-SECTOR-IN-CHAIN-20261018 到件只读补审

- 日期：2026-10-18（周日，第三份同主题文档）
- 性质：到件文档审计（结构性诊断+实验设计），全程只读，零交易权，零生产变更
- 审计对象：主人下发《你说对了：板块判断没有进入选股链》（TULONG-SECTOR-IN-CHAIN-20261018）
- 前置：同日已审计两份（external_sector_judgment_audit / external_sector_judge_method_audit），本份为第三份

---

## 一、总判定

**方向正确且路径冲突闭合**：本份文档把中性化（分组器）提回 P0 首位，直接回应了第二份文档静默删除中性化的冲突，与前两份审计的推荐一致。**实验设计方向采纳，但 prereg 草案存在一处致命前提缺陷（行业映射非 PIT 且非申万）+ 四处缺口，修正后方可批准执行。**

---

## 二、核实明细

### ✅ 属实

- 核心诊断"板块是选完之后的信息"：与本审计系列首轮判断一致；设施分层表（w_mainline呈现层 / R24/R30a/R30b/R41闸门层 / 选股链无板块输入）准确。
- 三种进入方式（过滤器/调制器/分组器）的分类与风险排序合理；"分组器不需要板块判断层"的判断正确。
- 分组器与已证伪族的距离判断正确（中性化≠动量，纯口径实验）。

### 🔴 修正一（第三次重复错误，必须删除）："板块暴露 cap 证伪"

首审已实锤：证伪库 falsified_rules.json 107 条全量检索零命中；R30b 板块簇上限 25% 为在役硬闸从未被证伪。本份文档表格第三次沿用此条，再次要求删除。

### 🔴 修正二（致命前提缺陷）：行业映射非申万且非 PIT，分组器实验的直接前置件缺失

文档实验设计称"申万分类在 fundamental_data.db"。实测：

1. D:\zcodesj\fundamental_data.db 为空库（tables=[]）；
2. 真源为 D:\workbuddyspace\databases\fundamental_data.db，其中是 **industry_map_ths(code,name,industry) = 同花顺行业映射，非申万**；
3. 且代码自注（analysis/entry_portrait_db_builder.py:35）："**现映射非PIT**"。

后果：按草案用现映射回测 2016-2026 = 行业归属前视（申万2021版改版 + 个股行业迁移全部引入前视），违反宪法 §10.5 PIT 铁律。**零号前置件 = 先建申万 PIT 行业映射**（tushare index_member_all 提供申万2021成分含 in_date/out_date/is_new，可按时点回填），此项完成前分组器实验不可开跑。

### ⚠️ 修正三：调制器方式已有在役先例与负结果划界，预期应下调

- 先例在档：PREREG_PORTRAIT_SOFTWEIGHT_SHADOW_20261009（status=ACTIVE，指纹 1a73eda6389ad45d，"画像short分位软权重影子：主线低位启动候选集内双臂排序前瞻对比，零拦截零排序权"，fingerprint fail-closed）。方式二若立项，合同模式（零拦截+零排序权+指纹校验）应复用此先例。
- 划界警示：该 prereg 的 falsified_family_check 已载明"posband 剔高区对 bp+ep 无正增量（V1 -1.1pp / V2 -24.5pp）+G1方向反转"（2026-10-09 归档 FAIL）——**位置带维度调制已证无增量**，文档给方式二的预期增益（+1~3pp）无实证支撑，前验预期应下调。

### ⚠️ 修正四：prereg 草案四处缺口

1. 缺 PIT 因子约束：bp/ep 必须 factor_pit.db + 法定披露滞后，禁 factor_daily；
2. 缺 qfq + next-bar + 双跑一致；
3. 缺双窗防 cherry-picking 惯例（全史 vs win2024 双口径，10/16 窗口版先例三处声明）；
4. 缺 PBO（variants 共 4 个属小网格，PBO 工具链在档可跑，rightside-grid 先例 PBO=0.405）。
另：G1 门">2pp"可用，但须注明系先验选择非统计推断；文档"潜在增益+1~4pp"各数字均无出处，只能作方向性参考，不得写入 prereg 假设正文。

### ⚠️ 修正五：两处口径勘误

1. "月度调仓"→ 系统口径为每 22 交易日（strategy.py L43，10/17 审计勘误在档）；
2. Step 2"建板块状态日报"→ 依二审计修正三，应为 direction_layer_brief.py 合同升级，禁新建文件。

### ⚠️ 修正六：过滤器与宪法裁决的冲突三份文档均未提

"排除强下跌板块"= 收窄选股宇宙，直接触碰 2026-09-24 主人裁决"选股宇宙=A股全市场，仅排除北交所/ST/科创板"。若方式一（过滤器）日后接线，prereg 必须含宇宙裁决授权项，主人明确批准后方可收窄。

---

## 三、修正后的路径定稿（呈请态）

```
零号件：申万 PIT 行业映射（index_member_all 回填 in_date/out_date，覆盖核查，N/A 禁伪造）
  ↓
Step 1（P0）：分组器实验 = 全市场 bp_ep_top15 vs 行业内排名四变体
  prereg 补齐四缺口（PIT因子/qfq+next-bar/双窗/PBO）+ G1-G5 决策规则保留
  ↓ 若 G1-G5 通过
Step 2：direction_layer 六维升级（呈现层，禁新建日报）
  ↓ 积累+验证（FDR）
Step 3-5：交互（调制器，复用软权重影子合同模式）→ 过滤器（须宇宙授权）→ 影子 → 主人裁决
```

**呈请二选一**：
- **呈请 A**：批准按修正后路径启动零号件 + 分组器 prereg 正式版起草（先落 prereg 待主人批准，再跑实验）；
- **呈请 B**：维持现状（A3），仅收编三份审计修正，PD-035 影子门照常走完。

---

## 四、验收与证据

本轮实际执行的只读取证：D:\zcodesj\fundamental_data.db（空库实测）、analysis/entry_portrait_db_builder.py:35（industry_map_ths 非PIT 自注）、data/prereg_portrait_softweight_shadow_20261009.json（先例合同全文含 falsified_family_check）。前两份审计证据沿用。零代码改动，零生产链变更，零交易动作。
