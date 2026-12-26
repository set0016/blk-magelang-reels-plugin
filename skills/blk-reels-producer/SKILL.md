---
name: blk-reels-producer
description: >-
  Produce 9:16 Instagram Reels and TikTok videos for BLK Kabupaten Magelang (@blkmagelang)
  using the Electric Cobalt & Cloud Mist Reels Design System (3-zone radial gradient, Plus Jakarta
  Sans & Space Grotesk kinetic typography, strict IG Reels safe zones, 60 fps final / 30 fps draft).
  Handles Google Drive clip curation, YouTube music download via yt-dlp, modular Indonesian female
  presenter voiceover (Gemini 3.8 TTS) with dB-domain S-curve music-swell gaps, fast slide/wipe
  FFmpeg xfade transitions, and Drive upload. Use whenever the user asks to edit, produce, or plan
  BLK Kabupaten Magelang Reels/TikTok videos.
---

# BLK Kabupaten Magelang Reels Producer (`@blkmagelang`)

End-to-end production workflow for creating broadcast-grade, **9:16 portrait Reels & TikTok** videos for **BLK Kabupaten Magelang** (`@blkmagelang`, greeting: **"Sobat Kompeten"**) following the **Electric Cobalt / Cloud Mist Reels Design System**.

## Prerequisites Check

Ensure these tools and fonts are available before running scripts:
- `ffmpeg` & `ffprobe`
- Python 3.10+ with `yt-dlp`, `pillow`, `numpy`, `scipy`
- Fonts: **`Plus Jakarta Sans`** (`ExtraBold`, `Bold`) & **`Space Grotesk`** (`Bold`)
- `GEMINI_API_KEY` environment variable (for Gemini 3.8 TTS & Transcribe)
- `gdrive` CLI / plugin connected (for fetching clips & uploading final MP4)

On Ubuntu/Debian:
```bash
which ffmpeg ffprobe yt-dlp gdrive
sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg
pip install -q -U "yt-dlp[default]" pillow numpy scipy
```
Place `PlusJakartaSans-ExtraBold.ttf`, `PlusJakartaSans-Bold.ttf`, and `SpaceGrotesk-Bold.ttf` in `/usr/share/fonts/truetype/plus-jakarta-sans/` & `/usr/share/fonts/truetype/space-grotesk/` (Linux) or `%LOCALAPPDATA%\Microsoft\Windows\Fonts` / `C:\Windows\Fonts` (Windows).

## Production Pipeline (6 Steps)

Read [references/design-system.md](./references/design-system.md) for the mandatory visual specification, [references/humas-diy-playbook.md](./references/humas-diy-playbook.md) for copywriting/hook formulas, and [references/capcut-transitions.md](./references/capcut-transitions.md) for fast `slide`/`wipe` transition choreography before designing `timeline.json`.

### Quick 1-Command Production (`produce_reels.py`, `v1.11.0`)
After authoring `timeline.json`, run the entire pipeline + preflight validator + optional `nat_sound` extract + varied SFX (`whoosh`/`shimmer`/`sub_hit`) + auto-BPM + automated verification + **official `3:4` grid-safe `*_cover.jpg`** + **ready-to-copy `*_caption.txt`** in one command (add `--clean-work` to remove intermediate `segments`/`chunks` after `PASS`):
```bash
python scripts/produce_reels.py --timeline ./blk_work/timeline.json --clips-meta ./blk_work/clips/meta.json --bgm ./blk_work/bgm.wav --work-dir ./blk_work --target-dur 60 --vocal-bgm --transition-sfx --fps 60 --hwaccel auto --out ./Reels_BLK_Magelang.mp4
```

### Step 1: Curate Clips & Photos (Google Drive OR Local Folder)
Run [scripts/curate_drive_clips.py](./scripts/curate_drive_clips.py) against a Google Drive folder ID (`--folder-id`) **or** a local folder (`--local-dir`, supports hybrid videos + photos with `--build-photo-clips`):
```bash
# Google Drive mode
python scripts/curate_drive_clips.py --folder-id <DRIVE_FOLDER_ID> --out-dir ./blk_work/clips --max-clips 30

# Local folder mode (hybrid videos + photos + optional Ken Burns clips)
python scripts/curate_drive_clips.py --local-dir ./footage --out-dir ./blk_work/clips --build-photo-clips all
```
Visually inspect the generated contact sheets (`sheets/*.jpg`) to select the sharpest moments. For landscape/group clips or photos, set `"fit": "framed"` in `timeline.json` (and `"trim_top_px": N` to crop corner camera watermarks cleanly).

