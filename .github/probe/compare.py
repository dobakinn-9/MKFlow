"""종합 확률 섞는 방법 비교 (걷기 검증: 그날 알 수 있던 결과만 사용)."""
import sys, json
sys.path.insert(0, "market-flow")
import numpy as np, pandas as pd
import data as dt, ensemble as en
from sklearn.linear_model import LogisticRegression

prices, _, note = dt.load_prices("10y", complete_only=True)

def capped(w, cap):
    w = w.copy()
    for _ in range(10):
        over = w.clip(lower=cap) - cap
        ex = over.sum(axis=1)
        w = w.clip(upper=cap)
        free = (w < cap) & (w > 0)
        add = free.mul(ex / free.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
        w = w + add * (w > 0)
    return w.div(w.sum(axis=1).replace(0, np.nan), axis=0)

def logit(p): p = p.clip(0.02, 0.98); return np.log(p / (1 - p))

res = {}
for t in ["^GSPC"]:
    for h in [5, 20]:
        e = en.experts(prices, t, h); y = e["_y"]
        print(t, h, len(e), prices[t].dropna().index[-1] if t in prices else "no price")
        if len(e) == 0: continue
        cols = [c for c in e.columns if not c.startswith("_")]
        P = e[cols]
        tune = (e.index >= e.index[-1] - pd.DateOffset(years=5)) & (e.index < e.index[-1] - pd.DateOffset(years=1))
        best = min(en.ETAS, key=lambda k: en.stats(en.hedge(e, h, k)[0][tune], y[tune]).get("brier", 9))
        cur, w = en.hedge(e, h, best)
        M = {"현재(헤지)": cur}
        for cap in (0.35, 0.25):
            wc = capped(w, cap)
            M[f"헤지+상한{int(cap*100)}%"] = (P.fillna(0) * wc).sum(axis=1).where(wc.sum(axis=1) > 0).fillna(P["기본률"])
        M["단순 평균"] = P.mean(axis=1)
        # 최근 250일 성적 상위 5개 평균
        known = ((P.sub(y, axis=0)) ** 2).shift(h)
        roll = known.rolling(250, min_periods=60).mean()
        rk = roll.rank(axis=1, method="first")
        top = rk <= 5
        M["상위5 평균"] = P.where(top).mean(axis=1).fillna(P.mean(axis=1))
        # 걷기 검증 로지스틱 쌓기 (20일마다 다시 학습, 최근 750일, 결과 확정분만)
        X = logit(P).fillna(0.0)
        st = pd.Series(np.nan, index=e.index)
        idx = e.index
        start = idx[idx >= idx[-1] - pd.DateOffset(years=6)][0]
        pos = list(idx).index(start)
        mdl = None
        for i in range(pos, len(idx)):
            if (i - pos) % 20 == 0:
                tr_end = i - h
                lo = max(0, tr_end - 750)
                Xt, yt = X.iloc[lo:tr_end], y.iloc[lo:tr_end]
                ok = yt.notna()
                if ok.sum() > 200 and yt[ok].nunique() == 2:
                    mdl = LogisticRegression(C=0.05, max_iter=500).fit(Xt[ok], yt[ok])
            if mdl is not None:
                st.iloc[i] = mdl.predict_proba(X.iloc[[i]])[0, 1]
        M["쌓기(로지스틱)"] = st
        M["쌓기+헤지 평균"] = (st + cur) / 2
        out = {}
        for pn, m in {"5년": idx >= idx[-1] - pd.DateOffset(years=5), "1년": idx >= idx[-1] - pd.DateOffset(years=1),
                      "3개월": idx >= idx[-1] - pd.DateOffset(months=3)}.items():
            out[pn] = {k: en.stats(v[m], y[m]) for k, v in M.items()}
        # 비중 집중도: 실효 전문가 수 1/Σw²
        out["실효 전문가 수(현재)"] = float((1 / (w.iloc[-250:] ** 2).sum(axis=1)).mean())
        res[f"{t}|{h}"] = out
        print(f"\n=== {t} {h}일 (eta {best}) 실효 전문가 수 {out['실효 전문가 수(현재)']:.1f}")
        for pn in ("5년", "1년", "3개월"):
            print(f"  [{pn}]")
            for k, s in out[pn].items():
                if s.get("hit") is not None:
                    print(f"    {k:14s} 적중 {s['hit']:5.1f}  브라이어 {s['brier']:.4f}  확신 {s['conf_hit'] if s['conf_hit'] is None else round(s['conf_hit'],1)} ({s['conf_share']:.0f}%)")
json.dump(res, open("/tmp/compare.json", "w"), ensure_ascii=False, default=float)
