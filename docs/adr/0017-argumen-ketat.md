# ADR-0017 — Argumen yang tidak dipakai adalah kesalahan

- Status: accepted; diimplementasikan 2026-12-30
- Tanggal: 2026-12-30
- Melengkapi: ADR-0005 (kode `usage`)

## Konteks

`bkit` `47653d3` menerima masukan yang tidak punya efek, tanpa peringatan:

```
bkit goto URL junk                 → exit 0
bkit snapshot --submit --clear     → exit 0
bkit open http://127.0.0.1:P/ --lock-origin http://other.example
                                   → exit 0, yang dikunci origin 127.0.0.1:P
```

Untuk agent, salah ketik yang dilaporkan sukses lebih buruk daripada kegagalan: langkah berikutnya dibangun di atas asumsi palsu.

## Keputusan

1. **Tiap command punya daftar flag dan jumlah argumen yang sah.** Di luar itu → `usage`, exit 2, sebelum menyentuh daemon. Daftar hidup di satu tabel yang juga menghasilkan `--help`.
2. **`--lock-origin URL` harus sama dengan origin URL yang dibuka.** Berbeda → `usage`. Engine hanya bisa mengunci origin halaman yang dibuka, jadi nilai lain tidak mungkin dipenuhi.
3. **Modifier tetap ditulis `press Shift+Tab`.** `--modifiers` dari user story 41 tidak ditambahkan; satu cara saja.
4. **`hover` tetap event DOM secara default**, `--native` untuk event asli. User story 34 dikoreksi: yang asli secara default hanya klik.

## Konsekuensi

- Skrip yang selama ini membawa flag tak berguna akan gagal. Itu tujuannya.
- Bisa dikerjakan kapan saja; tidak bergantung pada ADR lain.
