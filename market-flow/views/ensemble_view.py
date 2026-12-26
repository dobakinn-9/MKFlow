"""종합 확률 화면: 흐름 신호·AI·Claude를 최근 성적대로 섞은 상승 확률과 그 검증 성적."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt


@st.cache_data(ttl=1800)
def load() -> dict:
    f = dt.DATA_DIR / "ensemble.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _label(p: float) -> str:
    return ("상승 우세" if p >= 0.58 else "약한 상승" if p > 0.52 else "하락 우세" if p <= 0.42 else "약한 하락" if p < 0.48 else "반반")


PER = "최근 5년"


def skill_of(v: dict) -> dict:
    return (v.get("skill") or {}).get(PER) or {}


def has_skill(v: dict) -> bool | None:
    k = skill_of(v).get("verdict")
    return None if k is None else k == "예측력 있음"


def _name(v: dict) -> str:
    """기준선을 못 넘은 예측에는 '상승/하락 우세' 같은 말을 붙이지 않아요."""
    return "예측력 없음" if has_skill(v) is False else _label(v["prob"])


def mini():
    """첫 화면용 한 줄."""
    d = load().get("targets", {})
    if not d:
        return
    txt = " · ".join(f"{v['name']} {v['horizon']}일 **{v['prob'] * 100:.0f}%**" + (" (예측력 없음)" if has_skill(v) is False else "")
                     for v in d.values())
    st.markdown(f"🧮 **종합 상승 확률**: {txt}")
    if any(has_skill(v) is False for v in d.values()):
        st.caption("'예측력 없음'은 과거 5년 검증에서 '평소 상승 비율대로 찍기'보다 낫다는 증거가 없다는 뜻이에요. 방향 예측으로 쓰지 마세요.")


def page():
    st.title("종합 확률")
    cm.explain("""
