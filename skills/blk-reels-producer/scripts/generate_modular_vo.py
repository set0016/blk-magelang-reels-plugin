#!/usr/bin/env python3
"""Generate modular Indonesian female presenter VO with NO-VO music-swell gaps (v1.4.0).

Anti-RPM & resilience upgrades:
- Default --brand automatically resolves bundled ../resources/brand.json (Single Source of Truth)
- SHA-256 content-hash disk cache (<out_dir>/vo_cache/) so identical scripts cost 0 API calls
- Persistent client-side sliding-window rate gate (--rpm, default 3 -> >=21.5s spacing)
- Auto-chunking along VO block boundaries for long scripts (> --max-words-per-call, default 220)
- Smart HTTP 429 classifier: sleeps & retries SAME model on per-minute RPM bursts;
  switches immediately to lite model on daily RPD exhaustion
- Optional free local edge-tts fallback (id-ID-GadisNeural) with exact word boundaries
- Auto-retry backoff on gemini-transcribe-1 HTTP 503/500/429 & fixed --reuse-transcript parsing
- Built-in --target-dur calibration (proportionally scales music_break durations to exact target)
"""
import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import numpy as np
from scipy.io import wavfile

SR = 48000


def default_brand_path() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "brand.json"))


def norm_word(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def parse_retry_seconds(body: str) -> float:
    m_ms = re.search(r"retry in\s+(\d+)m(\d+(?:\.\d+)?)s", body, re.I)
    if m_ms:
        return int(m_ms.group(1)) * 60.0 + float(m_ms.group(2))
    m_s = re.search(r"retry in\s+(\d+(?:\.\d+)?)s", body, re.I)
    if m_s:
        return float(m_s.group(1))
    return 0.0


def enforce_rpm_gate(rpm: int, state_files: list):
    """Sliding-window persistent rate gate so Gemini 3.8 TTS never bursts past rpm."""
    if rpm <= 0:
        return
    min_gap = (60.0 / float(rpm)) + 1.5
    window = 62.0
    now = time.time()
    recent = []
    for sf in state_files:
        if os.path.isfile(sf):
            try:
                data = json.load(open(sf, encoding="utf-8"))
                recent.extend(float(t) for t in data if (now - float(t)) < window)
            except Exception:
                pass
    recent = sorted(recent)
    wait = 0.0
    if recent:
        gap_wait = min_gap - (now - recent[-1])
        if gap_wait > wait:
            wait = gap_wait
        if len(recent) >= rpm:
            win_wait = window - (now - recent[-rpm]) + 1.0
            if win_wait > wait:
                wait = win_wait
    if wait > 0.2:
        print(f"[RPM gate {rpm}/min] Waiting {wait:.1f}s before next TTS call...", flush=True)
        time.sleep(wait)
    ts = time.time()
    updated = [t for t in recent if (ts - t) < window] + [ts]
    for sf in state_files:
        try:
            os.makedirs(os.path.dirname(sf), exist_ok=True)
            with open(sf, "w", encoding="utf-8") as f:
                json.dump(updated, f)
        except Exception:
            pass


def call_gemini_tts(text: str, voice: str, style: str, models: list, api_key: str, out_wav: str, rpm: int, state_files: list) -> str:
    last_err = None
    for model in models:
        for attempt in range(1, 4):
            enforce_rpm_gate(rpm, state_files)
            payload = {
                "model": model,
                "input": [{
                    "type": "user_input",
                    "content": [{
                        "type": "text",
                        "text": text,
                        "annotations": [{"type": "speech_metadata", "style": style}],
                    }],
                }],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": voice}]},
            }
            req = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                audio_b64 = None
                for step in data.get("steps", []):
                    if step.get("type") == "model_output":
                        for item in step.get("content", []):
                            if item.get("type") == "audio" and item.get("data"):
                                audio_b64 = item["data"]
                if not audio_b64:
                    raise RuntimeError(f"{model} returned no audio")
                with open(out_wav, "wb") as f:
                    f.write(base64.b64decode(audio_b64))
                print(f"TTS generated via {model} -> {out_wav}", flush=True)
                return model
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")[:400]
                last_err = e
                is_daily = ("per day" in err_body.lower()) or ("rpd" in err_body.lower())
                retry_sec = parse_retry_seconds(err_body)
                print(f"TTS {model} attempt {attempt} HTTP {e.code}: {err_body[:220]}", flush=True)
                if e.code == 429:
                    if is_daily or retry_sec > 75.0:
                        print(f"  -> Daily quota exhausted for {model}; switching to fallback model.", flush=True)
                        break
                    sleep_s = max(21.5, retry_sec + 2.0)
                    print(f"  -> RPM burst limit on {model}; sleeping {sleep_s:.1f}s and retrying SAME model...", flush=True)
                    time.sleep(sleep_s)
                    continue
                if e.code in (500, 503):
                    time.sleep(4.0 * attempt)
                    continue
                raise
    raise RuntimeError(f"All Gemini TTS models failed: {last_err}")


def call_gemini_transcribe(wav_path: str, model: str, vocab: list, api_key: str) -> list:
    mp3_path = wav_path + ".mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", wav_path, "-c:a", "libmp3lame", "-b:a", "192k", mp3_path],
        check=True, capture_output=True,
    )
    with open(mp3_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    payload = {
        "model": model,
        "input": [{"type": "audio", "data": b64, "mime_type": "audio/mp3"}],
        "generation_config": {
            "transcription_config": {
                "mode": {"type": "verbatim", "timestamp_granularities": ["word"]},
                "language_codes": ["id-ID"],
                "custom_vocabulary": vocab,
            }
        },
    }
    for attempt in range(1, 5):
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                tr = json.loads(resp.read().decode("utf-8"))
            return parse_transcript_words(tr)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")[:240]
            print(f"Transcribe attempt {attempt} HTTP {e.code}: {body}", flush=True)
            if e.code in (429, 500, 503) and attempt < 4:
                time.sleep(4.0 * attempt)
                continue
            raise
    return []


def synthesize_edge_tts(text: str, voice: str, out_mp3: str) -> list:
    import edge_tts

    async def _run():
        comm = edge_tts.Communicate(text, voice, rate="+0%", boundary="WordBoundary")
        words = []
        with open(out_mp3, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    st = chunk["offset"] / 10_000_000.0
                    et = st + (chunk["duration"] / 10_000_000.0)
                    words.append({"w": chunk["text"], "st": round(st, 3), "et": round(et, 3)})
        return words

    return asyncio.run(_run())


def parse_transcript_words(tr) -> list:
    # Support both raw Gemini API response dict AND already-flattened vo_words_raw.json list
    if isinstance(tr, list):
        return [{"w": str(x["w"]), "st": float(x["st"]), "et": float(x["et"])} for x in tr if x.get("w")]
    words = []
    for step in tr.get("steps", []):
        if step.get("type") == "model_output":
            for c in step.get("content", []):
                if c.get("type") == "text":
                    txt_b = c["text"].encode("utf-8")
                    for a in c.get("annotations", []):
                        w = txt_b[a["start_index"]:a["end_index"]].decode("utf-8", errors="ignore").strip()
                        st = float(str(a["start_offset"]).rstrip("s"))
                        et = float(str(a["end_offset"]).rstrip("s"))
                        if w:
                            words.append({"w": w, "st": st, "et": et})
    return words


def align_blocks_to_words(vo_blocks: list, words: list) -> list:
    n_w = len(words)
    norm_tr = [norm_word(w["w"]) for w in words]
    starts = [0]
    search_from = 0
    for bi in range(1, len(vo_blocks)):
        b_tokens = [norm_word(t) for t in vo_blocks[bi]["tts_text"].split() if norm_word(t)]
        anchor = b_tokens[:3]
        best_idx = None
        for idx in range(search_from + 2, max(search_from + 3, n_w - 1)):
            if idx >= n_w:
                break
            score = 0
            if anchor and norm_tr[idx] == anchor[0]:
                score += 2
            if len(anchor) > 1 and idx + 1 < n_w and norm_tr[idx + 1] == anchor[1]:
                score += 2
            if len(anchor) > 2 and idx + 2 < n_w and norm_tr[idx + 2] == anchor[2]:
                score += 1
            if score >= 3:
                best_idx = idx
                break
        if best_idx is None:
            best_idx = min(n_w - 1, search_from + max(3, len(vo_blocks[bi - 1]["tts_text"].split()) - 2))
        starts.append(best_idx)
        search_from = best_idx

    ranges = []
    for bi in range(len(vo_blocks)):
        s_i = starts[bi]
        e_i = (starts[bi + 1] - 1) if bi + 1 < len(vo_blocks) else (n_w - 1)
        ranges.append((s_i, max(s_i, e_i)))
    return ranges


def polish_full_vo(in_media: str, out_wav: str):
    subprocess.run([
        "ffmpeg", "-y", "-i", in_media,
        "-af", (
            "aresample=48000,"
            "highpass=f=85,"
            "equalizer=f=220:t=q:w=1.2:g=1.5,"
            "equalizer=f=3200:t=q:w=1.4:g=2.2,"
            "equalizer=f=9500:t=q:w=1.0:g=1.2,"
            "acompressor=threshold=-18dB:ratio=3:attack=8:release=120:makeup=3,"
            "loudnorm=I=-15:TP=-1.5:LRA=6"
        ),
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out_wav,
    ], check=True, capture_output=True)


def chunk_vo_blocks(vo_blocks: list, max_words: int) -> list:
    chunks, cur, cur_w = [], [], 0
    for blk in vo_blocks:
        wc = len(blk["tts_text"].split())
        if cur and (cur_w + wc) > max_words:
            chunks.append(cur)
            cur, cur_w = [blk], wc
        else:
            cur.append(blk)
            cur_w += wc
    if cur:
        chunks.append(cur)
    return chunks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--brand", default=None, help="Optional brand.json (defaults to bundled resources/brand.json)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engine", choices=["auto", "gemini", "edge"], default="auto")
    ap.add_argument("--rpm", type=int, default=None, help="Max Gemini TTS requests per minute (default: 3)")
    ap.add_argument("--max-words-per-call", type=int, default=None, help="Auto-chunk threshold in words (default: 220)")
    ap.add_argument("--no-cache", action="store_true", help="Bypass SHA-256 disk cache")
    ap.add_argument("--no-edge-fallback", action="store_true", help="Do not fall back to edge-tts when Gemini fails")
    ap.add_argument("--target-dur", type=float, default=None, help="Proportionally scale music_break durations to exact target seconds")
    ap.add_argument("--update-timeline", action="store_true", help="Write calibrated break durations back into timeline.json")
    ap.add_argument("--reuse-vo", default=None, help="Optional existing audio file to reuse without calling TTS API")
    ap.add_argument("--reuse-transcript", default=None, help="Optional existing transcript JSON (API dict or flat word list)")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    cache_dir = os.path.join(args.out_dir, "vo_cache")
    os.makedirs(cache_dir, exist_ok=True)
    rate_files = [
        os.path.join(args.out_dir, ".tts_rate_state.json"),
        os.path.join(os.path.expanduser("~"), ".cache", "blk_reels_tts_rate.json"),
    ]

    brand_path = args.brand or default_brand_path()
    with open(args.timeline, encoding="utf-8") as f:
        tl = json.load(f)
    with open(brand_path, encoding="utf-8") as f:
        brand = json.load(f)

    vo_cfg = brand["voiceover"]
    vo_voice = tl.get("vo_voice") or vo_cfg["voice"]
    vo_style = tl.get("vo_style") or vo_cfg["style"]
    rpm = int(args.rpm if args.rpm is not None else vo_cfg.get("rpm_limit", 3))
    max_words = int(args.max_words_per_call if args.max_words_per_call is not None else vo_cfg.get("chunk_max_words", 220))
    edge_voice = vo_cfg.get("edge_tts_voice", "id-ID-GadisNeural")
    vo_blocks = [b for b in tl["blocks"] if b["type"] == "vo"]
    full_script = " ".join(b["tts_text"].strip() for b in vo_blocks)
    vocab = tl.get("custom_vocabulary", [
        brand["greeting"], brand["institution"], brand["social"]["instagram"],
        "BLK", "Kabupaten Magelang", "santri", "bersertifikasi",
    ])

    cache_key = hashlib.sha256(
        json.dumps([full_script, vo_voice, vo_style, vo_cfg["model"], args.engine], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    cached_wav = os.path.join(cache_dir, f"{cache_key}.wav")
    cached_words = os.path.join(cache_dir, f"{cache_key}.words.json")
    pol_full = os.path.join(args.out_dir, "vo_single_polished.wav")

    if args.reuse_vo and args.reuse_transcript:
        polish_full_vo(args.reuse_vo, pol_full)
        with open(args.reuse_transcript, encoding="utf-8") as f:
            words = parse_transcript_words(json.load(f))
        print(f"Reused VO + transcript ({len(words)} words).", flush=True)
    elif (not args.no_cache) and os.path.isfile(cached_wav) and os.path.isfile(cached_words):
        with open(cached_words, encoding="utf-8") as f:
            words = json.load(f)
        if os.path.abspath(cached_wav) != os.path.abspath(pol_full):
            subprocess.run(["ffmpeg", "-y", "-i", cached_wav, "-c", "copy", pol_full], check=True, capture_output=True)
        print(f"[CACHE HIT] Reusing {cache_key} ({len(words)} words, 0 API calls)!", flush=True)
    else:
        api_key = os.environ.get("GEMINI_API_KEY", "")
        use_edge_only = (args.engine == "edge")
        words = None

        if not use_edge_only and api_key:
            models = list(dict.fromkeys([vo_cfg["model"], "gemini-3.8-flash-lite-tts"]))
            chunks = chunk_vo_blocks(vo_blocks, max_words)
            print(f"TTS plan: {len(full_script.split())} words -> {len(chunks)} call(s) (rpm_limit={rpm}, min_gap={60.0/max(1,rpm)+1.5:.1f}s)", flush=True)
            chunk_wavs = []
            try:
                for ci, ch in enumerate(chunks):
                    ch_text = " ".join(b["tts_text"].strip() for b in ch)
                    ch_raw = os.path.join(args.out_dir, f"vo_chunk_{ci:02d}_raw.wav")
                    ch_pol = os.path.join(args.out_dir, f"vo_chunk_{ci:02d}_pol.wav")
                    call_gemini_tts(ch_text, vo_voice, vo_style, models, api_key, ch_raw, rpm, rate_files)
                    polish_full_vo(ch_raw, ch_pol)
                    chunk_wavs.append(ch_pol)

                if len(chunk_wavs) == 1:
                    subprocess.run(["ffmpeg", "-y", "-i", chunk_wavs[0], "-c", "copy", pol_full], check=True, capture_output=True)
                else:
                    # Concatenate chunks cleanly with 0.25s silence between calls
                    gap = np.zeros((int(0.25 * SR), 2), dtype=np.float32)
                    pieces = []
                    for ci, cw in enumerate(chunk_wavs):
                        sr_c, data_c = wavfile.read(cw)
                        arr = data_c.astype(np.float32) / 32768.0
                        if ci > 0:
                            pieces.append(gap)
                        pieces.append(arr)
                    joined = np.concatenate(pieces, axis=0)
                    wavfile.write(pol_full, SR, (np.clip(joined, -0.99, 0.99) * 32767.0).astype(np.int16))

                words = call_gemini_transcribe(pol_full, vo_cfg["transcribe_model"], vocab, api_key)
                with open(os.path.join(args.out_dir, "vo_words_raw.json"), "w", encoding="utf-8") as f:
                    json.dump(words, f, indent=2, ensure_ascii=False)
            except Exception as e:
                if args.engine == "gemini" or args.no_edge_fallback:
                    raise
                print(f"[WARN] Gemini TTS/Transcribe failed ({e}); falling back to free local edge-tts ({edge_voice})...", flush=True)
                words = None

        if words is None:
            if not api_key and args.engine == "gemini":
                raise RuntimeError("GEMINI_API_KEY environment variable is required for --engine gemini")
            print(f"Synthesizing via local edge-tts ({edge_voice})...", flush=True)
            edge_mp3 = os.path.join(args.out_dir, "vo_edge_raw.mp3")
            words = synthesize_edge_tts(full_script, edge_voice, edge_mp3)
            polish_full_vo(edge_mp3, pol_full)
            with open(os.path.join(args.out_dir, "vo_words_raw.json"), "w", encoding="utf-8") as f:
                json.dump(words, f, indent=2, ensure_ascii=False)

        # Save to content-hash cache
        subprocess.run(["ffmpeg", "-y", "-i", pol_full, "-c", "copy", cached_wav], check=True, capture_output=True)
        with open(cached_words, "w", encoding="utf-8") as f:
            json.dump(words, f, indent=2, ensure_ascii=False)

    sr_v, full_audio = wavfile.read(pol_full)
    assert sr_v == SR
    full_f = full_audio.astype(np.float32) / 32768.0
    full_dur = len(full_f) / SR

    ranges = align_blocks_to_words(vo_blocks, words)
    block_slices = {}
    vo_total_with_pauses = float(tl.get("lead_in_sec", 0.25))
    for bi, (s_i, e_i) in enumerate(ranges):
        w_start = words[s_i]["st"]
        w_end = words[e_i]["et"]
        prev_end = words[s_i - 1]["et"] if s_i > 0 else 0.0
        next_start = words[e_i + 1]["st"] if e_i + 1 < len(words) else full_dur
        cut_st = max(prev_end, w_start - min(0.08, 0.4 * max(0.0, w_start - prev_end)))
        cut_en = min(next_start, w_end + min(0.14, 0.45 * max(0.0, next_start - w_end)))
        bid = vo_blocks[bi]["id"]
        block_slices[bid] = {
            "cut_st": cut_st,
            "cut_en": cut_en,
            "words": words[s_i:e_i + 1],
        }
        vo_total_with_pauses += (cut_en - cut_st) + float(vo_blocks[bi].get("post_pause_sec", 0.12))

    # Optional exact --target-dur calibration (scales music_break durations proportionally)
    if args.target_dur is not None:
        brk_blocks = [b for b in tl["blocks"] if b["type"] == "music_break"]
        avail = float(args.target_dur) - vo_total_with_pauses
        if not brk_blocks:
            raise RuntimeError("--target-dur requires at least one music_break block")
        if avail <= len(brk_blocks) * 1.2:
            raise RuntimeError(f"--target-dur={args.target_dur}s too short for VO ({vo_total_with_pauses:.2f}s)")
        orig_sum = sum(float(b["dur"]) for b in brk_blocks)
        scale = avail / max(0.01, orig_sum)
        acc = 0.0
        for i, b in enumerate(brk_blocks):
            if i < len(brk_blocks) - 1:
                b["dur"] = round(float(b["dur"]) * scale, 2)
                acc += b["dur"]
            else:
                b["dur"] = round(avail - acc, 3)
        print(f"Calibrated {len(brk_blocks)} music breaks (scale={scale:.4f}) -> target_dur={args.target_dur:.3f}s", flush=True)

    cursor = float(tl.get("lead_in_sec", 0.25))
    schedule = []
    all_words = []
    placements = []

    for idx, blk in enumerate(tl["blocks"]):
        bid = blk.get("id", f"blk_{idx:02d}")
        if blk["type"] == "music_break":
            dur = float(blk["dur"])
            schedule.append({
                "id": bid,
                "type": "music_break",
                "start": round(cursor, 3),
                "end": round(cursor + dur, 3),
                "dur": round(dur, 3),
                "label": blk.get("label", ""),
            })
            print(f"[{bid:14s}] MUSIC BREAK (NO VO) {cursor:5.2f}s -> {cursor + dur:5.2f}s ({dur:.2f}s)", flush=True)
            cursor += dur
        elif blk["type"] == "vo":
            sl = block_slices[bid]
            seg_dur = sl["cut_en"] - sl["cut_st"]
            t_start = cursor
            t_end = cursor + seg_dur
            for wd in sl["words"]:
                all_words.append({
                    "w": wd["w"],
                    "st": round(t_start + (wd["st"] - sl["cut_st"]), 3),
                    "et": round(t_start + (wd["et"] - sl["cut_st"]), 3),
                    "block_id": bid,
                })
            schedule.append({
                "id": bid,
                "type": "vo",
                "start": round(t_start, 3),
                "end": round(t_end, 3),
                "dur": round(seg_dur, 3),
            })
            placements.append((t_start, sl["cut_st"], sl["cut_en"]))
            print(f"[{bid:14s}] VO PRESENTER        {t_start:5.2f}s -> {t_end:5.2f}s ({seg_dur:.2f}s, {len(sl['words'])} words)", flush=True)
            cursor = t_end + float(blk.get("post_pause_sec", 0.12))

    total_dur = round(cursor, 3)
    if args.target_dur is not None:
        drift = float(args.target_dur) - total_dur
        if abs(drift) > 0.0005 and schedule[-1]["type"] == "music_break":
            schedule[-1]["end"] = round(schedule[-1]["end"] + drift, 3)
            schedule[-1]["dur"] = round(schedule[-1]["dur"] + drift, 3)
            tl["blocks"][-1]["dur"] = schedule[-1]["dur"]
        total_dur = round(float(args.target_dur), 3)

    if args.update_timeline:
        with open(args.timeline, "w", encoding="utf-8") as f:
            json.dump(tl, f, indent=2, ensure_ascii=False)

    n_samples = int(round(total_dur * SR))
    out_buf = np.zeros((n_samples, 2), dtype=np.float32)

    fade_n = int(0.035 * SR)
    fade_in_win = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade_n, dtype=np.float32)))[:, None]
    fade_out_win = fade_in_win[::-1]
    for t_dst, c_st, c_en in placements:
        s0 = max(0, int(round(c_st * SR)))
        s1 = min(len(full_f), int(round(c_en * SR)))
        chunk = full_f[s0:s1].copy()
        if len(chunk) > 2 * fade_n:
            chunk[:fade_n] *= fade_in_win
            chunk[-fade_n:] *= fade_out_win
        d0 = int(round(t_dst * SR))
        L = min(len(chunk), n_samples - d0)
        if L > 0:
            out_buf[d0:d0 + L] += chunk[:L]

    vo_track = os.path.join(args.out_dir, "vo_track.wav")
    wavfile.write(vo_track, SR, (np.clip(out_buf, -0.99, 0.99) * 32767.0).astype(np.int16))

    sched_path = os.path.join(args.out_dir, "vo_schedule.json")
    with open(sched_path, "w", encoding="utf-8") as f:
        json.dump({
            "total_dur": total_dur,
            "vo_track": vo_track,
            "schedule": schedule,
            "words": all_words,
        }, f, indent=2, ensure_ascii=False)

    vo_tot = sum(b["dur"] for b in schedule if b["type"] == "vo")
    brk_tot = sum(b["dur"] for b in schedule if b["type"] == "music_break")
    print(f"DONE! Total={total_dur:.3f}s (VO={vo_tot:.2f}s | NO-VO Music Breaks={brk_tot:.2f}s) -> {sched_path}")


if __name__ == "__main__":
    main()
