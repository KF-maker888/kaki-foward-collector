"""
Viral Internet: cerita viral dari media sosial dan portal viral dalam viral.csv, untuk menu tersendiri dalam terminal.

Berasingan daripada ARTICLES: sumbernya sengaja berbeza daripada sources.csv, dan ceritanya BELUM disahkan.
Jika cerita yang sama ada juga dalam ARTICLES, portal berita itu dicatat (news_*) supaya senang disemak silang.

kind: rss | carian (Google News; portal yang sudah ada dalam sources.csv dibuang) | telegram | mastodon   -> cerita
      x | bluesky | wikipedia                                                                         -> topik
Cerita dibuang sebelum cukup 24 jam selepas terbit (Code.gs juga memadam, jika pengumpul terhenti). Topik diganti setiap kitaran; jika sumbernya gagal, topik lama kekal 6 jam.
"""

import csv
import html
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import feedparser
from rapidfuzz import fuzz

VIRAL_CSV = Path(__file__).resolve().parent.parent / "viral.csv"
VIRAL_COLS = ["id", "type", "platform", "group", "source", "title", "summary", "url", "published_at", "added_at",
              "engagement", "engagement_label", "sources_count", "other_sources", "news_source", "news_url", "score"]
MAX_AGE = timedelta(hours=23, minutes=30)     # kitaran 15 minit: baris hilang sebelum genap 24 jam
TOPIC_KEEP = timedelta(hours=6)
MAX_PER_SOURCE = 30
MAX_TOPICS = 15
TOPIC_KINDS = {"x", "bluesky", "wikipedia"}

VIRAL_RE = re.compile(r"\btular|viral|netizen|warganet|rakaman|\bvideo\b|kecoh|kantoi|dikecam|terkejut|sebak", re.I)
MALAY_RE = re.compile(r"\b(yang|dan|di|dalam|untuk|dengan|ini|itu|tak|tidak|dari|oleh|akan|pada|selepas|jadi|dakwa|bukan)\b", re.I)
SKIP_PUBLISHERS = {"vietnam.vn"}                               # terjemahan mesin
JUNK_RE = re.compile(r"\bArchives?$|Live Radio|\bporn|onlyfans|\bnsfw\b|\bbogel\b", re.I)
STOP = set("""yang untuk dengan dalam pada dari kepada akan telah tidak bukan juga lagi masih sudah selepas sebelum kerana
oleh atau serta hingga sampai saya kami kita mereka anda awak beliau dia satu ramai orang buat bagi lebih baru minta
kata dakwa didakwa selepas ketika boleh dapat jadi menjadi tular viral netizen video malaysia malaysian malaysians
rakyat with from that this they their have been after before about over into will what when your says said were than
more just first news year years woman women people could would""".split())


def load_viral_sources():
    try:
        with VIRAL_CSV.open(encoding="utf-8") as fh:
            return [r for r in csv.DictReader(fh) if r.get("name") and r.get("url", "").startswith("http")]
    except OSError:
        return []


def _text(value, limit=None):
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _count(text):
    m = re.match(r"([\d.]+)\s*([KM]?)", (text or "").strip(), re.I)
    return int(float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6}[m.group(2).upper()]) if m else 0


