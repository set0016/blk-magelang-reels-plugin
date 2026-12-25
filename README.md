# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.5.0)
- **Orkestrator 1-Perintah + Auto-Verify (`produce_reels.py`):** Menjalankan seluruh pipeline (kurasi → BGM → VO 3-RPM → mix audio → overlay paralel → render GPU → verifikasi `ffprobe`, `+faststart`, `ebur128`, piksel safe zone, dan `verify_sheet.jpg` 12 frame).
- **Layout Teks Presisi Safe Zone IG Reels (`1080×1920`, `render_overlays.py`):**
  - **Judul statis (atas):** `top: 11%` (`211px`), `left: 6%` (`65px`), ukuran diperkecil ~15% (`24px` pill / `46px` headline 2-baris) di dalam chip gelap rapat ber-aksen bar `6px`.
  - **Subtitle dinamis (bawah):** `bottom: 21%` (`1517px`), rata tengah (`cx=540px`), `max-width: 78%` (`842px`), **maks 2 baris**, padding kotak tipis (`18×7px`, radius `16px`), tanda koma/titik ujung bersih otomatis, dan kata aktif `#FACC15` ber-*micro-pop* `1.07x`.
  - **Dark frosted CTA card** (`y=900–1480`, lebar `78%`) tanpa wash biru/putih (`edge_scrim: false`), *smooth exit animation* (`0.15s`), dan render PNG paralel (`--workers`).
- **Render Lebih Cepat 4–8× + Zero-Drift (`render_reels.py`):**
  - Komposisi `fit: framed` **pre-composed sekali di PIL** untuk foto diam + **blur 1/4-res** untuk video landscape, plus parameter **`"frame_y"`** per klip agar foto grup penutupan duduk manis di atas kartu CTA.
  - Auto-normalisasi warna multi-kamera **`YAVG`/`UAVG`/`VAVG`/`SATAVG`** (`target_sat: 22.0` lebih natural) + satu *cinematic film look* konsisten + `tpad` *clone* ujung agar durasi video **100% eksak 0 frame drift**, akselerasi GPU `--hwaccel auto` (`NVENC` → `QSV` → `AMF` → `libx264`).
- **Bundled Font, Single `brand.json`, Kurasi Hybrid, TTS Anti-3-RPM & SFX Mikro:**
  - Font OFL `Plus Jakarta Sans` & `Space Grotesk` bundled; satu sumber `resources/brand.json`.
  - `curate_drive_clips.py` mendukung `--folder-id` (Drive) dan `--local-dir` (video + foto Ken Burns).
  - `generate_modular_vo.py` dilengkapi rate gate **3 RPM** (`>= 21.5s`), SHA-256 disk cache, auto-chunk `<= 220` kata, smart 429 RPM/RPD retry, fallback `edge-tts` `id-ID-GadisNeural`, dan `--target-dur`.
  - `mix_dynamic_audio.py` mendukung **`--vocal-bgm`** (`-17.5 dB` duck + `0.45` mid-scoop) dan **`--transition-sfx`** (*whoosh* prosedural halus `-22 dB` di pergantian bab).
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
