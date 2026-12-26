# Aturan Produksi Konten Media Sosial — BLK Kabupaten Magelang (`@blkmagelang`)

Saat pengguna meminta pembuatan, penyuntingan, atau perencanaan konten Instagram Reels / TikTok untuk **BLK Kabupaten Magelang**, selalu patuhi standar berikut:

1. **Identitas & Gaya Bahasa (Ala Humas Pemda DIY):**
   - Sapa audiens dengan **"Sobat Kompeten"**.
   - Cantumkan identitas **BLK Kabupaten Magelang** dan akun resmi **IG/TikTok `@blkmagelang`** pada template caption (dan kontak opsional `@blkmagelang • WA 08987143888` bila `showFooterContact: true`).
   - Gunakan bahasa pembawa acara yang hangat, akrab, informatif, dan lugas (bukan bahasa rilis pers birokratis yang kaku).
   - Buka setiap video dengan *0:00 direct-address hook* dan tutup dengan CTA eksplisit (*"Share video ini dan tag teman seperjuanganmu!"*).

2. **Design System 9:16 (`Electric Cobalt` & `Cloud Mist`) + Safe Zone Ketat IG Reels:**
   - Ikuti spesifikasi lengkap di `skills/blk-reels-producer/references/design-system.md`.
   - **Anti-Latar Polos:** Gunakan **3-zone radial gradient** (`spotlight` → `midtone` → `vignette`) + *subtle noise/grain* (`0.03–0.05`). Seling-seling tema **Gelap (`Electric Cobalt`: `#3B82F6`/`#1D4ED8`/`#1E3A8A`) ↔ Terang (`Cloud Mist`: `#F8FAFC`/`#EEF2F6`/`#DCE4EE`)** tiap 3–5 detik untuk *pattern interrupt*, dengan aksen terkunci `#FACC15` (kuning) dan `#FF6B35` (coral orange). Tema opsional (`Petrol Klasik`, `Krem Klasik`) hanya dipakai bila diminta eksplisit.
   - **Tipografi & Headline Budget:** Display `Plus Jakarta Sans` (`800`/`700`, `-0.03em`, line-height `1.05`) dan Label/Eyebrow `Space Grotesk` (`700`, uppercase, `+0.08em`). Batasi headline **maksimal 2 baris (2–4 kata inti)** per scene; turunkan detail ke eyebrow/pill badge.
   - **Safe Zone Ketat IG Reels (`1080×1920`, `v1.11.0`):**
     - **Top Margin (`0–211px` / 11% atas):** WAJIB **kosong bersih**. **Judul statis (atas)** ditempatkan tepat di **`top: 11%` (`211px`), `left: 6%` (`65px`)** dengan ukuran ringkas (~15% lebih kecil: pill `24px`, headline `46px` maks 2 baris).
     - **Bottom Margin (`1632–1920px` / 15% bawah):** WAJIB **kosong bersih** dari teks/badge/footer default. **Subtitle dinamis (bawah)** ditempatkan di **`bottom: 15%` (`<=1632px`), rata tengah (`cx=540px`), `max-width: 78%` (`842px`)**, **maksimal 2 baris**, padding kotak tipis (`18×7px`), tanpa koma/titik ujung kalimat.
     - **Right UI Margin (`x > 961px`, khusus `y > 960px`):** hindari ujung teks/tombol agar tidak tertimpa ikon Like/Comment/Share/Save.
     - Wajib hormati toggle `showSafeZoneGuides` (default `true` saat preview, **wajib `false`** saat render final) dan `showFooterContact` (default `false`).
   - **Mode Dokumentasi Kegiatan (`v1.11.0`):**
     - **DILARANG** memasang *overlay* / *scrim* biru atau putih transparan yang menutup layar video asli (`edge_scrim: false` by default). Biarkan video asli tampil bersih dan tajam.
     - **Kolase 2–3 Foto Landscape Layar Penuh:** untuk foto/video landscape (`16:9`), utamakan `"fit": "collage"` (`extra_clip_ids`) berisi **2–3 foto ditumpuk penuh** (`1080×633` untuk 3 foto, `1080×955` untuk 2 foto) dibanding satu foto kecil ber-bar blur kosong, dengan *head-safe crop* (`v_bias=0.30`).
     - **Filter Sinematik Seragam Anti-Blontang Multi-Kamera:** normalisasi rentang warna ke **BT.709 TV range** (`scale=in_range=auto:out_range=tv:out_color_matrix=bt709,format=yuv420p`) sebelum `signalstats` dan `lutyuv`, konvergensi 6 metrik (`YLOW`, `YAVG`, `YHIGH`, `UAVG`, `VAVG`, `SATAVG`, *warm editorial tint* `U=-2.2, V=+2.4`), serta normalisasi individual tiap panel kolase.
     - **Caption Seragam 1 Desain (`0:00` → akhir) + Micro-Pop:** chip gelap tipis (`#0F172A @ ~85%`, pad `18×7px`, maks 2 baris, `max-width 78%`, `bottom 15%`) + teks `#FFFFFF` + highlight kata aktif `#FACC15` dengan *micro-pop* `1.07x`.
     - **Backdrop Chip Kecil & Dark Frosted CTA:** setiap headline/pill dibungkus *backdrop chip* rapat; di mode dokumentasi gunakan **dark frosted CTA card** ringkas (`y=960–1540`, lebar `78%`) dan `frame_y` untuk foto `framed` agar wajah peserta di atasnya tetap terlihat jelas.

