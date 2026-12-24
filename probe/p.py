import sys; sys.path.insert(0,'collector')
import collect as c
a=[]; s={}
f=c.collect_headlines(a,s); n=len(f)
a,s,st=c.process(a,s,f,[]); print('##',n,st,len(s))
for x in a: print(x['label'],x['score'],x['source'],x['sources_count'],x['region'],x['published_at'],x['title'][:80],x['url'][-60:])
f=c.collect_headlines(a,s); print('## kedua',len(f))
a[0]['headline_at']=c.iso(c.NOW-c.timedelta(hours=7)); c.score_and_label(a[0],[]); print('luput',repr(a[0]['label']))