### Step 2: Fetch YouTube Music Audio via `yt-dlp`
Run [scripts/fetch_youtube_audio.py](./scripts/fetch_youtube_audio.py) using a YouTube URL, a search query, or a Drive/local fallback (automatically falls back to `python -m yt_dlp` if `yt-dlp` is not on `PATH`):
```bash
# By YouTube URL (with auto-peak chorus/drop detection)
python scripts/fetch_youtube_audio.py --url "https://www.youtube.com/watch?v=..." --duration 60 --out ./blk_work/bgm.wav

# Or by YouTube search query
python scripts/fetch_youtube_audio.py --query "upbeat viral tiktok reels instrumental no copyright" --duration 60 --out ./blk_work/bgm.wav

# Optional fallback if YouTube blocks a cloud VM IP:
python scripts/fetch_youtube_audio.py --drive-id <AUDIO_OR_VIDEO_DRIVE_ID> --duration 60 --out ./blk_work/bgm.wav
```

### Step 3: Design `timeline.json` (Alternating Themes + Safe Zone + Modular VO + Fast Slide/Wipe)
Create `./blk_work/timeline.json` (see [examples/timeline_las_magelang.json](./examples/timeline_las_magelang.json)) following these mandatory rules:
1. **Alternating Dark → Light Theme:** Alternate `electric_cobalt` (Hook/Jadwal) and `cloud_mist` (Kejuruan/Detail/CTA) every 3–5 seconds. Optional themes (`petrol_klasik`, `krem_klasik`) only when explicitly requested.
2. **Headline Budget:** Max **2 lines (2–4 core words)** per scene; push supporting details (batch, period, category) to `eyebrow` / pill badges.
3. **Strict Safe Zone Schema Flags:** Set `"showSafeZoneGuides": false` for final renders (`true` allowed only during preview) and `"showFooterContact": false` by default (`true` renders `@blkmagelang • WA 08987143888` right above `bottom: 420px`).
4. **Mode:** `"mode": "documentary"` (default untuk footage asli — **tanpa overlay biru/putih transparan (`edge_scrim: false`)**, hanya *pill*, *compact dark backdrop chip* di belakang setiap tulisan, **caption seragam** `#0F172A @ 85%` + `#FFFFFF`/`#FACC15` dari awal sampai akhir, serta **filter sinematik + auto-normalisasi multi-kamera** agar seragam di semua HP/kamera) atau `"mode": "motion"` (full 3-zone radial gradient + subtle grain + halo/arch).
5. **Modular VO with Breathing Gaps:** Split narration into **4–5 short punchy VO blocks** (`type: "vo"`) interleaved with **3–4 NO-VO breaks** (`type: "music_break"`, `3.0s – 6.5s` each).
6. **Written-out Indonesian numbers/dates for TTS:** Write dates as Indonesian words in `tts_text`.
7. **Varied Editorial Transitions (`"auto"` / 31 curated `xfade` + `"cut"`):** Set `"transition": "auto"` (or pick diverse transitions from `references/capcut-transitions.md` such as `smooth*`, `cover*`, `reveal*`, `zoomin`, `hblur`, `*wind`, `diag*`, `vertopen`/`horzopen`, `fadewhite`, `fadeblack`). Never repeat only `slideleft`/`slideright`/`wipeleft`/`wiperight` — `render_reels.py` auto-diversifies monotonous sets unless `--strict-transitions` is passed.

