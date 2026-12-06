# -*- coding: utf-8 -*-
"""conch_v21_settle.py -- 海螺双法 V2.1 前向结算器（夜链 4n 尾步，零交易权，失败不阻断）。

读 data/conch_v21_daily_ledger.jsonl（每晚 4n 落：A底部/A2箱体代码 + B全池），
对已满 60/120 交易日的 cohort 逐桶结算：个股 qfq 收盘收益 − 全市场等权基准收益 = 超额。
三桶分开结算（A底部=血统严选 / A2箱体=已判死对照 / B埋伏全池）——用前向真实数据
检验血统是否真有增量，而不是只信历史回测。

口径与 candidate_rank_settle.py 一致：基准=00/30/60 等权(剔ST)日收益累乘指数，
缓存在 candidate_rank_benchmark.parquet（每日增量，两处共用同一份，避免双份基准漂移）。
只如实结算报告，不做采纳/判死判定（判定须未来预注册，预注册文本见 reports/PREREG_CONCH_BLOODLINE_20261207.md）。
"""
import json, os, sqlite3, sys, time, traceback
import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
LEDGER = r"D:\zcodesj\data\conch_v21_daily_ledger.jsonl"
BM_CACHE = r"D:\zcodesj\data\candidate_rank_benchmark.parquet"
OUT = r"D:\zcodesj\data\conch_v21_settle_latest.json"

H1, H2 = 60, 120


def log(m):
    print("[%s] %s" % (time.strftime("%F %H:%M:%S"), m), flush=True)


def load_benchmark():
    """全宇宙等权指数（与 candidate_rank_settle 共用 parquet 缓存，只读增量）。"""
    if not os.path.exists(BM_CACHE):
        log("基准缓存不存在（4l 尚未跑过）→ 本轮跳过结算")
        return None
    bm = pd.read_parquet(BM_CACHE)
    if not len(bm):
        return None
    bm["date"] = bm["date"].astype(str)
    bm = bm.sort_values("date").reset_index(drop=True)
    bm["idx"] = (1 + bm["ret"].astype(float)).cumprod()
    return bm


def main():
    if not os.path.exists(LEDGER):
        log("台账不存在（4n 首跑后生成）→ 跳过")
        return 0
    rows = [json.loads(x) for x in open(LEDGER, encoding="utf-8") if x.strip()]
    if not rows:
        log("台账空 → 跳过")
        return 0
    bm = load_benchmark()
    if bm is None:
        status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), n_cohorts=len(rows), n_settled=0,
                      settle=[], note="基准缓存缺失，未结算")
        json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return 0
    dates = bm["date"].tolist()
    dpos = {d: i for i, d in enumerate(dates)}

    # 个股收盘序列（只取台账里出现过的）
    need = sorted({c for r in rows for c in (list(r.get("A_bottom") or []) + list(r.get("A_box") or []))}
                  | {b.get("code") for r in rows for b in (r.get("B") or []) if isinstance(b, dict)})
    need = [c for c in need if c]
    px = {}
    if need:
        con = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
        for i in range(0, len(need), 400):
            ch = need[i:i + 400]
            ph = ",".join("?" * len(ch))
            d = pd.read_sql("SELECT code, date, close FROM stock_daily_meta_qfq WHERE code IN (%s)" % ph,
                            con, params=ch)
            for c, g in d.groupby("code"):
                g = g.sort_values("date")
                px[str(c).zfill(6)] = dict(zip(g.date.astype(str), g.close.astype(float)))
        con.close()

    idx = bm["idx"]
    settle = []
    for r in rows:
        d0 = str(r.get("date") or "")
        i0 = dpos.get(d0)
        if i0 is None:
            continue
        buckets = dict(
            A_bottom=[c for c in (r.get("A_bottom") or [])],
            A_box=[c for c in (r.get("A_box") or [])],
            B=[b.get("code") for b in (r.get("B") or []) if isinstance(b, dict)],
        )
        for h, key in ((H1, "r60"), (H2, "r120")):
            j = i0 + h
            if j >= len(dates):
                continue
            b = float(idx.iloc[j] / idx.iloc[i0] - 1) * 100
            for bname, codes in buckets.items():
                exs, abs_ = [], []
                for c in codes:
                    s = px.get(c)
                    if not s:
                        continue
                    v0, v1 = s.get(d0), s.get(dates[j])
                    if not v0 or not v1:
                        continue
                    a = (v1 / v0 - 1) * 100
                    abs_.append(a)
                    exs.append(a - b)
                if exs:
                    settle.append(dict(date=d0, bucket=bname, horizon=key, n=len(exs),
                                       bm=round(b, 2),
                                       med_abs=round(float(np.median(abs_)), 2),
                                       med_ex=round(float(np.median(exs)), 2),
                                       win=round(float(np.mean([e > 0 for e in exs])), 3)))

    status = dict(updated=time.strftime("%Y-%m-%d %H:%M"), n_cohorts=len(rows),
                  n_settled=len(settle), settle=settle,
                  note=("结算=个股qfq收盘收益−全市场等权(剔ST); 三桶分列: A_bottom=血统严选/"
                        "A_box=箱体(已判死对照)/B=埋伏全池; 只如实结算, 判定须未来预注册"))
    json.dump(status, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    log("结算: %d 期台账 → 已满窗口 %d 项 → %s" % (len(rows), len(settle), OUT))
    for s in settle[-6:]:
        log("  %s %s %sd: n=%d 中位超额 %+.2fpp 胜率%.0f%%"
            % (s["date"], s["bucket"], s["horizon"][1:], s["n"], s["med_ex"], s["win"] * 100))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
