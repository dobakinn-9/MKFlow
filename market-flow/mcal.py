"""시장 달력: 한국·미국 휴장일, 거래일 계산, 연말 배당락일.

- 과거 거래일은 실제 시세에 찍힌 날짜를 쓰면 되니, 여기서는 '앞으로'의 거래일을 세는 데 써요
  (예: '20거래일 뒤'가 달력으로 며칠인지, 그 사이 휴장·배당락이 끼어 있는지).
- 한국 휴장일: 한국거래소 공지 + 우주항공청 2027년 월력요항 기준. 매년 12월 거래소가 다음 해 일정을 확정하니 그때 고쳐 주세요.
- 미국 휴장일: NYSE 휴장 규칙 (주말에 걸리면 금/월로 옮김).
- 연말 배당락일(한국): 배당기준일이 12월 31일인 회사는 '마지막 거래일의 하루 전 거래일'이 배당락일이에요
  (12/31은 늘 휴장, 결제는 T+2). 2024년 12/27, 2025년 12/29, 2026년 12/29가 이 규칙과 맞아요.
  다만 2024년부터 고배당 대형주 상당수가 배당기준일을 2~3월로 옮겨서, 지수 전체에 주는 영향은 예전보다 작아요.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

KR_HOLIDAYS = {
    # 2026 (남은 휴장일)
    "2026-12-25": "성탄절", "2026-12-31": "연말 휴장",
    # 2027
    "2027-01-01": "신정", "2027-02-08": "설 연휴", "2027-02-09": "설 대체공휴일", "2027-03-01": "삼일절",
    "2027-05-03": "노동절 대체공휴일", "2027-05-05": "어린이날", "2027-05-13": "부처님오신날",
    "2027-07-19": "제헌절 대체공휴일", "2027-08-16": "광복절 대체공휴일",
    "2027-09-14": "추석 연휴", "2027-09-15": "추석", "2027-09-16": "추석 연휴",
    "2027-10-04": "개천절 대체공휴일", "2027-10-11": "한글날 대체공휴일", "2027-12-27": "성탄절 대체공휴일",
    "2027-12-31": "연말 휴장",
}
US_HOLIDAYS = {
    "2026-12-25": "Christmas",
    "2027-01-01": "New Year's Day", "2027-01-18": "MLK Day", "2027-02-15": "Presidents' Day",
    "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth (대체)",
    "2027-07-05": "Independence Day (대체)", "2027-09-06": "Labor Day", "2027-11-25": "Thanksgiving",
    "2027-12-24": "Christmas (대체)",
}
US_HALF_DAYS = {"2026-12-24": "크리스마스이브 조기 마감", "2027-11-26": "추수감사절 다음 날 조기 마감"}
KNOWN_UNTIL = date(2027, 12, 31)


def _mk(market: str) -> str:
    m = market.upper()
    return "KR" if m in ("KR", "KOSPI", "KOSDAQ", "^KS11", "^KQ11") else "US"


def holidays(market: str) -> dict[date, str]:
    src = KR_HOLIDAYS if _mk(market) == "KR" else US_HOLIDAYS
    return {date.fromisoformat(k): v for k, v in src.items()}


def is_open(market: str, d) -> bool:
    d = pd.Timestamp(d).date()
    return d.weekday() < 5 and d not in holidays(market)


def add_trading_days(market: str, start, n: int) -> date:
    """start 다음 거래일부터 세어 n번째 거래일."""
    d = pd.Timestamp(start).date()
    k = 0
    while k < n:
        d += timedelta(days=1)
        if is_open(market, d):
            k += 1
    return d


def trading_days(market: str, start, n: int) -> pd.DatetimeIndex:
    """start 다음부터 n개 거래일 (전망 차트의 미래 날짜용)."""
    out, d = [], pd.Timestamp(start).date()
    while len(out) < n:
        d += timedelta(days=1)
        if is_open(market, d):
            out.append(pd.Timestamp(d))
    return pd.DatetimeIndex(out)


def kr_yearend_exdate(year: int) -> date:
    """배당기준일 12/31인 회사의 배당락일 = 그해 마지막 거래일의 하루 전 거래일."""
    d = date(year, 12, 31)
    while not is_open("KR", d):
        d -= timedelta(days=1)
    d -= timedelta(days=1)
    while not is_open("KR", d):
        d -= timedelta(days=1)
    return d


def kr_yearend_exdate_from_index(idx: pd.DatetimeIndex, year: int) -> pd.Timestamp | None:
    """과거 해의 배당락일: 실제 거래일 목록에서 12월 마지막 거래일의 하루 전."""
    dec = idx[(idx.year == year) & (idx.month == 12)]
    return dec[-2] if len(dec) >= 2 else None


def window_notes(market: str, start, h: int) -> dict:
    """start(마지막 종가일) 다음부터 h거래일 동안 끼어 있는 휴장·배당락 등."""
    mk = _mk(market)
    s = pd.Timestamp(start).date()
    end = add_trading_days(mk, s, h)
    hol = [(d, nm) for d, nm in sorted(holidays(mk).items()) if s < d <= end and d.weekday() < 5]
    notes = []
    if hol:
        notes.append("휴장 " + ", ".join(f"{d.month}/{d.day} {nm}" for d, nm in hol))
    if mk == "KR":
        for y in {s.year, end.year}:
            ex = kr_yearend_exdate(y)
            if s < ex <= end:
                notes.append(f"{ex.month}/{ex.day} 연말 배당락일 — 배당기준일이 12/31인 종목은 배당만큼 내려 시작해요"
                             " (고배당 대형주 상당수는 기준일을 2~3월로 옮겨 지수 영향은 예전보다 작아요)")
    else:
        half = [(date.fromisoformat(k), v) for k, v in US_HALF_DAYS.items() if s < date.fromisoformat(k) <= end]
        if half:
            notes.append(", ".join(f"{d.month}/{d.day} {v}" for d, v in half))
    if end > KNOWN_UNTIL:
        notes.append("2028년 휴장일은 아직 반영 전이라 날짜가 조금 다를 수 있어요")
    return {"due": end.isoformat(), "calendar_days": (end - s).days, "notes": notes}


if __name__ == "__main__":
    for y in (2024, 2025, 2026, 2027):
        print(y, "배당락", kr_yearend_exdate(y) if y >= 2026 else "(과거: 실제 거래일로 계산)")
    print(window_notes("KR", "2026-12-22", 5))
    print(window_notes("KR", "2026-12-22", 20))
    print(window_notes("US", "2026-12-21", 20))


# ── 장중 데이터 걸러내기 ──────────────────────────────────
KR_CLOSE_MIN = 15 * 60 + 50   # 한국 15:30 마감 + 시세 확정 여유
US_CLOSE_MIN = 16 * 60 + 20   # 미국 16:00 마감 + 여유 (조기 마감일도 이 시각이면 충분)


def market_of(ticker: str) -> str:
    t = str(ticker)
    if t in ("^KS11", "^KQ11", "^KS200") or t.endswith((".KS", ".KQ")) or (t.isdigit() and len(t) == 6):
        return "KR"
    return "US"


def last_closed_day(market: str, now=None) -> date:
    """지금 기준으로 종가가 확정된 가장 최근 날짜(그 시장 시간 기준)."""
    tz = "Asia/Seoul" if market == "KR" else "America/New_York"
    now = pd.Timestamp.now(tz=tz) if now is None else pd.Timestamp(now).tz_convert(tz)
    today = now.date()
    cut = KR_CLOSE_MIN if market == "KR" else US_CLOSE_MIN
    if now.hour * 60 + now.minute >= cut:
        return today
    return today - timedelta(days=1)  # 그 전날까지만 확정(주말·휴장이면 어차피 그날 행이 없어요)


def drop_partial(close: pd.DataFrame, now=None) -> pd.DataFrame:
    """아직 장이 끝나지 않은 오늘 행(장중 가격)을 시장별로 지워요. 모델 계산·기록·채점용."""
    if close is None or close.empty:
        return close
    close = close.copy()
    cut = {m: pd.Timestamp(last_closed_day(m, now)) for m in ("KR", "US")}
    for c in close.columns:
        close.loc[close.index > cut[market_of(c)], c] = np.nan
    return close.dropna(how="all")


def was_intraday(market: str, asof, created_utc) -> bool:
    """기록 시각이 그날 그 시장 장중(또는 마감 직후 확정 전)이었는지."""
    try:
        c = pd.Timestamp(created_utc)
        c = c.tz_localize("UTC") if c.tzinfo is None else c
    except Exception:
        return False
    tz = "Asia/Seoul" if market == "KR" else "America/New_York"
    loc = c.tz_convert(tz)
    if loc.date() != pd.Timestamp(asof).date():
        return False
    mins = loc.hour * 60 + loc.minute
    start = 9 * 60 if market == "KR" else 9 * 60 + 30
    return start <= mins < (KR_CLOSE_MIN if market == "KR" else US_CLOSE_MIN)
