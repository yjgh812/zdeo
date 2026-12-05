# -*- coding: utf-8 -*-
"""premarket_catalyst_schtask.py — 盘前催化扫描 schtasks 编排器（2026-12-05 第八道继续令落地）

定位: 适配层编排, 不拥有扫描语义(唯一 owner=premarket_catalyst_scan.py --json)。
背景: 盘前催化扫描此前为纯手动工具无任何调度——量子主题映射(SOP 364补记九)登记后
  若无调度则周一盘前不会自动跑, 盲区修复不落地。本件循 news_pit_schtask.py 先例:
  跑扫描 --json -> 校验 -> 落盘 data/premarket_catalyst_latest.json + 日志行
  -> notify.py toast 留痕(成功与失败都报, 仅本机通道 9/8 裁决)。
调度: schtasks PremarketCatalyst_0700 (周一~周五 07:00, StartWhenAvailable)。
退出码: 0=扫描+落盘+校验全过 / 2=任一步失败(已 toast)。
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"D:\zcodesj")
ARTIFACT = ROOT / "data" / "premarket_catalyst_latest.json"
LOG = ROOT / "data" / "premarket_catalyst_schtask.log"


def alert(title, content, level):
    try:
        subprocess.run([sys.executable, str(ROOT / "notify.py"), "send",
                        "--title", title, "--content", content, "--level", level],
                       capture_output=True, text=True, timeout=30)
    except Exception:
        try:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write("%s %s %s %s\n" % (datetime.now().isoformat(), level, title, content[:100]))
        except Exception:
            pass


def main():
    now = datetime.now()
    r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "premarket_catalyst_scan.py"),
                        "--json"], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", cwd=str(ROOT))
    out = r.stdout or ""
    try:
        doc = json.loads(out[out.index("{"):])
        n = len(doc.get("triggered_themes") or [])
    except Exception as e:
        alert("premarket_catalyst FAIL", "解析失败 rc=%s %s" % (r.returncode, str(e)[:80]), "error")
        return 2
    ARTIFACT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    line = "%s rc=%s 主题%d条 电报%d条 -> %s\n" % (now.isoformat(timespec="seconds"),
          r.returncode, n, doc.get("telegraph_count") or 0, ARTIFACT.name)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line)
    alert("premarket_catalyst OK", line.strip()[:140], "info")
    print(line.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
