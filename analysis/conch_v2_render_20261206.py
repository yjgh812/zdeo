# -*- coding: utf-8 -*-
"""把 conch_v2_screen_*.csv + validation json 渲染成看板 HTML 片段。"""
import json
import html

import pandas as pd

CSV = r"D:\zcodesj\data\conch_v2_screen_20261204.csv"
JS = r"D:\zcodesj\data\conch_v2_validation_20261204.json"
OUT = (r"D:\zcodesj\.zcode\v2\visualizations"
       r"\a732393acedb9abd537015593dac5758baa8cd87c4cacf5a3965b466a85536a8\conch-v2-board.html")

df = pd.read_csv(CSV, dtype={"代码": str})
vj = json.load(open(JS, encoding="utf-8"))
res = {r["kind"]: r for r in vj["results"]}
by_year = res.get("BY_YEAR_x60_pp", {})


def pct(v, plus=True):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return '<span class="text-muted">—</span>'
    x = float(v)
    col = "var(--red)" if x > 0 else ("var(--green)" if x < 0 else "var(--muted-foreground)")
    return f'<span class="tabular-nums" style="color:{col}">{x:+.2f}%</span>'


def pp(v):
    if v is None:
        return '<span class="text-muted">—</span>'
    x = float(v)
    col = "var(--red)" if x > 0 else ("var(--green)" if x < 0 else "var(--muted-foreground)")
    return f'<span class="tabular-nums" style="color:{col}">{x:+.2f}pp</span>'


def badge(txt, kind="muted"):
    if kind == "hot":
        return f'<span class="viz-badge" style="color:var(--red)">{txt}</span>'
    return f'<span class="viz-badge">{txt}</span>'


HEAD = ("<tr><th>代码</th><th>名称</th><th>行业</th><th>概念</th><th class='text-end'>现价</th>"
        "<th class='text-end'>涨跌幅</th><th class='text-end'>5日</th><th>热点</th>"
        "<th class='text-end'>箱底</th><th class='text-end'>箱顶</th><th class='text-end'>距箱顶</th>"
        "<th class='text-end'>前期跌幅</th><th class='text-end'>底部天数</th><th class='text-end'>缩量</th>"
        "<th class='text-end'>收敛</th><th class='text-end'>箱内位置</th><th>剔除原因</th></tr>")


def table(sub):
    if len(sub) == 0:
        return '<p class="text-small text-muted">今日无符合本口径的标的。</p>'
    out = ['<div class="table-responsive"><table class="table table-sm">', HEAD]
    for r in sub.itertuples():
        hot = badge("是", "hot") if r.热点 == "是" else '<span class="text-muted text-small">否</span>'
        reason = "" if pd.isna(getattr(r, "原因", None)) else str(r.原因)
        lowp = ' <span class="viz-badge" style="color:var(--orange)">低价</span>' if getattr(r, "低价风险", "") == "是" else ""
        out.append(
            "<tr>"
            f"<td class='text-nowrap'>{r.代码}</td><td class='text-nowrap'>{html.escape(str(r.名称))}{lowp}</td>"
            f"<td>{html.escape(str(r.行业))}</td><td class='text-small'>{html.escape(str(r.概念) if pd.notna(r.概念) else '')}</td>"
            f"<td class='text-end tabular-nums'>{r.现价:.2f}</td><td class='text-end'>{pct(r.涨跌幅)}</td>"
            f"<td class='text-end'>{pct(r.近5日涨幅)}</td><td>{hot}</td>"
            f"<td class='text-end tabular-nums'>{r.箱底:.2f}</td><td class='text-end tabular-nums'>{r.箱顶:.2f}</td>"
            f"<td class='text-end'>{pct(r.距箱顶)}</td><td class='text-end'>{pct(r.前期跌幅)}</td>"
            f"<td class='text-end tabular-nums'>{int(r.底部天数)}</td><td class='text-end tabular-nums'>{r.缩量比:.2f}</td>"
            f"<td class='text-end tabular-nums'>{r.波动收敛:.2f}</td><td class='text-end tabular-nums'>{r.箱内位置:.2f}</td>"
            f"<td class='text-small text-muted'>{html.escape(reason)}</td>"
            "</tr>")
    out.append("</table></div>")
    return "\n".join(out)


