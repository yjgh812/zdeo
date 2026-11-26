r"""universe_mover7_portrait.py — 宇宙深度画像 M层·±7%异动股画像层生成器（画像系统·侦察级零交易权）。

主人令 2026-11-24：画像系统更新至今, 每日所有上涨或下跌7%及以上的A股全宇宙所有股票的形态及所有特征。

口径声明(全部沿用既有真源, 不发明新语义):
  * 筛选与特征同源: mover 行 = universe_portrait_fullseries.stock_daily 中
    (ret1>=7.0 OR ret1<=-7.0) 且 susp=0 的行, 筛选与 18 列特征拷贝取自同一行, 双源零分叉;
    ret1 单位=百分数; 全宇宙=60/00/30 前缀(剔科创688/北交92/B股9xx, 同 fullseries EXCL)。
  * 板类阈值沿用 zt_pool_derived_build 口径(data/zt_pool_history.db build_log note 真源):
    th=19.85(代码前缀30创业板)/9.85(00/60 其余); 真涨停 pct∈[th,th+0.35](复权收益不变口径);
    炸板=盘中触阈((high/pc-1)过阈)收盘未封住; 跌停=镜像[-th-0.35,-th]; 跌触阈未封=镜像;
    yz=开盘即封且全天未破限价(一字); tz=开盘即封盘中破后收回(T字); wk=未触阈强异动
    (上涨方向=涨未封, 下跌方向=跌未板); ST 五厘板不可识别(声明); 首行无前收(pc=NaN)板类全 False。
    注1: 任务书草稿"|pct|>=15 选 20cm 域"一句经 20261123 实测与 zt_pool 对账有 97 行失配
    (30 前缀收盘 9.85~15 带内按 10cm 域判板, zt_pool 无此行), 故按 zt_pool 真源的前缀域实现,
    20261123 对账 0 失配(详见 meta zt_zone_rule)。
    注2(已知保守偏差, 与池同族口径保持一致): 低股价取整可令真实涨停幅度超带上沿
    (如 300338 ST开元 1.63→1.96 = +20.245% 实为涨停价, 带上沿 20.20 判为未封), 此类按池口径
    判 zb/wk, 已知保守, 不私改。
  * lbc/dtc 连板串: 以当日为端点, 沿有效bar序列(load_stock_full: close>0 且 volume>0,
    即跨停牌不断开)向历史回溯连续涨停/跌停串长; 首行无前收记 0; 与 zt_pool boards
    (交易日位置连续)口径不同, 如实分开声明。
  * 36 形态: 判定式逐位复用 analysis/portrait_hr7_runner_20261120.py compute_flags36
    (全史数组, v3 式; EPS/shift/macd/rsi/kdj 路径与其一致); 列名=其 flags=[...] 36 项,
    运行时用 ast 从 hr7 源码逐位对照, 不一致 exit 2; 换手率 daily_basic searchsorted 同日对齐。
  * freshness gate: fullseries meta date_max >= qfq max(date), 否则 exit 2
    (提示先跑 universe_portrait_daily.py 刷新 D 层)。
  * 每日内置对账闸门(fail-closed, 失败 exit 2 且删除半成品库):
    ④ qfq 收盘比值独立计数(LAG 窗口, 00/60/30 域, |pct|>=7) vs day_summary n_up+n_dn,
    容差<=3(取整边界); 不用 change_pct 列(实测存在规模异常/NULL 污染, 000115 案例);
    ⑤ mover zt/zb vs zt_pool zt/zha(对账日=min(pool max, mover max), 上涨方向):
    pool 行先过世界一致性(|pool.pct − 当前 qfq 收盘比值|≤0.1pp), 一致行严格全等(失配 exit 2),
    旧世界行豁免留痕(分红季回溯复权已知窗口, SOP 三百六十一); 方向1缺口(pool无行)留痕不 fail。
输出 data/universe_mover7_portrait.db:
  mover_daily(date,code,dir,chg,zt,dt,zb,yz,tz,wk,lbc,dtc,36形态,18特征, PK(date,code) WITHOUT ROWID)
  day_summary(date PRIMARY KEY, n_up, n_dn, n_zt, n_dt)
  meta(key,value; 无时间戳, 双建确定性)
  idx_mover_code_date(code,date)
报告 reports/universe_mover7_brief_<date_max>.md(无时间戳, 确定性; 仅 run1 模式写)。
双建: argv run2 -> *_run2.db; 非 run2 模式若 run2 库存在 -> filecmp 逐字节比对,
  等=打印一致并删除 run2 库, 不等=exit 2; run2 模式建完若主库存在亦同向比对(验收提效)。
边界: 零交易权; 不进排行/闸门/执行; 不修改任何其他文件; 生成物只读不手改。
退出码: 0=成功 / 2=结构化失败(数据不新鲜/源缺失/对账失配)。
用法: python -I universe_mover7_portrait.py [run2]
"""
import os

