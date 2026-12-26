"""
Kaki Foward - pengumpul berita 24 jam.

Dijalankan oleh GitHub Actions setiap 15 minit:
  1. Baca senarai sumber dari tab SOURCES (diisi automatik dari sources.csv kali pertama).
  2. Ambil semua suapan RSS serentak.
  3. Tapis: umur <= 24 jam, bahasa (English sahaja di luar Malaysia).
  4. Buang duplikat: URL sama, atau tajuk serupa dari portal lain (digabung jadi satu baris).
  5. Kelaskan kategori, kira skor viral dan label.
  6. Padam baris yang tamat (lebih 24 jam) dan tulis semula tab ARTICLES.

Pemboleh ubah persekitaran (GitHub Secrets):
  APPS_SCRIPT_URL - URL web app Apps Script dalam Sheet anda (berakhir /exec)
  WRITE_KEY       - kata rahsia tulis (sama dengan Script property WRITE_KEY)
Tiada Google Cloud atau service account diperlukan.
"""

import asyncio
import csv
import hashlib
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx
from rapidfuzz import fuzz

from headlines import article_meta, load_headline_portals, top_links
from bacaan import BACAAN_COLS, load_bacaan_seed, load_bacaan_sources, update_bacaan
from kucing import KUCING_COLS, load_kucing_sources, update_kucing
from viral import VIRAL_COLS, load_viral_sources, update_viral

try:
    from langdetect import DetectorFactory, detect
    DetectorFactory.seed = 0
except ImportError:  # bahasa tidak ditapis jika pustaka tiada
    detect = None

# ---------------------------------------------------------------- tetapan
MAX_AGE = timedelta(hours=24)
# Laman khusus yang jarang terbit: disimpan lebih lama daripada 24 jam, kategorinya tetap, dan tidak digabung
# dengan cerita portal lain (kerana gabungan mengikut had 24 jam).
LONG_SOURCES = {"malaysian defence": timedelta(days=30)}
HEADLINE_KEEP = timedelta(hours=6)        # label HEADLINE kekal selama ini selepas turun dari muka depan
SEEN_KEEP = timedelta(hours=48)          # hash sahaja, tanpa kandungan
TITLE_SIMILARITY = 75                     # 0-100, makin tinggi makin ketat
DEDUP_WINDOW = timedelta(hours=12)        # cerita sama mesti dalam tempoh ini
DEACTIVATE_AFTER = timedelta(hours=72)    # sumber gagal 3 hari -> dimatikan
CONCURRENCY = 20
TIMEOUT = 20
USER_AGENT = "KakiFowardCollector/1.0 (+news aggregator; respects robots.txt)"
TRENDS_URL = "https://trends.google.com/trending/rss?geo=MY"

SOURCES_CSV = Path(__file__).resolve().parent.parent / "sources.csv"
TOPICS_CSV = Path(__file__).resolve().parent.parent / "topics.csv"


def gnews(site, lang="en"):
    loc = "hl=ms&gl=MY&ceid=MY:ms" if lang == "ms" else "hl=en-MY&gl=MY&ceid=MY:en"
    return f"https://news.google.com/rss/search?q=site:{site}+when:1d&{loc}"


# Pembetulan sumber yang gagal pada larian pertama (20 Dis 2026).
# Hanya baris SOURCES yang URL-nya sama persis dengan kunci di bawah akan diubah;
# suntingan anda sendiri dalam Sheet tidak disentuh.
SOURCE_FIXES = {
    "https://www.theborneopost.com/feed": {"url": gnews("theborneopost.com")},
    "https://www.thestar.com.my/rss/news/nation/": {"url": gnews("thestar.com.my/news/nation")},
    "https://says.com/my/rss": {"url": gnews("says.com/my")},
    "https://www.khmertimeskh.com/feed/": {"url": gnews("khmertimeskh.com")},
    "https://asean.org/category/news/feed": {"url": gnews("asean.org")},
    "https://www.chinadaily.com.cn/rss/world_rss.xml": {"url": gnews("chinadaily.com.cn")},
    "https://www.arabnews.com/rss.xml": {"url": gnews("arabnews.com")},
    "https://themalaysianreserve.com/feed": {"url": gnews("themalaysianreserve.com")},
    "https://eastasiaforum.org/feed": {"url": gnews("eastasiaforum.org")},
    "https://www.thestar.com.my/rss/business/business-news/": {"url": gnews("thestar.com.my/business")},
    "https://www.chinadaily.com.cn/rss/bizchina_rss.xml": {"url": gnews("chinadaily.com.cn/business")},
    "https://finance.yahoo.com/news/rssindex": {"active": "FALSE"},
    "https://www.scmp.com/rss/323439/feed": {"url": gnews("koreatimes.co.kr")},   # Korea Times tersalah URL
    "https://en.yna.co.kr/RSS/economy.xml": {"active": "FALSE"},
    # suapan terus menolak pengumpul (403); 30 hari kerana ada dalam LONG_SOURCES
    "https://www.malaysiandefence.com/feed/": {"url": gnews("malaysiandefence.com").replace("when:1d", "when:30d")},
}


