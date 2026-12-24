import httpx,re,html,asyncio
from urllib.parse import urljoin,urlsplit
from urllib.robotparser import RobotFileParser
UA="KakiFowardCollector/1.0 (+news aggregator; respects robots.txt)"
S="""CNA https://www.channelnewsasia.com/
Bloomberg https://www.bloomberg.com/asia
Sinar https://www.sinarharian.com.my/
Awani https://www.astroawani.com/
HMetro https://www.hmetro.com.my/
BH https://www.bharian.com.my/
Kosmo https://www.kosmo.com.my/
Utusan https://www.utusan.com.my/
FMT https://www.freemalaysiatoday.com/
Malaysiakini https://www.malaysiakini.com/en
MalayMail https://www.malaymail.com/
TheStar https://www.thestar.com.my/
NST https://www.nst.com.my/
Bernama https://www.bernama.com/en/
MalaysiaNow https://www.malaysianow.com/
TheEdge https://theedgemalaysia.com/
ST https://www.straitstimes.com/global
BBC https://www.bbc.com/news
Guardian https://www.theguardian.com/international
AlJazeera https://www.aljazeera.com/
SCMP https://www.scmp.com/
CNN https://edition.cnn.com/
Reuters https://www.reuters.com/
AP https://apnews.com/
CNBC https://www.cnbc.com/world/
Nikkei https://asia.nikkei.com/
JakartaPost https://www.thejakartapost.com/
BangkokPost https://www.bangkokpost.com/
GNewsMY https://news.google.com/rss?hl=en-MY&gl=MY&ceid=MY:en
GNewsMS https://news.google.com/rss?hl=ms&gl=MY&ceid=MY:ms
CNArss https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml""".split("\n")
t=lambda x:re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",x))).strip()
async def one(c,l):
    n,u=l.split(); out=[]
    try:
        p=urlsplit(u); rb=await c.get(f"{p.scheme}://{p.netloc}/robots.txt"); rp=RobotFileParser()
        rp.parse(rb.text.splitlines() if rb.status_code==200 else []); ok=rp.can_fetch(UA,u) if rb.status_code==200 else f"?{rb.status_code}"
        r=await c.get(u); h=r.text
        out.append(f"## {n} {r.status_code} robots={ok} {len(h)} {r.url}")
        if 'rss' in u:
            out+=[t(x)[:130] for x in re.findall(r"<title>(.*?)</title>",h,re.S)[:9]]
        else:
            b=re.sub(r"<(script|style|nav)\b.*?</\1>","",h,flags=re.S|re.I); seen=set()
            for m in re.finditer(r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",b,re.S|re.I):
                x=t(m[2]); 
                if len(x)<28 or m[1] in seen: continue
                pre=b[max(0,m.start()-160):m.start()]; hd=re.findall(r"<h([1-4])",pre+m[2]); seen.add(m[1])
                out.append(f"  h{hd[-1] if hd else '-'} | {x[:110]} | {urljoin(u,m[1])[:120]}")
                if len(seen)>=6: break
    except Exception as e: out.append(f"## {n} GAGAL {type(e).__name__} {str(e)[:100]}")
    return "\n".join(out)
async def main():
    async with httpx.AsyncClient(timeout=25,follow_redirects=True,headers={"User-Agent":UA}) as c:
        for x in await asyncio.gather(*[one(c,l) for l in S]): print(x)
asyncio.run(main())
