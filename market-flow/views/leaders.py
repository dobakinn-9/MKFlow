"""분야별 대장주: AI 예측 + 추세 + 수급 + 업종 순환 + 뉴스 → 매수 우위 / 유지 / 매도 우위 참고 신호."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt
from config import KR_LEADERS, US_LEADERS

EOK = 1e8
BUY, HOLD, SELL = "🟢 매수 우위", "🟡 유지", "🔴 매도 우위"
TH = 3.0  # 합계 점수 ±3 이상이면 매수·매도 우위


# ── 자료 ────────────────────────────────────────────────
@st.cache_data(ttl=1800)
def load_latest() -> pd.DataFrame | None:
    f = dt.DATA_DIR / "leaders_latest.csv"
    return pd.read_csv(f, dtype={"code": str}) if f.exists() else None


@st.cache_data(ttl=1800)
def load_views() -> dict:
    f = dt.DATA_DIR / "leader_views.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


@st.cache_data(ttl=1800)
def stock_flow_stats() -> pd.DataFrame:
    """종목별 외국인·기관 순매수(억 원) 5·20일 합계, 외국인 연속 매수/매도 일수, 외국인 보유율 변화."""
    f = dt.DATA_DIR / "kr" / "stock_flows.csv"
    if not f.exists():
        return pd.DataFrame()
    df = pd.read_csv(f, parse_dates=["date"], dtype={"code": str}).sort_values(["code", "date"])
    rows = []
    for code, g in df.groupby("code"):
        fo, ins = g["외국인"] / EOK, g["기관"] / EOK
        sg = np.sign(fo.values)
        streak = 0
        for v in sg[::-1]:
            if v == 0 or (streak and np.sign(streak) != v):
                break
            streak += int(v)
        hold = g["f_hold"].dropna()
        rows.append({"code": code, "f5": fo.tail(5).sum(), "i5": ins.tail(5).sum(), "f20": fo.tail(20).sum(),
                     "i20": ins.tail(20).sum(), "f_streak": streak, "flow_date": g["date"].max(),
                     "hold_ch": float(hold.iloc[-1] - hold.iloc[-21]) if len(hold) > 21 else np.nan})
    return pd.DataFrame(rows).set_index("code")


@st.cache_data(ttl=1800)
def model_trust() -> dict:
    """시장별 AI 신뢰도: 최근 1년 검증 AUC로 AI 점수에 곱할 비율(0, 0.5, 1)을 정해요."""
    f = dt.DATA_DIR / "leaders_model.json"
    out = {}
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
        for m in ("KR", "US"):
            for key, name in (("h20", "abs"), ("rel20", "rel")):
                auc = (info.get(m, {}).get(key) or {}).get("auc")
                out.setdefault(m, {})[name] = {"auc": auc, "w": 0.0 if auc is None or auc < 0.53 else 0.5 if auc < 0.56 else 1.0}
            out[m]["auc"], out[m]["w"] = out[m]["abs"]["auc"], out[m]["abs"]["w"]
    except Exception:
        pass
    return out


def sector_quadrants() -> dict[str, str]:
    try:
        from views import flowmap as fm
        data, _, _ = fm.kr_rrg()
        return {nm: fm.quad_of(d["x"].iloc[-1], d["y"].iloc[-1])[0] for nm, d in (data or {}).items()}
    except Exception:
        return {}


def risk_level() -> float | None:
    try:
        from views import riskgauge as rg
        sm = rg.summary(cm.prices())
        return sm["now"] if sm else None
    except Exception:
        return None


# ── 신호 계산 ────────────────────────────────────────────
def _ai_pts(p):
    return 2 if p >= 0.62 else 1 if p >= 0.55 else -2 if p <= 0.38 else -1 if p <= 0.45 else 0


def revision_of(fund: dict | None):
    """(30일 변화 %, '내년'/'올해', 올린 곳, 내린 곳) — 내년 예상 기준, 없으면 올해."""
    rev = (fund or {}).get("revision") or {}
    for key, nm in (("fy2", "내년"), ("fy1", "올해")):
        v = rev.get(key) or {}
        if v.get("ch30") is not None and np.isfinite(v["ch30"]):
            return float(v["ch30"]), nm, v.get("up30"), v.get("down30")
    return None


def score_stock(r: pd.Series, fl: pd.Series | None, quad: str | None, news: dict | None, risk: float | None,
                trust: float | dict = 1.0, valuation: dict | None = None, fund: dict | None = None) -> dict:
    parts: list[tuple[str, float, str]] = []  # (항목, 점수, 이유)
    tw = trust if isinstance(trust, dict) else {"abs": {"w": trust}, "rel": {"w": 0.0}}
    p20, p5, q20, q5 = r.get("p20"), r.get("p5"), r.get("q20"), r.get("q5")
    ai = []
    if pd.notna(p20):
        w = tw.get("abs", {}).get("w", 0)
        ai.append((_ai_pts(p20) * w, w, f"오를 확률 20일 {p20 * 100:.0f}%·5일 {p5 * 100:.0f}%"
                   + ("" if w == 1 else " (검증 낮아 제외)" if w == 0 else " (절반 반영)")))
    if q20 is not None and pd.notna(q20):
        w = tw.get("rel", {}).get("w", 0)
        ai.append((_ai_pts(q20) * w, w, f"지수보다 강할 확률 20일 {q20 * 100:.0f}%·5일 {q5 * 100:.0f}%"
                   + ("" if w == 1 else " (검증 낮아 제외)" if w == 0 else " (절반 반영)")))
    if ai:
        n_used = max(1, sum(1 for _, w, _ in ai if w > 0))
        parts.append(("AI 예측", sum(p for p, _, _ in ai) / n_used, " · ".join(t for _, _, t in ai)))
    up = r["ma20_gap"] > 0 and r["ma60_gap"] > 0 and r["ma_cross"] > 0
    dn = r["ma20_gap"] < 0 and r["ma60_gap"] < 0 and r["ma_cross"] < 0
    parts.append(("추세", 1 if up else -1 if dn else 0,
                  "20·60일 평균선 위, 상승 추세" if up else "20·60일 평균선 아래, 하락 추세" if dn else
                  f"혼조 (20일선 {r['ma20_gap']:+.1f}% · 60일선 {r['ma60_gap']:+.1f}%)"))
    if r["rsi"] >= 75:
        parts.append(("과열", -1, f"RSI {r['rsi']:.0f} — 단기 과열, 차익 실현이 나오기 쉬운 구간"))
    elif r["rsi"] <= 25:
        parts.append(("과매도", 1, f"RSI {r['rsi']:.0f} — 단기 과매도, 기술적 반등이 나오기 쉬운 구간"))
    if fl is not None and pd.notna(fl.get("f20")):
        s20, s5 = fl["f20"] + fl["i20"], fl["f5"] + fl["i5"]
        pts = 1 if (s20 > 50 and s5 > 0) else -1 if (s20 < -50 and s5 < 0) else 0
        st_txt = f" · 외국인 {abs(int(fl['f_streak']))}일 연속 {'순매수' if fl['f_streak'] > 0 else '순매도'}" if abs(fl["f_streak"]) >= 3 else ""
        parts.append(("수급", pts, f"외국인 {fl['f20']:+,.0f}억 · 기관 {fl['i20']:+,.0f}억 (20일), 최근 5일 합 {s5:+,.0f}억{st_txt}"))
    if quad:
        pts = {"주도": 1, "살아남": 0.5, "약해짐": -0.5, "소외": -1}.get(quad, 0)
        parts.append(("업종 순환", pts, f"분야가 '{quad}' 칸에 있어요"))
    elif r.get("market") == "US" and pd.notna(r.get("rs20")):
        rs20, rs60 = r["rs20"], r.get("rs60", np.nan)
        pts = 1 if (rs20 > 3 and rs60 > 0) else -1 if (rs20 < -3 and rs60 < 0) else 0
        parts.append(("상대강도", pts, f"S&P 500 대비 1개월 {rs20:+.1f}%p · 3개월 {rs60:+.1f}%p"))
    if news and pd.notna(news.get("tone")):
        t = float(np.clip(news["tone"], -2, 2))
        parts.append(("뉴스", t, news.get("note") or news.get("summary") or ""))
    if valuation:
        v = valuation
        pts = 1 if v["verdict"].endswith("저평가") else -1 if v["verdict"].endswith("고평가") else 0
        parts.append(("가치", pts, f"재무 기준 {v['verdict'][2:]} (PER {v['per']:.1f}배)" if v.get("per") else f"재무 기준 {v['verdict'][2:]}"))
    rv = revision_of(fund)
    if rv:
        ch, key, up30, dn30 = rv
        pts = 1.5 if ch >= 10 else 1 if ch >= 3 else -1.5 if ch <= -10 else -1 if ch <= -3 else 0
        cnt = f" · 30일간 올린 곳 {up30:.0f}·내린 곳 {dn30:.0f}" if up30 is not None and dn30 is not None else ""
        parts.append(("이익 수정", pts, f"증권사 {key} 예상 EPS 30일 {ch:+.1f}%{cnt}"))
    dv = (fund or {}).get("dividend") or {}
    if dv.get("next_ex"):
        try:
            import mcal
            ex = pd.Timestamp(dv["next_ex"])
            today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
            gap = (ex - today).days
            if -5 <= gap <= 10:
                y = f" · 배당률 약 {dv['yield']:.1f}%" if dv.get("yield") else ""
                when = "예정" if gap >= 0 else "지남"
                parts.append(("배당락", 0, f"{ex.month}/{ex.day} 배당락 {when}{y} ({dv.get('basis', '')}) — 배당락일에 배당만큼 내리는 건 "
                                          "자연스러운 일이라, 시세는 배당을 반영한 수정주가로 계산해 추세·과매도 판단에 섞이지 않게 했어요"))
        except Exception:
            pass
    if risk is not None and (risk < 25 or risk > 75):
        parts.append(("시장 환경", -1 if risk < 25 else 1, f"위험선호 게이지 {risk:.0f} — {'강한 위험회피' if risk < 25 else '강한 위험선호'}"))
    total = sum(p for _, p, _ in parts)
    sig = BUY if total >= TH else SELL if total <= -TH else HOLD
    return {"signal": sig, "total": total, "parts": parts}


def build_table(latest: pd.DataFrame, market: str) -> pd.DataFrame:
    views = load_views()
    flows = stock_flow_stats() if market == "KR" else pd.DataFrame()
    quads = sector_quadrants() if market == "KR" else {}
    risk = risk_level()
    trust = model_trust().get(market, {"abs": {"w": 0}, "rel": {"w": 0}})
    vals, fund = {}, {}
    try:
        from views import fundamentals as fd
        d = fd.load()
        fund = {c: v for c, v in d.items() if not c.startswith("_")}
        vals = {c: fd.assess(c, d) for c in fund}
    except Exception:
        pass
    sec_views = views.get("kr_sectors" if market == "KR" else "us_sectors", {})
    stk_views = views.get("stocks", {})
    out = []
    for _, r in latest[latest["market"] == market].iterrows():
        fl = flows.loc[r["code"]] if r["code"] in flows.index else None
        news = stk_views.get(r["code"]) or sec_views.get(r["sector"])
        sc = score_stock(r, fl, quads.get(r["sector"]), news, risk, trust, vals.get(r["code"]), fund.get(r["code"]))
        rv = revision_of(fund.get(r["code"]))
        sc["rev30"] = rv[0] if rv else None
        out.append({**r.to_dict(), **sc, "quad": quads.get(r["sector"]),
                    "f20": None if fl is None else fl["f20"], "i20": None if fl is None else fl["i20"]})
    return pd.DataFrame(out)


# ── 화면 ────────────────────────────────────────────────
def _trend_txt(r):
    return "▲ 상승" if r["ma20_gap"] > 0 and r["ma60_gap"] > 0 else "▼ 하락" if r["ma20_gap"] < 0 and r["ma60_gap"] < 0 else "↔ 혼조"


def _table(df: pd.DataFrame, market: str):
    show = pd.DataFrame({
        "종목": df["name"], "신호": df["signal"], "점수": df["total"], "현재가": df["price"],
        "1일(%)": df["chg1"], "1개월(%)": df["chg20"], "20일 상승확률": df["p20"] * 100,
        "20일 시장보다 강할 확률": (df["q20"] * 100) if "q20" in df else None,
        "추세": df.apply(_trend_txt, axis=1),
        "이익 수정 30일(%)": df["rev30"] if "rev30" in df else None})
    cfg = {"점수": st.column_config.NumberColumn(format="%+.1f"),
           "현재가": st.column_config.NumberColumn(format="%,.0f" if market == "KR" else "%,.2f"),
           "1일(%)": st.column_config.NumberColumn(format="%+.2f"), "1개월(%)": st.column_config.NumberColumn(format="%+.1f"),
           "이익 수정 30일(%)": st.column_config.NumberColumn(format="%+.1f", help="증권사 예상 EPS(내년, 없으면 올해)의 30일 변화"),
           "20일 시장보다 강할 확률": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
           "20일 상승확률": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100)}
    if market == "KR":
        show["외국인 20일(억)"], show["기관 20일(억)"] = df["f20"], df["i20"]
        cfg["외국인 20일(억)"] = st.column_config.NumberColumn(format="%+,.0f")
        cfg["기관 20일(억)"] = st.column_config.NumberColumn(format="%+,.0f")
    st.dataframe(show, hide_index=True, use_container_width=True, column_config=cfg)


@st.cache_data(ttl=3600, show_spinner=False)
def _one_price(code: str) -> pd.Series:
    lp, _ = dt.load_leader_prices("3y", [code])
    return lp[code].dropna() if code in lp else pd.Series(dtype=float)


def _detail(df: pd.DataFrame, market: str):
    st.subheader("종목 자세히 보기")
    pick = st.selectbox("종목", df["code"].tolist(), key=f"ld_pick_{market}",
                        format_func=lambda c: f"{df.set_index('code').loc[c, 'name']} ({df.set_index('code').loc[c, 'sector']})")
    r = df.set_index("code").loc[pick]
    with st.container(border=True):
        st.markdown(f"### {r['name']} — {r['signal']} (점수 {r['total']:+.1f})")
        st.markdown("\n".join(f"- **{nm}** {'+' if p > 0 else ''}{p:g}점: {why}" for nm, p, why in r["parts"]))
        st.caption(f"합계 +{TH:g} 이상이면 매수 우위, −{TH:g} 이하면 매도 우위, 그 사이는 유지예요. 기준일 {r['asof']}.")
        v = load_views().get("stocks", {}).get(pick)
        if v and str(v.get("url", "")).startswith("https://"):
            st.markdown(f"[관련 뉴스 보기 →]({v['url']})")
    s = _one_price(pick)
    if len(s) > 260:
        from views import projection
        st.markdown("**미리 보는 차트** — 앞으로 20거래일 가격 범위와 이동평균선 예상")
        projection.chart(s, r["name"], "원" if market == "KR" else "", key=f"ld_pj_{pick}")
    if market == "KR":
        f = dt.DATA_DIR / "kr" / "stock_flows.csv"
        if f.exists():
            g = pd.read_csv(f, parse_dates=["date"], dtype={"code": str})
            g = g[g["code"] == pick].sort_values("date").tail(60)
            if len(g):
                fig = go.Figure()
                for k, c in (("외국인", cm.BLUE), ("기관", cm.ORANGE)):
                    fig.add_trace(go.Bar(x=g["date"], y=g[k] / EOK, name=k, marker_color=c))
                fig.update_layout(barmode="group")
                fig.update_yaxes(title="억 원")
                st.markdown("**최근 60거래일 외국인·기관 순매수**")
                cm.show(fig, 260)


def _model_record(market: str):
    with st.expander("AI 예측 성적표 (얼마나 믿을 만한가)"):
        f = dt.DATA_DIR / "leaders_model.json"
        if f.exists():
            info = json.loads(f.read_text(encoding="utf-8")).get(market, {})
            rows = []
            for key, lbl in (("h5", "오를까 5일"), ("h20", "오를까 20일"), ("rel5", "지수보다 강할까 5일"), ("rel20", "지수보다 강할까 20일")):
                m = info.get(key) or {}
                if "hit" in m:
                    rows.append({"예측": lbl, "검증 시작": m["from"], "적중률(%)": m["hit"], "늘 한쪽으로 찍기(%)": m["naive"],
                                 "AUC": m["auc"], "확률 상위 20% 실제 상승(%)": m["top20_up"], "확률 하위 20% 실제 상승(%)": m["bottom20_up"]})
            if rows:
                st.markdown("**최근 1년 떼어 놓고 맞혀 보기** — 그 전 데이터로만 학습해 최근 1년을 예측한 결과예요.")
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                             column_config={c: st.column_config.NumberColumn(format="%.1f") for c in
                                            ("적중률(%)", "늘 한쪽으로 찍기(%)", "확률 상위 20% 실제 상승(%)", "확률 하위 20% 실제 상승(%)")} |
                             {"AUC": st.column_config.NumberColumn(format="%.3f")})
                st.caption("AUC 0.5 = 동전 던지기, 0.55 이상이면 약간의 예측력. '상위 20%'가 '하위 20%'보다 실제 상승 비율이 높을수록 종목 고르기에 쓸모 있어요.")
        f = dt.DATA_DIR / "leaders_pred.csv"
        if f.exists():
            log = pd.read_csv(f, dtype={"code": str})
            g = log[(log["market"] == market) & log["actual_up"].notna()]
            if len(g):
                g = g.assign(kind=g.get("kind", pd.Series("abs", index=g.index)).fillna("abs").map({"abs": "오를까", "rel": "지수보다 강할까"}))
                tb = g.groupby(["kind", "horizon"]).agg(채점=("hit", "size"), 적중률=("hit", "mean"), 실제상승=("actual_up", "mean"))
                tb[["적중률", "실제상승"]] *= 100
                st.markdown("**실전 기록** (매일 기록한 예측을 만기에 채점)")
                st.dataframe(tb.reset_index().rename(columns={"kind": "예측", "horizon": "기간(거래일)", "적중률": "적중률(%)", "실제상승": "실제 '예' 비율(%)"}),
                             hide_index=True, use_container_width=True)
            else:
                st.caption(f"실전 기록: {len(log[log['market'] == market])}건 기록 중, 5거래일 뒤부터 채점이 시작돼요.")


def _signal_record():
    """전체 신호의 실전 성적: 그 뒤 20거래일 수익률 − 같은 날 대장주 평균."""
    f = dt.DATA_DIR / "leader_signals.csv"
    if not f.exists():
        return
    log = pd.read_csv(f, dtype={"code": str})
    g = log[log["ex20"].notna()]
    if g.empty:
        st.caption(f"전체 신호 실전 기록: {log['asof'].nunique()}일치 쌓였어요 (첫 기록 {log['asof'].min()}). 20거래일 뒤부터 채점돼요.")
        return
    with st.expander(f"전체 신호 실전 성적 ({g['asof'].nunique()}일 채점)"):
        tb = g.groupby(["market", "signal"]).agg(채점=("ex20", "size"), 초과=("ex20", "mean")).reset_index()
        st.dataframe(tb.rename(columns={"market": "시장", "signal": "신호", "초과": "대장주 평균보다(%p)"}), hide_index=True, use_container_width=True,
                     column_config={"대장주 평균보다(%p)": st.column_config.NumberColumn(format="%+.2f")})
        st.caption("날마다 20일 구간이 겹쳐서, 채점 수가 많아 보여도 독립된 결과는 한 달에 한 번 정도예요. 1년 넘게 쌓여야 판단할 수 있어요.")


def page():
    st.title("대장주 예측·신호")
    cm.explain(f"""
