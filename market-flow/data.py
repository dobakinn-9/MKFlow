"""데이터 수집.

- 지수·금리·환율·유가·업종 ETF: yfinance (무료, 회원가입 없음)
- 한국 수급·시장 폭·거래대금·업종·PER·VKOSPI: pykrx (실패해도 앱은 동작)
- 일정·미국 경제 보고서: 저장소의 data/ 폴더 파일
- 인터넷이 안 되거나 MARKET_FLOW_DEMO=1 이면 샘플 데이터로 동작해요.

모든 함수는 (데이터 또는 None, 출처 설명) 을 돌려줘요.
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from config import ALL_YF, KRX_INDEX

DATA_DIR = Path(__file__).parent / "data"
SAMPLE = "샘플 데이터 (데모 모드)"


# ── GitHub 자동 수집 파일(data/kr/) ──────────────────────
KR_DIR = DATA_DIR / "kr"


def _kr_cache(name: str) -> tuple[pd.DataFrame | None, str]:
    """GitHub Actions(fetch_kr.py)가 네이버 증권에서 받아 둔 파일을 읽어요."""
    f = KR_DIR / f"{name}.csv"
    if not f.exists():
        return None, ""
    try:
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
    except Exception:
        return None, ""
    if df.empty:
        return None, ""
    return df, f"네이버 증권 (GitHub 자동 수집 · 마지막 {df.index.max():%Y-%m-%d})"


def demo_mode() -> bool:
    return os.environ.get("MARKET_FLOW_DEMO") == "1"


def _bdays(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)


def _krx_dates(days: int) -> tuple[str, str]:
    end = date.today()
    start = end - timedelta(days=int(days * 1.6) + 7)
    return start.strftime("%Y%m%d"), end.strftime("%Y%m%d")


# ── 가격 (yfinance) ──────────────────────────────────────
def _synthetic_prices(years: int = 6, seed: int = 7) -> pd.DataFrame:
    """테스트용 가짜 시세. 실제 시장과 무관해요."""
    rng = np.random.default_rng(seed)
    idx = _bdays(252 * years)
    common = rng.normal(0.0003, 0.01, len(idx))
    start = {"^KS11": 2500, "^KQ11": 800, "^GSPC": 4500, "^IXIC": 14000, "^DJI": 35000,
             "^RUT": 2000, "^SOX": 3500, "KRW=X": 1300, "DX-Y.NYB": 102, "CL=F": 75, "GC=F": 1900,
             "^MOVE": 100, "JPY=X": 150, "BTC-USD": 60000, "HG=F": 4}
    beta = {"^SOX": 1.6, "^IXIC": 1.2, "^KQ11": 1.3, "KRW=X": -0.3, "DX-Y.NYB": -0.2, "CL=F": 0.5,
            "GC=F": -0.1, "^MOVE": -0.8, "JPY=X": 0.3, "BTC-USD": 2.0, "HYG": 0.3, "IEF": -0.1, "XLK": 1.3, "XLU": 0.4, "XLP": 0.5, "XLE": 0.8, "RSP": 0.9}
    out = {}
    for t in ALL_YF:
        if t == "^VIX":
            out[t] = np.clip(18 - common.cumsum() * 25 + np.cumsum(rng.normal(0, 0.3, len(idx))) * 0.2, 10, 60)
        elif t in ("^TNX", "^IRX", "^FVX", "^TYX"):
            base = {"^TNX": 4.0, "^IRX": 4.5, "^FVX": 3.9, "^TYX": 4.3}[t]
            out[t] = np.clip(base + np.cumsum(rng.normal(0, 0.03, len(idx))), 0.5, 7)
        else:
            r = beta.get(t, 1.0) * common + rng.normal(0, 0.007, len(idx))
            out[t] = start.get(t, 100) * np.exp(np.cumsum(r))
    df = pd.DataFrame(out, index=idx)
    return df


def _synthetic_volume(prices: pd.DataFrame, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    out = {}
    for t, base in {"^KS11": 5e8, "^GSPC": 4e9}.items():
        out[t] = base * np.exp(rng.normal(0, 0.25, len(prices)))
    return pd.DataFrame(out, index=prices.index)


def load_prices(period: str = "6y", complete_only: bool = False) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """(종가 표, 거래량 표, 출처 설명). 열 = 티커.

    complete_only=True: 아직 장이 끝나지 않은 오늘 행(장중 가격)을 빼요 — 예측 기록·채점·모델 계산용.
    (화면에서는 장중 가격도 보여주는 게 좋아서 기본값은 False)
    """
    if demo_mode():
        p = _synthetic_prices()
        return p, _synthetic_volume(p), SAMPLE
    try:
        import yfinance as yf

        raw = yf.download(ALL_YF, period=period, interval="1d",
                          auto_adjust=False, progress=False, threads=True)
        if raw is None or raw.empty:
            raise RuntimeError("빈 응답")
        close = raw["Close"].copy()
        vol = raw["Volume"].copy() if "Volume" in raw.columns.get_level_values(0) else pd.DataFrame(index=close.index)
        for df in (close, vol):
            df.index = pd.to_datetime(df.index).tz_localize(None)
        close = close.dropna(how="all")
        if complete_only:
            import mcal
            close = mcal.drop_partial(close)
        # 비트코인처럼 주말에도 거래되는 자산 때문에 생긴 토·일요일 행은 빼요.
        close = close[close.index.dayofweek < 5].ffill()
        vol = vol.reindex(close.index)
        # 예전 야후 데이터는 금리를 10배(예: 45.0 = 4.5%)로 주기도 해서 보정해요.
        for t in ("^TNX", "^IRX", "^FVX", "^TYX"):
            if t in close and close[t].median() > 20:
                close[t] = close[t] / 10
        missing = [t for t in ALL_YF if t not in close.columns or close[t].dropna().empty]
        note = "야후 파이낸스 (yfinance)"
        if missing:
            note += f" · 불러오지 못한 지표: {', '.join(missing)}"
        return close, vol, note
    except Exception as e:  # 네트워크 문제 등
        p = _synthetic_prices()
        return p, _synthetic_volume(p), f"실제 데이터를 불러오지 못해 샘플 데이터를 표시해요 ({e})"


# ── 대장주 시세 ─────────────────────────────────────────
def leader_universe() -> list[dict]:
    """[{market, sector, code, name, yf}] — 한국은 코스피(.KS)·코스닥(.KQ) 둘 다 시도해요."""
    from config import KR_LEADERS, US_LEADERS
    out = []
    for sec, d in KR_LEADERS.items():
        for code, nm in d.items():
            out.append({"market": "KR", "sector": sec, "code": code, "name": nm, "yf": [f"{code}.KS", f"{code}.KQ"]})
    for sec, d in US_LEADERS.items():
        for t, nm in d.items():
            out.append({"market": "US", "sector": sec, "code": t, "name": nm, "yf": [t]})
    return out


def load_leader_prices(period: str = "6y", codes: list[str] | None = None,
                       complete_only: bool = False) -> tuple[pd.DataFrame, str]:
    """대장주 종가 표 (열 = 종목코드/티커)."""
    uni = [u for u in leader_universe() if codes is None or u["code"] in codes]
    if demo_mode():
        rng = np.random.default_rng(5)
        idx = _bdays(252 * 6)
        common = rng.normal(0.0003, 0.011, len(idx))
        return pd.DataFrame({u["code"]: 100 * np.exp(np.cumsum(1.1 * common + rng.normal(0.0001, 0.015, len(idx))))
                             for u in uni}, index=idx), SAMPLE
    try:
        import yfinance as yf
        tick = [t for u in uni for t in u["yf"]]
        raw = yf.download(tick, period=period, interval="1d", auto_adjust=True, progress=False, threads=True)
        close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tick[0]})
        close.index = pd.to_datetime(close.index).tz_localize(None)
        out, miss = {}, []
        for u in uni:
            best = None
            for t in u["yf"]:
                if t in close and close[t].notna().sum() > (0 if best is None else best.notna().sum()):
                    best = close[t]
            if best is None or best.dropna().empty:
                miss.append(u["name"])
            else:
                out[u["code"]] = best
        df = pd.DataFrame(out)
        df = df[df.index.dayofweek < 5].dropna(how="all")
        if complete_only:
            import mcal
            df = mcal.drop_partial(df)
        return df, "야후 파이낸스 (수정주가)" + (f" · 못 받은 종목: {', '.join(miss)}" if miss else "")
    except Exception as e:
        return pd.DataFrame(), f"대장주 시세를 불러오지 못했어요 ({e})"


# ── 한국: 투자자별 순매수 ────────────────────────────────
def load_investor_flows(market: str = "KOSPI", days: int = 60):
    """투자자별 순매수 금액(원). 열: 외국인, 기관, 개인."""
    if demo_mode():
        rng = np.random.default_rng(3 if market == "KOSPI" else 4)
        f, i = rng.normal(-2e11, 6e11, days), rng.normal(5e10, 4e11, days)
        return pd.DataFrame({"외국인": f, "기관": i, "개인": -(f + i)}, index=_bdays(days)), SAMPLE
    cached, note = _kr_cache(f"flows_{market}")
    if cached is not None:
        return cached[["외국인", "기관", "개인"]].tail(days), note
    try:
        from pykrx import stock

        s, e = _krx_dates(days)
        df = stock.get_market_trading_value_by_date(s, e, market)
        keep = {}
        for want, cands in {"외국인": ["외국인합계", "외국인"], "기관": ["기관합계", "기관"], "개인": ["개인"]}.items():
            for c in cands:
                if c in df.columns:
                    keep[want] = df[c]
                    break
        if not keep:
            raise RuntimeError("열 이름을 찾지 못함")
        out = pd.DataFrame(keep).tail(days)
        out.index = pd.to_datetime(out.index)
        return out, "한국거래소 (pykrx)"
    except Exception as e:
        return None, f"투자자별 수급을 불러오지 못했어요 ({e})"


# ── 한국: 시장의 폭 (상승·하락 종목 수) ──────────────────
def load_kr_breadth(market: str = "KOSPI", days: int = 20):
    """날짜별 상승·하락·보합 종목 수. 하루씩 조회해서 시간이 조금 걸려요."""
    if demo_mode():
        rng = np.random.default_rng(5)
        up = rng.integers(200, 700, days)
        down = 900 - up - rng.integers(20, 60, days)
        return pd.DataFrame({"상승": up, "하락": down, "보합": 900 - up - down}, index=_bdays(days)), SAMPLE
    cached, note = _kr_cache("breadth_ALL")
    if cached is not None:
        return cached[["상승", "하락", "보합"]].tail(days), note + " · 코스피·코스닥 전체 업종 합계 (수집한 날부터 쌓여요)"
    try:
        from pykrx import stock

        rows = {}
        d = date.today()
        tries = 0
        while len(rows) < days and tries < days * 2 + 10:
            tries += 1
            if d.weekday() < 5:
                df = stock.get_market_ohlcv(d.strftime("%Y%m%d"), market=market)
                if df is not None and not df.empty and "등락률" in df and df["거래량"].sum() > 0:
                    ch = df["등락률"]
                    rows[pd.Timestamp(d)] = {"상승": int((ch > 0).sum()), "하락": int((ch < 0).sum()),
                                             "보합": int((ch == 0).sum())}
            d -= timedelta(days=1)
        if not rows:
            raise RuntimeError("데이터 없음")
        return pd.DataFrame(rows).T.sort_index(), "한국거래소 (pykrx)"
    except Exception as e:
        return None, f"상승·하락 종목 수를 불러오지 못했어요 ({e})"


# ── 한국: 지수 OHLCV (거래대금) ──────────────────────────
def load_kr_index(name: str = "코스피", days: int = 250):
    """한국 지수의 종가·거래대금(원)."""
    if demo_mode():
        rng = np.random.default_rng(6)
        idx = _bdays(days)
        close = 2500 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, days)))
        val = 1.2e13 * np.exp(rng.normal(0, 0.25, days))
        return pd.DataFrame({"종가": close, "거래대금": val}, index=idx), SAMPLE
    key = {"코스피": "KOSPI", "코스닥": "KOSDAQ"}.get(name, name)
    cached, note = _kr_cache(f"index_{key}")
    if cached is not None and "거래대금" in cached and cached["거래대금"].notna().any():
        return cached.tail(days), note + " · 거래대금은 수집한 날부터 쌓여요"
    try:
        from pykrx import stock

        s, e = _krx_dates(days)
        df = stock.get_index_ohlcv(s, e, KRX_INDEX[name])
        df.index = pd.to_datetime(df.index)
        cols = [c for c in ("종가", "거래대금", "거래량") if c in df]
        return df[cols].tail(days), "한국거래소 (pykrx)"
    except Exception as e:
        return None, f"{name} 거래대금을 불러오지 못했어요 ({e})"


# ── 한국: 업종별 등락 ────────────────────────────────────
def load_kr_sectors(days: int = 20):
    """코스피 업종지수의 기간 등락률(%)."""
    if demo_mode():
        rng = np.random.default_rng(8)
        names = ["전기전자", "운수장비", "화학", "금융업", "의약품", "철강금속", "건설업", "유통업", "통신업", "음식료품", "기계", "보험"]
        return pd.DataFrame({"업종": names, "등락률": rng.normal(0, 4, len(names))}), SAMPLE
    f = KR_DIR / "sectors.csv"
    if f.exists():
        sec = pd.read_csv(f)
        if not sec.empty:
            stamp = pd.read_csv(KR_DIR / "index_KOSPI.csv")["date"].max() if (KR_DIR / "index_KOSPI.csv").exists() else ""
            return sec[["업종", "등락률"]], f"네이버 증권 업종 (GitHub 자동 수집 · {stamp} 하루 등락률)"
    try:
        from pykrx import stock

        s, e = _krx_dates(days)
        df = stock.get_index_price_change(s, e, "KOSPI")
        df = df.reset_index()
        name_col = df.columns[0]
        out = df[[name_col, "등락률"]].rename(columns={name_col: "업종"})
        drop = ("코스피", "코스피 200", "코스피 100", "코스피 50", "코스피 대형주", "코스피 중형주", "코스피 소형주")
        out = out[~out["업종"].isin(drop)]
        return out, "한국거래소 (pykrx)"
    except Exception as e:
        return None, f"한국 업종 등락을 불러오지 못했어요 ({e})"


# ── 한국: PER·PBR ────────────────────────────────────────
def load_kr_deposit() -> tuple[pd.DataFrame | None, str]:
    """고객예탁금·신용잔고·주식형 펀드 (억 원). 금융투자협회 집계(네이버 증권 증시자금동향)."""
    if demo_mode():
        rng = np.random.default_rng(4)
        idx = _bdays(1500)
        dep = 600000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
        cr = 200000 * np.exp(np.cumsum(rng.normal(0, 0.006, len(idx))))
        return pd.DataFrame({"고객예탁금": dep, "신용잔고": cr, "주식형펀드": dep * 3}, index=idx), SAMPLE
    df, note = _kr_cache("deposit")
    return df, note


def load_kr_fundamental(name: str = "코스피", days: int = 1250):
    """지수 PER·PBR·배당수익률."""
    if demo_mode():
        rng = np.random.default_rng(9)
        idx = _bdays(days)
        per = np.clip(12 + np.cumsum(rng.normal(0, 0.08, days)), 7, 25)
        pbr = per / 12
        return pd.DataFrame({"PER": per, "PBR": pbr, "배당수익률": 2 + rng.normal(0, 0.1, days)}, index=idx), SAMPLE
    code = {"코스피": "KOSPI", "코스닥": "KOSDAQ"}.get(name, name)
    cached, note = _kr_cache(f"valuation_{code}")
    if cached is not None and len(cached):
        cols = [c for c in ("PER", "PBR", "추정PER", "배당수익률") if c in cached and cached[c].notna().any()]
        return cached[cols].dropna(how="all"), ("네이버 증권 시가총액 상위 종목으로 계산한 시총가중 PER·PBR "
                                                 f"(적자 기업 제외 · GitHub 자동 수집 · {note.split('·')[-1].strip()})")
    return None, f"{name} PER·PBR 자료가 아직 없어요. GitHub 자동 수집이 다음에 돌면 생겨요"


# ── 한국: VKOSPI ─────────────────────────────────────────
def load_vkospi(days: int = 500):
    """코스피200 변동성지수(VKOSPI). 찾지 못하면 None."""
    if demo_mode():
        rng = np.random.default_rng(10)
        return pd.Series(np.clip(20 + np.cumsum(rng.normal(0, 0.6, days)) * 0.3, 10, 60), index=_bdays(days), name="VKOSPI"), SAMPLE
    cached, note = _kr_cache("vkospi")
    if cached is not None and "VKOSPI" in cached:
        return cached["VKOSPI"].dropna().tail(days).rename("VKOSPI"), note
    try:
        from pykrx import stock

        code = None
        for mkt in ("KRX", "KOSPI", "테마"):
            try:
                for t in stock.get_index_ticker_list(market=mkt):
                    if "변동성" in stock.get_index_ticker_name(t):
                        code = t
                        break
            except Exception:
                continue
            if code:
                break
        if not code:
            raise RuntimeError("VKOSPI 지수 코드를 찾지 못함")
        s, e = _krx_dates(days)
        df = stock.get_index_ohlcv(s, e, code)
        ser = df["종가"].astype(float)
        ser.index = pd.to_datetime(ser.index)
        return ser.rename("VKOSPI"), "한국거래소 (pykrx)"
    except Exception as e:
        return None, f"VKOSPI를 불러오지 못했어요 ({e})"


# ── 저장소 data/ 폴더 파일 ───────────────────────────────
def load_events() -> tuple[pd.DataFrame | None, str]:
    """data/events.csv (열: date, when, title, category, importance, note)."""
    f = DATA_DIR / "events.csv"
    if not f.exists():
        return None, "data/events.csv 파일이 없어요"
    try:
        df = pd.read_csv(f, parse_dates=["date"])
    except Exception:  # 쉼표가 잘못 들어간 줄이 있어도 나머지는 보여줘요
        df = pd.read_csv(f, parse_dates=["date"], engine="python", on_bad_lines="skip")
    return df.sort_values("date"), "공개 일정 보도를 정리한 파일 (data/events.csv)"


def load_event_log() -> tuple[pd.DataFrame | None, str]:
    """data/event_log.csv: 지나간 사건 기록 (열: date, market, title, category, importance, note)."""
    f = DATA_DIR / "event_log.csv"
    if not f.exists():
        return None, "사건 기록 파일이 아직 없어요"
    try:
        df = pd.read_csv(f, parse_dates=["date"])
    except Exception:
        df = pd.read_csv(f, parse_dates=["date"], engine="python", on_bad_lines="skip")
    df = df.sort_values("date")
    return df, "Claude가 매일 정리하는 사건 기록 (data/event_log.csv)"


def load_news_sentiment() -> tuple[pd.DataFrame | None, str]:
    f = DATA_DIR / "news_sentiment.csv"
    if not f.exists():
        return None, ""
    return pd.read_csv(f, parse_dates=["date"]).sort_values("date"), "Claude 뉴스 분위기 점수"


def load_world_brief() -> tuple[list | None, str]:
    """data/world_brief.json — 지역별 세계 동향 한국어 브리핑."""
    f = DATA_DIR / "world_brief.json"
    if not f.exists():
        return None, "data/world_brief.json 파일이 없어요"
    return json.loads(f.read_text(encoding="utf-8")), "뉴스·공식 발표를 조사해 정리한 브리핑 (data/world_brief.json)"


def load_us_reports() -> tuple[list | None, str]:
    """data/us_reports.json — 미국 경제 보고서 한국어 요약."""
    f = DATA_DIR / "us_reports.json"
    if not f.exists():
        return None, "data/us_reports.json 파일이 없어요"
    return json.loads(f.read_text(encoding="utf-8")), "BLS·연준·BEA 등 공식 보고서 요약 (data/us_reports.json)"


# ── 미국 물가: FRED (세인트루이스 연은 공개 통계, 키 없이 CSV로 받기) ─────
def _synthetic_fred() -> dict[str, pd.Series]:
    rng = np.random.default_rng(21)
    m = pd.date_range("2012-01-01", pd.Timestamp.today().normalize() - pd.offsets.MonthBegin(1), freq="MS")
    oil_m = 70 * np.exp(np.cumsum(rng.normal(0, 0.06, len(m))))
    oil_ch = np.r_[0, np.diff(np.log(oil_m))]
    core_mm = 0.0025 + 0.0006 * np.sin(np.arange(len(m)) / 9) + rng.normal(0, 0.0012, len(m))
    head_mm = core_mm + 0.05 * oil_ch + rng.normal(0, 0.0015, len(m))
    d = pd.bdate_range(m[0], pd.Timestamp.today().normalize())
    oil_d = pd.Series(oil_m, index=m).reindex(d, method="ffill") * np.exp(rng.normal(0, 0.01, len(d)))
    be = 2.3 + pd.Series(np.cumsum(rng.normal(0, 0.01, len(d))), index=d) * 0.3
    return {
        "CPIAUCSL": pd.Series(250 * np.exp(np.cumsum(head_mm)), index=m),
        "CPILFESL": pd.Series(255 * np.exp(np.cumsum(core_mm)), index=m),
        "PCEPILFE": pd.Series(110 * np.exp(np.cumsum(core_mm * 0.85)), index=m),
        "T10YIE": be, "T5YIE": be + 0.1,
        "MICH": pd.Series(3 + rng.normal(0, 0.3, len(m)), index=m),
        "DCOILWTICO": oil_d,
        "ICSA": pd.Series(220000 + rng.normal(0, 8000, len(d) // 5), index=d[::5][:len(d) // 5]),
        "UNRATE": pd.Series(4 + np.cumsum(rng.normal(0, 0.05, len(m))) * 0.3, index=m),
        "PAYEMS": pd.Series(150000 + np.cumsum(rng.normal(120, 60, len(m))), index=m),
        "RSAFS": pd.Series(600000 * np.exp(np.cumsum(rng.normal(0.003, 0.006, len(m)))), index=m),
        "INDPRO": pd.Series(100 * np.exp(np.cumsum(rng.normal(0.001, 0.005, len(m)))), index=m),
        "UMCSENT": pd.Series(70 + rng.normal(0, 4, len(m)), index=m),
        "HOUST": pd.Series(1400 + rng.normal(0, 80, len(m)), index=m),
    }


US_DIR = DATA_DIR / "us"


def _synthetic_us(key: str) -> pd.Series:
    rng = np.random.default_rng(abs(hash(key)) % 1000)
    if key.startswith("CLI_"):
        idx = pd.date_range("2016-01-01", periods=130, freq="MS")
        return pd.Series(100 + 1.2 * np.sin(np.arange(130) / 9 + rng.uniform(0, 6)) + rng.normal(0, 0.05, 130).cumsum() * 0.1, index=idx)
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=1500)
    base = {"WALCL_B": 7000, "TGA_B": 800, "RRP_B": 300}.get(key, 100)
    return pd.Series(np.clip(base + rng.normal(0, base * 0.004, 1500).cumsum(), 1, None), index=idx)


def load_us_cache(key: str) -> tuple[pd.Series | None, str]:
    """GitHub Actions(fetch_us.py)가 받아 둔 미국 통계 (data/us/{key}.csv: date, value)."""
    if demo_mode():
        return _synthetic_us(key), SAMPLE
    f = US_DIR / f"{key}.csv"
    if not f.exists():
        return None, ""
    try:
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        s = pd.to_numeric(df["value"], errors="coerce").dropna()
        src = str(df["source"].dropna().iloc[-1]) if "source" in df and df["source"].notna().any() else "공식 통계"
        return s, f"{src} (GitHub 자동 수집 · 마지막 {s.index.max():%Y-%m-%d})"
    except Exception:
        return None, ""


def load_fred(series: list[str]) -> tuple[dict[str, pd.Series], str]:
    """FRED 시계열 여러 개. 실패한 것은 빠져요. (값, 출처 설명)
    FRED는 해외 클라우드 서버에서 막힐 때가 많아서, GitHub이 공식 기관에서 받아 둔 data/us/ 파일을 먼저 읽어요."""
    if demo_mode():
        syn = _synthetic_fred()
        return {k: syn[k] for k in series if k in syn}, SAMPLE
    out, failed = {}, []
    cached = {}
    for sid in series:
        s, _ = load_us_cache(sid)
        if s is not None and len(s):
            cached[sid] = s
    if len(cached) == len(series):
        return cached, "미국 노동통계국·경제분석국·연준·미시간대 공식 자료 (GitHub 자동 수집)"
    series = [x for x in series if x not in cached]
    out.update(cached)
    try:
        import io
        import requests

        for sid in series:
            try:
                r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid},
                                 headers={"User-Agent": "Mozilla/5.0 market-flow"}, timeout=8)
                r.raise_for_status()
                df = pd.read_csv(io.StringIO(r.text))
                date_col = df.columns[0]
                s = pd.to_numeric(df[sid], errors="coerce")
                s.index = pd.to_datetime(df[date_col])
                out[sid] = s.dropna()
            except Exception as e:
                failed.append(sid)
                if "timeout" in type(e).__name__.lower() or "connection" in type(e).__name__.lower():
                    failed += [x for x in series if x not in failed and x not in out]  # 막혀 있으면 나머지는 건너뛰어요
                    break
    except Exception as e:
        failed = series
        note = f"FRED 접속 실패 ({e})"
    if not out:
        syn = _synthetic_fred()
        return {k: syn[k] for k in series if k in syn}, "FRED에 접속하지 못해 샘플 데이터를 표시해요"
    note = "미국 노동통계국·경제분석국·연준 공식 자료" + (" (GitHub 자동 수집 + FRED)" if cached else " (FRED, 세인트루이스 연은)")
    if failed:
        note += f" · 불러오지 못한 항목: {', '.join(failed)}"
    return out, note


# ── 분야별 수급 (data/kr/sector_flows.csv, stock_flows.csv) ─────
SECTOR_NAMES = ["반도체", "2차전지", "에너지·전력", "자동차", "바이오", "금융", "조선", "방산", "인터넷·게임", "철강·화학"]


def load_sector_flows() -> tuple[pd.DataFrame | None, pd.DataFrame | None, str]:
    """(분야 합계 표, 종목별 표, 출처). 단위 원. 분야 합계 열: date, sector, 외국인, 기관, 개인, 등락률."""
    if demo_mode():
        rng = np.random.default_rng(31)
        idx = _bdays(120)
        rows, srows = [], []
        for k, sec in enumerate(SECTOR_NAMES):
            drift = rng.normal(0, 3e10)
            for d in idx:
                fo, ins = rng.normal(drift, 1.2e11), rng.normal(0, 8e10)
                rows.append({"date": d, "sector": sec, "외국인": fo, "기관": ins, "개인": -(fo + ins),
                             "등락률": rng.normal(fo / 1e12, 1.5), "종목수": 4})
            for j in range(3):
                for d in idx[-60:]:
                    fo = rng.normal(drift / 3, 4e10)
                    srows.append({"date": d, "code": f"{k:03d}{j:03d}", "name": f"{sec} 종목{j + 1}", "sector": sec,
                                  "close": 10000 + j * 1000, "외국인": fo, "기관": rng.normal(0, 3e10),
                                  "개인": -fo, "f_hold": 30 + j})
        return pd.DataFrame(rows), pd.DataFrame(srows), SAMPLE
    f1, f2 = KR_DIR / "sector_flows.csv", KR_DIR / "stock_flows.csv"
    if not f1.exists():
        return None, None, "분야별 수급 파일이 아직 없어요 (GitHub 자동 수집이 처음 돌면 생겨요)"
    sec = pd.read_csv(f1, parse_dates=["date"])
    stk = pd.read_csv(f2, parse_dates=["date"], dtype={"code": str}) if f2.exists() else None
    return sec, stk, f"네이버 증권 종목별 매매동향 합산 (GitHub 자동 수집 · 마지막 {sec['date'].max():%Y-%m-%d})"
