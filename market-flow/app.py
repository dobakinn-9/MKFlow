"""한·미 시장 흐름 분석 웹 앱 (Streamlit).

실행:  streamlit run app.py

왼쪽 메뉴는 6개 분류와 그 아래 세부 메뉴로 나뉘어 있어요.
  종합 / AI 예측 / AI 분석 도구 / 시장 보고서 / 돈의 가격 / 시장의 체력 / 수급 / 심리·가격 수준 / 일정
"""
from __future__ import annotations

import sys

import streamlit as st

# Streamlit Cloud는 코드를 새로 올려도 예전에 불러온 모듈을 기억해 둘 때가 있어요.
# 그러면 새로 추가한 설정을 못 찾아 ImportError가 나요. 매번 우리 파일을 새로 읽도록 지워 둬요.
_LOCAL = {"config", "data", "analysis", "common", "ml", "macro_ml", "flow_signals", "ai_extra", "tracker", "style", "views"}
for _m in [m for m in list(sys.modules) if m.split(".")[0] in _LOCAL]:
    del sys.modules[_m]

from config import FORWARD_DAYS, SCORE_TARGETS  # noqa: E402
from views import ai, ai2, calendar, kr_trade, ensemble_view, vol_view, eventchart, flowmap, fundamentals, leaders, projection, macroflow, riskgauge, weekly, flows, macro, money, overview, reports, sentiment, strength

st.set_page_config(page_title="한·미 시장 흐름", page_icon="📈", layout="wide", initial_sidebar_state="auto")

import style  # noqa: E402

style.inject()
style.plotly_template()

# ── 메뉴: 5개 분류 · 비슷한 화면은 한 메뉴 안에서 위쪽 버튼으로 바꿔 봐요 ──────────
def group(title: str, items: list[tuple[str, callable]], key: str):
    """여러 화면을 한 메뉴로 묶어요. 고른 화면 하나만 실행해서 빨라요."""
    def _page():
        st.title(title)
        labels = [lbl for lbl, _ in items]
        if len(labels) > 1:
            try:
                pick = st.segmented_control("보기", labels, default=labels[0], key=f"grp_{key}", label_visibility="collapsed")
            except Exception:
                pick = st.radio("보기", labels, horizontal=True, key=f"grp_{key}", label_visibility="collapsed")
            pick = pick or labels[0]
        else:
            pick = labels[0]
        fn = dict(items)[pick]
        orig = st.title
        st.title = st.subheader  # 안쪽 화면 제목은 작게
        try:
            fn()
        finally:
            st.title = orig
    _page.__name__ = f"group_{key}"
    return _page


P = st.Page
G = lambda title, icon, key, items, **kw: P(group(title, items, key), title=title, icon=icon, url_path=key, **kw)  # noqa: E731
pages = {
    "한눈에": [
        P(overview.today, title="오늘의 시장", icon="🏠", url_path="today", default=True),
        G("흐름 지도", "🔗", "flow", [("흐름 연결", flowmap.flow_map), ("위험선호 게이지", riskgauge.page),
                                   ("업종 순환", flowmap.rotation_map), ("경기 국면", macroflow.cycle_clock)]),
        G("전망", "🔮", "outlook", [("Claude 전망", ai.outlook), ("흐름 점수", overview.score)]),
    ],
    "종목": [
        P(leaders.page, title="대장주 신호", icon="👑", url_path="leaders"),
        P(fundamentals.page, title="재무·가치평가", icon="🧾", url_path="fundamentals"),
        P(projection.page, title="미리 보는 차트", icon="🔭", url_path="projection"),
    ],
    "AI 예측": [
        G("지수 예측", "🤖", "ai", [("변동성 예측", vol_view.page), ("종합 확률", ensemble_view.page), ("AI 모델", ai.model), ("급락 위험", ai2.crash), ("분야별 순위", ai2.sectors_ai),
                                  ("성장 기록", ai.growth)]),
        G("금리·환율·물가", "📉", "macro", [("채권 금리", macro.bonds), ("환율", ai2.fx), ("미국 물가", macro.inflation),
                                        ("경기침체 확률", ai2.recession)]),
        G("분석 도구", "🎛️", "tools", [("닮은 과거", ai2.analogs), ("시나리오 계산기", ai2.simulator),
                                     ("이벤트 영향", ai2.events_impact)]),
    ],
    "시장 데이터": [
        G("돈의 가격", "🏦", "money", [("금리", money.rates), ("환율·달러", money.fx), ("유가·금", money.commodities),
                                    ("달러 유동성", macroflow.liquidity)]),
        G("시장의 체력", "📊", "strength", [("추세", strength.trend), ("시장의 폭", strength.breadth),
                                        ("거래대금", strength.turnover), ("변동성", strength.volatility),
                                        ("업종 등락", strength.sectors), ("수출·반도체", kr_trade.exports)]),
        G("수급", "👥", "flows", [("투자자별", flows.investors), ("타이밍 신호", flows.timing), ("분야별", flows.sectors), ("선물", kr_trade.futures), ("개인 자금", flows.personal)]),
        G("심리·가격 수준", "🌡️", "mood", [("공포·탐욕", sentiment.fear_greed), ("과열·과매도", sentiment.overheat),
                                       ("지수 밸류에이션", sentiment.valuation), ("시장 간 연결", sentiment.links)]),
    ],
    "보고서·일정": [
        G("리포트", "📰", "reports", [("주간 리포트", weekly.page), ("세계 동향", reports.world),
                                   ("미국 경제 보고서", money.us_reports), ("숨은 지표", reports.hidden),
                                   ("뉴스 분위기", ai2.news)]),
        G("일정·사건", "📅", "calendar", [("이벤트 캘린더", calendar.events), ("사건 표시 차트", eventchart.page)]),
        P(calendar.status, title="데이터 현황", icon="✅", url_path="data-status"),
    ],
}
nav = st.navigation(pages, position="hidden")

# ── 왼쪽 메뉴: 분류마다 화살표(▸)로 펼치고 접기 ──────────
CAT_ICON = {"한눈에": "🏠", "종목": "👑", "AI 예측": "🤖", "시장 데이터": "📊", "보고서·일정": "📰"}
with st.sidebar:
    st.markdown("### 📈 한·미 시장 흐름")
    for cat, plist in pages.items():
        here = any(p.url_path == nav.url_path for p in plist)
        with st.expander(f"{CAT_ICON.get(cat, '')} {cat}", expanded=here or cat == "한눈에"):
            for p in plist:
                st.page_link(p, label=p.title, icon=p.icon)

# ── 공통 설정 (모든 페이지 사이드바 아래쪽) ──────────────
with st.sidebar:
    st.divider()
    st.subheader("설정")
    st.selectbox("분석 기준 시장", list(SCORE_TARGETS), format_func=lambda t: SCORE_TARGETS[t], key="target",
                 help="흐름 점수·추세·RSI·상관관계 화면에서 기준이 되는 지수예요.")
    st.slider("전망 기간 (거래일)", 5, 60, FORWARD_DAYS, step=5, key="fwd",
              help="과거 비슷한 국면 이후 며칠 뒤 수익률을 볼지 정해요. 20거래일 ≈ 1개월.")
    st.selectbox("불러올 기간", ["3y", "6y", "10y"], index=1, key="period",
                 format_func=lambda x: {"3y": "3년", "6y": "6년", "10y": "10년"}[x],
                 help="길수록 '과거 비슷한 국면' 표본이 많아져요.")
    if st.button("데이터 새로고침", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption("참고용 분석 도구이며 투자 권유가 아닙니다.")

nav.run()
