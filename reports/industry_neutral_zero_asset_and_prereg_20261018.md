# 呈请A执行纪要：分组器零号件 + PREREG_INDUSTRY_NEUTRAL DRAFT

- 日期：2026-10-18（周日）
- 性质：按"继续"令（项目惯例=按推荐继续）执行同日审计系列呈请 A 的推荐边界：**零号件落地 + prereg DRAFT 起草；实验不开跑，待主人批准**
- 上游：五份审计报告（external_sector_judgment / sector_judge_method / sector_in_chain / selection_chain / selection_chain_v2，均在档）

---

## 一、零号件：行业分组映射快照资产 ✅

**脚本**：`analysis/industry_group_map_zero_asset.py`（研究层，只读上游+独立落库，幂等重建）
**产出**：`data/industry_group_map_snapshot.db`（可再生，db 不入 git）

### 源探测过程（四路实测，全部如实入档）

| 候选源 | 实测结果 |
|---|---|
| tushare `index_member_all`（申万2021成分含 in_date/out_date） | **无权限**（40203） |
| ftshare `sw_industry_constituent_history`（调入调出历史，真PIT） | 匿名限流（500次/天已耗尽，须等22h或注册API key） |
| akshare 申万接口族 | 无成分接口（sw_index_first_info 等仅行业信息） |
| 本地库 | fund 库 `industry_map` 的 SW2021 段=**导入bug坏数据**（31行全部"美容护理"）禁用；sw 库=纯指数行情无成分 |

**落定口径**：`industry_map_ths`（同花顺行业映射快照，~2025-08 建表时点，值域为"一级-二级-三级"复合段，**首段=申万2021同名一级分类**）。非 PIT——作为已知近似入 prereg 声明（主窗自 2022-01 起，两臂共用同一映射，差值结论对映射误差稳健）。

### 资产质量门（断言全过）

- **L1 分类数 = 31**（恰为申万2021一级数）
- 干净映射 5571 只；同码多归属剔除 10 只
- qfq 全市场覆盖率 **94.2%**（5568/5913）；缺口构成实测：北交所类 2、科创 5、其他 338（前20抽样≈七成最后交易日在2025前=退市/长期停牌族，三成在役遗漏——实验实现时对无映射股 N/A 剔除并计提）

## 二、PREREG_INDUSTRY_NEUTRAL_20261018（DRAFT，指纹 9cb6b66caf7a48ee）✅

**落档**：`data/prereg_industry_neutral_20261018.json`（读回复核通过，加载时指纹复算 fail-closed）

核心内容（四缺口已按审计要求补齐）：

- **三臂对照**：V0 基线=全市场 Top15（round10 协议复刻）；V1=行业内排名各行业前10%合并→全市场 Top15；V2=行业内 z 分中性化→全市场 Top15
- **PBO**：6 格小网格（取k比例 5%/10%/15% × 方法2种），G6 门 PBO≤0.5
- **双窗**：发现窗 2022-2023 / 验证窗 2024-2026.10；分年 5 年稳定性 G4
- **因子 PIT**：bp/ep 必须走 factor_pit.db 法定披露滞后；qfq + next-bar + 双跑一致
- **决策规则**：G1 主门=+2pp（先验选择声明）；G2 盈亏比/MDD 守门；G5 日聚簇 t；kill 条款=任一变体年化 < V0-3pp → 证伪归档、全市场排名维持
- **明确不测**：行业动量轮动 / 双指标 / 过滤器 / 调制器 / 出场层改造（审计否决在档）
- **falsified_family_check**：含右侧启动行业层前验证据（vs 等权行业同伴 +0.23pp 含 0）对 G1 门的校准说明

## 三、待主人批准项

1. **prereg DRAFT → ACTIVE**（批准后实验脚本另立，实现复用 `bt_bp_ep_realistic_backtest.py` 既有口径）；
2. 批准即视为同意：主窗 2022-01 起（PIT 边界所致）、无映射股 N/A 剔除、分组口径=同花顺快照（申万同名 L1）；
3. 实验结论**不自动接线**：即便 G1-G6 全过，接入选股链仍须影子期+主人另行裁决（round10 协议变更权在主人）。

## 四、验收证据

- 零号件实跑输出（本纪要第一节数字全部来自实际运行 stdout）；
- prereg 落档+指纹读回复核 PASS；
- 零交易权、零生产链变更、零既有库改动（快照库为新建独立文件）；
- 快照库再生命令：`python analysis/industry_group_map_zero_asset.py`。