- 흐름 점수·추세·모멘텀·되돌림·계절성·위험선호·외국인 수급·신용 스프레드·변동성 구조·이익 전망·이익 수정·신용잔고·예탁금·빚투 비율·뉴스·AI 모델·Claude 전망을 각각 **'전문가'**로 두고, **최근 120거래일 동안 실제로 잘 맞힌 전문가에게 자동으로 비중을 몰아줘요**(온라인 전문가 가중 방식).
- 그래서 하락이 이어지는 장에서는 '흐름 지속' 쪽이, 반등이 잦은 장에서는 '되돌림' 쪽이 저절로 커져요. 어느 한 방법만 고집하지 않아요.
- 그날 이후 정보는 전혀 쓰지 않고 과거 5년 내내 똑같이 계산해 **정직하게 검증**한 성적을 함께 보여줘요. 몰아주는 세기도 '5년 전~1년 전' 구간으로만 골라서, 최근 1년은 순수 검증용이에요.
- **기준선**: '그때까지의 상승 비율대로만 찍기'예요. 어떤 신호든 이보다 나아야 의미가 있어요.
- **예측력 없음**: 종합이 기준선보다 낫다고 말할 증거가 5년 검증에서 나오지 않았다는 표시예요. 이때는 확률을 방향 예측으로 보지 마세요.
- **비중 상한**: 한 전문가가 아무리 잘 맞혀도 비중은 **최대 25%**예요. 하나에 81%씩 몰리면 그 하나가 틀릴 때 종합도 크게 틀렸어요(2026-12 검증).
- **휴장·배당락**: 'n거래일 뒤'는 휴장일을 뺀 실제 거래일로 세요. 그 사이 연말 배당락일이 끼면 화면에 알려 줘요.
- **확신 구간**: 확률이 58% 이상이거나 42% 이하일 때만 따로 맞힌 비율이에요. 애매한 날을 빼면 적중률이 올라가는지 볼 수 있어요.
""")
    d = load()
    tg = d.get("targets", {})
    if not tg:
        st.info("종합 확률 파일이 아직 없어요. GitHub 자동 작업(매일 AI 예측 기록·채점)이 한 번 돌면 생겨요.")
        return
    st.caption(f"계산 {d.get('updated_utc', '')[:16].replace('T', ' ')} (UTC)")
    cols = st.columns(len(tg))
    for col, (k, v) in zip(cols, tg.items()):
        col.metric(f"{v['name']} {v['horizon']}거래일 뒤", f"{v['prob'] * 100:.0f}% · {_name(v)}",
                   help=f"기준일 {v['asof']}")
    key = st.radio("자세히 볼 예측", list(tg), horizontal=True, key="ens_key",
                   format_func=lambda k: f"{tg[k]['name']} {tg[k]['horizon']}일")
    v = tg[key]
    cal = v.get("calendar") or {}
    if cal.get("due"):
        st.caption(f"📅 {v['horizon']}거래일 뒤 = {cal['due']} (달력으로 {cal.get('calendar_days', '?')}일)"
                   + (" · " + " · ".join(cal["notes"]) if cal.get("notes") else ""))

    st.subheader("기준선과 비교 — 믿어도 되나?")
    rows = []
    for pn, k in (v.get("skill") or {}).items():
        if k.get("hit") is None:
            continue
        rows.append({"기간": pn, "종합 적중률(%)": k["hit"], "기준선 적중률(%)": k["base_hit"],
                     "겹치지 않는 예측 수": k["indep"], "판정": k["verdict"]})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.1f") for c in ("종합 적중률(%)", "기준선 적중률(%)")})
        st.caption("겹치지 않는 예측이 50번이 안 되면 숫자가 좋아 보여도 '표본 부족'으로 둬요.")
        k = skill_of(v)
        if k.get("gain") is not None:
            msg = (f"최근 5년: 기준선 대비 확률 오차 개선 {k['gain'] * 1000:+.1f} (90% 범위 {k['lo'] * 1000:+.1f} ~ {k['hi'] * 1000:+.1f}, "
                   "0보다 확실히 커야 예측력이 있다고 봐요. 단위: 브라이어 × 1000)")
            (st.success if has_skill(v) else st.warning)(f"**{k['verdict']}** — {msg}")
    se = [(c, k) for c, k in (v.get("skill_experts") or {}).items() if k.get("hit") is not None]
    if se:
        with st.expander("신호 하나하나도 기준선과 비교하기 (최근 5년)"):
            st.dataframe(pd.DataFrame([{"신호": c, "적중률(%)": k["hit"], "같은 기간 기준선(%)": k["base_hit"], "예측 수": k["n"],
                                        "판정": k["verdict"]} for c, k in sorted(se, key=lambda x: -x[1]["gain"])]),
                         hide_index=True, use_container_width=True,
                         column_config={c: st.column_config.NumberColumn(format="%.1f") for c in ("적중률(%)", "같은 기간 기준선(%)")})
            st.caption("자료가 시작된 때가 신호마다 달라서, 꼭 '같은 기간 기준선'과 비교하세요. 신호가 많으면 한두 개는 우연히 '예측력 있음'이 나올 수 있어요. "
                       "기준선보다 못한 신호를 빼 보는 시험도 했지만 종합이 더 나빠져서 빼지 않았어요(약한 의견도 섞이면 크게 틀리는 날을 줄여 줘요).")

    st.subheader("지금 누구 말을 얼마나 듣고 있나")
    ex = pd.DataFrame({"전문가": list(v["weights"]), "비중(%)": [w * 100 for w in v["weights"].values()],
                       "이 전문가의 상승 확률(%)": [None if v["experts"].get(c) is None else v["experts"][c] * 100 for c in v["weights"]]})
    ex = ex.sort_values("비중(%)", ascending=False)
    st.dataframe(ex, hide_index=True, use_container_width=True,
                 column_config={"비중(%)": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                                "이 전문가의 상승 확률(%)": st.column_config.NumberColumn(format="%.0f")})
    wm = v.get("weights_monthly", {})
    if wm.get("index"):
        fig = go.Figure()
        for c in [c for c in wm if c != "index"]:
            fig.add_trace(go.Scatter(x=wm["index"], y=[x * 100 for x in wm[c]], name=c, stackgroup="one", mode="none"))
        fig.update_yaxes(title="비중 %", range=[0, 100])
        st.markdown("**최근 5년 비중 변화** — 시장 국면에 따라 어느 방법이 잘 맞았는지가 보여요")
        cm.show(fig, 320)

    st.subheader("성적표 (과거 5년, 미래 엿보기 없이 계산)")
    per = st.radio("기간", list(v["stats"]), horizontal=True, key="ens_per")
    rows = []
    for nm, s in v["stats"][per].items():
        if s.get("n", 0) < 10:
            continue
        rows.append({"방법": ("⭐ " if nm == "종합" else "") + nm, "예측 수": s["n"], "적중률(%)": s["hit"],
                     "확신 구간 적중률(%)": s.get("conf_hit"), "확신 구간 비율(%)": s.get("conf_share"),
                     "브라이어(낮을수록 좋음)": s["brier"]})
    tb = pd.DataFrame(rows).sort_values("적중률(%)", ascending=False)
    up = v["stats"][per]["종합"].get("up")
    st.dataframe(tb, hide_index=True, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format="%.1f") for c in ("적중률(%)", "확신 구간 적중률(%)", "확신 구간 비율(%)")}
                 | {"브라이어(낮을수록 좋음)": st.column_config.NumberColumn(format="%.3f")})
    if up is not None:
        st.caption(f"이 기간 실제로 오른 비율 {up:.0f}% — '늘 오른다/늘 내린다'고만 찍어도 {max(up, 100 - up):.0f}% 맞아요. "
                   "브라이어 0.25는 동전 던지기 수준이에요.")
    if v.get("yearly"):
        st.markdown("**연도별 적중률** — 추세(흐름 지속)와 되돌림이 해마다 번갈아 이기는 게 보여요")
        yt = pd.DataFrame(v["yearly"]).T.reset_index().rename(columns={"index": "연도"})
        st.dataframe(yt, hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.1f") for c in yt.columns if c != "연도"})
    f = dt.DATA_DIR / "ensemble_pred.csv"
    if f.exists():
        lg = pd.read_csv(f)
        lg = lg[(lg["target"] == key.split("|")[0]) & (lg["horizon"] == int(key.split("|")[1]))].tail(15)
        if len(lg):
            with st.expander("최근 종합 확률 기록"):
                st.dataframe(lg[["asof", "prob", "top_expert", "top_weight"]].rename(
                    columns={"asof": "날짜", "prob": "상승 확률", "top_expert": "가장 비중 큰 방법", "top_weight": "그 비중"}),
                    hide_index=True, use_container_width=True)
    st.caption("참고용 확률이며 투자 권유가 아니에요. 한 방법이 몇 달 잘 맞다가도 국면이 바뀌면 틀리기 시작하고, 그때 비중이 옮겨가기까지 시간이 걸려요.")
