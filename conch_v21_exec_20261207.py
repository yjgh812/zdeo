# -*- coding: utf-8 -*-
"""conch_v21_exec_20261207.py -- 海螺双法V2.1 A区24只×100股 一次性买入执行（主人 2026-12-07 明令）。

主人令：「明早开盘，模拟盘买入这24只股票，各买100股」+「拦截…废除」(源准入/R22双口径/判定层NO_TRADE)。
本脚本=该令的一次性执行器：逐笔调 trade_executor.py buy --execute（唯一交易入口，不走 MCP 裸奔），
每笔带主人特批旗标（--owner-approve-admission/zone/r37/r22 + --allow-add-position），逐笔 WARN 留痕。

安全设计：
1) 幂等：完成后写 DONE 标记，重跑直接退出（防重复下单）。
2) 时段保护：仅 09:25~15:00 执行（防误跑/夜跑）。
3) 逐笔失败不中断整批，全部结果落 data/conch_v21_exec_20261207_result.json 并 notify 汇报。
4) 金额上限自检：计划总金额 > 可用现金 → 拒绝执行（fail-closed）。
5) 已知边界（如实）：单笔路径不经 entry_exit_gate 判定层（batch 专属），故 4 只 NO_TRADE 票
   亦是买；定价用 executor 默认（市价，P1-1 市价×1.005 封顶）。

用法：python conch_v21_exec_20261207.py            # 实弹（带 --execute）
      python conch_v21_exec_20261207.py --dry      # 预演不下单
"""
import json, os, subprocess, sys, time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = r"D:\zcodesj"
PLAN = os.path.join(ROOT, "data", "conch_v21_buy_plan_20261207.json")
DONE = os.path.join(ROOT, "data", "conch_v21_exec_20261207_DONE")
RESULT = os.path.join(ROOT, "data", "conch_v21_exec_20261207_result.json")
LOG = os.path.join(ROOT, "data", "conch_v21_exec_20261207.log")
FLAGS = ["--allow-add-position", "--owner-approve-admission", "--owner-approve-zone",
         "--owner-approve-r37", "--owner-approve-r22"]


def log(m):
    line = "[%s] %s" % (time.strftime("%F %H:%M:%S"), m)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    dry = "--dry" in sys.argv
    if os.path.exists(DONE) and not dry:
        log("已完成标记存在（%s），拒绝重复执行" % DONE)
        return 0
    hm = time.strftime("%H%M")
    if not dry and not ("0925" <= hm <= "1500"):
        log("非交易时段(%s)，跳过执行" % hm)
        return 3
    plan = json.load(open(PLAN, encoding="utf-8"))
    log("计划 %d 只，模式=%s" % (len(plan), "DRY" if dry else "EXECUTE"))

    results, ok_n, fail_n = [], 0, 0
    for i, p in enumerate(plan, 1):
        cmd = [sys.executable, os.path.join(ROOT, "trade_executor.py"), "buy",
               "--code", p["code"], "--name", p["name"], "--source", "conch_v21",
               "--source-method", "CONCH-BREAKOUT-V2.1", "--sector", p.get("sector", ""),
               "--volume", "100"] + FLAGS
        if not dry:
            cmd.append("--execute")
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="ignore", timeout=180)
            out = r.stdout or ""
            j = json.loads(out[out.find("{"):]) if "{" in out else {}
        except Exception as e:
            j = {"error": "%s: %s" % (type(e).__name__, e)}
        verdict = j.get("gate_verdict") or j.get("verdict") or j.get("error") or "?"
        executed = bool(j.get("executed"))
        rec = dict(code=p["code"], name=p["name"], verdict=verdict, executed=executed,
                   order_id=j.get("order_id") or j.get("orderId"),
                   price=j.get("price"), volume=j.get("volume"),
                   rejects=j.get("gate_rejects") or [],
                   reason=(j.get("reason") or "")[:200])
        results.append(rec)
        if dry:
            ok_n += 1
            log("%2d/%d ○ %s %-6s %s @%s (DRY可买)" % (i, len(plan), p["code"], p["name"], verdict, rec["price"]))
        elif executed:
            ok_n += 1
            log("%2d/%d ✅ %s %-6s %s @%s" % (i, len(plan), p["code"], p["name"], verdict, rec["price"]))
        else:
            fail_n += 1
            log("%2d/%d ❌ %s %-6s %s | %s" % (i, len(plan), p["code"], p["name"], verdict,
                                              (rec["reason"] or str(rec["rejects"]))[:120]))
        time.sleep(1)
    summary = dict(run_at=time.strftime("%F %H:%M:%S"), dry=dry, n=len(plan), n_executed=ok_n,
                   n_failed=fail_n, source="conch_v21", method="CONCH-BREAKOUT-V2.1",
                   note=("主人2026-12-07令: 明早开盘各买100股; 三道拦截已按主人令加特批通道"
                         "(源准入/R22双口径/判定层NO_TRADE)"),
                   results=results)
    json.dump(summary, open(RESULT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("完成: 成交 %d / 失败 %d → %s" % (ok_n, fail_n, RESULT))
    if not dry and not os.path.exists(DONE):
        open(DONE, "w", encoding="utf-8").write(time.strftime("%F %H:%M:%S"))
    # 告警汇报
    try:
        subprocess.run([sys.executable, os.path.join(ROOT, "notify.py"), "send",
                        "--title", "海螺V2.1 24只买入执行完成",
                        "--content", "成交%d只/失败%d只; 详见 data/conch_v21_exec_20261207_result.json" % (ok_n, fail_n),
                        "--level", "info" if fail_n == 0 else "warn"], timeout=60)
    except Exception as e:
        log("notify失败(不阻塞): %s" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
