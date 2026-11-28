# -*- coding: utf-8 -*-
"""
driver_attribution_daily.py — 个股上涨归因统计（直跑制，零接线零交易权；先例=portrait_shadow 直跑制）
职责：读归因库涨停范式库 → 驱动分类（8 类关键词）→ 后续 5/20 日表现 × 登记日市场环境档位（mkt20 以 -5% 为界，
对齐在役环境开关阈值）→ 当日驱动分布快照。
输出：data/driver_attribution_latest.json + data/driver_attribution_brief_latest.txt
口径声明：范式库为涨停股条件样本；core_driver 含盘后归因（盘前可知率约 38%）——本统计=描述性归因证据，非交易信号。
环境字段修复（2026-11-28 主人令「要各股上涨的归因」）：归因=驱动×环境交互，裸看驱动必然错。
"""
import json
import re
import sqlite3
import sys

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ATT = r"file:D:\zcodesj\attribution\attribution.db?mode=ro"
QFQ = r"file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
OUT_J = r"D:\zcodesj\data\driver_attribution_latest.json"
OUT_T = r"D:\zcodesj\data\driver_attribution_brief_latest.txt"

CATS = [("业绩", "业绩|净利|预增|盈利|盈收|毛利率"), ("政策", "政策|规划|十五五|发布会|国新办|部委|县域消费"),
        ("题材/主线", "题材|主线|支线|脉冲|扩散"), ("资金/盘口", "委比|封板资金|买盘|封单|资金"),
        ("涨价", "涨价|提价|价格"), ("重组/摘帽", "重组|重整|并购|摘帽|战投"),
        ("技术/形态", "突破|首板|连板|加速|补涨|回封|反包|中军|龙头")]
ENV_THRESH = -0.05  # 对齐在役环境开关：mkt20>=-5% 强势档 / <-5% 弱势档


def cls(t):
    if not isinstance(t, str):
        return "其他"
    for lab, pat in CATS:
        if re.search(pat, t):
            return lab
    return "其他"


def main():
    con = sqlite3.connect(ATT, uri=True)
    p = pd.read_sql_query(
        "SELECT trade_date,code,core_driver,info_available_pre_open FROM limit_up_patterns", con)
    con.close()
    p["trade_date"] = p["trade_date"].astype(np.int64)
    p["cat"] = p["core_driver"].apply(cls)

    # 市场环境档位（登记日大盘 20 日动量）
    q = sqlite3.connect(QFQ, uri=True)
    mkt = pd.read_sql_query(
        "SELECT code,date,close FROM stock_daily_meta_qfq WHERE date>=20260701", q)
    q.close()
    mkt["date"] = mkt["date"].astype(np.int64)
    mkt["code"] = mkt["code"].astype(str).str.zfill(6)
    mkt = mkt[mkt["code"].str[:2].isin(["60", "00", "30"]) & ~mkt["code"].str.startswith(("688", "689"))]
    # 大盘等权日收益 → 20 日动量
    mkt = mkt.sort_values(["code", "date"])
    mkt["ret"] = mkt.groupby("code")["close"].pct_change()
    daily = mkt.groupby("date")["ret"].mean().rename("mkt_ret")
    mkt20 = daily.rolling(20).sum().rename("mkt20")
    env = (mkt20 >= ENV_THRESH).map({True: "强", False: "弱"}).rename("env")
    env_map = env.to_dict()
    p["env"] = p["trade_date"].map(env_map).fillna("未知")

    # 后续收益（open-to-open fwd5/fwd20，涨停日 T 的 T+1 开盘入场）
    q = sqlite3.connect(QFQ, uri=True)
    codes = "','".join(p["code"].astype(str).str.zfill(6).unique())
    df = pd.read_sql_query(
        f"SELECT code,date,open FROM stock_daily_meta_qfq WHERE code IN ('{codes}') AND date>=20260801", q)
    q.close()
    df["code"] = df["code"].astype(str).str.zfill(6)
    df["date"] = df["date"].astype(np.int64)
    g = df.sort_values("date").groupby("code")
    df["o1"] = g["open"].shift(-1)
    df["o6"] = g["open"].shift(-6)
    df["o21"] = g["open"].shift(-21)
    p["code6"] = p["code"].astype(str).str.zfill(6)
    p = p.merge(df[["code", "date", "o1", "o6", "o21"]],
                left_on=["code6", "trade_date"], right_on=["code", "date"], how="left")
    p["fwd5"] = p["o6"] / p["o1"] - 1
    p["fwd20"] = p["o21"] / p["o1"] - 1

    # 统计：驱动 × 环境档位
    stats = {}
    for (cat, envv), sub in p.groupby(["cat", "env"], observed=True):
        if len(sub) < 10:
            continue
        s5, s20 = sub["fwd5"].dropna(), sub["fwd20"].dropna()
        stats[f"{cat}|{envv}"] = {"n": int(len(sub)),
                                  "fwd5_mean%": round(float(s5.mean() * 100), 2) if len(s5) else None,
                                  "fwd5_win%": round(float((s5 > 0).mean() * 100), 1) if len(s5) else None,
                                  "fwd20_mean%": round(float(s20.mean() * 100), 2) if len(s20) else None,
                                  "fwd20_win%": round(float((s20 > 0).mean() * 100), 1) if len(s20) else None}
    # 当日快照
    last_day = p["trade_date"].max()
    today = p[p["trade_date"] == last_day]
    snap = today.groupby("cat", observed=True).size().to_dict()
    res = {"meta": {"generated_at": "2026-11-28", "last_trade_date": int(last_day),
                    "env_threshold": f"mkt20>={ENV_THRESH} 强势档", "total_rows": int(len(p)),
                    "note": "涨停股条件样本；描述性归因证据非交易信号；n<10 组不输出"},
           "driver_env_stats": stats, "today_snapshot": {k: int(v) for k, v in snap.items()}}
    json.dump(res, open(OUT_J, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    lines = [f"# 上涨归因快照 {last_day}", f"环境档位: 登记日大盘20日动量>={ENV_THRESH}=强 / <-5%=弱", ""]
    lines.append("## 当日涨停驱动分布")
    for k, v in sorted(snap.items(), key=lambda x: -x[1]):
        lines.append(f"- {k}: {v}")
    lines.append("")
    lines.append("## 驱动×环境 后续表现（n>=10）")
    for k, v in sorted(stats.items(), key=lambda x: -x[1]["n"]):
        lines.append(f"- {k}: n={v['n']} fwd5={v['fwd5_mean%']}%(胜{v['fwd5_win%']}%) fwd20={v['fwd20_mean%']}%(胜{v['fwd20_win%']}%)")
    open(OUT_T, "w", encoding="utf-8").write("\n".join(lines))
    print(f"[ATTR] 总行 {len(p)}, 组 {len(stats)}, 快照 {last_day} 驱动 {len(snap)} 类")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
