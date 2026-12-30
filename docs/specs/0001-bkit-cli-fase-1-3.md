# Spec 0001 — `bkit` CLI (fase 1–3)

> **Pembaruan 2026-12-30.** Spec ini sudah diimplementasikan. User story 34 dan 41 dikoreksi oleh ADR-0017: `hover` memakai event DOM secara default, dan modifier ditulis `press Shift+Tab`. Bagian Out of Scope kini diatur ADR-0009 sampai ADR-0020. Aturan `snapshot`, `find`, dan `--upload-root` di bawah akan diganti ADR-0018 dan ADR-0020.

Status: selesai diimplementasikan (2026-12-28)
Tanggal: 2026-12-25
ADR terkait: 0001–0008 (lihat `docs/adr/README.md`)
Glossary: `docs/glossary.md`

## Problem Statement

Agent dan saya butuh cara menggerakkan browser dari terminal di Mac: buka halaman, lihat elemen yang bisa diklik, klik, isi form, ambil screenshot. Cara yang ada sekarang tidak cocok. `playwright-cli` membawa Chromium/Firefox/WebKit (216 MB), butuh Node, dan mengklaim multi-browser — padahal yang saya butuhkan hanya WebKit di macOS. Engine yang sudah ada di mesin (`native-kit`) cepat untuk operasi berulang (PNG 7,3 ms, prepared URL 27,1 ms) tapi belum bisa dipakai sebagai alat sehari-hari: permukaannya `bnk session`, sebuah pipa stdin/stdout JSON mentah yang mati setiap kali proses selesai, ref elemennya (`e<epoch-acak>-<n>`) berganti tiap snapshot sehingga tidak bisa dipakai lintas command, dan tidak ada cara manusiawi untuk melihat halaman tanpa menulis skrip Python.

Akibatnya setiap sesi E2E manual berarti: menulis driver Python, mengelola proses `bnk` sendiri, mencocokkan respons yang datang tidak berurutan, dan menebak elemen mana yang dimaksud. Cold start engine 240 ms terbuang di setiap percobaan.

## Solution

`bkit` — satu binary Blood (±536 KB) dengan permukaan command mirip `playwright-cli`, di atas engine `native-kit`.

- **Session daemon.** `bkit open` menyalakan daemon yang menahan satu proses `bnk session` hidup. Command berikutnya (`bkit snapshot`, `bkit click e3`) adalah proses kecil yang menyambung ke daemon lewat Unix socket, satu round trip, cetak, keluar. Biaya 240 ms dibayar sekali per sesi, bukan per command.
- **Ref stabil milik CLI.** `bkit snapshot` mencetak `e1 link "About"`, `e2 textbox "Search"`, `e3 button "Go"`. Nomor itu dipakai command berikutnya. Ref dari snapshot lama **ditolak** (`stale_ref`, exit 6), bukan diterjemahkan ulang ke elemen lain. Nomor **monotonik per tab** (ADR-0004): snapshot berikutnya melanjutkan `e4`, `e5`, … sehingga ref basi tidak pernah menunjuk elemen lain.
- **Output untuk manusia dan untuk mesin.** Default teks ringkas; `--json` mengeluarkan payload engine utuh; `--raw` mengeluarkan array elemen interaktif mentah.
- **Error yang bisa dibedakan.** Exit code memisahkan "session belum ada", "ref basi", "engine timeout", dan "engine menolak" — supaya agent bisa memutuskan sendiri langkah pemulihannya.
- **Batas jujur.** Tidak ada klaim kompatibel Playwright, tidak ada Chromium, tidak ada `run-code`. Yang belum didukung engine tidak dipalsukan.

Fase yang dicakup spec ini: fase 1–3 roadmap (skeleton, core command, output & ref). Runner (fase 5) menyusul di spec berikutnya.

## User Stories

