#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
portrait_attr_v4_features_20261125.py —— 画像归因 v4：多维特征底表（段启动前第20个交易日快照 × 41 特征）

性质：纯描述性研究的底表构建。只读全部数据源（sqlite mode=ro）、零交易权、无交易原语、
      不改任何既有文件（只新建本脚本与 data/portrait_attr_v4_snapshots.* 产物）、不碰 git。

规格真源：data/PREREG_PORTRAIT_ATTR_V4_BLUEPRINT_20261125.json（特征清单以 feature_groups_frozen 为准）。
          启动即校验指纹（fingerprint 置空后 json.dumps(ensure_ascii=False, indent=1) 的 sha256 前16位），
          不一致 exit 3；self_check 不一致 exit 4。

一行 = regime_segments 的一个状态段(UP/DOWN/RANGE, is_confirmed 任意)的「启动前快照」：
  s0    = 段 start_date 当日或之后首个该股有效交易日(close>0 AND volume>0)
  快照日 = s0 之前第 20 个该股有效交易日（历史不足 20 根 → 跳过并计数）
  所有特征只用快照日及以前数据；唯一前瞻例外 = unlock_30 / unlock_pct_30（蓝图已声明仅作描述）。

列顺序 = 蓝图 7 组特征罗列顺序（共 41 列，列名严格取冒号前名称），其后为辅助列。
输出：
  data/portrait_attr_v4_snapshots.parquet（pyarrow 不可用时回退 .npz）
  data/portrait_attr_v4_snapshots_meta.json

口径决定（全部同步写入 meta.caliber_notes 与 meta.data_anomalies）：
  * G1 量价特征取该股自身有效 K 线序列；事件窗口（龙虎榜/涨停/业绩预告）建在全市场交易日历上：
    W20 = 快照日及之前共 20 个交易日、W60 = 共 60 个，含快照日，按日期区间判定。
  * 覆盖率规则：某特征的回看窗口必须完整落在数据源覆盖区间内，否则 NaN（不把「源里没有」记成 0）。
  * 龙虎榜席位：同一席位同一上榜日可能同时出现在买/卖榜、或多条上榜原因里（金额完全相同的重复行），
    且「连续三个交易日」类榜因为 3 日累计金额。处理 = 每个上榜日优先只用单日口径榜单（同一席位只计一次），
    当日仅有 3 日口径榜单时按交易所当日公布口径原样计入（meta 记录占比）。金额单位：原始=元，入库=万元。
  * 涨停池 zt_pool 为 qfq 派生表，seal_amount / turnover 两列由上游按设计置 NULL（全表 100% 空）：
    zt_seal_ratio_last 无源 → 全 NaN；zt_turnover_last 改用 daily_basic.turnover_rate（涨停当日、同一概念）。
  * PE/PB 自身分位 = 该股 daily_basic 最近 250 行窗口内、正值样本中 <= 当日值的占比（要求窗口满 250 行）。
  * PIT 表：roe 列在部分报告期为百分数量纲（其余为小数），按行内恒等式 ROE=EPS/BPS 识别后归一为小数；
    lev 列实为杜邦权益乘数(总资产/净资产)，按蓝图「资产负债率」换算 = 1 - 1/lev；
    eps 列实为 E/P（=EPS/ref_close），按蓝图「EPS同比」先还原每股收益 eps×ref_close 再算同比。
  * 龙虎榜机构「只出现在买方」= 窗口内出现过机构席位且从未出现在卖方榜（严格语义）。
"""

import hashlib
import json
import os
import sqlite3
import sys
import time
import traceback

import numpy as np

# ───────────────────────── 路径与常量 ─────────────────────────
ROOT = 'D:/zcodesj'
BLUEPRINT = ROOT + '/data/PREREG_PORTRAIT_ATTR_V4_BLUEPRINT_20261125.json'
SCRIPT_REL = 'analysis/portrait_attr_v4_features_20261125.py'
QFA_DB = 'D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db'
FUND_DB = 'D:/workbuddyspace/databases/fundamental_data.db'
REGIME_DB = ROOT + '/data/universe_portrait_regime.db'
ZT_DB = ROOT + '/data/zt_pool_history.db'
PIT_DB = ROOT + '/factor_pit.db'
EVT_DB = ROOT + '/event_calendar.db'
FULL_DB = ROOT + '/data/universe_portrait_fullseries.db'

OUT_DIR = ROOT + '/data'
OUT_PARQUET = OUT_DIR + '/portrait_attr_v4_snapshots.parquet'
OUT_NPZ = OUT_DIR + '/portrait_attr_v4_snapshots.npz'
OUT_META = OUT_DIR + '/portrait_attr_v4_snapshots_meta.json'

K_SNAP = 20                      # 快照 = s0 前第 20 个有效交易日
STATE_CODE = {'UP': 1, 'DOWN': 2, 'RANGE': 3}
STATE_NAME = {1: 'UP', 2: 'DOWN', 3: 'RANGE'}
FC_POS = ('预增', '略增', '扭亏', '续盈')
FC_NEG = ('预减', '略减', '首亏', '续亏')
CHUNK = 50000

# self_check 样本：3 只样本股各 2 个段，元素 = (code6, 段 start_date)。选取说明写入 meta.self_check.sample_rule。
#   600519 贵州茅台：20210218(DOWN) 四项均有确定值；20260629(UP) 覆盖 预告超出源覆盖记 NaN / PE 占位 0 记 NaN
#   000001 平安银行：20230131(DOWN) lhb_on_20=1 带净买；20210419(UP) 四项均有确定值
#   300750 宁德时代：20200324(UP) lhb_on_20=1 且 forecast_pos_60=1、PE 分位窗口不足；20261106(DOWN) roe 百分数量纲归一 + 预告缺口
SELF_CHECK_SAMPLES = [
    ('600519', 20210218),
    ('600519', 20260629),
    ('000001', 20230131),
    ('000001', 20210419),
    ('300750', 20200324),
    ('300750', 20261106),
]

# 特征清单（由蓝图在 main() 中填充）：ALL_COLS = 41 列罗列顺序；G1_NAMES = 第一组 8 个量价基线特征名
ALL_COLS = []
G1_NAMES = []

T0 = time.time()


def log(msg):
    print('[%7.1fs] %s' % (time.time() - T0, msg), flush=True)


def ro(path):
    """只读连接。busy timeout 放宽到 120 秒：本机有定时任务并发写这些库，遇到瞬时写锁时等待而不是直接失败。"""
    return sqlite3.connect('file:' + path + '?mode=ro', uri=True, timeout=120.0)


# ───────────────────────── 规格真源：指纹 + 特征清单 ─────────────────────────
def check_fingerprint(bp):
    declared = str(bp.get('fingerprint', ''))
    d2 = dict(bp)
    d2['fingerprint'] = ''
    s = json.dumps(d2, ensure_ascii=False, indent=1)
    got = hashlib.sha256(s.encode('utf-8')).hexdigest()[:16]
    if got != declared:
        log('蓝图指纹不一致：声明=%s 实算=%s' % (declared, got))
        return None
    log('蓝图指纹校验通过：%s' % got)
    return got


def parse_features(bp):
    """蓝图 feature_groups_frozen → ({组名: [特征名]}, [全部特征名按罗列顺序])。列名 = 冒号前名称。"""
    group_cols = {}
    all_cols = []
    for gname, items in bp['feature_groups_frozen'].items():
        names = []
        for it in items:
            nm = str(it).replace('：', ':').split(':', 1)[0].strip()
            if not nm or not nm.replace('_', '').isalnum():
                raise RuntimeError('蓝图特征名无法解析: %r' % (it,))
            names.append(nm)
        group_cols[gname] = names
        all_cols.extend(names)
    if len(all_cols) != 41 or len(set(all_cols)) != 41:
        raise RuntimeError('蓝图特征数应为 41 且唯一，实得 %d / 唯一 %d' % (len(all_cols), len(set(all_cols))))
    return group_cols, all_cols


# ───────────────────────── 滚动原语（与 analysis/feature_attr_v2_20261120.py 同式，逐行复制） ─────────────────────────
def ma_cumsum(a, w):
    n = len(a)
    out = np.full(n, np.nan)
    if n < w:
        return out
    cs = np.concatenate(([0.0], np.cumsum(np.asarray(a, np.float64))))
    out[w - 1:] = (cs[w:] - cs[:-w]) / w
    return out


def roll_maxmin(a, w, fn):
    n = len(a)
    out = np.full(n, np.nan)
    if n < w:
        return out
    out[w - 1:] = fn(np.lib.stride_tricks.sliding_window_view(np.asarray(a, np.float64), w), axis=1)
    return out


def roll_std_comb(a, w):
    a = np.asarray(a, np.float64)
    m1 = ma_cumsum(a, w)
    m2 = ma_cumsum(a * a, w)
    return np.sqrt(np.maximum(m2 - m1 * m1, 0.0))


def obj_to_f64(col):
    try:
        return col.astype(np.float64)
    except (TypeError, ValueError):
        out = np.empty(len(col), np.float64)
        for k, x in enumerate(col):
            out[k] = float(x) if x is not None else np.nan
        return out


def obj_to_int64(col):
    try:
        return col.astype(np.int64)
    except (TypeError, ValueError):
        return np.array([int(str(x).replace('-', '').replace('/', '').replace(' ', '')[:8]) for x in col], np.int64)


def code6(x):
    s = str(x).strip()
    digits = ''.join(ch for ch in s if ch.isdigit())
    return digits[:6].zfill(6)


def f64(x):
    """数值列逐值转 float：NULL → NaN；个别被上游存成非数值文本（如空串 ''）的单元格同样记 NaN（数量写入 meta）。"""
    if x is None:
        return np.nan
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


# ───────────────────────── 载入工具 ─────────────────────────
def fetch_cols(con, sql, params=(), conv=None, chunk=400000):
    """分块执行 SQL → 每列一个 numpy 数组。conv[j] = (逐值转换函数, dtype)；None 表示该列直接转 float64。"""
    cur = con.execute(sql, params)
    k = len(cur.description)
    conv = list(conv) if conv is not None else [None] * k
    if len(conv) != k:
        raise RuntimeError('conv 数与列数不符')
    bufs = [[] for _ in range(k)]
    while True:
        rows = cur.fetchmany(chunk)
        if not rows:
            break
        n = len(rows)
        for j in range(k):
            fn, dt = conv[j] if conv[j] is not None else (f64, np.float64)
            bufs[j].append(np.fromiter((fn(r[j]) for r in rows), dtype=dt, count=n))
    out = []
    for j in range(k):
        dt = conv[j][1] if conv[j] is not None else np.float64
        if not bufs[j]:
            out.append(np.empty(0, dtype=dt))
        elif len(bufs[j]) == 1:
            out.append(bufs[j][0])
        else:
            out.append(np.concatenate(bufs[j]))
    return out


class ByCode:
    """按 code6(int64) 分组的列式存储；组内按 date_idx 列升序。presorted=True 时跳过重排（已校验有序）。"""

    def __init__(self, cols, presorted=False, code_idx=0, date_idx=1):
        n = len(cols[0])
        if presorted:
            # 校验：code 非降；且与前一行同 code 的行，其 date 也非降（即组内按日期升序）
            if n > 1:
                dc = np.diff(cols[code_idx])
                if not (np.all(dc >= 0) and np.all(np.diff(cols[date_idx])[dc == 0] >= 0)):
                    raise RuntimeError('presorted 数据实际无序')
        else:
            order = np.lexsort((cols[date_idx], cols[code_idx]))
            cols = [c[order] for c in cols]
        self.cols = cols
        uniq, starts = np.unique(cols[code_idx], return_index=True)
        self.index = {int(u): i for i, u in enumerate(uniq)}
        self.starts = starts
        self.ends = np.append(starts[1:], n)
        self.n_rows = n

    def get(self, code_u):
        i = self.index.get(int(code_u))
        if i is None:
            return None
        lo, hi = int(self.starts[i]), int(self.ends[i])
        return tuple(c[lo:hi] for c in self.cols)


def cnt_in(ev, lo, hi):
    """升序事件日数组 ev 中落在 [lo, hi] 的个数（lo/hi 为数组；空窗当 lo>hi 时返回 0）。"""
    n_hi = np.searchsorted(ev, hi, 'right')
    n_lo = np.searchsorted(ev, lo, 'left')
    return np.maximum(n_hi - n_lo, 0)


def win_sum(cs, lo, hi):
    """cs = concatenate([0], cumsum(vals))；返回事件位置区间 [lo, hi) 的和。"""
    return cs[hi] - cs[lo]


def add_days(d8, k):
    """'YYYYMMDD' int 数组加 k 个自然日 → 'YYYYMMDD' int 数组（numpy 不认 YYYYMMDD 字符串，须先转 ISO 格式）。"""
    iso = ['%04d-%02d-%02d' % (x // 10000, x // 100 % 100, x % 100) for x in np.asarray(d8).tolist()]
    dt = np.asarray(iso, dtype='datetime64[D]') + np.timedelta64(k, 'D')
    return np.char.replace(np.datetime_as_string(dt, unit='D'), '-', '').astype(np.int64)


def file_stat(path):
    st = os.stat(path)
    return {'path': path, 'size': int(st.st_size), 'mtime': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime))}


def py(o):
    """numpy 标量/数组 → JSON 可序列化对象（NaN → None）。"""
    if isinstance(o, dict):
        return {str(k): py(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [py(v) for v in o]
    if isinstance(o, np.ndarray):
        return [py(v) for v in o.tolist()]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if (v != v or v in (np.inf, -np.inf)) else v
    if isinstance(o, np.bool_):
        return bool(o)
    return o


# ───────────────────────── 数据源装载（全部只读） ─────────────────────────
_I64 = lambda x: int(x)            # noqa: E731
_C6 = lambda x: int(code6(x))      # noqa: E731


def load_regime():
    con = ro(REGIME_DB)
    rows = con.execute('SELECT code, state, start_date, end_date, is_confirmed '
                       'FROM regime_segments ORDER BY code, start_date').fetchall()
    built = con.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
    con.close()
    by = {}
    conf = {0: 0, 1: 0}
    for code, state, s, e, ic in rows:
        k = STATE_CODE.get(str(state).strip().upper())
        if k is None:
            raise RuntimeError('regime_segments 出现未知 state=%r（只允许 UP/DOWN/RANGE）' % (state,))
        g = by.setdefault(code6(code), ([], [], [], []))
        g[0].append(int(s))
        g[1].append(int(e))
        g[2].append(k)
        g[3].append(1 if int(ic) == 1 else 0)
        conf[1 if int(ic) == 1 else 0] += 1
    out = {}
    for c6v, (ss, se, sc, cf) in by.items():
        order = np.argsort(np.asarray(ss, np.int64), kind='stable')
        out[c6v] = (np.asarray(ss, np.int64)[order], np.asarray(se, np.int64)[order],
                    np.asarray(sc, np.int8)[order], np.asarray(cf, np.int8)[order])
    meta = {'rows': int(len(rows)), 'codes': len(out),
            'built_at': built[0] if built else None,
            'is_confirmed_dist': {str(k): v for k, v in conf.items()}}
    return out, meta


def load_daily_basic():
    """daily_basic → (ByCode(code, date, pe_ttm, pb, circ_mv, turnover_rate), {date: 当日 circ_mv 升序数组}, meta)。"""
    con = ro(FUND_DB)
    cols = fetch_cols(con, 'SELECT ts_code, trade_date, pe_ttm, pb, circ_mv, turnover_rate '
                          'FROM daily_basic ORDER BY ts_code, trade_date',
                      conv=[(_C6, np.int64), (_I64, np.int64), None, None, None, None])
    txt = con.execute("SELECT SUM(typeof(pe_ttm)='text'), SUM(typeof(pb)='text'), "
                      "SUM(typeof(circ_mv)='text'), SUM(typeof(turnover_rate)='text') FROM daily_basic").fetchone()
    byp = con.execute("SELECT substr(ts_code,1,2), COUNT(DISTINCT ts_code), MIN(trade_date), MAX(trade_date), COUNT(*) "
                      "FROM daily_basic GROUP BY 1 ORDER BY 1").fetchall()
    zero = con.execute("SELECT SUM(pb=0), SUM(pe_ttm=0), SUM(turnover_rate=0), SUM(circ_mv=0) FROM daily_basic").fetchone()
    con.close()
    dbc = ByCode(cols, presorted=True, code_idx=0, date_idx=1)
    d, pe, pb, cmv = cols[1], cols[2], cols[3], cols[4]
    ok = cmv > 0
    dd, vv = d[ok], cmv[ok]
    order = np.lexsort((vv, dd))
    dd, vv = dd[order], vv[order]
    uniq, starts = np.unique(dd, return_index=True)
    ends = np.append(starts[1:], len(dd))
    circ_by_date = {int(u): vv[int(a):int(b)] for u, a, b in zip(uniq, starts, ends)}
    meta = {'rows': int(len(d)), 'codes': len(dbc.index), 'dates': len(circ_by_date),
            'date_min': int(d.min()), 'date_max': int(d.max()),
            'rows_pe_null': int(np.isnan(pe).sum()), 'rows_pe_nonpos': int((pe <= 0).sum()),
            'rows_pb_null': int(np.isnan(pb).sum()), 'rows_pb_nonpos': int((pb <= 0).sum()),
            'rows_circ_mv_nonpos': int((~ok).sum()),
            'text_cells_in_numeric_columns': {'pe_ttm': int(txt[0]), 'pb': int(txt[1]), 'circ_mv': int(txt[2]),
                                              'turnover_rate': int(txt[3])},
            'placeholder_zero_cells': {'pb_eq_0': int(zero[0]), 'pe_ttm_eq_0': int(zero[1]),
                                       'turnover_rate_eq_0': int(zero[2]), 'circ_mv_eq_0': int(zero[3])},
            'codes_by_prefix2': {p: {'codes': int(c), 'date_min': int(a), 'date_max': int(b), 'rows': int(n)}
                                 for p, c, a, b, n in byp}}
    return dbc, circ_by_date, meta


LHB_SQL = """
WITH raw AS MATERIALIZED (
  SELECT substr(ts_code,1,6)              AS c6,
         CAST(replace(trade_date,'-','') AS INTEGER) AS d8,
         side, operate_dept_name AS nm, IFNULL(buy,0.0) AS b, IFNULL(sell,0.0) AS s,
         (explanation LIKE '%交易日%' OR explanation LIKE '%期间%' OR explanation LIKE '%累计%') AS multi
  FROM lhb_seat_detail),
