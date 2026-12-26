/**
 * Kaki Foward - API bacaan untuk terminal (Google Apps Script Web App).
 *
 * Skrip ini ialah jambatan antara Sheet anda dan dunia luar (tiada Google Cloud diperlukan):
 *   - Pengumpul GitHub Actions membaca (action=dump) dan menulis (doPost) dengan WRITE_KEY.
 *   - Terminal membaca berita dengan API_KEY (baca sahaja).
 *
 * Pasang:
 *  1. Buka Google Sheet anda > Extensions > Apps Script, tampal fail ini.
 *  2. Project Settings > Script properties > tambah:
 *       WRITE_KEY = kata rahsia panjang untuk pengumpul (simpan juga dalam GitHub Secrets)
 *       API_KEY   = kata rahsia lain untuk terminal (baca sahaja)
 *  3. Deploy > New deployment > Web app: Execute as "Me", Who has access "Anyone".
 *  4. Salin URL web app (berakhir /exec). Terminal memanggil: URL?key=API_KEY&region=Malaysia&limit=50
 *
 * Parameter (semua pilihan):
 *  key       wajib jika API_KEY ditetapkan
 *  region    contoh Malaysia, ASEAN, UK
 *  category  contoh Kewangan, Sukan
 *  q         carian dalam tajuk/ringkasan
 *  sort      score (lalai) | latest
 *  limit     lalai 100, maks 5000
 *  view      'topics' untuk Bank Cerita, 'cerita' untuk Cerita Pilihan (tab CERITA),
 *            'bacaan' untuk Bacaan Sumber (tab BACAAN), 'viral' untuk Viral Internet (tab VIRAL),
 *            'kucing' untuk Dunia Kucing (tab KUCING)
 *  action    'kumpul' + label=<label> : butang Kumpul dalam terminal (perlu FIRECRAWL_API_KEY dalam Script properties)
 *
 * Butang Kumpul: cari berita untuk satu label (Firecrawl) atau siaran viral Reddit, dan TAMBAH baris ke tab CERITA.
 * Baris dari butang ditanda [KF-BTN <masa>] dalam lajur note dan dipadam selepas 24 jam
 * (setiap kali terminal membaca Cerita Pilihan, setiap kali butang ditekan, dan setiap jam jika
 * pasangPembersihCerita dijalankan sekali). Baris dari tugasan harian Claude tidak disentuh.
 *
 * Pemadaman 24 jam diputuskan oleh pengumpul di GitHub Actions (ia menulis semula tab tanpa
 * baris yang tamat), dan baris yang sudah tamat juga ditapis di sini sebagai lapisan kedua.
 */

var TABS = ['SOURCES', 'ARTICLES', 'SEEN', 'RUN_LOG', 'TRENDS', 'TOPICS', 'BACAAN', 'VIRAL', 'KUCING'];