1. Sebagai pengguna, saya ingin `bkit --version` mencetak versi, supaya saya tahu binary mana yang jalan.
2. Sebagai pengguna, saya ingin `bkit --help` mencetak daftar command beserta flag, supaya saya tidak perlu membaca sumber.
3. Sebagai pengguna, saya ingin command yang tidak dikenal gagal dengan exit 2 dan pesan yang menyebutkan cara melihat help, supaya salah ketik tidak menghasilkan perilaku aneh.
4. Sebagai pengguna, saya ingin `bkit open https://example.com` membuka tab dan mencetak url, title, viewport, dan nama tab, supaya saya dapat konfirmasi tanpa command kedua.
5. Sebagai pengguna, saya ingin `bkit open` tanpa URL membuka `about:blank`, supaya saya bisa menyiapkan sesi sebelum navigasi.
6. Sebagai pengguna, saya ingin `bkit open --width 1280 --height 800` menentukan viewport sejak awal, supaya layout yang diuji sesuai target.
7. Sebagai pengguna, saya ingin `bkit open` saat daemon sudah jalan tetap berhasil (menambah tab), supaya saya tidak perlu mengingat state.
8. Sebagai pengguna, saya ingin command selain `open` yang dijalankan tanpa session gagal cepat dengan exit 3 dan pesan "jalankan `bkit open`", supaya saya tidak menunggu timeout.
9. Sebagai pengguna, saya ingin `bkit kill` menghentikan daemon dan membersihkan socket, supaya tidak ada proses menggantung.
10. Sebagai pengguna, saya ingin `bkit kill` tetap bekerja saat daemon menggantung, supaya saya tidak perlu `kill -9` manual.
11. Sebagai pengguna, saya ingin `bkit list` menampilkan session yang punya state di disk, supaya saya tahu apa yang ada.
12. Sebagai pengguna, saya ingin daemon mati sendiri setelah 30 menit menganggur, supaya tidak ada proses yang lupa dimatikan.
13. Sebagai pengguna, saya ingin `bkit -s e2e open` membuat session terpisah, supaya pekerjaan agent lain tidak saling mengganggu.
14. Sebagai pengguna, saya ingin nama session yang tidak valid (mengandung `/`, spasi, atau `..`) ditolak dengan exit 2, supaya tidak ada path aneh yang terbentuk.
15. Sebagai pengguna, saya ingin `bkit -s=staging goto URL` bekerja dengan dua bentuk flag (`-s X` dan `-s=X`), supaya saya tidak perlu menghafal satu bentuk.
16. Sebagai pengguna, saya ingin `bkit goto URL` mencetak status tab setelah navigasi, supaya saya tahu halaman benar-benar pindah.
17. Sebagai pengguna, saya ingin `bkit back`, `bkit forward`, dan `bkit reload` bekerja pada tab aktif, supaya navigasi dasar tidak butuh `eval`.
18. Sebagai pengguna, saya ingin `bkit go-back` dan `bkit go-forward` diterima sebagai alias, supaya kebiasaan `playwright-cli` tidak menghukum saya.
19. Sebagai pengguna, saya ingin `bkit resize 1280 800` mengubah viewport tab aktif, supaya saya bisa menguji breakpoint.
20. Sebagai pengguna, saya ingin `bkit status` mencetak url, title, viewport, dan tab aktif, supaya saya bisa memeriksa state tanpa snapshot penuh.
21. Sebagai pengguna, saya ingin `bkit snapshot` mencetak satu baris per elemen interaktif dengan ref `e1..eN` (monotonik per tab: snapshot berikutnya melanjutkan penomoran), supaya saya bisa memilih target klik dan ref lama tidak pernah salah elemen.
22. Sebagai pengguna, saya ingin snapshot menyertakan role dan nama elemen (aria-label, label, teks, placeholder, alt), supaya saya paham elemen itu apa tanpa melihat layar.
23. Sebagai pengguna, saya ingin elemen `disabled` ditandai di baris snapshot, supaya saya tidak mencoba mengklik yang mati.
24. Sebagai pengguna, saya ingin nama elemen dipotong pada 100 karakter, supaya satu baris tetap terbaca dan output agent tetap kecil.
25. Sebagai pengguna, saya ingin `bkit snapshot --raw` mencetak array JSON elemen interaktif, supaya saya bisa memprosesnya dengan `jq`.
26. Sebagai pengguna, saya ingin `bkit snapshot --json` mencetak payload engine utuh (termasuk `dom`, `visibleText`, `consoleEntries`, `networkEntries`), supaya saya tidak kehilangan data yang tidak ditampilkan CLI.
27. Sebagai pengguna, saya ingin `bkit snapshot` berikutnya menggeser generasi, supaya `e1` selalu berarti elemen dari snapshot terbaru.
28. Sebagai pengguna, saya ingin `bkit click e3` dengan `e3` dari snapshot lama gagal `stale_ref` tanpa menyentuh engine, supaya saya tidak mengklik elemen yang salah.
29. Sebagai pengguna, saya ingin pesan `stale_ref` menyuruh saya menjalankan `snapshot` lagi, supaya pemulihannya jelas.
30. Sebagai pengguna, saya ingin `bkit find "Sign in"` melakukan snapshot baru lalu menyaring hasilnya, supaya saya bisa mencari tanpa membaca seluruh daftar.
31. Sebagai pengguna, saya ingin `bkit find --regex "/sign (in|up)/i"` mendukung regex dengan flag, supaya pencarian tidak terbatas substring.
32. Sebagai pengguna, saya ingin `bkit find "Add" --filename hasil.txt` menulis hasil ke file, supaya output besar tidak membanjiri terminal agent.
33. Sebagai pengguna, saya ingin `bkit click e3`, `bkit dblclick e3`, dan `bkit hover e3` bekerja dengan ref maupun CSS selector, supaya saya bisa memakai yang paling praktis.
34. Sebagai pengguna, saya ingin klik dan hover terjadi sebagai event OS asli (`isTrusted === true`), supaya halaman yang memeriksa `event.isTrusted` tidak menolak aksi saya.
35. Sebagai pengguna, saya ingin `bkit click e3 --dom` memaksa jalur event DOM, supaya saya punya jalan keluar saat jalur native tidak cocok.
36. Sebagai pengguna, saya ingin `bkit type "teks"` mengetik ke elemen yang sedang fokus, supaya saya bisa melanjutkan setelah `click`.
37. Sebagai pengguna, saya ingin `bkit type e2 "teks"` mengetik ke ref tertentu, supaya saya tidak bergantung pada fokus saat ini.
38. Sebagai pengguna, saya ingin `bkit fill e2 "teks"` mengosongkan dulu lalu mengisi, supaya hasilnya deterministik.
39. Sebagai pengguna, saya ingin `bkit fill e2 "teks" --submit` menekan Enter setelah mengisi, supaya satu command menyelesaikan form.
40. Sebagai pengguna, saya ingin `bkit press Enter`, `Tab`, `Escape`, `Space`, dan tombol panah bekerja, supaya navigasi keyboard bisa diuji.
41. Sebagai pengguna, saya ingin `bkit press Tab --modifiers Shift` (dan `Control`/`Option`/`Command`) bekerja, supaya shortcut bisa diuji.
42. Sebagai pengguna, saya ingin `bkit select e4 b` memilih opsi berdasarkan `value`, supaya dropdown bisa diuji.
43. Sebagai pengguna, saya ingin `bkit scroll 0 600` menggulir halaman, supaya konten di bawah lipatan bisa diperiksa.
44. Sebagai pengguna, saya ingin `bkit upload e5 berkas.pdf` mengunggah file dari `--upload-root` yang ditentukan saat `open`, supaya saya tidak perlu menulis skrip.
45. Sebagai pengguna, saya ingin `bkit upload` menolak path di luar `--upload-root` dengan pesan yang jelas, supaya tidak ada file acak yang terbaca.
46. Sebagai pengguna, saya ingin `bkit tabs` menampilkan daftar tab dan menandai yang aktif, supaya saya tahu posisi saya.
47. Sebagai pengguna, saya ingin `bkit tab-new URL` membuka tab baru dan mencetak namanya (`t1`, `t2`, …), supaya saya bisa mengarahkan command berikutnya.
48. Sebagai pengguna, saya ingin `bkit tab-select t2` memindahkan tab aktif, supaya command berikutnya mengenai tab yang benar.
49. Sebagai pengguna, saya ingin `bkit tab-close t2` menutup satu tab, supaya tab yang tidak dipakai tidak menumpuk.
50. Sebagai pengguna, saya ingin `bkit --tab=t2 snapshot` mengenai tab lain tanpa memindahkan tab aktif, supaya dua alur bisa bekerja paralel.
51. Sebagai pengguna, saya ingin `bkit close` menutup tab aktif dan memindahkan fokus ke tab berikutnya, supaya pembersihan terasa alami.
52. Sebagai pengguna, saya ingin daemon tetap hidup setelah tab terakhir ditutup, supaya `bkit tab-new` berikutnya tidak membayar cold start lagi.
53. Sebagai pengguna, saya ingin `bkit eval "document.title"` mencetak nilai JSON dari halaman, supaya saya bisa memeriksa state aplikasi.
54. Sebagai pengguna, saya ingin `bkit eval` yang mengembalikan nilai non-JSON gagal dengan kode `javascript` dan pesan engine, supaya saya tahu batasnya alih-alih menerima nilai palsu.
55. Sebagai pengguna, saya ingin `bkit console` mencetak entri console halaman, supaya saya bisa melihat error JavaScript tanpa devtools.
56. Sebagai pengguna, saya ingin `bkit console` bersifat tidak merusak (panggilan berulang menampilkan entri yang sama), supaya pembacaan tidak menghilangkan bukti.
57. Sebagai pengguna, saya ingin `bkit console --clear` mengosongkan buffer setelah mencetak, supaya saya bisa menandai batas antar langkah.
58. Sebagai pengguna, saya ingin `bkit requests` mencetak entri jaringan (url, status, type), supaya saya tahu request apa yang terjadi.
59. Sebagai pengguna, saya ingin `bkit screenshot` mencetak "inline screenshot" bila tidak ada `--filename`, supaya saya tahu tidak ada file yang ditulis.
60. Sebagai pengguna, saya ingin `bkit screenshot --filename /tmp/a.png` menulis PNG dan mencetak path-nya, supaya saya bisa melampirkan bukti.
61. Sebagai pengguna, saya ingin `bkit screenshot` gagal dengan pesan jelas bila path sudah ada, supaya bukti lama tidak tertimpa tanpa sadar.
62. Sebagai pengguna, saya ingin `bkit wait selector "#out"`, `wait text "clicked:"`, `wait url "/dashboard"`, dan `wait network_idle` bekerja, supaya saya bisa menunggu kondisi tanpa `sleep`.
63. Sebagai pengguna, saya ingin `bkit wait` menghormati `--timeout` saya dan benar-benar menunggu selama itu, supaya menunggu 30 detik tidak dipotong diam-diam.
64. Sebagai pengguna, saya ingin `--timeout MS` berlaku untuk satu command, supaya saya bisa memberi batas longgar hanya pada langkah yang lambat.
65. Sebagai pengguna, saya ingin setiap command punya deadline default 15 detik, supaya command yang menggantung tidak membekukan agent.
66. Sebagai pengguna, saya ingin timeout engine (exit 4) dan timeout CLI (exit 5) dibedakan, supaya saya tahu siapa yang kehabisan waktu.
67. Sebagai pengguna, saya ingin nilai `--timeout 0` benar-benar tanpa batas, supaya debugging manual mungkin.
68. Sebagai pengguna, saya ingin retry hanya terjadi pada operasi baca, supaya `click` tidak pernah terjadi dua kali.
69. Sebagai pengguna, saya ingin `bkit` mengembalikan exit 0 hanya saat sukses, supaya `&&` di skrip bisa dipercaya.
70. Sebagai pengguna, saya ingin error engine diteruskan dengan kode aslinya (`policy`, `unknown_tab`, `navigation_failed`, `javascript`, `operation_failed`, `invalid_arguments`), supaya saya bisa membedakan penyebab.
71. Sebagai pengguna, saya ingin pesan error ke stderr dan hasil ke stdout, supaya pipeline tidak tercemar.
72. Sebagai pengguna, saya ingin `--json` konsisten untuk semua command, supaya satu parser bisa menangani semuanya.
73. Sebagai pengguna, saya ingin state disimpan di `$BKIT_STATE` bila saya set, supaya saya bisa mengisolasi sesi uji di direktori sementara.
74. Sebagai pengguna, saya ingin path state yang terlalu panjang ditolak dengan pesan yang menyebut `BKIT_STATE`, supaya kegagalan socket tidak muncul sebagai error samar.
75. Sebagai pengguna, saya ingin daemon memeriksa `bnk list` saat start dan menolak jalan bila tool wajib tidak ada, supaya ketidakcocokan versi engine terlihat di awal.
76. Sebagai pengguna, saya ingin pesan penolakan itu menyebut tool mana yang hilang, supaya saya tahu harus build engine versi apa.
77. Sebagai agent, saya ingin alur `open → goto → snapshot → click → eval` berjalan tanpa menulis skrip, supaya satu sesi debug selesai dalam lima command.
78. Sebagai agent, saya ingin output snapshot kecil dan stabil, supaya konteks yang saya bakar sedikit.
79. Sebagai agent, saya ingin `stale_ref` tidak pernah menjadi klik yang salah, supaya saya bisa mempercayai kegagalan.
80. Sebagai agent, saya ingin satu command = satu proses = satu exit code, supaya saya bisa memanggilnya dari skrip apa pun.
81. Sebagai pengguna, saya ingin tab saya tidak hilang saat command lain menutup tabnya, supaya pekerjaan paralel tidak saling menghapus.
82. Sebagai pengguna, saya ingin `bkit list` tidak menyalakan daemon, supaya memeriksa state tidak punya efek samping.
83. Sebagai pengguna, saya ingin sisa socket mati (daemon sudah tidak ada) dibereskan oleh `open` berikutnya, supaya saya tidak perlu menghapus file manual.
84. Sebagai pengguna, saya ingin README menjelaskan batas jujur (WebKit saja, macOS 14+, tanpa `run-code`), supaya harapan saya tidak salah sejak awal.

