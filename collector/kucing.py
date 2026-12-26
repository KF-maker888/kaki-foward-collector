"""
Dunia Kucing: berita, artikel dan URL video tentang kucing dari kucing.csv, untuk menu di bawah KATEGORI.

Tempoh simpan: berita 24 jam, artikel dan video 7 hari (dibuang 30 minit awal kerana kitaran 15 minit).
Video: tajuk, saluran dan URL sahaja. filter = tapis: hanya tajuk yang memang tentang haiwan kucing.
"""

import csv
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

from viral import _iso, _parse, _text, _words, group_stories

KUCING_CSV = Path(__file__).resolve().parent.parent / "kucing.csv"
KUCING_COLS = ["id", "type", "source", "title", "summary", "url", "published_at", "added_at", "sources_count", "other_sources"]
_EARLY = timedelta(minutes=30)
KEEP = {"berita": timedelta(hours=24) - _EARLY, "artikel": timedelta(days=7) - _EARLY, "video": timedelta(days=7) - _EARLY}
MAX_PER_SOURCE = 20
MAX_VIDEO = 5                                                # setiap saluran

CAT_RE = re.compile(r"\b(cats?|kittens?|kitty|kitties|felines?|tabby|kucing|anak bulu|si bulus)\b", re.I)
# "Cats" juga nama pasukan sukan: kata majmuk ini perlu satu lagi petanda haiwan
ANIMAL_RE = re.compile(r"\b(kittens?|felines?|feral|strays?|rescue[ds]?|owners?|shelters?|pets?|dogs?|vets?|veterinar\w+|adopt\w*|animals?|meow\w*|"
                       r"purr\w*|litter|scientists?|stud(y|ies)|psychology|behaviou?r|breeds?|whiskers?|paws?|tails?|missing|humans?|cute|funn\w+|"
                       r"hilarious|cartoonist|photos?|pics|memes?|cat lovers?|anxiety|mice|rats?|indoor|outdoor|neuter\w*|wildlife|cafe|toys?)\b", re.I)
NOT_CAT_RE = re.compile(r"\b(wildcats|bearcats|bobcats|jellicle|broadway|doja|cat (stevens|power|cora|burglar|exam|\d)|fat cats?|exploding kittens|copy ?cats?|"
                        r"bowl|touchdown|quarterback|roster|basketball|football|coach|hoops|schedule|recruit\w*|\d{1,3}-\d{1,3}|"
                        r"scan|catwalk|suv|review|gift(s| guide)?|deals?|black friday|prime day|giveaway|coupon|sponsored|wayfair|obituary|lepas l\d|which to buy|we tested|best automatic)\b", re.I)
# perkataan lazim dalam cerita kucing: berkongsinya tidak bermakna cerita yang sama
COMMON = set("""cats kitten kittens kitty feline felines kucing missing found finds owner owners reunited home rescue rescued rescues rescuer
family shelter stray feral christmas adopt adopted adoption animal animals little love lovers best most photos pics funny
cute their every never human humans look looks time baby mama house street helps meet need needs know really""".split())


def load_kucing_sources():
    try:
        with KUCING_CSV.open(encoding="utf-8") as fh:
            return [r for r in csv.DictReader(fh) if r.get("name") and r.get("url", "").startswith("http")]
    except OSError:
        return []


def about_cats(title):
    m = CAT_RE.findall(title)
    if not m or NOT_CAT_RE.search(title):
        return False
    return any(w.lower() != "cats" for w in m) or bool(ANIMAL_RE.search(title))


def _key(title):
    return title.lower(), _words(title) - COMMON


