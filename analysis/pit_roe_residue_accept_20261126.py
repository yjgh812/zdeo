#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""pit_roe_residue_accept_20261126.py — ROE 量纲遗留行补全·多标尺独立验收(生产库只读; 仅末尾做一次幂等复跑)
================================================================================
教训(SOP 三百七十一⑦): 第一轮验收的"残留=0"由修复规则本身定义, 属自证, 漏掉了规则判不了的 367 行。
本件不再让识别规则自己判卷, 用五把互相独立的尺子一起量:
  A. 全库逐行对【修复前原始备份】: 每一行 roe 应等于 原始值/100(受损两分区) 或 原始值(其余); 其余列零差异。
  H. 全库逐行对【补全前备份】:   应恰有 367 行变化且全部恰好除以 100; 其余列零差异。
  B. 主库标尺: 受损两分区全部 roe 有值行应等于 主库 stock_financial.roe(百分数)/100, 并按"原可判定/原不可判定"分开计。
  C. "算不出比值"的行逐条交代: 全库每个报告期这类行有多少; 以主库 stock_financial.roe 为标尺(2023 起的百分数时代,
     与任一重复值比较)判定其中仍为百分数口径的行——受损两分区内应为 0, 范围外的单列登记。
     (各报告期 |roe| 中位数比值仅作启发式参考: 小样本遇真实极端值会误报, 不参与判定。)
  D. 分布对比: 各报告期修复前后的中位数/极值/|roe|>1 行数。
  E/F. 其他表零变化(build_meta 仅新增一行迁移标记) + PRAGMA integrity_check。
  G. 重复运行应自动跳过且表内容不变。
产物 reports/PIT_ROE_RESIDUE_ACCEPT_20261126.json。用法: python -I analysis/pit_roe_residue_accept_20261126.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ZC = r"D:\zcodesj"
P = os.path.join(ZC, "factor_pit.db")
T = "stock_factors_fundamental_pit_v2"
PARTS = [20260630, 20260930]
EXPECT = 367
MAIN = "D:/workbuddyspace/factor_engine/data/dragon_quant.db"


def backup_path(txt):
    return open(os.path.join(ZC, "reports", txt), encoding="utf-8").read().split("backup=")[1].split("\n")[0].strip()


def ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True, timeout=120)


def load(p, t=T):
    c = ro(p)
    d = pd.read_sql_query('SELECT * FROM "%s"' % t, c)
    c.close()
    if "code" in d.columns and "report_date" in d.columns:
        d["code"] = d["code"].astype(str).str.zfill(6)
        d["report_date"] = d["report_date"].astype(int)
    return d


def thash(p, t):
    c = ro(p)
    h, n = hashlib.sha256(), 0
    for row in c.execute('SELECT * FROM "%s" ORDER BY rowid' % t):
        h.update(repr(row).encode("utf-8"))
        n += 1
    c.close()
    return n, h.hexdigest()


def eq(a, b):
    both_na = a.isna() & b.isna()
    if a.dtype == object or b.dtype == object:
        e = (a.astype(str) == b.astype(str)).to_numpy()
    else:
        e = np.isclose(pd.to_numeric(a).fillna(0.0).to_numpy(float),
                       pd.to_numeric(b).fillna(0.0).to_numpy(float), rtol=1e-12, atol=0.0)
    return pd.Series(e, index=a.index) | both_na


def col_diffs(m, ref_cols):
    out = {c: int((~eq(m[c + "_a"], m[c + "_b"])).sum()) for c in ref_cols}
    return {k: v for k, v in out.items() if v}


def dist(df):
    out = {}
    for rd, g in df.groupby("report_date"):
        r = g["roe"].astype(float).dropna()
        out[int(rd)] = dict(n=int(len(g)), nonnull=int(len(r)), median=round(float(r.median()), 4),
                            min=round(float(r.min()), 3), max=round(float(r.max()), 3), abs_gt_1=int((r.abs() > 1).sum()))
    return out


