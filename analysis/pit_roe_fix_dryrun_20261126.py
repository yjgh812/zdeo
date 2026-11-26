#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""pit_roe_fix_dryrun_20261126.py — 财务因子库 ROE 量纲修复·副本演练（生产全程只读）
================================================================================
背景(SOP 三百六十九): factor_pit.db v2 的 roe 列在 2026 中报/三季报分区为百分数口径(共 10,658 行),
其余报告期为小数口径; 根因在夜间链 Phase4(另一 owner 目录), PIT 构建器原样透传。

方案要点(2026-11-26 首次演练后修订): **不重建分区, 只就地归一 roe 一列**。
  首次演练(重建 20260630 起的分区)暴露: 被新报告期取代的旧分区, 落地守卫的参考截面(分区最后 5 个
  交易日)只剩个别股票而失真, 重建会使快照日漂移(中报分区 20260904→20260901), 连带约 5,400 行的
  ep/bp/eps/sps 变化——ep/bp 是在产 bp_ep 信号腿的因子, 不可借修 roe 之名改动。
  故改为构建器自带的迁移步骤: 对已落库行, 凡 roe/(eps×ref_close/bps) 落在 100±5 内者除以 100,
  其他列一律不动; 同时在新分区生成处加同一归一(治后续), 自测加断言C(防复发)。

本件在临时副本上完整演练, 不写任何生产文件:
  1. SQLite 在线备份 API 把生产 factor_pit.db 复制到临时目录;
  2. 构建器复制到临时目录并打补丁(与正式修复逐字相同, 每个锚点必须恰好命中 1 次):
     a. 常量 ROE_PCT_TOL; b. extract_partition_v2 内的生成期归一;
     c. migrate_roe_units(): 幂等就地迁移, 每次常规 v2 构建前自动执行;
     d. --roe-only 选项: 只执行迁移并自测, 不重建任何分区;
     e. selftest_v2 断言C: 全表不得残留百分数口径的 roe(此前自测对 roe 无任何断言);
  3. 在副本上执行 `构建器副本 --v2 --roe-only` 两次(第二次验证幂等, 应改写 0 行);
  4. 逐分区逐列比对 副本(修复后) 对 生产库(修复前)。
产物 reports/PIT_ROE_FIX_DRYRUN_20261126.json。用法: python -I analysis/pit_roe_fix_dryrun_20261126.py

[2026-11-26 02:36 起] 生产构建器已打上本文件的 7 处补丁并完成生产修复(SOP 三百六十九/三百七十一), 本脚本作为
演练记录保留: 对已打补丁的构建器原样重跑, 会在补丁锚点校验处 fail-closed 退出(锚点命中 0 次), 属预期而非故障;
如需复演, 请取 git 历史版本(提交 a6d94e88 及更早)的构建器。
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
OUT = os.path.join(ZC, "reports", "PIT_ROE_FIX_DRYRUN_20261126.json")
TBL = "stock_factors_fundamental_pit_v2"
AFFECTED = (20260630, 20260930)
PIT_LINE = 'PIT_DB = r"D:\\zcodesj\\factor_pit.db"'

NORM_BLOCK = r'''    # 2026-11-26 ROE 量纲自校正归一(SOP 三百六十九): Phase4 自 2026-07-03 起把 roe 原样(百分数)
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

MIGRATE_FN = r'''def migrate_roe_units(pit_conn: sqlite3.Connection) -> int:
    """ROE 量纲归一迁移(2026-11-26, SOP 三百六十九; 幂等, 就地, 只改 roe 列)。

    对已落库的 v2 行, 凡 roe/(eps×ref_close/bps) 落在 100±ROE_PCT_TOL 内者除以 100。
    不重新派生其他列: 被新报告期取代的旧分区, 落地守卫的参考截面(分区最后 5 个交易日)只剩个别
    股票而失真, 重建会使快照日漂移并改动 ep/bp 等在产因子(2026-11-26 副本演练实证)。
    """
    cur = pit_conn.execute(
        "UPDATE %s SET roe = roe / 100.0 "
        "WHERE bps > 0 AND ref_close > 0 AND eps IS NOT NULL AND roe IS NOT NULL "
        "AND ABS(roe / (eps * ref_close / bps) - 100.0) <= %s" % (TBL_PIT_V2, ROE_PCT_TOL))
    pit_conn.commit()
    n = cur.rowcount if cur.rowcount is not None else -1
    log("[v2] ROE 量纲归一迁移: 本次改写 %s 行(幂等, 重复运行应为 0)" % format(n, ","))
    return n


