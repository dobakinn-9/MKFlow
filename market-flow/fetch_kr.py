"""한국 시장 데이터를 미리 받아 data/kr/ 에 저장해요.

Streamlit Cloud(해외 서버)와 GitHub 서버에서는 한국거래소(pykrx) 응답이 비어 있어서,
네이버 증권 모바일 API로 받아요. GitHub Actions가 평일마다 실행하고 앱은 저장된 파일을 읽어요.

저장 파일
- flows_KOSPI.csv / flows_KOSDAQ.csv : 날짜별 개인·외국인·기관 순매수 (원) — 최근 약 3년
- index_KOSPI.csv / index_KOSDAQ.csv : 날짜별 종가, 거래대금(원) — 거래대금은 수집한 날부터 쌓여요
- breadth_ALL.csv                    : 날짜별 상승·하락·보합 종목 수 (전체 업종 합계) — 수집한 날부터 쌓여요
- sectors.csv                        : 최근 거래일 업종별 등락률
- stock_flows.csv / sector_flows.csv : 분야(반도체·2차전지 등) 대표 종목의 순매수와 분야 합계 — 최근 약 130거래일
- flows_FUT.csv                      : 코스피200 선물 투자자별 순매수 (개인·외국인·기관) — 외국인은 선물로 먼저 움직일 때가 많아요
- exports.csv                        : 산업통상부 월간 수출입 동향 — 수출액·전년 대비·일평균 수출 증감·반도체 수출 증감 (매달 1일 발표)
- dram.csv                           : D램 현물가 (DRAMeXchange, 매일 한 줄씩 쌓임)
- deposit.csv                        : 증시자금동향 — 고객예탁금·신용잔고(신용융자)·주식형 펀드 (억 원), 2010년대부터
                                       (금융투자협회 집계라 보통 1~2영업일 늦게 나와요)
- status.txt                         : 마지막 실행 결과

직접 실행:  cd market-flow && python fetch_kr.py
"""
from __future__ import annotations

import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

OUT = Path(__file__).parent / "data" / "kr"
OUT.mkdir(parents=True, exist_ok=True)
API = "https://m.stock.naver.com/api"
UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
      "Referer": "https://m.stock.naver.com/"}
FLOW_DAYS = 750
log: list[str] = []
S = requests.Session()
S.headers.update(UA)


def say(msg: str):
    print(msg, flush=True)
    log.append(msg)


def num(x) -> float:
    if x is None:
        return float("nan")
    s = str(x).replace(",", "").replace("+", "").strip()
    for unit in ("천주", "백만", "억", "%"):
        s = s.replace(unit, "")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def get(path: str, **params):
    for k in range(3):
        try:
            r = S.get(f"{API}/{path}", params=params, timeout=15)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(0.5 * (k + 1))
    return None


def read(name: str) -> pd.DataFrame:
    f = OUT / f"{name}.csv"
    if not f.exists():
        return pd.DataFrame()
    return pd.read_csv(f, parse_dates=["date"]).set_index("date")


def write(df: pd.DataFrame, name: str):
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.index.name = "date"
    df.to_csv(OUT / f"{name}.csv")
    return df


# ── 지수 일별 시세 (거래일 목록도 여기서 얻어요) ──────────
def prices(code: str, n: int) -> pd.Series:
    rows, page = [], 1
    while len(rows) < n and page <= 40:
        data = get(f"index/{code}/price", pageSize=60, page=page)
        if not data:
            break
        rows += data
        if len(data) < 60:
            break
        page += 1
        time.sleep(0.1)
    s = pd.Series({pd.Timestamp(r["localTradedAt"]): num(r["closePrice"]) for r in rows}).sort_index()
    return s.tail(n)


