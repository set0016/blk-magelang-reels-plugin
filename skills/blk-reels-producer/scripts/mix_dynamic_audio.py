#!/usr/bin/env python3
"""Dynamic keyframe audio mixer: smooth dB-domain C2 S-curve ducking under VO, gradual swell during NO-VO breaks, and two-pass linear loudnorm mastering."""
import argparse
import json
import os
import re
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

SR = 48000


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def smootherstep(x: np.ndarray) -> np.ndarray:
    """C2-continuous S-curve (zero slope & curvature at both ramp endpoints)."""
    xc = np.clip(x, 0.0, 1.0)
    return xc * xc * xc * (xc * (xc * 6.0 - 15.0) + 10.0)


def bfilt(x, cut, btype="band", order=2):
    nyq = SR * 0.5
    wn = [max(25.0, min(nyq - 100.0, c)) / nyq for c in cut]
    return sosfilt(butter(order, wn, btype=btype, output="sos"), x)


def build_keyframe_envelope(
    n_samples: int,
    schedule: list,
    duck_db: float,
    swell_db: float,
    ramp_down: float,
    ramp_up: float,
    pre_duck: float = 0.14,
    post_hold: float = 0.18,
    min_swell_gap: float = 1.80,
):
    """Build perceptually smooth dB-domain C2 S-curve envelope (swell_db during NO-VO breaks, duck_db during VO)."""
    # 1. Collect sorted VO intervals
    vo_intervals = sorted(
        (float(blk["start"]), float(blk["end"]))
        for blk in schedule
        if blk.get("type") == "vo" and float(blk["end"]) > float(blk["start"])
    )

    # 2. Merge adjacent VO intervals whose gap is too short for a meaningful swell (avoids micro-pumping)
    merged = []
    for st, en in vo_intervals:
        if merged and (st - merged[-1][1]) < min_swell_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], en))
        else:
            merged.append((st, en))

    rd_n = max(1, int(round(ramp_down * SR)))
    ru_n = max(1, int(round(ramp_up * SR)))
    vo_mask = np.zeros(n_samples, dtype=np.float32)  # 0.0 = music break (LOUD), 1.0 = VO active (DUCKED)

    for idx, (st, en) in enumerate(merged):
        # 3. Clamp early intro VO to start ducked at t=0.0 so music never blasts and slams down on frame 1
        if idx == 0 and st <= (ramp_down + pre_duck + 0.15):
            i_st = 0
        else:
            i_st = max(0, int(round((st - pre_duck) * SR)))
        i_en = min(n_samples, int(round((en + post_hold) * SR)))
        if i_en <= i_st:
            continue

        w_mask = np.zeros(n_samples, dtype=np.float32)
        w_mask[i_st:i_en] = 1.0

        # Smooth C2 ramp-down BEFORE VO starts (0 -> 1)
        r0 = max(0, i_st - rd_n)
        if i_st > r0:
            t = np.linspace(0.0, 1.0, i_st - r0, dtype=np.float32)
            w_mask[r0:i_st] = smootherstep(t)

        # Smooth C2 ramp-up AFTER VO ends (1 -> 0)
        r1 = min(n_samples, i_en + ru_n)
        if r1 > i_en:
            t = np.linspace(0.0, 1.0, r1 - i_en, dtype=np.float32)
            w_mask[i_en:r1] = 1.0 - smootherstep(t)

        # Smooth probabilistic-OR blend (avoids V-kink where adjacent ramps overlap)
        vo_mask = 1.0 - (1.0 - vo_mask) * (1.0 - w_mask)

    # Interpolate in perceptual decibel space, then convert to linear amplitude
    gain_db = swell_db * (1.0 - vo_mask) + duck_db * vo_mask
    gain = (10.0 ** (gain_db / 20.0)).astype(np.float32)
    return gain, vo_mask, gain_db


