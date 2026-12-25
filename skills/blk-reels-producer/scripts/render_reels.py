#!/usr/bin/env python3
"""Render 1080x1920 Reels video (60 fps final / 30 fps draft, bt709 SDR) — v1.6.0.

Key upgrades:
- 5-7x faster native YUV420P cinematic pipeline (lutyuv S-curve/WB/sat BEFORE fps=60,
  vignette:eval=init, fast_bilinear zoom) + opt-in --rgb-grade for legacy RGB curves
- Full GPU acceleration on Stage A, B, AND Stage C (NVENC -> QSV -> AMF -> libx264)
  with h264_metadata bt709 bitstream filter for exact bt709/High 4.2 compliance (--cpu-final opt-out)
- Clear diagnostic note if NVIDIA driver is too old for FFmpeg 9.1 NVENC (cuMemAllocAsync)
- Native 2- or 3-photo/video full-screen landscape collage ("fit": "collage", "extra_clip_ids": [...])
  so 16:9 photos fill 1080x1920 cleanly (3x 1080x633 or 2x 1080x955) with zero empty blur bars
- PIL pre-composed "fit": "framed" with "frame_y", "trim_top_px", zero-drift tpad
"""
import argparse
import concurrent.futures
import json
import os
import re
import statistics
import subprocess
from PIL import Image, ImageDraw, ImageFilter, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

DEFAULT_CINEMATIC_GRADE = {
    "enabled": True,
    "fast_yuv_grade": True,
    "auto_normalize_camera": True,
    "auto_normalize_saturation": True,
    "target_luma": 120.0,
    "max_brightness_shift": 0.10,
    "max_gamma_shift": 0.16,
    "wb_strength": 0.55,
    "max_wb_shift": 0.08,
    "target_sat": 22.0,
    "max_sat_shift": 0.14,
    "curves": "m='0/0.025 0.25/0.22 0.5/0.51 0.75/0.78 1/0.97'",
    "colorbalance": "rs=-0.020:gs=0.000:bs=0.028:rm=0.016:gm=0.008:bm=-0.010:rh=0.024:gh=0.008:bh=-0.018",
    "contrast": 1.06,
    "saturation": 1.08,
    "unsharp": "3:3:0.32:3:3:0.0",
    "vignette": "PI/8.0",
}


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
            if enc != "h264_nvenc" and requested == "auto" and "cuMemAllocAsync" in nvenc_err:
                print(
                    f"[hwaccel] h264_nvenc unavailable (update NVIDIA driver >=551.x to unlock NVENC); using {enc}.",
                    flush=True,
                )
            return enc
        if enc == "h264_nvenc":
            nvenc_err = (r.stderr or "") + (r.stdout or "")
    return "libx264"


def encoder_args(enc: str, quality: str = "seg", level: str = "4.2") -> list:
    if enc == "h264_nvenc":
        if quality == "final":
            return ["-c:v", "h264_nvenc", "-profile:v", "high", "-level", level, "-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-pix_fmt", "yuv420p"]
        cq = "19" if quality == "seg" else "18"
        return ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "vbr", "-cq", cq, "-b:v", "0", "-pix_fmt", "yuv420p"]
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


def bt709_args(enc: str) -> list:
    args = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    if enc != "libx264":
        args += ["-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"]
    return args


def cover_crop_pil(im: Image.Image, tw: int, th: int) -> Image.Image:
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    r = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = (nh - th) // 2
    return r.crop((x0, y0, x0 + tw, y0 + th))


def precompose_framed_image(src_path: str, out_png: str, frame_y: int = 860, max_fh: int = 860, trim_top_px: int = 0) -> str:
    W, H = 1080, 1920
    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if trim_top_px > 0 and trim_top_px < im.height // 2:
            im = im.crop((0, trim_top_px, im.width, im.height))
        iw, ih = im.size
        sw, sh_bg = W // 4, H // 4
        bg = cover_crop_pil(im, sw, sh_bg).filter(ImageFilter.GaussianBlur(9)).resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")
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


