import sys; sys.path.insert(0,"market-flow")
try:
    import pandas as pd, data as dt, ensemble as en
    prices,_,_=dt.load_prices("10y",complete_only=True)
    for t in ["^KS11","^GSPC"]:
        for h in (5,20):
            e=en.experts(prices,t,h); y=e["_y"]; L=e.index[-1]
            m5=e.index>=L-pd.DateOffset(years=5); m1=e.index>=L-pd.DateOffset(years=1); m3=e.index>=L-pd.DateOffset(months=3); tu=m5&~m1
            print(f"=== {t} {h}")
            b=e["기본률"]
            f=lambda p:" | ".join(f"{n} {s['hit']:.1f} {s['brier']:.4f}" for n,s in (("튜닝",en.stats(p[tu],y[tu])),("1년",en.stats(p[m1],y[m1])),("3개월",en.stats(p[m3],y[m3])),("5년",en.stats(p[m5],y[m5]))))
            print("  base      ",f(b))
            for w in (None,250,500,1000):
                best=min(en.ETAS,key=lambda k:en.stats(en.hedge(e,h,k,w)[0][tu],y[tu]).get("brier",9))
                p,W=en.hedge(e,h,best,w); k=en.skill(p[m5],b[m5],y[m5],h)
                print(f"  gate {str(w):5s} eta{best:4.0f}",f(p),f"| {k['verdict']} {k['gain']*1000:+.1f} [{k['lo']*1000:+.1f},{k['hi']*1000:+.1f}] base비중 {W['기본률'][m5].mean():.2f} 지금 {p.iloc[-1]:.3f}")
            print("  experts vs base (5y):")
            for c in e.columns:
                if c in("_y","기본률"):continue
                q=en.skill(e[c][m5],b[m5],y[m5],h)
                if "gain" in q: print(f"    {c} n={q['n']} hit {q['hit']:.1f} vs {q['base_hit']:.1f} gain {q['gain']*1000:+.1f} [{q['lo']*1000:+.1f},{q['hi']*1000:+.1f}] {q['verdict']}")
except Exception:
    import traceback; traceback.print_exc()
sys.exit(0)
