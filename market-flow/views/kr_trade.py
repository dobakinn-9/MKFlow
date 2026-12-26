"""코스피200 선물 외국인 · 한국 수출 · D램 가격."""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt


@st.cache_data(ttl=1800)
def _csv(name: str) -> pd.DataFrame | None:
    f = dt.DATA_DIR / "kr" / f"{name}.csv"
    if not f.exists():
        return None
    return pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()


def _expert_rows(names: list[str]) -> pd.DataFrame:
    try:
        ens = json.loads((dt.DATA_DIR / "ensemble.json").read_text(encoding="utf-8"))
    except Exception:
        return pd.DataFrame()
    rows = []
    for h in (5, 20):
        tg = ens["targets"].get(f"^KS11|{h}", {})
        for nm in names:
            if nm not in tg.get("experts", {}):
                continue
            stt = tg.get("stats", {}).get("최근 5년", {}).get(nm, {})
            p = tg["experts"].get(nm)
            rows.append({"신호": nm, "기간": f"{h}일", "지금 상승 확률": None if p is None else p * 100,
                         "5년 적중률": stt.get("hit"),
                         "같은 기간 기준선": (tg.get("skill_experts", {}).get(nm) or {}).get("base_hit"), "채점 수": stt.get("n"), "지금 비중": tg["weights"].get(nm, 0) * 100})
    return pd.DataFrame(rows)


def _show_experts(names: list[str]):
    tb = _expert_rows(names)
    if tb.empty:
        return
    st.subheader("종합 확률에 들어간 몫")
    st.dataframe(tb, hide_index=True, use_container_width=True,
                 column_config={"지금 상승 확률": st.column_config.NumberColumn(format="%.0f%%"),
                                "5년 적중률": st.column_config.NumberColumn(format="%.1f%%"),
                                "같은 기간 기준선": st.column_config.NumberColumn(format="%.1f%%"),
                                "지금 비중": st.column_config.NumberColumn(format="%.0f%%")})
    st.caption("'기준선'은 그냥 과거 상승 비율대로 찍은 성적이에요. 이보다 높지 않으면 예측에 도움이 된다고 볼 수 없어요. 방향(오르면 좋은 신호인지)은 그 시점까지 결과가 나온 과거만으로 배우고, 성적이 나쁘면 비중이 저절로 줄어요. "
               "한 신호의 비중은 최대 25%예요.")


def futures():
    st.title("선물: 외국인 코스피200 선물")
    cm.explain("""
- 외국인은 현물(주식)보다 **선물로 먼저 방향을 잡는** 경우가 많아요. 선물을 크게 사면 현물 매수·지수 상승이, 크게 팔면 하락 대비(헤지)가 뒤따르곤 해요.
- 막대는 하루 순매수, 선은 **20거래일 누적**이에요. 누적이 0선을 위로 뚫거나 아래로 깨는 때가 흐름이 바뀌는 신호예요.
- 단위는 네이버 증권 표기(계약 기준) 그대로예요. 크기보다 **방향과 누적 추세**를 보세요.
""")
    d = _csv("flows_FUT")
    if d is None or d.empty:
        st.info("아직 선물 자료가 없어요. GitHub '한국 시장 데이터 받기'가 한 번 돌면 채워져요.")
        return
    fo = d["외국인"]
    c1, c2, c3 = st.columns(3)
    c1.metric("외국인 (최근일)", f"{fo.iloc[-1]:+,.0f}")
    c2.metric("5일 누적", f"{fo.tail(5).sum():+,.0f}")
    s20 = fo.rolling(20).sum()
    pr = float((s20.dropna().tail(750) <= s20.iloc[-1]).mean() * 100) if s20.notna().sum() > 60 else float("nan")
    c3.metric("20일 누적", f"{s20.iloc[-1]:+,.0f}", f"지난 3년 중 상위 {100 - pr:.0f}%" if pr == pr else None, delta_color="off")
    st.caption(f"기준일 {d.index[-1]:%Y-%m-%d}")
    n = cm.span_picker("fut_span", "6개월")
    v = d.tail(n)
    fig = go.Figure()
    fig.add_trace(go.Bar(x=v.index, y=v["외국인"], name="외국인 하루",
                         marker_color=[cm.UP if x > 0 else cm.DOWN for x in v["외국인"]]))
    fig.add_trace(go.Scatter(x=v.index, y=s20.reindex(v.index), name="20일 누적 (오른쪽)", yaxis="y2",
                             line=dict(color=cm.ORANGE, width=2)))
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False), legend=dict(orientation="h", y=1.12))
    cm.show(fig, 340)
    tb = v[["개인", "외국인", "기관"]].tail(10).iloc[::-1]
    tb.index = tb.index.strftime("%m-%d")
    st.dataframe(tb.style.format("{:+,.0f}"), use_container_width=True)
    _show_experts(["외국인 선물"])
    cm.source("네이버 증권 (코스피200 선물 투자자별 매매동향)")


