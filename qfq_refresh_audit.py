# -*- coding: utf-8 -*-
"""qfq 每周全量刷新的封账前审计器（SOP128 配套，2026-11-09）。

背景：守卫（qfq_cell_revision_guard）与批准的每周六全量重锚结构性错位——有除权事件的周守卫必红。
本器把"人工审计+手工封账"自动化，且**不做无条件封账**：
  --snapshot  刷新前跑：在线库一致性快照（sqlite backup API）到 backups/qfq_refresh_audit/，保留最近 2 份；
  --audit     刷新成功后跑：快照 vs 当前库逐票审计：
              变更月内每票 close 比值必须恒定（除权再锚定签名）且成交量必须逐格相等；
              PASS → 守卫 --init 审计封账；FAIL/无快照/快照陈旧 → 不封账，非零退出（守卫保持红）。
护栏：快照缺失或距今 >3 天 → 拒绝封账（exit 3）；发现整月丢失 → FAIL（exit 2）。
测试口：--snap <路径> 可指定任意快照做审计演练（只读，不写被测库）。
"""
import argparse
import datetime
import os
import sqlite3
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LIVE_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
SNAP_DIR = r"D:\zcodesj\backups\qfq_refresh_audit"
SNAP_KEEP = 2
STALE_DAYS = 3.0

def live_ro():
    return sqlite3.connect("file:" + LIVE_DB.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)

def snap_ro(path):
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=60)

def month_fps(con):
    fps = {}
    for m, n, so, sh, sl, sc, sv in con.execute(
            "SELECT substr(date,1,6), COUNT(*), "
            "IFNULL(SUM(open),0), IFNULL(SUM(high),0), IFNULL(SUM(low),0), "
            "IFNULL(SUM(close),0), IFNULL(SUM(volume),0) "
            "FROM stock_daily_meta_qfq GROUP BY substr(date,1,6) ORDER BY 1"):
        raw = "|".join(f"{x:.6f}" if isinstance(x, float) else str(x)
                       for x in (n, so, sh, sl, sc, sv))
        fps[m] = raw
    return fps

def do_snapshot():
    os.makedirs(SNAP_DIR, exist_ok=True)
    today = datetime.date.today().strftime("%Y%m%d")
    target = os.path.join(SNAP_DIR, "qfq_prefresh_" + today + ".db")
    src = live_ro()
    dst = sqlite3.connect(target)
    src.backup(dst)
    dst.close()
    src.close()
    snaps = sorted(f for f in os.listdir(SNAP_DIR) if f.startswith("qfq_prefresh_") and f.endswith(".db"))
    while len(snaps) > SNAP_KEEP:
        os.remove(os.path.join(SNAP_DIR, snaps[0]))
        snaps.pop(0)
    print("[snapshot] OK %s (%d bytes), kept=%d" % (target, os.path.getsize(target), len(snaps)))

