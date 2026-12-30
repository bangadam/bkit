# ADR-0012 — Aksi menunggu sampai siap; target lewat role dan koordinat

- Status: accepted (disetujui Adam 2026-12-30); diimplementasikan 2026-12-30
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0011
- Mengubah: ADR-0005 "Tidak ada retry untuk aksi", ADR-0004 poin 5

## Konteks

ADR-0005 melarang mengulang aksi karena klik bisa terjadi dua kali. Alasannya benar untuk `c2836ea`, yang tidak memberi tahu apakah aksi sudah sampai ke halaman. Akibatnya klik ke tombol yang baru aktif 1,5 detik kemudian langsung gagal, sedangkan `playwright-cli` menunggu.

Dormer menjawab pertanyaan itu: `outcome:"rejected"` berarti **halaman belum melihat apa pun**. Terverifikasi dengan mengulang klik setiap 50 ms selama jawabannya `rejected`:

```
disabled: tries=26 1.7s seen={operation_failed, rejected} final=dispatched page='ok'
covered:  tries=26 1.7s seen={occluded_target, rejected}  final=dispatched page='ok'
satu klik tambahan setelahnya → penghitung klik di halaman = 1
```

Fakta lain:

- ADR-0004 poin 5 menyatakan koordinat "lewat tanpa dipetakan". Itu **salah**: `locator:"40,25"` dibalas `SyntaxError: '40,25' is not a valid selector`. Engine menerima koordinat hanya lewat field `x` dan `y`.
- Klik native lewat `x`/`y` di atas iframe lintas origin berhasil mengenai tombol di dalamnya.

## Keputusan

1. **Aksi diulang hanya bila ketiganya terpenuhi:** `outcome` = `rejected`, kode = `occluded_target` atau `operation_failed`, dan sisa budget masih ≥ 200 ms. Jeda 50 ms. `timeoutMs` per percobaan dibatasi 500 ms.
2. **`failed`, `ambiguous`, `timeout`, atau balasan tanpa `outcome` tidak pernah diulang.** Halaman mungkin sudah bereaksi. Inilah inti keselamatan ADR-0005 dan tidak berubah.
3. **`stale_target` tidak diulang.** Elemen di balik ref sudah hilang; pengguna harus `snapshot` lagi.
4. **Perulangan ada di daemon** dan memakai deadline client (ADR-0006). Ini kebijakan, bukan membaca DOM, jadi D3 dan ADR-0002 tetap utuh: yang memutuskan siap atau tidak adalah engine.
5. **`--no-wait`** mematikan perulangan untuk menguji keadaan nonaktif.
6. **Bentuk target baru**, dikenali sebelum CSS:

   | Tulisan | Dikirim sebagai |
   |---|---|
   | `e12` | `scene-node=` (ADR-0018; sebelumnya `aria-ref=`) |
   | `role=button[name="Simpan"]` | `target:{role,name}`; dua kecocokan → `ambiguous_target` |
   | `@40,25` | `x`, `y` |
   | lainnya | CSS selector |

7. **`check`/`uncheck` membaca keadaan lebih dulu lewat engine**, lalu klik hanya bila berbeda. Status `checked` tersedia dari `scene_query` (ADR-0018), tanpa mengubah engine.

## Konsekuensi

- Klik yang memang mustahil kini gagal setelah deadline (15 s), bukan seketika. Pesan akhir memuat penolakan terakhir engine, misalnya "Target is covered", bukan sekadar `timeout`; exit tetap 4.
- "Stabil" (elemen berhenti bergerak) belum diperiksa engine. Skenario elemen bergerak lulus, tetapi itu satu kasus, bukan jaminan. Pemeriksaannya masuk ADR-0013 butir 9.
- Menutup skenario P0: elemen baru aktif, overlay, role + nama, `check`/`uncheck`. Klik di iframe lintas origin baru tertutup sebagian (lewat koordinat).

## Amendemen 2026-12-30 — tombol yang berganti nama tepat saat aktif

Pemeriksaan nama sebelum tiap percobaan belum cukup. Terukur di engine yang di-pin: 1 dari 14 klik mengenai tombol yang sudah berganti dari "Hapus Budi" ke "Hapus Siti". Nama dan status aktif biasanya berubah bersamaan, jadi celah antara pemeriksaan dan klik justru sering kena.

- **Selama menunggu, klik hanya dikirim bila pemeriksaan yang sama melihat elemen itu aktif, tidak tertutup, dan namanya tetap.** Bila masih nonaktif atau tertutup, `bkit` menunggu lagi tanpa mengirim apa pun. Pesan akhirnya menyebut alasan terakhir.
- **Engine kita mendapat penjaga identitas:** role dan nama yang diharapkan ikut dikirim bersama aksi, dan diperiksa engine tepat sebelum klik. Bila tersedia di skema engine, `bkit` memakainya, dan celahnya tertutup sepenuhnya.
- **`check` dan `uncheck` memeriksa hasilnya.** Bila status akhir tidak sesuai, command gagal dengan `operation_failed` dan `effect:"unknown"`. Checkbox setengah tercentang ditampilkan `[mixed]`.

## Amendemen 2026-12-30 — role pada scene yang terpotong frame terlewat

Scene yang memuat iframe lintas origin dengan transformasi (misalnya `rotate`) bisa ditandai `truncated:true` karena frame itu dilewati engine (ADR-0022). Sebelumnya `bkit` langsung menolak semua target role dengan `incomplete`, termasuk tombol di halaman induk yang jelas terlihat.

- **Kecocokan role yang unik di baris yang terlihat tetap dipakai walau scene terpotong.** `role=button[name="Parent action"]` di halaman induk berhasil diklik; dua kecocokan di baris yang terlihat tetap `ambiguous_target`.
- **Role yang tidak ada di baris terlihat tidak dianggap pasti tidak ada.** `bkit` menunggu dan mengulang tiap 50 ms sampai deadline; setelah deadline habis (atau dengan `--no-wait`) hasilnya `incomplete` dengan pesan "A complete scene is required to resolve a role across frames; use a ref", bukan `operation_failed`.
- **Scene lengkap tidak berubah:** role yang tidak ada tetap menunggu sampai deadline lalu `operation_failed`.
- Diuji oleh `tests/frame_readability.py` (FORK): klik role induk sukses, `find` teks frame terlewat `incomplete`, klik role yang hanya ada di frame terlewat ditolak `incomplete` dengan `effect:"none"`.
