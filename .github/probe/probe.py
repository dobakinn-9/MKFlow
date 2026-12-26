import requests, json, re, sys
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0"})
def dbn(p):
    try:
        d=S.get(f"https://api.db.nomics.world/v22/series/{p}?observations=1",timeout=60).json()["series"]["docs"][0]
        print("SER",p,json.dumps([[a,b] for a,b in zip(d["period"],d["value"]) if a>="2013"]),flush=True)
    except Exception as e: print("ERR",p,repr(e)[:150],flush=True)
dbn("IMF/DOT/M.KR.TXG_FOB_USD.W00")
for u in ["https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_IMTS@DF_IMTS,1.0/KOR....M.?startPeriod=2013-01&dimensionAtObservation=AllDimensions&format=csvfile",
          "https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_IMTS@DF_IMTS/KOR.......?startPeriod=2025-01&format=csvfile",
          "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_IMTS/KOR.M.......?startPeriod=2013-01&format=csvfile",
          "https://sdmx.oecd.org/public/rest/dataflow/OECD.SDD.TPS/DSD_IMTS@DF_IMTS?references=datastructure&detail=allstubs"]:
    try:
        r=S.get(u,timeout=90); print("OECD",r.status_code,len(r.text),u[50:130]); print(r.text[:900],flush=True); print(r.text[-500:])
    except Exception as e: print("ERR",repr(e)[:150],flush=True)
sys.exit(0)
