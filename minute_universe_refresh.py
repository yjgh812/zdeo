# -*- coding: utf-8 -*-
"""四频分钟库宇宙刷新工具（tulong_phase1_minute.db meta.universe 刷新）。

- 宇宙口径：沪市主板/深市主板/创业板（排除北交所/科创板），剔除 ST/退；
- 在册正常非 ST 全保留（停牌股保留，恢复交易自动续采；在册但近两月无 qfq bar 者以 idle_kept 报告）；
- 增补：stock_info 缺行的新股 = vipdoc fzline 扫描 ∩ 活跃集（date >= 20261001），名称走 stock_name_lookup（缺失 None）；
- 活动集仅用于增补集防陈旧 vipdoc 文件，不作在册股剔除条件；
- 写库：--execute 时 REPLACE universe 新值 + universe_backup_<DATE_TAG> 旧值，
  旧值另存 reports/minute_universe_backup_<DATE_TAG>.json，回读校验不一致即回滚（exit 2）；
- 消费方：minute_aggregate_backfill.py load_universe()（只取每元素 "code" zfill(6)）。
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time

ROOT = r"D:\zcodesj"
sys.path.insert(0, ROOT)  # 必须在 stock_name_lookup import 之前（模块顶部）

DRAGON = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
MINUTE_DB = r"D:\workbuddyspace\factor_engine\data\tulong_phase1_minute.db"
VIPDOC = r"D:\anzhuang\tdx\vipdoc"
LOG = os.path.join(ROOT, "reports", "minute_universe_refresh.log")
NTF_LOG = os.path.join(ROOT, "data", "notifications.log")
DATE_TAG = time.strftime("%Y%m%d")
ACTIVITY_FLOOR = "20261001"
MARKETS = ("沪市主板", "深市主板", "创业板")
ST_KEYWORDS = ("ST", "退")


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def toast(msg):
    """本机 toast + notifications.log（9/8 裁决：仅本机通道，禁外推）。"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "New-BurntToastNotification -Text '%s'" % msg],
            capture_output=True, timeout=15)
    except Exception:
        pass
    try:
        with open(NTF_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ")
                    + "minute_universe_refresh " + str(msg) + "\n")
    except OSError:
        pass


def ro(path):
    return sqlite3.connect("file:" + path + "?mode=ro", timeout=30, uri=True)


def get_name_safe(code):
    try:
        from stock_name_lookup import get_name
        return get_name(code)
    except Exception:
        return None


def vipdoc_scan():
    codes = set()
    for mkt, allow in (("sh", ("60",)), ("sz", ("00", "30"))):
        d = os.path.join(VIPDOC, mkt, "fzline")
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith(".lc5") or len(fn) < 8:
                continue
            code = fn[2:8]
            if code[:2] in allow:
                codes.add(code)
    return codes


def build_universe():
    # 源1：stock_info 基集（三市场在册正常股票，参数绑定）
    base = {}
    conn = ro(DRAGON)
    try:
        rows = conn.execute(
            "SELECT code, name, is_st FROM stock_info "
            "WHERE instrument_type='stock' AND status='normal' AND market IN (?, ?, ?)",
            MARKETS,
        ).fetchall()
    finally:
        conn.close()
    for code, name, is_st in rows:
        base[str(code).zfill(6)] = {"name": name, "is_st": str(is_st) == "1"}

    # 源2：qfq 活跃集 + 最近20日 (avg_amount, last_close)，参数绑定
    conn = ro(QFQ)
    try:
        activity = {str(r[0]).zfill(6) for r in conn.execute(
            "SELECT DISTINCT code FROM stock_daily_meta_qfq WHERE date >= ?",
            (ACTIVITY_FLOOR,),
        )}
        dates = [r[0] for r in conn.execute(
            "SELECT DISTINCT date FROM stock_daily_meta_qfq ORDER BY date DESC LIMIT 20"
        )]
        feats = {}
        if dates:
            ph = ",".join(["?"] * len(dates))
            # last_close 用关联子查询取真·最新收盘（GROUP BY 下裸列取行不保证最新）
            for code, avg_amount, last_close in conn.execute(
                "SELECT q1.code, AVG(q1.amount), "
                "(SELECT q2.close FROM stock_daily_meta_qfq q2 "
                " WHERE q2.code = q1.code ORDER BY q2.date DESC LIMIT 1) "
                "FROM stock_daily_meta_qfq q1 "
                "WHERE q1.date IN (%s) GROUP BY q1.code" % ph,
                dates,
            ):
                feats[str(code).zfill(6)] = (avg_amount, last_close)
    finally:
        conn.close()

    # 源3：vipdoc fzline 扫描（只调一次，存变量复用）
    vip = vipdoc_scan()

    # ST 双判（基集内）：is_st 标记 或 名称含 ST/退
    st_hit = set()
    for c, info in base.items():
        nm = info["name"] or ""
        if info["is_st"] or any(k in nm for k in ST_KEYWORDS):
            st_hit.add(c)

    alive = set(base) - st_hit                        # 保留：在册正常非 ST（停牌股保留，恢复交易自动续采）
    supp = ((vip & activity) - set(base)) - st_hit    # 新股增补：stock_info 缺行（活动性防陈旧 vipdoc 文件）
    idle = (set(base) - st_hit) - activity            # 信息性：在册但近两月无 bar（停牌/状态滞后），保留不剔除

    entries = []
    for c in sorted(alive):
        avg_amount, last_close = feats.get(c, (None, None))
        entries.append({"code": c, "name": base[c]["name"],
                        "avg_amount": avg_amount, "last_close": last_close})
    for c in sorted(supp):
        avg_amount, last_close = feats.get(c, (None, None))
        entries.append({"code": c, "name": get_name_safe(c),
                        "avg_amount": avg_amount, "last_close": last_close})
    entries.sort(key=lambda e: e["code"])

    report = {
        "asof": DATE_TAG,
        "build": len(base),
        "st_excluded": len(st_hit),
        "vipdoc_scan": len(vip),
        "idle_kept": sorted(idle),
        "supplement_added": sorted(supp),
        "size": len(entries),
    }
    return entries, report


