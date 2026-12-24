import requests, re, time, io
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
def show(name,url,n=600,**kw):
    t0=time.time()
    try:
        r=S.get(url,timeout=40,**kw); t=r.content[:200000].decode("utf-8","replace")
        print(f"### {name} {r.status_code} {time.time()-t0:.1f}s len={len(r.content)}"); print(re.sub(r"\s+"," ",t)[:n]); return r
    except Exception as e: print(f"### {name} ERR {type(e).__name__} {e}"[:300])
show("dol ar539","https://oui.doleta.gov/unemploy/csv/ar539.csv",300)
show("dol claims page","https://oui.doleta.gov/unemploy/claims.asp",300)
show("dol wkclaims","https://www.dol.gov/ui/data.pdf",200)
r=show("eia demo","https://api.eia.gov/v2/seriesid/PET.RWTC.D?api_key=DEMO_KEY",300)
show("eia leaf","https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=RWTC&f=D",300)
r=show("h41 current","https://www.federalreserve.gov/releases/h41/current/h41.htm",200)
if r is not None and r.status_code==200:
    t=r.text
    for m in list(re.finditer(r"Total assets",t))[:3]: print("  TA:", re.sub(r"<[^>]+>"," ",t[m.start():m.start()+700]).split()[:30])
    m=re.search(r"Week ended[^<]{0,80}|(January|February|March|April|May|June|July|August|September|October|November|December) \d+, 20\d\d",t); print("  date:", m.group(0) if m else None)
r=show("g17 ip_sa","https://www.federalreserve.gov/releases/g17/ipdisk/ip_sa.txt",300)
if r is not None and r.status_code==200:
    for ln in r.text.splitlines():
        if ln.startswith("B50001"): last=ln
    print("  B50001 last:", last[:200])
r=show("bea nipa register","https://apps.bea.gov/national/Release/TXT/SeriesRegister.txt",200)
if r is not None and r.status_code==200:
    for ln in r.text.splitlines():
        if "excluding food and energy" in ln.lower() and "price index" in ln.lower(): print("  REG:", ln[:220])
r=show("bea nipa M","https://apps.bea.gov/national/Release/TXT/NipaDataM.txt",200)
if r is not None and r.status_code==200:
    for code in ["DPCCRG","DPCERG"]:
        ls=[l for l in r.text.splitlines() if l.startswith(code)]
        print("  ",code, ls[-2:] if ls else None)
show("dbn pce","https://api.db.nomics.world/v22/series/BEA/NIPA-T20804/DPCCRG-M?observations=1",300)
