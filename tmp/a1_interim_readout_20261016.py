# -*- coding: utf-8 -*-
"""
A1 跳空限价卖出预案 中期验收读数(2026-10-16, n=4, 只读)
==========================================================
口径: 实际成交(westock 回单=唯一真值) vs 卖出日 OHLC(qfq)。
基准: ①开盘价=A1 设计目标(开盘触发场景的完备反事实); ②收盘价=可观测的保守
      对照(H2 已证 next-bar 隔夜风险, 持有到收盘是被动替代); 盘中触发场景的
      完备反事实=触发瞬时价(无 tick 数据不可观测, 如实声明)。
验收: ≥10 笔核对, 改善<0.5pp 回滚——本读数 n=4 仅监测不判定。
自检: 4 笔成交价/数量与 westock 回单逐位一致; 台账缺陷(228/229 行 OPEN 假象)单独定性。
输出: tmp/a1_interim_readout_20261016.json
"""
import json, sqlite3, statistics

TRADES = [
    {"code": "600383", "name": "金地集团", "d": "20261012", "fill": 2.42, "qty": 8300,
     "filled_at": "2026-10-12 10:11:56", "trigger": "intraday"},
    {"code": "603960", "name": "克来机电", "d": "20261014", "fill": 15.24, "qty": 1300,
     "filled_at": "2026-10-14 09:35:04", "trigger": "intraday"},
    {"code": "002513", "name": "蓝丰生化", "d": "20261015", "fill": 5.24, "qty": 6000,
     "filled_at": "2026-10-15 09:38:46", "trigger": "open"},
    {"code": "603982", "name": "泉峰汽车", "d": "20261015", "fill": 6.25, "qty": 5100,
     "filled_at": "2026-10-15 09:38:35", "trigger": "open"},
]
# westock 回单锚(人工核对于本会话 portfolio_paper_history 输出, 逐位一致)
WESTOCK_ANCHOR = {
    ("600383", "20261012"): (8300, 2.42), ("603960", "20261014"): (1300, 15.24),
    ("002513", "20261015"): (6000, 5.24), ("603982", "20261015"): (5100, 6.25)}

con = sqlite3.connect(r"file:D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db?mode=ro", uri=True)
errs = []
out = []
for t in TRADES:
    row = con.execute("SELECT open, high, low, close FROM stock_daily_meta_qfq WHERE code=? AND date=?",
                      (t["code"], t["d"])).fetchone()
    if not row:
        errs.append(f"{t['code']} {t['d']} 无行情")
        continue
    o, h, l, c = row
    if WESTOCK_ANCHOR[(t["code"], t["d"])] != (t["qty"], t["fill"]):
        errs.append(f"{t['code']} 成交回单不一致")
    out.append({**t, "open": round(o, 3), "high": round(h, 3), "low": round(l, 3), "close": round(c, 3),
                "fill_vs_open_pp": round((t["fill"] / o - 1) * 100, 2),
                "fill_vs_close_pp": round((t["fill"] / c - 1) * 100, 2)})
con.close()
if errs:
    print("❌ 自检失败:", errs)
    raise SystemExit(2)

vs_close = sorted(r["fill_vs_close_pp"] for r in out)
vs_open = sorted(r["fill_vs_open_pp"] for r in out)
result = {
    "meta": {"date": "2026-10-16", "n": len(out), "bar": "≥10笔核对, 改善<0.5pp回滚",
             "status": "中期监测读数(n=4<10, 不触发验收判定)"},
    "trades": out,
    "readings": {"fill_vs_close_median_pp": round(statistics.median(vs_close), 2),
                 "fill_vs_close_all": vs_close,
                 "fill_vs_open_all": vs_open,
                 "open_triggered_fill_vs_open": [r["fill_vs_open_pp"] for r in out if r["trigger"] == "open"],
                 "count_worse_than_close": sum(1 for v in vs_close if v < 0)},
    "findings": [
        "开盘触发的两笔(蓝丰+0.05pp/泉峰+0.16pp vs 开盘)=A1 按设计在开盘价附近成交, 设计目标达成",
        "盘中触发的两笔(金地-4.35pp/克来-3.18pp vs 开盘)开盘价本不可得(触发在盘中, 开盘已成过去), "
        "可观测保守对照=收盘: 克来 +2.42pp 优于收盘, 金地 -0.41pp 略差于收盘(≈平收), 合计 1/4 差于收盘",
        "fill_vs_close 中位 +2.51pp, 与 10/9 回放承诺 +2.31pp 中位方向一致(n=4 不作达标判定)",
        "无回滚信号(回滚线=改善<0.5pp, 中位读数在其上; n=4 仅监测)",
        "台账缺陷定性: executor_orders.jsonl 行228/229(10/15两笔卖出)状态 OPEN 无 FILLED 回填行, "
        "而 westock 真值已成交(09:38, 5.24/6.25)=成交回报回写缺口实锤, 系 10/15 自省「卖出单生命周期闸」"
        "呈请的首个活体证据; 不热修执行家族, 挂账待批"],
}
json.dump(result, open(r"D:\zcodesj\tmp\a1_interim_readout_20261016.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(json.dumps(result, ensure_ascii=False, indent=1))
print("\n✅ A1 中期读数落档: tmp/a1_interim_readout_20261016.json (n=4, 监测不判定)")
