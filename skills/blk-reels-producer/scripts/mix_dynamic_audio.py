#!/usr/bin/env python3
"""Dynamic keyframe audio mixer: ducks BGM cleanly under VO, swells BGM loud during NO-VO music breaks."""
import argparse
import json
import os
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

SR = 48000


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def bfilt(x, cut, btype="band", order=2):
    nyq = SR * 0.5
    wn = [max(25.0, min(nyq - 100.0, c)) / nyq for c in cut]
    return sosfilt(butter(order, wn, btype=btype, output="sos"), x)


def build_keyframe_envelope(n_samples: int, schedule: list, duck_lin: float, swell_lin: float, ramp_down: float, ramp_up: float):
    """Build smooth cosine-ramped gain curve (swell_lin during NO-VO breaks, duck_lin during VO)."""
    # Start at swell_lin everywhere, then carve smooth cosine dips for each VO block
    vo_mask = np.zeros(n_samples, dtype=np.float32)  # 0.0 = music break (LOUD), 1.0 = VO speaking (DUCKED)

    rd_n = max(1, int(round(ramp_down * SR)))
    ru_n = max(1, int(round(ramp_up * SR)))

    for blk in schedule:
        if blk["type"] != "vo":
            continue
        i_st = max(0, int(round((blk["start"] - 0.06) * SR)))
        i_en = min(n_samples, int(round((blk["end"] + 0.06) * SR)))
        if i_en <= i_st:
            continue

        # Flat 1.0 during VO
        vo_mask[i_st:i_en] = 1.0

        # Smooth cosine ramp-down BEFORE VO starts (0 -> 1)
        r0 = max(0, i_st - rd_n)
        if i_st > r0:
            t = np.linspace(0.0, np.pi, i_st - r0, dtype=np.float32)
            curve = 0.5 * (1.0 - np.cos(t))
            vo_mask[r0:i_st] = np.maximum(vo_mask[r0:i_st], curve)

        # Smooth cosine ramp-up AFTER VO ends (1 -> 0)
        r1 = min(n_samples, i_en + ru_n)
        if r1 > i_en:
            t = np.linspace(0.0, np.pi, r1 - i_en, dtype=np.float32)
            curve = 0.5 * (1.0 + np.cos(t))
            vo_mask[i_en:r1] = np.maximum(vo_mask[i_en:r1], curve)

    gain = swell_lin * (1.0 - vo_mask) + duck_lin * vo_mask
    return gain, vo_mask


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vo-plan", required=True, help="Path to vo_schedule.json")
    ap.add_argument("--bgm", required=True, help="Path to 48kHz stereo BGM WAV")
    ap.add_argument("--brand", required=True, help="Path to brand.json")
    ap.add_argument("--out", required=True, help="Output mastered MP3 path")
    args = ap.parse_args()

    with open(args.vo_plan) as f:
        vp = json.load(f)
    with open(args.brand) as f:
        brand = json.load(f)

    mix_cfg = brand["audio_mix"]
    total_dur = float(vp["total_dur"])
    n_samples = int(round(total_dur * SR))

    # Load VO track
    sr_v, vo_data = wavfile.read(vp["vo_track"])
    assert sr_v == SR
    vo = vo_data.astype(np.float32) / 32768.0
    if len(vo) < n_samples:
        vo = np.pad(vo, ((0, n_samples - len(vo)), (0, 0)))
    vo = vo[:n_samples]

    # Prepare BGM matched exactly to total_dur and pre-normalized to -14 LUFS before ducking/swelling
    bgm_norm = os.path.join(os.path.dirname(os.path.abspath(args.out)), "_bgm_matched.wav")
    fade_out_st = max(0.0, total_dur - 1.1)
    subprocess.run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", args.bgm,
        "-t", f"{total_dur:.3f}",
        "-af", f"loudnorm=I=-14:TP=-1.5:LRA=8,afade=t=in:st=0:d=0.25,afade=t=out:st={fade_out_st:.2f}:d=1.10",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", bgm_norm
    ], check=True, capture_output=True)

    sr_b, bgm_data = wavfile.read(bgm_norm)
    assert sr_b == SR
    bgm = bgm_data.astype(np.float32) / 32768.0
    if len(bgm) < n_samples:
        bgm = np.pad(bgm, ((0, n_samples - len(bgm)), (0, 0)))
    bgm = bgm[:n_samples]

    duck_lin = db_to_lin(float(mix_cfg.get("bgm_duck_db", -16.5)))
    swell_lin = db_to_lin(float(mix_cfg.get("bgm_swell_db", -1.5)))
    ramp_dn = float(mix_cfg.get("ramp_down_sec", 0.30))
    ramp_up = float(mix_cfg.get("ramp_up_sec", 0.40))

    gain, vo_mask = build_keyframe_envelope(n_samples, vp["schedule"], duck_lin, swell_lin, ramp_dn, ramp_up)

    # Apply gentle mid-scoop ONLY while VO is active so music stays full-bodied during NO-VO breaks!
    bgm_mid_l = bfilt(bgm[:, 0], [1200.0, 3800.0], "band", 2)
    bgm_mid_r = bfilt(bgm[:, 1], [1200.0, 3800.0], "band", 2)
    bgm_clean_l = bgm[:, 0] - 0.30 * vo_mask * bgm_mid_l
    bgm_clean_r = bgm[:, 1] - 0.30 * vo_mask * bgm_mid_r

    mix_l = vo[:, 0] * 1.05 + bgm_clean_l * gain
    mix_r = vo[:, 1] * 1.05 + bgm_clean_r * gain

    peak = max(float(np.max(np.abs(mix_l))), float(np.max(np.abs(mix_r))), 1e-6)
    if peak > 0.92:
        mix_l *= 0.92 / peak
        mix_r *= 0.92 / peak

    raw_mix = os.path.join(os.path.dirname(os.path.abspath(args.out)), "_dynamic_mix_raw.wav")
    wavfile.write(raw_mix, SR, (np.stack([mix_l, mix_r], axis=-1) * 32767.0).astype(np.int16))

    target_lufs = mix_cfg.get("target_lufs", -14)
    tp = mix_cfg.get("true_peak_db", -1.0)
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mix,
        "-af", f"alimiter=limit=0.95,loudnorm=I={target_lufs}:TP={tp}:LRA=8",
        "-c:a", "libmp3lame", "-b:a", "256k", args.out
    ], check=True, capture_output=True)
    print(f"SUCCESS! Dynamic keyframe audio mix saved -> {args.out} (duck={mix_cfg['bgm_duck_db']}dB, swell={mix_cfg['bgm_swell_db']}dB)")


if __name__ == "__main__":
    main()