def add_new_seed_sources(sources):
    """Sumber baru dalam sources.csv yang belum ada dalam tab SOURCES ditambah (ikut nama)."""
    if not sources:
        return sources
    have = {s.get("name", "").strip().lower() for s in sources}
    for row in load_seed_sources(quiet=True):
        if row["name"].strip().lower() not in have:
            sources.append(row)
            print(f"Sumber baharu ditambah: {row['name']}")
    return sources


def apply_source_fixes(sources):
    for src in sources:
        fix = SOURCE_FIXES.get(src.get("url", "").strip())
        if fix:
            src.update(fix)
            src["last_error"] = ""
            print(f"Sumber dikemas kini: {src['name']} -> {fix}")
    return sources

SOURCE_COLS = ["name", "url", "region", "lang", "category", "type", "paid", "active", "last_ok", "last_error"]
ARTICLE_COLS = [
    "id", "title", "url", "source", "region", "lang", "category", "type", "summary",
    "published_at", "fetched_at", "expires_at", "sources_count", "other_sources",
    "score", "label", "paid", "used_for", "member_ids", "image_url",
    "src_region", "origin_at", "headline_at",
]
SEEN_COLS = ["id", "forget_at"]
# Bank Cerita: topik kekal (bukan berita, jadi tidak tertakluk peraturan 24 jam).
# Lajur hook_* menunjuk berita 24 jam semasa yang menyebut topik itu, dan dikosongkan bila tiada lagi.
TOPIC_COLS = ["id", "niche", "title", "synopsis", "region", "keywords", "ref", "added_at",
              "hook_count", "hook_at", "hook_title", "hook_url", "hook_source"]
LOG_COLS = ["run_at", "new", "merged", "skipped_duplicate", "deleted", "failed_sources", "total_rows"]
TREND_COLS = ["rank", "term", "traffic", "fetched_at"]

AGENCIES = {"bernama", "bernama bm", "bernama business", "yonhap", "yonhap economy",
            "focus taiwan (cna)", "focus taiwan"}
CENTRAL_BANKS = {"bank negara malaysia", "bank of japan", "european central bank (ecb)",
                 "federal reserve"}
REGION_WEIGHT = {"Malaysia": 1.0, "ASEAN": 0.7}

