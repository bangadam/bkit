# ADR-0010 — `bkit` untuk kerja harian agent, `playwright-cli` untuk bukti akhir di Chrome

- Status: accepted (disetujui Adam 2026-12-30), belum diimplementasikan
- Tanggal: 2026-12-30
- Mengubah: ADR-0001 poin 2 (runner bukan langkah berikutnya). D4 di CONTEXT §3 tetap berlaku.

## Konteks

CONTEXT §1 menyebut `bkit` "bukan drop-in replacement Playwright". Kebutuhannya sekarang berubah: `bkit` ingin dipakai **menggantikan** `playwright-cli`. Tanpa ukuran, "sudah cukup" tidak bisa dibantah.

Diukur 2026-12-30 dengan 24 skenario yang sama di halaman HTTP loopback. PASS berarti efek terlihat di halaman atau file, dan semua command exit 0.

| Setup | Lulus |
|---|---|
| `playwright-cli` 0.1.25 | 23 / 24 |
| `bkit` `47653d3` + native-kit `c2836ea` | **2 / 24** |
| `bkit` `47653d3` + Dormer `24a24bd` | **2 / 24** |

Median waktu per command, dalam ms, dua putaran bergantian:

| Setup | open | eval | click | snapshot | goto | screenshot |
|---|---:|---:|---:|---:|---:|---:|
| `playwright-cli` | 898–1294 | 718 | 1250 | 195–211 | 219 | 212 |
| `bkit` + native-kit | 252–260 | 4 | 6 | 5 | 10 | 6 |
| `bkit` + Dormer | 345–381 | 4 | 6–7 | 4 | 9–10 | 6 |

Jadi alasan membangun `bkit` (cepat) terbukti; yang kurang adalah kemampuan. Angka `playwright-cli` termasuk start Node dan jeda menunggu halaman tenang setelah aksi.

Enam skenario ditambahkan pada hari yang sama, setelah ternyata 24 skenario pertama melewatkan celah serius:

| Skenario tambahan | `playwright-cli` | `bkit` (kedua engine) |
|---|---|---|
| Membaca dan mencari teks biasa | ✅ | ❌ |
| Halaman 500 tombol tidak terpotong diam-diam | ✅ | ❌ |
| Unduhan tersimpan | ✅ | ❌ |
| Upload dua file | ✅ | ❌ |
| Tab lain tidak tertahan saat satu tab menunggu | tidak diukur | ❌ (3,7 s) |
| HTTPS lokal dengan sertifikat sendiri | ❌ secara default | ❌ |

Total `bkit`: **2 / 30**.

## Keputusan

1. **Pembagian peran.** `bkit` menggantikan `playwright-cli` untuk kerja harian agent. `playwright-cli` **tetap dipakai untuk bukti akhir**, karena hanya ia yang menguji di Chromium. `bkit` tidak meniru seluruh command-nya dan tidak mengklaim "kompatibel Playwright".
2. **Pengganti dinyatakan lewat gerbang, bukan perasaan.** Skenario di bawah menjadi `tests/parity.py`, dijalankan terhadap `bkit` dan `playwright-cli`:

   | Tingkat | Skenario | Sekarang |
   |---|---|---|
   | **P0** pemakaian harian agent (21) | elemen muncul terlambat ✅, elemen bergerak ✅, elemen baru aktif, overlay hilang, `type` memicu `keydown`, `press` huruf, `press Backspace`, `check`/`uncheck`, terima dialog, klik di iframe lintas origin, login terbawa ke tab kedua, simpan/muat login, request POST terlihat dengan method + status, popup jadi tab, screenshot satu elemen, target lewat role + nama, baca dan cari teks, halaman besar, tab paralel, unduhan, upload dua file | 2 / 21 |
   | **P1** bukti E2E dan pelengkap (8) | video, skrip satu file, trace, body respons, screenshot satu halaman penuh, dark mode, drag & drop, HTTPS lokal | 0 / 8 |
   | **P2** tidak memblokir (1) | mock respons jaringan | 0 / 1 |

