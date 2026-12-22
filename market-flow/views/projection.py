"""미리 보는 차트: 앞으로 20거래일 가격 범위 + 5·10·20·60일 이동평균선이 어떻게 움직일지 시뮬레이션해요."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt

MAS = [(5, "#F59E0B"), (10, "#A78BFA"), (20, "#22C55E"), (60, "#F472B6")]
DAYS = 20
N_PATHS = 3000
INDICES = {"^KS11": "코스피", "^KQ11": "코스닥", "^GSPC": "S&P 500", "^IXIC": "나스닥", "^SOX": "미국 반도체 (SOX)"}


@st.cache_data(ttl=3600, show_spinner="앞으로의 가격 경로를 시뮬레이션하는 중…")
def simulate(s: pd.Series, days: int = DAYS, n: int = N_PATHS, drift_daily: float = 0.0, seed: int = 7,
             market: str | None = None) -> dict:
    """'필터링한 과거 수익률 재추출' 방식:
    과거 일간 수익률을 그때의 변동성으로 나눠 '모양'만 남긴 뒤, 지금 변동성을 곱해 무작위로 이어 붙여요.
    → 급등락이 잦은 실제 시장의 꼬리 위험을 살리면서, 요즘 출렁임 크기에 맞춘 범위가 나와요."""
    s = s.dropna()
    s = s[s.diff().fillna(1) != 0]
    r = np.log(s).diff().dropna().tail(750)
    vol = r.ewm(span=20).std().shift(1).bfill()
    z = (r / vol).replace([np.inf, -np.inf], np.nan).dropna().values
    z = (z - z.mean()) / z.std()
    sig_now = float(0.7 * r.tail(20).std() + 0.3 * r.tail(250).std())  # 최근 변동성 위주, 1년 변동성으로 안정화
    rng = np.random.default_rng(seed)
    draws = rng.choice(z, size=(n, days)) * sig_now + drift_daily - 0.5 * sig_now ** 2
    paths = float(s.iloc[-1]) * np.exp(np.cumsum(draws, axis=1))  # (n, days)
    hist = s.values[-max(m for m, _ in MAS):]
    full = np.hstack([np.tile(hist, (n, 1)), paths])
    k = len(hist)
    ma = {}
    for m, _ in MAS:
        c = np.cumsum(np.hstack([np.zeros((n, 1)), full]), axis=1)
        roll = (c[:, m:] - c[:, :-m]) / m  # 길이 len(full)-m+1
        ma[m] = roll[:, -(days + 1):]  # 오늘 + 앞으로 days일
    last = s.index[-1]
    if market:  # 휴장일을 빼고 실제 거래일로 (연말 휴장·설 연휴 등)
        import mcal
        fut_idx = mcal.trading_days(market, last, days)
    else:
        fut_idx = pd.bdate_range(last + pd.Timedelta(days=1), periods=days)
    return {"paths": paths, "ma": ma, "idx": fut_idx, "last": last, "price": float(s.iloc[-1]), "sig": sig_now}


def cross_level(s: pd.Series, short: int, long: int) -> float:
    """내일 종가가 얼마면 short일선이 long일선과 같아지는지 (교차 기준 가격)."""
    v = s.dropna().values
    a, b = v[-(short - 1):].sum(), v[-(long - 1):].sum()
    return float((b / long - a / short) / (1 / short - 1 / long))


def chart(s: pd.Series, name: str, unit: str = "", drift_note: str | None = None, key: str = "pj", market: str | None = None):
    s = s.dropna()
    s = s[s.diff().fillna(1) != 0]
    if len(s) < 260:
        st.info("미리 보는 차트를 그리려면 1년 이상의 시세가 필요해요.")
        return
    if market is None:
        market = "KR" if unit == "원" else "US"
    sim = simulate(s, market=market)
    paths, idx = sim["paths"], sim["idx"]
    try:
        import mcal
        wn = mcal.window_notes(market, sim["last"], len(idx))
        if wn["notes"]:
            st.caption("📅 이 20거래일 안에: " + " · ".join(wn["notes"]))
    except Exception:
        pass
    q = {p: np.percentile(paths, p, axis=0) for p in (10, 25, 50, 75, 90)}
    show_n = st.radio("과거 표시 기간", ["3개월", "6개월", "1년"], index=1, horizontal=True, key=f"{key}_span")
    back = {"3개월": 66, "6개월": 130, "1년": 252}[show_n]
    pick = st.multiselect("이동평균선", [m for m, _ in MAS], default=[5, 20, 60], format_func=lambda m: f"{m}일선", key=f"{key}_ma")
    hist = s.tail(back)

    fig = go.Figure()
    # 범위 (80% · 50%)
    for lo, hi, op, nm in ((10, 90, 0.12, "80% 범위"), (25, 75, 0.22, "50% 범위")):
        fig.add_trace(go.Scatter(x=list(idx) + list(idx[::-1]), y=list(q[hi]) + list(q[lo][::-1]), fill="toself",
                                 fillcolor=f"rgba(96,165,250,{op})", line=dict(width=0), name=nm, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=hist.index, y=hist, name="종가", line=dict(color="#E2E8F0", width=2)))
    fig.add_trace(go.Scatter(x=[sim["last"]] + list(idx), y=[sim["price"]] + list(q[50]), name="가운데 경로",
                             line=dict(color="#60A5FA", width=2, dash="dash")))
    for m, col in MAS:
        if m not in pick:
            continue
        ma_hist = s.rolling(m).mean().reindex(hist.index)
        fig.add_trace(go.Scatter(x=hist.index, y=ma_hist, name=f"{m}일선", line=dict(color=col, width=1.4)))
        fut = np.median(sim["ma"][m], axis=0)  # 오늘 포함 days+1개
        fig.add_trace(go.Scatter(x=[sim["last"]] + list(idx), y=fut, name=f"{m}일선 (예상)", showlegend=False,
                                 line=dict(color=col, width=1.4, dash="dot")))
    fig.add_vline(x=sim["last"], line_dash="dot", line_color=cm.MUTED)
    fig.add_annotation(x=sim["last"], y=1.02, yref="paper", text="오늘", showarrow=False, font=dict(color=cm.MUTED, size=11))
    fig.update_layout(hovermode="x unified")
    cm.show(fig, 460)
    st.caption("실선 = 지금까지, 점선 = 앞으로 예상(가운데 경로 기준), 파란 띠 = 가격이 들어올 범위(진한 띠 50%, 옅은 띠 80%).")

    # 표: 5·10·20거래일 뒤
    rows = []
    for h in (5, 10, 20):
        p = paths[:, h - 1]
        r = {"기간": f"{h}거래일 뒤 ({idx[h - 1]:%m/%d})", "하단(10%)": np.percentile(p, 10), "가운데": np.percentile(p, 50),
             "상단(90%)": np.percentile(p, 90), "지금보다 오를 확률(%)": (p > sim["price"]).mean() * 100}
        for a, b in ((5, 20), (20, 60)):
            r[f"{a}일선>{b}일선 확률(%)"] = (sim["ma"][a][:, h] > sim["ma"][b][:, h]).mean() * 100
        r["60일선 위 확률(%)"] = (p > sim["ma"][60][:, h]).mean() * 100
        rows.append(r)
    fmt = "%,.0f" if sim["price"] > 1000 else "%,.2f"
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format=fmt) for c in ("하단(10%)", "가운데", "상단(90%)")}
                 | {c: st.column_config.NumberColumn(format="%.0f") for c in rows[0] if c.endswith("(%)")})

    # 지금 이동평균선 배열과 교차 기준 가격
    now = {m: float(s.rolling(m).mean().iloc[-1]) for m, _ in MAS}
    order = sorted(now, key=lambda m: -now[m])
    if order == [5, 10, 20, 60]:
        arr = "**정배열** (5 > 10 > 20 > 60일선) — 상승 추세가 고르게 이어지는 모양"
    elif order == [60, 20, 10, 5]:
        arr = "**역배열** (60 > 20 > 10 > 5일선) — 하락 추세가 고르게 이어지는 모양"
    else:
        arr = "**혼조** — 짧은 선과 긴 선이 엉켜 방향을 찾는 중"
    lines = [f"- 지금 이동평균선: {arr}  \n  5일선 {now[5]:,.2f} · 10일선 {now[10]:,.2f} · 20일선 {now[20]:,.2f} · 60일선 {now[60]:,.2f}"]
    for a, b in ((5, 20), (20, 60)):
        lvl = cross_level(s, a, b)
        above = now[a] > now[b]
        gap = (lvl / sim["price"] - 1) * 100
        if above:
            tail = ("아래로 내려가면 데드크로스(하락 신호)가 나요." if gap < 0 else
                    "아래면 데드크로스(하락 신호)가 나요 — 지금 가격보다 높은 수준이라, 내일 그만큼 오르지 못하면 바로 교차해요.")
            lines.append(f"- {a}일선이 {b}일선 **위**에 있어요. 내일 종가가 **{lvl:,.2f}{unit}**({gap:+.1f}%) {tail}")
        else:
            tail = ("위로 오르면 골든크로스(상승 신호)가 나요." if gap > 0 else
                    "위면 골든크로스(상승 신호)가 나요 — 지금 가격보다 낮은 수준이라, 내일 그만큼 빠지지 않으면 바로 교차해요.")
            lines.append(f"- {a}일선이 {b}일선 **아래**에 있어요. 내일 종가가 **{lvl:,.2f}{unit}**({gap:+.1f}%) {tail}")
        # 가운데 경로에서 교차가 생기는 날
        med_a, med_b = np.median(sim["ma"][a], axis=0), np.median(sim["ma"][b], axis=0)
        flips = np.where(np.sign(med_a - med_b)[1:] != np.sign(med_a - med_b)[:-1])[0]
        if len(flips):
            d = idx[flips[0]]
            lines.append(f"  가운데 경로대로라면 **{d:%m/%d} 무렵** {a}·{b}일선이 교차해요 ({'데드크로스' if above else '골든크로스'}).")
    st.markdown("\n".join(lines))
    st.caption(f"방법: 이 종목의 최근 3년 일간 움직임 모양을 지금 변동성(하루 약 {sim['sig'] * 100:.1f}%)에 맞춰 "
               f"{N_PATHS:,}가지 경로로 이어 붙인 시뮬레이션이에요. 평균 방향은 0(중립)으로 두고, 이동평균선은 각 경로에서 직접 계산했어요. "
               + (drift_note or "AI 예측은 검증 성적이 낮아 방향에 넣지 않았어요.")
               + " 앞날을 맞히는 그림이 아니라 '보통 이 정도 범위에서 움직인다'는 참고 그림이에요.")


def page():
    st.title("미리 보는 차트")
    cm.explain("""
