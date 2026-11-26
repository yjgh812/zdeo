#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""sff_roe_backfill_rehearsal_20261126.py — 主库 ROE 口径回填工具·切片副本演练 + Phase4 补丁副本编译检查(生产全程只读)
================================================================================
演练内容(生产主库、生产夜间程序全程只读):
  1. 主库表结构/键唯一性核查(date>=20260702 的 (code,date,report_date) 是否唯一)。
  2. 切片副本 = 主库 stock_factors_fundamental 中 date>=20260625 的全部行(含范围下界之前的行, 用来验证不越界)。
  3. 工具四条路径: dry-run 体检 / --expect 不符应拒绝 / 正常执行后独立逐行核对 / 重复执行应被幂等保护拒绝 / 回滚后与原件逐列一致。
  4. Phase4 补丁: 只在夜间程序的副本上应用并 py_compile, 不改生产文件。
  5. 对生产主库跑一次工具的 dry-run(只读)取真实体检数。
用法: python -I analysis/sff_roe_backfill_rehearsal_20261126.py
"""
from __future__ import annotations

import glob
import os
import py_compile
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ZC = r"D:\zcodesj"
TOOL = os.path.join(ZC, "analysis", "sff_roe_backfill_20261126.py")
MAIN = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
NIGHT = r"D:\workbuddyspace\tulong_daily_update.py"
T, START, SLICE_FROM = "stock_factors_fundamental", 20260702, 20260625
KEYS = ["code", "date", "report_date"]
PATCH = [
    ("            roe_f = float(roe) if roe else None\n",
     "            roe_f = float(roe) if roe else None\n"
     "            # 2026-11-26 量纲修复(SOP 三百七十三): stock_financial.roe 为百分数, 因子表 roe 列历史口径为小数\n"
     "            # (2026-07-02~修复日误按百分数原样写入, 已另行回填); 此处恢复除以 100, ep/pm 仍按百分数口径使用 roe_f\n"
     "            roe_dec = roe_f / 100.0 if roe_f is not None else None\n"),
    ("                         ep, bp, sp, roe_f, lev, ato, pm,\n",
     "                         ep, bp, sp, roe_dec, lev, ato, pm,\n"),
]


def tool(*args):
    r = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    return r.returncode, "\n".join("      " + x for x in (r.stdout + r.stderr).strip().splitlines())


def load(db):
    c = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True, timeout=600)
    d = pd.read_sql_query("SELECT * FROM %s" % T, c)
    c.close()
    return d


def same(a, b):
    both_na = a.isna() & b.isna()
    if a.dtype == object or b.dtype == object:
        e = (a.astype(str) == b.astype(str)).to_numpy()
    else:
        e = np.isclose(pd.to_numeric(a).fillna(0.0).to_numpy(float), pd.to_numeric(b).fillna(0.0).to_numpy(float), rtol=1e-12, atol=0.0)
    return pd.Series(e, index=a.index) | both_na


def check(new, orig, backfilled):
    m = orig.merge(new, on=KEYS, how="outer", indicator=True)
    a, b = m["roe_x"].astype(float), m["roe_y"].astype(float)
    aff = m["date"] >= START
    want = pd.Series(np.where(aff & backfilled, a / 100.0, a), index=m.index)
    ok_roe = (a.isna() & b.isna()) | same(b, want)
    others = [c for c in orig.columns if c not in KEYS + ["roe"]]
    cd = {c: int((~same(m[c + "_x"], m[c + "_y"])).sum()) for c in others}
    return dict(keys_one2one=bool((m["_merge"] == "both").all() and len(m) == len(orig) == len(new)), rows=int(len(new)),
                roe_ok=int(ok_roe.sum()), roe_bad=int((~ok_roe).sum()), other_col_diffs={k: v for k, v in cd.items() if v})


def source_check(db):
    """独立标尺(演练副本): date>=20260702 且 roe 有值的行中, 等于财务表源值的行数 / 等于财务表源值÷100 的行数。"""
    c = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True, timeout=600)
    j = ("FROM stock_factors_fundamental f JOIN stock_financial s ON s.code=f.code AND s.report_date=f.report_date "
         "WHERE f.date>=%d AND f.roe IS NOT NULL AND s.roe IS NOT NULL" % START)
    a = c.execute("SELECT COUNT(*) %s AND s.roe = f.roe" % j).fetchone()[0]
    b = c.execute("SELECT COUNT(*) %s AND s.roe / 100.0 = f.roe" % j).fetchone()[0]
    c.close()
    return a, b


def main():
    t0 = time.time()
    m = sqlite3.connect("file:%s?mode=ro" % MAIN, uri=True, timeout=600)
    sql = m.execute("SELECT sql FROM sqlite_master WHERE name=?", (T,)).fetchone()[0]
    n, nd = m.execute("SELECT COUNT(*), COUNT(*) FROM (SELECT DISTINCT code, date, report_date FROM %s WHERE date>=%d)" % (T, START)).fetchone()[0], \
        m.execute("SELECT COUNT(*) FROM %s WHERE date>=%d" % (T, START)).fetchone()[0]
    dmax = int(m.execute("SELECT MAX(date) FROM %s" % T).fetchone()[0])
    print("① 主库表键: %s | date>=%d 行数 %d, 键去重后 %d, %s" % ("PRIMARY KEY" in sql and sql.split("PRIMARY KEY")[1][:60] or "见建表语句", START, nd, n, "唯一" if n == nd else "存在重复"))
    tmp = tempfile.mkdtemp(prefix="sff_roe_slice_")
    slice_db, orig_db = os.path.join(tmp, "slice.db"), os.path.join(tmp, "orig.db")
    s = sqlite3.connect(slice_db, uri=True)                  # uri=True: 下一行以只读 URI 附加生产主库
    s.execute("ATTACH DATABASE ? AS maindb", ("file:%s?mode=ro" % MAIN,))
    s.execute("CREATE TABLE %s AS SELECT * FROM maindb.%s WHERE date>=%d" % (T, T, SLICE_FROM))
    s.execute("CREATE TABLE stock_financial AS SELECT * FROM maindb.stock_financial WHERE report_date IN "        # 独立标尺要用:
              "(SELECT DISTINCT report_date FROM maindb.%s WHERE date>=%d)" % (T, SLICE_FROM))                  # 须含切片里出现的全部报告期
    s.execute("CREATE UNIQUE INDEX idx_slice_sf ON stock_financial(code, report_date)")
    s.commit()
    s.execute("DETACH DATABASE maindb")
    s.close()
    m.close()
    shutil.copyfile(slice_db, orig_db)
    print("② 切片副本: %s (date>=%d 的全部行)" % (slice_db, SLICE_FROM))
    orig = load(orig_db)
    bk_before = set(glob.glob(os.path.join(ZC, "backup", "sff_roe_pre_backfill_*.db")))
    print("③ 路径一 dry-run: rc=%d\n%s" % tool("--db", slice_db, "--until", str(dmax)))
    print("   路径二 行数不符: rc=%d (应为 4)\n%s" % tool("--db", slice_db, "--until", str(dmax), "--execute", "--expect", "1"))
    n_expect = int(((orig["date"] >= START) & orig["roe"].notna()).sum())
    rc1, out1 = tool("--db", slice_db, "--until", str(dmax), "--execute", "--expect", str(n_expect))
    print("   路径三 正常执行: rc=%d (应为 0)\n%s" % (rc1, out1))
    c3 = check(load(slice_db), orig, True)
    print("      独立核对: 行 %d | 键一一对应 %s | roe 符合预期 %d | 不符 %d | 其余 %d 列差异 %s | 独立标尺: 等于财务表源值 %d 行 / 等于源值÷100 %d 行" % (
        c3["rows"], c3["keys_one2one"], c3["roe_ok"], c3["roe_bad"], len(orig.columns) - 4, c3["other_col_diffs"] or "无", *source_check(slice_db)))
    if rc1 != 0 or c3["roe_bad"] != 0 or c3["other_col_diffs"]:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit("[STOP] 正常执行路径未通过(rc=%d, roe 不符 %d), 中止演练; 临时目录已清理" % (rc1, c3["roe_bad"]))
    print("   路径四 重复执行: rc=%d (应为 3)\n%s" % tool("--db", slice_db, "--until", str(dmax), "--execute", "--expect", "1"))
    bk = sorted(set(glob.glob(os.path.join(ZC, "backup", "sff_roe_pre_backfill_*.db"))) - bk_before)
    rc5, out5 = tool("--db", slice_db, "--rollback", bk[-1])
    print("   路径五 回滚: rc=%d (应为 0) 用 %s\n%s" % (rc5, os.path.basename(bk[-1]), out5))
    c5 = check(load(slice_db), orig, False)
    print("      独立核对: roe 与原件一致 %d | 不一致 %d | 其余列差异 %s | 键一一对应 %s | 独立标尺: 等于财务表源值 %d 行 / 等于源值÷100 %d 行" % (
        c5["roe_ok"], c5["roe_bad"], c5["other_col_diffs"] or "无", c5["keys_one2one"], *source_check(slice_db)))
    for f in bk:
        os.remove(f)
    print("   (演练产生的备份文件已清理 %d 个)" % len(bk))
    # ---- 4. Phase4 补丁副本编译检查 ----
    raw = open(NIGHT, encoding="utf-8", newline="").read()
    crlf = "\r\n" in raw
    src = raw.replace("\r\n", "\n")
    for i, (old, new) in enumerate(PATCH, 1):
        assert src.count(old) == 1, "补丁 %d 锚点命中 %d 次" % (i, src.count(old))
        src = src.replace(old, new)
    pc = os.path.join(tmp, "tulong_daily_update_patched.py")
    open(pc, "w", encoding="utf-8", newline="").write(src.replace("\n", "\r\n") if crlf else src)
    py_compile.compile(pc, cfile=os.path.join(tmp, "night_check.pyc"), doraise=True)
    import difflib
    diff = [x for x in difflib.unified_diff(raw.replace("\r\n", "\n").split("\n"), src.split("\n"), lineterm="", n=0) if x[:1] in "+-" and x[:3] not in ("+++", "---")]
    print("④ Phase4 补丁(仅在副本应用, 生产文件未动): 编译 OK | 改动 %d 行:" % len(diff))
    for x in diff:
        print("      " + x[:150])
    print("      生产夜间程序修改时间未变:", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(NIGHT))))
    shutil.rmtree(tmp, ignore_errors=True)
    print("⑤ 生产主库 dry-run(只读): rc=%d\n%s" % tool("--until", str(dmax)))
    print("耗时 %.0fs | 临时目录已清理" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
