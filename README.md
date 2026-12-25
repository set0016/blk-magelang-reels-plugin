# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16)** **BLK Kabupaten Magelang (`@blkmagelang`)** bergaya **Humas Pemda DIY (`@HumasJogja`)**.

## Fitur Utama
- **Kurasi Klip Google Drive Otomatis (`curate_drive_clips.py`):** Ambil sampel merata dari folder Drive kejuruan mana saja (Las, Otomotif, Tata Boga, Menjahit, Listrik, dll.), cek orientasi portrait, dan buat *contact sheet* visual.
- **Audio Musik YouTube via `yt-dlp` (`fetch_youtube_audio.py`):** Unduh musik langsung dari URL YouTube atau pencarian `ytsearch1:`, lengkap dengan *Auto-Peak Finder* (otomatis memilih bagian reff/energi tertinggi) dan fallback file Drive/lokal.
- **VO Modular Host Perempuan Indonesia (`generate_modular_vo.py`):** Menggunakan `gemini-3.8-flash-tts` (`Aoede`) + `gemini-transcribe-1` untuk *word-level timestamps*, dengan **jeda tanpa VO (`music_break`) 3–7 detik** supaya video terasa bernapas.
- **Dynamic Keyframe Audio Mixer (`mix_dynamic_audio.py`):** Musik otomatis turun perlahan dengan kurva *dB-domain $C^2$ S-curve* (`-15.5 dB`, *fade-down* `1.10s`) saat host berbicara dan **mengalun naik halus (`-2.0 dB`, *swell-up* `1.35s`)** saat jeda aksi visual tanpa VO, dimaster dengan *two-pass linear* `-14 LUFS`.
- **Template Hijau–Putih Humas Pemda DIY (`render_overlays.py`):** *Signature Quote-Box `“`*, *context pill*, *karaoke keyword-pill subtitles* tersinkronisasi per kata (otomatis bersih saat jeda musik), serta kartu penutup **BLK Kabupaten Magelang (`@blkmagelang`)**.
- **Variasi Transisi CapCut (`render_reels.py`):** Koreografi `FFmpeg xfade` (`fadewhite`, `smoothleft`, `zoomin`, `slideleft`, `wipeleft`, `hblur`, `hlwind`, `circleopen`, `dissolve`, `smoothup`) dengan standar warna `bt709` SDR siap upload ke IG/TikTok.

## Instalasi Plugin

### Di Antigravity Desktop / CLI (PC Lokal)
Karena repository ini bersifat **private**, clone terlebih dahulu lalu install dari direktori lokal:
```bash
git clone https://github.com/set0016/blk-magelang-reels-plugin.git
agy plugin validate --strict ./blk-magelang-reels-plugin
agy plugin install ./blk-magelang-reels-plugin
agy plugin list
```
Atau pasang langsung ke direktori discovery Antigravity:
- **Global (semua project):** `~/.gemini/config/plugins/blk-magelang-reels`
- **Per-project:** `.agents/plugins/blk-magelang-reels`

### Prasyarat Lingkungan
- `ffmpeg` & `ffprobe` (`sudo apt-get install -y ffmpeg fonts-montserrat`)
- Python 3.10+ (`pip install yt-dlp pillow numpy scipy`)
- Environment variable `$GEMINI_API_KEY` (untuk Gemini 3.8 TTS & Transcribe)
- Plugin `gdrive` terhubung (untuk ambil bahan & upload hasil MP4 ke Google Drive)
