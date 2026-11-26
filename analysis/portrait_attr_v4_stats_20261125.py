#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
portrait_attr_v4_stats_20261125.py —— 画像归因 v4：多维特征底表的描述性归因统计
（R1 区分度主表 / R2 核心因子排名 / R3 四类交叉表 / R4 反例归因 / R5 输出）

性质：纯描述性统计。只读全部数据源（parquet / sqlite mode=ro）、零交易权、无交易原语、
      不改任何既有文件（只新建本脚本与两个产物）、不碰 git。

规格真源：data/PREREG_PORTRAIT_ATTR_V4_BLUEPRINT_20261125.json（指纹 634dd8e31c9cb41e）
输入底表：data/portrait_attr_v4_snapshots.parquet（口径见 portrait_attr_v4_snapshots_meta.json）
段幅度行情：D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db 表 stock_daily_meta_qfq
          （有效行 = close>0 AND volume>0；本脚本只读 date/close 两列）

启动即做的完整性闸（不通过 exit 3）：
  蓝图指纹重算比对；底表文件 sha256 / 特征矩阵 sha256 / 表 sha256 与底表 meta 逐项比对；
  特征列顺序 = 蓝图罗列顺序；行数与三态行数 = 底表 meta；底表每一行与状态段库 regime_segments 逐行比对。

统计口径（主代理 2026-11-25 两条补充指令）：
  * 基本面 7 列合法性过滤：roe_pit / droe_pit / lev_pit / pm_pit 剔 |值|>5，eps_yoy_pit 剔 |值|>10，
    置 NaN 后再统计；ato_pit / bp_pit 未设阈值（不剔除，只披露 |值|>5 的行数）。
  * 非二值特征缩尾：按「上涨∪下跌」合并非空样本的 1% / 99% 分位截断（只截断、不删行）；
    自助重采样同样使用缩尾后的值；二值特征（9 个 0/1 列）不缩尾。
  * 7 列另给「底表原值 d」「过滤后未缩尾 d」对照（均带 CI），写进 meta.sensitivity。
  * zt_seal_ratio_last 全列 NaN（上游涨停池封单额字段整表为空）→ 列入「本地数据缺失，不可计算」，
    不进 R1 排名。
  * 判定口径：市场情绪环境 5 个特征（同日取值完全相同）以「按交易日聚类自助」为准；
    其余特征须行自助 CI 与按交易日聚类 CI 均不跨 0；两者结论不一致标 ci_fragile=True。
    R3 分层单元与 R4 反例对比的 significant 同样以按交易日聚类 CI 为准。

自助法：numpy default_rng，根种子 20261125。
  行自助 = 两组各自对行有放回重采样（每行即一段一个快照）；聚类自助 = 同一簇的行整组重采样（簇 = 交易日 或 个股）；
  CI = 重采样分布的 2.5% / 97.5% 分位。
  随机流：
    R1 每个统计单元 default_rng([种子, 特征序号, 用途码])，用途码 0=主行自助，1=按交易日聚类，2=按个股聚类，
        4=2020 起同期口径行自助（其聚类权重为 [种子, 特征序号, 4, 1]），5=底表原值行自助（聚类为 [种子, 特征序号, 5, 1]），
        6=过滤后未缩尾行自助（聚类为 [种子, 特征序号, 6, 1]）；
    R3 / R4 的行自助 default_rng([种子, 特征序号, 交叉表码, 层序号])，交叉表码 10/11/12=市值/环境/行业分层，
      14=段幅度弹性，40=反例区分因素；对应的聚类自助 default_rng([种子, 特征序号, 交叉表码, 100+层序号])（14、40 用 100 / 1）；
    R4 上涨占比 default_rng([种子, 41, 条件码, 0|1])；构成分布 default_rng([种子, 42|43, 0|1])（42=真信号组，43=假信号组；0=行自助，1=聚类）。

用法：
  python analysis/portrait_attr_v4_stats_20261125.py                                   # 生产运行（1000 次），写 reports/
  python analysis/portrait_attr_v4_stats_20261125.py --n-boot 10 --out-dir <临时目录>    # 冒烟（非默认次数禁止写生产目录）
退出码：0 成功；2 自检失败；3 输入完整性失败；1 其它错误。
"""

import argparse
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
import traceback

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:  # noqa: BLE001
    pass

# ───────────────────────── 路径与常量 ─────────────────────────
ROOT = 'D:/zcodesj'
SCRIPT_REL = 'analysis/portrait_attr_v4_stats_20261125.py'
BLUEPRINT = ROOT + '/data/PREREG_PORTRAIT_ATTR_V4_BLUEPRINT_20261125.json'
SNAP_PARQUET = ROOT + '/data/portrait_attr_v4_snapshots.parquet'
SNAP_META = ROOT + '/data/portrait_attr_v4_snapshots_meta.json'
QFA_DB = 'D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db'
REGIME_DB = ROOT + '/data/universe_portrait_regime.db'
STAGE_COMPARE = ROOT + '/reports/STAGE_COMPARE_V4_20261125.json'

REPORT_DIR = ROOT + '/reports'
OUT_JSON_NAME = 'PORTRAIT_ATTR_V4_20261125.json'
OUT_MD_NAME = 'PORTRAIT_ATTR_V4_SUMMARY_20261125.md'

SEED = 20261125
N_BOOT_DEFAULT = 1000
BOOT_CHUNK = 25                 # 行自助每批的重采样次数（固定值，保证随机流可复现）
CLUSTER_CHUNK = 100             # 聚类自助每批的重采样次数
CI_LO, CI_HI = 2.5, 97.5
MIN_N_D = 2                     # 算 d 的每组最小非空样本
MIN_STRAT_N = 30                # 分层/分组单元每组最小非空样本（与 v2 同值）
WINSOR_LO, WINSOR_HI = 1.0, 99.0
MV_CUTS = (20, 40, 60, 80)      # 市值分位切点（%）→ np.digitize 得 5 层
BIG_UP_PCT = 80                 # 大涨段 = 上涨段中段幅度 ≥ 80 分位
SAME_PERIOD_START = 20200102    # 「同期口径」起点：涨停/估值/换手率等新维度的可用时段
TOP_N = 10

UP, DOWN, RANGE = 'UP', 'DOWN', 'RANGE'
STATES = (UP, DOWN, RANGE)
STATE_CN = {UP: '上涨', DOWN: '下跌', RANGE: '震荡'}

GROUP_ORDER = ('G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7')
GROUP_CN = {'G1': '量价基线', 'G2': '龙虎榜', 'G3': '涨停与封单', 'G4': '估值与市值',
            'G5': '基本面(时点可得)', 'G6': '事件', 'G7': '市场情绪环境'}

BINARY = ('ma_align_dn', 'lhb_on_20', 'lhb_inst_buyonly_20', 'forecast_pos_60', 'forecast_neg_60',
          'unlock_30', 'mkt_bull', 'mkt_bear', 'mkt_range')

# 基本面 7 列合法性过滤阈值（主代理 2026-11-25 指令）；ato_pit / bp_pit 未给阈值 → 不在字典内（不剔除）
PIT_COLS = ('roe_pit', 'droe_pit', 'lev_pit', 'pm_pit', 'ato_pit', 'eps_yoy_pit', 'bp_pit')
LEGALITY_THR = {'roe_pit': 5.0, 'droe_pit': 5.0, 'lev_pit': 5.0, 'pm_pit': 5.0, 'eps_yoy_pit': 10.0}

R4_DEFINERS = ('pos60', 'turn_pctl60', 'ma_align_dn')     # 「典型上涨启动前长相」的三条定义特征
CT4_SAMPLE_CODES = ('600519', '000001', '300750')          # CT4 独立复算样本股（与底表脚本 self_check 同三只）

TIER_NAMES = ('最小20%', '20%~40%', '40%~60%', '60%~80%', '最大20%')
ENV_NAMES = ('牛市环境', '熊市环境', '震荡环境')

FEAT_CN = {
    'pos60': '收盘价在 60 日区间内的位置（0=区间最低，1=最高）',
    'pos250': '收盘价在 250 日区间内的位置（0=区间最低，1=最高）',
    'vola20': '20 日日收益率标准差（近期波动率）',
    'turn_pctl60': '当日换手率在自身 60 日窗口内的分位（0~1，越低越冷清）',
    'ma_align_dn': '均线空头排列（MA5<MA10<MA20<MA60，0/1）',
    'bias20': '收盘价相对 20 日均线的乖离率',
    'ret20': '近 20 日涨跌幅',
    'amt20': '20 日日均成交额（百万元）',
    'lhb_on_20': '前 20 个交易日内上过龙虎榜（0/1）',
    'lhb_inst_netbuy_20': '前 20 日机构专用席位净买合计（万元）',
    'lhb_north_netbuy_20': '前 20 日沪深股通专用席位净买合计（万元）',
    'lhb_retail_netbuy_20': '前 20 日东财拉萨系营业部净买合计（万元，散户/游资代理）',
    'lhb_inst_buyonly_20': '前 20 日机构席位只出现在买方（0/1）',
    'lhb_days_60': '前 60 个交易日上榜次数',
    'zt_cnt_20': '前 20 个交易日涨停次数',
    'zt_cnt_60': '前 60 个交易日涨停次数',
    'zt_zha_cnt_20': '前 20 个交易日炸板次数',
    'zt_seal_ratio_last': '最近一次涨停的封成比（封单额/成交额）',
    'zt_turnover_last': '最近一次涨停日的换手率（%）',
    'pe_ttm': '滚动市盈率 PE_TTM',
    'pe_pct_250': '市盈率在自身近 250 个交易日中的分位（0~1）',
    'pb': '市净率 PB',
    'pb_pct_250': '市净率在自身近 250 个交易日中的分位（0~1）',
    'log_circ_mv': '流通市值的自然对数（市值单位万元）',
    'mv_pct_x': '流通市值在当日全市场中的分位（0=最小，1=最大）',
    'roe_pit': '当时已公开的最新一期净资产收益率 ROE',
    'droe_pit': 'ROE 较上年同期的变化',
    'lev_pit': '资产负债率（底表已由权益乘数换算：1 − 1/lev）',
    'pm_pit': '利润率（杜邦分解口径）',
    'ato_pit': '总资产周转率（杜邦分解口径）',
    'eps_yoy_pit': '每股收益同比',
    'bp_pit': '当时已公开的最新一期账面市值比（财务口径 1/PB）',
    'forecast_pos_60': '前 60 个交易日内有正向业绩预告（预增/略增/扭亏/续盈，0/1）',
    'forecast_neg_60': '前 60 个交易日内有负向业绩预告（预减/略减/首亏/续亏，0/1）',
    'unlock_30': '快照日后 30 个自然日内有解禁（0/1；前瞻信息，仅作描述）',
    'unlock_pct_30': '快照日后 30 个自然日内的解禁占流通股比例（%）',
    'mkt_limitup_20': '前 20 个交易日全市场日均涨停家数',
    'mkt_zt_ratio_20': '前 20 个交易日（涨停家数−跌停家数）/涨停家数 的日均值',
    'mkt_bull': '市场环境=牛市（全市场等权 20 日与 60 日累计收益均为正，0/1）',
    'mkt_bear': '市场环境=熊市（两项均为负，0/1）',
    'mkt_range': '市场环境=震荡（其余情形，0/1）',
}

MISSING_FEATURE_REASON = {
    'zt_seal_ratio_last': '上游涨停池 zt_pool.seal_amount 整表为空（封单额为开盘啦专属字段，本地无源），'
                          '全列 NaN，41 列中唯一无源特征',
}

HEDGE_WORDS = ('大概率', '可能')

T0 = time.time()

# 由 load_inputs() 按蓝图填充
FEATS = []                      # 41 个特征名，顺序 = 蓝图罗列顺序 = parquet 前 41 列
FEAT_IDX = {}
GROUP_OF = {}
COVERAGE = {}                   # 特征 → 覆盖说明（由底表 meta 的数据事实拼出）
GROUP_NOTES = {}                # 组级覆盖说明（给 MD ⑤ 用）
SMETA = {}
WINSOR = {}                     # 特征 → 缩尾边界记录
LEGALITY = {}                   # 基本面 7 列 → 合法性过滤记录


def log(msg):
    print('[%6.1fs] %s' % (time.time() - T0, msg), flush=True)


class IntegrityError(RuntimeError):
    """输入完整性闸失败。"""


def fail_integrity(msg):
    log('输入完整性失败：%s' % msg)
    raise IntegrityError(msg)


def ro(path):
    """sqlite 只读连接（busy timeout 放宽：本机有定时任务并发写这些库）。"""
    return sqlite3.connect('file:' + path + '?mode=ro', uri=True, timeout=120.0)


# ───────────────────────── 输入完整性闸 ─────────────────────────
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for blk in iter(lambda: fh.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def check_fingerprint(bp):
    """蓝图指纹 = fingerprint 置空后 json.dumps(ensure_ascii=False, indent=1) 的 sha256 前 16 位（与底表脚本同式）。"""
    declared = str(bp.get('fingerprint', ''))
    d2 = dict(bp)
    d2['fingerprint'] = ''
    got = hashlib.sha256(json.dumps(d2, ensure_ascii=False, indent=1).encode('utf-8')).hexdigest()[:16]
    if got != declared:
        fail_integrity('蓝图指纹不一致：声明=%s 实算=%s' % (declared, got))
    if declared != '634dd8e31c9cb41e':
        fail_integrity('蓝图指纹与本脚本规格不符：实得 %s' % declared)
    return got


def load_inputs():
    """读取蓝图 / 底表 meta / parquet，逐项校验后返回 dict（原始特征矩阵 float64 + 辅助列）。"""
    global FEATS, FEAT_IDX, GROUP_OF, SMETA
    import pyarrow.parquet as pq

    with open(BLUEPRINT, encoding='utf-8') as fh:
        bp = json.load(fh)
    fp = check_fingerprint(bp)
    with open(SNAP_META, encoding='utf-8') as fh:
        smeta = json.load(fh)
    if smeta.get('fingerprint') != fp:
        fail_integrity('底表 meta 指纹 %r 与蓝图指纹 %s 不一致' % (smeta.get('fingerprint'), fp))

    file_sha = sha256_file(SNAP_PARQUET)
    if smeta.get('output', {}).get('file_sha256') != file_sha:
        fail_integrity('底表 parquet 文件 sha256 与底表 meta 不一致（meta=%s 实算=%s）'
                       % (smeta.get('output', {}).get('file_sha256'), file_sha))

    tab = pq.read_table(SNAP_PARQUET)
    smd = tab.schema.metadata or {}
    if b'feature_columns' not in smd or b'fingerprint' not in smd:
        fail_integrity('底表 parquet 缺少 schema 元数据')
    cols = json.loads(smd[b'feature_columns'])
    if smd[b'fingerprint'].decode('utf-8') != fp:
        fail_integrity('底表 parquet 内嵌指纹与蓝图指纹不一致')

    feats_bp = []
    group_of = {}
    for gname, items in bp['feature_groups_frozen'].items():
        g = str(gname)[:2]
        if g not in GROUP_CN:
            fail_integrity('蓝图组名无法识别: %r' % (gname,))
        for it in items:
            nm = str(it).replace('：', ':').split(':', 1)[0].strip()
            feats_bp.append(nm)
            group_of[nm] = g
    if len(feats_bp) != 41 or len(set(feats_bp)) != 41:
        fail_integrity('蓝图特征数应为 41 且唯一，实得 %d / 唯一 %d' % (len(feats_bp), len(set(feats_bp))))
    if cols != feats_bp or list(tab.column_names[:41]) != feats_bp or smeta.get('feature_columns') != feats_bp:
        fail_integrity('特征列顺序不一致：parquet / 底表 meta / 蓝图 三者须完全相同')
    if set(FEAT_CN) != set(feats_bp) or not set(BINARY) <= set(feats_bp) or not set(PIT_COLS) <= set(feats_bp):
        fail_integrity('脚本内置特征清单与蓝图不一致')

    n = tab.num_rows
    if n != int(smeta['shape']['rows']) or int(smeta['shape']['feature_cols']) != 41:
        fail_integrity('底表行数/特征数与底表 meta 不一致')
    for c in ('code', 'name', 'snap_date', 'state', 'seg_id', 's0_date', 'seg_start', 'seg_end', 'is_confirmed', 'industry'):
        if c not in tab.column_names:
            fail_integrity('底表缺少辅助列 %s' % c)

    X32 = np.ascontiguousarray(np.column_stack([tab.column(j).to_numpy(zero_copy_only=False) for j in range(41)]))
    if X32.dtype != np.float32:
        fail_integrity('特征矩阵应为 float32，实得 %s' % X32.dtype)
    code_list = tab.column('code').to_pylist()
    state_list = tab.column('state').to_pylist()
    snap32 = tab.column('snap_date').to_numpy().astype(np.int32)
    m_h = hashlib.sha256(X32.tobytes()).hexdigest()
    t_h = hashlib.sha256(X32.tobytes() + '|'.join(code_list).encode() + snap32.tobytes()
                         + '|'.join(state_list).encode() + '|'.join(tab.column('seg_id').to_pylist()).encode()).hexdigest()
    if m_h != smeta.get('matrix_sha256'):
        fail_integrity('特征矩阵 sha256 与底表 meta 不一致')
    if t_h != smeta.get('table_sha256'):
        fail_integrity('底表 sha256 与底表 meta 不一致')

    state = np.array(state_list, dtype=object)
    if not set(np.unique(state).tolist()) <= set(STATES):
        fail_integrity('state 出现 UP/DOWN/RANGE 之外的取值')
    n_by_state = {s: int((state == s).sum()) for s in STATES}
    if n_by_state != {k: int(v) for k, v in smeta['n_by_state'].items()}:
        fail_integrity('三态行数与底表 meta 不一致')
    snap = snap32.astype(np.int64)
    if [int(snap.min()), int(snap.max())] != [int(x) for x in smeta['snapshot_date_range']]:
        fail_integrity('快照日范围与底表 meta 不一致')
    seg_ids = tab.column('seg_id').to_pylist()
    if len(set(seg_ids)) != n:
        fail_integrity('seg_id 不唯一（每行应为一段一个快照）')

    d = {
        'X_raw': X32.astype(np.float64),
        'state': state,
        'code': np.array(code_list, dtype=object),
        'name': np.array(tab.column('name').to_pylist(), dtype=object),
        'snap': snap,
        'seg_start': tab.column('seg_start').to_numpy().astype(np.int64),
        'seg_end': tab.column('seg_end').to_numpy().astype(np.int64),
        'is_confirmed': tab.column('is_confirmed').to_numpy().astype(np.int8),
        'industry': np.array(tab.column('industry').to_pylist(), dtype=object),
        'n_by_state': n_by_state,
        'fingerprint': fp,
        'file_sha256': file_sha,
        'matrix_sha256': m_h,
        'table_sha256': t_h,
        'blueprint': bp,
        'smeta': smeta,
        'blueprint_sha256': sha256_file(BLUEPRINT),
        'smeta_sha256': sha256_file(SNAP_META),
    }
    FEATS = list(feats_bp)
    FEAT_IDX = {nm: j for j, nm in enumerate(FEATS)}
    GROUP_OF = dict(group_of)
    SMETA = smeta
    log('输入完整性闸通过：指纹 %s；底表 %d 行 × 41 特征；文件/矩阵/表 sha256 三项一致' % (fp, n))
    return d


def check_regime(inp):
    """状态段一致性闸 + 读取现役方案参数。
    底表每一行的 (code, 段起始日) 必须能在 regime_segments 中找到，且 state / end_date / is_confirmed
    逐值相同（状态段库的构建时间晚于底表时，以此确认底表没有过期）。"""
    con = ro(REGIME_DB)
    try:
        meta = {k: v for k, v in con.execute('SELECT key, value FROM meta')}
        rows = con.execute('SELECT code, state, start_date, end_date, is_confirmed FROM regime_segments').fetchall()
    finally:
        con.close()
    for key in ('params', 'n_segments', 'viol_rate'):
        if key not in meta:
            fail_integrity('状态段库 meta 缺少 %s' % key)
    cur = {}
    for c, st, s, e, ic in rows:
        cur[(str(c), int(s))] = (str(st).strip().upper(), int(e), int(ic))
    code, state = inp['code'], inp['state']
    ss, se, cf = inp['seg_start'], inp['seg_end'], inp['is_confirmed']
    bad = 0
    for i in range(len(code)):
        v = cur.get((code[i], int(ss[i])))
        if v is None or v[0] != state[i] or v[1] != int(se[i]) or v[2] != int(cf[i]):
            bad += 1
    if bad:
        fail_integrity('底表有 %d 行与当前状态段库不一致（state / end_date / is_confirmed 不同，或查无此段）' % bad)
    params = json.loads(meta['params'])
    out = {'params': params, 'n_segments': int(meta['n_segments']),
           'n_codes': int(meta['n_codes']) if 'n_codes' in meta else None,
           'viol_rate': float(meta['viol_rate']), 'regime_rows': len(rows),
           'n_snapshot_rows_checked': int(len(code)), 'n_mismatch': bad,
           'data_limitations': meta.get('data_limitations')}
    log('状态段一致性闸通过：底表 %d 行逐行比对 regime_segments（%d 段）零不一致；参数 %s'
        % (len(code), len(rows), params))
    return out


def fmt8(x):
    s = '%08d' % int(x)
    return '%s-%s-%s' % (s[:4], s[4:6], s[6:8])


def build_coverage_notes(start_year):
    """逐特征覆盖说明（数据事实取自底表 meta，缺字段即失败）。"""
    da = SMETA['data_anomalies']

    def need(obj, *path):
        cur = obj
        for p in path:
            if not isinstance(cur, dict) or p not in cur:
                fail_integrity('底表 meta 缺少字段 data_anomalies.%s' % '/'.join(path))
            cur = cur[p]
        return cur

    lhb = need(da, 'lhb')
    zt = need(da, 'zt_pool')
    fc = need(da, 'forecast')
    ul = need(da, 'unlock')
    db = need(da, 'daily_basic')
    pit = need(da, 'pit')
    sent = need(da, 'sentiment')
    lhb_multi_share = 100.0 * lhb['stock_days_multi_day_fallback'] / float(lhb['stock_days'])
    for f in FEATS:
        g = GROUP_OF[f]
        sy = start_year.get(f)
        if g == 'G1' and f != 'turn_pctl60':
            note = '行情库全历史（本列自 %s 年起有值）；2016 年以前样本薄' % sy
        elif f == 'turn_pctl60':
            note = '换手率源（daily_basic.turnover_rate）%s 起，结论只代表 2020 年以后' % fmt8(db['date_min'])
        elif g == 'G2':
            note = ('龙虎榜源 %s 起（本列自 %s 年起有值）；约 %.1f%% 的上榜日只有「连续三个交易日」口径榜单，'
                    '其席位金额为 3 日累计、量级偏大' % (fmt8(lhb['date_min']), sy, lhb_multi_share))
        elif f == 'zt_seal_ratio_last':
            note = '本地数据缺失，不可计算（上游涨停池封单额字段整表为空）'
        elif g == 'G3':
            note = ('涨停池 %s 起，仅覆盖 00/30/60 开头的股票（科创板、北交所不在表内），'
                    '结论只代表 2020 年以后的该类股票' % fmt8(zt['date_min']))
        elif g == 'G4':
            note = '估值市值源（daily_basic）%s 起，结论只代表 2020 年以后' % fmt8(db['date_min'])
        elif g == 'G5':
            note = '财务时点可得数据 %s 起（本列自 %s 年起有值）' % (fmt8(pit['pit_avail_min']), sy)
        elif f in ('forecast_pos_60', 'forecast_neg_60'):
            note = ('业绩预告源公告日 %s ~ %s；其后的快照窗口超出源覆盖，记缺失'
                    % (fmt8(fc['date_min']), fmt8(fc['date_max'])))
        elif f in ('unlock_30', 'unlock_pct_30'):
            note = ('解禁表为 %s 一次性抓取、解禁日止于 %s；用的是实际解禁日而非快照时点的已公告日，'
                    '属前瞻信息，只能描述、不能当作事前可用信号'
                    % (ul['fetch_date_min'], fmt8(ul['date_max'])))
        else:
            note = '全市场情绪表 %s 起；同一交易日的全部快照取值相同' % fmt8(sent['date_min'])
        if f in ('pe_pct_250', 'pb_pct_250'):
            note += '；自身 250 日分位要求窗口满 250 行，实际 %s 年起才有值' % sy
        if f == 'zt_turnover_last':
            note += '；取最近一次封板日的换手率，快照日早于涨停池起点或从未封板的记缺失'
        COVERAGE[f] = note
    GROUP_NOTES['lhb'] = ('龙虎榜源 %s 起，结论只代表 2010 年以后；约 %.1f%% 的上榜日只有「连续三个交易日」口径榜单，'
                          '其席位金额为 3 日累计、量级偏大' % (fmt8(lhb['date_min']), lhb_multi_share))


# ───────────────────────── 离群值处理 ─────────────────────────
def apply_legality(X_raw, state):
    """基本面 7 列合法性过滤：超阈值行置 NaN。原地修改并返回 X，逐列记录写入 LEGALITY。"""
    X = X_raw.copy()
    is_up = state == UP
    is_down = state == DOWN
    for f in PIT_COLS:
        j = FEAT_IDX[f]
        v = X_raw[:, j]
        fin = np.isfinite(v)
        thr = LEGALITY_THR.get(f)
        bad = fin & (np.abs(v) > thr) if thr is not None else np.zeros(len(v), dtype=bool)
        kept = np.where(bad, np.nan, v)
        LEGALITY[f] = {
            'threshold_abs': thr,
            'rule': ('绝对值 > %.0f 置 NaN（视为上游缺陷）' % thr) if thr is not None else '未设阈值，不剔除',
            'n_nonnull_before': int(fin.sum()),
            'n_removed': int(bad.sum()),
            'n_removed_up': int((bad & is_up).sum()),
            'n_removed_down': int((bad & is_down).sum()),
            'n_removed_range': int((bad & ~is_up & ~is_down).sum()),
            'n_abs_gt5_for_info': int((fin & (np.abs(v) > 5.0)).sum()),
            'min_before': float(np.nanmin(v)) if fin.any() else None,
            'max_before': float(np.nanmax(v)) if fin.any() else None,
            'min_after': float(np.nanmin(kept)) if np.isfinite(kept).any() else None,
            'max_after': float(np.nanmax(kept)) if np.isfinite(kept).any() else None,
        }
        X[bad, j] = np.nan
    return X


def apply_winsor(X, state):
    """非二值特征缩尾：按上涨∪下跌合并非空样本的 1%/99% 分位截断（RANGE 行用同一边界）。"""
    X = X.copy()
    ud = (state == UP) | (state == DOWN)
    is_up = state == UP
    for f in FEATS:
        if f in BINARY:
            continue
        j = FEAT_IDX[f]
        v = X[:, j]
        fin = np.isfinite(v)
        pool = v[ud & fin]
        if len(pool) == 0:
            WINSOR[f] = None
            continue
        lo, hi = np.percentile(pool, [WINSOR_LO, WINSOR_HI])
        clip = fin & ((v < lo) | (v > hi))
        X[:, j] = np.where(fin, np.clip(v, lo, hi), np.nan)
        WINSOR[f] = {'lo': float(lo), 'hi': float(hi), 'n_pooled': int(len(pool)),
                     'n_clipped_total': int(clip.sum()),
                     'n_clipped_up': int((clip & is_up).sum()),
                     'n_clipped_down': int((clip & ~is_up & ud).sum())}
    return X


# ───────────────────────── 统计原语 ─────────────────────────
def d_from_suff(n1, s1, q1, n2, s2, q2):
    """由充分统计量 (n, Σx, Σx²) 求 Cohen's d（数组版）；不可算处为 NaN。"""
    with np.errstate(divide='ignore', invalid='ignore'):
        m1 = s1 / n1
        m2 = s2 / n2
        v1 = np.maximum((q1 - s1 * m1) / (n1 - 1.0), 0.0)
        v2 = np.maximum((q2 - s2 * m2) / (n2 - 1.0), 0.0)
        pooled = np.sqrt(np.maximum(((n1 - 1.0) * v1 + (n2 - 1.0) * v2) / (n1 + n2 - 2.0), 0.0))
        d = (m1 - m2) / pooled
    return np.where((n1 >= 2) & (n2 >= 2) & (pooled > 0), d, np.nan)