3. **Narasi VO Modular + Jeda Musik Menggelegar (*Breathing Gaps*):**
   - **Jangan mengisi 100% durasi video dengan VO terus-menerus.**
   - Bagi narasi menjadi 4–5 blok VO singkat dan sisipkan **2–4 jendela jeda tanpa VO (`music_break`) berdurasi 3–7 detik** untuk menampilkan aksi visual terbaik (misalnya percikan las, praktik mesin, hasil karya).
   - Saat VO aktif, turunkan musik perlahan (`~ -15.5 dB`); saat masuk jeda tanpa VO, **naikkan musik bertahap (`~ -2.0 dB`)** dengan transisi *dB-domain $C^2$ S-curve* halus (`~1.10–1.35 dtk`, tanpa *drop* mendadak) dan hilangkan subtitle sementara agar layar bersih & lega.

4. **Musik YouTube (`yt-dlp`), Tipografi Kinetik & Transisi Cepat (`slide`/`wipe`):**
   - Utamakan pengambilan musik latar dari YouTube lewat `yt-dlp` (URL langsung atau pencarian `ytsearch1:`), dengan fallback aman ke file Drive/lokal bila YouTube membatasi IP VM cloud.
   - **DILARANG efek *jedut-jedut* / zoom-pump pada klip video** saat jeda musik (`video_beat_pump: false`). Gunakan gerak sinematik halus: **`slowmo`** (`0.62x` untuk footage `>=48fps`, `0.80x` untuk `30fps`), **`fast`** (`1.40x`), **`static`**, atau `in`/`out` lembut (`3–3.8%`), plus kontrol `"speed"` manual (`0.50x–2.00x`).
   - Gunakan animasi `Easing.out(Easing.exp)` dan tipografi kinetik tersinkronisasi kata (`#FACC15` di latar gelap, `#FF6B35` di latar terang). *Beat-pulse* tipis hanya boleh pada badge/tombol CTA di overlay, **bukan** pada zoom video.
   - **Transisi Editorial Bervariasi (`v1.10.0`, Anti-Monotoni):** **DILARANG** hanya mengulang `slideleft`/`slideright`/`wipeleft`/`wiperight` sepanjang video. Gunakan `"transition": "auto"` agar *Smart Editorial Transition Choreographer* memilih otomatis dari **31 transisi terkurasi** (`smooth*`, `cover*`, `reveal*`, `zoomin`, `hblur`, `*wind`, `diag*`, `vertopen`/`horzopen`, `slide*`, `fadefast`, `fadewhite`, `fadeblack`, plus `"cut"`), tanpa pengulangan *family* berurutan.
   - **Cover Resmi & Auto-Caption (`v1.11.0`):** Setiap render final otomatis menghasilkan **`*_cover.jpg`** (`1080×1920`, kotak grid `3:4` `y=240..1680`) memakai logo resmi `assets/header_*` (template `dokumentasi` Electric Cobalt / `info` Cloud Mist + bar kontak coral-orange `blkmagelang • 08987143888`) dan **`*_caption.txt`** siap copy-paste.

5. **Standar Ekspor & Verifikasi Wajib:**
   - Format final wajib: `MP4 (H.264 High 4.2)`, `1080×1920`, **`60 fps` final** (`30 fps` draft), warna **`bt709` SDR**, audio **`AAC 48 kHz stereo`**, flag **`+faststart`**, dengan **`showSafeZoneGuides: false`**.
   - Sebelum menyerahkan atau mengunggah ke Google Drive, wajib verifikasi dengan `ffprobe`, dengarkan hasil campuran audio, dan cek *contact sheet* visual frame-by-frame—termasuk memastikan **Top `0–211px` (11%) dan Bottom `1632–1920px` (15%) benar-benar kosong bersih** serta keseragaman warna lintas frame (`BT.709` std-dev rendah).
