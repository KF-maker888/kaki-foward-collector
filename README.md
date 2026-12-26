# Kaki Foward – pengumpul berita 24 jam (versi percuma)

Kutip berita dari 109 suapan RSS + Google Trends Malaysia setiap 15 minit, simpan dalam Google Sheet hanya 24 jam, dan sediakan API JSON untuk terminal.

```
GitHub Actions (setiap 15 min)  →  Google Sheet  →  Apps Script Web App (JSON)  →  Terminal (Vercel)
 collector/collect.py               ARTICLES           apps-script/Code.gs
```

Kos: RM0. **Tiada Google Cloud atau service account diperlukan.** Apps Script dalam Sheet anda menjadi jambatan: pengumpul di GitHub membaca dan menulis melaluinya dengan kata rahsia `WRITE_KEY`, dan terminal membaca melaluinya dengan `API_KEY` (baca sahaja).

Repo GitHub mesti **awam (public)** supaya minit GitHub Actions percuma tanpa had. Kata rahsia disimpan dalam GitHub Secrets, jadi Sheet anda kekal peribadi.

## Isi folder

| Fail | Fungsi |
| --- | --- |
| `collector/collect.py` | Kutip RSS, tapis 24 jam & bahasa, buang duplikat, kategori, skor, label, padam baris tamat |
| `sources.csv` | 109 sumber (wilayah, topik, kewangan). Diisi ke tab `SOURCES` secara automatik pada larian pertama |
| `.github/workflows/collect.yml` | Jadual setiap 15 minit + butang jalankan manual |
| `apps-script/Code.gs` | Jambatan Sheet: dibaca/ditulis oleh pengumpul, dibaca oleh terminal |
| `requirements.txt` | Pustaka Python |

## Pasang (sekitar 15 minit)

### 1. Google Sheet + Apps Script
1. Cipta Google Sheet kosong baharu, contohnya "Kaki Foward Data".
2. Dalam Sheet: **Extensions → Apps Script** → padam kod asal → tampal seluruh `apps-script/Code.gs` → **Save**.
3. **Project Settings** (ikon gear) → **Script properties** → tambah dua:
   - `WRITE_KEY` = kata rahsia panjang (contoh: 40 huruf dan nombor rawak). Untuk pengumpul.
   - `API_KEY` = kata rahsia lain. Untuk terminal (baca sahaja).
4. **Deploy → New deployment** → ikon gear → **Web app**:
   - Execute as: **Me**
   - Who has access: **Anyone**
   - **Deploy** → **Authorize access** → pilih akaun anda → jika keluar "Google hasn't verified this app", tekan **Advanced → Go to (nama projek)** → **Allow**. Ini skrip anda sendiri.
5. Salin **Web app URL** (berakhir `/exec`).
6. Uji di pelayar: `WEB_APP_URL?action=dump&key=WRITE_KEY` → anda patut nampak `{"tabs":{...}}`.

Jika anda ubah `Code.gs` kemudian: **Deploy → Manage deployments → Edit (pensel) → Version: New version → Deploy**. URL kekal sama.

### 2. Repo GitHub
1. Cipta repo **public** baharu di https://github.com/new, contohnya `kaki-foward-collector`.
2. Muat naik semua fail dalam folder ini (termasuk folder `.github`).
3. **Settings → Secrets and variables → Actions → New repository secret**:
   - `APPS_SCRIPT_URL` = Web app URL dari langkah 1.5
   - `WRITE_KEY` = kata rahsia yang sama dengan Script property `WRITE_KEY`
4. Tab **Actions** → pilih `kutip-berita` → **Run workflow**. Larian pertama mencipta tab `SOURCES`, `ARTICLES`, `SEEN`, `RUN_LOG`, `TRENDS` dalam Sheet.
5. Selepas itu ia berjalan sendiri setiap 15 minit (masa sebenar mungkin lewat beberapa minit, ini biasa untuk jadual GitHub).
6. Repo awam: GitHub mematikan jadual selepas 60 hari tanpa aktiviti dalam repo dan menghantar emel amaran dahulu. Buat satu commit kecil (contohnya kemas kini `sources.csv`) atau tekan **Enable workflow** di tab Actions untuk menghidupkannya semula.

