# ADR-0007 — State root, penamaan session, dan model tab

- Status: accepted; model tab dilengkapi oleh ADR-0014, nama session default diubah oleh ADR-0021
- Tanggal: 2026-12-25
- Mengisi: ADR-0003 (lokasi path, model tab)

## Konteks

ADR-0003 menetapkan Unix socket per session tapi menunda path. Dua batas keras:

- **Panjang path socket di macOS: 104 byte** (`sun_path`). Contoh path project `/Users/example/projects/native-kit-e2e-cli/...` sudah 46 byte sebelum nama session.
- Tab di engine diidentifikasi `tabId` (string, dibuat pemanggil). Tidak ada operasi "list tab" di engine — daftar tab hanya bisa diketahui dari daemon.

## Keputusan

### State root

Urutan resolusi:

1. `BKIT_STATE` (kalau tidak kosong)
2. `$HOME/.local/state/bkit`
3. `/tmp/bkit-state` (fallback bila `HOME` tidak ada)

Layout:

```
<root>/sessions/<name>/
  sock        # unix socket (mode mengikuti umask; lihat Amendemen)
  lock        # flock, mode 0600
  pid         # daemon PID, untuk kill paksa dan diagnosa
  daemon.log  # stdout+stderr daemon, append
```

Direktori session dibuat dengan mode `0700`. Lock file dan `pid` `0600`. Socket **tidak** di-`chmod`
(lihat Amendemen).

**Batas panjang.** Kalau `len(<root>/sessions/<name>/sock) > 100` byte, command gagal dengan `usage` dan pesan yang menyebut `BKIT_STATE` sebagai solusi. Tidak ada pemendekan otomatis (hash nama session) di v1: lebih baik gagal jelas daripada punya dua jalur socket yang tidak bisa diprediksi.

### Nama session

`[A-Za-z0-9._-]`, panjang 1–64, bukan `.` atau `..`. Default `default`, bisa ditimpa `-s NAME`, `-s=NAME`, atau `BKIT_SESSION`. Nama tidak valid → `usage`, exit 2. Sanitasi ini bukan kosmetik: nama dipakai sebagai komponen path.

### Model tab

1. **Nama tab milik CLI**, dibuat daemon saat `open` (default `default`) dan `tab-new` (`t1`, `t2`, … dengan nomor terkecil yang belum dipakai).
2. **Nama tab dipakai langsung sebagai `tabId` engine.** Satu mapping, bukan dua (tidak ada tabel alias). Tab yang sama terlihat sama di semua lapisan.
3. **Daftar tab hidup hanya di daemon**: tab aktif + urutan pembukaan. Daemon mati → daftar hilang; engine juga ikut mati, jadi tidak ada tab yatim.
4. **`tab-close` menutup satu tab.** Menutup tab terakhir **boleh**; session tetap hidup dengan nol tab (ADR-0003 poin 5). `status` pada session tanpa tab → `no_tab`, exit 4.
5. **`close` = alias `tab-close` pada tab aktif.** Setelah itu tab aktif berpindah ke tab berikutnya dalam urutan; kalau habis, tidak ada tab aktif.
6. **`--tab=NAME`** memilih tab untuk satu command tanpa mengubah tab aktif. Ini penting untuk paralel: dua agent bisa menyentuh tab berbeda tanpa saling memindahkan fokus.
7. **Ref map disimpan per tab.** Snapshot di `t1` tidak membatalkan `e1` di `t2`. Generasi (ADR-0004) juga per tab.
8. **Tab tidak pernah di-reuse nomornya dalam satu session**, kecuali tab terakhir yang ditutup (nomor terkecil yang belum dipakai dipakai lagi). Ini membuat log mudah dibaca tanpa membuat `t1` menunjuk dua tab berbeda di waktu berbeda.

## Amendemen 2026-12-25 (setelah spec 0001)

Dua penambahan, keduanya dari kebutuhan implementasi, bukan perubahan keputusan:

1. **File `pid`** disimpan daemon saat start. `bkit kill` mengirim `op:"kill"` lewat socket; bila tidak ada balasan dalam 2 detik, SIGTERM dikirim ke pid itu. Tanpa file ini, daemon yang menggantung hanya bisa dimatikan dengan mencari proses manual.
2. **`list` tidak melakukan probe liveness.** Ia membaca direktori session saja. Socket mati (daemon hilang tanpa membersihkan) tetap muncul di `list` sampai `open` berikutnya membersihkannya di bawah `flock`. Alternatif — mencoba connect tiap session — membuat `list` punya efek samping dan biaya yang tidak perlu.

## Amendemen 2026-12-28 — mode socket

ADR ini semula meminta socket `0600`. Itu tidak diterapkan: menurunkan mode socket butuh
`fchmod`, dan `fchmod` di Blood 0.0.19 adalah `@c_fn` yang harus didaftarkan sebagai simbol FFI
di `package.blood`. Menambah FFI hanya untuk kosmetik izin tidak sepadan.

Yang **sudah** menjadi batas keamanan sebenarnya: direktori session `0700`. Socket berada di
dalamnya, jadi user lain tidak bisa menjangkau path-nya sama sekali — `chmod` pada socket tidak
menambah perlindungan di atas itu. Yang **tidak** dilindungi: proses lain milik user yang sama
bisa menyambung ke socket dan mengirim envelope wire v1. Itu disengaja (CLI dan daemon berjalan
sebagai user yang sama); tidak ada autentikasi tambahan di v1.

Konsekuensi yang diterima: `ls -l` menampilkan `srwxr-xr-x` pada socket. Kalau suatu saat butuh
`0600`, jalannya adalah mendaftarkan `fchmod` di `package.blood`, bukan memindahkan socket ke
lokasi lain.

## Konsekuensi

- Path state dibatasi panjang; user dengan path home panjang harus memakai `BKIT_STATE` pendek. Didokumentasikan di README, bukan ditambal dengan sihir.
- Karena `tabId` = nama CLI, tidak ada kemungkinan mismatch antara "tab yang dilihat daemon" dan "tab yang dilihat engine".
- Session dengan nol tab tetap punya proses daemon; ini disengaja supaya `tab-new` cepat setelah `close`, dan supaya ref generation tetap konsisten.
- `--tab` membuat satu round trip tetap satu request; tidak ada state tambahan di client.

## Amendemen 2026-12-30 — nama session default

ADR-0021 poin 13: nama default berasal dari folder project, bukan `default`.