def exports():
    st.title("수출·반도체")
    cm.explain("""
- 한국 수출은 코스피 이익을 **가장 먼저** 보여주는 지표예요. 매달 1일 산업통상부가 전달 실적을 발표해요.
- **일평균 수출 증감률**(조업일수 차이를 뺀 값)이 최근 3개월 평균보다 좋아지는지가 핵심이에요. 수준보다 **방향 변화**가 주가에 먼저 반영되곤 해요.
- **D램 현물가**는 반도체 경기를 날마다 보여줘요. 계약가보다 먼저 움직여서 메모리 업황의 '선행 신호'로 많이 봐요.
""")
    ex = _csv("exports")
    if ex is not None and len(ex):
        ex = ex[ex["month"] >= "2017-01"].copy() if "daily_calc" in ex else ex
        if "daily_calc" in ex:
            ex["daily_yoy"] = ex["daily_yoy"].fillna(ex["daily_calc"])  # 발표치가 없으면 조업일수로 직접 계산한 값
        last = ex.iloc[-1]
        c1, c2, c3 = st.columns(3)
        c1.metric(f"{last['month']} 수출", f"{last.get('exports_bn', float('nan')) * 10:,.0f}억 달러",
                  f"전년 대비 {last.get('exports_yoy', float('nan')):+.1f}%", delta_color="off")
        c2.metric("일평균 수출", f"{last.get('daily_yoy', float('nan')):+.1f}%", "전년 같은 달 대비", delta_color="off")
        c3.metric("반도체 수출", f"{last.get('semi_yoy', float('nan')):+.1f}%" if pd.notna(last.get("semi_yoy")) else "—",
                  "전년 같은 달 대비", delta_color="off")
        st.caption(f"발표일 {ex.index[-1]:%Y-%m-%d} · 다음 발표는 보통 다음 달 1일 오전 9~11시")
        fig = go.Figure()
        x = ex["month"]
        fig.add_trace(go.Bar(x=x, y=ex["daily_yoy"], name="일평균 수출 증감률(%)",
                             marker_color=[cm.UP if (v or 0) > 0 else cm.DOWN for v in ex["daily_yoy"].fillna(0)]))
        if "semi_yoy" in ex and ex["semi_yoy"].notna().any():
            fig.add_trace(go.Scatter(x=x, y=ex["semi_yoy"], name="반도체 수출 증감률(%, 오른쪽)", yaxis="y2",
                                     mode="lines+markers", line=dict(color=cm.ORANGE, width=2)))
        fig.update_layout(yaxis=dict(title="%"), yaxis2=dict(overlaying="y", side="right", showgrid=False, title="%"),
                          legend=dict(orientation="h", y=1.12))
        st.subheader("월간 수출 증감률 (전년 같은 달 대비)")
        cm.show(fig, 340)
        tb = ex.reset_index()[["month", "exports_bn", "exports_yoy", "daily_yoy", "semi_yoy", "url"]].iloc[::-1]
        tb["exports_bn"] = tb["exports_bn"] * 10
        st.dataframe(tb.rename(columns={"month": "월", "exports_bn": "수출(억 달러)", "exports_yoy": "전년비(%)",
                                        "daily_yoy": "일평균(%)", "semi_yoy": "반도체(%)", "url": "원문"}),
                     hide_index=True, use_container_width=True,
                     column_config={"원문": st.column_config.LinkColumn(display_text="보도자료"),
                                    "수출(억 달러)": st.column_config.NumberColumn(format="%,.0f")})
    else:
        st.info("아직 수출 자료가 없어요. GitHub '한국 시장 데이터 받기'가 한 번 돌면 채워져요.")

    pre = _csv("exports_prelim")
    if pre is not None and len(pre):
        st.subheader("관세청 잠정치 (1~10일·1~20일) — 월간 발표보다 먼저 나와요")
        tb = pre.reset_index().iloc[::-1].head(12)
        st.dataframe(tb.rename(columns={"date": "발표일", "period": "기간", "exports_yoy": "수출(%)", "daily_yoy": "일평균(%)",
                                        "semi_yoy": "반도체(%)", "url": "원문"}),
                     hide_index=True, use_container_width=True,
                     column_config={"발표일": st.column_config.DateColumn(format="YYYY-MM-DD"),
                                    "원문": st.column_config.LinkColumn(display_text="기사")})
        st.caption("매일 아침 Claude가 관세청 발표(보도)를 확인해 적어요. 조업일수 차이가 커서 '일평균'을 더 믿으세요.")

    dr = _csv("dram")
    st.subheader("D램 현물가 (DRAMeXchange, 세션 평균)")
    if dr is not None and len(dr):
        cols = [c for c in dr.columns if dr[c].notna().any()]
        cs = st.columns(len(cols))
        for c, col in zip(cs, cols):
            s = dr[col].dropna()
            ch = (s.iloc[-1] / s.iloc[-21] - 1) * 100 if len(s) > 21 else None
            c.metric(col.replace("_", " "), f"${s.iloc[-1]:,.2f}", f"20일 {ch:+.1f}%" if ch is not None else "기록 쌓이는 중",
                     delta_color="off")
        if len(dr) > 3:
            fig = go.Figure()
            for col, colr in zip(cols, (cm.ORANGE, cm.BLUE, cm.MUTED)):
                fig.add_trace(go.Scatter(x=dr.index, y=dr[col] / dr[col].dropna().iloc[0] * 100, name=col.replace("_", " "),
                                         line=dict(color=colr, width=2)))
            fig.update_layout(yaxis_title="첫날 = 100", legend=dict(orientation="h", y=1.12))
            cm.show(fig, 280)
        st.caption(f"기준 {dr.index[-1]:%Y-%m-%d} · 2026-12-26부터 매일 쌓아요. 한 달쯤 쌓이면 20일 변화가 계산돼요.")
    else:
        st.info("D램 가격 기록이 아직 없어요.")
    _show_experts(["수출", "D램 가격"])
    cm.source("OECD 월간 무역 통계 · 산업통상부 '수출입 동향' 보도자료 · DRAMeXchange")
