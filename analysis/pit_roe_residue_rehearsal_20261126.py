#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""pit_roe_residue_rehearsal_20261126.py — ROE 量纲修复·遗留行补全方案·副本演练(生产全程只读)
================================================================================
背景(SOP 三百七十一⑦): 2026-11-26 02:36 的就地归一只覆盖行级识别式(roe÷(EPS/BPS) 落在 100±5)可判定的
10,658 行; 两个受损报告期(20260630/20260930)另有 468 行因 eps/bps/ref_close 缺失算不出比值而原样未动,
其中 ROE 有值的 367 行经主库标尺(stock_financial.roe, 百分数口径)逐行比对确认仍是百分数口径。

补全方案(本件在临时副本上完整演练, 不写任何生产文件):
  1. 构建器生成端: 行级规则升级为「行级 + 分区级」——可判定行中百分数口径占比 >= 90% 且可判定行 >= 200 时,
     判定整个报告期为百分数口径, 对全部行(除明显为小数口径者)归一; 否则维持行级规则。
  2. 构建器新增 migrate_roe_residue(): 对显式指定的(已确认百分数口径的)报告期, 把行级规则无法判定的行
     除以 100; 必须给出预期行数(--expect), 不符则不写并 exit 5; 完成情况记入 build_meta 保证幂等。
  3. 仍只改 roe 一列(+ build_meta 一行迁移标记), 不重建任何分区。

演练内容:
  A. 迁移: 副本(现行生产状态) + 补丁后的构建器副本  --v2 --roe-residue 20260630,20260930 --expect 367
     -> 与修复前备份逐行比对: 全库每一行 roe 都应等于「备份值/100(受损两分区) 或 备份值(其余)」;
        第二次运行跳过(幂等); --expect 不符时不写并 exit 5; 缺 --expect 时报错退出。
  B. 例行增量路径: 新副本 --v2 -> 最新报告期按分区级规则整体归一(旧分区的遗留行仍需 A 步补全)。
  C. 生成端函数直测: 对 6 个报告期直接调用 extract_partition_v2, 核对口径判定与归一行数。