# ── 투자자별 순매수 ──────────────────────────────────────
def update_flows(code: str, trade_days: pd.DatetimeIndex) -> pd.DataFrame:
    name = f"flows_{code}"
    old = read(name)
    have = set(old.index) if len(old) else set()
    # 최근 3거래일은 잠정치가 확정치로 바뀔 수 있어 다시 받아요.
    recent = set(trade_days[-3:])
    todo = [d for d in trade_days if d not in have or d in recent]
    rows = {}
    for i, d in enumerate(todo):
        data = get(f"index/{code}/trend", bizdate=d.strftime("%Y%m%d"))
        if data and data.get("bizdate") == d.strftime("%Y%m%d"):
            rows[d] = {"개인": num(data.get("personalValue")) * 1e8, "외국인": num(data.get("foreignValue")) * 1e8,
                       "기관": num(data.get("institutionalValue")) * 1e8}
        if i % 100 == 99:
            say(f"    … {code} 수급 {i + 1}/{len(todo)}일")
        time.sleep(0.08)
    new = pd.DataFrame.from_dict(rows, orient="index")
    df = pd.concat([old, new]) if len(old) else new
    df = write(df.tail(FLOW_DAYS + 50), name)
    say(f"  ✓ {name}: 새로 {len(rows)}일 · 전체 {len(df)}일 ({df.index.min():%Y-%m-%d} ~ {df.index.max():%Y-%m-%d})")
    return df


# ── 거래대금 (오늘 값만 제공돼서 날마다 쌓아요) ───────────
def update_index(code: str, px: pd.Series):
    name = f"index_{code}"
    old = read(name)
    df = old.copy() if len(old) else pd.DataFrame(columns=["종가", "거래대금"], dtype=float)
    df = df.reindex(df.index.union(px.index))
    df["종가"] = px.reindex(df.index).fillna(df["종가"])
    info = get(f"index/{code}/integration")
    if info:
        vals = {x.get("code"): x.get("value") for x in info.get("totalInfos", [])}
        tv = num(vals.get("accumulatedTradingValue")) * 1e6  # 백만 원 → 원
        if pd.notna(tv) and tv > 0:
            df.loc[px.index[-1], "거래대금"] = tv
    df = write(df, name)
    say(f"  ✓ {name}: 종가 {len(df)}일 · 거래대금 {int(df['거래대금'].notna().sum())}일치")


# ── 업종 등락·상승/하락 종목 수 ──────────────────────────
def update_sectors_breadth(day: pd.Timestamp):
    groups, page = [], 1
    while page <= 10:
        data = get("stocks/industry", page=page, pageSize=100)
        if not data or not data.get("groups"):
            break
        groups += data["groups"]
        if len(groups) >= data.get("totalCount", 0):
            break
        page += 1
    if not groups:
        say("  ✗ 업종 데이터를 받지 못했어요")
        return
    sec = pd.DataFrame([{"업종": g["name"], "등락률": num(g.get("changeRate")), "종목 수": g.get("totalCount"),
                         "상승": g.get("riseCount"), "하락": g.get("fallCount")} for g in groups])
    sec.to_csv(OUT / "sectors.csv", index=False)
    if int(sec["상승"].sum()) + int(sec["하락"].sum()) == 0:
        say("  · 장 시작 전이라 상승·하락 종목 수는 건너뛰어요")
        return
    br = read("breadth_ALL")
    row = pd.DataFrame({"상승": [int(sec["상승"].sum())], "하락": [int(sec["하락"].sum())],
                        "보합": [int(sum(g.get("steadyCount", 0) for g in groups))]}, index=[day])
    br = write(pd.concat([br, row]) if len(br) else row, "breadth_ALL")
    say(f"  ✓ sectors: {len(sec)}개 업종 · breadth_ALL: {len(br)}일치 (최근 상승 {row['상승'].iat[0]} / 하락 {row['하락'].iat[0]})")


# ── 분야별 수급: 분야 대표 종목의 외국인·기관·개인 순매수 합계 ─────
from config import KR_LEADERS as SECTORS  # 앱의 대장주 목록과 같은 목록을 써요
STOCK_DAYS = 130


def _trend_rows(code: str, **params) -> list[dict]:
    data = get(f"stock/{code}/trend", pageSize=60, **params) or []
    rows = []
    for r in data:
        try:
            close = num(r.get("closePrice"))
            rows.append({"date": pd.Timestamp(r["bizdate"]), "code": code, "close": close,
                         "f_qty": num(r.get("foreignerPureBuyQuant")), "i_qty": num(r.get("organPureBuyQuant")),
                         "p_qty": num(r.get("individualPureBuyQuant")), "f_hold": num(r.get("foreignerHoldRatio"))})
        except Exception:
            continue
    return rows


