# -*- coding: utf-8 -*-
"""六阶段量能判定器 v1 + 无前视回放演练（零交易权，只读）。

规则真源 = data/six_stage_contract_draft_20261208.md（合同草案，待主人确认后冻结）。
本脚本 = 合同 §二 判定规则实现 + 三只实战例证票回放演练：
  600585 海螺水泥（2019大腿例证）/ 600371 万向德农（2026-08波段例证）
  / 002520 日发精机（2026-08放量锚→洗盘一月→启动例证）。
验收口径（合同 §六）：段划分与已知走势事实吻合，错标即修规则再回放。
名称校验=stock_name_lookup 唯一接口，不符即 exit 2（宪法 §8 铁律）。
无前视声明：全部特征只用 ≤T 数据（滚动窗口尾部=T）；底层稳定态先算，突破事件后挂。
用法: python analysis/six_stage_rules.py
输出: reports/six_stage_rehearsal_20261208.md（本地留存）
      + data/six_stage_rehearsal_20261208.json
"""
import io
import json
import sqlite3
import sys

import numpy as np
import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, r"D:\zcodesj")
from stock_name_lookup import get_name  # noqa: E402  唯一名称接口

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
FUND_DB = r"D:\workbuddyspace\databases\fundamental_data.db"
OUT_MD = r"D:\zcodesj\reports\six_stage_rehearsal_20261208.md"
OUT_JSON = r"D:\zcodesj\data\six_stage_rehearsal_20261208.json"

SAMPLES = [("600585", "海螺水泥"), ("600371", "万向德农"), ("002520", "日发精机")]

MIN_HIST = 270          # 次新线（合同 §三.5）
MIN_SINCE_LOW = 40      # 成熟底：250日低点距今 >= 40td
PCT_BOT = 0.70          # 成熟底：250日分位上限
DD20_TOP = 0.10         # 顶部回撤线：距20日高点回撤 >= 10%
HI250_TOP = 0.15        # 顶部回撤线：距250日高点 <= 15%
BRK_WINDOW = 5          # 突破事件有效期 td
CONFIRM_N = 2           # 非事件态切换的连续收盘确认数
VOL_HEAVY_1D = 1.5      # 派发画像线：量 > 1.5x 前5日均量
VOL_SKY_1D = 3.0        # 天量线
VOL_ABNO_1D = 10.0      # 异常量线（复牌/数据异常嫌疑）
GAP_SUSPEND_DAYS = 7    # 长停复牌嫌疑的自然日间隔线
DOWN_VOL = 2.0          # 赶底标记：跌幅<=-5% 且 vr_1d>=2
QUIET_VR = 0.85         # 衰竭/背离线（C3 口径）
QUIET_TURN = 0.20       # 地量分位线


def load_bars(code):
    con = sqlite3.connect("file:%s?mode=ro" % QFQ_DB, uri=True)
    rows = con.execute(
        "SELECT date,open,high,low,close,volume,change_pct FROM stock_daily_meta_qfq "
        "WHERE code=? ORDER BY date", (code,)
    ).fetchall()
    con.close()
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume", "chg"])
    df["date"] = df["date"].astype(str)
    for c in ("open", "high", "low", "close", "volume", "chg"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["close"] > 0) & (df["volume"] > 0) & (df["high"] > 0)].reset_index(drop=True)
    df.attrs["code"] = code
    return df


def load_turnover(code):
    """daily_basic 换手率序列（date->float），缺源/缺行如实返回空表。"""
    ts = str(code) + (".SH" if str(code).startswith("6") else ".SZ")
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % FUND_DB, uri=True)
        rows = conn.execute(
            "SELECT trade_date, turnover_rate FROM daily_basic WHERE ts_code=? ORDER BY trade_date",
            (ts,),
        ).fetchall()
        conn.close()
    except sqlite3.Error:
        return {}
    return {str(d): float(v) for d, v in rows if v is not None}