产物 reports/PIT_ROE_RESIDUE_REHEARSAL_20261126.json。用法: python -I analysis/pit_roe_residue_rehearsal_20261126.py
"""
from __future__ import annotations

import importlib.util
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
OUT = os.path.join(ZC, "reports", "PIT_ROE_RESIDUE_REHEARSAL_20261126.json")
TBL = "stock_factors_fundamental_pit_v2"
PARTS = (20260630, 20260930)
EXPECT = 367
PIT_LINE = 'PIT_DB = r"D:\\zcodesj\\factor_pit.db"'
OTHER_TABLES = ["sqlite_stat1", "stock_factors_fundamental_pit_v1_deprecated"]

OLD_BLOCK = r'''    # 2026-11-26 ROE 量纲自校正归一(SOP 三百六十九): Phase4 自 2026-07-03 起把 roe 原样(百分数)
    # 落库, 2026-08-24 口径回归未覆盖该列。按定义 ROE=EPS/BPS(EPS=eps列(E/P)×ref_close, BPS=bps)。
    # 仅当比值落在 100±ROE_PCT_TOL 内才除以 100, 其余原样保留(历史约三成行该比值偏离 1,
    # 不可用公式重定义 roe); 上游一旦改正为小数口径, 本步自动不再触发。
    with np.errstate(divide="ignore", invalid="ignore"):
        _ident = snap["eps"] * snap["ref_close"] / snap["bps"]
        _ratio = snap["roe"] / _ident
        _is_pct = np.isfinite(_ratio) & ((_ratio - 100.0).abs() <= ROE_PCT_TOL)
    dec["roe_pct_normalized"] = int(_is_pct.sum())
    snap["roe"] = np.where(_is_pct, snap["roe"] / 100.0, snap["roe"])
'''

NEW_BLOCK = r'''    # 2026-11-26 ROE 量纲自校正归一(SOP 三百六十九/三百七十一): Phase4 自 2026-07-03 起把 roe 原样
    # (百分数)落库, 2026-08-24 口径回归未覆盖该列。按定义 ROE=EPS/BPS(EPS=eps列(E/P)×ref_close, BPS=bps)。
    # 行级规则: 比值落在 100±ROE_PCT_TOL 内才除以 100, 其余原样保留(历史约三成行该比值偏离 1,
    # 不可用公式重定义 roe); 上游一旦改正为小数口径, 本步自动不再触发。
    # 分区级规则(2026-11-26 补全): eps/bps/ref_close 缺失的行算不出比值, 行级规则覆盖不到(实证: 受损
    # 两分区 468 行不可判定, 其中 367 行仍为百分数口径)。口径是整个报告期的属性: 可判定行中百分数口径
    # 占比>=ROE_UNIT_PCT_SHARE 且可判定行数>=ROE_UNIT_MIN_ROWS 时, 整个分区(除明显为小数口径的行)一并归一。
    with np.errstate(divide="ignore", invalid="ignore"):
        _ident = snap["eps"] * snap["ref_close"] / snap["bps"]
        _ratio = snap["roe"] / _ident
        _comp = np.isfinite(_ratio) & (_ident > 0)
        _is_pct = _comp & ((_ratio - 100.0).abs() <= ROE_PCT_TOL)
        _is_dec = _comp & ((_ratio - 1.0).abs() <= 0.05)
    _n_comp, _n_pct = int(_comp.sum()), int(_is_pct.sum())
    _part = _n_comp >= ROE_UNIT_MIN_ROWS and _n_pct >= ROE_UNIT_PCT_SHARE * _n_comp
    _norm = ((~_is_dec) & snap["roe"].notna()) if _part else _is_pct   # 分区级整体归一 / 行级只认逐行证据
    dec["roe_unit_rule"] = "partition" if _part else "row"
    dec["roe_unit_computable"] = _n_comp
    dec["roe_pct_normalized"] = int(_norm.sum())
    snap["roe"] = np.where(_norm, snap["roe"] / 100.0, snap["roe"])
'''

RESIDUE_FN = r'''def migrate_roe_residue(pit_conn: sqlite3.Connection, partitions, expect: int | None = None) -> int:
    """ROE 量纲遗留行补全迁移(2026-11-26, SOP 三百七十一; 一次性, 幂等, 只改 roe 列 + build_meta 一行标记)。

    对已确认为百分数口径的报告期(显式传入; 依据=修复前备份中该分区可判定行 100% 为百分数口径), 把行级
    规则无法判定的行(eps/bps/ref_close 缺失或非正)除以 100。行级规则对这些行没有判别力, 无法靠取值识别
    "是否已迁移", 故以 build_meta 的 v2_roe_residue_migrated_partitions 记录已完成报告期来保证幂等。
    expect 给定时, 待改写行数与预期不符则不写并 exit 5。
    """
    key = "v2_roe_residue_migrated_partitions"
    row = pit_conn.execute("SELECT value FROM build_meta WHERE key=?", (key,)).fetchone()
    done = set((row[0] if row else "").split(",")) - {""}
    todo = sorted({str(int(p)) for p in partitions} - done)
    if not todo:
        log("[v2] ROE 遗留行补全: 指定报告期均已迁移过, 跳过(幂等)")
        return 0
    # COALESCE 不可省: eps 非空而 bps 为空时括号内为 NULL(既非真也非假), NOT(NULL) 仍是 NULL, 该行会被
    # 静默漏选(2026-11-26 首次演练被 --expect 闸拦下: 354 行 vs 367 行)。
    where = ("report_date IN (%s) AND roe IS NOT NULL "
             "AND NOT COALESCE(eps IS NOT NULL AND bps > 0 AND ref_close > 0, 0)" % ",".join(todo))
    n = pit_conn.execute("SELECT COUNT(*) FROM %s WHERE %s" % (TBL_PIT_V2, where)).fetchone()[0]
    if expect is not None and n != expect:
        log("[v2] ROE 遗留行补全: 待改写 %d 行与预期 %d 行不符, 不做改动(exit 5)" % (n, expect))
        raise SystemExit(5)
    cur = pit_conn.execute("UPDATE %s SET roe = roe / 100.0 WHERE %s" % (TBL_PIT_V2, where))
    pit_conn.execute("INSERT OR REPLACE INTO build_meta VALUES (?, ?)",
                     (key, ",".join(sorted(done | set(todo)))))
    pit_conn.commit()
    log("[v2] ROE 遗留行补全迁移: 本次改写 %d 行(报告期 %s; 幂等, 重复运行应跳过)"
        % (cur.rowcount, ",".join(todo)))
    return cur.rowcount


'''

PATCHES = [
    ("ROE_PCT_TOL = 5.0   # ROE 量纲自校正: roe÷(EPS/BPS) 落在 100±5 内判为百分数口径\n",
     "ROE_PCT_TOL = 5.0   # ROE 量纲自校正: roe÷(EPS/BPS) 落在 100±5 内判为百分数口径\n"
     "ROE_UNIT_MIN_ROWS = 200      # 分区级口径推断的最少可判定行数\n"
     "ROE_UNIT_PCT_SHARE = 0.90    # 可判定行中百分数口径占比达到此值 -> 整个分区按百分数口径处理\n"),
    (OLD_BLOCK, NEW_BLOCK),
    ("def selftest_v2() -> int:\n", RESIDUE_FN + "def selftest_v2() -> int:\n"),
    ('    ap.add_argument("--roe-only", action="store_true",\n'
     '                    help="v2: 仅执行 ROE 量纲归一迁移并自测, 不重建任何分区")\n',
     '    ap.add_argument("--roe-only", action="store_true",\n'
     '                    help="v2: 仅执行 ROE 量纲归一迁移并自测, 不重建任何分区")\n'
     '    ap.add_argument("--roe-residue", default=None, metavar="RD1,RD2",\n'
     '                    help="v2: 对已确认为百分数口径的报告期(逗号分隔)补全行级规则无法判定的行, 不重建任何分区")\n'
     '    ap.add_argument("--expect", type=int, default=None,\n'
     '                    help="--roe-residue 必填: 预期改写行数, 不符则不写并 exit 5")\n'),
    ("    if a.v2:\n        if a.roe_only:\n",
     "    if a.v2:\n"
     "        if a.roe_residue:\n"
     "            if a.expect is None:\n"
     '                ap.error("--roe-residue 必须同时给出 --expect(预期改写行数)")\n'
     "            _c = sqlite3.connect(PIT_DB)\n"
     "            _c.executescript(CREATE_SQL_V2)\n"
     "            _c.executescript(META_SQL)\n"
     "            migrate_roe_residue(_c, a.roe_residue.split(\",\"), expect=a.expect)\n"
     "            _c.close()\n"
     "        elif a.roe_only:\n"),
]


def ro(path):
    return sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True, timeout=120)


def load(path, t=TBL):
    c = ro(path)
    d = pd.read_sql_query('SELECT * FROM "%s"' % t, c)
    c.close()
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


def full_check(new, bk, div100_parts=PARTS):
    """全库逐行核对。div100_parts=受损两分区时: roe 应等于 备份值/100(受损分区) 或 备份值(其余);
    div100_parts=() 时: 直接比对两边完全相等。其余列始终要求零差异。"""
    m = bk.merge(new, on=["code", "report_date"], how="outer", suffixes=("_bk", "_n"), indicator=True)
    a, b = m["roe_bk"].astype(float), m["roe_n"].astype(float)
    aff = m["report_date"].isin(list(div100_parts))
    want = pd.Series(np.where(aff, a / 100.0, a), index=m.index)
    same = (a.isna() & b.isna()) | eq(b, want)
    cd = {c: int((~eq(m[c + "_bk"], m[c + "_n"])).sum())
          for c in bk.columns if c not in ("code", "report_date", "roe")}
    bad = m[~same]
    return dict(rows=len(new), keys_one2one=bool(len(m) == len(bk) == len(new) and (m["_merge"] == "both").all()),
                roe_as_expected=int(same.sum()), roe_not_as_expected=int((~same).sum()),
                roe_not_as_expected_by_rd={int(k): int(v) for k, v in bad.groupby("report_date").size().items()},
                other_col_diffs={k: v for k, v in cd.items() if v})


def thash(path, t):
    c = ro(path)
    h, n = __import__("hashlib").sha256(), 0
    for row in c.execute('SELECT * FROM "%s" ORDER BY rowid' % t):
        h.update(repr(row).encode("utf-8"))
        n += 1
    c.close()
    return n, h.hexdigest()[:16]


def main():
    t0 = time.time()
    bk = open(os.path.join(ZC, "reports", "PIT_ROE_FIX_BACKUP_20261126.txt"), encoding="utf-8").read().split("backup=")[1].split("\n")[0].strip()
    tmp = tempfile.mkdtemp(prefix="pit_roe_residue_")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    def stage(name):
        """新建生产库副本 + 应用补丁并指向该副本的构建器副本。"""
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
        keys = ("ROE", "断言", "[v2自测]", "增量续跑", "[v2][", "完成", "FAIL", "Traceback", "rror", "usage")
        return r.returncode, [x for x in (r.stdout + r.stderr).strip().splitlines() if any(k in x for k in keys)]

    res = {"built_at": time.strftime("%F %T"), "expect": EXPECT}
    bk_v2, prod_v2 = load(bk), load(PIT_DB)
    base_other = {t: thash(PIT_DB, t) for t in OTHER_TABLES}
    builder_mtime0 = os.path.getmtime(BUILDER)
    # ---- A. 迁移 ----
    db1, b1 = stage("copy_residue.db")
    rc1, log1 = run(b1, "--v2", "--roe-residue", "20260630,20260930", "--expect", "367")
    c1 = full_check(load(db1), bk_v2)
    rc2, log2 = run(b1, "--v2", "--roe-residue", "20260630,20260930", "--expect", "367")
    c2 = full_check(load(db1), bk_v2)
    mc = ro(db1)
    meta1 = dict(mc.execute("SELECT key, value FROM build_meta WHERE key LIKE 'v2_roe%'").fetchall())
    mc.close()
    db2, b2 = stage("copy_guard.db")
    rc3, log3 = run(b2, "--v2", "--roe-residue", "20260630,20260930", "--expect", "999")
    c3 = full_check(load(db2), prod_v2, div100_parts=())   # 与现行生产库直接比对(闸生效时应完全相同)
    rc4, log4 = run(b2, "--v2", "--roe-residue", "20260630,20260930")
    res["A_migrate"] = dict(run1=dict(rc=rc1, log=log1, check=c1), run2_idempotent=dict(rc=rc2, log=log2, same_as_run1=(c2 == c1)),
                            build_meta_marker=meta1, other_tables_same={t: (thash(db1, t) == base_other[t]) for t in OTHER_TABLES},
                            guard_expect_mismatch=dict(rc=rc3, log=log3, unchanged=(c3["roe_not_as_expected"] == 0 and not c3["other_col_diffs"])),
                            guard_missing_expect=dict(rc=rc4, log=log4))
    # ---- B. 例行增量路径 ----
    db3, b3 = stage("copy_regular.db")
    rc5, log5 = run(b3, "--v2")
    c5 = full_check(load(db3), bk_v2)
    res["B_regular_v2"] = dict(rc=rc5, log=log5[-8:], check=c5)
    # ---- C. 生成端函数直测 ----
    spec = importlib.util.spec_from_file_location("bf_copy", b3)
    bf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bf)
    mc = sqlite3.connect("file:%s?mode=ro" % MAIN_DB, uri=True, timeout=120)
    direct = []
    for rd in (20240630, 20250930, 20251231, 20260331, 20260630, 20260930):
        snap, dec = bf.extract_partition_v2(mc, rd, bf.pit_avail_date(rd), use_guard=True)
        nn = int(snap["roe"].notna().sum()) if len(snap) else 0
        direct.append(dict(rd=rd, rows=int(len(snap)), roe_nonnull=nn, rule=dec.get("roe_unit_rule"),
                           computable=dec.get("roe_unit_computable"), normalized=dec.get("roe_pct_normalized")))
    mc.close()
    res["C_direct"] = direct
    end = full_check(load(PIT_DB), prod_v2, div100_parts=())   # 生产库结束时 vs 起跑时: 应完全相同
    res["production_untouched"] = dict(v2_unchanged=(end["roe_not_as_expected"] == 0 and not end["other_col_diffs"]),
                                       other_tables_same={t: (thash(PIT_DB, t) == base_other[t]) for t in OTHER_TABLES},
                                       builder_unchanged=(os.path.getmtime(BUILDER) == builder_mtime0))
    res["elapsed_sec"] = round(time.time() - t0, 1)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    A, B = res["A_migrate"], res["B_regular_v2"]
    print("A 迁移: rc=%d | %s" % (rc1, [x for x in log1 if "遗留行" in x]))
    print("   全库核对: 行 %d | roe 符合预期 %d | 不符 %d %s | 其余列差异 %s | 键一一对应 %s" % (c1["rows"], c1["roe_as_expected"], c1["roe_not_as_expected"], c1["roe_not_as_expected_by_rd"], c1["other_col_diffs"] or "无", c1["keys_one2one"]))
    print("   第二次(幂等): rc=%d %s | 结果不变 %s | build_meta 标记 %s | 其他表不变 %s" % (rc2, [x for x in log2 if "遗留行" in x], A["run2_idempotent"]["same_as_run1"], meta1, A["other_tables_same"]))
    print("   闸-预期行数不符: rc=%d %s | 未改动 %s" % (rc3, [x for x in log3 if "遗留行" in x], A["guard_expect_mismatch"]["unchanged"]))
    print("   闸-缺预期行数: rc=%d %s" % (rc4, log4[-1:]))
    print("B 例行增量路径: rc=%d" % rc5)
    for x in log5[-6:]:
        print("   ", x[:170])
    print("   全库核对: roe 不符预期 %d %s | 其余列差异 %s" % (c5["roe_not_as_expected"], c5["roe_not_as_expected_by_rd"], c5["other_col_diffs"]))
    print("C 生成端直测(报告期 | 行数 | roe非空 | 可判定 | 口径规则 | 归一行数):")
    for d in direct:
        print("   %d | %5d | %5d | %5s | %-9s | %5d" % (d["rd"], d["rows"], d["roe_nonnull"], d["computable"], d["rule"], d["normalized"]))
    pu = res["production_untouched"]
    print("生产库与生产构建器未被触碰: 库内容不变=%s 其他表不变=%s 构建器不变=%s | 耗时 %.0fs | 落 %s" % (
        pu["v2_unchanged"], all(pu["other_tables_same"].values()), pu["builder_unchanged"], res["elapsed_sec"], OUT))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
