import requests, re, json
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36"})
def show(name,url,**kw):
    try:
        r=S.get(url,timeout=20,**kw) if 'data' not in kw else S.post(url,timeout=20,**kw)
        t=r.content.decode(r.apparent_encoding or 'utf-8','replace')
        print(f"### {name} {r.status_code} len={len(t)}"); print(re.sub(r"\s+"," ",t)[:1500])
    except Exception as e: print(f"### {name} ERR {e}")
show("naver deposit","https://finance.naver.com/sise/sise_deposit.naver?page=1")
show("naver deposit p100","https://finance.naver.com/sise/sise_deposit.naver?page=100")
show("kofia","https://freesis.kofia.or.kr/meta/getMetaDataList.do",data=json.dumps({"dmSearch":{"tmpV40":"1000000","tmpV41":"1","tmpV1":"D","tmpV45":"20261101","tmpV46":"20261222","OBJ_NM":"STATSCU0100000070BO"}}),headers={"Content-Type":"application/json"})
show("m naver deposit","https://m.stock.naver.com/api/index/KOSPI/deposit")
show("wise consensus","https://navercomp.wisereport.co.kr/v2/company/c1050001.aspx?cmp_cd=005930")
show("wise cF","https://navercomp.wisereport.co.kr/company/chart/c1050001_chart.aspx?cmp_cd=005930&fin_typ=0&freq_typ=Y")
show("fnguide","https://comp.fnguide.com/SVO2/ASP/SVD_Consensus.asp?pGB=1&gicode=A005930")
import yfinance as yf
for t in ["NVDA","005930.KS"]:
    tk=yf.Ticker(t)
    for a in ["eps_trend","eps_revisions","earnings_estimate"]:
        try: print("###",t,a); print(getattr(tk,a))
        except Exception as e: print("ERR",e)
    try: print("### cal",tk.calendar); i=tk.info; print("exdiv",i.get("exDividendDate"),i.get("dividendRate"))
    except Exception as e: print("ERR",e)
