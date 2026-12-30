# ADR-0003 — Session daemon: start lewat `open`, transport Unix socket

- Status: accepted; poin 6 diubah oleh ADR-0019
- Tanggal: 2026-12-25

## Konteks

Cold start engine ~240 ms, operasi berulang 7–30 ms. `bnk session` bicara lewat stdin/stdout, jadi command CLI berikutnya butuh proses perantara yang menahan child itu hidup (D6). Blood 0.0.19 punya `std.os.unix_listen`/`unix_connect`, `std.os.Libc.poll`, `flock`, `std.sys.spawn_io` — cukup tanpa FFI baru.

## Keputusan

1. **Hanya `open` yang menyalakan daemon.** Command lain gagal cepat dengan kode `no_session` bila daemon belum ada; agent pulih dengan menjalankan `open`.
2. **Transport: Unix domain socket** di `<state root>/sessions/<name>/sock`, mode 0600, di dalam direktori 0700. Resolusi state root, layout file, dan batas panjang path: ADR-0007. Bukan TCP loopback: tidak ada port yang bisa dibajak proses lain di mesin, dan tidak perlu token.
3. **Race start dicegah `flock`** pada file `lock` di direktori session. Proses yang kalah lock menunggu socket muncul (poll ≤5 s), lalu menyambung; kalau tetap gagal, `no_session`.
4. **Satu daemon per nama session** (`-s=<nama>`, default `default`). Nama disanitasi: `[A-Za-z0-9._-]`, maks 64, tidak boleh `.`/`..`.
5. **Daemon keluar** saat menerima `op: "shutdown"`, saat child `bnk` mati, atau setelah idle 30 menit (di-reset tiap request). `bkit close` menutup tab terakhir **tidak** mematikan daemon; `bkit kill` mematikannya.
6. **Satu client dilayani sekaligus, satu request ke engine sekaligus.** Antrian multi-client tidak diperlukan untuk pola agent (satu command, satu proses) dan menghindari dua penulis ke stdin `bnk`.

## Konsekuensi

- Socket path panjang > 104 byte gagal di macOS; karena itu ADR-0007 menetapkan batas 100 byte dan kegagalan `usage` yang menyebut `BKIT_STATE`, bukan error samar.
- `bkit list` membaca direktori sessions, bukan bertanya ke tiap daemon.
- Tidak ada autentikasi selain permission filesystem: proses dengan UID sama bisa menyambung. Diterima; ini tool lokal satu-user.

## Amendemen 2026-12-30

Poin 6 (satu client, satu request engine sekaligus) diubah oleh ADR-0019: tab berbeda berjalan paralel. Alasan lama "antrean multi-client tidak diperlukan" bertentangan dengan janji paralel di ADR-0007.