def ci_summary(rep):
    """重采样数组 → (CI 下界, CI 上界, 有效重采样次数)。"""
    ok = np.isfinite(rep)
    k = int(ok.sum())
    if k == 0:
        return None, None, 0
    lo, hi = np.percentile(rep[ok], [CI_LO, CI_HI])
    return float(lo), float(hi), k


def is_sig(lo, hi):
    """显著 = CI 不跨 0。"""
    return bool(lo is not None and hi is not None and (lo > 0.0 or hi < 0.0))


def boot_rows(x, y, rng, n_boot):
    """行自助：两组各自对行有放回重采样。返回 (d 重采样数组, 组均值差重采样数组)。"""
    n1, n2 = len(x), len(y)
    d_rep = np.full(n_boot, np.nan)
    pp_rep = np.full(n_boot, np.nan)
    if n1 < MIN_N_D or n2 < MIN_N_D:
        return d_rep, pp_rep
    for s in range(0, n_boot, BOOT_CHUNK):
        b = min(BOOT_CHUNK, n_boot - s)
        i1 = rng.integers(0, n1, size=(b, n1))
        i2 = rng.integers(0, n2, size=(b, n2))
        a = x[i1]
        c = y[i2]
        s1 = a.sum(axis=1)
        q1 = np.einsum('ij,ij->i', a, a)
        s2 = c.sum(axis=1)
        q2 = np.einsum('ij,ij->i', c, c)
        d_rep[s:s + b] = d_from_suff(np.full(b, float(n1)), s1, q1, np.full(b, float(n2)), s2, q2)
        pp_rep[s:s + b] = s1 / n1 - s2 / n2
    return d_rep, pp_rep


def suff_by_cluster(v, cid, n_cl):
    """按簇聚合充分统计量 (n, Σx, Σx²)。"""
    return (np.bincount(cid, minlength=n_cl).astype(np.float64),
            np.bincount(cid, weights=v, minlength=n_cl),
            np.bincount(cid, weights=v * v, minlength=n_cl))


def boot_cluster(x, cx, y, cy, rng, n_boot):
    """聚类自助：把同一簇（同一交易日 / 同一只个股）的行整组重采样。
    簇的总体 = 两组样本中实际出现的簇（编号先压缩到 0..G-1）；每次重采样从这 G 个簇中等概率有放回抽 G 个。
    统计量只依赖各组的 (n, Σx, Σx²)，故先按簇聚合，再对簇做多项式重采样。
    返回 (d 重采样数组, 组均值差重采样数组)。"""
    d_rep = np.full(n_boot, np.nan)
    pp_rep = np.full(n_boot, np.nan)
    if len(x) < MIN_N_D or len(y) < MIN_N_D:
        return d_rep, pp_rep
    present = np.unique(np.concatenate([cx, cy]))
    n_cl = int(len(present))
    n1, s1, q1 = suff_by_cluster(x, np.searchsorted(present, cx), n_cl)
    n2, s2, q2 = suff_by_cluster(y, np.searchsorted(present, cy), n_cl)
    p = np.full(n_cl, 1.0 / n_cl)
    for s in range(0, n_boot, CLUSTER_CHUNK):
        b = min(CLUSTER_CHUNK, n_boot - s)
        w = rng.multinomial(n_cl, p, size=b).astype(np.float64)
        a_n1, a_s1, a_q1 = w @ n1, w @ s1, w @ q1
        a_n2, a_s2, a_q2 = w @ n2, w @ s2, w @ q2
        d_rep[s:s + b] = d_from_suff(a_n1, a_s1, a_q1, a_n2, a_s2, a_q2)
        with np.errstate(divide='ignore', invalid='ignore'):
            pp_rep[s:s + b] = a_s1 / a_n1 - a_s2 / a_n2
    return d_rep, pp_rep


def two_group(x, y, rng, n_boot, min_n, is_binary, cl=None, rng_cl=None):
    """两组一维样本（已剔缺失）→ 统计单元 dict。
    x 为「上涨侧」，y 为「下跌侧」（R3/CT4、R4 中分别代表「大涨段/其余上涨段」「假信号/真信号」）。
    主统计量：d = (m_x − m_y) / σ_pooled；二值特征另给 pp = (P_x − P_y)×100（单位百分点）。
    CI：行自助（两组各自对行有放回重采样）；给出 cl=(x 的聚类编号, y 的聚类编号) 与 rng_cl 时，
        另算按聚类自助的 CI（同一簇的行整组重采样）。
    单元键：
      n_up / n_down / mean_up / mean_down / p_up / p_down / pp / sd_up / sd_down / d
      ci_row_lo / ci_row_hi / pp_ci_row_lo / pp_ci_row_hi / n_boot_valid / significant_row
      ci_date_lo / ci_date_hi / pp_ci_date_lo / pp_ci_date_hi / n_boot_valid_date / significant_cluster
      status（ok / insufficient_n / zero_variance）/ reason"""
    out = {'n_up': int(len(x)), 'n_down': int(len(y))}
    m1 = float(x.mean()) if len(x) else None
    m2 = float(y.mean()) if len(y) else None
    out['mean_up'], out['mean_down'] = m1, m2
    out['p_up'], out['p_down'] = m1, m2
    out['pp'] = (m1 - m2) * 100.0 if (is_binary and m1 is not None and m2 is not None) else None
    out.update(d=None, sd_up=None, sd_down=None,
               ci_row_lo=None, ci_row_hi=None, pp_ci_row_lo=None, pp_ci_row_hi=None,
               n_boot_valid=0, significant_row=False,
               ci_date_lo=None, ci_date_hi=None, pp_ci_date_lo=None, pp_ci_date_hi=None,
               n_boot_valid_date=0, significant_cluster=False)
    if len(x) < min_n or len(y) < min_n:
        out.update(status='insufficient_n',
                   reason='组内非空样本 < %d（上涨侧 %d / 下跌侧 %d）' % (min_n, len(x), len(y)))
        return out
    v1 = float(x.var(ddof=1))
    v2 = float(y.var(ddof=1))
    pooled = math.sqrt(((len(x) - 1) * v1 + (len(y) - 1) * v2) / (len(x) + len(y) - 2))
    if pooled <= 0:
        out.update(status='zero_variance', reason='合并标准差为 0（两组取值各自恒定）')
        return out
    out['d'] = (m1 - m2) / pooled
    out['sd_up'], out['sd_down'] = math.sqrt(v1), math.sqrt(v2)
    d_rep, pp_rep = boot_rows(x, y, rng, n_boot)
    lo, hi, k = ci_summary(d_rep)
    out.update(ci_row_lo=lo, ci_row_hi=hi, n_boot_valid=k, significant_row=is_sig(lo, hi))
    if is_binary:
        plo, phi, _ = ci_summary(pp_rep * 100.0)
        out.update(pp_ci_row_lo=plo, pp_ci_row_hi=phi)
    if cl is not None:
        d_cl, pp_cl = boot_cluster(x, cl[0], y, cl[1], rng_cl, n_boot)
        lo, hi, k = ci_summary(d_cl)
        out.update(ci_date_lo=lo, ci_date_hi=hi, n_boot_valid_date=k, significant_cluster=is_sig(lo, hi))
        if is_binary:
            plo, phi, _ = ci_summary(pp_cl * 100.0)
            out.update(pp_ci_date_lo=plo, pp_ci_date_hi=phi)
    out.update(status='ok', reason=None)
    return out


def year_info(snap_ok):
    """非空行的快照年份 → (起始年, 结束年, 有值年数)。"""
    if len(snap_ok) == 0:
        return None, None, 0
    yrs = snap_ok // 10000
    return int(yrs.min()), int(yrs.max()), int(np.unique(yrs).size)


def direction_cn(row):
    """区分度方向的白话描述。"""
    d = row.get('d')
    if d is None:
        return '不可计算'
    if d == 0.0:
        return '无差异'
    if row.get('is_binary'):
        return '上涨启动前出现比例更高' if d > 0 else '上涨启动前出现比例更低'
    return '上涨启动前更高' if d > 0 else '上涨启动前更低'


def half_width(lo, hi):
    """CI 半宽（最小可检测效应的近似：半宽 ≈ 1.96 × 标准误）；无 CI 时为 None。"""
    if lo is None or hi is None:
        return None
    return float((hi - lo) / 2.0)


# ───────────────────────── R1 区分度主表 ─────────────────────────
# 主代理 2026-11-25 裁定：G7 五个特征同日取值完全相同，主口径改为按交易日聚类自助
G7_DATE_PRIMARY = ('mkt_limitup_20', 'mkt_zt_ratio_20', 'mkt_bull', 'mkt_bear', 'mkt_range')
NEW_DIM_GROUPS = ('G2', 'G3', 'G4', 'G5', 'G6')     # 「新维度」= 龙虎榜/涨停/估值市值/基本面/事件


def judge(name, cell):
    """判定口径（主代理 2026-11-25 裁定）。
    G7 五个特征：主口径 = 按交易日聚类自助，significant 以此为准，行自助降为对照；
    其余特征：significant = 行自助 CI 不跨 0 且 按交易日聚类 CI 也不跨 0；
    ci_fragile = 行自助与按交易日聚类的显著性结论不一致。"""
    date_primary = name in G7_DATE_PRIMARY
    ok = cell['status'] == 'ok'
    sig_row = bool(ok and cell['significant_row'])
    sig_date = bool(ok and cell['significant_cluster'])
    if date_primary:
        significant = sig_date
        lo, hi = cell['ci_date_lo'], cell['ci_date_hi']
        method = 'date_cluster'
    else:
        significant = bool(sig_row and sig_date)
        lo, hi = cell['ci_row_lo'], cell['ci_row_hi']
        method = 'row_and_date_cluster'
    return {
        'ci_primary_method': method,
        'ci_lo': lo if ok else None, 'ci_hi': hi if ok else None,
        'significant': bool(significant), 'significant_row': sig_row, 'significant_date_cluster': sig_date,
        'ci_fragile': bool(ok and sig_row != sig_date),
    }


def _sens_variant(X, j, state, date_id, n_boot, seed_use):
    """敏感性对照口径：对矩阵 X 的第 j 列重算上涨前 vs 下跌前（行自助 + 按交易日聚类两种 CI）。"""
    is_up, is_down = state == UP, state == DOWN
    v = X[:, j]
    m_up, m_dn = is_up & np.isfinite(v), is_down & np.isfinite(v)
    return two_group(v[m_up], v[m_dn], np.random.default_rng([SEED, j, seed_use]), n_boot, MIN_N_D, False,
                     cl=(date_id[m_up], date_id[m_dn]), rng_cl=np.random.default_rng([SEED, j, seed_use, 1]))


def sens_item(name, X_legit, X_raw, state, date_id, row, n_boot):
    """单特征的离群值处理敏感性：过滤后未缩尾 d；基本面 7 列再给底表原值 d。
    对照口径与主结果用同一套判定（行自助 CI 与按交易日聚类 CI 均不跨 0 才算显著）。"""
    j = FEAT_IDX[name]
    item = {
        'feature': name, 'cn': FEAT_CN[name], 'group': GROUP_OF[name], 'is_pit_col': name in PIT_COLS,
        'n_final': row['n_up'] + row['n_down'], 'd_final': row['d'],
        'ci_final_lo': row['ci_row_lo'], 'ci_final_hi': row['ci_row_hi'],
        'ci_final_date_lo': row['ci_date_lo'], 'ci_final_date_hi': row['ci_date_hi'],
        'significant_final': bool(row['significant']),
        'n_raw': None, 'd_raw': None, 'ci_raw_lo': None, 'ci_raw_hi': None,
        'ci_raw_date_lo': None, 'ci_raw_date_hi': None, 'significant_raw': None,
        'delta_legality': None, 'delta_total': None,
    }
    c = _sens_variant(X_legit, j, state, date_id, n_boot, 6)
    item.update(n_after_filter_no_winsor=c['n_up'] + c['n_down'], d_after_filter_no_winsor=c['d'],
                ci_no_winsor_lo=c['ci_row_lo'], ci_no_winsor_hi=c['ci_row_hi'],
                ci_no_winsor_date_lo=c['ci_date_lo'], ci_no_winsor_date_hi=c['ci_date_hi'],
                significant_no_winsor=bool(c['significant_row'] and c['significant_cluster']),
                delta_winsor=(row['d'] - c['d']) if c['d'] is not None else None)
    if name in PIT_COLS:
        c = _sens_variant(X_raw, j, state, date_id, n_boot, 5)
        item.update(n_raw=c['n_up'] + c['n_down'], d_raw=c['d'],
                    ci_raw_lo=c['ci_row_lo'], ci_raw_hi=c['ci_row_hi'],
                    ci_raw_date_lo=c['ci_date_lo'], ci_raw_date_hi=c['ci_date_hi'],
                    significant_raw=bool(c['significant_row'] and c['significant_cluster']))
        if c['d'] is not None and item['d_after_filter_no_winsor'] is not None:
            item['delta_legality'] = item['d_after_filter_no_winsor'] - c['d']
            item['delta_total'] = row['d'] - c['d']
    return item


