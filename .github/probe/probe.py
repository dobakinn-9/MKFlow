import requests
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36","Referer":"https://stock.naver.com/market/stock/kr/deposit"})
for u in ["https://stock.naver.com/api/domestic/market/trendDeposit?startIdx=0&pageSize=5",
          "https://stock.naver.com/api/domestic/market/trendDeposit?startIdx=1000&pageSize=3",
          "https://stock.naver.com/api/domestic/market/trendDeposit?startIdx=0&pageSize=500",
          "https://stock.naver.com/api/domestic/market/trendDeposit/chart?startDate=20200101&endDate=20261222",
          "https://stock.naver.com/api/domestic/market/trendDeposit/chart?startDate=2020-01-01&endDate=2026-12-22"]:
    try: r=S.get(u,timeout=20); t=r.text; print("##",u[40:],r.status_code,len(t),t[:900].replace("\n"," "))
    except Exception as e: print("##",u,e)
