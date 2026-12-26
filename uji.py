import httpx,re,json,feedparser
UA="KakiFowardCollector/1.0 (+news aggregator; respects robots.txt)"
c=httpx.Client(follow_redirects=True,timeout=25,headers={"User-Agent":UA})
def p(n,s):
    for l in str(s).splitlines(): print("UJI",n,l)
for u in ["https://trends24.in/robots.txt","https://t.me/robots.txt","https://mastodon.social/robots.txt"]:
    p(u,"\n".join(l for l in c.get(u).text.splitlines() if l.strip() and not l.startswith("#"))[:900])
t=c.get("https://trends24.in/malaysia/").text; i=t.find("trend-card"); 
for m in list(re.finditer(r"<ol",t))[:1]: p("t24",t[m.start()-700:m.start()+1500])
for x in c.get("https://mastodon.social/api/v1/trends/links?limit=20").json(): p("mast",json.dumps({k:x.get(k) for k in("title","url","provider_name","published_at","language","description")},ensure_ascii=False)[:300]+str(x["history"][:2]))
for x in c.get("https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=20").json()["trends"]: p("bsky",json.dumps({k:v for k,v in x.items() if k!="actors"},ensure_ascii=False)[:420])
t=c.get("https://t.me/s/insiderpaper").text; i=t.rfind("tgme_widget_message_wrap"); p("tg",t[i:i+3500])
G="https://news.google.com/rss/search?q=%s&hl=ms&gl=MY&ceid=MY:ms"
for q in ["site:ohbulan.com+when:1d","site:thevocket.com+when:1d","tular+when:1d","(viral+OR+netizen)+when:1d","site:newswav.com+viral+when:1d","site:juiceonline.com+when:1d"]:
    for e in feedparser.parse(c.get(G%q).content).entries[:40]: p("GN "+q[:22],e.title[:150]+" ## "+e.published[5:22])