def main():
    b0 = backup_path("PIT_ROE_FIX_BACKUP_20261126.txt")        # 修复前原始备份
    b1 = backup_path("PIT_ROE_RESIDUE_BACKUP_20261126.txt")    # 补全前备份
    pre, now, mid = load(b0), load(P), load(b1)
    cols = [c for c in pre.columns if c not in ("code", "report_date", "roe")]
    R = {}
    # ---- A ----
    m = pre.rename(columns={c: c + "_a" for c in cols + ["roe"]}).merge(
        now.rename(columns={c: c + "_b" for c in cols + ["roe"]}), on=["code", "report_date"], how="outer", indicator=True)
    a, b = m["roe_a"].astype(float), m["roe_b"].astype(float)
    aff = m["report_date"].isin(PARTS)
    want = pd.Series(np.where(aff, a / 100.0, a), index=m.index)
    ok_roe = (a.isna() & b.isna()) | eq(b, want)
    R["A_vs_pre_fix_backup"] = dict(
        rows=int(len(now)), keys_one2one=bool(len(m) == len(pre) == len(now) and (m["_merge"] == "both").all()),
        partitions=int(now["report_date"].nunique()), roe_as_expected=int(ok_roe.sum()), roe_not_as_expected=int((~ok_roe).sum()),
        divided_rows_in_affected=int((aff & a.notna()).sum()), unchanged_rows_elsewhere=int((~aff).sum()), other_col_diffs=col_diffs(m, cols))
    # ---- H ----
    m2 = mid.rename(columns={c: c + "_a" for c in cols + ["roe"]}).merge(
        now.rename(columns={c: c + "_b" for c in cols + ["roe"]}), on=["code", "report_date"], how="outer", indicator=True)
    ch = ~eq(m2["roe_a"], m2["roe_b"])
    d100 = ch & eq(m2["roe_b"], m2["roe_a"].astype(float) / 100.0)
    R["H_vs_pre_residue_backup"] = dict(
        keys_one2one=bool((m2["_merge"] == "both").all() and len(m2) == len(mid) == len(now)), changed=int(ch.sum()),
        exactly_div100=int(d100.sum()), changed_otherwise=int((ch & ~d100).sum()),
        by_rd={int(k): int(v) for k, v in m2[ch].groupby("report_date").size().items()}, other_col_diffs=col_diffs(m2, cols))
    # ---- B ----
    c = ro(MAIN)
    mainf = pd.read_sql_query("SELECT code, report_date, roe AS roe_main FROM stock_financial WHERE report_date IN (20260630,20260930)", c)
    c.close()
    mainf["code"] = mainf["code"].astype(str).str.zfill(6)
    mainf["report_date"] = mainf["report_date"].astype(int)
    nn = now[now["report_date"].isin(PARTS) & now["roe"].notna()].merge(mainf, on=["code", "report_date"], how="left")
    comp = nn["eps"].notna() & (nn["bps"] > 0) & (nn["ref_close"] > 0)
    hit = nn["roe_main"].notna() & np.isclose(nn["roe"].astype(float), nn["roe_main"].astype(float) / 100.0, rtol=1e-9, atol=0.0)
    R["B_yardstick_main"] = dict(nonnull_rows=int(len(nn)), equal_main_div100=int(hit.sum()), not_equal=int((~hit).sum()),
                                 formerly_computable=dict(n=int(comp.sum()), equal=int(hit[comp].sum())),
                                 formerly_uncomputable=dict(n=int((~comp).sum()), equal=int(hit[~comp].sum())),
                                 stock_without_main_row=int(nn["roe_main"].isna().sum()))
    # ---- C ----
    x = now.copy()
    x["comp"] = x["eps"].notna() & (x["bps"] > 0) & (x["ref_close"] > 0)
    x["absroe"] = x["roe"].astype(float).abs()
    nc, cc = x[~x["comp"]], x[x["comp"]]
    ncv, ccv = nc[nc["roe"].notna()], cc[cc["roe"].notna()]
    st = pd.DataFrame({"n_nc": ncv.groupby("report_date").size(), "med_nc": ncv.groupby("report_date")["absroe"].median(),
                       "med_c": ccv.groupby("report_date")["absroe"].median()}).fillna(0.0)
    st["ratio"] = st["med_nc"] / st["med_c"].replace(0.0, np.nan)
    flagged = st[(st["n_nc"] >= 5) & (st["ratio"] > 10)]
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio_all = cc["roe"].astype(float) / (cc["eps"].astype(float) * cc["ref_close"].astype(float) / cc["bps"].astype(float))
    y = ncv[ncv["roa"].notna() & (ncv["roa"].astype(float).abs() > 0.005)]
    lev = y["roe"].astype(float).abs() / y["roa"].astype(float).abs()
    grp = np.where(y["report_date"].isin(PARTS), "受损两分区", "其余报告期")
    sec = {}
    for g in ("受损两分区", "其余报告期"):
        lg = lev[grp == g]
        sec[g] = dict(n=int(lg.size), share_abs_roe_over_50x_abs_roa=(float((lg > 50).mean()) if lg.size else None))
    R["C_uncomputable_accounting"] = dict(
        total_uncomputable=int(len(nc)), uncomputable_roe_null=int(nc["roe"].isna().sum()), uncomputable_roe_nonnull=int(len(ncv)),
        partitions_with_ratio_gap_over_10x=[int(k) for k in flagged.index],
        computable_rows_pct_unit_by_ratio=int((((ratio_all - 100).abs() <= 5) & ratio_all.notna()).sum()),
        affected_partitions={int(k): dict(n_nc_with_roe=int(st.loc[k, "n_nc"]), median_uncomputable=float(st.loc[k, "med_nc"]),
                                          median_computable=float(st.loc[k, "med_c"]), ratio=float(st.loc[k, "ratio"])) for k in PARTS},
        top5_ratio=[(int(k), int(st.loc[k, "n_nc"]), round(float(st.loc[k, "ratio"]), 2))
                    for k in st[st["n_nc"] >= 5].sort_values("ratio", ascending=False).index[:5]],
        secondary_roa_yardstick=sec)
    # 主库标尺判"算不出比值"的行(行级规则对它们无判别力)。stock_financial 有重复键, 故按"任一重复值命中"归类;
    # 2023 年前主库自身为小数口径(比值≈1 只说明两边同为小数), 故只在 2023 起的百分数时代里判。
    c = ro(MAIN)
    mall = pd.read_sql_query("SELECT code, report_date, roe AS roe_main FROM stock_financial WHERE roe IS NOT NULL", c)
    c.close()
    mall["code"] = mall["code"].astype(str).str.zfill(6)
    mall["report_date"] = mall["report_date"].astype(int)
    mm = ncv.merge(mall, on=["code", "report_date"], how="left")
    pm, mv = mm["roe"].astype(float), mm["roe_main"].astype(float)
    hasm = mv.notna() & (mv != 0)
    mm["like_pct"] = hasm & np.isclose(pm, mv, rtol=1e-9, atol=0.0)
    mm["like_dec"] = hasm & np.isclose(pm, mv / 100.0, rtol=1e-9, atol=0.0)
    agg = mm.groupby(["code", "report_date"]).agg(like_pct=("like_pct", "max"), like_dec=("like_dec", "max"), roe=("roe", "first")).reset_index()
    pct_rows = agg[agg["like_pct"] & ~agg["like_dec"] & (agg["report_date"] >= 20230101)]
    sys.path.insert(0, ZC)
    from stock_name_lookup import get_name
    oos = pct_rows[~pct_rows["report_date"].isin(PARTS)]
    R["C_uncomputable_accounting"].update(
        yardstick_scope="2023 起的报告期中『算不出比值且 ROE 有值』的行, 与主库任一重复值比较",
        in_scope_pct_rows=int(len(pct_rows[pct_rows["report_date"].isin(PARTS)])),
        out_of_scope_pct_rows=dict(n=int(len(oos)), rows=[dict(code=r.code, name=get_name(r.code), report_date=int(r.report_date), roe=float(r.roe)) for r in oos.itertuples()]),
        note="partitions_with_ratio_gap_over_10x 为启发式参考(小样本遇真实极端值会误报), 不参与判定")
    # ---- D ----
    db, da = dist(pre), dist(now)
    R["D_distribution"] = {int(rd): dict(before=db[rd], after=da[rd]) for rd in sorted(da)[-8:]}
    # ---- E/F ----
    meta_mid = set(map(tuple, load(b1, "build_meta").values.tolist()))
    meta_now = set(map(tuple, load(P, "build_meta").values.tolist()))
    c = ro(P)
    integ = c.execute("PRAGMA integrity_check").fetchone()[0]
    c.close()
    R["E_other_tables"] = dict(stat1_same=(thash(b1, "sqlite_stat1") == thash(P, "sqlite_stat1")),
                               v1_same=(thash(b1, "stock_factors_fundamental_pit_v1_deprecated") == thash(P, "stock_factors_fundamental_pit_v1_deprecated")),
                               build_meta_added=sorted(meta_now - meta_mid), build_meta_removed=sorted(meta_mid - meta_now),
                               build_meta_rows=(len(meta_mid), len(meta_now)))
    R["F_integrity"] = integ
    A, H, B_, C, E = R["A_vs_pre_fix_backup"], R["H_vs_pre_residue_backup"], R["B_yardstick_main"], R["C_uncomputable_accounting"], R["E_other_tables"]
    checks = {
        "A 全库逐行等于『原始值/100(受损两分区)或原始值(其余)』且其余列零差异": A["roe_not_as_expected"] == 0 and A["keys_one2one"] and not A["other_col_diffs"],
        "H 相对补全前恰改367行且全部除以100、其余列零差异": H["changed"] == EXPECT and H["exactly_div100"] == EXPECT and not H["other_col_diffs"],
        "B 主库标尺: 受损两分区全部有值行==主库值/100": B_["not_equal"] == 0,
        "C 算不出比值的行: 受损两分区按主库标尺无百分数口径行(范围外遗留单列登记)": C["in_scope_pct_rows"] == 0,
        "E 其他表零变化且build_meta仅新增迁移标记": E["stat1_same"] and E["v1_same"] and len(E["build_meta_added"]) == 1 and not E["build_meta_removed"],
        "F 完整性ok": integ == "ok",
    }
    # ---- G ----
    h0 = thash(P, T)
    r = subprocess.run([sys.executable, os.path.join(ZC, "build_factor_pit_20260815.py"), "--v2", "--roe-residue", "20260630,20260930", "--expect", "367"],
                       cwd=ZC, capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=600)
    open(os.path.join(ZC, "reports", "PIT_ROE_RESIDUE_RUN2_20261126.log"), "w", encoding="utf-8").write(r.stdout + r.stderr)
    R["G_idempotent"] = dict(rc=r.returncode, skipped=("跳过" in r.stdout), table_unchanged=(h0 == thash(P, T)))
    checks["G 重复运行自动跳过且表内容不变"] = R["G_idempotent"]["rc"] == 0 and R["G_idempotent"]["skipped"] and R["G_idempotent"]["table_unchanged"]
    # ---- 输出 ----
    print("A 对原始备份: %d 行 | roe 符合预期 %d | 不符 %d | 受损两分区已除以100的行 %d | 其余报告期保持原值 %d 行 | 其余列差异 %s | 键一一对应 %s" % (
        A["rows"], A["roe_as_expected"], A["roe_not_as_expected"], A["divided_rows_in_affected"], A["unchanged_rows_elsewhere"], A["other_col_diffs"] or "无", A["keys_one2one"]))
    print("H 对补全前备份: 改写 %d 行(全部/100 %d, 其他 %d) 按报告期 %s | 其余列差异 %s" % (H["changed"], H["exactly_div100"], H["changed_otherwise"], H["by_rd"], H["other_col_diffs"] or "无"))
    print("B 主库标尺: 受损两分区 ROE 有值 %d 行 | ==主库值/100 的 %d 行 | 不等 %d 行 [原可判定 %d/%d, 原不可判定 %d/%d] | 主库无对应行 %d" % (
        B_["nonnull_rows"], B_["equal_main_div100"], B_["not_equal"], B_["formerly_computable"]["equal"], B_["formerly_computable"]["n"],
        B_["formerly_uncomputable"]["equal"], B_["formerly_uncomputable"]["n"], B_["stock_without_main_row"]))
    print("C 算不出比值的行: 全库 %d 行(ROE 为空 %d / 有值 %d) | 口径失衡的报告期: %s | 可判定行中仍为百分数口径: %d" % (
        C["total_uncomputable"], C["uncomputable_roe_null"], C["uncomputable_roe_nonnull"], C["partitions_with_ratio_gap_over_10x"] or "无", C["computable_rows_pct_unit_by_ratio"]))
    for rd, v in C["affected_partitions"].items():
        print("     受损分区 %d: 不可判定且有值 %d 行 | |roe| 中位 不可判定 %.4f vs 可判定 %.4f (比 %.2f)" % (
            rd, v["n_nc_with_roe"], v["median_uncomputable"], v["median_computable"], v["ratio"]))
    print("     全库该比值最高的 5 个报告期(报告期, 不可判定有值行数, 比值): %s" % C["top5_ratio"])
    print("     次要标尺(|roe|/|roa|>50 的占比): %s" % json.dumps(C["secondary_roa_yardstick"], ensure_ascii=False))
    print("     主库标尺: 受损两分区的不可判定行中仍为百分数口径 %d 行 | 范围外(2023 起, 不在受损两分区) %d 行: %s" % (
        C["in_scope_pct_rows"], C["out_of_scope_pct_rows"]["n"], [(r["code"], r["name"], r["report_date"], r["roe"]) for r in C["out_of_scope_pct_rows"]["rows"]]))
    print("D 分布(修复前 → 修复后): 报告期 | 中位 | 最小 | 最大 | |roe|>1 行数")
    for rd, v in R["D_distribution"].items():
        bf, af = v["before"], v["after"]
        print("     %d | %+.4f→%+.4f | %+.3f→%+.3f | %+.3f→%+.3f | %d→%d" % (rd, bf["median"], af["median"], bf["min"], af["min"], bf["max"], af["max"], bf["abs_gt_1"], af["abs_gt_1"]))
    print("E 其他表: 统计表一致 %s | 旧表一致 %s | build_meta 新增 %s 移除 %s (行数 %s)" % (E["stat1_same"], E["v1_same"], E["build_meta_added"], E["build_meta_removed"], E["build_meta_rows"]))
    print("F 完整性: %s | G 幂等复跑: rc=%d 跳过=%s 表不变=%s" % (integ, R["G_idempotent"]["rc"], R["G_idempotent"]["skipped"], R["G_idempotent"]["table_unchanged"]))
    print()
    for k, v in checks.items():
        print("  [%s] %s" % ("通过" if v else "未通过", k))
    passed = all(checks.values())
    print("\n验收结论: %s | %s" % ("全部通过" if passed else "存在未通过项", time.strftime("%Y-%m-%d %H:%M:%S")))
    R.update(checks=checks, passed=passed, built_at=time.strftime("%F %T"), backups=dict(pre_fix=b0, pre_residue=b1))
    json.dump(R, open(os.path.join(ZC, "reports", "PIT_ROE_RESIDUE_ACCEPT_20261126.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
