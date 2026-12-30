# ADR-0011 — Naik pin engine: native-kit `c2836ea` → Dormer `24a24bd`

- Status: accepted (disetujui Adam 2026-12-30); diimplementasikan 2026-12-30
- Tanggal: 2026-12-30
- Memenuhi: ADR-0008 "Pin native-kit" poin 7 (naik pin = ADR)

## Konteks

`danielwh2/native-kit` berganti nama menjadi `danielwh2/dormer` dan 241 commit di depan pin kita. Alasan lama untuk menahan pin (HEAD `a40f68e` gagal compile, ADR-0008) sudah tidak berlaku.

Terverifikasi 2026-12-30 di `24a24bd`:

| Cek | Hasil |
|---|---|
| `make all` dengan Blood 0.0.19 + cargo 1.99.1 | sukses; binary `build/dormer` 6,4 MB (dulu `bnk` 441 KB) |
| Daftar tool | 39 tool; ke-20 tool wajib ADR-0008 ada semua |
| Envelope v2 `preview_status` tab `missing` | `{"code":"unknown_tab","error":"Unknown tab"}` |
| Enam suite `bkit`, `dormer` dipasang sebagai `bnk` di `PATH` | **712 / 712 lulus** tanpa perubahan kode |
| Waktu per command | sama, kecuali `open` ±95 ms lebih lambat |

Yang didapat dan sudah dicoba langsung:

- `outcome` pada tiap aksi (`rejected`, `dispatched`, `verified`, `ambiguous`, `failed`) — dasar ADR-0012.
- Klik ke elemen tertutup ditolak `occluded_target`. Di `c2836ea`, klik yang sama **mendarat di overlay dan dilaporkan sukses**.
- `target:{role,name}`, `expect`, dan `preview_wait_for` dengan `not:true`.

## Keputusan

1. **Pin pindah ke `danielwh2/dormer@24a24bd`.** Tetap SHA, bukan branch atau tag.
2. **Daemon hanya mencari `dormer` di `PATH`.** `bnk` tidak didukung lagi; dua versi engine berarti dua perilaku aksi yang berbeda.
3. **Cek "`list` mengembalikan 24 tool" (ADR-0008 poin 3) diganti** "`list` memuat semua tool wajib". Jumlah total bukan kontrak.
4. **Universe kode engine diperluas** (ADR-0005): `occluded_target`, `stale_target`, `ambiguous_target`, `profile_in_use`, `process_terminated`, `human_control`, `unsupported_backend`. Kode tak dikenal tetap diteruskan, exit 4. `stale_target` milik engine **tidak** diterjemahkan ke `stale_ref`.
5. **Hanya backend `wk` yang dipakai.** Backend `scene` bersifat eksperimental, tanpa HTTP, dan bukan browser sungguhan. Tool `scene_query` tetap dipakai, karena juga bekerja di tab `wk` (ADR-0018).

## Konsekuensi

- Prasyarat build bertambah: Rust. Didokumentasikan di README saat implementasi.
- Pesan "elemen hilang" berubah kode dari `javascript` ke `operation_failed` atau `stale_target`. Skrip yang mencocokkan kode lama harus disesuaikan.
- Hulu menerima kontribusi luar: 3 PR dari orang lain sudah di-merge, jadi jalur PR di ADR-0008 poin 6 realistis.
- **Bug yang ikut terbawa:** `open http://127.0.0.1:1/` tetap sukses dengan url `about:blank`. Dilaporkan ke hulu; sampai diperbaiki, daemon menggagalkan `open`/`goto` bila url akhir `about:blank` padahal bukan itu yang diminta.
- Hulu bergerak cepat (rilis masih `v2.0.0-preview.1`). Itu alasan tetap memakai SHA.

## Amendemen 2026-12-30 — `bkit` harus tetap jalan di engine yang di-pin

Perubahan engine dari ADR-0013 belum ada di `24a24bd`. Karena itu `bkit` membaca kemampuan engine dari skema `dormer list` saat daemon start, bukan menebak versinya. Bila aksi `fill` tidak ada, `fill` dikirim sebagai `type` dengan `clear`, seperti sebelumnya. Kemampuan lain yang tidak ada ditolak dengan `unsupported_backend` yang menyebut kebutuhannya. Seluruh suite wajib lulus di engine yang di-pin; uji untuk kemampuan tambahan dijalankan terpisah.
