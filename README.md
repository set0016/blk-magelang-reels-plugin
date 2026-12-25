# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.6.0)
- **Render 5–7× Lebih Cepat (`lutyuv` YUV420P + Full GPU Stage A/B/C):**
  - Pipeline *color grading* sinematik berjalan **native di `yuv420p` (`lutyuv` S-curve/WB/sat) sebelum `fps=60`**, dengan `vignette:eval=init` dan `scale:flags=fast_bilinear` (benchmark: `11.28s` → `1.53s` per klip 3 detik!).
  - Akselerasi GPU penuh di **Stage A, B, dan Stage C** (`h264_nvenc` → `h264_qsv` → `h264_amf` → `libx264`, plus `h264_metadata` bitstream filter agar metadata `bt709` & `High L42` selalu eksak; `--cpu-final` untuk opt-out).
- **Layout Teks Presisi Safe Zone IG Reels (`1080×1920`, `render_overlays.py`):**
  - **Judul statis (atas):** `top: 11%` (`211px`), `left: 6%` (`65px`), ukuran -15% (`24px` pill / `46px` headline maks 2 baris).
  - **Subtitle dinamis (bawah):** **`bottom: 15%` (`1632px`)**, rata tengah (`cx=540px`), `max-width: 78%` (`842px`), **maks 2 baris**, padding kotak tipis (`18×7px`, radius `16px`), tanpa koma/titik ujung, micro-pop `#FACC15` `1.07x`.
  - **Dark frosted CTA card** (`y=960–1540`, lebar `78%`), tanpa wash biru/putih (`edge_scrim: false`), label `showSafeZoneGuides` dinamis.
- **Kolase 2–3 Foto/Video Landscape Layar Penuh (`"fit": "collage"`):**
  - Foto/video `16:9` otomatis ditumpuk **3 panel (`1080×633`)** atau **2 panel (`1080×955`)** dengan pembatas tipis `#0F172A` agar layar `9:16` terisi penuh tanpa bar blur kosong.
- **Orkestrator 1-Perintah, Bundled Font, TTS Anti-3-RPM & SFX Mikro:**
  - `produce_reels.py` + `AUTO-VERIFY`, font OFL bundled, satu sumber `resources/brand.json`, `curate_drive_clips.py` (Drive + `--local-dir`), `generate_modular_vo.py` (3-RPM gate, cache, auto-chunk, `edge-tts` fallback, `--target-dur`), dan `mix_dynamic_audio.py` (`--vocal-bgm`, `--transition-sfx`).
- **Kurasi Klip Google Drive Otomatis (`curate_drive_clips.py`):** Ambil sampel merata dari folder Drive kejuruan, cek orientasi portrait, dan buat *contact sheet* visual.
- **Audio Musik YouTube via `yt-dlp` (`fetch_youtube_audio.py`):** Unduh musik langsung dari URL YouTube / `ytsearch1:` (fallback otomatis ke `python -m yt_dlp` bila CLI tidak ada di `PATH`), lengkap dengan *Auto-Peak Finder* dan fallback Drive/lokal.
- **VO Modular Host Perempuan Indonesia (`generate_modular_vo.py`):** `gemini-3.8-flash-tts` (`Aoede`) + `gemini-transcribe-1` word-level timestamps dengan jeda tanpa VO (`music_break`) 3–7 detik.
- **Dynamic Keyframe Audio Mixer (`mix_dynamic_audio.py`):** Musik otomatis turun perlahan dengan kurva *dB-domain $C^2$ S-curve* (`-15.5 dB`, *fade-down* `1.10s`) saat host berbicara dan **mengalun naik halus (`-2.0 dB`, *swell-up* `1.35s`)** saat jeda aksi visual tanpa VO, dimaster dengan *two-pass linear* `-14 LUFS`.

## Instalasi & Update Plugin

### Install Baru (PC Lokal / PC Remote)
Karena repository ini bersifat **private**, clone ke direktori discovery global Antigravity:
```bash
git clone https://github.com/set0016/blk-magelang-reels-plugin.git ~/.gemini/config/plugins/blk-magelang-reels
```
*(Windows PowerShell:)*
```powershell
git clone https://github.com/set0016/blk-magelang-reels-plugin.git "$env:USERPROFILE\.gemini\config\plugins\blk-magelang-reels"
```

### Update Plugin ke Versi Terbaru
```bash
git -C ~/.gemini/config/plugins/blk-magelang-reels pull --ff-only origin main
```
*(Windows PowerShell:)*
```powershell
git -C "$env:USERPROFILE\.gemini\config\plugins\blk-magelang-reels" pull --ff-only origin main
```

### Prasyarat Lingkungan
- `ffmpeg` & `ffprobe`
- Python 3.10+ (`pip install -U yt-dlp pillow numpy scipy`)
- Font **`Plus Jakarta Sans`** (`ExtraBold`, `Bold`) & **`Space Grotesk`** (`Bold`)
- Environment variable `GEMINI_API_KEY` (untuk Gemini 3.8 TTS & Transcribe)
- Plugin `gdrive` terhubung (untuk ambil bahan & upload hasil MP4 ke Google Drive)