## Implementation Decisions

### Modul

Dua package Blood dalam satu workspace, `toolchain: "0.0.19"`.

- **`core`** — logika yang dipakai CLI sekarang dan runner nanti:
  - protokol wire v1: encode/decode request, bentuk balasan `ok`/`err`;
  - client engine: spawn `bnk session`, bangun envelope v2, **demux balasan lewat `id`** (bukan urutan baris), budget timeout;
  - tabel ref: generasi per tab, penomoran `e1..eN`, penolakan ref basi;
  - path & nama: state root, direktori session, validasi nama session, batas panjang socket;
  - taksonomi kode error CLI.
- **`cli`** — binary `bkit`:
  - parser argv (flag global + positional per command);
  - dispatcher: peta command → op, panggil `core`, petakan hasil ke exit code;
  - client socket: satu koneksi per command, auto-start daemon hanya untuk `open`;
  - daemon: `flock`, listen, loop satu-request-satu-balasan, state session (tab aktif, daftar tab, generasi ref per tab), probe engine;
  - formatter: teks default, `--json`, `--raw`.

### Kontrak wire v1 (CLI ↔ daemon)

Satu koneksi = satu baris request = satu baris reply, lalu tutup. Ini keputusan, bukan implementasi sementara: tanpa koneksi persisten tidak ada parser stateful di dua sisi.