daycls AS MATERIALIZED (
  SELECT c6, d8, MAX(NOT multi) AS has_single FROM raw GROUP BY c6, d8),
pick AS MATERIALIZED (
  SELECT r.c6, r.d8, r.side, r.nm, r.b, r.s
  FROM raw r JOIN daycls d ON d.c6 = r.c6 AND d.d8 = r.d8
  WHERE (d.has_single AND NOT r.multi) OR (NOT d.has_single)),
seats AS MATERIALIZED (
  SELECT DISTINCT c6, d8, nm, b, s FROM pick),
flags AS (
  SELECT c6, d8, MAX(side='BUY' AND nm LIKE '%机构专用%') AS ib,
                MAX(side='SELL' AND nm LIKE '%机构专用%') AS isell
  FROM pick WHERE nm LIKE '%机构专用%' GROUP BY c6, d8)
SELECT seats.c6, seats.d8,
  SUM(CASE WHEN nm LIKE '%机构专用%' THEN b - s ELSE 0 END) / 10000.0 AS inst_net,
  SUM(CASE WHEN nm LIKE '%股通专用%' THEN b - s ELSE 0 END) / 10000.0 AS north_net,
  SUM(CASE WHEN nm LIKE '%拉萨%'    THEN b - s ELSE 0 END) / 10000.0 AS lasa_net,
  IFNULL(f.ib, 0), IFNULL(f.isell, 0), MAX(dc.has_single)