# 单线程 BLAS: 保证数值确定性(run1/run2 逐字节一致前提; 必须在 import numpy 前, 同 hr7)
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"

import ast
import bisect
import filecmp
import sqlite3
import sys
import time
from itertools import groupby

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np

QFQ_DB = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"
FS_DB = r"D:\zcodesj\data\universe_portrait_fullseries.db"
ZT_DB = r"D:\zcodesj\data\zt_pool_history.db"
OUT_DB = r"D:\zcodesj\data\universe_mover7_portrait.db"
OUT2_DB = r"D:\zcodesj\data\universe_mover7_portrait_run2.db"
REPORT_DIR = r"D:\zcodesj\reports"
D0 = 20200102          # 回填起点=D层起点(闸门④⑤ LAG 查询下界; 换手率 20200102 起)

# 复用件(只读导入): hr7 提供 load_stock_full/align_turn/load_daily_basic/ro_connect/code6
# + compute_flags36; v3m 提供 EPS/shift_bool/shift_f/macd_arrays/rsi_array/kdj_arrays
for _p in (r"D:\zcodesj", r"D:\zcodesj\analysis"):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import portrait_hr7_runner_20261120 as hr7      # noqa: E402
import technical_profile_v3_20261120 as v3m     # noqa: E402
from stock_name_lookup import get_name          # noqa: E402 唯一名称接口

# FLAG36 列名与顺序真源 = hr7.compute_flags36 尾部 flags=[...]; 运行时 ast 逐位对照(⑦)
FLAGS36 = [
    "big_yang", "mid_yang", "small_yang", "doji", "big_yin", "mid_yin", "small_yin",
    "hammer", "inv_hammer",
    "red_three", "three_crows", "yang_yin_yang", "yin_yang_yin",
    "box_breakout", "box_hold2", "gap_up_unfilled", "ma20_up_cross",
    "vp_up_expand", "vp_up_shrink", "vp_dn_expand", "vp_dn_shrink",
    "vp_flat_shrink", "vp_flat_expand",
    "macd_golden", "macd_death", "rsi_ob", "rsi_os", "kdj_golden", "kdj_death",
    "pos_low", "pos_mid", "pos_high", "t_low", "t_mid", "t_high", "t_ext",
]
assert len(FLAGS36) == 36

# 中文短名映射: 32 项来源 = hr7 COND32(键名别名: rsi_ob=rsi_overbought / rsi_os=rsi_oversold /
# t_ext=turn_extreme); 其余 4 项(pos_mid/t_low/t_mid/t_high)COND32 无, 按同族风格补名
CN36 = {
    "big_yang": "大阳", "mid_yang": "中阳", "small_yang": "小阳", "doji": "十字星",
    "big_yin": "大阴", "mid_yin": "中阴", "small_yin": "小阴",
    "hammer": "锤头", "inv_hammer": "倒锤头",
    "red_three": "红三兵", "three_crows": "三只乌鸦",
    "yang_yin_yang": "两阳夹一阴", "yin_yang_yin": "两阴夹一阳",
    "box_breakout": "箱体突破", "box_hold2": "突破站稳box_hold2",
    "gap_up_unfilled": "向上缺口未回补", "ma20_up_cross": "上穿MA20",
    "vp_up_expand": "价涨量增", "vp_up_shrink": "价涨量缩",
    "vp_dn_expand": "价跌量增", "vp_dn_shrink": "价跌量缩",
    "vp_flat_shrink": "横盘缩量", "vp_flat_expand": "横盘放量",
    "macd_golden": "MACD金叉", "macd_death": "MACD死叉",
    "rsi_ob": "RSI超买", "rsi_os": "RSI超卖",
    "kdj_golden": "KDJ金叉", "kdj_death": "KDJ死叉",
    "pos_low": "低位置", "pos_mid": "中位置", "pos_high": "高位",
    "t_low": "换手低", "t_mid": "换手中", "t_high": "换手高",
    "t_ext": "换手异常>95分位",
}
assert set(CN36) == set(FLAGS36)

# 特征列 = fullseries.stock_daily 除 code/date/close/vol/susp 外全部列(列名逐字一致, 含 st/valid)
FEATURE_COLS = [
    ("ret1", "REAL"), ("ret5", "REAL"), ("ret20", "REAL"), ("ret60", "REAL"),
    ("ret250", "REAL"), ("ma_align", "INTEGER"), ("bias20", "REAL"),
    ("ma20_slope5", "REAL"), ("pos60", "REAL"), ("pos250", "REAL"),
    ("dd250", "REAL"), ("vr5", "REAL"), ("vola20", "REAL"),
    ("band", "INTEGER"), ("st", "INTEGER"), ("valid", "INTEGER"),
    ("amt20", "REAL"), ("amt_ratio", "REAL"),
]
assert [c for c, _t in FEATURE_COLS] == [
    "ret1", "ret5", "ret20", "ret60", "ret250", "ma_align", "bias20", "ma20_slope5",
    "pos60", "pos250", "dd250", "vr5", "vola20", "band", "st", "valid", "amt20", "amt_ratio"]

