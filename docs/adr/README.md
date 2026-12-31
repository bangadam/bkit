# ADR Index

> **Note (English):** The ADRs are preserved as written during design and are in Indonesian. See [`docs/design-decisions.md`](../design-decisions.md) for an English overview and index.

Keputusan arsitektur `bkit`, urut tanggal. Nomor tidak pernah dipakai ulang; ADR lama tidak dihapus, hanya ditandai digantikan.

| # | Judul | Status | Menutup |
|---|---|---|---|
| [0001](0001-konsumen-v1.md) | Konsumen v1: CLI agent dan test runner | accepted; poin 2 diubah oleh 0010 | — |
| [0002](0002-retry-policy.md) | Batas policy di sisi CLI: retry terbatas | **diperjelas oleh 0005** | — |
| [0003](0003-daemon-lifecycle.md) | Session daemon: start lewat `open`, transport Unix socket | accepted; poin 6 diubah oleh 0019 | §10.3 |
| [0004](0004-snapshot-dan-ref.md) | Snapshot, penomoran ref, dan staleness | accepted; poin 5 diubah oleh 0012, 6–8 oleh 0018, 2 oleh 0021 | §10.4 |
| [0005](0005-protokol-dan-error.md) | Protokol CLI↔daemon dan taksonomi error | accepted; retry aksi diubah oleh 0012, antrean oleh 0019 | — |
| [0006](0006-anggaran-timeout.md) | Anggaran timeout & siapa yang memegang deadline | accepted | — |
| [0007](0007-state-dan-tab.md) | State root, penamaan session, dan model tab | accepted; dilengkapi oleh 0014 dan 0021 | §10.3 |
| [0008](0008-nama-lisensi-pin.md) | Nama, lisensi, dan strategi pin native-kit | accepted; pin diubah oleh 0011, aturan fork oleh 0022 | §10.1, §10.6 |
| [0009](0009-format-spec-runner.md) | Format spec runner: daftar command `bkit` | accepted; runner diimplementasikan, HTML report ditunda | §10.5 |
| [0010](0010-target-pengganti-playwright-cli.md) | `bkit` untuk kerja harian, `playwright-cli` untuk bukti akhir | accepted; command dan skill tersedia, gerbang adopsi tetap terbuka | — |
| [0011](0011-pindah-engine-ke-dormer.md) | Naik pin engine ke Dormer `24a24bd` | accepted; diimplementasikan 2026-12-30 | — |
| [0012](0012-aksi-menunggu-dan-target.md) | Aksi menunggu sampai siap; target role dan koordinat | accepted; diimplementasikan 2026-12-30 | — |
| [0013](0013-kemampuan-engine-lewat-api-publik.md) | Kemampuan engine lewat API publik WebKit | accepted; kemampuan tersedia di fork (0022), diuji terpisah dari pin | — |
| [0014](0014-login-dan-penyimpanan-session.md) | Tab dalam satu session berbagi login | accepted; profile persisten tersedia, state save/load memerlukan fork | — |
| [0015](0015-bukti-e2e-video-dan-skrip.md) | Bukti E2E: video dan skrip | accepted; diimplementasikan, video/trace memerlukan fork | — |
| [0016](0016-mock-jaringan-di-halaman.md) | Mock jaringan lewat hook di halaman | accepted; diimplementasikan di CLI dan fork, diuji di tests/mock.py | Network mocking |
| [0017](0017-argumen-ketat.md) | Argumen yang tidak dipakai adalah kesalahan | accepted; diimplementasikan 2026-12-30 | — |
| [0018](0018-membaca-isi-halaman.md) | `snapshot` dan `find` membaca seluruh isi halaman | accepted; diimplementasikan; `read REF` tersedia di fork (0022) | — |
| [0019](0019-tab-paralel.md) | Tab berbeda berjalan paralel | accepted; diimplementasikan 2026-12-30 | — |
| [0020](0020-file-dan-sertifikat-lokal.md) | Unduhan, upload banyak file, sertifikat lokal | accepted; unduhan tersedia, upload tambahan dan trust-localhost memerlukan fork | — |
| [0021](0021-nyaman-dipakai-agent-ai.md) | `bkit` berjalan baik di tangan agent AI | accepted; diimplementasikan 2026-12-30, kecuali uji dengan agent sungguhan | — |
| [0022](0022-memakai-fork-engine-lokal.md) | Memakai fork Dormer lokal sampai diterima hulu | accepted | — |

## Amendemen 2026-12-31 — status implementasi

Status tabel diperbarui terhadap kode dan test: `cli/runner.blood` dan `tests/runner.py`
(0009), tabel command dan `tests/parity.py` serta `tests/skill.py` (0010),
`tests/keyboard_safety.py` dan `tests/step5.py` (0013), `cli/login.blood` dan
`tests/sessions.py` (0014), `cli/evidence.blood` dan `tests/evidence.py` (0015),
`cli/mock.blood` dan `tests/mock.py` (0016), serta `tests/page_read.py` dan
`tests/step5.py` (0018, 0020). Keberadaan implementasi dan test tidak berarti seluruh
gerbang adopsi sudah lulus. Header ADR lama dipertahankan sebagai catatan sejarah.

## Spec

| Spec | Cakupan | Status |
|---|---|---|
| [0001](../specs/0001-bkit-cli-fase-1-3.md) | CLI `bkit` fase 1–3: skeleton, core command, output & ref | selesai diimplementasikan |

## Masih terbuka

Uji dengan agent sungguhan (ADR-0021) tetap terbuka; hasil suite otomatis bukan
penggantinya. Gerbang paritas ADR-0010 tetap memerlukan bukti pada pasangan biner
yang dirilis. HTML report untuk runner dan emulasi mobile ditunda. Skill dan workflow
CI sudah tersedia; keberadaan workflow tidak membuktikan run CI berhasil.

## Aturan

1. Satu ADR = satu keputusan yang bisa dibantah. Kalau keputusan berubah, tulis ADR baru dan tandai yang lama.
2. Setiap ADR menyebut **fakta terverifikasi** (perintah + output) yang mendasarinya, bukan ingatan.
3. Keputusan yang tidak bisa diverifikasi hari ini ditandai eksplisit sebagai asumsi.
