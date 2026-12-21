/**
 * Kaki Foward - pengemas kini automatik Apps Script.
 *
 * Setiap jam, skrip ini membandingkan fail Code.gs dalam projek ini dengan versi terkini di
 * repo GitHub anda. Jika berbeza, ia menggantikan Code.gs, membuat versi baru dan mengemas kini
 * deployment Web App yang sedia ada (URL /exec kekal sama).
 *
 * Keselamatan:
 *  - Hanya mengambil dari repo dan cawangan yang ditetapkan di bawah (repo anda sendiri).
 *  - Hanya fail dalam SYNC_FILES diganti. Kemaskini.gs, Pencetus.gs dan appsscript.json tidak disentuh.
 *  - Tiada token Google disimpan di GitHub: kerja dibuat dengan kebenaran akaun anda sendiri.
 *
 * Persediaan (sekali):
 *  1. Hidupkan "Google Apps Script API" di https://script.google.com/home/usersettings
 *  2. Ganti appsscript.json dengan versi dalam repo (Project Settings > tandakan
 *     "Show appsscript.json manifest file in editor").
 *  3. Pilih fungsi pasangKemaskini > Run > benarkan kebenaran.
 */

var KM_REPO = 'KF-maker888/kaki-foward-collector';
var KM_BRANCH = 'main';
// nama fail dalam projek Apps Script  ->  laluan fail dalam repo
var SYNC_FILES = { 'Code': 'apps-script/Code.gs' };

function pasangKemaskini() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'kemaskiniAuto') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('kemaskiniAuto').timeBased().everyHours(1).create();
  var hasil = kemaskiniSekarang();
  Logger.log('Pengemas kini dipasang (setiap jam). ' + hasil);
}

function buangKemaskini() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'kemaskiniAuto') ScriptApp.deleteTrigger(t);
  });
  Logger.log('Pengemas kini automatik dimatikan.');
}

function kemaskiniAuto() {
  try {
    Logger.log(kemaskiniSekarang());
  } catch (err) {
    Logger.log('Kemas kini gagal: ' + err.message);
    PropertiesService.getScriptProperties().setProperty('KM_LAST_ERROR', new Date().toISOString() + ' ' + err.message);
  }
}

/** Boleh juga di-Run terus untuk kemas kini serta-merta. */
function kemaskiniSekarang() {
  var scriptId = ScriptApp.getScriptId();
  var api = 'https://script.googleapis.com/v1/projects/' + scriptId;
  var headers = { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() };

  var content = km_json_(UrlFetchApp.fetch(api + '/content', { headers: headers, muteHttpExceptions: true }), 'baca kod projek');
  var files = content.files || [];
  var changed = [];

  Object.keys(SYNC_FILES).forEach(function (name) {
    var url = 'https://raw.githubusercontent.com/' + KM_REPO + '/' + KM_BRANCH + '/' + SYNC_FILES[name] + '?t=' + Date.now();
    var resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
    if (resp.getResponseCode() !== 200) throw new Error('GitHub ' + resp.getResponseCode() + ' untuk ' + SYNC_FILES[name]);
    var source = resp.getContentText();
    if (source.length < 200 || source.indexOf('function ') < 0) throw new Error('Kod dari GitHub nampak tidak lengkap: ' + SYNC_FILES[name]);
    if (name === 'Code' && source.indexOf('function doGet') < 0) throw new Error('Code.gs dari GitHub tiada doGet: dibatalkan.');

    var file = files.filter(function (f) { return f.name === name && f.type === 'SERVER_JS'; })[0];
    if (file && file.source === source) return;
    if (file) file.source = source;
    else files.push({ name: name, type: 'SERVER_JS', source: source });
    changed.push(name);
  });

  if (!changed.length) return 'Tiada perubahan: kod sudah terkini.';

  km_json_(UrlFetchApp.fetch(api + '/content', {
    method: 'put', contentType: 'application/json', headers: headers, muteHttpExceptions: true,
    payload: JSON.stringify({ files: files })
  }), 'simpan kod');

  var version = km_json_(UrlFetchApp.fetch(api + '/versions', {
    method: 'post', contentType: 'application/json', headers: headers, muteHttpExceptions: true,
    payload: JSON.stringify({ description: 'Auto dari GitHub ' + new Date().toISOString() })
  }), 'buat versi');

  var depId = PropertiesService.getScriptProperties().getProperty('DEPLOYMENT_ID') || km_findWebApp_(api, headers);
  km_json_(UrlFetchApp.fetch(api + '/deployments/' + depId, {
    method: 'put', contentType: 'application/json', headers: headers, muteHttpExceptions: true,
    payload: JSON.stringify({ deploymentConfig: {
      scriptId: scriptId, versionNumber: version.versionNumber, manifestFileName: 'appsscript',
      description: 'Auto v' + version.versionNumber
    } })
  }), 'kemas kini deployment');

  var props = PropertiesService.getScriptProperties();
  props.setProperty('KM_LAST_UPDATE', new Date().toISOString() + ' v' + version.versionNumber + ' (' + changed.join(', ') + ')');
  props.deleteProperty('KM_LAST_ERROR');
  return 'Dikemas kini: ' + changed.join(', ') + ' -> versi ' + version.versionNumber + ', deployment ' + depId;
}

function km_findWebApp_(api, headers) {
  var data = km_json_(UrlFetchApp.fetch(api + '/deployments', { headers: headers, muteHttpExceptions: true }), 'senarai deployment');
  var webapps = (data.deployments || []).filter(function (d) {
    return d.deploymentConfig && d.deploymentConfig.versionNumber &&
      (d.entryPoints || []).some(function (e) { return e.entryPointType === 'WEB_APP'; });
  });
  if (!webapps.length) throw new Error('Tiada deployment Web App ditemui.');
  if (webapps.length > 1) {
    webapps.sort(function (a, b) { return String(b.updateTime).localeCompare(String(a.updateTime)); });
    Logger.log('Lebih dari satu Web App; guna yang terbaru: ' + webapps[0].deploymentId +
      '. Untuk pilih sendiri, tetapkan Script property DEPLOYMENT_ID.');
  }
  return webapps[0].deploymentId;
}

function km_json_(resp, what) {
  var code = resp.getResponseCode();
  var text = resp.getContentText();
  if (code >= 300) {
    var hint = code === 403 ? ' (Hidupkan Google Apps Script API di script.google.com/home/usersettings, dan pastikan appsscript.json terkini)' : '';
    throw new Error('Gagal ' + what + ': HTTP ' + code + hint + ' ' + text.slice(0, 200));
  }
  return text ? JSON.parse(text) : {};
}