- 지수나 대장주를 고르면 **앞으로 20거래일 동안 가격이 들어올 범위**와 **5·10·20·60일 이동평균선이 어떻게 움직일지**를 미리 그려 줘요.
- 파란 띠는 시뮬레이션한 3,000가지 경로 중 가운데 50%·80%가 지나는 범위예요. 출렁임이 큰 종목일수록 띠가 넓어요.
- 이동평균선은 앞으로의 가격에 따라 달라지기 때문에, 경로마다 직접 계산해서 **골든크로스·데드크로스 가능성**과 **교차가 나는 기준 가격**을 알려 줘요.
- 방향(오를지 내릴지)은 넣지 않은 중립 시뮬레이션이에요. 방향 판단은 '대장주 예측·신호'와 'AI 모델 예측'을 함께 보세요.
""")
    from config import KR_LEADERS, US_LEADERS
    groups = {"지수": INDICES}
    groups.update({f"🇰🇷 {k}": v for k, v in KR_LEADERS.items()})
    groups.update({f"🇺🇸 {k}": v for k, v in US_LEADERS.items()})
    c1, c2 = st.columns(2)
    with c1:
        g = st.selectbox("분류", list(groups), key="pj_group")
    with c2:
        code = st.selectbox("종목", list(groups[g]), format_func=lambda c: groups[g][c], key="pj_code")
    name = groups[g][code]
    if g == "지수":
        p = cm.prices()
        cm.warn_if_sample(cm.price_note())
        s = p[code] if code in p else pd.Series(dtype=float)
        note = cm.price_note()
    else:
        lp, note = dt.load_leader_prices("3y", [code])
        if "샘플" in note:
            st.warning(note)
        s = lp[code] if code in lp else pd.Series(dtype=float)
    if s.dropna().empty:
        st.info(f"{name} 시세를 불러오지 못했어요.")
        return
    st.subheader(name)
    mk = "KR" if (g.startswith("🇰🇷") or code in ("^KS11", "^KQ11")) else "US"
    chart(s, name, "원" if g.startswith("🇰🇷") else "", key=f"pj_{code}", market=mk)
    cm.source(note)
