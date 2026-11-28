#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""universe_portrait_daily.py — 宇宙画像日更编排器（九步, 2026-11-25 时序修复+增家族影子层; 2026-11-27 增低位低波影子层）
================================================================================
步骤(顺序执行, 单步失败不中断后续):
  1. universe_portrait_stats.py --snapshot   全宇宙画像快照 + 横截面分布
  2. universe_portrait_fullseries.py         D层全史库重建(幂等~78s; 2026-11-17 补调度缺位, D1动态=qfq最新)
  3. analysis/portrait_ts2vec_daily.py       TS2Vec形态检索日更面板(鲜度闸/GPU闸 fail-N/A)
  4. analysis/portrait_regime_build.py       状态层·全市场涨/跌/震荡时间线(~15s, 2026-11-19)
  5. analysis/portrait_family_shadow_20261125.py 家族影子跟踪日更(2026-11-25 主人批准Stage1)
  6. analysis/portrait_lowgrid_shadow_20261127.py 低位低波格影子日更(2026-11-27 主人『继续』令批准, H-R11 PASS 滚动检验)
  7. universe_portrait_brief.py              三池简报+状态面板+家族面板(机读json)
  8. portrait_gate_shadow.py                 双门影子记账(幂等)
  9. universe_mover7_portrait.py             ±7%异动股画像层(全宇宙|涨跌幅|≥7%逐票: D层20维特征+板类连板
                                             +v3形态36标签; 回填20200102起; 主人令2026-11-24)

时序合同(2026-11-25 修复): regime/family_shadow 必须在 brief 之前——brief 的状态面板与
家族面板按 asof==截面日 判定新鲜度, 旧顺序(brief在regime前)会读到昨日快照致面板N/A
(实证: 20261123 简报状态面板 stale N/A)。此前 mover7 在 brief 后不受影响, 维持原位。

挂载: PortraitDailyPipeline_2300 step4(23:00 夜链 qfq 更新后, 数据已新)。
侦察级零交易权; 手动入口: python universe_portrait_daily.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = r"D:\zcodesj"
STEPS = [
    ("snapshot", [sys.executable, os.path.join(ROOT, "universe_portrait_stats.py"), "--snapshot"]),
    ("fullseries", [sys.executable, "-I", os.path.join(ROOT, "universe_portrait_fullseries.py")]),
    ("ts2vec", [sys.executable, "-I", os.path.join(ROOT, "analysis", "portrait_ts2vec_daily.py")]),
    ("regime", [sys.executable, "-I", os.path.join(ROOT, "analysis", "portrait_regime_build.py")]),
    ("family_shadow", [sys.executable, "-I", os.path.join(ROOT, "analysis", "portrait_family_shadow_20261125.py")]),
    ("lowgrid_shadow", [sys.executable, "-I", os.path.join(ROOT, "analysis", "portrait_lowgrid_shadow_20261127.py")]),
    ("brief", [sys.executable, os.path.join(ROOT, "universe_portrait_brief.py")]),
    ("gate_shadow", [sys.executable, os.path.join(ROOT, "portrait_gate_shadow.py")]),
    ("mover7", [sys.executable, "-I", os.path.join(ROOT, "universe_mover7_portrait.py")]),
]

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main():
    t0 = time.time()
    print(f"=== 宇宙画像三件套 {time.strftime('%F %T')} ===")
    rcs = {}
    for name, cmd in STEPS:
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=1800)
            rcs[name] = r.returncode
            tail = (r.stdout or "").strip().splitlines()[-2:]
            for line in tail:
                print(f"  [{name}] {line}")
            if r.returncode != 0:
                err = (r.stderr or "").strip().splitlines()[-3:]
                for line in err:
                    print(f"  [{name}:ERR] {line}")
        except Exception as e:
            rcs[name] = -1
            print(f"  [{name}:EXC] {e}")
    ok = all(v == 0 for v in rcs.values())
    print(f"=== 三件套完成 {'OK' if ok else 'WARN'} rc={rcs} {time.time()-t0:.1f}s ===")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
