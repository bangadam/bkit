# ADR-0004 — Snapshot, penomoran ref, dan staleness

- Status: accepted; poin 5 diubah oleh ADR-0012, poin 6–8 oleh ADR-0018, poin 2 oleh ADR-0021
- Tanggal: 2026-12-25
- Menutup: pertanyaan terbuka §10.4 (format snapshot)
- Istilah baku: **generasi snapshot** (dulu disebut *snapshot epoch* di glossary)

## Konteks (terverifikasi di `bnk` v2.0.0 / `c2836ea`)

Dua `preview_snapshot` berurutan pada tab yang sama mengembalikan ref yang **berbeda**:

```
snapshot #1 → e4267684405-0, e4267684405-1, e4267684405-2, e4267684405-3
snapshot #2 → e3164000830-0, e3164000830-1, e3164000830-2, e3164000830-3
```

`web/page.blood` membuat `ref = 'e' + epoch + '-' + refs.size`, dengan `epoch` acak per panggilan, dan `globalThis.refs` dibangun ulang tiap snapshot. Urutan elemen stabil (link, textbox, button, combobox), **nomornya tidak bermakna lintas snapshot**.

`preview_snapshot` mengembalikan: `interactiveElements[]`, `accessibilityTree[]`, `dom`, `visibleText`, `consoleEntries`, `networkEntries`, `url`, `title`, `viewport`, `loading`, `visible`, `offscreen`, `handoff`, `tabId`.

Aksi pada ref basi: `preview_act` → `{"error":"Error: Missing, stale or disabled target","code":"javascript"}`.

Aksi pada **CSS selector** punya tunggu sendiri di engine: loop `timeoutMs-150` ms, interval 30 ms (`web/page.blood`). Aksi pada `aria-ref=` **tidak** punya loop itu — sekali resolve, langsung gagal.

## Keputusan

1. **CLI memberi nomor sendiri**, dan nomornya **monotonik per tab**: snapshot pertama memberi `e1..eN`, snapshot kedua melanjutkan `e(N+1)..`, dst. Nomor tidak pernah dipakai ulang dalam satu tab, jadi sebuah ref basi tidak mungkin menunjuk elemen lain — ia menunjuk tidak ada apa-apa. Pemetaan `eN → ref engine` + generasi pembuatnya disimpan di daemon per tab.

   Alasan memilih monotonik alih-alih mengulang dari `e1` tiap snapshot: mengulang nomor berarti `e1` lama dan `e1` baru sama-sama valid secara sintaks, dan kesalahan manusia (memakai output snapshot lama) jadi tidak terlihat. Monotonik membuat kesalahan itu terlihat sebagai nomor yang tidak ada. Konsekuensi yang diterima: nomor tumbuh seiring jumlah snapshot, dan setelah ~10⁹ elemen (`looks_like_ref` menerima 1–9 digit) label berhenti dikenali sebagai ref.
2. **Satu generasi per snapshot.** Setiap `snapshot` menaikkan nomor generasi; semua `eN` generasi lama langsung basi. Ref basi **ditolak tanpa memanggil engine**, exit code `6`, kode `stale_ref`.
3. **Tidak ada penerjemahan ulang.** `e1` generasi lama tidak pernah dipetakan ke elemen "paling mirip". Salah elemen lebih berbahaya daripada gagal.
4. **Engine yang menentukan basi-tapi-satu-generasi.** Kalau `e1` generasi terbaru ternyata node-nya sudah lepas, engine yang menolak (`javascript` / "Missing, stale or disabled target"). CLI **tidak** membaca pesan itu untuk menerka; pesan diteruskan apa adanya. Hanya staleness nomor milik CLI yang dipetakan ke `stale_ref`.
5. **CSS selector lewat tanpa dipetakan** dan tanpa validasi. Itu locator engine, bukan milik CLI (D3). *(Semula juga menyebut koordinat; keliru, lihat Amendemen 2026-12-30.)*
6. **Format default `snapshot`** — satu baris per elemen, hanya elemen interaktif:

   ```
   e1 link "About"
   e2 textbox "Search"
   e3 button "Go" [disabled]
   e4 combobox "Pick"
   ```

   `role` dari engine, `name` di-quote, dipotong 100 karakter (unicode-safe), `[disabled]` hanya kalau `disabled:true`. Tanpa box/koordinat di default; itu urusan `--json`.
