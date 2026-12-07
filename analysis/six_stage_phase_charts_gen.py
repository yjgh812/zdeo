# -*- coding: utf-8 -*-
"""六阶段标注底稿图形版生成器（跨会话可用，零交易权）。

为 6 只票生成 日K线+量能柱+六阶段背景着色 的可视化 HTML 片段，
帮助主人对照图核对系统自动分段（待办④降成本）。
数据=本地 qfq 库（只读）；分段=六阶段合同 v1.2 冻结口径（复用 six_stage_rules.analyze）。
用法: python analysis/six_stage_phase_charts_gen.py [输出HTML路径]
  输出路径缺省=当前会话可视化目录（旧会话目录不存在时请显式传参）。
  生成物为 HTML 片段，供 ZCode 桌面端内联渲染；导出独立 HTML 用 render.py 包装。
"""
import io
import json
import sys

sys.path.insert(0, r"D:\zcodesj\analysis")
sys.path.insert(0, r"D:\zcodesj")
import six_stage_rules as SR  # noqa: E402

VIZ_DIR = r"D:\zcodesj\.zcode\v2\visualizations\f5caf621b0220c6edaf09d8c19ff6177814b732f06532581a7343e0488242e4e"
OUT = sys.argv[1] if len(sys.argv) > 1 else VIZ_DIR + r"\six-stage-review.html"
SINCE = "20230101"
POOL = [("600585", "海螺水泥"), ("600371", "万向德农"), ("002520", "日发精机"),
        ("601107", "四川成渝"), ("601919", "中远海控"), ("601100", "恒立液压")]

TEMPLATE_HEAD = '''<div id="six-stage-review-root">
<div class="viz-row" style="justify-content:space-between;align-items:baseline">
  <h3 style="margin:0">六阶段标注底稿 · 图形版（2023年以来，自动分段待主人核对）</h3>
  <span class="text-small text-muted">零交易权 · 合同v1.2口径</span>
</div>
<div class="nav nav-pills" role="tablist" aria-label="股票选择" id="ssr-tabs"></div>
<div class="viz-row text-small text-muted" id="ssr-legend" style="gap:14px"></div>
<div id="ssr-chart"></div>
<div id="ssr-tip" class="ssr-tip" role="tooltip" hidden></div>
<style>
#six-stage-review-root { --ssr-up: var(--red); --ssr-dn: var(--green); }
.ssr-tip { position:absolute; pointer-events:none; background:var(--popover); color:var(--popover-foreground);
  border:1px solid var(--border); border-radius:6px; padding:6px 9px; font-size:12px; z-index:5; max-width:260px; }
.ssr-band-lb { font-size:11px; fill: var(--muted-foreground); }
.ssr-axis { font-size:11px; fill: var(--muted-foreground); }
</style>
<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<script>
const SSR_DATA = '''


def collect():
    stocks = []
    for code, name in POOL:
        got = SR.get_name(code)
        if got != name:
            raise SystemExit("name mismatch %s %s %s" % (code, name, got))
        df = SR.load_bars(code)
        df = df[df["date"] >= SINCE].reset_index(drop=True)
        bars = [[r["date"], round(float(r["open"]), 2), round(float(r["high"]), 2),
                 round(float(r["low"]), 2), round(float(r["close"]), 2), int(r["volume"])]
                for _, r in df.iterrows()]
        r = SR.analyze(code, name)
        segs = [{"s": sg["start"], "e": sg["end"], "p": sg["phase"], "n": sg["note"]}
                for sg in r["segments"] if sg["end"] >= SINCE]
        stocks.append({"code": code, "name": name, "today": r["today"]["phase"], "bars": bars, "segs": segs})
    return stocks


