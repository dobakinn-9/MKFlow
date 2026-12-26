import requests, re, sys, html as H, time
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
urls="""https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/159115/view
https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/160130/view
https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/161392/view
https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/162630/view
https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/163590/view
https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/172077/view""".split()
try:
    for u in urls:
        r=S.get(u,timeout=40); x=re.sub(r"<script.*?</script>|<style.*?</style>"," ",r.text,flags=re.S)
        b=H.unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",x)))
        i=b.find("바로보기"); j=b.find("수출",i if i>0 else 0)
        print("###",u[-14:], b[j-200:j+1300]); time.sleep(1.5)
except Exception as e: print("err",e)
sys.exit(0)
