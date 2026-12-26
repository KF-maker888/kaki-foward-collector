import asyncio, httpx, feedparser, re
UA="KakiFowardCollector/1.0 (+news aggregator; respects robots.txt)"
G="https://news.google.com/rss/search?q=%s&hl=ms&gl=MY&ceid=MY:ms"
U=[]
def add(n,u): U.append((n,u))
for n,u in [("siakapkeli","https://siakapkeli.my/feed/"),("ohbulan","https://ohbulan.com/feed/"),("lobakmerah","https://www.lobakmerah.com/feed/"),("worldofbuzz","https://worldofbuzz.com/feed/"),("rakyatpost","https://www.therakyatpost.com/feed/"),("vocket","https://www.thevocket.com/feed/"),("iluminasi","https://iluminasi.com/feed"),("iluminasi2","https://iluminasi.com/rss"),("mstar gn",G%"site:mstar.com.my+when:1d"),("gempak gn",G%"site:gempak.com+when:1d"),("beautifulnara","https://beautifulnara.com/feed/"),("murai gn",G%"site:murai.my+when:1d"),("sinarplus","https://sinarplus.sinarharian.com.my/feed/"),("weirdkaya","https://weirdkaya.com/feed/"),("hypeMY","https://hype.my/feed/"),("juiceonline","https://juiceonline.com/feed/"),("orangkata","https://orangkata.my/feed/"),("mediahiburan","https://www.mediahiburan.my/feed/"),("remaja","https://www.remaja.my/feed/"),("kashoorga","https://www.kashoorga.com/feed/"),("amanz","https://amanz.my/feed/"),("gn tular",G%"tular+when:1d"),("gn viral netizen",G%"(viral+OR+netizen)+when:1d"),("boredpanda","https://www.boredpanda.com/feed/"),("knowyourmeme","https://knowyourmeme.com/newsfeed.rss"),("odditycentral","https://www.odditycentral.com/feed"),("dailydot","https://www.dailydot.com/feed/"),("upi odd","https://rss.upi.com/news/odd_news.rss"),("techmeme","https://www.techmeme.com/feed.xml"),("memeorandum","https://www.memeorandum.com/feed.xml"),("coconutsKL","https://coconuts.co/kl/feed/"),("sg stomp gn",G%"site:stomp.sg+when:1d"),("nextshark","https://nextshark.com/feed"),("detik","https://rss.detik.com/index.php/detikcom"),("detik pop","https://news.detik.com/rss"),
("reddit bolehland","https://www.reddit.com/r/Bolehland/top/.rss?t=day"),("reddit popular","https://www.reddit.com/r/popular/.rss"),("old reddit","https://old.reddit.com/r/malaysia/top/.rss?t=day"),
("mastodon links","https://mastodon.social/api/v1/trends/links?limit=20"),("mastodon statuses","https://mastodon.social/api/v1/trends/statuses?limit=20"),
("bsky topics","https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics?limit=20"),("bsky trends","https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=20"),("bsky hot","https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed?feed=at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot&limit=30"),("bsky search","https://api.bsky.app/xrpc/app.bsky.feed.searchPosts?q=malaysia&sort=top&limit=20"),
("lemmy","https://lemmy.world/api/v3/post/list?sort=TopDay&limit=20&type_=All"),
("trends24","https://trends24.in/malaysia/"),("trends24 robots","https://trends24.in/robots.txt"),("getdaytrends","https://getdaytrends.com/malaysia/"),("getdaytrends robots","https://getdaytrends.com/robots.txt"),
("kworb yt my","https://kworb.net/youtube/trending/my.html"),("kworb yt","https://kworb.net/youtube/trending.html"),
("wiki ms","https://ms.wikipedia.org/w/api.php?action=query&list=mostviewed&format=json&pvimlimit=20"),
("wiki en","https://en.wikipedia.org/w/api.php?action=query&list=mostviewed&format=json&pvimlimit=20"),
("trends MY","https://trends.google.com/trending/rss?geo=MY"),("trends ID","https://trends.google.com/trending/rss?geo=ID"),("trends SG","https://trends.google.com/trending/rss?geo=SG"),("trends US","https://trends.google.com/trending/rss?geo=US")]: add(n,u)
for c in ["hmetromy","bharianmy","sinarharian","mstaronline","ohbulan","siakapkeli","kosmo_online","sinaronline","worldofbuzz","bernamadotcom","bharian","hariammetro","infoviralmalaysia","viralmalaysia","beritaviral","edisi_siasat","edisisiasat","insiderpaper","disclosetv","malaysiagazette","therakyatpost","kementeriankesihatanmalaysia","hmetro","astroawani","ILoveKL","mgflasher"]:
    add("tg "+c,"https://t.me/s/"+c)
async def main():
    async with httpx.AsyncClient(follow_redirects=True,timeout=25,headers={"User-Agent":UA}) as c:
        async def go(n,u):
            try:
                r=await c.get(u); t=r.text; ex=""
                if n.startswith("tg "):
                    times=re.findall(r'<time datetime="([^"]+)"',t); v=re.findall(r'message_views">([^<]+)',t)
                    ti=re.search(r'og:title" content="([^"]*)',t); s=re.search(r'counter_value">([^<]+)',t)
                    ex=f"{len(times)} msg, last {times[-1] if times else '-'}, views {v[-4:]}, {ti and ti[1]} subs {s and s[1]}"
                elif "robots" in n: ex=repr(t[:300])
                elif "json" in r.headers.get("content-type",""): ex=t[:350]
                else:
                    f=feedparser.parse(r.content).entries
                    ex=f"{len(f)} entri; "+(" | ".join(f"{e.get('title','')[:70]} [{e.get('published','')}]" for e in f[:3]) if f else repr(re.sub(r"\s+"," ",re.sub(r"<script.*?</script>|<[^>]+>"," ",t,flags=re.S))[:250]))
                return f"{r.status_code} {n}: {ex}"
            except Exception as e: return f"ERR {n}: {type(e).__name__} {e}"
        sem=asyncio.Semaphore(10)
        async def g(n,u):
            async with sem: return await go(n,u)
        for l in await asyncio.gather(*(g(*x) for x in U)): print("UJI",l)
asyncio.run(main())