amb = df[df.方法 == "底部埋伏"]
watch = df[df.方法 == "底部观察"]
confirm = df[df.方法.isin(["突破确认", "突破确认(强势)", "突破初启(等回踩)"])]
reject = df[df.方法 == "今日破顶(不合格)"]

n_all = 4362
funnel = vj.get("funnel", [])
width = 12.2

val_rows = [
    ("底部埋伏 V2", "AMBUSH_V2", "2016-2026 月度截面 5,034"),
    ("旧底部池 V1.3", "V13_AMBUSH_BASELINE", "旧口径对照 383"),
    ("突破确认 A（回踩）", "CONFIRM_V2_RETEST", "事件 762"),
    ("突破确认 B（强势）", "CONFIRM_V2_STRONG", "事件 350"),
    ("旧突破确认 V1.3", "V13_CONFIRM_BASELINE", "旧口径对照 7,680"),
]
vrows = []
for label, key, desc in val_rows:
    r = res.get(key, {})
    vrows.append(
        "<tr>"
        f"<td class='text-nowrap'>{label}</td><td class='text-small text-muted'>{desc}</td>"
        f"<td class='text-end'>{pp(r.get('x20_mean_pp'))}</td>"
        f"<td class='text-end'>{pp(r.get('x60_mean_pp'))}</td>"
        f"<td class='text-end'>{pp(r.get('x120_mean_pp'))}</td>"
        f"<td class='text-end tabular-nums'>{r.get('x60_win_pct', '—')}%</td>"
        f"<td class='text-end tabular-nums'>{str(r.get('failback20_pct')) + '%' if r.get('failback20_pct') is not None else '—'}</td>"
        "</tr>")

years = ["2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"]
yrows = []
for y in years:
    a = by_year.get("ambush", {}).get(y)
    v = by_year.get("v13", {}).get(y)
    c = by_year.get("confirm", {}).get(y)
    yrows.append(f"<tr><td class='tabular-nums'>{y}</td><td class='text-end'>{pp(a)}</td>"
                 f"<td class='text-end'>{pp(v)}</td><td class='text-end'>{pp(c)}</td></tr>")

