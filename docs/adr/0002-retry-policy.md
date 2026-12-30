# ADR-0002 — Batas policy di sisi CLI: retry terbatas

- Status: accepted, **diperjelas oleh ADR-0005** (retry dibatasi ke operasi read-only, kode `timeout` saja)
- Tanggal: 2026-12-25

## Konteks

Auto-wait/actionability belum ada di engine. Agent butuh aksi yang tidak langsung gagal saat elemen belum muncul, tanpa project ini menduplikasi logika browser (D3).

## Keputusan

CLI **boleh**:

- Retry envelope yang gagal, **hanya** untuk kode error engine yang masuk daftar eksplisit, dengan batas waktu total. Daftar final + batasannya ada di ADR-0005: hanya operasi read-only, hanya kode `timeout`, maksimum satu percobaan ulang, dan **tidak pernah** untuk aksi.
- Polling `preview_wait_for` sendiri.

CLI **tidak boleh**:

- Membaca/parse DOM atau ARIA untuk memutuskan apa pun.
- Memilih locator alternatif (ref → CSS → koordinat) saat aksi gagal.
- Retry untuk kode error yang tidak dikenal di daftar; kode tak dikenal langsung menggagalkan command.

## Konsekuensi

- Daftar kode retry harus hidup di satu tempat (`core`) dan diuji terhadap `result.code` nyata dari `bnk session`.
- Begitu engine punya auto-wait, daftar ini menyusut; CLI tidak perlu dirombak.
- Retry bukan pengganti `wait_for` untuk kondisi yang diketahui; ia jaring pengaman.

## Amendemen 2026-12-30

ADR-0012 mengizinkan aksi diulang hanya bila engine menjawab `outcome:"rejected"`, yaitu halaman belum melihat apa pun. Larangan membaca DOM dan menebak locator di ADR ini **tetap berlaku**.