def do_audit(snap_path):
    if not snap_path:
        snaps = sorted(f for f in os.listdir(SNAP_DIR) if f.startswith("qfq_prefresh_") and f.endswith(".db"))
        if not snaps:
            print("[audit] FAIL: 无快照，拒绝封账")
            sys.exit(3)
        snap_path = os.path.join(SNAP_DIR, snaps[-1])
    age = (time.time() - os.path.getmtime(snap_path)) / 86400.0
    if age > STALE_DAYS:
        print("[audit] FAIL: 快照陈旧 %.1f 天（%s），拒绝封账" % (age, snap_path))
        sys.exit(3)

    cur = live_ro()
    old = snap_ro(snap_path)
    fc = month_fps(cur)
    fo = month_fps(old)
    changed = sorted(m for m in (set(fc) & set(fo)) if fc[m] != fo[m])
    lost = sorted(set(fo) - set(fc))
    if lost:
        print("[audit] FAIL: 整月丢失 %s，拒绝封账" % lost[:6])
        sys.exit(2)
    if not changed:
        print("[audit] PASS: 零变更月，封账（无操作等效）")
        reseal()
        return

    snap_max = old.execute("SELECT MAX(date) FROM stock_daily_meta_qfq").fetchone()[0]
    a = cur.execute(
        "SELECT code, date, close, volume FROM stock_daily_meta_qfq ORDER BY code, date")
    b = old.execute(
        "SELECT code, date, close, volume FROM stock_daily_meta_qfq ORDER BY code, date")

    erratic_stocks = set()
    reanchor_stocks = set()
    reanchor_samples = []
    vol_mismatch = 0
    cells = 0
    added_cells = 0          # 日期晚于快照末日的合法新日K线(信息项)
    stocks_seen = set()
    cur_code = None
    k_value = None           # 本股第一比值(全史恒定常数)
    saw_one = False          # 已进入 1.0 后缀(除权日=边界)
    boundary_date = None
    sig_violation = False

    def classify_new_side(row):
        nonlocal added_cells
        if row[1] > snap_max:
            added_cells += 1
        else:
            erratic_stocks.add(row[0])

    def _close_stock():
        """收口当前股: 校验 {k→1.0后缀} 全史签名。"""
        nonlocal cur_code, k_value, saw_one, boundary_date, sig_violation
        if cur_code is None:
            return
        if sig_violation:
            erratic_stocks.add(cur_code)   # 签名违规(第三比值/后缀回卷/量变)计入散乱票
        else:
            reanchor_stocks.add(cur_code)
            if len(reanchor_samples) < 6 and k_value is not None and abs(k_value - 1.0) > 1e-9:
                reanchor_samples.append((cur_code, round(k_value, 9), boundary_date))
        cur_code = None
        k_value = None
        saw_one = False
        boundary_date = None
        sig_violation = False

    ra = a.fetchone()
    rb = b.fetchone()
    while ra is not None or rb is not None:
        if (ra is not None and rb is not None and (ra[0], ra[1]) < (rb[0], rb[1])) or rb is None:
            classify_new_side(ra)
            ra = a.fetchone()
            continue
        if ra is None or (ra[0], ra[1]) > (rb[0], rb[1]):
            erratic_stocks.add(rb[0])   # 旧有新无 = 历史行被删, 永远可疑
            rb = b.fetchone()
            continue
        cells += 1
        if ra[0] != cur_code:
            _close_stock()
            stocks_seen.add(ra[0])
            cur_code = ra[0]
        if ra[2] and rb[2]:
            ratio = ra[2] / rb[2]
            rkey = round(ratio, 9)
            if k_value is None:
                k_value = rkey
            if rkey != k_value:
                if rkey == 1.0:
                    if not saw_one:
                        saw_one = True       # 除权日边界: 进入 1.0 后缀
                        boundary_date = ra[1]
                    # 已在后缀内: 合法停留(1.0 持续), 非违规
                else:
                    sig_violation = True     # 第三比值(前段)或后缀回卷(后段) = 非法
        if (ra[3] or 0) != (rb[3] or 0):
            vol_mismatch += 1
            sig_violation = True
        ra = a.fetchone()
        rb = b.fetchone()
    _close_stock()
    while ra is not None:
        classify_new_side(ra)
        ra = a.fetchone()
    while rb is not None:
        erratic_stocks.add(rb[0])
        rb = b.fetchone()

    print("[audit] 快照=%s 变更月=%d 格=%d 票=%d 散乱票=%d 再锚票=%d 量不符格=%d 新增日K线=%d"
          % (os.path.basename(snap_path), len(changed), cells, len(stocks_seen),
             len(erratic_stocks), len(reanchor_stocks), vol_mismatch, added_cells))
    if reanchor_samples:
        print("[audit] 再锚样例(code,k,边界日)=%s" % reanchor_samples)
    if erratic_stocks or vol_mismatch:
        print("[audit] FAIL: 非除权签名变更，拒绝封账。散乱票样例=%s"
              % sorted(erratic_stocks)[:8])
        sys.exit(2)
    print("[audit] PASS: 全部变更符合除权再锚定签名（全史恒比例k→1.0后缀+量不变）")
    reseal()

def reseal():
    sys.path.insert(0, r"D:\zcodesj")
    import qfq_cell_revision_guard as G
    r = G.run_check(db=LIVE_DB, init=True)
    print("[audit] AUDITED_RESEAL: %s %s" % (r.get("status"), r.get("detail", "")))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", action="store_true")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--snap", default=None, help="测试口：指定快照路径做审计演练")
    args = ap.parse_args()
    if args.snapshot:
        do_snapshot()
    elif args.audit:
        do_audit(args.snap)
    else:
        print("用法: --snapshot | --audit [--snap 路径]")
        sys.exit(1)

if __name__ == "__main__":
    main()
