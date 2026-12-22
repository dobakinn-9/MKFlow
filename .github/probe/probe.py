import requests, re
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36","Referer":"https://stock.naver.com/market/stock/kr/deposit"})
t=S.get("https://stock.naver.com/market/stock/kr/deposit",timeout=20).text
js=sorted(set(re.findall(r'https://[^"\']+?\.js',t)))
print("## n js",len(js))
seen=set()
for u in js:
    try: c=S.get(u,timeout=20).text
    except Exception: continue
    for m in re.finditer(r'[Dd]eposit',c):
        s=c[max(0,m.start()-200):m.start()+200]
        if ('/' in s) and s not in seen and ('api' in s.lower() or 'fetch' in s or 'url' in s.lower()):
            seen.add(s); print("##",u[-40:],re.sub(r"\s+"," ",s))
    if len(seen)>25: break
