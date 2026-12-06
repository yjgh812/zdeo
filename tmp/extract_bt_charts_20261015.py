# -*- coding: utf-8 -*-
"""
从引擎原生 FULL_REPORT.html 提取 6 张指令清单图表为 PNG 文件(2026-10-15)。
只读消费,不改既有产出。命名按引擎 chart_titles 顺序:
①净值曲线 ②年度收益柱状 ③盈亏直方 ④最大回撤标记 ⑤胜率时序 ⑥盈亏散点。
"""
import re, base64, os, sys

SRC = r"D:\zcodesj\reports\backtest_full_20261015_eod"
OUTDIR = os.path.join(SRC, "charts")
os.makedirs(OUTDIR, exist_ok=True)

html = open(os.path.join(SRC, "FULL_REPORT.html"), encoding="utf-8").read()
pairs = re.findall(r'<h2>([①②③④⑤⑥][^<]*)</h2>.*?<img src="data:image/png;base64,([^"]+)"', html, re.S)
name_map = {"①": "01_nav_curve", "②": "02_annual_return", "③": "03_pnl_histogram",
            "④": "04_max_drawdown", "⑤": "05_win_rate_curve", "⑥": "06_pnl_scatter"}

if not pairs:  # 兜底: 无 h2 配对时按全部 base64 图顺序落盘
    raws = re.findall(r'data:image/png;base64,([A-Za-z0-9+/=]+)', html)
    pairs = [(f"chart{i+1}", b) for i, b in enumerate(raws)]
    name_map = {}

written = []
for i, (title, b64) in enumerate(pairs):
    pref = name_map.get(title[:1], f"chart{i+1:02d}")
    path = os.path.join(OUTDIR, f"{pref}.png")
    with open(path, "wb") as f:
        f.write(base64.b64decode(b64))
    written.append((pref, title, os.path.getsize(path) // 1024))

if len(written) < 6:
    print(f"❌ 仅提取到 {len(written)} 张图(预期6), 请人工核查 FULL_REPORT.html 结构")
    sys.exit(2)
for pref, title, kb in written:
    print(f"  {pref}.png  {kb} KB  <- {title}")
print(f"✅ 图表提取完成: {OUTDIR} ({len(written)} 张)")