CATEGORY_RULES = [
    ("Bencana", r"banjir|flood|gempa|earthquake|tanah runtuh|landslide|typhoon|taufan|tsunami|kebakaran|wildfire|ribut"),
    ("Sukan", r"premier league|\bepl\b|liverpool|arsenal|man(chester)? (united|city)|chelsea|tottenham|harimau malaya|badminton|bola sepak|football|\bf1\b|motogp"),
    ("Geopolitik", r"\bwar\b|perang|sanction|sekatan|tariff|tarif|south china sea|laut china selatan|military|tentera|summit|nato|ceasefire|gencatan|missile|peluru berpandu"),
    ("Kewangan", r"ringgit|\bopr\b|bursa|saham|stocks?\b|shares|\bipo\b|inflation|inflasi|interest rate|kadar faedah|earnings|economy|ekonomi|\bgdp\b|startup|funding|usahawan|bitcoin"),
    ("Teknologi", r"\bai\b|artificial intelligence|semiconductor|\bchips?\b|smartphone|telefon pintar|software|cyber|show hn|openai|nvidia|apple|google"),
    ("Viral", r"tular|viral|netizen"),
]
# Berita dari portal Malaysia hanya dikira "Malaysia" jika isinya memang tentang Malaysia.
MY_RE = re.compile(
    r"malaysia|kuala lumpur|\bkl\b|putrajaya|selangor|johor|penang|pulau pinang|sabah|sarawak|kedah|"
    r"kelantan|terengganu|pahang|perak|melaka|malacca|negeri sembilan|perlis|labuan|cyberjaya|shah alam|"
    r"petaling|klang|ipoh|kuching|kota kinabalu|seremban|langkawi|ringgit|\brm ?\d|bursa|bernama|pdrm|"
    r"\bmacc\b|\bsprm\b|agong|sultan|dewan rakyat|dewan negara|parlimen|\bumno\b|\bpkr\b|\bdap\b|"
    r"bersatu|perikatan|pakatan|barisan nasional|anwar|petronas|\bepf\b|\bkwsp\b|\bspm\b|felda|"
    r"bank negara|\bbnm\b|\bopr\b|harimau malaya|\bjpj\b|\bkkm\b|\bjkr\b|\bbomba\b|\bmrt\b|\blrt\b",
    re.I,
)
GLOBAL_REGION = "Global"

RATE_RE = re.compile(r"\bopr\b|interest rate|kadar faedah|rate decision|rate cut|rate hike|monetary policy", re.I)

NOW = datetime.now(timezone.utc)


# ---------------------------------------------------------------- bantu
def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def clean_text(value, limit=None):
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text


def normalize_url(url):
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(("utm_", "ref", "fbclid", "gclid"))]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/") or "/", urlencode(query), ""))


def make_id(url):
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def norm_title(title):
    return re.sub(r"[^\w\s]", " ", title.lower())


def is_google_news(url):
    return "news.google.com" in url


def truthy(value):
    return str(value).strip().upper() in {"TRUE", "YES", "1", "Y"}


def entry_time(entry):
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime(*value[:6], tzinfo=timezone.utc)
    return None


def language_ok(region, text):
    if region == "Malaysia" or detect is None:
        return True
    try:
        return detect(text) == "en"
    except Exception:
        return True


def resolve_region(region, title, summary):
    """Portal Malaysia yang siar berita dunia -> Global (bukan Malaysia)."""
    if region == "Malaysia" and not MY_RE.search(f"{title} {summary}"):
        return GLOBAL_REGION
    return region


def classify(title, summary, default):
    text = f"{title} {summary}".lower()
    for category, pattern in CATEGORY_RULES:
        if re.search(pattern, text):
            return category
    return default or "Semasa"


def _my_source_names():
    try:
        with SOURCES_CSV.open(encoding="utf-8") as fh:
            return {r["name"].strip().lower() for r in csv.DictReader(fh) if r.get("region") == "Malaysia"}
    except OSError:
        return set()


MY_SOURCE_NAMES = _my_source_names()


def is_my_source(article):
    return article.get("src_region") == "Malaysia" or article.get("source", "").strip().lower() in MY_SOURCE_NAMES


def priority(article):
    """Wakil cerita: portal Malaysia dahulu, kemudian agensi berita, kemudian yang terbit paling awal
    (penerbit asal). Jadi bagi cerita yang dilaporkan banyak portal Malaysia, wakilnya ialah
    portal Malaysia yang menerbitkannya dahulu."""
    origin = parse_iso(article.get("origin_at") or article.get("published_at")) or NOW
    return (1 if is_my_source(article) else 0,
            1 if article["source"].lower() in AGENCIES else 0,
            -origin.timestamp())


