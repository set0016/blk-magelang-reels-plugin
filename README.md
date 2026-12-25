# BLK Kabupaten Magelang Reels Producer (`blk-magelang-reels`)

Plugin resmi Antigravity untuk memproduksi video **Instagram Reels & TikTok (9:16, `1080×1920`, `60 fps` final / `30 fps` draft)** **BLK Kabupaten Magelang (`@blkmagelang`)** menggunakan **BLK Magelang Reels Design System** (`Electric Cobalt` & `Cloud Mist`).

## Fitur Utama (v1.2.0)
- **Design System 9:16 Anti-Latar Polos (`render_overlays.py`):**
  - 3-zone radial gradient (`spotlight` → `midtone` → `vignette`) + *subtle noise/grain* (`0.03–0.05`)
  - Pola selang-seling tema **Gelap (`Electric Cobalt`: `#3B82F6`/`#1D4ED8`/`#1E3A8A`) ↔ Terang (`Cloud Mist`: `#F8FAFC`/`#EEF2F6`/`#DCE4EE`)** dengan aksen terkunci `#FACC15` & `#FF6B35` (plus tema opsional `Petrol Klasik` & `Krem Klasik`)
  - **Safe Zone Ketat IG Reels:** Top `0–288px` & Bottom `1500–1920px` **kosong bersih**, hindari `x > 940px` di area `y > 960px`, plus toggle schema `showSafeZoneGuides` (wajib `false` saat final) dan `showFooterContact` (`@blkmagelang • WA 08987143888`)
  - Tipografi kinetik **`Plus Jakarta Sans`** (800/700, `-0.03em`) & **`Space Grotesk`** (700, uppercase, `+0.08em`), `Easing.out(Easing.exp)`, denyut `useBeat`, dan highlight kata `useVoice` (`#FACC15` / `#FF6B35`)
  - Mendukung **Mode Dokumentasi** (gradasi tepi + *lower-third*, wajah subjek 100% utuh) dan **Mode Motion Graphics** (latar radial gradient penuh + halo/arch)
- **Transisi Cepat Reels Factory (`render_reels.py`):** Koreografi `FFmpeg xfade` tegas (`10–12 frame` di `60 fps`) memakai `slideleft`, `slideright`, `wipeleft`, `wiperight` dengan ekspor H.264 High `4.2`, `bt709` SDR, `AAC 48 kHz stereo`, `+faststart`.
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
