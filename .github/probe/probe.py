import sys, traceback
sys.path.insert(0, "market-flow")


def main():
    import numpy as np, pandas as pd
    import data as dt, ensemble as en
    prices, _, note = dt.load_prices("10y", complete_only=True)
    print("NOTE", note, prices.shape, prices.index[0].date(), prices.index[-1].date())
    if "샘플" in note:
        print("STOP 실제 시세 없음"); return
    t, h, cut = "^GSPC", 5, np.log(0.97)
    p = prices[t].dropna(); p = p[p.diff().fillna(1) != 0]; idx = p.index; n = len(idx)
    r = np.log(p / p.shift(1)); r2 = r ** 2
    rv = lambda k: np.sqrt(r2.rolling(k).mean())
    vix = prices["^VIX"].dropna(); vix = vix.reindex(idx.union(vix.index)).ffill().reindex(idx)
    X = pd.DataFrame({"r1": np.log(np.sqrt(r2.rolling(2).mean()) + 1e-4), "r5": np.log(rv(5)), "r20": np.log(rv(20)),
                      "r60": np.log(rv(60)), "neg5": np.sqrt((r2 * (r < 0)).rolling(5).mean()) * 100, "vix": np.log(vix)}, index=idx)
    tgt = np.log(rv(h).shift(-h)).values
    mn = pd.concat([np.log(p.shift(-k) / p) for k in range(1, h + 1)], axis=1).min(axis=1).where(p.shift(-h).notna())
    y = (mn <= cut).astype(float).where(mn.notna())
    A = np.column_stack([np.ones(n), X.values])
    okx = ~np.isnan(A).any(axis=1); oky = ~np.isnan(tgt) & mn.notna().values
    prob = np.full(n, np.nan); beta = z = None
    for i in range(750, n):
        if (i - 750) % 20 == 0:
            m = np.zeros(n, bool); m[: i - h + 1] = True; m &= okx & oky
            if m.sum() >= 400:
                beta = np.linalg.lstsq(A[m], tgt[m], rcond=None)[0]
                z = np.sort(mn.values[m] / np.exp(A[m] @ beta))
        if beta is None or not okx[i]:
            continue
        prob[i] = np.searchsorted(z, cut / np.exp(A[i] @ beta), side="right") / len(z)
    d = pd.DataFrame({"p": np.clip(prob, .005, .98), "base": y.expanding(min_periods=100).mean().shift(h), "y": y}, index=idx)
    f = lambda s: {k: (round(v * 1000, 2) if k in ("gain", "lo", "hi") else v) for k, v in s.items()}

    def auc(g, c):
        rk = g[c].rank(); a = g["y"] == 1; n1, n0 = a.sum(), (~a).sum()
        return (rk[a].sum() - n1 * (n1 + 1) / 2) / max(n1 * n0, 1)
    for yr in (5, 1):
        w = d[d.index >= idx[-1] - pd.DateOffset(years=yr)]
        g = w.dropna()
        ev = (g["y"].diff() == 1).sum()
        print(f"RESULT {yr}y", f(en.skill(w["p"], w["base"], w["y"], h)), "AUC", round(auc(g, "p"), 3), "rate", round(g["y"].mean(), 4),
              "meanp", round(g["p"].mean(), 4), "meanbase", round(g["base"].mean(), 4), "episodes", ev,
              "brier", round(((g.p - g.y) ** 2).mean(), 5), round(((g.base - g.y) ** 2).mean(), 5))
        if yr == 5:
            for a, b in ((0, .05), (.05, .1), (.1, .2), (.2, .4), (.4, 1)):
                k = g[(g.p >= a) & (g.p < b)]
                if len(k): print("  CAL", a, b, len(k), round(k.p.mean(), 3), round(k.y.mean(), 3))
            for yy, k in g.groupby(g.index.year):
                print("  YEAR", yy, len(k), round((((k.base - k.y) ** 2) - ((k.p - k.y) ** 2)).mean() * 1000, 2), round(k.y.mean(), 3))
    print("LAST", idx[-1].date(), d["p"].iloc[-1], d["base"].iloc[-1], flush=True)
    import ai_extra as ax, analysis as an
    c = ax.crash_risk(prices, t, an.flow_score(an.build_factors(prices, t)), None)
    if c.get("ok"):
        j = d.join(c["hist"]["prob"].rename("app"), how="left")
        w = j[j.index >= idx[-1] - pd.DateOffset(years=5)]
        print("REF vs app", f(en.skill(w["p"], w["app"], w["y"], h)))
        g = w.dropna(); print("REF AUC app", round(auc(g, "app"), 3), "new", round(auc(g, "p"), 3))
    print("DONE")


try:
    main()
except BaseException:
    traceback.print_exc(file=sys.stdout)
sys.exit(0)
