#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""pit_roe_rows_rehearsal_20261126.py — 因子库 ROE 零散遗留行(3 行)补全方案·副本演练(生产全程只读)
================================================================================
背景(SOP 三百七十二④): 因子库 2026 中报/三季报两分区已整体归一, 但 2025 三季报/2026 一季报分区里各有 1~2 行
是百分数口径——688121 *ST卓然 20250930、001393 维通利 20260331、300069 金利华电 20260331(财务因子行 2026-08
下旬才补录进主库, 沿用百分数口径; 行内比值算不出, 行级规则覆盖不到; 依据=与主库 stock_financial.roe 百分数
口径逐行相等)。按报告期补全的 --roe-residue 对"整期正确、个别行错"不适用, 故新增按行指定的 --roe-rows。

补全方案(本件在临时副本上演练, 不写生产文件; 补丁只打到构建器副本上):
  构建器新增 migrate_roe_rows(): 对显式指定的 (code, report_date) 行除以 100; 必须给出预期行数(--expect, 不符则
  不写并 exit 5); 完成情况记入 build_meta 的 v2_roe_rows_migrated 保证幂等。
演练: 正常执行(改写恰 3 行, 全库逐行等于『原始备份/100 或原始备份』, 主库标尺下全库无百分数口径行) /
  第二次运行跳过 / --expect 不符时不写 / 缺 --expect 拒绝 / 例行增量路径不受影响。