T0 = time.time()


def log(msg):
    print("[%7.1fs] %s" % (time.time() - T0, msg), flush=True)


def die(msg, con=None, path=None):
    """结构化失败 exit 2; 已建半成品库删除, 禁伪健康。"""
    print("结构化失败: %s" % msg, flush=True)
    if con is not None:
        try:
            con.close()
        except Exception:
            pass
    if path is not None and os.path.exists(path):
        try:
            os.remove(path)
            print("半成品库已删除: %s" % path, flush=True)
        except OSError:
            pass
    sys.exit(2)


def ro_connect(path):
    return hr7.ro_connect(path)


def ro_retry(path, tries=6, wait=10):
    """只读连接+锁重试: 夜链时段其他链路可能持 qfq 写锁, 连接与试探失败重试(20261124 23:41 事故)。
    timeout=60 让后续 execute 也在锁上等待而非立即抛错。"""
    last = None
    for _ in range(tries):
        try:
            con = sqlite3.connect("file:" + path + "?mode=ro", uri=True, timeout=60)
            con.execute("SELECT 1")
            return con
        except sqlite3.OperationalError as e:
            last = e
            log("源库连接锁冲突, %ds 后重试: %s" % (wait, e))
            time.sleep(wait)
    die("源库只读连接重试耗尽(%dx%ds): %s: %s" % (tries, wait, path, last))


def flag36_source_check():
    """⑦ FLAG36 与 hr7 compute_flags36 尾部 flags=[...] 36 项逐位对照(ast 解析源码), fail-closed。"""
    try:
        with open(hr7.__file__, "r", encoding="utf-8") as fh:
            src = fh.read()
    except OSError as e:
        die("hr7 源码不可读: %s" % e)
    names = None
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == "compute_flags36":
            for st in ast.walk(node):
                if (isinstance(st, ast.Assign) and len(st.targets) == 1
                        and isinstance(st.targets[0], ast.Name)
                        and st.targets[0].id == "flags"
                        and isinstance(st.value, ast.List)):
                    names = [e.id for e in st.value.elts]
    if names is None or len(names) != 36:
        die("hr7 flags=[...] 提取失败(取到 %s)" % (len(names) if names else None))
    if names != FLAGS36:
        diffs = [(i, FLAGS36[i], names[i]) for i in range(36) if FLAGS36[i] != names[i]]
        die("FLAG36 与 hr7 flags=[...] 逐位不一致: %s" % diffs)
    log("FLAG36 对照通过: 36 项与 hr7 compute_flags36 flags=[...] 逐位一致")


