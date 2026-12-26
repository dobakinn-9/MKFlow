"""변동성 예측 화면: 앞으로 크게 흔들릴 확률과 예상 등락 폭."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt


@st.cache_data(ttl=1800)
def load() -> dict:
    try:
        return json.loads((dt.DATA_DIR / "vol.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def level(p: float) -> str:
    return "🔴 지난 1년보다 크게 흔들릴 듯" if p >= 0.5 else "🟠 조금 주의" if p >= 0.3 else "🟢 지난 1년보다는 덜 흔들릴 듯"


def past_rate(v: dict) -> dict | None:
    """모델이 지금과 비슷하게 말했던 날들에 실제로 크게 흔들린 비율."""
    p = v["prob"]
    lb = "30% 미만" if p < .3 else "30~50%" if p < .5 else "50~70%" if p < .7 else "70% 이상"
    return next((c for c in v["stats"]["최근 5년"].get("calib", []) if c["label"] == lb), None)


def _ok() -> dict:
    """합격(기준선을 넘은) 예측만."""
    return {k: v for k, v in load().get("targets", {}).items() if v.get("passed") and v.get("prob") is not None}


def mini():
    d = {k: v for k, v in _ok().items() if v["horizon"] == 5}
    if d:
        st.markdown("🌊 **5거래일 흔들림 예측**: " + " · ".join(
            f"{v['name']} {level(v['prob'])} (확률 {v['prob'] * 100:.0f}%, 예상 폭 {v['lo']:+.1f}~{v['hi']:+.1f}%)" for v in d.values()))


def page():
    st.title("변동성 예측")
    cm.explain("""
- **방향이 아니라 '얼마나 크게 흔들릴지'**를 예측해요. 크게 흔들리면 오를 수도, 내릴 수도 있어요.
- **크게 흔들림** = 앞으로 5·20거래일의 변동성이 지난 1년 중 상위 1/3 수준보다 큰 것이에요.
- 신호등은 **그 시장의 지난 1년과 비교한 것**이에요. 지난 1년이 아주 크게 흔들렸다면 🟢이어도 실제 움직임은 클 수 있으니, **예상 폭을 꼭 같이** 보세요.
- **예상 폭**은 10번 중 8번쯤 그 안에서 끝나도록 만든 범위예요. 실제로는 10번 중 7.5~8번이었어요.
- 최근 변동성과 VIX만 써요. 그날까지 알 수 있던 자료로만 과거 5년을 다시 계산해 검증했고, 기준선을 넘은 예측만 보여줘요.
- FOMC나 전쟁 같은 **갑작스러운 사건은 미리 알 수 없어요.** 🟢이어도 큰 일정은 따로 확인하세요.
""")
    d = _ok()
    if not d:
        st.info("변동성 예측 파일이 아직 없거나, 지금은 기준선을 넘은 예측이 없어요.")
        return
    for v in d.values():
        st.markdown(f"#### {v['name']} · 앞으로 {v['horizon']}거래일 — {level(v['prob'])}")
        a, b = st.columns(2)
        a.metric("크게 흔들릴 확률", f"{v['prob'] * 100:.0f}%", f"평소 {v['base'] * 100:.0f}%", delta_color="off")
        b.metric("예상 등락 폭 (10번 중 8번)", f"{v['lo']:+.1f}% ~ {v['hi']:+.1f}%")
        c = past_rate(v)
        due = (v.get("calendar") or {}).get("due", "")
        st.caption(f"기준일 {v['asof']} → {due}" + (f" · 지난 5년에 이렇게 말한 날({c['label']}) 실제로 크게 흔들린 비율 **{c['was']:.0f}%** ({c['n']}일)" if c else ""))

    st.subheader("성적표 (최근 5년)")
    rows = []
    for v in d.values():
        s = v["stats"]["최근 5년"]
        rows.append({"예측": f"{v['name']} {v['horizon']}일", "적중률(%)": s["vs_base"]["hit"], "평소 비율로 찍기(%)": s["vs_base"]["base_hit"],
                     "직전 흐름대로 찍기(%)": s["vs_persist"].get("base_hit"), "평소보다": s["vs_base"]["verdict"], "직전 흐름보다": s["vs_persist"]["verdict"]})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format="%.1f") for c in rows[0] if "%" in c})
    st.caption("'직전 흐름대로 찍기'는 최근에 크게 흔들렸으면 앞으로도 그럴 거라고 보는 단순한 방법이에요. 코스피는 이 방법보다 확실히 낫다는 증거는 아직 없어요. "
               "그리고 코스피는 확률을 실제보다 낮게 말하는 버릇이 있으니, 위의 '실제로 크게 흔들린 비율'을 같이 보세요.")
    k = st.radio("자세히 볼 예측", list(d), horizontal=True, key="vol_key", format_func=lambda x: f"{d[x]['name']} {d[x]['horizon']}일")
    v = d[k]
    h = pd.DataFrame(v["hist"])
    fig = go.Figure(go.Scatter(x=h["date"], y=h["p"], name="확률", line=dict(color=cm.ORANGE, width=2)))
    hit = h[h["y"] == 1]
    fig.add_trace(go.Scatter(x=hit["date"], y=hit["p"], mode="markers", name="실제로 크게 흔들림", marker=dict(color=cm.BAD, size=5)))
    fig.update_yaxes(title="%", range=[0, 100])
    st.markdown("**최근 2년 확률과 실제**")
    cm.show(fig, 320)
    cl = v["stats"]["최근 5년"].get("calib", [])
    if cl:
        st.markdown("**말한 확률과 실제 비율** — 두 숫자가 비슷할수록 믿을 만해요")
        st.dataframe(pd.DataFrame(cl).rename(columns={"label": "말한 확률", "n": "날 수", "said": "평균으로 말한 값(%)", "was": "실제 비율(%)"}),
                     hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.0f") for c in ("평균으로 말한 값(%)", "실제 비율(%)")})
    st.caption("참고용이며 투자 권유가 아니에요.")