def update_sector_flows():
    f = OUT / "stock_flows.csv"
    old = pd.read_csv(f, parse_dates=["date"], dtype={"code": str}) if f.exists() else pd.DataFrame()
    rows, bad = [], []
    for sector, stocks in SECTORS.items():
        for code, name in stocks.items():
            got = _trend_rows(code)
            have = old[old["code"] == code] if len(old) else old
            if got and (len(have) == 0 or have["date"].min() > min(r["date"] for r in got) - pd.Timedelta(days=1)):
                # 처음이면 그 이전 60일도 받아 약 120거래일을 채워요.
                oldest = min(r["date"] for r in got)
                got += _trend_rows(code, bizdate=oldest.strftime("%Y%m%d"))
            if not got:
                bad.append(f"{name}({code})")
            for r in got:
                r.update({"name": name, "sector": sector})
            rows += got
            time.sleep(0.08)
    new = pd.DataFrame(rows)
    df = pd.concat([old, new]) if len(old) else new
    if df.empty:
        say("  ✗ 분야별 수급: 받은 데이터가 없어요")
        return
    df = df.drop_duplicates(["date", "code"], keep="last").sort_values(["date", "code"])
    keep_from = df["date"].drop_duplicates().nlargest(STOCK_DAYS).min()
    df = df[df["date"] >= keep_from]
    for k, q in (("외국인", "f_qty"), ("기관", "i_qty"), ("개인", "p_qty")):
        df[k] = df[q] * df["close"]  # 순매수 수량 × 종가 ≈ 순매수 금액(원)
    df.to_csv(f, index=False)
    # 분야 합계와 분야 수익률(종목 평균)
    df = df.sort_values(["code", "date"])
    df["ret"] = df.groupby("code")["close"].pct_change() * 100
    agg = df.groupby(["date", "sector"]).agg(외국인=("외국인", "sum"), 기관=("기관", "sum"), 개인=("개인", "sum"),
                                             등락률=("ret", "mean"), 종목수=("code", "nunique")).reset_index()
    agg.to_csv(OUT / "sector_flows.csv", index=False)
    say(f"  ✓ 분야별 수급: {len(SECTORS)}개 분야 · {df['code'].nunique()}종목 · {df['date'].nunique()}거래일"
        + (f" · 못 받은 종목: {', '.join(bad)}" if bad else ""))


# ── 지수 PER·PBR (시가총액 상위 종목으로 직접 계산) ───────
VAL_TOP = {"KOSPI": 200, "KOSDAQ": 150}


