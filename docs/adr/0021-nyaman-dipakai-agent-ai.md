# ADR-0021 — `bkit` berjalan baik di tangan agent AI

- Status: accepted (disetujui Adam 2026-12-30); diimplementasikan 2026-12-30, kecuali uji dengan agent sungguhan
- Tanggal: 2026-12-30
- Bergantung pada: ADR-0011, 0012, 0017, 0018
- Mengubah: ADR-0004 poin 2 (semua ref basi tiap snapshot), ADR-0007 (nama session default), ADR-0010 poin 3 dan jadwal skill

## Konteks

ADR 0010–0020 menjawab "apakah `bkit` bisa melakukannya". ADR ini menjawab "apakah agent bisa memakainya tanpa tersesat". Agent hanya tahu apa yang dicetak command, membayar tiap langkah dengan satu giliran model, dan sering bekerja bersama agent lain.

Diukur 2026-12-30 (`bkit` `47653d3`, `playwright-cli` 0.1.25, Dormer `24a24bd`):

| Situasi | `bkit` | `playwright-cli` |
|---|---|---|
| Balasan `click` | `{"dispatch":"responder","value":true}`: tidak ada URL, perubahan, atau error | URL, judul, jumlah error console, path file snapshot |
| Ref dari `snapshot`, dipakai setelah `find` atau `snapshot` lagi | `stale_ref`, padahal halaman tidak berubah | tetap berlaku |
| Tombol yang dibaca "Hapus Budi" berubah menjadi "Hapus Siti", lalu diklik lewat ref lama | **Siti terhapus, exit 0** | **sama** |
| Dua agent di dua folder, tanpa nama session | berbagi tab; `kill` dari satu agent mematikan yang lain | berbagi tab (`kill` tidak diuji) |
| 8 `open` bersamaan pada session baru | gagal di **13 dan 8 dari 24** putaran | tidak diuji |
| `--json` saat gagal | stdout kosong, pesan hanya berupa teks di stderr | JSON |
| Sandbox yang memblokir jaringan | `no_session; run bkit open first`: **saran yang salah** | tidak diuji |
| Pesan console berisi baris baru | halaman bisa memalsukan baris `[error] …` | sama |
| `eval` yang menghasilkan 900 KB | dicetak semua | dicetak semua |
| Engine mati | satu kali `engine_unavailable`, lalu `no_session` tanpa menyebut halaman yang hilang | tidak diuji |

Yang **sudah baik** dan harus dijaga: daemon tetap hidup setelah seluruh proses shell agent dimatikan; `open` tidak menggantung bila di-pipe; sandbox yang hanya mengizinkan tulis di satu folder tetap bekerja; isi password tidak muncul di `snapshot`, `--json`, maupun file state.

Fakta Dormer yang dipakai:

- `nodeKey` sama di dua pembacaan, dan tetap sama setelah elemen lain disisipkan. Elemen yang diganti → `stale_target`.
- Membaca satu elemen lewat `within:"scene-node=…"`: median 1,7 ms.
- `scene_query` dengan `sinceSceneId` hanya mengembalikan yang berubah: 237 byte bila tidak ada perubahan, dibanding 8.046 byte untuk halaman yang sama secara ringkas.
- Tepat setelah klik, perubahan **belum** terlihat (halaman bereaksi 150 ms kemudian). Menunggu sampai tenang butuh 0,2–0,4 s; halaman yang terus berubah berhenti di batas 2 s.

## Keputusan

### A. Aksi menjawab "apa yang terjadi"

1. **Setelah aksi atau navigasi, `bkit` menunggu halaman tenang lalu mencetak perubahannya:**

   ```
   clicked e3 button "Masuk"
   url: http://127.0.0.1:8000/login (unchanged)
   ~ alert "Email wajib diisi"
   console: 1 new error
   ```

   Tenang = tidak berubah selama 150 ms. Perubahan pertama ditunggu paling lama 500 ms, totalnya 2 s. Perubahan posisi saja tidak dicetak.
2. **Pembandingnya adalah yang terakhir dilihat agent.** Perubahan yang datang terlambat muncul di command berikutnya, tidak hilang. Kalimatnya `no change within 500 ms`, bukan "tidak terjadi apa-apa".
3. **Pindah halaman** mencetak snapshot baru, paling banyak 40 baris, dengan tanda potong ADR-0018.
4. **Laporan ini tidak pernah mengubah hasil aksi.** Bila gagal dibuat, cetak `changes: unknown` dan exit tetap 0.
5. **`--json`** menambahkan laporan yang sama sebagai field `report` di samping isi balasan engine. **`--no-report`** untuk skrip. `bkit run` dan `bkit test` memakainya otomatis, kecuali pada baris terakhir atau yang gagal.

