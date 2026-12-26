#!/usr/bin/env python3
"""Render 1080x1920 Reels video (60 fps final / 30 fps draft, bt709 SDR) — v1.10.0.

Key upgrades:
- Smart Editorial Transition Choreographer across 30+ curated FFmpeg xfade transitions
  (smooth*, cover*, reveal*, zoomin, hblur, *wind, diag*, vertopen/horzopen, slide*,
  fadefast, fadewhite, fadeblack, plus straight "cut"), enforcing zero back-to-back family
  repeats and auto-diversifying legacy monotonous slide/wipe-only timelines (--strict-transitions opt-out)
- Zero "jedut-jedut" (beat-pump/zoom-kick completely removed from video clips)
- Authentic cinematic motion modes: FPS-aware slowmo (0.62x @ >=48fps / 0.80x @ <48fps),
  fast/speedup (1.40x), static, smooth push-in (in), smooth pull-out (out), plus custom
  per-clip "speed" (0.50x-2.00x) auto-clamped to source duration (legacy break_in/break_pulse
  map cleanly to slowmo/fast)
- Full NVIDIA GPU offload: CUDA decode (-hwaccel cuda) across Stage A, B, and Stage C +
  zero-copy overlay_cuda (yuva420p) -> h264_nvenc (bt709 via h264_metadata, capped -cq 23 -maxrate 12M)
- Zero "blontang-blontang" multi-camera matching (BT.709 TV range, 6-metric convergence,
  per-panel collage normalization), head-safe upper-third cover crop (v_bias=0.30)
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import statistics
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

DEFAULT_CINEMATIC_GRADE = {
    "enabled": True,
    "fast_yuv_grade": True,
    "auto_normalize_camera": True,
    "auto_normalize_saturation": True,
    "target_luma": 118.0,
    "target_ylow": 34.0,
    "target_yhigh": 208.0,
    "exposure_strength": 0.78,
    "max_brightness_shift": 0.16,
    "max_gamma_shift": 0.28,
    "wb_strength": 0.78,
    "max_wb_yuv": 14.0,
    "target_sat": 20.0,
    "sat_strength": 0.65,
    "max_sat_shift": 0.28,
    "cinema_u_tint": -2.2,
    "cinema_v_tint": 2.4,
    "curves": "m='0/0.025 0.25/0.22 0.5/0.51 0.75/0.78 1/0.97'",
    "colorbalance": "rs=-0.020:gs=0.000:bs=0.028:rm=0.016:gm=0.008:bm=-0.010:rh=0.024:gh=0.008:bh=-0.018",
    "contrast": 1.07,
    "saturation": 1.06,
    "unsharp": "3:3:0.32:3:3:0.0",
    "vignette": "PI/8.0",
}


DEFAULT_TRANSITION_POOLS = {
    "vo_flow": [
        "smoothleft", "coverup", "hblur", "revealright",
        "smoothright", "zoomin", "coverleft", "fadefast",
        "revealup", "smoothup", "coverdown", "revealleft",
        "slideleft", "smoothdown",
    ],
    "break_enter": [
        "zoomin", "fadewhite", "hlwind", "slideup",
        "vertopen", "hblur", "hrwind", "diagtl",
    ],
    "break_flow": [
        "hblur", "zoomin", "hlwind", "smoothup",
        "coverleft", "hrwind", "revealup", "diagtr",
        "vuwind", "smoothdown", "coverright", "fadefast",
        "vdwind", "diagbl", "horzopen", "slideright",
    ],
    "section_change": [
        "fadeblack", "vertopen", "coverup", "smoothdown",
        "horzopen", "revealdown", "zoomin", "diagbr",
    ],
}

DEFAULT_TRANSITION_DURS_60 = {
    "fadewhite": 0.15,
    "fadeblack": 0.25,
    "fadefast": 0.2167,
    "smooth": 0.2167,
    "diag": 0.2167,
    "open": 0.2167,
    "default": 0.1833,
}

LEGACY_MONOTONOUS_TRANSITIONS = {"slideleft", "slideright", "wipeleft", "wiperight"}


def transition_family(tr: str) -> str:
    t = str(tr or "").strip().lower()
    if t in ("cut", "none", ""):
        return "cut"
    if t.startswith("slide"):
        return "slide"
    if t.startswith("wipe"):
        return "wipe"
    if t.startswith("smooth"):
        return "smooth"
    if t.startswith("cover"):
        return "cover"
    if t.startswith("reveal"):
        return "reveal"
    if t.endswith("wind"):
        return "wind"
    if t.startswith("diag"):
        return "diag"
    if t in ("vertopen", "vertclose", "horzopen", "horzclose"):
        return "open"
    if t.startswith("fade"):
        return "fade"
    if t == "hblur":
        return "blur"
    if t == "zoomin":
        return "zoom"
    return t


def recommended_trans_dur(tr: str, fps: int, dur_cfg: dict = None) -> float:
    t = str(tr or "").strip().lower()
    if t in ("cut", "none", ""):
        return 0.0
    cfg = dict(DEFAULT_TRANSITION_DURS_60)
    if dur_cfg:
        cfg.update(dur_cfg)
    if t in cfg:
        d = float(cfg[t])
    else:
        fam = transition_family(t)
        d = float(cfg.get(fam, cfg.get("default", 0.1833)))
    return round(max(1.0, round(d * fps)) / float(fps), 4)


def choreograph_transitions(raw_clips: list, anim_cfg: dict, fps: int, strict: bool = False):
    """Assign varied, context-aware editorial transitions with zero back-to-back family repeats."""
    if len(raw_clips) <= 1:
        return
    pools = anim_cfg.get("transition_pools") or DEFAULT_TRANSITION_POOLS
    dur_cfg = anim_cfg.get("transition_durations_60fps") or DEFAULT_TRANSITION_DURS_60

    explicit_list = [
        str(rc.get("transition") or "auto").strip().lower()
        for rc in raw_clips[:-1]
    ]
    non_auto = [t for t in explicit_list if t != "auto"]
    is_monotonous_legacy = (
        (not strict)
        and len(raw_clips) >= 6
        and len(non_auto) == len(explicit_list)
        and set(non_auto).issubset(LEGACY_MONOTONOUS_TRANSITIONS)
        and len(set(non_auto)) <= 4
    )
    if is_monotonous_legacy:
        print(
            f"[transitions] Detected monotonous transition set ({sorted(set(non_auto))}); "
            f"auto-diversifying across curated editorial pools (pass --strict-transitions to disable).",
            flush=True,
        )

    cursors = {k: 0 for k in pools}
    recent_tr = []
    prev_fam = ""

    for i in range(len(raw_clips) - 1):
        cur = raw_clips[i]
        nxt = raw_clips[i + 1]
        cur_tr = str(cur.get("transition") or "auto").strip().lower()
        need_auto = (cur_tr == "auto") or is_monotonous_legacy

        if not need_auto:
            chosen = cur_tr
            if chosen in ("cut", "none"):
                cur["trans_dur"] = 0.0
            elif not cur.get("trans_dur_explicit"):
                cur["trans_dur"] = recommended_trans_dur(chosen, fps, dur_cfg)
        else:
            if (not cur["is_break"]) and nxt["is_break"]:
                pool_name = "break_enter"
            elif cur["block_id"] != nxt["block_id"] and (cur["theme"] != nxt["theme"] or nxt["block_id"] == "cta"):
                pool_name = "section_change"
            elif cur["is_break"]:
                pool_name = "break_flow"
            else:
                pool_name = "vo_flow"

            pool = pools.get(pool_name) or DEFAULT_TRANSITION_POOLS["vo_flow"]
            start_idx = cursors.get(pool_name, 0)
            chosen = None
            chosen_offset = 0
            # Prefer transitions not in the last 5 used AND different visual family from previous
            for pass_level in (0, 1, 2):
                for off in range(len(pool)):
                    cand = pool[(start_idx + off) % len(pool)]
                    cfam = transition_family(cand)
                    if pass_level == 0 and (cand in recent_tr[-5:] or cfam == prev_fam):
                        continue
                    if pass_level == 1 and (cand in recent_tr[-2:] or cfam == prev_fam):
                        continue
                    chosen = cand
                    chosen_offset = off + 1
                    break
                if chosen is not None:
                    break
            cursors[pool_name] = (start_idx + chosen_offset) % len(pool)
            cur["transition"] = chosen
            cur["trans_dur"] = recommended_trans_dur(chosen, fps, dur_cfg)

        recent_tr.append(chosen)
        prev_fam = transition_family(chosen)

    used = [rc["transition"] for rc in raw_clips[:-1]]
    fams = {transition_family(t) for t in used}
    print(
        f"[transitions] {len(used)} transitions | {len(set(used))} unique | {len(fams)} families: "
        + ", ".join(used),
        flush=True,
    )


def has_audio_stream(path: str) -> bool:
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_type", "-of", "default=nw=1:nk=1", path,
        ], text=True).strip()
        return bool(out)
    except Exception:
        return False


def extract_nat_audio_track(segments: list, total_dur: float, out_wav: str, default_db: float = -24.0) -> int:
    """Extract retimed ambient/natural sound from opted-in clips (nat_sound: true) into 48kHz stereo WAV."""
    from scipy.io import wavfile
    import tempfile

    sr = 48000
    n_total = int(round(total_dur * sr))
    mix = np.zeros((n_total, 2), dtype=np.float32)
    used = 0
    with tempfile.TemporaryDirectory() as td:
        for seg in segments:
            if not seg.get("nat_sound") or seg.get("is_image"):
                continue
            if not has_audio_stream(seg["src"]):
                continue
            slot_dur = max(0.3, float(seg["t_end"]) - float(seg["t_start"]))
            spd = clamp(float(seg.get("speed", 1.0)), 0.50, 2.00)
            src_dur = slot_dur * spd
            tmp_wav = os.path.join(td, f"nat_{seg['idx']:02d}.wav")
            fade_d = min(0.25, slot_dur * 0.25)
            af = (
                f"atempo={spd:.4f},atrim=0:{slot_dur:.3f},"
                f"afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={max(0.0, slot_dur - fade_d):.3f}:d={fade_d:.3f}"
            )
            r = subprocess.run([
                "ffmpeg", "-y", "-ss", f"{seg['src_ss']:.3f}", "-t", f"{src_dur + 0.35:.3f}",
                "-i", seg["src"], "-vn", "-af", af,
                "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", tmp_wav,
            ], capture_output=True, text=True)
            if r.returncode != 0 or not os.path.isfile(tmp_wav):
                continue
            sr_w, data = wavfile.read(tmp_wav)
            if sr_w != sr or data.size == 0:
                continue
            arr = data.astype(np.float32) / 32768.0
            if arr.ndim == 1:
                arr = np.stack([arr, arr], axis=-1)
            gain = 10.0 ** (float(seg.get("nat_db", default_db)) / 20.0)
            # Peak-safe per-clip normalize then apply target ambient dB
            pk = float(np.max(np.abs(arr)))
            if pk > 1e-4:
                arr = (arr / pk) * gain
            s0 = max(0, int(round(float(seg["t_start"]) * sr)))
            L = min(len(arr), n_total - s0)
            if L > 0:
                mix[s0 : s0 + L] += arr[:L]
                used += 1
    os.makedirs(os.path.dirname(os.path.abspath(out_wav)), exist_ok=True)
    wavfile.write(out_wav, sr, (np.clip(mix, -0.98, 0.98) * 32767.0).astype(np.int16))
    print(f"[nat_sound] Extracted {used} opted-in clip(s) -> {out_wav}", flush=True)
    return used


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def run_ffmpeg(cmd: list, label: str):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{label} failed:\n{r.stderr[-1800:]}")
    return r


def probe_dur(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", path,
    ], text=True).strip()
    return float(out)


def probe_video_fps(path: str) -> float:
    """Return source video FPS (prefer avg_frame_rate, fallback r_frame_rate, then 30.0)."""
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=avg_frame_rate,r_frame_rate",
            "-of", "json", path,
        ], text=True)
        st = (json.loads(out).get("streams") or [{}])[0]
        for key in ("avg_frame_rate", "r_frame_rate"):
            val = (st.get(key) or "").strip()
            if "/" in val:
                num_s, den_s = val.split("/", 1)
                num, den = float(num_s), float(den_s)
                if den > 0 and num > 0:
                    fps_v = num / den
                    if 1.0 <= fps_v <= 240.0:
                        return fps_v
            elif val:
                fps_v = float(val)
                if 1.0 <= fps_v <= 240.0:
                    return fps_v
    except Exception:
        pass
    return 30.0


def probe_color_info(path: str) -> dict:
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=color_space,color_transfer,color_primaries",
            "-of", "json", path,
        ], text=True)
        st = (json.loads(out).get("streams") or [{}])[0]
        return {
            "space": (st.get("color_space") or "").lower(),
            "transfer": (st.get("color_transfer") or "").lower(),
            "primaries": (st.get("color_primaries") or "").lower(),
        }
    except Exception:
        return {"space": "", "transfer": "", "primaries": ""}


def detect_hw_decoder(requested: str = "auto", sample_video: str = None) -> str:
    """Probe CUDA hardware video decoding (works natively on NVIDIA driver >=581.x)."""
    if requested == "cpu" or not sample_video or not os.path.isfile(sample_video):
        return ""
    r = subprocess.run([
        "ffmpeg", "-v", "error", "-hwaccel", "cuda",
        "-ss", "0", "-t", "0.2", "-i", sample_video,
        "-frames:v", "1", "-f", "null", "-",
    ], capture_output=True, text=True)
    if r.returncode == 0:
        return "cuda"
    return ""


def detect_h264_encoder(requested: str = "auto") -> str:
    if requested == "cpu":
        return "libx264"
    order = {
        "auto": ["h264_nvenc", "h264_qsv", "h264_amf"],
        "nvenc": ["h264_nvenc"],
        "qsv": ["h264_qsv"],
        "amf": ["h264_amf"],
    }.get(requested, ["h264_nvenc", "h264_qsv", "h264_amf"])

    nvenc_err = ""
    for enc in order:
        pix = "nv12" if enc == "h264_qsv" else "yuv420p"
        r = subprocess.run([
            "ffmpeg", "-v", "error",
            "-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.15:r=30",
            "-pix_fmt", pix, "-c:v", enc, "-f", "null", "-",
        ], capture_output=True, text=True)
        if r.returncode == 0:
            if enc != "h264_nvenc" and requested == "auto":
                if "Required: 13.1" in nvenc_err or "nvenc API version" in nvenc_err:
                    print(
                        f"[hwaccel] h264_nvenc API mismatch (FFmpeg requires API 13.1 / driver >=610.00; "
                        f"GTX 10-series maxes at 581.x / API 13.0 — use FFmpeg 7.1 to unlock NVENC); using {enc}.",
                        flush=True,
                    )
                elif "cuMemAllocAsync" in nvenc_err:
                    print(
                        f"[hwaccel] h264_nvenc unavailable (update NVIDIA driver >=551.x to unlock NVENC); using {enc}.",
                        flush=True,
                    )
            return enc
        if enc == "h264_nvenc":
            nvenc_err = (r.stderr or "") + (r.stdout or "")
    return "libx264"


def detect_cuda_overlay(enc: str) -> bool:
    """Probe zero-copy overlay_cuda (yuva420p) -> h264_nvenc with bt709 bitstream metadata."""
    if enc != "h264_nvenc":
        return False
    r = subprocess.run([
        "ffmpeg", "-v", "error",
        "-init_hw_device", "cuda=cu:0", "-filter_hw_device", "cu",
        "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=0.2:r=60",
        "-f", "lavfi", "-i", "color=c=red@0.5:s=320x180:d=0.2:r=60,format=rgba",
        "-filter_complex",
        "[0:v]format=yuv420p,hwupload_cuda[bg];"
        "[1:v]format=rgba,fade=t=in:st=0:d=0.1:alpha=1,format=yuva420p,hwupload_cuda[ov];"
        "[bg][ov]overlay_cuda=0:0:shortest=1[out]",
        "-map", "[out]",
        "-c:v", "h264_nvenc", "-profile:v", "high", "-level", "4.2",
        "-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "0",
        "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1",
        "-f", "null", "-",
    ], capture_output=True, text=True)
    return r.returncode == 0


def encoder_args(enc: str, quality: str = "seg", level: str = "4.2", cuda_frames: bool = False) -> list:
    if enc == "h264_nvenc":
        pix = [] if cuda_frames else ["-pix_fmt", "yuv420p"]
        if quality == "final":
            return ["-c:v", "h264_nvenc", "-profile:v", "high", "-level", level, "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-maxrate", "12M", "-bufsize", "24M", *pix]
        cq = "19" if quality == "seg" else "18"
        return ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "vbr", "-cq", cq, "-b:v", "0", *pix]
    if enc == "h264_qsv":
        if quality == "final":
            return ["-c:v", "h264_qsv", "-profile:v", "high", "-level", level, "-preset", "faster", "-global_quality", "19", "-look_ahead", "0", "-pix_fmt", "nv12"]
        gq = "19" if quality == "seg" else "18"
        return ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", gq, "-look_ahead", "0", "-pix_fmt", "nv12"]
    if enc == "h264_amf":
        if quality == "final":
            return ["-c:v", "h264_amf", "-profile:v", "high", "-level", level, "-quality", "balanced", "-qp_i", "19", "-qp_p", "19", "-pix_fmt", "yuv420p"]
        return ["-c:v", "h264_amf", "-quality", "speed", "-qp_i", "19", "-qp_p", "19", "-pix_fmt", "yuv420p"]
    if quality == "final":
        return ["-c:v", "libx264", "-profile:v", "high", "-level", level, "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p"]
    crf = "17" if quality == "seg" else "16"
    return ["-c:v", "libx264", "-preset", "fast", "-crf", crf, "-pix_fmt", "yuv420p"]


def bt709_args(enc: str, cuda_frames: bool = False) -> list:
    if cuda_frames and enc == "h264_nvenc":
        # Avoid -color_primaries/-colorspace output options on CUDA frames (triggers CPU auto_scale error on FFmpeg 7.1)
        return ["-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]
    args = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    if enc != "libx264":
        args += ["-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]
    return args


def cover_crop_pil(im: Image.Image, tw: int, th: int, v_bias: float = 0.30) -> Image.Image:
    """Head-safe cover crop (v_bias=0.30 favors upper-third faces over mid-chest)."""
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    r = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = max(0, min(nh - th, int(round((nh - th) * clamp(v_bias, 0.0, 1.0)))))
    return r.crop((x0, y0, x0 + tw, y0 + th))


def compute_yuv_norm_params(st: dict, grade_cfg: dict) -> dict:
    """Compute convergent affine+gamma luma, real chroma WB, and sat multiplier in BT.709 TV range."""
    target_luma = float(grade_cfg.get("target_luma", 118.0))
    target_ylow = float(grade_cfg.get("target_ylow", 34.0))
    target_yhigh = float(grade_cfg.get("target_yhigh", 208.0))
    exp_str = float(grade_cfg.get("exposure_strength", 0.78))
    max_b = float(grade_cfg.get("max_brightness_shift", 0.16))
    max_g = float(grade_cfg.get("max_gamma_shift", 0.28))
    wb_str = float(grade_cfg.get("wb_strength", 0.78))
    max_wb_yuv = float(grade_cfg.get("max_wb_yuv", 14.0))
    t_sat = float(grade_cfg.get("target_sat", 20.0))
    sat_str = float(grade_cfg.get("sat_strength", 0.65))
    max_s = float(grade_cfg.get("max_sat_shift", 0.28))

    src_lo = clamp(st.get("ylow", target_ylow), 16.0, 92.0)
    src_hi = clamp(st.get("yhigh", target_yhigh), 156.0, 235.0)
    yavg = clamp(st.get("yavg", target_luma), 24.0, 228.0)

    p_str = exp_str * 0.80
    dst_lo = src_lo + (target_ylow - src_lo) * p_str
    dst_hi = src_hi + (target_yhigh - src_hi) * p_str
    slope = clamp((dst_hi - dst_lo) / max(40.0, src_hi - src_lo), 0.72, 1.38)

    # Predicted midtone after affine percentile alignment
    y_mid_est = clamp((dst_lo + (yavg - src_lo) * slope - 16.0) / 219.0, 0.08, 0.92)
    y_tgt_norm = clamp((target_luma - 16.0) / 219.0, 0.15, 0.85)
    y_mid_tgt = clamp(y_mid_est + (y_tgt_norm - y_mid_est) * exp_str, 0.12, 0.88)

    g_raw = math.log(y_mid_tgt) / math.log(y_mid_est) if abs(math.log(y_mid_est)) > 1e-4 else 1.0
    g_exp = clamp(g_raw, 1.0 - max_g, 1.0 + max_g)
    # Residual midtone shift if gamma hit clamp
    y_after_g = 16.0 + 219.0 * (y_mid_est ** g_exp)
    b_shift = clamp((target_luma - y_after_g) * 0.55, -max_b * 219.0, max_b * 219.0)

    wb_u = clamp((128.0 - st.get("uavg", 128.0)) * wb_str, -max_wb_yuv, max_wb_yuv)
    wb_v = clamp((128.0 - st.get("vavg", 128.0)) * wb_str, -max_wb_yuv, max_wb_yuv)

    sat_mult = 1.0
    if grade_cfg.get("auto_normalize_saturation", True):
        sat_mult = clamp(1.0 + (t_sat - st.get("satavg", t_sat)) / 28.0 * sat_str, 1.0 - max_s, 1.0 + max_s)

    return {
        "src_lo": src_lo, "dst_lo": dst_lo, "slope": slope,
        "g_exp": g_exp, "b_shift": b_shift,
        "wb_u": wb_u, "wb_v": wb_v, "sat_mult": sat_mult,
    }


def normalize_pil_panel(im: Image.Image, grade_cfg: dict) -> tuple:
    """Normalize an individual RGB PIL panel to target BT.709 TV-range YLOW/YAVG/YHIGH/U/V/SAT."""
    arr = np.asarray(im, dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    # BT.709 full RGB -> TV-range YUV (exact match to FFmpeg out_range=tv:out_color_matrix=bt709)
    y = 16.0 + (219.0 / 255.0) * (0.2126 * r + 0.7152 * g + 0.0722 * b)
    cb = 128.0 + (224.0 / 255.0) * (-0.1146 * r - 0.3854 * g + 0.5000 * b)
    cr = 128.0 + (224.0 / 255.0) * (0.5000 * r - 0.4542 * g - 0.0458 * b)
    sat = np.sqrt((cb - 128.0) ** 2 + (cr - 128.0) ** 2)

    st = {
        "ylow": float(np.percentile(y, 10)),
        "yavg": float(np.mean(y)),
        "yhigh": float(np.percentile(y, 90)),
        "uavg": float(np.mean(cb)),
        "vavg": float(np.mean(cr)),
        "satavg": float(np.mean(sat)),
    }
    p = compute_yuv_norm_params(st, grade_cfg)

    yn = np.clip((p["dst_lo"] + (y - p["src_lo"]) * p["slope"] - 16.0) / 219.0, 0.0, 1.0)
    y2 = np.clip(16.0 + 219.0 * (yn ** p["g_exp"]) + p["b_shift"], 16.0, 235.0)
    cb2 = np.clip(128.0 + (cb - 128.0) * p["sat_mult"] + p["wb_u"], 16.0, 240.0)
    cr2 = np.clip(128.0 + (cr - 128.0) * p["sat_mult"] + p["wb_v"], 16.0, 240.0)

    # BT.709 TV-range YUV -> full RGB
    yf = (y2 - 16.0) * (255.0 / 219.0)
    cbf = (cb2 - 128.0) * (255.0 / 224.0)
    crf = (cr2 - 128.0) * (255.0 / 224.0)
    ro = np.clip(yf + 1.5748 * crf, 0.0, 255.0)
    go = np.clip(yf - 0.1873 * cbf - 0.4681 * crf, 0.0, 255.0)
    bo = np.clip(yf + 1.8556 * cbf, 0.0, 255.0)
    out = np.stack([ro, go, bo], axis=-1).astype(np.uint8)
    note = f"Y={st['yavg']:.0f}[{st['ylow']:.0f}-{st['yhigh']:.0f}](g{p['g_exp']:.2f},u{p['wb_u']:+.1f},v{p['wb_v']:+.1f},S={st['satavg']:.0f}x{p['sat_mult']:.2f})"
    return Image.fromarray(out, mode="RGB"), note


def precompose_framed_image(src_path: str, out_png: str, frame_y: int = 860, max_fh: int = 860, trim_top_px: int = 0) -> str:
    W, H = 1080, 1920
    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if trim_top_px > 0 and trim_top_px < im.height // 2:
            im = im.crop((0, trim_top_px, im.width, im.height))
        iw, ih = im.size
        sw, sh_bg = W // 4, H // 4
        bg = cover_crop_pil(im, sw, sh_bg, v_bias=0.35).filter(ImageFilter.GaussianBlur(9)).resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")
        bg = Image.alpha_composite(bg, Image.new("RGBA", (W, H), (15, 23, 42, 118)))

        max_fw = 1016
        f_scale = min(max_fw / iw, max_fh / ih)
        fw, fh = int(round(iw * f_scale)), int(round(ih * f_scale))
        fg = im.resize((fw, fh), Image.Resampling.LANCZOS)
        fx = (W - fw) // 2
        fy = max(215, min(1620 - fh, int(frame_y - fh // 2)))

        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([fx - 4, fy + 12, fx + fw + 4, fy + fh + 18], radius=24, fill=(0, 0, 0, 138))
        bg = Image.alpha_composite(bg, sh.filter(ImageFilter.GaussianBlur(16)))
        mask = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw, fh], radius=20, fill=255)
        bg.paste(fg, (fx, fy), mask)
        ImageDraw.Draw(bg).rounded_rectangle([fx, fy, fx + fw, fy + fh], radius=20, outline=(255, 255, 255, 210), width=4)
        bg.convert("RGB").save(out_png)
    return out_png


def precompose_collage_images(
    paths: list,
    out_png: str,
    grade_cfg: dict = None,
    use_norm: bool = True,
    max_bottom_y: int = 1920,
    gap: int = 10,
) -> tuple:
    """Stack 2 or 3 landscape photos cleanly with per-panel color normalization & head-safe 0.30 crop."""
    W, H = 1080, 1920
    n = len(paths)
    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    total_h = max(400, min(H, int(max_bottom_y)))
    panel_h = (total_h - gap * (n - 1)) // n
    draw = ImageDraw.Draw(canvas)
    panel_notes = []
    for idx, p in enumerate(paths):
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            panel = cover_crop_pil(im, W, panel_h, v_bias=0.30)
            if use_norm and grade_cfg is not None:
                panel, pnote = normalize_pil_panel(panel, grade_cfg)
                panel_notes.append(f"p{idx}:{pnote}")
        y0 = idx * (panel_h + gap)
        canvas.paste(panel, (0, y0))
        if idx > 0:
            draw.line([(0, y0), (W, y0)], fill=(255, 255, 255), width=2)
        if idx < n - 1:
            draw.line([(0, y0 + panel_h - 1), (W, y0 + panel_h - 1)], fill=(255, 255, 255), width=2)
    canvas.save(out_png)
    return out_png, " ".join(panel_notes)


def measure_clip_color_stats(src_path: str, src_ss: float, dur: float, is_image: bool = False) -> dict:
    yl_vals, y_vals, yh_vals, u_vals, v_vals, s_vals = [], [], [], [], [], []
    fracs = (0.0,) if is_image else (0.20, 0.50, 0.80)
    for frac in fracs:
        cmd = ["ffmpeg", "-v", "error"]
        if not is_image:
            cmd += ["-ss", f"{max(0.0, src_ss + dur * frac):.3f}"]
        cmd += [
            "-i", src_path, "-frames:v", "1",
            "-vf", "scale=in_range=auto:out_range=tv:out_color_matrix=bt709,format=yuv420p,scale=160:-2,signalstats,metadata=mode=print:file=-",
            "-f", "null", "-",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        txt = r.stdout + "\n" + r.stderr
        myl = re.search(r"YLOW=([0-9.]+)", txt)
        my = re.search(r"YAVG=([0-9.]+)", txt)
        myh = re.search(r"YHIGH=([0-9.]+)", txt)
        mu = re.search(r"UAVG=([0-9.]+)", txt)
        mv = re.search(r"VAVG=([0-9.]+)", txt)
        ms = re.search(r"SATAVG=([0-9.]+)", txt)
        if my and mu and mv:
            y_vals.append(float(my.group(1)))
            u_vals.append(float(mu.group(1)))
            v_vals.append(float(mv.group(1)))
            if myl:
                yl_vals.append(float(myl.group(1)))
            if myh:
                yh_vals.append(float(myh.group(1)))
            if ms:
                s_vals.append(float(ms.group(1)))
    if not y_vals:
        return {"ylow": 34.0, "yavg": 118.0, "yhigh": 208.0, "uavg": 128.0, "vavg": 128.0, "satavg": 20.0, "ok": False}
    return {
        "ylow": statistics.median(yl_vals) if yl_vals else 34.0,
        "yavg": statistics.median(y_vals),
        "yhigh": statistics.median(yh_vals) if yh_vals else 208.0,
        "uavg": statistics.median(u_vals),
        "vavg": statistics.median(v_vals),
        "satavg": statistics.median(s_vals) if s_vals else 20.0,
        "ok": True,
    }


def build_color_filters(
    src_path: str,
    src_ss: float,
    dur: float,
    grade_cfg: dict,
    use_grade: bool,
    use_norm: bool,
    is_image: bool = False,
    fast_yuv: bool = True,
    skip_range_scale: bool = False,
):
    filters = []
    notes = []
    np_cfg = {
        "src_lo": 16.0, "dst_lo": 16.0, "slope": 1.0,
        "g_exp": 1.0, "b_shift": 0.0,
        "wb_u": 0.0, "wb_v": 0.0, "sat_mult": 1.0,
    }

    has_hdr_or_2020 = False
    if use_norm and not is_image:
        cinfo = probe_color_info(src_path)
        is_hdr = cinfo["transfer"] in ("arib-std-b67", "smpte2084")
        is_bt2020 = "bt2020" in cinfo["space"] or "bt2020" in cinfo["primaries"]
        if is_hdr:
            has_hdr_or_2020 = True
            filters.append(
                "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable,"
                "zscale=p=bt709:t=bt709:m=bt709:r=tv,format=yuv420p"
            )
            notes.append("hdr->bt709")
        elif is_bt2020:
            has_hdr_or_2020 = True
            filters.append("colorspace=all=bt709:fast=1")
            notes.append("bt2020->bt709")

    # ALWAYS normalize range & matrix to BT.709 TV range BEFORE lutyuv (skip duplicate scale when merged upstream)
    if skip_range_scale and not has_hdr_or_2020:
        filters.append("format=yuv420p")
    else:
        filters.append("scale=in_range=auto:out_range=tv:out_color_matrix=bt709,format=yuv420p")

    if use_norm:
        st = measure_clip_color_stats(src_path, src_ss, dur, is_image=is_image)
        if st["ok"]:
            np_cfg = compute_yuv_norm_params(st, grade_cfg)
            notes.append(
                f"Y={st['yavg']:.0f}[{st['ylow']:.0f}-{st['yhigh']:.0f}]"
                f"(g{np_cfg['g_exp']:.2f},u{np_cfg['wb_u']:+.1f},v{np_cfg['wb_v']:+.1f},S={st['satavg']:.0f}x{np_cfg['sat_mult']:.2f})"
            )

    if use_grade and fast_yuv:
        # Cohesive native YUV420P 256-entry LUT (convergent exposure/WB/sat + warm editorial cinema S-curve)
        tot_sat = float(grade_cfg.get("saturation", 1.06)) * np_cfg["sat_mult"]
        u_tint = float(grade_cfg.get("cinema_u_tint", -2.2))
        v_tint = float(grade_cfg.get("cinema_v_tint", 2.4))
        u_shift = np_cfg["wb_u"] + u_tint
        v_shift = np_cfg["wb_v"] + v_tint
        s_lo = np_cfg["src_lo"]
        d_lo = np_cfg["dst_lo"]
        slp = np_cfg["slope"]
        g_exp = np_cfg["g_exp"]
        b_sh = np_cfg["b_shift"]

        lin_norm = f"clip(({d_lo:.2f}+(val-{s_lo:.2f})*{slp:.4f}-16)/219\\,0\\,1)"
        g_term = f"pow({lin_norm}\\,{g_exp:.4f})"
        y_expr = (
            f"clip(16+219*(0.020+0.960*({g_term}-0.032*sin(6.2832*{g_term})))"
            f"+{b_sh:.2f}\\,16\\,235)"
        )
        u_expr = f"clip(128+(val-128)*{tot_sat:.3f}+{u_shift:.2f}\\,16\\,240)"
        v_expr = f"clip(128+(val-128)*{tot_sat:.3f}+{v_shift:.2f}\\,16\\,240)"
        contrast = float(grade_cfg.get("contrast", 1.07))
        vignette = grade_cfg.get("vignette", "PI/8.0")
        filters.extend([
            f"lutyuv=y='{y_expr}':u='{u_expr}':v='{v_expr}'",
            f"eq=contrast={contrast:.3f}",
            f"vignette={vignette}:eval=init",
        ])
        notes.append("cine-yuv")
    elif use_grade:
        if use_norm:
            b_rgb = clamp(np_cfg["b_shift"] / 219.0, -0.16, 0.16)
            g_rgb = clamp(1.0 / max(0.65, np_cfg["g_exp"]), 0.72, 1.35)
            wb_r = clamp(np_cfg["wb_v"] / 80.0, -0.18, 0.18)
            wb_b = clamp(np_cfg["wb_u"] / 80.0, -0.18, 0.18)
            filters.append(f"eq=brightness={b_rgb:.4f}:gamma={g_rgb:.4f}")
            filters.append(f"colorbalance=rm={wb_r:.4f}:bm={wb_b:.4f}:rh={wb_r * 0.7:.4f}:bh={wb_b * 0.7:.4f}")
        curves = grade_cfg.get("curves", DEFAULT_CINEMATIC_GRADE["curves"])
        cb = grade_cfg.get("colorbalance", DEFAULT_CINEMATIC_GRADE["colorbalance"])
        contrast = float(grade_cfg.get("contrast", DEFAULT_CINEMATIC_GRADE["contrast"]))
        sat = float(grade_cfg.get("saturation", DEFAULT_CINEMATIC_GRADE["saturation"])) * np_cfg["sat_mult"]
        unsharp = grade_cfg.get("unsharp", DEFAULT_CINEMATIC_GRADE["unsharp"])
        vignette = grade_cfg.get("vignette", DEFAULT_CINEMATIC_GRADE["vignette"])
        filters.extend([
            f"curves={curves}",
            f"colorbalance={cb}",
            f"eq=contrast={contrast:.3f}:saturation={sat:.3f}",
            f"unsharp={unsharp}",
            f"vignette={vignette}:eval=init",
        ])
        notes.append("cine-rgb")
    else:
        filters.extend([
            f"eq=contrast=1.05:saturation={1.06 * np_cfg['sat_mult']:.3f}",
            "vignette=PI/8.0:eval=init",
        ])

    return filters, " ".join(notes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--vo-plan", required=True)
    ap.add_argument("--clips-meta", required=True)
    ap.add_argument("--ov-concat", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--brand", default=None, help="Optional brand.json (defaults to bundled resources/brand.json)")
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--chunk-size", type=int, default=9)
    ap.add_argument("--hwaccel", choices=["auto", "nvenc", "qsv", "amf", "cpu"], default="auto")
    ap.add_argument("--cpu-final", action="store_true", help="Force libx264 CPU encoder on final Stage C instead of GPU")
    ap.add_argument("--rgb-grade", action="store_true", help="Use legacy slower RGB curves+colorbalance instead of fast native YUV LUT")
    ap.add_argument("--no-cinematic-grade", action="store_true")
    ap.add_argument("--no-auto-normalize", action="store_true")
    ap.add_argument("--strict-transitions", action="store_true", help="Keep explicit timeline transitions even if monotonous")
    ap.add_argument("--extract-nat-audio", default=None, help="Extract opted-in clip ambient audio (nat_sound: true) to 48kHz WAV")
    ap.add_argument("--extract-nat-only", action="store_true", help="Exit right after --extract-nat-audio (before video render)")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--upload-folder-id", default=None)
    args = ap.parse_args()

    default_brand = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "brand.json"))
    brand_path = args.brand or default_brand
    brand = json.load(open(brand_path, encoding="utf-8")) if os.path.isfile(brand_path) else {}

    fps = 30 if args.draft else int(args.fps)
    default_trans_dur = round(11 / float(fps), 4) if fps == 60 else round(5 / float(fps), 4)
    if not args.draft and args.fps == 60 and brand:
        fps = int(brand.get("video", {}).get("fps", fps))

    grade_cfg = dict(DEFAULT_CINEMATIC_GRADE)
    grade_cfg.update(brand.get("cinematic_grade", {}))
    use_grade = bool(grade_cfg.get("enabled", True)) and (not args.no_cinematic_grade)
    use_norm = bool(grade_cfg.get("auto_normalize_camera", True)) and (not args.no_auto_normalize)
    fast_yuv = bool(grade_cfg.get("fast_yuv_grade", True)) and (not args.rgb_grade)
    h264_level = "4.2" if fps > 30 else "4.1"

    fast_enc = detect_h264_encoder(args.hwaccel)
    final_enc = "libx264" if args.cpu_final else fast_enc

    with open(args.timeline, encoding="utf-8") as f:
        tl = json.load(f)
    with open(args.vo_plan, encoding="utf-8") as f:
        vp = json.load(f)
    with open(args.clips_meta, encoding="utf-8") as f:
        meta = json.load(f)

    clips_dir = os.path.dirname(os.path.abspath(args.clips_meta))
    work_dir = os.path.join(os.path.dirname(os.path.abspath(args.ov_concat)), "xfade_work")
    seg_dir = os.path.join(work_dir, "segments")
    chunk_dir = os.path.join(work_dir, "chunks")
    os.makedirs(seg_dir, exist_ok=True)
    os.makedirs(chunk_dir, exist_ok=True)

    total_dur = float(vp["total_dur"])
    sched_by_id = {b["id"]: b for b in vp["schedule"]}

    raw_clips = []
    for grp in tl["clip_groups"]:
        blk = sched_by_id[grp["block_id"]]
        b_start, b_end = float(blk["start"]), float(blk["end"])
        is_break = (blk["type"] == "music_break")
        items = grp["clips"]
        w_sum = sum(float(it.get("weight", 1.0)) for it in items)
        cur_t = b_start
        for k, it in enumerate(items):
            share = (b_end - b_start) * (float(it.get("weight", 1.0)) / w_sum)
            t_next = b_end if k == len(items) - 1 else (cur_t + share)
            frame_y = int(it.get("frame_y", 860))
            default_fh = min(860, max(440, int((frame_y - 220) * 1.9))) if frame_y < 700 else 860
            raw_clips.append({
                "block_id": grp["block_id"],
                "theme": blk.get("theme", ""),
                "cid": it["clip_id"],
                "extra_clip_ids": list(it.get("extra_clip_ids", [])),
                "collage_max_y": int(it.get("collage_max_y", 1920)),
                "src_ss": float(it.get("src_ss", 0.0)),
                "crop_x": float(it.get("crop_x", 0.5)),
                "fit": it.get("fit", "cover"),
                "frame_y": frame_y,
                "frame_max_h": int(it.get("frame_max_h", default_fh)),
                "trim_top_px": int(it.get("trim_top_px", 0)),
                "t_start": cur_t,
                "t_end": t_next,
                "motion": it.get("motion", ("slowmo" if k % 2 == 0 else "fast") if is_break else ("in" if len(raw_clips) % 2 == 0 else "out")),
                "speed": it.get("speed", None),
                "transition": it.get("transition", "auto"),
                "trans_dur": float(it.get("trans_dur", default_trans_dur)),
                "trans_dur_explicit": ("trans_dur" in it),
                "nat_sound": bool(it.get("nat_sound", False)),
                "nat_db": float(it.get("nat_db", brand.get("audio_mix", {}).get("nat_sound_db", -24.0))),
                "is_break": is_break,
            })
            cur_t = t_next

    raw_clips[0]["t_start"] = 0.0
    for i in range(len(raw_clips) - 1):
        raw_clips[i]["t_end"] = raw_clips[i + 1]["t_start"]
    raw_clips[-1]["t_end"] = total_dur

    choreograph_transitions(raw_clips, brand.get("animation", {}), fps, strict=args.strict_transitions)

    def resolve_path(cid: str) -> tuple:
        info = meta[cid]
        p = info["file"] if os.path.isabs(info["file"]) else os.path.join(clips_dir, info["file"])
        is_img = os.path.splitext(p)[1].lower() in IMAGE_EXTS
        return p, is_img, float(info.get("dur", 999.0))

    segments = []
    for i, rc in enumerate(raw_clips):
        slot_dur = rc["t_end"] - rc["t_start"]
        has_next = (i < len(raw_clips) - 1)
        if has_next:
            next_slot = raw_clips[i + 1]["t_end"] - raw_clips[i + 1]["t_start"]
            tr_name = str(rc["transition"] or "").strip().lower()
            if tr_name in ("cut", "none", ""):
                d_i = 0.0
            else:
                d_raw = rc["trans_dur"]
                if fps == 60 and tr_name in ("slideleft", "slideright", "wipeleft", "wiperight", "slideup", "slidedown"):
                    d_raw = max(10.0 / fps, min(12.0 / fps, d_raw))
                d_i = min(d_raw, slot_dur * 0.40, next_slot * 0.40)
                d_i = round(round(d_i * fps) / fps, 4)
        else:
            d_i = 0.0

        gross_dur = slot_dur + d_i
        n_frames = max(15, int(round(gross_dur * fps)))
        gross_dur = n_frames / float(fps)

        src_path, is_image, src_dur = resolve_path(rc["cid"])
        extra_paths = [resolve_path(ec)[0] for ec in rc["extra_clip_ids"] if ec in meta]

        # Normalize legacy beat-pump motion aliases to smooth cinematic modes (zero jedut-jedut!)
        mot = str(rc["motion"] or "in").strip().lower()
        mot = {
            "break_in": "slowmo",
            "break_pulse": "fast",
            "speedup": "fast",
            "still": "static",
        }.get(mot, mot)

        if is_image or (rc["fit"] == "collage" and extra_paths):
            speed = 1.0
        elif rc["speed"] is not None:
            speed = clamp(float(rc["speed"]), 0.50, 2.00)
        elif mot == "slowmo":
            src_fps = probe_video_fps(src_path)
            speed = 0.62 if src_fps >= 48.0 else 0.80
        elif mot == "fast":
            speed = 1.40
        else:
            speed = 1.0

        src_need = gross_dur * speed
        src_ss = 0.0 if is_image else rc["src_ss"]
        if not is_image:
            if src_dur > 0.2 and src_need > src_dur - 0.15:
                speed = clamp((src_dur - 0.15) / gross_dur, 0.50, speed)
                src_need = gross_dur * speed
            if src_ss + src_need > src_dur - 0.12:
                src_ss = max(0.0, src_dur - src_need - 0.12)

        segments.append({
            "idx": i,
            "cid": rc["cid"],
            "src": src_path,
            "extra_paths": extra_paths,
            "collage_max_y": rc["collage_max_y"],
            "is_image": is_image,
            "src_ss": src_ss,
            "crop_x": clamp(rc["crop_x"], 0.0, 1.0),
            "fit": rc["fit"],
            "frame_y": rc["frame_y"],
            "frame_max_h": rc["frame_max_h"],
            "trim_top_px": max(0, rc["trim_top_px"]),
            "gross_dur": gross_dur,
            "n_frames": n_frames,
            "motion": mot,
            "speed": round(speed, 3),
            "src_need": src_need,
            "transition": rc["transition"],
            "trans_dur": d_i,
            "t_start": rc["t_start"],
            "t_end": rc["t_end"],
            "nat_sound": rc["nat_sound"],
            "nat_db": rc["nat_db"],
            "is_break": rc["is_break"],
        })

    if args.extract_nat_audio:
        extract_nat_audio_track(
            segments, total_dur, args.extract_nat_audio,
            default_db=float(brand.get("audio_mix", {}).get("nat_sound_db", -24.0)),
        )
        if args.extract_nat_only:
            return

    sample_vid = next((s["src"] for s in segments if not s["is_image"] and os.path.isfile(s["src"])), None)
    hw_dec = detect_hw_decoder(args.hwaccel, sample_vid)
    use_cuda_overlay = detect_cuda_overlay(final_enc)
    workers = 4 if fast_enc == "h264_nvenc" else (3 if fast_enc != "libx264" else 4)

    print(
        f"Rendering {len(segments)} clips @ {fps} fps "
        f"(hw_dec={hw_dec or 'cpu'}, stage_enc={fast_enc}, final_enc={final_enc}, "
        f"overlay={'cuda' if use_cuda_overlay else 'cpu'}, workers={workers}, "
        f"grade={'yuv-fast' if fast_yuv else 'rgb'}, auto_norm={use_norm})...",
        flush=True,
    )

    def render_seg(seg):
        out_seg = os.path.join(seg_dir, f"seg_{seg['idx']:02d}.mp4")
        if args.resume and os.path.isfile(out_seg) and os.path.getsize(out_seg) > 10_000:
            try:
                nb = int(subprocess.check_output([
                    "ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
                    "-show_entries", "stream=nb_read_packets", "-of", "default=nw=1:nk=1", out_seg,
                ], text=True).strip())
                if nb == seg["n_frames"]:
                    print(f"  SKIP seg_{seg['idx']:02d} (cached {nb}f)", flush=True)
                    return seg["idx"], out_seg
            except Exception:
                pass

        dur = seg["gross_dur"]
        src_read_dur = float(seg["src_need"])
        mot = seg["motion"]
        spd = float(seg["speed"])
        cx = seg["crop_x"]
        trim_top = seg["trim_top_px"]

        # Smooth cinematic drifts only (no beat-pump / zoom-kick / jedut-jedut)
        if mot == "static":
            z_expr = None
        elif mot == "slowmo":
            z_expr = f"1.004+0.030*min(1\\,t/{dur:.4f})"
        elif mot == "fast":
            z_expr = f"max(1.004\\,1.036-0.032*(t/{dur:.4f}))"
        elif mot == "out":
            z_expr = f"max(1.004\\,1.042-0.038*(t/{dur:.4f}))"
        else:
            z_expr = f"1.004+0.038*min(1\\,t/{dur:.4f})"

        zoom_pix = "nv12" if fast_enc == "h264_qsv" else "yuv420p"
        pts_filter = f"setpts=(PTS-STARTPTS)/{spd:.4f}" if abs(spd - 1.0) > 0.01 else "setpts=PTS-STARTPTS"
        post_parts = [pts_filter, f"fps={fps}", f"settb=1/{fps}", "setpts=PTS-STARTPTS"]
        if z_expr is not None:
            post_parts.extend([
                f"scale=w='max(1080\\,trunc(1080*({z_expr})/2)*2)':h='max(1920\\,trunc(1920*({z_expr})/2)*2)':eval=frame:flags=fast_bilinear",
                "crop=1080:1920",
            ])
        post_parts.append(f"format={zoom_pix}")
        post_fps_zoom = ",".join(post_parts)

        pre_trim = f"crop=iw:ih-{trim_top}:0:{trim_top}," if trim_top > 0 else ""
        use_hw_dec_this = bool(hw_dec) and (not seg["is_image"]) and not (seg["fit"] == "collage" and seg["extra_paths"])
        dec_args = ["-hwaccel", hw_dec] if use_hw_dec_this else []
        note = ""

        if seg["fit"] == "collage" and seg["extra_paths"]:
            all_paths = [seg["src"]] + seg["extra_paths"][:2]
            n_p = len(all_paths)
            fg_note = f"collage({n_p})"
            if seg["is_image"]:
                c_png = os.path.join(seg_dir, f"collage_{seg['idx']:02d}.png")
                _, c_note = precompose_collage_images(
                    all_paths, c_png, grade_cfg=grade_cfg, use_norm=use_norm, max_bottom_y=seg["collage_max_y"]
                )
                # Panels already normalized individually in BT.709 YUV; apply identical cinema look only
                color_filters, g_note = build_color_filters(
                    c_png, 0.0, dur, grade_cfg, use_grade, use_norm=False,
                    is_image=True, fast_yuv=fast_yuv,
                )
                note = f"{c_note} {g_note}".strip()
                pre_grade_chain = ",".join(color_filters)
                inp = ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", c_png]
                vf_args = ["-vf", f"setsar=1,{pre_grade_chain},{post_fps_zoom}"]
            else:
                panel_h = (1920 - 10 * (n_p - 1)) // n_p
                inp = []
                fc_parts = []
                lbls = []
                p_notes = []
                for pi, pp in enumerate(all_paths):
                    inp += ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{dur + 0.8:.3f}", "-i", pp]
                    p_filters, pn = build_color_filters(
                        pp, seg["src_ss"], dur, grade_cfg, use_grade, use_norm,
                        is_image=False, fast_yuv=fast_yuv,
                    )
                    p_notes.append(f"p{pi}:{pn}")
                    fc_parts.append(
                        f"[{pi}:v]scale=1080:{panel_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                        f"crop=1080:{panel_h}:0:trunc((ih-{panel_h})*0.30/2)*2,setsar=1,{','.join(p_filters)},"
                        f"pad=1080:{panel_h + (10 if pi < n_p - 1 else 0)}:0:0:color=#0F172A[p{pi}]"
                    )
                    lbls.append(f"[p{pi}]")
                note = " ".join(p_notes)
                fc_parts.append(f"{''.join(lbls)}vstack=inputs={n_p},crop=1080:1920,{post_fps_zoom}[vout]")
                vf_args = ["-filter_complex", ";".join(fc_parts), "-map", "[vout]"]
        elif seg["fit"] == "framed" and seg["is_image"]:
            fg_note = f"framed(pil,y={seg['frame_y']})"
            color_filters, note = build_color_filters(
                seg["src"], seg["src_ss"], dur, grade_cfg, use_grade, use_norm,
                is_image=True, fast_yuv=fast_yuv,
            )
            pre_grade_chain = ",".join(color_filters)
            framed_png = os.path.join(seg_dir, f"framed_{seg['idx']:02d}.png")
            precompose_framed_image(seg["src"], framed_png, frame_y=seg["frame_y"], max_fh=seg["frame_max_h"], trim_top_px=trim_top)
            inp = ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", framed_png]
            vf_args = ["-vf", f"setsar=1,{pre_grade_chain},{post_fps_zoom}"]
        elif seg["fit"] == "framed":
            fg_note = f"framed(vid,y={seg['frame_y']})"
            color_filters, note = build_color_filters(
                seg["src"], seg["src_ss"], src_read_dur, grade_cfg, use_grade, use_norm,
                is_image=False, fast_yuv=fast_yuv,
            )
            pre_grade_chain = ",".join(color_filters)
            inp = ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{src_read_dur + 0.8:.3f}", "-i", seg["src"]]
            fc_seg = (
                f"[0:v]{pre_trim}setsar=1,split=2[bg_in][fg_in];"
                f"[bg_in]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
                f"gblur=sigma=9,scale=1080:1920:flags=bilinear,eq=brightness=-0.16:saturation=0.90[bg];"
                f"[fg_in]scale=1016:{seg['frame_max_h']}:force_original_aspect_ratio=decrease,"
                f"pad=iw+8:ih+8:4:4:color=white@0.85[fg];"
                f"[bg][fg]overlay=(W-w)/2:max(215\\,min(1620-h\\,{seg['frame_y']}-h/2)),{pre_grade_chain},{post_fps_zoom}[vout]"
            )
            vf_args = ["-filter_complex", fc_seg, "-map", "[vout]"]
        else:
            fg_note = "cover"
            color_filters, note = build_color_filters(
                seg["src"], seg["src_ss"], dur if seg["is_image"] else src_read_dur, grade_cfg, use_grade, use_norm,
                is_image=seg["is_image"], fast_yuv=fast_yuv, skip_range_scale=True,
            )
            pre_grade_chain = ",".join(color_filters)
            inp = (
                ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", seg["src"]]
                if seg["is_image"]
                else ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{src_read_dur + 0.8:.3f}", "-i", seg["src"]]
            )
            vf_str = (
                f"{pre_trim}scale=1080:1920:force_original_aspect_ratio=increase:in_range=auto:out_range=tv:out_color_matrix=bt709:flags=fast_bilinear,"
                f"crop=1080:1920:trunc((iw-1080)*{cx:.3f}/2)*2:trunc((ih-1920)*0.30/2)*2,"
                f"setsar=1,{pre_grade_chain},{post_fps_zoom}"
            )
            vf_args = ["-vf", vf_str]

        def make_cmd(extra_dec: list) -> list:
            return [
                "ffmpeg", "-y", *extra_dec, *inp, *vf_args,
                "-frames:v", str(seg["n_frames"]),
                *encoder_args(fast_enc, "seg", h264_level),
                "-video_track_timescale", str(fps),
                *bt709_args(fast_enc),
                "-an", out_seg,
            ]

        try:
            run_ffmpeg(make_cmd(dec_args), f"Seg {seg['idx']} ({seg['cid']})")
        except RuntimeError:
            if dec_args:
                print(f"  [hwdec fallback] seg_{seg['idx']:02d} ({seg['cid']}): retrying with CPU decode", flush=True)
                run_ffmpeg(make_cmd([]), f"Seg {seg['idx']} ({seg['cid']}) CPU-dec")
            else:
                raise
        trim_tag = f" trimTop={trim_top}" if trim_top > 0 else ""
        spd_tag = f" {mot} {spd:.2f}x" if abs(spd - 1.0) > 0.01 else f" {mot}"
        print(f"  OK seg_{seg['idx']:02d} ({seg['cid']}, {seg['n_frames']}f, {fg_note}{spd_tag}{trim_tag}) [{note}]", flush=True)
        return seg["idx"], out_seg

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        done = sorted(ex.map(render_seg, segments))

    seg_paths = [p for _, p in done]
    cs = max(2, int(args.chunk_size))
    use_chunking = len(segments) > cs
    vid_dec = ["-hwaccel", hw_dec] if hw_dec == "cuda" else []

    def build_final_graph(with_hw_dec: bool, with_cuda_ov: bool):
        f_inputs = []
        f_fc = []
        dec_prefix = ["-hwaccel", hw_dec] if (with_hw_dec and hw_dec == "cuda") else []
        if not use_chunking:
            for i, seg_path in done:
                f_inputs += [*dec_prefix, "-i", seg_path]
                f_fc.append(f"[{i}:v]settb=1/{fps},fps={fps},format=yuv420p[s{i}]")
            ov_i = len(done)
            aud_i = len(done) + 1
            f_inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

            c_lbl = "[s0]"
            c_dur = segments[0]["gross_dur"]
            for i in range(len(done) - 1):
                d_i = segments[i]["trans_dur"]
                tr_type = str(segments[i]["transition"] or "").strip().lower()
                next_lbl = f"[xf{i}]"
                if d_i <= 0.0001 or tr_type in ("cut", "none", ""):
                    f_fc.append(f"{c_lbl}[s{i + 1}]concat=n=2:v=1:a=0{next_lbl}")
                    c_dur = c_dur + segments[i + 1]["gross_dur"]
                else:
                    offset = max(0.0, c_dur - d_i)
                    f_fc.append(f"{c_lbl}[s{i + 1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{next_lbl}")
                    c_dur = offset + segments[i + 1]["gross_dur"]
                c_lbl = next_lbl
        else:
            for ci, info in enumerate(chunk_infos):
                f_inputs += [*dec_prefix, "-i", info["path"]]
                f_fc.append(f"[{ci}:v]settb=1/{fps},fps={fps},format=yuv420p[c{ci}]")
            ov_i = len(chunk_infos)
            aud_i = len(chunk_infos) + 1
            f_inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

            c_lbl = "[c0]"
            c_dur = chunk_infos[0]["dur"]
            for ci in range(len(chunk_infos) - 1):
                d_i = chunk_infos[ci]["trans_dur"]
                tr_type = str(chunk_infos[ci]["transition"] or "").strip().lower()
                next_lbl = f"[cxf{ci}]"
                if d_i <= 0.0001 or tr_type in ("cut", "none", ""):
                    f_fc.append(f"{c_lbl}[c{ci+1}]concat=n=2:v=1:a=0{next_lbl}")
                    c_dur = c_dur + chunk_infos[ci + 1]["dur"]
                else:
                    offset = max(0.0, c_dur - d_i)
                    f_fc.append(f"{c_lbl}[c{ci+1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{next_lbl}")
                    c_dur = offset + chunk_infos[ci + 1]["dur"]
                c_lbl = next_lbl

        fo_st = max(0.0, total_dur - 0.50)
        if with_cuda_ov:
            f_fc.append(
                f"{c_lbl}tpad=stop_mode=clone:stop_duration=0.25,"
                f"fade=t=in:st=0:d=0.20:color=black,"
                f"fade=t=out:st={fo_st:.3f}:d=0.50:color=black,"
                f"format=yuv420p,hwupload_cuda[base_cu]"
            )
            f_fc.append(
                f"[{ov_i}:v]fps={fps},format=rgba,"
                f"fade=t=in:st=0:d=0.20:alpha=1,"
                f"fade=t=out:st={fo_st:.3f}:d=0.50:alpha=1,"
                f"format=yuva420p,hwupload_cuda[ov_cu]"
            )
            f_fc.append("[base_cu][ov_cu]overlay_cuda=0:0:shortest=1[vfinal]")
        else:
            f_pix = "nv12" if final_enc == "h264_qsv" else "yuv420p"
            f_fc.append(f"[{ov_i}:v]fps={fps},format=rgba[ov]")
            f_fc.append(
                f"{c_lbl}[ov]overlay=0:0:shortest=1,"
                f"tpad=stop_mode=clone:stop_duration=0.25,"
                f"fade=t=in:st=0:d=0.20:color=black,"
                f"fade=t=out:st={fo_st:.3f}:d=0.50:color=black,"
                f"format={f_pix}[vfinal]"
            )
        return f_inputs, ";".join(f_fc), aud_i, c_dur

    chunk_infos = []
    if use_chunking:
        chunks = [segments[i:i + cs] for i in range(0, len(segments), cs)]
        print(f"Auto-chunking {len(segments)} clips into {len(chunks)} parallel xfade groups (chunk_size={cs}, workers=2, hw_dec={hw_dec or 'cpu'}, enc={fast_enc})...", flush=True)

        def render_chunk(ci_ch):
            ci, ch = ci_ch
            out_ch = os.path.join(chunk_dir, f"chunk_{ci:02d}.mp4")
            if len(ch) == 1:
                run_ffmpeg(["ffmpeg", "-y", "-i", seg_paths[ch[0]["idx"]], "-c", "copy", out_ch], f"Chunk {ci}")
                ch_dur = ch[0]["gross_dur"]
            else:
                def build_chunk_cmd(use_dec: bool):
                    c_inputs = []
                    c_fc = []
                    dp = vid_dec if use_dec else []
                    for local_i, s in enumerate(ch):
                        c_inputs += [*dp, "-i", seg_paths[s["idx"]]]
                        c_fc.append(f"[{local_i}:v]settb=1/{fps},fps={fps},format=yuv420p[s{local_i}]")
                    c_cur = "[s0]"
                    c_cum = ch[0]["gross_dur"]
                    for local_i in range(len(ch) - 1):
                        d_i = ch[local_i]["trans_dur"]
                        tr_type = str(ch[local_i]["transition"] or "").strip().lower()
                        c_next = f"[xf{local_i}]"
                        if d_i <= 0.0001 or tr_type in ("cut", "none", ""):
                            c_fc.append(f"{c_cur}[s{local_i+1}]concat=n=2:v=1:a=0{c_next}")
                            c_cum = c_cum + ch[local_i + 1]["gross_dur"]
                        else:
                            offset = max(0.0, c_cum - d_i)
                            c_fc.append(f"{c_cur}[s{local_i+1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{c_next}")
                            c_cum = offset + ch[local_i + 1]["gross_dur"]
                        c_cur = c_next
                    return [
                        "ffmpeg", "-y", *c_inputs,
                        "-filter_complex", ";".join(c_fc),
                        "-map", c_cur,
                        *encoder_args(fast_enc, "chunk", h264_level),
                        "-r", str(fps), "-video_track_timescale", str(fps),
                        *bt709_args(fast_enc),
                        "-an", out_ch,
                    ], c_cum

                cmd_ch, c_cum = build_chunk_cmd(bool(vid_dec))
                try:
                    run_ffmpeg(cmd_ch, f"Chunk {ci}")
                except RuntimeError:
                    if vid_dec:
                        print(f"  [hwdec fallback] chunk_{ci:02d}: retrying with CPU decode", flush=True)
                        cmd_ch_cpu, c_cum = build_chunk_cmd(False)
                        run_ffmpeg(cmd_ch_cpu, f"Chunk {ci} CPU-dec")
                    else:
                        raise
                ch_dur = probe_dur(out_ch)
                print(f"  Chunk {ci:02d}: {len(ch)} clips -> {ch_dur:.3f}s (expected ~{c_cum:.3f}s)", flush=True)
            last_seg = ch[-1]
            return ci, {
                "path": out_ch,
                "dur": ch_dur,
                "transition": last_seg["transition"],
                "trans_dur": last_seg["trans_dur"],
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as cex:
            chunk_infos = [info for _, info in sorted(cex.map(render_chunk, enumerate(chunks)))]

        c_cum_b = chunk_infos[0]["dur"]
        for ci in range(len(chunk_infos) - 1):
            d_i = chunk_infos[ci]["trans_dur"]
            tr_type = str(chunk_infos[ci]["transition"] or "").strip().lower()
            if d_i <= 0.0001 or tr_type in ("cut", "none", ""):
                print(f"  Boundary cut {ci}->{ci+1} @ {c_cum_b:.3f}s", flush=True)
                c_cum_b += chunk_infos[ci + 1]["dur"]
            else:
                offset = max(0.0, c_cum_b - d_i)
                print(f"  Boundary xfade {ci}->{ci+1}: {tr_type} dur={d_i:.4f}s @ offset={offset:.3f}s", flush=True)
                c_cum_b = offset + chunk_infos[ci + 1]["dur"]

    def make_final_cmd(with_hw_dec: bool, with_cuda_ov: bool):
        f_inputs, fc_s, aud_i, c_dur = build_final_graph(with_hw_dec, with_cuda_ov)
        hw_init = ["-init_hw_device", "cuda=cu:0", "-filter_hw_device", "cu"] if with_cuda_ov else []
        return [
            "ffmpeg", "-y", *hw_init, *f_inputs,
            "-filter_complex", fc_s,
            "-map", "[vfinal]",
            "-map", f"{aud_i}:a",
            *encoder_args(final_enc, "final", h264_level, cuda_frames=with_cuda_ov),
            *bt709_args(final_enc, cuda_frames=with_cuda_ov),
            "-r", str(fps),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            "-t", f"{total_dur:.3f}",
            args.out,
        ], fc_s, c_dur

    cmd_final, fc_str, cum_dur = make_final_cmd(bool(vid_dec), use_cuda_overlay)
    fc_log = os.path.join(work_dir, "filter_complex.txt")
    with open(fc_log, "w", encoding="utf-8") as f:
        f.write(fc_str)

    print(
        f"Final composite @ {fps} fps (enc={final_enc}, overlay={'cuda' if use_cuda_overlay else 'cpu'}, "
        f"hw_dec={hw_dec or 'cpu'}, H.264 High {h264_level}, expected ~{cum_dur:.2f}s -> trimmed {total_dur:.2f}s)...",
        flush=True,
    )
    try:
        run_ffmpeg(cmd_final, "Final composite")
    except RuntimeError:
        if use_cuda_overlay:
            print("  [overlay_cuda fallback] retrying Stage C with CPU overlay", flush=True)
            try:
                cmd_fb, fc_fb, _ = make_final_cmd(bool(vid_dec), False)
                with open(fc_log, "w", encoding="utf-8") as f:
                    f.write(fc_fb)
                run_ffmpeg(cmd_fb, "Final composite (CPU overlay)")
            except RuntimeError:
                if vid_dec:
                    print("  [hwdec fallback] retrying Stage C with CPU decode + CPU overlay", flush=True)
                    cmd_fb2, fc_fb2, _ = make_final_cmd(False, False)
                    with open(fc_log, "w", encoding="utf-8") as f:
                        f.write(fc_fb2)
                    run_ffmpeg(cmd_fb2, "Final composite (CPU dec+ov)")
                else:
                    raise
        elif vid_dec:
            print("  [hwdec fallback] retrying Stage C with CPU decode", flush=True)
            cmd_fb2, fc_fb2, _ = make_final_cmd(False, False)
            with open(fc_log, "w", encoding="utf-8") as f:
                f.write(fc_fb2)
            run_ffmpeg(cmd_fb2, "Final composite (CPU dec)")
        else:
            raise
    print(f"DONE! Saved: {args.out} ({os.path.getsize(args.out)} bytes)")

    if args.upload_folder_id:
        print(f"Uploading {args.out} to Google Drive folder {args.upload_folder_id}...", flush=True)
        up = subprocess.check_output(
            ["gdrive", "mutate", "upload", args.out, "--parent", args.upload_folder_id, "--json"],
            text=True,
        )
        print("Upload response:", up.strip())


if __name__ == "__main__":
    main()
