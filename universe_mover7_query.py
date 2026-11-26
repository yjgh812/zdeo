#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""universe_mover7_query.py — ±7%异动股画像层·区间汇总只读查询入口（画像系统·侦察级零交易权）

主人令链 2026-11-24「按推荐继续」：B1 区间汇总查询入口（SOP 三百六十五 B1）。
对 data/universe_mover7_portrait.db 做只读区间聚合，不改库、不改生成器、零交易权。

视图:
  ladder [--date YYYYMMDD]      连板梯队(当日 lbc/dtc>=2, 按高度降序)
  top [--days N | --start --end] 区间累计异动TOP(按出现频次; 口径=出现次数非累计收益, 如实声明)
  sector [--days N]             区间板块分布(申万L1快照, 非PIT, 上涨/下跌分开)
  delist [--idle-days 30]       退市/长停股异动清单(fs.stock_summary 最后交易日停滞判定)
  day [--date YYYYMMDD | --last N]  逐日异动家数序列

用法: python -I universe_mover7_query.py <视图> [参数] [--out 落盘.md]
退出码: 0=成功 / 2=结构化失败(库缺失/参数错, 禁伪健康)
边界: 只读(mode=ro); 名称=stock_name_lookup 唯一接口(缺'?'并如实); 行业=fs.stock_dim 非PIT快照声明;
     不进排行/闸门/执行; 本件不写任何库。
