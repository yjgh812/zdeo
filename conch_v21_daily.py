# -*- coding: utf-8 -*-
"""conch_v21_daily.py -- 海螺双法 V2.1 每日生产编排（夜链 4n，零交易权，失败不阻断主链）。

薄编排：设环境变量把两个研究脚本的输出重定向到 *_latest.json，然后依次执行
  ① analysis/conch_v21_scan_20261207.py    全市场扫描（A底部突破/A2箱体/B底部埋伏全池+前向台账幂等）
  ② analysis/conch_v21_annotate_20261207.py 概念双源+热点行业/动量标注+A/B独立校验
口径唯一真源=两个 analysis 脚本头部 docstring（CONCH-V2.1：PD-063 去深跌阈值/PD-064 深底豁免假上穿）。
性质=阶段标注工具（血统回测月度超额约+1pp 但 t<2 未达标），产出非买入依据；介入=宽度≥40%+主人裁决。
依赖：夜链 4j（market_bottom_scan_daily.py 成熟底池）须先跑完（cron 中 4j 在 4n 之前）。
"""
import os, subprocess, sys, time

ROOT = r"D:\zcodesj"
YJYG_PY = os.path.join(ROOT, "yjyg_collector_daily.py")
SCAN_PY = os.path.join(ROOT, "analysis", "conch_v21_scan_20261207.py")
ANNOT_PY = os.path.join(ROOT, "analysis", "conch_v21_annotate_20261207.py")
SETTLE_PY = os.path.join(ROOT, "conch_v21_settle.py")
DOC_CHECK_PY = os.path.join(ROOT, "analysis", "conch_v21_doc_check_20261207.py")
CHAMP_PY = os.path.join(ROOT, "analysis", "conch_v3_champion_20261207.py")
TABLES_PY = os.path.join(ROOT, "conch_daily_tables.py")
SCAN_OUT = os.path.join(ROOT, "data", "conch_v21_scan_latest.json")
ANNOT_OUT = os.path.join(ROOT, "data", "conch_v21_annotated_latest.json")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def run(name, py):
    env = {**os.environ, "PYTHONUTF8": "1",
           "CONCH_V21_SCAN_OUT": SCAN_OUT, "CONCH_V21_ANNOT_OUT": ANNOT_OUT}
    log("%s 发车" % name)
    t0 = time.time()
    r = subprocess.run([sys.executable, "-u", py], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="ignore", env=env)
    tail = (r.stdout or "")[-3000:]
    if tail:
        print(tail, flush=True)
    if r.returncode != 0:
        log("%s ✗ rc=%s %s" % (name, r.returncode, (r.stderr or "")[-500:]))
        return False
    log("%s ✓ %.0fs" % (name, time.time() - t0))
    return True


def main():
    # 第0步：业绩预告采集（PD-057）。失败只告警不阻断——标注层对预告库缺失有容错，清单照常产出。
    if not run("业绩预告采集", YJYG_PY):
        log("⚠ 业绩预告采集失败，本轮清单业绩预告列将沿用旧数据/留空（不阻断）")
    if not run("V2.1扫描", SCAN_PY):
        return 1
    if not run("V2.1标注", ANNOT_PY):
        return 2
    # 第3步：前向结算（已满60/120日的cohort才结算；新台账不满期→如实空，不阻断）
    if not run("V2.1前向结算", SETTLE_PY):
        log("⚠ 前向结算失败（不阻断，不影响清单）")
    # 第4步：口径守卫（冻结文档 vs 代码 逐项一致，毫秒级；FAIL 只告警不阻断）
    if not run("口径文档守卫", DOC_CHECK_PY):
        log("⚠ 口径文档与代码不一致！请先改 data/conch_v21_method_frozen.md 再改代码（本次清单仍产出）")
    # 第5步：V3.2 抓大涨冠军扫描（深跌40%+RS前10%+量能分位85-95%扳机；自带前向台账幂等；失败不阻断）
    if not run("V3.2冠军扫描", CHAMP_PY):
        log("⚠ V3.2冠军扫描失败（不阻断）")
    # 第6步：每日全表报告（JSON→markdown 可读表格；纯呈现零交易权；失败不阻断）
    if not run("每日全表报告", TABLES_PY):
        log("⚠ 每日全表报告失败（不阻断，JSON 产物不受影响）")
    log("=== 海螺双法V2.1每日刷新完成（纯观察，零交易权）===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