def compute_features(df, turnover):
    """全部特征只用 <=T 数据（滚动窗口尾部=T，无前视）。返回与 df 等长的特征表。"""
    s = df["close"]
    v = df["volume"].astype(float)
    ma250 = s.rolling(250).mean()
    slope20 = ma250 - ma250.shift(20)
    ma20 = s.rolling(20).mean()
    ma60 = s.rolling(60).mean()
    min250 = s.rolling(250).min()
    max250 = s.rolling(250).max()
    dd20 = 1.0 - s / s.rolling(20).max()
    hi250_dist = 1.0 - s / max250
    pct250 = s.rolling(250).rank(pct=True) if hasattr(pd.core.window.rolling.Rolling, "rank") else np.nan
    # since_low: 250日低点距今 td 数（滚动 argmin）
    arr = s.values
    since_low = np.full(len(df), np.nan)
    for t in range(MIN_HIST - 1, len(df)):
        w = arr[t - MIN_HIST + 1: t + 1]
        j = int(np.argmin(w))
        since_low[t] = (MIN_HIST - 1) - j
    since_low = pd.Series(since_low, index=s.index)
    # 量能特征
    vr_1d = v / v.shift(1).rolling(20).mean()
    vr_now = v.rolling(5).mean() / v.shift(5).rolling(120).mean()
    v_ma5_prev = v.shift(1).rolling(5).mean()
    # 失真旗标
    limit_locked = df["high"] == df["low"]
    chg = df["chg"]
    code = df.attrs.get("code", "")
    thr_line = 19.8 if str(code).startswith(("300", "301", "302")) else 9.8
    zt_close = (chg >= thr_line) & (df["close"] >= df["high"] * 0.999)
    dt_close = (chg <= -thr_line) & (df["close"] <= df["low"] * 1.001)
    gap_days = pd.to_datetime(df["date"]).diff().dt.days
    resume_susp = (gap_days > GAP_SUSPEND_DAYS) & (vr_1d > 5)
    distorted = limit_locked | zt_close | dt_close | (vr_1d > VOL_ABNO_1D) | resume_susp.fillna(False)
    after_resume120 = pd.Series(resume_susp, index=df.index).rolling(120).max().astype(bool) if resume_susp.any() else pd.Series(False, index=df.index)
    turn_pct = pd.Series(np.nan, index=df.index)
    if turnover:
        tr = df["date"].map(turnover)
        tr_arr = pd.Series(tr.values, index=df.index).astype(float)
        turn_pct = tr_arr.rolling(250, min_periods=100).rank(pct=True)
    return pd.DataFrame({
        "close": s,
        "ma250": ma250, "slope20": slope20, "min250": min250, "max250": max250,
        "dd20": dd20, "hi250_dist": hi250_dist, "pct250": pct250, "since_low": since_low,
        "ma20": ma20, "ma60": ma60,
        "vr_1d": vr_1d, "vr_now": vr_now, "v_ma5_prev": v_ma5_prev,
        "distorted": distorted, "after_resume120": after_resume120, "turn_pct": turn_pct,
    })


PHASES = ["暂无阶段", "底部区域", "下跌区域", "顶部回撤阶段", "突破阶段", "上涨阶段", "横盘震荡区域"]


def raw_states(f):
    """合同 §2.2 优先级自上而下的原始状态（未防抖）。"""
    n = len(f)
    out = np.empty(n, dtype=object)
    close, ma250 = f["close"], f["ma250"]
    below = close < ma250
    mature = (f["since_low"] >= MIN_SINCE_LOW) & (close > f["min250"]) & (f["pct250"] <= PCT_BOT)
    slope_dn = f["slope20"] < 0
    top_pull = (f["dd20"] >= DD20_TOP) & (f["hi250_dist"] <= HI250_TOP)
    s = f["close"]
    new60 = s > s.shift(1).rolling(60).max()
    fresh = new60 & ~(new60.shift(1).rolling(5).max().fillna(False).astype(bool))
    short_hist = ma250.isna() | f["slope20"].isna()  # 不足270td=次新（合同 §三.5）
    for t in range(n):
        if bool(short_hist.iloc[t]):
            out[t] = "暂无阶段"
        elif bool(below.iloc[t]) and bool(mature.iloc[t]):
            out[t] = "底部区域"
        elif bool(below.iloc[t]) and (bool(slope_dn.iloc[t]) or (f["ma20"].iloc[t] < f["ma60"].iloc[t])):
            out[t] = "下跌区域"
        elif bool(top_pull.iloc[t]):
            out[t] = "顶部回撤阶段"
        elif bool(fresh.iloc[t]):
            out[t] = "突破候选"
        elif (close.iloc[t] > ma250.iloc[t]) and ((f["slope20"].iloc[t] > 0) or (f["ma20"].iloc[t] > f["ma60"].iloc[t])):
            out[t] = "上涨阶段"
        else:
            out[t] = "横盘震荡区域"
    return out, fresh