'''

PATCHES = [
    ("def extract_partition_v2(main_conn: sqlite3.Connection, rd: int,\n",
     "ROE_PCT_TOL = 5.0   # ROE 量纲自校正: roe÷(EPS/BPS) 落在 100±5 内判为百分数口径\n\n\n"
     "def extract_partition_v2(main_conn: sqlite3.Connection, rd: int,\n"),
    ('snap["sp"] * snap["ref_close"], np.nan)\n    snap["report_date"] = rd\n'
     '    snap["pit_avail_date"] = pa\n    ndays = df.groupby("code")["d"].count()\n',
     'snap["sp"] * snap["ref_close"], np.nan)\n' + NORM_BLOCK +
     '    snap["report_date"] = rd\n    snap["pit_avail_date"] = pa\n'
     '    ndays = df.groupby("code")["d"].count()\n'),
    ("def selftest_v2() -> int:\n", MIGRATE_FN + "def selftest_v2() -> int:\n"),
    ("    pit_conn.executescript(CREATE_SQL_V2)\n    pit_conn.executescript(META_SQL)\n",
     "    pit_conn.executescript(CREATE_SQL_V2)\n    pit_conn.executescript(META_SQL)\n"
     "    migrate_roe_units(pit_conn)   # 2026-11-26: 每次常规构建前先归一已落库行(幂等)\n"),
    ('    ap.add_argument("--selftest-v2", action="store_true",\n'
     '                    help="仅运行v2表自测(含2026Q1占位值回归断言)")\n',
     '    ap.add_argument("--selftest-v2", action="store_true",\n'
     '                    help="仅运行v2表自测(含2026Q1占位值回归断言)")\n'
     '    ap.add_argument("--roe-only", action="store_true",\n'
     '                    help="v2: 仅执行 ROE 量纲归一迁移并自测, 不重建任何分区")\n'),
    ("    if a.v2:\n        build_v2(rebuild=a.rebuild, use_guard=not a.no_guard)\n        return selftest_v2()\n",
     "    if a.v2:\n"
     "        if a.roe_only:\n"
     "            _c = sqlite3.connect(PIT_DB)\n"
     "            _c.executescript(CREATE_SQL_V2)\n"
     "            _c.executescript(META_SQL)\n"
     "            migrate_roe_units(_c)\n"
     "            _c.close()\n"
     "        else:\n"
     "            build_v2(rebuild=a.rebuild, use_guard=not a.no_guard)\n"
     "        return selftest_v2()\n"),
    ('        log("[v2自测] 完成")\n        return 0 if ok else 1\n',
     '        # 断言C(2026-11-26 ROE 量纲回归): 全表不得残留百分数口径的 roe\n'
     "        pct, = conn.execute(\n"
     '            "SELECT COUNT(*) FROM %s WHERE bps > 0 AND ref_close > 0 "\n'
     '            "AND eps IS NOT NULL AND roe IS NOT NULL "\n'
     '            "AND ABS(roe / (eps * ref_close / bps) - 100.0) <= %s" % (TBL_PIT_V2, ROE_PCT_TOL)).fetchone()\n'
     "        ok_c = (pct == 0)\n"
     '        log("  [v2断言C] 百分数口径 roe 残留行数: %d [%s]"\n'
     '            % (pct, "PASS" if ok_c else "FAIL"))\n'
     '        log("[v2自测] 完成")\n'
     "        return 0 if (ok and ok_c) else 1\n"),
]


def patch_builder(dst, pit_copy):
    raw = open(BUILDER, newline="", encoding="utf-8").read()
    crlf = "\r\n" in raw
    src = raw.replace("\r\n", "\n")
    for i, (old, new) in enumerate(PATCHES, 1):
        n = src.count(old)
        if n != 1:
            raise SystemExit("[FAIL] 补丁 %d 的锚点命中 %d 次(应为 1), 生产构建器可能已变动" % (i, n))
        src = src.replace(old, new)
    if src.count(PIT_LINE) != 1:
        raise SystemExit("[FAIL] 未唯一定位构建器的 PIT_DB 常量行")
    src = src.replace(PIT_LINE, 'PIT_DB = r"%s"' % pit_copy.replace("\\", "/"))
    if "zcodesj\\\\factor_pit.db" in src or "zcodesj\\factor_pit.db" in src:
        raise SystemExit("[FAIL] 补丁后副本仍指向生产库路径")
    open(dst, "w", newline="", encoding="utf-8").write(src.replace("\n", "\r\n") if crlf else src)


def ro(path):
    return sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True, timeout=120)


def same(a, b):
    both_nan = a.isna() & b.isna()
    if a.dtype == object or b.dtype == object:
        eq = (a.astype(str) == b.astype(str)).to_numpy()
    else:
        eq = np.isclose(pd.to_numeric(a).fillna(0.0).to_numpy(float),
                        pd.to_numeric(b).fillna(0.0).to_numpy(float), rtol=1e-12, atol=0.0)
    return pd.Series(eq, index=a.index) | both_nan


def col_diffs(m, cols):
    out = {}
    for c in cols:
        if c in ("code", "report_date", "_merge"):
            continue
        k = ~same(m[c + "_o"], m[c + "_n"])
        if int(k.sum()):
            out[c] = int(k.sum())
    return out


def latest_roe(df, T):
    d = df[df["pit_avail_date"] <= T].sort_values(["code", "pit_avail_date"]).groupby("code").tail(1)
    return d["roe"].astype(float)


def run_fix(builder_copy, tmp):
    r = subprocess.run([sys.executable, builder_copy, "--v2", "--roe-only"], cwd=tmp,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    keep = [x for x in (r.stdout or "").strip().splitlines()
            if any(k in x for k in ("ROE 量纲归一迁移", "断言", "[v2自测]", "FAIL", "Traceback", "Error"))]
    return r.returncode, keep, (r.stderr or "").strip().splitlines()[-5:]


def main():
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="pit_roefix_dryrun_")
    pit_copy = os.path.join(tmp, "factor_pit_copy.db")
    builder_copy = os.path.join(tmp, "build_factor_pit_dryrun.py")
    src, dst = ro(PIT_DB), sqlite3.connect(pit_copy)
    src.backup(dst)
    dst.close()
    src.close()
    patch_builder(builder_copy, pit_copy)
    rc1, log1, err1 = run_fix(builder_copy, tmp)      # 第一次: 应改写 10,658 行
    old = pd.read_sql_query("SELECT * FROM %s" % TBL, ro(PIT_DB))
    new = pd.read_sql_query("SELECT * FROM %s" % TBL, ro(pit_copy))
    rc2, log2, err2 = run_fix(builder_copy, tmp)      # 第二次: 幂等, 应改写 0 行
    for d in (old, new):
        d["code"] = d["code"].astype(str)
        d["report_date"] = d["report_date"].astype(int)
    m = old.merge(new, on=["code", "report_date"], how="outer", suffixes=("_o", "_n"), indicator=True)
    cols = list(old.columns)
    roe_o, roe_n = m["roe_o"].astype(float), m["roe_n"].astype(float)
    changed = ~same(roe_o, roe_n)
    normalized = changed & np.isclose(roe_n.fillna(0.0).to_numpy(float),
                                      (roe_o / 100.0).fillna(0.0).to_numpy(float), rtol=1e-9, atol=0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        for d in (old, new):
            ident = (d["eps"].astype(float) * d["ref_close"].astype(float) / d["bps"].astype(float)).replace([np.inf, -np.inf], np.nan)
            ratio = (d["roe"].astype(float) / ident).replace([np.inf, -np.inf], np.nan)
            d["_pct"] = ((ratio - 100.0).abs() <= 5.0) & ratio.notna()
            d["_dec"] = ((ratio - 1.0).abs() <= 0.02) & ratio.notna()
    T = 20261113
    aff_o, aff_n = old[old["report_date"].isin(AFFECTED)], new[new["report_date"].isin(AFFECTED)]
    res = dict(
        built_at=time.strftime("%F %T"), elapsed_sec=round(time.time() - t0, 1),
        run1=dict(rc=rc1, key_lines=log1, stderr_tail=err1), run2_idempotency=dict(rc=rc2, key_lines=log2, stderr_tail=err2),
        rows_old=int(len(old)), rows_new=int(len(new)), merged_rows=int(len(m)),
        merge_is_one_to_one=bool(len(m) == len(old) == len(new)),
        keys_only_in_old=int((m["_merge"] == "left_only").sum()), keys_only_in_new=int((m["_merge"] == "right_only").sum()),
        all_col_diffs_except_roe=col_diffs(m, [c for c in cols if c != "roe"]),
        roe_rows_changed=int(changed.sum()), roe_rows_exactly_divided_by_100=int(normalized.sum()),
        roe_rows_changed_otherwise=int((changed & ~normalized).sum()),
        roe_changed_rows_by_partition={int(k): int(v) for k, v in m[changed].groupby("report_date").size().items()},
        pct_unit_rows_before=int(old["_pct"].sum()), pct_unit_rows_after=int(new["_pct"].sum()),
        decimal_unit_share_in_affected_before=float(aff_o["_dec"].mean()), decimal_unit_share_in_affected_after=float(aff_n["_dec"].mean()),
        roe_gt_10pct_pass_rate_20261113_before=float((latest_roe(old, T) > 0.10).mean()),
        roe_gt_10pct_pass_rate_20261113_after=float((latest_roe(new, T) > 0.10).mean()),
    )
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for k, v in res.items():
        print("%-44s %s" % (k, v))
    print("\n落", OUT)
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if (rc1 == 0 and rc2 == 0) else 2


if __name__ == "__main__":
    sys.exit(main())
