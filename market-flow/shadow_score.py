"""대장주 점수 '새 방식' 시험 기록 (한국 종목). 앱과 매매에는 쓰이지 않고 기록만 해요.

기존 방식: 종목 점수가 있으면 그 값, 없으면 분야 점수. +1 이상이면 매수 후보.
새 방식  : 뉴스 부분 + 이익 부분. +1.0 이상이면 매수 후보.
  뉴스 부분 = 종목 점수(-2~+2). 종목 점수가 없으면 분야 점수의 절반(같은 분야라고 모두 좋은 건 아니라서)
  이익 부분 = 증권사 예상 EPS 변화(-1~+1): 최근 30일 변화율(3%면 만점) 절반 + 올린/내린 곳 비율 절반
              자료가 없으면 0. 점수를 매기는 날보다 앞선 날짜의 자료만 써요.
비교가 끝날 때까지 이 계산식은 바꾸지 않아요(2026-12-28 확정).

결과: data/leader_shadow.csv (날짜·종목마다 한 줄, 이미 기록한 날짜는 다시 쓰지 않음)
  src: live = 그날 아침 기록, backfill = 2026-12-28에 그날 아침 자료로 되살려 계산
"""
import ast
import csv
import datetime as dt
import json
from pathlib import Path

BASE = Path(__file__).parent
OUT = BASE / "data" / "leader_shadow.csv"
COLS = ["date", "code", "name", "sector", "old_score", "news", "earnings", "new_score", "old_buy", "new_buy", "src"]
BUY_AT = 1.0


def clip(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def kr_leaders():
    """config.py 를 실행하지 않고 KR_LEADERS 만 읽어요."""
    for node in ast.parse((BASE / "config.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "KR_LEADERS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("config.py 에서 KR_LEADERS 를 찾지 못했어요.")


def earnings_part(rows):
    """한 종목의 fy1·fy2 줄 -> -1~+1. 자료가 없으면 0."""
    vals = []
    for r in rows:
        parts = []
        if r["ch30"]:
            parts.append(clip(float(r["ch30"]) / 3.0))
        up, down = float(r["up30"] or 0), float(r["down30"] or 0)
        if up + down > 0:
            parts.append((up - down) / (up + down))
        if parts:
            vals.append(sum(parts) / 2)
    return clip(sum(vals) / len(vals)) if vals else 0.0


def score(views, revisions, day, src):
    prior = [r["date"] for r in revisions if r["market"] == "KR" and r["date"] < day]
    rev = {}
    if prior:
        latest = max(prior)
        for r in revisions:
            if r["market"] == "KR" and r["date"] == latest:
                rev.setdefault(r["code"], []).append(r)
    out = []
    for sector, stocks in kr_leaders().items():
        st = int(views["kr_sectors"].get(sector, {}).get("tone", 0))
        for code, name in stocks.items():
            own = views["stocks"].get(code)
            old = int(own["tone"]) if own else st
            news = float(old) if own else st / 2
            earn = round(earnings_part(rev.get(code, [])), 2)
            new = round(news + earn, 2)
            out.append([day, code, name, sector, old, news, earn, new, int(old >= 1), int(new >= BUY_AT), src])
    return out


def append(rows):
    is_new, done = not OUT.exists(), set()
    if not is_new:
        with OUT.open(encoding="utf-8") as f:
            done = {r["date"] for r in csv.DictReader(f)}
    rows = [r for r in rows if r[0] not in done]
    if rows:
        with OUT.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            if is_new:
                w.writerow(COLS)
            w.writerows(rows)
    return len(rows)


def main():
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date().isoformat()
    views = json.loads((BASE / "data" / "leader_views.json").read_text(encoding="utf-8"))
    if views["asof"] != today:
        return print(f"대장주 점수가 아직 오늘 것이 아니에요(asof {views['asof']}). 기록하지 않아요.")
    with (BASE / "data" / "revisions_hist.csv").open(encoding="utf-8") as f:
        revisions = list(csv.DictReader(f))
    print(f"{today}: {append(score(views, revisions, today, 'live'))}줄 기록")


if __name__ == "__main__":
    main()
