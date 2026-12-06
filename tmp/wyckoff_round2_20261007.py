# -*- coding: utf-8 -*-
"""威科夫第二波实证 20261007: 第一波未检验组件 + 候选甲增强刻画
臂A Test二次测试(spring_confirm池内回踩缩量vs放量) | 臂B ND无需求/NS无供应单bar
臂C BC买入高潮追高 | 臂D 因果定律粗量化(区间宽度×突破后收益单调性)
臂E sc_deep_loud增强: 收回日量能/穿透深度/跌停破位/衰减曲线med1..60/年度容量
口径同第一波: qfq库, PIT, 次日开盘入场, 涨停开盘剔除, -8%止损路径, 5日去重
"""
import sqlite3, json, time
import numpy as np
import pandas as pd

DB = r'D:/zcodesj/data/dragon_quant_qfq.db'
OUT = r'D:/zcodesj/tmp/wyckoff_round2_result_20261007.json'
BLOCKS = ['000_','001_','002_','003_','300_','301_','600_','601_','603_','605_']
FWD_LIST = [1,2,3,5,10,15,20,30,60]

def limit_rate(code, date):
    if code.startswith(('300','301')):
        return 0.195 if date >= 20200824 else 0.095
    return 0.095

def mk_rec(d, i, o, l, c, e, lim_ok, n):
    """事件于i, 入场e=i+1; 返回(fwd dict, stop) 或 None"""
    if e >= n: return None
    prev = c[e-1]
    if prev > 0 and o[e]/prev - 1 >= lim_ok:  # 涨停开盘买不进
        return None
    entry = o[e]
    f = {k: (c[e+k]/entry - 1 if e+k < n else None) for k in FWD_LIST}
    if all(v is None for v in f.values()): return None
    stop = None
    for j in range(e, min(e+61, n)):
        if l[j] <= entry*0.92:
            stop = -0.08; break
    return (int(d[i]), f, stop)

def process(code, df):
    if len(df) < 140: return {}
    o=df['open'].values; h=df['high'].values; l=df['low'].values; c=df['close'].values
    v=df['volume'].values.astype(float); d=df['date'].values
    n=len(df)
    s=pd.Series(c)
    pct=(c/np.roll(c,1)-1)*100; pct[0]=0.0
    ma20v=pd.Series(v).rolling(20).mean().shift(1).values
    L20=pd.Series(l).rolling(20).min().shift(1).values
    H20=pd.Series(h).rolling(20).max().shift(1).values
    H60=pd.Series(h).rolling(60).max().shift(1).values
    L120=pd.Series(l).rolling(120).min().shift(1).values
    H15=pd.Series(h).rolling(15).max().shift(1).values
    L15=pd.Series(l).rolling(15).min().shift(1).values
    A15v=pd.Series(v).rolling(15).mean().shift(1).values
    A60v=pd.Series(v).rolling(60).mean().shift(1).values
    with np.errstate(invalid='ignore',divide='ignore'):
        vr=v/ma20v
    lim=limit_rate(code,int(d[0]))  # 板块口径(创业板用20%判定按逐日date修正)
    events={}  # tag -> list[(i, extra)]
    # --- spring_confirm 池 + Test臂 + sc_deep_loud增强 ---
    closed=np.where((~np.isnan(L20))&(c<L20))[0]
    for i in closed:
        pen=(L20[i]-l[i])/L20[i]
        is_loud = vr[i]>=1.5
        dep=(H20[i]-c[i])/H20[i] if np.isfinite(H20[i]) else 0
        for j in range(i+1,min(i+4,n)):
            if c[j]>=L20[i]:
                # sc_deep_loud 增强: 收回日量能/穿透深度/跌停破位
                if dep>0.20 and is_loud:
                    tag='sdl_revquiet' if vr[j]<=1.0 else 'sdl_revloud'
                    events.setdefault(tag,[]).append((j,None))
                    if pct[i]<=-9.5: events.setdefault('sdl_limitdn',[]).append((j,None))
                # Test臂: 确认后回踩前低附近
                tested=False
                for k in range(j+1,min(j+16,n)):
                    if np.isnan(L20[i]): break
                    if l[k] <= L20[i]*1.05 and l[k] >= L20[i]*0.97:
                        if np.isfinite(vr[k]):
                            if vr[k] <= 0.8: events.setdefault('test_quiet',[]).append((k,None))
                            elif vr[k] >= 1.2: events.setdefault('test_loud',[]).append((k,None))
                        tested=True
                        break
                    if c[k] < L20[i]*0.97: break  # 有效破位, 无Test
                break
    # --- ND/NS 单bar ---
    for i in range(140, n):
        if not np.isfinite(vr[i]) or not np.isfinite(H60[i]): continue
        body=abs(c[i]-o[i])/c[i-1] if c[i-1]>0 else 9
        if c[i]>o[i] and vr[i]<=0.7 and body<=0.01 and c[i]>=H60[i]*0.9:
            events.setdefault('nd',[]).append((i,None))
        if c[i]<o[i] and vr[i]<=0.7 and body<=0.01 and np.isfinite(L120[i]) and c[i]<=L120[i]*1.10:
            events.setdefault('ns',[]).append((i,None))
        # BC追高: 放量大阳后次日开盘买(对照追涨禁令) + 次日冲高回落变体
        if pct[i]>=7.0 and vr[i]>=2.5:
            events.setdefault('bc_chase',[]).append((i,None))
            if i+1<n and h[i+1]>c[i] and c[i+1]<c[i]:
                events.setdefault('bc_reversal',[]).append((i+1,None))
    # --- sos_range + 区间宽度(因果臂) ---
    for i in range(140, n):
        if not (np.isfinite(H15[i]) and np.isfinite(L15[i]) and L15[i]>0
                and np.isfinite(A15v[i]) and np.isfinite(A60v[i]) and A60v[i]>0
                and np.isfinite(vr[i]) and np.isfinite(H20[i])): continue
        width=H15[i]/L15[i]-1
        if width<=0.15 and A15v[i]<0.85*A60v[i] and c[i]>H20[i] and vr[i]>=1.5:
            tier='sos_w1' if width<=0.08 else ('sos_w2' if width<=0.12 else 'sos_w3')
            events.setdefault(tier,[]).append((i,None))
    # 5日去重 + 收益
    out={}
    for tag, items in events.items():
        items=sorted(items, key=lambda x:x[0])
        last=-99; keep=[]
        for (i,_) in items:
            if i-last>=5: keep.append(i); last=i
        recs=[]
        for i in keep:
            lr=limit_rate(code,int(d[i+1])) if i+1<n else lim
            r=mk_rec(d,i,o,l,c,i+1,lr,n)
            if r: recs.append(r)
        if recs: out[tag]=recs
    return out

