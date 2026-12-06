# -*- coding: utf-8 -*-
"""把 conch_v3_screen_*.csv + validation json 渲染成看板 HTML 片段（2026-12-07）。"""
import json
import html
import glob
import os

# 取最新一份 V3 产物
csv_candidates = sorted(glob.glob(r"D:\zcodesj\data\conch_v3_screen_*.csv"))
js_candidates = sorted(glob.glob(r"D:\zcodesj\data\conch_v3_validation_*.json"))
CSV = csv_candidates[-1]
JS = js_candidates[-1]
latest = os.path.basename(CSV).split("_")[-1].replace(".csv", "")

import pandas as pd

OUT_DIR = r"D:\zcodesj\.zcode\v2\visualizations\2aebe546823c771fa57faeb53ba2e50da41c138730c48e461f25d052578bb758"
os.makedirs(OUT_DIR, exist_ok=True)
OUT = os.path.join(OUT_DIR, "conch-v3-board.html")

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
        "<th class='text-end'>前期跌幅</th><th class='text-end'>底部天数</th><th class='text-end'>触顶/触底</th>"
        "<th class='text-end'>缩量</th><th class='text-end'>收敛</th><th class='text-end'>箱内位置</th><th>剔除原因</th></tr>")


def table(sub):
    if len(sub) == 0:
        return '<p class="text-small text-muted">今日无符合本口径的标的。</p>'
    out = ['<div class="table-responsive"><table class="table table-sm">', HEAD]
    for r in sub.itertuples():
        hot = badge("是", "hot") if getattr(r, "热点", "") == "是" else '<span class="text-muted text-small">否</span>'
        reason = "" if pd.isna(getattr(r, "原因", None)) else str(r.原因)
        lowp = ' <span class="viz-badge" style="color:var(--orange)">低价</span>' if getattr(r, "低价风险", "") == "是" else ""
        touch = f"{int(getattr(r, '触顶天数', 0))}/{int(getattr(r, '触底天数', 0))}"
        out.append(
            "<tr>"
            f"<td class='text-nowrap'>{r.代码}</td><td class='text-nowrap'>{html.escape(str(r.名称))}{lowp}</td>"
            f"<td>{html.escape(str(r.行业))}</td><td class='text-small'>{html.escape(str(r.概念) if pd.notna(r.概念) else '')}</td>"
            f"<td class='text-end tabular-nums'>{r.现价:.2f}</td><td class='text-end'>{pct(r.涨跌幅)}</td>"
            f"<td class='text-end'>{pct(r.近5日涨幅)}</td><td>{hot}</td>"
            f"<td class='text-end tabular-nums'>{r.箱底:.2f}</td><td class='text-end tabular-nums'>{r.箱顶:.2f}</td>"
            f"<td class='text-end'>{pct(r.距箱顶)}</td><td class='text-end'>{pct(r.前期跌幅)}</td>"
            f"<td class='text-end tabular-nums'>{int(r.底部天数)}</td><td class='text-end tabular-nums'>{touch}</td>"
            f"<td class='text-end tabular-nums'>{r.缩量比:.2f}</td>"
            f"<td class='text-end tabular-nums'>{r.波动收敛:.2f}</td><td class='text-end tabular-nums'>{r.箱内位置:.2f}</td>"
            f"<td class='text-small text-muted'>{html.escape(reason)}</td>"
            "</tr>")
    out.append("</table></div>")
    return "\n".join(out)


amb = df[df.方法 == "底部埋伏"]
watch = df[df.方法 == "底部观察"]
confirm = df[df.方法.isin(["突破确认", "突破确认(强势)", "突破初启(等确认)"])]
reject = df[df.方法 == "今日破顶(不合格)"]

funnel = vj.get("funnel", [])
funnel_txt = " → ".join(f"{k}:{n}" for k, n in funnel)