def update_valuation(code: str, day: pd.Timestamp):
    """한국거래소 지수 PER은 해외 서버에서 막혀서, 시총 상위 종목의 PER·PBR로 시총가중 값을 계산해요.
    지수 PER = 시가총액 합 ÷ 순이익 합 (적자 기업 제외, 한국거래소 방식과 같아요)."""
    stocks = []
    for page in range(1, VAL_TOP[code] // 100 + 2):
        js = get(f"stocks/marketValue/{code}", page=page, pageSize=100) or {}
        stocks += js.get("stocks", [])
        if len(stocks) >= VAL_TOP[code]:
            break
    stocks = [x for x in stocks if x.get("stockEndType") == "stock"][:VAL_TOP[code]]
    if not stocks:
        raise RuntimeError("시가총액 순위 응답 없음")
    rows, seen = [], set()
    for x in stocks:
        cd = x.get("itemCode")
        info = get(f"stock/{cd}/integration") or {}
        vals = {i.get("code"): i.get("value") for i in info.get("totalInfos", [])}
        seen |= set(vals)
        rows.append({"cap": num(x.get("marketValue")), "per": num(str(vals.get("per", "")).replace("배", "")),
                     "pbr": num(str(vals.get("pbr", "")).replace("배", "")),
                     "fper": num(str(vals.get("cnsPer", "")).replace("배", "")),
                     "dy": num(vals.get("dividendYieldRatio"))})
        time.sleep(0.05)
    d = pd.DataFrame(rows).dropna(subset=["cap"])
    tot = d["cap"].sum()

    def agg(col):
        v = d[(d[col] > 0)]
        return float(v["cap"].sum() / (v["cap"] / v[col]).sum()) if len(v) else float("nan")

    dy = d.dropna(subset=["dy"])
    out = {"PER": agg("per"), "PBR": agg("pbr"), "추정PER": agg("fper"),
           "배당수익률": float((dy["dy"] * dy["cap"]).sum() / dy["cap"].sum()) if len(dy) else float("nan"),
           "흑자기업 비중(%)": float(d.loc[d["per"] > 0, "cap"].sum() / tot * 100), "종목수": len(d)}
    name = f"valuation_{code}"
    old = read(name)
    df = old.copy() if len(old) else pd.DataFrame(columns=list(out), dtype=float)
    for k, v in out.items():
        df.loc[day, k] = v
    df = write(df, name)
    say(f"  ✓ {name}: PER {out['PER']:.2f} · PBR {out['PBR']:.2f} · 추정PER {out['추정PER']:.2f} · "
        f"배당 {out['배당수익률']:.2f}% · {len(d)}종목 · {len(df)}일치"
        + ("" if "dividendYieldRatio" in seen else f" · (배당 항목 없음: {sorted(seen)[:30]})"))


# ── VKOSPI (코스피200 변동성지수) ─────────────────────────
VK_CODES = ["VKOSPI", "VKOSPI200", "KPI200VIX", "KOSPI200VIX", "KVIX", "V-KOSPI200"]


# ── 증시자금동향: 고객예탁금·신용잔고 ────────────────────
DEPOSIT_API = "https://stock.naver.com/api/domestic/market/trendDeposit"
DEPOSIT_COLS = {"customerDeposit": "고객예탁금", "creditLoan": "신용잔고", "beneficiaryCertificateStock": "주식형펀드"}


def update_deposit():
    old = read("deposit")
    pages = 20 if len(old) < 1500 else 1  # 처음엔 끝까지(약 12년·200일씩), 그다음엔 최근 200일만
    rows, start = [], 0  # startIdx는 '몇 번째 쪽'(0부터)이에요
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36",
           "Referer": "https://stock.naver.com/market/stock/kr/deposit"}
    while start < pages:
        js = None
        for k in range(3):
            try:
                r = requests.get(DEPOSIT_API, params={"startIdx": start, "pageSize": 200}, headers=hdr, timeout=20)
                if r.status_code == 200:
                    js = r.json()
                    break
            except Exception:
                pass
            time.sleep(1 + k)
        part = (js or {}).get("content") or []
        rows += part
        if len(part) < 200:
            break
        start += 1
        time.sleep(0.2)
    if not rows:
        raise RuntimeError("응답 없음")
    df = pd.DataFrame([{**{"date": pd.Timestamp(r["bizdate"])}, **{v: num(r.get(k)) for k, v in DEPOSIT_COLS.items()}}
                       for r in rows]).set_index("date")
    df = df[(df["고객예탁금"] > 0) & (df["신용잔고"] > 0)]
    if len(old):
        df = pd.concat([old[~old.index.isin(df.index)], df])
    df = write(df, "deposit")
    last = df.iloc[-1]
    say(f"  ✓ deposit: {len(df)}일 ({df.index.min():%Y-%m-%d} ~ {df.index.max():%Y-%m-%d}) · "
        f"예탁금 {last['고객예탁금'] / 1e4:.1f}조 · 신용잔고 {last['신용잔고'] / 1e4:.1f}조")


# ── 코스피200 선물 투자자별 순매수 ─────────────────────────
def _fut_day(d: pd.Timestamp):
    js = get("index/FUT/trend", bizdate=d.strftime("%Y%m%d"))
    if not js or js.get("bizdate") != d.strftime("%Y%m%d"):
        return None
    return {"date": d, "개인": num(js.get("personalValue")), "외국인": num(js.get("foreignValue")),
            "기관": num(js.get("institutionalValue"))}


def update_futures_flows():
    from concurrent.futures import ThreadPoolExecutor
    old = read("flows_FUT")
    # 날짜 목록: 고객예탁금 표(영업일, 2010~)와 코스피 종가 표의 날짜
    days = set(read("index_KOSPI").index) | set(read("deposit").index)
    days = sorted(d for d in days if d >= pd.Timestamp.today() - pd.DateOffset(years=6))
    want = [d for d in days if d not in old.index]
    recent = [d for d in days[-5:]]  # 최근 며칠은 값이 확정되며 바뀔 수 있어 다시 받아요
    todo = sorted(set(want) | set(recent))
    if len(todo) > 1600:
        todo = todo[-1600:]
    with ThreadPoolExecutor(6) as ex:
        rows = [r for r in ex.map(_fut_day, todo) if r]
    if not rows and old.empty:
        raise RuntimeError("응답 없음")
    df = pd.DataFrame(rows).set_index("date") if rows else pd.DataFrame()
    if len(old):
        df = pd.concat([old[~old.index.isin(df.index)], df]) if len(df) else old
    df = write(df, "flows_FUT")
    say(f"  ✓ flows_FUT: {len(df)}일 ({df.index.min():%Y-%m-%d} ~ {df.index.max():%Y-%m-%d}) · 이번에 {len(rows)}일 받음 · "
        f"외국인 최근 {df['외국인'].iloc[-1]:+,.0f}")


