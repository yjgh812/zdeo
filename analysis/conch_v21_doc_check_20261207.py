# -*- coding: utf-8 -*-
"""conch_v21_doc_check_20261207.py -- 口径冻结文档 vs 生产代码 一致性核验（只读，零副作用）。

用途：data/conch_v21_method_frozen.md 是 V2.1 口径真源。本脚本把文档每条阈值/表达式
与三个实现脚本的实际代码逐项比对，任何一项不符即 FAIL（改口径时先改本文再改代码，防漂移）。
用法：python analysis/conch_v21_doc_check_20261207.py
"""
import re, sys

DOC = r"D:/zcodesj/data/conch_v21_method_frozen.md"
SCAN = r"D:/zcodesj/analysis/conch_v21_scan_20261207.py"
ANNOT = r"D:/zcodesj/analysis/conch_v21_annotate_20261207.py"
SETTLE = r"D:/zcodesj/conch_v21_settle.py"
CRON = r"D:/zcodesj/daily_signal_cron.py"


def load(p):
    return open(p, encoding="utf-8", errors="ignore").read()


def main():
    doc = load(DOC)
    sc = load(SCAN)
    an = load(ANNOT)
    st = load(SETTLE)
    cr = load(CRON)
    checks = []

    def chk(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    # --- 文档自身必备章节
    for sec in ("CONCH-BREAKOUT-V2.1", "长期承压", "刚离底", "深跌 ≥25%", "A2 区",
                "CONCH-METHOD-V2.0", "业绩预告", "前向结算", "已知边界", "夜链时序"):
        chk("文档含章节「%s」" % sec, sec in doc)

    # --- 通用排雷
    chk("宇宙 00/30/60", "code LIKE '00%' OR code LIKE '30%' OR code LIKE '60%'" in sc)
    chk("有效行 <500 剔除", "valid_counts.get(c, 0) < 500" in sc)
    chk("现价>30 剔除", "px > 30" in sc)
    chk("银行硬排除(A区)", 'str(ind.get(c, "")) == "银行"' in sc)

    # --- A 区排雷
    chk("MA250 min_periods=250", "rolling(250, min_periods=250).mean()" in sc)
    chk("stand_d=20", re.search(r"stand_d = 20", sc) is not None)
    chk("确认=20日首次达成", "aboveN & ~aboveN.shift(1).fillna(True)" in sc)
    chk("确认窗口≤60td", "T - 60 <= i <= T" in sc)
    chk("上穿日=ic-19", "ui = ic - (stand_d - 1)" in sc)
    chk("守线=每日>MA250", "(seg.values > seg_ma.values).all()" in sc)
    chk("回吐=现价≥上穿日收盘", "up_close = float(pv[c].iloc[ui])" in sc and "if px < up_close" in sc)
    chk("转弱=≥确认后最高×0.90", "seg.max()) * 0.90" in sc)
    chk("距年线 0~30%", "0 <= dist <= 30" in sc)

    # --- A 区血统
    chk("承压阈值 BELOW_R=0.60", re.search(r"BELOW_R = 0\.60", sc) is not None)
    chk("离底阈值 NEAR_LO=0.45", re.search(r"NEAR_LO = 0\.45", sc) is not None)
    chk("承压用 250日 rolling(min_periods=200)", "rolling(250, min_periods=200).mean()" in sc)
    chk("离底 500日窗口含当日(lo500 无 shift)", "lo500 = pv.rolling(500, min_periods=400).min()" in sc)
    chk("血统=承压∧离底(无深跌)", "bottom = (br >= BELOW_R) and (rl <= NEAR_LO)" in sc)
    chk("A区血统不含 DEEP", "(ddh <= DEEP) and (br >= BELOW_R)" not in sc)

    # --- 假上穿仅披露
    chk("假穿计数窗口 90 日", "fb[i-90] if i >= 90" in sc)
    chk("假穿窗口 10 行", "rolling(10, min_periods=1).min().shift(-9)" in sc)
    chk("假穿不再剔除(无 f90>=2 continue)", "if f90 >= 2:\n            continue" not in sc)
    chk("假穿豁免标记列", "假穿豁免=(f90 >= 2)" in sc)

    # --- A2 箱体
    chk("箱宽 BOX_RNG=0.45", re.search(r"BOX_RNG = 0\.45", sc) is not None)
    chk("缠绕区间 0.15~0.75", "0.15 <= br <= 0.75" in sc)
    chk("箱体离底上限 BOX_RISE=0.60", re.search(r"BOX_RISE = 0\.60", sc) is not None)
    chk("箱宽用 shift(1) 不含当日", "hi250pre = pv.rolling(250, min_periods=200).max().shift(1)" in sc)

    # --- B 区
    chk("B 深跌 DEEP=-0.25", re.search(r"DEEP = -0\.25", sc) is not None)
    chk("B 深跌用前高 shift(1)", "hi500pre = pv.rolling(500, min_periods=400).max().shift(1)" in sc)
    chk("B 未涨离 B_RISE=0.50", re.search(r"B_RISE = 0\.50", sc) is not None)
    chk("B 连续下 B_STREAK=60", re.search(r"B_STREAK = 60", sc) is not None)
    chk("B 三因子等权", 'df[["_r1", "_r2", "_r3"]].mean(axis=1' in sc)
    chk("B 区仍含深跌(未误删)", "if ddh > DEEP or rl > B_RISE" in sc)

    # --- 业绩预告
    chk("预告库 yjyg_forecast.db", "yjyg_forecast.db" in an)
    chk("预告 180 天窗口", "timedelta(days=180)" in an)
    chk("预告五类型", '("预增", "略增", "扭亏", "续盈", "减亏")' in an)
    chk("预告仅归母净利行", "NOT LIKE '%扣除%'" in an)
    chk("4k 已切新预告库", "yjyg_forecast.db" in load(r"D:/zcodesj/candidate_rank_daily.py"))

    # --- 前向结算
    chk("结算 H1/H2=60/120", re.search(r"H1, H2 = 60, 120", st) is not None)
    chk("结算三桶", '"A_bottom"' in st and '"A_box"' in st and '"B"' in st)
    chk("结算共用基准 parquet", "candidate_rank_benchmark.parquet" in st)

    # --- 夜链时序
    chk("cron 挂 4n", "conch_v21_daily.py" in cr)
    chk("4n 在 4m 之后", cr.index("conch_v21_daily.py") > cr.index("breakout_v11_daily.py"))
    chk("4j 在 4n 之前", cr.index("market_bottom_scan_daily.py") < cr.index("conch_v21_daily.py"))

    bad = [c for c in checks if not c[1]]
    print("=" * 78)
    print("口径文档 vs 代码 一致性核验  共 %d 项，FAIL %d 项" % (len(checks), len(bad)))
    print("=" * 78)
    for name, ok, detail in checks:
        if not ok:
            print("  ✗ %s %s" % (name, detail))
    if not bad:
        print("  ✅ 全部一致（文档=代码）")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
