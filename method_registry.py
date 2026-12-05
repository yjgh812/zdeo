#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方法名权威对照表（单一真源, 2026-11-12 建立）

起因: 新能股份溯源事故（主人令「修复优化迭代, 再不要搞错」）——同一方法三个名字漂浮
（臂代号 dip_fb_v1 / 实验标签"底部反转首板" / 正式名「探底修复 v1」），成交台账无选股
来源字段, 溯源只能考古。本表钉死 代号 ↔ 正式名 ↔ 状态，全系统统一引用。

规则:
  - 名称只取系统既有定义（四法定义/计划注记原文）或主人定谳, 禁止新造语义;
  - 新方法上线必须先入本表再允许出买入信号（防再生别名漂浮）;
  - 修改本表须主人裁决留痕。
"""
import json

# 四法对照实验臂（名称来源: 主人定谳 + bt_full_2016_2026.py 四法定义 + 周一12只计划注记）
REGISTRY = {
    "stage_pb_v1": {
        "name": "上涨段回调企稳 v1",
        "aliases": ["阶段回调企稳", "海螺方向v1"],
        "family": "阶段识别族",
        "verified": False,
        "verified_by": "主人 2026-12-05 令「看样子像对的，还需模拟盘买入后验证，但是要标注选股方法」授权入表；首验=2026-12-07 模拟盘买入批前瞻表现，标记未验证",
        "evidence": "analysis/screen_for_master_20261205.py 八层判据冻结（上涨段+回调区+企稳等，出处=当日阶段侦察与规律库）；呈报=reports/SCREEN3_FINAL_20261205.md",
    },

    "dip_fb_v1": {
        "name": "探底修复 v1",
        "aliases": ["底部反转首板", "底反首板"],
        "family": "四法对照实验臂",
        "verified": True,
        "verified_by": "主人定谳 2026-11-12（新能股份溯源事故定谳令）",
        "evidence": "主人令原文「dip_fb_v1『探底修复 v1』选的——机器方法自动选票」",
    },
    "dip_up_v1": {
        "name": "起涨型 v1",
        "aliases": ["起涨型严格池", "起涨型黄金带", "起涨型真超跌", "起涨型次档", "起涨型v2"],
        "family": "四法对照实验臂",
        "verified": True,
        "verified_by": "主人授权代定名 2026-11-12（名称取自四法定义与计划注记原文）",
        "evidence": "monday_buy12_plan_20261107.py 注记「起涨型XX池/档」+ bt_full 四法定义「起涨型」",
    },
    "combo_c_v2": {
        "name": "组合C（缠论买点结构）",
        "aliases": ["组合C", "组合C影子"],
        "family": "v6研究线影子",
        "verified": False,
        "verified_by": "主人 2026-11-30 令「模拟盘买入并记录选股方法」授权入表；影子研究线未过首验（2027-03-06），标记未验证",
        "evidence": "prereg_combo_c_obs_v1_20260906.json 配方冻结；shadow 台账 data/combo_c_shadow_ledger.jsonl",
    },
    "dip_ret_v1": {
        "name": "回踩确认 v1",
        "aliases": ["回踩确认型"],
        "family": "四法对照实验臂",
        "verified": True,
        "verified_by": "主人授权代定名 2026-11-12（名称取自四法定义与计划注记原文）",
        "evidence": "monday_buy12_plan_20261107.py 注记「回踩确认型」+ bt_full 四法定义「回踩确认」",
    },
    "dip_cons_v1": {
        "name": "横盘介入 v1",
        "aliases": [],
        "family": "四法对照实验臂",
        "verified": True,
        "verified_by": "主人授权代定名 2026-11-12（名称取自四法定义）",
        "evidence": "bt_full 四法定义「横盘介入」; 周一12只计划下无本臂样本（预留臂）",
    },
    "m6_sat_v1": {
        "name": "M6独立卫星 v1",
        "aliases": ["M6卫星", "WFA卫星"],
        "family": "卫星账户实验臂",
        "verified": True,
        "verified_by": "主人批准 2026-11-13（「批准 M6 独立卫星账户试运行（模拟盘小仓实验）」）",
        "evidence": "round16 已测配置: WFA Top50+amt20≥2000万+早期止盈10%（回测 579,292/CAGR17.6%/MDD-36.9%, 端点20261112）; "
                    "引擎 MODEL_DEFS M6_wfa_top20 注记「wfa walk-forward Top20(OOS洁净)」+ 专项令原文",
    },
    "slow_bull_v1": {
        "name": "慢牛爬升七判据 v1",
        "aliases": ["慢牛爬升", "slow_bull_scan", "慢牛七判据"],
        "family": "形态扫描实验臂",
        "verified": False,
        "verified_by": "未验证（2026-11-14~15 会话内新方法: qfq库全市场六/七判据形态扫描; "
                       "严格25°~45°口径首日0命中, 主人令继续后放宽至18°~45°命中6只; 未回测无胜率背书）",
        "evidence": "主人令 2026-11-15「四川成渝，明天模拟盘买入100股，并标注买入方法」; "
                    "方法产物 scan_slow_bull.py + slow_bull_scan.csv + slow_bull_report.md "
                    "（工作区 draft-522e3a2f-c708-4d24-9c37-952e099c43ad, 基准20261113收盘）",
    },
    "quiet_accum_v1": {
        "name": "缩量潜伏型 v1",
        "aliases": ["缩量潜伏型", "Q6", "策略六", "quiet_accum"],
        "family": "前向验证六套（PREREG v6）",
        "verified": False,
        "verified_by": "主人 2026-12-05 令「先办注册」授权入表；前向验证进行中（首批 2026-12-07，判决 2027-02-05），标记未验证",
        "evidence": "PREREG_v6_quiet_accum_20261204.md（规则冻结五条：20日均额≤0.5亿+位置250日<0.7+"
                    "行业当日>1.5%+近5日>5% A档/>0% B档；买入=次日开盘；-8%止损；持20交易日）；"
                    "回测基线 A档 +6.43%/65.5%，正超额 8/8 年（test_v6_final.py，2017-2026，n=1,704）；"
                    "前向台账 forward_test_v6_ledger.jsonl（12/03 批 134 条 quasi_forward，f1 -5.08%；"
                    "正式前向自 12/07 起）",
    },
}


def get_method_name(method_id: str) -> str:
    """方法 id -> 正式名; 未知返回空串(调用方如实标未知, 禁止编名)。"""
    e = REGISTRY.get(str(method_id or "").strip())
    return e["name"] if e else ""


def is_known_method(method_id: str) -> bool:
    return str(method_id or "").strip() in REGISTRY


def dump() -> str:
    return json.dumps(REGISTRY, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    print(dump())