def _short(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e4 else f"{n:,}"


# ---------------------------------------------------------------- pembaca: setiap satu memulangkan senarai dict
def _rss(page, src, now, known):
    google = "news.google.com" in src["url"]
    for e in feedparser.parse(page).entries:
        when = e.get("published_parsed") or e.get("updated_parsed")
        title, name = _text(e.get("title")), src["name"]
        if not when:
            continue
        if google and " - " in title:
            title, publisher = title.rsplit(" - ", 1)
            if src["kind"] == "carian":
                name = publisher.strip()
                title = re.sub(r"\s*\|\s*[^|]{3,30}$", "", title)
                if (name.lower() in known | SKIP_PUBLISHERS or not name.isascii()
                        or not VIRAL_RE.search(title) or not MALAY_RE.search(title)):
                    continue
        # nama penerbit di hujung tajuk bukan sebahagian cerita, dan boleh menipu padanan
        title = re.sub(r"\s*\([^()]*/[^()]*\)$|\s+[-–|]\s*" + re.escape(src["name"]) + "$", "", title, flags=re.I)
        if len(title) < 25 or re.match(re.escape(src["name"]) + r"\s*[|-]", title, re.I):      # halaman utama atau arkib, bukan cerita
            continue
        summary = "" if google else re.sub(r"^Artikel ini diterbitkan dari [^.]{3,30}\.\s*|The post .{0,300} appeared first on .*$", "",
                                             _text(e.get("summary")))
        yield {"title": title, "url": e.get("link") or "", "source": name, "summary": _text(summary, 220),
               "published": datetime(*when[:6], tzinfo=timezone.utc)}


def _telegram(page, src, now, known):
    for block in page.decode("utf-8", "replace").split("tgme_widget_message_wrap")[1:]:
        post = re.search(r'data-post="([\w/]+)"', block)
        body = re.search(r'js-message_text"[^>]*>(.*?)</div>', block, re.S)
        when = re.findall(r'<time datetime="([^"]+)"', block)
        if not (post and body and when):
            continue
        text = re.split(r"\s*Follow @", _text(body.group(1)))[0]
        views = re.search(r'message_views">([^<]+)', block)
        n = _count(views.group(1)) if views else 0
        if len(text) >= 20 and _parse(when[-1]):
            yield {"title": _text(text, 200), "url": f"https://t.me/{post.group(1)}", "source": src["name"], "summary": "",
                   "published": _parse(when[-1]), "engagement": n, "engagement_label": f"{_short(n)} tontonan" if n else ""}


def _mastodon(page, src, now, known):
    for x in json.loads(page):
        published = _parse(x.get("published_at"))
        if x.get("language") not in ("en", "ms") or not published:      # tiada masa terbit: umurnya tidak diketahui
            continue
        n = sum(int(d["accounts"]) for d in x.get("history", [])[:2])
        yield {"title": _text(x.get("title")), "url": x.get("url") or "", "source": x.get("provider_name") or src["name"],
               "summary": _text(x.get("description"), 220), "published": published,
               "engagement": n, "engagement_label": f"dikongsi {_short(n)} akaun"}


def _x(page, src, now, known):
    first = re.search(r"<ol class=\"?trend-card__list.*?</ol>", page.decode("utf-8", "replace"), re.S)   # jam terkini
    for name, tail in re.findall(r'class="?trend-link"?>(.*?)</a>(.*?)</li>', first.group(0) if first else "", re.S):
        n = re.search(r'data-count="?(\d+)', tail)
        n, title = int(n.group(1)) if n else 0, _text(name)
        yield {"title": title, "url": f"https://x.com/search?q={quote(title)}", "summary": "",
               "engagement": n, "engagement_label": f"{_short(n)} post" if n else ""}


def _bluesky(page, src, now, known):
    for x in json.loads(page).get("trends", []):
        if x.get("status") == "stale":
            continue
        n = int(x.get("postCount") or 0)
        yield {"title": _text(x.get("displayName")), "url": "https://bsky.app" + x.get("link", ""),
               "summary": _text(x.get("description"), 220), "engagement": n, "engagement_label": f"{_short(n)} post"}


def _wikipedia(page, src, now, known):
    for x in json.loads(page)["query"]["mostviewed"]:
        if x.get("ns") == 0 and x["title"] != "Laman Utama":
            yield {"title": x["title"], "url": "https://ms.wikipedia.org/wiki/" + quote(x["title"].replace(" ", "_")),
                   "summary": "", "engagement": x["count"], "engagement_label": f"{_short(x['count'])} bacaan semalam"}


PARSERS = {"rss": _rss, "carian": _rss, "telegram": _telegram, "mastodon": _mastodon,
           "x": _x, "bluesky": _bluesky, "wikipedia": _wikipedia}


# ---------------------------------------------------------------- padanan cerita dan skor
def _words(title):
    return {w for w in re.findall(r"[^\W_]{4,}", title.lower()) if w not in STOP}


def same_story(a, b):
    """a, b = (tajuk huruf kecil, set kata kandungan)"""
    if a[0] == b[0]:
        return True
    shared = len(a[1] & b[1])
    if shared < 2:
        return False
    smaller = min(len(a[1]), len(b[1]))
    return (shared >= 3 and shared / smaller >= 0.25) \
        or (smaller >= 4 and fuzz.token_sort_ratio(a[0], b[0]) >= 75)


def _key(title):
    return title.lower(), _words(title)


def group_stories(items, key=_key):
    """[([kunci...], [item...])]. Item yang sepadan dengan beberapa kumpulan menyatukan semuanya."""
    groups = []
    for s in items:
        k = key(s["title"])
        homes = [g for g in groups if any(same_story(k, x) for x in g[0])]
        if not homes:
            groups.append(([k], [s]))
            continue
        for extra in homes[1:]:
            homes[0][0].extend(extra[0])
            homes[0][1].extend(extra[1])
            groups.remove(extra)
        homes[0][0].append(k)
        homes[0][1].append(s)
    return groups


def _score(row, now, topic_names):
    age = max(0.0, (now - _parse(row["published_at"])).total_seconds() / 3600)
    title = row["title"].lower()
    reach = min(1.0, math.log10(1 + int(row["engagement"] or 0)) / 5)
    return round(30 * max(0.0, 1 - age / 24) + 40 * min(1.0, (int(row["sources_count"]) - 1) / 3) + 15 * reach
                 + (10 if row["group"] == "Malaysia" else 0) + (5 if any(t in title for t in topic_names) else 0))


def update_viral(rows, sources, results, articles, known_sources, now, normalize_url, make_id):
    """rows = tab VIRAL sedia ada; results = [(kandungan, ralat)] ikut turutan sources; articles = berita 24 jam."""
    known = {k.lower() for k in known_sources}
    stories = {r["id"]: r for r in rows if r["type"] == "cerita"}
    # rekod gabungan dibuka semula supaya setiap kitaran mengumpul dari awal
    for r in list(stories.values()):
        for part in filter(None, r["other_sources"].split(" || ")):
            name, url, title, published, platform = (part.split(" | ") + [""] * 5)[:5]
            if url and title:
                stories.setdefault(make_id(url), {**r, "id": make_id(url), "source": name, "url": url, "title": title,
                                                  "published_at": published, "platform": platform, "summary": "",
                                                  "engagement": "0", "engagement_label": ""})
    topics = []
    for src, (content, error) in zip(sources, results):
        is_topic, found = src["kind"] in TOPIC_KINDS, 0
        try:
            for x in ([] if error else PARSERS[src["kind"]](content, src, now, known)):
                if not x["title"] or not x["url"].startswith("http") or JUNK_RE.search(x["title"]):
                    continue
                if found >= (MAX_TOPICS if is_topic else MAX_PER_SOURCE):
                    break
                title = re.sub(r"\s*\|\s*", " - ", x["title"])         # | ialah pemisah dalam other_sources
                row = {"platform": src["platform"], "group": src["group"], "title": title, "summary": x["summary"],
                       "added_at": _iso(now), "engagement": str(x.get("engagement", 0)),
                       "engagement_label": x.get("engagement_label", ""), "sources_count": "1", "other_sources": "",
                       "news_source": "", "news_url": "", "score": "0"}
                if is_topic:
                    topics.append({**row, "id": make_id(src["name"] + title), "type": "topik", "source": src["name"],
                                   "url": x["url"], "published_at": _iso(now), "score": str(100 - found)})
                else:
                    if now - x["published"] > MAX_AGE or x["published"] > now + timedelta(hours=1):
                        continue
                    url = normalize_url(x["url"])
                    rid = make_id(url)
                    old = stories.get(rid, {})
                    stories[rid] = {**row, "id": rid, "type": "cerita", "source": x["source"].replace("|", "-"), "url": url,
                                    "published_at": old.get("published_at") or _iso(x["published"]),
                                    "added_at": old.get("added_at") or _iso(now)}
                found += 1
        except Exception as exc:  # noqa: BLE001 - satu sumber rosak tidak boleh hentikan pengumpul
            error = f"{type(exc).__name__}: {exc}"
        if is_topic and not found:
            topics += [r for r in rows if r["type"] == "topik" and r["source"] == src["name"]
                       and now - (_parse(r["added_at"]) or now) <= TOPIC_KEEP]
        print(f"Viral {src['name']}: {found}{f', GAGAL {error}' if error else ''}")

    # gabung cerita sama: yang ada angka tindak balas jadi wakil, kemudian yang terawal
    fresh = [s for s in stories.values() if now - (_parse(s["published_at"]) or now - 2 * MAX_AGE) <= MAX_AGE]
    fresh.sort(key=lambda s: (-(int(s["engagement"] or 0) > 0), "news.google.com" in s["url"], s["published_at"]))
    groups = group_stories(fresh)
    news = [(_key(a["title"]), a) for a in articles]
    topic_names = {t["title"].lower().lstrip("#") for t in topics if len(t["title"]) >= 5}
    out = []
    for keys, members in groups:
        lead, others = {**members[0]}, {}
        for m in members[1:]:
            if m["source"] != lead["source"]:
                others.setdefault(m["source"], m)
        lead["sources_count"] = str(1 + len(others))
        lead["other_sources"] = " || ".join(" | ".join([m["source"], m["url"], m["title"], m["published_at"], m["platform"]])
                                            for m in others.values())
        if any(m["group"] == "Malaysia" for m in members):
            lead["group"] = "Malaysia"
        match = next((a for k, a in news if any(same_story(key, k) for key in keys)), None)
        lead["news_source"], lead["news_url"] = (match["source"], match["url"]) if match else ("", "")
        lead["score"] = str(_score(lead, now, topic_names))
        out.append(lead)
    out.sort(key=lambda r: (-int(r["score"]), r["title"]))
    print(f"Viral Internet: {len(out)} cerita ({sum(int(r['sources_count']) > 1 for r in out)} dari 2+ sumber, "
          f"{sum(bool(r['news_url']) for r in out)} ada dalam portal berita), {len(topics)} topik")
    return out[:400] + topics