def _entries(page, src):
    google = "news.google.com" in src["url"]
    for e in feedparser.parse(page).entries:
        when = e.get("published_parsed") or e.get("updated_parsed")
        title, name = _text(e.get("title"), 200), src["name"]
        if not when or not title:
            continue
        if google and " - " in title:
            title, publisher = title.rsplit(" - ", 1)
            if name.startswith("Google News"):
                name = publisher.strip()
        title = re.sub(r"\s+[-|]\s*" + re.escape(src["name"]) + "$", "", title, flags=re.I)
        if NOT_CAT_RE.search(title) or (src["filter"] == "tapis" and not about_cats(title)):
            continue
        summary = "" if google or src["type"] == "video" else \
            re.sub(r"\s*(The post .{0,300} (appeared )?first (appeared )?on|Continue reading|Read more).*$", "", _text(e.get("summary")))
        yield title, e.get("link") or "", name, _text(summary, 220), datetime(*when[:6], tzinfo=timezone.utc)


def update_kucing(rows, sources, results, news, now, normalize_url, make_id):
    """rows = tab KUCING sedia ada; news = ARTICLES + cerita VIRAL (yang tentang kucing dimasukkan sebagai berita)."""
    items = {}
    for r in rows:
        items[r["id"]] = r
        for part in filter(None, r["other_sources"].split(" || ")):
            name, url, title, published, kind = (part.split(" | ") + [""] * 5)[:5]
            if url and title and kind in KEEP:
                items.setdefault(make_id(url), {**r, "id": make_id(url), "type": kind, "source": name, "url": url, "title": title,
                                                "published_at": published, "summary": ""})

    def add(kind, title, link, name, summary, published):
        if not link.startswith("http") or published > now + timedelta(hours=1) or now - published > KEEP[kind]:
            return 0
        url = link if kind == "video" else normalize_url(link)
        old = items.get(make_id(url), {})
        items[make_id(url)] = {"id": make_id(url), "type": kind, "source": name.replace("|", "-"), "url": url,
                               "title": re.sub(r"\s*\|\s*", " - ", title), "summary": summary,
                               "published_at": old.get("published_at") or _iso(published), "added_at": old.get("added_at") or _iso(now)}
        return 1

    for src, (content, error) in zip(sources, results):
        found = 0
        try:
            for title, link, name, summary, published in ([] if error else _entries(content, src)):
                if found >= (MAX_VIDEO if src["type"] == "video" else MAX_PER_SOURCE):
                    break
                found += add(src["type"], title, link, name, summary, published)
        except Exception as exc:  # noqa: BLE001 - satu sumber rosak tidak boleh hentikan pengumpul
            error = f"{type(exc).__name__}: {exc}"
        print(f"Kucing {src['type']} {src['name']}: {found}{f', GAGAL {error}' if error else ''}")
    for a in news:
        if about_cats(a["title"]) and _parse(a["published_at"]):
            add("berita", a["title"], a["url"], a["source"], a.get("summary", ""), _parse(a["published_at"]))

    fresh = [x for x in items.values() if x["type"] in KEEP and _parse(x["published_at"]) and now - _parse(x["published_at"]) <= KEEP[x["type"]]]
    fresh.sort(key=lambda x: (x["type"] != "berita", "news.google.com" in x["url"], x["published_at"]))
    videos, texts = {}, {x["title"].lower() for x in fresh if x["type"] != "video"}
    for x in fresh:
        if x["type"] == "video" and x["title"].lower() not in texts:      # ada artikelnya: papar artikel sahaja
            videos.setdefault((x["source"], x["title"].lower()), {**x, "sources_count": "1", "other_sources": ""})
    out = list(videos.values())
    for _, members in group_stories([x for x in fresh if x["type"] != "video"], _key):
        members.sort(key=lambda x: (x["type"] != "berita", "news.google.com" in x["url"], x["published_at"]))
        lead, others = members[0], {}
        for m in members[1:]:
            if m["source"] != lead["source"]:
                others.setdefault(m["source"], m)
        out.append({**lead, "sources_count": str(1 + len(others)), "other_sources": " || ".join(
            " | ".join([m["source"], m["url"], m["title"], m["published_at"], m["type"]]) for m in others.values())})
    out.sort(key=lambda x: x["published_at"], reverse=True)
    print("Dunia Kucing: " + ", ".join(f"{sum(x['type'] == k for x in out)} {k}" for k in KEEP))
    return out