def board_arrays(code6s, o, h, l, c):
    """板类/连板数组(有效bar序列)。th 按代码前缀(zt_pool_derived_build 口径)。
    返回 (zt, dt, zb, yz, tz, wk, lbc, dtc); pc=前有效bar收盘, 首行 NaN -> 板类全 False。"""
    m = len(c)
    th = 19.85 if code6s.startswith("30") else 9.85
    pc = np.full(m, np.nan)
    pc[1:] = c[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = (c / pc - 1.0) * 100.0
        hi_r = (h / pc - 1.0) * 100.0
        lo_r = (l / pc - 1.0) * 100.0
        op_r = (o / pc - 1.0) * 100.0
    zt = (pct >= th) & (pct <= th + 0.35)
    dt = (pct <= -th) & (pct >= -th - 0.35)
    zb = ((~zt) & (hi_r >= th)) | ((~dt) & (lo_r <= -th))
    yz = (zt & (op_r >= th) & (lo_r >= th)) | (dt & (op_r <= -th) & (hi_r <= -th))
    tz = (zt & (op_r >= th) & (lo_r < th)) | (dt & (op_r <= -th) & (hi_r > -th))
    wk = ((~zt) & (~zb) & (pct >= 7.0)) | ((~dt) & (~zb) & (pct <= -7.0))
    lbc = np.zeros(m, np.int64)
    dtc = np.zeros(m, np.int64)
    run = 0
    for i in range(m):
        run = run + 1 if zt[i] else 0
        lbc[i] = run
    run = 0
    for i in range(m):
        run = run + 1 if dt[i] else 0
        dtc[i] = run
    return zt, dt, zb, yz, tz, wk, lbc, dtc


def board_text(direction, zt, dt, zb, yz, tz):
    """板类文本: 涨停/一字/T字/炸板/涨未封; 跌停/一字跌停/T字跌停/跌炸板/跌未板。"""
    if direction == 1:
        if zt:
            return "一字" if yz else ("T字" if tz else "涨停")
        return "炸板" if zb else "涨未封"
    if dt:
        return "一字跌停" if yz else ("T字跌停" if tz else "跌停")
    return "跌炸板" if zb else "跌未板"


def fmt(x, nd):
    return "-" if x is None else ("%.*f" % (nd, x))


def create_tables(con):
    cols = ["date INTEGER", "code TEXT", "dir INTEGER", "chg REAL",
            "zt INTEGER", "dt INTEGER", "zb INTEGER", "yz INTEGER", "tz INTEGER",
            "wk INTEGER", "lbc INTEGER", "dtc INTEGER"]
    cols += ["%s INTEGER" % f for f in FLAGS36]
    cols += ["%s %s" % (c, t) for c, t in FEATURE_COLS]
    con.execute("CREATE TABLE mover_daily(%s, PRIMARY KEY(date,code)) WITHOUT ROWID"
                % ", ".join(cols))
    con.execute("CREATE TABLE day_summary(date INTEGER PRIMARY KEY,"
                " n_up INTEGER, n_dn INTEGER, n_zt INTEGER, n_dt INTEGER)")
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE INDEX idx_mover_code_date ON mover_daily(code,date)")
    return "INSERT OR REPLACE INTO mover_daily VALUES (%s)" % ",".join(["?"] * len(cols))


def main():
    is_run2 = len(sys.argv) > 1 and sys.argv[1] == "run2"
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "run2"):
        print("用法: python -I universe_mover7_portrait.py [run2]")
        sys.exit(2)
    path = OUT2_DB if is_run2 else OUT_DB

    flag36_source_check()

    for label, p in (("fullseries", FS_DB), ("qfq", QFQ_DB), ("zt_pool", ZT_DB)):
        if not os.path.exists(p):
            die("%s 源库缺失: %s" % (label, p))
    try:
        fs = ro_retry(FS_DB)
        qfq = ro_retry(QFQ_DB)
    except sqlite3.Error as e:
        die("只读连接失败: %s" % e)

    # ---- freshness gate ----
    q1 = int(qfq.execute("SELECT max(date) FROM stock_daily_meta_qfq").fetchone()[0])
    frow = fs.execute("SELECT value FROM meta WHERE key='date_max'").fetchone()
    if frow is None:
        die("fullseries meta 缺 date_max(库未建或损坏)")
    fmax = int(frow[0])
    if fmax < q1:
        die("freshness gate 失败: fullseries date_max=%d < qfq max(date)=%d, "
            "先跑 universe_portrait_daily.py 刷新D层" % (fmax, q1))
    log("freshness gate OK: fullseries date_max=%d >= qfq max=%d" % (fmax, q1))

    # ---- 建库(fullseries 风格: 先删旧 -> WITHOUT ROWID -> OFF pragma -> 每500股 commit) ----
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    ins_sql = create_tables(con)

    # ---- 换手率源(hr7.load_daily_basic 同式; 锁重试) ----
    turn_map = None
    for _i in range(6):
        try:
            turn_map = hr7.load_daily_basic()
            break
        except sqlite3.OperationalError as e:
            log("daily_basic 锁冲突, 10s 后重试: %s" % e)
            time.sleep(10)
    if turn_map is None:
        die("daily_basic 重试耗尽(锁冲突)")
    log("daily_basic 覆盖 %d 只(turnover_rate)" % len(turn_map))

    # ---- 主循环: mover 行按股分组, 板类/连板/36形态 同源计算 ----
    q = fs.execute(
        "SELECT code,date,ret1,ret5,ret20,ret60,ret250,ma_align,bias20,ma20_slope5,"
        "pos60,pos250,dd250,vr5,vola20,band,st,valid,amt20,amt_ratio "
        "FROM stock_daily WHERE (ret1>=7.0 OR ret1<=-7.0) AND susp=0 ORDER BY code,date")
    day_cnt = {}
    nrow = 0
    nstock = 0
    cur = con.cursor()
    for code, grp in ((k, list(g)) for k, g in groupby(q, key=lambda r: r[0])):
        c6 = str(int(code)).zfill(6)
        dint, o, h, l, c, v = hr7.load_stock_full(qfq, c6)
        if len(dint) == 0:
            die("mover 股 %s 在 qfq 无有效bar(特征与形态同源要求 fail-closed)" % c6,
                con, path)
        turn = hr7.align_turn(dint, turn_map.get(c6))
        P, _sv, _mv, _tv, _pb = hr7.compute_flags36(o, h, l, c, v, turn, v3m)
        zt, dt, zb, yz, tz, wk, lbc, dtc = board_arrays(c6, o, h, l, c)
        dint_l = dint.tolist()
        rows = []
        for r in grp:
            d_i = int(r[1])
            j = bisect.bisect_left(dint_l, d_i)
            if j >= len(dint_l) or dint_l[j] != d_i:
                die("mover 行 (%s,%d) 未命中 qfq 有效bar序列(searchsorted 失配, fail-closed)"
                    % (c6, d_i), con, path)
            chg = r[2]
            direction = 1 if chg >= 7.0 else -1
            rows.append((d_i, c6, direction, chg,
                         int(zt[j]), int(dt[j]), int(zb[j]), int(yz[j]), int(tz[j]),
                         int(wk[j]), int(lbc[j]), int(dtc[j]))
                        + tuple(int(x) for x in P[j])
                        + tuple(r[2:20]))  # 18 特征列 = SELECT 第2..19列
            dc = day_cnt.setdefault(d_i, [0, 0, 0, 0])
            if direction == 1:
                dc[0] += 1
            else:
                dc[1] += 1
            dc[2] += int(zt[j])
            dc[3] += int(dt[j])
        if rows:
            cur.executemany(ins_sql, rows)
            nrow += len(rows)
        nstock += 1
        if nstock % 500 == 0:
            con.commit()
            print("进度 %d 股 %d 行 %.0fs" % (nstock, nrow, time.time() - T0), flush=True)
    con.commit()
    if nrow == 0:
        die("mover 行数为 0(全series 无异动行, 数据异常)")
    log("装配完成: %d 行 / %d 股" % (nrow, nstock))

    # ---- 闸门④: qfq 收盘比值独立计数(LAG窗口) vs day_summary, 容差<=3 ----
    # (不用 change_pct 列: 实测该列存在规模异常与 NULL 污染, 000115 案例 2026-08-28 真实
    #  -0.107% 被存成 -10.69; 收盘比值=复权收益口径, 与筛选/涨停池同族真源一致)
    dmax = max(day_cnt)
    qc = qfq.execute(
        "SELECT count(*) FROM (SELECT code, date,"
        " (close*100.0/LAG(close) OVER (PARTITION BY code ORDER BY date) - 100.0) AS pct"
        " FROM stock_daily_meta_qfq WHERE date>=? AND substr(code,1,2) IN ('00','60','30'))"
        " WHERE date=? AND (pct>=7 OR pct<=-7)",
        (str(D0), str(dmax))).fetchone()[0]
    mine = day_cnt[dmax][0] + day_cnt[dmax][1]
    if abs(qc - mine) > 3:
        die("闸门④ 失败: qfq 独立计数=%d vs day_summary %d n_up+n_dn=%d, 差=%d 超容差3"
            % (qc, dmax, mine, abs(qc - mine)), con, path)
    log("闸门④ OK: qfq 收盘比值独立计数(00/60/30,|chg|>=7)=%d vs day_summary=%d -> 差=%d (容差3)"
        % (qc, mine, abs(qc - mine)))

    # ---- 闸门⑤: mover zt/zb vs zt_pool zt/zha(上涨方向行), 逐行世界一致性豁免 ----
    # 分红季 qfq 夜间回溯复权重写会让 02:30 建的派生池处于旧世界(SOP 三百六十一已知现象):
    # pool 行存储 pct vs 当前 qfq change_pct, |Δ|>0.1pp = 该行旧世界 → 豁免留痕;
    # 世界一致行严格全等(实现 bug catcher, 任一失配 exit 2)。
    # 方向1缺口(我的板行 pool 无行) = 同一已知窗口现象, warning 留痕不 fail
    # (次日 02:30 池重建同世界后可对账)。
    try:
        ztdb = ro_retry(ZT_DB)
    except sqlite3.Error as e:
        die("zt_pool 只读连接失败: %s" % e)
    pmax_v = ztdb.execute("SELECT max(date) FROM zt_pool").fetchone()[0]
    if pmax_v is None:
        die("zt_pool 空表", con, path)
    pmax = int(pmax_v)
    dmin = min(day_cnt)
    check = min(pmax, dmax)
    if check < dmin:
        die("闸门⑤ 失败: 对账日 %d 早于 mover 覆盖起点 %d" % (check, dmin), con, path)
    pool_raw = ztdb.execute(
        "SELECT code,pct,zt_stat FROM zt_pool WHERE date=? AND zt_stat IN ('zt','zha')",
        (str(check),)).fetchall()
    ztdb.close()
    qchg = {r[0]: (r[1] / r[2] - 1.0) * 100.0 for r in qfq.execute(
        "SELECT code, close, LAG(close) OVER (PARTITION BY code ORDER BY date) "
        "FROM stock_daily_meta_qfq WHERE date>=? AND date<=? "
        "AND substr(code,1,2) IN ('00','60','30')",
        (str(D0), str(check))) if r[2] is not None}
    my = {r[0]: (r[1], r[2], r[3]) for r in con.execute(
        "SELECT code,dir,zt,zb FROM mover_daily WHERE date=?", (check,))}
    mism = []
    stale_rows = []
    out_scope = 0
    n_cmp = 0
    for c6, ppct, stat in pool_raw:
        mp = qchg.get(c6)
        if mp is None or abs(float(ppct) - float(mp)) > 0.1:
            stale_rows.append(c6)
            continue
        if stat == "zha" and abs(float(ppct)) < 7.0:
            out_scope += 1   # 炸板收盘<7%: 本层宇宙外(|chg|>=7 筛选), 非失配非旧世界
            continue
        n_cmp += 1
        row = my.get(c6)
        if row is None:
            mism.append((c6, "pool=%s" % stat, "mover缺行"))
            continue
        _d, ztf, zbf = row
        exp = "zt" if ztf == 1 else ("zha" if zbf == 1 else "")
        if exp != stat:
            mism.append((c6, "stock %s" % c6, "pool=%s mine=%s" % (stat, exp or "无")))
    pool_codes = {r[0] for r in pool_raw}
    miss1 = sorted(c6 for c6, (d, ztf, zbf) in my.items()
                   if d == 1 and (ztf == 1 or zbf == 1) and c6 not in pool_codes)
    if mism:
        die("闸门⑤ 失败: 世界一致行失配 %d 行(前10: %s)" % (len(mism), mism[:10]), con, path)
    log("闸门⑤ OK: 对账日 %d, pool %d 行=世界一致严格全等 %d 行 + 旧世界豁免 %d 行 "
        "+ 炸板收盘<7%%宇宙外 %d 行; 方向1缺口(pool无行) %d 行"
        "[分红季旧世界池窗口已知现象, 次日02:30池重建可对账]: %s"
        % (check, len(pool_raw), n_cmp, len(stale_rows), out_scope,
           len(miss1), miss1[:10]))

    # ---- day_summary / meta ----
    cur.executemany("INSERT OR REPLACE INTO day_summary VALUES (?,?,?,?,?)",
                    [(d, v[0], v[1], v[2], v[3]) for d, v in sorted(day_cnt.items())])
    rcount = con.execute("SELECT COUNT(*) FROM mover_daily").fetchone()[0]
    dcount = con.execute("SELECT COUNT(DISTINCT date) FROM mover_daily").fetchone()[0]
    ccount = con.execute("SELECT COUNT(DISTINCT code) FROM mover_daily").fetchone()[0]
    dmin_v = con.execute("SELECT MIN(date) FROM mover_daily").fetchone()[0]
    meta_rows = [
        ("date_min", str(dmin_v)), ("date_max", str(dmax)),
        ("n_rows", str(rcount)), ("n_codes", str(ccount)), ("n_days", str(dcount)),
        ("zt_zone_rule",
         "板类阈值沿用 zt_pool_derived_build 口径: th=19.85(代码前缀30创业板)/9.85(00/60其余); "
         "zt=pct∈[th,th+0.35](复权收益口径); dt镜像=[-th-0.35,-th]; zb=盘中触阈未封住; "
         "yz=开盘即封全天未破; tz=开盘即封盘中破后收回; wk=未触阈强异动(涨未封/跌未板); "
         "pc=前有效bar收盘, 首行无前收板类全False; 注: 任务草稿'|pct|>=15选域'经20261123实测与"
         "zt_pool对账97行失配, 故按真源前缀域(该日0失配); ST五厘板不可识别(声明); "
         "已知保守偏差=低股价取整真实涨停可超带上沿(300338案例), 此类按池口径判zb/wk不私改"),
        ("connect_streak_sem",
         "lbc/dtc=以当日为端点沿有效bar序列(load_stock_full: close>0且volume>0)向历史回溯"
         "连续涨停/跌停串长; 跨停牌不断开(停牌日不在序列中); 与 zt_pool boards 的交易日位置"
         "连续口径不同, 如实分开; 首行=0"),
        ("feature_same_source",
         "筛选与特征同源: mover 行=universe_portrait_fullseries.stock_daily 中 "
         "(ret1>=7.0 OR ret1<=-7.0) AND susp=0 的行, 18列特征(ret1..amt_ratio,含st/valid)"
         "与筛选取自同一行, 双源零分叉; ret1 单位=百分数"),
        ("pattern_reuse",
         "36形态判定式逐位复用 analysis/portrait_hr7_runner_20261120.py compute_flags36"
         "(全史数组, v3式; EPS/shift/macd/rsi/kdj 同路径), 列名=其 flags=[...] 36项"
         "(运行时 ast 逐位对照); 换手率 daily_basic searchsorted 同日对齐"),
        ("gates",
         "freshness: fullseries date_max>=qfq max(date); "
         "④ qfq 收盘比值独立计数(LAG窗口, 00/60/30域, |pct|>=7) vs day_summary n_up+n_dn 容差<=3"
         "(不依赖 change_pct 列: 实测存在规模异常/NULL污染, 000115案例); "
         "⑤ mover zt/zb vs zt_pool zt/zha(上涨方向): pool 行逐行世界一致性"
         "(|pool.pct−qfq change_pct|≤0.1pp), 一致行严格全等失配=exit 2, 旧世界行豁免留痕, "
         "方向1缺口(pool无行)留痕不fail(分红季旧世界池窗口, 次日02:30池重建可对账)"),
        ("boundary", "侦察级零交易权; 不进排行/闸门/执行; 生成物只读不手改"),
    ]
    cur.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", meta_rows)
    con.commit()
    con.close()
    log("建库完成: %s rows=%d days=%d codes=%d" % (path, rcount, dcount, ccount))

    # ---- 报告(仅 run1 模式, 无时间戳确定性) ----
    if not is_run2:
        write_report(fs_dmax=fmax, qfq_dmax=q1, pool_dmax=pmax,
                     rcount=rcount, dcount=dcount, ccount=ccount, dmax=dmax,
                     gate4=(qc, mine), gate5=(check, n_cmp, len(pool_raw),
                                              len(stale_rows), out_scope, len(miss1)))

    # ---- 双建一致性比对: 主库 vs run2 库(两侧同一对文件; 只删 run2 库, 主库绝不动) ----
    if not is_run2 and os.path.exists(OUT2_DB):
        if filecmp.cmp(OUT_DB, OUT2_DB, shallow=False):
            print("[MOVER7] 双建逐字节一致: 主库 == run2库, 已删除 run2库 %s" % OUT2_DB,
                  flush=True)
            os.remove(OUT2_DB)
        else:
            die("双建比对失败: 主库与 run2库 逐字节不一致")
    if is_run2 and os.path.exists(OUT_DB):
        if filecmp.cmp(OUT_DB, OUT2_DB, shallow=False):
            print("[MOVER7] 双建逐字节一致: 主库 == run2库(本次run2建), 已删除 run2库 %s"
                  % OUT2_DB, flush=True)
            os.remove(OUT2_DB)
        else:
            die("双建比对失败: 主库与本次run2库 逐字节不一致")

    print("[MOVER7] 完成 rows=%d days=%d codes=%d" % (rcount, dcount, ccount), flush=True)
    return 0