if __name__=='__main__':
    t0=time.time(); con=sqlite3.connect(DB); rows=[]
    for pref in BLOCKS:
        df=pd.read_sql("SELECT code,date,open,high,low,close,volume FROM stock_daily_meta_qfq WHERE code LIKE ? ORDER BY code,date",con,params=(pref+'%',))
        if df.empty: continue
        df['date']=df['date'].astype(int)
        for code,g in df.groupby('code'):
            for tag,recs in process(code,g.reset_index(drop=True)).items():
                for dt,f,stop in recs:
                    rows.append({'arm':tag,'date':dt,**{f'f{k}':f.get(k) for k in FWD_LIST},'stop':stop})
        print(f'block {pref} done cum={len(rows)} {time.time()-t0:.0f}s',flush=True)
    con.close()
    ev=pd.DataFrame(rows); ev['year']=ev['date']//10000
    print(f"{'臂':16s} {'n':>7s} " + ' '.join(f"{'m'+str(k):>6s}" for k in FWD_LIST) + f" {'win20':>6s} {'净均':>6s}")
    summary={}
    for tag,g in ev.groupby('arm'):
        s={'n':int(len(g))}
        for k in FWD_LIST:
            x=g[f'f{k}'].dropna()
            if len(x): s[f'med{k}']=round(float(x.median())*100,2)
        x20=g['f20'].dropna()
        if len(x20): s['win20']=round(float((x20>0).mean())*100,1)
        net=g.apply(lambda r:r['stop'] if (r['stop'] is not None and r['stop']<0) else (r['f60'] if r['f60'] is not None else np.nan),axis=1).dropna()
        if len(net): s['net_mean']=round(float(net.mean())*100,2)
        by={}
        for y,gy in g[g['year']>=2016].groupby('year'):
            x=gy['f20'].dropna()
            if len(x): by[int(y)]=f"{round(float(x.median())*100,2)}%(n={len(x)})"
        s['by_year']=by
        summary[tag]=s
        print(f"{tag:16s} {s['n']:>7d} " + ' '.join(f"{s.get(f'med{k}',0):>6.2f}" for k in FWD_LIST) + f" {s.get('win20',0):>6.1f} {s.get('net_mean',0):>6.2f}")
    json.dump(summary,open(OUT,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    print(f'total {time.time()-t0:.0f}s -> {OUT}')
