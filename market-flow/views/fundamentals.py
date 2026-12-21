"""재무·가치평가: 대장주 재무제표와 '싼가·비싼가' 판단 (업종 비교·과거 비교·이익 성장·ROE 대비)."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as cm
import data as dt

CHEAP, FAIR, RICH = "🟢 저평가", "🟡 적정 범위", "🔴 고평가"
COE = {"KR": 9.0, "US": 8.0}  # 주주가 기대하는 수익률(자기자본비용) 가정, %


@st.cache_data(ttl=3600)
def load() -> dict:
    f = dt.DATA_DIR / "fundamentals.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _v(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def assess(code: str, d: dict) -> dict:
    """가치 판단: 점수 합계 +2 이상 저평가, −2 이하 고평가."""
    r = d[code]
    now = r.get("now", {})
    per, fper, pbr, roe = _v(now.get("per")), _v(now.get("fper")), _v(now.get("pbr")), _v(now.get("roe"))
    eps, feps = _v(now.get("eps")), _v(now.get("feps"))
    bps = _v(now.get("bps"))
    if r["market"] == "KR" and eps and bps and bps > 0:
        roe = eps / bps * 100  # PER과 같은 최근 12개월 기준 ROE
    if now.get("fx_mismatch"):  # 예: TSMC ADR(달러 주가, 대만달러 장부) → PBR·과거 밴드는 쓰지 않아요
        pbr, roe = None, roe
    peers = [v for k, v in d.items() if not k.startswith("_") and v.get("sector") == r["sector"]
             and v.get("market") == r["market"] and k != code]
    def med(key, pos=True):
        xs = [_v(p.get("now", {}).get(key)) for p in peers]
        xs = [x for x in xs if x is not None and (x > 0 or not pos)]
        return float(np.median(xs)) if xs else None
    s_per, s_pbr = med("per"), med("pbr")
    bands = [] if now.get("fx_mismatch") else r.get("bands", [])
    hist = [b for b in bands if b.get("per") and 0 < b["per"] < 300]
    h_per = float(np.median([b["per"] for b in hist])) if len(hist) >= 2 else None
    h_pbr_l = [b["pbr"] for b in bands if b.get("pbr")]
    h_pbr = float(np.median(h_pbr_l)) if len(h_pbr_l) >= 2 else None
    parts = []
    loss = per is None or per <= 0 or (eps is not None and eps <= 0)
    if loss:
        parts.append(("이익", 0, "최근 1년 적자(또는 이익 정보 없음)라 PER로 비교하기 어려워요"))
    else:
        if s_per:
            q = per / s_per
            parts.append(("업종 대비 PER", 1 if q < 0.8 else -1 if q > 1.25 else 0,
                          f"PER {per:.1f}배 · 같은 분야 대장주 중앙값 {s_per:.1f}배 ({(q - 1) * 100:+.0f}%)"))
        if h_per:
            q = per / h_per
            parts.append(("과거 대비 PER", 1 if q < 0.8 else -1 if q > 1.25 else 0,
                          f"최근 {len(hist)}년 PER 중앙값 {h_per:.1f}배보다 {(q - 1) * 100:+.0f}%"))
        if eps and feps:
            g = (feps / eps - 1) * 100
            if g <= 0:
                parts.append(("이익 성장", -1, f"앞으로 1년 EPS가 {g:+.0f}% 줄어들 것으로 예상돼요"))
            else:
                peg = (fper or per) / g if g > 0 else None
                parts.append(("이익 성장(PEG)", 1 if peg < 1 else -1 if peg > 2 else 0,
                              f"예상 EPS 증가율 {g:+.0f}% · PEG {peg:.2f} (1 미만이면 성장에 비해 싼 편)"))
    if pbr and roe:
        just = roe / COE[r["market"]]
        q = pbr / just if just > 0 else None
        if q is not None:
            parts.append(("ROE 대비 PBR", 1 if q < 0.7 else -1 if q > 1.5 else 0,
                          f"ROE {roe:.1f}%면 적정 PBR은 약 {just:.1f}배, 지금은 {pbr:.2f}배"))
    elif pbr and s_pbr:
        q = pbr / s_pbr
        parts.append(("업종 대비 PBR", 0.5 if q < 0.8 else -0.5 if q > 1.25 else 0,
                      f"PBR {pbr:.2f}배 · 같은 분야 중앙값 {s_pbr:.2f}배"))
    total = sum(p for _, p, _ in parts)
    verdict = CHEAP if total >= 2 else RICH if total <= -2 else FAIR
    if not parts:
        verdict = "⚪ 판단 보류"
    return {"verdict": verdict, "total": total, "parts": parts, "per": per, "fper": fper, "pbr": pbr, "roe": roe,
            "s_per": s_per, "s_pbr": s_pbr, "h_per": h_per, "h_pbr": h_pbr,
            "growth": (feps / eps - 1) * 100 if (eps and feps and eps > 0) else None,
            "div": _v(now.get("div_yield"))}


@st.cache_data(ttl=3600)
def all_assessments() -> pd.DataFrame:
    d = load()
    rows = []
    for code, r in d.items():
        if code.startswith("_"):
            continue
        a = assess(code, d)
        rows.append({"code": code, "name": r["name"], "market": r["market"], "sector": r["sector"], **{k: v for k, v in a.items() if k != "parts"}})
    return pd.DataFrame(rows)


def _overview(df: pd.DataFrame, market: str):
    g = df[df["market"] == market].sort_values(["total"], ascending=False)
    cnt = g["verdict"].value_counts()
    c1, c2, c3 = st.columns(3)
    c1.metric(CHEAP, f"{cnt.get(CHEAP, 0)}종목")
    c2.metric(FAIR, f"{cnt.get(FAIR, 0)}종목")
    c3.metric(RICH, f"{cnt.get(RICH, 0)}종목")
    show = pd.DataFrame({"종목": g["name"], "분야": g["sector"], "판단": g["verdict"], "점수": g["total"],
                         "PER": g["per"], "분야 PER": g["s_per"], "예상 PER": g["fper"], "PBR": g["pbr"], "ROE(%)": g["roe"],
                         "이익 증가 예상(%)": g["growth"], "배당(%)": g["div"]})
    st.dataframe(show, hide_index=True, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format="%.1f") for c in ("PER", "분야 PER", "예상 PER", "ROE(%)", "이익 증가 예상(%)")}
                 | {"PBR": st.column_config.NumberColumn(format="%.2f"), "배당(%)": st.column_config.NumberColumn(format="%.2f"),
                    "점수": st.column_config.NumberColumn(format="%+.1f")})


def _detail(code: str, d: dict):
    r = d[code]
    a = assess(code, d)
    unit = r.get("unit", "")
    with st.container(border=True):
        st.markdown(f"### {r['name']} — {a['verdict']} (점수 {a['total']:+.1f})")
        st.markdown("\n".join(f"- **{nm}** {'+' if p > 0 else ''}{p:g}점: {why}" for nm, p, why in a["parts"]) or "- 판단할 자료가 부족해요")
        st.caption("합계 +2 이상 저평가, −2 이하 고평가, 그 사이는 적정 범위예요. "
                   f"적정 PBR은 'ROE ÷ 주주 기대수익률({COE[r['market']]:.0f}%)'로 어림했어요.")
    c = st.columns(5)
    now = r.get("now", {})
    for col, (lbl, k, f) in zip(c, [("PER", "per", "{:.1f}배"), ("예상 PER", "fper", "{:.1f}배"), ("PBR", "pbr", "{:.2f}배"),
                                     ("ROE", "roe", "{:.1f}%"), ("배당수익률", "div_yield", "{:.2f}%")]):
        v = _v(now.get(k))
        col.metric(lbl, f.format(v) if v is not None else "—")

    ann = pd.DataFrame(r.get("annual", []))
    if len(ann):
        ann["연도"] = ann["year"].astype(str).str[:4] + np.where(ann.get("estimate", False), " (예상)", "")
        cols = [("revenue", f"매출({unit})"), ("op_income", f"영업이익({unit})"), ("net_income", f"순이익({unit})"),
                ("op_margin", "영업이익률(%)"), ("roe", "ROE(%)"), ("debt_ratio", "부채비율(%)"), ("eps", "EPS"), ("bps", "BPS")]
        tb = ann[["연도"] + [k for k, _ in cols if k in ann]].rename(columns=dict(cols))
        st.markdown("**연간 재무제표**")
        st.dataframe(tb, hide_index=True, use_container_width=True,
                     column_config={v: st.column_config.NumberColumn(format="%,.0f") for k, v in cols[:3]}
                     | {v: st.column_config.NumberColumn(format="%.1f") for k, v in cols[3:6]}
                     | {v: st.column_config.NumberColumn(format="%,.2f") for k, v in cols[6:]})
        real = ann[~ann.get("estimate", pd.Series(False, index=ann.index)).astype(bool)] if "estimate" in ann else ann
        if "revenue" in ann and ann["revenue"].notna().any():
            fig = go.Figure()
            fig.add_trace(go.Bar(x=ann["연도"], y=ann["revenue"], name="매출", marker_color=cm.BLUE))
            if "op_income" in ann:
                fig.add_trace(go.Bar(x=ann["연도"], y=ann["op_income"], name="영업이익", marker_color=cm.ORANGE))
            if "op_margin" in ann and ann["op_margin"].notna().any():
                fig.add_trace(go.Scatter(x=ann["연도"], y=ann["op_margin"], name="영업이익률(%, 오른쪽)", yaxis="y2",
                                         line=dict(color=cm.GOOD, width=2), mode="lines+markers"))
            fig.update_layout(barmode="group", yaxis=dict(title=unit), yaxis2=dict(title="%", overlaying="y", side="right"))
            cm.show(fig, 320)
        del real
    bands = [b for b in r.get("bands", []) if b.get("per") or b.get("pbr")]
    if bands:
        st.markdown("**과거와 비교한 PER·PBR** (각 연도 말 주가 ÷ 그해 EPS·BPS)")
        bd = pd.DataFrame(bands)
        fig = go.Figure()
        if bd["per"].notna().any():
            fig.add_trace(go.Bar(x=bd["year"].astype(str), y=bd["per"], name="그해 PER", marker_color=cm.PURPLE))
            if a["per"]:
                fig.add_hline(y=a["per"], line_dash="dash", line_color=cm.ORANGE, annotation_text=f"지금 PER {a['per']:.1f}")
            if a["s_per"]:
                fig.add_hline(y=a["s_per"], line_dash="dot", line_color=cm.MUTED, annotation_text=f"분야 중앙값 {a['s_per']:.1f}")
        cm.show(fig, 260)
    st.caption(f"출처: {r.get('source', '')} · 매출·이익 단위 {unit}. 연간 실적은 회계연도 기준이에요(미국 일부 기업은 연말이 아닌 달에 회계연도가 끝나요).")


def page():
    st.title("재무·가치평가")
    cm.explain("""
