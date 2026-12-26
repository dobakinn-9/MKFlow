"""종합 확률: 여러 '전문가'(흐름 신호·AI·Claude)의 상승 확률을 최근 실제 성적에 따라 자동으로 섞어요.

방법 (온라인 전문가 가중, 'Hedge'):
- 날마다 각 전문가가 '5·20거래일 뒤 오를 확률'을 내요.
- 결과가 확정된 과거 예측의 오차(브라이어 점수)를 최근 120거래일만 모아, 오차가 작은 전문가에게 지수적으로 큰 비중을 줘요.
- 그래서 하락장이 이어지면 '흐름 지속' 쪽, 반등이 잦은 장에서는 '되돌림' 쪽으로 저절로 무게가 옮겨가요.
- 결과는 그날 이후 정보를 전혀 쓰지 않고(미래 엿보기 없이) 과거 5년 내내 똑같이 계산해 검증해요.

전문가
 기본률      : 오랜 기간 실제로 오른 비율 (아무것도 모를 때의 기준)
 추세        : 20·60일 이동평균선 위/아래와 배열
 모멘텀      : 최근 20거래일 수익률 방향
 되돌림      : 모멘텀의 반대(과매도 반등·과열 조정)
 계절성      : 지난해들의 같은 시기(연말·1월 효과 등)에 실제로 오른 비율
 흐름 점수   : 앱의 흐름 점수(−10~+10)
 위험선호    : 위험선호/회피 게이지
 외국인 수급 : 코스피 외국인 20일 순매수 (코스피만, 2023-09 이후)
 신용 스프레드: 하이일드 채권 ÷ 국채 20일 변화
 변동성 구조 : VIX ÷ VIX 3개월 (1보다 크면 단기 공포가 극단적)
 이익 전망   : 코스피 ÷ 추정PER = 시장 예상 이익의 변화 (2026-10-27 이후)
 이익 수정   : 대장주 증권사 예상 EPS를 최근 30일 올린 종목 비율 − 내린 비율 (2026-12-23 이후 쌓임)
 외국인 선물 : 코스피200 선물 외국인 순매수(5·20일 합). 방향은 그 시점까지의 결과로만 배워요
 수출        : 산업통상부 월간 수출 — 일평균 수출 증감률이 최근 3개월 평균보다 좋아지는지 (매달 1일 발표일부터 반영)
 D램 가격    : D램 현물가 20일 변화 (2026-12-26부터 쌓임 — 오르면 반도체·코스피에 우호적으로 시작해요)
 신용 잔고   : 코스피 신용융자 잔고 20일 변화 (빚투 증감). 방향(오르면 좋은지 나쁜지)은 그 시점까지의 결과로만 배워요
 예탁금      : 고객예탁금 20일 변화 (주식 살 대기 자금 증감). 방향은 위와 같은 방식으로 배워요
 빚투 비율   : 신용잔고 ÷ 고객예탁금이 지난 몇 년 중 어느 위치인지 (높을수록 과열). 방향은 위와 같이 배워요
 뉴스 분위기 : Claude 뉴스 점수 (2026-10-21 이후)
 AI 모델     : 매일 기록한 AI 예측 (2026-10-16 이후)
 AI 부스팅   : AI 중 그래디언트 부스팅만 (회고에서 로지스틱보다 나았어요)
 AI 보정     : AI 예측에서 지금까지 드러난 낙관 편향을 빼 준 값
 Claude 전망 : 매일 아침 Claude 시나리오의 상승 확률 (20거래일만, 2026-10-21 이후)

GitHub Actions가 평일 하루 2번 실행해요 (tracker.py 다음). 직접 실행: cd market-flow && python ensemble.py
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import analysis as an
import data as dt
import mcal
import ml

OUT = dt.DATA_DIR / "ensemble.json"
LOG = dt.DATA_DIR / "ensemble_pred.csv"
TARGETS = {"^KS11": "코스피", "^GSPC": "S&P 500"}
HORIZONS = [5, 20]
WINDOW = 120   # 최근 몇 거래일 성적으로 비중을 정할지
SHARE = 0.2    # 늘 고르게 나눠 두는 몫
CAP = 0.25     # 한 전문가가 가질 수 있는 최대 비중 (2026-12 검증: 최근 1년 브라이어가 4개 예측 모두 좋아짐, 5년은 비슷)
BASE = "기본률"  # 기준선: 그때까지의 상승 비율만 보고 찍기
# 기준선 관문(꺼 둠): 최근 GATE_WIN일 성적이 기준선보다 못한 전문가를 날마다 빼는 기능.
# 2026-12-26 검증: 켜면(250·500·1000일) 5년 전~1년 전 구간의 브라이어가 4개 예측 중 3개에서 나빠져서 쓰지 않아요.
# 약한 의견들도 섞이면 확률이 50% 쪽으로 눌려서, 크게 틀리는 날의 손해를 줄여 주기 때문이에요.
GATE_WIN, GATE_MIN = None, 60
ETAS = [0.0, 2.0, 5.0, 10.0, 20.0]  # 몰아주는 세기 후보. 과거 5년(최근 1년 제외) 성적이 가장 좋은 값을 골라요
LIVE_START = "2026-10-16"


def _clip(p):
    return p.clip(0.2, 0.8)


def _learned(z: pd.Series, y: pd.Series, h: int, base: pd.Series, min_n: int = 500) -> pd.Series:
    """신호 z가 '오를 확률'을 어느 방향·세기로 바꾸는지를, 그날까지 결과가 확정된 과거만으로 배워요(확장 회귀)."""
    d = pd.DataFrame({"z": z, "y": y}).dropna()
    zy = (d["z"] * (d["y"] - d["y"].expanding().mean())).expanding(min_periods=min_n).mean()
    zz = (d["z"] ** 2).expanding(min_periods=min_n).mean()
    b = (zy / zz).reindex(z.index).ffill().shift(h)  # t일엔 t-h일까지의 결과만 알아요
    b = b.clip(-0.12, 0.12)
    return _clip(base + b * z.clip(-2.5, 2.5))


def export_accel(ex_: pd.DataFrame) -> pd.Series:
    """이번 달 수출 증감률 − 바로 앞 3개월 평균 (발표일 기준). 달력으로 이어진 4개월이 모두 있을 때만 계산해요.

    모든 달을 같은 방식으로 계산한 일평균 증감률(daily_calc)만 써요. 달마다 다른 지표를 섞으면 조업일수 차이가 '변화'로 보여요.
    """
    d = ex_.reset_index().drop_duplicates("month", keep="last")
    d.index = pd.PeriodIndex(d["month"], freq="M")
    d = d.reindex(pd.period_range(d.index.min(), d.index.max(), freq="M"))
    v = pd.to_numeric(d["daily_calc"], errors="coerce")
    acc = v - v.shift(1).rolling(3, min_periods=3).mean()
    out = pd.Series(acc.values, index=pd.DatetimeIndex(d["date"]))
    return out[out.index.notna()].sort_index()


def _deposit(idx: pd.DatetimeIndex) -> pd.DataFrame | None:
    f = dt.DATA_DIR / "kr" / "deposit.csv"
    if not f.exists():
        return None
    d = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
    # 금융투자협회 집계는 1~2영업일 늦게 나오니, 그날 알 수 있었던 값만 쓰게 2거래일 늦춰요
    return d.reindex(idx.union(d.index)).ffill().reindex(idx).shift(2)


def experts(prices: pd.DataFrame, t: str, h: int) -> pd.DataFrame:
    p = prices[t].dropna()
    p = p[p.diff().fillna(1) != 0]  # 다른 시장만 열린 날을 직전 값으로 채운 행은 빼요 (그 시장의 거래일만)
    idx = p.index
    e = pd.DataFrame(index=idx)
    fwd = p.shift(-h) / p - 1
    y = (fwd > 0).astype(float).where(fwd.notna())
    base = y.expanding(min_periods=250).mean().shift(h)  # 그 시점까지 알려진 상승 비율
    e["기본률"] = base.fillna(0.55)
    ma20, ma60 = p.rolling(20).mean(), p.rolling(60).mean()
    tr = ((p > ma20).astype(int) + (p > ma60).astype(int) + (ma20 > ma60).astype(int) - 1.5) / 1.5  # −1~+1
    e["추세"] = 0.5 + 0.18 * tr
    r20 = p / p.shift(20) - 1
    vol = p.pct_change().rolling(60).std() * np.sqrt(20)
    z = (r20 / vol).clip(-3, 3)
    e["모멘텀"] = _clip(0.5 + 0.08 * z)
    # 계절성: 지난해들의 같은 시기(±7거래일)에 h일 뒤 오른 비율 (그해 것은 빼고, 이미 결과가 난 해만)
    doy = pd.Series(idx.dayofyear, index=idx)
    yrs = pd.Series(idx.year, index=idx)
    seas = pd.Series(np.nan, index=idx)
    yv, dv, yy = y.values, doy.values, yrs.values
    for i in range(len(idx)):
        dd = np.abs(dv - dv[i])
        m = (yy < yy[i]) & (np.minimum(dd, 366 - dd) <= 10) & ~np.isnan(yv)  # 연말↔연초도 이어서 봐요
        if m.sum() >= 30:
            seas.iloc[i] = yv[m].mean()
    e["계절성"] = _clip(0.5 + (seas - base.fillna(0.55)) * 1.0 + (base.fillna(0.55) - 0.5))
    e["되돌림"] = _clip(0.5 - 0.08 * z)
    try:
        sc = an.flow_score(an.build_factors(prices, t)).reindex(idx)
        e["흐름 점수"] = _clip(0.5 + sc / 25)
    except Exception:
        pass
    ctx = ml.market_context(prices)
    if "risk" in ctx:
        e["위험선호"] = _clip(0.3 + 0.4 * ctx["risk"].reindex(idx))
    if t == "^KS11":
        try:
            fl = pd.read_csv(dt.DATA_DIR / "kr" / "flows_KOSPI.csv", parse_dates=["date"]).set_index("date")["외국인"]
            f20 = fl.rolling(20).sum()
            scale = f20.abs().rolling(250, min_periods=60).mean()
            e["외국인 수급"] = _clip(0.5 + 0.15 * np.tanh(f20 / scale)).reindex(idx).ffill(limit=3)
        except Exception:
            pass
    # 신용 스프레드: 하이일드 채권이 국채보다 강하면(스프레드 축소) 위험자산에 우호
    if {"HYG", "IEF"} <= set(prices.columns):
        cr = np.log(prices["HYG"].ffill() / prices["IEF"].ffill())
        cz = ((cr - cr.shift(20)) / (cr.diff().rolling(250, min_periods=60).std() * np.sqrt(20))).clip(-3, 3)
        e["신용 스프레드"] = _clip(0.5 + 0.08 * cz.reindex(idx).ffill(limit=3))
    # 변동성 구조: 단기 공포(VIX)가 3개월 VIX보다 높으면(역전) 공포 정점 → 과거엔 이후 반등이 많았어요
    if {"^VIX", "^VIX3M"} <= set(prices.columns):
        ts = (prices["^VIX"].ffill() / prices["^VIX3M"].ffill()).reindex(idx).ffill(limit=3)
        e["변동성 구조"] = _clip(0.5 + 0.6 * (ts - 0.9).clip(-0.25, 0.25))
    # 이익 전망 변화(코스피): 지수 ÷ 추정PER = 시장이 예상하는 이익, 그 20일 변화
    if t == "^KS11":
        try:
            v = pd.read_csv(dt.DATA_DIR / "kr" / "valuation_KOSPI.csv", parse_dates=["date"]).set_index("date")
            ix = pd.read_csv(dt.DATA_DIR / "kr" / "index_KOSPI.csv", parse_dates=["date"]).set_index("date")["종가"]
            feps = (ix.reindex(v.index) / v["추정PER"]).dropna()
            ch = feps / feps.shift(min(20, max(len(feps) // 3, 5))) - 1
            e["이익 전망"] = _clip(0.5 + 3.0 * ch).reindex(idx).ffill(limit=3)
        except Exception:
            pass
    # 고객예탁금·신용잔고 (코스피)
    if t == "^KS11":
        try:
            dp = _deposit(idx)
            if dp is not None and dp["신용잔고"].notna().sum() > 600:
                b0 = base.fillna(0.55)
                for nm, col in (("신용 잔고", "신용잔고"), ("예탁금", "고객예탁금")):
                    lv = np.log(dp[col])
                    ch = lv - lv.shift(20)
                    z = (ch / ch.rolling(500, min_periods=120).std())
                    e[nm] = _learned(z, y, h, b0)
                ratio = dp["신용잔고"] / dp["고객예탁금"]
                pct = ratio.rolling(750, min_periods=250).rank(pct=True)
                e["빚투 비율"] = _learned((pct - 0.5) * 3.4, y, h, b0)
        except Exception as ex:
            print("신용·예탁금 전문가 건너뜀:", ex)
    # 코스피200 선물 외국인 · 월간 수출 · D램 현물가 (코스피)
    if t == "^KS11":
        b0 = base.fillna(0.55)
        kr = dt.DATA_DIR / "kr"
        try:
            fu = pd.read_csv(kr / "flows_FUT.csv", parse_dates=["date"]).set_index("date")["외국인"].sort_index()
            if fu.notna().sum() > 600:
                fs = fu.reindex(idx).fillna(0).rolling(min(h, 20)).sum()
                z = fs / fs.rolling(500, min_periods=120).std()
                e["외국인 선물"] = _learned(z, y, h, b0)
        except Exception as ex:
            print("외국인 선물 전문가 건너뜀:", ex)
        try:
            ex_ = pd.read_csv(kr / "exports.csv", parse_dates=["date"]).set_index("date").sort_index()
            v = export_accel(ex_)
            if v.notna().sum() >= 18:
                z = (v / v.rolling(24, min_periods=8).std()).clip(-3, 3).dropna()
                zd = z.reindex(idx.union(z.index)).ffill().reindex(idx)
                age = pd.Series(z.index, index=z.index).reindex(idx.union(z.index)).ffill().reindex(idx)
                zd = zd.where((idx - pd.DatetimeIndex(age)).days <= 45)  # 다음 달 발표가 비면 옛 값을 쓰지 않아요
                e["수출"] = _learned(zd, y, h, b0, min_n=300)
        except Exception as ex:
            print("수출 전문가 건너뜀:", ex)
        try:
            dr = pd.read_csv(kr / "dram.csv", parse_dates=["date"]).set_index("date").sort_index()
            col = "DDR5_16Gb" if "DDR5_16Gb" in dr else dr.columns[0]
            px = dr[col].reindex(idx.union(dr.index)).ffill().reindex(idx)
            ch = px / px.shift(20) - 1
            if ch.notna().sum() > 0:
                # 기록이 쌓이기 전까지는 '오르면 우호'라는 상식에서 약하게 시작해요 (±10%면 ±5%p)
                e["D램 가격"] = _clip(0.5 + 0.5 * ch.clip(-0.2, 0.2))
        except Exception:
            pass
    # 이익 수정 비율: 대장주 예상 EPS를 30일간 올린 종목 − 내린 종목
    try:
        rh = pd.read_csv(dt.DATA_DIR / "revisions_hist.csv", dtype={"code": str})
        rh = rh[(rh["market"] == ("KR" if t == "^KS11" else "US")) & rh["ch30"].notna()]
        # 내년(fy2) 기준, 없으면 올해(fy1)
        rh = rh.sort_values("period", ascending=False).drop_duplicates(["date", "code"])
        br = rh.groupby("date")["ch30"].apply(lambda c: float((c > 0.5).mean() - (c < -0.5).mean()))
        br.index = pd.to_datetime(br.index)
        br.index = [idx[idx < d][-1] if (idx < d).any() else d for d in br.index]  # 아침·저녁 기록 → 그 전 종가
        e["이익 수정"] = _clip(0.5 + 0.2 * br.groupby(level=0).last()).reindex(idx).ffill(limit=3)
    except Exception:
        pass
    # 뉴스 분위기(Claude가 매일 매기는 −5~+5)
    try:
        ns = pd.read_csv(dt.DATA_DIR / "news_sentiment.csv", parse_dates=["date"]).set_index("date")
        col = "kr" if t == "^KS11" else "us"
        s = ns[col].astype(float)
        s.index = [idx[idx < d][-1] if (idx < d).any() else d for d in s.index]  # 아침에 쓴 점수 → 전 거래일
        e["뉴스 분위기"] = _clip(0.5 + s.groupby(level=0).last() / 12).reindex(idx).ffill(limit=3)
    except Exception:
        pass
    # AI 모델: 매일 기록한 실제 예측
    try:
        pr = pd.read_csv(dt.DATA_DIR / "predictions.csv")
        pr = pr[(pr["target"] == t) & (pr["horizon"] == h)]
        s = pd.Series(pr["prob"].values, index=pd.to_datetime(pr["asof"])).groupby(level=0).last()
        e["AI 모델"] = s.reindex(idx)
        # AI 부스팅만: 회고에서 로지스틱보다 꾸준히 나았어요
        sg = pd.Series(pr["p_gb"].values, index=pd.to_datetime(pr["asof"])).groupby(level=0).last()
        e["AI 부스팅"] = sg.reindex(idx)
        # AI 편향 보정: 그날까지 채점이 끝난 예측들의 '평균 확률 − 실제 상승 비율'만큼 빼요 (늘 낙관하던 버릇 교정)
        pr = pr.assign(d=pd.to_datetime(pr["asof"]), g=pd.to_datetime(pr["graded_on"], errors="coerce")).sort_values("d")
        adj = {}
        for _, r in pr.iterrows():
            known = pr[pr["g"] <= r["d"]]
            bias = float((known["prob"] - known["actual_up"]).mean()) if len(known) >= 5 else 0.0
            adj[r["d"]] = float(np.clip(r["prob"] - bias, 0.05, 0.95))
        e["AI 보정"] = pd.Series(adj).groupby(level=0).last().reindex(idx)
    except Exception:
        pass
    # Claude 전망: 1개월 시나리오 → 20거래일만
    if h == 20:
        try:
            o = pd.read_csv(dt.DATA_DIR / "outlook_log.csv")
            mk = "kospi" if t == "^KS11" else "spx"
            o = o[o["market"] == mk]
            cp = (o["p_up"] + 0.5 * o["p_base"]) / 100
            if "view_up" in o:  # 종합 확률을 보기 전에 적은 독립 판단이 있으면 그걸 써요 (되먹임 방지)
                cp = (pd.to_numeric(o["view_up"], errors="coerce") / 100).fillna(cp)
            s = pd.Series(cp.values, index=pd.to_datetime(o["asof"])).groupby(level=0).last()
            # Claude는 아침에 쓰므로 그 전 거래일 종가 기준으로 붙여요
            s.index = [idx[idx < d][-1] if (idx < d).any() else d for d in s.index]
            # 아침에 쓴 전망은 그날 종가가 나온 뒤에도 '최신 판단'이니 최대 3거래일까지 이어서 써요
            e["Claude 전망"] = s.groupby(level=0).last().reindex(idx).ffill(limit=3)
        except Exception:
            pass
    e["_y"] = y
    return e


def cap_weights(w: pd.DataFrame, cap: float) -> pd.DataFrame:
    """한 전문가 몫이 cap을 넘으면 넘친 만큼을 나머지(비중이 있는) 전문가에게 비율대로 나눠요.

    한 의견에 81%씩 몰리면 그 하나가 틀릴 때 종합 확률도 크게 틀려서(2026-10~12 S&P 20일), 상한을 둬요.
    쓸 수 있는 전문가가 적어 상한을 다 지킬 수 없는 날은 고르게 나눠요.
    """
    w = w.fillna(0)
    for _ in range(20):
        over = (w - cap).clip(lower=0)
        ex = over.sum(axis=1)
        if (ex < 1e-9).all():
            break
        w = w - over
        room = ((w > 0) & (w < cap)) * w
        share = room.div(room.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
        w = w + share.mul(ex, axis=0)
    return w.div(w.sum(axis=1).replace(0, np.nan), axis=0)


def gate(P: pd.DataFrame, y: pd.Series, h: int, win: int, min_n: int) -> pd.DataFrame:
    """날짜 × 전문가: 그날 종합에 넣어도 되는지. 같은 날들끼리 기준선과 브라이어 오차를 비교해요."""
    loss = P.sub(y, axis=0) ** 2
    gain = (-loss.sub(loss[BASE], axis=0)).shift(h)  # +면 기준선보다 나음, t일엔 t-h일 예측까지만 알아요
    ok = (gain.rolling(win, min_periods=min_n).mean() > 0)
    ok[BASE] = True
    return ok


def skill(p: pd.Series, b: pd.Series, y: pd.Series, h: int, n_boot: int = 2000) -> dict:
    """종합이 기준선보다 정말 나은지: 브라이어 차이와 90% 범위(겹치는 기간을 덩어리째 다시 뽑는 부트스트랩)."""
    d = pd.DataFrame({"p": p, "b": b, "y": y}).dropna()
    if len(d) < 60:
        return {"n": int(len(d)), "verdict": "표본 부족"}
    g = ((d["b"] - d["y"]) ** 2 - (d["p"] - d["y"]) ** 2).values
    n, L = len(g), max(2 * h, 10)
    rng = np.random.default_rng(7)
    k = int(np.ceil(n / L))
    st = rng.integers(0, n, size=(n_boot, k))
    m = g[(st[:, :, None] + np.arange(L)) % n].reshape(n_boot, -1)[:, :n].mean(axis=1)
    lo, hi = np.percentile(m, [5, 95])
    return {"n": int(n), "indep": int(n // h), "gain": float(g.mean()), "lo": float(lo), "hi": float(hi),
            "hit": float(((d["p"] > 0.5) == (d["y"] == 1)).mean() * 100),
            "base_hit": float(((d["b"] > 0.5) == (d["y"] == 1)).mean() * 100),
            "verdict": "표본 부족" if n // h < 50 else "예측력 있음" if lo > 0 else "기준선보다 나쁨" if hi < 0 else "예측력 없음"}


def hedge(e: pd.DataFrame, h: int, eta: float = 5.0, gate_win: int | None = -1) -> tuple[pd.Series, pd.DataFrame]:
    """날짜마다 '그날까지 결과가 확정된' 예측의 최근 오차로 비중을 정해 섞어요."""
    cols = [c for c in e.columns if not c.startswith("_")]
    P = e[cols]
    y = e["_y"]
    loss = (P.sub(y, axis=0)) ** 2  # 브라이어 오차 (결과 없는 날은 NaN)
    # t일에 알 수 있는 결과는 t-h일 예측까지
    known = loss.shift(h)
    roll = known.rolling(WINDOW, min_periods=20).mean()
    n_known = known.notna().rolling(WINDOW, min_periods=1).sum()
    # 기록이 짧은 전문가(AI·Claude)는 기록 길이만큼만 믿어요
    trust = (n_known / 40).clip(upper=1.0)
    if gate_win == -1:
        gate_win = GATE_WIN
    if gate_win:
        trust = trust.where(gate(P, y, h, gate_win, GATE_MIN), 0.0)
    score = -eta * roll * 100
    w = np.exp(score.sub(score.max(axis=1), axis=0)) * trust
    w = w.where(P.notna(), 0).fillna(0)
    w = w.div(w.sum(axis=1).replace(0, np.nan), axis=0)
    # 한 전문가에 다 몰리지 않게 20%는 늘 고르게 나눠요 ('고정 몫' 방식: 국면이 바뀔 때 빨리 갈아탈 수 있어요)
    avail = P.notna() & (trust > 0)
    uni = avail.div(avail.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    w = (1 - SHARE) * w.fillna(0) + SHARE * uni
    w = w.div(w.sum(axis=1).replace(0, np.nan), axis=0)
    w = cap_weights(w, CAP)
    if gate_win:
        # 통과한 전문가가 적어 상한을 넘는 몫은 기준선이 가져가요 (증거가 없으면 기준선으로 돌아가기)
        others = [c for c in cols if c != BASE]
        w[others] = w[others].clip(upper=CAP)
        w[BASE] = 1 - w[others].sum(axis=1)
    ens = (P.fillna(0) * w).sum(axis=1).where(w.sum(axis=1) > 0)
    ens = ens.fillna(P["기본률"])
    return ens, w


def stats(p: pd.Series, y: pd.Series) -> dict:
    d = pd.DataFrame({"p": p, "y": y}).dropna()
    if len(d) < 10:
        return {"n": int(len(d))}
    conf = d[(d["p"] - 0.5).abs() >= 0.08]
    return {"n": int(len(d)), "hit": float(((d["p"] > 0.5) == (d["y"] == 1)).mean() * 100),
            "brier": float(((d["p"] - d["y"]) ** 2).mean()), "up": float(d["y"].mean() * 100),
            "conf_hit": float(((conf["p"] > 0.5) == (conf["y"] == 1)).mean() * 100) if len(conf) >= 10 else None,
            "conf_share": float(len(conf) / len(d) * 100)}


def main():
    prices, _, note = dt.load_prices("10y", complete_only=True)
    if "샘플" in note and not dt.demo_mode():
        raise SystemExit(f"실제 시세를 불러오지 못해 건너뛰어요: {note}")
    daily = []
    out, rows = {"updated_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"), "targets": {}}, []
    for t, nm in TARGETS.items():
        if t not in prices:
            continue
        for h in HORIZONS:
            e = experts(prices, t, h)
            y = e["_y"]
            # 몰아주는 세기 고르기: 5년 전~1년 전 구간의 브라이어 점수로 (최근 1년은 검증용으로 남겨 둬요)
            tune = (e.index >= e.index[-1] - pd.DateOffset(years=5)) & (e.index < e.index[-1] - pd.DateOffset(years=1))
            best = min(ETAS, key=lambda k: stats(hedge(e, h, k)[0][tune], y[tune]).get("brier", 9))
            ens, w = hedge(e, h, best)
            cols = [c for c in e.columns if not c.startswith("_")]
            start5 = e.index[-1] - pd.DateOffset(years=5)
            periods = {"최근 5년": e.index >= start5, "최근 1년": e.index >= e.index[-1] - pd.DateOffset(years=1),
                       "최근 3개월": e.index >= e.index[-1] - pd.DateOffset(months=3),
                       "실전 기간(10/16~)": e.index >= pd.Timestamp(LIVE_START)}
            tbl = {}
            for pn, m in periods.items():
                tbl[pn] = {"종합": stats(ens[m], y[m]), **{c: stats(e[c][m], y[m]) for c in cols}}
            yearly = {}
            for yr in sorted(set(e.index.year)):
                m = (e.index.year == yr) & (e.index >= start5)
                if m.sum() > 50:
                    yearly[str(yr)] = {"종합": stats(ens[m], y[m]).get("hit"), "추세": stats(e["추세"][m], y[m]).get("hit"),
                                       "되돌림": stats(e["되돌림"][m], y[m]).get("hit"), "실제 상승": stats(ens[m], y[m]).get("up")}
            last = e.index[-1]
            wl = w.loc[last]
            hist_w = w[w.index >= start5].resample("ME").mean().round(3)
            out["targets"][f"{t}|{h}"] = {
                "name": nm, "horizon": h, "asof": str(last.date()), "prob": float(ens.loc[last]), "eta": best,
                "experts": {c: (None if pd.isna(e.loc[last, c]) else float(e.loc[last, c])) for c in cols},
                "weights": {c: float(wl.get(c, 0)) for c in cols},
                "stats": tbl, "yearly": yearly,
                "skill": {pn: skill(ens[m], e[BASE][m], y[m], h) for pn, m in periods.items()},
                "skill_experts": {c: skill(e[c][periods["최근 5년"]], e[BASE][periods["최근 5년"]], y[periods["최근 5년"]], h) for c in cols if c != BASE},
                "calendar": mcal.window_notes("KR" if t == "^KS11" else "US", last, h),
                "weights_monthly": {"index": [d.strftime("%Y-%m") for d in hist_w.index],
                                    **{c: hist_w[c].fillna(0).tolist() for c in cols}},
            }
            # 날짜별 전문가 확률·실제 결과 저장 (최근 300거래일, 회고 분석·화면용)
            dd = e.tail(300).copy()
            dd["종합"] = ens.tail(300)
            dd.insert(0, "horizon", h)
            dd.insert(0, "target", t)
            daily.append(dd.reset_index().rename(columns={"index": "date", "Date": "date"}))
            rows.append({"asof": str(last.date()), "target": t, "horizon": h, "prob": round(float(ens.loc[last]), 4),
                         "top_expert": wl.idxmax(), "top_weight": round(float(wl.max()), 3), "price": float(prices[t].dropna().iloc[-1])})
            s5 = tbl["최근 5년"]["종합"]
            print(f"{nm} {h}일: 종합 {ens.loc[last] * 100:.0f}% · 5년 검증 적중 {s5.get('hit', 0):.1f}% · 확신 구간 {s5.get('conf_hit') or 0:.1f}% "
                  f"· 실전기간 {tbl['실전 기간(10/16~)']['종합'].get('hit', float('nan')):.1f}% · 1위 {wl.idxmax()}({wl.max():.0%})")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    if daily:
        dfd = pd.concat(daily, ignore_index=True)
        dfd = dfd.rename(columns={dfd.columns[0]: "date"})
        dfd.round(4).to_csv(dt.DATA_DIR / "ensemble_daily.csv", index=False)
    log = pd.read_csv(LOG) if LOG.exists() else pd.DataFrame(columns=list(rows[0]) if rows else [])
    nw = pd.DataFrame(rows)
    if len(log) and len(nw):
        # 같은 기준일을 하루에 여러 번 계산하면(새 AI 예측·뉴스 점수가 나중에 들어옴) 마지막 계산을 남겨요 — 화면 숫자와 같게
        key = set(zip(nw["asof"], nw["target"], nw["horizon"].astype(int)))
        log = log[[(a, b, int(c)) not in key for a, b, c in zip(log["asof"], log["target"], log["horizon"])]]
    pd.concat([log, nw], ignore_index=True).sort_values(["asof", "target", "horizon"]).to_csv(LOG, index=False)


if __name__ == "__main__":
    main()
