# -*- coding: utf-8 -*-
"""theme_catalyst_attribution_daily.py — 题材根源归因日更（题材标签→催化事件证据链, 零交易权）

背景（2026-12-05 主人令「各股归因停在了"题材"这个标签上，把催化事件当成了不可见的黑箱
（"缺新闻数据"），但没有去追问题材的根源：深度解决这个问题」）：
  上涨归因体系(SOP 362)的驱动分类把 core_driver 打到「题材/主线」类别即止，
  题材背后是哪条新闻/哪个事件不可见。三条题材数据腿现状（12-05 审计）：
    ①复盘口径(人工主题标注) 10-23 断更；②concept_map 11-06 上游永久下线；
    ③涨停池输入降级行业口径(akshare 池无涨停原因; tushare 无权限实测)。
  新闻档案在产但归因层未接入：cls_news_archive.jsonl(A/B电报, stock_list+subjects,
  10-11起 forward-only, 每小时归档) = 证据主源；news_pit 覆盖不足不采用。
定位：题材催化证据链 join 语义唯一 owner。涨停链×新闻窗口 join：
  个股级: 直接新闻催化(stock_list标签=强 / 票名词面提及=弱, 词面命中≠因果)
          / 链题材催化 / 未识别(如实)
  链级: 新闻侧题材标签(subjects聚合top3, 栏目停用词过滤) + 催化条目证据
  订单流驱动(引擎口径)并排呈现。链聚类复用 theme_roles_scanner.cluster(owner不复制)。
数据源(全部只读)：theme_roles_input_<D>.json(缺失时自取akshare池, 内存态)；
  cls_news_archive.jsonl；attribution.db engine_v2 行；qfq 交易日历。
输出：data/theme_catalyst_attribution_<D>.json + _latest.json；
  reports/theme_catalyst_attribution_<D>.md (发生了什么→证据→口径声明)
退出码: 0 正常(含诚实零催化态) / 2 数据缺失 / 1 异常
接线：daily_attribution_run.cmd (schtasks DailyAttribution_2235)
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

from theme_roles_scanner import cluster  # 链聚类语义单 owner, 复用不复制

ROOT = r"D:\zcodesj"
POOL_DIR = os.path.join(ROOT, "data")
NEWS_ARCHIVE = os.path.join(ROOT, "data", "cls_news_archive.jsonl")
NEWS_ARCHIVE_C = os.path.join(ROOT, "data", "cls_news_c_archive.jsonl")  # C级全流(2026-12-05起forward-only)
ATT_DB = rf"file:{ROOT}/attribution/attribution.db?mode=ro"
QFQ_DB = r"file:D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db?mode=ro"
NEWS_LEVEL_W = {"A": 2.0, "B": 1.0, "C": 0.3}
# 财联社栏目词(是栏目不是题材): 不入新闻侧题材标签, 证据条目仍保留
SUBJECT_STOPWORDS = {"盘面直播", "A股公告速递", "环球市场情报", "美股动态", "港股动态",
                     "机构调研", "互动易", "龙虎榜", "资金动向", "新股", "公告精选"}
DIRECT_MAX = 4      # 每股新闻证据上限(md 截断, 机读全量在 json)
CHAIN_EV_MAX = 3    # md 每链催化证据上限
DRIVER_LEN = 28     # md 订单流驱动截断长度
CONCEPT_DB = r"file:D:/workbuddyspace/databases/fundamental_data.db?mode=ro"
CONCEPT_AS_OF = "2026-11-06"  # concept_map 快照截止日(12-04 数据源扫描报告实锤, 上游已死)
# 万金油概念停用词: 指数成分/地域/全员概念无题材区分度
CONCEPT_STOPWORDS = {"TMT", "上海", "北京", "深圳", "5G概念", "昨日涨停", "昨日连板", "昨日触板",
                     "昨日高振幅", "昨日高换手", "昨日高换手率", "昨日成交额高",
                     "融资融券", "转融券标的", "沪股通", "深股通", "MSCI概念", "MSCI中国",
                     "富时罗素概念", "标普道琼斯A股", "机构重仓", "基金重仓", "QFII重仓",
                     "社保重仓", "证金持股", "汇金概念", "预盈预增", "预亏预减", "低价股",
                     "破净股", "微盘股", "高股息", "国企改革", "创业板综", "军工", "重组概念",
                     "新股与次新", "次新股", "转债标的", "地方国资改革", "央企改革"}
OUT_DATA = POOL_DIR
OUT_REPORT = os.path.join(ROOT, "reports")
LHB_DB = CONCEPT_DB  # longhubang_daily 同在 fund 库
ORIGIN_TRACE_DAYS = 9  # 题材源头回溯天数(时间线匹配验证)

# ---------- 数据加载 ----------

def resolve_date(explicit):
    """缺省日=最新池 input 件日期, 回退 qfq 最新交易日。"""
    if explicit:
        return explicit
    cands = []
    for fn in os.listdir(POOL_DIR):
        if fn.startswith("theme_roles_input_") and fn.endswith(".json"):
            cands.append(fn[len("theme_roles_input_"):-len(".json")])
    if cands:
        return max(cands)
    con = sqlite3.connect(QFQ_DB, uri=True)
    try:
        row = con.execute("SELECT MAX(date) FROM stock_daily_meta_qfq").fetchone()
        return str(row[0]) if row and row[0] else ""
    finally:
        con.close()


def load_pool(d8):
    """涨停池: 先 input 合同件, 缺失自取 akshare(内存态不落盘)。"""
    p = os.path.join(POOL_DIR, "theme_roles_input_%s.json" % d8)
    if os.path.exists(p):
        try:
            data = json.loads(open(p, encoding="utf-8").read())
            items = data.get("item") if isinstance(data, dict) else data
            if items:
                return items, "input合同件 " + os.path.basename(p)
        except Exception as e:
            print("[theme_cat][WARN] input件损坏(%s), 回退akshare自取" % e, file=sys.stderr)
    try:
        import akshare as ak
        df = ak.stock_zt_pool_em(date=d8)
        if df is None or df.empty:
            return None, "akshare池空(非交易日或数据未出)"
        items = []
        for _, r in df.iterrows():
            name = str(r.get("名称", ""))
            items.append({"ticker": str(r.get("代码", "")),
                          "name": name,
                          "continue_day_cnt": int(r.get("连板数", 1) or 1),
                          "limit_up_reason": str(r.get("所属行业", "")),
                          "seal_money": float(r.get("封板资金", 0) or 0),
                          "limit_up_time": str(r.get("首次封板时间", "")),
                          "is_st": "ST" in name.upper(),
                          "last_price": float(r.get("最新价", 0) or 0)})
        return items, "akshare池(自取, input件缺失)"
    except Exception as e:
        return None, "akshare失败 %s: %s" % (type(e).__name__, str(e)[:120])


def prev_trade_date(con, d8):
    """qfq 库内 D 的前一交易日。"""
    row = con.execute("SELECT MAX(date) FROM (SELECT DISTINCT date FROM stock_daily_meta_qfq "
                      "WHERE date < ?)", (int(d8),)).fetchone()
    return str(row[0]) if row and row[0] else None


def load_news_window(d8, prev8):
    """新闻窗口=[前收15:00, D 23:59]: 隔夜+当日盘中。"""
    if not os.path.exists(NEWS_ARCHIVE) or not prev8:
        return []
    s = "%s-%s-%s 15:00" % (prev8[:4], prev8[4:6], prev8[6:])
    t0 = int(datetime.datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp())
    e = "%s-%s-%s 23:59" % (d8[:4], d8[4:6], d8[6:])
    t1 = int(datetime.datetime.strptime(e, "%Y-%m-%d %H:%M").timestamp())
    out = []
    for path in (NEWS_ARCHIVE, NEWS_ARCHIVE_C):
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                ct = r.get("ctime") or 0
                if t0 <= ct <= t1:
                    out.append(r)
    out.sort(key=lambda x: x.get("ctime") or 0)
    return out


def engine_drivers(d8):
    """engine_v2 订单流驱动 {code6: core_driver}。表缺/行缺=如实空。"""
    if not os.path.exists(os.path.join(ROOT, "attribution", "attribution.db")):
        return {}
    con = sqlite3.connect(ATT_DB, uri=True)
    try:
        rows = con.execute("SELECT code, core_driver FROM limit_up_patterns "
                           "WHERE trade_date=? AND pattern_type='engine_v2'", (int(d8),)).fetchall()
        return {str(c).zfill(6): (d or "") for c, d in rows}
    finally:
        con.close()


def stock_code_of(sl_entry):
    """cls stock_list 条目 -> 6位码; 非标条目 None。"""
    if not isinstance(sl_entry, dict):
        return None
    sid = str(sl_entry.get("StockID") or "")
    return sid[2:] if len(sid) >= 8 else None


def canonicalize_names(items):
    """按 stock_name_lookup 唯一名称接口规范化票名并重判 ST(东财池名滞后漏网 ST 的堵法)。
    比较前双侧去空格(东财池名"万 科Ａ"式空格=格式噪音非更名, 消除假规范化计数)。"""
    from stock_name_lookup import get_name as _gn
    fixed = 0
    for it in items:
        auth = _gn(it.get("ticker") or "")
        pool = (it.get("name") or "")
        same = auth and auth.replace(" ", "") == pool.replace(" ", "")
        if auth and not same:
            fixed += 1
            it["name"] = auth
        if auth:
            it["is_st"] = "ST" in auth.upper()
    return fixed


def load_concept_map(codes):
    """fund 库 concept_map -> {code6: [非万金油概念]}。库缺/表缺=如实空。"""
    out = {}
    try:
        con = sqlite3.connect(CONCEPT_DB, uri=True)
    except Exception:
        return out
    try:
        for code in codes:
            try:
                rows = con.execute("SELECT concept FROM concept_map WHERE code=?",
                                   (code,)).fetchall()
            except sqlite3.Error:
                return out
            out[code] = [r[0] for r in rows if r[0] and r[0] not in CONCEPT_STOPWORDS]
    finally:
        con.close()
    return out


def label_chains(chains, concept_lookup):
    """链命名三层: 新闻侧题材(freq>=2) > 概念表共享概念(>=2成员, 截至%s快照) > 行业词(降级)。
    theme_kws=题材关键词(供 JSON 下游消费); 运行顺序=join_chains 先行(本函数消费其标签)。""" % CONCEPT_AS_OF
    for ch in chains:
        members = ch["members"]
        industry_words = [w for w in ch.get("shared_words", []) if len(w) >= 2]
        ch["industry_words"] = industry_words
        # 新闻侧题材(freq>=2, 停用词已滤)
        freq = {}
        for it in ch.get("catalysts", []):
            for s in (it.get("subjects") or []):
                if s in SUBJECT_STOPWORDS:
                    continue
                freq[s] = freq.get(s, 0) + 1
        news_labels = [s for s, n in sorted(freq.items(), key=lambda kv: -kv[1]) if n >= 2]
        # 概念表: >=2 成员共享的非万金油概念, 按成员数/出现频次排序
        concept_freq = {}
        for m in members:
            for cpt in concept_lookup.get(m["ticker"], []):
                concept_freq[cpt] = concept_freq.get(cpt, 0) + 1
        n = len(members)
        shared = [(c, k) for c, k in sorted(concept_freq.items(), key=lambda kv: (-kv[1], kv[0]))
                  if k >= 2 and k >= max(2, n // 2)]
        theme, src = None, "行业词(降级)"
        if news_labels:
            theme, src = news_labels[0], "新闻侧(当日)"
        elif shared:
            theme, src = shared[0][0], "概念表(截至%s快照)" % CONCEPT_AS_OF
        if theme:
            ch["chain_name"] = theme
            ch["theme_kws"] = [theme]
        else:
            ch["chain_name"] = ",".join(industry_words[:3]) or ("链%d" % ch.get("chain_id", 0))
        ch["theme_source"] = src
        ch["news_labels_top"] = news_labels[:3]
        ch["shared_concepts"] = [c for c, _ in shared[:3]]


def load_news_span(d8, days):
    """宽窗口新闻 [D-days 00:00, D 23:59]: 源头回溯用。"""
    if not os.path.exists(NEWS_ARCHIVE):
        return []
    s = datetime.datetime.strptime("%s-%s-%s 00:00" % (d8[:4], d8[4:6], d8[6:]), "%Y-%m-%d %H:%M") - datetime.timedelta(days=days)
    t0 = int(s.timestamp())
    e = "%s-%s-%s 23:59" % (d8[:4], d8[4:6], d8[6:])
    t1 = int(datetime.datetime.strptime(e, "%Y-%m-%d %H:%M").timestamp())
    out = []
    for path in (NEWS_ARCHIVE, NEWS_ARCHIVE_C):
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                ct = r.get("ctime") or 0
                if t0 <= ct <= t1:
                    out.append(r)
    out.sort(key=lambda x: x.get("ctime") or 0)
    return out


def lhb_timeline(codes, d8):
    """龙虎榜先手/兑现时序 {code6: [(上榜日, 净买额), ...]} 近 ORIGIN_TRACE_DAYS 天。"""
    out = {}
    try:
        con = sqlite3.connect(LHB_DB, uri=True)
    except Exception:
        return out
    try:
        start = (datetime.datetime.strptime("%s-%s-%s" % (d8[:4], d8[4:6], d8[6:]),
                "%Y-%m-%d") - datetime.timedelta(days=ORIGIN_TRACE_DAYS)).strftime("%Y-%m-%d")
        for code in codes:
            try:
                rows = con.execute("SELECT 上榜日, 龙虎榜净买额 FROM longhubang_daily "
                                   "WHERE 代码=? AND 上榜日>=? AND 上榜日<=? ORDER BY 上榜日",
                                   (code, start, "%s-%s-%s" % (d8[:4], d8[4:6], d8[6:]))).fetchall()
            except sqlite3.Error:
                return out
            out[code] = [(r[0], round(r[1] / 1e4, 0)) for r in rows if r[1] is not None]
    finally:
        con.close()
    return out


def chain_evidence_enrich(chains, pool_by_code, news_span, lhb_map):
    """原地挂三层可自动化证据: 点火顺序/题材源头时间线/龙虎榜先手-兑现时序。"""
    for ch in chains:
        ms = sorted(ch["members"], key=lambda m: (m.get("limit_up_time") or "999999"))
        ch["fire_order"] = ["%s %s板(首封%s)" % (m["name"], m.get("continue_day_cnt"),
                            (m.get("limit_up_time") or "?")[:2] + ":" + (m.get("limit_up_time") or "?")[2:4])
                            for m in ms][:6]
        kws = set(ch.get("theme_kws", []) + ch.get("news_labels_top", []))
        kws.update(m["name"] for m in ch["members"])
        hits = [r for r in news_span
                if any(k and (k in (r.get("title") or "") or k in (r.get("brief") or "")) for k in kws)]
        ch["origin_trace"] = {"span_days": ORIGIN_TRACE_DAYS, "hit_count": len(hits),
                              "earliest": hits[0]["dt"] if hits else None,
                              "earliest_title": (hits[0].get("title") or "")[:60] if hits else None}
        ch["lhb_timeline"] = {c: lhb_map.get(c, []) for c in {m["ticker"] for m in ch["members"]}}


def join_chains(chains, news):
    """原地给每链挂催化证据+新闻侧题材标签(subjects聚合, 栏目词过滤)。"""
    for ch in chains:
        members = ch["members"]
        names = {m["name"] for m in members if len(m.get("name") or "") >= 2}
        kws = [w for w in ch.get("shared_words", []) if len(w) >= 2]
        member_codes = {m["ticker"] for m in members}
        cats, score = {}, 0.0
        for it in news:
            text = "%s %s" % (it.get("title") or "", it.get("brief") or "")
            subj = " ".join(it.get("subjects") or [])
            hit_names = sorted(n for n in names if n in text)
            hit_kws = sorted(k for k in kws if k in text or k in subj)
            sl_codes = {stock_code_of(s) for s in (it.get("stock_list") or [])}
            hit_stocks = sorted({c for c in sl_codes if c in member_codes})
            if not (hit_names or hit_kws or hit_stocks):
                continue
            score += NEWS_LEVEL_W.get(it.get("level"), 1.0)
            cats[it["id"]] = {"id": it["id"], "dt": it["dt"], "level": it.get("level"),
                              "title": (it.get("title") or "")[:80],
                              "subjects": (it.get("subjects") or [])[:4],
                              "hit_names": hit_names[:3], "hit_keywords": hit_kws[:3],
                              "hit_stocks": hit_stocks}
        ch["catalysts"] = sorted(cats.values(), key=lambda c: -NEWS_LEVEL_W.get(c["level"], 1.0))
        ch["catalyst_score"] = round(score, 1)
        freq = {}
        for c in ch["catalysts"]:
            for s in c["subjects"]:
                if s in SUBJECT_STOPWORDS:
                    continue
                freq[s] = freq.get(s, 0) + 1
        ch["news_side_theme_labels"] = [s for s, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:3]]
        direct_n = len([c for c in ch["catalysts"] if c["hit_names"] or c["hit_stocks"]])
        ch["verdict"] = ("催化明确(直接%d+关键词%d)" % (direct_n, len(ch["catalysts"]) - direct_n)
                         if ch["catalysts"] else "未识别新闻催化")


def join_stocks(pool_items, chains, news, drivers):
    """个股级 join: 直接证据=stock_list 标签(强)/票名词面提及(弱)。"""
    chain_of = {}
    for ch in chains:
        for m in ch["members"]:
            chain_of[m["ticker"]] = ch
    by_code = {it["ticker"]: it for it in pool_items}
    out = []
    for code, it in sorted(by_code.items()):
        name = it.get("name") or ""
        tag_hits, text_hits = [], []
        for itn in news:
            text = "%s %s" % (itn.get("title") or "", itn.get("brief") or "")
            tagged = code in {stock_code_of(s) for s in (itn.get("stock_list") or [])}
            mentioned = len(name) >= 2 and name in text
            if tagged:
                rec = {"id": itn["id"], "dt": itn["dt"], "level": itn.get("level"),
                       "title": (itn.get("title") or "")[:80],
                       "how": "stock_list标签", "subjects": (itn.get("subjects") or [])[:4]}
                tag_hits.append(rec)
            elif mentioned:
                rec = {"id": itn["id"], "dt": itn["dt"], "level": itn.get("level"),
                       "title": (itn.get("title") or "")[:80],
                       "how": "文本提及", "subjects": (itn.get("subjects") or [])[:4]}
                text_hits.append(rec)
        ch = chain_of.get(code)
        ch_ids = {c["id"] for c in (ch["catalysts"] if ch else [])}
        direct = (tag_hits + text_hits)[:DIRECT_MAX]
        if tag_hits or text_hits:
            verdict = "直接新闻催化"
        elif ch and ch["catalysts"]:
            verdict = "链题材催化"
        else:
            verdict = "未识别新闻催化"
        out.append({"code": code, "name": name, "boards": int(it.get("continue_day_cnt") or 1),
                    "industry": it.get("limit_up_reason") or "",
                    "chain_id": ch["chain_id"] if ch else None,
                    "chain_name": ch["chain_name"] if ch else None,
                    "order_flow_driver": drivers.get(code, ""),
                    "news_hits": sorted(direct, key=lambda r: -NEWS_LEVEL_W.get(r["level"], 1.0)),
                    "chain_catalysts": [c for c in (ch["catalysts"] if ch else []) if c["id"] in ch_ids][:DIRECT_MAX],
                    "chain_subject_labels": ch["news_side_theme_labels"] if ch else [],
                    "verdict": verdict})
    out.sort(key=lambda s: (-s["boards"], s["code"]))
    return out


def write_outputs(d8, meta, chains, stocks):
    """落盘: 机读 json x2 + 人读 md。"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc = {"meta": {**meta, "generated_at": now,
                    "note": "描述性归因证据非交易信号; 词面命中≠因果; 新闻档案 2026-10-11 起 forward-only, "
                            "更早交易日新闻黑箱如实缺; 零交易权不接闸门"},
           "chains": chains, "stocks": stocks}
    jp = os.path.join(OUT_DATA, "theme_catalyst_attribution_%s.json" % d8)
    json.dump(doc, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(doc, open(os.path.join(OUT_DATA, "theme_catalyst_attribution_latest.json"),
                        "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n_direct = sum(1 for s in stocks if s["verdict"] == "直接新闻催化")
    n_chain = sum(1 for s in stocks if s["verdict"] == "链题材催化")
    n_none = len(stocks) - n_direct - n_chain
    md = ["# 题材根源归因 %s（零交易权·观测层）" % d8, "",
          "发生了什么: %d只涨停(剔ST) %d条财联社A/B重点电报（窗口 %s）→ 直接新闻催化 %d 只 / "
          "链题材催化 %d 只 / 未识别 %d 只。" % (meta["pool_n"], meta["news_total"],
          meta["news_window"], n_direct, n_chain, n_none), ""]
    md.append("## 题材催化证据链（按链）")
    for ch in chains:
        if not ch["catalysts"]:
            continue
        top = max(m["continue_day_cnt"] for m in ch["members"])
        md.append("### %s（%d只 最高%d板）催化强度%s" % (ch["chain_name"], len(ch["members"]),
                  top, ch["catalyst_score"]))
        md.append("- 题材名源: %s | 行业词: %s | 共享概念: %s | 新闻题材: %s" % (
            ch["theme_source"], ("、".join(ch["industry_words"][:3]) or "-"),
            ("、".join(ch.get("shared_concepts", [])[:2]) or "-"),
            ("、".join(ch.get("news_labels_top", [])[:2]) or "-")))
        for c in ch["catalysts"][:CHAIN_EV_MAX]:
            who = ("提及:" + ",".join(c["hit_names"][:2])) if c["hit_names"] else ""
            md.append("- [%s级 %s] %s %s" % (c["level"], c["dt"], c["title"], who))
        md.append("")
    md.append("## 每股归因表")
    md.append("| 代码 | 名称 | 板数 | 订单流驱动(引擎口径) | 直接新闻 | 链题材 | 判定 |")
    md.append("|---|---|---|---|---|---|---|")
    for s in stocks:
        hitn = len(s["news_hits"])
        subj = "、".join(s["chain_subject_labels"][:2]) or "-"
        drv = s["order_flow_driver"]
        if len(drv) > DRIVER_LEN:
            drv = drv[:DRIVER_LEN] + "…"
        md.append("| %s | %s | %d | %s | %d | %s | %s |" % (s["code"], s["name"], s["boards"],
                  drv or "N/A", hitn, subj, s["verdict"]))
    md += ["", "## 口径声明（如实）",
           "- 链名三层: 新闻侧题材(当日) > 概念表(截至 2026-11-06 快照, 上游已死不可回补) > 行业词(降级)；"
           "链聚类=标签词连通分量, 新闻 join=词面匹配(词面命中≠因果)。",
           "- akshare em 池无涨停原因; tushare 同花顺/开盘啦无权限; pywencai 通道本机封控(2026-12-05 实测)。",
           "- 「文本提及」=票名词面命中（词面命中≠因果）；「stock_list标签」=财联社结构化标注（强证据）。",
           "- 描述性归因证据非交易信号, 不接闸门; 判读权=主人。"]
    open(os.path.join(OUT_REPORT, "theme_catalyst_attribution_%s.md" % d8),
         "w", encoding="utf-8").write("\n".join(md) + "\n")


def main():
    ap = argparse.ArgumentParser(description="题材根源归因日更（零交易权）")
    ap.add_argument("--date", default=None,
                    help="YYYYMMDD（缺省=最新池 input 件日期, 回退 qfq 最新交易日）")
    a = ap.parse_args()
    d8 = resolve_date(a.date)
    if not d8 or len(d8) != 8:
        print("[theme_cat][ERROR] 交易日不可得（input件与qfq均无）")
        return 2
    items, pool_src = load_pool(d8)
    if not items:
        print("[theme_cat][ERROR] %s 涨停池不可得: %s" % (d8, pool_src))
        return 2
    n_fixed = canonicalize_names(items)
    if n_fixed:
        pool_src += "；名称规范化%d只" % n_fixed
    items = [it for it in items if not it.get("is_st")]
    if not items:
        print("[theme_cat][OK] %s 池空(非交易日), 零输出" % d8)
        return 0
    con = sqlite3.connect(QFQ_DB, uri=True)
    try:
        prev8 = prev_trade_date(con, d8)
    finally:
        con.close()
    news = load_news_window(d8, prev8)
    drivers = engine_drivers(d8)
    chains = cluster(items)
    for i, ch in enumerate(chains, 1):
        ch["chain_id"] = i
    join_chains(chains, news)
    concept_lookup = load_concept_map({m["ticker"] for ch in chains for m in ch["members"]})
    label_chains(chains, concept_lookup)
    news_span = load_news_span(d8, ORIGIN_TRACE_DAYS)
    lhb_map = lhb_timeline({m["ticker"] for ch in chains for m in ch["members"]}, d8)
    chain_evidence_enrich(chains, {it["ticker"]: it for it in items}, news_span, lhb_map)
    stocks = join_stocks(items, chains, news, drivers)
    lv = {}
    for it in news:
        lv[it.get("level")] = lv.get(it.get("level"), 0) + 1
    meta = {"date": d8, "pool_n": len(items), "pool_source": pool_src,
            "news_window": "%s 15:00 → %s 23:59" % (prev8, d8),
            "news_total": len(news),
            "news_levels": {k: v for k, v in sorted(lv.items())}}
    write_outputs(d8, meta, chains, stocks)
    n_direct = sum(1 for s in stocks if s["verdict"] == "直接新闻催化")
    n_chain = sum(1 for s in stocks if s["verdict"] == "链题材催化")
    print("[theme_cat][OK] %s 池%d只 新闻%d条 | 直接催化%d 链催化%d 未识别%d | 链%d条" % (
        d8, len(items), len(news), n_direct, n_chain, len(stocks) - n_direct - n_chain, len(chains)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        print("[theme_cat][ERROR] %s: %s" % (type(e).__name__, e))
        sys.exit(1)