### 3. Uji API untuk terminal
Buka `WEB_APP_URL?key=API_KEY&limit=10` → anda patut nampak JSON berita. URL dan `API_KEY` ini yang akan digunakan oleh terminal di Vercel.

### 4. Pencetus 15 minit (disyorkan)
Jadual `schedule` GitHub tidak dijamin dan boleh tidak bermula untuk repo baharu. Untuk kutipan yang tepat setiap 15 minit, biar Apps Script menekan "Run workflow":

1. Buat token di https://github.com/settings/personal-access-tokens/new
   - Token name: `kaki-foward-pencetus`, Expiration: pilih tempoh (contoh 1 tahun)
   - Repository access: **Only select repositories** → `kaki-foward-collector`
   - Permissions → Repository permissions → **Actions: Read and write**
   - **Generate token** → salin token (hanya dipaparkan sekali)
2. Apps Script → **Project Settings → Script properties** → tambah `GH_TOKEN` = token itu.
3. Apps Script → tanda **+** di sebelah Files → **Script** → namakan `Pencetus` → tampal `apps-script/Pencetus.gs` → **Save**.
4. Di bar atas editor, pilih fungsi **installTrigger** → **Run** → benarkan akses.
5. Semak: tab **Actions** di GitHub patut menunjukkan larian baharu dalam masa beberapa saat, dan seterusnya setiap 15 minit.

Bila token tamat tempoh, buat token baharu dan gantikan `GH_TOKEN`.

## Urus sumber

Semua sumber ada dalam tab `SOURCES` (bukan dalam kod):

- Tukar `active` kepada `FALSE` untuk matikan satu sumber, atau tambah baris baharu untuk sumber baharu.
- `last_error` menunjukkan kenapa suapan gagal. Suapan yang gagal lebih 72 jam dimatikan automatik.
- **Bank Negara Malaysia** dimatikan dahulu: salin URL RSS dari butang RSS di https://www.bnm.gov.my/press-releases ke lajur `url`, kemudian set `active` = `TRUE`.
- Lajur `paid` = `TRUE` menandakan portal berbayar (FT, Bloomberg, WSJ, Nikkei dan lain-lain). Tajuk, ringkasan dan URL tetap dikutip.

## Peraturan 24 jam

1. Artikel dengan masa terbit lebih 24 jam lalu, atau tanpa masa terbit, ditolak semasa kutipan.
2. Setiap kitaran memadam baris yang `expires_at` sudah lepas (paling lewat 24 jam 15 minit).
3. Hash ID artikel yang dipadam disimpan 48 jam dalam tab `SEEN` (hash sahaja, tiada tajuk atau kandungan) supaya tidak masuk semula.
4. `RUN_LOG` juga hanya simpan 24 jam. Tiada data ditulis ke repo Git.

Nota: sejarah versi Google Sheets masih menyimpan salinan lama dan tidak boleh dimatikan. Jika mahu tiada jejak langsung, cipta Sheet baharu setiap minggu dan buang yang lama.

## Buang duplikat (versi percuma)

- URL sama (selepas buang `utm_*`) → dilangkau.
- Tajuk serupa ≥ 75% (`TITLE_SIMILARITY` dalam `collect.py`) dalam 12 jam → digabung jadi satu baris. Portal lain masuk ke `other_sources` dan `sources_count` bertambah.
- Wakil cerita: portal Malaysia diutamakan, kemudian agensi berita.
- Had: cerita sama dalam BM dan English, atau tajuk yang ditulis sangat berbeza, belum digabung. Ini memerlukan model AI (pengesan maksud) yang lebih sesuai di VPS berbayar.

## Lajur `ARTICLES`

`id, title, url, source, region, lang, category, type, summary, published_at, fetched_at, expires_at, sources_count, other_sources, score, label, paid, used_for, member_ids`