def score_and_label(article, trend_terms):
    published = parse_iso(article["published_at"]) or NOW
    age_h = max(0.0, (NOW - published).total_seconds() / 3600)
    count = int(article["sources_count"] or 1)
    r = max(0.0, 1 - age_h / 24)
    c = min(1.0, (count - 1) / 4)
    title = article["title"].lower()
    t = 1.0 if any(term and term in title for term in trend_terms) else 0.0
    w = REGION_WEIGHT.get(article["region"], 0.5)
    k = 1.0 if article["category"] in ("Viral", "Bencana") else 0.5
    article["score"] = round(35 * r + 30 * c + 20 * t + 10 * w + 5 * k)

    labels = []
    if age_h < 2 and count >= 3:
        labels.append("BREAKING")
    if article["source"].lower() in CENTRAL_BANKS or RATE_RE.search(article["title"]):
        labels.append("KADAR FAEDAH")
    if article["score"] >= 70:
        labels.append("TRENDING")
    headline = parse_iso(article.get("headline_at"))
    if headline and NOW - headline <= HEADLINE_KEEP:         # headline utama portal: terus ke Viral sekarang
        labels.append("HEADLINE")
        article["score"] = min(100, article["score"] + 20)
    article["label"] = ", ".join(labels)


# ---------------------------------------------------------------- Google Sheet (melalui Apps Script)
# Tiada Google Cloud / service account diperlukan. Apps Script dalam Sheet anda
# (apps-script/Code.gs) membaca dan menulis tab bagi pihak pengumpul ini.
#   APPS_SCRIPT_URL - URL web app (berakhir /exec)
#   WRITE_KEY       - kata rahsia tulis, sama dengan Script property WRITE_KEY

class SheetBridge:
    def __init__(self):
        self.url = os.environ["APPS_SCRIPT_URL"]
        self.key = os.environ["WRITE_KEY"]

    def dump(self):
        resp = httpx.get(self.url, params={"action": "dump", "key": self.key},
                         timeout=120, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"Apps Script menolak: {data['error']}")
        return data["tabs"]

    def write(self, tables):
        """tables = {nama_tab: [[header], [baris]...]} - setiap tab ditulis semula sepenuhnya."""
        body = json.dumps({"action": "write", "key": self.key, "tabs": tables})
        resp = httpx.post(self.url, content=body, headers={"Content-Type": "application/json"},
                          timeout=300, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Apps Script gagal menulis: {data}")
        return data


def read_rows(values, cols):
    if not values:
        return []
    header = values[0]
    rows = []
    for raw in values[1:]:
        if not any(str(v).strip() for v in raw):
            continue
        rows.append({col: (str(raw[header.index(col)]) if col in header and header.index(col) < len(raw) else "")
                     for col in cols})
    return rows


def to_values(cols, rows):
    return [cols] + [[str(row.get(col, "")) for col in cols] for row in rows]


def load_seed_sources(quiet=False):
    with SOURCES_CSV.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        row.setdefault("last_ok", "")
        row.setdefault("last_error", "")
    if not quiet:
        print(f"SOURCES kosong: diisi dengan {len(rows)} sumber dari sources.csv")
    return rows


# ---------------------------------------------------------------- ambil RSS
RETRY_STATUS = {429, 500, 502, 503, 504}


async def fetch(client, sem, url, pause=0.0):
    async with sem:
        last_error = None
        for attempt in range(2):                       # cuba semula sekali
            try:
                resp = await client.get(url)
                if resp.status_code in RETRY_STATUS and attempt == 0:
                    last_error = f"HTTP {resp.status_code}"
                    await asyncio.sleep(10 if is_google_news(url) else 3)
                    continue
                resp.raise_for_status()
                if pause:
                    await asyncio.sleep(pause)
                return resp.content, None
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:120]}"
                if attempt == 0:
                    await asyncio.sleep(3)
                    continue
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {str(exc)[:120]}"
                break
        if pause:
            await asyncio.sleep(pause)
        return None, last_error


async def fetch_all(urls):
    """Portal biasa diambil serentak; Google News satu demi satu (elak 429)."""
    sem = asyncio.Semaphore(CONCURRENCY)
    gnews_sem = asyncio.Semaphore(1)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"}
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True, headers=headers) as client:
        tasks = [fetch(client, gnews_sem, u, pause=1.5) if is_google_news(u) else fetch(client, sem, u)
                 for u in urls]
        return await asyncio.gather(*tasks)


IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)", re.I)