```
Request  {"v":1,"op":"click","session":"default","tab":"t1","arg":"e3","value":"","path":"",
          "width":0,"height":0,"x":0,"y":0,"timeout":<sisa budget ms>,"json":false,"raw":false}
Reply ok {"ok":true,"data":<payload engine apa adanya>}
Reply err{"ok":false,"code":"<kode>","message":"<teks>"}
```

`data` di-splice sebagai byte dari engine, tidak di-decode lalu di-encode ulang, supaya field yang tidak dikenal CLI tidak hilang pada `--json`.

`v` selain 1 → `unsupported_version`. Nama session di request harus sama dengan nama session daemon → kalau beda `wrong_session`.

### Peta command → tool engine

| Command | Tool engine | Catatan |
|---|---|---|
| `open` | `preview_open` | balasan engine sudah berisi url/title/viewport → langsung dicetak |
| `goto` | `preview_navigate` | |
| `back`/`forward`/`reload` | `preview_back`/`_forward`/`_reload` | |
| `resize` | `preview_resize` | |
| `status` | `preview_status` | |
| `close`/`tab-close` | `preview_close` | |
| `snapshot`/`find` | `preview_snapshot` | `find` selalu snapshot baru lalu filter di CLI |
| `click`/`dblclick`/`hover`/`type`/`fill`/`press`/`select`/`scroll`/`upload` | `preview_act` | `action` = `click`/`double_click`/`hover`/`type`/`press_key`/`select_option`/`scroll`/`upload_file` |
| `eval` | `preview_evaluate` | ekspresi saja |
| `console`/`requests` | `preview_trace` | tanpa `clear` secara default |
| `screenshot` | `preview_capture` | |
| `wait` | `preview_wait_for` | |
| `tabs`/`tab-new`/`tab-select` | — (state daemon) | `tab-new` = `preview_open` dengan `tabId` baru |

