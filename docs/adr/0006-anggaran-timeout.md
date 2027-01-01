# ADR-0006 — Anggaran timeout & siapa yang memegang deadline

- Status: accepted
- Tanggal: 2026-12-25

## Konteks

Ada **empat** timer yang bisa saling memotong:

| Timer | Pemilik | Default | Efek kalau menang |
|---|---|---|---|
| poll socket daemon | daemon | 30 menit idle | daemon mati |
| deadline CLI | client | 15 s (`--timeout`) | client menutup socket, command gagal `timeout` |
| `timeoutMs` engine | engine | 15 s (`preview_act`/`navigate`/`eval`/`wait_for`/`back`/`forward`/`reload`) | engine menjawab `{"code":"timeout"}` |
| batas server `preview_wait_for` | engine | 100–60000 ms (validasi kontrak) | argumen ditolak `invalid_arguments` |

Masalah nyata yang sudah terukur: `preview_wait_for` dengan `timeoutMs` 300 ms **tetap** membalas setelah ~1,2 s bila kondisi tidak terpenuhi (`Operation timed out`). Artinya engine tidak menjamin tepat waktu; deadline engine hanya perkiraan.

Kalau engine yang memegang deadline, client bisa menunggu lebih lama dari `--timeout` (yang terjadi di smoke test: `wait text` mati di 10 s oleh client, bukan oleh engine).

## Keputusan

1. **Client memegang deadline.** Satu-satunya timer yang mengikat adalah deadline proses CLI. Default 15 s, `--timeout MS` menimpanya, `0` = tanpa batas.
2. **Sisa budget diteruskan ke engine.** Nilai `timeoutMs` yang dikirim ke engine = `min(sisa_deadline, 60_000)` (batas atas kontrak engine), dan **selalu** dikirim eksplisit, tidak pernah dibiarkan default. `wait` meneruskan sisa deadline apa adanya tanpa dikurangi.
3. **Batas bawah budget.** Kalau sisa deadline < 200 ms, command gagal lokal dengan `timeout` tanpa memanggil engine. Alasan: engine punya overhead ~150 ms sendiri untuk menyiapkan aksi; memanggil dengan 20 ms hanya menghasilkan balasan `timeout` yang menyesatkan.
4. **Engine timeout ≠ CLI timeout.** Bila engine membalas `code:"timeout"` sebelum deadline client, itu **error engine** (exit 4), bukan `timeout` milik CLI (exit 5). Dua-duanya menyebut "timeout" tapi asalnya berbeda dan bisa dibedakan dari exit code.
5. **Tidak ada timeout tersembunyi.** Daemon tidak menambah batas waktu pada panggilan engine di luar yang diminta client. Idle-shutdown (30 menit) hanya berlaku saat **tidak** ada client yang sedang dilayani.
6. **Satu angka, satu tempat.** Deadline dihitung sekali di proses CLI saat start; daemon menerima sisa budget lewat field `timeout` di request, tidak menghitung ulang dari jam dindingnya sendiri (menghindari selisih jam antar proses).

## Konsekuensi

- `bkit wait text "foo"` dengan `--timeout 30000` benar-benar boleh menunggu 30 s, dan engine mendapat `timeoutMs` sampai 30 000 (masih ≤ 60 000).
- `bkit click e1` dengan `--timeout 100` gagal lokal tanpa menyentuh engine; tidak ada klik setengah jalan.
- Karena engine tidak presisi, command bisa melewati deadline sedikit (satu round trip extra). CLI tetap menutup socket saat deadline lewat, jadi latensi terburuk = deadline + waktu baca satu baris.
- `--timeout 0` adalah mode debug/manual: command bisa menggantung selama engine menggantung. Bukan default.

## Amendemen 2027-01-01 — satu deadline untuk hasil navigasi

Halaman realistis tanpa judul mengungkap bahwa pembacaan status setelah navigasi memulai budget penuh lagi. Kini navigasi, status, dan laporan memakai deadline absolut yang sama, dengan cadangan 400 ms untuk pengiriman balasan. Timer navigasi engine tetap dikurangi 750 ms untuk probe body dan pekerjaan sesudahnya. Status `loading:true` tidak menunggu judul; status berikutnya memakai sisa waktu, bukan timeout awal. Laporan yang kehabisan waktu menghasilkan `changes: unknown` tanpa mengubah sukses navigasi menjadi timeout client.

Input click/fill/hover/type pada status loading diperiksa dengan observasi animation frame terbatas (timer 100 ms, total budget pemeriksaan paling lama 350 ms). Bila frame tidak muncul, CLI menolak sebelum dispatch dan menjelaskan bahwa halaman belum digambar; tunggu atau gunakan eval/read. Status loading saja tidak melarang input pada halaman yang sudah digambar.

Sesudah open gagal tanpa tab, nama target kosong ditolak saat admission. Lane yang telah dipensiunkan juga memakai nama kosong dan dapat masih berfase Opening; lane tersebut tidak boleh menerima input baru. Pengujian harus memastikan `no_tab` segera, bukan menunggu deadline. Pembatalan back/forward oleh engine (`NSURLErrorDomain -999`) tetap error dan tidak boleh diubah menjadi sukses atau diulang diam-diam.