def entry_image(entry):
    """Thumbnail dari RSS: media:content, media:thumbnail, enclosure imej, atau <img> pertama dalam ringkasan."""
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            url = m.get("url", "")
            medium = (m.get("medium") or m.get("type") or "image").lower()
            if url.startswith("http") and ("image" in medium or key == "media_thumbnail"):
                return url
    for enc in entry.get("enclosures") or []:
        if str(enc.get("type", "")).startswith("image") and str(enc.get("href", "")).startswith("http"):
            return enc["href"]
    for block in [entry.get("summary", "")] + [c.get("value", "") for c in entry.get("content") or []]:
        m = IMG_RE.search(block or "")
        if m and m.group(1).startswith("http") and "feedburner" not in m.group(1) and "1x1" not in m.group(1):
            return html.unescape(m.group(1))
    return ""


def entries_from(source, content):
    feed = feedparser.parse(content)
    out = []
    special = LONG_SOURCES.get(source["name"].strip().lower())
    max_age = special or MAX_AGE
    for entry in feed.entries:
        link = entry.get("link") or ""
        title = clean_text(entry.get("title"))
        published = entry_time(entry)
        if not link or not title or not published:
            continue                                   # tiada masa terbit sah -> tolak
        if published > NOW + timedelta(hours=1) or NOW - published > max_age:
            continue                                   # pintu masuk 24 jam
        source_name = source["name"]
        if is_google_news(source["url"]):
            publisher = entry.get("source", {}).get("title") if isinstance(entry.get("source"), dict) else None
            if " - " in title:
                title, tail = title.rsplit(" - ", 1)
                publisher = publisher or tail
            source_name = publisher or source_name
        if special:
            title = re.sub(r"\s*\[\d+\]$", "", title)     # bilangan komen di hujung tajuk
            source_name = source["name"]
            if title.endswith(" Archives"):                 # halaman arkib, bukan artikel
                continue
        summary = clean_text(entry.get("summary"), 300)
        if not language_ok(source["region"], f"{title}. {summary}"):
            continue
        url = normalize_url(link)
        out.append({
            "id": make_id(url), "title": title, "url": url, "source": source_name,
            "region": resolve_region(source["region"], title, summary), "lang": source.get("lang") or "en",
            "category": source.get("category") if special else classify(title, summary, source.get("category")),
            "type": source.get("type") or "news", "summary": summary,
            "published_at": iso(published), "fetched_at": iso(NOW),
            "expires_at": iso(published + max_age), "sources_count": 1,
            "other_sources": "", "score": 0, "label": "",
            "paid": "TRUE" if truthy(source.get("paid")) else "FALSE",
            "used_for": "", "member_ids": "",
            "image_url": "" if is_google_news(source["url"]) else entry_image(entry),
            "src_region": source.get("region", ""), "origin_at": iso(published),
        })
    return out