def master_with_linear_loudnorm(raw_wav: str, out_mp3: str, target_lufs: float, tp: float):
    """Master audio using two-pass linear loudnorm so dynamic AGC never fights intentional duck/swell curves."""
    pass1_af = f"alimiter=limit=0.95,loudnorm=I={target_lufs}:TP={tp}:LRA=11:print_format=json"
    p1 = subprocess.run(
        ["ffmpeg", "-y", "-i", raw_wav, "-af", pass1_af, "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    metrics = None
    if p1.returncode == 0:
        # loudnorm prints JSON at the end of stderr
        match = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p1.stderr)
        if match:
            try:
                metrics = json.loads(match.group(0))
            except json.JSONDecodeError:
                metrics = None

    if metrics and all(k in metrics for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")):
        pass2_af = (
            "alimiter=limit=0.95,"
            f"loudnorm=I={target_lufs}:TP={tp}:LRA=11"
            f":measured_I={metrics['input_i']}"
            f":measured_TP={metrics['input_tp']}"
            f":measured_LRA={metrics['input_lra']}"
            f":measured_thresh={metrics['input_thresh']}"
            f":offset={metrics['target_offset']}"
            ":linear=true:print_format=summary"
        )
        p2 = subprocess.run(
            ["ffmpeg", "-y", "-i", raw_wav, "-af", pass2_af, "-c:a", "libmp3lame", "-b:a", "256k", out_mp3],
            capture_output=True,
            text=True,
        )
        if p2.returncode == 0:
            return "two-pass-linear"

    # Safe fallback to single-pass with wider LRA=11 if JSON parsing or linear pass fails
    fallback_af = f"alimiter=limit=0.95,loudnorm=I={target_lufs}:TP={tp}:LRA=11"
    subprocess.run(
        ["ffmpeg", "-y", "-i", raw_wav, "-af", fallback_af, "-c:a", "libmp3lame", "-b:a", "256k", out_mp3],
        check=True,
        capture_output=True,
    )
    return "single-pass-fallback"


def make_transition_sfx(kind: str = "whoosh", dur: float = 0.18, sr: int = SR, db: float = -22.0) -> np.ndarray:
    """Procedural varied broadcast SFX (whoosh, shimmer, sub_hit) with zero external files."""
    if kind == "shimmer":
        # Bright airy sparkle riser for entering music_break
        d_s = max(dur, 0.24)
        n = max(1, int(round(d_s * sr)))
        rng = np.random.default_rng(19)
        t = np.linspace(0.0, d_s, n, dtype=np.float32)
        env = np.maximum(0.0, np.sin(np.linspace(0.0, np.pi, n, dtype=np.float32))) ** 1.35
        nl = bfilt(rng.normal(0.0, 1.0, n).astype(np.float32), [2400.0, 7200.0], "band", 2)
        nr = bfilt(rng.normal(0.0, 1.0, n).astype(np.float32), [2600.0, 7500.0], "band", 2)
        chime = 0.32 * (np.sin(2.0 * np.pi * 1046.5 * t) + 0.5 * np.sin(2.0 * np.pi * 1568.0 * t)) * env
        s_l = (nl * env * 0.75) + chime
        s_r = (nr * env * 0.75) + chime * 0.92
    elif kind == "sub_hit":
        # Warm soft low-end broadcast hit for major section/CTA arrival
        d_h = max(dur, 0.28)
        n = max(1, int(round(d_h * sr)))
        t = np.linspace(0.0, d_h, n, dtype=np.float32)
        freq = 115.0 * np.exp(-t * 5.2) + 42.0
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        env = np.minimum(1.0, t / 0.015) * np.exp(-t * 9.0)
        tone = np.sin(phase) * env
        s_l = tone
        s_r = tone
    else:
        # Classic airy broadcast whoosh sweep
        n = max(1, int(round(dur * sr)))
        rng = np.random.default_rng(7)
        noise_l = rng.normal(0.0, 1.0, n).astype(np.float32)
        noise_r = rng.normal(0.0, 1.0, n).astype(np.float32)
        env = np.maximum(0.0, np.sin(np.linspace(0.0, np.pi, n, dtype=np.float32))) ** 1.6
        t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        low_l = bfilt(noise_l, [280.0, 1100.0], "band", 2)
        low_r = bfilt(noise_r, [280.0, 1100.0], "band", 2)
        hi_l = bfilt(noise_l, [900.0, 3200.0], "band", 2)
        hi_r = bfilt(noise_r, [900.0, 3200.0], "band", 2)
        s_l = ((1.0 - t) * low_l + t * hi_l) * env
        s_r = ((1.0 - t) * low_r + t * hi_r) * env
    peak = max(float(np.max(np.abs(s_l))), float(np.max(np.abs(s_r))), 1e-6)
    amp = db_to_lin(db)
    return np.stack([s_l / peak * amp, s_r / peak * amp], axis=-1)


def make_whoosh_sfx(dur: float = 0.18, sr: int = SR, db: float = -22.0) -> np.ndarray:
    return make_transition_sfx("whoosh", dur, sr, db)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vo-plan", required=True, help="Path to vo_schedule.json")
    ap.add_argument("--bgm", required=True, help="Path to 48kHz stereo BGM WAV")
    ap.add_argument("--brand", default=None, help="Optional brand.json (defaults to bundled resources/brand.json)")
    ap.add_argument("--out", required=True, help="Output mastered MP3 path")
    ap.add_argument("--vocal-bgm", action="store_true", help="Preset for vocal songs: deeper duck (-17.5dB) & stronger mid-scoop during VO")
    ap.add_argument("--transition-sfx", action="store_true", help="Add subtle varied SFX (whoosh/shimmer/sub_hit) at block transitions")
    ap.add_argument("--timeline", default=None, help="Optional timeline.json for transition-aware SFX")
    ap.add_argument("--nat-audio", default=None, help="Optional extracted ambient/nat-sound 48kHz stereo WAV")
    ap.add_argument("--ramp-down", type=float, default=None, help="Override fade-down duration before VO (sec)")
    ap.add_argument("--ramp-up", type=float, default=None, help="Override swell-up duration after VO (sec)")
    ap.add_argument("--duck-db", type=float, default=None, help="Override BGM level under VO (dB)")
    ap.add_argument("--swell-db", type=float, default=None, help="Override BGM level during NO-VO breaks (dB)")
    args = ap.parse_args()

    default_brand = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "brand.json"))
    with open(args.vo_plan, encoding="utf-8") as f:
        vp = json.load(f)
    with open(args.brand or default_brand, encoding="utf-8") as f:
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

    fade_in = float(mix_cfg.get("fade_in_sec", 0.65))
    fade_out = float(mix_cfg.get("fade_out_sec", 1.60))

    # Prepare BGM matched exactly to total_dur and pre-normalized to -14 LUFS before ducking/swelling
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    bgm_norm = os.path.join(out_dir, "_bgm_matched.wav")
    fade_out_st = max(0.0, total_dur - fade_out)
    subprocess.run([
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", args.bgm,
        "-t", f"{total_dur:.3f}",
        "-af", (
            "loudnorm=I=-14:TP=-1.5:LRA=11,"
            f"afade=t=in:st=0:d={fade_in:.2f}:curve=hsin,"
            f"afade=t=out:st={fade_out_st:.2f}:d={fade_out:.2f}:curve=hsin"
        ),
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", bgm_norm
    ], check=True, capture_output=True)

    sr_b, bgm_data = wavfile.read(bgm_norm)
    assert sr_b == SR
    bgm = bgm_data.astype(np.float32) / 32768.0
    if len(bgm) < n_samples:
        bgm = np.pad(bgm, ((0, n_samples - len(bgm)), (0, 0)))
    bgm = bgm[:n_samples]

    base_duck = float(mix_cfg.get("vocal_bgm_duck_db", -17.5)) if args.vocal_bgm else float(mix_cfg.get("bgm_duck_db", -15.5))
    mid_scoop = float(mix_cfg.get("vocal_bgm_mid_scoop", 0.45)) if args.vocal_bgm else 0.30
    duck_db = float(args.duck_db if args.duck_db is not None else base_duck)
    swell_db = float(args.swell_db if args.swell_db is not None else mix_cfg.get("bgm_swell_db", -2.0))
    ramp_dn = float(args.ramp_down if args.ramp_down is not None else mix_cfg.get("ramp_down_sec", 1.10))
    ramp_up = float(args.ramp_up if args.ramp_up is not None else mix_cfg.get("ramp_up_sec", 1.35))
    pre_duck = float(mix_cfg.get("pre_duck_sec", 0.14))
    post_hold = float(mix_cfg.get("post_hold_sec", 0.18))
    min_swell_gap = float(mix_cfg.get("min_swell_gap_sec", 1.80))

    gain, vo_mask, gain_db = build_keyframe_envelope(
        n_samples, vp["schedule"], duck_db, swell_db, ramp_dn, ramp_up,
        pre_duck=pre_duck, post_hold=post_hold, min_swell_gap=min_swell_gap,
    )

    # Apply gentle mid-scoop ONLY while VO is active so music stays full-bodied during NO-VO breaks
    bgm_mid_l = bfilt(bgm[:, 0], [1200.0, 3800.0], "band", 2)
    bgm_mid_r = bfilt(bgm[:, 1], [1200.0, 3800.0], "band", 2)
    bgm_clean_l = bgm[:, 0] - mid_scoop * vo_mask * bgm_mid_l
    bgm_clean_r = bgm[:, 1] - mid_scoop * vo_mask * bgm_mid_r

    mix_l = vo[:, 0] * 1.05 + bgm_clean_l * gain
    mix_r = vo[:, 1] * 1.05 + bgm_clean_r * gain

    nat_used = False
    if args.nat_audio and os.path.isfile(args.nat_audio):
        sr_n, nat_data = wavfile.read(args.nat_audio)
        if sr_n == SR and nat_data.size > 0:
            nat = nat_data.astype(np.float32) / 32768.0
            if nat.ndim == 1:
                nat = np.stack([nat, nat], axis=-1)
            if len(nat) < n_samples:
                nat = np.pad(nat, ((0, n_samples - len(nat)), (0, 0)))
            nat = nat[:n_samples]
            # Keep natural ambient sound crisp during music_break and ducked -8 dB under VO
            nat_env = (1.0 - vo_mask) * 1.0 + vo_mask * db_to_lin(-8.0)
            mix_l += nat[:, 0] * nat_env
            mix_r += nat[:, 1] * nat_env
            nat_used = True

    sfx_count = 0
    sfx_types = {}
    if args.transition_sfx:
        sfx_db = float(mix_cfg.get("transition_sfx_db", -22.0))
        sfx_dur = float(mix_cfg.get("transition_sfx_dur", 0.18))
        sfx_bank = {
            "whoosh": make_transition_sfx("whoosh", sfx_dur, SR, sfx_db),
            "shimmer": make_transition_sfx("shimmer", max(sfx_dur, 0.24), SR, sfx_db - 1.5),
            "sub_hit": make_transition_sfx("sub_hit", max(sfx_dur, 0.28), SR, sfx_db + 1.0),
        }
        sched = vp.get("schedule", [])
        for i in range(1, len(sched)):
            prev_b, cur_b = sched[i - 1], sched[i]
            if prev_b.get("type") != cur_b.get("type") or cur_b.get("id") == "cta":
                if cur_b.get("id") == "cta":
                    kind = "sub_hit"
                elif cur_b.get("type") == "music_break":
                    kind = "shimmer"
                else:
                    kind = "whoosh"
                sfx_arr = sfx_bank[kind]
                t_hit = float(cur_b["start"]) - (len(sfx_arr) / float(SR)) * 0.45
                if 0.5 <= t_hit <= (total_dur - 1.0):
                    s0 = int(round(t_hit * SR))
                    L = min(len(sfx_arr), n_samples - s0)
                    if L > 0:
                        mix_l[s0:s0 + L] += sfx_arr[:L, 0]
                        mix_r[s0:s0 + L] += sfx_arr[:L, 1]
                        sfx_count += 1
                        sfx_types[kind] = sfx_types.get(kind, 0) + 1

    peak = max(float(np.max(np.abs(mix_l))), float(np.max(np.abs(mix_r))), 1e-6)
    if peak > 0.92:
        mix_l *= 0.92 / peak
        mix_r *= 0.92 / peak

    raw_mix = os.path.join(out_dir, "_dynamic_mix_raw.wav")
    wavfile.write(raw_mix, SR, (np.stack([mix_l, mix_r], axis=-1) * 32767.0).astype(np.int16))

    target_lufs = mix_cfg.get("target_lufs", -14)
    tp = mix_cfg.get("true_peak_db", -1.0)
    mode = master_with_linear_loudnorm(raw_mix, args.out, target_lufs, tp)
    max_slope = float(np.max(np.abs(np.diff(gain_db))) * SR) if len(gain_db) > 1 else 0.0
    print(
        f"SUCCESS! Smooth audio mix saved -> {args.out} "
        f"(vocal_bgm={args.vocal_bgm}, nat_audio={nat_used}, sfx={sfx_count}{sfx_types}, duck={duck_db}dB, mid_scoop={mid_scoop:.2f}, swell={swell_db}dB, "
        f"ramp_down={ramp_dn:.2f}s, ramp_up={ramp_up:.2f}s, dB-domain S-curve, max_slope={max_slope:.1f}dB/s, loudnorm={mode})"
    )


if __name__ == "__main__":
    main()