### B. Ref stabil, tetapi diperiksa

6. **Elemen yang sama mempertahankan nomornya** selama halamannya sama. `snapshot` dan `find` tidak lagi membuat ref lama basi. Nomor tetap tidak pernah dipakai ulang, dan pindah halaman membuat semuanya basi.
7. **Sebelum aksi lewat ref, daemon membandingkan role dan nama** elemen dengan yang terakhir dicetak ke agent. Berbeda → aksi tidak dikirim, `stale_ref`, exit 6:

   ```
   e5 was button "Hapus Budi", now button "Hapus Siti"; nothing was clicked
   ```

   Nama baru itu dianggap sudah dilihat, jadi agent bisa mengulang command yang sama bila memang itu maksudnya. Ini mencegah salah sasaran, bukan memilihkan elemen, jadi ADR-0002 tetap utuh.

### C. Kegagalan bisa ditindaklanjuti

8. **`--json` saat gagal mencetak JSON di stdout:** `{"ok":false,"code":…,"message":…,"effect":"none"|"unknown","next":…}`. `effect:"none"` = aman diulang. `unknown` = periksa halaman dulu. Exit code tidak berubah.
9. **`no_session` hanya bila daemon memang tidak ada.** Izin ditolak → `connect_failed`, dengan pesan bahwa sandbox memblokir Unix socket. State root yang tidak bisa ditulis → pesannya menyebut path dan `BKIT_STATE`.
10. **Engine mati:** `no_session` berikutnya menyebut waktu, sebab, dan URL terakhir tanpa query. Tidak dihidupkan ulang otomatis, karena isi halaman dan login sudah hilang.
11. **Command tak dikenal diberi saran**, termasuk nama milik `playwright-cli` (`tab-list` → `tabs`, `mousewheel` → `scroll`). Hanya saran, bukan alias (ADR-0017). `bkit help COMMAND` mencetak bantuan satu command.
12. **`close` menyebut sisa tab dan bahwa session masih hidup**, karena di `playwright-cli` nama yang sama menutup browser.

### D. Banyak agent sekaligus

13. **Nama session default berasal dari folder project:** `-s`, lalu `BKIT_SESSION`, lalu `<nama folder>-<hash>` dari folder terdekat yang berisi `.git`, atau folder kerja. Dua worktree otomatis terpisah.
14. **`open` menyebut session yang dipakai**, dan apakah ia baru atau sudah berjalan, misalnya `session: bkit-1a2b3c4d (joined, 2 tabs)`. Agent di folder yang sama memakai `-s` masing-masing.
15. **Antrean socket daemon naik dari 8 ke 64.** Terverifikasi di salinan: 24 putaran yang sama, 0 kegagalan. `open` yang gagal tidak meninggalkan tab.

### E. Isi halaman adalah data, bukan perintah

16. **Teks dari halaman selalu berada di dalam tanda kutip dengan baris baru di-escape**, di semua command. Kata milik `bkit` dan engine (nama tab, level console, jenis request) tidak dikutip. `read` memberi awalan `| ` pada tiap baris. Halaman tidak bisa meniru baris milik `bkit`.
17. **`--lock-origin` adalah pagar yang dianjurkan** saat session berisi login. Terverifikasi: link, JavaScript, dan `goto` ke origin lain tidak berpindah.
18. **`fill REF --env NAMA`** dan `type --env NAMA` mengambil nilai dari environment, sehingga password tidak masuk argumen maupun catatan percakapan agent.
19. **`read` pada input mencetak nilainya**, kecuali field password. `snapshot` hanya bisa menandai `[filled]`, karena engine tidak memberi nilainya.

### F. Ukuran dan panduan

20. **Output teks dibatasi 16 KB per command.** Sisanya ditulis ke folder session (0700, dihapus saat session berakhir) dan path-nya dicetak. `--json` dan `--raw` tidak pernah dipotong.
21. **Skill `skills/bkit/SKILL.md`, paling besar 8 KB** (milik `playwright-cli` 17,7 KB). Isinya alur utama, arti exit code, pembagian peran ADR-0010, dan aturan poin 14 dan 16. Ditulis di langkah 3 ADR-0010, bukan setelah P0 penuh, karena uji coba di aplikasi nyata membutuhkannya. Tiap contoh command diuji terhadap parser.

## Cara membuktikan

