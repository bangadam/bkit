# ADR-0018 — `snapshot` dan `find` membaca seluruh isi halaman, dan tidak pernah terpotong diam-diam

- Status: accepted (disetujui Adam 2026-12-30); diimplementasikan 2026-12-30; `read REF` menunggu fork (0022)
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0011
- Mengubah: ADR-0004 poin 6 (format `snapshot`), 7 (`--raw`, `--json`), dan 8 (`find`)

## Konteks

ADR-0004 membatasi `snapshot` ke elemen interaktif agar output kecil. Akibatnya terukur:

| Uji | `bkit` | `playwright-cli` |
|---|---|---|
| Halaman dengan judul, "Total: Rp 125.000", tabel, satu tombol | hanya `button "Bayar"` | semuanya |
| `find "125.000"` | kosong, exit 0 | ditemukan |
| Halaman dengan 500 tombol | 300 tercantum, tanpa peringatan | 500 |
| `find "Buka 450"` di halaman itu | kosong, exit 0 | ditemukan |

Jawaban kosong yang tampak sukses adalah yang terburuk: agent menyimpulkan elemennya tidak ada. Batas 300 berasal dari `preview_snapshot`, di native-kit maupun Dormer.

Dormer punya `scene_query`, yang juga bekerja di backend `wk`. Terverifikasi di `24a24bd`:

- Mengembalikan teks biasa, judul, sel tabel, dan `state.checked`, serta tanda `truncated`.
- 500 baris secara default, `maxNodes` sampai 5000. Halaman 2004 baris: 174 ms, 689 KB. Hanya elemen interaktif (500): 33 ms.
- Balasan di atas 1 MiB ditolak dengan `operation_failed`.
- `nodeKey` bisa dipakai untuk klik (`scene-node=`), dan menjadi `stale_target` setelah reload.
- Filter `text` **membedakan huruf besar-kecil** ("buka 450" → 0 baris) dan hanya melihat 256 karakter pertama tiap elemen.

## Keputusan

1. **Sumber `snapshot` dan `find` pindah dari `preview_snapshot` ke `scene_query`.** `scene_query` masuk daftar tool wajib. Ref `eN` dipetakan ke `scene-node=<nodeKey>`. Aturan penomoran dan generasi ADR-0004 tidak berubah.
2. **Format default menampilkan teks juga**, menurut urutan halaman. Hanya elemen interaktif yang mendapat ref:

   ```
   heading "Tagihan"
   text "Total: Rp 125.000"
   text "Obat"
   text "3"
   e1 button "Bayar"
   ```

   Pembungkus yang teksnya sudah diwakili seluruhnya oleh isinya tidak dicetak. Bila hanya terwakili sebagian (`<p>Halo <b>tebal</b> dunia</p>`), pembungkusnya yang dicetak.
3. **`snapshot --interactive`** = format lama. **`snapshot --within REF|CSS`** = satu bagian halaman.
4. **Tidak ada pemotongan tanpa tanda.** Default mencetak paling banyak 300 baris, lalu baris penutup, misalnya `… 1704 baris lagi: pakai --within, find, atau --all`. `--json` memuat `truncated` dan jumlahnya.
5. **Bila balasan melewati 1 MiB**, daemon mengulang dengan `maxNodes` setengahnya dan menandai hasilnya terpotong. Ini operasi baca, jadi aman.
6. **`find` tidak boleh kosong dengan exit 0.** Pencocokan tetap tidak membedakan huruf besar-kecil, dilakukan `bkit` atas semua baris.

   | Keadaan | Kode | Exit |
   |---|---|---|
   | Ada yang cocok | — | 0 |
   | Tidak ada, dan seluruh halaman terbaca | `not_found` | 7 |
   | Tidak ada, tetapi ada baris atau nama yang terpotong | `incomplete` | 7, pesan menyarankan `--within` atau `read` |

7. **`read [REF|CSS]`** mencetak teks lengkap satu bagian, untuk paragraf di atas 256 karakter. Isinya satu ekspresi `innerText` lewat `preview_evaluate`. Ini mencetak teks, bukan memutuskan aksi, jadi tidak melanggar ADR-0002.
8. **`--json` dan `--raw`** mengikuti sumber baru: balasan `scene_query` utuh, dan array barisnya. HTML mentah tidak lagi ikut; pakai `eval`.

## Konsekuensi

- Output `snapshot` lebih panjang. Itu harga yang diterima; `--interactive` dan `find` tersedia untuk menghemat.
- `check`/`uncheck` (ADR-0012 poin 7) **tidak lagi menunggu engine**, karena `state.checked` sudah ada.
- Skrip yang membaca `dom`, `visibleText`, atau `interactiveElements` dari `--json`/`--raw`, dan yang mengharapkan `find` kosong = exit 0, harus disesuaikan.
- Isi iframe lintas origin tetap tidak terbaca sampai ADR-0013 butir 6.
- Engine menandai hasil ini `wk_approx`: peran dan nama adalah perkiraan dari DOM + ARIA, bukan accessibility tree milik macOS.

## Amendemen 2026-12-30 — temuan saat implementasi

- **`find` memastikan ke teks halaman.** Pada halaman nyata, nama `<body>` hampir selalu lebih dari 256 karakter, sehingga aturan poin 6 selalu menjawab `incomplete`. Bila tidak ada baris yang cocok, `find` kini memeriksa `innerText` halaman. Ada → dicetak sebagai baris `text` dengan potongan di sekitarnya, exit 0. Tidak ada → `not_found`. `incomplete` hanya bila `innerText` tidak bisa dibaca atau tidak mewakili halaman, misalnya ada iframe lintas origin.
- **Teks langsung di blok panjang.** Bila awal nama pembungkus tidak terwakili oleh isinya, pembungkus itu ikut dicetak, dan isinya tetap dicetak. Perbandingan mengabaikan spasi. Batas yang tersisa: teks langsung yang letaknya setelah 256 karakter pertama tidak muncul di `snapshot`; `find` dan `read` tetap menemukannya.
- **Nama yang dipotong di 100 karakter diakhiri `…`.**
- **`read REF` butuh engine.** Peta ref milik Dormer ada di ruang skrip terpisah yang tidak bisa dibaca `preview_evaluate`. Perlu argumen `locator` di `preview_evaluate`. Sampai ada, `read REF` ditolak dengan `unsupported_backend` dan saran memakai CSS. `read` dan `read CSS` sudah bekerja.
- **Balasan engine yang tidak bisa dibaca adalah kegagalan, bukan halaman kosong.** Satu checkbox setengah tercentang (`checked:"mixed"`) pernah membuat seluruh `snapshot` kosong dengan exit 0. Satu baris yang aneh tidak boleh menghilangkan baris lain; balasan yang rusak menghasilkan `malformed_reply`.
