# -*- coding: utf-8 -*-
"""same_root_screener.py — 同根源标的横向筛选器（双轨举一反三·横向机器层, 零交易权）

背景(主人第十一道继续令): 双轨举一反三(SOP 364补记十二)的横向模块此前=会话层手工 SQL,
  本件固化为可重复工具: 给定根源关键词(或自动取最新题材归因产物的链标签) ->
  概念池+新闻曝光池并集 -> 市值/位置/LHB 先手三重标尺 -> 同根源候选表+边界排除组。
标尺合同(对齐 reports/root_cause_extrapolation_20261205.md 模块三):
  同根源(概念标签 LIKE ∪ 新闻词面曝光, 如实标注=词面级, 业务纯度终判仍需会话层)
  × 同弹性(市值区间标注) × 同位置(5日涨幅/近5日板数/距20日高点 -> 未启动/中段/高位兑现)
  × LHB 先手时序; 边界排除=ST/北交所剔除, 科创标注域外, 大市值(>200亿)标注弹性不足。
复用: theme_catalyst_attribution_daily 的 load_concept_map/lhb_timeline/load_news_span(owner不复制)。
输出: data/same_root_screen_<D>.json + _latest.json + reports/same_root_screen_<D>.md
退出码: 0 正常 / 2 数据缺失。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
import sys

sys.path.insert(0, r"D:\zcodesj")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from theme_catalyst_attribution_daily import (load_news_span, resolve_date)
from stock_name_lookup import get_name

ROOT = r"D:\zcodesj"
QFQ_DB = r"file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
FUND_DB = r"file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro"
LATEST_ART = os.path.join(ROOT, "data", "theme_catalyst_attribution_latest.json")
OUT_DATA = os.path.join(ROOT, "data")
OUT_REPORT = os.path.join(ROOT, "reports")


def concept_pool(kws):
    """概念池: concept_map 中 concept 命中任一根源关键词的 {code: [概念,]}。"""
    out = {}
    try:
        con = sqlite3.connect(FUND_DB, uri=True)
    except Exception:
        return out
    try:
        for code, name, cpt in con.execute("SELECT code, name, concept FROM concept_map").fetchall():
            if any(k in (cpt or "") for k in kws):
                out[code] = out.get(code, [])
                if cpt not in out[code]:
                    out[code].append(cpt)
    finally:
        con.close()
    return out


def news_pool(kws, news, names_by_code):
    """新闻曝光池: 含根源关键词的新闻条目中被提及票名的 {code: [证据标题截断,]}。词面级。"""
    out = {}
    items = [r for r in news if any(k in ((r.get("title") or "") + (r.get("brief") or "")) for k in kws)]
    for r in items:
        text = (r.get("title") or "") + (r.get("brief") or "")
        for code, name in names_by_code.items():
            if len(name) >= 2 and name in text:
                out.setdefault(code, [])
                if len(out[code]) < 2:
                    out[code].append((r.get("dt") or "")[5:] + " " + (r.get("title") or "")[:30])
    return out


def caps_of(codes):
    out = {}
    try:
        con = sqlite3.connect(FUND_DB, uri=True)
    except Exception:
        return out
    try:
        want = set(codes)
        for ts, mv in con.execute("SELECT ts_code, total_mv FROM daily_basic WHERE trade_date=(SELECT MAX(trade_date) FROM daily_basic)").fetchall():
            if ts[:6] in want:
                out[ts[:6]] = round((mv or 0) / 1e4, 1)
    finally:
        con.close()
    return out


def qfq_path(codes, days=26):
    """{code: [(date, close, change_pct), ...]} 近 days 自然日。"""
    out = {}
    if not codes:
        return out
    d0 = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%Y%m%d")
    con = sqlite3.connect(QFQ_DB, uri=True)
    try:
        for code in codes:
            rows = con.execute("SELECT date, close, change_pct FROM stock_daily_meta_qfq "
                               "WHERE code=? AND date>=? ORDER BY date", (code, d0)).fetchall()
            out[code] = rows
    finally:
        con.close()
    return out


def position_of(rows):
    """位置判定: (ret5%, 近5日板数, 距20日高点%, 判定字符串)。rows=[] -> 全 None。"""
    if not rows or len(rows) < 6:
        return None, None, None, "数据不足"
    closes = [r[1] for r in rows if r[1]]
    chgs = [r[2] for r in rows if r[2] is not None]
    ret5 = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else None
    boards5 = sum(1 for c in chgs[-5:] if c >= 9.8)
    high20 = max(closes[-20:]) if len(closes) >= 5 else closes[-1]
    dist_high = (closes[-1] / high20 - 1) * 100
    if ret5 is None:
        return None, None, None, "数据不足"
    if ret5 >= 30 or boards5 >= 3:
        v = "高位(兑现风险)"
    elif ret5 >= 10 or boards5 >= 1:
        v = "中段"
    else:
        v = "未启动"
    if dist_high < -8:
        v += "/已回落"
    return round(ret5, 1), boards5, round(dist_high, 1), v


def board_of(code):
    if code.startswith(("688", "689")):
        return "科创(域外)"
    if code.startswith(("83", "87", "88", "92", "43", "40")):
        return "北交所(剔除)"
    return "主板/创业板"


def limit_up_counts_12mo():
    """{code: 近12个月涨停次数}(板级阈值区分: 主板9.8%/创业科创19.8%)。单次分组扫描。"""
    d0 = (datetime.date.today() - datetime.timedelta(days=365)).strftime("%Y%m%d")
    con = sqlite3.connect(QFQ_DB, uri=True)
    out = {}
    try:
        q = ("SELECT code, "
             "SUM(CASE WHEN change_pct>=19.8 THEN 1 WHEN change_pct>=9.8 AND code NOT LIKE '30%' AND code NOT LIKE '68%' THEN 1 ELSE 0 END) "
             "FROM stock_daily_meta_qfq WHERE date>=? GROUP BY code")
        for code, n in con.execute(q, (d0,)):
            if n:
                out[code] = int(n)
    finally:
        con.close()
    return out


def lhb_freq_12mo():
    """{code: 近12个月龙虎榜上榜次数}。单次分组扫描(日期过滤后)。"""
    d0 = (datetime.date.today() - datetime.timedelta(days=365)).strftime("%Y-%m-%d")
    con = sqlite3.connect(FUND_DB, uri=True)
    out = {}
    try:
        for code, n in con.execute("SELECT 代码, COUNT(*) FROM longhubang_daily "
                                   "WHERE 上榜日>=? GROUP BY 代码", (d0,)):
            out[str(code).zfill(6)] = int(n)
    finally:
        con.close()
    return out


def daily_snapshot():
    """{code: {tr_f 换手, pe_ttm, pe, circ_mv 万}} 最新一日全市场快照。"""
    con = sqlite3.connect(FUND_DB, uri=True)
    out = {}
    try:
        cols = ("ts_code", "turnover_rate_f", "pe_ttm", "pe", "circ_mv")
        for ts, tr, pettm, pe, circ in con.execute(
                "SELECT %s FROM daily_basic WHERE trade_date=(SELECT MAX(trade_date) FROM daily_basic)" % ",".join(cols)).fetchall():
            out[ts[:6]] = {"tr_f": tr, "pe_ttm": pettm, "pe": pe, "circ_mv": circ}
    finally:
        con.close()
    return out


def stage_of(rows):
    """走势阶段枚举(词面级启发式, 如实): 主升初期/主升高潮/高位震荡(二次冲顶附近)/急跌分歧/回调中期/低位横盘。"""
    if not rows or len(rows) < 6:
        return "数据不足"
    closes = [r[1] for r in rows if r[1]]
    chgs = [r[2] for r in rows if r[2] is not None]
    if len(closes) < 6:
        return "数据不足"
    ret5 = (closes[-1] / closes[-6] - 1) * 100
    ret20 = (closes[-1] / closes[0] - 1) * 100
    high20 = max(closes[-20:]) if len(closes) >= 8 else max(closes)
    dist_high = (closes[-1] / high20 - 1) * 100
    boards5 = sum(1 for c in chgs[-5:] if c >= 9.8)
    if ret5 >= 10 and dist_high >= -3:
        return "主升高潮" if boards5 >= 2 else "主升初期"
    if dist_high >= -3:
        return "高位震荡(二次冲顶附近)"
    if ret5 <= -8:
        return "急跌分歧"
    if dist_high <= -15 and ret20 <= -10:
        return "回调中期"
    if ret20 >= 15 and ret5 < 5:
        return "冲高后整理"
    return "低位横盘"


def pe_class(pe_ttm, pe):
    """基本面底色(如实): pe_ttm 缺失用 pe; None=数据缺。"""
    v = pe_ttm if pe_ttm and pe_ttm > 0 else pe
    if v is None:
        return "数据缺"
    if v <= 0:
        return "亏损/微利(无业绩支撑)"
    if v > 200:
        return "微利高估值(情绪定价)"
    if v > 100:
        return "高估值"
    if v > 40:
        return "成长定价"
    return "价值定价"


def holder_num(code):
    """筹码结构·股东户数(tushare stk_holdernumber 季报公告口径, 实测有权限):
    {latest: n, prev: n, chg_pct} 或 {error}。无权限/超时=如实 error, 不阻断。"""
    import os
    from pathlib import Path
    try:
        token = os.environ.get("TUSHARE_TOKEN", "").strip()
        if not token:
            p = Path(r"D:\zcodesj\config\tushare_token.txt")
            token = p.read_text(encoding="utf-8").strip()
        import tushare as ts
        pro = ts.pro_api(token)
        end = datetime.date.today().strftime("%Y%m%d")
        start = (datetime.date.today() - datetime.timedelta(days=400)).strftime("%Y%m%d")
        df = pro.stk_holdernumber(ts_code=code, start_date=start, end_date=end)
        if df is None or df.empty:
            return {"error": "无公告数据"}
        d = df.sort_values("end_date", ascending=False).head(2)
        latest = int(d.iloc[0]["holder_num"])
        prev = int(d.iloc[1]["holder_num"]) if len(d) > 1 else None
        chg = round((latest / prev - 1) * 100, 1) if prev else None
        return {"latest": latest, "prev": prev, "chg_pct": chg,
                "end_date": str(d.iloc[0]["end_date"])}
    except Exception as e:
        msg = str(e)
        if "频率" in msg:
            return {"error": "tushare限频1次/小时, 稍候重试"}
        return {"error": msg[:60]}


def lhb_batch(codes, d8):
    """批量龙虎榜时序: 单查询代替逐码全表扫描(240万行无代码索引, 逐码=性能陷阱)。"""
    out = {}
    if not codes:
        return out
    start = (datetime.datetime.strptime(d8, "%Y%m%d") - datetime.timedelta(days=9)).strftime("%Y-%m-%d")
    end = "%s-%s-%s" % (d8[:4], d8[4:6], d8[6:])
    con = sqlite3.connect(FUND_DB, uri=True)
    try:
        cl = sorted(codes)
        for i in range(0, len(cl), 400):
            chunk = cl[i:i + 400]
            q = ("SELECT 代码, 上榜日, 龙虎榜净买额 FROM longhubang_daily "
                 "WHERE 代码 IN (%s) AND 上榜日>=? AND 上榜日<=? ORDER BY 上榜日"
                 % ",".join("?" * len(chunk)))
            for code, day, net in con.execute(q, chunk + [start, end]):
                if net is not None:
                    out.setdefault(code, []).append((day, round(net / 1e4, 0)))
    finally:
        con.close()
    return out


def screen_roots(roots, d8):
    """对每个根源(名称+关键词)产出候选表。roots=[{name, kws:[...]}]"""
    news = load_news_span(d8, 9)
    results = []
    for rt in roots:
        kws = [k for k in rt["kws"] if len(k) >= 2]
        if not kws:
            continue
        cp = concept_pool(kws)
        con_names = dict((r[0], r[1]) for r in sqlite3.connect(FUND_DB, uri=True)
                         .execute("SELECT DISTINCT code, name FROM concept_map").fetchall()) if cp else {}
        con_names = {c: n for c, n in con_names.items() if c in cp}
        np_ = news_pool(kws, news, con_names)
        codes = sorted(set(cp) | set(np_))
        caps = caps_of(codes)
        paths = qfq_path(codes)
        lhb = lhb_batch(codes, d8)
        rows = []
        for code in codes:
            name = get_name(code) or con_names.get(code) or code
            if "ST" in name.upper():
                continue
            b = board_of(code)
            if "北交所" in b:
                continue
            ret5, bd5, dh, pv = position_of(paths.get(code))
            lhb_s = lhb.get(code) or []
            ev = []
            if code in cp:
                ev.append("概念:" + ",".join(cp[code][:2]))
            if code in np_:
                ev.append("新闻:" + np_[code][0])
            rows.append({"code": code, "name": name, "board": b,
                         "cap_yi": caps.get(code, 0),
                         "evidence": "; ".join(ev) or "仅概念池",
                         "ret5": ret5, "boards5": bd5, "dist_high": dh, "position": pv,
                         "lhb": lhb_s[:3]})
        rows.sort(key=lambda r: (-(r["ret5"] or 0), r["code"]))
        results.append({"root": rt["name"], "kws": kws, "candidates": rows,
                        "news_n": len([r for r in news if any(k in ((r.get("title") or "") + (r.get("brief") or "")) for k in kws)])})
    return results


def base_profile(code, d8):
    """基准股全维度画像(硬指标词面级): 市值/涨停基因/换手/PE底色/LHB频次/阶段。"""
    snap = daily_snapshot().get(code, {})
    lu = limit_up_counts_12mo().get(code, 0)
    lhb_n = lhb_freq_12mo().get(code, 0)
    rows = qfq_path([code]).get(code, [])
    stage = stage_of(rows)
    circ = (snap.get("circ_mv") or 0) / 1e4
    trs = [r for r in (snap.get("tr_f"),) if r]
    tr20 = None
    try:
        con = sqlite3.connect(FUND_DB, uri=True)
        d0 = (datetime.date.today() - datetime.timedelta(days=30)).strftime("%Y%m%d")
        vs = [r[0] for r in con.execute("SELECT turnover_rate_f FROM daily_basic "
                                        "WHERE ts_code LIKE ? AND trade_date>=? AND turnover_rate_f>0",
                                        (code + "%", d0)).fetchall()]
        con.close()
        tr20 = round(sum(vs) / len(vs), 1) if vs else None
    except Exception:
        pass
    hn = holder_num(code)
    hn_s = ("%.0f 户(%s, 环比%s%%)" % (hn["latest"], hn.get("end_date"), hn.get("chg_pct"))
            if "latest" in hn else "人工项:" + hn.get("error", "")[:24])
    return {"code": code, "name": get_name(code) or code,
            "circ_mv_yi": round(circ, 1), "lu12": lu, "lhb12": lhb_n,
            "tr_f_now": snap.get("tr_f"), "tr_f_20d_avg": tr20,
            "pe_class": pe_class(snap.get("pe_ttm"), snap.get("pe")),
            "holder_num": hn_s,
            "stage": stage}


def base_mode(code, d8, kws=None):
    """基准画像 -> 派生筛选参数(市值±30%/涨停数×0.7/换手×0.6下限/PE底色同类) -> 全市场硬指标初筛池。"""
    p = base_profile(code, d8)
    con_names = {}
    if kws:
        cp = concept_pool(kws)
        con_names = dict((r[0], r[1]) for r in sqlite3.connect(FUND_DB, uri=True)
                         .execute("SELECT DISTINCT code, name FROM concept_map").fetchall())
        con_names = {c: n for c, n in con_names.items() if c in cp}
    snap_all = daily_snapshot()
    lu_all = limit_up_counts_12mo()
    lhb_all = lhb_freq_12mo()
    circ_lo = p["circ_mv_yi"] * 0.7
    circ_hi = p["circ_mv_yi"] * 1.3
    lu_min = max(10, round(p["lu12"] * 0.6))   # 涨停基因下限(合同标尺: >=10 或基准×0.6 取大)
    tr_min = 5.0                                # 换手下限(合同标尺: 绝对值 >=5%, worked-example 口径)
    rows = []
    for code, s in snap_all.items():
        if code == p["code"] or "ST" in (get_name(code) or "").upper():
            continue
        b = board_of(code)
        if "北交所" in b:
            continue
        if kws and code not in con_names:
            continue
        lu = lu_all.get(code, 0)
        circ = (s.get("circ_mv") or 0) / 1e4
        tr = s.get("tr_f") or 0
        if not (circ_lo <= circ <= circ_hi and lu >= lu_min and tr >= tr_min):
            continue
        pc = pe_class(s.get("pe_ttm"), s.get("pe"))
        rows.append({"code": code, "name": get_name(code) or code, "board": b,
                     "cap_yi": round(circ, 1), "lu12": lu, "lhb12": lhb_all.get(code, 0),
                     "tr_f": s.get("tr_f"), "pe_class": pc, "stage": "待算"})
    for r in rows:
        pr = qfq_path([r["code"]]).get(r["code"], [])
        r["stage"] = stage_of(pr)
    rows.sort(key=lambda r: -r["lu12"])
    return p, rows


def write_base_outputs(d8, p, rows, kws):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc = {"date": d8, "mode": "base", "base": p, "candidates": rows, "generated_at": now,
           "note": "词面级硬指标初筛非终判; 筹码结构(股东户数/机构持仓)本地无数据=人工项; "
                   "驱动根源同源终判=会话层; 零交易权观测层, 候选=观察对象非买入建议"}
    json.dump(doc, open(os.path.join(OUT_DATA, "same_root_screen_%s.json" % d8), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(doc, open(os.path.join(OUT_DATA, "same_root_screen_latest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    md = ["# 基准同类筛选 %s（基准 %s(%s)·零交易权·词面级）" % (d8, p["name"], p["code"]), "",
          "## 基准画像（硬指标词面级）", "",
          "| 市值亿 | 12月涨停 | 12月LHB | 换手%(现/20日均) | PE底色 | 阶段 |", "|---|---|---|---|---|---|",
          "| %s | %s | %s | %s/%s | %s | %s |" % (p["circ_mv_yi"], p["lu12"], p["lhb12"],
          p["tr_f_now"], p["tr_f_20d_avg"] or "-", p["pe_class"], p["stage"]), "",
          "- 筹码结构·股东户数: %s（机构持仓=本地无数据人工项）" % p["holder_num"],
          "> 派生参数: 市值 %.1f-%.1f 亿 | 涨停基因>=%d 次 | 换手>=5.0%% | PE底色同类(展示不过滤)" % (
              p["circ_mv_yi"] * 0.7, p["circ_mv_yi"] * 1.3, max(10, round(p["lu12"] * 0.6))), ""]
    md.append("## 初筛池（%d 只, 按12月涨停基因排序）" % len(rows))
    md.append("| 代码 | 名称 | 板块 | 市值亿 | 12月涨停 | 12月LHB | 换手% | PE底色 | 阶段 |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    for r in rows[:20]:
        md.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["code"], r["name"], r["board"], r["cap_yi"], r["lu12"], r["lhb12"],
            r["tr_f"], r["pe_class"], r["stage"]))
    if kws:
        md.append("")
        md.append("> 交集关键词: %s（概念池交集）" % kws)
    md += ["", "## 边界（如实）",
           "- 词面级硬指标初筛; 筹码结构(股东户数/机构持仓)=本地无数据人工项; 驱动根源同源终判=会话层;",
           "- 阶段枚举=词面级启发式; 候选=观察对象非买入建议; 判读权主人。"]
    open(os.path.join(OUT_REPORT, "same_root_screen_%s.md" % d8), "w", encoding="utf-8").write("\n".join(md) + "\n")


def write_outputs(d8, results):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc = {"date": d8, "generated_at": now,
           "note": "词面级筛选非业务纯度终判; 位置比纯度更优先(数字认证反例); 零交易权观测层; "
                   "候选=观察对象非买入建议, 操作面由 R 系闸门执行",
           "roots": results}
    json.dump(doc, open(os.path.join(OUT_DATA, "same_root_screen_%s.json" % d8), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(doc, open(os.path.join(OUT_DATA, "same_root_screen_latest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    md = ["# 同根源候选筛选 %s（零交易权·词面级）" % d8, ""]
    for rt in results:
        md.append("## 根源: %s（关键词: %s | 窗口新闻 %d 条）" % (rt["root"], ",".join(rt["kws"][:6]), rt["news_n"]))
        md.append("| 代码 | 名称 | 板块 | 市值亿 | 5日% | 5日板 | 位置 | 证据 | LHB先手 |")
        md.append("|---|---|---|---|---|---|---|---|---|")
        for r in rt["candidates"][:15]:
            lhb_s = "; ".join("%s %s万" % (d, ("+" if v >= 0 else "") + str(int(v))) for d, v in r["lhb"]) or "-"
            md.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r["code"], r["name"], r["board"], r["cap_yi"] or "-", r["ret5"], r["boards5"],
                r["position"], (r["evidence"] or "-")[:38], lhb_s))
        low = [r for r in rt["candidates"] if r["position"] in ("未启动", "中段")
               and "域外" not in r["board"]]
        md.append("")
        md.append("**低位可看候选（未启动/中段 · 域内 · 词面级初筛待业务确认）**：")
        if low:
            for r in low[:10]:
                cap_tag = "【大市值弹性存疑】" if (r["cap_yi"] or 0) > 200 else ""
                md.append("- %s %s（%s 亿）%s5日%s%% 位置=%s | %s" % (
                    r["code"], r["name"], r["cap_yi"] or "?", cap_tag, r["ret5"], r["position"],
                    (r["evidence"] or "-")[:36]))
        else:
            md.append("- 无——稀缺纯度池已被充分定价（一网打尽型行情特征, 兑现段信号）")
        counter = [r for r in rt["candidates"] if r["position"] == "未启动"
                   and (r["evidence"] or "").startswith("概念")
                   and not r.get("lhb")]
        md.append("")
        md.append("**反例组（同池未走出行情者——共性反证材料, 如实）**：")
        if counter:
            md.append("; ".join("%s %s" % (r["code"], r["name"]) for r in counter[:8])
                      + " —— 仅概念标签零新闻零资金, 反证'标签≠同类'")
        else:
            md.append("- 无（本窗口无未启动且零证据者）")
        md.append("")
    md.append("> 边界: 词面级筛选非业务纯度终判; 大市值(>200亿)=弹性不足; 位置比纯度更优先; 判读权主人。")
    open(os.path.join(OUT_REPORT, "same_root_screen_%s.md" % d8), "w", encoding="utf-8").write("\n".join(md) + "\n")


def auto_roots(d8):
    """自动取根: 最新题材归因产物中 theme_source != 行业词 的链 -> {name: 新闻侧标签/共享概念}。"""
    if not os.path.exists(LATEST_ART):
        return []
    art = json.load(open(LATEST_ART, encoding="utf-8"))
    if art.get("meta", {}).get("date") != d8:
        return []
    roots, seen = [], set()
    for ch in art.get("chains", []):
        if ch.get("theme_source", "").startswith("行业词"):
            continue
        kws = [ch["chain_name"]] + (ch.get("news_labels_top") or [])[:2] + (ch.get("shared_concepts") or [])[:2]
        dedup = []
        for k in kws:
            if k and len(k) >= 2 and k not in dedup:
                dedup.append(k)
        kws = dedup
        name = ch["chain_name"]
        if name in seen:
            continue
        seen.add(name)
        roots.append({"name": name, "kws": kws})
    return roots[:8]


def history_mode(code, d8):
    """双轨·纵向机器层: 近24个月波段全景+每波涨幅/板数/LHB/新闻对齐(档案窗口内)。
    词面级机器层, 根源定性归会话层。输出 data/same_root_history_<code>.json
    + reports/same_root_history_<code>.md。"""
    name = get_name(code) or code
    rows = qfq_path([code], days=760).get(code, [])
    if len(rows) < 30:
        print("[history][ERROR] %s 行情数据不足" % code)
        return 2
    closes = [(r[0], r[1]) for r in rows if r[1]]
    chg_by_date = {r[0]: (r[2] if r[2] is not None else 0) for r in rows}
    thr = 19.8 if code.startswith(("30", "68")) else 9.8
    n = len(closes)
    wave_days = [j for j in range(5, n) if closes[j][1] / closes[j - 5][1] - 1 >= 0.25]
    waves = []
    for j in wave_days:
        if waves and j - waves[-1]["end"] <= 5:
            waves[-1]["end"] = j
        else:
            waves.append({"start": max(0, j - 5), "end": j})
    out_waves = []
    for w in waves:
        s, e = w["start"], w["end"]
        d_s, d_e = closes[s][0], closes[e][0]
        base_close = closes[s - 1][1] if s > 0 else closes[s][1]
        ret = round((closes[e][1] / base_close - 1) * 100, 1)
        boards = sum(1 for j in range(s, e + 1)
                     if chg_by_date.get(closes[j][0], 0) >= thr)
        out_waves.append({"start": d_s, "end": d_e, "ret_pct": ret, "boards": boards})
    lhb_events = []
    try:
        con = sqlite3.connect(FUND_DB, uri=True)
        for day, net in con.execute("SELECT 上榜日, 龙虎榜净买额 FROM longhubang_daily "
                                    "WHERE 代码=? AND 上榜日>=? ORDER BY 上榜日",
                                    (code, (datetime.date.today() - datetime.timedelta(days=760)
                                            ).strftime("%Y-%m-%d"))):
            lhb_events.append({"date": day, "net_wan": round((net or 0) / 1e4, 0)})
        con.close()
    except Exception:
        pass
    news_align = []
    try:
        p = os.path.join(ROOT, "data", "cls_news_archive.jsonl")
        for w in out_waves:
            if w["end"] < "2026-10-11":
                continue
            hits = []
            with open(p, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    dt = (r.get("dt") or "")[:10]
                    if w["start"] <= dt <= w["end"]:
                        text = (r.get("title") or "") + (r.get("brief") or "")
                        if name in text or name.replace(" ", "") in text:
                            hits.append((r.get("dt"), (r.get("title") or "")[:36]))
            w["news_hits"] = len(hits)
            w["news_sample"] = hits[:2]
            news_align.append(w)
    except Exception:
        pass
    doc = {"code": code, "name": name, "asof": d8, "waves": out_waves,
           "lhb_events": lhb_events, "note": "词面级机器层; 档案 10-11 前波段新闻不可考(如实); 根源定性=会话层"}
    json.dump(doc, open(os.path.join(OUT_DATA, "same_root_history_%s.json" % code),
                        "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    md = ["# 纵向回溯 %s(%s)（近24个月波段全景·零交易权·词面级）" % (name, code), "",
          "| 波段 | 涨幅 | 板数 | 新闻对齐(档案内) |", "|---|---|---|---|"]
    for w in out_waves:
        nh = ("命中%d条: " % w.get("news_hits", 0) + ";".join(t for _, t in w.get("news_sample") or [])) if "news_hits" in w else "档案外(不可考)"
        md.append("| %s → %s | %s%% | %s | %s |" % (w["start"], w["end"], w["ret_pct"], w["boards"], nh))
    md += ["", "## LHB 时序（近24个月 %d 次）" % len(lhb_events),
           " ".join("%s(%s万)" % (e["date"], ("+" if e["net_wan"] >= 0 else "") + str(int(e["net_wan"])))
                    for e in lhb_events) or "无", "",
           "## 边界（如实）", "- 5日累计≥25% 判波段; 词面级机器层, 波段根源定性=会话层按本模板执行;",
           "- 新闻对齐仅覆盖档案窗口(2026-10-11 起), 更早波段如实标不可考。"]
    open(os.path.join(OUT_REPORT, "same_root_history_%s.md" % code), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("[history][OK] %s(%s) %d 个波段 %d 次 LHB -> same_root_history_%s.md" % (
        name, code, len(out_waves), len(lhb_events), code))
    return 0


POOL = os.path.join(OUT_DATA, "same_root_pool.json")


def update_pool(d8, results):
    """动态跟踪池(双轨步骤5): 低位候选跨日流转。入池=未启动/中段×域内; 7 日不见=移出(aged);
    连续≥2 日在池=【复现】标。池文件 data/same_root_pool.json。零交易权。"""
    try:
        pool = json.load(open(POOL, encoding="utf-8")) if os.path.exists(POOL) else {}
    except Exception:
        pool = {}
    today = datetime.datetime.strptime(d8, "%Y%m%d").date()
    seen = {}
    for rt in results:
        low = [r for r in rt["candidates"] if r["position"] in ("未启动", "中段")
               and "域外" not in r["board"]]
        for r in low[:10]:  # 上界: 每根源入池≤10只(与md展示口径一致, 防池面无界膨胀)
            seen[r["code"]] = {"name": r["name"], "root": rt["root"],
                               "stage": r["position"], "cap_yi": r["cap_yi"]}
    aged = []
    for code, e in list(pool.items()):
        last = e.get("last_seen")
        try:
            gap = (today - datetime.datetime.strptime(last, "%Y%m%d").date()).days
        except Exception:
            gap = 99
        if gap > 7:
            aged.append(code)
            del pool[code]
    for code, e in seen.items():
        if code in pool:
            pool[code]["days"] += 1
            pool[code]["stage"] = e["stage"]
            pool[code]["root"] = e["root"]
            if pool[code]["days"] >= 2 and not pool[code].get("recurred"):
                pool[code]["recurred"] = True
        else:
            pool[code] = {"name": e["name"], "root": e["root"], "first_seen": d8,
                          "last_seen": d8, "days": 1, "stage": e["stage"],
                          "cap_yi": e["cap_yi"], "recurred": False}
    for code, e in pool.items():
        e["last_seen"] = d8
    json.dump(pool, open(POOL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    active = [(c, e) for c, e in pool.items() if e.get("recurred")]
    print("[pool][OK] 池%d只(移出%d) 复现%d只: %s" % (
        len(pool), len(aged), len(active),
        ", ".join("%s %s[%s日]" % (c, e["name"], e["days"]) for c, e in active[:6]) or "无"))
    return 0


def main():
    ap = argparse.ArgumentParser(description="同根源标的横向筛选器（零交易权）")
    ap.add_argument("--date", default=None, help="YYYYMMDD 缺省=最新")
    ap.add_argument("--kws", default=None, help="逗号分隔根源关键词(缺省=自动取最新归因产物链标签)")
    ap.add_argument("--root-name", default=None, help="根源名(配合 --kws)")
    ap.add_argument("--base", default=None, help="基准股 6 位码(基准画像模式, 三层收敛第一层)")
    ap.add_argument("--history", default=None, help="个股纵向回溯: 6位码(双轨·纵向机器层)")
    a = ap.parse_args()
    d8 = resolve_date(a.date)
    if not d8 or len(d8) != 8:
        print("[screen][ERROR] 交易日不可得")
        return 2
    if a.history:
        rc = history_mode(a.history.zfill(6), d8)
        return rc
    if a.base:
        code = a.base.zfill(6)
        p, rows = base_mode(code, d8, a.kws.split(",") if a.kws else None)
        write_base_outputs(d8, p, rows, a.kws)
        print("[screen][OK] 基准 %s(%s) 画像: %s亿/%d板12月/%s | 初筛池 %d 只 -> same_root_screen_%s.md" % (
            p["name"], code, p["circ_mv_yi"], p["lu12"], p["pe_class"], len(rows), d8))
        return 0
    if a.kws:
        roots = [{"name": a.root_name or a.kws, "kws": a.kws.split(",")}]
    else:
        roots = auto_roots(d8)
    if not roots:
        print("[screen][OK] %s 无自动根(--kws 可手动指定)" % d8)
        return 0
    results = screen_roots(roots, d8)
    write_outputs(d8, results)
    update_pool(d8, results)
    total = sum(len(r["candidates"]) for r in results)
    print("[screen][OK] %s 根源%d个 候选%d只 -> same_root_screen_%s.md" % (
        d8, len(results), total, d8))
    return 0


if __name__ == "__main__":
    sys.exit(main())
