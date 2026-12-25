---
name: blk-reels-producer
description: >-
  Produce 9:16 Instagram Reels and TikTok videos for BLK Kabupaten Magelang (@blkmagelang)
  in the signature Humas Pemda DIY (@HumasJogja) green-white style ("Sobat Kompeten").
  Handles Google Drive clip curation, YouTube music download via yt-dlp, modular Indonesian
  female presenter voiceover (Gemini 3.8 TTS) with intentional NO-VO music-swell gaps,
  varied CapCut-style FFmpeg xfade transitions, karaoke keyword-pill subtitles, and Drive upload.
  Use whenever the user asks to edit, produce, or plan BLK Kabupaten Magelang Reels/TikTok videos.
---

# BLK Kabupaten Magelang Reels Producer (`@blkmagelang`)

End-to-end production workflow for creating broadcast-grade, **Humas Pemda DIY-style** 9:16 portrait Reels & TikTok videos for **BLK Kabupaten Magelang** (`@blkmagelang`, greeting: **"Sobat Kompeten"**).

## Prerequisites Check

Ensure these tools are installed before running scripts:
```bash
which ffmpeg ffprobe yt-dlp gdrive
ls /usr/share/fonts/truetype/montserrat/Montserrat-Black.ttf
```
If missing on Ubuntu/Debian:
```bash
sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg fonts-montserrat
pip install -q -U "yt-dlp[default]" pillow numpy scipy
```

## Production Pipeline (6 Steps)

Read [references/humas-diy-playbook.md](./references/humas-diy-playbook.md) for script formulas and [references/capcut-transitions.md](./references/capcut-transitions.md) for transition choreography before designing `timeline.json`.

### Step 1: Curate Clips from Google Drive
Run [scripts/curate_drive_clips.py](./scripts/curate_drive_clips.py) against the target Google Drive folder ID (e.g., `Las/` or any other kejuruan folder):
```bash
python3 scripts/curate_drive_clips.py --folder-id <DRIVE_FOLDER_ID> --out-dir /tmp/blk_work/clips --max-clips 30
```
Visually inspect the generated contact sheets (`sheet_*.jpg`) with `view_file` to select the sharpest, best-framed portrait moments (skip overexposed, blurry, or sideways clips).

### Step 2: Fetch YouTube Music Audio via `yt-dlp`
Run [scripts/fetch_youtube_audio.py](./scripts/fetch_youtube_audio.py) using a YouTube URL, a search query, or a Drive/local fallback:
```bash
# By YouTube URL (with auto-peak chorus/drop detection)
python3 scripts/fetch_youtube_audio.py --url "https://www.youtube.com/watch?v=..." --duration 60 --out /tmp/blk_work/bgm.wav

# Or by YouTube search query
python3 scripts/fetch_youtube_audio.py --query "upbeat viral tiktok reels instrumental no copyright" --duration 60 --out /tmp/blk_work/bgm.wav

# Optional fallback if YouTube blocks a cloud VM IP:
python3 scripts/fetch_youtube_audio.py --drive-id <AUDIO_OR_VIDEO_DRIVE_ID> --duration 60 --out /tmp/blk_work/bgm.wav
```

### Step 3: Design `timeline.json` (Modular VO + NO-VO Music-Swell Gaps + CapCut Transitions)
Create `/tmp/blk_work/timeline.json` following these mandatory rules:
1. **Modular VO with Breathing Gaps:** Split narration into **4–5 short punchy VO blocks** (`type: "vo"`) interleaved with **3–4 NO-VO visual showcase breaks** (`type: "music_break"`, `3.0s – 6.5s` each). Never pack wall-to-wall VO for the entire 60 seconds!
2. **Written-out Indonesian numbers/dates for TTS:** Write dates as Indonesian words in `tts_text` (e.g., `"enam belas November sampai tujuh belas Desember dua ribu dua puluh enam"`), while `gemini-transcribe-1` automatically formats clean display subtitles (`16 NOVEMBER – 17 DESEMBER 2026`).
3. **Varied CapCut `xfade` Transitions:** Assign a choreographed `transition` (`fadewhite`, `smoothleft`, `zoomin`, `slideleft`, `wipeleft`, `smoothright`, `hblur`, `wiperight`, `slideright`, `hlwind`, `circleopen`, `dissolve`, `smoothup`) and `trans_dur` (`0.22s–0.38s`) to each clip cut.
4. **Accurate Metadata:** Include exact program title, training period dates, and `@blkmagelang` closing CTA details.

### Step 4: Generate Modular Female Host VO & Dynamic Keyframe Audio Mix
1. Generate segmented Indonesian female host voiceover (`gemini-3.8-flash-tts`, voice `Aoede`) + word-level timestamps (`gemini-transcribe-1`) + clean silence during every `music_break`:
   ```bash
   python3 scripts/generate_modular_vo.py --timeline /tmp/blk_work/timeline.json --brand resources/brand.json --out-dir /tmp/blk_work/vo
   ```
2. Mix VO + YouTube BGM with smooth *dB-domain $C^2$ S-curve* volume automation (`-15.5 dB` ducked under VO with `1.10s` gradual fade-down, smooth `1.35s` swell-up to `-2.0 dB` during every `music_break`, early intro clamping, short-gap bridging, and two-pass linear `-14 LUFS` mastering!):
   ```bash
   python3 scripts/mix_dynamic_audio.py --vo-plan /tmp/blk_work/vo/vo_schedule.json --bgm /tmp/blk_work/bgm.wav --brand resources/brand.json --out /tmp/blk_work/final_audio.mp3
   ```
3. **Mandatory Audio Check:** Listen to `/tmp/blk_work/final_audio.mp3` via `view_file` to verify natural Indonesian presenter intonation, clean NO-VO music swells, and zero clipping.

### Step 5: Render Hijau–Putih Overlays & Assemble Final `xfade` Reels Video
1. Generate the single-pass `ffconcat` overlay stream (Signature Humas DIY Green `“` Quote-Box, context pills, karaoke keyword-pill subtitles that **disappear cleanly during `music_break` windows**, and the Hijau–Putih `@blkmagelang` CTA card):
   ```bash
   python3 scripts/render_overlays.py --timeline /tmp/blk_work/timeline.json --vo-plan /tmp/blk_work/vo/vo_schedule.json --brand resources/brand.json --out-dir /tmp/blk_work/overlays
   ```
2. Render all normalized portrait segments, chain all varied `xfade` transitions with exact frame-accurate offsets, composite overlays + audio, and export `1080×1920`, `30 fps`, `bt709` SDR, `AAC 48 kHz stereo`, `+faststart`:
   ```bash
   python3 scripts/render_reels.py --timeline /tmp/blk_work/timeline.json --clips-meta /tmp/blk_work/clips/meta.json --ov-concat /tmp/blk_work/overlays/ov_stream.ffconcat --audio /tmp/blk_work/final_audio.mp3 --out /home/antigravity/Reels_BLK_Magelang.mp4
   ```

### Step 6: Verify Quality & Upload to Google Drive
1. Run `ffprobe` to verify `1080×1920`, `30 fps`, `bt709` SDR, `AAC 48 kHz stereo`, and exact duration match.
2. Extract a 20-frame verification sheet and inspect it with `view_file` (confirm Quote-Box readability, safe-zone margins, clean subtitle-free `music_break` frames, and `@blkmagelang` CTA card).
3. Upload to the user's Google Drive folder via `gdrive mutate upload <mp4> --parent <DRIVE_FOLDER_ID>` and provide a ready-to-copy Humas Jogja-style caption (`📍/🗓️/🎯` + `#SobatKompeten #BLKMagelang`).