def stable_states(raw):
    """防抖：非事件态切换须连续 CONFIRM_N 个收盘确认；突破候选日底层不变。"""
    n = len(raw)
    stable = np.empty(n, dtype=object)
    stable[0] = raw[0] if raw[0] != "突破候选" else "横盘震荡区域"
    for t in range(1, n):
        r = raw[t]
        if r == "突破候选":
            stable[t] = stable[t - 1]
        elif stable[t - 1] == r:
            stable[t] = r
        elif all(raw[t - k] == r for k in range(CONFIRM_N)):
            stable[t] = r
        else:
            stable[t] = stable[t - 1]
    return stable


def final_labels(stable, fresh):
    """突破阶段=底层状态∈{底部,横盘,下跌}时的新鲜60日新高事件（5td 有效期，后挂显示）。"""
    base_ok = np.isin(stable, ["底部区域", "横盘震荡区域", "下跌区域"])
    event = fresh & base_ok
    active = pd.Series(event).rolling(BRK_WINDOW, min_periods=1).max().astype(bool).values
    return np.where(active, "突破阶段", stable), event


def build_segments(df, f, labels, event):
    segs = []
    start = 0
    n = len(df)
    for t in range(1, n + 1):
        if t == n or labels[t] != labels[start]:
            phase = labels[start]
            close_a, close_b = df["close"].iloc[start], df["close"].iloc[t - 1]
            segs.append({
                "phase": phase,
                "start": df["date"].iloc[start],
                "end": df["date"].iloc[t - 1],
                "days": t - start,
                "ret_pct": round((close_b / close_a - 1) * 100, 1),
                "start_close": round(float(close_a), 2),
                "end_close": round(float(close_b), 2),
            })
            start = t
    return segs


def volume_note(phase, df, f, i0, i1, event, labels):
    """合同 §2.2 确认列：段尾日口径的量能注记（标注证据，非入场信号）。"""
    note = []
    last = i1
    if bool(f["distorted"].iloc[last]):
        note.append("量能失真日：量能证据 N/A")
        return "；".join(note)
    tr = f["turn_pct"].iloc[last]
    turn_txt = ("换手分位%.0f%%" % (tr * 100)) if pd.notna(tr) else "换手分位N/A"
    if phase == "底部区域":
        if (pd.notna(tr) and tr <= QUIET_TURN) or (pd.notna(f["vr_now"].iloc[last]) and f["vr_now"].iloc[last] <= 0.7):
            note.append("底部量能成熟(地量)")
    elif phase == "下跌区域":
        w = slice(i0, i1 + 1)
        dump = (df["chg"] <= -5) & (f["vr_1d"] >= DOWN_VOL)
        if bool(dump.iloc[w].any()):
            note.append("放量急跌=赶底标记")
        if pd.notna(f["vr_now"].iloc[last]) and f["vr_now"].iloc[last] <= QUIET_VR:
            note.append("衰竭标记(量能衰竭)")
    elif phase == "顶部回撤阶段":
        w = slice(i0, i1 + 1)
        heavy = (df["volume"] > VOL_HEAVY_1D * f["v_ma5_prev"]) & ((df["chg"] < 0) | (df["chg"].abs() < 1.0))
        if bool(heavy.iloc[w].any()):
            note.append("派发预警(放量阴线/滞涨)")
    elif phase == "突破阶段":
        ev_idx = [t for t in range(i0, i1 + 1) if event[t]]
        if ev_idx:
            vr = f["vr_1d"].iloc[ev_idx[0]]
            if pd.notna(vr):
                if vr >= VOL_SKY_1D:
                    note.append("突破日天量警示(%.1fx)" % vr)
                elif vr >= 1.5:
                    note.append("突破日温和放量(%.1fx)" % vr)
                else:
                    note.append("突破日缩量启动(%.1fx,常态)" % vr)
    elif phase == "上涨阶段":
        w = slice(i0, i1 + 1)
        new60 = df["close"] > df["close"].shift(1).rolling(60).max()
        no_vol_high = new60 & (f["vr_1d"] < QUIET_VR)
        if bool(no_vol_high.iloc[w].any()):
            note.append("无量新高警示")
        vr_last = f["vr_now"].iloc[last]
        if pd.notna(vr_last) and vr_last <= 0.9:
            note.append("回调缩量=健康")
    elif phase == "横盘震荡区域":
        if pd.notna(tr) and tr <= QUIET_TURN:
            note.append("横盘量能态(低迷)")
    note.append(turn_txt)
    return "；".join(note) if len(note) > 1 else (note[0] if note else "量能注记N/A")