def run_r1(Xs, X_legit, X_raw, state, snap, date_id, code_id, n_boot):
    """R1 区分度主表（上涨启动前 vs 下跌启动前），同时产出敏感性行。
    返回 (排名行列表, 不可计算特征列表, 敏感性行列表)。"""
    fin = np.isfinite(Xs)
    is_up, is_down, is_range = state == UP, state == DOWN, state == RANGE
    sp = snap >= SAME_PERIOD_START
    ranked, missing, sens = [], [], []
    t0 = time.time()
    for j, name in enumerate(FEATS):
        isb = name in BINARY
        v = Xs[:, j]
        ok = fin[:, j]
        mu, md, mr = is_up & ok, is_down & ok, is_range & ok
        sy, ey, ny = year_info(snap[ok])
        if not ok.any():
            missing.append({'feature': name, 'cn': FEAT_CN[name], 'group': GROUP_OF[name],
                            'group_cn': GROUP_CN[GROUP_OF[name]], 'n_nonnull': 0,
                            'reason': '本地数据缺失，不可计算：' + MISSING_FEATURE_REASON.get(name, '全列 NaN')})
            continue
        x, y = v[mu], v[md]
        cell = two_group(x, y, np.random.default_rng([SEED, j, 0]), n_boot, MIN_N_D, isb,
                         cl=(date_id[mu], date_id[md]), rng_cl=np.random.default_rng([SEED, j, 1]))
        wb = WINSOR.get(name)
        row = {
            'feature': name, 'cn': FEAT_CN[name], 'group': GROUP_OF[name],
            'group_cn': GROUP_CN[GROUP_OF[name]], 'is_binary': isb,
            'effect_type': 'freq_diff_pp' if isb else 'cohens_d',
            'n_up': cell['n_up'], 'n_down': cell['n_down'], 'n_range': int(mr.sum()),
            'n_nonnull': int(ok.sum()), 'nan_rate': float(1.0 - int(ok.sum()) / len(ok)),
            'mean_up': cell['mean_up'], 'mean_down': cell['mean_down'],
            'mean_range': float(v[mr].mean()) if mr.any() else None,
            'p_up': cell['p_up'] if isb else None, 'p_down': cell['p_down'] if isb else None,
            'pp': cell['pp'], 'pp_ci_row_lo': cell['pp_ci_row_lo'], 'pp_ci_row_hi': cell['pp_ci_row_hi'],
            'pp_ci_date_lo': cell['pp_ci_date_lo'], 'pp_ci_date_hi': cell['pp_ci_date_hi'],
            'd': cell['d'], 'sd_up': cell['sd_up'], 'sd_down': cell['sd_down'],
            'ci_row_lo': cell['ci_row_lo'], 'ci_row_hi': cell['ci_row_hi'],
            'ci_date_lo': cell['ci_date_lo'], 'ci_date_hi': cell['ci_date_hi'],
            'n_boot_valid': cell['n_boot_valid'], 'n_boot_valid_date': cell['n_boot_valid_date'],
            'mde_row': half_width(cell['ci_row_lo'], cell['ci_row_hi']),
            'mde_date_cluster': half_width(cell['ci_date_lo'], cell['ci_date_hi']),
            'mde_pp_row': half_width(cell['pp_ci_row_lo'], cell['pp_ci_row_hi']),
            'mde_pp_date_cluster': half_width(cell['pp_ci_date_lo'], cell['pp_ci_date_hi']),
            'status': cell['status'], 'reason': cell['reason'],
            'start_year': sy, 'end_year': ey, 'n_years': ny, 'coverage_note': COVERAGE[name],
            'n_removed_legality': LEGALITY[name]['n_removed'] if name in LEGALITY else 0,
            'winsor_lo': wb['lo'] if wb else None, 'winsor_hi': wb['hi'] if wb else None,
            'n_clipped': (wb['n_clipped_up'] + wb['n_clipped_down']) if wb else 0,
            'ci_code_lo': None, 'ci_code_hi': None, 'n_boot_valid_code': 0, 'significant_code_cluster': False,
            'd_2020p': None, 'ci_2020p_row_lo': None, 'ci_2020p_row_hi': None,
            'ci_2020p_date_lo': None, 'ci_2020p_date_hi': None,
            'n_up_2020p': 0, 'n_down_2020p': 0, 'significant_2020p': False, 'status_2020p': None,
        }
        row['abs_d'] = abs(row['d']) if row['d'] is not None else None
        row['direction_cn'] = direction_cn(row)
        row.update(judge(name, cell))
        if cell['status'] == 'ok':
            d_code, _ = boot_cluster(x, code_id[mu], y, code_id[md], np.random.default_rng([SEED, j, 2]), n_boot)
            lo, hi, k = ci_summary(d_code)
            row.update(ci_code_lo=lo, ci_code_hi=hi, n_boot_valid_code=k, significant_code_cluster=is_sig(lo, hi))
            mu_sp, md_sp = mu & sp, md & sp
            c_sp = two_group(v[mu_sp], v[md_sp], np.random.default_rng([SEED, j, 4]), n_boot, MIN_N_D, isb,
                             cl=(date_id[mu_sp], date_id[md_sp]), rng_cl=np.random.default_rng([SEED, j, 4, 1]))
            row.update(status_2020p=c_sp['status'], n_up_2020p=c_sp['n_up'], n_down_2020p=c_sp['n_down'],
                       d_2020p=c_sp['d'], ci_2020p_row_lo=c_sp['ci_row_lo'], ci_2020p_row_hi=c_sp['ci_row_hi'],
                       ci_2020p_date_lo=c_sp['ci_date_lo'], ci_2020p_date_hi=c_sp['ci_date_hi'],
                       significant_2020p=bool(c_sp['significant_row'] and c_sp['significant_cluster']))
            if not isb:
                sens.append(sens_item(name, X_legit, X_raw, state, date_id, row, n_boot))
        ranked.append(row)
        if (j + 1) % 7 == 0:
            log('R1 进度 %d/41 特征（%.0fs）' % (j + 1, time.time() - t0))
    ranked.sort(key=lambda r: (-(r['abs_d'] if r['abs_d'] is not None else -1.0), r['feature']))
    for i, r in enumerate(ranked, 1):
        r['rank'] = i
    log('R1 完成：%d 个可计算特征，其中判定显著 %d 个；不可计算 %d 个（%.0fs）'
        % (len(ranked), sum(1 for r in ranked if r['significant']), len(missing), time.time() - t0))
    return ranked, missing, sens


# ───────────────────────── R2 核心驱动因子排名 ─────────────────────────
R2_KEYS = ('feature', 'cn', 'group', 'group_cn', 'is_binary', 'd', 'abs_d', 'direction_cn',
           'ci_primary_method', 'ci_lo', 'ci_hi', 'ci_row_lo', 'ci_row_hi', 'ci_date_lo', 'ci_date_hi',
           'significant', 'ci_fragile', 'significant_code_cluster',
           'mean_up', 'mean_down', 'p_up', 'p_down', 'pp', 'pp_ci_row_lo', 'pp_ci_row_hi',
           'n_up', 'n_down', 'mde_row', 'mde_date_cluster',
           'd_2020p', 'ci_2020p_date_lo', 'ci_2020p_date_hi', 'n_up_2020p', 'n_down_2020p', 'significant_2020p',
           'start_year', 'end_year', 'n_years', 'coverage_note', 'n_removed_legality')


def r2_row(r):
    out = {k: r.get(k) for k in R2_KEYS}
    out['n'] = r['n_up'] + r['n_down']
    return out


def run_r2(ranked):
    """R2：R1 中 significant=True 的特征按 |d| 取前 TOP_N；另给每组组内第一名。"""
    sig = [r for r in ranked if r['significant']]
    top = sig[:TOP_N]
    top_names = [r['feature'] for r in top]
    gf = []
    for g in GROUP_ORDER:
        cand = [r for r in ranked if r['group'] == g and r['d'] is not None]
        if not cand:
            gf.append({'group': g, 'group_cn': GROUP_CN[g], 'feature': None, 'note': '该组没有可计算特征'})
            continue
        b = cand[0]
        item = r2_row(b)
        item.update(rank_in_r1=b['rank'], in_top10=b['feature'] in top_names)
        gf.append(item)
    return {
        'selection_rule': ('R1 中 significant=True 的特征按 |d| 降序取前 %d 个。significant 的判定口径：'
                           'G7 五个特征 = 按交易日聚类 CI 不跨 0；其余特征 = 行自助 CI 与按交易日聚类 CI 均不跨 0'
                           % TOP_N),
        'n_significant': len(sig),
        'top10': [dict(r2_row(r), rank=i + 1) for i, r in enumerate(top)],
        'group_first': gf,
        'group_first_rule': '每组内取 |d| 最大的可计算特征（不要求显著，significant 字段如实给出）',
    }


def feature_sets(ranked, r2):
    """R3 的特征集：
    union     = R2 Top10 ∪ 蓝图交叉表特征集（G2/G3/G5/G6 中 |d| 前 8）——四类交叉表全做；
    new_dim   = 新维度专属（G2~G6 每组 |d| 前 3，共 15 个）——只做市值分层与市场环境分层。"""
    top10 = [r['feature'] for r in r2['top10']]
    bp8 = [r['feature'] for r in ranked if r['group'] in ('G2', 'G3', 'G5', 'G6') and r['d'] is not None][:8]
    union = list(top10)
    for f in bp8:
        if f not in union:
            union.append(f)
    new_dim = []
    for g in NEW_DIM_GROUPS:
        new_dim.extend([r['feature'] for r in ranked if r['group'] == g and r['d'] is not None][:3])
    return {
        'union': union,
        'union_in_top10': [f in top10 for f in union],
        'union_in_blueprint_g2356_top8': [f in bp8 for f in union],
        'top10': top10,
        'blueprint_g2356_top8': bp8,
        'n_overlap_top10_blueprint': len(set(top10) & set(bp8)),
        'new_dim_g23456_top3': new_dim,
        'new_dim_rule': 'G2 龙虎榜 / G3 涨停 / G4 估值市值 / G5 基本面 / G6 事件 五组，各取组内 |d| 最大的 3 个特征',
    }


# ───────────────────────── CT4 段幅度（qfq 库，只读） ─────────────────────────
def load_amplitude(code, seg_start, seg_end):
    """每段取 seg_start 前最后一个有效交易日收盘与 seg_end 当日收盘，幅度 = c_end / c_pre − 1。
    逐股查询（走主键 code,date）；日期文本在 Python 侧转整数。查询前先做一次全表校验，确认日期均为
    8 位纯数字（保证文本序 = 数值序）。返回 (c_pre, c_end, amp, 读到的有效行数)。"""
    con = ro(QFA_DB)
    n = len(code)
    c_pre = np.full(n, np.nan)
    c_end = np.full(n, np.nan)
    n_rows = 0
    try:
        bad_dates = con.execute("SELECT COUNT(*) FROM stock_daily_meta_qfq WHERE length(date) != 8 "
                                "OR date GLOB '*[^0-9]*'").fetchone()[0]
        if bad_dates:
            fail_integrity('qfq 表存在非 8 位纯数字日期 %s 行，文本序不等于数值序' % bad_dates)
        starts = np.flatnonzero(np.r_[True, code[1:] != code[:-1]])
        ends = np.r_[starts[1:], n]
        for s, e in zip(starts, ends):
            rows = con.execute('SELECT date, close FROM stock_daily_meta_qfq '
                               'WHERE code=? AND close>0 AND volume>0 ORDER BY date',
                               (str(code[s]),)).fetchall()
            if not rows:
                continue
            d = np.array([int(r[0]) for r in rows], dtype=np.int64)
            c = np.array([r[1] for r in rows], dtype=np.float64)
            if not np.all(np.diff(d) > 0):
                fail_integrity('qfq 有效行日期非严格递增：%s' % code[s])
            n_rows += len(rows)
            a = seg_start[s:e]
            b = seg_end[s:e]
            i_pre = np.searchsorted(d, a, 'left') - 1
            cp = np.full(e - s, np.nan)
            ok = i_pre >= 0
            cp[ok] = c[i_pre[ok]]
            c_pre[s:e] = cp
            i_end = np.searchsorted(d, b, 'left')
            inb = i_end < len(d)
            hit = np.zeros(e - s, dtype=bool)
            hit[inb] = d[i_end[inb]] == b[inb]
            ce = np.full(e - s, np.nan)
            ce[hit] = c[i_end[hit]]
            c_end[s:e] = ce
    finally:
        con.close()
    with np.errstate(divide='ignore', invalid='ignore'):
        amp = np.where(np.isfinite(c_pre) & np.isfinite(c_end) & (c_pre > 0), c_end / c_pre - 1.0, np.nan)
    return c_pre, c_end, amp, n_rows


# ───────────────────────── R3 四类交叉表 ─────────────────────────
def tag_flip(cell, overall_d):
    """给分层单元打「方向与主对比相反」标记；单元不可计算时为 None。"""
    if cell['status'] != 'ok' or overall_d is None or overall_d == 0.0:
        cell['flip'] = None
        cell['flip_significant'] = None
        return
    flip = bool(np.sign(cell['d']) != np.sign(overall_d))
    cell['flip'] = flip
    cell['flip_significant'] = bool(flip and cell['significant_cluster'])


def effect_value(cell, is_binary):
    """矩阵单元取值：数值特征 = d；二值特征 = pp（百分点）。不可计算为 None。"""
    if cell['status'] != 'ok':
        return None
    return cell['pp'] if is_binary else cell['d']


def consistency_summary(strata, feats):
    """逐特征：在给定分层里可计算层数、方向翻转层数（点估计）、其中聚类 CI 不跨 0 的翻转层数。"""
    out = {}
    for f in feats:
        n_comp = n_flip = n_flip_sig = 0
        for st in strata:
            c = st['cells'][f]
            if c['flip'] is None:
                continue
            n_comp += 1
            if c['flip']:
                n_flip += 1
                n_flip_sig += int(bool(c['flip_significant']))
        out[f] = {'n_strata': len(strata), 'n_computed': n_comp, 'n_flip': n_flip,
                  'n_flip_significant': n_flip_sig, 'consistent': bool(n_comp > 0 and n_flip == 0)}
    return out


def make_section(title, strata, feats, extra=None):
    """一个交叉表小节：逐层单元 + 特征×层矩阵 + 方向一致性。"""
    sec = dict(extra or {})
    rows = []
    for f in feats:
        isb = f in BINARY
        cells = [st['cells'][f] for st in strata]
        rows.append({'feature': f, 'is_binary': isb,
                     'values': [effect_value(c, isb) for c in cells],
                     'significant': [c['significant_cluster'] if c['status'] == 'ok' else None for c in cells],
                     'flip': [c['flip'] for c in cells]})
    sec.update(title=title, strata=strata,
               matrix={'columns': [st['name'] for st in strata], 'rows': rows},
               consistency=consistency_summary(strata, feats))
    return sec


R3_CELL_RULE = ('每个单元 = 层内「上涨启动前 vs 下跌启动前」的 d（二值特征为 pp，单位百分点）；'
                '组内非空样本各 >= %d 才计算；同时给行自助与按交易日聚类两种 CI，'
                'significant 以按交易日聚类 CI 为准；flip = 方向与 R1 主对比相反')


def run_r3(Xs, X_raw, state, feats, feats_nd, r1_by, industry, date_id, amp, n_boot, set_tags):
    """R3 四类交叉表。feats = R2 Top10 ∪ 蓝图交叉表特征集（四类全做）；
    feats_nd = 新维度专属特征集（只做市值分层与市场环境分层）。
    返回 (R3 dict, 市值层 int8 数组(-1=缺失), 市场环境类 int8 数组)。"""
    is_up = state == UP
    is_down = state == DOWN
    n = len(state)

    # 分层变量（市值层 / 市场环境 / 行业 Top10）一律由缩尾前的底表值确定
    mv = X_raw[:, FEAT_IDX['mv_pct_x']]
    mv_ok = np.isfinite(mv)
    mv_edges = np.percentile(mv[mv_ok], list(MV_CUTS))
    tiers = np.full(n, -1, np.int8)
    tiers[mv_ok] = np.digitize(mv[mv_ok], mv_edges)
    flag_sum = (X_raw[:, FEAT_IDX['mkt_bull']] + X_raw[:, FEAT_IDX['mkt_bear']]
                + X_raw[:, FEAT_IDX['mkt_range']])
    if not np.all(np.isfinite(flag_sum)) or not np.all(flag_sum == 1.0):
        fail_integrity('市场环境三个标记之和不为 1 的行：%d' % int((flag_sum != 1.0).sum()))
    env_cls = np.full(n, -1, np.int8)
    for k, f in enumerate(('mkt_bull', 'mkt_bear', 'mkt_range')):
        env_cls[X_raw[:, FEAT_IDX[f]] == 1.0] = k
    nonempty = industry != ''
    names, cnt = np.unique(industry[nonempty], return_counts=True)
    order = np.argsort(-cnt, kind='stable')
    ind_top = [str(x) for x in names[order][:TOP_N]]
    ind_id = np.full(n, -1, np.int8)
    for k, nm in enumerate(ind_top):
        ind_id[industry == nm] = k

    def stratum(name, mask, ct_code, k, fs):
        st = {'name': name, 'n_up': int((mask & is_up).sum()), 'n_down': int((mask & is_down).sum()),
              'n_range': int((mask & ~is_up & ~is_down).sum()), 'cells': {}}
        for f in fs:
            v = Xs[:, FEAT_IDX[f]]
            ok = np.isfinite(v)
            m_up, m_dn = mask & is_up & ok, mask & is_down & ok
            cell = two_group(v[m_up], v[m_dn], np.random.default_rng([SEED, FEAT_IDX[f], ct_code, k]),
                             n_boot, MIN_STRAT_N, f in BINARY,
                             cl=(date_id[m_up], date_id[m_dn]),
                             rng_cl=np.random.default_rng([SEED, FEAT_IDX[f], ct_code, 100 + k]))
            tag_flip(cell, r1_by[f]['d'])
            st['cells'][f] = cell
        return st

    t0 = time.time()
    st1 = [stratum(TIER_NAMES[k], tiers == k, 10, k, feats) for k in range(len(TIER_NAMES))]
    st2 = [stratum(ENV_NAMES[k], env_cls == k, 11, k, feats) for k in range(len(ENV_NAMES))]
    st3 = [stratum(nm, ind_id == k, 12, k, feats) for k, nm in enumerate(ind_top)]
    log('R3 并集特征集：市值/环境/行业 分层完成（%.0fs）' % (time.time() - t0))

    up_fin = is_up & np.isfinite(amp)
    a = amp[up_fin]
    thr = float(np.percentile(a, BIG_UP_PCT))
    big = up_fin & (amp >= thr)
    rest = up_fin & (amp < thr)
    cells4 = {}
    for f in feats:
        j = FEAT_IDX[f]
        isb = f in BINARY
        v = Xs[:, j]
        ok = np.isfinite(v)
        m_big, m_rest = big & ok, rest & ok
        cell = two_group(v[m_big], v[m_rest], np.random.default_rng([SEED, j, 14, 0]),
                         n_boot, MIN_STRAT_N, isb, cl=(date_id[m_big], date_id[m_rest]),
                         rng_cl=np.random.default_rng([SEED, j, 14, 100]))
        overall = r1_by[f]['d']
        same_dir = None
        if cell['status'] == 'ok' and overall is not None and overall != 0.0:
            same_dir = bool(np.sign(cell['d']) == np.sign(overall))
        cells4[f] = {
            'feature': f, 'cn': FEAT_CN[f], 'group': GROUP_OF[f], 'is_binary': isb,
            'n_big': cell['n_up'], 'n_rest': cell['n_down'],
            'mean_big': cell['mean_up'], 'mean_rest': cell['mean_down'],
            'p_big': cell['p_up'] if isb else None, 'p_rest': cell['p_down'] if isb else None,
            'pp': cell['pp'], 'd': cell['d'],
            'ci_row_lo': cell['ci_row_lo'], 'ci_row_hi': cell['ci_row_hi'],
            'ci_date_lo': cell['ci_date_lo'], 'ci_date_hi': cell['ci_date_hi'],
            'pp_ci_row_lo': cell['pp_ci_row_lo'], 'pp_ci_row_hi': cell['pp_ci_row_hi'],
            'pp_ci_date_lo': cell['pp_ci_date_lo'], 'pp_ci_date_hi': cell['pp_ci_date_hi'],
            'significant': bool(cell['significant_cluster']), 'significant_row': bool(cell['significant_row']),
            'n_boot_valid': cell['n_boot_valid'], 'n_boot_valid_date': cell['n_boot_valid_date'],
            'status': cell['status'], 'reason': cell['reason'],
            'same_direction_as_r1': same_dir,
        }
    log('R3 并集特征集：段幅度弹性完成')

    mv_extra = {'cut_points_pct': list(MV_CUTS), 'edges_mv_pct_x': [float(x) for x in mv_edges],
                'base_n_nonnull_mv': int(mv_ok.sum()), 'n_rows_mv_missing': int((~mv_ok).sum())}
    r3 = {
        'feature_sets': set_tags,
        'cell_rule': R3_CELL_RULE % MIN_STRAT_N,
        'min_n_per_group': MIN_STRAT_N,
        'CT1_market_cap': make_section(
            '市值分层（流通市值分位 20/40/60/80 四个切点 → 5 层；规范文字写「四档」，按分位执行为 5 层）',
            st1, feats, mv_extra),
        'CT2_market_env': make_section('市场环境分层（牛 / 熊 / 震荡）', st2, feats),
        'CT3_industry': make_section('行业分层（样本量 Top10 申万一级行业）', st3, feats,
                                     {'top10_industries': ind_top, 'n_rows_industry_empty': int((~nonempty).sum())}),
        'CT4_elasticity': {
            'title': '段幅度弹性（上涨段中幅度前 20% 的大涨段 vs 其余上涨段）',
            'amp_rule': ('幅度 = seg_end 当日收盘 / seg_start 前最后一个有效交易日收盘 − 1（qfq 库，'
                         '有效行 close>0 AND volume>0）；大涨段 = 上涨段中幅度 >= %d 分位，其余上涨段为对照'
                         % BIG_UP_PCT),
            'n_up': int(is_up.sum()), 'n_up_with_amp': int(up_fin.sum()),
            'n_up_without_amp': int(is_up.sum() - up_fin.sum()),
            'amp_threshold': thr, 'n_big': int(big.sum()), 'n_rest': int(rest.sum()),
            'amp_distribution': {'p%d' % p: float(np.percentile(a, p)) for p in (10, 50, 80, 90, 100)},
            'cells': cells4,
        },
    }
    cons = {}
    for f in feats:
        c = {}
        n_comp = n_flip = n_flip_sig = 0
        for key, nm in (('CT1_market_cap', 'ct1'), ('CT2_market_env', 'ct2'), ('CT3_industry', 'ct3')):
            cc = r3[key]['consistency'][f]
            c[nm] = cc
            n_comp += cc['n_computed']
            n_flip += cc['n_flip']
            n_flip_sig += cc['n_flip_significant']
        c['ct1_ct3'] = {'n_strata': len(st1) + len(st2) + len(st3), 'n_computed': n_comp, 'n_flip': n_flip,
                        'n_flip_significant': n_flip_sig, 'consistent': bool(n_comp > 0 and n_flip == 0)}
        c['ct4_same_direction_as_r1'] = cells4[f]['same_direction_as_r1']
        cons[f] = c
    r3['direction_consistency'] = cons

    # 新维度专属交叉表（G2~G6 各组前 3）：只做市值分层与市场环境分层
    nd1 = [stratum(TIER_NAMES[k], tiers == k, 10, k, feats_nd) for k in range(len(TIER_NAMES))]
    nd2 = [stratum(ENV_NAMES[k], env_cls == k, 11, k, feats_nd) for k in range(len(ENV_NAMES))]
    r3['ND_market_cap'] = make_section('新维度专属：市值分层（5 层）', nd1, feats_nd, mv_extra)
    r3['ND_market_env'] = make_section('新维度专属：市场环境分层（牛 / 熊 / 震荡）', nd2, feats_nd)
    log('R3 新维度专属交叉表完成（%.0fs）' % (time.time() - t0))
    return r3, tiers, env_cls