7. **`--json`** mengeluarkan payload engine utuh (tanpa transformasi), **`--raw`** sama tetapi hanya objek `interactiveElements` sebagai array JSON, bukan teks.
8. **`find`** melakukan snapshot baru lalu memfilter hasilnya (substring pada `role`/`name`, atau regex dengan `--regex`). `find` **tidak** menyentuh DOM sendiri.
9. **`marks` bukan array.** Kontrak `contract/tool.blood:12` mengklasifikasikan `marks` sebagai `boolean`; `marks:[...]` ditolak `invalid_arguments`. Verifikasi: `marks:true` menambahkan `screenshot:{mimeType,data,width,height}` ke hasil snapshot; `includeImage:true` melakukan hal yang sama. `output:"PATH"` / `save:true` menghasilkan `screenshotPath` dan menulis PNG ke disk.
10. **Screenshot di v1 lewat `preview_capture`**, bukan lewat `preview_snapshot`. `preview_capture` mengembalikan `{text, screenshot:{mimeType,data}}` inline bila tanpa `output`, dan `{text, screenshotPath, width, height}` bila dengan `output`. Snapshot hanya memotret bila `includeImage:true`/`marks:true`/`output` diminta; CLI tidak meminta itu agar payload tetap kecil.
11. **`preview_evaluate` hanya mengembalikan nilai JSON-serializable.** Mengembalikan node DOM → `{"error":"JavaScript execution returned a result of an unsupported type","code":"javascript"}`. Statement (bukan expression) juga gagal: `throw ...` → `SyntaxError`. CLI wajib membungkus ekspresi pengguna dalam IIFE bila bentuk statement terdeteksi? **Tidak** — CLI meneruskan ekspresi apa adanya; aturan menulis ekspresi ada di dokumentasi, bukan di kode CLI (D3).

### Fakta tambahan yang sudah diverifikasi (dipakai ADR-0005)

| Tool | Balasan sukses |
|---|---|
| `preview_snapshot` | `interactiveElements[]`, `accessibilityTree[]`, `dom`, `visibleText`, `text`, `consoleEntries[]`, `networkEntries[]`, `url`, `title`, `viewport`, `loading`, `visible`, `offscreen`, `handoff`, `tabId` (+ `screenshot`/`screenshotPath`/`text` bila gambar diminta). Tanpa gambar, **tidak ada** field `text` (terverifikasi: `text` = caption, hanya ada saat Capture dipanggil) |
| `preview_capture` | `{text, screenshot:{mimeType,data,width,height}}` tanpa `output`; `{text, screenshotPath, width, height}` dengan `output` |
| `preview_trace` | `{consoleEntries[], networkEntries[]}` — `clear:true` menguras; setelahnya kosong |
| `preview_cookies` | `{cookies[]}` |
| `preview_events` | `{events[]}` — termasuk event `navigation` yang sudah terjadi |
| `preview_act` native | `{dispatch:"responder", value:true}` untuk input asli OS |

Catatan `console.error("e1")` dari `preview_evaluate` tercatat sebagai `{"level":"error","text":"Script error."}` — pesan hilang, hanya level yang dapat dipercaya. Console dari `<script>` halaman tercatat lengkap (`log`/`warn`/`error` + teks).

## Konsekuensi

- Satu snapshot = satu generasi = satu tabel ref. Command `snapshot` wajib dijalankan sebelum aksi ref apa pun; `click e1` tanpa snapshot sebelumnya → `stale_ref`, bukan tebakan.
- Karena engine tidak punya actionability untuk ref, aksi ref pada halaman dinamis tetap bisa gagal. Itu gap engine (fase 4), **bukan** alasan menambah tunggu di CLI (ADR-0002).
- Snapshot berisi `dom` dan `visibleText` yang besar; CLI hanya mencetak `interactiveElements` agar output agent tetap kecil. `--json` adalah jalan keluar bila butuh semuanya.
- Penomoran monotonik berarti nomor pada snapshot berurutan **tidak** bisa dibandingkan antar-snapshot; yang bisa dibandingkan adalah urutan elemen (baris ke-n), bukan labelnya.
- Umur sesi daemon membatasi pertumbuhan nomor; `kill`/idle 30 menit mengulang dari `e1` untuk tab baru.

## Amendemen 2026-12-30 — koordinat tidak pernah berfungsi

Poin 5 semula menyatakan koordinat lewat begitu saja. Terverifikasi salah: engine memperlakukan `locator:"40,25"` sebagai CSS dan membalas `SyntaxError: '40,25' is not a valid selector`. Koordinat harus dikirim sebagai `x` dan `y`, yang belum dilakukan `bkit`. Perbaikannya diputuskan di ADR-0012 poin 6.

## Amendemen 2026-12-30 — cakupan `snapshot` dan `find`

`preview_snapshot` berhenti di 300 elemen tanpa memberi tahu, dan `snapshot`/`find` tidak pernah menampilkan teks biasa. Poin 6, 7, dan 8 diubah oleh ADR-0018. Penomoran dan generasi (poin 1–3) tetap.

## Amendemen 2026-12-30 — ref stabil

Poin 2 diubah oleh ADR-0021: elemen yang sama mempertahankan nomornya, dan role serta namanya diperiksa sebelum aksi.
