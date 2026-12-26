import sys,json,asyncio,base64,gzip; sys.path.insert(0,"collector")
from collect import *
v=load_viral_sources(); src=[s for s in load_seed_sources(True) if s["region"]=="Malaysia" and s["active"]=="TRUE" and s["url"].startswith("http")]
arts=[]
for s,(c,e) in zip(src,asyncio.run(fetch_all([s["url"] for s in src]))):
    if not e: arts+=entries_from(s,c)
arts=[a for a in arts]
pages=asyncio.run(fetch_all([s["url"] for s in v]))
d={"now":iso(NOW),"arts":[{k:a[k] for k in("title","source","url")} for a in arts],"pages":[[base64.b64encode(c or b"").decode(),e] for c,e in pages],"known":[s["name"] for s in load_seed_sources(True)]}
b=base64.b64encode(gzip.compress(json.dumps(d).encode(),9)).decode()
for i in range(0,len(b),20000): print("DATA"+b[i:i+20000])
