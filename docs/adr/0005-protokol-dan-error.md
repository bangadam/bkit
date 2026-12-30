# ADR-0005 — Protokol CLI↔daemon dan taksonomi error

- Status: accepted; retry aksi diubah oleh ADR-0012, antrean oleh ADR-0019
- Tanggal: 2026-12-25
- Mengubah: ADR-0002 (retry allowlist dipersempit ke operasi read-only)
- Menutup: pertanyaan terbuka §10 (implisit)

## Konteks

Ada **dua** protokol berbeda dan keduanya tidak boleh dicampur:

| Hop | Versi | Bentuk |
|---|---|---|
| CLI → daemon | `v:1` (milik kita) | 1 baris JSON, 1 request, 1 reply |
| daemon → `bnk session` | `v:2` (native-kit) | `{"v":2,"id":N,"name":TOOL,"arguments":{...}}` |

Balasan engine **tidak punya field `ok`**: sukses = objek hasil langsung, gagal = objek berisi `error` + `code`. Terverifikasi:

```
{"v":2,"id":1,"result":{"error":"Unknown tab","code":"unknown_tab"}}
{"v":2,"id":2,"result":{"error":"Missing argument: url","code":"invalid_arguments"}}
{"v":2,"id":3,"result":{"error":"Operation timed out","code":"timeout"}}
{"v":2,"id":4,"result":{"error":"Error: boom","code":"javascript"}}
{"v":2,"id":5,"result":{"error":"Expected HTTP(S), about:blank or kit://app/ with root","code":"operation_failed"}}
```

Universe kode error engine (lengkap, dari sumber `runtime/native/*.m` + `runtime/kit.blood`, 12 situs): `policy`, `timeout`, `unknown_tab`, `navigation_failed`, `javascript`, `operation_failed`, `invalid_arguments`. Tidak ada kode lain.

## Keputusan

### Skema wire CLI↔daemon (v1)

Request — semua field selain `op` opsional:

```json
{"v":1,"op":"click","session":"default","tab":"t1","arg":"e3","value":"","path":"",
 "width":0,"height":0,"x":0,"y":0,"timeout":15000,"json":false,"raw":false}
```

Reply sukses: `{"ok":true,"data":<objek>}` — `data` adalah JSON engine **apa adanya** (splice byte, tanpa decode+encode ulang).
Reply gagal: `{"ok":false,"code":"<kode>","message":"<teks>"}`.

Aturan transport:

- **Satu koneksi = satu request = satu reply.** Client menulis satu baris, lalu membaca satu baris, lalu koneksi ditutup. Tidak ada koneksi persisten, tidak ada pipelining. Ini menghindari state parser di dua sisi.
- **Daemon melayani satu client dan satu panggilan engine dalam satu waktu.** Client kedua menunggu di backlog `listen`; tidak ada kode `busy`.
- `v` di luar `1` → `unsupported_version`, tanpa parsing lanjutan.
- Nama session di request harus sama dengan nama session daemon; kalau beda → `wrong_session` (mencegah salah sambung socket).

### Kode error milik CLI (bukan engine)

| Kode | Arti | Exit |
|---|---|---|
| `usage` | argv tidak valid | 2 |
| `no_session` | daemon untuk session itu belum ada | 3 |
| `stale_ref` | `eN` dari generasi snapshot lama | 6 |
| `timeout` | deadline CLI habis sebelum engine menjawab | 5 |
| `connect_failed` | socket ada tapi tidak bisa disambung | 3 |
| `unsupported_version` | `v` wire bukan 1 | 1 |
| `wrong_session` | nama session di request ≠ daemon | 1 |
| `malformed_reply` | balasan daemon bukan JSON berbentuk kontrak | 1 |
| `engine_unavailable` | `bnk` mati / gagal spawn | 3 |

### Error engine diteruskan, tidak diterjemahkan

`policy`, `timeout`, `unknown_tab`, `navigation_failed`, `javascript`, `operation_failed`, `invalid_arguments` sampai ke pengguna dengan kode aslinya, exit code **4**. CLI tidak menebak ulang artinya dan tidak menulis ulang pesannya.

### Retry: hanya operasi read-only (mengubah ADR-0002)

ADR-0002 mengizinkan retry untuk "kode di daftar eksplisit". Diperjelas di sini karena alasan keselamatan:

- **Tidak ada retry untuk aksi.** `click`, `type`, `fill`, `press`, `select`, `upload`, `scroll` tidak pernah diulang: klik ganda bisa submit dua kali, `type` ganda bisa menduplikasi teks. Idempoten bukan asumsi yang boleh diambil.
- **Retry hanya untuk operasi baca**: `snapshot`, `status`, `console`, `requests`, `eval`, `screenshot`, dan `wait`.
- **Hanya untuk kode `timeout`**, dan hanya bila sisa deadline masih ≥ 1× durasi percobaan pertama.
- Maksimum **satu** percobaan ulang. Kode lain menggagalkan command seketika.

## Konsekuensi

- Tabel kode error di atas adalah kontrak; menambah kode engine baru tanpa memperbarui tabel ini = bug dokumentasi.
- `click` yang gagal karena elemen belum muncul **tetap gagal**. Jawabannya `wait`, bukan retry tersembunyi.
- Karena tidak ada pipelining, satu command CLI = satu round trip socket + satu round trip engine. Latency = 2 syscall pipe + 1 socket, masih di bawah 1 ms di luar waktu engine.
- `data` disalin sebagai byte dari engine, jadi field yang tidak dikenal CLI tidak hilang saat `--json`.

## Amendemen 2026-12-30

- **Klik yang salah sasaran bisa dilaporkan sukses di `c2836ea`.** Terverifikasi: klik native ke tombol yang tertutup overlay mengenai overlay-nya, dan balasannya tetap `{"dispatch":"responder","value":true}`. Exit 0 berarti "event terkirim", bukan "elemen yang dimaksud menerimanya". Dormer menolaknya dengan `occluded_target` (ADR-0011).
- Daftar kode engine di atas berlaku untuk `c2836ea`. Kode tambahan Dormer ada di ADR-0011 poin 4.
- "Tidak ada retry untuk aksi" dilonggarkan secara terbatas oleh ADR-0012: hanya untuk `outcome:"rejected"`. Berlaku setelah pindah ke Dormer.
- Argumen yang tidak dipakai menjadi `usage` (ADR-0017).
- Kode baru `not_found` dan `incomplete`, exit 7 (ADR-0018).
- "Daemon melayani satu client" diubah oleh ADR-0019; wire v1 tetap.
