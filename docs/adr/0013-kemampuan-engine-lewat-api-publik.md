# ADR-0013 — Kemampuan engine yang kurang ditambah lewat API publik WebKit

- Status: accepted (disetujui Adam 2026-12-30), belum diimplementasikan
- Tanggal: 2026-12-30
- Mengoreksi: CONTEXT §7 (iframe lintas origin sebagai "batas" WKWebView)

## Konteks

Beberapa kebutuhan dicatat mustahil atau "batas permanen" tanpa pernah diuji. Prototipe Swift terhadap WKWebView (macOS 26.6, SDK 26.0, jendela tak terlihat) menunjukkan sebaliknya:

| Kebutuhan | API publik | Bukti |
|---|---|---|
| Dark/light mode | `NSView.appearance` | `prefers-color-scheme`: light → dark |
| Media `print` | `WKWebView.mediaType` | `matchMedia('print')` = true |
| Iframe lintas origin | `callAsyncJavaScript(in: WKFrameInfo)` | klik di frame `localhost` dari halaman `127.0.0.1` berhasil |
| Terima/tolak dialog | completion handler `WKUIDelegate` boleh ditahan | `confirm` ditahan 0,4 s, dijawab, halaman menerima `true` |
| Keyboard penuh | `NSEvent.keyEvent` ke jendela | halaman menerima `keydown` `a`, `Backspace` |
| Tulis cookie `HttpOnly` | `WKHTTPCookieStore.setCookie` | server mengenali pengguna |
| PDF | `WKWebView.pdf()` | 8284 byte |
| Teks di luar keyboard | `NSTextInputClient.insertText` | nilai `予約📅`; event `beforeinput`, `input` |
| Detail request | hook `fetch` sebelum skrip halaman | `POST /api 200`, body kirim `hello-body`, header dan body respons terbaca |
| Drag & drop | event DOM dengan satu `DataTransfer` | halaman menerima data di `drop` |
| Screenshot elemen | `WKSnapshotConfiguration.rect` | gambar 80×40 |
| Satu halaman penuh | tinggikan view, potret, kembalikan | 800×3056 |

Semuanya tersedia di macOS 14, batas minimum engine.

Keadaan engine sekarang (`24a24bd`): dialog langsung dijawab `false`, `press_key` hanya 8 tombol, `type` mengubah nilai lalu mengirim `input` + `change` **tanpa `keydown`**, `preview_set_cookies` menolak nama selain `dormer_test_`, dan `preview_trace` melaporkan request `fetch` dengan status 0 tanpa method.

## Keputusan

1. **Hanya API publik.** Kemampuan yang butuh API privat WebKit tidak dikerjakan, supaya update macOS tidak mematahkan engine diam-diam.
2. **Semua di engine, bukan di `bkit`** (D3 tetap). `bkit` hanya menambah command.
3. **Urutan, menurut skenario P0 yang dibuka:**

   | # | Kemampuan | Command `bkit` |
   |---|---|---|
   | 1 | Keyboard penuh; `type` menekan tombol satu per satu | `type`, `press` |
   | 2 | Dialog ditahan sampai dijawab, bila diminta | `dialog-accept [TEKS]`, `dialog-dismiss` |
   | 3 | *Tidak perlu lagi:* status `checked` sudah ada di `scene_query` (ADR-0018) | `check`, `uncheck` |
   | 4 | Method, status, header, body untuk `fetch`/XHR | `requests`, `request N` |
   | 5 | Tulis cookie apa pun | `state-load` (ADR-0014) |
   | 6 | Snapshot dan aksi di frame lintas origin | ref biasa |
   | 7 | Potong gambar ke elemen; gambar satu halaman penuh | `screenshot REF`, `--full-page` |
   | 8 | Emulasi tampilan dan media, PDF, drag & drop | `set-color-scheme`, `set-media`, `pdf`, `drag` |
   | 9 | Tolak aksi (`rejected`) bila kotak elemen berubah di dua frame berurutan | semua aksi |

4. **`fill` tetap mengisi nilai langsung** (cepat dan deterministik). Hanya `type` yang berubah menjadi penekanan tombol. Teks yang tidak ada di keyboard, misalnya emoji atau aksara Jepang, disisipkan lewat `insertText`: halaman menerima `beforeinput` dan `input`, tanpa `keydown` dan tanpa event komposisi IME.
5. **Dialog default tetap dijawab otomatis.** Menahan hanya setelah `open --hold-dialogs`; halaman yang tertahan tanpa disadari lebih buruk daripada jawaban `false`. Selama dialog tertahan, command lain pada tab itu gagal cepat dengan pesan yang menyebut dialognya.
6. **Jalur kontribusi mengikuti ADR-0008 poin 6** (PR ke hulu dulu, fork bila macet > 2 minggu dan memblokir). Penulisan cookie bebas adalah kebijakan yang sengaja dibatasi hulu, jadi ditanyakan lewat issue sebelum kode ditulis.

## Konsekuensi