### Semantik aksi

- `click`, `dblclick`, `press` memakai jalur **native** (`isTrusted === true`) secara default; `--dom` memaksa jalur event DOM. Catatan risiko: jalur native pada tab offscreen belum dibuktikan menghasilkan efek halaman — acceptance test wajib membuktikannya lewat efek yang teramati di halaman, bukan lewat balasan engine.
- `hover` memakai **DOM** secara default (`--native` opt-in). Engine membatasi `native` untuk `hover` hanya bila `native: true` eksplisit, dan mengecualikan `type` sepenuhnya. Default native berlaku untuk `click`/`dblclick` (dan `press_key`, yang memang hanya punya jalur native).
- `right-click` dan `scroll` memakai jalur DOM/default engine; `scroll` native hanya bila `--native` diberikan, karena memerlukan commit scrolling tree.
- `type` selalu DOM — engine mengecualikan `type` dari jalur native, jadi `isTrusted` untuk pengetikan memang `false`. Ini keterbatasan engine yang dicatat, bukan sesuatu yang ditambal CLI.
- `fill` = `type` dengan `clear: true`. `fill --submit` menambah satu envelope `press_key` `Enter`.
- `press` hanya menerima tombol yang dikenal engine: `Enter`, `Tab`, `Escape`, `Space`, `ArrowLeft`, `ArrowRight`, `ArrowUp`, `ArrowDown`. Tombol lain menggagalkan command dengan pesan yang menyebut daftar itu (lebih cepat daripada membiarkan engine membalas "Unknown key"). Modifier yang dikenal: `Shift`, `Control`, `Option`, `Command`, digabung dengan `+`.
- `press` tidak punya padanan DOM di engine (`preview_act` dengan `key` selalu lewat jalur responder), jadi `--dom` **hanya** berlaku untuk `click`/`dblclick`; `--dom` pada `press` ditolak sebagai `usage` alih-alih diabaikan diam-diam.
- `upload` mengirim nama file relatif terhadap `--upload-root` (engine menolak path dengan `/`). `--upload-root` hanya boleh diberikan bersama `--lock-origin` (atau root lokal `kit://app/`), karena engine menolak upload tanpa origin lock/local root saat `open`.

