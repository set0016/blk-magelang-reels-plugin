#!/usr/bin/env python3
"""Download background music from YouTube via yt-dlp (with Drive/local fallback) and trim to peak window."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt


def estimate_bpm(wav_path: str, lo_bpm: float = 75.0, hi_bpm: float = 160.0) -> int:
    """Estimate musical tempo (BPM) via onset-strength autocorrelation (clamped 75-160 BPM)."""
    try:
        sr, data = wavfile.read(wav_path)
        mono = data.mean(axis=1).astype(np.float32) if data.ndim > 1 else data.astype(np.float32)
        if mono.size < sr * 4:
            return 112
        # Limit to first 60s for speed
        mono = mono[: sr * 60]
        peak = float(np.max(np.abs(mono)))
        if peak < 1e-6:
            return 112
        mono /= peak
        # High-pass to emphasize percussion/transients
        sos = butter(2, 120.0 / (sr * 0.5), btype="highpass", output="sos")
        hp = sosfiltfilt(sos, mono)
        hop = max(1, sr // 100)  # 100 Hz envelope
        n_frames = len(hp) // hop
        env = np.sqrt(np.mean(hp[: n_frames * hop].reshape(n_frames, hop) ** 2, axis=1))
        onset = np.maximum(0.0, np.diff(env))
        if onset.size < 200:
            return 112
        onset -= float(np.mean(onset))
        # Autocorrelation via FFT
        n_fft = 1 << int(np.ceil(np.log2(len(onset) * 2)))
        spec = np.fft.rfft(onset, n=n_fft)
        ac = np.fft.irfft(spec * np.conj(spec), n=n_fft)[: len(onset)]
        fps_env = sr / float(hop)
        min_lag = int(round(fps_env * 60.0 / hi_bpm))
        max_lag = min(len(ac) - 1, int(round(fps_env * 60.0 / lo_bpm)))
        if max_lag <= min_lag:
            return 112
        best_lag = min_lag + int(np.argmax(ac[min_lag : max_lag + 1]))
        bpm = fps_env * 60.0 / float(best_lag)
        while bpm < lo_bpm:
            bpm *= 2.0
        while bpm > hi_bpm:
            bpm *= 0.5
        return int(round(bpm))
    except Exception:
        return 112


def find_best_energy_start(wav_path: str, target_dur: float) -> float:
    """Locate the highest-energy/catchiest chorus window of length target_dur."""
    sr, data = wavfile.read(wav_path)
    if data.ndim > 1:
        mono = data.mean(axis=1).astype(np.float32)
    else:
        mono = data.astype(np.float32)
    total_dur = len(mono) / sr
    if total_dur <= target_dur + 2.0:
        return 0.0

    # Compute 0.5s RMS energy windows
    hop = sr // 2
    n_hops = len(mono) // hop
    rms = np.array([
        np.sqrt(np.mean(mono[i * hop:(i + 1) * hop] ** 2))
        for i in range(n_hops)
    ])
    win = max(1, int(round(target_dur * 2)))
    if len(rms) <= win:
        return 0.0

    # Skip first 8% intro if song is long (> 110s) to jump nearer the hook/chorus
    start_hop = int(0.08 * len(rms)) if total_dur > 110 else 0
    best_i, best_score = start_hop, -1.0
    for i in range(start_hop, len(rms) - win):
        score = float(np.mean(rms[i:i + win]))
        if score > best_score:
            best_score = score
            best_i = i
    return round(best_i * 0.5, 2)


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="YouTube / YouTube Music URL")
    src.add_argument("--query", help="YouTube search query (uses ytsearch1:)")
    src.add_argument("--drive-id", help="Fallback Google Drive audio/video file ID")
    src.add_argument("--local-file", help="Fallback local audio/video file path")

    ap.add_argument("--duration", type=float, default=60.0, help="Target output duration in seconds")
    ap.add_argument("--start", type=float, default=None, help="Explicit start offset in seconds (default: auto-peak)")
    ap.add_argument("--cookies", default=None, help="Optional cookies.txt for yt-dlp")
    ap.add_argument("--out", required=True, help="Output 48kHz stereo WAV path")
    args = ap.parse_args()

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    raw_media = os.path.join(out_dir, "_raw_music_src")

    if args.url or args.query:
        yt_dlp_bin = shutil.which("yt-dlp")
        if yt_dlp_bin:
            cmd = [yt_dlp_bin]
        elif importlib.util.find_spec("yt_dlp"):
            cmd = [sys.executable, "-m", "yt_dlp"]
        else:
            raise RuntimeError("yt-dlp is not installed. Run: pip install -U yt-dlp")
        target = args.url if args.url else f"ytsearch1:{args.query}"
        out_tmpl = raw_media + ".%(ext)s"
        cmd += [
            "--no-playlist",
            "--socket-timeout", "20",
            "--retries", "2",
            "-f", "bestaudio[ext=m4a]/bestaudio/best",
            "-x", "--audio-format", "wav",
            "--audio-quality", "0",
            "--output", out_tmpl,
        ]
        if shutil.which("node"):
            cmd += ["--js-runtimes", "node"]
        if args.cookies:
            cmd += ["--cookies", args.cookies]
        cmd.append(target)
        print("Running yt-dlp:", " ".join(cmd), flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(
                f"yt-dlp failed (jika di cloud VM kena HTTP 403, jalankan di PC lokal, "
                f"gunakan --cookies cookies.txt, atau fallback --drive-id / --local-file):\n{r.stderr[-1000:]}"
            )
        src_path = raw_media + ".wav"
    elif args.drive_id:
        src_path = raw_media + "_drive.bin"
        subprocess.run(["gdrive", "readonly", "download", args.drive_id, "--out", src_path], check=True)
    else:
        src_path = args.local_file

    # Convert full source to 48kHz stereo WAV first for accurate peak analysis
    full_wav = os.path.join(out_dir, "_full_48k.wav")
    subprocess.run([
        "ffmpeg", "-y", "-i", src_path,
        "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", full_wav
    ], check=True, capture_output=True)

    full_dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", full_wav
    ], text=True).strip())

    start_sec = args.start if args.start is not None else find_best_energy_start(full_wav, args.duration)
    print(f"Source duration={full_dur:.2f}s | Selected window: start={start_sec:.2f}s, dur={args.duration:.2f}s")

    # Trim (or loop seamlessly if source shorter than target_dur) + clean fade-in/out
    fade_out_st = max(0.0, args.duration - 1.2)
    af = f"afade=t=in:st=0:d=0.30,afade=t=out:st={fade_out_st:.2f}:d=1.20"
    if full_dur < args.duration:
        cmd_trim = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", full_wav,
            "-t", f"{args.duration:.3f}", "-af", af,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", args.out
        ]
    else:
        cmd_trim = [
            "ffmpeg", "-y", "-ss", f"{start_sec:.3f}", "-i", full_wav,
            "-t", f"{args.duration:.3f}", "-af", af,
            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", args.out
        ]
    subprocess.run(cmd_trim, check=True, capture_output=True)
    bpm = estimate_bpm(args.out)
    meta_out = os.path.splitext(args.out)[0] + ".meta.json"
    with open(meta_out, "w", encoding="utf-8") as mf:
        json.dump({
            "source_dur": round(full_dur, 3),
            "start_sec": round(start_sec, 3),
            "duration": round(args.duration, 3),
            "bpm": bpm,
            "out": os.path.abspath(args.out),
        }, mf, indent=2)
    print(f"SUCCESS! Saved trimmed 48kHz stereo BGM -> {args.out} (estimated BPM={bpm}, meta={meta_out})")


if __name__ == "__main__":
    main()
