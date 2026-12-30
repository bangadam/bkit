# ADR-0020 — Unduhan, upload banyak file, dan sertifikat lokal

- Status: accepted (disetujui Adam 2026-12-30); poin 1–3 diimplementasikan 2026-12-30; sisanya menyusul
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0011
- Mengubah: aturan `--upload-root` di spec 0001

## Konteks

| Uji | `bkit` | `playwright-cli` |
|---|---|---|
| Klik link unduh | sukses, tidak ada file | `r.csv` tersimpan |
| Upload dua file | tidak bisa: satu file, dari folder yang ditetapkan saat `open`, dan wajib `--lock-origin` | bisa, dari mana saja |
| HTTPS dengan sertifikat buatan sendiri | ditolak, tanpa opsi | ditolak secara default |

Terverifikasi:

- Dormer dengan `downloadDirectory` menyimpan file dan mengirim `download.finished` berisi path; nama aslinya ada di `suggestedName` pada `download.started`.
- Tab popup **tidak** mewarisi `downloadDirectory`: unduhan dari popup tidak tersimpan.
- API publik `runOpenPanelWith` menerima dua file sekaligus (`one.txt,two.txt` terbaca halaman).
- Menerima sertifikat hanya untuk `localhost`/`127.0.0.1` lewat delegate publik berhasil, untuk halaman maupun `fetch`. Tanpa itu, error -1202.

## Keputusan

**Unduhan**

1. Tiap tab dibuka dengan `downloadDirectory` = `<root>/sessions/<name>/downloads` (0700). Setelah selesai, file diberi nama `<nomor>-<suggestedName>`, tanpa karakter path.
2. `downloads` menampilkan nomor, nama, ukuran, status, dan path. `wait download` menunggu unduhan berikutnya selesai.
3. Folder itu dihapus saat session berakhir, kecuali `open --download-dir DIR` diberikan. File yang sudah ada di `DIR` tidak pernah ditimpa.

**Upload**

4. `upload REF FILE...` menerima satu atau lebih file dari path mana pun. File yang disebut di command adalah izinnya; halaman tidak pernah bisa memilih file sendiri.
5. `--upload-root` menjadi pembatas opsional: bila diberikan, file di luarnya ditolak. `--lock-origin` tidak lagi wajib.
6. Butuh perubahan engine: daftar path, dan upload tanpa `lockOrigin`. Yang kedua adalah kebijakan yang sengaja dipasang hulu, jadi ditanyakan lewat issue lebih dulu (seperti ADR-0013 poin 6). Sampai ada, aturan lama berlaku dan pesan errornya menyebut syaratnya.

**Sertifikat**

7. `open --trust-localhost` menerima sertifikat tidak valid **hanya** untuk `localhost`, `*.localhost`, `127.0.0.1`, dan `::1`. Butuh perubahan engine.
8. Tidak ada opsi untuk mengabaikan sertifikat host lain. Di staging, sertifikat yang salah adalah temuan, bukan gangguan.

## Konsekuensi

- Butir 1–3 bisa dikerjakan tanpa mengubah engine, kecuali unduhan dari popup.
- Isi unduhan bisa berupa data pribadi. Karena itu foldernya 0700 dan dihapus secara default.
- Batas 16 MiB per file upload dari engine tetap berlaku dan disebut di pesan error.
- **Asumsi, belum diuji:** `*.localhost` dan `::1` diperlakukan sama oleh WebKit.

## Amendemen 2026-12-30 — unduhan dari popup di engine resmi

Verifikator menolak langkah 1–4 karena unduhan dari popup hilang tanpa tanda: klik exit 0, lalu `downloads` menjawab `No downloads`. Engine `24a24bd` tidak menyimpannya dan tidak selalu memberi event.

- Bila engine tidak bisa mewariskan folder unduhan ke popup, `downloads` dan `wait download` **selalu** menyebutnya, juga saat daftarnya kosong: `popup downloads are not saved by this engine`. `--json` memuat `popup_downloads:false`.
- Laporan aksi yang membuka popup menyebut hal yang sama. `wait download` memakai seluruh batas waktu yang diminta (ADR-0006); bila habis, pesan dari client menyarankan `bkit downloads` dan menyebut bahwa unduhan popup mungkin tidak disimpan.
- Di fork (ADR-0022) popup mewarisi folder unduhan, jadi kalimat itu tidak muncul.

## Amendemen 2026-12-30 — sertifikat di iframe

Poin 7 berlaku untuk setiap koneksi: halaman, iframe, `fetch`, gambar, skrip, dan WebSocket. Terverifikasi di fork: iframe dari `127.0.0.1.nip.io` tidak termuat dan servernya tidak pernah dihubungi, sedangkan `localhost` termuat. Uji di engine mencakup 40 kombinasi host, sertifikat, dan urutan, tanpa satu pun koneksi asing.

**Alarm palsu, dicatat supaya tidak terulang:** laporan bahwa iframe asing diterima berasal dari test yang memuat `https://127.1`. URL itu dinormalkan menjadi `127.0.0.1`, host yang memang diizinkan. Karena itu tidak ada larangan khusus untuk iframe HTTPS; iframe asing dengan sertifikat sah harus tetap termuat.