### Snapshot, ref, dan generasi

- Satu tabel ref per tab. Setiap `snapshot` menaikkan generasi tab itu; semua `eN` generasi sebelumnya basi.
- Ref basi ditolak di CLI sebelum memanggil engine (`stale_ref`, exit 6). Ref basi **tidak pernah** dipetakan ulang.
- Balasan engine yang menandakan elemen hilang (`javascript` / "Missing, stale or disabled target") diteruskan apa adanya; CLI tidak menerjemahkannya menjadi `stale_ref`.
- CSS selector dan koordinat lewat tanpa dipetakan dan tanpa validasi.
- Output default: `eN role "name"` + ` [disabled]` bila perlu. Name dipotong 100 karakter secara unicode-safe.
- `console`/`requests` membaca `preview_trace` tanpa `clear` supaya idempoten; `--clear` mengosongkan setelah mencetak (urutan "kembalikan dulu, baru kosongkan" milik engine sudah diverifikasi).

### Timeout

- Client memegang deadline (default 15 000 ms, `--timeout MS`, `0` = tanpa batas).
- `timeoutMs` dikirim eksplisit ke engine = `min(sisa budget, 60 000)`.
- Sisa < 200 ms → gagal lokal `timeout` tanpa memanggil engine.
- Retry: hanya operasi baca (`snapshot`, `status`, `console`, `requests`, `eval`, `screenshot`, `wait`), hanya kode `timeout`, maksimum sekali, hanya bila sisa deadline ≥ durasi percobaan pertama.

