import sys, re, html as H, requests
sys.path.insert(0, "market-flow")
import fetch_kr as f
import pandas as pd
e = pd.read_csv("market-flow/data/kr/exports.csv")
S = requests.Session(); S.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
try:
    for mo in ["2019-02", "2020-01", "2017-02", "2026-07"]:
        u = e[e.month == mo]["url"].iloc[0]
        r = S.get(u, timeout=40); v = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S)
        body = H.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", v)))
        print("###", mo, f._parse_export(body))
        i = body.find("수출입 동향 담당자"); k = body.find("81 ", i)
        print(repr(body[k:k + 300]))
        pdf = f._pdf_text(S, r.text); print("  pdf len", len(pdf), f._parse_export(re.sub(r"\s+", " ", pdf)) if pdf else None)
        print("  attach hrefs", re.findall(r'href="(/attach/[^"]+)"', r.text)[:3])
except Exception as ex:
    import traceback; traceback.print_exc()
sys.exit(0)
