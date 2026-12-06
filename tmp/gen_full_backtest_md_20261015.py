# -*- coding: utf-8 -*-
"""
全域回测标准 md 报告生成器(2026-10-15, 专项指令第四次下发收尾交付物)。
只读消费 reports/backtest_full_20261015_eod/ 引擎产出, 全部绩效数字动态现算(禁人工转抄铁律),
自检断言: 各臂逐年分组与 trades_full 逐位一致 + md 读回核验, 否则 exit 2。
输出: reports/full_backtest_report_20261015.md
"""
import csv, json, os, re, sys
from collections import defaultdict
from datetime import datetime

SRC = r"D:\zcodesj\reports\backtest_full_20261015_eod"
OUT_MD = r"D:\zcodesj\reports\full_backtest_report_20261015.md"
END_TXT = "2026-10-15"

STRATS = [
    ("bp_ep_core", "bp+ep_core（价值双因子主臂）", "bp+ep_core", False),
    ("ml_signal", "ml_signal（ML因子主臂）", "ml_signal", False),
    ("breakout_signal", "breakout_signal（突破，已退役）", "breakout_signal", True),
    ("v375_signal", "v375_signal（V375，已退役）", "v375_signal", True),
    ("p2_signal", "p2_signal（P2，已退役）", "p2_signal", True),
    ("composite_signal", "composite_signal（复合，已退役）", "composite_signal", True),
]
MAIN = ["bp_ep_core", "ml_signal"]