val_rows = [
    ("底部埋伏 V3", "AMBUSH_V3", "2016-2026 月度截面"),
    ("旧底部池 V1.3", "V13_AMBUSH_BASELINE", "旧口径对照"),
    ("突破确认 V3（守住）", "CONFIRM_V3_HOLD", "事件"),
    ("突破确认 V3（强势）", "CONFIRM_V3_STRONG", "事件"),
    ("旧突破确认 V1.3", "V13_CONFIRM_BASELINE", "旧口径对照"),
]
vrows = []
for label, key, desc in val_rows:
    r = res.get(key, {})
    n = r.get("n", "—")
    vrows.append(
        "<tr>"
        f"<td class='text-nowrap'>{label}</td><td class='text-small text-muted'>{desc} {n}</td>"
        f"<td class='text-end'>{pp(r.get('x20_mean_pp'))}</td>"
        f"<td class='text-end'>{pp(r.get('x60_mean_pp'))}</td>"
        f"<td class='text-end'>{pp(r.get('x120_mean_pp'))}</td>"
        f"<td class='text-end tabular-nums'>{str(r.get('x60_win_pct', '—')) + '%' if r.get('x60_win_pct') is not None else '—'}</td>"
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
<div id="conch-v3-board">
  <div class="viz-row" style="justify-content:space-between;align-items:baseline">
    <h2 style="margin:0">海螺式 V3.0 · 全 A 双法清单</h2>
    <span class="text-small text-muted">数据日 {latest[:4]}-{latest[4:6]}-{latest[6:]} · 收盘口径 · 零交易动作</span>
  </div>

  <div class="viz-grid" style="margin-top:10px">
    <div class="card viz-stat"><div class="text-small text-muted">底部埋伏（V3）</div><div class="viz-stat-value tabular-nums" style="color:var(--primary)">{len(amb)}</div><div class="text-small text-muted">近一年内底部+箱体收缩</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">突破确认（V3）</div><div class="viz-stat-value tabular-nums">{len(confirm)}</div><div class="text-small text-muted">破顶后守住箱顶</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">底部观察</div><div class="viz-stat-value tabular-nums">{len(watch)}</div><div class="text-small text-muted">放宽一档，未达严格</div></div>
    <div class="card viz-stat"><div class="text-small text-muted">今日破顶（结构不合格）</div><div class="viz-stat-value tabular-nums">{len(reject)}</div><div class="text-small text-muted">V型反弹/追高，剔除</div></div>
  </div>

  <div class="viz-row" style="margin:10px 0 4px;gap:16px">
    <span class="text-small text-muted">漏斗：{funnel_txt}</span>
  </div>

  <div class="nav nav-pills" role="tablist" aria-label="海螺V3清单">
    <button class="nav-link active" id="tab-amb" role="tab" aria-controls="pane-amb" aria-selected="true" type="button">底部埋伏 {len(amb)}</button>
    <button class="nav-link" id="tab-confirm" role="tab" aria-controls="pane-confirm" aria-selected="false" type="button">突破确认 {len(confirm)}</button>
    <button class="nav-link" id="tab-watch" role="tab" aria-controls="pane-watch" aria-selected="false" type="button">底部观察 {len(watch)}</button>
    <button class="nav-link" id="tab-reject" role="tab" aria-controls="pane-reject" aria-selected="false" type="button">今日破顶 {len(reject)}</button>
    <button class="nav-link" id="tab-valid" role="tab" aria-controls="pane-valid" aria-selected="false" type="button">验证</button>
  </div>

  <div id="pane-amb" role="tabpanel" aria-labelledby="tab-amb" style="margin-top:8px">
    {table(amb)}
  </div>
  <div id="pane-confirm" role="tabpanel" aria-labelledby="tab-confirm" style="margin-top:8px" hidden>
    {table(confirm)}
  </div>
  <div id="pane-watch" role="tabpanel" aria-labelledby="tab-watch" style="margin-top:8px" hidden>
    {table(watch)}
  </div>
  <div id="pane-reject" role="tabpanel" aria-labelledby="pane-reject" style="margin-top:8px" hidden>
    {table(reject)}
  </div>
  <div id="pane-valid" role="tabpanel" aria-labelledby="tab-valid" style="margin-top:8px" hidden>
    <div class="table-responsive"><table class="table table-sm">
      <tr><th>口径</th><th>样本</th><th class="text-end">T+20 超额</th><th class="text-end">T+60 超额</th><th class="text-end">T+120 超额</th><th class="text-end">T+60 胜率</th><th class="text-end">20日跌回确认线下</th></tr>
      {''.join(vrows)}
    </table></div>
    <div class="table-responsive"><table class="table table-sm">
      <tr><th>年度 T+60 超额</th><th class="text-end">底部埋伏 V3</th><th class="text-end">旧底部池 V1.3</th><th class="text-end">突破确认 V3</th></tr>
      {''.join(yrows)}
    </table></div>
  </div>

  <hr style="margin:14px 0 8px">
  <p class="text-small text-muted" style="margin:0">
    V3 修正：①底部天数 40~250 日内（剔除 2-3 年远古沉睡股）②突破确认窗口放宽到突破后 3~20 日全程守住箱顶×0.97+缩量 ③新增触顶/触底天数质量标注。
    性质：结构标注与观察池，非买入依据；任何买入仍须 executor 双层防线 + 市场宽度≥40% 闸门。
  </p>
</div>
"""

open(OUT, "w", encoding="utf-8").write(frag)
print("WROTE", OUT, len(frag), "bytes")
