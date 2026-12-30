# Glossary

Istilah dipakai konsisten di kode, dokumen, dan percakapan.

| Istilah | Arti |
|---|---|
| **engine** | `bnk` dari native-kit. Satu-satunya yang boleh tahu DOM, WebKit, dan input. |
| **session daemon** | Proses Blood milik project ini yang menahan satu proses `bnk session` hidup dan melayani CLI via Unix socket. |
| **envelope** | Satu baris JSON ke `bnk session`: `{"v":2,"id":N,"name":TOOL,"arguments":{...}}`. |
| **ref** | ID elemen hasil snapshot. Native-kit memakai `e<epoch>-<n>` dan mereset map tiap snapshot. |
| **generasi snapshot** | Nomor urut snapshot per tab. Naik satu tiap `snapshot`; `eN` generasi lama basi. (Dulu disebut *snapshot epoch*.) Lihat ADR-0004. |
| **locator** | Alamat elemen: `aria-ref=<ref>`, CSS selector, atau koordinat `x/y`. |
| **actionability** | Syarat Playwright-style sebelum aksi: visible, enabled, stable, receives events. Milik engine; Dormer sudah punya sebagian (ADR-0012). |
| **isolation** | Tiap case mulai dari penyimpanan kosong. Hari ini setiap tab terisolasi; ADR-0014 mengubahnya menjadi per session. |
| **profile** | Penyimpanan login milik engine, dikenali lewat UUID. Satu session `bkit` = satu profile (ADR-0014). |
| **outcome** | Laporan Dormer tentang sejauh mana aksi berjalan. `rejected` = halaman belum melihat apa pun, jadi aman diulang (ADR-0012). |
| **gerbang paritas** | 30 skenario yang menentukan kapan `bkit` boleh dipakai untuk apa (ADR-0010). |
| **spec** | Satu file test yang dijalankan runner. |
| **policy vs engine logic** | Retry/timeout/backoff di sisi kita = policy. Membaca DOM untuk memutuskan aksi = engine logic (dilarang). |
| **retry allowlist** | Operasi **read-only** yang boleh diulang, dan hanya untuk kode `timeout`. Aksi tidak pernah di-retry. Lihat ADR-0005. |
| **wire v1** | Protokol CLI↔daemon milik kita: satu baris JSON, satu koneksi, satu reply. Beda dari **envelope v2** milik native-kit. |
| **kode engine** | `policy`, `timeout`, `unknown_tab`, `navigation_failed`, `javascript`, `operation_failed`, `invalid_arguments`. Diteruskan apa adanya, exit 4. |
| **kode CLI** | (`not_found` dan `incomplete` menyusul lewat ADR-0018) `usage`, `no_session`, `stale_ref`, `timeout`, `connect_failed`, `unsupported_version`, `wrong_session`, `malformed_reply`, `engine_unavailable`. |
| **state root** | `$BKIT_STATE` → `$HOME/.local/state/bkit` → `/tmp/bkit-state`. Lihat ADR-0007. |
| **tab** | Nama milik CLI yang dipakai langsung sebagai `tabId` engine. Tidak ada tabel alias. |
| **sisa budget** | Deadline CLI yang belum terpakai, dikirim ke engine sebagai `timeoutMs` (maks 60 000). Lihat ADR-0006. |
| **caption** | Field `text` pada balasan engine; hanya ada saat gambar diambil (`preview_capture`, atau snapshot dengan `includeImage`/`marks`/`output`). |
| **marks** | Boolean, bukan array. `true` menggambar kotak elemen interaktif ke PNG. `marks:[...]` ditolak `invalid_arguments`. |