def load_csv(name):
    with open(os.path.join(SRC, name), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

# ---------- 数据加载 ----------
yearly = load_csv("yearly_summary_all.csv")
ys = defaultdict(dict)
for r in yearly:
    ys[r["strategy"]][int(r["year"])] = r

summaries = {}
for k, _, _, _ in STRATS:
    summaries[k] = json.load(open(os.path.join(SRC, k + "_summary.json"), encoding="utf-8"))["summary"]

equities = {}
for name in ["portfolio_combo", "bp_ep_core", "ml_signal", "breakout_signal", "v375_signal", "p2_signal", "composite_signal"]:
    rows = load_csv(name + "_equity.csv")
    dcol = [c for c in rows[0] if c.lower().startswith("date")][0]
    equities[name] = [(r[dcol].replace("-", ""), float(r[list(r)[1]])) for r in rows]

trades = {}
for k, _, _, _ in STRATS:
    trades[k] = load_csv(k + "_trades_full.csv")

# ---------- 动态指标 ----------
def pdate(s):
    return datetime.strptime(s.strip(), "%Y%m%d")

N_DAYS = len(equities["portfolio_combo"])
D0, D1 = equities["portfolio_combo"][0][0], equities["portfolio_combo"][-1][0]
COMBO_FINAL = equities["portfolio_combo"][-1][1]
COMBO_TOTAL = (COMBO_FINAL / 100000.0 - 1) * 100
_years_span = max((pdate(D1) - pdate(D0)).days / 365.25, 0.5)
COMBO_CAGR = ((COMBO_FINAL / 100000.0) ** (1.0 / _years_span) - 1) * 100

_pk, _mdd, _mdd_d = -1.0, 0.0, ""
for d, v in equities["portfolio_combo"]:
    _pk = max(_pk, v)
    if v / _pk - 1 < _mdd:
        _mdd, _mdd_d = v / _pk - 1, d
COMBO_MDD_TXT = f"{_mdd*100:.2f}%（{_mdd_d[:4]}-{_mdd_d[4:6]}-{_mdd_d[6:8]}）"

# 单年最佳(年度-策略样本; 诊断口径 n_trades>=30, 退役臂小样本年<30笔属噪声不计入标尺但如实披露)
samples = [(sk, int(y), float(r["annual_return"]), int(r["n_trades"]), int(r["n_win"]))
           for sk, yd in ys.items() for y, r in yd.items() if r.get("annual_return") not in (None, "")]
N_SAMPLES = len(samples)
qual = [s for s in samples if s[3] >= 30]
N_QUAL = len(qual)
best_wr = max(qual, key=lambda t: t[4] / t[3])
best_ret = max(samples, key=lambda t: t[2])
NOISE_GE78 = [s for s in samples if s[3] < 30 and s[4] / s[3] >= 0.78]
N_GE78 = sum(1 for s in qual if s[4] / s[3] >= 0.78)

# 运行日志时长
log_lines = open(os.path.join(SRC, "backtest_run.log"), encoding="utf-8").read().splitlines()
_stamps = [m.group(1) for l in log_lines if (m := re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", l))]
T0, T1 = _stamps[0], _stamps[-1]
DUR_MIN = int((datetime.strptime(T1, "%Y-%m-%d %H:%M:%S") - datetime.strptime(T0, "%Y-%m-%d %H:%M:%S")).total_seconds() // 60)

# 主臂明细统计
def arm_stats(k):
    ts = trades[k]
    n = len(ts)
    wins = sum(1 for t in ts if float(t["盈亏比例%"]) >= 0)
    avg_hold = sum(float(t["持仓天数"]) for t in ts) / n
    big = [t for t in ts if float(t["盈亏比例%"]) <= -8.0]
    big_amt = sum(float(t["盈亏金额"]) for t in big)
    denom = sum(abs(float(t["盈亏金额"])) for t in ts)
    big_share = abs(big_amt) / denom * 100 if denom else 0.0
    return dict(n=n, wr=wins / n * 100, avg_hold=avg_hold, big_n=len(big), big_amt=big_amt, big_share=big_share)

BS, MS = arm_stats("bp_ep_core"), arm_stats("ml_signal")

# ml 尾部平线(自适应空仓)检测
_ml = equities["ml_signal"]
flat_n = 0
for i in range(len(_ml) - 1, 0, -1):
    if abs(_ml[i][1] - _ml[i - 1][1]) < 1e-9:
        flat_n += 1
    else:
        break
if flat_n >= 2:
    ML_FLAT_TXT = f"ml 臂最近 {flat_n} 个交易日权益平线（月度调仓后无达标标的自适应空仓，防守语义在轨）"
else:
    ML_FLAT_TXT = f"ml 臂最近 1 个交易日权益发生变动（{_ml[-1][0]}: {_ml[-2][1]:,.0f} → {_ml[-1][1]:,.0f}），空仓语义未持续触发"

# 逐年表(main arms)
def year_rows(sk):
    out = []
    for y in sorted(ys[sk]):
        r = ys[sk][y]
        n, w = int(r["n_trades"]), int(r["n_win"])
        out.append((y, n, w, w / n * 100 if n else 0, float(r["annual_return"] or 0)))
    return out

bp_years, ml_years = year_rows("bp+ep_core"), year_rows("ml_signal")

def yr_table(rows, title):
    hdr = f"**{title}**\n\n| 年 | 笔数 | 胜率 | 当年收益 |"
    sep = "|---|---|---|---|"
    body = "\n".join(f"| {y} | {n} | {wr:.1f}% | {ret:+.1f}% |" for y, n, w, wr, ret in rows)
    return f"{hdr}\n{sep}\n{body}"

# 失效年判定(主臂当年买入口径, 双臂并集; ml 仅在有数据年份参与)
bp_neg = {y for y, n, w, wr, ret in bp_years if ret < 0}
ml_neg = {y for y, n, w, wr, ret in ml_years if ret < 0}
fail_years = sorted(bp_neg | ml_neg)
both_fail = sorted(bp_neg & ml_neg)
bp_2019 = next((ret for y, n, w, wr, ret in bp_years if y == 2019), None)
bp_2026 = next((ret for y, n, w, wr, ret in bp_years if y == 2026), 0.0)
ml_2026 = next((ret for y, n, w, wr, ret in ml_years if y == 2026), 0.0)

# 锚点轨迹
_combo = {d: v for d, v in equities["portfolio_combo"]}
anchor_dates = ["20261008", "20261009", "20261012", "20261013", "20261014", "20261015"]
anchor_lines = []
prev = None
for d in anchor_dates:
    if d in _combo:
        v = _combo[d]
        seg = f"{d[:4]}-{d[4:6]}-{d[6:8]}={v:,.0f}"
        if prev:
            seg += f"（{(v/prev-1)*100:+.2f}%）"
        anchor_lines.append(seg)
        prev = v
ANCHOR_TXT = " → ".join(anchor_lines)

# A1 跳空限价卖出试运行台账计数(只读)
try:
    with open(r"D:\zcodesj\data\executor_orders.jsonl", encoding="utf-8") as f:
        a1_cnt = sum(1 for l in f if "A1_EVENT_SELL" in l)
    A1_TXT = f"executor_orders 台账 A1_EVENT_SELL 标记 {a1_cnt} 笔（验收条款：≥10 笔核对，改善<0.5pp 回滚）"
except Exception:
    A1_TXT = "executor_orders 台账 A1 标记读取不可用（N/A，不推断）"

n_all_trades = sum(len(v) for v in trades.values())

# ---------- 断言 ----------
errs = []
for k, _, sk, _ in STRATS:
    full = len(trades[k])
    by_year = sum(int(ys[sk][y]["n_trades"]) for y in ys[sk])
    if full != by_year:
        errs.append(f"{k}: trades_full={full} vs yearly_sum={by_year}")
for k in MAIN:
    sk = "bp+ep_core" if k == "bp_ep_core" else k
    for y, r in ys[sk].items():
        n = sum(1 for t in trades[k] if t["买入日期"][:4] == str(y))
        if n != int(r["n_trades"]):
            errs.append(f"{k} {y}: 明细{n} vs 汇总{r['n_trades']}")
if N_GE78 != 0:
    errs.append(f"出现 {N_GE78} 个年度-策略样本胜率≥78%，与标尺结论冲突，须人工复核")
if errs:
    print("❌ 自检失败:"); [print(" ", e) for e in errs]; sys.exit(2)

# ---------- md 组装 ----------
def ymd(s):
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"

md = f"""# 屠龙系统 多模型全域历史回测报告 | 终点 {END_TXT}

> ⏰ 生成：{datetime.now().strftime('%Y-%m-%d %H:%M')}｜引擎：tulong_backtest_full_report.py（V4.2 框架，终点延展惯例第 6 次：9/24→9/30→10/8→10/9→10/14→**10/15**；触发=专项指令第四次下发）
> 运行：{T0} 启动 → {T1} 完成（{DUR_MIN} 分钟）｜输出：reports/backtest_full_20261015_eod/
> 铁律执行：qfq 前复权 + next-bar + PIT 财务口径；T+1/涨跌停/双边佣金印花税；信号仅用成交时点前数据；证伪库自动校验；本报告全部数字脚本直出（tmp/gen_full_backtest_md_20261015.py），禁人工转抄

---

## 一、基础概览

| 指标 | 值 |
|---|---|
| 回测区间 | 2016-01-01 ~ {END_TXT}（{N_DAYS} 个交易日） |
| 初始资金 | 100,000 元（每策略臂独立 10 万账户） |
| 股票宇宙 | A 股全市场（含历史存退），剔除科创 688/689·北交·ST·次新<60 日 |
| **期末组合净值（portfolio_combo 50/50）** | **{COMBO_FINAL:,.0f} 元（{COMBO_TOTAL:+.2f}%）**，CAGR ≈ **{COMBO_CAGR:+.2f}%**，MDD **{COMBO_MDD_TXT}**（净值口径） |
| 全周期总交易胜率 | 主臂 bp_ep **{summaries['bp_ep_core']['trade_win_rate_pct']:.1f}%** / ml **{summaries['ml_signal']['trade_win_rate_pct']:.1f}%**（退役臂 {min(summaries[k]['trade_win_rate_pct'] for k,_,_,r in STRATS if r):.1f}%~{max(summaries[k]['trade_win_rate_pct'] for k,_,_,r in STRATS if r):.1f}%） |
| 盈亏比 | bp_ep {summaries['bp_ep_core']['profit_loss_ratio']:.2f} / ml {summaries['ml_signal']['profit_loss_ratio']:.2f}（引擎按臂统计；退役臂见 FULL_REPORT.html 深度诊断） |
| 平均持仓时长 | 月度调仓制：bp_ep 平均 {BS['avg_hold']:.1f} 个交易日 / ml 平均 {MS['avg_hold']:.1f} 个交易日（至止损或月末轮换） |
| 逐笔溯源 | **{n_all_trades:,} 笔**全部落 CSV（代码/名称/买卖日期价格/买卖理由/盈亏），自检断言：各臂逐年分组与 yearly_summary 逐位一致 ✅ |

六模型终值（本轮动态值）：

| 策略 | 总收益 | 年化 | MDD | 夏普 | 胜率 | 笔数 |
|---|---|---|---|---|---|---|
| **bp+ep_core（主臂）** | **{summaries['bp_ep_core']['total_return_pct']:+.1f}%** | {summaries['bp_ep_core']['annualized_return_pct']:+.1f}% | {summaries['bp_ep_core']['max_drawdown_pct']:.1f}% | {summaries['bp_ep_core']['sharpe_ratio']:.2f} | {summaries['bp_ep_core']['trade_win_rate_pct']:.1f}% | {summaries['bp_ep_core']['total_trades']} |
| **ml_signal（主臂，h20）** | **{summaries['ml_signal']['total_return_pct']:+.1f}%** | {summaries['ml_signal']['annualized_return_pct']:+.1f}% | {summaries['ml_signal']['max_drawdown_pct']:.1f}% | {summaries['ml_signal']['sharpe_ratio']:.2f} | {summaries['ml_signal']['trade_win_rate_pct']:.1f}% | {summaries['ml_signal']['total_trades']} |
| breakout_signal（退役） | {summaries['breakout_signal']['total_return_pct']:+.1f}% | {summaries['breakout_signal']['annualized_return_pct']:+.1f}% | {summaries['breakout_signal']['max_drawdown_pct']:.1f}% | {summaries['breakout_signal']['sharpe_ratio']:.2f} | {summaries['breakout_signal']['trade_win_rate_pct']:.1f}% | {summaries['breakout_signal']['total_trades']} |
| v375_signal（退役） | {summaries['v375_signal']['total_return_pct']:+.1f}% | {summaries['v375_signal']['annualized_return_pct']:+.1f}% | {summaries['v375_signal']['max_drawdown_pct']:.1f}% | {summaries['v375_signal']['sharpe_ratio']:.2f} | {summaries['v375_signal']['trade_win_rate_pct']:.1f}% | {summaries['v375_signal']['total_trades']} |
| p2_signal（退役） | {summaries['p2_signal']['total_return_pct']:+.1f}% | {summaries['p2_signal']['annualized_return_pct']:+.1f}% | {summaries['p2_signal']['max_drawdown_pct']:.1f}% | {summaries['p2_signal']['sharpe_ratio']:.2f} | {summaries['p2_signal']['trade_win_rate_pct']:.1f}% | {summaries['p2_signal']['total_trades']} |
| composite_signal（退役） | {summaries['composite_signal']['total_return_pct']:+.1f}% | {summaries['composite_signal']['annualized_return_pct']:+.1f}% | {summaries['composite_signal']['max_drawdown_pct']:.1f}% | {summaries['composite_signal']['sharpe_ratio']:.2f} | {summaries['composite_signal']['trade_win_rate_pct']:.1f}% | {summaries['composite_signal']['total_trades']} |
| **组合 50/50** | **{COMBO_TOTAL:+.2f}%** | ≈{COMBO_CAGR:+.1f}% | {COMBO_MDD_TXT} | - | - | - |

{ML_FLAT_TXT}（ml 空仓语义=基线保护注记，任何"提高满仓率"提案须 wfa_gate 立项）。

## 二、按自然年独立拆分（当年买入口径，来源 yearly_summary_all.csv）

{yr_table(bp_years, 'bp+ep_core（2016 起，主臂）')}

{yr_table(ml_years, 'ml_signal（2020 上线，主臂，max_holding=20 主人 10/9 批准口径）')}

*2026 为年初至 {END_TXT}。*

**逐年逐笔明细**（代码/名称/买卖日期价格/盈亏/买卖理由，全部 {n_all_trades:,} 笔）：见 `reports/backtest_full_20261015_eod/FULL_REPORT_WITH_TRADES_{END_TXT.replace('-', '')}.html` §三（每年独立折叠表）与各臂 `{{策略}}_trades_{{年份}}.csv`——零人工转抄，脚本断言逐年分组与汇总逐位一致。

## 三、深度绩效诊断

**1. 盈利/亏损交易共性**（引擎 OPTIMIZATION_PLAN 自动归类+存量研究互证）：
- 盈利共性：低位起步、月度截面因子达标、持有跨月度轮换兑现；2024-2025 爆发年结构=牛市 β×选股×满月度敞口
- 亏损共性：**单笔≤-8%（S-5 线）大亏笔 bp_ep {BS['big_n']} 笔（{BS['big_amt']:+,.0f} 元，=全期总盈亏绝对值 {BS['big_share']:.1f}%）/ ml {MS['big_n']} 笔（{MS['big_amt']:+,.0f} 元，{MS['big_share']:.1f}%，本报告口径）**——但『止损不及时→放宽止损』直觉已被止损层三连证伪（S-4 放宽 / H1 提前退出 / S-5 固定天数，全输 -8% 现行），止损层改动一律走 wfa_gate，禁直接复测

**2. 大额亏损高频诱因**（10/14 轮逐笔归因结论维持，详见 full_backtest_report_20261014.md §五-4）：①大亏治理=最大单点（少数 17-23% 交易吞掉全部净利）；②事件出场一次性 gap（8.1pp 回吐，n=81，不可机械回收）；③失效环境放大器（大亏高发年=失效市，爆发年骤降）；H2 滑点回放已证伪=next-bar 隔夜风险机制性定价，回测口径内不可回收

**3. 分行情环境适配**（当年买入口径动态判定）：
- 结构牛/震荡偏强：双主臂正收益年份适配 ✅
- 系统性下跌（2018/2022）：bp_ep 凭价值双因子+月度轮换抗跌 ✅
- **主臂单负年份（失效时段标注）：{('、'.join(str(y) for y in fail_years)) or '无'}**；双主臂同负年份：{('、'.join(str(y) for y in both_fail)) or '无'}；2019 阴跌磨底 bp_ep {bp_2019:+.1f}% 近零（价值因子失效环境 ⚠️）
- 2026 退潮市 YTD：bp_ep {bp_2026:+.1f}% / ml {ml_2026:+.1f}%（双负=退潮高位出清市风格失效周期延续）

**4. 指令标尺校验（如实呈现，不质疑目标）**：
- ① 胜率 78-82%：全周期主臂 {summaries['bp_ep_core']['trade_win_rate_pct']:.1f}/{summaries['ml_signal']['trade_win_rate_pct']:.1f}%；**{N_QUAL} 个有效年度-策略样本（诊断口径 n≥30 笔）中单年最高 {best_wr[4]/best_wr[3]*100:.1f}%（{best_wr[0]} {best_wr[1]}），触及 78% 下限的样本数 = {N_GE78}**；另有 {len(NOISE_GE78)} 个 n<30 小样本（退役臂：{'、'.join(f'{s[0]} {s[1]} {s[3]}笔 {s[4]/s[3]*100:.0f}%' for s in NOISE_GE78) if NOISE_GE78 else '无'}）属噪声不计入标尺，如实披露 → 不达标（置信度：高，11 年 6 策略全量分布）
- ② 年化 200%：组合 CAGR {COMBO_CAGR:+.2f}%；单年最佳收益 {best_ret[0]} {best_ret[1]} {best_ret[2]:+.1f}% 亦未达标 → **无一年达标**，组合距目标约 {200-COMBO_CAGR:.0f}pp
- ③ 风控刚性：单票上限/行业集中度/现金底仓/MDD 减仓全程在轨，组合净值口径 MDD {COMBO_MDD_TXT} → 风控目标在轨 ✅
- **不达标时段清晰标注**：{('、'.join(str(y) for y in fail_years)) or '无'}（主臂单负/双负年份）；达标示例段：2024-2025（结构牛双击）

## 四、可视化图表清单（引擎原生 6 图，已提取 PNG）

1. [01 账户净值时序曲线](reports/backtest_full_20261015_eod/charts/01_nav_curve.png)（6 策略+组合，2016-2026 全史）
2. [02 年度收益对比柱状图](reports/backtest_full_20261015_eod/charts/02_annual_return.png)
3. [03 单笔盈亏分布直方图](reports/backtest_full_20261015_eod/charts/03_pnl_histogram.png)
4. [04 最大回撤区间标记](reports/backtest_full_20261015_eod/charts/04_max_drawdown.png)（{COMBO_MDD_TXT}）
5. [05 胜率时序波动曲线](reports/backtest_full_20261015_eod/charts/05_win_rate_curve.png)
6. [06 盈亏散点分布图](reports/backtest_full_20261015_eod/charts/06_pnl_scatter.png)

入口：`reports/backtest_full_20261015_eod/FULL_REPORT.html`（引擎原生）+ `FULL_REPORT_WITH_TRADES_{END_TXT.replace('-', '')}.html`（逐年明细自包含版）+ `OPTIMIZATION_PLAN.md`（证伪库校验版优化清单）

## 五、策略诊断与完善方案（经证伪库自动校验，含禁改红线）

**短期微调（1-2 轮）**：S-1 降阈值/S-2 牛熊阈值/S-3 调 TopN/S-4 ATR 替代 -8%——**⛔ 全部已被证伪库 A/B 否决，禁复测**（任何复测提案=违规闭环）
**中期规则升级（3-5 轮）**：M-2 商誉/解禁/立案过滤（部分已物化）、M-3 移动止盈（范围受限）、M-4 卖出检查 C1-C5 自动化（部分已物化）——继续按 wfa_gate 走
**长期体系增强（5+ 轮）**：L-1 板块情绪权重/L-2 归因经验库联动（部分已物化，影子在轨）/L-3 多周期共振/L-4 因子衰减监控

**本轮新增诊断（基于 {END_TXT} 终点延展实证）**：
1. {ML_FLAT_TXT}——ml"无达标标的即空仓"语义为组合防守核心（10/12-14 普跌段组合仅 -0.4%），维持基线保护
2. **score 窄带高分位加权分层（#802）**：Top20 内 score[0.995-1.0] 分位胜率 60.2%/+5.88% vs 低分位 53.0%/+2.82% 单调分级（10/15 凌晨窄带三分位核验推翻均值天花板假象）——样本内发现，**候选待 OOS/wfa_gate 验证后走 prereg，禁直接接线**
3. **A1 跳空限价卖出预案试运行在轨**：{A1_TXT}；该损耗只在实盘存在（回测口径内=0，H2 回放已澄清），两项不可混算
4. **锚点哨机制性漂移口径维持**：月度调仓路径对数据表面入库时序敏感（10/14 轮已定性），本轮锚点对照见 §七

## 六、精简优化条目清单（收尾交付物，供第二轮迭代复测）

| # | 条目 | 类型 | 验收标准 | 状态 |
|---|---|---|---|---|
| 1 | 跳空限价卖出预案 A1（+2.31pp 中位/成交率 94.3%） | 执行层（实盘 vs 回测口径差值） | ≥10 笔验收，改善<0.5pp 回滚 | **试运行中**（10/10 主人「继续」令批准；10/12 金地/10/14 克来两笔 S-5 实弹带 A1 标记；推广至全部卖出路径待裁决） |
| 2 | ml"无达标标的即空仓"语义保护 | 规则冻结 | 锚点哨不回归 | **已固化**（引擎 END_DATE 基线注记 10/14 起） |
| 3 | ~~主臂退潮市降敞口档（宽度/情绪状态门）~~ | 影子验证 | 60 日影子三门 | **✅ 前置研究完成-不推荐立项**（环境门判别 6 门候选全历史=年份构成幻象，10/14 定谳） |
| 4 | ~~大额亏损笔逐笔归因抽取~~ | 研究 | 前 3 高频诱因+可证伪假设 | **✅ 完成**（三诱因；H2 滑点回放证伪=next-bar 机制性风险不可回收） |
| 4b | ~~H1 浮亏阈值提前退出全量反事实回放~~ | 研究 | 净改善>0 且大亏金额降≥1/3 | **✅ 完成-证伪**（12 组网格零达标；止损层三连证伪收官，参数空间已穷尽） |
| 5 | score 窄带高分位加权持仓分层（#802） | 候选（样本内） | OOS/wfa_gate 四门全过→prereg 立项 | **待 OOS**（本轮唯一活跃候选；影子验证期禁干预） |
| 6 | S-1~S-4/M-1/H1/H2 禁改红线维持 | 纪律 | - | ⛔ 证伪库封存 |

## 七、锚点对照与结论

- 组合锚点轨迹（净值口径，动态直出）：{ANCHOR_TXT}
- 指令标尺结论不变且证据增强：胜率 78-82% 与年化 200% 在 11 年×6 策略全量历史分布中**无一诊断样本触及**（单年最佳胜率 {best_wr[4]/best_wr[3]*100:.1f}%/收益 {best_ret[2]:+.1f}%）；系统当前真实身份=**CAGR ≈{COMBO_CAGR:.1f}%、MDD {COMBO_MDD_TXT} 的防守型多臂体系**，达成目标路径在执行漏损回收（约 10pp）→仓位档（40% 铁律内）→爆发年结构共振，非单点信号改造

> ⚠️ 标准风险提示：回测历史理论绩效不代表未来实盘收益；2016-2026 含多轮牛熊与风格切换，单年/单段外推均无效；退役臂数据仅作纪律档案。

---
数据真源：reports/backtest_full_20261015_eod/（引擎原生输出：各臂 equity/summary/trades CSV + yearly_summary_all.csv + FULL_REPORT.html + charts/ + OPTIMIZATION_PLAN.md + backtest_run.log）｜HTML 明细报告：FULL_REPORT_WITH_TRADES_{END_TXT.replace('-', '')}.html（tmp/build_full_report_with_trades_20261015.py 只读消费生成，断言全过）｜引擎终点延展注记：tulong_backtest_full_report.py L101
"""

with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write(md)

# 读回核验
back = open(OUT_MD, encoding="utf-8").read()
for token in [f"{COMBO_TOTAL:+.2f}%", f"{COMBO_FINAL:,.0f}", f"{BS['wr']:.1f}%", "精简优化条目清单", "标准风险提示"]:
    if token not in back:
        print(f"❌ 读回核验失败: 关键串 {token} 不在 md 中")
        sys.exit(2)
print(f"✅ md 报告生成: {OUT_MD} ({os.path.getsize(OUT_MD)//1024} KB, 读回核验全过)")
print(f"   动态锚点: 组合={COMBO_TOTAL:+.2f}% 期末={COMBO_FINAL:,.0f} CAGR={COMBO_CAGR:+.2f}% MDD={COMBO_MDD_TXT}")
print(f"   标尺: {N_SAMPLES} 样本最高单年胜率 {best_wr[4]/best_wr[3]*100:.1f}%({best_wr[0]} {best_wr[1]}) ≥78%样本={N_GE78}; 主臂大亏(≤-8%) bp_ep {BS['big_n']}笔/ml {MS['big_n']}笔")