function doGet(e) {
  var p = (e && e.parameter) || {};
  var props = PropertiesService.getScriptProperties();

  // Pengumpul (GitHub Actions) membaca semua tab: perlu WRITE_KEY
  if (p.action === 'dump') {
    if (!checkWriteKey_(p.key)) return json_({ error: 'unauthorized' });
    var book0 = SpreadsheetApp.getActiveSpreadsheet();
    var tabs = {};
    TABS.forEach(function (name) {
      var sh = book0.getSheetByName(name);
      tabs[name] = sh && sh.getLastRow() > 0 ? sh.getDataRange().getDisplayValues() : [];
    });
    return json_({ tabs: tabs });
  }

  // Terminal membaca berita: perlu API_KEY (kunci baca sahaja)
  var apiKey = props.getProperty('API_KEY');
  if (apiKey && p.key !== apiKey) {
    return json_({ error: 'unauthorized' });
  }

  // Butang "Kumpul" dalam terminal: URL?key=API_KEY&action=kumpul&label=Kewangan
  if (p.action === 'kumpul') return json_(kumpul_(String(p.label || '')));

  // Bank Cerita (topik kekal): URL?key=API_KEY&view=topics
  if (p.view === 'topics') {
    var tb = SpreadsheetApp.getActiveSpreadsheet();
    var topics = readTab_(tb, 'TOPICS').map(function (t) {
      return {
        id: String(t.id), niche: String(t.niche), title: String(t.title), synopsis: String(t.synopsis || ''),
        region: String(t.region || ''), ref: String(t.ref || ''), added_at: String(t.added_at || ''),
        hook_count: Number(t.hook_count) || 0, hook_at: String(t.hook_at || ''), hook_title: String(t.hook_title || ''),
        hook_url: String(t.hook_url || ''), hook_source: String(t.hook_source || '')
      };
    });
    return json_({ topics: topics });
  }

  // Bacaan Sumber (artikel dan video dari bacaan.csv): URL?key=API_KEY&view=bacaan
  if (p.view === 'bacaan') {
    return json_({ bacaan: readTab_(SpreadsheetApp.getActiveSpreadsheet(), 'BACAAN').map(function (b) {
      return {
        id: String(b.id), source: String(b.source || ''), type: String(b.type || ''), title: String(b.title || ''),
        summary: String(b.summary || ''), url: String(b.url || ''),
        published_at: String(b.published_at || ''), added_at: String(b.added_at || '')
      };
    }) });
  }

  // Viral Internet (media sosial dan portal viral dari viral.csv): URL?key=API_KEY&view=viral
  if (p.view === 'viral') {
    try { bersihCerita(); } catch (err) { /* sibuk atau gagal: baris tamat tetap ditapis di bawah */ }
    return json_({ viral: readTab_(SpreadsheetApp.getActiveSpreadsheet(), 'VIRAL').filter(function (v) {
      return !viralTamat_(v.published_at);
    }).map(function (v) {
      return {
        id: String(v.id), type: String(v.type || ''), platform: String(v.platform || ''), group: String(v.group || ''),
        source: String(v.source || ''), title: String(v.title || ''), summary: String(v.summary || ''), url: String(v.url || ''),
        published_at: String(v.published_at || ''), engagement_label: String(v.engagement_label || ''),
        sources_count: Number(v.sources_count) || 1,
        other_sources: String(v.other_sources || '').split(' || ').filter(String).map(function (s) {
          var parts = s.split(' | ');
          return { source: parts[0], url: parts[1] };
        }),
        news_source: String(v.news_source || ''), news_url: String(v.news_url || ''), score: Number(v.score) || 0
      };
    }) });
  }

  // Dunia Kucing (kucing.csv): URL?key=API_KEY&view=kucing. Berita 24 jam, artikel dan URL video 7 hari.
  if (p.view === 'kucing') {
    try { bersihCerita(); } catch (err) { /* sibuk atau gagal: baris tamat tetap ditapis di bawah */ }
    return json_({ kucing: readTab_(SpreadsheetApp.getActiveSpreadsheet(), 'KUCING').filter(function (k) {
      return !viralTamat_(k.published_at, k.type);
    }).map(function (k) {
      return {
        id: String(k.id), type: String(k.type || ''), source: String(k.source || ''), title: String(k.title || ''),
        summary: String(k.summary || ''), url: String(k.url || ''), published_at: String(k.published_at || ''),
        sources_count: Number(k.sources_count) || 1,
        other_sources: String(k.other_sources || '').split(' || ').filter(String).map(function (s) {
          var parts = s.split(' | ');
          return { source: parts[0], url: parts[1] };
        })
      };
    }) });
  }

  // Cerita Pilihan (berita storytelling harian): URL?key=API_KEY&view=cerita
  // Tab CERITA diisi oleh tugasan harian Claude, bukan oleh pengumpul RSS, jadi ia tiada dalam TABS.
  if (p.view === 'cerita') {
    try { bersihCerita(); } catch (err) { /* sibuk atau gagal: cuba lagi pada panggilan seterusnya */ }
    var cerita = readTab_(SpreadsheetApp.getActiveSpreadsheet(), 'CERITA').filter(function (c) {
      return !kumpulTamat_(c.note);                            // lapisan kedua peraturan 24 jam butang
    }).slice(-300).map(function (c) {
      return {
        id: String(c.id), collected_at: ymd_(c.collected_at), label: String(c.label || 'Lain-lain'), niche: String(c.niche || ''),
        score: Number(c.score) || 0, title: String(c.title || ''), angle: String(c.angle || ''),
        fact_status: String(c.fact_status || ''), source: String(c.source || ''), published_at: ymd_(c.published_at),
        url: String(c.url || ''), note: String(c.note || '')
      };
    });
    return json_({ cerita: cerita });
  }

  var cache = CacheService.getScriptCache();
  var cacheKey = 'v1:' + (props.getProperty('DATA_VERSION') || '0') + ':' +
    [p.region, p.category, p.q, p.sort, p.limit].join('|');
  var hit = cache.get(cacheKey);
  if (hit) return ContentService.createTextOutput(hit).setMimeType(ContentService.MimeType.JSON);

  var book = SpreadsheetApp.getActiveSpreadsheet();
  var now = new Date();
  var articles = readTab_(book, 'ARTICLES').filter(function (a) {
    return a.expires_at && new Date(a.expires_at) > now;   // tamat = tidak dihantar
  });

  // statistik sebelum tapisan
  var stats = { total: articles.length, byRegion: {}, byCategory: {}, breaking: 0 };
  articles.forEach(function (a) {
    stats.byRegion[a.region] = (stats.byRegion[a.region] || 0) + 1;
    stats.byCategory[a.category] = (stats.byCategory[a.category] || 0) + 1;
    if (String(a.label).indexOf('BREAKING') >= 0) stats.breaking++;
  });

  if (p.region) articles = articles.filter(function (a) { return a.region === p.region; });
  if (p.category) articles = articles.filter(function (a) { return a.category === p.category; });
  if (p.q) {
    var q = String(p.q).toLowerCase();
    articles = articles.filter(function (a) {
      return (a.title + ' ' + a.summary).toLowerCase().indexOf(q) >= 0;
    });
  }
  if (p.sort === 'latest') {
    articles.sort(function (a, b) { return a.published_at < b.published_at ? 1 : -1; });
  } else {
    articles.sort(function (a, b) { return Number(b.score) - Number(a.score); });
  }
  var limit = Math.min(Number(p.limit) || 100, 5000);

  var out = articles.slice(0, limit).map(function (a) {
    return {
      id: a.id, title: a.title, url: a.url, source: a.source, region: a.region,
      category: a.category, type: a.type, summary: a.summary,
      published_at: a.published_at, expires_at: a.expires_at,
      sources_count: Number(a.sources_count) || 1,
      other_sources: String(a.other_sources || '').split(' || ').filter(String).map(function (s) {
        var parts = s.split(' | ');
        return { source: parts[0], url: parts[1] };
      }),
      score: Number(a.score) || 0,
      labels: String(a.label || '').split(', ').filter(String),
      paid: String(a.paid).toUpperCase() === 'TRUE',
      image: String(a.image_url || '')
    };
  });

  var logs = readTab_(book, 'RUN_LOG');
  var body = JSON.stringify({
    updated_at: logs.length ? logs[logs.length - 1].run_at : null,
    stats: stats,
    trends: readTab_(book, 'TRENDS').slice(0, 10),
    sources: sourceHealth_(book),
    top10: out.slice(0, 10),
    articles: out
  });
  try { cache.put(cacheKey, body, 120); } catch (err) { /* terlalu besar untuk cache: abaikan */ }
  return ContentService.createTextOutput(body).setMimeType(ContentService.MimeType.JSON);
}