def write_report(fs_dmax, qfq_dmax, pool_dmax, rcount, dcount, ccount, dmax,
                 gate4, gate5=(0, 0, 0, 0, 0, 0)):
    """当日(date_max)异动明细报告; 全部数据来自已建库与 fullseries/名称接口, 无时间戳。
    明细表列=代码|名称|行业|chg|板类|连板|形态标签|pos250|ret250|ret20|vr5|vola20|amt_ratio
    (任务草稿'pos250|report|pos250|ret20'按特征快照列解读为 pos250/ret250/ret20)。"""
    con = ro_connect(OUT_DB)
    fs = ro_connect(FS_DB)
    ds = con.execute("SELECT n_up,n_dn,n_zt,n_dt FROM day_summary WHERE date=?",
                     (dmax,)).fetchone()
    if ds is None:
        die("day_summary 缺 date_max=%d 行(报告 fail-closed)" % dmax)
    n_up, n_dn, n_zt, n_dt = ds
    md = fs.execute("SELECT date,n_up,n_dn,n_fl,pct_above20,idx_sh_r,idx_cyb_r "
                    "FROM market_daily ORDER BY date DESC LIMIT 1").fetchone()
    if md is None:
        die("fullseries market_daily 空表(报告 fail-closed)")
    industry = {r[0]: r[1] for r in fs.execute("SELECT code,industry_name FROM stock_dim")}
    fs.close()

    cols = ("code,dir,chg,zt,dt,zb,yz,tz,wk,lbc,dtc,pos250,ret250,ret20,vr5,vola20,amt_ratio,"
            + ",".join(FLAGS36))
    rows = [dict(zip(cols.split(","), r)) for r in con.execute(
        "SELECT %s FROM mover_daily WHERE date=?" % cols, (dmax,))]
    con.close()
    up = sorted((r for r in rows if r["dir"] == 1), key=lambda r: -r["chg"])
    dn = sorted((r for r in rows if r["dir"] == -1), key=lambda r: r["chg"])

    def flag_labels(r):
        labs = [CN36[f] for f in FLAGS36 if r[f]]
        if not labs:
            return "-"
        if len(labs) > 6:
            return "|".join(labs[:6]) + "|等"
        return "|".join(labs)

    def table(group):
        out = ["| 代码 | 名称 | 行业 | chg% | 板类 | 连板 | 形态标签 | pos250 | ret250"
               " | ret20 | vr5 | vola20 | amt_ratio |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in group:
            c6 = str(r["code"]).zfill(6)
            nm = get_name(c6)
            if nm is None:
                nm = "?"
            ind = industry.get(int(str(r["code"])), None) or "-"
            lb = r["lbc"] if r["dir"] == 1 else r["dtc"]
            bt = board_text(r["dir"], r["zt"], r["dt"], r["zb"], r["yz"], r["tz"])
            out.append("| %s | %s | %s | %s | %s | %d | %s | %s | %s | %s | %s | %s | %s |" % (
                c6, nm, ind, fmt(r["chg"], 2), bt, lb, flag_labels(r),
                fmt(r["pos250"], 1), fmt(r["ret250"], 2), fmt(r["ret20"], 2),
                fmt(r["vr5"], 2), fmt(r["vola20"], 4), fmt(r["amt_ratio"], 2)))
        return out

    def top10(group):
        cnt = [0] * 36
        for r in group:
            for i, f in enumerate(FLAGS36):
                if r[f]:
                    cnt[i] += 1
        order = sorted(range(36), key=lambda i: (-cnt[i], i))
        items = ["%s(%d)" % (CN36[FLAGS36[i]], cnt[i]) for i in order if cnt[i] > 0][:10]
        return " | ".join(items) if items else "无命中"

    md_date, md_nup, md_ndn, md_nfl, md_pct20, md_shr, md_cyb = md
    lines = [
        "# ±7%%异动股画像日报 %d" % dmax,
        "",
        "- 交易日: %d (mover date_max)" % dmax,
        "- 市场宽度(%d, fullseries.market_daily 最新行): 上涨 %d / 下跌 %d / 平 %d,"
        " 站上20日线占比 %s%%, 上证日收益 %s%%, 创业板指日收益 %s%%" % (
            md_date, md_nup, md_ndn, md_nfl, fmt(md_pct20, 2), fmt(md_shr, 2), fmt(md_cyb, 2)),
        "- 当日异动家数(|chg|>=7): %d (上涨 %d / 下跌 %d), 其中涨停 %d / 跌停 %d" % (
            n_up + n_dn, n_up, n_dn, n_zt, n_dt),
        "- 口径声明: 特征与筛选同源(fullseries.stock_daily 同行拷贝); 板类阈值沿用"
        " zt_pool_derived_build(30前缀20cm/其余10cm, pct∈[th,th+0.35] 复权收益口径,"
        " 炸板=盘中触阈未封住, 跌停镜像, ST五厘板不可识别); 连板列=跨停牌有效bar串口径"
        "(上涨=涨停连板lbc, 下跌=跌停连板dtc, 与zt_pool boards口径不同); 36形态判定式逐位"
        "复用 portrait_hr7_runner compute_flags36; 行业列=申万L1快照"
        "(industry_group_map_snapshot 20261018, 非PIT, 缺失'-'); 名称缺失标'?'并如实;"
        " 板类已知保守偏差=低股价取整真实涨停可超带上沿(如300338), 按池口径判未封不私改;"
        " 本报告为侦察级画像, 零交易权, 不构成任何操作依据。",
        "",
        "## 上涨组明细(chg 降序, 共 %d 只)" % len(up),
        "",
    ]
    lines += table(up) if up else ["(当日无)"]
    lines += ["", "上涨组 36 标签计数 Top10: %s" % top10(up), "",
              "## 下跌组明细(chg 升序, 共 %d 只)" % len(dn), ""]
    lines += table(dn) if dn else ["(当日无)"]
    lines += [
        "",
        "下跌组 36 标签计数 Top10: %s" % top10(dn),
        "",
        "---",
        "生成器: universe_mover7_portrait.py (run1) | mover rows=%d days=%d codes=%d"
        " | 数据: fullseries date_max=%d / qfq max=%d / zt_pool max=%d"
        " | 内置闸门已通过: freshness; ④ qfq计数=%d vs day_summary=%d 差=%d;"
        " ⑤ 对账日=%d 世界一致严格比对=%d行/pool行=%d/旧世界豁免=%d/炸板<7%%宇宙外=%d/方向1缺口=%d 失配=0"
        " | 报告无时间戳(确定性输出) | 侦察级零交易权" % (
            rcount, dcount, ccount, fs_dmax, qfq_dmax, pool_dmax,
            gate4[0], gate4[1], abs(gate4[0] - gate4[1]),
            gate5[0], gate5[1], gate5[2], gate5[3], gate5[4], gate5[5]),
        "",
    ]
    out_path = os.path.join(REPORT_DIR, "universe_mover7_brief_%d.md" % dmax)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    log("报告已写: %s" % out_path)


if __name__ == "__main__":
    _semi = OUT2_DB if (len(sys.argv) > 1 and sys.argv[1] == "run2") else OUT_DB
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as e:  # noqa: BLE001 未预期异常=结构化失败+清残品(20261124 23:41 事故教训)
        die("未预期异常: %r" % (e,), path=_semi)
