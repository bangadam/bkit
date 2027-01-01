# ADR-0022 — `bkit` memakai fork Dormer lokal sampai perubahan kita diterima hulu

- Status: accepted (disetujui Adam 2026-12-30)
- Tanggal: 2026-12-30
- Mengubah: ADR-0008 poin 6 dan ADR-0013 poin 6 (hulu dulu, fork hanya bila macet 2 minggu), ADR-0011 poin 1 (pin)

## Konteks

Di engine resmi `24a24bd`, `bkit` berhenti di 12 dari 21 skenario P0. Sisanya butuh perubahan engine. Menunggu PR diterima berarti langkah 5–7 berhenti tanpa batas waktu yang jelas.

Terverifikasi pada fork `1e597de` (branch lokal `bkit`, di atas `24a24bd`):

| Cek | Hasil |
|---|---|
| Suite bawaan Dormer yang bisa dijalankan di Mac ini | tidak ada kasus yang lulus di `24a24bd` lalu gagal di fork |
| Test baru: keyboard, dialog, iframe, token iframe, detail request, penjaga identitas | lulus; gagal di `24a24bd` |
| 28 klik ke tombol yang berganti nama atau diganti saat ditunggu, lewat `bkit` | 0 salah sasaran |

**Belum terbukti:** suite audio, integrasi, jaringan, dan worker gagal di kedua engine karena `ffmpeg`, `ffprobe`, atau `dormer-worker` tidak ada. Dua suite lain butuh paket rilis.

## Keputusan

1. **Engine `bkit` adalah fork lokal di `projects/dormer-bkit`, branch `bkit`**, dikunci ke SHA. SHA naik hanya lewat baris baru di tabel di bawah.
2. **Tetap hanya API publik WebKit** (ADR-0013 poin 1).
3. **`bkit` tetap jalan di `24a24bd`** (amendemen ADR-0011). Suite dijalankan di kedua engine. Bila fork harus ditinggalkan, yang hilang hanya kemampuan tambahannya. **Yang bekerja di `24a24bd` pada commit langkah 1–4 tidak boleh hilang.** `type` tanpa tombol asli tetap mengetik lewat DOM dan menyebut `typed without key events`; upload satu file dengan aturan lama dan `kit://app/` dengan `--upload-root` tetap berjalan. Ukurannya: test versi langkah 1–4 dijalankan terhadap biner baru di `24a24bd`.
4. **Syarat setiap kenaikan SHA:** tabel test Dormer di `24a24bd` dan di fork. Satu kasus yang lulus di sana tetapi gagal di sini menghalangi kenaikan.
5. **Penulisan cookie bebas dan upload tanpa `lockOrigin`** boleh ada di fork. Keduanya kebijakan yang sengaja dibatasi hulu, jadi hanya aktif bila diminta, dan ditanyakan ke hulu sebelum dijadikan PR.
6. **Tidak ada yang dikirim ke hulu tanpa izin Adam.** Push dari clone ini dimatikan. Draf PR per kemampuan disimpan bersama patch-nya.

| SHA fork | Dasar | Isi |
|---|---|---|
| `1e597de` | `24a24bd` | keyboard, dialog, iframe lintas origin, detail request, screenshot elemen dan halaman penuh, tampilan, PDF, drag & drop, `locator` di `preview_evaluate`, penjaga identitas |
| `ebede87f662e8ffc4e56dfa26c8564d4a780bc30` | `24a24bd` | memuat `1e597de`, `de8a046`, `577083c`, pembersihan frame basi, mark dengan koordinat frame, dan skrip frame yang tetap terpasang setelah perubahan route |
| `d4def1d02cdf29a423ef5e232cc437717e8f154e` | `24a24bd` | memuat `ebede87`, `ae11e9a` (argumen `allowLoading`), dan jawaban sukses untuk `back`/`forward` ke halaman yang pemuatannya pernah terputus |

## Konsekuensi

- Kita merawat patch sendiri. Setiap naik versi Dormer berarti memindahkan patch dan mengulang tabel di poin 4.
- Fork hanya ada di Mac ini. Sampai ada remote, kehilangan disk berarti kehilangan fork.

## Amendemen 2026-12-30 — tabel yang tidak lengkap

Tabel pertama menyatakan tidak ada kemunduran di `1e597de`. Itu keliru. Dua script Dormer (`observations.py`, `check.py`) berhenti di kegagalan pertama, sehingga pemeriksaan sesudahnya tidak pernah berjalan. Setelah dijalankan satu per satu, `observations.inside` lulus di `24a24bd` dan **gagal di fork**: satu iframe dengan CSS `transform`, termasuk yang satu origin, membuat seluruh `scene_query` ditolak, jadi seluruh halaman tidak terbaca.

- **Setiap fungsi test dihitung sebagai satu kasus** dan dijalankan terpisah. Script yang berhenti di tengah tidak boleh dicatat sebagai "gagal di keduanya".
- **Satu iframe yang tidak didukung tidak boleh menggagalkan seluruh halaman.** Isinya dilewati dan ditandai, dan `find` menjawab `incomplete`.
- `1e597de` dan `de8a046` tidak dipakai sebagai pin. Pin diisi setelah perbaikan ini.

## Amendemen 2026-12-31 — pin dan cadangan fork

Pin aktif adalah `ebede87f662e8ffc4e56dfa26c8564d4a780bc30` di atas dasar `24a24bd`,
seperti baris tabel baru. Konsekuensi lama bahwa fork hanya ada di Mac ini diganti:
fork juga disimpan dalam cadangan privat; URL tidak
dicantumkan di dokumen publik.

Laporan lokal `gaplosure/REPORT.md` tanggal 2026-12-30 mencatat hasil untuk kandidat
sumber di atas `577083c`: pembersihan token frame basi, mark pada iframe yang
digulir, dan pemasangan ulang skrip frame setelah route diubah. Matrix BOTH mencatat
39 dari 40 command exit 0; PINNED-parity exit 1 karena kemampuan yang tidak tersedia,
sedangkan FORK-parity exit 0. Verifikator independen mencatat PASS untuk kandidat
itu. Laporan tersebut bukan bukti bahwa SHA pin baru diuji ulang di sini, dan bukan
klaim seluruh suite Dormer lulus. Transisi `truncated:true` saat navigasi belum
punya test black-box deterministik.

## Amendemen 2027-01-01 — pin dengan `allowLoading`

Pin aktif adalah `d4def1d02cdf29a423ef5e232cc437717e8f154e`. Tanpa `allowLoading`, perilakunya sama dengan `ebede87`. Perbandingan script Dormer terhadap `ebede87` tidak menemukan kasus yang lulus di sana lalu gagal di sini; enam suite gagal di keduanya dengan assertion yang sama, jadi pemeriksaan sesudah assertion itu belum terbukti.