- 분야별 **대장주**마다 AI가 **5거래일·20거래일 뒤 오를 확률**을 계산하고, 여기에 **추세·수급·업종 순환·뉴스·시장 환경**을 점수로 더해 **{BUY} / {HOLD} / {SELL}** 신호를 붙여요.
- 점수: AI 예측 −2~+2(오를 확률·지수보다 강할 확률 중 검증을 통과한 것만) · 추세 −1~+1 · 과열/과매도 ±1 · 수급(한국, 외국인+기관) −1~+1 · 업종 순환(한국)·S&P 500 대비 상대강도(미국) −1~+1 · 뉴스(Claude) −2~+2 · 가치(저평가/고평가) ±1 · 이익 수정(증권사 예상 EPS 30일 변화 ±3%↑ ±1, ±10%↑ ±1.5) · 시장 환경 ±1 → **합계 +{TH:g} 이상 매수 우위, −{TH:g} 이하 매도 우위**.
- AI는 대장주들을 시장별로 함께 학습하고 **최근 데이터에 더 큰 비중**을 둬요. 매일 예측을 기록하고 만기에 채점해 성적이 쌓여요.
- 뉴스 점수는 매일 아침 Claude가 분야·종목 소식을 읽고 매겨요.
- **배당락**: 시세는 배당을 반영한 수정주가로 계산해서, 배당락일에 배당만큼 내린 것을 '하락 추세'로 잘못 보지 않아요. 채점도 같은 기준으로 해요. 배당락이 가까운 종목은 이유 칸에 날짜와 예상 배당률을 적어 둬요.
- ⚠️ **규칙과 모델이 계산한 참고 신호예요. 투자 권유가 아니고, 저는 금융 자문가가 아니에요.** 개별 종목은 지수보다 훨씬 예측하기 어렵고, 실적 발표·공시 하루에 크게 바뀔 수 있어요.
""")
    st.warning("**이 신호로 종목을 고르면 더 낫다는 증거가 없어요.** 5년치로 시험해 보니 추세·과열·상대강도 점수가 높은 종목이 낮은 종목보다 "
               "그 뒤 20거래일 성과가 확실히 좋지 않았어요(한국 +0.3%p, 미국 −0.9%p, 둘 다 우연 범위). 뉴스·가치·이익 수정·수급 점수는 과거 기록이 없어 "
               "아직 시험하지 못했고, 2026-12-27부터 전체 신호를 날마다 기록해 채점해요. 종목의 상태를 요약한 표로만 봐주세요.")
    _signal_record()
    latest = load_latest()
    if latest is None or latest.empty:
        st.info("대장주 예측 파일이 아직 없어요. GitHub 자동 작업(매일 AI 예측 기록·채점)이 한 번 돌면 생겨요.")
        return
    views = load_views()
    risk = risk_level()
    if risk is not None:
        from views import riskgauge as rg
        st.caption(f"시장 환경: 위험선호 게이지 {risk:.0f} ({rg.label(risk)[0]}) · 예측 기준일 {latest['asof'].max()}"
                   + (f" · 뉴스 점수 {views.get('asof')}" if views.get("asof") else " · 뉴스 점수 없음"))
    tabs = st.tabs(["🇰🇷 한국 분야 대장주", "🇺🇸 미국 대장주"])
    for tab, market, groups in ((tabs[0], "KR", KR_LEADERS), (tabs[1], "US", US_LEADERS)):
        with tab:
            df = build_table(latest, market)
            if df.empty:
                st.info("이 시장의 예측이 아직 없어요.")
                continue
            tr = model_trust().get(market, {})
            msgs = []
            for k, nm in (("abs", "오를 확률"), ("rel", "지수보다 강할 확률")):
                t = tr.get(k, {})
                if t.get("auc") is not None:
                    state = "신호에 반영" if t["w"] == 1 else "절반만 반영" if t["w"] == 0.5 else "참고만(신호 제외)"
                    msgs.append(f"{nm} AUC {t['auc']:.2f} → **{state}**")
            if msgs:
                (st.info if any(tr.get(k, {}).get("w", 0) > 0 for k in ("abs", "rel")) else st.warning)(
                    "🧪 최근 1년 떼어 놓고 검증한 AI 성적(0.50 = 동전 던지기, 0.53 이상이어야 반영): " + " · ".join(msgs))
            cnt = df["signal"].value_counts()
            c1, c2, c3 = st.columns(3)
            c1.metric(BUY, f"{cnt.get(BUY, 0)}종목")
            c2.metric(HOLD, f"{cnt.get(HOLD, 0)}종목")
            c3.metric(SELL, f"{cnt.get(SELL, 0)}종목")
            top = df.sort_values("total", ascending=False)
            st.markdown("**점수 상위**: " + " · ".join(f"{r['name']}({r['total']:+.1f})" for _, r in top.head(5).iterrows())
                        + "  \n**점수 하위**: " + " · ".join(f"{r['name']}({r['total']:+.1f})" for _, r in top.tail(5)[::-1].iterrows()))
            sv = views.get("kr_sectors" if market == "KR" else "us_sectors", {})
            order = sorted(groups, key=lambda s: -df[df["sector"] == s]["total"].mean() if (df["sector"] == s).any() else 0)
            for sec in order:
                g = df[df["sector"] == sec].sort_values("total", ascending=False)
                if g.empty:
                    continue
                head = f"{sec} · 평균 점수 {g['total'].mean():+.1f}"
                if market == "KR" and g["quad"].notna().any():
                    head += f" · 업종 순환 '{g['quad'].iloc[0]}'"
                with st.expander(head, expanded=False):
                    v = sv.get(sec)
                    if v:
                        tone = {2: "매우 긍정", 1: "긍정", 0: "중립", -1: "부정", -2: "매우 부정"}.get(int(v.get("tone", 0)), "")
                        st.markdown(f"📰 **뉴스 ({tone})**: {v.get('summary', '')}")
                        src = [s for s in v.get("sources", []) if str(s.get("url", "")).startswith("https://")]
                        if src:
                            st.caption(" · ".join(f"[{s['title']}]({s['url']})" for s in src[:3]))
                    _table(g, market)
            _detail(df, market)
            _model_record(market)
    cm.source("AI 예측·지표: GitHub 자동 계산(야후 파이낸스 수정주가) · 수급: 네이버 증권 · 뉴스 점수: Claude (data/leader_views.json)")