# ───────────────────────── R4 反例归因 ─────────────────────────
def boot_shares(label_cols, rng, n_boot, min_cat=None):
    """行自助下各分类列「每类占比」的 CI。label_cols = {名称: int 数组（-1=缺失，不入分母）}；
    min_cat = {名称: 至少按几个类别计}（防某类别在样本内计数为 0 时下标越界）。
    返回 {名称: [(下界, 上界), ...]}（下标 = 类别编号）。"""
    out = {}
    if not label_cols:
        return out
    n = len(next(iter(label_cols.values())))
    if n == 0:
        return {k: [] for k in label_cols}
    min_cat = min_cat or {}
    n_cat = {k: max(int(v.max()) + 1, min_cat.get(k, 0)) for k, v in label_cols.items()}
    acc = {k: np.full((n_boot, n_cat[k]), np.nan) for k in label_cols}
    for s in range(0, n_boot, BOOT_CHUNK):
        b = min(BOOT_CHUNK, n_boot - s)
        idx = rng.integers(0, n, size=(b, n))
        for k, v in label_cols.items():
            lab = v[idx]
            den = (lab >= 0).sum(axis=1).astype(np.float64)
            with np.errstate(invalid='ignore', divide='ignore'):
                for kk in range(n_cat[k]):
                    acc[k][s:s + b, kk] = (lab == kk).sum(axis=1) / den
    for k in label_cols:
        res = []
        for kk in range(n_cat[k]):
            lo, hi, _ = ci_summary(acc[k][:, kk])
            res.append((lo, hi))
        out[k] = res
    return out


def boot_shares_cluster(label_cols, cid, rng, n_boot, min_cat=None):
    """按聚类重采样下各类占比的 CI（与 boot_shares 同形；cid = 每行的聚类编号，同一交易日的行整组重采样）。
    做法与 boot_cluster 相同：先按簇聚合每类计数，再对簇做多项式重采样。"""
    n = len(cid)
    if n == 0:
        return {k: [] for k in label_cols}
    n_cl = int(cid.max()) + 1
    p = np.full(n_cl, 1.0 / n_cl)
    min_cat = min_cat or {}
    n_cat = {k: max(int(v.max()) + 1, min_cat.get(k, 0)) for k, v in label_cols.items()}
    valid = {k: np.bincount(cid, weights=(v >= 0).astype(np.float64), minlength=n_cl) for k, v in label_cols.items()}
    num = {k: [np.bincount(cid, weights=(v == kk).astype(np.float64), minlength=n_cl) for kk in range(n_cat[k])]
           for k, v in label_cols.items()}
    acc = {k: np.full((n_boot, n_cat[k]), np.nan) for k in label_cols}
    for s in range(0, n_boot, CLUSTER_CHUNK):
        b = min(CLUSTER_CHUNK, n_boot - s)
        w = rng.multinomial(n_cl, p, size=b).astype(np.float64)
        for k in label_cols:
            den = w @ valid[k]
            with np.errstate(invalid='ignore', divide='ignore'):
                for kk in range(n_cat[k]):
                    acc[k][s:s + b, kk] = (w @ num[k][kk]) / den
    out = {}
    for k in label_cols:
        res = []
        for kk in range(n_cat[k]):
            lo, hi, _ = ci_summary(acc[k][:, kk])
            res.append((lo, hi))
        out[k] = res
    return out


def profile_group(mask, tiers, env_cls, industry, date_id, n_boot, seed_code):
    """某一组快照的构成：市场环境分布、市值层分布、行业 Top5（+其他）。
    占比同时给行自助 CI 与按交易日聚类 CI。"""
    idx = np.flatnonzero(mask)
    n = len(idx)
    ind = industry[idx]
    nonempty = ind != ''
    names, cnt = np.unique(ind[nonempty], return_counts=True)
    order = np.argsort(-cnt, kind='stable')
    top = [str(x) for x in names[order][:5]]
    ind_lab = np.full(n, -1, np.int64)
    for k, nm in enumerate(top):
        ind_lab[ind == nm] = k
    ind_lab[nonempty & (ind_lab < 0)] = len(top)
    cols = {'market_env': env_cls[idx].astype(np.int64),
            'market_cap_tier': tiers[idx].astype(np.int64),
            'industry': ind_lab}
    row_ci = boot_shares(cols, np.random.default_rng([SEED, seed_code, 0]), n_boot)
    cl_ci = boot_shares_cluster(cols, date_id[idx], np.random.default_rng([SEED, seed_code, 1]), n_boot)

    def table(col, label_names):
        v = cols[col]
        den = int((v >= 0).sum())
        rows = []
        for k, nm in enumerate(label_names):
            c = int((v == k).sum())
            rows.append({'name': nm, 'n': c, 'share': (float(c) / den) if den else None,
                         'ci_row_lo': row_ci[col][k][0], 'ci_row_hi': row_ci[col][k][1],
                         'ci_date_lo': cl_ci[col][k][0], 'ci_date_hi': cl_ci[col][k][1]})
        return {'n_total': n, 'n_denominator': den, 'n_missing': n - den, 'rows': rows}

    return {'n': n, 'market_env': table('market_env', list(ENV_NAMES)),
            'market_cap_tier': table('market_cap_tier', list(TIER_NAMES)),
            'industry_top5': dict(table('industry', top + ['其他']), top5=top)}


def run_r4(Xs, state, snap, tiers, env_cls, industry, date_id, n_boot):
    """R4 反例归因。
    「典型上涨启动前长相」= 三条同时满足：pos60 < 样本中位数、turn_pctl60 < 样本中位数、ma_align_dn = 1
    （两条中位数在三个定义特征均非空的快照内计算）。
    真信号 = 满足长相且所属段为上涨；假信号 = 满足长相但所属段为下跌或震荡。"""
    pos = Xs[:, FEAT_IDX['pos60']]
    turn = Xs[:, FEAT_IDX['turn_pctl60']]
    ma = Xs[:, FEAT_IDX['ma_align_dn']]
    elig = np.isfinite(pos) & np.isfinite(turn) & np.isfinite(ma)
    med_pos = float(np.median(pos[elig]))
    med_turn = float(np.median(turn[elig]))
    c_pos = elig & (pos < med_pos)
    c_turn = elig & (turn < med_turn)
    c_ma = elig & (ma == 1.0)
    look = c_pos & c_turn & c_ma
    is_up = state == UP
    is_down = state == DOWN
    true_sig = look & is_up
    false_sig = look & ~is_up
    n_true = int(true_sig.sum())
    n_false = int(false_sig.sum())
    n_elig = int(elig.sum())

    def up_rate(mask, code):
        idx = np.flatnonzero(mask)
        lab = is_up[idx].astype(np.int64)
        n = len(idx)
        out = {'n': n, 'n_up': int(lab.sum()), 'up_rate': float(lab.mean()) if n else None,
               'ci_row_lo': None, 'ci_row_hi': None, 'ci_date_lo': None, 'ci_date_hi': None}
        if n == 0:
            return out
        cols = {'up': lab}
        r = boot_shares(cols, np.random.default_rng([SEED, 41, code, 0]), n_boot, {'up': 2})['up'][1]
        c = boot_shares_cluster(cols, date_id[idx], np.random.default_rng([SEED, 41, code, 1]), n_boot,
                                {'up': 2})['up'][1]
        out.update(ci_row_lo=r[0], ci_row_hi=r[1], ci_date_lo=c[0], ci_date_hi=c[1])
        return out

    t0 = time.time()
    disc = []
    for j, name in enumerate(FEATS):
        if name in R4_DEFINERS:
            continue
        isb = name in BINARY
        v = Xs[:, j]
        ok = np.isfinite(v)
        m_f, m_t = false_sig & ok, true_sig & ok
        cell = two_group(v[m_f], v[m_t], np.random.default_rng([SEED, j, 40, 0]), n_boot, MIN_STRAT_N, isb,
                         cl=(date_id[m_f], date_id[m_t]), rng_cl=np.random.default_rng([SEED, j, 40, 1]))
        disc.append({
            'feature': name, 'cn': FEAT_CN[name], 'group': GROUP_OF[name],
            'group_cn': GROUP_CN[GROUP_OF[name]], 'is_binary': isb,
            'n_false': cell['n_up'], 'n_true': cell['n_down'],
            'mean_false': cell['mean_up'], 'mean_true': cell['mean_down'],
            'p_false': cell['p_up'] if isb else None, 'p_true': cell['p_down'] if isb else None,
            'pp': cell['pp'], 'd': cell['d'],
            'ci_row_lo': cell['ci_row_lo'], 'ci_row_hi': cell['ci_row_hi'],
            'ci_date_lo': cell['ci_date_lo'], 'ci_date_hi': cell['ci_date_hi'],
            'pp_ci_row_lo': cell['pp_ci_row_lo'], 'pp_ci_row_hi': cell['pp_ci_row_hi'],
            'pp_ci_date_lo': cell['pp_ci_date_lo'], 'pp_ci_date_hi': cell['pp_ci_date_hi'],
            'significant': bool(cell['significant_cluster']), 'significant_row': bool(cell['significant_row']),
            'status': cell['status'], 'reason': cell['reason'],
        })
    disc.sort(key=lambda r: (-(abs(r['d']) if r['d'] is not None else -1.0), r['feature']))
    for i, r in enumerate(disc, 1):
        r['rank'] = i
    hit = up_rate(look, 4)
    base = up_rate(elig, 6)
    cond = {
        'pos60_below_median': up_rate(c_pos, 1),
        'turn_pctl60_below_median': up_rate(c_turn, 2),
        'ma_align_dn_eq_1': up_rate(c_ma, 3),
        'all_three_look': hit,
        'not_look': up_rate(elig & ~look, 5),
        'all_eligible': base,
    }
    out = {
        'definition': {
            'look': '三条同时满足：pos60 < 样本中位数、turn_pctl60 < 样本中位数、ma_align_dn = 1',
            'true_signal': '满足长相且所属段为上涨',
            'false_signal': '满足长相但所属段为下跌或震荡',
            'median_base': '两条中位数在「三个定义特征均非空」的全部快照上计算',
            'caveat': '这是条件共现描述，不是预测准确率',
        },
        'medians': {'pos60': med_pos, 'turn_pctl60': med_turn},
        'n_eligible': n_elig,
        'date_range_eligible': [fmt8(snap[elig].min()), fmt8(snap[elig].max())],
        'n_excluded_missing_definer': int(len(state) - n_elig),
        'n_look': n_true + n_false,
        'n_true_signal': n_true,
        'n_false_signal': n_false,
        'n_false_down': int((look & is_down).sum()),
        'n_false_range': int((look & ~is_up & ~is_down).sum()),
        'hit_rate': hit['up_rate'],
        'hit_rate_ci_row': [hit['ci_row_lo'], hit['ci_row_hi']],
        'hit_rate_ci_date': [hit['ci_date_lo'], hit['ci_date_hi']],
        'base_up_rate': base['up_rate'],
        'base_up_rate_ci_row': [base['ci_row_lo'], base['ci_row_hi']],
        'base_up_rate_ci_date': [base['ci_date_lo'], base['ci_date_hi']],
        'up_rate_by_condition': cond,
        'discriminator_rule': ('假信号组 vs 真信号组，在其余全部特征（除三条定义特征）上的 d = (m_假 − m_真)/σ_pooled，'
                               '按 |d| 降序；每组非空样本各 >= %d 才计算；CI 同给行自助与按交易日聚类，'
                               'significant 以按交易日聚类为准' % MIN_STRAT_N),
        'discriminators_top15': disc[:15],
        'discriminators_all': disc,
        'false_signal_profile': profile_group(false_sig, tiers, env_cls, industry, date_id, n_boot, 43),
        'true_signal_profile': profile_group(true_sig, tiers, env_cls, industry, date_id, n_boot, 42),
    }
    log('R4 完成：长相样本 %d（真信号 %d / 假信号 %d），上涨命中率 %.4f（%.0fs）'
        % (out['n_look'], n_true, n_false, out['hit_rate'], time.time() - t0))
    return out


# ───────────────────────── 自检 ─────────────────────────
def _pd_d(a, b):
    """pandas 路径的 Cohen's d（两组 Series）。"""
    n1, n2 = len(a), len(b)
    pooled = math.sqrt(((n1 - 1) * float(a.var(ddof=1)) + (n2 - 1) * float(b.var(ddof=1))) / (n1 + n2 - 2))
    return (float(a.mean()) - float(b.mean())) / pooled if pooled > 0 else np.nan


def _pd_suff(dts, vals, all_dates):
    """pandas groupby 路径的每簇充分统计量 (n, Σx, Σx²)，对齐全部交易日（缺的簇补 0）。"""
    g = pd.DataFrame({'d': dts, 'v': vals}).groupby('d')['v'].agg(['size', 'sum']).reindex(all_dates, fill_value=0)
    q = pd.DataFrame({'d': dts, 'v': vals * vals}).groupby('d')['v'].sum().reindex(all_dates, fill_value=0.0)
    return g['size'].to_numpy(dtype=np.float64), g['sum'].to_numpy(dtype=np.float64), q.to_numpy(dtype=np.float64)


def _pandas_cluster_ci(d_up, up, d_dn, dn, present, j, n_boot):
    """按交易日聚类 CI 的独立复算：groupby 聚合 + 逐次循环（不走 boot_cluster / d_from_suff）。
    present = 该特征上涨∪下跌非空样本中实际出现的交易日（升序）。"""
    n1v, s1v, q1v = _pd_suff(d_up, up.to_numpy(), present)
    n2v, s2v, q2v = _pd_suff(d_dn, dn.to_numpy(), present)
    n_cl = len(present)
    p = np.full(n_cl, 1.0 / n_cl)
    rng = np.random.default_rng([SEED, j, 1])
    rep = np.empty(n_boot)
    k = 0
    for s in range(0, n_boot, CLUSTER_CHUNK):
        w = rng.multinomial(n_cl, p, size=min(CLUSTER_CHUNK, n_boot - s)).astype(np.float64)
        for row in w:
            a_n, a_s, a_q = float(row @ n1v), float(row @ s1v), float(row @ q1v)
            b_n, b_s, b_q = float(row @ n2v), float(row @ s2v), float(row @ q2v)
            m1, m2 = a_s / a_n, b_s / b_n
            v1, v2 = (a_q - a_s * m1) / (a_n - 1), (b_q - b_s * m2) / (b_n - 1)
            pooled = math.sqrt(max(((a_n - 1) * v1 + (b_n - 1) * v2) / (a_n + b_n - 2), 0.0))
            rep[k] = (m1 - m2) / pooled if pooled > 0 else np.nan
            k += 1
    ok = np.isfinite(rep)
    lo, hi = np.percentile(rep[ok], [CI_LO, CI_HI])
    return float(lo), float(hi), int(ok.sum())


def self_check_pandas(ranked, n_boot):
    """用 pandas 独立路径复算 2 个特征（R1 中 |d| 最大的数值特征 + |d| 最大的二值特征）：
      ① 点估计 d（含合法性过滤与缩尾边界的独立重算）；② 同随机流的行自助 CI（pandas .iloc 重采样）；
      ③ 独立随机流的行自助 CI（pandas .sample，容差 = 重采样分布自身的蒙特卡洛误差量级）；
      ④ 按交易日聚类 CI（pandas groupby 聚合 + 逐次循环）。
    返回 (自检结果 dict, 是否全部一致)。"""
    num = [r for r in ranked if not r['is_binary'] and r['d'] is not None]
    binr = [r for r in ranked if r['is_binary'] and r['d'] is not None]
    picks = [num[0], binr[0]]
    cols = ['state', 'snap_date'] + [r['feature'] for r in picks]
    df = pd.read_parquet(SNAP_PARQUET, columns=cols)
    items = []
    for r in picks:
        f = r['feature']
        j = FEAT_IDX[f]
        isb = r['is_binary']
        s = df[f].astype('float64')
        thr = LEGALITY_THR.get(f)
        if thr is not None:
            s = s.mask(s.abs() > thr)
        up = s[df['state'] == UP].dropna().reset_index(drop=True)
        dn = s[df['state'] == DOWN].dropna().reset_index(drop=True)
        d_up = df.loc[(df['state'] == UP) & s.notna(), 'snap_date'].reset_index(drop=True).to_numpy().astype(np.int64)
        d_dn = df.loc[(df['state'] == DOWN) & s.notna(), 'snap_date'].reset_index(drop=True).to_numpy().astype(np.int64)
        item = {'feature': f, 'is_binary': isb}
        checks = {}
        if not isb:
            pool = pd.concat([up, dn], ignore_index=True)
            lo = float(pool.quantile(WINSOR_LO / 100.0))
            hi = float(pool.quantile(WINSOR_HI / 100.0))
            up = up.clip(lo, hi)
            dn = dn.clip(lo, hi)
            diff = max(abs(lo - r['winsor_lo']), abs(hi - r['winsor_hi']))
            item['winsor_bounds'] = {'pandas': [lo, hi], 'script': [r['winsor_lo'], r['winsor_hi']], 'abs_diff': diff}
            checks['winsor_bounds'] = diff <= 1e-9
        n1, n2 = len(up), len(dn)
        item['n'] = {'pandas': [n1, n2], 'script': [r['n_up'], r['n_down']]}
        checks['n'] = (n1 == r['n_up'] and n2 == r['n_down'])
        d_pd = _pd_d(up, dn)
        item['d'] = {'pandas': d_pd, 'script': r['d'], 'abs_diff': abs(d_pd - r['d'])}
        checks['d'] = abs(d_pd - r['d']) <= 1e-10
        # ② 同随机流的行自助
        rng = np.random.default_rng([SEED, j, 0])
        rep_ex = np.empty(n_boot)
        for s0 in range(0, n_boot, BOOT_CHUNK):
            b = min(BOOT_CHUNK, n_boot - s0)
            i1 = rng.integers(0, n1, size=(b, n1))
            i2 = rng.integers(0, n2, size=(b, n2))
            for k in range(b):
                rep_ex[s0 + k] = _pd_d(up.iloc[i1[k]], dn.iloc[i2[k]])
        lo_e, hi_e = np.percentile(rep_ex, [CI_LO, CI_HI])
        diff = max(abs(lo_e - r['ci_row_lo']), abs(hi_e - r['ci_row_hi']))
        item['ci_row_same_stream'] = {'pandas': [float(lo_e), float(hi_e)],
                                      'script': [r['ci_row_lo'], r['ci_row_hi']], 'abs_diff': diff}
        checks['ci_row_same_stream'] = diff <= 1e-8
        # ③ 独立随机流的行自助
        rng2 = np.random.default_rng([SEED, 900001, j])
        rep_in = np.empty(n_boot)
        for k in range(n_boot):
            rep_in[k] = _pd_d(up.sample(n=n1, replace=True, random_state=rng2),
                              dn.sample(n=n2, replace=True, random_state=rng2))
        lo_i, hi_i = np.percentile(rep_in, [CI_LO, CI_HI])
        tol = max(1e-4, 0.25 * float(r['ci_row_hi'] - r['ci_row_lo']))
        ok3 = bool(abs(lo_i - r['ci_row_lo']) <= tol and abs(hi_i - r['ci_row_hi']) <= tol)
        item['ci_row_independent_stream'] = {'pandas': [float(lo_i), float(hi_i)],
                                             'script': [r['ci_row_lo'], r['ci_row_hi']],
                                             'tolerance': tol, 'within_tolerance': ok3}
        checks['ci_row_independent_stream'] = ok3
        # ④ 按交易日聚类（簇的总体 = 该特征上涨∪下跌非空样本中实际出现的交易日）
        present = np.unique(np.concatenate([d_up, d_dn]))
        lo_c, hi_c, k_c = _pandas_cluster_ci(d_up, up, d_dn, dn, present, j, n_boot)
        diff = max(abs(lo_c - r['ci_date_lo']), abs(hi_c - r['ci_date_hi']))
        item['ci_date_cluster'] = {'pandas': [lo_c, hi_c], 'script': [r['ci_date_lo'], r['ci_date_hi']],
                                   'abs_diff': diff, 'n_boot_valid': {'pandas': k_c, 'script': r['n_boot_valid_date']}}
        checks['ci_date_cluster'] = diff <= 1e-8
        item['checks'] = checks
        item['all_match'] = bool(all(checks.values()))
        items.append(item)
    out = {
        'sample_rule': 'R1 中 |d| 最大的数值特征 + |d| 最大的二值特征（规则选取，非人工挑选）',
        'tolerances': {'d': 1e-10, 'winsor_bounds': 1e-9, 'ci_same_stream': 1e-8, 'ci_date_cluster': 1e-8,
                       'ci_independent_stream': 'max(1e-4, 0.25×主 CI 半宽)：不同随机流之间 CI 端点只应在蒙特卡洛误差内相差'},
        'features': [it['feature'] for it in items],
        'n_checks': sum(len(it['checks']) for it in items),
        'n_match': sum(1 for it in items for v in it['checks'].values() if v),
        'all_match': all(it['all_match'] for it in items),
        'items': items,
    }
    return out, out['all_match']


