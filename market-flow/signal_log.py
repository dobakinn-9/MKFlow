"""대장주 전체 신호를 날마다 기록하고 20거래일 뒤 채점해요 → data/leader_signals.csv

초과 성과(ex20) = 그 종목의 20거래일 수익률 − 같은 날 같은 시장 대장주 평균 (수정주가, 마감 종가 기준).
"""
import numpy as np
import pandas as pd

import data as dt

OUT = dt.DATA_DIR / "leader_signals.csv"
COLS = ["asof", "market", "code", "name", "signal", "total", "ex20"]


def main():
    from views import leaders as ld
    latest = ld.load_latest()
    if latest is None or latest.empty:
        raise SystemExit("대장주 예측 파일이 없어요")
    rows = []
    for m in ("KR", "US"):
        t = ld.build_table(latest, m)
        if len(t):
            rows.append(t[["asof", "market", "code", "name", "signal", "total"]])
    new = pd.concat(rows, ignore_index=True)
    new["ex20"] = np.nan
    log = pd.read_csv(OUT, dtype={"code": str}) if OUT.exists() else pd.DataFrame(columns=COLS)
    key = set(zip(new["asof"], new["code"]))
    log = log[[(a, c) not in key for a, c in zip(log["asof"], log["code"])]]
    log = pd.concat([log, new], ignore_index=True)[COLS] if len(log) else new[COLS]
    todo = log[log["ex20"].isna()]
    if (pd.Timestamp.today() - pd.to_datetime(todo["asof"]).min()).days >= 27:
        lp, _ = dt.load_leader_prices("1y", complete_only=True)
        for (day, m), g in todo.groupby(["asof", "market"]):
            ret = {}
            for i, c in g["code"].items():
                s = lp[c].dropna() if c in lp else pd.Series(dtype=float)
                a, b = s[s.index <= pd.Timestamp(day)], s[s.index > pd.Timestamp(day)]
                if len(a) and len(b) >= 20:
                    ret[i] = (float(b.iloc[19]) / float(a.iloc[-1]) - 1) * 100
            if len(ret) >= max(5, len(g) * 0.7):
                avg = np.mean(list(ret.values()))
                for i, v in ret.items():
                    log.loc[i, "ex20"] = round(v - avg, 3)
    log.sort_values(["asof", "market", "code"]).to_csv(OUT, index=False)
    print("SIGNALS", len(new), new.groupby(["market", "signal"]).size().to_dict(), "누적", len(log), "채점", int(log["ex20"].notna().sum()))


if __name__ == "__main__":
    main()