/**
 * Pengumpul menulis semula tab penuh: { action: 'write', key: WRITE_KEY, tabs: { NAMA: [[header], ...] } }
 * Semua sel disimpan sebagai teks supaya tarikh ISO tidak ditukar oleh Sheets.
 */
function doPost(e) {
  var body;
  try { body = JSON.parse(e.postData.contents); } catch (err) { return json_({ ok: false, error: 'bad json' }); }
  if (body.action !== 'write' || !checkWriteKey_(body.key)) return json_({ ok: false, error: 'unauthorized' });

  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return json_({ ok: false, error: 'busy' });
  try {
    var book = SpreadsheetApp.getActiveSpreadsheet();
    var written = {};
    Object.keys(body.tabs || {}).forEach(function (name) {
      if (TABS.indexOf(name) < 0) return;                       // hanya tab yang dikenali
      var values = body.tabs[name];
      if (!values || !values.length) return;
      var width = values[0].length;
      var sh = book.getSheetByName(name) || book.insertSheet(name);
      if (sh.getMaxRows() < values.length + 10) sh.insertRowsAfter(sh.getMaxRows(), values.length + 500 - sh.getMaxRows());
      if (sh.getMaxColumns() < width) sh.insertColumnsAfter(sh.getMaxColumns(), width - sh.getMaxColumns());
      var oldRows = sh.getLastRow();
      var range = sh.getRange(1, 1, values.length, width);
      range.setNumberFormat('@');
      range.setValues(values.map(function (r) {
        var row = r.slice(0, width);
        while (row.length < width) row.push('');
        return row.map(String);
      }));
      if (oldRows > values.length) {
        sh.getRange(values.length + 1, 1, oldRows - values.length, Math.max(width, sh.getLastColumn())).clearContent();
      }
      sh.setFrozenRows(1);
      written[name] = values.length - 1;
    });
    PropertiesService.getScriptProperties().setProperty('DATA_VERSION', String(Date.now()));
    return json_({ ok: true, written: written });
  } finally {
    lock.releaseLock();
  }
}

