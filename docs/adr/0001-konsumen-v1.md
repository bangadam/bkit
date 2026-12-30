# ADR-0001 — Konsumen v1: CLI agent dan test runner

- Status: accepted; poin 2 diubah oleh ADR-0010
- Tanggal: 2026-12-25

## Konteks

native-kit unggul di operasi berulang (PNG 7,3 ms, prepared URL 27,1 ms) dan kalah di cold start (240 ms). Dua kandidat konsumen: agent yang men-drive browser lewat command satu baris, atau test runner yang mengeksekusi spec.

## Keputusan

Keduanya jadi konsumen v1, tapi **tidak** lahir bersamaan:

1. CLI agent lebih dulu stabil (fase 2–3 roadmap): surface kecil, cepat, tanpa tunggu pintar.
2. Runner menyusul (fase 5) dan **hanya** boleh memakai primitive yang sudah ada di engine saat itu.

## Konsekuensi

- Butuh package `core` bersama (protokol daemon, mapping ref, tipe hasil) supaya CLI dan runner tidak punya dua implementasi.
- D3 tetap berlaku: auto-wait/actionability dan isolation **tidak** boleh diimplementasikan di CLI atau runner. Selama engine belum punya, runner v1 akan flaky pada halaman dinamis; itu batas yang diterima, bukan bug yang ditambal di sisi kita.
- Urutan fase 4 (engine gaps) menjadi prasyarat kualitas runner, bukan prasyarat CLI.