def precompose_collage_images(paths: list, out_png: str, max_bottom_y: int = 1920, gap: int = 10) -> str:
    """Stack 2 or 3 landscape photos cleanly to fill 1080x1920 (no empty blur bars!)."""
    W, H = 1080, 1920
    n = len(paths)
    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    total_h = max(400, min(H, int(max_bottom_y)))
    panel_h = (total_h - gap * (n - 1)) // n
    draw = ImageDraw.Draw(canvas)
    for idx, p in enumerate(paths):
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            panel = cover_crop_pil(im, W, panel_h)
        y0 = idx * (panel_h + gap)
        canvas.paste(panel, (0, y0))
        # Crisp subtle divider highlights between stacked panels
        if idx > 0:
            draw.line([(0, y0), (W, y0)], fill=(255, 255, 255), width=2)
        if idx < n - 1:
            draw.line([(0, y0 + panel_h - 1), (W, y0 + panel_h - 1)], fill=(255, 255, 255), width=2)
    canvas.save(out_png)
    return out_png


def measure_clip_color_stats(src_path: str, src_ss: float, dur: float, is_image: bool = False) -> dict:
    y_vals, u_vals, v_vals, s_vals = [], [], [], []
    fracs = (0.0,) if is_image else (0.20, 0.50, 0.80)
    for frac in fracs:
        cmd = ["ffmpeg", "-v", "error"]
        if not is_image:
            cmd += ["-ss", f"{max(0.0, src_ss + dur * frac):.3f}"]
        cmd += ["-i", src_path, "-frames:v", "1", "-vf", "scale=160:-2,signalstats,metadata=mode=print:file=-", "-f", "null", "-"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        txt = r.stdout + "\n" + r.stderr
        my = re.search(r"YAVG=([0-9.]+)", txt)
        mu = re.search(r"UAVG=([0-9.]+)", txt)
        mv = re.search(r"VAVG=([0-9.]+)", txt)
        ms = re.search(r"SATAVG=([0-9.]+)", txt)
        if my and mu and mv:
            y_vals.append(float(my.group(1)))
            u_vals.append(float(mu.group(1)))
            v_vals.append(float(mv.group(1)))
            if ms:
                s_vals.append(float(ms.group(1)))
    if not y_vals:
        return {"yavg": 120.0, "uavg": 128.0, "vavg": 128.0, "satavg": 22.0, "ok": False}
    return {
        "yavg": statistics.median(y_vals),
        "uavg": statistics.median(u_vals),
        "vavg": statistics.median(v_vals),
        "satavg": statistics.median(s_vals) if s_vals else 22.0,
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
):
    filters = []
    notes = []
    b_corr, g_corr, wb_r, wb_b, sat_mult = 0.0, 1.0, 0.0, 0.0, 1.0

    if use_norm:
        if not is_image:
            cinfo = probe_color_info(src_path)
            is_hdr = cinfo["transfer"] in ("arib-std-b67", "smpte2084")
            is_bt2020 = "bt2020" in cinfo["space"] or "bt2020" in cinfo["primaries"]
            if is_hdr:
                filters.append(
                    "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable,"
                    "zscale=p=bt709:t=bt709:m=bt709:r=tv,format=yuv420p"
                )
                notes.append("hdr->bt709")
            elif is_bt2020:
                filters.append("colorspace=all=bt709:fast=1")
                notes.append("bt2020->bt709")

        st = measure_clip_color_stats(src_path, src_ss, dur, is_image=is_image)
        if st["ok"]:
            target_luma = float(grade_cfg.get("target_luma", 120.0))
            max_b = float(grade_cfg.get("max_brightness_shift", 0.10))
            max_g = float(grade_cfg.get("max_gamma_shift", 0.16))
            wb_str = float(grade_cfg.get("wb_strength", 0.55))
            max_wb = float(grade_cfg.get("max_wb_shift", 0.08))

            b_corr = clamp((target_luma - st["yavg"]) / 255.0 * 0.45, -max_b, max_b)
            g_corr = clamp(1.0 + (target_luma - st["yavg"]) / 255.0 * 0.65, 1.0 - max_g, 1.0 + max_g)
            du = (128.0 - st["uavg"]) / 128.0
            dv = (128.0 - st["vavg"]) / 128.0
            wb_b = clamp(du * wb_str, -max_wb, max_wb)
            wb_r = clamp(dv * wb_str, -max_wb, max_wb)

            sat_note = ""
            if grade_cfg.get("auto_normalize_saturation", True):
                t_sat = float(grade_cfg.get("target_sat", 22.0))
                max_s = float(grade_cfg.get("max_sat_shift", 0.14))
                sat_mult = clamp(1.0 + (t_sat - st["satavg"]) / 60.0 * 0.45, 1.0 - max_s, 1.0 + max_s)
                sat_note = f",S={st['satavg']:.0f}x{sat_mult:.2f}"
            notes.append(f"Y={st['yavg']:.0f}(b{b_corr:+.2f},g{g_corr:.2f},wbR{wb_r:+.2f},wbB{wb_b:+.2f}{sat_note})")

    if use_grade and fast_yuv:
        # Native YUV420P 256-entry LUT cinematic look (~7.5x faster than RGB curves+colorbalance!)
        tot_sat = float(grade_cfg.get("saturation", 1.08)) * sat_mult
        g_exp = 1.0 / max(0.70, g_corr)
        b_shift = b_corr * 155.0
        u_shift = wb_b * 26.0 + 1.4  # subtle cool shadow cinema tint
        v_shift = wb_r * 26.0 + 1.0  # subtle warm skin highlight bias
        y_expr = (
            f"clip(16+219*(0.025+0.945*(pow(clip((val-16)/219\\,0\\,1)\\,{g_exp:.4f})"
            f"-0.032*sin(6.2832*pow(clip((val-16)/219\\,0\\,1)\\,{g_exp:.4f}))))"
            f"+{b_shift:.2f}\\,16\\,235)"
        )
        u_expr = f"clip(128+(val-128)*{tot_sat:.3f}+{u_shift:.2f}\\,16\\,240)"
        v_expr = f"clip(128+(val-128)*{tot_sat:.3f}+{v_shift:.2f}\\,16\\,240)"
        contrast = float(grade_cfg.get("contrast", 1.06))
        vignette = grade_cfg.get("vignette", "PI/8.0")
        filters.extend([
            f"lutyuv=y='{y_expr}':u='{u_expr}':v='{v_expr}'",
            f"eq=contrast={contrast:.3f}",
            f"vignette={vignette}:eval=init",
        ])
        notes.append("cine-yuv")
    elif use_grade:
        if use_norm:
            filters.append(f"eq=brightness={b_corr:.4f}:gamma={g_corr:.4f}")
            filters.append(f"colorbalance=rm={wb_r:.4f}:bm={wb_b:.4f}:rh={wb_r * 0.7:.4f}:bh={wb_b * 0.7:.4f}")
        curves = grade_cfg.get("curves", DEFAULT_CINEMATIC_GRADE["curves"])
        cb = grade_cfg.get("colorbalance", DEFAULT_CINEMATIC_GRADE["colorbalance"])
        contrast = float(grade_cfg.get("contrast", DEFAULT_CINEMATIC_GRADE["contrast"]))
        sat = float(grade_cfg.get("saturation", DEFAULT_CINEMATIC_GRADE["saturation"])) * sat_mult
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
            f"eq=contrast=1.05:saturation={1.08 * sat_mult:.3f}",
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
                "motion": it.get("motion", "break_in" if is_break else ("in" if len(raw_clips) % 2 == 0 else "out")),
                "transition": it.get("transition", "slideleft"),
                "trans_dur": float(it.get("trans_dur", default_trans_dur)),
                "is_break": is_break,
            })
            cur_t = t_next

    raw_clips[0]["t_start"] = 0.0
    for i in range(len(raw_clips) - 1):
        raw_clips[i]["t_end"] = raw_clips[i + 1]["t_start"]
    raw_clips[-1]["t_end"] = total_dur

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
            d_raw = rc["trans_dur"]
            if fps == 60 and rc["transition"] in ("slideleft", "slideright", "wipeleft", "wiperight", "slideup", "slidedown"):
                d_raw = max(10.0 / fps, min(12.0 / fps, d_raw))
            d_i = min(d_raw, slot_dur * 0.40, next_slot * 0.40)
            d_i = round(round(d_i * fps) / fps, 4)
        else:
            d_i = 0.0

        gross_dur = slot_dur + d_i
        n_frames = max(15, int(round(gross_dur * fps)))
        gross_dur = n_frames / float(fps)

        src_path, is_image, src_dur = resolve_path(rc["cid"])
        src_ss = 0.0 if is_image else rc["src_ss"]
        if not is_image and src_ss + gross_dur > src_dur - 0.12:
            src_ss = max(0.0, src_dur - gross_dur - 0.12)

        extra_paths = [resolve_path(ec)[0] for ec in rc["extra_clip_ids"] if ec in meta]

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
            "motion": rc["motion"],
            "transition": rc["transition"],
            "trans_dur": d_i,
            "is_break": rc["is_break"],
        })

    print(
        f"Rendering {len(segments)} clips @ {fps} fps "
        f"(stage_enc={fast_enc}, final_enc={final_enc}, grade={'yuv-fast' if fast_yuv else 'rgb'}, auto_norm={use_norm})...",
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
        mot = seg["motion"]
        cx = seg["crop_x"]
        trim_top = seg["trim_top_px"]

        if mot == "break_in":
            z_expr = f"1.010+0.075*min(1\\,t/{dur:.4f})+0.030*exp(-t*10)"
        elif mot == "break_pulse":
            z_expr = "1.020+0.055*exp(-mod(t\\,0.50)*12)"
        elif mot == "out":
            z_expr = f"max(1.004\\,1.052-0.048*(t/{dur:.4f}))"
        else:
            z_expr = f"1.004+0.048*min(1\\,t/{dur:.4f})"

        color_filters, note = build_color_filters(
            seg["src"], seg["src_ss"], dur, grade_cfg, use_grade, use_norm,
            is_image=seg["is_image"], fast_yuv=fast_yuv,
        )
        # Apply color grading & static vignette BEFORE fps=60 (native 30fps = 2x less CPU work!)
        pre_grade_chain = ",".join(color_filters)
        zoom_pix = "nv12" if fast_enc == "h264_qsv" else "yuv420p"
        post_fps_zoom = ",".join([
            f"fps={fps}",
            f"settb=1/{fps}",
            "setpts=PTS-STARTPTS",
            f"scale=w='max(1080\\,trunc(1080*({z_expr})/2)*2)':h='max(1920\\,trunc(1920*({z_expr})/2)*2)':eval=frame:flags=fast_bilinear",
            "crop=1080:1920",
            f"format={zoom_pix}",
        ])

        pre_trim = f"crop=iw:ih-{trim_top}:0:{trim_top}," if trim_top > 0 else ""

        if seg["fit"] == "collage" and seg["extra_paths"]:
            all_paths = [seg["src"]] + seg["extra_paths"][:2]
            n_p = len(all_paths)
            fg_note = f"collage({n_p})"
            if seg["is_image"]:
                c_png = os.path.join(seg_dir, f"collage_{seg['idx']:02d}.png")
                precompose_collage_images(all_paths, c_png, max_bottom_y=seg["collage_max_y"])
                inp = ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", c_png]
                vf_args = ["-vf", f"setsar=1,{pre_grade_chain},{post_fps_zoom}"]
            else:
                panel_h = (1920 - 10 * (n_p - 1)) // n_p
                inp = []
                fc_parts = []
                lbls = []
                for pi, pp in enumerate(all_paths):
                    inp += ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{dur + 0.8:.3f}", "-i", pp]
                    fc_parts.append(
                        f"[{pi}:v]scale=1080:{panel_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                        f"crop=1080:{panel_h},setsar=1,pad=1080:{panel_h + (10 if pi < n_p - 1 else 0)}:0:0:color=#0F172A[p{pi}]"
                    )
                    lbls.append(f"[p{pi}]")
                fc_parts.append(f"{''.join(lbls)}vstack=inputs={n_p},crop=1080:1920,{pre_grade_chain},{post_fps_zoom}[vout]")
                vf_args = ["-filter_complex", ";".join(fc_parts), "-map", "[vout]"]
        elif seg["fit"] == "framed" and seg["is_image"]:
            fg_note = f"framed(pil,y={seg['frame_y']})"
            framed_png = os.path.join(seg_dir, f"framed_{seg['idx']:02d}.png")
            precompose_framed_image(seg["src"], framed_png, frame_y=seg["frame_y"], max_fh=seg["frame_max_h"], trim_top_px=trim_top)
            inp = ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", framed_png]
            vf_args = ["-vf", f"setsar=1,{pre_grade_chain},{post_fps_zoom}"]
        elif seg["fit"] == "framed":
            fg_note = f"framed(vid,y={seg['frame_y']})"
            inp = ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{dur + 0.8:.3f}", "-i", seg["src"]]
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
            inp = (
                ["-loop", "1", "-framerate", "30", "-t", f"{dur + 0.5:.3f}", "-i", seg["src"]]
                if seg["is_image"]
                else ["-ss", f"{seg['src_ss']:.3f}", "-t", f"{dur + 0.8:.3f}", "-i", seg["src"]]
            )
            vf_str = (
                f"{pre_trim}scale=1080:1920:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                f"crop=1080:1920:trunc((iw-1080)*{cx:.3f}/2)*2:trunc((ih-1920)*0.5/2)*2,"
                f"setsar=1,{pre_grade_chain},{post_fps_zoom}"
            )
            vf_args = ["-vf", vf_str]

        cmd = [
            "ffmpeg", "-y", *inp, *vf_args,
            "-frames:v", str(seg["n_frames"]),
            *encoder_args(fast_enc, "seg", h264_level),
            "-video_track_timescale", str(fps),
            *bt709_args(fast_enc),
            "-an", out_seg,
        ]
        run_ffmpeg(cmd, f"Seg {seg['idx']} ({seg['cid']})")
        trim_tag = f" trimTop={trim_top}" if trim_top > 0 else ""
        print(f"  OK seg_{seg['idx']:02d} ({seg['cid']}, {seg['n_frames']}f, {fg_note}{trim_tag}) [{note}]", flush=True)
        return seg["idx"], out_seg

    workers = 3 if fast_enc != "libx264" else 4
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        done = sorted(ex.map(render_seg, segments))

    seg_paths = [p for _, p in done]
    cs = max(2, int(args.chunk_size))
    use_chunking = len(segments) > cs

    if not use_chunking:
        inputs = []
        fc = []
        for i, seg_path in done:
            inputs += ["-i", seg_path]
            fc.append(f"[{i}:v]settb=1/{fps},fps={fps},format=yuv420p[s{i}]")
        ov_idx = len(done)
        aud_idx = len(done) + 1
        inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

        cur_lbl = "[s0]"
        cum_dur = segments[0]["gross_dur"]
        for i in range(len(done) - 1):
            d_i = segments[i]["trans_dur"]
            tr_type = segments[i]["transition"]
            offset = max(0.0, cum_dur - d_i)
            next_lbl = f"[xf{i}]"
            fc.append(f"{cur_lbl}[s{i + 1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{next_lbl}")
            cum_dur = offset + segments[i + 1]["gross_dur"]
            cur_lbl = next_lbl
    else:
        chunks = [segments[i:i + cs] for i in range(0, len(segments), cs)]
        chunk_infos = []
        print(f"Auto-chunking {len(segments)} clips into {len(chunks)} xfade groups (chunk_size={cs}, enc={fast_enc})...", flush=True)
        for ci, ch in enumerate(chunks):
            out_ch = os.path.join(chunk_dir, f"chunk_{ci:02d}.mp4")
            if len(ch) == 1:
                run_ffmpeg(["ffmpeg", "-y", "-i", seg_paths[ch[0]["idx"]], "-c", "copy", out_ch], f"Chunk {ci}")
                ch_dur = ch[0]["gross_dur"]
            else:
                c_inputs = []
                c_fc = []
                for local_i, s in enumerate(ch):
                    c_inputs += ["-i", seg_paths[s["idx"]]]
                    c_fc.append(f"[{local_i}:v]settb=1/{fps},fps={fps},format=yuv420p[s{local_i}]")
                c_cur = "[s0]"
                c_cum = ch[0]["gross_dur"]
                for local_i in range(len(ch) - 1):
                    d_i = ch[local_i]["trans_dur"]
                    tr_type = ch[local_i]["transition"]
                    offset = max(0.0, c_cum - d_i)
                    c_next = f"[xf{local_i}]"
                    c_fc.append(f"{c_cur}[s{local_i+1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{c_next}")
                    c_cum = offset + ch[local_i + 1]["gross_dur"]
                    c_cur = c_next
                run_ffmpeg([
                    "ffmpeg", "-y", *c_inputs,
                    "-filter_complex", ";".join(c_fc),
                    "-map", c_cur,
                    *encoder_args(fast_enc, "chunk", h264_level),
                    "-r", str(fps), "-video_track_timescale", str(fps),
                    *bt709_args(fast_enc),
                    "-an", out_ch,
                ], f"Chunk {ci}")
                ch_dur = probe_dur(out_ch)
                print(f"  Chunk {ci:02d}: {len(ch)} clips -> {ch_dur:.3f}s (expected ~{c_cum:.3f}s)", flush=True)
            last_seg = ch[-1]
            chunk_infos.append({
                "path": out_ch,
                "dur": ch_dur,
                "transition": last_seg["transition"],
                "trans_dur": last_seg["trans_dur"],
            })

        inputs = []
        fc = []
        for ci, info in enumerate(chunk_infos):
            inputs += ["-i", info["path"]]
            fc.append(f"[{ci}:v]settb=1/{fps},fps={fps},format=yuv420p[c{ci}]")
        ov_idx = len(chunk_infos)
        aud_idx = len(chunk_infos) + 1
        inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

        cur_lbl = "[c0]"
        cum_dur = chunk_infos[0]["dur"]
        for ci in range(len(chunk_infos) - 1):
            d_i = chunk_infos[ci]["trans_dur"]
            tr_type = chunk_infos[ci]["transition"]
            offset = max(0.0, cum_dur - d_i)
            next_lbl = f"[cxf{ci}]"
            fc.append(f"{cur_lbl}[c{ci+1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{next_lbl}")
            print(f"  Boundary xfade {ci}->{ci+1}: {tr_type} dur={d_i:.4f}s @ offset={offset:.3f}s", flush=True)
            cum_dur = offset + chunk_infos[ci + 1]["dur"]
            cur_lbl = next_lbl

    fade_out_st = max(0.0, total_dur - 0.50)
    final_pix = "nv12" if final_enc == "h264_qsv" else "yuv420p"
    fc.append(f"[{ov_idx}:v]fps={fps},format=rgba[ov]")
    fc.append(
        f"{cur_lbl}[ov]overlay=0:0:shortest=1,"
        f"tpad=stop_mode=clone:stop_duration=0.25,"
        f"fade=t=in:st=0:d=0.20:color=black,"
        f"fade=t=out:st={fade_out_st:.3f}:d=0.50:color=black,"
        f"format={final_pix}[vfinal]"
    )

    fc_str = ";".join(fc)
    fc_log = os.path.join(work_dir, "filter_complex.txt")
    with open(fc_log, "w", encoding="utf-8") as f:
        f.write(fc_str)

    cmd_final = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", fc_str,
        "-map", "[vfinal]",
        "-map", f"{aud_idx}:a",
        *encoder_args(final_enc, "final", h264_level),
        *bt709_args(final_enc),
        "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        args.out,
    ]

    print(
        f"Final composite @ {fps} fps (enc={final_enc}, H.264 High {h264_level}, "
        f"expected ~{cum_dur:.2f}s -> trimmed {total_dur:.2f}s)...",
        flush=True,
    )
    run_ffmpeg(cmd_final, "Final composite")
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