frag = f"""
<div id="conch-v2-board">
  <div class="viz-row" style="justify-content:space-between;align-items:baseline">
    <h2 style="margin:0">海螺式 V2.0 · 全 A 双法清单</h2>
    <span class="text-small text-muted">数据日 2026-12-04 · 收盘口径 · 零交易动作</span>
  </div>

  <div class="viz-grid" style="margin-top:10px">
    <div class="card viz-stat"><div class="text-small text-muted">有效宇宙</div><div class="viz-stat-value tabular-nums">{n_all:,}</div><div class="text-small text-muted">上市≥250日 · 非ST · 价≤30</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">底部埋伏</div><div class="viz-stat-value tabular-nums" style="color:var(--primary)">{len(amb)}</div><div class="text-small text-muted">严格箱体收缩</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">底部观察</div><div class="viz-stat-value tabular-nums">{len(watch)}</div><div class="text-small text-muted">放宽一档，未达严格</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">突破确认</div><div class="viz-stat-value tabular-nums">{len(confirm)}</div><div class="text-small text-muted">回踩/强势确认，今日 0</div></div>
  </div>

  <div class="viz-row" style="margin:10px 0 4px;gap:16px">
    <span class="text-small"><span style="color:var(--red)">●</span> 市场宽度 {width}% &lt; 40% 执行闸门</span>
    <span class="text-small text-muted">漏斗：4362 → 成熟1574 → 深跌921 → 箱体143 → 缩量89 → 收敛25 → 箱内18 → 埋伏14</span>
  </div>

  <div class="nav nav-pills" role="tablist" aria-label="海螺V2清单">
    <button class="nav-link active" id="tab-amb" role="tab" aria-controls="pane-amb" aria-selected="true" type="button">底部埋伏 {len(amb)}</button>
    <button class="nav-link" id="tab-watch" role="tab" aria-controls="pane-watch" aria-selected="false" type="button">底部观察 {len(watch)}</button>
    <button class="nav-link" id="tab-confirm" role="tab" aria-controls="pane-confirm" aria-selected="false" type="button">突破确认 {len(confirm)}</button>
    <button class="nav-link" id="tab-reject" role="tab" aria-controls="pane-reject" aria-selected="false" type="button">今日破顶 {len(reject)}</button>
    <button class="nav-link" id="tab-valid" role="tab" aria-controls="pane-valid" aria-selected="false" type="button">验证</button>
  </div>

  <div id="pane-amb" role="tabpanel" aria-labelledby="tab-amb" style="margin-top:8px">
    {table(amb)}
  </div>
  <div id="pane-watch" role="tabpanel" aria-labelledby="tab-watch" style="margin-top:8px" hidden>
    {table(watch)}
  </div>
  <div id="pane-confirm" role="tabpanel" aria-labelledby="tab-confirm" style="margin-top:8px" hidden>
    <p class="text-small" style="margin:6px 0 10px">今日 0 只：全市场 17 只破顶股均被底部结构剔除（底部未成熟 / 急跌反弹振幅过大 / 未缩量 / 波动未收敛），无一只满足“箱体突破 + 放量 + 缩量回踩 + 守住箱顶”。</p>
    {table(confirm)}
  </div>
  <div id="pane-reject" role="tabpanel" aria-labelledby="tab-reject" style="margin-top:8px" hidden>
    <p class="text-small" style="margin:6px 0 10px">今日全市场破 120 日箱顶的 17 只（价≤30、非ST）——它们不是海螺式底部：中位底部天数 24 日、缩量比 1.41（放量）、波动收敛 1.37（发散），属急跌反弹/追高型。</p>
    {table(reject)}
  </div>
  <div id="pane-valid" role="tabpanel" aria-labelledby="tab-valid" style="margin-top:8px" hidden>
    <div class="table-responsive"><table class="table table-sm">
      <tr><th>口径</th><th>样本</th><th class="text-end">T+20 超额</th><th class="text-end">T+60 超额</th><th class="text-end">T+120 超额</th><th class="text-end">T+60 胜率</th><th class="text-end">20日跌回确认线下</th></tr>
      {''.join(vrows)}
    </table></div>
    <p class="text-small text-muted" style="margin:8px 0 14px">超额=相对全市场等权；按信号日聚类。旧 V1.3 底部池 T+60 -2.61pp → V2 +0.22pp（+2.83pp），T+120 -3.61pp → +0.65pp（+4.26pp）；但仍未转正，胜率约 40%。突破确认 A/B 的 T+120 为正由右尾贡献，20 日跌回率 85-88%，属右尾彩票而非稳定入场。注意：A/B 的跌回线=箱顶，旧 V1.3=年线，口径不同不可直接比较。</p>
    <div class="table-responsive"><table class="table table-sm">
      <tr><th>年度 T+60 超额</th><th class="text-end">底部埋伏 V2</th><th class="text-end">旧底部池 V1.3</th><th class="text-end">突破确认 A</th></tr>
      {''.join(yrows)}
    </table></div>
    <p class="text-small text-muted" style="margin-top:10px">口径：前复权收盘；箱体=120日，前期跌幅≤-35%，振幅≤35%，底部≥40日，缩量≤0.8，收敛≤0.75；突破加量≥1.5×20日均、非250日新高、回踩2-10日。参数与脚本：analysis/conch_v2_screen_20261206.py。</p>
  </div>

  <hr style="margin:14px 0 8px">
  <p class="text-small text-muted" style="margin:0">
    价格/成交额：本地 qfq+raw（2026-12-04）；现价与涨跌幅经腾讯行情抽查一致（大北农 2.86/-1.38%、海螺 17.30/-1.31%、常山北明 24.19/+8.18%）。
    行业=申万L1快照；概念=东财板块（2026-12-06 更新）；热点=板块5日强度前10% + 近5日涨停 + 个股5日≥15%。
    性质：结构标注与观察池，非买入依据；任何买入仍须 executor 双层防线。
  </p>
</div>
"""

open(OUT, "w", encoding="utf-8").write(frag)
print("WROTE", OUT, len(frag), "bytes")
