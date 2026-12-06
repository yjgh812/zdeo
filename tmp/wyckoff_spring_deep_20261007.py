# -*- coding: utf-8 -*-
"""补充臂: spring/spring_confirm 按(距20日高点回撤深度)分层, 检验弹簧在哪类位置可用"""
import sqlite3, json
import numpy as np
import pandas as pd

DB = r'D:/zcodesj/data/dragon_quant_qfq.db'
BLOCKS = ['000_','001_','002_','003_','300_','301_','600_','601_','603_','605_']

def limit_rate(code, date):
    if code.startswith(('300','301')):
        return 0.195 if date >= 20200824 else 0.095
    return 0.095

def process(code, df):
    if len(df) < 140: return {}
    o=df['open'].values; h=df['high'].values; l=df['low'].values; c=df['close'].values
    v=df['volume'].values.astype(float); d=df['date'].values
    ma20v=pd.Series(v).rolling(20).mean().shift(1).values
    L20=pd.Series(l).rolling(20).min().shift(1).values
    H20=pd.Series(h).rolling(20).max().shift(1).values
    n=len(df)
    with np.errstate(invalid='ignore',divide='ignore'):
        vr=v/ma20v
    ev={}
    closed=np.where((~np.isnan(L20))&(c<L20))[0]
    for i in closed:
        ok=False
        for j in range(i+1,min(i+4,n)):
            if c[j]>=L20[i]:
                dep=(H20[j]-c[j])/H20[j]
                tag='sc_deep' if dep>0.20 else ('sc_mid' if dep>0.10 else 'sc_shallow')
                ev.setdefault(tag,[]).append(j)
                if vr[i]>=1.5: ev.setdefault(tag+'_loud',[]).append(j)
                ok=True; break
    out={}
    for tag,idxs in ev.items():
        idxs=sorted(idxs); last=-99; keep=[]
        for i in idxs:
            if i-last>=5: keep.append(i); last=i
        recs=[]
        for i in keep:
            e=i+1
            if e>=n: continue
            lim=limit_rate(code,d[e]); prev=c[e-1]
            if prev>0 and o[e]/prev-1>=lim: continue
            entry=o[e]; f={}
            for k in (5,10,20,60):
                if e+k<n: f[k]=c[e+k]/entry-1
            if not f: continue
            stop=None
            for jj in range(e,min(e+61,n)):
                if l[jj]<=entry*0.92: stop=-0.08; break
            recs.append((int(d[i]),f,stop))
        if recs: out[tag]=recs
    return out

if __name__=='__main__':
    con=sqlite3.connect(DB); rows=[]
    for pref in BLOCKS:
        df=pd.read_sql("SELECT code,date,open,high,low,close,volume FROM stock_daily_meta_qfq WHERE code LIKE ? ORDER BY code,date",con,params=(pref+'%',))
        if df.empty: continue
        df['date']=df['date'].astype(int)
        for code,g in df.groupby('code'):
            for tag,recs in process(code,g.reset_index(drop=True)).items():
                for dt,f,stop in recs:
                    rows.append({'arm':tag,'date':dt,**{f'f{k}':f.get(k) for k in (5,10,20,60)},'stop':stop})
    con.close()
    ev=pd.DataFrame(rows); ev['year']=ev['date']//10000
    print(f"{'臂':14s} {'n':>7s} {'med5':>7s} {'med20':>7s} {'med60':>7s} {'win20':>6s} {'净均':>6s}")
    out={}
    for tag,g in ev.groupby('arm'):
        s={'n':int(len(g))}
        for k in (5,10,20,60):
            x=g[f'f{k}'].dropna()
            if len(x):
                s[f'med{k}']=round(float(x.median())*100,2)
                if k==20: s['win20']=round(float((x>0).mean())*100,1)
        net=g.apply(lambda r:r['stop'] if (r['stop'] is not None and r['stop']<0) else (r['f60'] if r['f60'] is not None else np.nan),axis=1).dropna()
        s['net_mean']=round(float(net.mean())*100,2)
        by={}
        for y,gy in g[g['year']>=2016].groupby('year'):
            x=gy['f20'].dropna()
            if len(x): by[int(y)]=f"{round(float(x.median())*100,2)}%(n={len(x)})"
        s['by_year']=by
        out[tag]=s
        print(f"{tag:14s} {s['n']:>7d} {s.get('med5',0):>7.2f} {s.get('med20',0):>7.2f} {s.get('med60',0):>7.2f} {s.get('win20',0):>6.1f} {s.get('net_mean',0):>6.2f}")
    json.dump(out,open(r'D:/zcodesj/tmp/wyckoff_spring_deep_result_20261007.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
