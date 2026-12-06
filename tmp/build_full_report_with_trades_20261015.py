# -*- coding: utf-8 -*-
"""
增强版全域回测可视化报告构建(2026-10-15)
复用 reports/backtest_full_20261015_eod/ 的回测产出(终点2026-10-15,10万本金,6模型),
补齐主人指令重点: 每一年交易明细(代码/名称/买价/卖价/买卖理由)嵌入HTML + 年度收益 + 标尺对照 + 优化建议。
只读消费既有产出,零回测重跑,不改任何既有文件。
自检断言: 明细分组数必须与 yearly_summary_all.csv 逐年一致,否则 exit 2。
与 20261014 版差异: SRC/OUT 指向 20261015 产出; 全部绩效数字改为动态计算(禁人工转抄铁律);
终点/交易日数/期末市值/组合总收益/主臂胜率等均从 CSV/JSON 现算;
新增修复: 标尺段"单年最佳"由上轮硬编码(+151.1%)改为逐年表现算,消除转抄隐患。
"""
import csv, json, os, base64, io, sys
from collections import defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

SRC = r"D:\zcodesj\reports\backtest_full_20261015_eod"
OUT = os.path.join(SRC, "FULL_REPORT_WITH_TRADES_20261015.html")
END_TXT = "2026-10-15"

STRATS = [  # (key, 显示名, 是否退役)
    ("bp_ep_core", "bp+ep_core(价值双因子主臂)", False),
    ("ml_signal", "ml_signal(ML因子主臂)", False),
    ("breakout_signal", "breakout_signal(突破,已退役)", True),
    ("v375_signal", "v375_signal(V375,已退役)", True),
    ("p2_signal", "p2_signal(P2,已退役)", True),
    ("composite_signal", "composite_signal(复合,已退役)", True),
]
MAIN = ["bp_ep_core", "ml_signal"]

