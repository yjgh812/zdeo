# -*- coding: utf-8 -*-
"""只读排查 (2026-11-28): 模拟盘卖法对照里的"同期全市场"一栏, 校验员复现不了 —— 用三种口径重建基准指数, 定位差异来源. 只读, 只打印."""
import sys, sqlite3
import numpy as np, pandas as pd
sys.path.insert(0, r"C:\Users\Administrator\AppData\Local\Temp")
from law_exit_lib import load_qfq, IDENT
tr = pd.read_pickle(r"C:\Users\Administrator\AppData\Local\Temp\law_paper_buys.pkl"); codes = sorted(tr['code'].unique())
ci = sqlite3.connect("file:%s?mode=ro" % IDENT, uri=True)
allc = [str(r[0]) for r in ci.execute("select code from stock_info where lower(trim(instrument_type))='stock'")]; ci.close()
samp_mine = sorted(set(pd.Series(allc).sample(n=800, random_state=20261128)) | set(codes))
samp_pure = sorted(set(pd.Series(allc).sample(n=800, random_state=20261128)))
def index(codes_):
    s = load_qfq(codes_, start="20260601"); CAL = pd.DatetimeIndex(s['date'].unique()).sort_values()
    s['r'] = s.groupby('code')['close'].pct_change(); s['cp'] = CAL.searchsorted(s['date'].values)
    daily = s.dropna(subset=['r']).groupby('cp')['r'].mean().reindex(range(len(CAL))).fillna(0.0)
    return CAL, (1 + daily).cumprod().to_numpy(), s.groupby('cp').size()
res = {}
for nm, cs in (('模拟盘对照脚本原口径 (800 随机样本 并上 模拟盘买过的代码)', samp_mine), ('纯 800 随机样本', samp_pure), ('身份表全部股票等权', sorted(allc))):
    CAL, IDX, nper = index(cs); res[nm] = (CAL, IDX)
    out = []
    for d0 in ('2026-08-27', '2026-09-25', '2026-10-29'):
        k = CAL.searchsorted(pd.Timestamp(d0))
        for H in (20, 60):
            out.append('%s+%d: %+.2f%%' % (d0, H, (IDX[min(k + H, len(IDX) - 1)] / IDX[k] - 1) * 100))
    print(f"{nm} [{len(cs):,} 个代码; 每日入样中位 {int(nper.median())}] | " + " ; ".join(out))
# 对每笔 (窗口完整的) 买入, 三种口径下的"同期全市场"均值
buys = tr.drop_duplicates(['code', 'd'])[['code', 'd']]
rows = []
for nm, (CAL, IDX) in res.items():
    for H in (20, 60):
        v = []
        for c, d in zip(buys['code'], buys['d']):
            g = load_qfq([c], start="20260601")
            if g.empty: continue
            dd = g['date'].values; k = np.flatnonzero(dd == np.datetime64(d))
            if not len(k) or k[0] + H > len(dd) - 1: continue
            kk = CAL.searchsorted(dd[k[0]])
            if kk + H < len(IDX): v.append(IDX[kk + H] / IDX[kk] - 1)
        rows.append({'口径': nm, '持有期': H, '笔数': len(v), '同期全市场平均%': np.mean(v) * 100})
print(pd.DataFrame(rows).pivot(index='口径', columns='持有期', values=['笔数', '同期全市场平均%']).round(2).to_string())
