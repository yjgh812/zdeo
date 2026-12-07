#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盘前财经早报（2026-08-21 建，屠龙系统新增功能①）

工作日 08:30 生成，聚合各类股市消息：
  1. 财联社重点电报（A/B级，昨日 15:00 起）—— cls_api 直连（签名已破解）
  2. 隔夜美股映射信号 —— reports/us_overnight_signal_{date}.json（07:30 已生成）
  3. 昨日复盘要点 —— reports/daily_review_{last}.json 优先，DAILY_REVIEW_{last}.md 兜底
  4. 最近宏观闸门状态 —— reports/macro_regime_log.txt 末条

设计：
  - 脚本只做"可直连/可读本地"的部分，输出草稿到 morning_brief_{date}_draft.md
  - 「今日财经日历」「实时快讯」两段留模板，由 cron 中知微调 MCP（jin10 日历/东财快讯/
    华尔街见闻）补全后定稿为 morning_brief_{date}.md（draft 方案避免重复运行覆盖定稿）
  - 产出 JSON 供 cron 汇报（--json）
  - 2026-08-22 起: 数据源默认小石晨报+快讯(xiaoshi_news_bridge), CLS 兜底; --source cls 可切回

用法：
    python tulong_morning_brief.py                 # 今日(默认小石晨报+快讯)
    python tulong_morning_brief.py --source cls    # 数据源改为财联社
    python tulong_morning_brief.py --date 20260821 # 指定日期
    python tulong_morning_brief.py --json          # JSON 输出
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta

sys.path.insert(0, r"D:/zcodesj")

REPORT_DIR = r"D:\zcodesj\reports"
QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def last_trade_date() -> str:
    """qfq 库最近交易日（YYYYMMDD）。"""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{QFQ_DB}?mode=ro", uri=True, timeout=20)
        d = con.execute("SELECT MAX(date) FROM stock_daily_meta_qfq").fetchone()[0]
        con.close()
        return str(d)
    except Exception:
        # 2026-08-24 P2修复: qfq 不可用时回退 _today() 会把周一早报的新闻窗收窄到当日,
        # 丢掉上周五全天电报；返回昨日并打印原因（宁可多取一天，不静默丢数据）
        print('[warn] last_trade_date: qfq 库不可用，回退昨日', file=sys.stderr)
        from datetime import timedelta
        return (datetime.now() - timedelta(days=1)).strftime('%Y%m%d')


def fetch_cls_important(since_ts: int, max_batches: int = 4) -> list[dict]:
    """拉取财联社 A/B 级重点电报（ctime >= since_ts），翻页直到越过边界或达上限。"""
    from cls_api import get_telegraph  # 顶层 import 会拉 requests，局部加载更稳
    out: list[dict] = []
    last_time = None
    for _ in range(max_batches):
        try:
            items = get_telegraph(rn=50, last_time=last_time, only_important=True)
        except Exception as e:
            # 2026-08-24 P2修复: 静默 break → 打印原因（区分"没新闻"与"接口挂"）
            print(f"[warn] 财联社拉取中断(已取{len(out)}条): {type(e).__name__}: {e}", file=sys.stderr)
            break
        if not items:
            break
        out.extend(items)
        oldest = min(int(i.get("ctime") or 0) for i in items)
        if oldest < since_ts:
            break
        last_time = oldest
    # 过滤边界 + 去重(按 ctime+title)
    seen = set()
    filtered = []
    for i in out:
        ct = int(i.get("ctime") or 0)
        if ct < since_ts:
            continue
        key = (ct, (i.get("title") or "")[:40])
        if key in seen:
            continue
        seen.add(key)
        filtered.append(i)
    filtered.sort(key=lambda i: i.get("ctime") or 0, reverse=True)
    return filtered


def fetch_xiaoshi_brief(since_ts: int) -> tuple[dict, list]:
    """拉取小石晨报 + 快讯(ctime>=since_ts)。失败返回({}, [])。"""
    sys.path.insert(0, r"D:\zcodesj\xiaoshi")
    try:
        from xiaoshi_news_bridge import fetch_briefing, fetch_flash_since
    except Exception:
        return {}, []
    try:
        brief = fetch_briefing("morning")
        items = fetch_flash_since(since_ts, limit=100)
    except Exception as e:
        # 2026-08-24 P2修复: 打印降级原因（json 的 count=0 才能区分"无内容"与"接口失败"）
        print(f"[warn] 小石源失败回退CLS: {type(e).__name__}: {e}", file=sys.stderr)
        return {}, []
    return brief, items