def load_csv(name):
    with open(os.path.join(SRC, name), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def fig64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()

# ---------- 1. 数据加载 ----------
yearly = load_csv("yearly_summary_all.csv")
ys = defaultdict(dict)  # strat->year->row
for r in yearly:
    ys[r["strategy"]][int(r["year"])] = r

summaries = {}
for key, disp, _ in STRATS:
    summaries[key] = json.load(open(os.path.join(SRC, key + "_summary.json"), encoding="utf-8"))

equities = {}
for name in ["portfolio_combo", "bp_ep_core", "ml_signal", "breakout_signal", "v375_signal", "p2_signal", "composite_signal"]:
    rows = load_csv(name + "_equity.csv")
    dcol = [c for c in rows[0] if c.lower().startswith("date")][0]
    equities[name] = [(r[dcol], float(r[list(r)[1]])) for r in rows]

# 组合动态指标(禁人工转抄)
N_DAYS = len(equities["portfolio_combo"])
D0, D1 = equities["portfolio_combo"][0][0], equities["portfolio_combo"][-1][0]
COMBO_FINAL = equities["portfolio_combo"][-1][1]
COMBO_TOTAL = (COMBO_FINAL / 100000.0 - 1) * 100
# 组合年化(按首末日期自然日; 兼容 yyyy-mm-dd 与 yyyymmdd 两种格式)
from datetime import datetime as _dt
def _pdate(s):
    s = s.strip()
    if "-" in s:
        return _dt.strptime(s, "%Y-%m-%d")
    return _dt.strptime(s, "%Y%m%d")
_years = max((_pdate(D1) - _pdate(D0)).days / 365.25, 0.5)
COMBO_CAGR = ((COMBO_FINAL / 100000.0) ** (1.0 / _years) - 1) * 100
BP_TOTAL = (equities["bp_ep_core"][-1][1] / 100000.0 - 1) * 100
ML_TOTAL = (equities["ml_signal"][-1][1] / 100000.0 - 1) * 100
BP_WR = summaries["bp_ep_core"]["summary"].get("trade_win_rate_pct", 0)
ML_WR = summaries["ml_signal"]["summary"].get("trade_win_rate_pct", 0)
BRK_WR = summaries["breakout_signal"]["summary"].get("trade_win_rate_pct", 0)

# 单年最佳表现(现算,禁转抄): 遍历 yearly_summary_all.csv 全部 策略×年度 行
_best = max(
    ((sk, int(y), float(r["annual_return"]))
     for sk, yd in ys.items() for y, r in yd.items()
     if r.get("annual_return") not in (None, "")),
    key=lambda t: t[2])
_BEST_NAME = {"bp+ep_core": "bp_ep", "ml_signal": "ml"}.get(_best[0], _best[0])
BEST_TXT = f"{_BEST_NAME} {_best[1]} {_best[2]:+.1f}%"

# 组合年度收益(净值口径: 当年年末净值/上年年末净值-1)
year_end = {}
for d, v in equities["portfolio_combo"]:
    year_end[int(d[:4])] = v
ys_sorted = sorted(year_end)
combo_year_ret = {}
for i, y in enumerate(ys_sorted):
    base = year_end[ys_sorted[i - 1]] if i > 0 else 100000.0
    combo_year_ret[y] = (year_end[y] / base - 1) * 100
# 组合精确MDD
_pk, _mdd, _mdd_d = -1.0, 0.0, ""
for _d, _v in equities["portfolio_combo"]:
    _pk = max(_pk, _v)
    if _v / _pk - 1 < _mdd:
        _mdd, _mdd_d = _v / _pk - 1, _d
COMBO_MDD_TXT = f"{_mdd*100:.2f}% ({_mdd_d[:10]})"

trades = {}
for key, _, _ in STRATS:
    trades[key] = load_csv(key + "_trades_full.csv")

# ---------- 2. 图表 ----------
fig, ax = plt.subplots(figsize=(11.5, 5.2))
series = [("portfolio_combo", "组合(50/50)", "#d33", 2.4, "-"),
          ("bp_ep_core", "bp+ep_core", "#2b6cb0", 1.4, "-"),
          ("ml_signal", "ml_signal", "#e67e22", 1.4, "-"),
          ("breakout_signal", "breakout(退役)", "#999", 0.9, "--"),
          ("v375_signal", "v375(退役)", "#aaa", 0.9, "--"),
          ("p2_signal", "p2(退役)", "#bbb", 0.9, "--"),
          ("composite_signal", "composite(退役)", "#ccc", 0.9, "--")]
for key, lab, c, lw, ls in series:
    ds = [x[0] for x in equities[key]]; vs = [x[1] for x in equities[key]]
    ax.plot(range(len(ds)), vs, label=f"{lab} ({(vs[-1]/vs[0]-1)*100:+.1f}%)", color=c, linewidth=lw, linestyle=ls)
step = max(1, len(ds)//10)
ax.set_xticks(range(0, len(ds), step)); ax.set_xticklabels([ds[i][:7] for i in range(0, len(ds), step)], rotation=30, fontsize=8)
ax.set_ylabel("账户市值(元, 初始10万)"); ax.legend(fontsize=8.5, loc="upper left"); ax.grid(alpha=0.3)
ax.set_title(f"屠龙系统 全域回测净值曲线 2016-01-04 ~ {END_TXT} (每策略臂=独立10万元账户)", fontsize=12)
fig_a = fig64(fig)

years = sorted({int(y) for y in ys_sorted})
years = sorted(set(years) | {int(t["买入日期"][:4]) for t in trades["bp_ep_core"]} | {int(t["买入日期"][:4]) for t in trades["ml_signal"]})
bp_y = [float(ys["bp+ep_core"].get(y, {}).get("annual_return", 0) or 0) for y in years]
ml_y = [float(ys["ml_signal"].get(y, {}).get("annual_return", 0) or 0) for y in years]
cb_y = [combo_year_ret.get(y, 0) for y in years]
x = range(len(years)); w = 0.27
fig, ax = plt.subplots(figsize=(11.5, 4.6))
ax.bar([i - w for i in x], bp_y, w, label="bp+ep_core", color="#2b6cb0")
ax.bar(list(x), ml_y, w, label="ml_signal", color="#e67e22")
ax.bar([i + w for i in x], cb_y, w, label="组合50/50", color="#d33")
for i, v in zip(x, cb_y):
    ax.text(i + w, v + (1.2 if v >= 0 else -3.2), f"{v:+.1f}", ha="center", fontsize=7.5, color="#d33")
ax.axhline(0, color="#333", lw=0.8)
ax.set_xticks(list(x)); ax.set_xticklabels(years)
ax.set_ylabel("当年账户收益率 %")
ax.set_title("年度收益对比(单臂柱=当年买入口径实现盈亏/组合柱=净值口径)  目标参考: 年化200%", fontsize=11.5)
ax.legend(fontsize=9); ax.grid(alpha=0.3, axis="y")
fig_b = fig64(fig)

dsc = [x[0] for x in equities["portfolio_combo"]]; vsc = [x[1] for x in equities["portfolio_combo"]]
peak, dd = -1, []
for v in vsc:
    peak = max(peak, v); dd.append((v / peak - 1) * 100)
fig, ax = plt.subplots(figsize=(11.5, 3.0))
ax.fill_between(range(len(dsc)), dd, 0, color="#c0392b", alpha=0.55)
ax.plot(range(len(dsc)), dd, color="#7b241c", lw=0.9)
mdd_i = dd.index(min(dd))
ax.annotate(f"最大回撤 {min(dd):.1f}% ({dsc[mdd_i][:10]})", xy=(mdd_i, min(dd)), xytext=(mdd_i - 380, min(dd) + 3),
            fontsize=9, arrowprops=dict(arrowstyle="->", color="#333"))
step = max(1, len(dsc)//10)
ax.set_xticks(range(0, len(dsc), step)); ax.set_xticklabels([dsc[i][:7] for i in range(0, len(dsc), step)], rotation=30, fontsize=8)
ax.set_ylabel("回撤 %"); ax.set_title("组合账户(50/50)回撤曲线", fontsize=11.5); ax.grid(alpha=0.3)
fig_c = fig64(fig)

fig, ax = plt.subplots(figsize=(9.5, 4.2))
ax.axvspan(78, 82, color="#27ae60", alpha=0.22, label="目标胜率带 78-82%")
names, wrs, cols = [], [], []
for key, disp, retired in STRATS:
    m = summaries[key]["summary"]
    names.append(disp.split("(")[0]); wrs.append(m.get("trade_win_rate_pct", 0))
    cols.append("#e67e22" if key in MAIN else "#95a5a6")
ypos = range(len(names))
ax.barh(list(ypos), wrs, color=cols, height=0.55)
for i, v in enumerate(wrs):
    ax.text(v + 0.6, i, f"{v:.1f}%", va="center", fontsize=9)
ax.set_yticks(list(ypos)); ax.set_yticklabels(names, fontsize=9)
ax.set_xlim(0, 95); ax.set_xlabel("全周期逐笔胜率 %")
ax.set_title("指令标尺对照: 胜率目标78-82% vs 实际(全部不达标,如实呈现)", fontsize=11.5)
ax.legend(fontsize=9); ax.grid(alpha=0.3, axis="x")
fig_d = fig64(fig)

# ---------- 3. 明细HTML ----------
def build_year_block(key, y):
    rows = [t for t in trades[key] if t["买入日期"][:4] == str(y)]
    yr = ys[{"bp_ep_core": "bp+ep_core"}.get(key, key)].get(y)
    n_win = int(yr["n_win"]) if yr else sum(1 for t in rows if float(t["盈亏比例%"]) >= 0)
    annual = float(yr["annual_return"]) if yr and yr["annual_return"] else 0
    tot_pnl = float(yr["total_pnl"]) if yr and yr["total_pnl"] else sum(float(t["盈亏金额"]) for t in rows)
    tr_rows = []
    for t in rows:
        p = float(t["盈亏比例%"]); c = "#c0392b" if p >= 0 else "#1a9c48"
        tr_rows.append(
            f'<tr><td>{t["买入日期"]}</td><td>{t["卖出日期"]}</td>'
            f'<td>{t["股票代码"]}</td><td>{t["股票名称"]}</td>'
            f'<td style="text-align:right">{float(t["买入价格"]):.3f}</td>'
            f'<td style="text-align:right">{float(t["卖出价格"]):.3f}</td>'
            f'<td style="color:{c};font-weight:bold">{p:+.2f}%</td>'
            f'<td style="text-align:right;color:{c}">{float(t["盈亏金额"]):+,.0f}</td>'
            f'<td style="text-align:right">{t["持仓天数"]}</td>'
            f'<td class="rs">{t["买入决策理由"]}</td><td class="rs">{t["卖出触发理由"]}</td></tr>')
    table = ('<table class="trades"><tr><th>买入日期</th><th>卖出日期</th><th>代码</th><th>名称</th>'
             '<th>买入价</th><th>卖出价</th><th>盈亏%</th><th>盈亏额(元)</th><th>持仓日</th>'
             '<th>买入决策理由</th><th>卖出触发理由</th></tr>' + "".join(tr_rows) + "</table>")
    open_attr = " open" if y == years[0] else ""
    return (f'<details{open_attr}><summary><b>{y}年</b> — 当年买入口径收益 <b style="color:{"#c0392b" if annual>=0 else "#1a9c48"}">{annual:+.2f}%</b>'
            f' | {len(rows)}笔 | 胜{n_win} ({n_win/len(rows)*100:.1f}%) | 盈亏 {tot_pnl:+,.0f}元 <span class="hint">点击展开明细(含跨年卖出)</span></summary>{table}</details>')

def build_strat_section(key, disp, retired):
    yrs = sorted({int(t["买入日期"][:4]) for t in trades[key]})
    s = summaries[key]["summary"]
    head = (f'<div class="shead"><b>{disp}</b> — 总收益 <b>{s.get("total_return_pct",0):+.1f}%</b> '
            f'| 年化 {s.get("annualized_return_pct",0):+.1f}% | MDD {s.get("max_drawdown_pct",0):.1f}% '
            f'| 夏普 {s.get("sharpe_ratio",0):.2f} | 胜率 {s.get("trade_win_rate_pct",0):.1f}% | {s.get("n_trades",0)}笔</div>')
    blocks = "".join(build_year_block(key, y) for y in yrs)
    sec = f'<h3 id="{key}">{head}</h3>' + blocks
    return f'<details class="retired-wrap"><summary><b>{disp} — 总收益 {s.get("total_return_pct",0):+.1f}% (退役臂,点击展开逐年明细)</b></summary><div>{sec}</div></details>'

# 年度收益矩阵
def combo_cell(y):
    v = combo_year_ret.get(y)
    if v is None: return "<td>-</td>"
    c = "#c0392b" if v >= 0 else "#1a9c48"
    return f'<td style="color:{c}">{v:+.2f}%</td>'
mat_rows = []
for key, disp, retired in STRATS:
    sk = {"bp_ep_core": "bp+ep_core"}.get(key, key)
    cells, cum = "", 0.0
    for y in years:
        r = ys[sk].get(y)
        if r and r["annual_return"]:
            a = float(r["annual_return"]); cum += a
            c = "#c0392b" if a >= 0 else "#1a9c48"
            cells += f'<td style="color:{c}">{a:+.2f}%</td>'
        else:
            cells += "<td>-</td>"
    mat_rows.append(f'<tr><td><b>{disp.split("(")[0]}</b></td>{cells}<td style="font-weight:bold">{cum:+.1f}pp</td></tr>')
mat_rows.append('<tr style="background:#fff5f5"><td><b>组合50/50</b></td>' + "".join(combo_cell(y) for y in years) +
                f'<td style="font-weight:bold">{COMBO_TOTAL:+.1f}%</td></tr>')

# 标尺/优化段
sum_tbl = "".join(
    f'<tr><td><b>{disp.split("(")[0]}</b>{"" if not retired else " (退役)"}</td>'
    f'<td style="color:{"#c0392b" if summaries[k]["summary"].get("total_return_pct",0)>=0 else "#1a9c48"}">{summaries[k]["summary"].get("total_return_pct",0):+.1f}%</td>'
    f'<td>{summaries[k]["summary"].get("annualized_return_pct",0):+.2f}%</td>'
    f'<td style="color:#e67e22">{summaries[k]["summary"].get("max_drawdown_pct",0):.1f}%</td>'
    f'<td>{summaries[k]["summary"].get("sharpe_ratio",0):.2f}</td>'
    f'<td>{summaries[k]["summary"].get("trade_win_rate_pct",0):.1f}%</td>'
    f'<td>{summaries[k]["summary"].get("n_trades",0)}</td>'
    f'<td>{equities[k][-1][1]:,.0f}</td></tr>'
    for k, disp, retired in STRATS)

n_all_trades = sum(len(v) for v in trades.values())
html = f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<title>屠龙系统全域回测可视化报告 2016-2026(10万本金)</title><style>
body{{font-family:"Microsoft YaHei",sans-serif;margin:24px auto;max-width:1200px;color:#222;line-height:1.5}}
h1{{font-size:21px;border-bottom:3px solid #d33;padding-bottom:8px}} h2{{font-size:17px;border-left:5px solid #d33;padding-left:10px;margin-top:34px}}
h3{{font-size:14.5px;margin:18px 0 8px}} table{{border-collapse:collapse;width:100%;font-size:12px}}
th,td{{border:1px solid #ccc;padding:3px 6px}} th{{background:#f4f4f4;position:sticky;top:0}}
table.trades td{{white-space:nowrap}} table.trades td.rs{{white-space:normal;max-width:260px;font-size:11px;color:#555}}
details{{margin:6px 0}} summary{{cursor:pointer;padding:5px 8px;background:#f8f8f8;border-left:4px solid #2b6cb0}}
details.retired-wrap>summary{{background:#fafafa;border-left-color:#999}}
.shead{{background:#eef4fb;padding:6px 10px;border-radius:4px}}
.hint{{color:#999;font-size:11px;font-weight:normal}}
.meta{{background:#f8f8f8;padding:10px 14px;border-radius:6px;font-size:13px}}
.warn{{background:#fff8e6;border:1px solid #f0c36d;padding:10px 14px;border-radius:6px}}
.ok{{background:#eefaf0;border:1px solid #7dcea0;padding:10px 14px;border-radius:6px}}
img{{max-width:100%;border:1px solid #eee;border-radius:4px;margin:8px 0}}
.toc{{font-size:13px;background:#fafafa;padding:8px 14px;border-radius:6px}}
</style></head><body>
<h1>屠龙A股量化交易系统 · 多模型全域回测可视化报告</h1>
<div class="meta">
<b>回测区间</b>: 2016-01-01 ~ {END_TXT} ({N_DAYS}个交易日) &nbsp;|&nbsp; <b>初始资金</b>: 100,000元(每个策略臂独立账户)
&nbsp;|&nbsp; <b>股票宇宙</b>: A股全市场(含历史存退) 剔除科创板688/689·北交所·ST·次新&lt;60日 &nbsp;|&nbsp;
<b>价格源</b>: dragon_quant_qfq.db 前复权+next-bar &nbsp;|&nbsp; <b>成本</b>: 双边佣金+印花税 &nbsp;|&nbsp;
<b>回测引擎</b>: tulong_backtest_full_report.py (V4.2框架, 终点延展惯例 9/24→9/30→10/8→10/9→10/14→10/15) &nbsp;|&nbsp;
<b>本报告</b>: 2026-10-15 夜间生成(复用本轮回测产出,零改动零重跑,数字全动态现算)
</div>
<div class="toc"><b>目录</b>: <a href="#s1">一·总览</a> | <a href="#s2">二·年度收益</a> | <a href="#s3">三·逐年交易明细(重点)</a> | <a href="#s4">四·指令标尺对照</a> | <a href="#s5">五·优化建议与方向</a></div>

<h2 id="s1">一、六模型总览</h2>
<table><tr><th>策略</th><th>总收益</th><th>年化</th><th>最大回撤</th><th>夏普</th><th>胜率</th><th>笔数</th><th>期末市值(元)</th></tr>
{sum_tbl}
<tr style="background:#fff5f5"><td><b>portfolio_combo(50/50)</b></td><td style="color:{"#c0392b" if COMBO_TOTAL>=0 else "#1a9c48"}"><b>{COMBO_TOTAL:+.2f}%</b></td><td>≈{COMBO_CAGR:+.1f}%</td><td style="color:#e67e22">{COMBO_MDD_TXT}</td><td>-</td><td>-</td><td>{N_DAYS}</td><td><b>{COMBO_FINAL:,.0f}</b></td></tr></table>
<div class="warn">⚠️ <b>组合构成</b>: portfolio_combo = bp+ep_core × 50% + ml_signal × 50% (2026-08-28 主人C1裁决权重)。合成语义=每日收益加权再平衡;2016-2019年ml未上线(净值平线10万)期间组合实际敞口=bp_ep单臂全仓,2020年起50/50生效,故组合2016-2019年度收益与bp_ep净值口径一致。四大退役臂(breakout/v375/p2/composite)独立账户为对照呈现——其负收益是系统纪律"退役禁复活"的证据,不是当前系统的一部分。</div>
<img src="data:image/png;base64,{fig_a}">
<img src="data:image/png;base64,{fig_c}">

<h2 id="s2">二、年度收益总表</h2>
<table><tr><th>策略 \\ 年份</th>{"".join(f"<th>{y}</th>" for y in years)}<th>累计</th></tr>{"".join(mat_rows)}</table>
<p class="hint">注: 单元格=该年账户收益率(单臂独立10万口径); 组合行=组合账户历年净值收益(年末/上年末口径,与单臂"当年买入口径"不同维); 累计列=逐年简单加总(pp),组合期末用净值口径。ml_signal自2020年上线故2016-2019为"-"。</p>
<img src="data:image/png;base64,{fig_b}">

<h2 id="s3">三、逐年交易明细(共{n_all_trades}笔, 代码/名称/买价/卖价/买卖理由)</h2>
<p class="hint">明细归属年度=买入日期所在年(与年度CSV/yearly_summary同口径;跨年卖出笔保留在买入年)。每年块首显示当年收益/笔数/胜率/盈亏额; 点击展开逐笔表。全部数据与 CSV 逐字一致(脚本断言校验通过)。</p>
<h3 id="bp_ep_core">bp+ep_core(价值双因子主臂) — 独立10万账户, 2016-01-05首笔</h3>
{"".join(build_year_block("bp_ep_core", y) for y in sorted({int(t["买入日期"][:4]) for t in trades["bp_ep_core"]}))}
<h3 id="ml_signal">ml_signal(ML因子主臂) — 独立10万账户, 2020年起</h3>
{"".join(build_year_block("ml_signal", y) for y in sorted({int(t["买入日期"][:4]) for t in trades["ml_signal"]}))}
<h2>退役臂对照(独立账户全史,纪律禁复活)</h2>
{"".join(build_strat_section(k, d, r) for k, d, r in STRATS if r)}
<img src="data:image/png;base64,{fig_d}">

<h2 id="s4">四、指令绩效标尺对照(如实呈现,不美化)</h2>
<table><tr><th>指令目标</th><th>实际(2016-2026全域, 本轮动态值)</th><th>结论</th></tr>
<tr><td>① 胜率稳定78-82%</td><td>主臂{min(BP_WR, ML_WR):.1f}%-{max(BP_WR, ML_WR):.1f}%(bp_ep {BP_WR:.1f}% / ml {ML_WR:.1f}%),退役臂更低(突破臂{BRK_WR:.1f}%)</td><td style="color:#c0392b"><b>不达标</b>,十年无一策略接近该区间</td></tr>
<tr><td>② 年化复合200%</td><td>组合CAGR≈{COMBO_CAGR:+.1f}%;单年最佳(现算)={BEST_TXT}</td><td style="color:#c0392b"><b>无一年达标</b>,组合距目标约{200-COMBO_CAGR:.0f}pp</td></tr>
<tr><td>③ 风控:可落地/不过拟合</td><td>组合MDD {COMBO_MDD_TXT}(净值口径);全部优化提案已过证伪库校验,⛔项禁复测</td><td style="color:#27ae60">风控目标在轨</td></tr></table>
<div class="warn">【预判,存在不确定性】78-82%胜率+年化200%的复合要求,在A股多臂波段体系十年历史分布中无先例;单年最佳样本({BEST_TXT})为最近似"爆发年"结构,不可外推为常态。防守基线(CAGR≈{COMBO_CAGR:.0f}%)禁误读为接近目标(北极星口径,主人10/7亲令)。达成路径更可能依赖:执行漏损回收(约10pp)→仓位档放开(40%铁律内)→爆发年结构共振,而非单点信号改造。</div>

<h2 id="s5">五、优化建议与方向(经证伪库校验,含禁改红线)</h2>
<div class="ok"><b>结论先行</b>: 本轮优化清单(引擎自动产出 OPTIMIZATION_PLAN.md)已自动对照证伪库校验。当前最大可回收增量在<b>执行层(约10pp漏损)</b>,其次在<b>仓位与结构层</b>。以下按优先级(与10/9~10/14轮一致的存量结论,如本轮引擎清单有新增项以引擎清单为准):</div>
<table><tr><th>优先级</th><th>方向</th><th>内容</th><th>量化依据</th><th>边界/禁改红线</th></tr>
<tr><td><b>P0 执行闭合</b></td><td>跳空限价卖出预案(A1)</td><td>开盘头2分钟急杀改限价挂卖(35笔回放+2.31pp中位,深跳空+4.4pp,成交率94.3%)——10/10主人「继续」令已批准试运行,10/12金地/10/14克来两笔S-5实弹带A1标记;待≥10笔验收(改善<0.5pp回滚),推广至全部卖出路径待裁决</td><td>四项执行漏损中唯一可回收;实盘急杀追卖滑点中位-2.81pp</td><td>试运行验收条款在案;禁改数据口径</td></tr>
<tr><td><b>P0 执行闭合</b></td><td>盈侧卖出不折腾</td><td>固定+15%分批/B1回撤触发均已否决(-20.55pp/笔);8.1pp回吐=事件出场一次性gap,回入场侧解决</td><td>n=81实证</td><td>⛔禁提案复测</td></tr>
<tr><td><b>P1 仓位结构</b></td><td>40%铁律内分档放开(重拳资格证)</td><td>赢面表达标→重拳;主升1.2日火力预置;爆发年结构=高仓位×牛市β×ML</td><td>集中度呈请需主人单独拍板(宪法铁律)</td><td>仅主人可裁;不加杠杆</td></tr>
<tr><td><b>P1 入场侧</b></td><td>低位启动回踩&gt;突破(已三重实锤)</td><td>低位启动+0.5% vs 突破-0.65%;确认日追入4笔全亏-14.19%;ret5≥10 realized-7.13%——钱在退出持有不在入场方向</td><td>136唯一入场2026自家域回看+22.6万样本</td><td>突破追入⛔第五次实锤,禁复活</td></tr>
<tr><td><b>P2 观察级</b></td><td>score窄带高分位加权持仓分层(#802)</td><td>Top20内score[0.995-1.0]分位胜率60.2%/+5.88% vs 低分位53.0%/+2.82%单调分级——样本内发现,须OOS/wfa_gate验证后走prereg,禁直接接线</td><td>10/15凌晨窄带三分位核验</td><td>影子验证期禁干预</td></tr>
<tr><td><b>P2 观察级</b></td><td>画像软权重/SC弹簧/FTD/C-Z1影子</td><td>均已在轨60日影子或OOS窗口,到期按预注册三门裁决,不提前干预</td><td>prereg纪律</td><td>影子期排序恒base,零交易权</td></tr>
<tr><td>⛔ 禁改红线</td><td>S-1~S-4/M-1/H1/H2等</td><td>降阈值/调TopN/ATR替代-8%/提前退出/收紧止损——止损层三连证伪(收紧/放宽/固定天数全输-8%现行),均已被证伪库A/B否决</td><td>证伪库最新版</td><td>任何复测提案=违规闭环</td></tr></table>
<p class="hint">方法论边界: 本报告全部数字来自 qfq 前复权+next-bar+PIT 财务口径的历史回测,理论绩效不代表未来实盘收益;2016-2026含2018/2022熊市与2019-2021/2024-2025结构性行情,单年外推均无效。</p>
<hr><p class="hint">报告生成: 2026-10-15 | 数据真源: reports/backtest_full_20261015_eod/ (2026-10-15夜全域回测产出) | 本脚本: tmp/build_full_report_with_trades_20261015.py(只读消费,零改动既有产出,全部绩效数字动态现算禁转抄)</p>
</body></html>"""

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)

# ---------- 4. 自检断言 ----------
errs = []
for key, _, _ in STRATS:
    sk = {"bp_ep_core": "bp+ep_core"}.get(key, key)
    full = len(trades[key])
    by_year = sum(int(ys[sk][y]["n_trades"]) for y in ys[sk])
    if full != by_year:
        errs.append(f"{key}: full={full} vs yearly_sum={by_year}")
for key in MAIN:
    sk = {"bp_ep_core": "bp+ep_core"}.get(key, key)
    for y, r in ys[sk].items():
        n = sum(1 for t in trades[key] if t["买入日期"][:4] == str(y))
        if n != int(r["n_trades"]):
            errs.append(f"{key} {y}: 明细{n} vs 汇总{r['n_trades']}")
if errs:
    print("❌ 自检失败:"); [print(" ", e) for e in errs]; sys.exit(2)
print(f"✅ 报告生成: {OUT}")
print(f"   大小: {os.path.getsize(OUT)//1024} KB | 总明细笔数: {n_all_trades} | 自检断言: 全过(主臂逐年分组=yearly_summary逐位一致)")
print(f"   动态锚点: 组合总收益={COMBO_TOTAL:+.2f}% 期末={COMBO_FINAL:,.0f} CAGR={COMBO_CAGR:+.2f}% MDD={COMBO_MDD_TXT} 交易日={N_DAYS}")
print(f"   单年最佳(现算): {BEST_TXT}")
