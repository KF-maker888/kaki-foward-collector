/**
 * Kaki Foward - pencetus pengumpul setiap 15 minit.
 *
 * Jadual "schedule" GitHub Actions tidak dijamin (boleh lewat atau tidak bermula untuk repo baharu).
 * Fail ini membuat Apps Script menekan "Run workflow" bagi pihak anda setiap 15 minit.
 * Setiap panggilan mengambil kira-kira 1 saat, jauh di bawah had trigger Apps Script.
 *
 * Pasang (sekali sahaja):
 *  1. Buat token GitHub (fine-grained) di https://github.com/settings/personal-access-tokens/new
 *       - Repository access: Only select repositories -> kaki-foward-collector
 *       - Permissions -> Repository permissions -> Actions: Read and write
 *  2. Apps Script: Project Settings -> Script properties -> tambah GH_TOKEN = token itu.
 *  3. Dalam editor, pilih fungsi installTrigger di bar atas -> Run -> benarkan akses.
 *     Ia memasang jadual 15 minit dan terus menjalankan pengumpul sekali.
 *
 * Untuk berhenti: jalankan removeTrigger.
 */

var GH_REPO = 'KF-maker888/kaki-foward-collector';
var GH_WORKFLOW = 'collect.yml';

function triggerCollector() {
  var token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) throw new Error('GH_TOKEN belum ditetapkan dalam Script properties.');
  var url = 'https://api.github.com/repos/' + GH_REPO + '/actions/workflows/' + GH_WORKFLOW + '/dispatches';
  var resp = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    payload: JSON.stringify({ ref: 'main' }),
    muteHttpExceptions: true
  });
  var code = resp.getResponseCode();
  if (code !== 204 && code !== 200) {
    throw new Error('GitHub menolak (' + code + '): ' + resp.getContentText().slice(0, 300));
  }
  Logger.log('Pengumpul dicetuskan: ' + new Date().toISOString());
}

function installTrigger() {
  removeTrigger();
  ScriptApp.newTrigger('triggerCollector').timeBased().everyMinutes(15).create();
  triggerCollector();
  Logger.log('Jadual 15 minit dipasang, dan pengumpul baru sahaja dijalankan.');
}

function removeTrigger() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'triggerCollector') ScriptApp.deleteTrigger(t);
  });
}
