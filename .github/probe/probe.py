import requests, re, sys, html as H, time, io, json
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36","Accept-Language":"ko-KR"})
B="https://www.motir.go.kr/kor/article/ATCL3f49a5a8c"
def get(u,**p):
    for k in range(4):
        try:
            r=S.get(u,params=p or None,timeout=(15,60))
            if r.status_code==200: return r
        except Exception: pass
        time.sleep(8*(k+1))
def clean(x):
    x=re.sub(r"<script.*?</script>|<style.*?</style>"," ",x,flags=re.S)
    return H.unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",x)))
out={}
try:
    try:
        d=S.get("https://api.db.nomics.world/v22/series/IMF/DOT/M.KR.TXG_FOB_USD.W00?observations=1",timeout=60).json()["series"]["docs"][0]
        print("DOT",json.dumps([[p,v] for p,v in zip(d["period"],d["value"]) if p>="2013"]))
    except Exception as e: print("DOTERR",e)
    items={}
    for pg in range(1,31):
        r=get(B,searchCondition="1",searchKeyword="수출입",pageIndex=pg)
        if r is None: print("LISTFAIL",pg); continue
        n=0
        for m in re.finditer(r"article\.view\('(\d+)'\)(.{0,600}?)</a>",r.text,re.S):
            t=clean(m.group(2).split(">",1)[-1]).strip(); n+=1
            items[m.group(1)]=t
        if not n: break
        time.sleep(1.5)
    keep={a:t for a,t in items.items() if re.search(r"20\d\d\s*년",t) and "동향" in t and "ICT" not in t and "정보통신" not in t}
    print("TITLES",json.dumps(keep,ensure_ascii=False))
    pdfn=0
    for a in sorted(keep,key=int,reverse=True):
        r=get(f"{B}/{a}/view")
        if r is None: print("PAGEFAIL",a); continue
        b=clean(r.text); i=b.find("등록일"); j=b.find("공공누리",i)
        body=b[i:j if j>0 else i+7000][:7000]; rec={"t":keep[a],"b":body}
        if "억" not in body[300:]:
            links=re.findall(r'(?:href|onclick)="([^"]*(?:attach|down|view)[^"]*)"[^>]*>(.{0,200}?)</a>',r.text,re.S)
            rec["links"]=[(l,clean(x).strip()[:60]) for l,x in links if ".pdf" in x.lower() or "attach" in l][:6]
            for l,x in links:
                if "/attach/down/" not in l: continue
                u=re.search(r"/attach/down/[0-9a-f/]+",l).group(0)
                try:
                    q=S.get("https://www.motir.go.kr"+u,timeout=(15,90))
                    rec.setdefault("magic",[]).append(repr(q.content[:5]))
                    if q.content[:4]==b"%PDF":
                        from pypdf import PdfReader
                        rec["pdf"]=re.sub(r"\s+"," "," ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(q.content)).pages[:4]))[:9000]; break
                    if q.content[:2]==b"PK":
                        import zipfile
                        z=zipfile.ZipFile(io.BytesIO(q.content)); tx=" ".join(re.sub(r"<[^>]+>"," ",z.read(n).decode("utf8","ignore")) for n in sorted(z.namelist()) if "section" in n)
                        rec["pdf"]=re.sub(r"\s+"," ",H.unescape(tx))[:9000]; break
                except Exception as e: rec["err"]=repr(e)[:200]
                time.sleep(2)
        print("REC",a,json.dumps(rec,ensure_ascii=False),flush=True)
        time.sleep(2.5)
except Exception:
    import traceback; traceback.print_exc()
sys.exit(0)
