#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""portrait_similar_pick_20261127.py — 候选股历史相似走势个案分析(零交易权, 只读)
================================================================================
主人令(2026-11-27): 对选出的候选股票, 按历史相似走势与参数判断哪些是优中选优。
方法(个案相似检索, 非横截面排序): 对每只候选, 取其最近30个交易日(截至2026-11-26)的前复权
收盘走势, 与该股自身2016年起的历史30日窗口(步长5日, 窗口结束日<=20261106以保证后续20日
标签完整)做 z-score 归一化后欧氏相似度, 取 Top-20 相似段, 统计其后续20日收益分布。
性质: 描述性相似检索(同 TS2VEC 检索器定位=纯描述零预测声称), 未经预注册验证, 仅供参考,
不是已验证选股规则; 输出明确标注该性质。
产物 reports/PORTRAIT_SIMILAR_PICK_20261127.json。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\zcodesj")
from stock_name_lookup import get_name

QFQ = "D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db"
OUT = "reports/PORTRAIT_SIMILAR_PICK_20261127.json"
W = 30          # 走势窗口长度
STEP = 5        # 历史窗口步长
TOPK = 20       # 相似段条数
LABEL_HI = 20261106   # 历史窗口结束日上限(11-26 往前第20个交易日之前, 保证后续20日标签完整)
QUERY_END = 20261126


def main():
    t0 = time.time()
    codes = ["000027", "002839", "601518", "600908", "002958", "000543", "000708", "601598", "601997",
             "601528", "600642", "000683", "600795", "000883", "601018", "600012", "002608"]
    con = sqlite3.connect("file:%s?mode=ro" % QFQ, uri=True, timeout=120)
    q = ",".join("'%s'" % c for c in codes)
    df = pd.read_sql_query("SELECT code, date, close, volume FROM stock_daily_meta_qfq WHERE code IN (%s) "
                           "AND close>0 AND volume>0 AND CAST(date AS INTEGER)>=20150101 ORDER BY code, date" % q, con)
    con.close()
    df["code"] = df["code"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    df["date"] = pd.to_numeric(df["date"].astype(str), errors="coerce").astype("int64")
    res = {"built_at": time.strftime("%F %T"), "method": "zscore30欧氏相似, 个股自身历史, Top%d段, 步长%d" % (TOPK, STEP),
           "nature": "描述性相似检索, 未经预注册验证, 仅供参考", "picks": []}
    rows_out = []
    for code in codes:
        s = df[df["code"] == code].reset_index(drop=True)
        if len(s) < 120:
            rows_out.append({"code": code, "name": get_name(code), "note": "历史不足"})
            continue
        c = s["close"].to_numpy(float)
        d = s["date"].to_numpy()
        ret1 = np.concatenate([[0.0], c[1:] / c[:-1] - 1.0])
        pos = np.searchsorted(d, QUERY_END, side="right")
        qclose = c[:pos]
        qz = (qclose[-W:] - qclose[-W:].mean()) / (qclose[-W:].std() + 1e-12)
        # 历史窗口: 结束日 <= LABEL_HI, 起始 >=0, 且窗口自身不含查询窗口最后30日(结束日<=LABEL_HI 已保证)
        hist = []
        for e in range(W - 1, len(s)):
            if d[e] > LABEL_HI:
                break
            if (e + 1) % STEP == 0:
                wc = c[e - W + 1:e + 1]
                if (wc.std() < 1e-12) or (e + 20 >= len(s)):
                    continue
                hist.append((e, wc))
        if len(hist) < 10:
            rows_out.append({"code": code, "name": get_name(code), "note": "历史窗口不足"})
            continue
        sims = []
        for e, wc in hist:
            wz = (wc - wc.mean()) / (wc.std() + 1e-12)
            dist = float(np.sqrt(((wz - qz) ** 2).sum()))
            sims.append((dist, e))
        sims.sort()
        top = sims[:TOPK]
        fwd = np.array([c[e + 20] / c[e] - 1.0 for _, e in top])
        mfe = np.array([max(c[e + 1:e + 21]) / c[e] - 1.0 for _, e in top])
        cur_ret1 = float(ret1[pos - 1])
        cur_vola = float(ret1[max(0, pos - 20):pos].std(ddof=0)) if pos >= 20 else np.nan
        lo60 = c[max(0, pos - 60):pos].min(); hi60 = c[max(0, pos - 60):pos].max()
        cur_pos60 = float((c[pos - 1] - lo60) / (hi60 - lo60)) if hi60 > lo60 else np.nan
        vr5 = float(s["volume"].to_numpy()[pos - 1] / s["volume"].to_numpy()[max(0, pos - 5):pos - 1].mean()) if pos > 5 else np.nan
        rec = {"code": code, "name": get_name(code), "close": round(float(c[pos - 1]), 2),
               "cur_pos60": round(cur_pos60, 3), "cur_vola20": round(cur_vola, 4), "cur_ret1_pct": round(cur_ret1 * 100, 2),
               "cur_vr5": round(float(vr5), 2),
               "sim_fwd_mean_pct": round(float(fwd.mean()) * 100, 2), "sim_fwd_median_pct": round(float(np.median(fwd)) * 100, 2),
               "sim_share_gt0_pct": round(float((fwd > 0).mean()) * 100, 1),
               "sim_share_ge10_pct": round(float((fwd >= 0.10).mean()) * 100, 1),
               "sim_mfe_ge10_pct": round(float((mfe >= 0.10).mean()) * 100, 1),
               "sim_mean_dist": round(float(np.mean([d for d, _ in top])), 3), "n_hist": len(hist)}
        res["picks"].append(rec)
        rows_out.append(rec)
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 输出: 按相似段后续20日中位数降序
    ok = [r for r in rows_out if "sim_fwd_median_pct" in r]
    ok.sort(key=lambda r: -r["sim_fwd_median_pct"])
    print("候选 17 只 | 相似检索完成 %d 只 | 耗时 %.0fs" % (len(ok), time.time() - t0))
    print("%-6s %-8s 收%.2f | 位置%.2f 波动%.4f 当日%+.2f%% 量比%.1f | 相似段Top%d: 后20日中位%+.1f%% 均值%+.1f%% 胜率%.0f%% >=10%%概率%.0f%% 触及10%%概率%.0f%% 平均距离%.2f" % (
        "代码", "名称", 0, 0, 0, 0, 0, TOPK, 0, 0, 0, 0, 0, 0))
    for r in ok:
        print("%-6s %-8s 收%.2f | 位置%.2f 波动%.4f 当日%+.2f%% 量比%.1f | 相似段Top%d: 后20日中位%+.1f%% 均值%+.1f%% 胜率%.0f%% >=10%%概率%.0f%% 触及10%%概率%.0f%% 平均距离%.2f" % (
            r["code"], r["name"], r["close"], r["cur_pos60"], r["cur_vola20"], r["cur_ret1_pct"], r["cur_vr5"], TOPK,
            r["sim_fwd_median_pct"], r["sim_fwd_mean_pct"], r["sim_share_gt0_pct"], r["sim_share_ge10_pct"],
            r["sim_mfe_ge10_pct"], r["sim_mean_dist"]))
    print("性质: 描述性相似检索(TS2VEC 同定位=纯描述零预测声称), 未经预注册验证, 仅供参考, 不是已验证选股规则")
    print("落 %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