FROM seats
JOIN daycls dc ON dc.c6 = seats.c6 AND dc.d8 = seats.d8
LEFT JOIN flags f ON f.c6 = seats.c6 AND f.d8 = seats.d8
GROUP BY seats.c6, seats.d8 ORDER BY 1, 2
"""


def load_lhb():
    """龙虎榜席位明细 → 每股每日机构/北向/拉萨净买(万元) + 机构在买榜/卖榜标记（一条 SQL 单次扫描聚合）。"""
    con = ro(FUND_DB)
    cols = fetch_cols(con, LHB_SQL, chunk=200000,
                      conv=[(_C6, np.int64), (_I64, np.int64), None, None, None,
                            (_I64, np.int64), (_I64, np.int64), (_I64, np.int64)])
    st = con.execute('SELECT COUNT(*), MIN(trade_date), MAX(trade_date) FROM lhb_seat_detail').fetchone()
    units = con.execute("SELECT COUNT(*) FROM lhb_seat_detail WHERE operate_dept_name LIKE '%机构专用%' "
                        "AND operate_dept_name != '机构专用'").fetchone()[0]
    con.close()
    lhbc = ByCode(cols, presorted=True, code_idx=0, date_idx=1)
    used_single = cols[7]
    meta = {'rows_raw': int(st[0]), 'date_min': int(str(st[1]).replace('-', '')),
            'date_max': int(str(st[2]).replace('-', '')), 'stock_days': int(len(used_single)),
            'stock_days_single_day_list': int((used_single == 1).sum()),
            'stock_days_multi_day_fallback': int((used_single == 0).sum()),
            'inst_name_containing_other_broker': int(units)}
    return lhbc, meta


def load_dtn():
    """dragon_tiger_new 个股上榜日（去重）→ ByCode(date)。"""
    con = ro(FUND_DB)
    cols = fetch_cols(con, 'SELECT DISTINCT substr(ts_code,1,6) AS c, CAST(trade_date AS INTEGER) AS d '
                          'FROM dragon_tiger_new ORDER BY 1, 2', conv=[(_C6, np.int64), (_I64, np.int64)])
    con.close()
    bc = ByCode(cols, presorted=True, code_idx=0, date_idx=1)
    return bc, {'stock_days': int(bc.n_rows), 'date_min': int(cols[1].min()), 'date_max': int(cols[1].max())}


def load_zt():
    """zt_pool → ByCode(code, date, is_zt)；is_zt=1 为涨停封板(zt)，0 为炸板(zha)。"""
    con = ro(ZT_DB)
    stats = con.execute('SELECT zt_stat, COUNT(*) FROM zt_pool GROUP BY 1').fetchall()
    nulls = con.execute('SELECT SUM(seal_amount IS NULL), SUM(turnover IS NULL), SUM(amount IS NULL), '
                        'SUM(first_time IS NULL), SUM(break_cnt IS NULL) FROM zt_pool').fetchone()
    note = con.execute('SELECT note FROM build_log LIMIT 1').fetchone()
    cols = fetch_cols(con, 'SELECT code, CAST(date AS INTEGER), zt_stat FROM zt_pool ORDER BY code, date',
                      conv=[(_C6, np.int64), (_I64, np.int64),
                            (lambda x: 1 if str(x) == 'zt' else 0, np.int8)])
    con.close()
    if any(r[0] not in ('zt', 'zha') for r in stats):
        raise RuntimeError('zt_pool 出现未知 zt_stat: %r' % (stats,))
    bc = ByCode(cols, presorted=True, code_idx=0, date_idx=1)
    prefixes = sorted(set(code6(int(c))[0:3] for c in np.unique(cols[0])))
    meta = {'rows': int(bc.n_rows), 'codes': len(bc.index), 'date_min': int(cols[1].min()),
            'date_max': int(cols[1].max()), 'zt_rows': int((cols[2] == 1).sum()),
            'zha_rows': int((cols[2] == 0).sum()),
            'seal_amount_null_rows': int(nulls[0]), 'turnover_null_rows': int(nulls[1]),
            'amount_null_rows': int(nulls[2]), 'first_time_null_rows': int(nulls[3]),
            'break_cnt_null_rows': int(nulls[4]),
            'code_prefix3_covered': prefixes, 'build_note': note[0] if note else None}
    # 覆盖板块（前缀3位）→ 是否被 zt_pool 覆盖
    cover = sorted(set(p[0:2] for p in prefixes))
    return bc, cover, meta


def load_forecast():
    con = ro(FUND_DB)
    types = dict(con.execute('SELECT type, COUNT(*) FROM forecast GROUP BY 1').fetchall())
    cols = fetch_cols(con, 'SELECT substr(ts_code,1,6), CAST(ann_date AS INTEGER), type FROM forecast',
                      conv=[(_C6, np.int64), (_I64, np.int64),
                            (lambda x: 1 if str(x) in FC_POS else (-1 if str(x) in FC_NEG else 0), np.int8)])
    con.close()
    bc = ByCode(cols, presorted=False, code_idx=0, date_idx=1)
    return bc, {'rows': int(bc.n_rows), 'date_min': int(cols[1].min()), 'date_max': int(cols[1].max()),
                'type_dist': {str(k): int(v) for k, v in types.items()}}


def load_pit():
    """PIT 因子表 → (ByCode, 每股 {report_date: 行号} 的构建所需列, roe 量纲归一信息, meta)。"""
    con = ro(PIT_DB)
    cols = fetch_cols(con, 'SELECT code, report_date, pit_avail_date, roe, droe, lev, pm, ato, eps, bp, ref_close, ep '
                          'FROM stock_factors_fundamental_pit_v2',
                      conv=[(_C6, np.int64), (_I64, np.int64), (_I64, np.int64), None, None, None,
                            None, None, None, None, None, None])
    con.close()
    code, rd, pa, roe, droe, lev, pm, ato, eps, bp, refc, ep = cols
    order = np.lexsort((rd, pa, code))
    cols = [c[order] for c in cols]
    code, rd, pa, roe, droe, lev, pm, ato, eps, bp, refc, ep = cols

    # roe 量纲识别：行内恒等式 ROE = EPS/BPS = eps/bp（eps=E/P, bp=B/P，价格项相消）
    ok = np.isfinite(roe) & np.isfinite(eps) & np.isfinite(bp) & (eps != 0) & (bp > 0)
    ratio = np.full(len(roe), np.nan)
    with np.errstate(divide='ignore', invalid='ignore'):
        ratio[ok] = roe[ok] * bp[ok] / eps[ok]
    is_pct = np.isfinite(ratio) & (np.abs(ratio - 100.0) <= 2.0)
    is_frac = np.isfinite(ratio) & (np.abs(ratio - 1.0) <= 0.02)
    pct_parts = {}
    dupont_n = dupont_ok = 0
    for r in np.unique(rd):
        m = rd == r
        n_chk = int((m & np.isfinite(ratio)).sum())
        n_pct = int((m & is_pct).sum())
        n_frac = int((m & is_frac).sum())
        if n_chk >= 100 and n_frac == 0 and n_pct / n_chk >= 0.99:
            pct_parts[int(r)] = {'rows': int(m.sum()), 'identity_checked': n_chk, 'identity_pct_scale': n_pct,
                                 'roe_null': int((m & ~np.isfinite(roe)).sum()),
                                 'lev_null': int((m & ~np.isfinite(lev)).sum()),
                                 'pm_null': int((m & ~np.isfinite(pm)).sum()),
                                 'ato_null': int((m & ~np.isfinite(ato)).sum()),
                                 'droe_null': int((m & ~np.isfinite(droe)).sum()),
                                 'eps_null': int((m & ~np.isfinite(eps)).sum())}
    scale = np.ones(len(roe))
    for r in pct_parts:
        scale[rd == r] = 0.01
    with np.errstate(invalid='ignore'):
        allm = np.isfinite(roe) & np.isfinite(pm) & np.isfinite(ato) & np.isfinite(lev)
        dupont_n = int(allm.sum())
        dupont_ok = int((allm & (np.abs(roe - pm * ato * lev) <= 1e-3 * np.maximum(np.abs(roe), 1e-9))).sum())
    both = np.isfinite(eps) & np.isfinite(ep)
    eps_eq_ep = int((both & (eps == ep)).sum())
    cols[3] = roe * scale
    bc = ByCode(cols, presorted=True, code_idx=0, date_idx=2)
    c2 = ro(PIT_DB)
    byp = c2.execute("SELECT substr(code,1,2), COUNT(DISTINCT code), COUNT(*), MIN(report_date), MAX(report_date) "
                     "FROM stock_factors_fundamental_pit_v2 GROUP BY 1 ORDER BY 1").fetchall()
    c2.close()
    meta = {'rows': int(len(roe)), 'codes': len(bc.index), 'report_date_min': int(rd.min()),
            'report_date_max': int(rd.max()), 'pit_avail_min': int(pa.min()), 'pit_avail_max': int(pa.max()),
            'roe_pct_scale_partitions': pct_parts,
            'roe_rows_rescaled': int((scale != 1.0).sum()),
            'dupont_identity_roe_eq_pm_x_ato_x_lev': {'checked': dupont_n, 'hold': dupont_ok},
            'eps_equals_ep': {'checked': int(both.sum()), 'equal': eps_eq_ep},
            'eps_null': int((~np.isfinite(eps)).sum()), 'bp_null': int((~np.isfinite(bp)).sum()),
            'lev_null': int((~np.isfinite(lev)).sum()), 'lev_lt_1': int((lev < 1).sum()),
            'lev_min': float(np.nanmin(lev)), 'lev_max': float(np.nanmax(lev)),
            'codes_by_prefix2': {p: {'codes': int(c), 'rows': int(n), 'report_date_min': int(a), 'report_date_max': int(b)}
                                 for p, c, n, a, b in byp}}
    return bc, meta


def load_unlock():
    con = ro(EVT_DB)
    cols = fetch_cols(con, "SELECT code, CAST(replace(float_date,'-','') AS INTEGER), ratio "
                          "FROM restricted_release_hist_em ORDER BY code, 2",
                      conv=[(_C6, np.int64), (_I64, np.int64), None])
    fd = con.execute('SELECT MIN(fetch_date), MAX(fetch_date), COUNT(DISTINCT source) FROM restricted_release_hist_em').fetchone()
    con.close()
    bc = ByCode(cols, presorted=True, code_idx=0, date_idx=1)
    return bc, {'rows': int(bc.n_rows), 'codes': len(bc.index), 'date_min': int(cols[1].min()),
                'date_max': int(cols[1].max()), 'fetch_date_min': fd[0], 'fetch_date_max': fd[1],
                'ratio_null': int(np.isnan(cols[2]).sum()), 'ratio_nonpos': int((cols[2] <= 0).sum()),
                'ratio_max': float(np.nanmax(cols[2]))}


def load_industry():
    con = ro(FULL_DB)
    rows = con.execute('SELECT code, industry_name FROM stock_dim').fetchall()
    con.close()
    return {code6(c): str(nm) for c, nm in rows if nm}, len(rows)


def load_sentiment():
    """feature_market_sentiment（trade_date 实为 'YYYY-MM-DD'）→ {date8: (limit_up, limit_down)}。
    同一交易日存在重复行时取 rowid 最小的一行（重复行为上游流水线重复累加产生的翻倍行）。"""
    con = ro(FUND_DB)
    rows = con.execute('SELECT trade_date, limit_up, limit_down FROM feature_market_sentiment '
                       'ORDER BY trade_date, rowid').fetchall()
    con.close()
    d = {}
    dup = 0
    for td, lu, ld in rows:
        k = int(str(td).replace('-', '').replace('/', ''))
        if k in d:
            dup += 1
            continue
        d[k] = (float(lu), float(ld))
    ks = sorted(d)
    return d, {'rows': len(rows), 'dates': len(d), 'duplicate_rows_dropped': dup,
               'date_min': ks[0], 'date_max': ks[-1], 'date_format_raw': str(rows[0][0]) if rows else None}


def lhb_unit_evidence(con_fund, con_qfa, n_sample=2000):
    """实证 lhb_seat_detail 金额单位：单日口径榜的 accum_amount 应等于当日 qfq 成交额(元)。"""
    rows = con_fund.execute(
        "SELECT DISTINCT ts_code, trade_date, accum_amount FROM lhb_seat_detail "
        "WHERE trade_date >= '2023-01-01' AND accum_amount > 0 AND explanation NOT LIKE '%交易日%' "
        "AND explanation NOT LIKE '%期间%' AND explanation NOT LIKE '%累计%' ORDER BY ts_code, trade_date LIMIT ?",
        (n_sample,)).fetchall()
    rat = []
    for ts, td, acc in rows:
        r = con_qfa.execute('SELECT amount FROM stock_daily_meta_qfq WHERE code=? AND date=?',
                            (ts[:6], td.replace('-', ''))).fetchone()
        if r and r[0]:
            rat.append(acc / r[0])
    a = np.asarray(rat, dtype=np.float64)
    if not len(a):
        return {'n': 0}
    return {'n': int(len(a)), 'median_accum_amount_over_qfq_amount': float(np.median(a)),
            'share_within_1pct': float((np.abs(a - 1.0) < 0.01).mean())}


# ───────────────────────── 特征计算 ─────────────────────────
def compute_g1(o, h, l, c, v, amt, turn):
    """G1 量价基线 8 特征 —— 与 analysis/feature_attr_v2_20261120.py compute_all 的对应片段完全同式
    （v2 多算了 o/h/l/v 之外的 43 个特征，这里只需这 8 个；公式逐行复制）。返回 dict(name -> float64 数组)。"""
    n = len(c)
    pc = np.empty(n)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    f = {}
    with np.errstate(divide='ignore', invalid='ignore'):
        ret1 = c / pc - 1.0
        rmin60 = roll_maxmin(c, 60, np.min)
        rmax60 = roll_maxmin(c, 60, np.max)
        f['pos60'] = (c - rmin60) / (rmax60 - rmin60)
        rmin250 = roll_maxmin(c, 250, np.min)
        rmax250 = roll_maxmin(c, 250, np.max)
        f['pos250'] = (c - rmin250) / (rmax250 - rmin250)
        ma5 = ma_cumsum(c, 5)
        ma10 = ma_cumsum(c, 10)
        ma20 = ma_cumsum(c, 20)
        ma60 = ma_cumsum(c, 60)
        f['ma_align_dn'] = ((ma5 < ma10) & (ma10 < ma20) & (ma20 < ma60)).astype(np.float64)
        f['bias20'] = c / ma20 - 1.0

        def shift_fill(a, k):
            s = np.empty(n)
            s[:min(k, n)] = a[0]
            if k < n:
                s[k:] = a[:-k]
            return s

        f['ret20'] = c / shift_fill(c, 20) - 1.0
        f['vola20'] = roll_std_comb(ret1, 20)

        f['turn_pctl60'] = np.full(n, np.nan)
        if n >= 60:
            W = np.lib.stride_tricks.sliding_window_view(turn, 60)
            last = W[:, -1]
            wnan = np.isnan(W).any(axis=1)
            cnt = (W <= last[:, None]).sum(axis=1) / 60.0
            f['turn_pctl60'][59:] = np.where(wnan, np.nan, cnt)

        f['amt20'] = ma_cumsum(amt, 20) / 1e6
    return f


_E_I = np.empty(0, np.int64)          # 空事件日数组
_C0 = np.zeros(1)                     # 空事件列表的前缀和（长度必须为 1，才能取 cs[0]）


def _cs(a):
    return np.concatenate(([0.0], np.cumsum(np.asarray(a, np.float64))))


def build_ctx(code_u, src):
    """把各源 ByCode 中该股的切片整理成特征计算用的上下文（全部为 numpy 数组）。"""
    ctx = {}
    g = src['dbc'].get(code_u)
    if g is None:
        ctx['db'] = None
    else:
        _, d, pe, pb, cmv, tor = g
        ctx['db'] = {'d': d, 'pe': pe, 'pb': pb, 'cmv': cmv, 'tor': tor,
                     'pe_pos': np.where(pe > 0, pe, np.nan), 'pb_pos': np.where(pb > 0, pb, np.nan)}
    g = src['lhb'].get(code_u)
    if g is None:
        ctx['lhb'] = {'d': _E_I, 'inst': _C0, 'north': _C0, 'lasa': _C0, 'bo': _C0, 'sell': _C0}
    else:
        _, d, inst, north, lasa, ib, isell, _used = g
        ctx['lhb'] = {'d': d, 'inst': _cs(inst), 'north': _cs(north), 'lasa': _cs(lasa),
                      'bo': _cs(((ib == 1) & (isell == 0)).astype(np.float64)),
                      'sell': _cs((isell == 1).astype(np.float64))}
    g = src['dtn'].get(code_u)
    ctx['dtn'] = g[1] if g is not None else _E_I
    g = src['zt'].get(code_u)
    if g is None:
        ctx['zt'] = _E_I
        ctx['zha'] = _E_I
    else:
        ctx['zt'] = g[1][g[2] == 1]
        ctx['zha'] = g[1][g[2] == 0]
    g = src['fc'].get(code_u)
    if g is None:
        ctx['fc_d'] = _E_I
        ctx['fc_pos'] = _C0
        ctx['fc_neg'] = _C0
    else:
        _, d, fp = g
        ctx['fc_d'] = d
        ctx['fc_pos'] = _cs((fp == 1).astype(np.float64))
        ctx['fc_neg'] = _cs((fp == -1).astype(np.float64))
    g = src['pit'].get(code_u)
    if g is None:
        ctx['pit'] = None
    else:
        _, rd, pa, roe, droe, lev, pm, ato, eps, bp, refc, ep = g
        ctx['pit'] = {'rd': rd, 'pa': pa, 'roe': roe, 'droe': droe, 'lev': lev, 'pm': pm, 'ato': ato,
                      'eps': eps, 'bp': bp, 'refc': refc, 'pos': {int(r): i for i, r in enumerate(rd)}}
    g = src['ul'].get(code_u)
    if g is None:
        ctx['ul_d'] = _E_I
        ctx['ul_cs'] = _C0
    else:
        ctx['ul_d'] = g[1]
        ctx['ul_cs'] = _cs(np.nan_to_num(g[2], nan=0.0))
    return ctx


def features_for_stock(code, d, g1, ctx, I, mpos, mdates, cov, circ_by_date):
    """该股全部快照行（行号数组 I；mpos = 快照日在全市场交易日历 mdates 中的位置）的 G1~G6 特征 → {特征名: float64 数组}。
    G1 取该股自身 K 线；G2/G3/G6 的事件窗口建在全市场交易日历上：W20/W60 = 快照日及之前共 20/60 个全市场交易日（含快照日）。"""
    ns = len(I)
    out = {nm: np.full(ns, np.nan) for nm in ALL_COLS}
    S = d[I]
    if np.any(mdates[mpos] != S):
        raise RuntimeError('快照日不在全市场交易日历内: %s' % code)
    # 窗口完整性：快照日之前的全市场交易日不足 19/59 个时（仅 1990~1991 年可能出现）对应窗口特征记 NaN
    full20 = mpos >= 19
    full60 = mpos >= 59
    S20 = mdates[np.maximum(mpos - 19, 0)]
    S60 = mdates[np.maximum(mpos - 59, 0)]
    with np.errstate(divide='ignore', invalid='ignore'):
        # ---- G1 量价基线（与 v2 同式） ----
        for nm in G1_NAMES:
            out[nm] = g1[nm][I]

        # ---- G2 龙虎榜 ----
        lhb = ctx['lhb']
        cov20 = full20 & (S20 >= cov['lhb'][0]) & (S <= cov['lhb'][1])
        cov60 = full60 & (S60 >= cov['lhb'][0]) & (S <= cov['lhb'][1])
        out['lhb_on_20'] = np.where(cov20, (cnt_in(ctx['dtn'], S20, S) > 0).astype(np.float64), np.nan)
        out['lhb_days_60'] = np.where(cov60, cnt_in(ctx['dtn'], S60, S).astype(np.float64), np.nan)
        lo = np.searchsorted(lhb['d'], S20, 'left')
        hi = np.searchsorted(lhb['d'], S, 'right')
        out['lhb_inst_netbuy_20'] = np.where(cov20, win_sum(lhb['inst'], lo, hi), np.nan)
        out['lhb_north_netbuy_20'] = np.where(cov20, win_sum(lhb['north'], lo, hi), np.nan)
        out['lhb_retail_netbuy_20'] = np.where(cov20, win_sum(lhb['lasa'], lo, hi), np.nan)
        buyonly = (win_sum(lhb['bo'], lo, hi) > 0) & (win_sum(lhb['sell'], lo, hi) == 0)
        out['lhb_inst_buyonly_20'] = np.where(cov20, buyonly.astype(np.float64), np.nan)

        # ---- G3 涨停与封单 ----
        zt_ok = code[:2] in cov['zt_prefix']
        zc20 = zt_ok & full20 & (S20 >= cov['zt'][0]) & (S <= cov['zt'][1])
        zc60 = zt_ok & full60 & (S60 >= cov['zt'][0]) & (S <= cov['zt'][1])
        out['zt_cnt_20'] = np.where(zc20, cnt_in(ctx['zt'], S20, S).astype(np.float64), np.nan)
        out['zt_zha_cnt_20'] = np.where(zc20, cnt_in(ctx['zha'], S20, S).astype(np.float64), np.nan)
        out['zt_cnt_60'] = np.where(zc60, cnt_in(ctx['zt'], S60, S).astype(np.float64), np.nan)
        zt_d = ctx['zt']
        pos = np.searchsorted(zt_d, S, 'right') - 1
        has = pos >= 0
        # zt_seal_ratio_last：封单额无源（zt_pool.seal_amount 全表 NULL，上游按设计置空）→ 保持 NaN
        # 最近一次封板日（含快照日当日）；该股无封板记录或不在覆盖板块 → dl = -1（无）
        dl = np.where(has, zt_d[np.maximum(pos, 0)] if len(zt_d) else -1, -1)
        db = ctx['db']
        if db is not None:
            j = np.searchsorted(db['d'], dl)
            jc = np.minimum(j, len(db['d']) - 1)
            ok = has & (j < len(db['d'])) & (db['d'][jc] == dl)
            out['zt_turnover_last'] = np.where(ok, db['tor'][jc], np.nan)

            # ---- G4 估值与市值 ----
            nd = len(db['d'])
            j = np.searchsorted(db['d'], S)
            jc = np.minimum(j, nd - 1)
            same = (j < nd) & (db['d'][jc] == S)
            pe = np.where(same, db['pe'][jc], np.nan)
            pbv = np.where(same, db['pb'][jc], np.nan)
            cmv = np.where(same, db['cmv'][jc], np.nan)
            out['pe_ttm'] = np.where(pe > 0, pe, np.nan)
            # pb：空值与恰好为 0 的占位值（daily_basic 2026 年个别日期整批为 0）记 NaN；真实负 PB（净资产为负）保留原值
            out['pb'] = np.where(pbv != 0, pbv, np.nan)
            out['log_circ_mv'] = np.where(cmv > 0, np.log(np.where(cmv > 0, cmv, 1.0)), np.nan)
            if nd >= 250:
                wv = np.lib.stride_tricks.sliding_window_view
                okj = same & (j >= 249)
                k = j[okj] - 249
                for nm, col, cur in (('pe_pct_250', db['pe_pos'], pe[okj]), ('pb_pct_250', db['pb_pos'], pbv[okj])):
                    W = wv(col, 250)[k]
                    valid = ~np.isnan(W)
                    nv = valid.sum(axis=1)
                    le = ((W <= cur[:, None]) & valid).sum(axis=1)
                    good = (nv > 0) & (cur > 0)
                    out[nm][okj] = np.where(good, le / np.maximum(nv, 1), np.nan)
            for t in np.flatnonzero(same & (cmv > 0)):
                arr = circ_by_date.get(int(S[t]))
                if arr is None or len(arr) < 2:
                    continue
                out['mv_pct_x'][t] = np.searchsorted(arr, cmv[t], 'left') / (len(arr) - 1)

        # ---- G5 基本面 PIT ----
        pit = ctx['pit']
        if pit is not None:
            pos = np.searchsorted(pit['pa'], S, 'right') - 1
            has = pos >= 0
            pc = np.maximum(pos, 0)
            out['roe_pit'] = np.where(has, pit['roe'][pc], np.nan)
            out['droe_pit'] = np.where(has, pit['droe'][pc], np.nan)
            out['pm_pit'] = np.where(has, pit['pm'][pc], np.nan)
            out['ato_pit'] = np.where(has, pit['ato'][pc], np.nan)
            out['bp_pit'] = np.where(has, pit['bp'][pc], np.nan)
            lev = pit['lev'][pc]
            lev_ok = has & (lev >= 1.0)
            out['lev_pit'] = np.where(lev_ok, 1.0 - 1.0 / np.where(lev_ok, lev, 1.0), np.nan)
            ip = np.fromiter((pit['pos'].get(int(r) - 10000, -1) for r in pit['rd'][pc]),
                             dtype=np.int64, count=ns)
            ipc = np.maximum(ip, 0)
            eps_t = pit['eps'][pc] * pit['refc'][pc]
            eps_p = pit['eps'][ipc] * pit['refc'][ipc]
            prior_ok = (ip >= 0) & (pit['pa'][ipc] <= S)
            yoy_ok = has & prior_ok & (eps_p > 0)
            out['eps_yoy_pit'] = np.where(yoy_ok, (eps_t - eps_p) / np.where(eps_p > 0, np.abs(eps_p), 1.0), np.nan)

        # ---- G6 事件 ----
        cfc = full60 & (S60 >= cov['fc'][0]) & (S <= cov['fc'][1])
        lo = np.searchsorted(ctx['fc_d'], S60, 'left')
        hi = np.searchsorted(ctx['fc_d'], S, 'right')
        out['forecast_pos_60'] = np.where(cfc, (win_sum(ctx['fc_pos'], lo, hi) > 0).astype(np.float64), np.nan)
        out['forecast_neg_60'] = np.where(cfc, (win_sum(ctx['fc_neg'], lo, hi) > 0).astype(np.float64), np.nan)
        S30 = add_days(S, 30)
        cuc = (S >= cov['ul'][0]) & (S30 <= cov['ul'][1])
        lo = np.searchsorted(ctx['ul_d'], S, 'right')
        hi = np.searchsorted(ctx['ul_d'], S30, 'right')
        out['unlock_30'] = np.where(cuc, (hi > lo).astype(np.float64), np.nan)
        out['unlock_pct_30'] = np.where(cuc, win_sum(ctx['ul_cs'], lo, hi), np.nan)
    return out


def run_pass(regime, src, mdates, circ_by_date, cov):
    """流式扫 qfq（ORDER BY code,date 走主键索引）：每股算快照特征；同时累积全市场等权日收益。
    返回 (特征分块字典, 辅助列分块字典, 市场级累积, 跳过计数, 行级统计)。"""
    con = ro(QFA_DB)
    total = con.execute('SELECT COUNT(*) FROM stock_daily_meta_qfq WHERE close>0 AND volume>0').fetchone()[0]
    acc = {nm: [] for nm in ALL_COLS}
    aux = {k: [] for k in ('code', 'snap_date', 's0_date', 'state', 'seg_start', 'seg_end', 'is_confirmed', 'seg_id')}
    mkt_sum = np.zeros(len(mdates))
    mkt_cnt = np.zeros(len(mdates))
    skip = {s: {'no_trading_day': 0, 'short_history_lt_20': 0, 'used': 0} for s in ('UP', 'DOWN', 'RANGE')}
    st_ = {'rows': 0, 'stocks': 0}
    nmk = len(mdates) - 1

    def flush(c6, rows):
        m = len(rows)
        a = np.array(rows, dtype=object)
        o = obj_to_f64(a[:, 2])
        h = obj_to_f64(a[:, 3])
        l = obj_to_f64(a[:, 4])
        c = obj_to_f64(a[:, 5])
        v = obj_to_f64(a[:, 6])
        amt = obj_to_f64(a[:, 7])
        dint = obj_to_int64(a[:, 1])
        st_['rows'] += m
        st_['stocks'] += 1
        if st_['stocks'] % 1000 == 0:
            log('进度 %d 只 / %d 行' % (st_['stocks'], st_['rows']))
        # 市场级：当日全部有效行 ret1 的均值（每只股首根 K 线无前收，不计入）
        pc = np.empty(m)
        pc[0] = c[0]
        pc[1:] = c[:-1]
        with np.errstate(divide='ignore', invalid='ignore'):
            ret1 = c / pc - 1.0
        if m > 1:
            idx = np.searchsorted(mdates, dint[1:])
            if np.any(mdates[np.minimum(idx, nmk)] != dint[1:]):
                raise RuntimeError('qfq 有效日不在全局日历内: %s' % c6)
            np.add.at(mkt_sum, idx, ret1[1:])
            np.add.at(mkt_cnt, idx, 1.0)
        segs = regime.get(c6)
        if segs is None:
            return
        ss, se, sc, cf = segs
        s0i = np.searchsorted(dint, ss, 'left')
        after_last = s0i >= m
        short = (~after_last) & (s0i < K_SNAP)
        elig = s0i >= K_SNAP
        for k in (1, 2, 3):
            mk = sc == k
            skip[STATE_NAME[k]]['no_trading_day'] += int((mk & after_last).sum())
            skip[STATE_NAME[k]]['short_history_lt_20'] += int((mk & short).sum())
            skip[STATE_NAME[k]]['used'] += int((mk & elig).sum())
        if not elig.any():
            return
        code_u = int(c6)
        turn = np.full(m, np.nan)
        g = src['dbc'].get(code_u)
        if g is not None:
            td_d, td_t = g[1], g[5]
            idx = np.searchsorted(td_d, dint)
            ok = idx < len(td_d)
            ok2 = ok.copy()
            ok2[ok] = td_d[idx[ok]] == dint[ok]
            turn[ok2] = td_t[idx[ok2]]
        I = s0i[elig] - K_SNAP
        mpos = np.searchsorted(mdates, dint[I])
        g1 = compute_g1(o, h, l, c, v, amt, turn)
        ctx = build_ctx(code_u, src)
        feats = features_for_stock(c6, dint, g1, ctx, I, mpos, mdates, cov, circ_by_date)
        for nm in ALL_COLS:
            acc[nm].append(feats[nm])
        aux['code'].append(np.full(len(I), c6))
        aux['snap_date'].append(dint[I])
        aux['s0_date'].append(dint[s0i[elig]])
        aux['state'].append(np.asarray([STATE_NAME[int(x)] for x in sc[elig]]))
        aux['seg_start'].append(ss[elig])
        aux['seg_end'].append(se[elig])
        aux['is_confirmed'].append(cf[elig].astype(np.int8))
        aux['seg_id'].append(np.asarray(['%s_%d' % (c6, int(x)) for x in ss[elig]]))

    log('流式读取 qfq 日线（ORDER BY code,date 走主键索引，有效行总数 %d）...' % total)
    cur = con.execute('SELECT code,date,open,high,low,close,volume,amount FROM stock_daily_meta_qfq '
                      'WHERE close>0 AND volume>0 ORDER BY code,date')
    buf = []
    cur_code = None
    while True:
        chunk = cur.fetchmany(CHUNK)
        if not chunk:
            break
        for row in chunk:
            cd = row[0]
            if cd != cur_code:
                if buf:
                    flush(cur_code, buf)
                buf = []
                cur_code = cd
            buf.append(row)
    if buf:
        flush(cur_code, buf)
    con.close()
    return acc, aux, mkt_sum, mkt_cnt, skip, st_


def compute_g7(mdates, mkt_sum, mkt_cnt, sent, S_all):
    """G7 市场情绪环境：按快照日向量化计算。m20/m60 = 全市场等权日收益的 20/60 日累计和。"""
    nm_all = len(mdates)
    ret_mkt = np.where(mkt_cnt > 0, mkt_sum / np.maximum(mkt_cnt, 1e-12), np.nan)
    cs = np.concatenate(([0.0], np.cumsum(np.where(np.isfinite(ret_mkt), ret_mkt, 0.0))))
    nok = np.concatenate(([0], np.cumsum((mkt_cnt > 0).astype(np.int64))))
    lu = np.full(nm_all, np.nan)
    ld = np.full(nm_all, np.nan)
    sd = np.asarray(sorted(sent), np.int64)
    pos = np.searchsorted(mdates, sd)
    inb = pos < nm_all
    hit = np.zeros(len(sd), dtype=bool)
    hit[inb] = mdates[pos[inb]] == sd[inb]
    lu[pos[hit]] = np.asarray([sent[int(x)][0] for x in sd[hit]], np.float64)
    ld[pos[hit]] = np.asarray([sent[int(x)][1] for x in sd[hit]], np.float64)
    with np.errstate(divide='ignore', invalid='ignore'):
        rl = np.where(np.isfinite(lu) & np.isfinite(ld), (lu - ld) / np.maximum(lu, 1.0), np.nan)
    cs_lu = np.concatenate(([0.0], np.cumsum(np.where(np.isfinite(lu), lu, 0.0))))
    cs_rl = np.concatenate(([0.0], np.cumsum(np.where(np.isfinite(rl), rl, 0.0))))
    nok_s = np.concatenate(([0], np.cumsum(np.isfinite(lu).astype(np.int64))))
    m = np.searchsorted(mdates, S_all)
    if np.any(mdates[np.minimum(m, nm_all - 1)] != S_all):
        raise RuntimeError('快照日不在全局日历内')
    m1 = np.maximum(m, 19)
    m2 = np.maximum(m, 59)
    ok20 = (m >= 19) & ((nok[m1 + 1] - nok[m1 - 19]) == 20)
    ok60 = (m >= 59) & ((nok[m2 + 1] - nok[m2 - 59]) == 60)
    with np.errstate(invalid='ignore'):
        m20 = np.where(ok20, cs[m1 + 1] - cs[m1 - 19], np.nan)
        m60 = np.where(ok60, cs[m2 + 1] - cs[m2 - 59], np.nan)
        oks = (m >= 19) & ((nok_s[m1 + 1] - nok_s[m1 - 19]) == 20)
        lim20 = np.where(oks, (cs_lu[m1 + 1] - cs_lu[m1 - 19]) / 20.0, np.nan)
        rat20 = np.where(oks, (cs_rl[m1 + 1] - cs_rl[m1 - 19]) / 20.0, np.nan)
        okb = np.isfinite(m20) & np.isfinite(m60)
        bull = (m20 > 0) & (m60 > 0)
        bear = (m20 < 0) & (m60 < 0)
    return {'mkt_limitup_20': lim20, 'mkt_zt_ratio_20': rat20,
            'mkt_bull': np.where(okb, bull.astype(np.float64), np.nan),
            'mkt_bear': np.where(okb, bear.astype(np.float64), np.nan),
            'mkt_range': np.where(okb, (~bull & ~bear).astype(np.float64), np.nan),
            '_ret_mkt': ret_mkt}


# ───────────────────────── 输出 ─────────────────────────
AUX_COLS = ['code', 'name', 'snap_date', 'state', 'seg_id', 's0_date', 'seg_start', 'seg_end', 'is_confirmed', 'industry']


def write_outputs(X, aux, ind_arr, name_arr, fp):
    """写 parquet（pyarrow 不可用则写 npz）。返回 {'format','path','readback_ok','parquet_sha256'}。"""
    tmp = OUT_PARQUET + '.tmp'
    if os.path.exists(OUT_NPZ):
        os.remove(OUT_NPZ)          # 仅清理本脚本自己上次回退写出的 npz，避免两种产物并存
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except Exception as e:      # noqa: BLE001
        arrs = {nm: np.ascontiguousarray(X[:, j]) for j, nm in enumerate(ALL_COLS)}
        arrs.update({k: aux[k] for k in ('code', 'snap_date', 'state', 'seg_id', 's0_date', 'seg_start', 'seg_end', 'is_confirmed')})
        arrs['industry'] = ind_arr
        arrs['name'] = name_arr
        arrs['columns'] = np.asarray(ALL_COLS)
        np.savez_compressed(OUT_NPZ, **arrs)
        log('pyarrow 不可用（%r），已回退写 npz：%s' % (e, OUT_NPZ))
        return {'format': 'npz', 'path': OUT_NPZ, 'readback_ok': None, 'file_sha256': None}

    fields = [pa.field(nm, pa.float32(), nullable=True) for nm in ALL_COLS]
    fields += [pa.field('code', pa.string()), pa.field('name', pa.string()), pa.field('snap_date', pa.int32()),
               pa.field('state', pa.string()), pa.field('seg_id', pa.string()), pa.field('s0_date', pa.int32()),
               pa.field('seg_start', pa.int32()), pa.field('seg_end', pa.int32()),
               pa.field('is_confirmed', pa.int8()), pa.field('industry', pa.string())]
    arrays = [pa.array(np.ascontiguousarray(X[:, j]), type=pa.float32()) for j in range(X.shape[1])]
    arrays += [pa.array(aux['code'].tolist(), type=pa.string()),
               pa.array(name_arr.tolist(), type=pa.string()),
               pa.array(aux['snap_date'].astype(np.int32), type=pa.int32()),
               pa.array(aux['state'].tolist(), type=pa.string()),
               pa.array(aux['seg_id'].tolist(), type=pa.string()),
               pa.array(aux['s0_date'].astype(np.int32), type=pa.int32()),
               pa.array(aux['seg_start'].astype(np.int32), type=pa.int32()),
               pa.array(aux['seg_end'].astype(np.int32), type=pa.int32()),
               pa.array(aux['is_confirmed'].astype(np.int8), type=pa.int8()),
               pa.array(ind_arr.tolist(), type=pa.string())]
    meta_b = {
        b'feature_columns': json.dumps(ALL_COLS, ensure_ascii=False).encode('utf-8'),
        b'aux_columns': json.dumps(AUX_COLS, ensure_ascii=False).encode('utf-8'),
        b'layout': json.dumps({'feature_matrix': '前 41 列（feature_columns 顺序）= N×41 float32 特征矩阵', 'aux': '其后为辅助列'}, ensure_ascii=False).encode('utf-8'),
        b'fingerprint': fp.encode('utf-8'),
        b'builder': SCRIPT_REL.encode('utf-8'),
    }
    schema = pa.schema(fields, metadata=meta_b)
    tbl = pa.Table.from_arrays(arrays, schema=schema)
    pq.write_table(tbl, tmp, compression='zstd')
    os.replace(tmp, OUT_PARQUET)
    back = pq.read_table(OUT_PARQUET)
    Xb = np.column_stack([back.column(j).to_numpy(zero_copy_only=False) for j in range(len(ALL_COLS))])
    readback_ok = bool(Xb.shape == X.shape and np.array_equal(Xb, X, equal_nan=True))
    h = hashlib.sha256()
    with open(OUT_PARQUET, 'rb') as fh:
        for blk in iter(lambda: fh.read(1 << 20), b''):
            h.update(blk)
    log('parquet 已写出: %s （%d 行 × %d 特征 + %d 辅助列；回读一致=%s）'
        % (OUT_PARQUET, X.shape[0], X.shape[1], len(AUX_COLS), readback_ok))
    return {'format': 'parquet', 'path': OUT_PARQUET, 'readback_ok': readback_ok,
            'file_sha256': h.hexdigest(), 'parquet_version': pa.__version__}


# ───────────────────────── self_check：独立路径复算 ─────────────────────────
def _cmp(tab, rec):
    """底表值与独立复算值比对：双侧 NaN 记一致；否则要求转 float32 后逐位相等。返回 (一致?, 差值)。"""
    a = float(np.float32(tab))
    if a != a:
        return (rec is None or (isinstance(rec, float) and rec != rec)), None
    if rec is None:
        return False, None
    return bool(np.float32(rec) == np.float32(tab)), float(np.float32(rec)) - a


def self_check(X, aux, col_idx, cov, pit_parts, names):
    con_q = ro(QFA_DB)
    con_f = ro(FUND_DB)
    con_p = ro(PIT_DB)
    QVALID = "FROM stock_daily_meta_qfq WHERE code=? AND close>0 AND volume>0"
    items = []
    n_chk = n_ok = 0
    for code, seg_start in SELF_CHECK_SAMPLES:
        item = {'code': code, 'label': '%s %s' % (code, names.get(code, '')), 'seg_start': int(seg_start),
                'features': {}}
        hit = np.flatnonzero((aux['code'] == code) & (aux['seg_start'] == seg_start))
        if len(hit) != 1:
            item['error'] = '底表中未找到唯一对应行（命中 %d 行）' % len(hit)
            n_chk += 1
            items.append(item)
            continue
        r = int(hit[0])
        s8 = '%08d' % int(seg_start)
        snap_tab = int(aux['snap_date'][r])
        s0_tab = int(aux['s0_date'][r])
        bars = [int(x[0]) for x in con_q.execute(
            'SELECT date ' + QVALID + ' AND date<? ORDER BY date DESC LIMIT 20', (code, s8)).fetchall()]
        s0_rec = con_q.execute('SELECT MIN(date) ' + QVALID + ' AND date>=?', (code, s8)).fetchone()[0]
        item['state'] = str(aux['state'][r])
        item['snapshot_date'] = {
            'table_s0': s0_tab, 'table_snap': snap_tab,
            'recomputed_s0': int(s0_rec) if s0_rec else None,
            'recomputed_snap': bars[19] if len(bars) >= 20 else None,
            'process': 's0 = qfq 中 date>=段启动日的首个有效交易日；快照日 = date<段启动日 的有效K线按日期倒序第 20 根（OFFSET 19）',
            'match': bool(s0_rec and int(s0_rec) == s0_tab and len(bars) >= 20 and bars[19] == snap_tab)}
        n_chk += 1
        n_ok += int(item['snapshot_date']['match'])
        # 事件窗口首日 = 全市场交易日历（qfq 全部有效行日期去重）上快照日及之前第 20 / 60 个交易日
        mds = [int(x[0]) for x in con_q.execute(
            'SELECT DISTINCT date ' + QVALID.replace('code=? AND ', '') + ' AND date<=? ORDER BY date DESC LIMIT 60',
            ('%08d' % snap_tab,)).fetchall()]
        S20 = mds[19] if len(mds) >= 20 else None
        S60 = mds[59] if len(mds) >= 60 else None
        item['event_window'] = {'w20_start': S20, 'w60_start': S60, 'snap': snap_tab,
                                'process': 'SQL: qfq 有效行日期去重、date<=快照日、倒序取第 20 / 60 个 → 窗口首日'}

        # (1) lhb_on_20
        nm = 'lhb_on_20'
        if S20 is None:
            rec, proc = float('nan'), ['快照日之前的全市场交易日不足 20 个，窗口不完整 → NaN']
        else:
            hits = [int(x[0]) for x in con_f.execute(
                "SELECT DISTINCT trade_date FROM dragon_tiger_new WHERE substr(ts_code,1,6)=? "
                "AND CAST(trade_date AS INTEGER) BETWEEN ? AND ? ORDER BY 1", (code, S20, snap_tab)).fetchall()]
            inside = (S20 >= cov['lhb'][0]) and (snap_tab <= cov['lhb'][1])
            rec = (1.0 if hits else 0.0) if inside else float('nan')
            proc = ['窗口 = 快照日及之前共 20 个全市场交易日：[%d, %d]（含快照日）' % (S20, snap_tab),
                    'SQL: dragon_tiger_new 去重 trade_date ∈ 窗口 → %s' % (hits if hits else '无命中'),
                    '源覆盖区间 [%d, %d]，窗口%s → 值 = %s' % (cov['lhb'][0], cov['lhb'][1], '在覆盖内' if inside else '超出覆盖', rec)]
        ok, df = _cmp(X[r, col_idx[nm]], rec)
        item['features'][nm] = {'table_value': float(X[r, col_idx[nm]]), 'recomputed_value': rec, 'process': proc, 'match': ok}
        n_chk += 1
        n_ok += int(ok)

        # (2) forecast_pos_60
        nm = 'forecast_pos_60'
        if S60 is None:
            rec, proc = float('nan'), ['快照日之前的全市场交易日不足 60 个，窗口不完整 → NaN']
        else:
            rows = con_f.execute(
                "SELECT ann_date, end_date, type FROM forecast WHERE substr(ts_code,1,6)=? "
                "AND CAST(ann_date AS INTEGER) BETWEEN ? AND ? ORDER BY ann_date", (code, S60, snap_tab)).fetchall()
            pos = [[str(a), str(e), str(t)] for a, e, t in rows if str(t) in FC_POS]
            inside = (S60 >= cov['fc'][0]) and (snap_tab <= cov['fc'][1])
            rec = (1.0 if pos else 0.0) if inside else float('nan')
            proc = ['窗口 = 快照日及之前共 60 个全市场交易日：[%d, %d]（按公告日 ann_date 判定）' % (S60, snap_tab),
                    'SQL: forecast 表窗口内全部公告（ann_date, end_date, type）→ %s' % ([[str(a), str(e), str(t)] for a, e, t in rows] or '无'),
                    '其中正向(预增/略增/扭亏/续盈) → %s' % (pos or '无'),
                    '源覆盖区间 [%d, %d]，窗口%s → 值 = %s' % (cov['fc'][0], cov['fc'][1], '在覆盖内' if inside else '超出覆盖', rec)]
        ok, df = _cmp(X[r, col_idx[nm]], rec)
        item['features'][nm] = {'table_value': float(X[r, col_idx[nm]]), 'recomputed_value': rec, 'process': proc, 'match': ok}
        n_chk += 1
        n_ok += int(ok)

        # (3) roe_pit
        nm = 'roe_pit'
        row = con_p.execute(
            'SELECT report_date, pit_avail_date, roe, eps, bp FROM stock_factors_fundamental_pit_v2 '
            'WHERE code=? AND pit_avail_date<=? ORDER BY report_date DESC, pit_avail_date DESC LIMIT 1',
            (code, snap_tab)).fetchone()
        if row is None or row[2] is None:
            rec = float('nan')
            proc = ['SQL: pit_avail_date<=%d 的最新一期 → %s' % (snap_tab, '无可用报告期' if row is None else '该期 roe 为空'), '值 = NaN']
        else:
            rd, pa_, roe, eps, bp = row
            ratio = (roe * bp / eps) if (eps and bp and eps != 0) else None
            is_pct = int(rd) in pit_parts
            rec = (roe / 100.0) if is_pct else float(roe)
            proc = ['SQL: pit_avail_date<=%d 的最新一期 → report_date=%d, pit_avail_date=%d, roe(原始)=%r' % (snap_tab, int(rd), int(pa_), roe),
                    '量纲核对：行内恒等式 roe×bp/eps = %s（≈1 为小数口径，≈100 为百分数口径）；该报告期按逐期识别结果=%s'
                    % (('%.4f' % ratio) if ratio is not None else '无法核对（eps 或 bp 缺失/为0）', '百分数口径→除以100' if is_pct else '小数口径→原值'),
                    '值 = %r' % rec]
        ok, df = _cmp(X[r, col_idx[nm]], rec)
        item['features'][nm] = {'table_value': float(X[r, col_idx[nm]]), 'recomputed_value': rec, 'process': proc, 'match': ok}
        n_chk += 1
        n_ok += int(ok)

        # (4) pe_pct_250
        nm = 'pe_pct_250'
        rows = con_f.execute(
            "SELECT trade_date, pe_ttm FROM daily_basic WHERE substr(ts_code,1,6)=? AND trade_date<=? "
            "ORDER BY trade_date DESC LIMIT 250", (code, '%08d' % snap_tab)).fetchall()
        if len(rows) < 250 or rows[0][0] != '%08d' % snap_tab:
            rec = float('nan')
            proc = ['SQL: daily_basic 截至快照日最近 250 行 → 实得 %d 行，首行日期=%s（快照日=%d）' % (len(rows), rows[0][0] if rows else None, snap_tab),
                    '窗口不足 250 行或快照日当日无行 → 值 = NaN']
        else:
            cur = rows[0][1]
            vals = [p for _, p in rows if p is not None and p > 0]
            if cur is None or cur <= 0 or not vals:
                rec = float('nan')
                proc = ['窗口首行（快照日）PE=%r，非正或为空 → 值 = NaN' % (cur,)]
            else:
                le = sum(1 for p in vals if p <= cur)
                rec = le / len(vals)
                proc = ['SQL: daily_basic 截至快照日(含)最近 250 行，首行日期=%s（=快照日），窗口行数=%d' % (rows[0][0], len(rows)),
                        '当日 PE_TTM = %r；窗口内 PE>0 的样本 %d 个（其余 %d 个为空或非正，不参与排名）' % (cur, len(vals), 250 - len(vals)),
                        '窗口内 <= 当日值的个数 = %d → 分位 = %d/%d = %r' % (le, le, len(vals), rec)]
        ok, df = _cmp(X[r, col_idx[nm]], rec)
        item['features'][nm] = {'table_value': float(X[r, col_idx[nm]]), 'recomputed_value': rec, 'process': proc, 'match': ok}
        n_chk += 1
        n_ok += int(ok)
        items.append(item)
    for c in (con_q, con_f, con_p):
        c.close()
    return {'sample_rule': ('3 只样本股（600519 贵州茅台 / 000001 平安银行 / 300750 宁德时代）各 2 个段，以 (code, 段 start_date) 指定：'
                            '每只一段让四项复算都取到有信息量的确定值（含 lhb_on_20=1 或 forecast_pos_60=1、PE 分位有值），'
                            '另一段兼顾不同段类型与边界情形（roe 百分数量纲归一、预告超出源覆盖记 NaN、PE 占位 0 记 NaN、PE 分位窗口不足记 NaN）'),
            'compare_rule': '独立路径（另开只读连接 + 直接 SQL，不复用底表构建时的内存数组）复算快照日与四个特征；双侧 NaN 记一致，否则转 float32 后逐位相等',
            'n_checks': n_chk, 'n_match': n_ok, 'all_match': bool(n_chk > 0 and n_chk == n_ok),
            'samples': items}


def dump_samples(codes, X, aux, col_idx):
    for code in codes:
        m = aux['code'] == code
        idx = np.flatnonzero(m)
        log('样本段 dump %s：共 %d 行' % (code, len(idx)))
        print('   段start  状态   s0日      快照日    | lhb_on_20 fpos60 roe_pit pe_pct_250 | inst_nb20 north_nb20 lasa_nb20 buyonly | unlock30 lev_pit eps_yoy',
              flush=True)
        for r in idx:
            def g(nm):
                v = X[r, col_idx[nm]]
                return 'NaN' if v != v else ('%g' % v)
            print('   %-8d %-6s %-9d %-9d | %9s %6s %7s %9s | %8s %8s %8s %7s | %7s %7s %7s'
                  % (int(aux['seg_start'][r]), str(aux['state'][r]), int(aux['s0_date'][r]), int(aux['snap_date'][r]),
                     g('lhb_on_20'), g('forecast_pos_60'), g('roe_pit'), g('pe_pct_250'),
                     g('lhb_inst_netbuy_20'), g('lhb_north_netbuy_20'), g('lhb_retail_netbuy_20'), g('lhb_inst_buyonly_20'),
                     g('unlock_30'), g('lev_pit'), g('eps_yoy_pit')), flush=True)


# ───────────────────────── 主流程 ─────────────────────────
def load_names(codes):
    """股票名称唯一合法接口 = stock_name_lookup.py（宪法 §8：涉及代码必须带名称）。"""
    try:
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from stock_name_lookup import get_name
    except Exception as e:      # noqa: BLE001
        return {}, 'stock_name_lookup 导入失败：%r（name 列留空）' % (e,)
    out = {}
    miss = 0
    for c in codes:
        n = get_name(c)
        if n is None:
            miss += 1
        out[c] = n or ''
    return out, ('stock_name_lookup.get_name 逐只查询；未命中 %d 只（name 列留空）' % miss)


def main(argv):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:       # noqa: BLE001
        pass
    dump = None
    if len(argv) == 3 and argv[1] == '--dump-samples':
        dump = [c.strip() for c in argv[2].split(',') if c.strip()]
    elif len(argv) != 1:
        print(__doc__)
        return 2

    log('==== 画像归因 v4：多维特征底表（只读，零交易权） ====')
    with open(BLUEPRINT, encoding='utf-8') as fh:
        bp = json.load(fh)
    fp = check_fingerprint(bp)
    if fp is None:
        return 3
    group_cols, all_cols = parse_features(bp)
    global ALL_COLS, G1_NAMES
    ALL_COLS = all_cols
    G1_NAMES = list(group_cols.values())[0]
    col_idx = {nm: j for j, nm in enumerate(ALL_COLS)}
    src_files = [file_stat(p) for p in (BLUEPRINT, QFA_DB, FUND_DB, REGIME_DB, ZT_DB, PIT_DB, EVT_DB, FULL_DB)]

    log('加载状态段 regime_segments ...')
    regime, regime_meta = load_regime()
    log('状态段 %d 条 / %d 只 / is_confirmed=%s / built_at=%s'
        % (regime_meta['rows'], regime_meta['codes'], regime_meta['is_confirmed_dist'], regime_meta['built_at']))
    log('加载 daily_basic（PE/PB/流通市值/换手率）...')
    dbc, circ_by_date, db_meta = load_daily_basic()
    log('daily_basic %d 行 / %d 只 / %d~%d' % (db_meta['rows'], db_meta['codes'], db_meta['date_min'], db_meta['date_max']))
    log('聚合龙虎榜席位（单条 SQL 单次扫描）...')
    lhbc, lhb_meta = load_lhb()
    log('龙虎榜日聚合 %d 个股日（单日口径 %d / 多日口径回退 %d）'
        % (lhb_meta['stock_days'], lhb_meta['stock_days_single_day_list'], lhb_meta['stock_days_multi_day_fallback']))
    dtnc, dtn_meta = load_dtn()
    log('dragon_tiger_new 去重上榜日 %d' % dtn_meta['stock_days'])
    ztc, zt_prefix, zt_meta = load_zt()
    log('zt_pool %d 行（涨停 %d / 炸板 %d）/ 覆盖板块 %s' % (zt_meta['rows'], zt_meta['zt_rows'], zt_meta['zha_rows'], zt_prefix))
    fcbc, fc_meta = load_forecast()
    log('forecast %d 行 / ann_date %d~%d' % (fc_meta['rows'], fc_meta['date_min'], fc_meta['date_max']))
    pitc, pit_meta = load_pit()
    log('PIT %d 行 / report_date %d~%d / roe 百分数口径报告期 %s（缩放 %d 行）'
        % (pit_meta['rows'], pit_meta['report_date_min'], pit_meta['report_date_max'],
           sorted(pit_meta['roe_pct_scale_partitions']), pit_meta['roe_rows_rescaled']))
    ulc, ul_meta = load_unlock()
    log('解禁表 %d 行 / float_date %d~%d' % (ul_meta['rows'], ul_meta['date_min'], ul_meta['date_max']))
    ind_map, ind_rows = load_industry()
    sent, sent_meta = load_sentiment()
    log('行业映射 %d 只（stock_dim %d 行）；情绪表 %d 行 → %d 个交易日' % (len(ind_map), ind_rows, sent_meta['rows'], sent_meta['dates']))

    src = {'dbc': dbc, 'lhb': lhbc, 'dtn': dtnc, 'zt': ztc, 'fc': fcbc, 'pit': pitc, 'ul': ulc}
    cov = {'lhb': (max(lhb_meta['date_min'], dtn_meta['date_min']), min(lhb_meta['date_max'], dtn_meta['date_max'])),
           'zt': (zt_meta['date_min'], zt_meta['date_max']),
           'zt_prefix': set(zt_prefix),
           'fc': (fc_meta['date_min'], fc_meta['date_max']),
           'ul': (ul_meta['date_min'], ul_meta['date_max']),
           'db': (db_meta['date_min'], db_meta['date_max'])}

    con_q = ro(QFA_DB)
    mdates = np.asarray([int(r[0]) for r in con_q.execute(
        'SELECT DISTINCT date FROM stock_daily_meta_qfq WHERE close>0 AND volume>0 ORDER BY date')], np.int64)
    evid = lhb_unit_evidence(ro(FUND_DB), con_q)
    con_q.close()
    log('全市场交易日历 %d 天（%d~%d）；龙虎榜金额单位实证：%s' % (len(mdates), int(mdates[0]), int(mdates[-1]), evid))

    # 龙虎榜两表对 A 股个股上榜日的一致性
    stock_pref = ('00', '30', '60', '68', '92')
    set_lhb = set(zip(lhbc.cols[0].tolist(), lhbc.cols[1].tolist()))
    set_dtn = set(zip(dtnc.cols[0].tolist(), dtnc.cols[1].tolist()))
    is_stk = lambda c: str(c).zfill(6)[:2] in stock_pref   # noqa: E731
    lhb_consist = {'seat_detail_stock_days': len(set_lhb), 'dragon_tiger_new_stock_days': len(set_dtn),
                   'only_in_dragon_tiger_new(A股代码段)': sum(1 for c, _ in set_dtn - set_lhb if is_stk(c)),
                   'only_in_seat_detail(A股代码段)': sum(1 for c, _ in set_lhb - set_dtn if is_stk(c))}

    acc, aux_parts, mkt_sum, mkt_cnt, skip, st_ = run_pass(regime, src, mdates, circ_by_date, cov)
    aux = {k: np.concatenate(v) for k, v in aux_parts.items()}
    n_rows = len(aux['code'])
    if n_rows == 0:
        raise RuntimeError('没有任何快照行产出')
    log('qfq 扫描完成：%d 只 / %d 有效行；快照行 %d' % (st_['stocks'], st_['rows'], n_rows))

    Xd = np.column_stack([np.concatenate(acc[nm]) for nm in ALL_COLS])
    g7 = compute_g7(mdates, mkt_sum, mkt_cnt, sent, aux['snap_date'].astype(np.int64))
    for nm in ('mkt_limitup_20', 'mkt_zt_ratio_20', 'mkt_bull', 'mkt_bear', 'mkt_range'):
        Xd[:, col_idx[nm]] = g7[nm]
    X = np.ascontiguousarray(Xd.astype(np.float32))

    code_list = aux['code'].tolist()
    names, name_note = load_names(sorted(set(code_list)))
    name_arr = np.asarray([names.get(c, '') for c in code_list])
    ind_arr = np.asarray([ind_map.get(c, '') for c in code_list])

    wr = write_outputs(X, aux, ind_arr, name_arr, fp)
    m_h = hashlib.sha256(X.tobytes()).hexdigest()
    t_h = hashlib.sha256(X.tobytes() + '|'.join(code_list).encode()
                         + aux['snap_date'].astype(np.int32).tobytes() + '|'.join(aux['state'].tolist()).encode()
                         + '|'.join(aux['seg_id'].tolist()).encode()).hexdigest()

    nan_rate = {nm: float(np.isnan(X[:, j]).mean()) for j, nm in enumerate(ALL_COLS)}
    pref2_all = np.asarray([c[:2] for c in code_list])
    board = np.where(np.isin(pref2_all, ['00', '60']), 'main_00_60',
                     np.where(pref2_all == '30', 'gem_30', np.where(pref2_all == '68', 'star_68', 'bj_92')))
    nan_rate_by_board = {b: {'rows': int((board == b).sum()),
                             'nan_rate': {nm: float(np.isnan(X[board == b, j]).mean()) for j, nm in enumerate(ALL_COLS)}}
                         for b in ('main_00_60', 'gem_30', 'star_68', 'bj_92')}
    n_by_state = {s: int((aux['state'] == s).sum()) for s in ('UP', 'DOWN', 'RANGE')}
    n_confirmed = {s: int(((aux['state'] == s) & (aux['is_confirmed'] == 1)).sum()) for s in ('UP', 'DOWN', 'RANGE')}
    snap_all = aux['snap_date']
    pref2 = pref2_all

    chk = ({'configured': True, **self_check(X, aux, col_idx, cov, pit_meta['roe_pct_scale_partitions'], names)}
           if SELF_CHECK_SAMPLES else {'configured': False, 'note': 'SELF_CHECK_SAMPLES 为空（探索模式），未做复算'})
    if dump:
        dump_samples(dump, X, aux, col_idx)

    yrs = (mdates // 10000)
    mkt_cov = {int(y): round(float(mkt_cnt[yrs == y].mean()), 1) for y in np.unique(yrs)}
    snap_yr = snap_all // 10000
    snap_year = {int(y): int((snap_yr == y).sum()) for y in np.unique(snap_yr)}

    # 运行期间数据源是否被其他任务改动（双跑一致性判定的前提）
    src_files_end = [file_stat(p) for p in (BLUEPRINT, QFA_DB, FUND_DB, REGIME_DB, ZT_DB, PIT_DB, EVT_DB, FULL_DB)]
    changed = [a['path'] for a, b in zip(src_files, src_files_end)
               if (a['size'], a['mtime']) != (b['size'], b['mtime'])]
    if changed:
        log('警告：运行期间以下数据源文件发生变化（双跑一致性可能受影响）：%s' % changed)

    meta = {
        'built_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'script': SCRIPT_REL,
        'purpose': '画像归因 v4：状态段启动前第20个交易日快照 × 41 特征底表（预注册蓝图 634dd8e31c9cb41e 的描述性统计输入）；'
                   '纯描述、非信号、零交易权',
        'fingerprint': fp,
        'blueprint': BLUEPRINT,
        'shape': {'rows': int(n_rows), 'feature_cols': len(ALL_COLS)},
        'feature_columns': ALL_COLS,
        'feature_groups': group_cols,
        'layout': 'parquet/npz 中前 %d 列 = 特征矩阵（float32，列序=蓝图 7 组罗列顺序）；其后为辅助列 %s' % (len(ALL_COLS), AUX_COLS),
        'output': wr,
        'matrix_sha256': m_h,
        'table_sha256': t_h,
        'sha256_rule': 'matrix_sha256 = 特征矩阵(N×41 float32, C 连续) 字节的 sha256；table_sha256 = 矩阵 + code/snap_date/state/seg_id 字节的 sha256（不含 built_at）',
        'n_by_state': n_by_state,
        'n_by_state_is_confirmed_1': n_confirmed,
        'n_rows_by_snapshot_year': snap_year,
        'snapshot_date_range': [int(snap_all.min()), int(snap_all.max())],
        'skipped_segments': {
            'total_segments': regime_meta['rows'],
            'short_history_lt_20': int(sum(v['short_history_lt_20'] for v in skip.values())),
            'no_trading_day_after_last_bar': int(sum(v['no_trading_day'] for v in skip.values())),
            'used': int(n_rows),
            'by_state': skip},
        'nan_rate': nan_rate,
        'nan_rate_by_board': nan_rate_by_board,
        'all_nan_columns': [nm for nm in ALL_COLS if nan_rate[nm] >= 0.9999],
        'lhb_amount_unit': {
            'raw_unit': '元', 'stored_unit': '万元', 'conversion': '净买合计 / 10000',
            'evidence': evid,
            'evidence_rule': '单日口径榜单的 accum_amount 应等于当日全市场成交额(元)；比值中位数≈1 说明原始金额为元'},
        'caliber_notes': CALIBER_NOTES,
        'data_anomalies': {
            'lhb': {**lhb_meta, 'two_table_consistency': lhb_consist},
            'dragon_tiger_new': dtn_meta,
            'zt_pool': zt_meta,
            'forecast': {**fc_meta, 'note': 'forecast 表 ann_date 止于 %d；之后的快照窗口超出源覆盖 → forecast_* 记 NaN（n=%d）' % (cov['fc'][1], int((snap_all > cov['fc'][1]).sum()))},
            'unlock': {**ul_meta, 'note': 'restricted_release_hist_em 为 2026-09-09 一次性抓取的历史表，float_date 止于 %d；快照日+30自然日超出该日的窗口 → unlock_* 记 NaN（n=%d）' % (cov['ul'][1], int((add_days(snap_all, 30) > cov['ul'][1]).sum()))},
            'daily_basic': db_meta,
            'pit': pit_meta,
            'sentiment': sent_meta,
            'qfq': {'valid_rows': int(st_['rows']), 'stocks': int(st_['stocks']), 'market_dates': int(len(mdates)),
                    'mkt_stocks_per_day_by_year': mkt_cov},
            'snapshots_by_code_prefix2': {p: int((pref2 == p).sum()) for p in sorted(set(pref2.tolist()))},
            'snapshots_zt_uncovered_board': int((~np.isin(pref2, sorted(zt_prefix))).sum()),
        },
        'sources': src_files,
        'sources_changed_during_run': changed,
        'names': name_note,
        'self_check': chk,
    }
    with open(OUT_META, 'w', encoding='utf-8') as fh:
        json.dump(py(meta), fh, ensure_ascii=False, indent=1)
    log('meta 已写出: %s' % OUT_META)

    print('\n' + '=' * 100, flush=True)
    print('画像归因 v4 特征底表：%d 行 × %d 特征  （UP=%d / DOWN=%d / RANGE=%d；未确认段=%d）'
          % (n_rows, len(ALL_COLS), n_by_state['UP'], n_by_state['DOWN'], n_by_state['RANGE'],
             n_rows - sum(n_confirmed.values())), flush=True)
    print('状态段总数 %d → 跳过(历史不足20根) %d / 跳过(启动日晚于末根K线) %d / 入表 %d'
          % (regime_meta['rows'], meta['skipped_segments']['short_history_lt_20'],
             meta['skipped_segments']['no_trading_day_after_last_bar'], n_rows), flush=True)
    print('快照日范围 %d ~ %d；输出 %s' % (int(snap_all.min()), int(snap_all.max()), wr['path']), flush=True)
    print('matrix_sha256 = %s' % m_h, flush=True)
    print('NaN 率 > 5% 的特征：', flush=True)
    for nm in ALL_COLS:
        if nan_rate[nm] > 0.05:
            print('   %-22s %6.2f%%%s' % (nm, 100.0 * nan_rate[nm], '   ← 全列 NaN' if nan_rate[nm] >= 0.9999 else ''), flush=True)
    print('龙虎榜金额单位：原始=元，入库=万元（实证比值中位数 %s）' % evid.get('median_accum_amount_over_qfq_amount'), flush=True)
    if chk.get('configured'):
        print('self_check：独立路径复算 %d 项，一致 %d 项 → %s' % (chk['n_checks'], chk['n_match'], '通过' if chk['all_match'] else '未通过'), flush=True)
        for it in chk['samples']:
            if 'error' in it:
                print('   %s 段 %d：%s' % (it['label'], it['seg_start'], it['error']), flush=True)
                continue
            fs = ', '.join('%s=%s' % (nm, ('底表%.6g/复算%.6g' % (f['table_value'], f['recomputed_value'])) if f['recomputed_value'] is not None and f['recomputed_value'] == f['recomputed_value'] else 'NaN/NaN')
                           for nm, f in it['features'].items())
            print('   %s 段 %d(%s) 快照日 %d：%s' % (it['label'], it['seg_start'], it['state'], int(it['snapshot_date']['table_snap']), fs), flush=True)
    print('=' * 100, flush=True)
    log('完成。')
    if chk.get('configured') and not chk['all_match']:
        return 4
    return 0


CALIBER_NOTES = [
    '快照日 = 段 start_date 当日或之后首个该股有效交易日 s0 之前的第 20 个该股有效交易日；s0 之前不足 20 根有效 K 线的段跳过并计数',
    '事件窗口（龙虎榜/涨停/业绩预告）建在全市场交易日历上：W20 = 快照日及之前共 20 个全市场交易日、W60 = 共 60 个，均含快照日当日，'
    ' 事件按日期是否落在 [窗口首日, 快照日] 判定；G1 量价特征仍取该股自身 K 线序列（与 v2 同式）',
    '覆盖率规则：特征的回看窗口必须完整落在数据源覆盖区间内，否则记 NaN；只有源覆盖完整且窗口内确实无事件才记 0',
    'G1 量价基线 8 特征与 analysis/feature_attr_v2_20261120.py 完全同式：amt20 单位=百万元；换手率源=daily_basic.turnover_rate（2020-01-02 起）；'
    'turn_pctl60 要求 60 根窗口内换手率无缺失；ma_align_dn 在均线未成形时比较为 False 记 0（沿用 v2 行为）',
    '龙虎榜金额：lhb_seat_detail 原始 buy/sell/net 单位=元，底表换算为万元（/10000）',
    '龙虎榜去重：同一席位同一上榜日会同时出现在买榜与卖榜、或多条上榜原因中（金额相同的重复行）；本表每个上榜日对同一席位只计一次净买',
    '龙虎榜榜单口径：上榜原因分「单日口径」（日涨幅偏离/日换手率/日振幅等）与「多日累计口径」（连续三个交易日…/严重异常期间…）；'
    '同一上榜日两种都有时只取单日口径榜单；当日只有多日口径榜单时按交易所当日公布口径原样计入（其席位金额为多日累计，量级偏大）——占比见 data_anomalies.lhb',
    'lhb_on_20 / lhb_days_60 的上榜日取自 dragon_tiger_new（去重个股上榜日）；三个净买合计与机构买卖榜标记取自 lhb_seat_detail 的日聚合',
    '席位分类按名称包含匹配：机构专用=含「机构专用」；北向=含「股通专用」；散户/游资代理=含「拉萨」；'
    '严重异常波动类榜的投资者类别汇总行（自然人/中小投资者/机构投资者/深股通投资者等）不属于任何一类，不计入',
    'lhb_inst_buyonly_20 = 窗口内至少一日出现机构席位，且窗口内没有任何一日机构席位出现在卖方榜（严格「只出现在买方」语义）',
    '涨停池 zt_pool 为 qfq 派生表（2020-01-03 起，仅覆盖 00/30/60 开头板块；科创板与北交所不在表内，其涨停类特征记 NaN；ST 5% 涨跌停上游声明不可识别）；'
    '涨停次数只数收盘封板(zt)，炸板(zha)单列',
    'zt_seal_ratio_last：zt_pool.seal_amount 全表为 NULL（上游声明封单为开盘啦专属字段置空），无封单额来源 → 该列全 NaN（41 列中唯一无源特征）',
    'zt_turnover_last：zt_pool.turnover 同样全表 NULL，改用 daily_basic.turnover_rate（涨停当日换手率 %，与 G1 换手率同源）；取快照日及之前最近一次封板日',
    'pe_ttm = 快照日当日 PE_TTM（空、<=0、或被上游存成空串的记 NaN）；pb = 快照日当日 PB（真实负值保留；空值与恰好为 0 的上游占位值记 NaN）；'
    'log_circ_mv = ln(流通市值万元)（circ_mv<=0 记 NaN）',
    'pe_pct_250 / pb_pct_250 = 该股 daily_basic 截至快照日（须有当日行）最近 250 行窗口内、正值样本中 <= 当日值的占比；窗口不足 250 行或当日值非正记 NaN',
    'mv_pct_x = 快照日当日全市场（daily_basic 中 circ_mv>0 的全部股票）流通市值严格小于该股的只数 /(当日只数-1)，0=最小 1=最大',
    'PIT 取用：pit_avail_date<=快照日 的最新一期（report_date 最新的那一行）；该行某列为空则对应特征 NaN（不回退到更早报告期）',
    'roe_pit：PIT 表 roe 列在 2026H1/2026Q3 两个报告期为百分数量纲、其余报告期为小数；本表按行内恒等式 ROE=EPS/BPS 逐报告期识别后统一归一为小数（见 data_anomalies.pit.roe_pct_scale_partitions）',
    'lev_pit：PIT 表 lev 列实为杜邦权益乘数（总资产/净资产，ROE=pm×ato×lev 恒等成立），按蓝图定义换算为资产负债率 = 1 - 1/lev；lev<1（净资产>总资产）记 NaN',
    'eps_yoy_pit：PIT 表 eps 列实为 E/P（全部行等于 ep 列），先用同表 ref_close 还原每股收益 EPS=eps×ref_close，再算 (EPS_t − EPS_{同季度上年})/|EPS_{上年}|；'
    '上年 EPS<=0 或缺上年同季报记 NaN；EPS 为报告期累计口径的原始每股收益，未对送转股复权（高送转年份会被机械摊薄）',
    'droe_pit = droe 列原值（上游定义：净利润累计/期末净资产 − 4 季前同季，小数口径）；pm_pit / ato_pit / bp_pit 直接取列',
    'forecast_pos_60 / forecast_neg_60：按公告日 ann_date 是否落入窗口判定；正向=预增/略增/扭亏/续盈，负向=预减/略减/首亏/续亏，「不确定/其他」不计；源覆盖区间外记 NaN',
    'unlock_30 / unlock_pct_30（唯一前瞻特征，仅作描述）：float_date 落在 (快照日, 快照日+30 自然日]；用的是 hist_em 表的实际解禁日（非快照日时点的已公告日，事后变更无法回溯）；'
    '窗口超出源覆盖右端记 NaN；窗口内多条解禁记录的 ratio(占流通股 %) 求和，无解禁为 0',
    'ret_mkt = 当日全部有效行（各股首根 K 线除外）日收益的等权均值；m20/m60 = ret_mkt 在全市场交易日历上的 20/60 日累计和（截至快照日含）；'
    'mkt_bull = m20>0 且 m60>0；mkt_bear = m20<0 且 m60<0；mkt_range = 其余；窗口不满或窗口内有缺数据日记 NaN',
    'mkt_limitup_20 = 快照日及之前共 20 个全市场交易日的日均涨停家数；mkt_zt_ratio_20 = 同窗口 (limit_up − limit_down)/max(limit_up,1) 的日均值',
    '情绪表 feature_market_sentiment.trade_date 实际格式为 YYYY-MM-DD（任务书写作 YYYYMMDD），已去横线转整数；同一交易日有重复行时取 rowid 最小的一行',
    '幸存者/覆盖声明：qfq 库 2010~2015 年每年仅覆盖 199~220 只、2016 年起 3151+ 只（见 data_anomalies.qfq），早期快照与早期 ret_mkt 样本薄',
    '科创板(68x)与北交所(92x)：factor_pit.db 对其只回填了 2026 年个别报告期、daily_basic 对其覆盖稀疏（北交所止于 2026-04-03）、zt_pool 不含 → '
    '这些行的 G3/G4/G5 多为 NaN，属数据源覆盖缺口而非计算问题；分组 NaN 率见 nan_rate_by_board，下游按特征做对比时实际样本会自动偏向主板+创业板',
    'daily_basic 在 2026 年个别日期（如 2026-05-29、06-01、08-10）整批出现 pe_ttm/pb/turnover_rate 恰为 0 的占位值，2026-04-02/03 的 pe_ttm 为空串：'
    '本表估值类按无效值记 NaN；G1 的 turn_pctl60 沿用 v2 同式未做清洗（与 v2 口径一致），占位 0 会被当作一个极低换手样本',
]


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
