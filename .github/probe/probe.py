import requests, re, json
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
def g(u,**kw):
    try: r=S.get(u,timeout=60,**kw); print("###",u[:110],r.status_code,len(r.content)); return r
    except Exception as e: print("###",u[:110],"ERR",e)
r=g("https://www.federalreserve.gov/releases/g17/ipdisk/ip_sa.txt")
if r is not None: 
    ls=r.text.splitlines(); print(ls[:3]); print([l[:160] for l in ls if "B50001" in l][-2:])
for u in ["https://apps.bea.gov/national/Release/TXT/SeriesRegister.txt","https://apps.bea.gov/national/Release/TXT/NipaDataM.txt"]:
    r=g(u)
    if r is not None and r.status_code==200:
        t=r.text; ls=t.splitlines(); print(ls[:2])
        if "Register" in u: print([l[:200] for l in ls if "food and energy" in l.lower()][:6])
        else:
            for c in ["DPCCRG","DPCERG","DPCCRC"]: print(c,[l for l in ls if l.startswith(c)][-2:])
for q in ["initial claims","unemployment insurance weekly","WTI spot"]:
    r=g("https://api.db.nomics.world/v22/search",params={"q":q,"limit":8})
    if r is not None and r.status_code==200:
        js=r.json(); print(q, [(d.get("provider_code"),d.get("code"),d.get("name","")[:60],d.get("nb_matching_series")) for d in js.get("results",{}).get("docs",[])][:8])
r=g("https://api.db.nomics.world/v22/series/EIA/PET/PET.RWTC.D?observations=1")
if r is not None and r.status_code==200: d=r.json()["series"]["docs"]; print([ (x["series_code"], x["period"][-1], x["value"][-1]) for x in d])
r=g("https://www.federalreserve.gov/releases/h41/")
if r is not None: print(sorted(set(re.findall(r'/releases/h41/(\d{8})/',r.text)))[-4:])
