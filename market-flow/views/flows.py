"""수급: 투자자별 매매 / 수급 타이밍 신호 / 분야별 / 개인 자금(예탁금·신용잔고)."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import pandas as pd

import common as cm
import flow_signals as fs


def _streak(s) -> int:
    """마지막 날부터 같은 방향(+/−)이 며칠 연속인지. 양수=연속 순매수."""
    sign = (s > 0).astype(int) - (s < 0).astype(int)
    last = sign.iloc[-1]
    n = 0
    for v in reversed(sign.tolist()):
        if v == last and v != 0:
            n += 1
        else:
            break
    return n * last


def investors():
    st.title("투자자별 매매")
    cm.explain("""
- 한국 시장은 **외국인** 매매가 지수 방향과 가장 밀접해요. 며칠 **연속**으로 사고파는지가 특히 중요해요.
- 외국인이 판 물량을 **기관과 개인 중 누가 받아내는지**도 봐요. 개인만 받아내는 하락장은 오래가는 경우가 많아요.
- 누적 차트가 꾸준히 오르는 주체가 '지금 시장을 끌고 가는 쪽'이에요.
""")
    mkt = st.radio("시장", ["KOSPI", "KOSDAQ"], horizontal=True, key="inv_mkt",
                   format_func=lambda x: {"KOSPI": "코스피", "KOSDAQ": "코스닥"}[x])
    f, note = cm.flows(mkt)
    if f is None:
        st.info(note + "\n\n`pykrx` 설치 여부와 한국거래소 접속을 확인해 주세요.")
        return
    f = f / 1e8
    if "외국인" in f:
        st_ = _streak(f["외국인"])
        c1, c2, c3 = st.columns(3)
        c1.metric("외국인 연속", f"{abs(st_)}일 {'순매수' if st_ > 0 else '순매도'}")
        c2.metric("최근 5일 외국인", f"{f['외국인'].tail(5).sum():+,.0f}억 원")
        c3.metric("최근 20일 외국인", f"{f['외국인'].tail(20).sum():+,.0f}억 원")
    fig = go.Figure()
    for col, color in [("외국인", cm.BLUE), ("기관", cm.ORANGE), ("개인", cm.MUTED)]:
        if col in f:
            fig.add_trace(go.Bar(x=f.index, y=f[col], name=col, marker_color=color))
    fig.update_layout(barmode="relative", yaxis_title="억 원")
    st.subheader("일별 순매수")
    cm.show(fig, 360)
    st.subheader("누적 순매수")
    cm.show(px.line(f.cumsum(), labels={"value": "억 원", "index": "", "variable": ""},
                    color_discrete_map={"외국인": cm.BLUE, "기관": cm.ORANGE, "개인": cm.MUTED}), 300)
    s20 = f.tail(20).sum()
    st.markdown(" · ".join(f"최근 20일 {k} **{v:+,.0f}억 원**" for k, v in s20.items()))
    cm.source(note)



def _gauge(v: float):
    color = cm.UP if v >= 15 else cm.DOWN if v <= -15 else cm.MUTED
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=v, number={"font": {"size": 40}},
        title={"text": f"수급 점수<br><span style='font-size:0.8em'>{fs.score_label(v)}</span>"},
        gauge={"axis": {"range": [-100, 100], "tickvals": [-100, -50, -15, 15, 50, 100]}, "bar": {"color": color},
               "steps": [{"range": [-100, -15], "color": "rgba(229,83,75,0.15)"},
                         {"range": [-15, 15], "color": "rgba(154,160,166,0.15)"},
                         {"range": [15, 100], "color": "rgba(63,185,127,0.15)"}]}))
    fig.update_layout(height=270, margin=dict(l=20, r=20, t=70, b=0))
    return fig


def timing():
    st.title("수급 타이밍 신호")
    st.caption("외국인·기관·개인의 매매 흐름에서 '흐름이 바뀌는 순간'을 찾아 보여줘요. "
               "과거 통계를 보여주는 참고 자료이며 매매 권유가 아니에요.")
    cm.explain("""