TEMPLATE_TAIL = ''';
const PHASE_COLOR = {"底部区域": "--blue", "下跌区域": "--green", "顶部回撤阶段": "--orange",
  "突破阶段": "--purple", "上涨阶段": "--red", "横盘震荡区域": "--yellow"};
const SHORT = {"底部区域": "底部", "下跌区域": "下跌", "顶部回撤阶段": "顶回", "突破阶段": "突破", "上涨阶段": "上涨", "横盘震荡区域": "横盘"};
const root = document.getElementById("six-stage-review-root");
const tip = document.getElementById("ssr-tip");
const host = document.getElementById("ssr-chart");
const legend = document.getElementById("ssr-legend");
const tabs = document.getElementById("ssr-tabs");
let active = 0;
function css(v) { const s = getComputedStyle(root).getPropertyValue(v).trim(); return s || "#888"; }

// 标签页
SSR_DATA.stocks.forEach(function(st, i) {
  const b = document.createElement("button");
  b.className = "nav-link" + (i === 0 ? " active" : "");
  b.type = "button";
  b.setAttribute("role", "tab");
  b.setAttribute("aria-selected", i === 0 ? "true" : "false");
  b.setAttribute("aria-controls", "ssr-chart");
  b.textContent = st.name;
  b.addEventListener("click", function() {
    active = i;
    Array.prototype.forEach.call(tabs.children, function(x, j) {
      x.classList.toggle("active", j === i);
      x.setAttribute("aria-selected", j === i ? "true" : "false");
    });
    draw();
  });
  tabs.appendChild(b);
});

// 图例
Object.keys(PHASE_COLOR).forEach(function(p) {
  const d = document.createElement("span");
  d.innerHTML = '<span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:' +
    css(PHASE_COLOR[p]) + ';opacity:.75;margin-right:4px"></span>' + p;
  d.style.display = "inline-flex";
  d.style.alignItems = "center";
  legend.appendChild(d);
});

function segOf(i, bars, segs) {
  const d = bars[i][0];
  for (const s of segs) { if (s.s <= d && d <= s.e) return s; }
  return null;
}

function draw() {
  const st = SSR_DATA.stocks[active];
  host.innerHTML = "";
  const W = Math.max(host.clientWidth || 700, 320);
  const H = 400, mT = 16, mB = 24, mL = 58, mR = 14;
  const vH = 86, pH = H - mT - mB - vH - 8;
  const bars = st.bars, segs = st.segs;
  const n = bars.length;
  const x = (i) => mL + (W - mL - mR) * (i / (n - 1));
  const step = (W - mL - mR) / n;
  const bw = Math.max(1.4, Math.min(step * 0.62, 9));
  const dHi = d3.max(bars, function(b) { return b[2]; });
  const dLo = d3.min(bars, function(b) { return b[3]; });
  const y = d3.scaleLinear().domain([dLo * 0.985, dHi * 1.015]).range([mT + pH, mT]);
  const vMax = d3.max(bars, function(b) { return b[5]; });
  const yv = d3.scaleLinear().domain([0, vMax]).range([H - mB, H - mB - vH]);
  const svg = d3.select(host).append("svg")
    .attr("viewBox", "0 0 " + W + " " + H).attr("width", W).attr("height", H)
    .attr("role", "img").attr("aria-label", st.name + " 日线六阶段分段图");
  // 阶段背景带
  segs.forEach(function(s) {
    const i0 = bars.findIndex(function(b) { return b[0] >= s.s; });
    let i1 = n - 1;
    for (let j = n - 1; j >= 0; j--) { if (bars[j][0] <= s.e) { i1 = j; break; } }
    if (i0 < 0) return;
    const x0 = x(i0) - step / 2, w = (i1 - i0 + 1) * step;
    svg.append("rect").attr("x", x0).attr("y", mT).attr("width", w).attr("height", H - mT - mB)
      .attr("fill", css(PHASE_COLOR[s.p])).attr("opacity", 0.10);
    if (w > 34) svg.append("text").attr("class", "ssr-band-lb").attr("x", x0 + 4).attr("y", mT + 11)
      .text(SHORT[s.p] || s.p);
  });
  // 蜡烛
  bars.forEach(function(b, i) {
    const up = b[4] >= b[1];
    const col = up ? css("--ssr-up") : css("--ssr-dn");
    svg.append("line").attr("x1", x(i)).attr("x2", x(i))
      .attr("y1", y(b[2])).attr("y2", y(b[3])).attr("stroke", col).attr("stroke-width", 1);
    const yA = y(Math.max(b[1], b[4])), yB = y(Math.min(b[1], b[4]));
    svg.append("rect").attr("x", x(i) - bw / 2).attr("y", yA)
      .attr("width", bw).attr("height", Math.max(1, yB - yA))
      .attr("fill", col);
  });
  // 量能柱（按所属阶段着色）
  bars.forEach(function(b, i) {
    const s = segOf(i, bars, segs);
    const col = s ? css(PHASE_COLOR[s.p]) : css("--muted-foreground");
    svg.append("rect").attr("x", x(i) - bw / 2).attr("y", yv(b[5]))
      .attr("width", bw).attr("height", H - mB - yv(b[5]))
      .attr("fill", col).attr("opacity", 0.55);
  });
  // 坐标轴
  y.ticks(5).forEach(function(t) {
    svg.append("line").attr("x1", mL).attr("x2", W - mR).attr("y1", y(t)).attr("y2", y(t))
      .attr("stroke", css("--border")).attr("stroke-width", 1).attr("opacity", 0.6);
    svg.append("text").attr("class", "ssr-axis").attr("x", mL - 6).attr("y", y(t) + 4)
      .attr("text-anchor", "end").text(t);
  });
  const mstep = Math.max(1, Math.round((n / 12) / 3) * 3);
  for (let j = 0; j < n; j += mstep) {
    svg.append("text").attr("class", "ssr-axis").attr("x", x(j)).attr("y", H - 6)
      .attr("text-anchor", "middle").text(bars[j][0].slice(4, 6) + "/" + bars[j][0].slice(2, 4));
  }
  // 悬停
  const overlay = svg.append("rect").attr("x", mL).attr("y", mT)
    .attr("width", W - mL - mR).attr("height", H - mT - mB)
    .attr("fill", "transparent").attr("data-chart-hit", "1");
  overlay.on("pointermove", function(ev) {
    const rect = host.getBoundingClientRect();
    const px = ev.clientX - rect.left;
    let i = Math.round((px - mL) / step);
    i = Math.max(0, Math.min(n - 1, i));
    const b = bars[i];
    const s = segOf(i, bars, segs);
    const prevC = i > 0 ? bars[i - 1][4] : b[1];
    const chg = ((b[4] / prevC - 1) * 100).toFixed(2);
    tip.innerHTML = "<b>" + st.name + " " + b[0] + "</b><br>收 " + b[4] + " (" + chg + "%)<br>量 " +
      b[5].toLocaleString() + "<br>阶段: " + (s ? s.p : "N/A") +
      (s && s.n ? "<br>" + s.n : "");
    tip.hidden = false;
    const tx = Math.min(Math.max(px + 12, 4), W - 270);
    tip.style.left = tx + "px";
    tip.style.top = (mT + 18) + "px";
  }).on("pointerleave", function() { tip.hidden = true; });
}

new ResizeObserver(function() { draw(); }).observe(host);
draw();
</script>
</div>'''


def main():
    stocks = collect()
    html = TEMPLATE_HEAD + json.dumps({"stocks": stocks}, ensure_ascii=False, separators=(",", ":")) + TEMPLATE_TAIL
    with io.open(OUT, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("written", OUT, len(html))


if __name__ == "__main__":
    main()