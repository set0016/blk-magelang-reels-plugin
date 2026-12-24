#!/usr/bin/env python3
"""Render 1080x1920 30fps bt709 Reels video with varied CapCut-style FFmpeg xfade transitions and overlays."""
import argparse
import concurrent.futures
import json
import os
import subprocess

FPS = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--vo-plan", required=True)
    ap.add_argument("--clips-meta", required=True)
    ap.add_argument("--ov-concat", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--upload-folder-id", default=None, help="Optional Google Drive folder ID for auto-upload")
    args = ap.parse_args()

    with open(args.timeline) as f:
        tl = json.load(f)
    with open(args.vo_plan) as f:
        vp = json.load(f)
    with open(args.clips_meta) as f:
        meta = json.load(f)

    clips_dir = os.path.dirname(os.path.abspath(args.clips_meta))
    work_dir = os.path.join(os.path.dirname(os.path.abspath(args.ov_concat)), "xfade_work")
    seg_dir = os.path.join(work_dir, "segments")
    os.makedirs(seg_dir, exist_ok=True)

    total_dur = float(vp["total_dur"])
    sched_by_id = {b["id"]: b for b in vp["schedule"]}

    # Expand clip plan anchored cleanly to exact VO/music_break block boundaries!
    # Each entry in tl["clip_groups"] maps a block_id to 1..K clips with weights + varied xfade transitions!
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
                "transition": it.get("transition", "smoothleft"),
                "trans_dur": float(it.get("trans_dur", 0.30)),
                "is_break": is_break,
            })
            cur_t = t_next

    # Stretch first/last clips and close tiny post_pause_sec gaps so clips are strictly contiguous
    raw_clips[0]["t_start"] = 0.0
    for i in range(len(raw_clips) - 1):
        raw_clips[i]["t_end"] = raw_clips[i + 1]["t_start"]
    raw_clips[-1]["t_end"] = total_dur

    # Compute exact frame-aligned segment durations WITH xfade outgoing overlap!
    # For N clips:
    #   clip i (i < N-1) has outgoing transition d_i; its rendered duration L_i = (t_end_i - t_start_i) + d_i
    #   Wait: with FFmpeg xfade, total length = sum(L_i) - sum(d_i).
    #   So if we set L_i = slot_dur_i + d_i (for i < N-1) and L_{N-1} = slot_dur_{N-1},
    #   then xfade offset_i = sum_{k=0..i}(L_k) - sum_{k=0..i}(d_k) = sum_{k=0..i}(slot_dur_k) = t_end_i!
    #   EVERY transition triggers right on t_end_i, and total length == sum(slot_dur) == total_dur EXACTLY!
    segments = []
    for i, rc in enumerate(raw_clips):
        slot_dur = rc["t_end"] - rc["t_start"]
        has_next = (i < len(raw_clips) - 1)
        # Clamp transition duration safely to <= 40% of either adjacent clip's slot duration
        if has_next:
            next_slot = raw_clips[i + 1]["t_end"] - raw_clips[i + 1]["t_start"]
            d_i = min(rc["trans_dur"], slot_dur * 0.40, next_slot * 0.40)
            d_i = round(round(d_i * FPS) / FPS, 4)
        else:
            d_i = 0.0

        gross_dur = slot_dur + d_i
        n_frames = max(15, int(round(gross_dur * FPS)))
        gross_dur = n_frames / FPS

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

    print(f"Rendering {len(segments)} clips with CapCut xfade overlaps (4 workers)...", flush=True)

    def render_seg(seg):
        out_seg = os.path.join(seg_dir, f"seg_{seg['idx']:02d}.mp4")
        dur = seg["gross_dur"]
        mot = seg["motion"]

        if mot == "break_in":
            # Dynamic punchy CapCut zoom-in during loud NO-VO music showcase!
            z_expr = f"1.01+0.075*(t/{dur:.4f})+0.03*exp(-t*10)"
        elif mot == "break_pulse":
            # Lively beat-bounce energy for welding sparks climax!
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
            "fps=30",
            "settb=1/30",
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
            "-video_track_timescale", "30",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-an", out_seg
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Seg {seg['idx']} ({seg['cid']}) failed:\n{r.stderr[-600:]}")
        return seg["idx"], out_seg

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        done = sorted(ex.map(render_seg, segments))

    # Build FFmpeg xfade chain across all N segments + overlay + dynamic audio mix in ONE clean pass!
    inputs = []
    for _, seg_path in done:
        inputs += ["-i", seg_path]
    ov_idx = len(done)
    aud_idx = len(done) + 1
    inputs += ["-f", "concat", "-safe", "0", "-i", args.ov_concat, "-i", args.audio]

    fc = []
    # Normalize timebase of each input stream before xfade
    for i in range(len(done)):
        fc.append(f"[{i}:v]settb=1/30,fps=30,format=yuv420p[s{i}]")

    cur_lbl = "[s0]"
    cum_dur = segments[0]["gross_dur"]
    for i in range(len(done) - 1):
        d_i = segments[i]["trans_dur"]
        tr_type = segments[i]["transition"]
        offset = max(0.0, cum_dur - d_i)
        next_lbl = f"[xf{i}]"
        fc.append(f"{cur_lbl}[s{i + 1}]xfade=transition={tr_type}:duration={d_i:.4f}:offset={offset:.4f}{next_lbl}")
        print(f"  xfade {i:02d}->{i+1:02d}: {tr_type:11s} dur={d_i:.2f}s @ offset={offset:5.2f}s", flush=True)
        cum_dur = offset + segments[i + 1]["gross_dur"]
        cur_lbl = next_lbl

    fade_out_st = max(0.0, total_dur - 0.55)
    fc.append(f"[{ov_idx}:v]fps=30,format=rgba[ov]")
    fc.append(
        f"{cur_lbl}[ov]overlay=0:0:shortest=1,"
        f"fade=t=in:st=0:d=0.25:color=black,"
        f"fade=t=out:st={fade_out_st:.3f}:d=0.55:color=black[vfinal]"
    )

    fc_script = os.path.join(work_dir, "filter_complex.txt")
    with open(fc_script, "w") as f:
        f.write(";\n".join(fc))

    cmd_final = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex_script", fc_script,
        "-map", "[vfinal]",
        "-map", f"{aud_idx}:a",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        args.out
    ]

    print(f"Chaining {len(done)-1} varied CapCut xfade transitions + overlays (expected ~{cum_dur:.2f}s -> trimmed {total_dur:.2f}s)...", flush=True)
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
