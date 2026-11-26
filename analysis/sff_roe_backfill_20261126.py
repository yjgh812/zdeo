#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""sff_roe_backfill_20261126.py — 主库 stock_factors_fundamental.roe 口径回填(2026-07-02 起的百分数行 ÷100)
================================================================================
背景(SOP 三百六十九/三百七十二/三百七十三): 夜间更新程序(tulong_daily_update.py Phase4 L1221)自 2026-07-02 起把
roe 按百分数口径原样写入主库 stock_factors_fundamental(此前为小数口径)。主库读它的在产消费方=机器学习打分器
ml_scores_v22_incremental.py(roe 为模型特征之一)。本件把已落库的百分数行就地归一, 只改 roe 一列。

安全设计(默认 dry-run 只体检; 任何不符即拒绝, 不做部分写入):
  - 范围: date >= 20260702 且 date <= --until(--until 必填, = 旧代码写入的最后一天, 执行时取表中 MAX(date))。
  - 独立标尺闸(主判据): 范围内 roe 有值的每一行, 都必须能在财务表 stock_financial 按(代码,报告期)对上, 且恰好等于
    财务表的百分数源值(财务表 roe 为百分数口径, 由"打分阈值 roe>15"与"basic_eps/bps 恒等式"两路独立印证)。
    若已有行等于『源值/100』= 已回填(幂等保护)或口径混杂 -> 拒绝; 对不上源值 -> 拒绝。
    行内恒等式 roe÷(ep/bp)(≈100 百分数/≈1 小数)仅作参考: ep 本就由同一个 roe 算出, 与之比对属代数自洽,
    不是独立证据, 且对 ep/bp 为空的行无从判断(独立复核子代理 2026-11-26 指出)。
  - 预期行数闸: --execute 必须给 --expect, 与范围内 roe 有值行数不符 -> 拒绝。
  - 侧备份: 写入前把范围内全部有值行(code,date,report_date,roe)存入独立 SQLite 文件并校验行数。
  - 单事务: BEGIN IMMEDIATE -> UPDATE -> 事务内四项自检(行数 / 逐行等于备份值÷100 / 独立标尺: 全部变为等于源值÷100
    且不再有等于源值的行 / 恒等式残留为 0) -> COMMIT; 任一不符 ROLLBACK。
  - 回滚: --rollback <备份文件>; 校验与回写都在同一个写事务内完成(校验在事务外会有并发覆盖漏洞, 独立复核指出)。
    若已应用夜间程序 (A) 补丁, 回滚本库前须先还原夜间程序, 否则回到新旧口径混杂(独立复核 R-8)。
  - 并发: 回填持写锁约数秒(切片实测 WAL 临时增长约 71MB); 夜间程序锁等待 30 秒、其余脚本默认 5 秒, 读不受影响;
    仍须避开夜间链(22:00 发车, 22:05/22:30/23:30 各一次全链发车, 通常 00:05 前结束、最晚 01:00; 03:30
    EastmoneyDataRefresh 写东财库)与周一 06:10 回填, 9/18 有互持写锁僵死 15 小时的先例。
用法(--until 取当日主表 MAX(date); 示例里的具体日期/行数随数据每日增长会过期, 勿照抄, 以当场 dry-run 打印为准):
  python -I analysis/sff_roe_backfill_20261126.py --until <当日MAX(date)>                        # dry-run 体检
  python -I analysis/sff_roe_backfill_20261126.py --until <同上> --execute --expect <dry-run打印>  # 执行
  python -I analysis/sff_roe_backfill_20261126.py --rollback backup/sff_roe_pre_backfill_<时间戳>.db
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAIN_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
T = "stock_factors_fundamental"
SRC = "stock_financial"
START = 20260702
ZC = r"D:\zcodesj"
BACKUP_DIR = os.path.join(ZC, "backup")
MARKER_DIR = os.path.join(ZC, "data")


def rw(db):
    # uri=True: 后续 ATTACH 备份库要用 URI 只读方式打开; mode=rw=已存在的库才打开(不会误建空库)
    c = sqlite3.connect("file:%s?mode=rw" % db.replace("\\", "/"), uri=True, timeout=900, isolation_level=None)
    c.execute("PRAGMA busy_timeout=900000")
    return c