# ── 월간 수출 (산업통상부 '수출입 동향' 보도자료 본문) ─────────
MOTIE = "https://www.motir.go.kr/kor/article/ATCL3f49a5a8c"


def _pct(sign_word: str, v: str) -> float:
    x = float(_re_mod().sub(r"[^\d.]", "", v))
    neg = any(c in v for c in "△▵-") or sign_word in ("감소", "↓")
    return -x if neg else x


def _re_mod():
    import re as _re
    return _re


def _chain_last(b: str, key: str):
    """'수출 증감률 (%) : (’19.11) △ 14.5 → … → (11)+4.0' 같은 줄의 마지막 값(= 이번 달)."""
    _re = _re_mod()
    m = _re.search(key + r"\s*\(\s*%\s*\)\s*:(.{0,500}?)(?:□|ㅇ|\*|【|$)", b)
    if not m:
        return None
    vals = _re.findall(r"\)\s*([+△▵-]?\s*[\d]+\.?\d*)", m.group(1))
    return _pct("", vals[-1]) if vals else None


def _parse_export(body: str) -> dict:
    _re = _re_mod()
    b = _re.sub(r"(\d)\s+\.(\d)", r"\1.\2", body)
    b = _re.sub(r"(\d)\s+%", r"\1%", b)
    b = _re.sub(r"(\d)\s+,(\d)", r"\1,\2", b)
    b = _re.sub(r"([+△▵-])\s+(\d)", r"\1\2", b)
    out = {}
    # 1) 총괄 문장 (2021~)
    m = _re.search(r"(?:총괄|실적|수출)\s*[】)]\s*.{0,40}?수출\s*은\s*(?:전년\s*(?:동월|동기)?\s*대비\s*)?([+△▵-]?[\d.]+)%\s*(증가|감소)한\s*([\d,]+(?:\.\d+)?)\s*억", b)
    if m:
        out["exports_yoy"] = _pct(m.group(2), m.group(1))
        out["exports_bn"] = float(m.group(3).replace(",", "")) / 10
    # 2) 제목 줄 '2월 수출 432억 달러 (+20.2%)' (모든 해 공통)
    if "exports_yoy" not in out:
        m = _re.search(r"\d{1,2}\s*월\s*수출\s*([\d,]+(?:\.\d+)?)\s*억\s*(?:달러|불)\s*\(\s*(?:전년\s*동기\s*대비\s*)?([+△▵-]?[\d.]+)\s*%", b)
        if m:
            out["exports_bn"] = float(m.group(1).replace(",", "")) / 10
            out["exports_yoy"] = _pct("", m.group(2))
    if "exports_yoy" not in out:
        v = _chain_last(b, r"(?<!일평균 )수출\s*증감률")
        if v is not None:
            out["exports_yoy"] = v
    # 일평균: 증감률 줄의 마지막 값 → 문장 → 표
    v = _chain_last(b, r"일평균\s*(?:수출\s*)?증감률")
    if v is None:
        i = b.find("일평균 수출")
        if i >= 0:
            m = _re.search(r"([+△▵-]?[\d.]+)%\s*(증가|감소)", b[i:i + 160])
            if m:
                v = _pct(m.group(2), m.group(1))
    if v is None:
        m = _re.search(r"\(\s*일평균\s*\)((?:\s*[\d,]+\s*\(\s*[+△▵-]?[\d.]+\s*\))+)", b)
        if m:
            vals = _re.findall(r"\(\s*([+△▵-]?[\d.]+)\s*\)", m.group(1))
            v = _pct("", vals[-1]) if vals else None
    if v is not None:
        out["daily_yoy"] = v
    m = _re.search(r"반도체\s*수출[은이도]?\s*([+△▵-]?[\d.]+)%\s*(증가|감소)?", b)
    if m and (m.group(2) or b[m.end():m.end() + 12].lstrip().startswith(("증가", "감소", ","))):
        out["semi_yoy"] = _pct(m.group(2) or "증가", m.group(1))
    else:
        m = _re.search(r"반도체\s*\(\s*([+△▵-]?[\d.]+)%\s*\)", b)
        if m:
            out["semi_yoy"] = _pct("", m.group(1))
    return out


