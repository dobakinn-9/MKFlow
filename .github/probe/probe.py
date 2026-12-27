import sys,traceback; sys.path.insert(0,"market-flow")
import numpy as np,pandas as pd,data as dt,ensemble as en,volmodel as vm,analysis as an,ai_extra as ax
from config import KR_LEADERS,US_LEADERS
prices,_,note=dt.load_prices("10y",complete_only=True); print("DATA",note,prices.shape)
def fmt(k): return f"{k['verdict']} n{k['n']} indep{k.get('indep')} gain {k.get('gain',0)*1000:+.2f} [{k.get('lo',0)*1000:+.2f},{k.get('hi',0)*1000:+.2f}] hit {k.get('hit',0):.1f}/{k.get('base_hit',0):.1f}"
def boot(x,L,nb=3000):
    x=np.asarray(x,float); x=x[~np.isnan(x)]; n=len(x); r=np.random.default_rng(7); st=r.integers(0,n,(nb,int(np.ceil(n/L))))
    m=x[(st[:,:,None]+np.arange(L))%n].reshape(nb,-1)[:,:n].mean(1); return x.mean(),*np.percentile(m,[5,95]),n
try:
    for t,mk in (("^KS11","KOSPI"),("^KQ11","KOSDAQ"),("^GSPC",None)):
        fl=None
        if mk:
            try: fl=pd.read_csv(f"market-flow/data/kr/flows_{mk}.csv",parse_dates=["date"]).set_index("date")
            except Exception as e: print("noflow",e)
        r=ax.crash_risk(prices,t,an.flow_score(an.build_factors(prices,t)),fl)
        if not r.get("ok"): print("CRASH",t,r); continue
        H=r["hist"]; y=H["y"]; b=y.expanding(min_periods=100).mean().shift(5); s=H.index>=H.index[-1]-pd.DateOffset(years=5)
        k=en.skill(H["prob"][s],b[s],y[s],5); a=H[s]
        rk=a.prob.rank(); n1=a.y.sum(); n0=len(a)-n1; auc=(rk[a.y==1].sum()-n1*(n1+1)/2)/(n1*n0)
        q=pd.qcut(a.prob.rank(method="first"),5,labels=False)
        print("CRASH",t,H.index[0].date(),fmt(k),f"AUC {auc:.3f} rate {a.y.mean()*100:.1f}% now {r['prob']*100:.1f}% {r['level']} said/was by quintile",[(round(a.prob[q==i].mean()*100,1),round(a.y[q==i].mean()*100,1)) for i in range(5)])
except Exception: traceback.print_exc()
try:
    for t in vm.TARGETS:
        for h in (5,20):
            a=vm.build(prices,t,h); c=vm.build(prices,t,h,500); s=a.index>=a.index[-1]-pd.DateOffset(years=5)
            k=en.skill(c.p[s],a.p[s],a.y[s],h); sc=vm.score(c[s],h); so=vm.score(a[s],h)
            print("VOL",t,h,"new vs old",fmt(k),"| new vs base",fmt(sc["vs_base"]),"| persist",fmt(sc["vs_persist"]),f"| cover {so['cover']:.0f}->{sc['cover']:.0f} iscore {so['iscore']:.2f}->{sc['iscore']:.2f} | now {a.p.iloc[-1]:.2f}->{c.p.iloc[-1]:.2f}",[(x['label'],round(x['said']),round(x['was']),x['n']) for x in sc["calib"]])
except Exception: traceback.print_exc()
try:
    lp,nt=dt.load_leader_prices("10y",complete_only=True); print("LP",nt,lp.shape)
    for m,G,bt in (("KR",KR_LEADERS,"^KS11"),("US",US_LEADERS,"^GSPC")):
        codes=[c for c in lp.columns if (m=="KR")==(str(c).isdigit() and len(str(c))==6)]
        P=lp[codes]; P=P[P.notna().sum(axis=1)>=max(5,len(codes)//3)]
        B=prices[bt].reindex(P.index).ffill()
        m20,m60=P.rolling(20).mean(),P.rolling(60).mean()
        tr=((P>m20)&(P>m60)&(m20>m60)).astype(int)-((P<m20)&(P<m60)&(m20<m60)).astype(int)
        d=P.diff(); up=d.clip(lower=0).ewm(alpha=1/14,adjust=False).mean(); dn=(-d.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean(); rsi=100-100/(1+up/dn)
        rr=(rsi<=25).astype(int)-(rsi>=75).astype(int)
        r20=(P/P.shift(20)-1).sub(B/B.shift(20)-1,axis=0)*100; r60=(P/P.shift(60)-1).sub(B/B.shift(60)-1,axis=0)*100
        rs=((r20>3)&(r60>0)).astype(int)-((r20<-3)&(r60<0)).astype(int)
        S=(tr+rr+rs).where(m60.notna()&P.notna()); F=(P.shift(-20)/P-1)*100
        s=P.index>=P.index[-1]-pd.DateOffset(years=5); S,F=S[s],F[s]
        hi,lo,al=F.where(S>=1).mean(axis=1),F.where(S<=-1).mean(axis=1),F.mean(axis=1)
        for nm,x in (("hi-lo",hi-lo),("hi-all",hi-al),("lo-all",lo-al)): v=boot(x.dropna(),40); print("LEAD",m,len(codes),nm,f"{v[0]:+.2f}%p [{v[1]:+.2f},{v[2]:+.2f}] days {v[3]}")
        ex=F.sub(al,axis=0); print("   by score",{int(k):(round(float(np.nanmean(ex.where(S==k).values)),2),int((S==k).values.sum())) for k in range(-3,4) if (S==k).values.any()})
        z=(hi-lo).dropna(); print("   by year",z.groupby(z.index.year).mean().round(2).to_dict())
except Exception: traceback.print_exc()
sys.exit(0)