def is_prod(db):
    return os.path.abspath(db) == os.path.abspath(MAIN_DB)


def census(c, lo, hi):
    """范围内行数与口径分布。独立标尺=与财务表 stock_financial 的 roe 源值逐行比对; 恒等式仅作参考。"""
    q = "FROM main.%s WHERE date>=%d AND date<=%d" % (T, lo, hi)
    cond = "%s AND roe IS NOT NULL AND ep<>0 AND bp<>0" % q
    src = ("FROM main.%s f JOIN main.%s s ON s.code=f.code AND s.report_date=f.report_date "
           "WHERE f.date>=%d AND f.date<=%d AND f.roe IS NOT NULL AND s.roe IS NOT NULL" % (T, SRC, lo, hi))
    num = lambda sql: c.execute(sql).fetchone()[0]
    return dict(
        rows=num("SELECT COUNT(*) %s" % q),
        roe_nonnull=num("SELECT COUNT(*) %s AND roe IS NOT NULL" % q),
        src_match=num("SELECT COUNT(*) %s" % src),
        src_eq_pct=num("SELECT COUNT(*) %s AND s.roe = f.roe" % src),            # == 财务表百分数源值
        src_eq_dec=num("SELECT COUNT(*) %s AND s.roe / 100.0 = f.roe" % src),    # == 财务表源值/100
        ident_computable=num("SELECT COUNT(*) %s" % cond),
        ident_pct=num("SELECT COUNT(*) %s AND ABS(roe/(ep/bp)-100.0)<=5.0" % cond),
        ident_dec=num("SELECT COUNT(*) %s AND ABS(roe/(ep/bp)-1.0)<=0.05" % cond))


def fmt(cs):
    return ("roe 有值 %s | 财务表能对上 %s | ==源值(百分数) %s | ==源值/100 %s | [参考]恒等式可判定 %s, 百分数 %s, 小数 %s" % (
        format(cs["roe_nonnull"], ","), format(cs["src_match"], ","), format(cs["src_eq_pct"], ","),
        format(cs["src_eq_dec"], ","), format(cs["ident_computable"], ","), format(cs["ident_pct"], ","), format(cs["ident_dec"], ",")))


def verdict(cs):
    n = cs["roe_nonnull"]
    if n == 0 or cs["src_match"] == 0:
        return "拒绝: 范围内没有可比对的行"
    if cs["src_eq_dec"] == n and cs["src_eq_pct"] == 0:
        return "拒绝: 范围内已全部等于『财务表源值/100』(已回填过, 幂等保护)"
    if cs["src_eq_dec"] != 0:
        return "拒绝: 范围内已有 %d 行等于『财务表源值/100』(口径混杂)" % cs["src_eq_dec"]
    if cs["src_match"] != n:
        return "拒绝: 范围内有 %d 行在财务表对不上(代码,报告期)" % (n - cs["src_match"])
    if cs["src_eq_pct"] != n:
        return "拒绝: 范围内有 %d 行不等于财务表百分数源值" % (n - cs["src_eq_pct"])
    return "通过"


def make_backup(db, hi, expect):
    """范围内 roe 有值行 -> 独立 SQLite 文件(只读源连接); 返回 (路径, 行数)。"""
    path = os.path.join(BACKUP_DIR, "sff_roe_pre_backfill_%s.db" % time.strftime("%Y%m%d_%H%M%S"))
    src = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True, timeout=900)
    dst = sqlite3.connect(path)
    dst.execute("CREATE TABLE affected (code TEXT, date INTEGER, report_date INTEGER, roe REAL, PRIMARY KEY(code,date,report_date))")
    cur = src.execute("SELECT code, date, report_date, roe FROM %s WHERE date>=%d AND date<=%d AND roe IS NOT NULL" % (T, START, hi))
    n = 0
    while True:
        rows = cur.fetchmany(100000)
        if not rows:
            break
        dst.executemany("INSERT INTO affected VALUES (?,?,?,?)", rows)
        n += len(rows)
    dst.commit()
    n_bk = dst.execute("SELECT COUNT(*) FROM affected").fetchone()[0]
    src.close()
    dst.close()
    if n_bk != n or n != expect:
        os.remove(path)
        raise SystemExit("[STOP] 侧备份行数 %d 与预期 %d 不符, 已删除备份文件, 未写主库" % (n_bk, expect))
    return path, n