### State & lifecycle

- State root: `$BKIT_STATE` → `$HOME/.local/state/bkit` → `/tmp/bkit-state`.
- Layout per session: `sock`, `lock`, `daemon.log`, `pid` (tambahan terhadap ADR-0007; lihat amendemen di ADR tersebut).
- Panjang `<root>/sessions/<name>/sock` > 100 byte → `usage` exit 2 dengan pesan menyebut `BKIT_STATE`.
- Hanya `open` yang menyalakan daemon; command lain gagal `no_session` exit 3.
- Start dicegah ganda dengan `flock`; yang kalah lock menunggu socket siap (≤5 s).
- `kill`: kirim `{"op":"kill"}`, daemon balas lalu keluar dan menghapus socket. Bila tidak menjawab dalam 2 s, kirim SIGTERM ke pid di file `pid`.
- Socket mati (connect gagal) → command melaporkan `no_session`; `open` berikutnya membersihkannya setelah memegang lock.
- `list` hanya membaca direktori session, tidak menyalakan daemon dan tidak melakukan probe liveness.

### Probe engine

- Daemon menjalankan `bnk list` sebagai subprocess sebelum melayani request, lalu mencocokkan 20 tool web wajib (ADR-0008).
- Engine di-resolve lewat `PATH` (tanpa flag path khusus). Test mengganti engine dengan menaruh `bnk` palsu di depan `PATH` proses CLI; daemon mewarisi `PATH` itu.
- Tool hilang → daemon menolak start, `engine_unavailable`, pesan menyebut tool yang hilang.

### Exit code

`0` sukses · `2` usage/argumen · `3` session/engine tidak tersedia · `4` error engine · `5` timeout CLI · `6` ref basi · `1` kesalahan protokol internal.

## Testing Decisions

**Prinsip.** Test yang baik menguji perilaku yang terlihat dari luar: exit code, byte stdout, stderr, dan file yang ditulis. Tidak ada test yang memanggil fungsi internal atau memeriksa struktur data dalam. Nama modul internal boleh berubah; kontrak proses tidak.

**Tiga seam, sesuai kesepakatan:**

1. **Batas proses CLI (seam utama).** Jalankan binary `bkit` dengan argv dan `BKIT_STATE` di direktori sementara. Assert: exit code, stdout, stderr, artefak (PNG, file hasil `find`), dan tidak ada proses daemon tersisa setelah `kill`. Seam ini menutup parsing argv, auto-start daemon, wire v1, kode error, format snapshot/ref, clamp timeout, dan seluruh peta command.
2. **Batas proses engine (substitusi).** Karena engine di-resolve lewat `PATH`, test menaruh skrip `bnk` palsu di depan `PATH` yang berbicara envelope v2. Dipakai hanya untuk kasus yang tidak deterministik dengan WebKit asli: balasan out-of-order, tool hilang saat probe, engine mati di tengah command, dan kode error engine yang sulit dipicu (mis. `policy`). Skrip palsu itu juga harus menjawab `bnk list` karena probe memakainya.
3. **Unit in-package (`blood test`).** Fungsi murni: encode/decode request, penomoran ref + penolakan generasi lama, clamp sisa budget, validasi nama session, pemetaan tombol `press`. Tanpa layanan sistem — tidak perlu layer `provide`.

**Fixture halaman** disajikan lewat HTTP loopback (engine menolak `data:`), dengan halaman yang punya efek teramati: tombol yang menulis ke `#out`, input ber-`aria-label`, `select` dua opsi, dan halaman kedua untuk `back`/`forward`.

**Kasus acceptance wajib** (satu skrip, assertions tegas):

- alur lima langkah: `open` → `goto` → `snapshot` → `click e3` → `screenshot --filename`, lalu `eval` membuktikan klik benar-benar mendarat (teks `#out` berubah);
- `type e2` + `fill --submit` mengubah state halaman;
- `snapshot` kedua membatalkan `e1` generasi pertama (`stale_ref`, exit 6, stderr menyuruh `snapshot`);
- `snapshot --raw` dan `--json` menghasilkan JSON valid;
- `click` pada CSS selector bekerja tanpa snapshot;
- `wait text` yang sudah terpenuhi balik < 1 s; `wait` yang tidak pernah terpenuhi menghormati `--timeout` dan keluar 5, bukan menggantung;
- command tanpa session → exit 3; `kill` → daemon hilang, `list` tidak menyalakan daemon;
- engine palsu: balasan `id` terbalik tetap demux benar; engine tanpa satu tool wajib → exit 3 dengan nama tool; engine keluar di tengah → exit 3/4 tanpa menggantung;
- unit: ref generasi lama ditolak, clamp budget, nama session tidak valid ditolak.