产物 reports/PIT_ROE_ROWS_REHEARSAL_20261126.json。用法: python -I analysis/pit_roe_rows_rehearsal_20261126.py
"""
from __future__ import annotations

import json
import os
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
BUILDER = os.path.join(ZC, "build_factor_pit_20260815.py")
PIT_DB = os.path.join(ZC, "factor_pit.db")
MAIN_DB = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"
OUT = os.path.join(ZC, "reports", "PIT_ROE_ROWS_REHEARSAL_20261126.json")
TBL = "stock_factors_fundamental_pit_v2"
PARTS = (20260630, 20260930)
ROWS = (("688121", 20250930), ("001393", 20260331), ("300069", 20260331))
ROWS_ARG = "688121:20250930,001393:20260331,300069:20260331"
PIT_LINE = 'PIT_DB = r"D:\\zcodesj\\factor_pit.db"'

ROWS_FN = r'''def migrate_roe_rows(pit_conn: sqlite3.Connection, rows, expect: int | None = None) -> int:
    """ROE 量纲零散遗留行补全(2026-11-26, SOP 三百七十三; 一次性, 幂等, 只改 roe 列 + build_meta 一行标记)。

    用于"报告期整体口径正确、仅个别行是百分数口径"的情形(实证: 688121/001393/300069 三只股票的财务因子行
    2026-08 下旬才补录进主库, 沿用百分数口径, 行内比值算不出)。rows=可迭代的 (code, report_date)。
    指定行的依据必须是独立标尺(与主库 stock_financial.roe 百分数口径逐行相等), 不靠行内比值。
    expect 给定时, 待改写行数与预期不符则不写并 exit 5。
    """
    key = "v2_roe_rows_migrated"
    row = pit_conn.execute("SELECT value FROM build_meta WHERE key=?", (key,)).fetchone()
    done = set((row[0] if row else "").split(",")) - {""}
    todo = sorted({"%s:%d" % (str(c).zfill(6), int(rd)) for c, rd in rows} - done)
    if not todo:
        log("[v2] ROE 零散行补全: 指定行均已迁移过, 跳过(幂等)")
        return 0
    pairs = [tuple(x.split(":")) for x in todo]
    params = [v for pair in pairs for v in (pair[0], int(pair[1]))]
    where = "(%s) AND roe IS NOT NULL" % " OR ".join(["(code=? AND report_date=?)"] * len(pairs))
    n = pit_conn.execute("SELECT COUNT(*) FROM %s WHERE %s" % (TBL_PIT_V2, where), params).fetchone()[0]
    if expect is not None and n != expect:
        log("[v2] ROE 零散行补全: 待改写 %d 行与预期 %d 行不符, 不做改动(exit 5)" % (n, expect))
        raise SystemExit(5)
    cur = pit_conn.execute("UPDATE %s SET roe = roe / 100.0 WHERE %s" % (TBL_PIT_V2, where), params)
    pit_conn.execute("INSERT OR REPLACE INTO build_meta VALUES (?, ?)",
                     (key, ",".join(sorted(done | set(todo)))))
    pit_conn.commit()
    log("[v2] ROE 零散行补全迁移: 本次改写 %d 行(%s; 幂等, 重复运行应跳过)"
        % (cur.rowcount, ",".join(todo)))
    return cur.rowcount


'''

PATCHES = [
    ("def selftest_v2() -> int:\n", ROWS_FN + "def selftest_v2() -> int:\n"),
    ('    ap.add_argument("--expect", type=int, default=None,\n'
     '                    help="--roe-residue 必填: 预期改写行数, 不符则不写并 exit 5")\n',
     '    ap.add_argument("--expect", type=int, default=None,\n'
     '                    help="--roe-residue/--roe-rows 必填: 预期改写行数, 不符则不写并 exit 5")\n'
     '    ap.add_argument("--roe-rows", default=None, metavar="CODE:RD,...",\n'
     '                    help="v2: 对已用独立标尺确认为百分数口径的零散行(逗号分隔 代码:报告期)除以 100, 不重建任何分区")\n'),
    ("        if a.roe_residue:\n",
     "        if a.roe_rows:\n"
     "            if a.expect is None:\n"
     '                ap.error("--roe-rows 必须同时给出 --expect(预期改写行数)")\n'
     "            _c = sqlite3.connect(PIT_DB)\n"
     "            _c.executescript(CREATE_SQL_V2)\n"
     "            _c.executescript(META_SQL)\n"
     '            migrate_roe_rows(_c, [tuple(x.split(":")) for x in a.roe_rows.split(",")], expect=a.expect)\n'
     "            _c.close()\n"
     "        elif a.roe_residue:\n"),
]


def ro(path):
    return sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True, timeout=120)


def load(path, t=TBL):
    c = ro(path)
    d = pd.read_sql_query('SELECT * FROM "%s"' % t, c)
    c.close()
    if "code" in d.columns:
        d["code"] = d["code"].astype(str).str.zfill(6)
        d["report_date"] = d["report_date"].astype(int)
    return d


def eq(a, b):
    both_na = a.isna() & b.isna()
    if a.dtype == object or b.dtype == object:
        e = (a.astype(str) == b.astype(str)).to_numpy()
    else:
        e = np.isclose(pd.to_numeric(a).fillna(0.0).to_numpy(float),
                       pd.to_numeric(b).fillna(0.0).to_numpy(float), rtol=1e-12, atol=0.0)
    return pd.Series(e, index=a.index) | both_na


def full_check(new, bk, div100=True):
    """全库逐行: div100=True 时 roe 应等于 原始备份值/100(受损两分区 + 3 行零散遗留) 或 原始备份值;
    div100=False 时两边直接比对(用于保护闸与"生产库未变"检查)。其余列始终要求零差异。"""
    m = bk.merge(new, on=["code", "report_date"], how="outer", suffixes=("_bk", "_n"), indicator=True)
    a, b = m["roe_bk"].astype(float), m["roe_n"].astype(float)
    aff = m["report_date"].isin(PARTS) if div100 else pd.Series(False, index=m.index)
    for code, rd in (ROWS if div100 else ()):
        aff = aff | ((m["code"] == code) & (m["report_date"] == rd))
    want = pd.Series(np.where(aff, a / 100.0, a), index=m.index)
    same = (a.isna() & b.isna()) | eq(b, want)
    cd = {c: int((~eq(m[c + "_bk"], m[c + "_n"])).sum()) for c in bk.columns if c not in ("code", "report_date", "roe")}
    return dict(rows=int(len(new)), keys_one2one=bool(len(m) == len(bk) == len(new) and (m["_merge"] == "both").all()),
                roe_as_expected=int(same.sum()), roe_not_as_expected=int((~same).sum()), other_col_diffs={k: v for k, v in cd.items() if v})


def yardstick(db):
    """2023 起报告中『算不出比值且 ROE 有值』的行里, 与主库任一重复值相等(百分数口径)且不等于其 /100 的行数。"""
    c = ro(db)
    x = pd.read_sql_query("SELECT code,report_date,roe,eps,bps,ref_close FROM %s" % TBL, c)
    c.close()
    x = x[(x["report_date"] >= 20230101) & x["roe"].notna() & ~(x["eps"].notna() & (x["bps"] > 0) & (x["ref_close"] > 0))]
    c = ro(MAIN_DB)
    mall = pd.read_sql_query("SELECT code, report_date, roe AS roe_main FROM stock_financial WHERE roe IS NOT NULL AND report_date>=20230101", c)
    c.close()
    mall["code"] = mall["code"].astype(str).str.zfill(6)
    mm = x.merge(mall, on=["code", "report_date"], how="left")
    has = mm["roe_main"].notna() & (mm["roe_main"] != 0)
    p, v = pd.to_numeric(mm["roe"], errors="coerce").astype(float), pd.to_numeric(mm["roe_main"], errors="coerce").astype(float)
    lp = has & np.isclose(p, v, rtol=1e-9, atol=0.0)
    ld = has & np.isclose(p, v / 100.0, rtol=1e-9, atol=0.0)
    agg = mm.assign(lp=lp, ld=ld).groupby(["code", "report_date"]).agg(lp=("lp", "max"), ld=("ld", "max")).reset_index()
    return int((agg["lp"] & ~agg["ld"]).sum())


def main():
    t0 = time.time()
    bk = open(os.path.join(ZC, "reports", "PIT_ROE_FIX_BACKUP_20261126.txt"), encoding="utf-8").read().split("backup=")[1].split("\n")[0].strip()
    tmp = tempfile.mkdtemp(prefix="pit_roe_rows_")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    keys = ("ROE", "断言C", "[v2自测] 完成", "增量续跑", "完成:", "FAIL", "Traceback", "rror", "usage")

    def stage(name):
        db = os.path.join(tmp, name)
        s = ro(PIT_DB)
        d = sqlite3.connect(db)
        s.backup(d)
        d.close()
        s.close()
        src = open(BUILDER, encoding="utf-8", newline="").read().replace("\r\n", "\n")
        for i, (old, new) in enumerate(PATCHES, 1):
            if src.count(old) != 1:
                raise SystemExit("[FAIL] 补丁 %d 的锚点命中 %d 次(应为 1)" % (i, src.count(old)))
            src = src.replace(old, new)
        if src.count(PIT_LINE) != 1 or "zcodesj\\factor_pit.db" in src.replace(PIT_LINE, ""):
            raise SystemExit("[FAIL] 未唯一定位 PIT_DB 或副本仍指向生产库")
        bp = os.path.join(tmp, "builder_%s.py" % name)
        open(bp, "w", encoding="utf-8", newline="").write(src.replace(PIT_LINE, 'PIT_DB = r"%s"' % db.replace("\\", "/")))
        return db, bp

    def run(bp, *args):
        r = subprocess.run([sys.executable, bp, *args], cwd=tmp, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env, timeout=2400)
        return r.returncode, [x for x in (r.stdout + r.stderr).strip().splitlines() if any(k in x for k in keys)]

    bk_v2, prod_v2 = load(bk), load(PIT_DB)
    res = {"built_at": time.strftime("%F %T")}
    db1, b1 = stage("copy_rows.db")
    rc1, log1 = run(b1, "--v2", "--roe-rows", ROWS_ARG, "--expect", "3")
    c1 = full_check(load(db1), bk_v2)
    y1 = yardstick(db1)
    rc2, log2 = run(b1, "--v2", "--roe-rows", ROWS_ARG, "--expect", "3")
    c2 = full_check(load(db1), bk_v2)
    marker = ro(db1).execute("SELECT key, value FROM build_meta WHERE key LIKE 'v2_roe_rows%'").fetchall()
    db2, b2 = stage("copy_guard.db")
    rc3, log3 = run(b2, "--v2", "--roe-rows", ROWS_ARG, "--expect", "9")
    c3 = full_check(load(db2), prod_v2, div100=False)
    rc4, log4 = run(b2, "--v2", "--roe-rows", ROWS_ARG)
    db3, b3 = stage("copy_regular.db")
    rc5, log5 = run(b3, "--v2")
    c5 = full_check(load(db3), bk_v2)
    res.update(run1=dict(rc=rc1, log=log1, check=c1, yardstick_pct_rows_after=y1), run2_idempotent=dict(rc=rc2, same=(c2 == c1 and y1 == yardstick(db1))),
               marker=marker, guard_expect=dict(rc=rc3, log=log3, unchanged=(c3["roe_not_as_expected"] == 0 and not c3["other_col_diffs"])),
               guard_missing_expect=dict(rc=rc4, log=log4), regular_v2=dict(rc=rc5, check=c5, log=log5[-4:]),
               yardstick_before=yardstick(PIT_DB), production_untouched=(full_check(load(PIT_DB), prod_v2, div100=False)["roe_not_as_expected"] == 0 and not full_check(load(PIT_DB), prod_v2, div100=False)["other_col_diffs"]),
               elapsed_sec=round(time.time() - t0, 1))
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("正常执行: rc=%d | %s" % (rc1, [x for x in log1 if "零散行" in x]))
    print("   全库核对(对最初备份): 行 %d | roe 符合预期 %d | 不符 %d | 其余列差异 %s | 键一一对应 %s | 主库标尺下仍为百分数口径的行: %d → %d" % (
        c1["rows"], c1["roe_as_expected"], c1["roe_not_as_expected"], c1["other_col_diffs"] or "无", c1["keys_one2one"], res["yardstick_before"], y1))
    print("第二次(幂等): rc=%d | %s | 结果不变 %s | 标记 %s" % (rc2, [x for x in log2 if "零散行" in x], res["run2_idempotent"]["same"], marker))
    print("闸-行数不符: rc=%d | %s | 未改动 %s" % (rc3, [x for x in log3 if "零散行" in x], res["guard_expect"]["unchanged"]))
    print("闸-缺预期行数: rc=%d | %s" % (rc4, log4[-1:]))
    print("例行增量路径不受影响: rc=%d | 全库不符预期 %d 行(应为 3 = 这 3 行只有 --roe-rows 能修) | 其余列差异 %s" % (rc5, c5["roe_not_as_expected"], sorted(c5["other_col_diffs"])))
    print("生产库未被触碰: %s | 耗时 %.0fs | 落 %s" % (res["production_untouched"], res["elapsed_sec"], OUT))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
