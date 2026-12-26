import requests, re, sys
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36","Referer":"https://stock.naver.com/"})
def g(u, n=400, **kw):
    try:
        r=S.get(u,timeout=30,**kw); print(f"### {u[:120]} {r.status_code} len={len(r.content)}"); print(re.sub(r"\s+"," ",r.text[:n])); return r
    except Exception as e: print(f"### {u[:120]} ERR {type(e).__name__}"); return None
try:
    # 1) 네이버 증권 새 사이트의 API 목록 (선물·프로그램 매매)
    eps=set()
    for page in ["https://stock.naver.com/market/stock/kr/deposit","https://stock.naver.com/market/stock/kr/program","https://stock.naver.com/market/stock/kr/investor"]:
        r=S.get(page,timeout=30); t=r.text
        for u in sorted(set(re.findall(r'https://[^"\']+?\.js',t)))[:60]:
            try: c=S.get(u,timeout=20).text
            except Exception: continue
            eps|=set(re.findall(r'["`](/api/domestic/[A-Za-z0-9_/\-{}$.]+)',c))
    print("### ENDPOINTS"); [print("  ",e) for e in sorted(eps)]
    for u in ["https://stock.naver.com/api/domestic/market/trendProgram?startIdx=0&pageSize=3",
              "https://stock.naver.com/api/domestic/market/programTrend?startIdx=0&pageSize=3",
              "https://m.stock.naver.com/api/index/KPI200/trend?pageSize=3",
              "https://m.stock.naver.com/api/futures/FUT/trend?pageSize=3",
              "https://m.stock.naver.com/api/index/FUT/basic"]:
        g(u,500)
    # 2) 수출: 관세청·DBnomics
    g("https://www.customs.go.kr/kcs/na/ntt/selectNttList.do?mi=2891&bbsId=1362",300)
    r=g("https://api.db.nomics.world/v22/search?q=korea%20exports%20monthly&limit=10",100)
    if r is not None and r.status_code==200:
        for d in r.json().get("results",{}).get("docs",[])[:10]: print("  ",d.get("provider_code"),d.get("code"),d.get("name","")[:70],d.get("nb_matching_series"))
    for q in ["IMF/DOT/M.KR.TXG_FOB_USD.W00","OECD/DSD_STES@DF_FINMARK","IMF/IFS/M.KR.TXG_FOB_USD"]:
        r=g(f"https://api.db.nomics.world/v22/series/{q}?observations=1",200)
        if r is not None and r.status_code==200:
            for d in r.json().get("series",{}).get("docs",[])[:3]: print("  ",d["series_code"],d["period"][-1],d["value"][-1])
    # 3) D램 현물가
    r=g("https://www.dramexchange.com/",200)
    if r is not None:
        for m in list(re.finditer(r"DDR[45][^<]{0,40}",r.text))[:12]: print("  DRAM:", re.sub(r"<[^>]+>"," ",r.text[m.start():m.start()+400]).split()[:14])
except Exception as e:
    print("probe error", type(e).__name__, e)
sys.exit(0)