def fmt_xiaoshi(items: list[dict], limit: int = 25) -> str:
    """小石快讯归一化条目 -> 文本(标题/来源/时间/urgency/score)。"""
    lines = []
    for i in items[:limit]:
        ts = i.get("ctime") or 0
        t = datetime.fromtimestamp(ts).strftime("%H:%M") if ts else "--:--"
        tag = f"[{i['urgency']}]" if i.get("urgency") else ""
        sc = f"score={i.get('score'):.0f}" if isinstance(i.get("score"), (int, float)) else ""
        src = i.get("source") or ""
        lines.append(f"{t} | {src} {tag} {sc} | {i['title']}")
    return "\n".join(lines)


def fmt_cls(items: list[dict], limit: int = 25) -> str:
    from cls_api import format_telegraph
    return format_telegraph(items[:limit], with_content=True)


def read_us_signal(date_str: str) -> dict:
    p = os.path.join(REPORT_DIR, f"us_overnight_signal_{date_str}.json")
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def us_signal_md(sig: dict) -> str:
    if not sig:
        return "- 未生成（07:30 美股映射未跑或失败）"
    lines = []
    sectors = sig.get("sectors", {})
    if not sectors:
        return f"- 信号文件存在但无板块数据（{sig.get('note', '')}）"
    for name, s in sectors.items():
        st = s.get("strength", "NO_DATA")
        icon = {"STRONG_UP": "🔴强多", "UP": "🟠偏多", "FLAT": "⚪中性", "DOWN": "🟢偏空",
                "STRONG_DOWN": "🔵强空", "NO_DATA": "⚫无数据"}.get(st, st)
        pct = s.get("signal_pct")
        pct_s = f"{pct:+.1f}%" if isinstance(pct, (int, float)) else "--"
        n = s.get("stock_count", 0)
        lines.append(f"- {name}：{icon}（信号 {pct_s}，{n} 只样本）")
    return "\n".join(lines)