3. **Aturan pakai:**
   - P0 belum penuh → `playwright-cli` tetap default; `bkit` untuk inspeksi cepat.
   - P0 penuh → `bkit` default untuk kerja agent; `playwright-cli` untuk bukti E2E.
   - P0 + P1 penuh **dan** satu alur `annotated-e2e-acceptance` nyata selesai dengan `bkit` → `bkit` boleh dipakai untuk bukti yang memang hanya perlu WebKit. Bukti akhir tetap di Chromium.
4. **Command yang tidak ada harus gagal keras** (exit 2). Skenario tidak boleh lulus karena keadaan mesin: dua PASS palsu sempat terjadi karena Mac sedang dark mode dan tab belum logout.
5. **Di luar target:** Chromium/Firefox, `attach` ke Chrome yang sedang berjalan, `run-code` dengan API Playwright penuh, Windows/Linux, dashboard `show`, WebMCP.

## Konsekuensi

- **Batas permanen:** `bkit` hanya melihat WebKit. Bug yang hanya muncul di Chrome tidak akan pernah terlihat olehnya; itulah alasan peran bukti akhir tidak dipindah.
- Kebijakan Software Factory dan skill `annotated-e2e-acceptance` mewajibkan `playwright-cli` untuk bukti. Itu sejalan dengan keputusan ini dan tidak perlu diubah.
- Urutan kerja:

  | Langkah | ADR | Perlu ubah engine? | P0 setelahnya |
  |---|---|---|---|
  | 1 | 0011 pindah engine, 0017 argumen ketat | tidak | 2 / 21 |
  | 2 | 0018 membaca halaman | tidak | 4 / 21 |
  | 3 | 0012 aksi menunggu, target role, `check`/`uncheck` | tidak | 8 / 21 |
  | 4 | 0019 tab paralel; 0014 berbagi login; popup jadi tab (0013); 0020 unduhan | tidak | 12 / 21 |
  | 5 | 0013 butir 1, 2, 4–7; 0020 upload | ya | 21 / 21 |
  | 6 | 0015 bukti, 0013 butir 8–9, 0020 sertifikat, lalu 0009 runner | ya | P1 |
  | 7 | 0016 mock | ya | P2 |

- Angka "P0 setelahnya" adalah perkiraan dari skenario yang dituju tiap ADR, bukan hasil ukur. Gerbang yang menentukan.

## Belum masuk rencana

Dicatat supaya tidak hilang, bukan dijanjikan:

- **Emulasi perangkat mobile.** `resize` hanya mengubah ukuran; user agent, sentuhan, dan kerapatan piksel tidak ikut. Untuk itu pakai `playwright-cli open --device`.
- **Skill `bkit` untuk agent.** Tanpa panduan, agent tidak tahu command dan pembagian peran di poin 1. Dimajukan ke langkah 3 oleh ADR-0021.
- **Halaman yang tidak pernah selesai dimuat.** Terukur 2026-12-30: bila satu widget pihak ketiga macet, `open` habis waktu dan tab-nya ditutup, jadi halamannya tidak bisa dipakai sama sekali. `goto` juga habis waktu, tetapi halamannya tetap terbaca dan bisa diklik. Usulan: bila dokumen utama sudah tampil, `open` dan `goto` berhasil dengan keterangan `still loading`. Dikerjakan setelah langkah 5 di-commit.
- **Instalasi dan CI.** `bkit` belum ada di `PATH`, dan repo belum punya remote. Suite butuh Mac dengan sesi GUI, jadi runner CI biasa belum tentu bisa.

## Amendemen 2026-12-30 — syarat untuk agent

ADR-0021 menambah dua syarat sebelum `bkit` menjadi default di poin 3: `tests/agent.py` lulus dan uji dengan agent sungguhan. Ia juga memajukan skill ke langkah 3. Gerbang 30 skenario tidak berubah.
