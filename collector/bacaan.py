"""
Bacaan Sumber: artikel dan video terkini dari sumber dalam bacaan.csv, untuk menu di bawah Bank Cerita.

Berasingan daripada berita 24 jam: item kekal sehingga ditolak oleh item lebih baharu (KEEP setiap sumber).
Jika satu sumber gagal atau menyekat pengumpul, item lamanya dikekalkan.
kind: rss | starsinsider | moneymade (dua yang akhir tiada RSS, jadi halaman senarainya dibaca)
"""

import csv
import html
import re
from datetime import datetime, timezone
from pathlib import Path

import feedparser

BACAAN_CSV = Path(__file__).resolve().parent.parent / "bacaan.csv"
BACAAN_COLS = ["id", "source", "type", "title", "summary", "url", "published_at", "added_at"]
KEEP = 30


def load_bacaan_sources():
    try:
        with BACAAN_CSV.open(encoding="utf-8") as fh:
            return [r for r in csv.DictReader(fh) if r.get("name") and r.get("url", "").startswith("http")]
    except OSError:
        return []


def load_bacaan_seed():
    """Isi permulaan (kutipan pertama), dipakai hanya bila tab BACAAN masih kosong."""
    try:
        with BACAAN_CSV.with_name("bacaan_mula.csv").open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def _text(value, limit=None):
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rss(page):
    for e in feedparser.parse(page).entries:
        link, when = e.get("link") or "", e.get("published_parsed") or e.get("updated_parsed")
        if "/shorts/" in link:                     # YouTube Shorts: terlalu pendek untuk bahan cerita
            continue
        # Penerangan YouTube biasanya bermula dengan iklan penaja, jadi ia tidak disimpan
        summary = "" if "youtube.com" in link else re.sub(r"The post .{0,300} appeared first on .*$", "", _text(e.get("summary")))
        yield (_text(e.get("title")), link, _text(summary, 220),
               _iso(datetime(*when[:6], tzinfo=timezone.utc)) if when else "")


def _starsinsider(page):
    text = html.unescape(page.decode("utf-8", "replace"))
    pattern = (r'"title":"((?:[^"\\]|\\.)+)"[^{}]*?"online_at":"(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)"'
               r'.{0,600}?"url":"([a-z-]+\\/\d+\\/[^"]+)"')
    for title, day, clock, path in re.findall(pattern, text):
        title = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), title)
        yield _text(re.sub(r"\\(.)", r"\1", title)), "https://www.starsinsider.com/" + path.replace("\\/", "/"), "", f"{day}T{clock}Z"


def _moneymade(page):
    text = page.decode("utf-8", "replace")
    for path, body in re.findall(r'<a[^>]+href="(?:https://www\.moneymade\.io)?(/resources/[\w-]+)"[^>]*>(.*?)</a>', text, re.S):
        title = re.search(r"<h[1-4][^>]*>(.*?)</h[1-4]>", body, re.S)
        if not title:
            continue
        when = re.search(r"\b([A-Z][a-z]{2} \d{1,2}, \d{4})\b", _text(body.replace("<!-- -->", "")))
        published = ""
        if when:
            try:
                published = _iso(datetime.strptime(when.group(1), "%b %d, %Y").replace(tzinfo=timezone.utc))
            except ValueError:
                pass
        yield _text(title.group(1)), "https://www.moneymade.io" + path, "", published


PARSERS = {"rss": _rss, "starsinsider": _starsinsider, "moneymade": _moneymade}


def update_bacaan(rows, sources, results, now, normalize_url, make_id):
    """rows = baris tab BACAAN sedia ada; results = [(kandungan, ralat)] ikut turutan sources."""
    out = []
    for src, (content, error) in zip(sources, results):
        items = {r["id"]: r for r in rows if r["source"] == src["name"] and r["id"]}
        found = 0
        try:
            for title, link, summary, published in ([] if error else PARSERS[src["kind"]](content)):
                if not title or not link.startswith("http"):
                    continue
                url = normalize_url(link)
                rid = make_id(url)
                old = items.get(rid, {})
                items[rid] = {"id": rid, "source": src["name"], "type": src["type"], "title": title,
                              "summary": summary or old.get("summary", ""), "url": url,
                              "published_at": old.get("published_at") or published,
                              "added_at": old.get("added_at") or _iso(now)}
                found += 1
        except Exception as exc:  # noqa: BLE001 - satu sumber rosak tidak boleh hentikan pengumpul
            error = f"{type(exc).__name__}: {exc}"
        latest = sorted(items.values(), key=lambda r: r["published_at"] or r["added_at"], reverse=True)[:KEEP]
        out.extend(latest)
        print(f"Bacaan {src['name']}: {found} dijumpai, {len(latest)} disimpan{f', GAGAL {error}' if error else ''}")
    return out