- 대장주의 **재무제표**(매출·영업이익·순이익·이익률·ROE·부채비율)와 **지금 주가가 싼지 비싼지**를 보여줘요.
- 판단은 네 가지를 점수로 더해요: ① 같은 분야 대장주와 PER 비교 ② 그 종목의 과거 PER과 비교 ③ 이익 성장에 비해 비싼지(PEG) ④ ROE에 비해 PBR이 적정한지.
- **+2 이상 🟢 저평가, −2 이하 🔴 고평가**, 그 사이는 🟡 적정 범위예요.
- 반도체·조선처럼 이익이 크게 출렁이는 업종은 PER이 낮을 때가 오히려 이익 정점인 경우가 많아요. **'싸다 = 오른다'는 아니에요.**
- 재무 자료는 매일 GitHub 자동 작업이 네이버 증권(한국)·야후 파이낸스(미국)에서 받아요. 참고용이며 투자 권유가 아니에요.
""")
    d = load()
    if not d or len(d) <= 1:
        st.info("재무 자료가 아직 없어요. GitHub 자동 작업(매일 AI 예측 기록·채점)이 한 번 돌면 생겨요.")
        return
    meta = d.get("_meta", {})
    st.caption(f"재무 자료 갱신 {meta.get('updated_utc', '')[:10]} · {meta.get('count', 0)}종목")
    df = all_assessments()
    view = st.radio("보기", ["한눈에 비교", "종목 자세히"], horizontal=True, key="fd_view", label_visibility="collapsed")
    if view == "한눈에 비교":
        t1, t2 = st.tabs(["🇰🇷 한국 대장주", "🇺🇸 미국 대장주"])
        with t1:
            _overview(df, "KR")
        with t2:
            _overview(df, "US")
    else:
        opts = df.sort_values(["market", "sector"])["code"].tolist()
        lab = df.set_index("code")
        code = st.selectbox("종목", opts, key="fd_code",
                            format_func=lambda c: f"{'🇰🇷' if lab.loc[c, 'market'] == 'KR' else '🇺🇸'} {lab.loc[c, 'name']} ({lab.loc[c, 'sector']})")
        _detail(code, d)
    cm.source("네이버 증권 · 야후 파이낸스 (GitHub 자동 수집, data/fundamentals.json)")
