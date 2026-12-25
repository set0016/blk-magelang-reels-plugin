# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.3.0)
- **Mode Dokumentasi Bersih Tanpa Wash Biru/Putih (`render_overlays.py`):**
  - `edge_scrim: false` secara default — video asli tampil bersih tanpa lapisan biru/putih transparan di atas layar
  - **Caption Seragam 1 Desain (`0:00` → akhir):** chip gelap ringkas (`#0F172A @ ~85%`, border tipis, shadow halus) + teks `#FFFFFF` + kata aktif `#FACC15`, konsisten di seluruh blok VO (tidak berganti warna/bentuk antar scene)
  - **Compact Backdrop Chip di Belakang Setiap Tulisan:** headline (maks 2 baris), eyebrow pill, dan footer opsional masing-masing dibungkus *backdrop* rapat ber-shadow + aksen bar tipis (`#FACC15` / `#FF6B35`) agar tidak pernah *nyaru* dengan warna video
  - **Mode Motion Graphics (`mode: "motion"`):** tetap mendukung 3-zone radial gradient (`Electric Cobalt` ↔ `Cloud Mist`) + subtle noise/grain + halo/arch
- **Color Grading Sinematik Konsisten Multi-Kamera & Auto-Chunked xfade (`render_reels.py`):**
  - **Per-camera exposure & white-balance auto-normalization** via FFmpeg `signalstats` (`YAVG`/`UAVG`/`VAVG`) + konversi HDR/BT.2020 → `bt709` agar video dari HP/kamera berbeda tetap seragam
  - **Satu cinematic film look konsisten** dari awal hingga akhir (VO maupun `music_break`): S-curve, teal-shadow / warm-highlight split tone, `contrast 1.06`, `saturation 1.08`, `unsharp`, dan vignette halus
  - Auto-chunked `FFmpeg xfade` (`--chunk-size 9`, `--resume`) kompatibel penuh dengan **FFmpeg 9.1+** (`-filter_complex` inline), zoom-out clamping aman, transisi cepat `slide`/`wipe` (`10–12 frame` @ `60 fps`), H.264 High `4.2`, `bt709` SDR, `AAC 48 kHz stereo`, `+faststart`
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
