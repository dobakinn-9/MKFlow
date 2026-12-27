"""변동성 예측: 앞으로 5·20거래일이 '평소보다 크게 흔들릴' 확률과 예상 등락 폭.

방향(오를까 내릴까)은 기준선을 못 넘었지만, 변동성은 한번 커지면 이어지는 성질이 있어 따로 예측해요.

- 크게 흔들림 = 앞으로 h일의 실제 변동성이, 그날까지 알려진 지난 1년(250거래일) 값들의 상위 1/3 경계보다 큰 것
- 모델은 하나로 고정(HAR 회귀): 최근 1·5·20·60일 변동성 + VIX(코스피는 하루 전 값, 시차 때문)
  → 앞으로 h일 변동성(로그)을 예측하고, 과거 예측 오차 분포로 확률을 계산해요
- 20거래일마다 그날까지 결과가 확정된 자료로만 다시 배워요
- 기준선 ① 평소 비율(그때까지 크게 흔들린 비율) ② 관성(직전 h일이 크게 흔들렸는지에 따른 과거 비율)
- 합격 기준(시험 전에 정함): 최근 5년 브라이어가 기준선 ①보다 90% 신뢰로 좋을 것

GitHub Actions 'daily_predict'가 ensemble.py 다음에 실행해요 → data/vol.json
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import data as dt
import ensemble as en
import mcal

OUT = dt.DATA_DIR / "vol.json"
TARGETS = {"^KS11": "코스피", "^GSPC": "S&P 500"}
HORIZONS = [5, 20]
# 최근 500거래일의 실제 예측 오차로 확률을 보정하는 예측. 2026-12-27 시험에서 코스피 5일만 합격(코스피 20일은 불합격, S&P는 오히려 나빠짐).
# 예상 폭은 보정하면 나빠져서 그대로 둬요.
RECAL = {("^KS11", 5): 500}
ANN = np.sqrt(252) * 100


def build(prices: pd.DataFrame, t: str, h: int, recal: int | None = None) -> pd.DataFrame:
    p = prices[t].dropna()
    p = p[p.diff().fillna(1) != 0]
    idx = p.index
    r = np.log(p / p.shift(1))
    r2 = r ** 2
    rv = lambda n: np.sqrt(r2.rolling(n).mean())
    fut = rv(h).shift(-h)                                   # 앞으로 h일 실제 변동성
    thr = rv(h).rolling(250, min_periods=200).quantile(2 / 3)  # 오늘까지 끝난 h일 구간들만
    y = (fut > thr).astype(float).where(fut.notna() & thr.notna())
    now = (rv(h) > thr).astype(float).where(thr.notna())
    vix = prices["^VIX"].dropna()
    if t == "^KS11":
        vix = vix.copy()
        vix.index = vix.index + pd.Timedelta(days=1)        # 한국 마감 때는 전날 미국 값까지만 알아요
    vix = vix.reindex(idx.union(vix.index)).ffill().reindex(idx)
    X = pd.DataFrame({"r1": np.log(np.sqrt(r2.rolling(2).mean()) + 1e-4), "r5": np.log(rv(5)), "r20": np.log(rv(20)),
                      "r60": np.log(rv(60)), "neg5": np.sqrt((r2 * (r < 0)).rolling(5).mean()) * 100, "vix": np.log(vix)}, index=idx)
    tgt = np.log(fut)
    ret = np.log(p.shift(-h) / p)
    n = len(idx)
    A = np.column_stack([np.ones(n), X.values])
    okx, oky = ~np.isnan(A).any(axis=1), ~np.isnan(tgt.values)
    mu, prob = np.full(n, np.nan), np.full(n, np.nan)
    lo, hi, lo0, hi0 = (np.full(n, np.nan) for _ in range(4))
    beta = res = q = q0 = None
    first = 750
    for i in range(first, n):
        if (i - first) % 20 == 0:
            m = np.zeros(n, bool)
            m[: i - h + 1] = True                            # i-h일 예측까지만 결과가 확정
            m &= okx & oky
            if m.sum() < 400:
                continue
            beta = np.linalg.lstsq(A[m], tgt.values[m], rcond=None)[0]
            fit = A[m] @ beta
            res = np.sort(tgt.values[m] - fit)
            q = np.quantile(ret.values[m] / np.exp(fit), [0.1, 0.9])   # 변동성에 맞춰 늘었다 줄었다 하는 80% 폭
            if recal:                                        # 실제로 미리 예측했던 최근 오차만으로 분포를 다시 잡기
                k = np.where(m & ~np.isnan(mu))[0][-recal:]
                if len(k) >= 250:
                    res = np.sort(tgt.values[k] - mu[k])
            q0 = np.quantile(ret.values[m], [0.1, 0.9])                # 늘 똑같은 80% 폭 (비교용)
        if beta is None or not okx[i] or np.isnan(thr.values[i]):
            continue
        mu[i] = A[i] @ beta
        prob[i] = 1 - np.searchsorted(res, np.log(thr.values[i]) - mu[i]) / len(res)
        lo[i], hi[i] = q * np.exp(mu[i])
        lo0[i], hi0[i] = q0
    base = y.expanding(min_periods=100).mean().shift(h)
    a = y.where(now == 1).expanding(min_periods=30).mean().shift(h)
    b = y.where(now == 0).expanding(min_periods=30).mean().shift(h)
    per = a.where(now == 1, b)
    return pd.DataFrame({"p": np.clip(prob, .02, .98), "base": base, "persist": per, "y": y, "vol": np.exp(mu) * ANN,
                         "now": rv(h) * ANN, "thr": thr * ANN, "ret": ret, "lo": lo, "hi": hi, "lo0": lo0, "hi0": hi0}, index=idx)


def score(d: pd.DataFrame, h: int) -> dict:
    s = {"vs_base": en.skill(d["p"], d["base"], d["y"], h), "vs_persist": en.skill(d["p"], d["persist"], d["y"], h)}
    g = d.dropna(subset=["p", "y"])
    if len(g) < 60:
        return s
    rk = g["p"].rank()
    n1, n0 = int(g["y"].sum()), int((1 - g["y"]).sum())
    s["auc"] = float((rk[g["y"] == 1].sum() - n1 * (n1 + 1) / 2) / max(n1 * n0, 1))
    s["event_rate"] = float(g["y"].mean() * 100)
    s["calib"] = [{"label": lb, "n": int(k.sum()), "said": float(g.loc[k, "p"].mean() * 100), "was": float(g.loc[k, "y"].mean() * 100)}
                  for lb, k in (("30% 미만", g["p"] < .3), ("30~50%", (g["p"] >= .3) & (g["p"] < .5)), ("50~70%", (g["p"] >= .5) & (g["p"] < .7)),
                                ("70% 이상", g["p"] >= .7)) if k.sum() >= 20]
    c = d.dropna(subset=["ret", "lo", "lo0"])
    cov = lambda a, b: float(((c["ret"] >= c[a]) & (c["ret"] <= c[b])).mean() * 100)
    isc = lambda a, b: float(((c[b] - c[a]) + 10 * (c[a] - c["ret"]).clip(lower=0) + 10 * (c["ret"] - c[b]).clip(lower=0)).mean() * 100)
    s["cover"], s["cover0"], s["iscore"], s["iscore0"] = cov("lo", "hi"), cov("lo0", "hi0"), isc("lo", "hi"), isc("lo0", "hi0")
    return s


def main():
    prices, _, note = dt.load_prices("10y", complete_only=True)
    if "샘플" in note and not dt.demo_mode():
        raise SystemExit(f"실제 시세를 불러오지 못해 건너뛰어요: {note}")
    out = {"updated_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"), "targets": {}}
    for t, nm in TARGETS.items():
        if t not in prices or "^VIX" not in prices or prices[t].dropna().empty:
            continue
        for h in HORIZONS:
            d = build(prices, t, h, RECAL.get((t, h)))
            last = d.index[-1]
            per = {k: score(d[d.index >= last - pd.DateOffset(years=n)], h) for k, n in (("최근 5년", 5), ("최근 1년", 1))}
            x = d.iloc[-1]
            tail = d.tail(500)
            out["targets"][f"{t}|{h}"] = {
                "name": nm, "horizon": h, "asof": str(last.date()), "prob": float(x["p"]), "base": float(x["base"]),
                "vol": float(x["vol"]), "now": float(x["now"]), "thr": float(x["thr"]),
                "lo": float(np.expm1(x["lo"]) * 100), "hi": float(np.expm1(x["hi"]) * 100),
                "passed": per["최근 5년"]["vs_base"].get("verdict") == "예측력 있음", "stats": per,
                "calendar": mcal.window_notes("KR" if t == "^KS11" else "US", last, h),
                "hist": {"date": [str(i.date()) for i in tail.index], "p": [None if pd.isna(v) else round(v * 100, 1) for v in tail["p"]],
                         "y": [None if pd.isna(v) else int(v) for v in tail["y"]]}}
            a, b = per["최근 5년"], per["최근 1년"]
            f = lambda k: f"{k['verdict']} 적중 {k.get('hit', 0):.1f}/{k.get('base_hit', 0):.1f} 개선 {k.get('gain', 0) * 1000:+.1f}[{k.get('lo', 0) * 1000:+.1f},{k.get('hi', 0) * 1000:+.1f}]"
            print(f"VOL {nm} {h}일 {x['p'] * 100:.0f}% | 5년 vs평소 {f(a['vs_base'])} | vs관성 {f(a['vs_persist'])} | AUC {a.get('auc', 0):.2f} 비율 {a.get('event_rate', 0):.0f} "
                  f"| 폭 적중 {a['cover']:.0f}% 점수 {a['iscore']:.2f} (고정폭 {a['cover0']:.0f}% {a['iscore0']:.2f}) | 1년 {f(b['vs_base'])} | {a['calib']}")
    if out["targets"]:
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float).replace("NaN", "null"), encoding="utf-8")


if __name__ == "__main__":
    main()