def tail_check(c, hi):
    """B-1 闸: 若 --until 之后仍存在等于财务表百分数源值的行, 说明 --until 没覆盖到旧代码最后写入日, 拒绝。
    数据每日增长: --until 落在旧日会把更新的百分数行漏在范围外, 且事后本工具无法补修(命中口径混杂拒绝)。"""
    n = c.execute(
        "SELECT COUNT(*) FROM main.%s f JOIN main.%s s ON s.code=f.code AND s.report_date=f.report_date "
        "WHERE f.date>%d AND f.roe IS NOT NULL AND s.roe IS NOT NULL AND s.roe = f.roe" % (T, SRC, hi)).fetchone()[0]
    if n:
        print("[STOP-B1] --until %d 之后仍有 %d 行等于财务表百分数源值(旧代码最后写入日未被覆盖), 拒绝; "
              "--until 须取当日表的 MAX(date), 勿照抄旧示例" % (hi, n))
    return n


def execute(db, hi, expect):
    c = rw(db)
    cs = census(c, START, hi)
    if tail_check(c, hi):
        c.close()
        return 3
    v = verdict(cs)
    print("[体检] 范围 %d~%d | 行 %s | %s\n       独立标尺闸: %s" % (START, hi, format(cs["rows"], ","), fmt(cs), v))
    if not v.startswith("通过"):
        c.close()
        return 3
    if cs["roe_nonnull"] != expect:
        print("[STOP] 范围内 roe 有值行数 %d 与 --expect %d 不符, 未写主库" % (cs["roe_nonnull"], expect))
        c.close()
        return 4
    if cs["ident_pct"] != cs["ident_computable"]:
        print("[参考] 行内恒等式与独立标尺不一致(可判定 %s, 百分数 %s), 以独立标尺为准继续" % (format(cs["ident_computable"], ","), format(cs["ident_pct"], ",")))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    bk, n_bk = make_backup(db, hi, expect)
    print("[备份] %s | %s 行" % (bk, format(n_bk, ",")))
    c.execute("ATTACH DATABASE ? AS bk", ("file:%s?mode=ro" % bk.replace("\\", "/"),))
    c.execute("BEGIN IMMEDIATE")
    try:
        n_upd = c.execute("UPDATE main.%s SET roe = roe / 100.0 WHERE date>=%d AND date<=%d AND roe IS NOT NULL" % (T, START, hi)).rowcount
        n_eq = c.execute(
            "SELECT COUNT(*) FROM main.%s f JOIN bk.affected a ON f.code=a.code AND f.date=a.date AND f.report_date=a.report_date "
            "WHERE f.roe = a.roe / 100.0" % T).fetchone()[0]
        cs2 = census(c, START, hi)
        ok = (n_upd == expect and n_eq == expect and cs2["src_eq_pct"] == 0 and cs2["src_eq_dec"] == expect
              and cs2["ident_pct"] == 0 and cs2["src_match"] == expect)
        if not ok:
            c.execute("ROLLBACK")
            print("[FAIL] 事务内自检未过(改写 %d / 逐行等于备份÷100 %d / 仍等于源值 %d / 等于源值÷100 %d / 恒等式残留 %d), "
                  "已 ROLLBACK, 主库未变; 备份文件保留: %s" % (n_upd, n_eq, cs2["src_eq_pct"], cs2["src_eq_dec"], cs2["ident_pct"], bk))
            c.close()
            return 5
        c.execute("COMMIT")
    except Exception as e:                                   # 任何异常: 回滚并保留备份
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        print("[FAIL] 执行异常 %r, 已 ROLLBACK; 备份文件保留: %s" % (e, bk))
        c.close()
        return 6
    marker = None
    if is_prod(db):                                          # 只有生产库才落完成标记(演练副本不写)
        marker = os.path.join(MARKER_DIR, "sff_roe_backfill_done_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
        json.dump(dict(built_at=time.strftime("%F %T"), db=db, table=T, date_range=[START, hi], rows=n_upd, backup=bk,
                       pre=cs, post=cs2, note="主库 stock_factors_fundamental.roe 的 2026-07-02 起百分数行已除以 100; 回滚用 --rollback"),
                  open(marker, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[OK] 已提交: 改写 %s 行 | 事务内自检: 逐行等于备份值÷100、独立标尺全部变为等于财务表源值÷100、无残留 | 完成标记 %s" % (
        format(n_upd, ","), marker or "(演练副本, 不写标记)"))
    c.close()
    return 0


def rollback(db, bk):
    c = rw(db)
    c.execute("ATTACH DATABASE ? AS bk", ("file:%s?mode=ro" % bk.replace("\\", "/"),))
    n_bk = c.execute("SELECT COUNT(*) FROM bk.affected").fetchone()[0]
    join = "FROM main.%s f JOIN bk.affected a ON f.code=a.code AND f.date=a.date AND f.report_date=a.report_date " % T
    c.execute("BEGIN IMMEDIATE")                             # 校验与回写同一写事务: 中间不会有并发改动
    try:
        n_still = c.execute("SELECT COUNT(*) %s WHERE f.roe = a.roe / 100.0" % join).fetchone()[0]
        if n_still != n_bk:
            c.execute("ROLLBACK")
            print("[STOP] 当前值不等于『备份值÷100』的行有 %d/%d 行, 状态与回填后不符, 不做回滚" % (n_bk - n_still, n_bk))
            c.close()
            return 7
        n_upd = c.execute(
            "UPDATE main.%s SET roe = (SELECT a.roe FROM bk.affected a WHERE a.code=main.%s.code AND a.date=main.%s.date "
            "AND a.report_date=main.%s.report_date) WHERE date>=%d AND roe IS NOT NULL AND EXISTS (SELECT 1 FROM bk.affected a "
            "WHERE a.code=main.%s.code AND a.date=main.%s.date AND a.report_date=main.%s.report_date)" % (T, T, T, T, START, T, T, T)).rowcount
        n_eq = c.execute("SELECT COUNT(*) %s WHERE f.roe = a.roe" % join).fetchone()[0]
        if not (n_upd == n_bk and n_eq == n_bk):
            c.execute("ROLLBACK")
            print("[FAIL] 回滚自检未过(改写 %d / 逐行等于备份 %d / 应为 %d), 已 ROLLBACK" % (n_upd, n_eq, n_bk))
            c.close()
            return 8
        c.execute("COMMIT")
    except Exception as e:
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        print("[FAIL] 回滚异常 %r, 已 ROLLBACK" % (e,))
        c.close()
        return 9
    print("[OK] 已回滚: %s 行恢复为备份原值(事务内逐行校验一致)" % format(n_bk, ","))
    c.close()
    return 0


def dry_run(db, hi):
    c = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True, timeout=900)
    cs = census(c, START, hi)
    tail = tail_check(c, hi)
    c.close()
    v = verdict(cs)
    print("[dry-run 体检·不写库] 范围 %d~%d | 行 %s | %s\n       独立标尺闸: %s" % (START, hi, format(cs["rows"], ","), fmt(cs), v))
    if tail:
        return 3
    if v.startswith("通过"):
        print("  如需执行: python -I analysis/sff_roe_backfill_20261126.py --until %d --execute --expect %d" % (hi, cs["roe_nonnull"]))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=MAIN_DB, help="主库路径(默认生产库; 演练时指向切片副本, 副本须含 stock_financial 表)")
    ap.add_argument("--until", type=int, default=0, help="范围上界 YYYYMMDD(必填, 除非 --rollback)")
    ap.add_argument("--execute", action="store_true", help="真正写入(默认只体检)")
    ap.add_argument("--expect", type=int, default=0, help="范围内 roe 有值行数的预期值(--execute 必填)")
    ap.add_argument("--rollback", default=None, metavar="备份文件", help="按备份文件回写原值")
    a = ap.parse_args()
    if a.rollback:
        return rollback(a.db, a.rollback)
    if not a.until:
        ap.error("必须给 --until(范围上界)")
    if a.execute and not a.expect:
        ap.error("--execute 必须同时给 --expect")
    return execute(a.db, a.until, a.expect) if a.execute else dry_run(a.db, a.until)


if __name__ == "__main__":
    sys.exit(main())
