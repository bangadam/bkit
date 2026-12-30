# ADR-0016 — Mock jaringan lewat hook `fetch`/XHR di halaman

- Status: accepted, belum diimplementasikan
- Tanggal: 2026-12-30
- Menutup: "Network mocking" di daftar masih terbuka
- Tingkat: P2, tidak memblokir gerbang ADR-0010

## Konteks

WebKit tidak punya API publik untuk mencegat request HTTP. Dua jalan diuji:

| Jalan | Host luar | `127.0.0.1` / `localhost` |
|---|---|---|
| Proxy lokal (`proxyConfigurations`) | berhasil | **tidak pernah lewat proxy**, termasuk dengan `matchDomains` |
| Hook `fetch` yang dipasang sebelum skrip halaman | tidak diuji | berhasil: halaman menerima `mocked` |

Aplikasi yang diuji Adam berjalan lokal, jadi proxy gugur sebagai jalan utama.

## Keputusan

1. **`route POLA --body TEKS|--body-file FILE [--status N]`, `route POLA --abort`, `route-list`, `unroute [POLA]`**, dijalankan hook engine untuk `fetch` dan `XMLHttpRequest`. Hook yang sama dipakai untuk detail request (ADR-0013 butir 4).
2. **Yang tidak tercakup ditolak, bukan diabaikan.** `--resource-type` untuk gambar, skrip, CSS, atau dokumen → `usage`, exit 2.
3. **Mock selalu terlihat.** Request yang dijawab mock ditandai `[mock]` di `requests`, timeline, dan laporan runner.
4. **Mock dilarang untuk bukti E2E.** `video-start` gagal bila ada `route` aktif, dan sebaliknya. Ini sejalan dengan aturan "jangan mock API" di skill `annotated-e2e-acceptance`.
5. **Proxy tidak dibangun.** Mencegat HTTPS perlu sertifikat palsu, dan kasus utama tetap tidak tertolong.

## Konsekuensi

- Halaman bisa mendeteksi `fetch` yang dibungkus. Diterima: ini alat uji, bukan alat menyamar.
- Request dari service worker, `sendBeacon`, dan WebSocket tidak tercakup.
- Hanya `fetch` yang sudah dibuktikan. XHR memakai cara yang sama tetapi wajib punya test sendiri.

## Amendemen 2026-12-30 — berlaku untuk seluruh session dan seluruh case

Verifikator membuktikan dua celah: `route` di satu tab tidak menghalangi `video-start` di tab lain, dan case yang memakai mock lalu `unroute` dilaporkan `PASS` tanpa tanda.

- **Larangan di poin 4 berlaku se-session**, bukan per tab: satu `route` aktif di tab mana pun menghalangi video dan sebaliknya, juga bila keduanya diminta bersamaan.
- **Tanda `[mock]` melekat pada case, bukan pada route yang masih aktif.** Sekali `route` dipasang, seluruh case ditandai di terminal, `results.json` (`mocked:true`), dan JUnit, juga setelah `unroute`. `bkit run` menandainya di baris terakhir.
- Video yang dimulai setelah mock pernah aktif pada halaman yang sama ditandai di timeline, karena isinya bisa berasal dari jawaban palsu. Tanda itu hilang setelah halaman dimuat ulang tanpa mock.