function checkWriteKey_(key) {
  var wk = PropertiesService.getScriptProperties().getProperty('WRITE_KEY');
  return !!wk && key === wk;
}

function readTab_(book, name) {
  var sheet = book.getSheetByName(name);
  if (!sheet) return [];
  var values = sheet.getDataRange().getValues();
  if (values.length < 2) return [];
  var header = values[0];
  return values.slice(1).filter(function (r) { return r[0] !== ''; }).map(function (r) {
    var o = {};
    header.forEach(function (h, i) { o[h] = r[i]; });
    return o;
  });
}

/** Sheets boleh menukar '2026-12-21' kepada tarikh sebenar: pulangkan semula sebagai teks yyyy-mm-dd. */
function ymd_(v) {
  return v instanceof Date ? Utilities.formatDate(v, SpreadsheetApp.getActiveSpreadsheet().getSpreadsheetTimeZone(), 'yyyy-MM-dd') : String(v || '');
}

function sourceHealth_(book) {
  var rows = readTab_(book, 'SOURCES');
  var active = rows.filter(function (s) { return String(s.active).toUpperCase() === 'TRUE'; });
  var failing = active.filter(function (s) { return s.last_error; });
  return { total: rows.length, active: active.length, failing: failing.length };
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

// ======================= Kumpul Cerita (butang dalam terminal) =======================
// Kata kunci ikut label (salinan tab "Kata Kunci" dalam Bank Cerita Storytelling).
// d = carian 24 jam terakhir, w = 7 hari terakhir. Tambah/ubah di sini, kemudian push ke GitHub.
var KUMPUL_KW = {
  'Kewangan': [['Skandal kewangan', 'accounting fraud scandal company', 'd'], ['Pengubahan wang', 'money laundering charged', 'd'],
    ['Kripto', 'crypto fraud stolen funds', 'w'], ['Ponzi', 'Ponzi scheme investors', 'w']],
  'Bisnes': [['Bisnes jatuh', 'startup founder collapse bankruptcy', 'w'], ['Syarikat berjaya', 'how company became billion dollar empire', 'w'],
    ['Pengasas berkuasa', 'founder CEO ousted', 'w'], ['Kegagalan bilion', 'company collapse billions lost', 'w'],
    ['Pengasas berkuasa', 'founder downfall', 'w'], ['Syarikat berjaya', 'brand comeback turnaround story', 'w']],
  'Jenayah': [['Jenayah sebenar', 'cold case solved DNA', 'd'], ['Rompakan', 'museum heist stolen', 'w'], ['Scam cinta', 'romance scam victim', 'w']],
  'Teknologi': [['Siber', 'hacker arrested cyberattack', 'd'], ['Teknologi rumit', 'inside the technology behind', 'w']],
  'Sains': [['Sains', 'scientists surprised discovery', 'w']],
  'Alam Sekitar': [['Alam sekitar', 'wildlife conservation rare species', 'w']],
  'Sukan': [['Sukan', 'underdog athlete makes history', 'w']],
  'Sejarah': [['Misteri', 'decades-old mystery solved', 'd'], ['Arkeologi', 'archaeologists discover ancient', 'd'],
    ['Dokumen rahsia', 'declassified documents reveal history', 'w']],
  'Geopolitik': [['Perisikan', 'spy espionage arrested', 'w'], ['Sekatan', 'sanctions evasion network', 'w']],
  'Kemanusiaan': [['Survival', 'survivor rescued after days', 'w'], ['Kemanusiaan', 'reunited after decades', 'w']],
  'Perang': [['Perang', 'World War II soldier', 'd']],
  'Pertahanan': [['Pertahanan', 'navy submarine warship new weapon', 'd']],
  'Angkasa': [['Angkasa', 'astronomers discover space mission', 'w']],
  'Kesihatan': [['Kesihatan', 'rare disease mystery patient doctors', 'w']],
  'Penerbangan & Maritim': [['Penerbangan & maritim', 'shipwreck found plane crash investigation', 'w']],
  'Budaya & Makanan': [['Budaya & makanan', 'centuries-old tradition last craftsman', 'w']]
};
var KUMPUL_VIRAL = 'Viral Reddit';
var KUMPUL_SUBS = { worldnews: 'Geopolitik', todayilearned: 'Sejarah', nottheonion: 'Kemanusiaan', interestingasfuck: 'Sains',
  UpliftingNews: 'Kemanusiaan', malaysia: 'Kemanusiaan', UnresolvedMysteries: 'Jenayah' };
var KUMPUL_TTL_MS = 24 * 3600 * 1000;
var KUMPUL_MAX_KW = 3, KUMPUL_MAX = 10, KUMPUL_PER_SUB = 3;
var KUMPUL_BLOCK_DOM = ['google.com', 'facebook.com', 'instagram.com', 'tiktok.com', 'x.com', 'twitter.com', 'youtube.com',
  'reddit.com', 'wikipedia.org', 'threads.net', 'threads.com', 'linkedin.com', 'pinterest.com', 'imdb.com'];
var KUMPUL_BLOCK_RE = /\b(recipe|recipes|odds|betting|picks|predictions?|horoscope|sponsored|press release|review:|top \d+|\d+ best)\b/i;
var CERITA_HEAD = ['id', 'collected_at', 'niche', 'label', 'score', 'title', 'angle', 'fact_status', 'source', 'published_at', 'url', 'status', 'note'];

function kumpul_(label) {
  if (label !== KUMPUL_VIRAL && !KUMPUL_KW[label]) return { ok: false, error: 'Label tidak dikenali: ' + label };
  var cache = CacheService.getScriptCache();
  if (cache.get('kumpul:' + label)) return { ok: false, error: 'Baru sahaja dikumpul. Cuba lagi selepas 3 minit.' };
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return { ok: false, error: 'Ada pengumpulan lain sedang berjalan. Cuba sekejap lagi.' };
  try {
    var deleted = bersihCeritaLocked_();
    var sh = ceritaSheet_();
    var values = sh.getLastRow() > 0 ? sh.getDataRange().getDisplayValues() : [CERITA_HEAD];
    var head = values[0].map(function (h) { return String(h).trim().toLowerCase(); });
    var col = function (n) { return head.indexOf(n); };
    var seen = {};
    values.slice(1).forEach(function (r) {
      if (col('url') >= 0 && r[col('url')]) seen[kumpulUrl_(r[col('url')])] = 1;
      if (col('title') >= 0 && r[col('title')]) seen[kumpulKey_(r[col('title')])] = 1;
    });
    var res = label === KUMPUL_VIRAL ? kumpulViral_(seen) : kumpulBerita_(label, seen);

    var now = new Date();
    var tz = 'Asia/Kuala_Lumpur';
    var today = Utilities.formatDate(now, tz, 'yyyy-MM-dd'), compact = today.replace(/-/g, '');
    var maxN = 0;
    values.slice(1).forEach(function (r) {
      var m = String(r[col('id')] || '').match(new RegExp('^C' + compact + '-(\\d+)$'));
      if (m) maxN = Math.max(maxN, Number(m[1]));
    });
    var tag = '[KF-BTN ' + now.toISOString() + '] Butang terminal, dipadam auto selepas 24 jam; ';
    var out = res.rows.map(function (r, i) {
      var o = {
        id: 'C' + compact + '-' + ('0' + (maxN + i + 1)).slice(-2), collected_at: today, niche: r.niche, label: r.label,
        score: '', title: kumpulTitle_(r.title), angle: '', fact_status: r.status, source: r.source,
        published_at: r.published, url: r.url, status: 'Baru', note: kumpulText_(tag + r.note)
      };
      return head.map(function (h) { return o.hasOwnProperty(h) ? String(o[h]) : ''; });
    });
    if (out.length) {
      var range = sh.getRange(sh.getLastRow() + 1, 1, out.length, head.length);
      range.setNumberFormat('@');
      range.setValues(out);
    }
    cache.put('kumpul:' + label, '1', 180);
    return { ok: true, label: label, added: out.length, credits: res.credits, empty: res.empty, skipped_google: res.google,
      failed: res.failed, deleted: deleted };
  } catch (err) {
    return { ok: false, error: String(err && err.message || err) };
  } finally {
    lock.releaseLock();
  }
}

function kumpulBerita_(label, seen) {
  var key = PropertiesService.getScriptProperties().getProperty('FIRECRAWL_API_KEY');
  if (!key) throw new Error('FIRECRAWL_API_KEY belum ditetapkan dalam Script properties');
  var rows = [], empty = [], credits = 0, google = 0;
  KUMPUL_KW[label].forEach(function (k) {
    if (rows.length >= KUMPUL_MAX) return;
    var resp = UrlFetchApp.fetch('https://api.firecrawl.dev/v2/search', {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      headers: { Authorization: 'Bearer ' + key },
      payload: JSON.stringify({ query: k[1], sources: ['news'], limit: 10, tbs: k[2] === 'd' ? 'qdr:d' : 'qdr:w' })
    });
    var code = resp.getResponseCode();
    if (code === 402) throw new Error('Kredit Firecrawl habis');
    if (code === 401) throw new Error('FIRECRAWL_API_KEY tidak sah');
    if (code !== 200) throw new Error('Firecrawl gagal (' + code + ')');
    var body = JSON.parse(resp.getContentText());
    credits += Number(body.creditsUsed || 0);
    var news = (body.data && body.data.news) || [];
    if (!news.length) { empty.push(k[1]); return; }
    var added = 0;
    news.forEach(function (it) {
      if (added >= KUMPUL_MAX_KW || rows.length >= KUMPUL_MAX) return;
      var url = kumpulUrl_(it.url), host = kumpulHost_(url);
      if (!url || !it.title || !/^https:\/\//i.test(url)) return;
      if (/(^|\.)google\.com$/.test(host)) { google++; return; }
      if (KUMPUL_BLOCK_DOM.some(function (d) { return host === d || host.slice(-d.length - 1) === '.' + d; })) return;
      if (KUMPUL_BLOCK_RE.test(it.title)) return;
      if (seen[url] || seen[kumpulKey_(it.title)]) return;
      seen[url] = 1; seen[kumpulKey_(it.title)] = 1;
      rows.push({ niche: k[0], label: label, title: it.title, source: host.replace(/^www\./, ''),
        published: kumpulDate_(it.date), url: url, status: 'Perlu semak',
        note: kumpulNota_(label, 'isi skor & sudut cerita. Ringkasan: ' + String(it.snippet || '').slice(0, 200)) });
      added++;
    });
  });
  return { rows: rows, credits: credits, empty: empty, google: google, failed: [] };
}

function kumpulViral_(seen) {
  var rows = [], failed = [];
  Object.keys(KUMPUL_SUBS).forEach(function (sub) {
    var resp = UrlFetchApp.fetch('https://www.reddit.com/r/' + sub + '/top.json?t=day&limit=15&raw_json=1', {
      headers: { 'User-Agent': 'KakiFowardTerminal/1.0' }, muteHttpExceptions: true });
    if (resp.getResponseCode() !== 200) { failed.push(sub + ' (' + resp.getResponseCode() + ')'); return; }
    var posts;
    try { posts = JSON.parse(resp.getContentText()).data.children.map(function (c) { return c.data; }); }
    catch (err) { failed.push(sub); return; }
    var added = 0;
    posts.forEach(function (x) {
      if (added >= KUMPUL_PER_SUB || x.stickied || x.over_18) return;
      var perm = 'https://www.reddit.com/comments/' + x.id;
      var ext = x.url && /^https:\/\//i.test(x.url) && !/(redd\.it|reddit\.com)/i.test(x.url) ? kumpulUrl_(x.url) : '';
      var url = ext || perm;
      if (seen[url] || seen[perm] || seen[kumpulKey_(x.title)]) return;
      seen[url] = 1; seen[perm] = 1; seen[kumpulKey_(x.title)] = 1;
      var label = KUMPUL_SUBS[sub];
      rows.push({ niche: KUMPUL_VIRAL, label: label, title: x.title,
        source: ext ? kumpulHost_(ext).replace(/^www\./, '') + ' (via r/' + sub + ')' : 'Reddit r/' + sub,
        published: x.created_utc ? Utilities.formatDate(new Date(x.created_utc * 1000), 'Asia/Kuala_Lumpur', 'yyyy-MM-dd') : '',
        url: url, status: 'Viral, perlu semak',
        note: kumpulNota_(label, 'Viral Reddit: ' + x.score + ' upvote, ' + x.num_comments + ' komen; ' + perm + '; label anggaran, semak') });
      added++;
    });
  });
  return { rows: rows, credits: 0, empty: [], google: 0, failed: failed };
}

/** Padam baris butang ([KF-BTN masa]) yang lebih 24 jam dari tab CERITA. */
function bersihCerita() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return 0;
  try { bersihTamatLocked_('VIRAL'); bersihTamatLocked_('KUCING'); return bersihCeritaLocked_(); } finally { lock.releaseLock(); }
}

/** Viral Internet dan Dunia Kucing: padam baris yang tamat tempoh walaupun pengumpul GitHub terhenti. */
function bersihTamatLocked_(tab) {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(tab);
  if (!sh || sh.getLastRow() < 2) return 0;
  var values = sh.getDataRange().getDisplayValues(), width = values[0].length, col = values[0].indexOf('published_at'), typ = values[0].indexOf('type');
  if (col < 0) return 0;
  var keep = values.slice(1).filter(function (r) { return !viralTamat_(r[col], r[typ]); });
  var n = values.length - 1 - keep.length;
  if (!n) return 0;
  sh.getRange(2, 1, values.length - 1, width).clearContent();
  if (keep.length) sh.getRange(2, 1, keep.length, width).setNumberFormat('@').setValues(keep);
  return n;
}

/** Artikel dan video (Dunia Kucing) 7 hari; yang lain 24 jam. */
function viralTamat_(published, type) {
  var t = Date.parse(published);
  return isNaN(t) || Date.now() - t > (type === 'artikel' || type === 'video' ? 7 : 1) * 24 * 3600 * 1000;       // tiada masa sah = dibuang
}

function bersihCeritaLocked_() {
  var sh = ceritaSheet_();
  if (sh.getLastRow() < 2) return 0;
  var values = sh.getDataRange().getDisplayValues();
  var cn = values[0].map(function (h) { return String(h).trim().toLowerCase(); }).indexOf('note');
  if (cn < 0) return 0;
  var n = 0;
  for (var i = values.length - 1; i >= 1; i--) {          // dari bawah supaya nombor baris tidak beralih
    if (kumpulTamat_(values[i][cn])) { sh.deleteRow(i + 1); n++; }
  }
  return n;
}

/** Jalankan SEKALI dari editor (pilih fungsi ini > Run) untuk pembersihan setiap jam walaupun terminal tidak dibuka. */
function pasangPembersihCerita() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'bersihCerita') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('bersihCerita').timeBased().everyHours(1).create();
  Logger.log('Pembersih CERITA dipasang (setiap jam). Dipadam sekarang: ' + bersihCerita());
}