- **수급 점수 (−100 ~ +100)**: 외국인·기관의 최근 5일·20일 순매수를 각자의 평소 수준과 비교해 합친 점수예요. +15 이상이면 매수 우위, −15 이하면 매도 우위예요.
- **신호 6가지**
  - 🟢 **외국인 매수 전환**: 한 달간 팔던 외국인이 최근 5일 합계로 순매수 전환
  - 🟢 **외국인·기관 동반 매수**: 두 큰손이 3일 연속 함께 순매수
  - 🟢 **바닥 다이버전스**: 지수는 한 달 새 3% 넘게 빠졌는데 외국인은 그동안 순매수
  - 🔴 **외국인 연속 매도**: 외국인이 5일 연속 팔면서 지수도 하락
  - 🔴 **개인 홀로 매수**: 외국인·기관이 모두 팔고 개인만 3일 연속 받는 장
  - 🔴 **고점 다이버전스**: 지수는 한 달 새 3% 넘게 올랐는데 외국인은 그동안 순매도
- 아래 **검증표**에서 같은 신호가 과거에 나온 뒤 지수가 실제로 어떻게 움직였는지 확인할 수 있어요. '평소'보다 확실히 좋거나 나빴던 신호만 의미가 있어요.
""")
    mkt = st.radio("시장", ["KOSPI", "KOSDAQ"], horizontal=True, key="tm_mkt",
                   format_func=lambda x: {"KOSPI": "코스피", "KOSDAQ": "코스닥"}[x])
    f, note = cm.flows_long(mkt)
    if f is None or len(f) < 80:
        st.info((note or "데이터가 부족해요.") + "\n\n한국거래소(pykrx) 접속이 필요해요. 해외 서버에서는 막힐 수 있어요.")
        return
    t = "^KS11" if mkt == "KOSPI" else "^KQ11"
    p = cm.prices()
    if t not in p:
        st.info("지수 데이터를 불러오지 못했어요.")
        return
    sig = fs.compute(f, p[t])
    last = sig.iloc[-1]
    nm = "코스피" if mkt == "KOSPI" else "코스닥"

    a, b = st.columns([1, 1])
    with a:
        st.plotly_chart(_gauge(float(last["score"]) if pd.notna(last["score"]) else 0), use_container_width=True)
    with b:
        st.markdown(f"#### 지금 수급 상태 ({sig.index[-1]:%m/%d} 기준)")
        stv = int(last["f_streak"])
        st.markdown(f"- 외국인: **{abs(stv)}일 연속 {'순매수' if stv > 0 else '순매도'}**")
        st.markdown(f"- 외국인 5일 {last['f5']:+,.0f}억 · 20일 {last['f20']:+,.0f}억")
        st.markdown(f"- 기관 5일 {last['i5']:+,.0f}억 · 20일 {last['i20']:+,.0f}억")
        st.markdown(f"- {nm} 20일 등락 {last['px20']:+.1f}%")

    st.subheader("최근 5거래일 안에 나온 신호")
    act = fs.active_now(sig, 5)
    bt = fs.backtest(sig).set_index("key")
    if not act:
        st.info("최근 5거래일 동안 새로 나온 신호가 없어요. 수급이 뚜렷한 방향 없이 흘러가는 중이에요.")
    for s in act:
        r = bt.loc[s["key"]]
        icon = "🟢" if s["kind"] == "매수" else "🔴"
        stat = (f"과거 {int(r['횟수'])}번 중 20일 뒤 평균 **{r['20일 뒤 평균(%)']:+.1f}%**, "
                f"오른 확률 **{r['20일 뒤 상승 확률(%)']:.0f}%** (평소 {r['평소 20일 평균(%)']:+.1f}%)"
                if r["횟수"] and pd.notna(r["20일 뒤 평균(%)"]) else "과거 사례가 부족해 통계를 낼 수 없어요.")
        box = st.success if s["kind"] == "매수" else st.error
        box(f"{icon} **{s['name']}** ({s['date']:%m/%d})\n\n{s['desc']}\n\n{stat}")

    st.subheader(f"{nm}와 신호 위치 (최근 1년)")
    h = sig.tail(250)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=h.index, y=h["price"], name=nm, line=dict(color=cm.BLUE, width=2)))
    for key, sname, kind, _ in fs.SIGNALS:
        d = h[h[key].fillna(False)]
        if d.empty:
            continue
        up = kind == "매수"
        fig.add_trace(go.Scatter(x=d.index, y=d["price"] * (0.985 if up else 1.015), mode="markers", name=sname,
                                 marker=dict(symbol="triangle-up" if up else "triangle-down", size=11,
                                             color=cm.UP if up else cm.DOWN,
                                             line=dict(width=1, color="#0E1117"))))
    fig.add_trace(go.Bar(x=h.index, y=h["score"], name="수급 점수 (오른쪽)", yaxis="y2", opacity=0.25,
                         marker_color=[cm.UP if v > 0 else cm.DOWN for v in h["score"].fillna(0)]))
    fig.update_layout(yaxis=dict(title=nm), yaxis2=dict(overlaying="y", side="right", range=[-100, 100], title="점수"))
    cm.show(fig, 420)
    st.caption("▲ 매수 쪽 신호 · ▼ 주의 신호 · 막대는 수급 점수예요. 마우스를 올리면 신호 이름이 보여요.")

    st.subheader("신호 검증표: 과거에 이 신호가 나온 뒤")
    show = fs.backtest(sig).drop(columns=["key"])
    show["마지막 발생"] = pd.to_datetime(show["마지막 발생"]).dt.strftime("%Y-%m-%d").fillna("—")

    def verdict(r):
        if not r["횟수"] or pd.isna(r["20일 뒤 평균(%)"]) or r["횟수"] < 5:
            return "표본 부족"
        diff = r["20일 뒤 평균(%)"] - r["평소 20일 평균(%)"]
        good = diff > 0.5 if r["종류"] == "매수" else diff < -0.5
        return "✅ 통했음" if good else "❌ 별 차이 없음"
    show["판정"] = show.apply(verdict, axis=1)
    pct = {c: st.column_config.NumberColumn(format="%+.2f") for c in show.columns if "평균" in c}
    prob = {c: st.column_config.NumberColumn(format="%.0f") for c in show.columns if "확률" in c}
    st.dataframe(show, hide_index=True, use_container_width=True, column_config=pct | prob)
    st.caption("판정: 매수 신호는 20일 뒤 평균이 평소보다 0.5%p 넘게 높았으면, 주의 신호는 0.5%p 넘게 낮았으면 '통했음'. "
               "신호가 5번 미만이면 우연일 수 있어 표본 부족으로 둬요.")

    st.subheader("수급 점수 구간별 20일 뒤 결과")
    st.dataframe(fs.score_buckets(sig, 20), hide_index=True, use_container_width=True,
                 column_config={"20일 뒤 평균(%)": st.column_config.NumberColumn(format="%+.2f"),
                                "상승 확률(%)": st.column_config.NumberColumn(format="%.0f")})
    st.caption(f"최근 약 3년({len(sig):,}거래일) 데이터로 계산했어요. 과거 통계는 미래를 보장하지 않아요.")
    cm.source(note)


SEC_PERIODS = {"오늘(최근 1일)": 1, "1주": 5, "1개월": 20, "3개월": 60}


def _judge(fo: float, ins: float) -> str:
    if fo > 0 and ins > 0:
        return "🟢 동반 매수"
    if fo < 0 and ins < 0:
        return "🔴 동반 매도"
    if fo > 0:
        return "🟡 외국인만 매수"
    if ins > 0:
        return "🟡 기관만 매수"
    return "⚪ 보합"


def sectors():
    st.title("분야별 수급")
    st.caption("반도체·2차전지·에너지 등 분야별로 외국인·기관·개인이 얼마나 사고팔았는지 보여줘요. "
               "분야마다 대표 종목(3~6개)의 순매수를 합산했어요. 참고 자료이며 매매 권유가 아니에요.")
    cm.explain("""
