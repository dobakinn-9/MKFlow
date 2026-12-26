import requests, re, sys, json
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36","Referer":"https://stock.naver.com/"})
def g(u, n=400, **kw):
    try:
        r=S.get(u,timeout=30,**kw); print(f"### {u[:140]} {r.status_code} len={len(r.content)}"); print(re.sub(r"\s+"," ",r.text[:n])); return r
    except Exception as e: print(f"### {u[:120]} ERR {type(e).__name__}"); return None
try:
    # 프로그램 매매 API 매개변수 찾기
    t=S.get("https://stock.naver.com/market/stock/kr/deposit",timeout=30).text
    js=sorted(set(re.findall(r'https://[^"\']+?\.js',t)))
    found=0
    for u in js:
        try: c=S.get(u,timeout=20).text
        except Exception: continue
        for m in re.finditer(r'trendProgram|tradeType|krxMarketType|periodType|trendInvestor|futures',c):
            seg=c[max(0,m.start()-250):m.start()+250]
            if found<14: print("JS", u[-30:], re.sub(r"\s+"," ",seg)); found+=1
    for tt in ["ALL","ARBITRAGE","NON_ARBITRAGE"]:
        for mk in ["KOSPI","kospi"]:
            g(f"https://stock.naver.com/api/domestic/market/trendProgram?startIdx=0&pageSize=3&tradeType={tt}&krxMarketType={mk}&bizdate=20261224&periodType=DAY",300)
    for u in ["https://m.stock.naver.com/api/index/FUT/trend","https://m.stock.naver.com/api/index/FUT/trend?pageSize=5","https://m.stock.naver.com/api/index/KPI200/trend?pageSize=5&page=2",
              "https://m.stock.naver.com/api/index/KOSPI/trend?bizdate=20261201","https://m.stock.naver.com/api/index/FUT/investorTrend"]:
        g(u,300)
    # 관세청 수출입 현황 게시판
    r=S.get("https://www.customs.go.kr/kcs/na/ntt/selectNttList.do?mi=2891&bbsId=1362",timeout=30)
    tt=r.text
    items=re.findall(r'(selectNttInfo\.do[^"\']+|fn_detail\([^)]*\)|nttSn=\d+)[^<]{0,200}</?[^>]*>([^<]{5,80})',tt)[:15]
    print("### customs items"); [print("  ",a[:90],"|",b.strip()) for a,b in items]
    titles=re.findall(r'>([^<>]*수출입[^<>]{0,60})<',tt)[:15]; print("  titles:",titles)
    links=re.findall(r'href="([^"]*nttSn=\d+[^"]*)"',tt)[:5]; print("  links:",links)
    if links:
        u=links[0].replace("&amp;","&"); u=u if u.startswith("http") else "https://www.customs.go.kr"+u
        d=S.get(u,timeout=30).text; body=re.sub(r"<[^>]+>"," ",d); body=re.sub(r"\s+"," ",body)
        i=body.find("수출"); print("  DETAIL:", body[i:i+900])
    # D램 표 구조
    r=S.get("https://www.dramexchange.com/",timeout=30); h=r.text
    i=h.find("DRAM Spot Price"); print("### dram header:", re.sub(r"\s+"," ",re.sub(r"<[^>]+>","|",h[i:i+2500]))[:1500])
    m=re.search(r"Last Update[^<]{0,80}",h); print("  update:", m.group(0) if m else None)
except Exception as e:
    print("probe error", type(e).__name__, e)
sys.exit(0)