**Prior art.** `native-kit/tests/integration.py` — subprocess ke binary hasil build, server HTTP loopback dalam proses, assertion pada JSON stdout dan artefak, tanpa mocking internal. Untuk unit, contoh `memfs.blood` di distribusi Blood menunjukkan gaya `test "..."` dengan assertion langsung.

## Out of Scope

**Milik engine (fase 4), bukan CLI:** auto-wait/actionability, isolation per test, input trusted untuk `type`/`select`, storage state penuh (cookie tulis, localStorage/sessionStorage), dialog accept/dismiss, emulasi (color-scheme, media, reduced-motion, device), PDF, cross-origin iframe, network mocking.

**Fase 5:** test runner, spec format, assertion library, paralel, report. ADR-0009 akan menulisnya.

**Fase 6:** tracing/video/recording, HTML report.

**Tidak mungkin di v1 karena engine tidak menyediakannya:**

- `check`/`uncheck` — snapshot tidak melaporkan status checked, dan memutuskan status itu dari DOM adalah engine logic yang dilarang ADR-0002.
- `eval REF EXPR` (element handle) — `preview_evaluate` tidak menerima handle elemen.
- `keydown`/`keyup` terpisah, `mousedown`/`mouseup`, `mousemove`, `drag`/`drop` — engine hanya menyediakan aksi lengkap, bukan event mentah.
- `generate-locator`, `highlight`, `show --annotate` — tidak ada jalur CSS otomatis maupun mode tampil untuk agent.
- `state-save`/`state-load`, `cookie-*` (tulis), `localstorage-*`, `sessionstorage-*`.
- `run-code` (API Playwright penuh) dan multi-browser.

**Batas permanen:** WebKit saja, macOS 14+ Apple Silicon, butuh sesi GUI login.

## Further Notes

- **Risiko tertinggi:** jalur native untuk `click`/`dblclick`/`press` pada tab offscreen belum dibuktikan menghasilkan efek halaman. Acceptance test membuktikannya lewat efek yang teramati. Bila gagal, keputusan berikutnya: default ke DOM untuk tab offscreen dan dokumenkan bedanya, atau kirim perbaikan ke native-kit.
- **`preview_wait_for` tidak presisi** (300 ms → ~1,2 s). Deadline client yang mengikat; CLI menutup socket saat deadline lewat, jadi latensi terburuk = deadline + satu pembacaan baris.
- **`marks` adalah boolean**, bukan array; `marks:[...]` → `invalid_arguments`. CLI tidak memakai `marks` di v1; kotak penanda visual belum diekspos.
- **`text` (caption)** hanya muncul saat capture dijalankan — CLI tidak boleh mengandalkannya pada snapshot biasa.
- **`console.error` dari `preview_evaluate`** kehilangan teks menjadi `"Script error."`; console dari `<script>` halaman utuh. Dokumentasikan agar tidak dilaporkan sebagai bug CLI.
- **`data:` URL ditolak engine** — semua fixture test harus HTTP loopback.
- **Tab list tidak bisa dibaca dari engine** (tidak ada tool list tab), jadi daftar dan tab aktif sepenuhnya milik daemon. Ini alasan `tabs` tidak butuh round trip engine.
- **Belum ada issue tracker** yang terkonfigurasi untuk project ini (tidak ada remote, tidak ada skill `setup-matt-pocock-skills` terpasang), jadi spec ini disimpan di repo. Untuk publikasi ke tracker + label `ready-for-agent`, jalankan `/setup-matt-pocock-skills` lalu ulangi `to-spec`.
- **Dokumen pendamping:** README (cara pakai, batas jujur) dan `LICENSE` (MIT) belum ada; keduanya bagian dari fase 1.
