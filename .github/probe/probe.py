import requests, subprocess, re, sys
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"})
try:
    u="https://www.motir.go.kr/attach/down/095a2dda9c864e1d90d751f7668a1117/34bf74183994a94355055029d2f7e8f5/9a9db098b587ee18b321c826f3707a49"
    r=S.get(u,timeout=60); print("### pdf",r.status_code,len(r.content),r.headers.get("content-type"),r.content[:8])
    open("/tmp/a.pdf","wb").write(r.content)
    t=subprocess.run(["pdftotext","-layout","/tmp/a.pdf","-"],capture_output=True,text=True).stdout
    print("### chars",len(t))
    i=t.find("월별 수출입"); print(t[i:i+6000] if i>=0 else t[:3000])
    j=t.find("반도체",i+100); 
    for m in list(re.finditer(r"반도체",t))[:0]: pass
    # 품목별 월별 표 찾기
    k=t.find("월별 품목"); print("### 품목", t[k:k+3000] if k>=0 else "없음")
    r=S.get("https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/171276/view",timeout=60); print("### board", r.status_code, len(r.content))
    links=re.findall(r'/attach/down/[0-9a-f/]+',r.text); print(links[:5])
    r=S.get("https://www.motir.go.kr/kor/article/ATCL3f49a5a8c",timeout=60); print("### list", r.status_code)
    ttl=re.findall(r'href="(/kor/article/ATCL3f49a5a8c/\d+/view[^"]*)"[^>]*>\s*([^<]{0,80})',r.text)[:20]; [print("  ",a,b.strip()) for a,b in ttl]
except Exception as e: print("err",type(e).__name__,e)
sys.exit(0)