def analyze(code, expected_name):
    name = get_name(code)
    if name != expected_name:
        return {"code": code, "error": "NAME_MISMATCH expect=%s got=%s" % (expected_name, name)}
    df = load_bars(code)
    if len(df) < MIN_HIST + 5:
        return {"code": code, "name": name, "error": "bars=%d<%d" % (len(df), MIN_HIST + 5)}
    turnover = load_turnover(code)
    f = compute_features(df, turnover)
    raw, fresh = raw_states(f)
    stable = stable_states(raw)
    labels, event = final_labels(stable, fresh)
    segs = build_segments(df, f, labels, event)
    # 段注记
    idx = 0
    for sg in segs:
        i0 = idx
        i1 = i0 + sg["days"] - 1
        sg["note"] = volume_note(sg["phase"], df, f, i0, i1, event, labels)
        sg["start_close"] = round(float(df["close"].iloc[i0]), 2)
        sg["end_close"] = round(float(df["close"].iloc[i1]), 2)
        idx = i1 + 1
    # 阶段天数分布（2016 年以来）
    dmask = df["date"] >= "20160101"
    dist = {}
    for p in PHASES:
        dist[p] = int(((labels == p) & dmask.values).sum())
    today = {
        "date": str(df["date"].iloc[-1]),
        "close": round(float(df["close"].iloc[-1]), 2),
        "phase": str(labels[-1]),
        "note": volume_note(str(labels[-1]), df, f, len(df) - 1, len(df) - 1, event, labels),
        "vr_now": round(float(f["vr_now"].iloc[-1]), 2) if pd.notna(f["vr_now"].iloc[-1]) else None,
        "vr_1d": round(float(f["vr_1d"].iloc[-1]), 2) if pd.notna(f["vr_1d"].iloc[-1]) else None,
        "turn_pct": round(float(f["turn_pct"].iloc[-1]), 2) if pd.notna(f["turn_pct"].iloc[-1]) else None,
        "distorted": bool(f["distorted"].iloc[-1]),
    }
    return {"code": code, "name": name, "segments": segs, "dist": dist, "today": today}


def main():
    results = []
    for code, expected in SAMPLES:
        try:
            results.append(analyze(code, expected))
        except Exception as e:  # noqa: BLE001  结构化失败上抛 exit 2
            results.append({"code": code, "error": repr(e)})
    # 报告
    lines = []
    lines.append("# 六阶段判定回放演练报告（2026-12-08）")
    lines.append("")
    lines.append("> 规则真源=data/six_stage_contract_draft_20261208.md（草案待冻结）| 无前视回放 | 零交易权 | 段注记=段尾日口径")
    lines.append("")
    for r in results:
        if "error" in r:
            lines.append("## %s" % r.get("name", r["code"]))
            lines.append("")
            lines.append("- ❌ 失败：%s（按宪法如实上报，不造假）" % r["error"])
            lines.append("")
            continue
        lines.append("## %s(%s)" % (r["name"], r["code"]))
        lines.append("")
        lines.append("| 阶段 | 起 | 止 | 天数 | 段涨跌 | 量能注记 |")
        lines.append("|---|---|---|---|---|---|")
        for sg in r["segments"][-14:]:
            lines.append("| %s | %s | %s | %d | %+.1f%% | %s |" % (
                sg["phase"], sg["start"], sg["end"], sg["days"], sg["ret_pct"], sg["note"]))
        lines.append("")
        dist_txt = "，".join("%s %d天" % (p, n) for p, n in r["dist"].items() if n > 0)
        lines.append("- 2016 年以来天数分布：%s" % dist_txt)
        t = r["today"]
        lines.append("- 今日(%s 收盘 %.2f)：**%s**（%s）" % (t["date"], t["close"], t["phase"], t["note"]))
        lines.append("")
    lines.append("---")
    lines.append("*诚实声明：本报告为规则 v1 草案的无前视回放演练，段划分精度=合同 §六 验收口径，错标即修规则再回放；量能注记=标注证据非入场信号；零交易权。*")
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)
    for r in results:
        if "error" in r:
            print("❌ %s %s" % (r["code"], r["error"]))
        else:
            t = r["today"]
            print("✅ %s(%s) 今日=%s 段数=%d" % (r["name"], r["code"], t["phase"], len(r["segments"])))
    bad = [r for r in results if "error" in r]
    if bad:
        print("演练存在失败项 %d 只 -> exit 2" % len(bad))
        return 2
    print("演练完成 -> %s" % OUT_MD)
    return 0


if __name__ == "__main__":
    sys.exit(main())
