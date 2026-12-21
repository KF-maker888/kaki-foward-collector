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
 *  view      'topics' untuk Bank Cerita, 'cerita' untuk Cerita Pilihan (tab CERITA)
 *
 * Pemadaman 24 jam diputuskan oleh pengumpul di GitHub Actions (ia menulis semula tab tanpa
 * baris yang tamat), dan baris yang sudah tamat juga ditapis di sini sebagai lapisan kedua.
 */

var TABS = ['SOURCES', 'ARTICLES', 'SEEN', 'RUN_LOG', 'TRENDS', 'TOPICS'];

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

  // Cerita Pilihan (berita storytelling harian): URL?key=API_KEY&view=cerita
  // Tab CERITA diisi oleh tugasan harian Claude, bukan oleh pengumpul RSS, jadi ia tiada dalam TABS.
  if (p.view === 'cerita') {
    var cerita = readTab_(SpreadsheetApp.getActiveSpreadsheet(), 'CERITA').slice(-300).map(function (c) {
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