def backfill_added(added):
    """新增股全窗口补史（唯一入口=minute_aggregate_backfill）。rc=2=退市噪音已知语义。"""
    if not added:
        log("新增 0 只，跳过补史")
        return 0
    cmd = [sys.executable, os.path.join(ROOT, "minute_aggregate_backfill.py"),
           "--codes", ",".join(added),
           "--freqs", "1m", "5m", "30m", "60m"]
    log("补史启动: %d 只 (全窗口 20260107+)" % len(added))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=3600)
    except subprocess.TimeoutExpired:
        toast("FAIL: 新增股补史超时3600s")
        return 3
    out = (r.stdout or "").strip().splitlines()
    for ln in out[-3:]:
        log("  [backfill] " + ln)
    if r.returncode not in (0, 2):
        toast("FAIL: 新增股补史 rc=%d" % r.returncode)
        return 4
    log("补史完成 rc=%d (rc=2=退市噪音已知语义)" % r.returncode)
    return 0


def main():
    ap = argparse.ArgumentParser(description="四频分钟库宇宙刷新工具（缺省 dry-run）")
    ap.add_argument("--execute", action="store_true", help="实际写库；缺省只算差异不写库")
    ap.add_argument("--backfill-added", action="store_true",
                    help="写库成功后对新增股跑 minute_aggregate_backfill 全窗口补史")
    args = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)

    entries, report = build_universe()
    new_codes = {e["code"] for e in entries}

    # 旧宇宙（与消费方 load_universe 同口径提取 code zfill(6)）
    conn = ro(MINUTE_DB)
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='universe'").fetchone()
    finally:
        conn.close()
    old_raw = row[0] if row else None
    try:
        old_list = json.loads(old_raw) if old_raw else []
    except Exception:
        old_list = []
    old_codes = {str(u["code"]).zfill(6) for u in old_list
                 if isinstance(u, dict) and "code" in u}

    added = new_codes - old_codes
    removed = old_codes - new_codes
    add_s, rem_s = sorted(added), sorted(removed)
    log("旧宇宙 %d 只 -> 新宇宙 %d 只（新增 %d / 剔除 %d；build=%d, st剔除=%d, "
        "vipdoc扫描=%d, 在册无近期bar保留=%d, 新股增补=%d, size=%d, asof=%s）" % (
            len(old_codes), len(new_codes), len(added), len(removed),
            report["build"], report["st_excluded"], report["vipdoc_scan"],
            len(report["idle_kept"]), len(report["supplement_added"]),
            report["size"], report["asof"]))
    log("新增样例[:12]: %s" % (",".join(add_s[:12]) or "-"))
    log("剔除样例[:12]: %s" % (",".join(rem_s[:12]) or "-"))
    log("新增清单: %s" % (",".join(add_s) or "-"))
    log("剔除清单: %s" % (",".join(rem_s) or "-"))

    if not args.execute:
        log("dry-run 收场（未写库）")
        return 0

    # --execute：写库 + 备份 + 回读校验（不一致回滚 exit 2）
    new_json = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    conn = sqlite3.connect(MINUTE_DB, timeout=60)
    try:
        cur = conn.cursor()
        cur.execute("REPLACE INTO meta(key, value) VALUES('universe', ?)", (new_json,))
        cur.execute("REPLACE INTO meta(key, value) VALUES(?, ?)",
                    ("universe_backup_" + DATE_TAG, old_raw))
        with open(os.path.join(ROOT, "reports",
                               "minute_universe_backup_%s.json" % DATE_TAG),
                  "w", encoding="utf-8") as f:
            f.write(old_raw if old_raw is not None else "null")
        conn.commit()

        row2 = conn.execute("SELECT value FROM meta WHERE key='universe'").fetchone()
        try:
            back_list = json.loads(row2[0]) if row2 else []
        except Exception:
            back_list = []
        back_codes = {str(u["code"]).zfill(6) for u in back_list
                      if isinstance(u, dict) and "code" in u}
        if back_codes != new_codes:
            cur.execute("REPLACE INTO meta(key, value) VALUES('universe', ?)", (old_raw,))
            conn.commit()
            conn.close()
            toast("FAIL: 宇宙回读不一致已回滚 exit2")
            log("回读校验与新宇宙不一致，已回滚写回旧宇宙（exit 2）")
            return 2
        conn.close()
        log("OK: meta.universe 已刷新为 %d 只，旧值备份 key=universe_backup_%s "
            "+ reports/minute_universe_backup_%s.json" % (len(entries), DATE_TAG, DATE_TAG))
        if args.backfill_added:
            rc_bf = backfill_added(sorted(added))
            if rc_bf:
                return rc_bf
        return 0
    except Exception:
        try:
            conn.rollback()
            conn.close()
        except Exception:
            pass
        raise


if __name__ == "__main__":
    sys.exit(main())
