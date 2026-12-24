"""대장주 AI 예측: 분야별 대장주마다 '5거래일·20거래일 뒤 오를 확률'을 계산하고 기록·채점해요.

GitHub Actions가 평일 하루 2번 실행해요 (.github/workflows/daily_predict.yml, tracker.py 다음).
직접 실행:  cd market-flow && python leaders.py

방법
- 한국 대장주 43개 / 미국 대장주 12개를 시장별로 '한 모델'에 모아 학습해요(종목이 많을수록 패턴이 안정적).
- 특성: 종목 수익률·이동평균 거리·RSI·변동성·52주 고점 거리·지수 대비 상대강도 + 지수 흐름 +
        시장 환경(위험선호 게이지·연준 순유동성) + 반도체·환율·VIX
- 최근 데이터에 더 큰 가중치(반감기 약 1년), 로지스틱 회귀 + 그래디언트 부스팅 평균
- 정직한 성적: 최근 1년을 떼어 두고 그 전 데이터로만 학습해 맞혀 본 결과를 함께 저장해요.

저장 파일
- data/leaders_latest.csv : 종목별 최신 지표와 예측 확률 (앱이 읽어요)
- data/leaders_pred.csv   : 매일 예측 기록과 채점 결과 (성장 기록)
- data/leaders_model.json : 시장·기간별 모델 검증 성적
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import analysis as an
import data as dt
import ml

LATEST_FILE = dt.DATA_DIR / "leaders_latest.csv"
PRED_FILE = dt.DATA_DIR / "leaders_pred.csv"
MODEL_FILE = dt.DATA_DIR / "leaders_model.json"
HORIZONS = [5, 20]
BENCH = {"KR": "^KS11", "US": "^GSPC"}
FX = {"KR": "KRW=X", "US": "DX-Y.NYB"}
PRED_COLS = ["asof", "market", "sector", "code", "name", "kind", "horizon", "p_lr", "p_gb", "prob", "price", "bench_price",
             "due_price", "ret_pct", "actual_up", "hit", "graded_on"]
KINDS = {"y": "abs", "r": "rel"}  # y: 오를 확률, r: 지수보다 강할 확률


def _pct(s, n):
    return s / s.shift(n) - 1


def stock_features(px: pd.Series, bench: pd.Series, ctx: pd.DataFrame, prices: pd.DataFrame, market: str) -> pd.DataFrame:
    p = px.dropna()
    p = p[p.diff().fillna(1) != 0] if len(p) > 300 else p  # 거래 정지·휴장으로 채워진 날 제외
    b = bench.reindex(p.index).ffill()
    f = pd.DataFrame(index=p.index)
    f["ret5"], f["ret20"], f["ret60"] = _pct(p, 5), _pct(p, 20), _pct(p, 60)
    ma20, ma60 = p.rolling(20).mean(), p.rolling(60).mean()
    f["ma20_gap"], f["ma60_gap"], f["ma_cross"] = p / ma20 - 1, p / ma60 - 1, ma20 / ma60 - 1
    f["rsi"] = an.rsi(p) / 100
    f["rvol"] = an.realized_vol(p) / 100
    f["high52_gap"] = p / p.rolling(252, min_periods=120).max() - 1
    f["rs20"], f["rs60"] = f["ret20"] - _pct(b, 20), f["ret60"] - _pct(b, 60)
    f["b_ret20"], f["b_ma60_gap"] = _pct(b, 20), b / b.rolling(60).mean() - 1
    for c in ctx.columns:
        f[c] = ctx[c].reindex(p.index).ffill()
    for t, nm in (("^SOX", "sox_ch"), (FX[market], "fx_ch")):
        if t in prices:
            f[nm] = _pct(prices[t].reindex(p.index).ffill(), 20)
    if "^VIX" in prices:
        f["vix"] = prices["^VIX"].reindex(p.index).ffill() / 100
    return f.replace([np.inf, -np.inf], np.nan)


def build_panel(lp: pd.DataFrame, prices: pd.DataFrame, market: str, uni: list[dict]) -> pd.DataFrame:
    ctx = ml.market_context(prices)
    bench = prices[BENCH[market]]
    rows = []
    for u in uni:
        if u["market"] != market or u["code"] not in lp:
            continue
        f = stock_features(lp[u["code"]], bench, ctx, prices, market)
        p = lp[u["code"]].reindex(f.index)
        b = bench.reindex(f.index).ffill()
        for h in HORIZONS:
            fr, br = p.shift(-h) / p - 1, b.shift(-h) / b - 1
            f[f"y{h}"] = (fr > 0).astype(float).where(p.shift(-h).notna())
            f[f"r{h}"] = (fr > br).astype(float).where(p.shift(-h).notna() & b.shift(-h).notna())
        f["bench"] = b
        f["price"] = p
        f["code"] = u["code"]
        rows.append(f)
    return pd.concat(rows) if rows else pd.DataFrame()


def feat_cols(panel: pd.DataFrame) -> list[str]:
    skip = {"y5", "y20", "r5", "r20", "price", "code", "bench"}
    return [c for c in panel.columns if c not in skip and panel[c].notna().mean() > 0.6]


def _fit(train: pd.DataFrame, cols, h, tgt="y"):
    train = train.sort_index()
    X, y = train[cols].values, train[f"{tgt}{h}"].values
    # 날짜 기준 최근 가중치 (같은 날 여러 종목은 같은 가중치)
    days = (train.index.max() - train.index).days.values
    sw = 0.5 ** (days / (ml.HALF_LIFE * 365 / 252))
    lr, gb = ml._models()
    lr.fit(X, y, logisticregression__sample_weight=sw)
    gb.fit(X, y, sample_weight=sw)
    return lr, gb


def holdout(panel, cols, h, tgt="y") -> dict:
    """최근 1년(250거래일)을 떼어 두고 그 전으로만 학습해 맞혀 본 성적."""
    d = panel.dropna(subset=cols + [f"{tgt}{h}"])
    dates = np.sort(d.index.unique())
    if len(dates) < 600:
        return {}
    cut = dates[-250]
    tr = d[d.index < cut - pd.Timedelta(days=int(h * 1.5))]
    te = d[d.index >= cut]
    lr, gb = _fit(tr, cols, h, tgt)
    p = 0.5 * lr.predict_proba(te[cols].values)[:, 1] + 0.5 * gb.predict_proba(te[cols].values)[:, 1]
    y = te[f"{tgt}{h}"].values
    from sklearn.metrics import roc_auc_score
    base = float(y.mean())
    # 상위 20% 확률 종목의 실제 상승 비율 (종목 고르기에 쓸모 있는지)
    top = p >= np.quantile(p, 0.8)
    return {"hit": float(((p > 0.5) == (y == 1)).mean() * 100), "naive": float(max(base, 1 - base) * 100),
            "base_up": base * 100, "auc": float(roc_auc_score(y, p)), "n": int(len(te)),
            "top20_up": float(y[top].mean() * 100), "bottom20_up": float(y[p <= np.quantile(p, 0.2)].mean() * 100),
            "from": str(pd.Timestamp(cut).date())}


def predict_latest(panel, cols, h, market, tgt="y") -> pd.DataFrame:
    lab = panel.dropna(subset=cols + [f"{tgt}{h}"])
    lr, gb = _fit(lab, cols, h, tgt)
    last = panel.dropna(subset=cols).groupby("code").tail(1)
    X = last[cols].values
    return pd.DataFrame({"code": last["code"].values, "asof": last.index, f"{tgt}_lr{h}": lr.predict_proba(X)[:, 1],
                         f"{tgt}_gb{h}": gb.predict_proba(X)[:, 1]})


def grade(log: pd.DataFrame, lp: pd.DataFrame, prices: pd.DataFrame | None = None) -> tuple[pd.DataFrame, int]:
    n = 0
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # 이미 채점한 줄도 매번 다시 계산해요: 기준 가격을 '그날 종가(수정주가)'로 통일해서,
    # 장중에 기록된 줄(예약 실행 지연)과 배당락 영향을 모두 바로잡기 위해서예요. 결과가 같으면 그대로예요.
    for i, r in log.iterrows():
        if r["code"] not in lp:
            continue
        s = lp[r["code"]].dropna()
        s = s[s.diff().fillna(1) != 0]
        after = s[s.index > pd.Timestamp(r["asof"])]
        if len(after) < int(r["horizon"]):
            continue
        due_day = after.index[int(r["horizon"]) - 1]
        due = float(after.iloc[int(r["horizon"]) - 1])
        # 배당락 보정: 시세는 배당을 반영해 과거 가격까지 고친 값(수정주가)이라, 기록해 둔 그날 가격 대신
        # 같은 수정주가의 그날 값과 비교해요. 그래야 배당락으로 빠진 만큼을 '하락'으로 잘못 채점하지 않아요.
        before = s[s.index <= pd.Timestamp(r["asof"])]
        base = float(before.iloc[-1]) if len(before) and abs(float(before.iloc[-1]) / r["price"] - 1) < 0.15 else float(r["price"])
        up = float(due > base)
        if r.get("kind") == "rel":
            if prices is None or pd.isna(r.get("bench_price")):
                continue
            bm = prices[BENCH[r["market"]]].dropna()
            bm = bm[bm.diff().fillna(1) != 0]
            bd = bm[bm.index <= due_day]
            b0 = bm[bm.index <= pd.Timestamp(r["asof"])]
            if bd.empty:
                continue
            bbase = float(b0.iloc[-1]) if len(b0) and abs(float(b0.iloc[-1]) / r["bench_price"] - 1) < 0.15 else float(r["bench_price"])
            up = float(due / base > float(bd.iloc[-1]) / bbase)
        was = pd.notna(r.get("actual_up"))
        log.loc[i, ["due_price", "ret_pct", "actual_up", "hit", "graded_on"]] = \
            [due, (due / base - 1) * 100, up, float((r["prob"] > 0.5) == bool(up)), r["graded_on"] if was else today]
        n += 0 if was else 1
    return log, n


def main():
    prices, _, note = dt.load_prices("6y", complete_only=True)
    if "샘플" in note and not dt.demo_mode():
        raise SystemExit(f"실제 시세를 불러오지 못해 건너뛰어요: {note}")
    lp, lnote = dt.load_leader_prices("6y", complete_only=True)
    if lp.empty:
        raise SystemExit(lnote)
    print(lnote)
    uni = dt.leader_universe()
    meta = {u["code"]: u for u in uni}
    latest_rows, model_info, new_preds = [], {}, []
    for market in ("KR", "US"):
        panel = build_panel(lp, prices, market, uni)
        if panel.empty:
            continue
        cols = feat_cols(panel)
        model_info[market] = {"features": cols, "stocks": int(panel["code"].nunique())}
        preds = None
        for tgt in ("y", "r"):
            for h in HORIZONS:
                key = f"h{h}" if tgt == "y" else f"rel{h}"
                try:
                    model_info[market][key] = holdout(panel, cols, h, tgt)
                except Exception as e:
                    model_info[market][key] = {"error": str(e)[:120]}
                ph = predict_latest(panel, cols, h, market, tgt)
                preds = ph if preds is None else preds.merge(ph.drop(columns="asof"), on="code")
        last = panel.dropna(subset=cols).groupby("code").tail(1)
        for (_, r), (_, pr) in zip(last.iterrows(), preds.set_index("code").loc[last["code"]].reset_index().iterrows()):
            code = r["code"]
            u = meta[code]
            s = lp[code].dropna()
            row = {"market": market, "sector": u["sector"], "code": code, "name": u["name"], "asof": r.name.strftime("%Y-%m-%d"),
                   "price": float(r["price"]),
                   "chg1": float((s.iloc[-1] / s.iloc[-2] - 1) * 100) if len(s) > 1 else np.nan,
                   "chg5": float(r["ret5"] * 100), "chg20": float(r["ret20"] * 100), "chg60": float(r["ret60"] * 100),
                   "ma20_gap": float(r["ma20_gap"] * 100), "ma60_gap": float(r["ma60_gap"] * 100),
                   "ma_cross": float(r["ma_cross"] * 100), "rsi": float(r["rsi"] * 100),
                   "high52_gap": float(r["high52_gap"] * 100), "rs20": float(r["rs20"] * 100), "rs60": float(r["rs60"] * 100)}
            for tgt, col in (("y", "p"), ("r", "q")):
                for h in HORIZONS:
                    row[f"{col}{h}"] = round(0.5 * pr[f"{tgt}_lr{h}"] + 0.5 * pr[f"{tgt}_gb{h}"], 4)
                    new_preds.append({"asof": r.name.normalize(), "market": market, "sector": u["sector"], "code": code,
                                      "name": u["name"], "kind": KINDS[tgt], "horizon": h, "p_lr": round(pr[f"{tgt}_lr{h}"], 4),
                                      "p_gb": round(pr[f"{tgt}_gb{h}"], 4), "prob": row[f"{col}{h}"], "price": float(r["price"]),
                                      "bench_price": float(r["bench"])})
            latest_rows.append(row)

    pd.DataFrame(latest_rows).to_csv(LATEST_FILE, index=False)
    log = pd.read_csv(PRED_FILE, parse_dates=["asof"], dtype={"code": str}) if PRED_FILE.exists() else pd.DataFrame(columns=PRED_COLS)
    if "kind" not in log:
        log["kind"] = "abs"
    log["kind"] = log["kind"].fillna("abs")
    log, n_graded = grade(log, lp, prices)
    nw = pd.DataFrame(new_preds)
    if len(nw):
        key = set(zip(pd.to_datetime(log["asof"]), log["code"].astype(str), log["kind"], log["horizon"].astype(int))) if len(log) else set()
        nw = nw[[(a, c, k, h) not in key for a, c, k, h in zip(nw["asof"], nw["code"], nw["kind"], nw["horizon"])]]
        log = pd.concat([log, nw], ignore_index=True)
    log = log.reindex(columns=PRED_COLS)
    log["asof"] = pd.to_datetime(log["asof"]).dt.strftime("%Y-%m-%d")
    log.sort_values(["asof", "market", "code", "kind", "horizon"]).to_csv(PRED_FILE, index=False)
    model_info["updated_utc"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    MODEL_FILE.write_text(json.dumps(model_info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"대장주 {len(latest_rows)}종목 예측 · 새 기록 {len(nw)}건 · 채점 {n_graded}건")
    for m, info in model_info.items():
        if isinstance(info, dict):
            for k in ("h5", "h20", "rel5", "rel20"):
                print(f"  {m} {k} 검증: {info.get(k)}")


if __name__ == "__main__":
    main()
