import sys,asyncio; sys.path.insert(0,'collector')
import collect as c, headlines as h
P=h.load_headline_portals(); R=asyncio.run(c.fetch_all([p['url'] for p in P])); L=[]
for p,(b,e) in zip(P,R):
    u=[] if e else h.top_links(p,b,c.normalize_url); print('##',p['name'],e or len(u)); L+=[(p['name'],x) for x in u]
A=asyncio.run(c.fetch_all([x for _,x in L]))
for (n,u),(b,e) in zip(L,A):
    if e: print(n,'GAGAL',e[:60],u); continue
    t,s,w,i=h.article_meta(b); print(n,'|',w,'|',t[:100],'|',s[:60],'|',bool(i),'|',u[:130])
