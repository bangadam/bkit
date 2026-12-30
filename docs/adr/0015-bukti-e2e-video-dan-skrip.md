# ADR-0015 — Bukti E2E: video direkam engine, skrip berupa daftar command

- Status: accepted (disetujui Adam 2026-12-30), belum diimplementasikan
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0012, ADR-0013
- Memajukan: video dan trace dari fase 6 (CONTEXT §9)

## Konteks

Pemakaian `playwright-cli` yang paling sulit diganti adalah bukti E2E. Skill `annotated-e2e-acceptance` memakai `run-code` untuk memuat `proof-driver.js`, yang bergantung pada `page.screencast` (rekam + overlay), `boundingBox`, `pressSequentially`, dan locator. Kebijakan Software Factory juga meminta video, screenshot, dan trace.

Fakta:

- Dormer mengambil 121 gambar dalam 4 s (30,2/detik) pada 1440×900 dari halaman yang bergerak, sambil 12 klik dikirim dan semuanya diterima. **121 dari 121 gambar berbeda**; jeda p95 41 ms, terlama 44 ms.
- Encode H.264 dengan `AVAssetWriter` sambil memotret: 151 frame dalam 5 s, 0 terlewat.
- **Jebakan:** prototipe pertama melaporkan 30 fps lancar, padahal videonya beku. WebKit menghentikan gambar di jendela tersembunyi (0 frame digambar, 1 gambar unik dari 50 sampel). Dormer sudah mencegahnya; WKWebView biasa tidak.
- **Daemon tidak bisa menjadi perekam.** Panggilan pada satu tab antre: `preview_capture` yang dikirim saat `preview_wait_for` berjalan baru dibalas setelah wait selesai (2,01 s). Video akan berhenti persis di bagian yang ingin dibuktikan.
- `media_transcode` menerima file video, tab Scene, atau IOSurface; bukan rangkaian PNG dari tab WebKit.

## Keputusan

1. **Perekaman ada di engine**, berjalan bersamaan dengan aksi pada tab yang sama. Hasil MP4 H.264. Command: `video-start FILE`, `video-stop`.
2. **Penanda digambar engine di atas gambar, bukan di DOM halaman**: `mark REF`, `pointer on|off`. Halaman yang diuji tidak berubah, dan aturan CSP halaman tidak menghalangi.
3. **Timeline** ditulis di samping video: waktu, command, target, kotak elemen, hasil. Isinya cukup untuk `compose_proof.py` membuat caption dan title card.
4. **`bkit run FILE`** menjalankan daftar command `bkit`, satu per baris, dan berhenti di kegagalan pertama. Kutip mengikuti aturan shell sederhana, `#` komentar, `${NAMA}` diisi dari environment dan gagal bila kosong. Tiap baris tetap satu request biasa ke daemon, jadi protokol ADR-0005 tidak berubah. Bukan JavaScript dan bukan API Playwright; logika bercabang tetap di shell atau Python.
5. **`expect`** menjadi command pembuktian: `expect text|selector|url NILAI [--not]`. Exit 0 hanya bila terbukti. Caption hijau hanya boleh berasal dari sini.
6. **Trace** = timeline + screenshot per langkah + console + request dalam satu folder. Tidak meniru format Playwright Trace Viewer.
7. **Selama merekam, `type` ke field password dicatat sebagai `***`** di timeline.

## Alternatif yang ditolak

- **Menyediakan API `page.*` tiruan** supaya `proof-driver.js` jalan apa adanya: tampak kompatibel tetapi beda di detail, bertentangan dengan D4.
- **Merekam dengan ScreenCaptureKit**: meminta izin rekam layar dan tab `bkit` memang tidak terlihat.

## Konsekuensi

- `proof-driver.js` ditulis ulang untuk `bkit`; `compose_proof.py` cukup disesuaikan. Sampai itu selesai, semua video bukti memakai `playwright-cli`.
- **Jumlah frame bukan bukti video berjalan.** Test wajib memeriksa isi: halaman beranimasi harus menghasilkan gambar yang berbeda-beda. `video-stop` memberi peringatan bila semua frame identik padahal ada aksi.
- Menggambar dan meng-encode terbukti masing-masing, tetapi belum digabung di dalam Dormer.
- Perannya tetap sekunder: bukti akhir di Chromium memakai `playwright-cli` (ADR-0010).

## Amendemen 2026-12-30 — animasi yang dijalankan GPU

Terukur: animasi CSS `transform` diam di posisi yang sama pada 44 dari 44 frame rekaman, padahal bergerak di halaman. Animasi lewat `requestAnimationFrame`, `left`, dan transisi `left` terekam benar. Screenshot biasa tidak terkena: lima jenis animasi yang sudah selesai tampil sesuai keadaan akhirnya, di engine yang di-pin dan di fork.

- **Video harus menampilkan animasi `transform` dan `opacity` yang sedang berjalan**, hanya dengan API publik dan tanpa mengubah hasil akhir halaman. Test-nya melacak posisi elemen di tiap frame hasil decode, bukan jumlah frame atau hash: kompresi membuat frame beku tampak berbeda.
- Bila ada jenis animasi yang tetap tidak bisa direkam, `video-stop` menyebutnya dengan jelas, juga ketika bagian lain halaman memang bergerak.
- **Rahasia yang terlihat di layar.** Verifikator menemukan nilai `${NAMA}` tidak ada di file teks laporan, tetapi terbaca di screenshot case yang gagal, karena diketik ke kolom biasa. Sebelum menyimpan screenshot untuk `bkit test` atau trace, `bkit` memeriksa apakah halaman sedang menampilkan nilai dari environment, di teks maupun nilai input selain password. Bila ya, screenshot tidak disimpan dan laporannya menyebut alasannya. Pemeriksaan ikut membaca shadow DOM. Karena halaman bisa mengubah nilainya (huruf besar, format), berlaku juga aturan kedua: setelah nilai seperti itu dimasukkan ke kolom selain password atau lewat `eval`, screenshot tidak disimpan sampai halaman berpindah. Saat merekam video, mengetik nilai seperti itu ke kolom selain password mencetak peringatan. Perintah `screenshot` yang diminta langsung tidak diubah.
