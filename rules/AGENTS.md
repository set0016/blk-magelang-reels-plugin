# Aturan Produksi Konten Media Sosial — BLK Kabupaten Magelang (`@blkmagelang`)

Saat pengguna meminta pembuatan, penyuntingan, atau perencanaan konten Instagram Reels / TikTok untuk **BLK Kabupaten Magelang**, selalu patuhi standar berikut:

1. **Identitas & Gaya Bahasa (Ala Humas Pemda DIY):**
   - Sapa audiens dengan **"Sobat Kompeten"**.
   - Cantumkan identitas **BLK Kabupaten Magelang** dan akun resmi **IG/TikTok `@blkmagelang`** pada kartu penutup dan template caption.
   - Gunakan bahasa pembawa acara yang hangat, akrab, informatif, dan lugas (bukan bahasa rilis pers birokratis yang kaku).
   - Buka setiap video dengan *0:00 direct-address hook* dan tutup dengan CTA eksplisit (*"Share video ini dan tag teman seperjuanganmu!"*).

2. **Identitas Visual Hijau–Putih & Safe Zone:**
   - Gunakan palet **Hijau–Putih khas Humas Pemda DIY** (`#16A34A`, `#0D5C2E`, putih bersih) dengan *Signature Quote-Box `“`* di kiri-atas, *context pill* hijau tua, dan *karaoke keyword-pill subtitles* di bawah-tengah.
   - Seluruh teks dan grafis wajib berada dalam *safe zone* Reels/TikTok (`x: 56..930`, `y: 215..1420`) agar tidak terpotong UI aplikasi.

3. **Narasi VO Modular + Jeda Musik Menggelegar (*Breathing Gaps*):**
   - **Jangan mengisi 100% durasi video dengan VO terus-menerus.**
   - Bagi narasi menjadi 4–5 blok VO singkat dan sisipkan **2–4 jendela jeda tanpa VO (`music_break`) berdurasi 3–7 detik** untuk menampilkan aksi visual terbaik (misalnya percikan las, praktik mesin, hasil karya).
   - Saat VO aktif, turunkan musik perlahan (`~ -15.5 dB`); saat masuk jeda tanpa VO, **naikkan musik bertahap (`~ -2.0 dB`)** dengan transisi *dB-domain $C^2$ S-curve* halus (`~1.10–1.35 dtk`, tanpa *drop* mendadak) dan hilangkan subtitle sementara agar layar bersih & lega.

4. **Musik YouTube (`yt-dlp`) & Variasi Transisi CapCut (`xfade`):**
   - Utamakan pengambilan musik latar dari YouTube lewat `yt-dlp` (URL langsung atau pencarian `ytsearch1:`), dengan fallback aman ke file Drive/lokal bila YouTube membatasi IP VM cloud.
   - Gunakan **variasi transisi `FFmpeg xfade`** yang dikoreografikan ala template CapCut (`fadewhite`, `smoothleft`, `zoomin`, `slideleft`, `wipeleft`, `hblur`, `hlwind`, `circleopen`, `dissolve`)—hindari potongan keras monoton dari awal sampai akhir.

5. **Standar Ekspor & Verifikasi Wajib:**
   - Format final wajib: `MP4 (H.264 High 4.1)`, `1080×1920`, `30 fps`, warna **`bt709` SDR**, audio **`AAC 48 kHz stereo`**, flag **`+faststart`**.
   - Sebelum menyerahkan atau mengunggah ke Google Drive, wajib verifikasi dengan `ffprobe`, dengarkan hasil campuran audio (`view_file`), dan cek *contact sheet* visual frame-by-frame.