- **어떻게 계산하나요?** 분야 대표 종목의 날짜별 순매수 수량 × 그날 종가를 더해 '순매수 금액'을 만들어요. 실제 체결 금액과 조금 다를 수 있어요.
- **동반 매수**(외국인·기관 모두 순매수) 분야는 큰손 자금이 몰리는 곳, **동반 매도** 분야는 자금이 빠져나가는 곳이에요.
- **수급과 가격이 엇갈리는 분야**를 눈여겨보세요. 가격은 빠지는데 외국인이 사 모으면 바닥 다지기, 가격은 오르는데 외국인이 팔면 차익 실현일 수 있어요.
- 분야 구성: 반도체(삼성전자·SK하이닉스 등), 2차전지(LG에너지솔루션·삼성SDI·에코프로 등), 에너지·전력(SK이노베이션·한국전력·두산에너빌리티 등), 자동차, 바이오, 금융, 조선, 방산, 인터넷·게임, 철강·화학
""")
    sec, stk, note = cm.sector_flows()
    if sec is None or sec.empty:
        st.info(note)
        return
    sec = sec.sort_values("date")
    dates = sorted(sec["date"].unique())
    per = st.radio("기간", list(SEC_PERIODS), index=1, horizontal=True, key="secf_per")
    n = SEC_PERIODS[per]
    since = dates[-min(n, len(dates))]
    win = sec[sec["date"] >= since]
    g = win.groupby("sector").agg(외국인=("외국인", "sum"), 기관=("기관", "sum"), 개인=("개인", "sum")).div(1e8)
    # 분야 수익률: 기간 동안 일별 평균 등락률을 누적
    ret = win.groupby("sector")["등락률"].apply(lambda r: ((1 + r.fillna(0) / 100).prod() - 1) * 100)
    g["분야 수익률(%)"] = ret
    g["큰손 합계"] = g["외국인"] + g["기관"]
    g["판단"] = [_judge(a, b) for a, b in zip(g["외국인"], g["기관"])]
    g = g.sort_values("큰손 합계", ascending=False)

    top_in, top_out = g.index[0], g.index[-1]
    st.markdown(f"**{per} 기준** ({pd.Timestamp(since):%m/%d} ~ {pd.Timestamp(dates[-1]):%m/%d}) · "
                f"큰손 자금이 가장 많이 들어온 분야 **{top_in}** ({g.loc[top_in, '큰손 합계']:+,.0f}억) · "
                f"가장 많이 빠진 분야 **{top_out}** ({g.loc[top_out, '큰손 합계']:+,.0f}억)")

    st.subheader("분야별 순매수 (억 원)")
    order = list(g.index)
    fig = go.Figure()
    fig.add_trace(go.Bar(y=order, x=g["외국인"], name="외국인", orientation="h", marker_color=cm.BLUE))
    fig.add_trace(go.Bar(y=order, x=g["기관"], name="기관", orientation="h", marker_color=cm.ORANGE))
    fig.update_layout(barmode="group", yaxis=dict(autorange="reversed"), hovermode="y unified",
                      height=80 + 48 * len(order), margin=dict(l=10, r=10, t=36, b=10), legend=dict(orientation="h"))
    fig.add_vline(x=0, line_color=cm.MUTED)
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("분야별 요약표")
    show = g.reset_index().rename(columns={"sector": "분야"})
    st.dataframe(show[["분야", "판단", "외국인", "기관", "개인", "큰손 합계", "분야 수익률(%)"]], hide_index=True,
                 use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format="%+,.0f") for c in ("외국인", "기관", "개인", "큰손 합계")}
                 | {"분야 수익률(%)": st.column_config.NumberColumn(format="%+.1f%%")})
    st.caption("단위: 억 원. 큰손 합계 = 외국인 + 기관.")

    st.subheader("수급 vs 가격: 엇갈리는 분야 찾기")
    fig2 = go.Figure(go.Scatter(
        x=g["큰손 합계"], y=g["분야 수익률(%)"], mode="markers+text", text=g.index, textposition="top center",
        marker=dict(size=14, color=[cm.UP if v > 0 else cm.DOWN for v in g["큰손 합계"]])))
    fig2.add_hline(y=0, line_color=cm.MUTED)
    fig2.add_vline(x=0, line_color=cm.MUTED)
    fig2.update_layout(xaxis_title="큰손(외국인+기관) 순매수, 억 원", yaxis_title="분야 수익률 %", hovermode="closest",
                       height=420, margin=dict(l=10, r=10, t=36, b=10))
    st.plotly_chart(fig2, use_container_width=True)
    div_up = [s for s in g.index if g.loc[s, "큰손 합계"] > 0 and g.loc[s, "분야 수익률(%)"] < 0]
    div_dn = [s for s in g.index if g.loc[s, "큰손 합계"] < 0 and g.loc[s, "분야 수익률(%)"] > 0]
    st.markdown("- 오른쪽 아래(큰손은 사는데 가격은 하락): " + (", ".join(f"**{s}**" for s in div_up) or "없음") + " → 바닥 다지기 후보")
    st.markdown("- 왼쪽 위(가격은 오르는데 큰손은 매도): " + (", ".join(f"**{s}**" for s in div_dn) or "없음") + " → 차익 실현 주의")

    st.subheader("최근 20거래일 외국인 순매수 지도")
    last20 = sec[sec["date"] >= dates[-min(20, len(dates))]]
    hm = last20.pivot_table(index="sector", columns="date", values="외국인", aggfunc="sum").reindex(order) / 1e8
    fig3 = go.Figure(go.Heatmap(z=hm.values, x=[pd.Timestamp(d).strftime("%m/%d") for d in hm.columns], y=hm.index,
                                colorscale=[[0, cm.DOWN], [0.5, "#1A1F2B"], [1, cm.UP]], zmid=0,
                                colorbar=dict(title="억 원")))
    fig3.update_layout(height=80 + 36 * len(order), margin=dict(l=10, r=10, t=36, b=10))
    st.plotly_chart(fig3, use_container_width=True)
    st.caption("초록은 외국인 순매수, 빨강은 순매도한 날이에요. 같은 색이 가로로 이어지면 연속 매매예요.")

    st.subheader("분야 자세히 보기")
    pick = st.selectbox("분야 선택", order, key="secf_pick")
    one = sec[sec["sector"] == pick].set_index("date").sort_index()
    cum = one[["외국인", "기관", "개인"]].cumsum() / 1e8
    fig4 = go.Figure()
    for col, c in (("외국인", cm.BLUE), ("기관", cm.ORANGE), ("개인", cm.MUTED)):
        fig4.add_trace(go.Scatter(x=cum.index, y=cum[col], name=f"{col} 누적", line=dict(color=c, width=2)))
    px_idx = (1 + one["등락률"].fillna(0) / 100).cumprod() * 100
    fig4.add_trace(go.Scatter(x=px_idx.index, y=px_idx, name="분야 지수 (오른쪽, 시작=100)", yaxis="y2",
                              line=dict(color="#E6E8EB", width=1.5, dash="dot")))
    fig4.update_layout(yaxis=dict(title="누적 순매수 (억 원)"), yaxis2=dict(overlaying="y", side="right", title="분야 지수"))
    cm.show(fig4, 360)
    if stk is not None and not stk.empty:
        s2 = stk[(stk["sector"] == pick) & (stk["date"] >= since)]
        if not s2.empty:
            tb = s2.groupby("name").agg(외국인=("외국인", "sum"), 기관=("기관", "sum"), 개인=("개인", "sum")).div(1e8)
            lastrow = s2.sort_values("date").groupby("name").tail(1).set_index("name")
            if "f_hold" in lastrow:
                tb["외국인 보유율(%)"] = lastrow["f_hold"]
            tb["판단"] = [_judge(a, b) for a, b in zip(tb["외국인"], tb["기관"])]
            tb = tb.sort_values("외국인", ascending=False).reset_index().rename(columns={"name": "종목"})
            st.markdown(f"**{pick} 종목별 ({per})**")
            st.dataframe(tb, hide_index=True, use_container_width=True,
                         column_config={c: st.column_config.NumberColumn(format="%+,.0f") for c in ("외국인", "기관", "개인")}
                         | {"외국인 보유율(%)": st.column_config.NumberColumn(format="%.2f")})
    st.caption(f"최근 {len(dates)}거래일 데이터예요. 평일 09:30·16:00에 자동으로 갱신돼요.")
    cm.source(note)


@st.cache_data(ttl=1800)
def _deposit():
    import data as dt
    return dt.load_kr_deposit()


def _pct_rank(s: pd.Series, n: int = 756) -> float:
    w = s.dropna().tail(n)
    return float((w <= w.iloc[-1]).mean() * 100) if len(w) > 20 else float("nan")


def personal():
    st.title("개인 자금: 예탁금·신용잔고")
    cm.explain("""
