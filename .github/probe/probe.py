import requests, re, sys, html as H
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
B="https://www.motir.go.kr/kor/article/ATCL3f49a5a8c"
try:
    found=[]
    for pg in range(1,8):
        r=S.get(B,params={"searchCondition":"1","searchKeyword":"수출입 동향","pageIndex":pg},timeout=40)
        if pg==1:
            k=r.text.find("수출입 동향"); print("### raw", repr(r.text[k-400:k+60]))
        for m in re.finditer(r"article\.view\('(\d+)'\)(.{0,600}?)</a>",r.text,re.S):
            t=re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",m.group(2).split(">",1)[-1])).strip()
            if re.match(r"20\d\d년 \d{1,2}월 수출입 동향",t): found.append((m.group(1),t))
    print("### found",len(found),found[:3],found[-3:])
    for aid,t in found[:2]+found[-1:]:
        r=S.get(f"{B}/{aid}/view",timeout=40); x=r.text
        x=re.sub(r"<script.*?</script>|<style.*?</style>"," ",x,flags=re.S)
        body=H.unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",x)))
        i=body.find("억 달러"); print("###",aid,t, "len",len(body)); print(body[max(0,i-600):i+1800])
except Exception as e: print("err",type(e).__name__,e)
sys.exit(0)
