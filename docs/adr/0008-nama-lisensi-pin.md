# ADR-0008 — Nama, lisensi, dan strategi pin native-kit

- Status: accepted; pin diubah oleh ADR-0011
- Tanggal: 2026-12-25
- Menutup: pertanyaan terbuka §10.1 (nama), §10.6 (lisensi)

## Konteks

Tiga hal yang memblokir rilis tapi tidak memblokir pembangunan internal: nama, lisensi, dan cara mengikuti native-kit yang HEAD-nya tidak bisa di-compile.

Fakta terverifikasi hari ini:

- `blood 0.0.19 (#54f5e63e, store vintage #c0ae8ad1)` terpasang, `~/.local/bin/blood`.
- `bnk` terpasang di `~/.local/bin/bnk`, `bnk list` → 24 tool.
- `native-kit` checkout `c2836ea`, build sehat. HEAD `a40f68e` (25 Des 2026) **gagal compile**: 3 error Rust di `engine/crates/scene-runtime` (`ureq` tidak ada di deps, `&self` vs `&mut self`, `&str` vs `String`).
- Blood sendiri **MIT** (Copyright 2026 Anomaly). native-kit **MIT** (Copyright 2026 Daniel White).

## Keputusan

### Nama

- **Project**: `bkit`
- **Binary**: `bkit`

Alasan:

1. Empat karakter. Agent menjalankan puluhan command per sesi; setiap karakter dihitung.
2. Tidak mengklaim kompatibilitas Playwright (D4). `bloodwright` ditolak karena sufiks `-wright` menyiratkan paritas dengan `playwright`, padahal engine hanya WebKit/macOS.
3. Tidak menabrak nama lain yang dipakai: `bnk` adalah binary native-kit, `bkit` adalah binary milik kita. Beda satu huruf, tapi `bnk` tidak pernah dipanggil langsung oleh pengguna.

Yang **tidak** dipakai: `playwright-cli`, `pw`, `bpw` (usulan lama di CONTEXT §10.1 — diganti karena `bpw` tidak berarti apa-apa bagi pengguna baru).

### Lisensi

**MIT** untuk repo ini.

Alasan: kedua dependensi langsung (Blood, native-kit) MIT, jadi tidak ada kewajiban tambahan dan tidak ada ketidakcocokan. MIT juga yang paling tidak mengejutkan untuk tool lokal macOS.

### Pin native-kit

1. **Pin ke commit SHA, bukan branch, bukan tag.** Target sekarang: `c2836ea` (v2.0.0). Tag bisa dipindah; SHA tidak.
2. **Tidak pernah mengejar branch.** HEAD yang rusak adalah demonstrasi mengapa: build dari branch membuat repo ini gagal build karena kesalahan orang lain.
3. **Verifikasi sebelum dipakai** — tiga cek, semuanya harus lolos:
   - `bnk list` mengembalikan 24 tool;
   - `bnk session` menerima satu envelope `{"v":2,"id":1,"name":"preview_status","arguments":{"tabId":"missing"}}` dan membalas `code:"unknown_tab"` (bukti framing v2 hidup);
   - `preview_open` + `preview_close` pada `about:blank` sukses.
4. **Capability probe saat daemon start.** Daemon memanggil `bnk list`, lalu mencocokkan **daftar tool wajib** untuk command yang dipakai. Kalau ada yang hilang, daemon menolak start dengan `engine_unavailable` dan pesan yang menyebut tool mana yang tidak ada. Ini membuat ketidakcocokan versi terlihat sekali di awal, bukan sebagai error acak di tengah sesi.
5. **Tool wajib v1** (20 web): `preview_open`, `preview_status`, `preview_close`, `preview_resize`, `preview_navigate`, `preview_evaluate`, `preview_act`, `preview_snapshot`, `preview_capture`, `preview_trace`, `preview_wait_for`, `preview_back`, `preview_forward`, `preview_reload`, `preview_cookies`, `preview_events`, `preview_handoff`, `preview_send`, `preview_receive`, `preview_set_cookies`. Tool media tidak wajib.
6. **Kontribusi ke hulu dulu.** Kemampuan engine baru (fase 4) dikirim sebagai PR ke `danielwh2/native-kit` mengikuti AGENTS.md-nya. Fork hanya kalau PR macet lebih dari 2 minggu **dan** kemampuan itu memblokir fase yang sedang dikerjakan; fork wajib dicatat di ADR baru dengan nama remote + SHA.
7. **Naik pin = ADR.** Menaikkan SHA pin bukan edit diam-diam: butuh catatan singkat (commit baru, tool baru/berubah, hasil tiga cek) supaya riwayat kenaikan bisa ditelusuri.

## Konsekuensi

- Kalau native-kit HEAD diperbaiki upstream, repo ini tetap di `c2836ea` sampai ada alasan konkret untuk naik (mis. butuh knob `interactiveOnly` yang hanya ada di HEAD). Tanpa alasan, tidak naik.
- Fitur yang hanya ada di HEAD (`interactiveOnly`, `maxNodes`, `includePixels`, `checks`, `backend`, `clock`) **tidak boleh** dipakai di v1 — ia akan lenyap saat pin `c2836ea` dipakai. Semua ADR sebelumnya mengasumsikan `c2836ea`.
- Probe daemon berarti **tidak ada** dukungan "mungkin versi lain juga jalan". Ketidakcocokan = gagal cepat.
- MIT berarti tidak perlu NOTICE file terpisah; lisensi dependensi dicantumkan di README saat rilis.

## Amendemen 2026-12-30

- `danielwh2/native-kit` kini bernama `danielwh2/dormer`, dan binary-nya `dormer`. ADR-0011 memindahkan pin ke `24a24bd`; kode masih memakai `c2836ea` sampai ADR itu diimplementasikan.
- Fakta "HEAD gagal compile" hanya benar untuk `a40f68e`. HEAD `24a24bd` (28 Des 2026) berhasil di-build dan meluluskan seluruh suite `bkit`.
- Cek "mengembalikan 24 tool" terlalu ketat: `24a24bd` mengembalikan 39 dan tetap memuat ke-20 tool wajib. Penggantinya ada di ADR-0011 poin 3.