"""
import argparse
import os
import sqlite3
import sys

sys.path.insert(0, r"D:\zcodesj")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from stock_name_lookup import get_name  # noqa: E402 唯一名称接口

DB = r"D:\zcodesj\data\universe_mover7_portrait.db"
FS_DB = r"D:\zcodesj\data\universe_portrait_fullseries.db"
REPORT_DIR = r"D:\zcodesj\reports"


def ro(path):
    if not os.path.exists(path):
        print("结构化失败: 库不存在 %s" % path)
        sys.exit(2)
    return sqlite3.connect("file:" + path + "?mode=ro", uri=True)


def load_dim(fs):
    d = fs.execute("SELECT code, industry_name FROM stock_dim").fetchall()
    return {int(c): (n or "-") for c, n in d}


def latest_date(con):
    return int(con.execute("SELECT max(date) FROM mover_daily").fetchone()[0])


def resolve_window(args, con, fs_dmax):
    """区间参数 -> (start, end)。end 缺省=层 date_max; start=近N个层内交易日。"""
    if args.start and args.end:
        return int(args.start), int(args.end)
    end = fs_dmax
    if args.days:
        ds = [r[0] for r in con.execute(
            "SELECT DISTINCT date FROM mover_daily WHERE date<=? ORDER BY date DESC LIMIT ?",
            (end, int(args.days)))]
        return min(ds), end
    return end, end


def board_text(direction, zt, dt, zb, yz, tz):
    if direction == 1:
        if zt:
            return "一字" if yz else ("T字" if tz else "涨停")
        return "炸板" if zb else "涨未封"
    if dt:
        return "一字跌停" if yz else ("T字跌停" if tz else "跌停")
    return "跌炸板" if zb else "跌未板"


def cmd_ladder(con, fs, args, lines):
    d = int(args.date) if args.date else latest_date(con)
    ind = load_dim(fs)
    a = lines.append
    a("# 连板梯队 %d" % d)
    a("")
    a("| 代码 | 名称 | 行业 | chg% | 板类 | 连板 |")
    a("|---|---|---|---|---|---|")
    n = 0
    for direction, col in ((1, "lbc"), (-1, "dtc")):
        q = con.execute(
            "SELECT code,chg,zt,dt,zb,yz,tz,%s FROM mover_daily "
            "WHERE date=? AND dir=? AND %s>=2 ORDER BY %s DESC, chg DESC" % (col, col, col),
            (d, direction))
        for r in q:
            c6 = str(r[0]).zfill(6)
            nm = get_name(c6) or "?"
            a("| %s | %s | %s | %.2f | %s | %d |" % (
                c6, nm, ind.get(int(c6), "-"), r[1],
                board_text(direction, r[2], r[3], r[4], r[5], r[6]), r[7]))
            n += 1
    if n == 0:
        a("(当日无连板>=2)")
    a("")
    a("口径: 连板=lbc/dtc 跨停牌有效bar串; 行业=申万L1快照(非PIT); 侦察级零交易权。")


def cmd_top(con, fs, args, lines):
    start, end = resolve_window(args, con, latest_date(con))
    ind = load_dim(fs)
    lim = int(args.limit)
    a = lines.append
    a("# 区间累计异动TOP %d~%d (按出现频次, 非累计收益)" % (start, end))
    a("")
    a("| 排名 | 代码 | 名称 | 行业 | 异动次数 | 上涨次数 | 下跌次数 | 涨停次数 | 最近异动日 |")
    a("|---|---|---|---|---|---|---|---|---|")
    q = con.execute(
        "SELECT code, count(*) cnt, sum(dir=1) up, sum(dir=-1) dn, sum(zt) zt, max(date) last"
        " FROM mover_daily WHERE date>=? AND date<=?"
        " GROUP BY code ORDER BY cnt DESC, code LIMIT ?", (start, end, lim))
    for i, r in enumerate(q, 1):
        c6 = str(r[0]).zfill(6)
        nm = get_name(c6) or "?"
        a("| %d | %s | %s | %s | %d | %d | %d | %d | %d |" % (
            i, c6, nm, ind.get(int(c6), "-"), r[1], r[2], r[3], r[4], r[5]))
    a("")
    a("口径: 区间=%d~%d; 频次口径不含区间累计涨跌幅(防误读); 侦察级零交易权。" % (start, end))


def cmd_sector(con, fs, args, lines):
    start, end = resolve_window(args, con, latest_date(con))
    ind = load_dim(fs)
    lim = int(args.limit)
    a = lines.append
    a("# 区间板块分布 %d~%d (申万L1快照, 非PIT)" % (start, end))
    a("")
    a("| 行业 | 异动次数 | 上涨 | 下跌 |")
    a("|---|---|---|---|")
    agg = {}
    for code, direction in con.execute(
            "SELECT code,dir FROM mover_daily WHERE date>=? AND date<=?", (start, end)):
        name = ind.get(int(str(code)), None)
        key = name if name else "未映射"
        v = agg.setdefault(key, [0, 0, 0])
        v[0] += 1
        if direction == 1:
            v[1] += 1
        else:
            v[2] += 1
    for name, v in sorted(agg.items(), key=lambda kv: -kv[1][0])[:lim]:
        a("| %s | %d | %d | %d |" % (name, v[0], v[1], v[2]))
    n_ind = len(agg)
    a("")
    a("覆盖 %d 个行业(含未映射); 侦察级零交易权。" % n_ind)


def cmd_delist(con, fs, args, lines):
    dmax = latest_date(con)
    idle = int(args.idle_days)
    lim = int(args.limit)
    a = lines.append
    rows = fs.execute(
        "SELECT code, last_date, total_ret_pct, mdd_pct FROM stock_summary "
        "WHERE last_date <= ? - ? ORDER BY last_date ASC LIMIT ?", (dmax, idle, lim))
    a("# 退市/长停股异动清单 (最后交易日距今>=%d自然日; 含长停, 不区分口径如实)" % idle)
    a("")
    a("| 代码 | 名称 | 最后交易日 | 全期收益% | 全期最大回撤% | 本层异动次数 |")
    a("|---|---|---|---|---|---|")
    n = 0
    for code, last_date, tr, mdd in rows:
        c6 = str(code).zfill(6)
        cnt = con.execute("SELECT count(*) FROM mover_daily WHERE code=?", (c6,)).fetchone()[0]
        nm = get_name(c6) or "?"
        a("| %s | %s | %d | %s | %s | %d |" % (
            c6, nm, last_date,
            "-" if tr is None else "%.1f" % tr, "-" if mdd is None else "%.1f" % mdd, cnt))
        n += 1
    if n == 0:
        a("(无)")
    a("")
    a("口径: fs.stock_summary 最后交易日<=%d 的股(退市与长期停牌混同, 不做区分如实声明); 共%d只; 侦察级零交易权。" % (dmax - idle, n))


def cmd_day(con, fs, args, lines):
    a = lines.append
    a("# 逐日异动家数序列")
    a("")
    a("| 日期 | 上涨>=7% | 下跌>=7% | 涨停 | 跌停 |")
    a("|---|---|---|---|---|")
    if args.date:
        q = con.execute("SELECT * FROM day_summary WHERE date=?", (int(args.date),))
    else:
        q = con.execute("SELECT * FROM day_summary ORDER BY date DESC LIMIT ?", (int(args.last),))
    rows = q.fetchall()
    for r in reversed(rows):
        a("| %d | %d | %d | %d | %d |" % r)
    a("")
    a("共 %d 日; 侦察级零交易权。" % len(rows))


def main():
    ap = argparse.ArgumentParser(description="±7%异动股画像层·只读区间查询(零交易权)")
    sub = ap.add_subparsers(dest="view")
    p = sub.add_parser("ladder"); p.add_argument("--date"); p.add_argument("--out")
    p = sub.add_parser("top"); p.add_argument("--days"); p.add_argument("--start"); p.add_argument("--end"); p.add_argument("--limit", default=20); p.add_argument("--out")
    p = sub.add_parser("sector"); p.add_argument("--days"); p.add_argument("--start"); p.add_argument("--end"); p.add_argument("--limit", default=15); p.add_argument("--out")
    p = sub.add_parser("delist"); p.add_argument("--idle-days", default=30); p.add_argument("--limit", default=50); p.add_argument("--out")
    p = sub.add_parser("day"); p.add_argument("--date"); p.add_argument("--last", default=20); p.add_argument("--out")
    args = ap.parse_args()
    if not args.view:
        print(__doc__)
        return 2
    con = ro(DB)
    fs = ro(FS_DB)
    lines = []
    {"ladder": cmd_ladder, "top": cmd_top, "sector": cmd_sector,
     "delist": cmd_delist, "day": cmd_day}[args.view](con, fs, args, lines)
    text = "\n".join(lines)
    if args.out:
        path = args.out if os.path.isabs(args.out) else os.path.join(REPORT_DIR, args.out)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("已落盘: %s" % path)
    else:
        print(text)
    con.close()
    fs.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
