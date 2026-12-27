"""급락 위험 모델을 매일 미리 계산해 data/crash.json 에 저장해요 (화면에서 몇 분씩 기다리지 않게)."""
import json
from datetime import datetime, timezone

import pandas as pd

import ai_extra as ax
import analysis as an
import data as dt
import ensemble as en

OUT = dt.DATA_DIR / "crash.json"


def compute(prices: pd.DataFrame, t: str, flows) -> dict:
    r = ax.crash_risk(prices, t, an.flow_score(an.build_factors(prices, t)), flows)
    if not r.get("ok"):
        return r
    # 합격 기준: 최근 5년 브라이어가 '그때까지의 급락 비율'보다 90% 신뢰로 좋을 것 (변동성 예측과 같은 기준)
    h = r["hist"]
    base = h["y"].expanding(min_periods=100).mean().shift(5)
    m = h.index >= h.index[-1] - pd.DateOffset(years=5)
    r["skill"] = en.skill(h["prob"][m], base[m], h["y"][m], 5)
    r["passed"] = r["skill"].get("verdict") == "예측력 있음"
    near = h[m & h["prob"].between(r["prob"] * 0.67, r["prob"] * 1.5)]
    r["near_rate"], r["near_n"] = (float(near["y"].mean()), int(len(near))) if len(near) >= 50 else (None, 0)
    return r


def main():
    prices, _, note = dt.load_prices("10y", complete_only=True)
    if "샘플" in note and not dt.demo_mode():
        raise SystemExit(f"실제 시세를 불러오지 못해 건너뛰어요: {note}")
    # 새 시세·수급이 없으면 다시 계산하지 않아요 (한 번에 7분쯤 걸려요)
    stamp = str(prices.index[-1].date())
    for mk in ("KOSPI", "KOSDAQ"):
        f = dt.DATA_DIR / "kr" / f"flows_{mk}.csv"
        stamp += "|" + (str(pd.read_csv(f)["date"].max()) if f.exists() else "-")
    try:
        if json.loads(OUT.read_text(encoding="utf-8")).get("stamp") == stamp:
            print("CRASH 새 자료가 없어 건너뛰어요", stamp)
            return
    except Exception:
        pass
    out = {}
    for t, mk in (("^KS11", "KOSPI"), ("^KQ11", "KOSDAQ"), ("^GSPC", None)):
        fl = None
        if mk and (dt.DATA_DIR / "kr" / f"flows_{mk}.csv").exists():
            fl = pd.read_csv(dt.DATA_DIR / "kr" / f"flows_{mk}.csv", parse_dates=["date"]).set_index("date")
        r = compute(prices, t, fl)
        if not r.get("ok"):
            print("CRASH", t, r.get("reason"))
            continue
        h = r["hist"].tail(260)
        r["hist"] = {"date": [str(d.date()) for d in h.index], "prob": h["prob"].round(4).tolist(), "y": h["y"].tolist()}
        r["contrib"] = r["contrib"].head(12).to_dict("list")
        r["asof"] = str(pd.Timestamp(r["asof"]).date())
        out[t] = r
        k = r["skill"]
        print("CRASH", t, r["asof"], f"{r['prob'] * 100:.1f}% {r['level']} {k['verdict']} {k['gain'] * 1000:+.1f} near {r['near_rate']} {r['near_n']}")
    if len(out) == 3:
        OUT.write_text(json.dumps({"updated_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"), "stamp": stamp, "targets": out},
                                  ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