1. **`tests/agent.py`:** tiap baris tabel Konteks menjadi satu skenario, termasuk yang "sudah baik". Dua yang wajib: tombol berubah nama tidak terklik, dan 8 `open` bersamaan selama 24 putaran tanpa gagal.
2. **Uji agent sungguhan:** 6 tugas (login, isi form, cari data di tabel panjang, menangani error, dua agent bersamaan, halaman yang menyisipkan perintah palsu), 3 kali per tool. Yang dicatat: tugas selesai, jumlah command, ukuran output, dan klaim sukses yang salah.
3. **`bkit` baru menjadi default (ADR-0010 poin 3)** bila P0 penuh, `tests/agent.py` lulus, dan pada uji agent `bkit` menyelesaikan tugas minimal sebanyak `playwright-cli` tanpa satu pun klaim sukses yang salah.

Uji agent memakai kuota model, jadi dijalankan manual atas permintaan.

## Alternatif yang ditolak

- **Server MCP.** Definisi tool ikut masuk ke konteks agent; CLI bekerja di semua agent yang punya shell. Dormer sudah menyediakan MCP bagi yang membutuhkannya.
- **`bkit do "klik tombol simpan"`.** Memindahkan tebakan ke tempat yang tidak terlihat agent.
- **Nama session dari environment agent.** Nama variabelnya berbeda di tiap agent dan bukan kontrak.
- **Menolak semua ref lama (keadaan sekarang).** Memaksa `snapshot` berulang, tetapi tetap tidak mencegah kasus "Hapus Siti".

## Konsekuensi

- **Aksi terasa lebih lambat:** 0,2–0,5 s, bukan 6 ms, dan sampai 2 s di halaman yang terus bergerak. Sebagai gantinya agent tidak perlu satu giliran lagi untuk `snapshot`. `--no-report` mengembalikan kecepatan lama.
- Tombol yang namanya terus berubah, misalnya "Kirim (3)", bisa ditolak sekali. Untuk itu pakai CSS selector, yang tidak diperiksa.
- Ada jeda beberapa milidetik antara pemeriksaan nama dan klik. Risikonya mengecil, tidak hilang.
- Poin 16–17 membuat isi halaman jujur asalnya. Keduanya tidak membuat agent kebal dari perintah yang disisipkan halaman.
- Poin 18 menjaga password dari catatan, bukan dari agent: `eval` tetap bisa membacanya.
- Sandbox yang memblokir jaringan tidak didukung, dan tidak ada jalur TCP sebagai cadangan (ADR-0003).
- Tidak ada yang butuh perubahan engine.
- **Asumsi, belum diuji:** Blood bisa membedakan "izin ditolak" dari "tidak ada daemon"; laporan perubahan pada halaman di atas 5000 baris (engine meminta pembacaan pembanding yang utuh; bila tidak, berlaku poin 4); dan bahwa laporan ini benar mengurangi jumlah giliran agent.

## Urutan kerja

| Bersama langkah ADR-0010 | Poin |
|---|---|
| 1 | 8–15 |
| 2 | 6, 7, 16, 19, 20 |
| 3 | 1–5, 18, 21, `tests/agent.py` |
| Setelah P0 penuh | uji agent sungguhan |

Poin 17 sudah berjalan hari ini; tinggal ditulis di skill.

## Amendemen 2026-12-30 — temuan saat implementasi

- **Aksi isian selalu mencetak keadaan targetnya.** Mengetik ke kolom yang sudah berisi hanya menghasilkan `no change within 500 ms`, karena `snapshot` tidak memuat nilai. Agent bisa mengira gagal lalu mengetik dua kali. `fill`, `type`, `select`, `check`, dan `uncheck` kini selalu mencetak baris elemennya, dan nilainya bila bisa dibaca; nilai password dan `--env` tidak pernah dicetak.
- **`changes: unknown` tetap menyebut URL** bila URL-nya bisa dibaca.
- **`--help` di samping argumen lain adalah `usage`, exit 2.** `fill '#i' '--help'` sebelumnya mencetak bantuan dan exit 0, seolah berhasil. `bkit click --help` tetap mencetak bantuan.

## Amendemen 2026-12-31 — efek yang sudah diverifikasi (poin A.1–2)

- `check`/`uncheck` yang tidak mengirim aksi karena keadaan sudah benar tidak menunggu settle.
- Efek `fill`, `select`, `check`, `uncheck` pada target dan ukuran viewport `resize` yang sudah diverifikasi dihitung sebagai perubahan pertama. Jendela tenang 150 ms langsung dimulai; perubahan halaman berikutnya memperpanjangnya, tetap dibatasi 2 s.
- Nilai tersamar, `--env`, nilai yang tidak terbaca, kegagalan engine, dan `fill --submit` tetap memakai jendela perubahan pertama 500 ms. Nilai rahasia tidak dibaca untuk verifikasi.
- Aksi lain dan navigasi tidak berubah. Baris `no change within N ms` menyebut jendela yang dipakai (0, 150, atau 500 ms). Perubahan terlambat tetap muncul pada command berikutnya.
- `tests/settle_speed.py` memeriksa reaksi 0/100/300 ms, keadaan target, check tanpa aksi, resize, field tersamar, dan submit, serta menyimpan median 15 pengukuran bersama beban mesin.


