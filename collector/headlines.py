"""
Headline utama: cerita paling atas di muka depan portal dalam headlines.csv.

Muka depan dibaca setiap kitaran. TOP cerita teratas ditanda headline_at, dan terminal memasukkannya
terus ke "Viral sekarang" (label HEADLINE). Halaman artikel dibuka hanya untuk cerita yang belum ada
dalam Sheet, bagi mendapatkan tajuk, ringkasan dan masa terbit sebenar.
pattern (regex) menentukan URL mana dikira artikel, supaya menu dan iklan tidak terambil.
"""

import csv
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

HEADLINES_CSV = Path(__file__).resolve().parent.parent / "headlines.csv"
TOP = 3
MYT = "+08:00"
# Portal yang menulis waktu Malaysia tetapi melabelnya sebagai UTC
LOCAL_TIME = {"astro awani", "the star"}


def load_headline_portals():
    try:
        with HEADLINES_CSV.open(encoding="utf-8") as fh:
            return [r for r in csv.DictReader(fh) if r.get("name") and r.get("pattern")]
    except OSError:
        return []


def _text(value):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def top_links(portal, page, normalize_url):
    """URL artikel teratas: <h1> dahulu (headline terbesar), kemudian ikut turutan di halaman."""
    body = re.sub(r"<(script|style|nav)\b.*?</\1>", "", page.decode("utf-8", "replace"), flags=re.S | re.I)
    pattern, links = re.compile(portal["pattern"]), {}
    for i, m in enumerate(re.finditer(r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", body, re.S | re.I)):
        url = normalize_url(urljoin(portal["url"], html.unescape(m[1])))
        if "?id=" not in url:
            url = url.split("?")[0]                       # buang ?module=, ?update= dan seumpamanya
        if not pattern.search(url) or len(_text(m[2])) < 20:
            continue
        heads = re.findall(r"<h([1-6])\b", body[max(0, m.start() - 160):m.start()] + m[2], re.I)
        order = (0 if heads and heads[-1] == "1" else 1, i)
        links[url] = min(order, links.get(url, order))
    return sorted(links, key=links.get)[:TOP]


def _when(value):
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt


def article_meta(page, portal=""):
    """(tajuk, ringkasan, masa terbit, gambar) dari meta tag atau JSON-LD halaman artikel."""
    text = page.decode("utf-8", "replace")
    meta = {}
    for tag in re.findall(r"<meta\b[^>]*>", text, re.I):
        key = re.search(r"(?:property|name|itemprop)=[\"']([^\"']+)", tag, re.I)
        val = re.search(r"content=\"([^\"]*)\"|content='([^']*)'", tag, re.I)
        if key and val:
            meta.setdefault(key[1].lower(), html.unescape(val[1] or val[2] or "").strip())
    title = re.sub(r"^Exclusive \| ", "", _text(meta.get("og:title") or ""))
    title = re.sub(r"\s+\|\s+[^|]{2,24}$", "", title)      # "Tajuk | Nama Portal"
    raw = next((meta[k] for k in ("article:published_time", "og:article:published_time", "datepublished",
                                  "cxenseparse:recs:publishtime", "pubdate", "date") if meta.get(k)), "")
    if not raw:
        found = re.search(r'"datePublished"\s*:\s*"([^"]+)"', text)
        raw = found[1] if found else ""
    when = _when(raw)
    if when and portal.lower() in LOCAL_TIME:
        when = when.replace(tzinfo=None)
    if when and when.tzinfo is None:                     # tiada zon masa: anggap waktu Malaysia/Singapura
        when = _when(when.isoformat() + MYT)
    image = meta.get("og:image", "")
    return title, _text(meta.get("og:description") or meta.get("description") or ""), when, image if image.startswith("http") else ""
