import requests, re, sys
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
B="https://www.motir.go.kr/kor/article/ATCL3f49a5a8c"
def titles(html):
    out=[]
    for m in re.finditer(r'href="(/kor/article/ATCL3f49a5a8c/(\d+)/view[^"]*)"(.{0,600}?)</a>',html,re.S):
        t=re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",m.group(3))).strip(); out.append((m.group(2),t[:70]))
    return out
try:
    for params in [{"searchCondition":"1","searchKeyword":"수출입 동향"},{"srchKey":"title","srchVal":"수출입 동향"},{"searchCnd":"0","searchWrd":"수출입 동향"},{"schText":"수출입 동향"},{"keyword":"수출입 동향"}]:
        r=S.get(B,params=params,timeout=40); ts=titles(r.text)
        print("###",params, r.status_code, sum("수출입" in t for _,t in ts), ts[:4])
    r=S.get(f"{B}/171276/view",timeout=40); body=re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",r.text))
    i=body.find("【수출】"); print("### body", body[max(0,i-300):i+2500])
    # 검색 폼 이름
    f=re.findall(r'<input[^>]+name="([^"]+)"',r.text); print("### inputs", sorted(set(f))[:40])
    sel=re.findall(r'<select[^>]+name="([^"]+)"',r.text); print("### selects",sel, re.findall(r'<option value="([^"]*)"[^>]*>([^<]{1,20})',r.text)[:20])
except Exception as e: print("err",type(e).__name__,e)
sys.exit(0)
