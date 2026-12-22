"""대장주 재무제표·가치 지표 수집 → data/fundamentals.json (GitHub Actions가 매일 실행).

- 한국: 네이버 증권(연간 재무: 매출·영업이익·순이익·ROE·부채비율·EPS·BPS / 현재: PER·PBR·추정PER·배당)
        실패하면 야후 파이낸스로 대신 받아요.
- 미국: 야후 파이낸스(연간 손익·재무상태표, 현재 PER·PBR·예상 EPS 등)
- 과거 가치 밴드: 각 연도 말 주가 ÷ 그해 EPS(=그해 PER), ÷ BPS(=그해 PBR)
- 이익 추정치 변화(한국·미국 모두 야후): 올해·내년 예상 EPS의 지금 값과 7·30·60·90일 전 값, 30일간 올린/내린 증권사 수
  → 날마다 data/revisions_hist.csv 에 한 줄씩 쌓아요 (종합 확률의 '이익 수정' 전문가가 씀)
- 배당: 다음 배당락 예상일·금액·배당률 (한국 연말 배당은 작년 연말 배당 기준 예상)
직접 실행:  cd market-flow && python fetch_fund.py
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

import data as dt

OUT = dt.DATA_DIR / "fundamentals.json"
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
                  "Referer": "https://m.stock.naver.com/"})
log: list[str] = []


def say(m):
    print(m, flush=True)
    log.append(m)


def num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return None if (isinstance(x, float) and np.isnan(x)) else float(x)
    s = re.sub(r"[^0-9.\-]", "", str(x).replace(",", ""))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


# ── 네이버 (한국) ─────────────────────────────────────────
NAVER_ROWS = {  # 네이버 항목 이름 → 우리 키
    "매출액": "revenue", "영업이익": "op_income", "당기순이익": "net_income", "영업이익률": "op_margin",
    "순이익률": "net_margin", "ROE": "roe", "부채비율": "debt_ratio", "EPS": "eps", "BPS": "bps", "PER": "per",
    "PBR": "pbr", "주당배당금": "dps", "시가배당률": "div_yield",
}


def naver_annual(code: str) -> list[dict]:
    r = S.get(f"https://m.stock.naver.com/api/stock/{code}/finance/annual", timeout=20)
    js = r.json()
    fi = js.get("financeInfo") or js
    titles = fi.get("trTitleList") or []
    rows = fi.get("rowList") or []
    years = []
    for t in titles:
        key = t.get("key")
        is_est = str(t.get("isConsensus", "N")).upper() == "Y" or "E" in str(t.get("title", ""))
        years.append((key, str(t.get("title", key)).strip(". "), is_est))
    out = {k: {"year": ttl, "estimate": est} for k, ttl, est in years}
    for row in rows:
        title = str(row.get("title", "")).strip()
        clean = re.sub(r"\s|\(.*?\)", "", title)
        key = NAVER_ROWS.get(clean) or next((v for k, v in sorted(NAVER_ROWS.items(), key=lambda kv: -len(kv[0]))
                                             if clean.startswith(k)), None)
        if not key:
            continue
        cols = row.get("columns") or {}
        for k in out:
            c = cols.get(k) or {}
            out[k][key] = num(c.get("value"))
    return [out[k] for k, _, _ in years if len(out[k]) > 2]


def naver_now(code: str) -> dict:
    r = S.get(f"https://m.stock.naver.com/api/stock/{code}/integration", timeout=20)
    vals = {i.get("code"): i.get("value") for i in r.json().get("totalInfos", [])}
    return {"per": num(vals.get("per")), "pbr": num(vals.get("pbr")), "fper": num(vals.get("cnsPer")),
            "eps": num(vals.get("eps")), "feps": num(vals.get("cnsEps")), "bps": num(vals.get("bps")),
            "div_yield": num(vals.get("dividendYieldRatio")), "mcap_text": vals.get("marketValue")}


# ── 야후 (미국, 한국 대체) ────────────────────────────────
def yahoo(tick: str) -> tuple[dict, list[dict]]:
    import yfinance as yf
    t = yf.Ticker(tick)
    info = t.info or {}
    now = {"per": info.get("trailingPE"), "fper": info.get("forwardPE"), "pbr": info.get("priceToBook"),
           "eps": info.get("trailingEps"), "feps": info.get("forwardEps"), "bps": info.get("bookValue"),
           "roe": (info.get("returnOnEquity") or 0) * 100 if info.get("returnOnEquity") is not None else None,
           "div_yield": (info.get("dividendYield") * (1 if (info.get("dividendYield") or 0) > 0.3 else 100))
           if info.get("dividendYield") else None,
           "op_margin": (info.get("operatingMargins") or 0) * 100 if info.get("operatingMargins") is not None else None,
           "rev_growth": (info.get("revenueGrowth") or 0) * 100 if info.get("revenueGrowth") is not None else None,
           "mcap": info.get("marketCap"), "currency": info.get("currency"),
           "fx_mismatch": bool(info.get("financialCurrency") and info.get("currency")
                               and info.get("financialCurrency") != info.get("currency"))}
    inc, bal = t.income_stmt, t.balance_sheet
    ann = []
    scale = 1e8 if (info.get("currency") == "KRW") else 1e6  # 한국 억 원, 미국 백만 달러
    for col in (inc.columns if inc is not None else []):
        def g(df, *names):
            for n in names:
                if df is not None and n in df.index and col in df.columns and pd.notna(df.loc[n, col]):
                    return float(df.loc[n, col])
            return None
        rev, op, ni = g(inc, "Total Revenue"), g(inc, "Operating Income", "EBIT"), g(inc, "Net Income Common Stockholders", "Net Income")
        eq = g(bal, "Stockholders Equity", "Common Stock Equity")
        debt = g(bal, "Total Liabilities Net Minority Interest")
        sh = g(bal, "Ordinary Shares Number", "Share Issued")
        eps = g(inc, "Diluted EPS", "Basic EPS")
        ann.append({"year": str(pd.Timestamp(col).year), "estimate": False,
                    "revenue": rev / scale if rev else None, "op_income": op / scale if op else None,
                    "net_income": ni / scale if ni else None,
                    "op_margin": op / rev * 100 if (op and rev) else None, "net_margin": ni / rev * 100 if (ni and rev) else None,
                    "roe": ni / eq * 100 if (ni and eq) else None, "debt_ratio": debt / eq * 100 if (debt and eq) else None,
                    "eps": eps, "bps": eq / sh if (eq and sh) else None})
    ann = sorted(ann, key=lambda x: x["year"])
    return now, ann


HIST = dt.DATA_DIR / "revisions_hist.csv"


def _f(x):
    try:
        x = float(x)
        return None if np.isnan(x) else x
    except (TypeError, ValueError):
        return None


def yahoo_extra(tick: str, price: float | None, market: str) -> tuple[dict | None, dict | None]:
    """이익 추정치 변화와 배당 일정."""
    import yfinance as yf
    import mcal
    t = yf.Ticker(tick)
    rev = None
    try:
        tr = t.eps_trend
        rv = t.eps_revisions
        if tr is not None and len(tr):
            rev = {}
            for per, key in (("0y", "fy1"), ("+1y", "fy2")):
                if per not in tr.index:
                    continue
                r = tr.loc[per]
                cur, d7, d30, d90 = (_f(r.get(c)) for c in ("current", "7daysAgo", "30daysAgo", "90daysAgo"))
                one = {"cur": cur, "d7": d7, "d30": d30, "d60": _f(r.get("60daysAgo")), "d90": d90}
                if cur and d30 and d30 > 0:
                    one["ch30"] = (cur / d30 - 1) * 100
                if cur and d90 and d90 > 0:
                    one["ch90"] = (cur / d90 - 1) * 100
                if rv is not None and per in rv.index:
                    one["up30"] = _f(rv.loc[per].get("upLast30days"))
                    one["down30"] = _f(rv.loc[per].get("downLast30days"))
                rev[key] = one
            rev = rev or None
    except Exception as e:
        say(f"  · {tick} 이익 추정치 없음: {type(e).__name__}")
    div = None
    try:
        today = pd.Timestamp.today().normalize()
        hist = t.dividends
        hist.index = pd.to_datetime(hist.index).tz_localize(None)
        last_year = hist[hist.index >= today - pd.DateOffset(days=400)]
        cal = t.calendar or {}
        nx = cal.get("Ex-Dividend Date")
        nx = pd.Timestamp(nx) if nx else None
        if nx is not None and nx >= today:
            amt = float(last_year.iloc[-1]) if len(last_year) else None
            div = {"next_ex": str(nx.date()), "amount": amt, "basis": "회사 일정"}
        elif market == "KR":
            ex = pd.Timestamp(mcal.kr_yearend_exdate(today.year))
            dec = last_year[(last_year.index.month == 12) & (last_year.index.day >= 20)]
            if ex >= today and len(dec):
                div = {"next_ex": str(ex.date()), "amount": float(dec.iloc[-1]), "basis": "작년 연말 배당 기준 예상"}
        if div and price and div.get("amount"):
            div["yield"] = div["amount"] / price * 100
        if len(last_year):
            div = div or {}
            div["trailing"] = float(last_year.sum())
            div["count"] = int(len(last_year))
    except Exception as e:
        say(f"  · {tick} 배당 정보 없음: {type(e).__name__}")
    return rev, div


def save_history(res: dict):
    today = pd.Timestamp.now(tz="Asia/Seoul").strftime("%Y-%m-%d")
    rows = []
    for code, r in res.items():
        if code.startswith("_") or not r.get("revision"):
            continue
        for key, v in r["revision"].items():
            rows.append({"date": today, "code": code, "market": r["market"], "period": key, "cur": v.get("cur"),
                         "d30": v.get("d30"), "ch30": v.get("ch30"), "up30": v.get("up30"), "down30": v.get("down30")})
    if not rows:
        return
    new = pd.DataFrame(rows)
    old = pd.read_csv(HIST, dtype={"code": str}) if HIST.exists() else pd.DataFrame(columns=new.columns)
    old = old[old["date"] != today]
    pd.concat([old, new], ignore_index=True).sort_values(["date", "market", "code", "period"]).to_csv(HIST, index=False)
    say(f"이익 추정치 기록 {new['code'].nunique()}종목 ({today})")


def year_end_prices(tick_list: list[str]) -> dict[str, pd.Series]:
    import yfinance as yf
    raw = yf.download(tick_list, period="7y", interval="1mo", auto_adjust=False, progress=False, threads=True)
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": tick_list[0]})
    out = {}
    for t in tick_list:
        if t in close:
            s = close[t].dropna()
            out[t] = s.groupby(s.index.year).last()
    return out


def bands(ann: list[dict], ye: pd.Series | None) -> list[dict]:
    """그해 말 주가 ÷ EPS·BPS = 과거 PER·PBR."""
    out = []
    if ye is None or ye.empty:
        return out
    for a in ann:
        if a.get("estimate"):
            continue
        y = int(re.sub(r"\D", "", str(a["year"]))[:4] or 0)
        if y in ye.index:
            px = float(ye.loc[y])
            out.append({"year": y, "price": px,
                        "per": px / a["eps"] if a.get("eps") and a["eps"] > 0 else None,
                        "pbr": px / a["bps"] if a.get("bps") and a["bps"] > 0 else None})
    return out


def main():
    uni = dt.leader_universe()
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    res = {}
    ytick = {u["code"]: (u["yf"][0] if u["market"] == "US" else None) for u in uni}
    # 한국 종목의 야후 티커(.KS/.KQ) 찾기: 대장주 시세에서 쓰는 방식과 같아요
    lp, _ = dt.load_leader_prices("1mo")
    for u in uni:
        if u["market"] == "KR":
            ytick[u["code"]] = next((t for t in u["yf"]), u["yf"][0])
    ye = year_end_prices([t for t in {*ytick.values(), *[x for u in uni for x in u["yf"]]} if t])
    shown = False
    for u in uni:
        code, rec = u["code"], {"name": u["name"], "market": u["market"], "sector": u["sector"]}
        try:
            if u["market"] == "KR":
                try:
                    ann = naver_annual(code)
                    now = naver_now(code)
                    if not shown:
                        say(f"  네이버 연간 재무 예시 {u['name']}: {json.dumps(ann[-2:] if ann else ann, ensure_ascii=False)[:600]}")
                        shown = True
                    if not ann:
                        raise RuntimeError("네이버 연간 재무 없음")
                    rec["source"] = "네이버 증권"
                    rec["unit"] = "억 원"
                    # ROE·영업이익률이 비어 있으면 계산
                    for a in ann:
                        if a.get("op_margin") is None and a.get("op_income") and a.get("revenue"):
                            a["op_margin"] = a["op_income"] / a["revenue"] * 100
                    last = [a for a in ann if not a.get("estimate")]
                    now["roe"] = last[-1].get("roe") if last else None
                    now["op_margin"] = last[-1].get("op_margin") if last else None
                    ye_s = next((ye[t] for t in u["yf"] if t in ye and len(ye[t])), None)
                except Exception as e:
                    say(f"  · {u['name']}: 네이버 실패({type(e).__name__}: {str(e)[:80]}) → 야후")
                    for t in u["yf"]:
                        now, ann = yahoo(t)
                        if ann:
                            break
                    rec["source"], rec["unit"] = "야후 파이낸스", "억 원"
                    ye_s = ye.get(t)
            else:
                now, ann = yahoo(u["yf"][0])
                rec["source"], rec["unit"] = "야후 파이낸스", "백만 달러"
                ye_s = ye.get(u["yf"][0])
            rec["now"] = {k: (None if v is None or (isinstance(v, float) and np.isnan(v)) else v) for k, v in now.items()}
            try:
                px_now = float(lp[code].dropna().iloc[-1]) if code in lp else None
            except Exception:
                px_now = None
            for t in u["yf"]:
                rev, div = yahoo_extra(t, px_now, u["market"])
                if rev or div:
                    break
            rec["revision"], rec["dividend"] = rev, div
            rec["annual"] = ann
            rec["bands"] = bands(ann, ye_s)
            res[code] = rec
        except Exception as e:
            say(f"  ✗ {u['name']}: {type(e).__name__}: {str(e)[:120]}")
            if code in old:
                res[code] = old[code]  # 실패하면 어제 값을 유지
        time.sleep(0.2)
    res["_meta"] = {"updated_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                    "count": len([k for k in res if not k.startswith("_")]), "log": log[-40:]}
    save_history(res)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    say(f"재무 수집 {res['_meta']['count']}/{len(uni)}종목")


if __name__ == "__main__":
    main()
