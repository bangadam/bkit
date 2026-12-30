# ADR-0014 — Tab dalam satu session berbagi login

- Status: accepted (disetujui Adam 2026-12-30); poin 1–4 dan 6 diimplementasikan 2026-12-30; poin 5 menyusul
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0011. Melengkapi: ADR-0007 (model tab)

## Konteks

Setiap tab memakai penyimpanan sementara sendiri. Terverifikasi: login di tab pertama, lalu `tab-new` ke halaman yang sama menampilkan `guest`; di `playwright-cli` menampilkan `user`. CONTEXT §7 mencatat "isolation ❌", padahal keadaannya terbalik: isolasi **terlalu** ketat dan tidak bisa dimatikan.

Terverifikasi di Dormer dengan `profile` (UUID):

- Dua tab dengan profile sama berbagi login (`user`).
- Profile bisa digabung dengan `lockOrigin` dan `uploadRoot`.
- Proses lain yang meminta profile sama ditolak `profile_in_use` setelah 5 s.
- Cookie session **hilang** setelah engine mati, jadi profile saja bukan pengganti `state-save`.
- `preview_profiles {"remove":UUID}` menghapus data; harus menunggu ±3 s setelah tab terakhir ditutup.

## Keputusan

1. **Satu session `bkit` = satu profile engine.** Daemon membuat UUID acak saat start, menyimpannya di `<root>/sessions/<name>/profile` (0600), dan memakainya untuk semua tab.
2. **`tab-new --isolated`** membuka tab tanpa profile, untuk menguji dua pengguna sekaligus.
3. **Profile dihapus saat session berakhir.** Bila daemon mati mendadak, `open` berikutnya menghapus UUID lama sebelum membuat yang baru. Session baru selalu mulai kosong.
4. **`open --persistent`** mempertahankan UUID dan datanya antar-session. Hanya bila diminta.
5. **`state-save FILE` / `state-load FILE`** menyimpan cookie dan localStorage per origin sebagai JSON. File ditulis 0600, menolak menimpa, dan isinya tidak pernah dicetak ke stdout atau `daemon.log`.
6. **Root lokal `kit://app/` selalu terisolasi**, karena engine menolak profile untuk root lokal.

## Konsekuensi

- Perubahan perilaku: tab yang tadinya saling terisolasi kini berbagi login. Skrip yang mengandalkan isolasi harus memakai `--isolated`.
- Data login sempat ada di disk (penyimpanan WebKit milik user) selama session hidup. Hari ini tidak. Itu harga yang diterima untuk berbagi login.
- `kill` bisa bertambah ±3 s karena penghapusan menunggu WebKit melepas profile.
- Poin 1–4 dan 6 bisa dikerjakan tanpa mengubah engine. Poin 5 menunggu engine: penulisan cookie (ADR-0013 butir 5) dan halaman kosong per origin.
- **localStorage origin yang tidak sedang dibuka** dibaca dan ditulis lewat halaman kosong dengan `baseURL` origin itu. Terverifikasi dua arah: nilai terbaca, dan nilai yang ditulis terlihat oleh halaman aslinya. Tidak perlu `fetchData`/`restoreData`, yang baru ada di macOS 26.
- WebKit hanya menyebut nama host yang punya data (`localhost`), tanpa skema dan port. Karena itu daemon mencatat origin lengkap yang pernah dibuka, dan `state-save` mencetak daftar origin yang disimpan.
- `sessionStorage` tidak ikut disimpan; sama dengan perilaku Playwright.

## Amendemen 2026-12-30 — sandbox yang membatasi tulis

Profile WebKit disimpan di folder milik user, di luar `BKIT_STATE`. Di sandbox yang hanya mengizinkan tulis ke satu folder, engine tidak bisa membuka profile, padahal ADR-0021 menuntut `bkit` tetap bekerja di sana.

- Bila engine menolak profile karena penyimpanannya tidak bisa ditulis, dan halaman belum dimuat, daemon membuka tab tanpa profile. **Ini tidak pernah diam-diam:** `open` dan tiap `tab-new` di session itu mencetak `login: not shared between tabs (sandbox blocks WebKit storage)`, dan `--json` memuat `shared_login:false`.
- Satu session tidak pernah mencampur keduanya: pilihannya dibuat di `open` pertama.
- `open --persistent` gagal dengan `connect_failed` yang menyebut penyebabnya, karena janjinya tidak bisa dipenuhi.
- `profile_in_use` tetap kegagalan biasa dan tidak memicu jalur ini.

## Amendemen 2026-12-30 — `state-load` menolak file yang bisa dibaca grup atau orang lain

File state berisi cookie dan `localStorage`, jadi poin 5 diperketat: `state-load` menolak file yang mode-nya dapat dibaca grup atau orang lain (`mode & 0o077 != 0`) dengan `usage` dan pesan "State file must be private (mode 0600); nothing was changed" sebelum menyentuh engine atau storage. `state-save` sudah selalu menulis 0600; celah yang ditutup adalah file yang izinnya diubah setelah disimpan. Uji `state-roundtrip` di `tests/step5.py` menyimpan state, mengubah mode ke 0644, memastikan `state-load` gagal tanpa mengubah apa pun, lalu mengembalikan 0600 dan memastikan `state-load` berhasil.
