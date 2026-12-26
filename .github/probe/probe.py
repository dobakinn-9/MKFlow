import sys
sys.path.insert(0, "market-flow")
import pandas as pd, numpy as np
try:
    import data as dt, ensemble as en
    prices, _, _ = dt.load_prices("10y", complete_only=True)
    for t in ["^KS11", "^GSPC"]:
        for h in [5, 20]:
            e = en.experts(prices, t, h); y = e["_y"]
            if len(e) == 0: continue
            idx = e.index
            m5 = idx >= idx[-1] - pd.DateOffset(years=5); m1 = idx >= idx[-1] - pd.DateOffset(years=1)
            tune = m5 & ~m1
            print(f"=== {t} {h}일")
            for W in (120, 250, 500, 750):
                en.WINDOW = W
                best = min(en.ETAS, key=lambda k: en.stats(en.hedge(e, h, k)[0][tune], y[tune]).get("brier", 9))
                p, w = en.hedge(e, h, best)
                a, b = en.stats(p[m5], y[m5]), en.stats(p[m1], y[m1])
                print(f"   W={W:3d} eta={best:4.1f} | 5년 {a['hit']:.1f} {a['brier']:.4f} | 1년 {b['hit']:.1f} {b['brier']:.4f} | 튜닝구간 {en.stats(p[tune], y[tune])['brier']:.4f}")
            en.WINDOW = 120
except Exception:
    import traceback; traceback.print_exc()
sys.exit(0)
