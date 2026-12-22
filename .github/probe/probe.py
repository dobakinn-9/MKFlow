import requests, re
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36"})
t=S.get("https://finance.naver.com/sise/sise_deposit.naver",timeout=20).text
for kw in ["신용","예탁","credit","deposit"]:
    for m in list(re.finditer(kw,t))[:4]:
        print("##",kw, re.sub(r"\s+"," ",t[max(0,m.start()-300):m.start()+500])); print()
print("## apis", sorted(set(re.findall(r'https?://[a-zA-Z0-9.\-]+/[^"\' ]{0,80}api[^"\' ]{0,80}',t)))[:40])
print("## paths", sorted(set(re.findall(r'"/api/[^"]{0,120}"',t)))[:40])
for u in ["https://finance.naver.com/api/sise/deposit","https://m.stock.naver.com/front-api/marketIndex/deposit","https://m.stock.naver.com/api/home/deposit","https://api.stock.naver.com/marketindex/deposit"]:
    try: r=S.get(u,timeout=15); print("##",u,r.status_code,r.text[:300])
    except Exception as e: print(u,e)
