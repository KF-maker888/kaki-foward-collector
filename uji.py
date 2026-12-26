import sys,json,asyncio,base64,gzip; sys.path.insert(0,"collector")
from collect import *
k=load_kucing_sources(); pages=asyncio.run(fetch_all([s["url"] for s in k]))
src=[s for s in load_seed_sources(True) if s["active"]=="TRUE" and s["url"].startswith("http")]; arts=[]
for s,(c,e) in zip(src,asyncio.run(fetch_all([s["url"] for s in src]))):
    if not e: arts+=entries_from(s,c)
d={"now":iso(NOW),"arts":[{q:a[q] for q in("title","source","url","published_at","summary")} for a in arts],"pages":[[base64.b64encode(c or b"").decode(),e] for c,e in pages]}
b=base64.b64encode(gzip.compress(json.dumps(d).encode(),9)).decode()
for i in range(0,len(b),20000): print("DATA"+b[i:i+20000])
