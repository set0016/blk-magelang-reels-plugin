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

### Step 1: Curate Clips from Google Drive
Run [scripts/curate_drive_clips.py](./scripts/curate_drive_clips.py) against the target Google Drive folder ID (e.g., `Las/` or any other kejuruan folder):
```bash
python scripts/curate_drive_clips.py --folder-id <DRIVE_FOLDER_ID> --out-dir ./blk_work/clips --max-clips 30
```
Visually inspect the generated contact sheets (`sheet_*.jpg`) to select the sharpest, best-framed portrait moments (skip overexposed, blurry, or sideways clips).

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
7. **Fast `slide`/`wipe` Transitions:** Assign snappy `slideleft`, `slideright`, `wipeleft`, or `wiperight` transitions (`trans_dur: 0.17s–0.20s`, i.e., **10–12 frames at 60 fps**). Avoid slow crossfades.

### Step 4: Generate Modular Female Host VO & Dynamic Keyframe Audio Mix
1. Generate segmented Indonesian female host voiceover (`gemini-3.8-flash-tts`, voice `Aoede`) + word-level timestamps (`gemini-transcribe-1`) + clean silence during every `music_break`:
   ```bash
   python scripts/generate_modular_vo.py --timeline ./blk_work/timeline.json --brand resources/brand.json --out-dir ./blk_work/vo
   ```
2. Mix VO + YouTube BGM with smooth *dB-domain $C^2$ S-curve* volume automation (`-15.5 dB` ducked under VO with `1.10s` gradual fade-down, smooth `1.35s` swell-up to `-2.0 dB` during every `music_break`, early intro clamping, short-gap bridging, and two-pass linear `-14 LUFS` mastering!):
   ```bash
   python scripts/mix_dynamic_audio.py --vo-plan ./blk_work/vo/vo_schedule.json --bgm ./blk_work/bgm.wav --brand resources/brand.json --out ./blk_work/final_audio.mp3
   ```
3. **Mandatory Audio Check:** Listen to `./blk_work/final_audio.mp3` to verify natural Indonesian presenter intonation, smooth NO-VO music swells, and zero clipping.

### Step 5: Render Design System Overlays & Assemble Final `60 fps` Reels Video
1. Generate the single-pass `ffconcat` overlay stream (`documentary` mode = pure transparent RGBA with **zero blue/white wash**, compact dark backdrop chips tightly hugging every headline/caption/footer, **unified caption design** from `0:00` to end, drop-shadowed eyebrow pills; `motion` mode = full 3-zone radial gradient + subtle grain + halo/arch; `Plus Jakarta Sans` & `Space Grotesk`, kinetic word highlighting `#FACC15`, `Easing.out(Easing.exp)` entrances, `useBeat` pulse, strict `top: 288px` / `bottom: 420px` safe zone):
   ```bash
   # Preview with safe-zone guides (30 fps draft)
   python scripts/render_overlays.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --brand resources/brand.json --mode documentary --no-edge-scrim --show-safe-zone-guides --out-dir ./blk_work/overlays_preview

   # Final render (guides MUST be off! edge_scrim is False by default)
   python scripts/render_overlays.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --brand resources/brand.json --mode documentary --no-safe-zone-guides --out-dir ./blk_work/overlays
   ```
2. Assemble normalized portrait segments with **per-camera exposure/WB auto-normalization + consistent cinematic film grade**, auto-chunked `slide`/`wipe` `xfade` transitions (`FFmpeg 9.1+` compatible inline `-filter_complex`, `--chunk-size 9`, `--resume`), `60 fps` final / `--draft` for `30 fps`:
   ```bash
   # Draft (30 fps)
   python scripts/render_reels.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --clips-meta ./blk_work/clips/meta.json --ov-concat ./blk_work/overlays_preview/ov_stream.ffconcat --audio ./blk_work/final_audio.mp3 --brand resources/brand.json --draft --out ./Reels_BLK_Magelang_draft.mp4

   # Final (60 fps, H.264 High 4.2, bt709 SDR, AAC 48 kHz stereo, +faststart)
   python scripts/render_reels.py --timeline ./blk_work/timeline.json --vo-plan ./blk_work/vo/vo_schedule.json --clips-meta ./blk_work/clips/meta.json --ov-concat ./blk_work/overlays/ov_stream.ffconcat --audio ./blk_work/final_audio.mp3 --brand resources/brand.json --fps 60 --out ./Reels_BLK_Magelang.mp4
   ```

### Step 6: Verify Quality & Upload to Google Drive
1. Run `ffprobe` to verify `1080×1920`, `60 fps` (final), `bt709` SDR, `AAC 48 kHz stereo`, and exact duration match.
2. Inspect contact sheets to verify:
   - Top Safe Zone (`0–288px`) and Bottom Safe Zone (`1500–1920px`) are completely clean (`showSafeZoneGuides: false`).
   - Right UI margin (`x > 940px`, `y > 960px`) is clear of important text/buttons.
   - Alternating Dark (`Electric Cobalt`) ↔ Light (`Cloud Mist`) themes look sharp, headlines are max 2 lines, and `music_break` frames have no subtitles.
   - In Documentary Mode, participant faces remain unobstructed.
3. Upload to the user's Google Drive folder via `gdrive mutate upload <mp4> --parent <DRIVE_FOLDER_ID>` and provide a ready-to-copy caption (`📍/🗓️/🎯` + `#SobatKompeten #BLKMagelang`).