- Butir 1, 2, 4–6 dan `screenshot REF` di butir 7 adalah P0. Inilah bagian terbesar pekerjaan menuju pengganti `playwright-cli`.
- **Popup** tidak perlu engine baru: `popups:true` membuka tab dan mengirim event `popup.opened`. Daemon tinggal membacanya dan mendaftarkan tab.
- Prototipe membuktikan API-nya bisa, **bukan** bahwa integrasinya di Dormer sudah benar. Tiap butir tetap butuh test di hulu dan skenario paritasnya sendiri.
- **Drag & drop memakai event DOM**, bukan event asli (`isTrusted` = false). Drag asli memulai sesi drag milik sistem dan bisa mengganggu orang yang memakai Mac.
- **Screenshot satu halaman penuh mengubah tinggi viewport sesaat** (`innerHeight` ikut berubah), jadi elemen setinggi layar (`100vh`) akan melar. Dicatat di `--help`.
- **Tidak dikerjakan:** `prefers-reduced-motion`, `prefers-contrast`, dan `forced-colors`. Header publik WebKit tidak menyediakannya (0 kecocokan), jadi terhalang poin 1. Command-nya tidak dibuat. Untuk ini pakai `playwright-cli`.
- Detail request hanya mencakup `fetch`/XHR. Hook dibuktikan untuk `fetch`; XHR wajib punya test sendiri.
- Mocking jaringan diputuskan terpisah di ADR-0016.

## Amendemen 2026-12-30 — temuan saat implementasi

- **`beforeunload` tidak bisa ditahan.** WebKit hanya menanyakannya lewat delegate privat, jadi terhalang poin 1. Diuji oleh verifikator: halaman berpindah tanpa dialog. Hanya `alert`, `confirm`, dan `prompt` yang bisa ditahan.
- **`fill` menjadi aksi tersendiri di engine.** `type` kini menekan tombol, jadi pengisian langsung memakai `action:"fill"`. `bkit` harus berganti bersamaan dengan engine.
- **`preview_evaluate` mendapat `locator`** supaya `read REF` bisa membaca elemen (ADR-0018).
- **Butir 6, iframe lintas origin:** tiap frame mendaftar lewat pesan dari ruang skrip privat, dan induknya dicocokkan lewat token sekali pakai. Token hanya penunjuk jalur, bukan rahasia; pendaftaran yang ganda atau tidak cocok ditolak.

## Amendemen 2026-12-30 — mengetik ke sasaran yang benar

Verifikator membuktikan: `type '#i' abcdef` mengisi kolom pertama dengan `a` dan kolom kedua dengan `bcdef` bila halaman memindahkan fokus, lalu melapor sukses.

- **`type REF TEKS` hanya mengetik ke sasarannya.** Engine memeriksa fokus sebelum tiap tombol. Bila fokus pindah, pengetikan berhenti dengan kode `focus_moved`, `effect:"unknown"`, dan pesan yang menyebut berapa huruf yang sudah masuk.
- **`type TEKS` tanpa sasaran mengikuti fokus.** Itu cara mengisi kode OTP yang berpindah kolom sendiri. Pesan `focus_moved` menyarankannya.
- Bila elemen sasaran diganti saat mengetik, berlaku hal yang sama.
- **`Command+a`, `Command+z`, dan `Shift+Command+z` menjalankan aksi editnya**, kecuali halaman mencegahnya. **`Command+c`, `x`, dan `v` ditolak** dengan pesan jelas: ketiganya memakai clipboard milik orang yang sedang memakai Mac.

## Amendemen 2027-01-01 — navigasi committed yang masih loading

Pemulihan timeout hanya di CLI tidak cukup: engine lama menghentikan loading dan dapat menutup tab baru. Engine perlu opt-in `allowLoading` pada `preview_open`, `preview_navigate`, `preview_reload`, `preview_back`, dan `preview_forward`. Saat deadline navigasi habis, engine memeriksa navigasi committed yang sama dan body berisi melalui API publik WebKit, dengan probe tambahan paling lama 250 ms; hasil positif berupa status biasa `loading:true` tanpa menghentikan resource. Pembatalan tetap error dan tidak boleh berubah menjadi sukses.

CLI mendeteksi properti dari skema tool, tidak dari versi, dan hanya menampilkan status engine. Deadline navigasi berakhir sebelum client (cadangan 750 ms termasuk probe); `wait` dan aksi tidak diubah. Default 15 detik dan opsi `--timeout` yang ada dipertahankan. PINNED/FORK tanpa properti tetap memakai kegagalan ketat dengan langkah berikutnya yang jelas. Pengujian kandidat membuktikan matriks enam command × empat resource dan penyelesaian resource setelah dilepas, tetapi input native pada script/stylesheet yang menahan parser masih gagal menunggu committed frame. Karena itu kemampuan mempertahankan dokumen tidak membuktikan kesiapan semua jalur input; penerimaan penuh masih terhalang temuan tersebut.

### Amendemen 2027-01-01 — keadaan akhir halaman yang masih loading

Catatan "belum memenuhi penerimaan" di atas sudah diselesaikan pada fork `d4def1d`. Klik dan isian bekerja di halaman yang sudah digambar walau masih loading. Di halaman yang belum digambar WebKit, aksi ditolak dengan penjelasan, karena belum ada yang terlihat. `back`/`forward` ke halaman yang pemuatannya terputus berhasil dengan `loading:false`. Engine publik `24a24bd` tetap gagal pada deadline.
