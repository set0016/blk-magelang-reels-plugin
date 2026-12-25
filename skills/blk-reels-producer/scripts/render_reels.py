#!/usr/bin/env python3
"""Render 1080x1920 Reels video (60 fps final / 30 fps draft, bt709 SDR) with fast slide/wipe xfade transitions."""
import argparse
import concurrent.futures
import json
import os
import subprocess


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
    ap.add_argument("--out", required=True)
    ap.add_argument("--upload-folder-id", default=None, help="Optional Google Drive folder ID for auto-upload")
    args = ap.parse_args()

    fps = 30 if args.draft else int(args.fps)
    default_trans_dur = round(11 / 60.0, 4)  # 11 frames @ 60fps (~0.1833s)
    if args.brand and os.path.isfile(args.brand):
        with open(args.brand, encoding="utf-8") as f:
            brand = json.load(f)
        if not args.draft and args.fps == 60:
            fps = int(brand.get("video", {}).get("fps", fps))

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
    os.makedirs(seg_dir, exist_ok=True)

    total_dur = float(vp["total_dur"])
    sched_by_id = {b["id"]: b for b in vp["schedule"]}

    raw_clips = []
    for grp in tl["clip_groups"]:
        blk = sched_by_id[grp["block_id"]]
        b_start, b_end = blk["start"], blk["end"]
        is_break = (blk["type"] == "music_break")
        items = grp["clips"]
        w_sum = sum(it.get("weight", 1.0) for it in items)
        cur_t = b_start
        for k, it in enumerate(items):
            share = (b_end - b_start) * (it.get("weight", 1.0) / w_sum)
            t_next = b_end if k == len(items) - 1 else (cur_t + share)
            raw_clips.append({
                "cid": it["clip_id"],
                "src_ss": float(it.get("src_ss", 1.0)),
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
            # Enforce crisp 10-12 frame window @ 60fps (0.167s-0.200s) for slide/wipe transitions
            if fps == 60 and rc["transition"] in ("slideleft", "slideright", "wipeleft", "wiperight", "slideup", "slidedown"):
                d_raw = max(10.0 / fps, min(12.0 / fps, d_raw))
            d_i = min(d_raw, slot_dur * 0.40, next_slot * 0.40)
            d_i = round(round(d_i * fps) / fps, 4)
        else:
            d_i = 0.0

        gross_dur = slot_dur + d_i
        n_frames = max(15, int(round(gross_dur * fps)))
        gross_dur = n_frames / fps

        info = meta[rc["cid"]]
        src_path = os.path.join(clips_dir, info["file"])
        src_ss = rc["src_ss"]
        if src_ss + gross_dur > info["dur"] - 0.15:
            src_ss = max(0.0, info["dur"] - gross_dur - 0.15)

        segments.append({
            "idx": i,
            "cid": rc["cid"],
            "src": src_path,
            "src_ss": src_ss,
            "gross_dur": gross_dur,
            "n_frames": n_frames,
            "motion": rc["motion"],
            "transition": rc["transition"],
            "trans_dur": d_i,
            "is_break": rc["is_break"],
        })

    print(f"Rendering {len(segments)} clips @ {fps} fps with crisp slide/wipe xfade overlaps (4 workers)...", flush=True)

    def render_seg(seg):
        out_seg = os.path.join(seg_dir, f"seg_{seg['idx']:02d}.mp4")
        dur = seg["gross_dur"]
        mot = seg["motion"]

        if mot == "break_in":
            z_expr = f"1.01+0.075*(t/{dur:.4f})+0.03*exp(-t*10)"
        elif mot == "break_pulse":
            z_expr = "1.02+0.055*exp(-mod(t,0.50)*12)"
        elif mot == "out":
            z_expr = f"1.048-0.048*(t/{dur:.4f})"
        else:
            z_expr = f"1.00+0.048*(t/{dur:.4f})"

        eq_str = (
            "eq=contrast=1.08:saturation=1.16:brightness=0.00"
            if seg["is_break"]
            else "eq=contrast=1.05:saturation=1.10:brightness=0.01"
        )

        vf = ",".join([
            "scale=1080:1920:force_original_aspect_ratio=increase",
            "crop=1080:1920",
            "setsar=1",
            f"fps={fps}",
            f"settb=1/{fps}",
            "setpts=PTS-STARTPTS",
            f"scale=w='trunc(1080*({z_expr})/2)*2':h='trunc(1920*({z_expr})/2)*2':eval=frame",
            "crop=1080:1920",
            eq_str,
            "unsharp=3:3:0.38:3:3:0.0",
            "vignette=PI/6.5",
            "format=yuv420p"
        ])
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{seg['src_ss']:.3f}",
            "-t", f"{dur + 0.6:.3f}",
            "-i", seg["src"],
            "-vf", vf,
            "-frames:v", str(seg["n_frames"]),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-video_track_timescale", str(fps),
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-an", out_seg
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Seg {seg['idx']} ({seg['cid']}) failed:\n{r.stderr[-600:]}")
        return seg["idx"], out_seg

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        done = sorted(ex.map(render_seg, segments))

    inputs = []
    for _, seg_path in done:
        inputs += ["-i", seg_path]
    ov_idx = len(done)
    aud_idx = len(done) + 1
    inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

    fc = []
    for i in range(len(done)):
        fc.append(f"[{i}:v]settb=1/{fps},fps={fps},format=yuv420p[s{i}]")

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

    fade_out_st = max(0.0, total_dur - 0.50)
    fc.append(f"[{ov_idx}:v]fps={fps},format=rgba[ov]")
    fc.append(
        f"{cur_lbl}[ov]overlay=0:0:shortest=1,"
        f"fade=t=in:st=0:d=0.20:color=black,"
        f"fade=t=out:st={fade_out_st:.3f}:d=0.50:color=black[vfinal]"
    )

    fc_script = os.path.join(work_dir, "filter_complex.txt")
    with open(fc_script, "w", encoding="utf-8") as f:
        f.write(";\n".join(fc))

    cmd_final = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex_script", fc_script,
        "-map", "[vfinal]",
        "-map", f"{aud_idx}:a",
        "-c:v", "libx264", "-profile:v", "high", "-level", h264_level,
        "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        args.out
    ]

    print(
        f"Chaining {len(done)-1} slide/wipe xfade transitions @ {fps} fps (H.264 High {h264_level}, "
        f"expected ~{cum_dur:.2f}s -> trimmed {total_dur:.2f}s)...",
        flush=True,
    )
    r = subprocess.run(cmd_final, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1800:])
        raise RuntimeError("Final xfade composite failed!")

    print(f"DONE! Saved: {args.out} ({os.path.getsize(args.out)} bytes)")

    if args.upload_folder_id:
        print(f"Uploading {args.out} to Google Drive folder {args.upload_folder_id}...", flush=True)
        up = subprocess.check_output(
            ["gdrive", "mutate", "upload", args.out, "--parent", args.upload_folder_id, "--json"],
            text=True
        )
        print("Upload response:", up.strip())


if __name__ == "__main__":
    main()