def fetch_trends():
    try:
        resp = httpx.get(TRENDS_URL, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        feed = feedparser.parse(resp.content)
    except Exception as exc:  # noqa: BLE001
        print(f"Trends gagal: {exc}")
        return []
    rows = []
    for i, entry in enumerate(feed.entries[:20], start=1):
        rows.append({"rank": i, "term": clean_text(entry.get("title")).lower(),
                     "traffic": entry.get("ht_approx_traffic", ""), "fetched_at": iso(NOW)})
    return rows


# ---------------------------------------------------------------- dedup & gabung
def merge_into(story, item):
    """Masukkan item (portal lain, cerita sama) ke dalam satu baris cerita."""
    others = [x for x in story["other_sources"].split(" || ") if x]
    story["headline_at"] = max(story.get("headline_at") or "", item.get("headline_at") or "")
    if priority(item) > priority(story):
        # item baharu jadi wakil, wakil lama pindah ke other_sources
        others.append(f"{story['source']} | {story['url']}")
        for key in ("title", "url", "source", "region", "lang", "summary", "paid", "src_region", "origin_at"):
            story[key] = item[key]
        if item.get("image_url"):
            story["image_url"] = item["image_url"]
        story["id_display"] = item["id"]
    else:
        others.append(f"{item['source']} | {item['url']}")
    if not story.get("image_url") and item.get("image_url"):
        story["image_url"] = item["image_url"]          # ambil gambar dari portal lain jika wakil tiada
    story["other_sources"] = " || ".join(others)
    names = {story["source"].lower()} | {o.split(" | ")[0].lower() for o in others}
    story["sources_count"] = len(names)
    earliest = min(parse_iso(story["published_at"]), parse_iso(item["published_at"]))
    story["published_at"] = iso(earliest)
    story["expires_at"] = iso(earliest + MAX_AGE)        # tamat ikut laporan paling awal
    members = set(filter(None, story["member_ids"].split(";"))) | {item["id"]}
    story["member_ids"] = ";".join(sorted(members))


def find_same_story(item, stories):
    item_title = norm_title(item["title"])
    item_time = parse_iso(item["published_at"])
    best, best_score = None, 0
    if item["source"].lower() in LONG_SOURCES:
        return None
    for story in stories:
        if story["source"].lower() in LONG_SOURCES:
            continue
        story_time = parse_iso(story["published_at"])
        if story_time and item_time and abs(story_time - item_time) > DEDUP_WINDOW:
            continue
        sim = fuzz.token_set_ratio(item_title, norm_title(story["title"]))
        if sim >= TITLE_SIMILARITY and sim > best_score:
            best, best_score = story, sim
    return best


def process(articles, seen, candidates, trend_terms):
    """Logik utama tanpa rangkaian (mudah diuji). Pulangkan (articles, seen, stats)."""
    stats = {"new": 0, "merged": 0, "skipped_duplicate": 0, "deleted": 0}

    # 1) pembersih: padam cerita tamat, ingat hash-nya 48 jam supaya tak masuk semula
    keep = []
    for story in articles:
        expires = parse_iso(story["expires_at"])
        if expires and expires <= NOW:
            stats["deleted"] += 1
            for sid in [story["id"]] + story["member_ids"].split(";"):
                if sid:
                    seen[sid] = iso(NOW + SEEN_KEEP)
        else:
            keep.append(story)
    articles = keep
    seen = {k: v for k, v in seen.items() if (parse_iso(v) or NOW) > NOW}

    known = set(seen)
    for story in articles:
        if not story.get("src_region"):        # baris lama sebelum lajur ini wujud
            story["src_region"] = "Malaysia" if is_my_source(story) else ""
        if not story.get("origin_at"):
            story["origin_at"] = story["published_at"]
        known.add(story["id"])
        known.update(filter(None, story["member_ids"].split(";")))

    # 2) masukkan calon: URL sama -> langkau, tajuk serupa -> gabung, lain -> baris baharu
    candidates.sort(key=lambda x: x["published_at"])
    for item in candidates:
        if item["id"] in known:
            stats["skipped_duplicate"] += 1
            continue
        known.add(item["id"])
        same = find_same_story(item, articles)
        if same is not None:
            if item["source"].lower() == same["source"].lower():
                if item.get("headline_at"):
                    same["headline_at"] = item["headline_at"]
                    if is_google_news(same["url"]):
                        same["url"] = item["url"]          # pautan terus lebih baik daripada pautan Google News
                same["member_ids"] = ";".join(sorted(set(filter(None, same["member_ids"].split(";"))) | {item["id"]}))
                stats["skipped_duplicate"] += 1
                continue
            merge_into(same, item)
            stats["merged"] += 1
        else:
            item["member_ids"] = item["id"]
            articles.append(item)
            stats["new"] += 1

    # 3) skor & label untuk semua baris (skor menurun ikut umur)
    for story in articles:
        story.pop("id_display", None)
        story["region"] = resolve_region(story["region"], story["title"], story["summary"])  # betulkan baris lama juga
        score_and_label(story, trend_terms)
    articles.sort(key=lambda s: (-int(s["score"]), s["published_at"]))
    return articles, seen, stats


# ---------------------------------------------------------------- headline utama portal
def collect_headlines(articles, seen):
    """Tanda cerita sedia ada yang sedang jadi headline; pulangkan calon baharu untuk headline yang belum ada."""
    portals = load_headline_portals()
    pages = asyncio.run(fetch_all([p["url"] for p in portals]))
    index = {sid: s for s in articles for sid in [s["id"]] + s["member_ids"].split(";") if sid}
    wanted, marked = [], 0
    for portal, (page, error) in zip(portals, pages):
        links = [] if error else top_links(portal, page, normalize_url)
        if not links:
            print(f"Headline {portal['name']}: tiada ({error or 'susunan halaman berubah?'})")
        for url in links:
            sid = make_id(url)
            if sid in index:
                index[sid]["headline_at"] = iso(NOW)
                marked += 1
            elif sid not in seen:
                wanted.append((portal, url))
    fresh = []
    for (portal, url), (page, error) in zip(wanted, asyncio.run(fetch_all([u for _, u in wanted]))):
        if error:
            continue
        title, summary, published, image = article_meta(page, portal["name"])
        published = published or NOW                      # tiada masa terbit: guna masa pertama dilihat
        if not title or published > NOW + timedelta(hours=1) or NOW - published > MAX_AGE:
            seen[make_id(url)] = iso(NOW + SEEN_KEEP)      # terlalu lama: jangan buka semula setiap kitaran
            continue
        summary = clean_text(summary, 300)
        fresh.append({
            "id": make_id(url), "title": title, "url": url, "source": portal["name"],
            "region": resolve_region(portal["region"], title, summary), "lang": portal["lang"],
            "category": classify(title, summary, portal["category"]), "type": "news", "summary": summary,
            "published_at": iso(published), "fetched_at": iso(NOW), "expires_at": iso(published + MAX_AGE),
            "sources_count": 1, "other_sources": "", "score": 0, "label": "", "paid": portal["paid"],
            "used_for": "", "member_ids": "", "image_url": image, "src_region": portal["region"],
            "origin_at": iso(published), "headline_at": iso(NOW),
        })
    print(f"Headline utama: {len(portals)} portal, {marked} cerita sedia ada ditanda, {len(fresh)} cerita baharu")
    return fresh


# ---------------------------------------------------------------- utama
def load_seed_topics():
    try:
        with TOPICS_CSV.open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def merge_topics(sheet_topics):
    """Topik dalam Sheet dikekalkan (termasuk yang anda tambah sendiri); topik baharu dari topics.csv ditambah."""
    topics = [t for t in sheet_topics if t.get("id") and t.get("title")]
    by_id = {t["id"]: t for t in topics}
    for row in load_seed_topics():
        if row["id"] in by_id:
            # topik dari repo: kemas kini maklumatnya (contoh kata kunci yang dibetulkan)
            by_id[row["id"]].update({k: row[k] for k in ("niche", "title", "synopsis", "region", "keywords", "ref")})
        else:
            row["added_at"] = iso(NOW)
            topics.append(row)
    return topics


def topic_patterns(topic):
    words = [k.strip() for k in (topic.get("keywords") or "").split("|") if len(k.strip()) >= 3]
    return [re.compile(r"(?<![\w])" + re.escape(w) + r"(?![\w])", re.I) for w in words]


def update_topic_hooks(topics, articles):
    """Tanda topik yang 'kembali dalam berita' berdasarkan berita 24 jam semasa sahaja."""
    articles = [a for a in articles if NOW - (parse_iso(a["published_at"]) or NOW) <= MAX_AGE]
    for topic in topics:
        pats = topic_patterns(topic)
        hits = [a for a in articles if pats and any(p.search(f"{a['title']} {a['summary']}") for p in pats)]
        hits.sort(key=lambda a: a["published_at"], reverse=True)
        topic["hook_count"] = str(len(hits)) if hits else ""
        top = hits[0] if hits else {}
        topic["hook_at"] = top.get("published_at", "")
        topic["hook_title"] = top.get("title", "")
        topic["hook_url"] = top.get("url", "")
        topic["hook_source"] = top.get("source", "")
    return topics


def main():
    bridge = SheetBridge()
    tabs = bridge.dump()

    sources = apply_source_fixes(add_new_seed_sources(read_rows(tabs.get("SOURCES"), SOURCE_COLS)) or load_seed_sources())
    active = [s for s in sources if truthy(s["active"]) and s["url"].startswith("http")]
    print(f"{len(active)} sumber aktif daripada {len(sources)}")

    results = asyncio.run(fetch_all([s["url"] for s in active]))
    candidates, failed = [], 0
    for source, (content, error) in zip(active, results):
        if error:
            failed += 1
            source["last_error"] = f"{iso(NOW)} {error}"
            last_ok = parse_iso(source.get("last_ok"))
            if last_ok and NOW - last_ok > DEACTIVATE_AFTER:
                source["active"] = "FALSE"
                print(f"Dimatikan (gagal > 72 jam): {source['name']}")
            continue
        source["last_ok"] = iso(NOW)
        source["last_error"] = ""
        candidates.extend(entries_from(source, content))

    trends = fetch_trends()
    trend_terms = [t["term"] for t in trends]

    articles = read_rows(tabs.get("ARTICLES"), ARTICLE_COLS)
    seen = {r["id"]: r["forget_at"] for r in read_rows(tabs.get("SEEN"), SEEN_COLS)}

    try:
        candidates.extend(collect_headlines(articles, seen))
    except Exception as exc:  # noqa: BLE001 - headline ialah tambahan; berita biasa mesti terus berjalan
        print(f"Headline gagal: {type(exc).__name__}: {exc}")

    articles, seen, stats = process(articles, seen, candidates, trend_terms)

    logs = [r for r in read_rows(tabs.get("RUN_LOG"), LOG_COLS)
            if (parse_iso(r["run_at"]) or NOW) > NOW - MAX_AGE]          # log pun 24 jam sahaja
    logs.append({"run_at": iso(NOW), **stats, "failed_sources": failed, "total_rows": len(articles)})

    topics = update_topic_hooks(merge_topics(read_rows(tabs.get("TOPICS"), TOPIC_COLS)), articles)
    print(f"Bank Cerita: {len(topics)} topik, {sum(1 for t in topics if t['hook_count'])} kembali dalam berita")

    tables = {
        "TOPICS": to_values(TOPIC_COLS, topics),
        "ARTICLES": to_values(ARTICLE_COLS, articles),
        "SEEN": to_values(SEEN_COLS, [{"id": k, "forget_at": v} for k, v in seen.items()]),
        "SOURCES": to_values(SOURCE_COLS, sources),
        "RUN_LOG": to_values(LOG_COLS, logs),
    }
    # Bacaan Sumber (bacaan.csv). Hanya ditulis bila tab dapat dibaca, supaya item lama tidak terpadam.
    if "BACAAN" in tabs:
        reading = load_bacaan_sources()
        pages = asyncio.run(fetch_all([s["url"] for s in reading]))
        saved = read_rows(tabs.get("BACAAN"), BACAAN_COLS) or load_bacaan_seed()
        rows = update_bacaan(saved, reading, pages, NOW, normalize_url, make_id)
        if rows:
            tables["BACAAN"] = to_values(BACAAN_COLS, rows)

    # Viral Internet (viral.csv). Tambahan: jika ia gagal, berita biasa tetap ditulis.
    if "VIRAL" in tabs:
        try:
            viral = load_viral_sources()
            pages = asyncio.run(fetch_all([s["url"] for s in viral]))
            rows = update_viral(read_rows(tabs.get("VIRAL"), VIRAL_COLS), viral, pages, articles,
                                {s["name"] for s in sources} | {a["source"] for a in articles}, NOW, normalize_url, make_id)
            tables["VIRAL"] = to_values(VIRAL_COLS, rows)
        except Exception as exc:  # noqa: BLE001
            print(f"Viral Internet gagal: {type(exc).__name__}: {exc}")

    # Dunia Kucing (kucing.csv). Tambahan, sama seperti di atas.
    if "KUCING" in tabs:
        try:
            cats = load_kucing_sources()
            pages = asyncio.run(fetch_all([s["url"] for s in cats]))
            stories = [r for r in read_rows(tables.get("VIRAL"), VIRAL_COLS) if r["type"] == "cerita"]
            rows = update_kucing(read_rows(tabs.get("KUCING"), KUCING_COLS), cats, pages, articles + stories, NOW, normalize_url, make_id)
            tables["KUCING"] = to_values(KUCING_COLS, rows)
        except Exception as exc:  # noqa: BLE001
            print(f"Dunia Kucing gagal: {type(exc).__name__}: {exc}")

    if trends:
        tables["TRENDS"] = to_values(TREND_COLS, trends)
    bridge.write(tables)

    print(json.dumps({**stats, "failed_sources": failed, "total_rows": len(articles)}))


if __name__ == "__main__":
    try:
        main()
    except KeyError as exc:
        sys.exit(f"Pemboleh ubah persekitaran tiada: {exc}. Tetapkan APPS_SCRIPT_URL dan WRITE_KEY dalam GitHub Secrets.")