function ceritaSheet_() {
  var book = SpreadsheetApp.getActiveSpreadsheet();
  var sh = book.getSheetByName('CERITA');
  if (!sh) { sh = book.insertSheet('CERITA'); sh.appendRow(CERITA_HEAD); sh.setFrozenRows(1); }
  return sh;
}

function kumpulTamat_(note) {
  var m = String(note || '').match(/\[KF-BTN ([^\]]+)\]/);
  if (!m) return false;
  var t = Date.parse(m[1]);
  return !isNaN(t) && Date.now() - t > KUMPUL_TTL_MS;
}

function kumpulUrl_(u) {
  return String(u || '').trim().replace(/[?&](utm_[^=&]+|syn-[^=&]+|fbclid|gclid)=[^&]*/g, '').replace(/[?&]$/, '').replace(/\/$/, '');
}
function kumpulHost_(u) { var m = String(u).match(/^https?:\/\/([^\/?#]+)/i); return m ? m[1].toLowerCase() : ''; }
function kumpulKey_(t) { return 't:' + String(t).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim().slice(0, 60); }
function kumpulTitle_(t) {
  t = String(t).trim();
  if (/^'/.test(t)) t = t.replace(/^'([^']*)'/, '\u201c$1\u201d').replace(/^'/, '\u201c');
  return t.replace(/^[=+\-]+\s*/, '');
}
function kumpulText_(t) { return String(t).replace(/^[=+\-']+/, ''); }
function kumpulNota_(label, base) {
  if (label === 'Perang' || label === 'Pertahanan') base += '; jika konflik sedang berlaku: Konflik sedang berlaku, cari sumber kedua';
  if (label === 'Kesihatan') base += '; Topik kesihatan, elak nasihat perubatan';
  return base;
}
function kumpulDate_(s) {
  s = String(s || '').toLowerCase();
  var d = new Date(), m, tz = 'Asia/Kuala_Lumpur';
  if ((m = s.match(/(\d+)\s*(minute|min|hour)s?\s*ago/))) { if (m[2] === 'hour') d = new Date(d.getTime() - m[1] * 3600e3); }
  else if ((m = s.match(/(\d+)\s*days?\s*ago/))) d = new Date(d.getTime() - m[1] * 86400e3);
  else if ((m = s.match(/(\d+)\s*weeks?\s*ago/))) d = new Date(d.getTime() - m[1] * 7 * 86400e3);
  else { var p = new Date(s); if (isNaN(p.getTime())) return ''; d = p; }
  return Utilities.formatDate(d, tz, 'yyyy-MM-dd');
}
