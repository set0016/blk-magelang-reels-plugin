# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.11.0)
- **Cover/Thumbnail Resmi IG Reels (`generate_cover.py`, `3:4` Grid-Safe `y=240..1680`):**
  - Otomatis membuat `*_cover.jpg` sesuai template resmi BLK Kabupaten Magelang (2 mode: **`dokumentasi`** latar *Electric Cobalt* + band luar putih, dan **`info`** latar *Cloud Mist* + band luar navy) lengkap dengan logo resmi `DISPERINNAKER BLK` & `PELATIHAN VOKASI / SIAPkerja` hasil ekstraksi PDF resmi, *speech-bubble tag pill* miring, dan bar kontak coral-orange memudar (`blkmagelang • 08987143888`).
- **SFX Bervariasi, *Nat Sound* Opsional, Progress Bar & Auto-Caption:**
  - `mix_dynamic_audio.py`: variasi SFX prosedural (`shimmer` masuk `music_break`, `sub_hit` masuk `CTA`, `whoosh` kembali ke VO) + dukungan audio asli klip opsional (`"nat_sound": true`, otomatis di-*duck* `-8 dB` saat VO).
  - `render_overlays.py`: animasi masuk pill `music_break` (`Easing.out(Easing.exp)`), `pulse` terkunci khusus tombol CTA (header/pill stabil), plus opsi `showProgressBar` dan `showCornerLogo`.
  - `produce_reels.py`: auto-inject BPM dari `bgm.meta.json`, *whitelist* preflight frasa instansi/tanggal, auto-export `*_caption.txt` siap copy-paste, dan auto-generate `*_cover.jpg`.
- **Smart Editorial Transition Choreographer (31 Transisi `xfade` + Hard-Cut):**
  - Default `"transition": "auto"` otomatis memilih beragam transisi modern sesuai konteks (`vo_flow`, `break_enter`, `break_flow`, `section_change`): `smooth*`, `cover*`, `reveal*`, `zoomin`, `hblur`, `*wind`, `diag*`, `vertopen`/`horzopen`, `slide*`, `fadefast`, `fadewhite`, `fadeblack`, plus `"cut"` (`concat`).
  - Menjamin **nol pengulangan *family* berurutan** dan otomatis mendiversifikasi `timeline.json` lama yang hanya memakai `slideleft/slideright/wipeleft/wiperight` (gunakan `--strict-transitions` bila ingin memaksa transisi persis tertulis).
- **Gerak Sinematik Bebas *Jedut-Jedut* (`slowmo`, `fast`, `static`, & Custom `speed`):**
  - Efek *beat-pump/zoom-kick* pada video selama `music_break` **dihapus total** (`video_beat_pump: false`).
  - Diganti gerak sinematik halus berbasis *speed ramp*: **`slowmo`** otomatis FPS-aware (`0.62x` untuk footage `>=48fps`, `0.80x` untuk `30fps`), **`fast`** (`1.40x`), **`static`** (diam bersih), `in`/`out` lembut (`3–3.8%`), serta dukungan `"speed"` manual (`0.50x–2.00x`) yang otomatis di-*clamp* ke durasi sumber (alias lama `break_in`/`break_pulse` otomatis dipetakan ke `slowmo`/`fast`).
- **Pipeline GPU NVIDIA Penuh (`CUDA Decode` + Zero-Copy `overlay_cuda` → `h264_nvenc`):**
  - Decode hardware `-hwaccel cuda` aktif di **Stage A, B, dan Stage C**, dipadukan **zero-copy `overlay_cuda` (`yuva420p`) langsung ke `h264_nvenc`** (`-cq 23 -maxrate 12M -bufsize 24M`, metadata `bt709` via `-bsf:v h264_metadata`), *single-pass* BT.709 `scale` pada klip `cover`, **4 worker Stage A NVENC**, dan **2 worker Stage B paralel** — lengkap dengan *fallback* CPU otomatis tiap tahap.
  - Tips **NVIDIA GTX 10-series (Pascal, driver max `581.x` / API `13.0`)**: gunakan **FFmpeg `7.1.1`** (`winget install Gyan.FFmpeg --version 7.1.1` + `winget pin add Gyan.FFmpeg`) agar `h264_nvenc` aktif penuh.
- **Color Grading Seragam Anti-Blontang (`BT.709 TV Range` + 6-Metric Convergence):**
  - Normalisasi `scale=in_range=auto:out_range=tv:out_color_matrix=bt709,format=yuv420p` dijalankan **sebelum `signalstats` dan `lutyuv`** sehingga JPG full-range (`0..255`) dan MOV TV-range (`16..235`) masuk di ruang warna identik.
  - Konvergensi 6 metrik per klip (`YLOW`, `YAVG`, `YHIGH`, `UAVG`, `VAVG`, `SATAVG`) dengan *white balance* netralisasi chroma nyata (`±14` YUV), *warm editorial cinema tint* konsisten (`U=-2.2, V=+2.4`), serta normalisasi individual per panel di dalam kolase 2–3 foto/video via NumPy BT.709 YUV.
  - *Head-safe crop* (`v_bias=0.30`) agar kepala/wajah peserta selalu aman di sepertiga atas.
- **Preflight Validator, BPM Auto-Detect, `--clean-work`, & Headroom `-1.3 dBTP`:**
  - `produce_reels.py` memvalidasi `timeline.json` & `meta.json` dalam 0.1s sebelum render, mendukung `--clean-work` untuk menghapus `segments`/`chunks` sementara setelah `PASS`, dan melaporkan **standar deviasi keseragaman warna BT.709 (12 frame)**.
  - `fetch_youtube_audio.py` otomatis mengestimasi BPM dan menulis `<out>.meta.json`; `curate_drive_clips.py` langsung mendaftarkan foto mentah (`img_XX`, `is_image: true`) ke `meta.json`; headroom mastering `-1.3 dBTP` menjaga hasil AAC tetap `<= -1.0 dBFS`.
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