- **고객예탁금**: 증권 계좌에 넣어 두고 아직 주식을 사지 않은 돈이에요. 늘면 '살 준비가 된 돈'이 쌓이는 거예요.
- **신용잔고(신용융자)**: 증권사에서 빌려 산 주식 금액, 흔히 말하는 **빚투**예요. 빠르게 늘면 과열, 주가가 떨어질 때는
  반대매매(강제 매도)가 나와 하락을 키울 수 있어요.
- **빚투 비율 = 신용잔고 ÷ 고객예탁금**: 대기 자금에 비해 빚이 얼마나 많은지예요. 지난 3년 중 높은 쪽일수록 조심할 구간이에요.
- 금융투자협회 집계라 **1~2영업일 늦게** 나와요. 종합 확률 계산에서도 그만큼 늦춰서 써요.
""")
    d, note = _deposit()
    if d is None or d.empty:
        st.info("아직 고객예탁금·신용잔고 자료가 없어요. GitHub '한국 시장 데이터 받기'가 한 번 돌면 채워져요.")
        return
    d = d.sort_index()
    jo = d / 1e4  # 억 → 조
    ratio = d["신용잔고"] / d["고객예탁금"] * 100
    last = d.index[-1]
    c1, c2, c3 = st.columns(3)
    for col, (nm, s) in zip((c1, c2), (("고객예탁금", jo["고객예탁금"]), ("신용잔고", jo["신용잔고"]))):
        ch = (s.iloc[-1] / s.iloc[-21] - 1) * 100 if len(s) > 21 else float("nan")
        col.metric(nm, f"{s.iloc[-1]:,.1f}조 원", f"20일 {ch:+.1f}%", delta_color="off")
    pr = _pct_rank(ratio)
    c3.metric("빚투 비율", f"{ratio.iloc[-1]:.1f}%", f"지난 3년 중 상위 {100 - pr:.0f}%" if pr == pr else None, delta_color="off")
    st.caption(f"기준일 {last:%Y-%m-%d} (집계가 늦게 나와 오늘보다 1~2영업일 앞이에요)")

    # 한 줄 판단
    cr20 = d["신용잔고"].iloc[-1] / d["신용잔고"].iloc[-21] - 1 if len(d) > 21 else 0
    dp20 = d["고객예탁금"].iloc[-1] / d["고객예탁금"].iloc[-21] - 1 if len(d) > 21 else 0
    msgs = []
    if pr >= 85 and cr20 > 0:
        msgs.append("🔴 빚투가 지난 3년 중 높은 쪽인데 아직 늘고 있어요 — 하락이 나오면 반대매매로 낙폭이 커질 수 있어요.")
    elif pr >= 85:
        msgs.append("🟠 빚투 비율은 높지만 신용잔고가 줄고 있어요 — 과열이 식는 중이에요.")
    elif pr <= 20:
        msgs.append("🟢 빚투 비율이 지난 3년 중 낮은 쪽이에요 — 개인 레버리지 부담은 크지 않아요.")
    if cr20 < -0.07:
        msgs.append(f"🔵 신용잔고가 20일 새 {cr20 * 100:.1f}% 줄었어요 — 반대매매·청산이 나온 흔적일 수 있어요. 바닥 근처에서 자주 보이는 모습이에요.")
    if dp20 > 0.05:
        msgs.append(f"🟢 고객예탁금이 20일 새 {dp20 * 100:+.1f}% 늘었어요 — 주식 살 대기 자금이 들어오는 중이에요.")
    elif dp20 < -0.05:
        msgs.append(f"🟠 고객예탁금이 20일 새 {dp20 * 100:+.1f}% 줄었어요 — 대기 자금이 빠지거나 주식으로 옮겨 갔어요.")
    for m in msgs or ["⚪ 예탁금·신용잔고 모두 평소 범위에서 움직이고 있어요."]:
        st.markdown(m)

    n = cm.span_picker("dep_span", "1년")
    v = jo.tail(n)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=v.index, y=v["고객예탁금"], name="고객예탁금", line=dict(color=cm.BLUE, width=2)))
    fig.add_trace(go.Scatter(x=v.index, y=v["신용잔고"], name="신용잔고 (오른쪽)", yaxis="y2", line=dict(color=cm.ORANGE, width=2)))
    try:
        ix = cm.kr_index("코스피")[0]["종가"]
        ix = ix[ix.index >= v.index[0]]
        if len(ix):
            fig.add_trace(go.Scatter(x=ix.index, y=ix / ix.iloc[0] * v["고객예탁금"].iloc[0], name="코스피 (예탁금 눈금에 맞춤)",
                                     line=dict(color=cm.MUTED, width=1, dash="dot")))
    except Exception:
        pass
    fig.update_layout(yaxis=dict(title="조 원"), yaxis2=dict(title="조 원", overlaying="y", side="right", showgrid=False),
                      legend=dict(orientation="h", y=1.12))
    st.subheader("고객예탁금과 신용잔고")
    cm.show(fig, 360)

    r = ratio.tail(max(n, 252))
    w = ratio.dropna().tail(756)
    fig2 = go.Figure()
    fig2.add_hrect(y0=w.quantile(0.85), y1=max(w.max(), r.max()) * 1.02, fillcolor=cm.UP, opacity=0.08, line_width=0)
    fig2.add_hrect(y0=min(w.min(), r.min()) * 0.98, y1=w.quantile(0.2), fillcolor=cm.DOWN, opacity=0.08, line_width=0)
    fig2.add_trace(go.Scatter(x=r.index, y=r, name="빚투 비율", line=dict(color=cm.ORANGE, width=2)))
    fig2.update_layout(yaxis_title="신용잔고 ÷ 예탁금 (%)", showlegend=False)
    st.subheader("빚투 비율 (빨간 띠: 지난 3년 상위 15% · 파란 띠: 하위 20%)")
    cm.show(fig2, 300)

    # 종합 확률에서 이 신호들이 얼마나 맞았는지
    try:
        import json
        ens = json.loads((dt_dir() / "ensemble.json").read_text(encoding="utf-8"))
        rows = []
        for h in (5, 20):
            tg = ens["targets"].get(f"^KS11|{h}", {})
            for nm in ("신용 잔고", "예탁금", "빚투 비율"):
                stt = tg.get("stats", {}).get("최근 5년", {}).get(nm, {})
                if stt.get("hit") is not None:
                    rows.append({"신호": nm, "기간": f"{h}일", "지금 상승 확률": (tg["experts"].get(nm) or float("nan")) * 100,
                                 "5년 적중률": stt["hit"], "지금 비중": tg["weights"].get(nm, 0) * 100})
        if rows:
            st.subheader("종합 확률에 들어간 몫")
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                         column_config={"지금 상승 확률": st.column_config.NumberColumn(format="%.0f%%"),
                                        "5년 적중률": st.column_config.NumberColumn(format="%.1f%%"),
                                        "지금 비중": st.column_config.NumberColumn(format="%.0f%%")})
            st.caption("'오르면 좋은 신호인지 나쁜 신호인지'는 그 시점까지 결과가 확정된 과거만으로 배워요. 적중률이 낮으면 비중이 저절로 줄어요.")
    except Exception:
        pass
    cm.source(note + " · 금융투자협회 집계")


def dt_dir():
    import data as dt
    return dt.DATA_DIR