def _pdf_text(ses, html_text: str) -> str:
    """본문이 비어 있으면 첨부 PDF 앞부분을 읽어요."""
    _re = _re_mod()
    for m in _re.finditer(r'href="(/attach/(?:down|view)/[^"]+)"[^>]*>(.{0,200}?)</a>', html_text, _re.S):
        if ".pdf" not in m.group(2).lower() and "pdf" not in m.group(1).lower():
            continue
        try:
            import io
            from pypdf import PdfReader
            r = ses.get("https://www.motir.go.kr" + m.group(1), timeout=60)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                continue
            rd = PdfReader(io.BytesIO(r.content))
            return " ".join((pg.extract_text() or "") for pg in rd.pages[:3])
        except Exception:
            continue
    return ""


OECD_EXP = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_IMTS@DF_IMTS/"
            "KOR.W.X.C.M.USD_EXC.N.N?startPeriod=2013-01&format=csvfile")


def _workdays(m: pd.Period, hol) -> float:
    """조업일수: 평일 1일, 토요일 0.5일, 공휴일 제외 (산업통상부 방식)."""
    n = 0.0
    for d in pd.date_range(m.start_time.normalize(), m.end_time.normalize()):
        if d.date() in hol or d.dayofweek == 6:
            continue
        n += 0.5 if d.dayofweek == 5 else 1.0
    return n


def fill_exports_oecd(df: pd.DataFrame) -> pd.DataFrame:
    """OECD 월간 무역 통계(한국→세계 수출, 원계열)로 빠진 달을 모두 채우고, 일평균 증감률(daily_calc)을 한 가지 방식으로 계산해요."""
    import io
    import holidays
    r = requests.get(OECD_EXP, timeout=90)
    r.raise_for_status()
    o = pd.read_csv(io.StringIO(r.text))
    lv = pd.Series(o["OBS_VALUE"].values, index=pd.PeriodIndex(o["TIME_PERIOD"], freq="M")).sort_index().astype(float)
    if len(lv) < 100 or not 20 < lv.iloc[-1] < 500:
        raise RuntimeError(f"OECD 값이 이상해요: {len(lv)}개월, 마지막 {lv.iloc[-1] if len(lv) else None}")
    d = df.reset_index()
    d.index = pd.PeriodIndex(d["month"], freq="M")
    d = d[~d.index.duplicated(keep="last")]
    # OECD에 아직 없는 최신 달은 산업통상부 발표치를 이어 붙여요
    mot = pd.to_numeric(d.get("exports_bn"), errors="coerce").dropna()
    lv = pd.concat([lv, mot[mot.index > lv.index.max()]])
    full = pd.period_range(lv.index.min(), lv.index.max(), freq="M")
    hol = holidays.country_holidays("KR", years=range(full[0].year, full[-1].year + 1))
    lv = lv.reindex(full)
    wd = pd.Series([_workdays(m, hol) for m in full], index=full)
    yoy = (lv / lv.shift(12) - 1) * 100
    daily = ((lv / wd) / (lv / wd).shift(12) - 1) * 100
    months = full[12:]
    d = d.reindex(months.union(d.index[d.index >= months[0]]))
    d["month"] = d.index.astype(str)
    d["date"] = pd.to_datetime(d["date"]).fillna(pd.Series((d.index + 1).to_timestamp(), index=d.index))  # 발표는 다음 달 1일
    d["exports_bn"] = pd.to_numeric(d["exports_bn"], errors="coerce").fillna(lv)
    d["exports_yoy"] = pd.to_numeric(d["exports_yoy"], errors="coerce").fillna(yoy)
    d["daily_calc"] = daily.reindex(d.index)
    d["workdays"] = wd.reindex(d.index)
    chk = d[["daily_yoy", "daily_calc"]].dropna()
    err = (chk["daily_yoy"] - chk["daily_calc"]).abs()
    say(f"  · 수출 검증: 발표된 일평균 증감률과 직접 계산값 {len(chk)}개월 비교, 차이 중앙값 {err.median():.1f}%p · 큰 차이 "
        + (", ".join(f"{m}({chk.loc[m, 'daily_yoy']:+.0f}/{chk.loc[m, 'daily_calc']:+.0f})" for m in err[err > 4].index) or "없음"))
    d.loc[err[err > 4].index, "daily_yoy"] = np.nan  # 원문에서 엉뚱한 숫자를 읽은 달 → 계산값을 써요
    return d.drop(columns=[c for c in ("tries",) if c in d]).set_index("date").round(2)


