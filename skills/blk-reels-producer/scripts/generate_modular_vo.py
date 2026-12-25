#!/usr/bin/env python3
"""
Generate modular Indonesian female presenter VO with intentional NO-VO music-swell gaps.
Uses a SINGLE Gemini TTS call (auto-fallback flash -> flash-lite on 429) + Gemini Transcribe
word-level timestamps, then cleanly slices at sentence boundaries to insert true silent
music_break windows (saving 5x API quota and guaranteeing seamless voice consistency).
"""
import argparse
import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
import numpy as np
from scipy.io import wavfile

SR = 48000


def call_gemini_tts(text: str, voice: str, style: str, models: list, api_key: str, out_wav: str) -> str:
    last_err = None
    for model in models:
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
            print(f"TTS generated successfully using {model} -> {out_wav}", flush=True)
            return model
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")[:300]
            print(f"TTS model {model} returned HTTP {e.code}: {err_body}", flush=True)
            last_err = e
            if e.code in (429, 503):
                continue
            raise
    raise RuntimeError(f"All TTS models failed: {last_err}")


def call_gemini_transcribe(wav_path: str, model: str, vocab: list, api_key: str) -> list:
    mp3_path = wav_path + ".mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", wav_path, "-c:a", "libmp3lame", "-b:a", "192k", mp3_path],
        check=True, capture_output=True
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
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        tr = json.loads(resp.read().decode("utf-8"))
    return parse_transcript_words(tr)


def parse_transcript_words(tr: dict) -> list:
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


def norm_word(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def align_blocks_to_words(vo_blocks: list, words: list) -> list:
    """Align each VO block to its exact [start_word_idx, end_word_idx] slice in transcribed words."""
    n_w = len(words)
    norm_tr = [norm_word(w["w"]) for w in words]
    # Anchor each block's starting word by fuzzy-matching its first 2-3 words sequentially
    starts = [0]
    search_from = 0
    for bi in range(1, len(vo_blocks)):
        b_tokens = [norm_word(t) for t in vo_blocks[bi]["tts_text"].split() if norm_word(t)]
        # Match first 2 tokens (ignoring digits written as words)
        anchor = b_tokens[:3]
        best_idx = None
        for idx in range(search_from + 2, n_w - 1):
            score = 0
            if norm_tr[idx] == anchor[0]:
                score += 2
            if len(anchor) > 1 and idx + 1 < n_w and norm_tr[idx + 1] == anchor[1]:
                score += 2
            if len(anchor) > 2 and idx + 2 < n_w and norm_tr[idx + 2] == anchor[2]:
                score += 1
            if score >= 3:
                best_idx = idx
                break
        if best_idx is None:
            # Fallback proportional split
            best_idx = min(n_w - 1, search_from + max(3, len(vo_blocks[bi - 1]["tts_text"].split()) - 2))
        starts.append(best_idx)
        search_from = best_idx

    ranges = []
    for bi in range(len(vo_blocks)):
        s_i = starts[bi]
        e_i = (starts[bi + 1] - 1) if bi + 1 < len(vo_blocks) else (n_w - 1)
        ranges.append((s_i, max(s_i, e_i)))
    return ranges


def polish_full_vo(in_wav: str, out_wav: str):
    subprocess.run([
        "ffmpeg", "-y", "-i", in_wav,
        "-af", (
            "aresample=48000,"
            "highpass=f=85,"
            "equalizer=f=220:t=q:w=1.2:g=1.5,"
            "equalizer=f=3200:t=q:w=1.4:g=2.2,"
            "equalizer=f=9500:t=q:w=1.0:g=1.2,"
            "acompressor=threshold=-18dB:ratio=3:attack=8:release=120:makeup=3,"
            "loudnorm=I=-15:TP=-1.5:LRA=6"
        ),
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out_wav
    ], check=True, capture_output=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--brand", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--reuse-vo", default=None, help="Optional existing WAV to slice without calling TTS API")
    ap.add_argument("--reuse-transcript", default=None, help="Optional existing transcript JSON")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.timeline) as f:
        tl = json.load(f)
    with open(args.brand) as f:
        brand = json.load(f)

    vo_cfg = brand["voiceover"]
    vo_blocks = [b for b in tl["blocks"] if b["type"] == "vo"]
    full_script = " ".join(b["tts_text"].strip() for b in vo_blocks)

    raw_full = os.path.join(args.out_dir, "vo_single_raw.wav")
    pol_full = os.path.join(args.out_dir, "vo_single_polished.wav")

    if args.reuse_vo and args.reuse_transcript:
        polish_full_vo(args.reuse_vo, pol_full)
        with open(args.reuse_transcript) as f:
            words = parse_transcript_words(json.load(f))
    else:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is required")
        models = [vo_cfg["model"], "gemini-3.8-flash-lite-tts"]
        # Deduplicate while preserving order
        models = list(dict.fromkeys(models))
        call_gemini_tts(full_script, vo_cfg["voice"], vo_cfg["style"], models, api_key, raw_full)
        polish_full_vo(raw_full, pol_full)
        vocab = tl.get("custom_vocabulary", [
            brand["greeting"], brand["institution"], brand["social"]["instagram"],
            "BLK", "Kabupaten Magelang", "fabrikasi", "menggerinda", "bersertifikasi"
        ])
        words = call_gemini_transcribe(pol_full, vo_cfg["transcribe_model"], vocab, api_key)
        with open(os.path.join(args.out_dir, "vo_words_raw.json"), "w") as f:
            json.dump(words, f, indent=2, ensure_ascii=False)

    sr_v, full_audio = wavfile.read(pol_full)
    assert sr_v == SR
    full_f = full_audio.astype(np.float32) / 32768.0
    full_dur = len(full_f) / SR

    # Align each VO block to exact word range in single recording
    ranges = align_blocks_to_words(vo_blocks, words)
    block_slices = {}
    for bi, (s_i, e_i) in enumerate(ranges):
        w_start = words[s_i]["st"]
        w_end = words[e_i]["et"]
        # Add tiny clean natural breath padding without bleeding into adjacent block
        prev_end = words[s_i - 1]["et"] if s_i > 0 else 0.0
        next_start = words[e_i + 1]["st"] if e_i + 1 < len(words) else full_dur
        cut_st = max(prev_end, w_start - min(0.08, 0.4 * max(0.0, w_start - prev_end)))
        cut_en = min(next_start, w_end + min(0.14, 0.45 * max(0.0, next_start - w_end)))
        block_slices[vo_blocks[bi]["id"]] = {
            "cut_st": cut_st,
            "cut_en": cut_en,
            "words": words[s_i:e_i + 1],
        }

    # Assemble timeline with explicit NO-VO silent music_break windows!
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
    n_samples = int(round(total_dur * SR))
    out_buf = np.zeros((n_samples, 2), dtype=np.float32)

    fade_n = int(0.035 * SR)  # 35ms smooth half-cosine micro-fade on slice edges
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
    with open(sched_path, "w") as f:
        json.dump({
            "total_dur": total_dur,
            "vo_track": vo_track,
            "schedule": schedule,
            "words": all_words,
        }, f, indent=2, ensure_ascii=False)

    vo_tot = sum(b["dur"] for b in schedule if b["type"] == "vo")
    brk_tot = sum(b["dur"] for b in schedule if b["type"] == "music_break")
    print(f"DONE! Total={total_dur:.2f}s (VO={vo_tot:.2f}s | NO-VO Music Breaks={brk_tot:.2f}s) -> {sched_path}")


if __name__ == "__main__":
    main()
