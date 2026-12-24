import requests
S=requests.Session()
for ds,q in [("oppins/UI",""),("EIA/PET","")]:
    r=S.get(f"https://api.db.nomics.world/v22/series/{ds}",params={"limit":30,"observations":1,"q":q},timeout=60)
    js=r.json(); docs=js.get("series",{}).get("docs",[])
    print("###",ds,r.status_code,js.get("series",{}).get("num_found"))
    for d in docs[:30]:
        print("  ",d["series_code"],"|",d.get("series_name","")[:90],"|",d["period"][-1] if d.get("period") else None, d["value"][-1] if d.get("value") else None)
for q in ["initial claims US","claims national"]:
    r=S.get("https://api.db.nomics.world/v22/series/oppins/UI",params={"limit":10,"observations":1,"q":q},timeout=60); js=r.json()
    for d in js.get("series",{}).get("docs",[])[:10]: print(" Q",q,d["series_code"],"|",d.get("series_name","")[:90],"|",d["period"][-1], d["value"][-1])
import yfinance as yf
print(yf.download("CL=F",period="10d",progress=False)["Close"].tail(3))