def self_check_ct4(inp, c_pre, c_end, amp):
    """CT4 抽样复算：三只样本股各取一个上涨段，用带 CAST(date AS INTEGER) 的独立 SQL 点查重算段幅度，
    与批量路径（逐股查询 + searchsorted）的结果逐值比对。"""
    con = ro(QFA_DB)
    out = []
    try:
        for cd in CT4_SAMPLE_CODES:
            rows = np.flatnonzero(inp['code'] == cd)
            if len(rows) == 0:
                out.append({'code': cd, 'name': None, 'match': False, 'note': '底表无该股快照'})
                continue
            up_rows = rows[inp['state'][rows] == UP]
            pick = int(up_rows[0]) if len(up_rows) else int(rows[0])
            ss, se = int(inp['seg_start'][pick]), int(inp['seg_end'][pick])
            pre = con.execute('SELECT CAST(date AS INTEGER), close FROM stock_daily_meta_qfq '
                              'WHERE code=? AND CAST(date AS INTEGER)<? AND close>0 AND volume>0 '
                              'ORDER BY CAST(date AS INTEGER) DESC LIMIT 1', (cd, ss)).fetchone()
            end = con.execute('SELECT CAST(date AS INTEGER), close FROM stock_daily_meta_qfq '
                              'WHERE code=? AND CAST(date AS INTEGER)=? AND close>0 AND volume>0',
                              (cd, se)).fetchone()
            item = {'code': cd, 'name': str(inp['name'][pick]), 'state': str(inp['state'][pick]),
                    'seg_start': ss, 'seg_end': se}
            if pre is None or end is None:
                item.update(match=False, note='SQL 点查未取到收盘价')
            else:
                a = float(end[1]) / float(pre[1]) - 1.0
                item.update(pre_date=int(pre[0]), c_pre_sql=float(pre[1]), end_date=int(end[0]),
                            c_end_sql=float(end[1]), amp_sql=a,
                            c_pre_bulk=float(c_pre[pick]), c_end_bulk=float(c_end[pick]),
                            amp_bulk=float(amp[pick]),
                            match=bool(abs(float(pre[1]) - float(c_pre[pick])) <= 1e-9
                                       and abs(float(end[1]) - float(c_end[pick])) <= 1e-9
                                       and abs(a - float(amp[pick])) <= 1e-12))
            out.append(item)
    finally:
        con.close()
    return {'sample_rule': '样本股代码 %s；每只取段起始日最早的一个上涨段' % '、'.join(CT4_SAMPLE_CODES),
            'n_checks': len(out), 'n_match': sum(1 for x in out if x['match']),
            'all_match': all(x['match'] for x in out), 'items': out}


