#!/usr/bin/env python3
"""Render 1080x1920 Reels video (60 fps final / 30 fps draft, bt709 SDR) with:
- Per-camera exposure & white-balance auto-normalization (consistent across different phones/cameras)
- Unified cinematic film color grade across every segment (VO & music breaks alike)
- Auto-chunked fast slide/wipe xfade transitions (compatible with FFmpeg 9.1+)
"""
import argparse
import concurrent.futures
import json
import os
import re
import statistics
import subprocess


DEFAULT_CINEMATIC_GRADE = {
    "enabled": True,
    "auto_normalize_camera": True,
    "target_luma": 120.0,
    "max_brightness_shift": 0.10,
    "max_gamma_shift": 0.16,
    "wb_strength": 0.55,
    "max_wb_shift": 0.08,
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


def measure_clip_color_stats(src_path: str, src_ss: float, dur: float) -> dict:
    """Measure median YAVG, UAVG, VAVG across 3 frames of the segment via FFmpeg signalstats."""
    y_vals, u_vals, v_vals = [], [], []
    for frac in (0.18, 0.50, 0.82):
        t = max(0.0, src_ss + dur * frac)
        r = subprocess.run([
            "ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", src_path,
            "-frames:v", "1",
            "-vf", "scale=160:-2,signalstats,metadata=mode=print:file=-",
            "-f", "null", "-",
        ], capture_output=True, text=True)
        txt = r.stdout + "\n" + r.stderr
        my = re.search(r"YAVG=([0-9.]+)", txt)
        mu = re.search(r"UAVG=([0-9.]+)", txt)
        mv = re.search(r"VAVG=([0-9.]+)", txt)
        if my and mu and mv:
            y_vals.append(float(my.group(1)))
            u_vals.append(float(mu.group(1)))
            v_vals.append(float(mv.group(1)))
    if not y_vals:
        return {"yavg": 120.0, "uavg": 128.0, "vavg": 128.0, "ok": False}
    return {
        "yavg": statistics.median(y_vals),
        "uavg": statistics.median(u_vals),
        "vavg": statistics.median(v_vals),
        "ok": True,
    }


def build_color_filters(src_path: str, src_ss: float, dur: float, grade_cfg: dict, use_grade: bool, use_norm: bool):
    """Return (filters_list, summary_str) for consistent multi-camera cinematic grading."""
    filters = []
    notes = []

    if use_norm:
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

        st = measure_clip_color_stats(src_path, src_ss, dur)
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

            filters.append(f"eq=brightness={b_corr:.4f}:gamma={g_corr:.4f}")
            filters.append(
                f"colorbalance=rm={wb_r:.4f}:bm={wb_b:.4f}:rh={wb_r * 0.7:.4f}:bh={wb_b * 0.7:.4f}"
            )
            notes.append(f"Y={st['yavg']:.0f}(b{b_corr:+.2f},g{g_corr:.2f},wbR{wb_r:+.2f},wbB{wb_b:+.2f})")

    if use_grade:
        curves = grade_cfg.get("curves", DEFAULT_CINEMATIC_GRADE["curves"])
        cb = grade_cfg.get("colorbalance", DEFAULT_CINEMATIC_GRADE["colorbalance"])
        contrast = float(grade_cfg.get("contrast", DEFAULT_CINEMATIC_GRADE["contrast"]))
        sat = float(grade_cfg.get("saturation", DEFAULT_CINEMATIC_GRADE["saturation"]))
        unsharp = grade_cfg.get("unsharp", DEFAULT_CINEMATIC_GRADE["unsharp"])
        vignette = grade_cfg.get("vignette", DEFAULT_CINEMATIC_GRADE["vignette"])
        filters.extend([
            f"curves={curves}",
            f"colorbalance={cb}",
            f"eq=contrast={contrast:.3f}:saturation={sat:.3f}",
            f"unsharp={unsharp}",
            f"vignette={vignette}",
        ])
        notes.append("cine")
    else:
        filters.extend([
            "eq=contrast=1.05:saturation=1.08",
            "unsharp=3:3:0.32:3:3:0.0",
            "vignette=PI/7.0",
        ])

    return filters, " ".join(notes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--vo-plan", required=True)
    ap.add_argument("--clips-meta", required=True)
    ap.add_argument("--ov-concat", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--brand", default=None, help="Optional brand.json path")
    ap.add_argument("--fps", type=int, default=60, help="Output FPS (default: 60 final; use 30 for draft)")
    ap.add_argument("--draft", action="store_true", help="Shortcut for 30 fps fast draft render")
    ap.add_argument("--chunk-size", type=int, default=9, help="Auto-chunk xfade size (default: 9)")
    ap.add_argument("--no-cinematic-grade", action="store_true", help="Disable unified cinematic film grade")
    ap.add_argument("--no-auto-normalize", action="store_true", help="Disable per-camera exposure/WB normalization")
    ap.add_argument("--resume", action="store_true", help="Reuse cached segments with exact frame count")
    ap.add_argument("--out", required=True)
    ap.add_argument("--upload-folder-id", default=None, help="Optional Google Drive folder ID for auto-upload")
    args = ap.parse_args()

    fps = 30 if args.draft else int(args.fps)
    default_trans_dur = round(11 / float(fps), 4) if fps == 60 else round(5 / float(fps), 4)
    brand = {}
    if args.brand and os.path.isfile(args.brand):
        with open(args.brand, encoding="utf-8") as f:
            brand = json.load(f)
        if not args.draft and args.fps == 60:
            fps = int(brand.get("video", {}).get("fps", fps))

    grade_cfg = dict(DEFAULT_CINEMATIC_GRADE)
    grade_cfg.update(brand.get("cinematic_grade", {}))
    use_grade = bool(grade_cfg.get("enabled", True)) and (not args.no_cinematic_grade)
    use_norm = bool(grade_cfg.get("auto_normalize_camera", True)) and (not args.no_auto_normalize)

    h264_level = "4.2" if fps > 30 else "4.1"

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
            raw_clips.append({
                "cid": it["clip_id"],
                "src_ss": float(it.get("src_ss", 1.0)),
                "crop_x": float(it.get("crop_x", 0.5)),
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

        info = meta[rc["cid"]]
        src_path = info["file"] if os.path.isabs(info["file"]) else os.path.join(clips_dir, info["file"])
        src_ss = rc["src_ss"]
        if src_ss + gross_dur > float(info["dur"]) - 0.12:
            src_ss = max(0.0, float(info["dur"]) - gross_dur - 0.12)

        segments.append({
            "idx": i,
            "cid": rc["cid"],
            "src": src_path,
            "src_ss": src_ss,
            "crop_x": clamp(rc["crop_x"], 0.0, 1.0),
            "gross_dur": gross_dur,
            "n_frames": n_frames,
            "motion": rc["motion"],
            "transition": rc["transition"],
            "trans_dur": d_i,
            "is_break": rc["is_break"],
        })

    print(
        f"Rendering {len(segments)} clips @ {fps} fps "
        f"(cinematic_grade={use_grade}, auto_normalize={use_norm}, 4 workers)...",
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

        if mot == "break_in":
            z_expr = f"1.010+0.075*min(1\\,t/{dur:.4f})+0.030*exp(-t*10)"
        elif mot == "break_pulse":
            z_expr = "1.020+0.055*exp(-mod(t\\,0.50)*12)"
        elif mot == "out":
            z_expr = f"max(1.004\\,1.052-0.048*(t/{dur:.4f}))"
        else:
            z_expr = f"1.004+0.048*min(1\\,t/{dur:.4f})"

        color_filters, note = build_color_filters(
            seg["src"], seg["src_ss"], dur, grade_cfg, use_grade, use_norm
        )

        vf = ",".join([
            "scale=1080:1920:force_original_aspect_ratio=increase",
            f"crop=1080:1920:trunc((iw-1080)*{cx:.3f}/2)*2:trunc((ih-1920)*0.5/2)*2",
            "setsar=1",
            f"fps={fps}",
            f"settb=1/{fps}",
            "setpts=PTS-STARTPTS",
            f"scale=w='max(1080\\,trunc(1080*({z_expr})/2)*2)':h='max(1920\\,trunc(1920*({z_expr})/2)*2)':eval=frame",
            "crop=1080:1920",
            *color_filters,
            "format=yuv420p",
        ])
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{seg['src_ss']:.3f}",
            "-t", f"{dur + 0.8:.3f}",
            "-i", seg["src"],
            "-vf", vf,
            "-frames:v", str(seg["n_frames"]),
            "-c:v", "libx264", "-preset", "fast", "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-video_track_timescale", str(fps),
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-an", out_seg,
        ]
        run_ffmpeg(cmd, f"Seg {seg['idx']} ({seg['cid']})")
        print(f"  OK seg_{seg['idx']:02d} ({seg['cid']}, {seg['n_frames']}f) [{note}]", flush=True)
        return seg["idx"], out_seg

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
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
            print(f"  xfade {i:02d}->{i+1:02d}: {tr_type:11s} dur={d_i:.3f}s ({int(round(d_i * fps))}f) @ offset={offset:5.2f}s", flush=True)
            cum_dur = offset + segments[i + 1]["gross_dur"]
            cur_lbl = next_lbl
    else:
        chunks = [segments[i:i + cs] for i in range(0, len(segments), cs)]
        chunk_infos = []
        print(f"Auto-chunking {len(segments)} clips into {len(chunks)} xfade groups (chunk_size={cs})...", flush=True)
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
                    "-c:v", "libx264", "-preset", "fast", "-crf", "16",
                    "-pix_fmt", "yuv420p", "-r", str(fps),
                    "-video_track_timescale", str(fps),
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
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
    fc.append(f"[{ov_idx}:v]fps={fps},format=rgba[ov]")
    fc.append(
        f"{cur_lbl}[ov]overlay=0:0:shortest=1,"
        f"fade=t=in:st=0:d=0.20:color=black,"
        f"fade=t=out:st={fade_out_st:.3f}:d=0.50:color=black[vfinal]"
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
        "-c:v", "libx264", "-profile:v", "high", "-level", h264_level,
        "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        args.out,
    ]

    print(
        f"Final composite @ {fps} fps (H.264 High {h264_level}, "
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