`label` boleh mengandungi `BREAKING` (bawah 2 jam, 3+ portal), `KADAR FAEDAH` (bank pusat atau berita kadar faedah), `TRENDING` (skor ≥ 70).


### 5. Kemas kini automatik Apps Script (sekali sahaja)
Selepas ini, setiap perubahan pada `apps-script/Code.gs` dalam repo masuk sendiri ke Apps Script dalam masa 1 jam, dan URL `/exec` kekal sama.

1. Hidupkan **Google Apps Script API**: https://script.google.com/home/usersettings
2. Dalam editor Apps Script: **Project Settings** > tandakan **Show "appsscript.json" manifest file in editor**. Buka `appsscript.json` dan ganti isinya dengan `apps-script/appsscript.json` dari repo.
3. Ganti `Code.gs` dengan versi terkini dari repo (kali terakhir secara manual).
4. Tambah fail skrip baru `Kemaskini` dan tampal isi `apps-script/Kemaskini.gs`.
5. Pilih fungsi **pasangKemaskini** > **Run** > benarkan kebenaran.
6. Semak Execution log: patut keluar "Pengemas kini dipasang (setiap jam)".

Hanya `Code.gs` yang diganti secara automatik. Untuk kemas kini serta-merta, Run `kemaskiniSekarang`. Untuk mematikan, Run `buangKemaskini`.
Status terakhir disimpan dalam Script properties `KM_LAST_UPDATE` dan `KM_LAST_ERROR`.

## Bacaan Sumber

Menu di bawah Bank Cerita dalam terminal. Senarai sumber ada dalam `bacaan.csv`; tambah satu baris RSS (`kind` = `rss`) untuk sumber baharu. Pengumpul menyimpan 30 item terkini setiap sumber dalam tab `BACAAN`.

## Headline utama

Setiap kitaran, 3 cerita teratas di muka depan setiap portal dalam `headlines.csv` ditanda `HEADLINE` dan masuk ke "Viral sekarang". Label kekal 6 jam selepas cerita turun dari muka depan. Lajur `pattern` ialah regex URL artikel portal itu.

## Viral Internet

Menu tersendiri dalam terminal untuk cerita viral dari sumber yang tiada dalam `sources.csv`: portal viral tempatan dan luar negara, trending X Malaysia, Bluesky, Mastodon, Telegram dan Wikipedia BM. Senarainya dalam `viral.csv`; tambah satu baris RSS (`kind` = `rss`) untuk sumber baharu.

- Tiada baris melebihi 24 jam dalam tab `VIRAL`: pengumpul membuang pada 23 jam 30 minit, dan Code.gs memadam baki setiap kali terminal dibuka (serta setiap jam jika `pasangPembersihCerita` dipasang). Topik trending diganti setiap kitaran.
- Skor: kesegaran, bilangan sumber yang membawa cerita sama, tindak balas (tontonan atau perkongsian), dan cerita Malaysia.
- Satu cerita dipapar sekali: cerita sama dari sumber lain digabung, dan cerita yang sudah ada dalam `ARTICLES` disorok dalam menu ini (butang "Dah ada dalam berita" memaparkannya).
- `news_source` diisi bila cerita serupa ada dalam `ARTICLES`. Padanan ini automatik, jadi semak dahulu sebelum terbit.
- Reddit, Threads, Facebook, Instagram dan TikTok tiada di sini kerana platform itu menyekat bacaan automatik percuma.

## Dunia Kucing

Menu di bawah KATEGORI dalam terminal. Sumbernya dalam `kucing.csv` (`type`: `berita`, `artikel`, `video`; `filter` = `tapis` menyimpan hanya tajuk tentang kucing). Berita dan cerita viral sedia ada tentang kucing juga dimasukkan.

- Berita disimpan 24 jam. Artikel dan URL video disimpan 7 hari. Baris tamat dipadam oleh pengumpul dan oleh Code.gs.
- Video: hanya tajuk, nama saluran dan URL disimpan. Tiada video, gambar atau penerangan diambil.
- Satu cerita dipapar sekali; sumber lain masuk ke `other_sources`.
