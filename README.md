# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.4.0)
- **Bundled Font & Single Source of Truth:** `PlusJakartaSans-ExtraBold.ttf`, `PlusJakartaSans-Bold.ttf`, dan `SpaceGrotesk-Bold.ttf` sudah dibundel di `skills/blk-reels-producer/fonts/`; `resources/brand.json` menjadi satu-satunya konfigurasi default (flag `--brand` opsional).
- **Kurasi Hybrid Drive + Folder Lokal + Foto (`curate_drive_clips.py`):** Mendukung `--folder-id` (Drive) dan `--local-dir` (PC lokal) untuk video + foto, termasuk pembuatan klip Ken Burns otomatis (`--build-photo-clips`, full-bleed portrait & *blurred-backdrop framed card* untuk foto landscape/grup).
- **TTS Anti-Limit 3 RPM + Fallback Gratis (`generate_modular_vo.py`):**
  - Persistent *sliding-window rate gate* (`--rpm 3`, jeda aman `>= 21.5s`) agar tidak pernah menabrak limit 3 RPM Gemini 3.8 TTS
  - Disk cache berbasis SHA-256 (`vo_cache/`, 0 API call untuk naskah sama), auto-chunking per blok (`<= 220` kata/call)
  - Klasifikasi cerdas HTTP 429 (**RPM burst → tidur & retry model yang sama**; **RPD harian habis → fallback ke `gemini-3.8-flash-lite-tts` lalu `edge-tts` `id-ID-GadisNeural`**)
  - Auto-retry `gemini-transcribe-1` (HTTP 503/500/429) & kalibrasi durasi otomatis `--target-dur <detik> --update-timeline`
- **Preset Lagu Bervokal (`mix_dynamic_audio.py --vocal-bgm`):** *Ducking* `-17.5 dB` + *mid-scoop* `0.45` khusus saat VO agar narasi tetap jernih di atas lagu bervokal, lalu naik penuh `-2.0 dB` saat jeda musik (`two-pass linear -14 LUFS`).
- **Mode Dokumentasi Bersih + Dark Frosted CTA + Parallel Render (`render_overlays.py`):**
  - Tanpa wash biru/putih transparan (`edge_scrim: false`), caption seragam 1 desain dari `0:00` → akhir dengan *active-word micro-pop* (`1.07x`), backdrop chip gelap rapat di belakang setiap headline, *dark frosted* CTA card ringkas di separuh bawah safe box, *smooth exit animation* (`0.15s`), dan render PNG paralel (`--workers`).
- **Color Grading Sinematik Multi-Kamera + GPU Acceleration (`render_reels.py`):**
  - Auto-normalisasi per kamera: exposure (`YAVG`), white balance (`UAVG`/`VAVG`), saturasi (`SATAVG`), dan konversi HDR/BT.2020 → `bt709` + satu *film look* sinematik konsisten di seluruh klip.
  - Opsi native per klip `"fit": "framed"` (video/foto landscape tanpa potong wajah), `"trim_top_px"` (potong watermark tepi atas), input foto langsung, `--hwaccel auto` (`NVENC` → `QSV` → `AMF` → `libx264`), dan auto-chunked `xfade` kompatibel **FFmpeg 9.1+**.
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
