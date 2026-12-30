# ADR-0019 — Tab berbeda berjalan paralel; tab yang sama tetap antre

- Status: accepted (disetujui Adam 2026-12-30); diimplementasikan 2026-12-30
- Tanggal: 2026-12-30
- Mengubah: ADR-0003 poin 6, ADR-0005 "Daemon melayani satu client dan satu panggilan engine dalam satu waktu"

## Konteks

ADR-0007 menjanjikan dua agent bisa memakai tab berbeda secara paralel. Kenyataannya, `eval` di `t1` tertahan **3,7 s** karena `wait` sedang berjalan di tab `default`. Penyebabnya daemon, bukan engine: di satu proses Dormer, `eval` pada tab lain dijawab dalam 0,00 s selama wait berjalan.

Ada satu sifat baik yang harus dijaga. Klik yang mengantre lalu melewati deadline client **tidak pernah sampai ke halaman**:

| Uji | Exit klik | Penghitung klik di halaman |
|---|---|---|
| Tanpa antrean | 0 | 1 |
| Mengantre, deadline 1 s (dua kali) | 5 | 0 |
| Mengantre, deadline 2 s | 5 | 0 |

Daemon yang membaca banyak request sekaligus bisa kehilangan sifat ini tanpa disadari.

## Keputusan

1. **Daemon menerima banyak client**, dengan satu event loop dan satu proses engine. Balasan engine dicocokkan lewat `id`, seperti sekarang.
2. **Antrean per tab.** Command pada tab yang sama berjalan berurutan; tab berbeda berjalan bersamaan. Batasnya 32 panggilan, sesuai batas engine; selebihnya antre.
3. **Command session** (`open`, `tab-new`, `tab-select`, `close`, `kill`) mengubah daftar tab hanya di event loop. Tab target ditentukan **saat request diterima**, jadi `tab-select` dari agent lain tidak membelokkan command yang sudah antre.
4. **Jaminan deadline:** command yang client-nya sudah pergi dan **belum dikirim** ke engine dibuang. Ini diperiksa tepat sebelum pengiriman.
5. **Command yang sudah berjalan** saat client pergi dibatalkan lewat baris `{"v":2,"cancel":ID}`. Terverifikasi: `wait` yang dibatalkan langsung dijawab `cancelled`.
6. **`kill` tidak ikut antre** dan membatalkan semua yang berjalan.
7. **Wire v1 tidak berubah:** satu koneksi tetap satu request dan satu balasan.

## Konsekuensi

- Agent yang bekerja paralel wajib memakai `--tab`. Tab aktif tetap milik bersama; dua agent yang memakai `tab-select` akan saling mengganggu. Untuk pemisahan penuh, pakai session berbeda (`-s`).
- Exit 5 pada aksi yang **sudah terkirim** tetap berarti "tidak diketahui", bukan "tidak terjadi". Pesannya harus menyebut hal ini.
- Test wajib: tabel di atas diulang dengan daemon baru, dan 8 client pada 4 tab.

## Amendemen 2026-12-30 — cara mencapainya

Poin 1 menyebut "satu event loop". Mengubah semua langkah yang menunggu (ulang klik, cek nama, laporan perubahan) menjadi satu state machine terlalu berisiko. Gantinya: **satu worker per tab** yang menjalankan kode berurutan yang sudah ada, dan satu pembaca balasan engine yang mencocokkan `id`. Jaminan di poin 2–7 tidak berubah dan tetap wajib dibuktikan.

**Asumsi, belum diuji:** thread Blood 0.0.19 (`std.tasks.PoolTasks`) cukup untuk ini. Dibuktikan dulu dengan percobaan kecil di luar repo.
