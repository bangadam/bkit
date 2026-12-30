# ADR-0009 — Format spec runner: daftar command `bkit`, bukan bahasa baru

- Status: accepted, belum diimplementasikan
- Tanggal: 2026-12-30
- Menutup: pertanyaan terbuka §10.5
- Bergantung pada: ADR-0014 (session kosong), ADR-0015 (`run`, `expect`)

## Konteks

Pilihan yang terbuka: spec ditulis dalam Blood, atau YAML/JSON. ADR-0015 memperkenalkan `bkit run FILE` yang sudah menjalankan daftar command. Format kedua untuk runner berarti dua parser dan dua dokumentasi untuk hal yang sama.

Biaya per command `bkit` 4–10 ms (ADR-0010), jadi tidak ada alasan kecepatan untuk format yang dikompilasi. Delapan case kecil dalam session terpisah: 3,1 s berurutan, 1,2 s dengan 4 worker, 0 kegagalan.

## Keputusan

1. **Spec memakai format yang sama dengan `bkit run`**, ditambah satu kata kunci: `case "NAMA"`. Ekstensi `.bkit`.

   ```
   # keranjang.bkit
   case "isi keranjang tetap ada"
   open ${BASE_URL}/cart
   click role=button[name="Tambah"]
   expect text "2 barang"

   case "tamu ditolak"
   open ${BASE_URL}/admin
   expect text "Silakan masuk"
   ```

2. **Tiap case mulai dari profile baru yang kosong** (ADR-0014), dan semua tab-nya ditutup setelah selesai, lulus atau gagal. Case tidak boleh bergantung pada urutan.
3. **Command di atas `case` pertama** dijalankan ulang di awal setiap case (persiapan bersama).
4. **`bkit test PATH... [--workers N] [--report DIR]`.** Default 4 worker; satu worker = satu daemon yang dipakai ulang. Profile bekas dihapus saat worker selesai, bukan di antara case, karena penghapusan menunggu WebKit ±3 s.
5. **Case lulus hanya bila** semua command exit 0 **dan** ada minimal satu `expect`. Case tanpa `expect` dilaporkan gagal: tidak membuktikan apa pun.
6. **Tidak ada retry otomatis untuk case gagal.** Case yang kadang gagal harus terlihat.
7. **Laporan:** ringkasan di terminal, `results.json`, dan JUnit XML untuk CI. Case gagal menyimpan screenshot, snapshot, console, dan request.
8. **Tidak ada percabangan, perulangan, atau fungsi.** Yang butuh itu memakai shell atau Python yang memanggil `bkit`.

## Alternatif yang ditolak

- **Blood:** setiap perubahan spec perlu compile dengan compiler pre-alpha, dan agent harus menulis bahasa yang jarang dikenal.
- **YAML/JSON:** aksi satu baris menjadi 3–4 baris, dan selector CSS sering butuh escape ganda.

## Konsekuensi

- Yang dicoba di terminal bisa langsung ditempel menjadi spec.
- `expect text` memakai `wait text` milik engine, bukan `find`, jadi tidak terpengaruh batas 256 karakter (ADR-0018).
- Exit code `bkit test`: 0 semua lulus, 1 ada case gagal, 2 spec tidak valid.

## Amendemen 2026-12-30 — tanda kutip dan pesan gagal

- **Tanda kutip di tengah kata dipertahankan** dan melindungi spasi di dalamnya, jadi `click role=button[name="Simpan baru"]` bisa ditulis apa adanya seperti contoh di poin 1. Kutip di awal kata tetap membungkus satu argumen dan dibuang.
- **Tiap kegagalan menyebut nomor baris, command, dan alasannya**, di terminal, `results.json`, dan JUnit. `expect` yang tidak terbukti mengatakan apa yang dicari dan berapa lama ditunggu, bukan sekadar "timed out".
