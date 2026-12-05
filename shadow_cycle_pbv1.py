#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shadow_cycle_pbv1.py -- 低估值业绩改善信号 影子验证（CYCLE_PBV1）

预注册：reports/PREREG_CYCLE_PBV1_SHADOW_20261205.md（判据已冻结，不得修改）

**零交易权**：只记录、只统计、只呈现。不产生买卖判定，不进 executor，不进任何闸门，
不写入 signal_{date}.csv，不修改任何生产配置。

两层：
  层一 日度横截面：每个交易日记录命中股，结算 T+20/60/120 前瞻收益（对同日同宇宙等权）
  层二 月度组合臂：月末最后交易日取 15 只，入场=次月首个交易日收盘（避免 1 天前视），
       逐月串联；同期记录生产 bp_ep Top15 与等权全宇宙基准

设计要点：
  · 台账只存**决策**（哪天选了哪些票），所有收益每次运行从当前行情重算 → 无漂移、天然幂等
  · 按 (date, code) 去重，重复运行不重复落
  · 失败 fail-loud（非零退出 + traceback），挂链时按"失败不阻断"调用

用法：python shadow_cycle_pbv1.py
"""
import json
import os
import sqlite3
import sys
import time
import traceback

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, r"D:\zcodesj")

MAIN_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
PIT_DB = r"D:\zcodesj\factor_pit.db"
IND_DB = r"D:\zcodesj\data\industry_group_map_snapshot.db"
ST_DB = r"D:\zcodesj\data\st_history.db"

LEDGER = r"D:\zcodesj\data\shadow_cycle_pbv1_ledger.jsonl"
ARM = r"D:\zcodesj\data\shadow_cycle_pbv1_arm.jsonl"
OUT_MD = r"D:\zcodesj\reports\shadow_cycle_pbv1_latest.md"

TOPN_ARM = 15
STALE_DAYS = 400
PRICE_MIN, PRICE_MAX = 3.0, 30.0
PB_IN_MAX = 30.0
HORIZONS = (20, 60, 120)
COST_ROUND_TRIP = 0.005
SCAN_DAYS = 200          # 层一回补窗口（需覆盖 T+120 前瞻）
BACKFILL_ARM_MONTHS = 14  # 层二回补月数
# 影子正式激活日：此前的一切记录都是**回溯**，不计入 36 个 cohort 的裁决窗口
ACTIVATION_DATE = "20261205"


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
    return out


def append_jsonl(path, recs):
    if not recs:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 数据载入

def load_all():
    con = sqlite3.connect("file:%s?mode=ro" % QFQ_DB, uri=True)
    q = pd.read_sql_query(
        "SELECT date, code, close FROM stock_daily_meta_qfq WHERE date>='20190101' "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    con.close()
    q["date"] = q["date"].astype(str)
    q["code"] = q["code"].astype(str).str.zfill(6)

    con = sqlite3.connect("file:%s?mode=ro" % MAIN_DB, uri=True)
    r = pd.read_sql_query(
        "SELECT code, date, close FROM stock_daily_raw WHERE date>=20190101 "
        "AND (code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%')", con)
    f = pd.read_sql_query(
        "SELECT code, report_date, pit_avail_date, roe, profit_growth, bps, basic_eps "
        "FROM stock_financial WHERE report_date>=20170101", con)
    info = pd.read_sql_query("SELECT code, name FROM stock_info", con)
    con.close()
    r["code"] = r["code"].astype(str).str.zfill(6)
    r["date"] = r["date"].astype(str)
    r = r[r.close > 0].drop_duplicates(["code", "date"])

    f["code"] = f["code"].astype(str).str.zfill(6)
    f["rd"] = f["report_date"].astype(str).str.zfill(8)
    f["avail"] = f["pit_avail_date"].astype(str).str.zfill(8)
    f = f[f.avail.str.len() == 8].drop_duplicates(["code", "rd"])
    f = f.sort_values(["code", "avail", "rd"]).reset_index(drop=True)
    for c in ["roe", "profit_growth", "basic_eps"]:
        f["%s_p1" % c] = f.groupby("code")[c].shift(1)
    f["roe_p2"] = f.groupby("code")["roe"].shift(2)

    info["code"] = info["code"].astype(str).str.zfill(6)
    name_map = dict(zip(info["code"], info["name"]))

    con = sqlite3.connect("file:%s?mode=ro" % IND_DB, uri=True)
    im = pd.read_sql_query("SELECT code, l1 FROM l1_member", con)
    con.close()
    im["code"] = im["code"].astype(str).str.zfill(6).str[-6:]
    im = im.drop_duplicates("code")
    ind_map = dict(zip(im["code"], im["l1"]))

    con = sqlite3.connect("file:%s?mode=ro" % ST_DB, uri=True)
    s = pd.read_sql_query("SELECT code, date, is_st FROM st_daily_v2", con)
    con.close()
    s["code"] = s["code"].astype(str).str.zfill(6)
    s["date"] = s["date"].astype(str)
    st_map = {(x.code, x.date): int(x.is_st) for x in s.itertuples()}

    return q, r, f, name_map, ind_map, st_map


# ---------------------------------------------------------------- 信号

def build_signal(date, fin, raw_px, ind_map, st_map):
    """在 date、仅用 date 及之前可得数据计算。返回 (命中表, 宇宙表)，均以 code 为索引。"""
    empty = (pd.DataFrame(), pd.DataFrame())
    f_m = fin[fin.avail <= date]
    if f_m.empty:
        return empty
    last = f_m.groupby("code").tail(1).set_index("code")
    stale = (pd.Timestamp(str(date)) - pd.to_datetime(last.rd, format="%Y%m%d")).dt.days
    last = last[stale <= STALE_DAYS]
    if last.empty:
        return empty

    px = raw_px[raw_px.date == date][["code", "close"]].set_index("code")
    if px.empty:
        return empty
    d = px.join(last[["rd", "roe", "roe_p1", "roe_p2", "profit_growth",
                      "profit_growth_p1", "basic_eps", "basic_eps_p1", "bps"]], how="inner")
    if d.empty:
        return empty

    d = d[(d.close >= PRICE_MIN) & (d.close <= PRICE_MAX)]
    d = d[d.bps.notna() & (d.bps > 0)]
    d["pb"] = d.close / d.bps
    d = d[(d.pb > 0) & (d.pb < 100)]
    d["行业"] = [ind_map.get(c) for c in d.index]
    d = d[d["行业"].notna()]
    d = d[[st_map.get((c, date), 0) == 0 for c in d.index]]
    if len(d) < 30:
        return empty

    d["pb_in"] = d.groupby("行业")["pb"].rank(pct=True) * 100
    pg = d.profit_growth.clip(-200, 300)
    pgp = d.profit_growth_p1.clip(-200, 300)
    hit = ((d.pb_in <= PB_IN_MAX) & (d.roe > d.roe_p1) & (d.roe_p1 >= d.roe_p2)
           & (pg > pgp) & (d.basic_eps > 0) & (d.basic_eps_p1 > 0))
    return d[hit].copy(), d


def bp_ep_top(date, date_universe, raw_px):
    """生产口径对照臂：factor_pit PIT 口径 EP+BP 等权排名 Top15。"""
    try:
        from build_factor_pit_20260815 import get_pit_factor_v2
        con = sqlite3.connect("file:%s?mode=ro" % PIT_DB, uri=True)
        snap = get_pit_factor_v2(con, int(date), max_stale_days=STALE_DAYS)
        con.close()
    except Exception as e:
        log("[WARN] bp_ep 对照臂不可用: %s" % e)
        return []
    if snap is None or snap.empty:
        return []
    snap = snap.copy()
    snap["code"] = snap["code"].astype(str).str.zfill(6)
    snap = snap[snap.code.isin(date_universe)]
    snap = snap[snap.ref_close > 0]
    if len(snap) < TOPN_ARM:
        return []
    pxc = raw_px[raw_px.date == date][["code", "close"]].set_index("code")
    snap = snap.join(pxc, on="code", how="inner")
    snap = snap[(snap.close >= PRICE_MIN) & (snap.close <= PRICE_MAX) & (snap.close > 0)]
    if len(snap) < TOPN_ARM:
        return []
    # ep/bp 存的是参考价下的比值, 乘以 ref_close 还原成 EPS/BPS, 再除以当日价
    snap["ep_t"] = snap["ep"] * snap["ref_close"] / snap["close"]
    snap["bp_t"] = snap["bp"] * snap["ref_close"] / snap["close"]
    snap["score"] = (snap["ep_t"].rank(pct=True) + snap["bp_t"].rank(pct=True)) / 2
    return list(snap.sort_values("score", ascending=False).head(TOPN_ARM)["code"])


# ---------------------------------------------------------------- 主流程

def main():
    t0 = time.time()
    log("=" * 64)
    log("CYCLE_PBV1 影子（零交易权：只记录、不判定、不下单）")
    log("=" * 64)

    q, raw_px, fin, name_map, ind_map, st_map = load_all()
    dates = sorted(q.date.unique())
    latest = dates[-1]
    date_idx = {d: i for i, d in enumerate(dates)}
    log("qfq 交易日 %s ~ %s（%d 个）" % (dates[0], latest, len(dates)))

    close_tab = q.pivot_table(index="date", columns="code", values="close", aggfunc="last")

    # ---------------- 层一：日度横截面 ----------------
    scan_dates = [d for d in dates[-SCAN_DAYS:] if d >= "20260301"]
    led = read_jsonl(LEDGER)
    seen = {(r["date"], r["code"]) for r in led}
    univ_by_date = {}
    new_recs = []
    for d in scan_dates:
        hits, uni = build_signal(d, fin, raw_px, ind_map, st_map)
        univ_by_date[d] = list(uni.index)
        if hits.empty:
            continue
        for code, row in hits.iterrows():
            if (d, code) in seen:
                continue
            new_recs.append(dict(kind="daily", date=d, code=code,
                                 name=str(name_map.get(code, "")),
                                 industry=str(row["行业"]),
                                 pb=round(float(row["pb"]), 4),
                                 pb_in=round(float(row["pb_in"]), 2),
                                 roe=round(float(row["roe"]), 4),
                                 profit_growth=round(float(row.profit_growth), 2),
                                 close=round(float(row["close"]), 3),
                                 retro=bool(d < ACTIVATION_DATE.replace("-", ""))))
    append_jsonl(LEDGER, new_recs)
    led = read_jsonl(LEDGER)
    log("层一：扫描 %d 日，新增命中 %d 条，台账累计 %d 条"
        % (len(scan_dates), len(new_recs), len(led)))

    # 向量化结算：一次性整理成表，避免逐个股查询
    d1 = pd.DataFrame(led)
    if "retro" not in d1.columns:
        d1["retro"] = True
    else:
        d1["retro"] = d1["retro"].apply(lambda x: True if pd.isna(x) else bool(x))
    for h in HORIZONS:
        d1["fwd%d" % h] = np.nan
        d1["bench%d" % h] = np.nan
    for rd, grp in d1.groupby("date"):
        i = date_idx.get(rd)
        if i is None:
            continue
        codes = [c for c in grp["code"].unique() if c in close_tab.columns]
        univ = [c for c in univ_by_date.get(rd, []) if c in close_tab.columns]
        if not codes:
            continue
        base = close_tab.loc[rd, codes].astype(float)
        ubase = close_tab.loc[rd, univ].astype(float) if univ else None
        for h in HORIZONS:
            j = i + h
            if j >= len(dates):
                continue
            dh = dates[j]
            r_hit = (close_tab.loc[dh, codes].astype(float) / base - 1)
            d1.loc[grp.index, "fwd%d" % h] = d1.loc[grp.index, "code"].map(r_hit)
            if ubase is not None:
                b = (close_tab.loc[dh, univ].astype(float) / ubase - 1)
                d1.loc[grp.index, "bench%d" % h] = float(b.mean())
    df1 = d1

    # ---------------- 层二：月度组合臂 ----------------
    ym_first, ym_last = {}, {}
    for d in dates:
        ym_first.setdefault(d[:6], d)
        ym_last[d[:6]] = d
    yms = sorted(ym_first)
    arm_led = read_jsonl(ARM)
    done = {r["ym"] for r in arm_led}
    new_arm = []
    for k, y in enumerate(yms[:-1]):          # 最后一个月未走完
        if y in done:
            continue
        if k < len(yms) - BACKFILL_ARM_MONTHS:
            continue
        d_end = ym_last[y]
        entry = ym_first[yms[k + 1]]
        hits, uni = build_signal(d_end, fin, raw_px, ind_map, st_map)
        picks = list(hits.sort_values("pb_in").head(TOPN_ARM).index) if not hits.empty else []
        prod = bp_ep_top(d_end, set(uni.index), raw_px)
        new_arm.append(dict(ym=y, signal_date=d_end, entry_date=entry,
                            picks=[{"code": c, "name": str(name_map.get(c, ""))} for c in picks],
                            prod_picks=[{"code": c, "name": str(name_map.get(c, ""))} for c in prod],
                            universe_n=int(len(uni)),
                            retro=bool(entry < ACTIVATION_DATE.replace("-", ""))))
    append_jsonl(ARM, new_arm)
    arm_led = sorted(read_jsonl(ARM), key=lambda x: x["ym"])
    if new_arm:
        log("层二：新增月度 cohort %d 个" % len(new_arm))

    # 向量化结算：入场=次月首个交易日收盘，出场=下次入场
    base_codes = list(close_tab.columns)
    rows2 = []
    for k, r in enumerate(arm_led):
        if k + 1 >= len(arm_led):
            break                              # 最后一期还没到下次入场日，未结算
        entry, exit_d = r["entry_date"], arm_led[k + 1]["entry_date"]
        if entry not in date_idx or exit_d not in date_idx:
            continue
        r_all = close_tab.loc[exit_d, base_codes].astype(float) / \
            close_tab.loc[entry, base_codes].astype(float) - 1

        def _mean(cs):
            v = r_all.reindex([c for c in cs]).dropna()
            return (float(v.mean()), int(len(v))) if len(v) else (np.nan, 0)

        a_m, a_n = _mean([p["code"] for p in r["picks"]])
        p_m, p_n = _mean([p["code"] for p in r["prod_picks"]])
        b_m, b_n = _mean(base_codes)
        rows2.append(dict(ym=r["ym"], n_pick=a_n, n_prod=p_n,
                          arm=a_m, prod_arm=p_m, bench=b_m,
                          retro=bool(r.get("retro", entry < ACTIVATION_DATE.replace("-", "")))))
    df2 = pd.DataFrame(rows2)

    def stat(vals, cost=0.0):
        s = pd.Series(vals).dropna()
        if len(s) < 3:
            return None
        s = s - cost
        nav = (1 + s).cumprod()
        yrs = len(s) / 12.0
        return dict(n=len(s), total=(nav.iloc[-1] - 1) * 100,
                    cagr=(nav.iloc[-1] ** (1 / yrs) - 1) * 100,
                    sharpe=(s.mean() * 12) / (s.std() * np.sqrt(12)) if s.std() > 0 else np.nan,
                    mdd=(nav / nav.cummax() - 1).min() * 100)

    # ---------------- 呈现 ----------------
    L = []
    L.append("# CYCLE_PBV1 影子读数（%s 生成）\n" % time.strftime("%Y-%m-%d %H:%M"))
    L.append("> 零交易权影子：只记录、只统计、只呈现。不产生任何买卖判定，不进 executor 与任何闸门。")
    L.append("> 预注册判据 `reports/PREREG_CYCLE_PBV1_SHADOW_20261205.md`，窗口 36 个 cohort，"
             "判据 V1-V4 已冻结，**中途读数不作裁决**。\n")
    L.append("数据截止：%s ｜ 影子激活日：%s\n" % (latest, ACTIVATION_DATE))
    L.append("**只有激活日之后的 cohort 计入裁决窗口**；此前的为回溯填充，"
             "仅作为对照参考，不构成任何证据。\n")

    # 层一：回溯 / 前瞻 分开
    L.append("\n## 层一 日度横截面\n")
    if df1.empty:
        L.append("尚无记录。\n")
    else:
        for tag, sub in [("前瞻（激活后）", df1[~df1.retro]), ("回溯（激活前，不计入）", df1[df1.retro])]:
            if sub.empty:
                L.append("### %s\n\n无记录。\n" % tag)
                continue
            L.append("### %s\n" % tag)
            L.append("命中 %d 条，覆盖 %d 个交易日，涉及 %d 只。\n"
                     % (len(sub), sub.date.nunique(), sub.code.nunique()))
            L.append("| 前瞻期 | 有效样本 | 命中股均值 | 同宇宙等权均值 | 超额 | 正超额占比 |")
            L.append("|---|---|---|---|---|---|")
            for h in HORIZONS:
                v = pd.to_numeric(sub["fwd%d" % h], errors="coerce")
                b = pd.to_numeric(sub["bench%d" % h], errors="coerce")
                ok = v.notna() & b.notna()
                if ok.sum() < 10:
                    L.append("| T+%d | %d | — | — | — | — |" % (h, int(ok.sum())))
                    continue
                ex = (v[ok] - b[ok]) * 100
                L.append("| T+%d | %d | %+.2f%% | %+.2f%% | %+.2fpp | %.0f%% |"
                         % (h, int(ok.sum()), v[ok].mean() * 100, b[ok].mean() * 100,
                            ex.mean(), (ex > 0).mean() * 100))
            L.append("")
        L.append("（V4 判据要求按**月聚类**的 NW t ≥ 2.0，满窗时统一计算。）\n")

    L.append("\n## 层二 月度组合臂（入场=次月首个交易日收盘，规避 1 天前视）\n")
    if df2.empty:
        L.append("尚无已结算 cohort。\n")
    else:
        pro = df2[~df2.retro]
        ret = df2[df2.retro]
        L.append("已结算 cohort：前瞻 **%d 个**（裁决需 36）／回溯 %d 个（不计入）\n"
                 % (len(pro), len(ret)))
        L.append("| 月份 | 类型 | 信号臂 | 生产bp_ep臂 | 等权宇宙 | 信号−生产 | 信号−基准 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in df2.itertuples():
            def f2p(x):
                return "%+.2f%%" % (x * 100) if pd.notna(x) else "—"
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                r.ym, "回溯" if r.retro else "前瞻",
                f2p(r.arm), f2p(r.prod_arm), f2p(r.bench),
                ("%+.2fpp" % ((r.arm - r.prod_arm) * 100)) if pd.notna(r.arm) and pd.notna(r.prod_arm) else "—",
                ("%+.2fpp" % ((r.arm - r.bench) * 100)) if pd.notna(r.arm) else "—"))
        L.append("")

        for tag, sub in [("前瞻（裁决口径）", pro), ("回溯（仅供参考，不计入）", ret)]:
            if sub.empty:
                continue
            L.append("### %s\n" % tag)
            L.append("| 口径 | 累计 | 年化 | 夏普 | 最大回撤 |")
            L.append("|---|---|---|---|---|")
            for lab, col, cost in [
                    ("信号臂（毛）", "arm", 0.0),
                    ("信号臂（扣双边0.5%）", "arm", COST_ROUND_TRIP),
                    ("生产 bp_ep 臂（毛）", "prod_arm", 0.0),
                    ("生产 bp_ep 臂（扣成本）", "prod_arm", COST_ROUND_TRIP),
                    ("等权宇宙基准", "bench", 0.0)]:
                s = stat(sub[col].values, cost)
                if s is None:
                    L.append("| %s | 样本不足 | — | — | — |" % lab)
                else:
                    L.append("| %s | %+.1f%% | %.2f%% | %.2f | %.1f%% |"
                             % (lab, s["total"], s["cagr"], s["sharpe"], s["mdd"]))
            L.append("")

        L.append("## 预注册判据进度（仅前瞻 cohort）\n")
        L.append("| 判据 | 要求 | 当前 | 状态 |")
        L.append("|---|---|---|---|")
        L.append("| 窗口 | 36 个前瞻 cohort | %d 个 | %s |"
                 % (len(pro), "未达" if len(pro) < 36 else "已满"))
        a = stat(pro.arm.values, COST_ROUND_TRIP) if len(pro) else None
        p = stat(pro.prod_arm.values, COST_ROUND_TRIP) if len(pro) else None
        if a and p:
            L.append("| V1 年化（扣成本） | 信号 > 生产 | %.2f%% vs %.2f%% | %s |"
                     % (a["cagr"], p["cagr"], "满足" if a["cagr"] > p["cagr"] else "不满足"))
            L.append("| V2 夏普 | 信号 ≥ 生产 | %.2f vs %.2f | %s |"
                     % (a["sharpe"], p["sharpe"], "满足" if a["sharpe"] >= p["sharpe"] else "不满足"))
            L.append("| V3 最大回撤 | 不劣于生产×1.5 | %.1f%% vs %.1f%% | %s |"
                     % (a["mdd"], p["mdd"] * 1.5,
                        "满足" if a["mdd"] >= p["mdd"] * 1.5 else "不满足"))
        else:
            L.append("| V1/V2/V3 | — | 前瞻样本不足（<3 cohort） | 未达 |")
        L.append("| V4 层一 T+120 超额 t | ≥ 2.0（按月聚类 NW） | 满窗统一计算 | 未达 |")
        L.append("\n**读数 ≠ 裁决。判据只在满 36 个前瞻 cohort 后一次性裁决，"
                 "中途好看也不提前接线；中途累计超额转负则按预注册提前判死。**\n")

        # 最近一期 cohort 的选股明细（带名称，便于人工复核）
        last_c = arm_led[-1] if arm_led else None
        if last_c:
            L.append("\n## 最近一期 cohort 明细（%s，仅记录不执行）\n" % last_c["ym"])
            L.append("信号日 %s ／ 入场日 %s ／ 宇宙 %d 只\n"
                     % (last_c["signal_date"], last_c["entry_date"], last_c.get("universe_n", 0)))
            L.append("| # | 信号臂15只 | 代码 | ｜ | # | 生产 bp_ep 15只 | 代码 |")
            L.append("|---|---|---|---|---|---|---|")
            pk = last_c.get("picks", [])
            pp = last_c.get("prod_picks", [])
            for i in range(max(len(pk), len(pp))):
                a = pk[i] if i < len(pk) else {"code": "", "name": ""}
                b = pp[i] if i < len(pp) else {"code": "", "name": ""}
                L.append("| %d | %s | %s | ｜ | %d | %s | %s |"
                         % (i + 1, a.get("name", ""), a.get("code", ""),
                            i + 1, b.get("name", ""), b.get("code", "")))
            L.append("")

    md = "\n".join(L)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(md)

    log("层一 %d 条 / 层二已结算 %d cohort" % (len(df1), len(df2)))
    log("→ %s" % OUT_MD)
    log("耗时 %.1fs" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