def read_yesterday_review(last_date: str) -> dict:
    """昨日复盘要点：daily_review_{last}.json 优先，md 兜底。"""
    jp = os.path.join(REPORT_DIR, f"daily_review_{last_date}.json")
    if os.path.exists(jp):
        try:
            with open(jp, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("market_env"):
                return d
        except Exception:
            pass
    mp = os.path.join(REPORT_DIR, f"DAILY_REVIEW_{last_date}.md")
    if os.path.exists(mp):
        try:
            with open(mp, encoding="utf-8") as f:
                text = f.read()
            heads = [ln.strip() for ln in text.splitlines() if ln.startswith("#")]
            return {"market_env": "（md 版复盘，详见报告）", "main_sectors": heads[:10], "risk_warnings": []}
        except Exception:
            pass
    return {}


def read_macro_regime() -> dict:
    p = os.path.join(REPORT_DIR, "macro_regime_log.txt")
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        if not lines:
            return {}
        last = lines[-1]
        m = re.match(r"\[([^\]]+)\]\s*REGIME=(\S+)\s*SCORE=(\S+)\s*仓位=(\S+)\s*风格=(.*)", last)
        if m:
            return {"time": m.group(1), "regime": m.group(2), "score": m.group(3),
                    "position": m.group(4), "style": m.group(5).strip()}
        return {"raw": last}
    except Exception:
        return {}


def build_md(date_str: str, last: str, cls_items: list, sig: dict, rev: dict, macro: dict,
             source: str = "cls", xiaoshi_brief: dict = None, xiaoshi_items: list = None) -> str:
    wd = {"Monday": "周一", "Tuesday": "周二", "Wednesday": "周三", "Thursday": "周四",
          "Friday": "周五", "Saturday": "周六", "Sunday": "周日"}.get(
              datetime.strptime(date_str, "%Y%m%d").strftime("%A"), "")
    L = []
    L.append(f"# 📰 屠龙财经早报 · {date_str[:4]}-{date_str[4:6]}-{date_str[6:]}（{wd}）")
    L.append("")
    L.append(f"> 生成 {datetime.now().strftime('%Y-%m-%d %H:%M')} ｜ 最近交易日 {last[:4]}-{last[4:6]}-{last[6:]} ｜ "
             f"本稿为草稿，待知微补全日历/快讯后定稿")
    L.append("")

    # 1 隔夜外盘 & 美股映射
    L.append("## 🌙 隔夜外盘与美股映射")
    L.append("")
    L.append(us_signal_md(sig))
    L.append("")

    if source == "xiaoshi":
        # 小石晨报摘要
        L.append("## 📰 小石晨报摘要")
        L.append("")
        if xiaoshi_brief and (xiaoshi_brief.get("title") or xiaoshi_brief.get("content")):
            L.append(f"**{xiaoshi_brief.get('title', '')}**")
            L.append("")
            L.append("```")
            L.append((xiaoshi_brief.get("content") or "")[:1500])
            L.append("```")
        else:
            L.append("- 小石晨报未拉到（接口失败或非交易时段）")
        L.append("")

        # 小石快讯
        L.append(f"## ⚡ 小石快讯（昨日 15:00 后 {len(xiaoshi_items or [])} 条）")
        L.append("")
        if xiaoshi_items:
            L.append("```")
            L.append(fmt_xiaoshi(xiaoshi_items[:25]))
            L.append("```")
        else:
            L.append("- 未拉到（接口失败或非交易时段）")
        L.append("")
    else:
        # 2 财联社重点电报
        L.append(f"## 📰 财联社重点电报（昨日 15:00 后 A/B 级 {len(cls_items)} 条）")
        L.append("")
        if cls_items:
            L.append("```")
            # 2026-08-24 P1修复: format_telegraph 此前未导入（仅 fmt_cls 内局部 import），
            # 小石失败回退财联社路径必然 NameError → 早报草稿不落盘。改走 fmt_cls。
            L.append(fmt_cls(cls_items[:25]))
            L.append("```")
        else:
            L.append("- 未拉到（接口失败或非交易时段）")
        L.append("")

    # 3 昨日复盘要点
    L.append("## 📋 昨日复盘要点")
    L.append("")
    if not rev:
        L.append("- 未读取到昨日复盘（DAILY_REVIEW/daily_review 缺失）")
    else:
        L.append(f"- 市场环境：{rev.get('market_env', '（无）')}")
        ms = rev.get("main_sectors") or []
        if ms:
            L.append("- 主线方向：")
            for s in ms[:6]:
                L.append(f"  - {s}")
        rw = rev.get("risk_warnings") or []
        if rw:
            L.append("- 风险警告：")
            for s in rw[:6]:
                L.append(f"  - {s}")
    L.append("")

    # 4 宏观环境
    L.append("## 🧭 宏观环境")
    L.append("")
    if not macro:
        L.append("- 未读取到宏观闸门记录")
    elif "raw" in macro:
        L.append(f"- {macro['raw']}")
    else:
        L.append(f"- REGIME={macro.get('regime')} ｜ SCORE={macro.get('score')} ｜ "
                 f"仓位建议={macro.get('position')} ｜ 风格={macro.get('style')} ｜ 记录时间 {macro.get('time')}")
    L.append("")

    # 5-6 预留段（知微补全）
    L.append("## 📅 今日财经日历（待知微 MCP 补全）")
    L.append("- [ ] 经济数据/会议/解禁（jin10 日历或百度财经日历）")
    L.append("")
    L.append("## ⚡ 实时快讯（待知微 MCP 补全）")
    L.append("- [ ] 金十快讯/东财7x24/华尔街见闻摘选")
    L.append("")

    # 7 风险提示（铁律）
    L.append("## ⚠️ 风险提示")
    L.append("- 本报告为信息聚合，非交易指令；任何买入须过 pre_trade_check_v2 全闸门。")
    L.append("- 隔夜美股映射板块仅参考，A 股开盘后以实际走势为准。")
    L.append("")
    return "\n".join(L)


def watchlist_line() -> str:
    """科技观察名单行（2026-12-06 接入）：读 data/tech_watchlist_status_latest.json。

    计算唯一 owner = watchlist_tech_monitor.py（夜链 4i 步）；本行只做展示，失败 → N/A 不阻断。
    """
    p = r"D:\zcodesj\data\tech_watchlist_status_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        sig = s.get("signals_detail") or []
        news = s.get("new_signals") or []
        head = "🟢 有突破信号" if sig else "⚪ 无新信号"
        sigtxt = ""
        if sig:
            sigtxt = " ｜ ★信号：" + "、".join(
                "%s(%s)@%s" % (x.get("name", ""), x.get("code", ""), x.get("date", ""))
                for x in sig)
        nf = s.get("newly_failed") or []
        failtxt = " ｜ ✗新增失效：" + "、".join(x.get("name", "") for x in nf[:5]) if nf else ""
        return (f"🔭 观察名单：{head} ｜ 观察 {s.get('n_watch')} ｜ 失效 {s.get('n_failed')}"
                f" ｜ 信号 {s.get('n_signal')}{sigtxt}{failtxt} ｜ 数据日 {s.get('price_date')}")
    except Exception as e:
        return f"⚪ 观察名单：N/A({type(e).__name__}) ｜ 夜链产出后自动出现"


def holdings_line() -> str:
    """持仓阶段体检行（2026-12-06 接入）：读 data/holdings_stage_status_latest.json。

    计算唯一 owner = holdings_stage_monitor.py（夜链 4h 步，westock MCP 持仓 + qfq）；
    本行只做展示，文件缺失/解析失败 → N/A 不阻断。零交易权。
    """
    p = r"D:\zcodesj\data\holdings_stage_status_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        newn = len(s.get("newly_entered_pattern") or [])
        news = ""
        if newn:
            names = "、".join(x.get("name", "") for x in (s.get("newly_entered_pattern") or [])[:5])
            news = f" ｜ ⚠️新增进剧本 {newn} 只（{names}）"
        return (f"📊 持仓体检：{s.get('n_holdings')} 只 ｜ 顶部剧本 "
                f"{s.get('n_pattern')} 只 ｜ ≥30%回撤 {s.get('n_deep30')} 只 ｜ "
                f"MA150上方 {s.get('pct_above_ma150')}%（全市场 12.2%） ｜ "
                f"回撤中位 {s.get('median_drawdown')}% ｜ 仓位 {s.get('position_ratio')}% ｜ "
                f"浮盈 {s.get('total_profit_rate')}%{news} ｜ 数据日 {s.get('price_date')}")
    except Exception as e:
        return f"⚪ 持仓体检：N/A({type(e).__name__}) ｜ 23:30 链产出后自动出现"


def holdings_volscale_line() -> str:
    """持仓量能标尺行（2026-12-08 接入）：读 data/holdings_volume_scale_latest.json。

    计算唯一 owner = holdings_volume_scale.py（夜链 4h2 步）；本行只展示，失败 → N/A 不阻断。
    旗标口径（W9/W10 实证）：🔵扳机=量分位85-95%显著放量带；⚠️天量>95%=见顶风险；🔇缩量<30%。
    零交易权。
    """
    p = r"D:\zcodesj\data\holdings_volume_scale_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        rows = s.get("rows") or []
        if not rows:
            return "⚪ 持仓量能标尺：空 ｜ 夜链 4h2 产出后自动出现"
        from collections import Counter
        stc = Counter(r.get("阶段", "?") for r in rows)
        st_txt = "/".join("%s%d" % (k, v) for k, v in stc.most_common())
        trig = [r for r in rows if "扳机" in str(r.get("旗标", ""))]
        sky = [r for r in rows if "天量" in str(r.get("旗标", ""))]
        quiet = [r for r in rows if "缩量" in str(r.get("旗标", ""))]
        parts = [f"📊 持仓量能标尺：{len(rows)} 只 ｜ 🔵扳机 {len(trig)} ｜ ⚠️天量 {len(sky)} ｜ 🔇缩量 {len(quiet)}"]
        parts.append("阶段:" + st_txt)
        if trig:
            parts.append("🔵 " + "、".join(r.get("name", "") for r in trig[:6]) + ("…" if len(trig) > 6 else ""))
        if sky:
            parts.append("⚠️ " + "、".join(r.get("name", "") for r in sky[:5]))
        parts.append(f"数据日 {s.get('updated', '')[:10]}")
        return " ｜ ".join(parts)
    except Exception as e:
        return f"⚪ 持仓量能标尺：N/A({type(e).__name__}) ｜ 夜链 4h2 产出后自动出现"


def conch_gate_line() -> str:
    """海螺双闸状态行（2026-12-06 接入）：读 data/conch_gate_status_latest.json。

    计算唯一 owner = industry_price_brief.py（23:30 链第 4g 步产出状态 JSON）；
    本行只做展示接线，文件缺失/解析失败 → N/A 不阻断晨报。零交易权。
    """
    p = r"D:\zcodesj\data\conch_gate_status_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        if s.get("both_gates_open"):
            head, icon = "双闸全开（海螺式环境成立）", "🟢"
        else:
            head, icon = "未全开（继续等待）", "🔴"
        trigs = "、".join(s.get("triggered") or []) or "无"
        return (f"{icon} 海螺双闸：{head} ｜ 宽度 {s.get('breadth')}%"
                f"（阈值≥{s.get('breadth_threshold'):.0f}%，{'已过' if s.get('breadth_gate') else '未过'}）"
                f" ｜ 产品拐点 {s.get('valid_pairs_triggered')}/{s.get('valid_pairs_total')}（{trigs}）"
                f" ｜ 数据日 {s.get('price_date')} ｜ 更新 {s.get('updated')}")
    except Exception as e:
        return f"⚪ 海螺双闸：N/A({type(e).__name__}: {e}) ｜ 首次生成前属正常（23:30 链产出后自动出现）"


def candidate_line() -> str:
    """候选榜单一行（2026-12-06 接入）：读 data/candidate_rank_latest.json。

    计算唯一 owner = candidate_rank_daily.py（夜链 4k 步）；本行只做展示，失败 → N/A 不阻断。
    榜单≠买入信号：介入=宽度≥40%环境窗口内由主人裁决（五步管线第④步）。
    """
    p = r"D:\zcodesj\data\candidate_rank_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        top = s.get("top20") or []
        if not top:
            return f"⚪ 候选榜单：空池（{s.get('note','')}） ｜ 数据日 {s.get('price_date')}"
        head = "、".join("%s(%s)" % (x.get("name", ""), x.get("code", "")) for x in top[:5])
        nfc = s.get("n_forecast_mark") or 0
        # 前向结算摘要（如已满窗口的 cohort 存在）
        stxt = ""
        try:
            with open(r"D:\zcodesj\data\candidate_rank_settle_latest.json", encoding="utf-8") as f2:
                st = json.load(f2)
            done = st.get("settle") or []
            if done:
                last60 = [x for x in done if x.get("horizon") == "r60"]
                if last60:
                    z = last60[-1]
                    stxt = " ｜ 前向已结算 %d 项(最近 %s: 超额%+.1fpp 胜率%.0f%%)" % (
                        len(done), z.get("date"), z.get("med_ex", 0), (z.get("win") or 0) * 100)
        except Exception:
            pass
        return (f"📋 候选榜单：池{s.get('n_pool')}→排序域{s.get('n_universe')}，Top20"
                f"（预增标记{nfc}）{stxt} ｜ 前五：{head} ｜ 数据日 {s.get('price_date')}")
    except Exception as e:
        return f"⚪ 候选榜单：N/A({type(e).__name__}) ｜ 夜链 4k 产出后自动出现"


def conch_v21_line() -> str:
    """海螺双法 V2.1 三区一行（2026-12-07 接入）：读 data/conch_v21_annotated_latest.json。

    计算唯一 owner = conch_v21_daily.py（夜链 4n 步）；本行只展示，失败 → N/A 不阻断。
    A底部突破=长期承压+刚离底(深底豁免假上穿)；A2箱体单列(破箱顶已判死)；B底部埋伏全池。
    阶段标注工具非买入依据；介入=宽度≥40%环境闸+主人裁决。
    """
    p = r"D:\zcodesj\data\conch_v21_annotated_latest.json"
    try:
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        A = s.get("A底部突破") or []
        BX = s.get("A2箱体突破") or []
        B = s.get("B底部埋伏全池") or []
        if not A and not BX and not B:
            return f"⚪ 海螺V2.1：三区分区全空 ｜ 数据日 {s.get('price_date')}"

        def _nm(x):
            hot = "🔥" if "★热点行业" in str(x.get("热点", "")) or "★短期强势" in str(x.get("热点", "")) else ""
            fx = "⚠%d" % x.get("前90日假上穿", 0) if x.get("前90日假上穿", 0) >= 3 else ""
            return "%s%s%s" % (x.get("name", ""), hot, fx)
        ahead = "、".join(_nm(x) for x in A[:7])
        more = "…" if len(A) > 7 else ""
        nfail = s.get("校验_A底部V21失败数", "?")
        nfcA = sum(1 for x in A if x.get("业绩预告"))
        nfcB = sum(1 for x in B if x.get("业绩预告"))
        return (f"🔵 海螺双法V2.2：底部突破 {len(A)} 只(业绩预告{nfcA})（{ahead}{more}）｜ 箱体 {len(BX)} 只(已判死仅列示)"
                f" ｜ 底部埋伏全池 {len(B)} 只(业绩预告{nfcB}) ｜ 校验失败{nfail} ｜ 数据日 {s.get('price_date')}"
                f" ｜ V2.2加距20日高≥-2%门槛 ｜ 阶段标注非买入,介入=宽度≥40%+主人裁决")
    except Exception as e:
        return f"⚪ 海螺V2.1：N/A({type(e).__name__}) ｜ 夜链 4n 产出后自动出现"


def six_stage_line() -> str:
    """六阶段量能一行（2026-12-08 接入，主人六阶段令呈现层）：读 data/six_stage_snapshot_ledger.jsonl 末行。

    计算唯一 owner = analysis/six_stage_daily_snapshot.py（22:35 归因链尾步）；本行只展示，失败 → N/A 不阻断。
    判据真源 = data/six_stage_contract_draft_20261208.md（v1.2 已冻结）；标签=定位标注证据非入场信号
    （预注册两面裁决：切入追买全负边际=别追进；切入后死扛劣于退出=别死扛）。零交易权。
    """
    p = r"D:\zcodesj\data\six_stage_snapshot_ledger.jsonl"
    try:
        last = None
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    last = line
        if not last:
            return "⚪ 六阶段：N/A(台账空) ｜ 22:35 归因链产出后自动出现"
        s = json.loads(last)
        m = s.get("market") or {}
        mkt = "、".join(f"{k}{v}" for k, v in m.items() if k != "暂无阶段" and v)
        h = s.get("holdings") or {}
        hold = "、".join(f"{k}{v}" for k, v in h.items() if v)
        warn_h = s.get("holdings_warn")
        warn_w = s.get("watchlist_warn")
        warn = ""
        if warn_h is not None:
            warn = f" ｜ 前置预警 持仓{warn_h}"
            if warn_w is not None:
                warn += f"/自选{warn_w}"
        return ("🟣 六阶段量能：全市场 " + (mkt or "N/A") + " ｜ 持仓 " + (hold or "N/A") + warn
                + f" ｜ 数据日 {s.get('date')}"
                + " ｜ 标签=定位证据非追进信号(别追进+别死扛) ｜ 预警只提示,卖出须理由+问主人")
    except Exception as e:
        return f"⚪ 六阶段：N/A({type(e).__name__}) ｜ 22:35 归因链产出后自动出现"


def position_gate_line() -> str:
    """晨报顶部 A1 组合仓位闸门状态行(20261021 开工令: 仓位闸门状态 开启/关闭)。

    阈值唯一真源 = trade_executor._POSITION_GATE_THRESHOLD(该模块有 __main__ 守卫, import 无副作用);
    westock 取数失败 → N/A 不阻断晨报。本行纯呈现, A1 执行面在 trade_executor.do_buy 内 fail-closed。
    """
    try:
        # 2026-12-06 修复: westock_client.py 在 D:\workbuddyspace（不在 zcodesj）,
        # 此前 sys.path 只加了 zcodesj → 本行自 20261021 上线起每天 N/A。
        import sys as _sys
        _sys.path.insert(0, r"D:\workbuddyspace")
        from westock_client import WeStockClient
        import trade_executor as te
        ws = WeStockClient()
        pf = (ws.portfolio().get("data") or {}).get("portfolio") or {}
        ta = float(pf.get("totalAssets") or 0)
        mv = float(pf.get("marketValue") or 0)
        ratio = (mv / ta) if ta > 0 else None
        thr = float(getattr(te, "_POSITION_GATE_THRESHOLD", 0) or 0)
        if ratio is None or thr <= 0:
            return "仓位闸门状态(A1)：N/A(仓位或阈值不可计算; 执行面仍 fail-closed)"
        state = "🟢 关闭(允许新增)" if ratio <= thr else "🔴 开启(仓位超标, 新增买入仅记录不执行)"
        return f"仓位闸门状态(A1)：{state} ｜ 当前仓位 {ratio:.1%} / 阈值 {thr:.0%}"
    except Exception as e:
        return f"仓位闸门状态(A1)：N/A({type(e).__name__}: {e})"


def main() -> int:
    ap = argparse.ArgumentParser(description="盘前财经早报生成器")
    ap.add_argument("--date", default=_today())
    ap.add_argument("--source", choices=["cls", "xiaoshi"], default="xiaoshi",
                    help="新闻数据源: xiaoshi=小石晨报+快讯(默认), cls=财联社")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    a = ap.parse_args()

    date_str = a.date
    last = last_trade_date()
    since = datetime.strptime(
        (datetime.strptime(last, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d"), "%Y%m%d")
    since_ts = int(since.replace(hour=15, minute=0, second=0).timestamp())
    cls_items = fetch_cls_important(since_ts)
    xiaoshi_brief, xiaoshi_items = {}, []
    if a.source == "xiaoshi":
        xiaoshi_brief, xiaoshi_items = fetch_xiaoshi_brief(since_ts)
        # 小石失败 -> CLS 兜底
        if not xiaoshi_brief and not xiaoshi_items:
            a.source = "cls"
    sig = read_us_signal(date_str)
    rev = read_yesterday_review(last)
    macro = read_macro_regime()

    if a.json:
        print(json.dumps({
            "date": date_str, "last_trade_date": last,
            "source": a.source,
            "cls_important_count": len(cls_items),
            "xiaoshi_brief_title": (xiaoshi_brief or {}).get("title"),
            "xiaoshi_flash_count": len(xiaoshi_items),
            "us_signal_sectors": list(sig.get("sectors", {}).keys()),
            "us_signal_strengths": {k: v.get("strength") for k, v in sig.get("sectors", {}).items()},
            "macro": macro,
            "review_found": bool(rev),
        }, ensure_ascii=False, indent=2))
        return 0

    md = build_md(date_str, last, cls_items, sig, rev, macro,
                  source=a.source, xiaoshi_brief=xiaoshi_brief, xiaoshi_items=xiaoshi_items)
    # 顶部状态行（纯呈现，取数失败 N/A 不阻断）：
    # 1=海螺双闸（4g）；2=持仓体检（4h）；3=持仓量能标尺（4h2,2026-12-08接入）；4=科技观察名单（4i）；
    # 5=候选榜单（4k）；6=海螺双法V2.1三区（4n,2026-12-07接入）；7=A1 仓位闸门（20261021 开工令原有）
    # 8=六阶段量能（2026-12-08接入,补记二十九/三十:22:35快照台账,标签=定位证据非追进信号）
    md = (conch_gate_line() + "\n" + holdings_line() + "\n" + holdings_volscale_line() + "\n"
          + watchlist_line() + "\n"
          + candidate_line() + "\n" + conch_v21_line() + "\n" + six_stage_line() + "\n" + position_gate_line() + "\n\n" + md)
    os.makedirs(REPORT_DIR, exist_ok=True)
    draft = os.path.join(REPORT_DIR, f"morning_brief_{date_str}_draft.md")
    with open(draft, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"✅ 早报草稿已生成：{draft}")
    src_desc = {"xiaoshi": f"小石晨报+快讯 {len(xiaoshi_items)}条", "cls": f"财联社重点 {len(cls_items)}条"}[a.source]
    print(f"   数据源 {a.source}（{src_desc}）｜ 美股映射板块 {len(sig.get('sectors', {}))} 个 ｜ "
          f"宏观 REGIME={macro.get('regime', 'N/A')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())