# ───────────────────────── 输出原语 ─────────────────────────
def py(o):
    """numpy / NaN → 可直接 json.dump(allow_nan=False) 的纯 Python 对象（NaN/Inf 一律转 None）。"""
    if isinstance(o, dict):
        return {str(k): py(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [py(v) for v in o]
    if isinstance(o, np.ndarray):
        return [py(v) for v in o.tolist()]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return f if math.isfinite(f) else None
    return o


def write_text(path, text):
    """先写临时文件再原子替换；固定 UTF-8 + LF，保证双跑逐字节可比。"""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    os.replace(tmp, path)


def f_d(x, nd=3):
    return '—' if x is None else ('%+.*f' % (nd, x))


def f_num(x, sig=4):
    return '—' if x is None else ('%.' + str(sig) + 'g') % x


def f_int(n):
    return '{:,}'.format(int(n))


def f_pct(x, nd=1):
    return '—' if x is None else (('%.' + str(nd) + 'f') % (100.0 * x)) + '%'


def f_ci(lo, hi, nd=3):
    if lo is None or hi is None:
        return '—'
    return '[%+.*f, %+.*f]' % (nd, lo, nd, hi)


def f_ci_pct(lo, hi, nd=1):
    if lo is None or hi is None:
        return '—'
    return '[%.1f%%, %.1f%%]' % (100.0 * lo, 100.0 * hi)


def md_table(header, rows):
    out = ['| ' + ' | '.join(str(c) for c in header) + ' |',
           '|' + '|'.join(['---'] * len(header)) + '|']
    for r in rows:
        out.append('| ' + ' | '.join('—' if c is None else str(c) for c in r) + ' |')
    return '\n'.join(out)


def assert_no_hedge(text):
    """摘要禁用词守卫：出现「大概率」「可能」即判失败（主代理要求全文不出现）。"""
    hits = [(w, text.count(w)) for w in HEDGE_WORDS if w in text]
    if hits:
        raise RuntimeError('摘要出现禁用词：%s' % hits)


def assert_tables_well_formed(text):
    """表格守卫：每张 markdown 表的各行竖线数须与表头一致（单元格内出现竖线会错列）；且不得残留 %% 转义。"""
    import re
    lines = text.split('\n')
    bad = []
    i = 0
    while i < len(lines):
        if lines[i].startswith('|') and i + 1 < len(lines) and re.match(r'^\|(---\|)+$', lines[i + 1]):
            n_col = lines[i].count('|')
            j = i + 2
            while j < len(lines) and lines[j].startswith('|'):
                if lines[j].count('|') != n_col:
                    bad.append('第 %d 行：竖线 %d 个，表头 %d 个：%s'
                               % (j + 1, lines[j].count('|'), n_col, lines[j][:60]))
                j += 1
            i = j
        else:
            i += 1
    if bad:
        raise RuntimeError('摘要表格错列 %d 行：%s' % (len(bad), bad[:5]))
    if '%%' in text:
        raise RuntimeError('摘要残留未解析的 %% 转义')


# ───────────────────────── MD：标题与口径 ─────────────────────────
def md_head(res):
    m = res['meta']
    sm = m['sample']
    fs = res['R3']['feature_sets']
    L = ['# 画像归因 v4 统计摘要（2026-11-25）', '']
    A = L.append
    A('> **性质**：描述性归因统计，对应预注册蓝图指纹 %s。只回答一个问题：上涨段启动前的长相，与下跌段启动前有什么不同。'
      % m['fingerprint'])
    A('> 段标签由事后锯齿划分得到，全文都是共现描述，不是预测准确率；不产生选股规则，不输出仓位、目标价、止损，零交易权。')
    A('> 全量数值见 `reports/%s`；脚本 `%s`；生成时间 %s。' % (OUT_JSON_NAME, SCRIPT_REL, m['generated_at']))
    A('')
    A('## 0. 口径与阅读说明')
    A('')
    A('**样本**：%s 个「段启动前快照」，每行对应一个状态段，取该段启动日之前第 20 个该股有效交易日；快照日 %s ~ %s；涉及 %s 只股票。'
      % (f_int(sm['rows']), sm['date_min'], sm['date_max'], f_int(sm['n_stocks'])))
    A('')
    A(md_table(['状态段', '快照行数', '占比', '其中暂定段（尚未得到反向确认）'],
               [[STATE_CN[s] + '段启动前', f_int(sm['n_by_state'][s]), f_pct(sm['n_by_state'][s] / sm['rows']),
                 f_int(sm['n_unconfirmed'][s])] for s in STATES]))
    A('')
    A('- **时段覆盖**：快照日在 **2020 年以前**的行 %s（占 %s）；**2020 年起** %s（占 %s）。龙虎榜特征 2010 年起才有值，'
      '涨停与估值市值特征 2020 年起，业绩预告与解禁特征 2016 年起；这几类特征只覆盖后一段样本，它们的结论不代表全样本。'
      % (f_int(sm['n_pre2020']), f_pct(sm['share_pre2020']), f_int(sm['n_2020p']), f_pct(1.0 - sm['share_pre2020'])))
    A('- **对比**：主对比 = 上涨段启动前 vs 下跌段启动前；震荡段启动前的均值作第三参照（JSON 中的 mean_range）。')
    A('- **区分度 d** =（上涨前均值 − 下跌前均值）÷ 两组合并标准差；|d| 越大差异越大'
      '（经验标尺：|d|<0.2 弱，0.2~0.5 中等，≥0.5 强）；d 为负表示上涨启动前的值更低。'
      '0/1 特征另给 pp = 上涨前出现比例 − 下跌前出现比例（单位：百分点）。')
    A('- **95%% CI 与「显著」**：重采样 %d 次（随机种子 %d），取分布的 2.5%% / 97.5%% 分位。每行是一个段，但各段在时间上并不独立：'
      '同一天的成百上千个快照共享市场环境，同一只股票的多个段共享个股属性。因此每个统计量给三种 CI：'
      '①行自助（每一行独立重采样）；②按交易日聚类（同一天的行整组重采样）；③按个股聚类。'
      '「显著」的判定口径（主代理 2026-11-25 裁定）：市场情绪环境 5 个特征以 ② 为准；其余特征须 ① 与 ② 都不跨 0。'
      '① 与 ② 结论不一致的特征标记 ci_fragile=True。' % (m['n_boot'], SEED))
    A('- **离群值处理**：①基本面 7 列先做合法性过滤：roe_pit / droe_pit / lev_pit / pm_pit 剔除 |值|>5 的行，'
      'eps_yoy_pit 剔除 |值|>10 的行（视为上游量纲缺陷，置缺失）；ato_pit、bp_pit 未设阈值，不剔除。'
      '②非二值特征按「上涨∪下跌」合并样本的 1% / 99% 分位缩尾（只截断、不删行），自助重采样同样使用缩尾后的值；'
      '二值特征不缩尾。剔除行数与未缩尾对照见 5.3。')
    A('- **底表口径（统计直接使用底表值；三项换算已由主代理独立核实）**：lev_pit 已由权益乘数换算为资产负债率（1 − 1/lev）；'
      'eps_yoy_pit 的每股收益在上游实际是 E/P 收益率，底表已用 ref_close 还原为每股收益再算同比；'
      'roe_pit 在上游 2026 中报、三季报存在量纲混用，底表已按行内恒等式归一为小数。')
    A('- **规格文字与执行的出入（如实注明）**：①市值分层：规范文字写「四档」、切点为 20/40/60/80 分位，'
      '四个切点实得 5 层，按分位执行（与 v2 脚本先例相同）；②交叉表特征集：蓝图写「G2/G3/G5/G6 中前 8」、'
      '任务书写「R2 Top10」，两者重叠 %d 个，本报告在两者并集（%d 个特征）上做四类交叉表，'
      '并另列新维度专属交叉表；③任务书写「约 24 万行」，底表实际 %s 行，以实数为准。'
      % (fs['n_overlap_top10_blueprint'], len(fs['union']), f_int(sm['rows'])))
    A('')
    return L


# ───────────────────────── MD：① 架构与三阶段界定 ─────────────────────────
def md_s1(res):
    m = res['meta']
    rg = m['regime']
    sc = m['stage_compare']
    tau = float(rg['params']['TAU'])
    tt = float(rg['params']['T_TREND'])
    share = sc['new_classified_share_within_zig']
    agree = sc['agreement_rate_of_classified']
    days = sc['zig_days']
    L = ['## ① 画像系统整体架构与三阶段界定标准', '']
    A = L.append
    A('### 1.1 现役方案：锯齿波段划分（未更换）')
    A('')
    A('- **转折确认**：价格自局部低点反向上涨 ≥%d%% 才确认低点，自局部高点反向下跌 ≥%d%% 才确认高点'
      '（参数 TAU=%.2f，取自状态段库 meta）。' % (round(100 * tau), round(100 * tau), tau))
    A('- **三阶段界定**：相邻两个确认点之间为一个波段，幅度 ≥ +%d%% 记**上涨段**，≤ −%d%% 记**下跌段**，'
      '其余记**震荡段**（参数 T_TREND=%.2f）；相邻同类段合并；每只股票的首段与末段尚未得到反向确认，'
      '标 is_confirmed=0（暂定段，随未来数据修正）。' % (round(100 * tt), round(100 * tt), tt))
    A('- **数据来源与一致性**：状态段库 `%s`（%s 段 / %s 只，确认段内方向违例率 %s）；'
      '本轮底表 %s 行已逐行与该库比对，状态、结束日、确认标记零不一致。'
      % (REGIME_DB, f_int(rg['n_segments']), f_int(rg['n_codes']), rg['viol_rate'],
         f_int(rg['n_snapshot_rows_checked'])))
    A('- **归因快照**：每个段取启动日之前第 20 个该股有效交易日的截面，共 7 组 41 个特征'
      '（量价基线 / 龙虎榜 / 涨停与封单 / 估值与市值 / 基本面(时点可得) / 事件 / 市场情绪环境）；'
      '财务数据按「当时已公开」口径取用，龙虎榜、涨停、业绩预告只用快照日及以前的事件。'
      '状态段共 %s 个，历史不足 20 根 K 线跳过 %s 个。'
      % (f_int(m['sample']['n_total_segments']), f_int(m['sample']['n_skipped_short_history'])))
    A('')
    A('### 1.2 与「主人规范三阶段新标准」（20 日均线斜率）的对照')
    A('')
    A('数据来源：`reports/STAGE_COMPARE_V4_20261125.json`（%s 只股票，按股票·日统计）。' % f_int(sc['n_stocks']))
    A('')
    A(md_table(['项目', '上涨', '下跌', '震荡'],
               [['现役方案的交易日数（股票·日）'] + [f_int(days[s]) for s in STATES],
                ['新标准能给现役交易日贴标签的比例'] + [f_pct(share[s], 2) for s in STATES],
                ['已标注日与现役方案状态一致的比例'] + [f_pct(agree[s], 2) for s in STATES]]))
    A('')
    A('- 新标准只能给 **%s~%s** 的交易日贴标签（上涨 %s / 下跌 %s / 震荡 %s）。'
      % (f_pct(min(share.values()), 0), f_pct(max(share.values()), 0),
         f_pct(share[UP], 2), f_pct(share[DOWN], 2), f_pct(share[RANGE], 2)))
    A('- 已标注日与现役方案的上涨 / 下跌一致率只有 **%s~%s**（上涨 %s / 下跌 %s）；震荡的一致率为 %s。'
      % (f_pct(min(agree[UP], agree[DOWN]), 0), f_pct(max(agree[UP], agree[DOWN]), 0),
         f_pct(agree[UP], 2), f_pct(agree[DOWN], 2), f_pct(agree[RANGE], 2)))
    A('- 蓝图另记：2026-11-19 首版实测该族方法（60 日滚动回归斜率）段内违例率 38-52%，已弃用。')
    A('- **结论**：维持现役锯齿方案；新标准只作对照口径呈现，不替换、不参与本轮归因。')
    A('')
    return L


# ───────────────────────── MD：② 核心因子排名 ─────────────────────────
def _side(r, side):
    """表格里「上涨启动前 / 下跌启动前」一格：二值特征给出现比例，数值特征给均值。"""
    if r.get('is_binary'):
        return f_pct(r.get('p_' + side), 2)
    return f_num(r.get('mean_' + side))


def md_s2_tables(res):
    ranked = res['R1']['ranked']
    r2 = res['R2']
    sig = [r for r in ranked if r['significant']]
    a50 = sum(1 for r in ranked if r['abs_d'] is not None and r['abs_d'] >= 0.5)
    a20 = sum(1 for r in ranked if r['abs_d'] is not None and 0.2 <= r['abs_d'] < 0.5)
    a10 = sum(1 for r in ranked if r['abs_d'] is not None and 0.1 <= r['abs_d'] < 0.2)
    a00 = sum(1 for r in ranked if r['abs_d'] is not None and r['abs_d'] < 0.1)
    g1 = [r for r in ranked if r['group'] == 'G1']
    nd = [r for r in ranked if r['group'] in NEW_DIM_GROUPS]
    g7 = [r for r in ranked if r['group'] == 'G7']
    b1 = g1[0]
    b5 = nd[0]
    L = ['## ② 核心上涨驱动因子排名', '']
    A = L.append
    A('### 2.1 总览')
    A('')
    A('- %d 个可计算特征中判定显著的 **%d** 个；按 |d| 分档：≥0.5 共 %d 个，0.2~0.5 共 %d 个，0.1~0.2 共 %d 个，<0.1 共 %d 个。'
      % (len(ranked), len(sig), a50, a20, a10, a00))
    A('- **在本地可得的数据维度上，资金/估值/基本面/事件类特征对上涨阶段启动的区分度远小于量价位置类特征。** '
      '量价基线组 |d| 最大的是 `%s`（d=%s，按交易日聚类 CI %s）；龙虎榜 / 涨停 / 估值市值 / 基本面 / 事件五组共 %d 个可计算特征，'
      '|d| 最大的是 `%s`（d=%s，按交易日聚类 CI %s），绝对值是前者的 %s 倍；这五组中判定显著的有 %d 个（%s）。'
      % (b1['feature'], f_d(b1['d']), f_ci(b1['ci_date_lo'], b1['ci_date_hi']), len(nd),
         b5['feature'], f_d(b5['d']), f_ci(b5['ci_date_lo'], b5['ci_date_hi']),
         ('%.2f' % (b5['abs_d'] / b1['abs_d'])) if b1['abs_d'] else '—',
         sum(1 for r in nd if r['significant']),
         '、'.join('`%s`' % r['feature'] for r in nd if r['significant']) or '无'))
    A('- 市场情绪环境组 %d 个特征，在判定口径（按交易日聚类）下显著的 **%d** 个；行自助口径下显著的 %d 个。两口径的逐项对比见 2.5。'
      % (len(g7), sum(1 for r in g7 if r['significant']), sum(1 for r in g7 if r['significant_row'])))
    top7 = ranked[:7]
    A('- 全样本 |d| 最高的 %d 个特征：%s。'
      % (len(top7), '、'.join('`%s`（%s）' % (r['feature'], f_d(r['d'])) for r in top7)))
    if any(r['feature'].startswith('unlock') for r in r2['top10']):
        A('- **注意（前瞻信息）**：`unlock_30`、`unlock_pct_30` 用的是实际解禁日，而不是快照时点已公告的解禁日，'
          '属于事后才知道的信息。它们按排序规则进入 Top10，只能描述，不能当作事前可用的选股条件。')
    nd_sig = [r['feature'] for r in nd if r['significant']]
    if nd_sig:
        n_unc = sum(1 for f in nd_sig if f.startswith('unlock'))
        A('- 新维度五组中判定显著的 %d 个特征里，前瞻信息特征占 %d 个；剔除前瞻信息特征后，'
          '事前可得的新维度特征判定显著的 **%d** 个。' % (len(nd_sig), n_unc, len(nd_sig) - n_unc))
    A('')
    A('### 2.2 核心因子 Top10（R1 中判定显著的特征，按 |d| 降序）')
    A('')
    if len(r2['top10']) < TOP_N:
        A('判定显著的特征共 **%d** 个，不足 %d 个；没有用不显著的特征补位。' % (len(r2['top10']), TOP_N))
        A('')
    A('「上涨启动前 / 下跌启动前」：数值特征为均值（缩尾后），0/1 特征为出现比例。n = 上涨侧与下跌侧非空行数之和。')
    A('')
    rows = []
    for r in r2['top10']:
        rows.append([r['rank'], '`%s`' % r['feature'], r['cn'], r['group_cn'], f_d(r['d']),
                     f_ci(r['ci_lo'], r['ci_hi']), f_ci(r['ci_date_lo'], r['ci_date_hi']),
                     _side(r, 'up'), _side(r, 'down'), '%s / %s' % (f_int(r['n_up']), f_int(r['n_down'])),
                     r['start_year'], r['coverage_note']])
    A(md_table(['排名', '特征', '含义', '组', 'd', '主口径 CI', '按交易日聚类 CI', '上涨启动前', '下跌启动前',
                'n（上涨 / 下跌）', '数据起始年', '覆盖说明'], rows))
    A('')
    A('### 2.3 各组组内第一名（组内 |d| 最大的可计算特征；是否显著如实标出）')
    A('')
    rows = []
    for g in r2['group_first']:
        if g.get('feature') is None:
            rows.append([g['group'] + ' ' + g['group_cn'], '—', g.get('note'), '', '', '', '', '', '', '', '', ''])
            continue
        rows.append([g['group'] + ' ' + g['group_cn'], '`%s`' % g['feature'], g['cn'], f_d(g['d']),
                     f_ci(g['ci_lo'], g['ci_hi']), f_ci(g['ci_date_lo'], g['ci_date_hi']),
                     _side(g, 'up'), _side(g, 'down'), f_int(g['n']), g['start_year'],
                     '是' if g['significant'] else '否', '是' if g['in_top10'] else '否', g['coverage_note']])
    A(md_table(['组', '特征', '含义', 'd', '主口径 CI', '按交易日聚类 CI', '上涨启动前', '下跌启动前',
                'n', '数据起始年', '显著', '进入 Top10', '覆盖说明'], rows))
    A('')
    return L


# ───────────────────────── MD：② 最小可检测效应与稳健性 ─────────────────────────
def md_s2_robust(res):
    ranked = res['R1']['ranked']
    r2 = res['R2']
    nd = [r for r in ranked if r['group'] in NEW_DIM_GROUPS]
    g7 = [r for r in ranked if r['group'] == 'G7']
    L = []
    A = L.append
    A('### 2.4 最小可检测效应（以现有样本量，多小的效应测不出来）')
    A('')
    A('「不显著」有两种含义：真实效应接近 0；或者效应存在，但小于样本能分辨的门槛。下表用按交易日聚类 CI 的半宽'
      '（≈ 1.96 × 聚类标准误）作为最小可检测效应的近似：某特征的半宽为 h，表示真实 |d| 小于约 h 时，以现有样本量测不出来。')
    A('')
    rows = []
    for g in GROUP_ORDER:
        rs = [r for r in ranked if r['group'] == g and r['mde_date_cluster'] is not None]
        if not rs:
            continue
        hs = [r['mde_date_cluster'] for r in rs]
        best = rs[0]
        rows.append([g + ' ' + GROUP_CN[g], len(rs), '%.3f ~ %.3f' % (min(hs), max(hs)),
                     '`%s`（%.3f）' % (best['feature'], best['abs_d']),
                     '%d / %d' % (sum(1 for r in rs if r['significant']), len(rs))])
    A(md_table(['组', '可计算特征数', '聚类 CI 半宽范围（≈ 最小可检测效应）', '组内 d 绝对值最大', '判定显著数'], rows))
    A('')
    A('新维度五组逐项。结论 = 按交易日聚类 CI 是否不跨 0；半宽只是门槛的近似量，自助分布不对称时'
      '「点估计与半宽谁大」和 CI 结论不完全一致，以 CI 结论为准：')
    A('')
    rows = []
    for r in nd:
        verdict = 'CI 不跨 0，判定显著' if r['significant'] else 'CI 跨 0，测不出（不等于证实无效应）'
        rows.append(['`%s`' % r['feature'], r['group_cn'], f_d(r['d']), '%.3f' % r['mde_date_cluster'], verdict])
    A(md_table(['特征', '组', 'd', '聚类 CI 半宽', '结论'], rows))
    A('')
    A('### 2.5 稳健性复核')
    A('')
    g7set = set(G7_DATE_PRIMARY)
    frag_row = [r['feature'] for r in ranked if r['ci_fragile'] and r['significant_row']
                and not r['significant_date_cluster'] and r['feature'] not in g7set]
    frag_cl = [r['feature'] for r in ranked if r['ci_fragile'] and r['significant_date_cluster']
               and not r['significant_row']]
    n_g7_row = sum(1 for r in g7 if r['significant_row'])
    A('**（a）行自助与按交易日聚类结论不一致的特征（ci_fragile=True，共 %d 个）**'
      % sum(1 for r in ranked if r['ci_fragile']))
    A('')
    A('- 市场情绪环境 %d 个特征：行自助 CI 不跨 0 的 %d 个，按交易日聚类后不跨 0 的 %d 个。'
      % (len(g7), n_g7_row, sum(1 for r in g7 if r['significant_date_cluster'])))
    A('- 其余特征：行自助显著、按交易日聚类不显著 **%d** 个：%s。'
      % (len(frag_row), '、'.join('`%s`' % f for f in frag_row) or '无'))
    A('- 其余特征：按交易日聚类显著、行自助不显著 %d 个：%s。'
      % (len(frag_cl), '、'.join('`%s`' % f for f in frag_cl) or '无'))
    A('')
    A(md_table(['市场情绪环境特征', 'd', '行自助 CI', '按交易日聚类 CI（判定口径）', '按个股聚类 CI', '判定'],
               [['`%s`' % r['feature'], f_d(r['d']), f_ci(r['ci_row_lo'], r['ci_row_hi']),
                 f_ci(r['ci_date_lo'], r['ci_date_hi']), f_ci(r['ci_code_lo'], r['ci_code_hi']),
                 '显著' if r['significant'] else '不显著'] for r in g7]))
    A('')
    top = r2['top10']
    not_code = [r['feature'] for r in top if not r['significant_code_cluster']]
    A('**（b）按个股聚类**：Top10 的 %d 个特征里，按个股聚类的 CI 也不跨 0 的有 %d 个%s。'
      % (len(top), len(top) - len(not_code),
         ('；例外：' + '、'.join('`%s`' % f for f in not_code)) if not_code else ''))
    A('')
    sp = [r for r in top if r['d_2020p'] is not None]
    A('**（c）同期口径（统一到快照日 ≥ %s）**：量价基线特征有 36 年数据，涨停 / 估值 / 换手率分位只有 7 年。'
      '把样本统一限制到 2020 年起后重算，Top10 的结果如下；同期口径下新维度 |d| 最大的是 `%s`（d=%s，聚类 CI %s）。'
      % (fmt8(SAME_PERIOD_START), *md_best_same_period(nd)))
    A('')
    A(md_table(['特征', '全样本 d', '2020 起同期 d', '同期按交易日聚类 CI', '同期 n（上涨 / 下跌）', '同期判定显著'],
               [['`%s`' % r['feature'], f_d(r['d']), f_d(r['d_2020p']),
                 f_ci(r['ci_2020p_date_lo'], r['ci_2020p_date_hi']),
                 '%s / %s' % (f_int(r['n_up_2020p']), f_int(r['n_down_2020p'])),
                 '是' if r['significant_2020p'] else '否'] for r in sp]))
    A('')
    A('**（d）离群值处理的影响**：见 5.3。')
    A('')
    return L


def md_best_same_period(nd):
    """新维度特征在 2020 起同期口径下 |d| 最大者 → (特征名, d 文本, 聚类 CI 文本)。"""
    cand = [r for r in nd if r['d_2020p'] is not None]
    if not cand:
        return '—', '—', '—'
    b = max(cand, key=lambda r: abs(r['d_2020p']))
    return b['feature'], f_d(b['d_2020p']), f_ci(b['ci_2020p_date_lo'], b['ci_2020p_date_hi'])


# ───────────────────────── MD：③ 分层稳定性 ─────────────────────────
def _cell_text(c, is_binary):
    """矩阵单元格：d（二值特征为 pp）；* = 聚类 CI 不跨 0；! = 方向与主对比相反；— = 不可计算。"""
    if c['status'] != 'ok' or c['d'] is None:
        return '—'
    s = ('%+.2f' % c['pp']) if is_binary else ('%+.3f' % c['d'])
    if c['significant_cluster']:
        s += '*'
    if c['flip']:
        s += '!'
    return s


def _matrix_table(sec, feats):
    strata = sec['strata']
    header = ['特征'] + ['%s（n=%s/%s）' % (st['name'], f_int(st['n_up']), f_int(st['n_down'])) for st in strata]
    header.append('方向翻转层数')
    lines = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join(['---'] * len(header)) + '|']
    for f in feats:
        isb = f in BINARY
        cons = sec['consistency'][f]
        flip = '%d / %d' % (cons['n_flip'], cons['n_computed'])
        if cons['n_flip_significant']:
            flip += '（聚类显著 %d）' % cons['n_flip_significant']
        vals = [_cell_text(st['cells'][f], isb) for st in strata]
        lines.append('| ' + ' | '.join(['`%s`' % f] + vals + [flip]) + ' |')
    return '\n'.join(lines)


def _ct_bullet(sec, feats, label):
    cons = sec['consistency']
    n_st = len(sec['strata'])
    ok = [f for f in feats if cons[f]['consistent']]
    bad = [f for f in feats if not cons[f]['consistent']]
    txt = ('- **%s**：Top10 中 %d 个特征在 %d 个子层内方向零翻转；点估计翻转合计 %d 层，'
           '其中按交易日聚类 CI 不跨 0 的翻转 %d 层。'
           % (label, len(ok), n_st, sum(cons[f]['n_flip'] for f in feats),
              sum(cons[f]['n_flip_significant'] for f in feats)))
    if bad:
        txt += '出现翻转：' + '、'.join('`%s`（%d/%d 层）' % (f, cons[f]['n_flip'], cons[f]['n_computed'])
                                     for f in bad) + '。'
    return txt


def md_s3_tables(res):
    r3 = res['R3']
    fs = r3['feature_sets']
    top10 = fs['top10']
    others = [f for f in fs['union'] if f not in top10]
    sec1 = r3['CT1_market_cap']
    L = ['## ③ 分层稳定性', '']
    A = L.append
    A('交叉表在两套特征的并集上做：R2 Top10，加上蓝图规定的「G2/G3/G5/G6 中 |d| 前 8」（两套重叠 %d 个，并集 %d 个；'
      '下表前 %d 行为 Top10，其后为蓝图特征集独有的特征）。'
      % (fs['n_overlap_top10_blueprint'], len(fs['union']), len(top10)))
    A('')
    A('单元格 = 层内「上涨启动前 vs 下跌启动前」的 d（二值特征为 pp，单位百分点）；`*` = 该层按交易日聚类 CI 不跨 0；'
      '`!` = 方向与 ② 的主对比相反；`—` = 不可计算（组内非空样本不足 %d）。表头 n = 上涨侧 / 下跌侧行数。' % MIN_STRAT_N)
    A('')
    A('### 3.1 市值分层（流通市值分位 20/40/60/80 四个切点 → 5 层）')
    A('')
    A('切点值（mv_pct_x）：%s，在 %s 个非空行上计算；市值缺失 %s 行不入分层。'
      % (' / '.join('%.3f' % e for e in sec1['edges_mv_pct_x']), f_int(sec1['base_n_nonnull_mv']),
         f_int(sec1['n_rows_mv_missing'])))
    A('')
    A(_matrix_table(sec1, fs['union']))
    A('')
    A(_ct_bullet(sec1, top10, '市值分层要点'))
    A('')
    sec2 = r3['CT2_market_env']
    A('### 3.2 市场环境分层（牛 / 熊 / 震荡）')
    A('')
    A(_matrix_table(sec2, fs['union']))
    A('')
    A(_ct_bullet(sec2, top10, '市场环境分层要点'))
    A('')
    sec3 = r3['CT3_industry']
    A('### 3.3 行业分层（样本量 Top10 申万一级行业；行业为空的 %s 行不入分层）'
      % f_int(sec3['n_rows_industry_empty']))
    A('')
    A(_matrix_table(sec3, fs['union']))
    A('')
    A(_ct_bullet(sec3, top10, '行业分层要点'))
    A('')
    return L


_SAME_CN = {True: '同向', False: '反向', None: '—'}


def _eff_text(c, is_binary, nd=3):
    """效应值文本：数值特征 = d；二值特征 = pp（百分点）。不可计算为 —。"""
    if c.get('status', 'ok') != 'ok':
        return '—'
    if is_binary:
        return ('%+.2f pp' % c['pp']) if c.get('pp') is not None else '—'
    return f_d(c.get('d'), nd)


def _ci_text(c, is_binary, kind):
    """CI 文本；kind = 'row'（行自助）或 'date'（按交易日聚类）。二值特征给 pp 的 CI。"""
    if c.get('status', 'ok') != 'ok':
        return '—'
    lo, hi = c.get('pp_ci_%s_lo' % kind), c.get('pp_ci_%s_hi' % kind)
    if not is_binary:
        lo, hi = c.get('ci_%s_lo' % kind), c.get('ci_%s_hi' % kind)
    if lo is None or hi is None:
        return '—'
    return ('[%+.2f, %+.2f]' if is_binary else '[%+.3f, %+.3f]') % (lo, hi)


def _nd_bullet(sec, feats, label):
    strata = sec['strata']
    cells = [st['cells'][f] for st in strata for f in feats]
    comp = [c for c in cells if c['status'] == 'ok']
    flips = [c for c in comp if c['flip']]
    feats_flip = sorted({f for st in strata for f in feats if st['cells'][f]['flip']}, key=feats.index)
    txt = ('- **%s**：%d 个特征 × %d 层 = %d 个单元，可计算 %d 个，其中按交易日聚类 CI 不跨 0 的 %d 个；'
           '方向与主对比相反的单元 %d 个（其中聚类 CI 不跨 0 的 %d 个）%s。'
           % (label, len(feats), len(strata), len(cells), len(comp), sum(1 for c in comp if c['significant_cluster']),
              len(flips), sum(1 for c in flips if c['flip_significant']),
              ('，涉及特征：' + '、'.join('`%s`' % f for f in feats_flip)) if feats_flip else ''))
    return txt


def md_s3_rest(res):
    r3 = res['R3']
    fs = r3['feature_sets']
    union = fs['union']
    nd = fs['new_dim_g23456_top3']
    L = []
    A = L.append
    ct4 = r3['CT4_elasticity']
    dist = ct4['amp_distribution']
    A('### 3.4 段幅度弹性（上涨段中幅度 ≥ %d 分位的大涨段 vs 其余上涨段）' % BIG_UP_PCT)
    A('')
    A('幅度 = 段结束日收盘 ÷ 段起始日前一有效交易日收盘 − 1（qfq 库，有效行 close>0 且 volume>0）。'
      '上涨段 %s 个，取到幅度的 %s 个；大涨段门槛 %+.1f%%，大涨段 %s 个、其余 %s 个。'
      '上涨段幅度分布：中位数 %+.1f%%，90 分位 %+.1f%%。'
      % (f_int(ct4['n_up']), f_int(ct4['n_up_with_amp']), 100.0 * ct4['amp_threshold'],
         f_int(ct4['n_big']), f_int(ct4['n_rest']), 100.0 * dist['p50'], 100.0 * dist['p90']))
    A('')
    A('「与主对比同向」=「大涨段 − 其余上涨段」的差值方向，与 ② 中「上涨 − 下跌」的方向相同。')
    A('')
    rows = []
    for f in union:
        c = ct4['cells'][f]
        isb = f in BINARY
        direct = _SAME_CN[c['same_direction_as_r1']] if c['significant'] else '—'
        rows.append(['`%s`' % f,
                     f_pct(c['p_big'], 2) if isb else f_num(c['mean_big']),
                     f_pct(c['p_rest'], 2) if isb else f_num(c['mean_rest']),
                     _eff_text(c, isb), _ci_text(c, isb, 'row'), _ci_text(c, isb, 'date'),
                     '显著' if c['significant'] else ('不显著' if c['status'] == 'ok' else '—'),
                     direct])
    A(md_table(['特征', '大涨段启动前', '其余上涨段启动前', 'd（二值为 pp）', '行自助 CI', '聚类 CI', '聚类判定',
                '与主对比同向（仅显著者）'], rows))
    A('')
    sig4 = [ct4['cells'][f] for f in union if ct4['cells'][f]['significant']]
    A('- **弹性要点**：并集 %d 个特征里，大涨段与其余上涨段启动前有显著差别的 %d 个（%s），'
      '其中与主对比同向 %d 个、反向 %d 个。'
      % (len(union), len(sig4), '、'.join('`%s`' % c['feature'] for c in sig4) or '无',
         sum(1 for c in sig4 if c['same_direction_as_r1'] is True),
         sum(1 for c in sig4 if c['same_direction_as_r1'] is False)))
    A('')
    A('### 3.5 新维度专属交叉表（G2 龙虎榜 / G3 涨停 / G4 估值市值 / G5 基本面 / G6 事件，各取组内 |d| 前 3，共 %d 个特征）'
      % len(nd))
    A('')
    A('只做市值分层与市场环境分层（量价基线的分层在前几轮已做过）。')
    A('')
    A('**市值分层（5 层）**')
    A('')
    A(_matrix_table(r3['ND_market_cap'], nd))
    A('')
    A(_nd_bullet(r3['ND_market_cap'], nd, '新维度 × 市值分层要点'))
    A('')
    A('**市场环境分层（牛 / 熊 / 震荡）**')
    A('')
    A(_matrix_table(r3['ND_market_env'], nd))
    A('')
    A(_nd_bullet(r3['ND_market_env'], nd, '新维度 × 市场环境分层要点'))
    A('')
    return L


def md_s3_summary(res):
    r3 = res['R3']
    union = r3['feature_sets']['union']
    cons = r3['direction_consistency']
    n_sub = cons[union[0]]['ct1_ct3']['n_strata'] if union else 0
    L = []
    A = L.append
    A('### 3.6 方向一致性汇总（市值 / 环境 / 行业三张表合计 %d 个子层；每格 = 翻转层数 / 可计算层数）' % n_sub)
    A('')
    rows = []
    for f in union:
        c = cons[f]
        t = c['ct1_ct3']
        rows.append(['`%s`' % f, '%d/%d' % (c['ct1']['n_flip'], c['ct1']['n_computed']),
                     '%d/%d' % (c['ct2']['n_flip'], c['ct2']['n_computed']),
                     '%d/%d' % (c['ct3']['n_flip'], c['ct3']['n_computed']),
                     '%d/%d' % (t['n_flip'], t['n_computed']), '一致' if t['consistent'] else '有翻转',
                     _SAME_CN[c['ct4_same_direction_as_r1']]])
    A(md_table(['特征', '市值 5 层', '环境 3 类', '行业 Top10', '三表合计', '三表方向', '弹性与主对比'], rows))
    A('')
    top10 = r3['feature_sets']['top10']
    n_ok = sum(1 for f in top10 if cons[f]['ct1_ct3']['consistent'])
    n_sig = sum(cons[f]['ct1_ct3']['n_flip_significant'] for f in top10)
    bad = [f for f in top10 if not cons[f]['ct1_ct3']['consistent']]
    A('- Top10 中 %d 个特征在三张表里方向零翻转；%d 个特征出现点估计翻转（%s），其中按交易日聚类 CI 不跨 0 的翻转共 %d 层。'
      % (n_ok, len(bad), '、'.join('`%s`' % f for f in bad) or '无', n_sig))
    A('')
    return L


# ───────────────────────── MD：④ 反例归因 ─────────────────────────
def _up_rate_row(label, c):
    return [label, f_int(c['n']), f_pct(c['up_rate'], 2), f_ci_pct(c['ci_date_lo'], c['ci_date_hi']),
            f_ci_pct(c['ci_row_lo'], c['ci_row_hi'])]


def md_s4(res):
    r4 = res['R4']
    n_look = r4['n_look']
    hr, base = r4['hit_rate'], r4['base_up_rate']
    L = ['## ④ 反例归因（假信号）', '']
    A = L.append
    A('**定义**：「典型上涨启动前长相」= 三条同时满足：`pos60` < 样本中位数（%s）、`turn_pctl60` < 样本中位数（%s）、'
      '`ma_align_dn` = 1。满足长相且所属段为上涨 = 真信号；满足长相但所属段为下跌或震荡 = 假信号。'
      % (f_num(r4['medians']['pos60'], 5), f_num(r4['medians']['turn_pctl60'], 5)))
    A('')
    A('两条中位数在三个定义特征均非空的 %s 个快照上计算；换手率分位 2020 年起才有值，所以本节样本只覆盖 %s ~ %s。'
      '这是条件共现描述，不是预测准确率。'
      % (f_int(r4['n_eligible']), r4['date_range_eligible'][0], r4['date_range_eligible'][1]))
    A('')
    A('### 4.1 命中率')
    A('')
    hl, hh = r4['hit_rate_ci_date']
    bl, bh = r4['base_up_rate_ci_date']
    sep = '不重叠' if (hl is not None and bh is not None and bl is not None and hh is not None
                   and (hl > bh or hh < bl)) else '重叠'
    A('- 满足长相的快照共 **%s** 个：所属段为上涨（真信号）**%s** 个，上涨命中率 **%s**（按交易日聚类 CI %s）。'
      % (f_int(n_look), f_int(r4['n_true_signal']), f_pct(hr, 2), f_ci_pct(hl, hh)))
    A('- 假信号 **%s** 个：所属段为下跌 %s 个（%s）、震荡 %s 个（%s）。'
      % (f_int(r4['n_false_signal']), f_int(r4['n_false_down']), f_pct(r4['n_false_down'] / n_look, 2),
         f_int(r4['n_false_range']), f_pct(r4['n_false_range'] / n_look, 2)))
    A('- 不加任何条件的上涨段占比为 %s（%s 个快照，按交易日聚类 CI %s）；长相的上涨命中率比它%s %s 个百分点，两者的聚类 CI %s。'
      % (f_pct(base, 2), f_int(r4['n_eligible']), f_ci_pct(bl, bh), '高' if hr >= base else '低',
         '%.2f' % abs(100.0 * (hr - base)), sep))
    A('')
    cond = r4['up_rate_by_condition']
    A(md_table(['条件', '满足的快照数', '其中所属段为上涨的比例', '按交易日聚类 CI', '行自助 CI'],
               [_up_rate_row('pos60 < 中位数', cond['pos60_below_median']),
                _up_rate_row('turn_pctl60 < 中位数', cond['turn_pctl60_below_median']),
                _up_rate_row('ma_align_dn = 1', cond['ma_align_dn_eq_1']),
                _up_rate_row('三条同时满足（长相）', cond['all_three_look']),
                _up_rate_row('三条不同时满足', cond['not_look']),
                _up_rate_row('全部可用快照（不加条件）', cond['all_eligible'])]))
    A('')
    return L


def _profile_table(fp, tp, key):
    """同一分类下两组的构成对照表（占比 CI 为按交易日聚类）。"""
    a, b = fp[key], tp[key]
    ha = '假信号组（n=%s）' % f_int(a['n_total'])
    hb = '真信号组（n=%s）' % f_int(b['n_total'])
    rows = []
    for x, y in zip(a['rows'], b['rows']):
        rows.append([x['name'], f_int(x['n']), f_pct(x['share'], 2), f_ci_pct(x['ci_date_lo'], x['ci_date_hi']),
                     f_int(y['n']), f_pct(y['share'], 2), f_ci_pct(y['ci_date_lo'], y['ci_date_hi'])])
    return md_table(['类别', ha + ' 行数', ha + ' 占比', ha + ' 占比聚类 CI',
                     hb + ' 行数', hb + ' 占比', hb + ' 占比聚类 CI'], rows)


def md_s4_rest(res):
    r4 = res['R4']
    fp, tp = r4['false_signal_profile'], r4['true_signal_profile']
    L = []
    A = L.append
    A('### 4.2 什么因素区分了假信号与真信号（其余全部特征上的对比，按 |d| 降序 Top15）')
    A('')
    A('d =（假信号组均值 − 真信号组均值）÷ 合并标准差；d 为负表示假信号组的值更低。两组都已满足长相的三条定义，'
      '所以三条定义特征不在表内。')
    A('')
    rows = []
    for d in r4['discriminators_top15']:
        isb = d['is_binary']
        rows.append([d['rank'], '`%s`' % d['feature'], d['cn'], d['group_cn'],
                     f_pct(d['p_false'], 2) if isb else f_num(d['mean_false']),
                     f_pct(d['p_true'], 2) if isb else f_num(d['mean_true']),
                     _eff_text(d, isb), _ci_text(d, isb, 'row'), _ci_text(d, isb, 'date'),
                     '显著' if d['significant'] else ('不显著' if d['status'] == 'ok' else '—'),
                     '%s / %s' % (f_int(d['n_false']), f_int(d['n_true']))])
    A(md_table(['排名', '特征', '含义', '组', '假信号组', '真信号组', 'd（二值为 pp）', '行自助 CI', '聚类 CI',
                '聚类判定', 'n（假 / 真）'], rows))
    A('')
    top5 = [d for d in r4['discriminators_top15'] if d['significant']][:5]
    A('- 按交易日聚类 CI 不跨 0、|d| 最大的区分因素：%s。'
      % ('、'.join('`%s`（d=%s，聚类 CI %s）' % (d['feature'], f_d(d['d']), f_ci(d['ci_date_lo'], d['ci_date_hi']))
                  for d in top5) or '无'))
    A('')
    A('### 4.3 假信号组的构成（真信号组并列给出作对照；占比 CI 为按交易日聚类）')
    A('')
    A('**市场环境分布**')
    A('')
    A(_profile_table(fp, tp, 'market_env'))
    A('')
    A('**市值分层分布**（流通市值分位 20/40/60/80 四个切点 → 5 层）')
    A('')
    A(_profile_table(fp, tp, 'market_cap_tier'))
    A('')
    A('- 市值缺失、不入占比分母的行：假信号组 %s 行，真信号组 %s 行。'
      % (f_int(fp['market_cap_tier']['n_missing']), f_int(tp['market_cap_tier']['n_missing'])))
    A('')
    A('**行业 Top5 + 其他**（各组内按行数排序；行业为空、不入分母的行：假信号组 %s 行，真信号组 %s 行）'
      % (f_int(fp['industry_top5']['n_missing']), f_int(tp['industry_top5']['n_missing'])))
    A('')
    A(_profile_table(fp, tp, 'industry_top5'))
    A('')
    return L


# ───────────────────────── MD：⑤ 数据缺口（5.1 ~ 5.3） ─────────────────────────
def md_s5_gaps(res):
    m = res['meta']
    sv = m['sensitivity']
    L = ['## ⑤ 数据缺口与局限', '']
    A = L.append
    A('### 5.1 本地数据缺失（无数据源，本轮无法统计）')
    A('')
    for s in m['missing_data_declared']:
        A('- %s' % s)
    A('')
    A('**输入不可靠的特征（有数据但不可用，2026-11-26 补注）**：`lev_pit`、`pm_pit`、`ato_pit` 三个特征的输入列'
      '（主库因子表旧列 lev/ato/pm）已于 2026-10-28 审计判定为历史量纲不可信（SOP 一百八十五⑩：公式按「股本=万股」'
      '假设而库存单位为股，量纲错约 1e8 倍；lev 与 ato 仅 13% 一致，多版本公式混写），项目已另建修正列族 '
      'sp_v2/lev_v2/ato_v2/pm_v2。修正列未进入本轮底表。因此这三个特征在本报告中只能视为占位：'
      '它们的不显著不能解读为「杠杆 / 周转率 / 利润率无区分度」。')
    A('')
    A('### 5.2 上游覆盖限制（以下特征的结论只代表其覆盖年份与覆盖板块）')
    A('')
    A('- **涨停类**：%s。' % COVERAGE['zt_cnt_20'])
    A('- **估值市值类**：%s。' % COVERAGE['pb'])
    A('- **业绩预告类**：%s。' % COVERAGE['forecast_pos_60'])
    A('- **解禁类**：%s。' % COVERAGE['unlock_30'])
    A('- **龙虎榜类**：%s。' % GROUP_NOTES['lhb'])
    A('- **换手率分位**：%s。' % COVERAGE['turn_pctl60'])
    A('')
    A('### 5.3 基本面 7 列的离群值处理与敏感性')
    A('')
    A('上游 PIT 表的 roe 列在 2026 中报、三季报存在量纲混用，直接算 d 会被离群值扭曲。'
      '来源已查明（2026-11-26 补注）：夜间链 Phase4 自 2026-07-03 起把 roe 原样以百分数写入主库因子表，'
      '2026-08-24 的口径回归修复未覆盖 roe 列；财务因子库 v2 的 2026 中报、三季报分区各 100% 行继承该口径，'
      '2026-03-31 及以前各期为小数，受影响 10,658 行。处理分两步：'
      '①合法性过滤（|值| 超过阈值的行置缺失）；②缩尾（合并样本 1% / 99% 分位截断）。'
      '下表给出每一列三个口径的 d，每格依次为 d、行自助 CI、按交易日聚类 CI；'
      '判定口径与主结果相同（两种 CI 都不跨 0 才算显著），用来判断结论是否依赖离群值处理。')
    A('')

    def _sens_cell(it, dk, ck):
        d = it['d_' + dk]
        if d is None:
            return '—'
        return '%s；行自助 %s；聚类 %s' % (f_d(d), f_ci(it['ci_%s_lo' % ck], it['ci_%s_hi' % ck]),
                                       f_ci(it['ci_%s_date_lo' % ck], it['ci_%s_date_hi' % ck]))

    rows = []
    for it in sv['pit_columns']:
        lg = m['legality_filter'][it['feature']]
        rows.append(['`%s`' % it['feature'], lg['rule'], f_int(lg['n_removed']),
                     _sens_cell(it, 'raw', 'raw'), _sens_cell(it, 'after_filter_no_winsor', 'no_winsor'),
                     _sens_cell(it, 'final', 'final'), it['verdict_cn']])
    A(md_table(['列', '合法性过滤规则', '剔除行数', '①底表原值', '②过滤后未缩尾', '③最终（过滤+缩尾）',
                '结论是否改变'], rows))
    A('')
    mw = sv['max_change_winsor']
    A('- **缩尾前后 d 的最大变化**（全部 %d 个非二值特征中）：`%s`，%s → %s（变化 %s）。缩尾导致方向反转的特征 %d 个%s。'
      % (sv['n_numeric_features'], mw['feature'], f_d(mw['d_before']), f_d(mw['d_after']), f_d(mw['delta']),
         len(sv['sign_flips_winsor']), ('：' + '、'.join('`%s`' % f for f in sv['sign_flips_winsor'])) if sv['sign_flips_winsor'] else ''))
    ml = sv['max_change_legality']
    if ml is not None:
        A('- **合法性过滤前后 d 的最大变化**（设有阈值的 5 列中）：`%s`，%s → %s（变化 %s）。'
          % (ml['feature'], f_d(ml['d_before']), f_d(ml['d_after']), f_d(ml['delta'])))
    rp = m['roe_2026h2_rows']
    A('- 快照日 ≥ 2026-07-01 且 roe_pit 非空的行：%s（按严格大于 2026-07-01 计为 %s）。'
      % (f_int(rp['ge_20260701']), f_int(rp['gt_20260701'])))
    A('- 未设阈值、仅披露的两列：ato_pit |值|>5 共 %s 行，bp_pit |值|>5 共 %s 行，均未剔除。'
      % (f_int(m['legality_filter']['ato_pit']['n_abs_gt5_for_info']),
         f_int(m['legality_filter']['bp_pit']['n_abs_gt5_for_info'])))
    A('')
    return L


# ───────────────────────── MD：⑤ 方法局限与数据厚度（5.4 ~ 5.5） ─────────────────────────
def md_s5_limits(res):
    m = res['meta']
    ranked = res['R1']['ranked']
    by = {r['feature']: r for r in ranked}
    sm = m['sample']
    ratios = sorted(r['mde_date_cluster'] / r['mde_row'] for r in ranked
                    if r['mde_date_cluster'] and r['mde_row'])
    L = []
    A = L.append
    A('### 5.4 方法局限')
    A('')
    A('1. **独立性**：%d 个特征里，按交易日聚类的 CI 半宽是行自助的 %s 倍（中位数；最小 %s 倍，最大 %s 倍）。'
      '行自助把同一天的行当成独立观测，区间过窄，所以本报告的「显著」以聚类 CI 为判定口径。'
      '聚类只处理了「同一天」这一种相关结构；按个股聚类的 CI 单独给出，两者没有合并成双向聚类。'
      % (len(ratios), '%.1f' % ratios[len(ratios) // 2], '%.1f' % ratios[0], '%.1f' % ratios[-1]))
    A('2. **多重比较**：%d 个特征各做一次 95%% CI，未做多重比较校正；「显著」只表示区间不跨 0。' % len(ranked))
    A('3. **事后标签**：段标签由事后锯齿划分得到；「上涨启动前具备某特征」是共现描述，'
      '不等于「出现该特征之后上涨的概率」。')
    A('4. **前瞻信息**：`unlock_30`、`unlock_pct_30` 使用的是实际解禁日，不是快照时点已公告的解禁日；'
      '只能描述，不能当作事前可用信号。')
    A('5. **上游占位值**：daily_basic 在 2026 年个别日期（如 2026-05-29、06-01、08-10）整批出现换手率恰为 0 的占位值；'
      '底表的换手率分位沿用 v2 同式未清洗，这些 0 被当作极低换手样本（底表 meta 已声明）。')
    A('6. **早期样本薄**：快照日在 2016 年以前的行 %s（占 %s）；行情库 2010~2015 年每年仅覆盖 199~220 只股票。'
      % (f_int(sm['n_pre2016']), f_pct(sm['share_pre2016'])))
    A('7. **公式口径**：`mkt_zt_ratio_20` =（涨停家数 − 跌停家数）/ 涨停家数，涨停家数为 0 时分母取 1，'
      '原值最小 %s；这是蓝图公式本身的性质，缩尾已截去两端各 1%%。' % f_num(m['mkt_zt_ratio_min'], 4))
    A('8. **市值分层层数**：规范文字写「四档」，按 20/40/60/80 四个切点执行为 5 层。')
    A('9. **交叉表的样本量门槛**：分层单元要求上涨侧、下跌侧非空样本各不少于 %d 个，不足的单元不给 d。' % MIN_STRAT_N)
    A('')
    A('### 5.5 各特征数据厚度（统计用样本，已做合法性过滤；按蓝图列序）')
    A('')
    rows = []
    for f in FEATS:
        r = by.get(f)
        if r is None:
            rows.append(['`%s`' % f, GROUP_CN[GROUP_OF[f]], '—', '0', '100.00%', COVERAGE[f]])
            continue
        rows.append(['`%s`' % f, r['group_cn'], r['start_year'], f_int(r['n_nonnull']),
                     f_pct(r['nan_rate'], 2), r['coverage_note']])
    A(md_table(['特征', '组', '数据起始年', '非空行数', '缺失率', '覆盖说明'], rows))
    A('')
    return L


# ───────────────────────── MD：⑥ 持续优化方向 ─────────────────────────
def md_s6(res):
    m = res['meta']
    ranked = res['R1']['ranked']
    r4 = res['R4']
    sc = m['stage_compare']
    share = sc['new_classified_share_within_zig']
    agree = sc['agreement_rate_of_classified']
    nd = [r for r in ranked if r['group'] in NEW_DIM_GROUPS]
    bp_name, bp_d, bp_ci = md_best_same_period(nd)
    g1 = [r for r in ranked if r['group'] == 'G1']
    top5 = [d for d in r4['discriminators_top15'] if d['significant']][:5]
    ratios = sorted(r['mde_date_cluster'] / r['mde_row'] for r in ranked
                    if r['mde_date_cluster'] and r['mde_row'])
    sm = m['sample']
    L = ['## ⑥ 持续优化方向', '']
    A = L.append
    A('每条写法：事实依据（出自本报告）→ 方向【预判，存在不确定性】→ 反向风险。方向部分是建议，不是已验证的结论。')
    A('')
    A('1. **置信区间以聚类口径为准**')
    A('   - 事实依据：行自助 CI 不跨 0 的特征 %d 个，加上按交易日聚类这一道门槛后剩 %d 个；'
      '聚类 CI 半宽的中位数是行自助的 %s 倍。'
      % (sum(1 for r in ranked if r['significant_row']), sum(1 for r in ranked if r['significant']),
         '%.1f' % ratios[len(ratios) // 2]))
    A('   - 方向【预判，存在不确定性】：涉及市场环境、以及同日高度聚集的事件类特征（龙虎榜、涨停、解禁），'
      '后续一律以按交易日聚类的 CI 作为判定口径。')
    A('   - 反向风险：聚类重采样把同日的相关性整体计入，区间偏宽；真实存在但很弱的差异会被判为不显著。')
    A('2. **新维度改在同期口径内比较**')
    A('   - 事实依据：量价基线有 36 年数据，新维度最多 17 年（龙虎榜）、最少 7 年（涨停、估值）。'
      '统一到 2020 年起后，新维度中 |d| 最大的是 `%s`（d=%s，聚类 CI %s）；全样本里量价基线 |d| 最大的是 `%s`（d=%s）。'
      % (bp_name, bp_d, bp_ci, g1[0]['feature'], f_d(g1[0]['d'])))
    A('   - 方向【预判，存在不确定性】：后续评估新维度时，只在 2020 年起的同一样本内与量价基线比较，'
      '避免把「数据年份不同」读成「区分力不同」。')
    A('   - 反向风险：同期口径把样本从 36 年缩到 7 年，样本量下降会让弱差异更难达到显著。')
    A('3. **反例条件加入区分因素后重评**')
    A('   - 事实依据：长相的上涨命中率 %s（聚类 CI %s），不加条件为 %s（%s）；'
      '区分真假信号最强的 5 个因素是 %s。'
      % (f_pct(r4['hit_rate'], 2), f_ci_pct(r4['hit_rate_ci_date'][0], r4['hit_rate_ci_date'][1]),
         f_pct(r4['base_up_rate'], 2), f_ci_pct(r4['base_up_rate_ci_date'][0], r4['base_up_rate_ci_date'][1]),
         '、'.join('`%s`' % d['feature'] for d in top5) or '无'))
    A('   - 方向【预判，存在不确定性】：在三条形态条件之外加入这些区分因素，重新统计上涨命中率；该评估须另行预注册。')
    A('   - 反向风险：这些因素是在同一批样本上按 |d| 挑出来的，直接拿来当条件属于样本内挑选，会高估命中率。')
    A('4. **补齐数据源后在同一口径下重跑**')
    A('   - 事实依据：封单额、主力 / 大单资金流、融资融券、股东增减持、十年分时在本地无源或覆盖不足（见 5.1）。')
    A('   - 方向【预判，存在不确定性】：接入数据源后用同一脚本、同一口径重跑；新增特征须先更新蓝图指纹。')
    A('   - 反向风险：新数据源的历史覆盖不足时，新特征只能进入同期口径，无法与全样本特征直接比较。')
    A('5. **早期样本单独成段**')
    A('   - 事实依据：2016 年以前的快照 %s 行（占 %s）；行情库 2010~2015 年每年仅覆盖 199~220 只股票。'
      % (f_int(sm['n_pre2016']), f_pct(sm['share_pre2016'])))
    A('   - 方向【预判，存在不确定性】：全市场级结论以 2016 年起样本为准；报告分层时单列 2016 年前后两段。')
    A('   - 反向风险：缩短样本会减少上涨段与下跌段的段数，弱差异更难达到显著。')
    A('6. **三阶段界定维持现役方案**')
    A('   - 事实依据：新标准只能给 %s~%s 的交易日贴标签，与现役方案的上涨 / 下跌一致率为 %s~%s。'
      % (f_pct(min(share.values()), 0), f_pct(max(share.values()), 0),
         f_pct(min(agree[UP], agree[DOWN]), 0), f_pct(max(agree[UP], agree[DOWN]), 0)))
    A('   - 方向【预判，存在不确定性】：维持现役锯齿方案；若要引入 20 日均线斜率类标签，'
      '先解决覆盖率与一致率，再另行预注册。')
    A('   - 反向风险：锯齿划分的段起点由参数 TAU 决定，换参数会移动「启动前快照」的时点，'
      '本轮结论不能直接搬到别的参数上。')
    A('')
    return L


# ───────────────────────── MD：结论与置信度 + 组装 ─────────────────────────
def md_conclusion(res):
    m = res['meta']
    ranked = res['R1']['ranked']
    r2 = res['R2']
    r4 = res['R4']
    sig = [r for r in ranked if r['significant']]
    nd = [r for r in ranked if r['group'] in NEW_DIM_GROUPS]
    g7 = [r for r in ranked if r['group'] == 'G7']
    sc = m['self_check']
    sc4 = m['self_check_ct4']
    num_ok = bool(sc['all_match'] and sc4['all_match'])
    L = ['## 结论与置信度', '']
    A = L.append
    A('**事实（原始数据）**')
    A('')
    A('1. %d 个可计算特征中判定显著 %d 个：%s。'
      % (len(ranked), len(sig), '、'.join('`%s`' % r['feature'] for r in sig) or '无'))
    nd_sig = [r['feature'] for r in nd if r['significant']]
    n_unc_sig = sum(1 for f in nd_sig if f.startswith('unlock'))
    A('2. 新维度五组（龙虎榜 / 涨停 / 估值市值 / 基本面 / 事件）共 %d 个特征，判定显著 %d 个%s；'
      '其中前瞻信息特征 %d 个。市场情绪环境组 %d 个特征，判定显著 %d 个。'
      % (len(nd), len(nd_sig), ('（' + '、'.join('`%s`' % f for f in nd_sig) + '）') if nd_sig else '',
         n_unc_sig, len(g7), sum(1 for r in g7 if r['significant'])))
    A('3. 「典型上涨启动前长相」的上涨命中率 %s，不加条件为 %s。'
      % (f_pct(r4['hit_rate'], 2), f_pct(r4['base_up_rate'], 2)))
    A('4. `zt_seal_ratio_last` 本地数据缺失、不可计算；主力资金流、融资融券、股东增减持、十年分时在本地无数据源。')
    A('5. `lev_pit`、`pm_pit`、`ato_pit` 的输入列在主库已被判定为历史量纲不可信（2026-10-28 审计）；'
      '这三个特征的结果仅为占位，不构成关于杠杆 / 周转率 / 利润率的结论。')
    A('')
    A('**结论（对事实的直接读数，不含预判）**')
    A('')
    A('1. 上涨段与下跌段启动前的差别集中在量价位置类特征上，Top10 的方向是：%s。'
      % '；'.join('`%s` %s' % (r['feature'], r['direction_cn']) for r in r2['top10']))
    A('2. 新维度特征对上涨阶段启动的区分度远小于量价位置类特征：新维度 d 的绝对值最大为 %.3f（`%s`，d=%s），'
      '量价位置类为 %.3f（`%s`，d=%s）。'
      % (nd[0]['abs_d'], nd[0]['feature'], f_d(nd[0]['d']),
         ranked[0]['abs_d'], ranked[0]['feature'], f_d(ranked[0]['d'])))
    nd_ns = [r for r in nd if not r['significant'] and r['mde_date_cluster'] is not None]
    hs = sorted(r['mde_date_cluster'] for r in nd_ns)
    A('3. 新维度五组里判定不显著的 %d 个特征，「不显著」的含义是效应小于测不出的门槛：它们的聚类 CI 半宽为 %s ~ %s，'
      '而 d 的绝对值最大只有 %.3f（`%s`）。这不等于证实它们没有效应。'
      % (len(nd_ns), '%.3f' % hs[0], '%.3f' % hs[-1], nd_ns[0]['abs_d'], nd_ns[0]['feature']))
    A('')
    A('**置信度**')
    A('')
    A('- 数值层面：%s。输入完整性闸通过（蓝图指纹；底表文件 / 矩阵 / 表三重 sha256；状态段库逐行比对零不一致）；'
      '每个统计量重采样 %d 次；pandas 独立重算 %d / %d 项一致；CT4 抽样 SQL 复算 %d / %d 项一致。'
      % ('高' if num_ok else '低（自检未全部通过，见 JSON meta.self_check）', m['n_boot'],
         sc['n_match'], sc['n_checks'], sc4['n_match'], sc4['n_checks']))
    A('- 外推层面（把本轮共现当作可交易的选股依据）：低。本轮未做任何验证性检验；'
      '蓝图规定任何信号化用途须另行预注册。')
    A('- 预判：仅 ⑥，共 6 条，均已标注【预判，存在不确定性】并给出反向风险。')
    A('- 边界：本报告为描述性共现统计，不构成选股规则或买卖依据；历史统计，非投资建议。')
    A('')
    return L


def build_md(res):
    L = []
    for fn in (md_head, md_s1, md_s2_tables, md_s2_robust, md_s3_tables, md_s3_rest, md_s3_summary,
               md_s4, md_s4_rest, md_s5_gaps, md_s5_limits, md_s6, md_conclusion):
        L.extend(fn(res))
    text = '\n'.join(L).rstrip('\n') + '\n'
    assert_no_hedge(text)
    assert_tables_well_formed(text)
    return text


# ───────────────────────── 敏感性汇总 ─────────────────────────
def build_sensitivity(sens):
    """meta.sensitivity：离群值处理（合法性过滤 + 缩尾）对 d 的影响。"""
    ok = [it for it in sens if it['delta_winsor'] is not None]
    mw = max(ok, key=lambda it: (abs(it['delta_winsor']), it['feature'])) if ok else None
    pit = []
    for it in sens:
        if not it['is_pit_col']:
            continue
        it = dict(it)
        if it['d_raw'] is None or it['d_final'] is None:
            it['verdict_cn'] = '不可计算'
        elif np.sign(it['d_raw']) != np.sign(it['d_final']):
            it['verdict_cn'] = '方向反转（%s → %s）' % (f_d(it['d_raw']), f_d(it['d_final']))
        elif bool(it['significant_raw']) != bool(it['significant_final']):
            it['verdict_cn'] = '判定改变（原值%s → 最终%s）' % (
                '显著' if it['significant_raw'] else '不显著', '显著' if it['significant_final'] else '不显著')
        else:
            it['verdict_cn'] = '结论不变（两口径均%s）' % ('显著' if it['significant_final'] else '不显著')
        pit.append(it)
    leg = [it for it in pit if it.get('delta_legality') is not None]
    ml = max(leg, key=lambda it: (abs(it['delta_legality']), it['feature'])) if leg else None
    flips = [it['feature'] for it in sens if it['delta_winsor'] is not None
             and np.sign(it['d_after_filter_no_winsor']) != np.sign(it['d_final'])]
    return {
        'rule': ('先合法性过滤（基本面 7 列：roe_pit/droe_pit/lev_pit/pm_pit 剔 |值|>5，eps_yoy_pit 剔 |值|>10，置 NaN；'
                 'ato_pit/bp_pit 未设阈值不剔除），再对非二值特征按上涨∪下跌合并样本的 1%/99% 分位缩尾；'
                 '主结果与自助重采样均用缩尾后的值。对照口径与主结果用同一套判定：行自助 CI 与按交易日聚类 CI 均不跨 0 才算显著。'),
        'n_numeric_features': len(sens),
        'pit_columns': pit,
        'all_numeric_features': sens,
        'max_change_winsor': ({'feature': mw['feature'], 'd_before': mw['d_after_filter_no_winsor'],
                               'd_after': mw['d_final'], 'delta': mw['delta_winsor']} if mw else None),
        'max_change_legality': ({'feature': ml['feature'], 'd_before': ml['d_raw'],
                                 'd_after': ml['d_after_filter_no_winsor'], 'delta': ml['delta_legality']} if ml else None),
        'sign_flips_winsor': flips,
    }


def data_binary_features(X_raw, state):
    """由数据识别「取值仅 0/1」的特征（在上涨∪下跌的非空样本内），用于核对脚本声明的二值清单。"""
    ud = (state == UP) | (state == DOWN)
    out = set()
    for f in FEATS:
        v = X_raw[ud, FEAT_IDX[f]]
        v = v[np.isfinite(v)]
        if len(v) and np.all((v == 0.0) | (v == 1.0)):
            out.add(f)
    return out


# ───────────────────────── 结果组装：meta ─────────────────────────
JUDGMENT_RULE = {
    'primary': ('G7 五个特征（mkt_limitup_20 / mkt_zt_ratio_20 / mkt_bull / mkt_bear / mkt_range，同日取值完全相同）'
                '以按交易日聚类自助为准；其余特征须行自助 CI 与按交易日聚类 CI 均不跨 0'),
    'ci_fragile': '行自助与按交易日聚类的显著性结论不一致',
    'ruling': '主代理 2026-11-25 裁定',
    'r3_r4_cells': '分层单元与反例对比的 significant 以按交易日聚类 CI 为准，行自助 CI 并列给出',
    'ci_definition': 'CI = 重采样分布的 2.5% / 97.5% 分位；行自助 = 两组各自对行有放回重采样；聚类自助 = 同一簇的行整组重采样',
}


def assemble_meta(inp, started_at, n_boot, amp_info, chk, chk4):
    smeta = inp['smeta']
    bp = inp['blueprint']
    snap, state = inp['snap'], inp['state']
    n = len(state)
    with open(STAGE_COMPARE, encoding='utf-8') as fh:
        sc = json.load(fh)
    for key in ('n_stocks', 'zig_days', 'new_classified_share_within_zig', 'agreement_rate_of_classified'):
        if key not in sc:
            fail_integrity('STAGE_COMPARE 缺少字段 %s' % key)
    import pyarrow
    roe_fin = np.isfinite(inp['X_raw'][:, FEAT_IDX['roe_pit']])
    data_bin = data_binary_features(inp['X_raw'], state)
    return {
        'generated_at': started_at,
        'script': SCRIPT_REL,
        'purpose': ('画像归因 v4：段启动前第 20 个交易日快照 × 41 特征底表的描述性归因统计'
                    '（R1 区分度 / R2 核心因子 / R3 四类交叉表 / R4 反例归因）；纯描述、非信号、零交易权'),
        'fingerprint': inp['fingerprint'],
        'nature': bp.get('nature'),
        'boundary': bp.get('boundary'),
        'n_boot': n_boot, 'seed': SEED, 'ci_percentiles': [CI_LO, CI_HI], 'boot_chunk': BOOT_CHUNK,
        'random_streams': ('每个统计单元 default_rng([种子, 特征序号, 用途码])，用途码见脚本文件头；'
                           '聚类自助的簇总体 = 该单元两组样本中实际出现的簇'),
        'judgment_rule': JUDGMENT_RULE,
        'sample': {
            'rows': n,
            'n_stocks': int(len(np.unique(inp['code']))),
            'date_min': fmt8(snap.min()), 'date_max': fmt8(snap.max()),
            'n_by_state': inp['n_by_state'],
            'n_unconfirmed': {s: int(((state == s) & (inp['is_confirmed'] == 0)).sum()) for s in STATES},
            'n_pre2020': int((snap < 20200101).sum()), 'share_pre2020': float((snap < 20200101).mean()),
            'n_2020p': int((snap >= 20200101).sum()),
            'n_pre2016': int((snap < 20160101).sum()), 'share_pre2016': float((snap < 20160101).mean()),
            'n_total_segments': int(smeta['skipped_segments']['total_segments']),
            'n_skipped_short_history': int(smeta['skipped_segments']['short_history_lt_20']),
        },
        'regime': inp['regime'],
        'stage_compare': dict({'source': STAGE_COMPARE, 'sha256': sha256_file(STAGE_COMPARE)}, **sc),
        'inputs': {
            'parquet': {'path': SNAP_PARQUET, 'file_sha256': inp['file_sha256'],
                        'matrix_sha256': inp['matrix_sha256'], 'table_sha256': inp['table_sha256'],
                        'rows': n, 'feature_cols': 41},
            'snapshot_meta': {'path': SNAP_META, 'sha256': inp['smeta_sha256'], 'built_at': smeta.get('built_at')},
            'blueprint': {'path': BLUEPRINT, 'sha256': inp['blueprint_sha256']},
            'qfq_db': {'path': QFA_DB, 'table': 'stock_daily_meta_qfq', 'valid_row_rule': 'close>0 AND volume>0',
                       'usage': '仅 R3-CT4 段幅度，只读 date / close 两列'},
            'regime_db': REGIME_DB,
            'ct4_amplitude': amp_info,
        },
        'outlier_handling': {
            'legality_filter': LEGALITY,
            'winsor': {'percentiles': [WINSOR_LO, WINSOR_HI],
                       'base': '上涨∪下跌合并非空样本（各特征分别计算）；RANGE 行用同一边界',
                       'applies_to': '非二值特征（二值特征不缩尾）',
                       'used_in': '主结果与自助重采样均使用缩尾后的值', 'bounds': WINSOR},
        },
        'legality_filter': LEGALITY,
        'sensitivity': build_sensitivity(inp['sens']),
        'roe_2026h2_rows': {'rule': '统计前的底表原值口径：roe_pit 非空 且 快照日满足条件',
                            'ge_20260701': int((roe_fin & (snap >= 20260701)).sum()),
                            'gt_20260701': int((roe_fin & (snap > 20260701)).sum())},
        'mkt_zt_ratio_min': float(np.nanmin(inp['X_raw'][:, FEAT_IDX['mkt_zt_ratio_20']])),
        'data_binary_features': sorted(data_bin),
        'data_binary_set_equals_declared': bool(data_bin == set(BINARY)),
        'feature_groups': {g: [f for f in FEATS if GROUP_OF[f] == g] for g in GROUP_ORDER},
        'feature_cn': FEAT_CN,
        'binary_features': list(BINARY),
        'missing_data_declared': list(bp['missing_data_declared']) + [
            '涨停封单额：zt_seal_ratio_last 全列缺失（上游涨停池 seal_amount 整表为空），41 列中唯一无源特征，'
            '本轮列为「本地数据缺失，不可计算」'],
        'environment': {'python': sys.version.split()[0], 'numpy': np.__version__,
                        'pandas': pd.__version__, 'pyarrow': pyarrow.__version__},
        'self_check': chk,
        'self_check_ct4': chk4,
    }


# ───────────────────────── 结果组装：异常清单与总装 ─────────────────────────
def build_anomalies(res):
    m = res['meta']
    ranked = res['R1']['ranked']
    fs = res['R3']['feature_sets']
    g7 = [r for r in ranked if r['group'] == 'G7']
    sv = m['sensitivity']
    r4 = res['R4']
    amp = m['inputs']['ct4_amplitude']
    unc = [f for f in fs['top10'] if f.startswith('unlock')]
    frag = [r['feature'] for r in ranked if r['ci_fragile']]
    L = ['任务书写「约 24 万行」，底表实际 %s 行，以实数为准' % f_int(m['sample']['rows']),
         '市值分层：规范文字写「四档」，按 20/40/60/80 四个切点执行为 5 层',
         '交叉表特征集：R2 Top10 与蓝图「G2/G3/G5/G6 中 |d| 前 8」重叠 %d 个，并集 %d 个；'
         '四类交叉表在并集上做，新维度专属交叉表（G2~G6 各组前 3，共 %d 个）另列'
         % (fs['n_overlap_top10_blueprint'], len(fs['union']), len(fs['new_dim_g23456_top3'])),
         '市场情绪环境 5 个特征：行自助 CI 不跨 0 的 %d 个，按交易日聚类后 %d 个；该组同日取值完全相同，行自助区间过窄'
         % (sum(1 for r in g7 if r['significant_row']), sum(1 for r in g7 if r['significant_date_cluster'])),
         'ci_fragile（行自助与按交易日聚类结论不一致）共 %d 个特征：%s'
         % (len(frag), '、'.join(frag) or '无'),
         'zt_seal_ratio_last 全列 NaN（上游涨停池封单额字段整表为空）：本地数据缺失、不可计算，未进入 R1 排名']
    L.append('输入不可靠的特征（2026-11-26 补注）：lev_pit / pm_pit / ato_pit 的输入列（主库因子表旧列 lev/ato/pm）'
             '已于 2026-10-28 审计判定为历史量纲不可信（SOP 一百八十五⑩），修正列族 sp_v2/lev_v2/ato_v2/pm_v2 '
             '未进入本轮底表；这三个特征的结果仅为占位，不构成关于杠杆/周转率/利润率的结论')
    L.append('roe 量纲混用来源已查明（2026-11-26）：夜间链 Phase4 自 2026-07-03 起把 roe 原样以百分数写入主库因子表，'
             '2026-08-24 口径回归修复未覆盖 roe 列；v2 的 2026 中报/三季报分区各 100% 行为百分数口径，受影响 10,658 行')
    if unc:
        L.append('R2 Top10 含前瞻信息特征 %s：用的是实际解禁日而非快照时点已公告日，只能描述，不能当作事前可用信号'
                 % '、'.join(unc))
    L.append('mkt_zt_ratio_20 原值最小 %s：涨停家数为 0 时分母取 1 所致（蓝图公式性质），缩尾已截去两端各 1%%'
             % f_num(m['mkt_zt_ratio_min'], 5))
    L.append('反例归因：长相的上涨命中率 %s，不加条件的上涨段占比 %s'
             % (f_pct(r4['hit_rate'], 2), f_pct(r4['base_up_rate'], 2)))
    L.append('CT4 段幅度：上涨+下跌+震荡快照中取到幅度的 %s 行；上涨段中幅度低于 20%% 的 %s 段（锯齿构造要求为 0）'
             % (f_int(amp['n_with_amp']), f_int(amp['n_up_amp_below_20pct'])))
    rg = m['regime']
    L.append('状态段库构建时间晚于底表（底表 meta built_at=%s）；已逐行比对 %s 行，不一致 %s 行'
             % (m['inputs']['snapshot_meta']['built_at'], f_int(rg['n_snapshot_rows_checked']),
                f_int(rg['n_mismatch'])))
    if sv['sign_flips_winsor']:
        L.append('缩尾导致 d 方向反转的特征：%s' % '、'.join(sv['sign_flips_winsor']))
    if not m['data_binary_set_equals_declared']:
        L.append('由数据识别的二值特征集合与脚本声明的不一致')
    L.append('上游占位值：daily_basic 在 2026 年个别日期的换手率 0 值被底表当作极低换手样本'
             '（底表 meta 已声明，本轮沿用未清洗）')
    L.append('多重比较未校正：%d 个特征各做一次 95%% CI' % len(ranked))
    return L


def assemble(inp, ranked, missing, r2, r3, r4, chk, chk4, started_at, n_boot):
    sig = [r for r in ranked if r['significant']]
    meta = assemble_meta(inp, started_at, n_boot, inp['amp_info'], chk, chk4)
    res = {
        'meta': meta,
        'anomalies': [],
        'R1': {
            'contrast': '上涨段启动前 vs 下跌段启动前',
            'sort_rule': '按 |d| 降序；d 不可计算者排最后',
            'judgment_rule': JUDGMENT_RULE,
            'n_ranked': len(ranked),
            'n_significant': len(sig),
            'significant_features_by_abs_d': [r['feature'] for r in sig],
            'ci_fragile_features': [r['feature'] for r in ranked if r['ci_fragile']],
            'not_computable': missing,
            'ranked': ranked,
        },
        'R2': r2,
        'R3': r3,
        'R4': r4,
    }
    res['anomalies'] = build_anomalies(res)
    return res


# ───────────────────────── 控制台紧凑摘要 ─────────────────────────
def print_summary(res, out_json, out_md):
    m = res['meta']
    sm = m['sample']
    ranked = res['R1']['ranked']
    r2, r3, r4 = res['R2'], res['R3'], res['R4']
    fs = r3['feature_sets']
    cons = r3['direction_consistency']
    P = print
    P('')
    P('===== 画像归因 v4 控制台摘要 =====')
    P('样本 %s 行：上涨 %s / 下跌 %s / 震荡 %s；快照日 %s ~ %s；2020 年前占 %s'
      % (f_int(sm['rows']), f_int(sm['n_by_state'][UP]), f_int(sm['n_by_state'][DOWN]),
         f_int(sm['n_by_state'][RANGE]), sm['date_min'], sm['date_max'], f_pct(sm['share_pre2020'])))
    P('R1：%d 个可计算特征，判定显著 %d 个；ci_fragile %d 个；不可计算：%s'
      % (len(ranked), res['R1']['n_significant'], len(res['R1']['ci_fragile_features']),
         '、'.join(x['feature'] for x in res['R1']['not_computable']) or '无'))
    P('%-4s %-22s %9s %-22s %-22s %13s %-7s %s' % ('排名', '特征', 'd', '主口径CI', '交易日聚类CI', 'n(上涨/下跌)', '起始年', 'fragile'))
    for r in ranked:
        P('%-4d %-22s %+9.4f %-22s %-22s %13s %-7s %s'
          % (r['rank'], r['feature'], r['d'], f_ci(r['ci_lo'], r['ci_hi']), f_ci(r['ci_date_lo'], r['ci_date_hi']),
             '%d/%d' % (r['n_up'], r['n_down']), r['start_year'], 'Y' if r['ci_fragile'] else ''))
    P('R2 Top10：%s' % '、'.join('%s(%+.3f)' % (x['feature'], x['d']) for x in r2['top10']))
    P('各组第一名：%s' % '；'.join('%s %s d=%+.4f 显著=%s' % (g['group'], g['feature'], g['d'],
                                                 '是' if g['significant'] else '否')
                                       for g in r2['group_first'] if g.get('feature')))
    for key, nm in (('CT1_market_cap', '市值'), ('CT2_market_env', '环境'), ('CT3_industry', '行业')):
        c = r3[key]['consistency']
        P('R3 %s 分层，Top10 翻转层数/可计算层数：%s'
          % (nm, '、'.join('%s %d/%d' % (f, c[f]['n_flip'], c[f]['n_computed']) for f in fs['top10'])))
    c4 = r3['CT4_elasticity']['cells']
    P('R3 CT4 弹性：门槛 %+.1f%%，大涨段 %s / 其余 %s；并集特征中聚类显著 %d 个、与主对比同向 %d 个'
      % (100.0 * r3['CT4_elasticity']['amp_threshold'], f_int(r3['CT4_elasticity']['n_big']),
         f_int(r3['CT4_elasticity']['n_rest']), sum(1 for c in c4.values() if c['significant']),
         sum(1 for c in c4.values() if c['same_direction_as_r1'] is True)))
    for key, nm in (('ND_market_cap', '新维度×市值'), ('ND_market_env', '新维度×环境')):
        cells = [st['cells'][f] for st in r3[key]['strata'] for f in fs['new_dim_g23456_top3']]
        P('R3 %s：%d 个单元，聚类显著 %d 个，方向翻转 %d 个'
          % (nm, len(cells), sum(1 for c in cells if c['significant_cluster']), sum(1 for c in cells if c['flip'])))
    top5 = [d for d in r4['discriminators_top15'] if d['significant']][:5]
    P('R4：长相 %s（真信号 %s / 假信号 %s），上涨命中率 %s（聚类 CI %s）；不加条件 %s；区分因素 Top5：%s'
      % (f_int(r4['n_look']), f_int(r4['n_true_signal']), f_int(r4['n_false_signal']), f_pct(r4['hit_rate'], 2),
         f_ci_pct(r4['hit_rate_ci_date'][0], r4['hit_rate_ci_date'][1]), f_pct(r4['base_up_rate'], 2),
         '、'.join('%s(%+.3f)' % (d['feature'], d['d']) for d in top5) or '无'))
    sv = m['sensitivity']
    mw = sv['max_change_winsor']
    P('敏感性：合法性剔除 %s；缩尾最大变化 %s %s → %s'
      % (' '.join('%s=%s' % (f, f_int(v['n_removed'])) for f, v in m['legality_filter'].items()),
         mw['feature'], f_d(mw['d_before']), f_d(mw['d_after'])) if mw else '敏感性：无')
    P('自检：pandas 独立重算 %d/%d 项一致；CT4 抽样 SQL 复算 %d/%d 项一致'
      % (m['self_check']['n_match'], m['self_check']['n_checks'],
         m['self_check_ct4']['n_match'], m['self_check_ct4']['n_checks']))
    P('异常 %d 条：' % len(res['anomalies']))
    for a in res['anomalies']:
        P('  - %s' % a)
    P('输出：%s ；%s' % (out_json, out_md))


# ───────────────────────── 主流程 ─────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description='画像归因 v4：多维特征底表的描述性归因统计（只读、零交易权）')
    ap.add_argument('--n-boot', type=int, default=N_BOOT_DEFAULT,
                    help='自助重采样次数（默认 %d；非默认值禁止写入生产目录）' % N_BOOT_DEFAULT)
    ap.add_argument('--out-dir', default=REPORT_DIR, help='输出目录（默认 %s）' % REPORT_DIR)
    args = ap.parse_args(argv)
    n_boot = int(args.n_boot)
    out_dir = os.path.abspath(args.out_dir).replace('\\', '/')
    prod_dir = os.path.abspath(REPORT_DIR).replace('\\', '/')
    if n_boot < 10:
        ap.error('--n-boot 不得小于 10（生产口径为 %d；非默认值只能写入非生产目录）' % N_BOOT_DEFAULT)
    if n_boot != N_BOOT_DEFAULT and out_dir == prod_dir:
        log('拒绝执行：非默认自助次数（%d）不得写入生产目录 %s；请用 --out-dir 指向临时目录' % (n_boot, prod_dir))
        return 3
    out_json = out_dir + '/' + OUT_JSON_NAME
    out_md = out_dir + '/' + OUT_MD_NAME
    started_at = time.strftime('%Y-%m-%d %H:%M:%S')
    try:
        inp = load_inputs()
        inp['regime'] = check_regime(inp)
        X_raw, state, snap = inp['X_raw'], inp['state'], inp['snap']
        X_legit = apply_legality(X_raw, state)
        Xs = apply_winsor(X_legit, state)
        start_year = {f: year_info(snap[np.isfinite(X_legit[:, FEAT_IDX[f]])])[0] for f in FEATS}
        build_coverage_notes(start_year)
        _, date_id = np.unique(snap, return_inverse=True)
        _, code_id = np.unique(inp['code'], return_inverse=True)
        date_id = date_id.astype(np.int64)
        code_id = code_id.astype(np.int64)
        log('离群值处理完成：合法性剔除 %s；缩尾 %d 个非二值特征'
            % (' '.join('%s=%s' % (f, v['n_removed']) for f, v in LEGALITY.items()),
               sum(1 for v in WINSOR.values() if v)))
        ranked, missing, sens = run_r1(Xs, X_legit, X_raw, state, snap, date_id, code_id, n_boot)
        r2 = run_r2(ranked)
        fs = feature_sets(ranked, r2)
        c_pre, c_end, amp, n_rows = load_amplitude(inp['code'], inp['seg_start'], inp['seg_end'])
        inp['amp_info'] = {
            'n_valid_rows_read': n_rows,
            'sha256_of_c_pre_c_end': hashlib.sha256(c_pre.tobytes() + c_end.tobytes()).hexdigest(),
            'n_with_amp': int(np.isfinite(amp).sum()),
            'n_without_pre_start_close': int((~np.isfinite(c_pre)).sum()),
            'n_without_end_close': int((~np.isfinite(c_end)).sum()),
            'n_up_amp_below_20pct': int(((amp < 0.20 - 1e-9) & (state == UP)).sum()),
        }
        log('CT4 段幅度：读取有效行 %s；取到幅度 %s 行' % (f_int(n_rows), f_int(inp['amp_info']['n_with_amp'])))
        r1_by = {r['feature']: r for r in ranked}
        r3, tiers, env_cls = run_r3(Xs, X_raw, state, fs['union'], fs['new_dim_g23456_top3'], r1_by,
                                    inp['industry'], date_id, amp, n_boot, fs)
        r4 = run_r4(Xs, state, snap, tiers, env_cls, inp['industry'], date_id, n_boot)
        chk, ok_pd = self_check_pandas(ranked, n_boot)
        log('自检（pandas 独立重算）：%d/%d 项一致，特征 %s'
            % (chk['n_match'], chk['n_checks'], '、'.join(chk['features'])))
        chk4 = self_check_ct4(inp, c_pre, c_end, amp)
        log('自检（CT4 抽样 SQL 复算）：%d/%d 项一致' % (chk4['n_match'], chk4['n_checks']))
        inp['sens'] = sens
        res = assemble(inp, ranked, missing, r2, r3, r4, chk, chk4, started_at, n_boot)
        md_text = build_md(res)
        json_text = json.dumps(py(res), ensure_ascii=False, indent=1, allow_nan=False) + '\n'
        os.makedirs(out_dir, exist_ok=True)
        write_text(out_json, json_text)
        write_text(out_md, md_text)
        print_summary(res, out_json, out_md)
        all_ok = bool(ok_pd and chk4['all_match'])
        log('完成：%s（%d 字节）；%s（%d 字节）；自检 %s'
            % (out_json, len(json_text.encode('utf-8')), out_md, len(md_text.encode('utf-8')),
               '全部一致' if all_ok else '存在不一致'))
        return 0 if all_ok else 2
    except IntegrityError:
        return 3
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())