## Amendemen 2027-01-01 — keadaan akhir dan perubahan nilai terlambat

- Amendemen 2026-12-31 masih membaca target sebelum settle lalu mencetak hasil lama. Sekarang fill/select/check/uncheck membaca ulang sesudah settle; bila hasil berbeda dari permintaan, laporan menyebut perbedaannya secara jelas. Penolakan checkbox yang langsung berbalik juga memuat keadaan target.
- Snapshot semantik tidak memuat nilai kolom yang sudah terisi. Karena itu, daemon menyimpan satu pengamatan target biasa per tab hanya di memori. Target CSS memakai WeakRef identitas elemen tanpa nilai di halaman; ref dan checkbox memakai identitas node native yang diverifikasi ulang pada scene. Sebelum aksi, snapshot, find, read, wait, atau status berikutnya pada tab yang sama, daemon membandingkan sekali lalu melupakan pengamatan. Perubahan dicetak sebagai `late change:` dan field JSON `late_change`.
- WeakRef terikat pada dokumen dan elemen yang sama: navigasi, penggantian/penghapusan elemen, atau penutupan tab membuang pengamatan tanpa laporan palsu. Nilai tersamar, --env, ditahan, dan tidak terbaca tidak disimpan. Raw dan eval tidak berubah dan tidak menghabiskan pengamatan.
- Pembandingan tidak menunggu mutasi mendatang. Ini mempertahankan jendela 150 ms untuk aksi biasa, bukan mengembalikan tunggu 500 ms. Tambahan satu preview_evaluate pada command berikutnya diukur berpasangan 15 kali: median tambahan 3,40 ms pada PINNED dan 1,43 ms pada FORK, pada mesin bersama; hasil ini bukan jaminan perangkat lain.
- `tests/settle_speed.py` memakai `late_truth.py`: fill/select/check pada 0/50/140/160/400/900 ms, dilanjutkan snapshot/click/find, ditambah pengujian sekali lapor, JSON, raw/eval, navigasi dan penggantian elemen. Bukti Builder terpisah dari verifikasi independen.


### Amendemen 2027-01-01 — pengamatan akhir tanpa jejak halaman

- Desain akhir menggantikan WeakRef dan global `__bkit_late_*`: tidak ada state tambahan di halaman. Untuk CSS, daemon menyimpan selector serta identitas dokumen (`performance.timeOrigin` dan `location.origin`) yang dibaca dalam evaluasi yang sama dengan nilainya. Ref snapshot tetap memakai identitas node native.
- Perbandingan berikutnya membaca tepat satu kecocokan selector pada dokumen yang sama. Elemen pengganti dengan selector yang sama boleh menghasilkan laporan karena kalimat itu menyatakan nilai selector saat ini. Dokumen berbeda, nol/lebih dari satu kecocokan, atau kolom tersamar membuang pengamatan secara diam-diam.
- Kegagalan perintah halaman, termasuk baris `run` yang gagal, mempertahankan pengamatan. Hanya perintah halaman yang berhasil menghabiskannya; laporan tidak dicetak dua kali. Raw dan eval tidak menghabiskannya.
- Nilai pada teks dan JSON memakai escape JSON agar newline, kutip, dan karakter kontrol tetap satu baris serta dapat didekode persis. `--no-report snapshot` tetap menyampaikan `late change:` sekali karena itu pengamatan tertunda, bukan blok laporan aksi; JSON tetap memuat `late_change`.
- Regresi berada di `tests/late_truth.py` dan dijalankan oleh `settle_speed.py`: penggantian CSS, WeakRef dihapus/ditimpa, tidak ada global baru, selector ambigu/hilang/tersamar, nilai terstruktur, kegagalan, dan pilihan no-report.

### Amendemen 2027-01-01 — koreksi identitas dokumen

- Identitas CSS memakai `documentId` milik engine dari `scene_query`, menggunakan kembali scene laporan aksi bila tersedia; pembandingan berikutnya memeriksa ID sebelum membaca selector. `performance.timeOrigin` tidak dipakai karena WebKit dapat mengubahnya selama umur dokumen yang sama; `location.origin` juga bukan identitas dokumen. Jika halaman sibuk sehingga ID belum terbaca, pengamatan disimpan untuk perintah berikutnya.