### Step 4: Generate 3-RPM-Safe Modular VO & Dynamic Keyframe Audio Mix
1. Generate segmented Indonesian female news-anchor voiceover with persistent **3-RPM sliding-window rate gate**, SHA-256 disk cache, auto-chunking (`<=220` words/call), smart RPM-vs-RPD 429 handling (`gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → free local `edge-tts` `id-ID-GadisNeural` fallback), retryable `gemini-transcribe-1` word timestamps, and exact `--target-dur` calibration (`--brand` defaults automatically to bundled `resources/brand.json`):
   ```bash
   python scripts/generate_modular_vo.py --timeline ./blk_work/timeline.json --rpm 3 --target-dur 60 --update-timeline --out-dir ./blk_work/vo
   ```
2. Mix VO + YouTube BGM with smooth *dB-domain $C^2$ S-curve* volume automation (add `--vocal-bgm` for songs with singing vocals to apply `-17.5 dB` duck + `0.45` mid-scoop during VO while keeping full `-2.0 dB` swell during breaks):
   ```bash
   python scripts/mix_dynamic_audio.py --vo-plan ./blk_work/vo/vo_schedule.json --bgm ./blk_work/bgm.wav --vocal-bgm --out ./blk_work/final_audio.mp3
   ```
3. **Mandatory Audio Check:** Listen to `./blk_work/final_audio.mp3` to verify natural Indonesian presenter intonation, smooth NO-VO music swells, and zero clipping.

### Step 5: Render Parallel Overlays & GPU-Accelerated `60 fps` Reels Video
1. Generate the single-pass `ffconcat` overlay stream in parallel (`--workers`, bundled fonts, zero blue/white wash, compact dark backdrop chips, unified caption design with active-word micro-pop `1.07x`, dark frosted compact CTA card in `documentary` mode, smooth `0.15s` header exit animations, strict `top: 211px` / `bottom: 15%` `<=1632px` safe zone):
   ```bash
   # Preview with safe-zone guides (30 fps draft)
   python scripts/render_overlays.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --mode documentary --no-edge-scrim --show-safe-zone-guides --out-dir ./blk_work/overlays_preview

   # Final render (guides MUST be off! edge_scrim is False by default)
   python scripts/render_overlays.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --mode documentary --no-safe-zone-guides --out-dir ./blk_work/overlays
   ```
2. Assemble normalized portrait segments with **zero *jedut-jedut* cinematic motion (`slowmo` 0.62x/0.80x, `fast` 1.40x, `static`, custom `"speed"` 0.50x–2.00x)**, **BT.709 TV-range normalization + 6-metric percentile/WB/SAT convergence + per-panel collage normalization + head-safe `0.30` crop + consistent warm editorial cinema film grade**, native `"fit": "collage"`/`"framed"` & `"trim_top_px"`, **full NVIDIA CUDA+NVENC pipeline** (`-hwaccel cuda` across Stage A/B/C + zero-copy `overlay_cuda` → `h264_nvenc` capped `-cq 23 -maxrate 12M` with `bt709` bitstream metadata + 4 parallel NVENC workers + automatic CPU fallback), and parallel auto-chunked `slide`/`wipe` `xfade` transitions (tip for GTX 10-series: pin FFmpeg `7.1.1`):
   ```bash
   # Draft (30 fps)
   python scripts/render_reels.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --clips-meta ./blk_work/clips/meta.json --ov-concat ./blk_work/overlays_preview/ov_stream.ffconcat --audio ./blk_work/final_audio.mp3 --draft --hwaccel auto --out ./Reels_BLK_Magelang_draft.mp4

   # Final (60 fps, H.264 High 4.2, bt709 SDR, AAC 48 kHz stereo, +faststart)
   python scripts/render_reels.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --clips-meta ./blk_work/clips/meta.json --ov-concat ./blk_work/overlays/ov_stream.ffconcat --audio ./blk_work/final_audio.mp3 --fps 60 --hwaccel auto --out ./Reels_BLK_Magelang.mp4
   ```

### Step 6: Verify Quality & Upload to Google Drive
1. Run `ffprobe` to verify `1080×1920`, `60 fps` (final), `bt709` SDR, `AAC 48 kHz stereo`, and exact duration match.
2. Inspect contact sheets to verify:
   - Top Safe Zone (`0–211px` / 11%) and Bottom Safe Zone (`1632–1920px` / 15%) are completely clean (`showSafeZoneGuides: false`).
   - Right UI margin (`x > 961px`, `y > 960px`) is clear of important text/buttons.
   - Alternating Dark (`Electric Cobalt`) ↔ Light (`Cloud Mist`) themes look sharp, headlines are max 2 lines, and `music_break` frames have no subtitles.
   - In Documentary Mode, participant faces remain unobstructed.
3. Upload to the user's Google Drive folder via `gdrive mutate upload <mp4> --parent <DRIVE_FOLDER_ID>` and provide a ready-to-copy caption (`📍/🗓️/🎯` + `#SobatKompeten #BLKMagelang`).