def update_exports():
    import html as _html
    import re as _re
    old = read("exports")
    have = set(old["month"]) if len(old) else set()
    ses = requests.Session()
    ses.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36",
                        "Accept-Language": "ko-KR,ko;q=0.9"})

    def fetch(url, **params):
        for k in range(2):  # 정부 사이트가 접속을 막으면 오래 매달리지 않아요
            try:
                r = ses.get(url, params=params or None, timeout=25)
                if r.status_code == 200:
                    return r
            except requests.RequestException:
                pass
            time.sleep(3 * (k + 1))
        return None

    pages = 1  # 과거 달은 OECD 통계로 채워요. 여기서는 새 발표만 확인해요 (정부 사이트가 접속을 막을 때가 많아요)
    rows = []
    for pg in range(1, pages + 1):
        r = fetch(MOTIE, searchCondition="1", searchKeyword="수출입 동향", pageIndex=pg)
        if r is None:
            break
        hits = []
        for m in _re.finditer(r"article\.view\('(\d+)'\)(.{0,600}?)</a>", r.text, _re.S):
            t = _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", m.group(2).split(">", 1)[-1])).strip()
            mm = _re.match(r"(20\d\d)년 (\d{1,2})월 수출입 동향", t)
            if mm:
                hits.append((m.group(1), f"{mm.group(1)}-{int(mm.group(2)):02d}"))
        if not hits and pg > 1:
            break
        for aid, month in hits:
            if month in have:
                continue
            rv = fetch(f"{MOTIE}/{aid}/view")
            if rv is None:
                continue
            v = rv.text
            v = _re.sub(r"<script.*?</script>|<style.*?</style>", " ", v, flags=_re.S)
            body = _html.unescape(_re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", v)))
            d = _re.search(r"등록일\s*(\d{4}-\d{2}-\d{2})", body)
            got = _parse_export(body)
            if "exports_yoy" not in got or "daily_yoy" not in got:
                pdf = _pdf_text(ses, rv.text)
                if pdf:
                    more = _parse_export(_re.sub(r"\s+", " ", pdf))
                    got = {**more, **got}
            rec = {"date": pd.Timestamp(d.group(1)) if d else pd.Timestamp(month + "-01") + pd.offsets.MonthBegin(1),
                   "month": month, **got, "url": f"{MOTIE}/{aid}/view"}
            rows.append(rec)
            have.add(month)
            time.sleep(1.2)
        time.sleep(1.0)
    if not rows and old.empty:
        raise RuntimeError("보도자료를 못 찾았어요")
    df = pd.DataFrame(rows).set_index("date") if rows else pd.DataFrame()
    if len(old):
        if len(df):
            old = old[~old["month"].isin(df["month"])]
        df = pd.concat([old, df]) if len(df) else old
    df = df.sort_index()
    df = df[~df["month"].duplicated(keep="last")]
    try:
        df = fill_exports_oecd(df)
    except Exception as e:
        say(f"  · OECD 수출 채우기 실패(기존 값 유지): {type(e).__name__}: {str(e)[:120]}")
    df = write(df, "exports")
    last = df.iloc[-1]
    say(f"  ✓ exports: {len(df)}개월 ({df['month'].min()} ~ {df['month'].max()}) · 이번에 {len(rows)}개월 · "
        f"최근 수출 {last.get('exports_yoy', float('nan')):+.1f}% · 일평균 {last.get('daily_yoy', float('nan')):+.1f}% · "
        f"일평균(계산) {last.get('daily_calc', float('nan')):+.1f}% · 반도체 {last.get('semi_yoy', float('nan')):+.1f}%")


# ── D램 현물가 (DRAMeXchange 첫 화면 표) ─────────────────────
DRAM_ITEMS = {"DDR5 16Gb (2Gx8) 4800/5600": "DDR5_16Gb", "DDR4 16Gb (2Gx8) 3200": "DDR4_16Gb",
              "DDR4 8Gb (1Gx8) 3200": "DDR4_8Gb"}


def update_dram():
    import re as _re
    r = requests.get("https://www.dramexchange.com/", timeout=30,
                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
    r.raise_for_status()
    txt = _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", r.text).replace("&nbsp;", " "))
    m = _re.search(r"Last Update:\s*([A-Za-z]{3})\.?\s*(\d{1,2})\s+(\d{4})", txt)
    if not m:
        raise RuntimeError("갱신 날짜를 못 찾았어요")
    day = pd.Timestamp(f"{m.group(1)} {m.group(2)} {m.group(3)}")
    row = {}
    for label, key in DRAM_ITEMS.items():
        i = txt.find(label)
        if i < 0:
            continue
        nums = _re.findall(r"-?\d+(?:\.\d+)?", txt[i + len(label): i + len(label) + 120])
        # 표 순서: 일간 고가, 일간 저가, 세션 고가, 세션 저가, 세션 평균, 세션 변화(%)
        if len(nums) >= 5:
            row[key] = float(nums[4])
    if not row:
        raise RuntimeError("D램 가격 표를 못 읽었어요")
    old = read("dram")
    df = pd.DataFrame([row], index=pd.DatetimeIndex([day], name="date"))
    if len(old):
        df = pd.concat([old[old.index != day], df])
    df = write(df, "dram")
    say(f"  ✓ dram: {len(df)}일 · {day:%Y-%m-%d} · " + " · ".join(f"{k} {v:g}달러" for k, v in row.items()))


def update_vkospi():
    old = read("vkospi")
    for code in VK_CODES:
        info = get(f"index/{code}/basic")
        px = prices(code, 750) if info else pd.Series(dtype=float)
        if len(px) > 20:
            df = old.copy() if len(old) else pd.DataFrame(columns=["VKOSPI"], dtype=float)
            df = df.reindex(df.index.union(px.index))
            df["VKOSPI"] = px.reindex(df.index).fillna(df["VKOSPI"])
            df = write(df, "vkospi")
            say(f"  ✓ vkospi ({code}): {len(df)}일 · 최근 {df['VKOSPI'].iloc[-1]:.2f}")
            return
    say(f"  · VKOSPI: 네이버 증권에 해당 지수 없음 (시도: {', '.join(VK_CODES)}) → 앱은 코스피 실제 변동성으로 대신 보여줘요")


def main():
    say(f"한국 데이터 받기 시작 ({date.today()}) · 출처: 네이버 증권")
    ok = 0
    for code in ("KOSPI", "KOSDAQ"):
        try:
            px = prices(code, FLOW_DAYS)
            if px.empty:
                raise RuntimeError("시세 응답 없음")
            say(f"  · {code} 시세 {len(px)}일 ({px.index.min():%Y-%m-%d} ~ {px.index.max():%Y-%m-%d})")
            update_flows(code, px.index)
            update_index(code, px)
            ok += 1
        except Exception as e:
            say(f"  ✗ {code} 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_sectors_breadth(read("index_KOSPI").index.max())
    except Exception as e:
        say(f"  ✗ 업종·종목 수 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_sector_flows()
    except Exception as e:
        say(f"  ✗ 분야별 수급 실패: {type(e).__name__}: {str(e)[:160]}")
    for code in ("KOSPI", "KOSDAQ"):
        try:
            update_valuation(code, read(f"index_{code}").index.max())
        except Exception as e:
            say(f"  ✗ {code} PER·PBR 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_deposit()
    except Exception as e:
        say(f"  ✗ 고객예탁금·신용잔고 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_futures_flows()
    except Exception as e:
        say(f"  ✗ 선물 투자자별 순매수 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_exports()
    except Exception as e:
        say(f"  ✗ 월간 수출 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_dram()
    except Exception as e:
        say(f"  ✗ D램 현물가 실패: {type(e).__name__}: {str(e)[:160]}")
    try:
        update_vkospi()
    except Exception as e:
        say(f"  ✗ VKOSPI 실패: {type(e).__name__}: {str(e)[:160]}")
    (OUT / "probe_naver.html").unlink(missing_ok=True)
    (OUT / "probe.txt").unlink(missing_ok=True)
    (OUT / "status.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    say(f"완료: 시장 {ok}/2")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
