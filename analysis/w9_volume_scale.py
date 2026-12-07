# -*- coding: utf-8 -*-
"""w9_volume_scale.py -- 量能标尺三方案对比(W9, 2026-12-07, 冠军组=深跌<=-40%+RS60池内前10%)。
核验外部"量能标尺"框架三主张:
  A 六级固定比值标尺(当日量/20日均量) -> 成立, 温和/显著档右尾最强, 天量>3.0最差(见顶)
  B 120日分位标尺更稳健 -> 成立, 85-95%带触+20%=42.7%/+50%=13.7%/MFE27.3 优于固定最优档 -> 已采纳进V3.2
  C 大盘量比校准(个股VR/大盘VR>1才有效) -> 证伪: 弱于大盘<0.8组右尾反而最好(缩量蓄势)
严尺: 月频截面/次日收盘入场/60日MFE/剔ST银行30元。
"""
import sqlite3,time
import numpy as np,pandas as pd
QFQ=r"D:/workbuddyspace/factor_engine/data/dragon_quant_qfq.db";MAIN=r"D:/workbuddyspace/factor_engine/data/dragon_quant.db"
ST=r"D:/zcodesj/data/st_history.db";IND=r"D:/zcodesj/data/industry_group_map_snapshot.db";BM=r"D:/zcodesj/data/candidate_rank_benchmark.parquet"
con=sqlite3.connect("file:%s?mode=ro"%QFQ,uri=True)
q=pd.read_sql("SELECT date,code,close,amount FROM stock_daily_meta_qfq WHERE date>='20150101' AND (code LIKE '00%%' OR code LIKE '30%%' OR code LIKE '60%%')",con);con.close()
con=sqlite3.connect("file:%s?mode=ro"%MAIN,uri=True);info=pd.read_sql("SELECT code,name FROM stock_info",con);con.close()
con=sqlite3.connect("file:%s?mode=ro"%ST,uri=True);st=pd.read_sql("SELECT code,date FROM st_daily_v2 WHERE is_st=1",con);con.close()
con=sqlite3.connect("file:%s?mode=ro"%IND,uri=True);ind=dict(pd.read_sql("SELECT code,l1 FROM l1_member",con).itertuples(index=False,name=None));con.close()
q["date"]=q.date.astype(str);q["code"]=q.code.astype(str).str.zfill(6)
stset=set(zip(st.code.astype(str).str.zfill(6),st.date.astype(str)));nmap=dict(zip(info.code.astype(str).str.zfill(6),info.name))
q=q[q.close>0].drop_duplicates(["code","date"]).sort_values(["code","date"])
pv=q.pivot_table(index="date",columns="code",values="close",aggfunc="last").sort_index().astype("float32")
av=q.pivot_table(index="date",columns="code",values="amount",aggfunc="last").reindex(pv.index,columns=pv.columns).astype("float32")
dates=list(pv.index);n=len(dates);P=pv.values
ma250=pv.rolling(250,min_periods=250).mean();low250=pv.rolling(250,min_periods=200).min()
hi500p=pv.rolling(500,min_periods=400).max().shift(1);low500=pv.rolling(500,min_periods=400).min()
am20=av.rolling(20,min_periods=20).mean();am250=av.rolling(250,min_periods=250).mean();shrink=am20/am250.replace(0,np.nan)
hi250p=pv.rolling(250,min_periods=200).max().shift(1);pos250=(pv-low250)/(hi250p-low250)
vr20=av/am20.replace(0,np.nan);vrq=vr20.rolling(120,min_periods=100).rank(pct=True)
mv20=av.mean(axis=1);mvr=mv20/mv20.rolling(20,min_periods=20).mean();relvr=vr20.div(mvr,axis=0)
bm=pd.read_parquet(BM);bm["date"]=bm.date.astype(str);bm=bm.sort_values("date").set_index("date")["ret"].reindex(dates).fillna(0);midx=(1+bm).cumprod()
rs60=(pv/pv.shift(60)-1).sub(midx/midx.shift(60)-1,axis=0)
base=((pos250<=0.7)&low250.shift(40).notna()&(low250>=low250.shift(40))&(shrink<=0.8)&(pv/hi500p-1<=-0.4)&(pv/low500-1<=0.5)&(pv<=30)&pv.notna()).fillna(False)
sample=[i for i in range(500,n-61) if i==n-1 or dates[i+1][:6]!=dates[i][:6]]
B=base.values;rows=[]
for i in sample:
    cands=np.where(B[i])[0]
    if len(cands)<10:continue
    r60=rs60.values[i][cands];v=np.isfinite(r60)
    if v.sum()<10:continue
    o=np.argsort(r60[v]);ranks=np.empty(v.sum(),int);ranks[o]=np.arange(v.sum());pct=ranks/max(v.sum()-1,1);cv=cands[v]
    mvr_i=float(mvr.iloc[i]) if np.isfinite(mvr.iloc[i]) else np.nan
    for ri,j in enumerate(cv):
        c=pv.columns[j]
        if (c,dates[i]) in stset or "ST" in str(nmap.get(c,"")).upper() or str(ind.get(c,""))=="银行":continue
        if not(pct[ri]>=0.90):continue
        e0=i+1
        if e0+60>=n:continue
        entry=P[e0,j]
        if not np.isfinite(entry) or entry<=0:continue
        win=P[e0+1:e0+61,j];win=win[np.isfinite(win)]
        if len(win)<20:continue
        mfe=(win.max()/entry-1)*100
        a=float(vr20.values[i][j]);b=float(vrq.values[i][j])
        c_=float(relvr.values[i][j]/mvr_i) if (np.isfinite(relvr.values[i][j]) and mvr_i and mvr_i>0) else np.nan
        rows.append((a,b,c_,mfe))
df=pd.DataFrame(rows,columns=["vr20","vrq","relvr","mfe"])
df.to_csv(r"D:/zcodesj/data/w9_volume_scale.csv",index=False,encoding="utf-8-sig")
def rep(lab,s):
    if len(s)<50:print("  %-18s n=%d 少"%(lab,len(s)));return
    print("  %-18s n=%-5d 触+20:%4.1f%% 触+30:%4.1f%% 触+50:%4.1f%% MFE均%5.1f"%(lab,len(s),(s.mfe>=20).mean()*100,(s.mfe>=30).mean()*100,(s.mfe>=50).mean()*100,s.mfe.mean()))
print("冠军组事件:",len(df))
print("=== A 固定比值六级 ===")
for lo,hi,l in [(0,0.6,"地量<0.6"),(0.6,0.9,"缩量0.6-0.9"),(0.9,1.2,"平量0.9-1.2"),(1.2,1.8,"温和1.2-1.8"),(1.8,3.0,"显著1.8-3.0"),(3.0,99,"天量>3.0")]:
    rep(l,df[(df.vr20>=lo)&(df.vr20<hi)])
print("=== B 120日分位 ===")
for lo,hi,l in [(0,0.10,"地量0-10%"),(0.10,0.30,"缩量10-30%"),(0.30,0.70,"平量30-70%"),(0.70,0.85,"温和70-85%"),(0.85,0.95,"显著85-95%"),(0.95,1.01,"天量95-100%")]:
    rep(l,df[(df.vrq>=lo)&(df.vrq<hi)])
print("=== C 大盘校准 ===")
for lo,hi,l in [(0,0.8,"弱于大盘<0.8"),(0.8,1.0,"同步0.8-1.0"),(1.0,1.5,"强于1.0-1.5"),(1.5,99,"远强>1.5")]:
    rep(l,df[(df.relvr>=lo)&(df.relvr<hi)])
