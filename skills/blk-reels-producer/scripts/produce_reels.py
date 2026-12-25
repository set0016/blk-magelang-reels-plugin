#!/usr/bin/env python3
"""Single-command end-to-end BLK Kabupaten Magelang Reels orchestrator + auto-verifier (v1.5.0).

Runs: BGM fetch (if needed) -> 3-RPM-safe VO -> dynamic audio mix -> parallel overlays
      -> GPU-accelerated 60 fps render -> automated verification (ffprobe, +faststart,
         ebur128, overlay safe-zone pixel audit, and 12-frame labeled verify_sheet.jpg).
"""
import argparse
import json
import os
import re
import struct
import subprocess
import sys
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def run_step(label: str, cmd: list):
    t0 = time.time()
    print(f"\n=== [{label}] ===", flush=True)
    subprocess.run(cmd, check=True)
    print(f"--- [{label}] done in {time.time() - t0:.2f}s ---", flush=True)


def check_faststart(mp4_path: str) -> bool:
    atoms = []
    with open(mp4_path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        f.seek(0)
        pos = 0
        while pos + 8 <= end and len(atoms) < 12:
            f.seek(pos)
            hdr = f.read(8)
            size, atype = struct.unpack(">I4s", hdr)
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            elif size == 0:
                size = end - pos
            atoms.append(atype.decode("ascii", "ignore"))
            pos += size
    return "moov" in atoms and "mdat" in atoms and atoms.index("moov") < atoms.index("mdat")


def verify_output(mp4_path: str, ov_dir: str, brand: dict, verify_sheet_path: str):
    print("\n=== [AUTO-VERIFY] ===", flush=True)
    sz = brand["video"]["safe_zone"]
    top_px = int(sz["top_px"])
    bottom_y = int(sz["bottom_y"])

    # 1. ffprobe stream & duration parity
    raw = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "stream=index,codec_type,codec_name,profile,level,width,height,r_frame_rate,pix_fmt,color_space,color_transfer,color_primaries,sample_rate,channels,duration,nb_frames",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json", mp4_path,
    ], text=True)
    info = json.loads(raw)
    v_st = next(s for s in info["streams"] if s["codec_type"] == "video")
    a_st = next(s for s in info["streams"] if s["codec_type"] == "audio")
    v_dur = float(v_st.get("duration", 0))
    a_dur = float(a_st.get("duration", 0))
    f_dur = float(info["format"].get("duration", 0))
    faststart = check_faststart(mp4_path)

    print(
        f"  VIDEO: {v_st['width']}x{v_st['height']} @ {v_st['r_frame_rate']} fps | "
        f"{v_st['codec_name']} {v_st.get('profile','')} L{v_st.get('level','')} | "
        f"{v_st.get('color_space','?')}/{v_st.get('color_transfer','?')}/{v_st.get('color_primaries','?')} | "
        f"dur={v_dur:.6f}s ({v_st.get('nb_frames','?')}f)"
    )
    print(f"  AUDIO: {a_st['codec_name']} {a_st['sample_rate']}Hz {a_st['channels']}ch | dur={a_dur:.6f}s")
    print(f"  FILE : {int(info['format']['size'])/1024/1024:.2f} MB | format_dur={f_dur:.6f}s | faststart={faststart} | |v-a|={abs(v_dur-a_dur):.4f}s")

    # 2. EBU R128 loudness check
    r = subprocess.run(
        ["ffmpeg", "-nostats", "-i", mp4_path, "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    eb = r.stderr
    mi = re.findall(r"I:\s*([-\d.]+)\s*LUFS", eb)
    ml = re.findall(r"LRA:\s*([-\d.]+)\s*LU", eb)
    mp = re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", eb)
    print(f"  AUDIO EBUR128: I={mi[-1] if mi else '?'} LUFS | LRA={ml[-1] if ml else '?'} LU | Peak={mp[-1] if mp else '?'} dBFS")

    # 3. Overlay safe-zone pixel audit
    fdir = os.path.join(ov_dir, "frames")
    top_bad = bot_bad = checked = 0
    if os.path.isdir(fdir):
        for fn in sorted(os.listdir(fdir)):
            if fn.endswith(".png"):
                a = np.array(Image.open(os.path.join(fdir, fn)))[:, :, 3]
                if a[:top_px, :].max() > 0:
                    top_bad += 1
                if a[bottom_y:, :].max() > 0:
                    bot_bad += 1
                checked += 1
    print(f"  SAFE ZONE AUDIT ({checked} overlays): Top(0-{top_px}px) violations={top_bad} | Bottom({bottom_y}-1920px) violations={bot_bad}")

    # 4. 12-frame labeled verification contact sheet
    tmp_vf = os.path.join(os.path.dirname(os.path.abspath(verify_sheet_path)), "_verify_frames")
    os.makedirs(tmp_vf, exist_ok=True)
    cols, rows = 4, 3
    cw, ch = 285, 530
    sheet = Image.new("RGB", (cols * cw, rows * ch), (12, 16, 24))
    draw = ImageDraw.Draw(sheet)
    fpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts", "SpaceGrotesk-Bold.ttf")
    font = ImageFont.truetype(fpath, 15) if os.path.isfile(fpath) else ImageFont.load_default()
    step = f_dur / 12.0
    for i in range(12):
        t = min(max(0.25, (i + 0.5) * step), max(0.25, f_dur - 0.35))
        jpg = os.path.join(tmp_vf, f"vf_{i:02d}.jpg")
        subprocess.run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", mp4_path, "-frames:v", "1", "-q:v", "2", jpg], check=True, capture_output=True)
        im = Image.open(jpg).convert("RGB")
        im.thumbnail((cw - 10, ch - 36), Image.Resampling.LANCZOS)
        r_i, c_i = divmod(i, cols)
        sheet.paste(im, (c_i * cw + (cw - im.width) // 2, r_i * ch + 4))
        draw.text((c_i * cw + 10, r_i * ch + ch - 28), f"t={t:5.2f}s", fill=(250, 204, 21), font=font)
    sheet.save(verify_sheet_path, quality=90)
    print(f"  VERIFY SHEET: {verify_sheet_path}")

    ok = faststart and abs(v_dur - a_dur) <= 0.03 and top_bad == 0 and bot_bad == 0
    print(f"  VERDICT: {'PASS' if ok else 'CHECK_WARNINGS'}")
    if not ok:
        print("  [WARN] One or more verification checks reported warnings above.", file=sys.stderr)


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_brand = os.path.abspath(os.path.join(script_dir, "..", "resources", "brand.json"))

    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--clips-meta", default=None)
    ap.add_argument("--local-dir", default=None)
    ap.add_argument("--folder-id", default=None)
    ap.add_argument("--bgm", default=None)
    ap.add_argument("--bgm-url", default=None)
    ap.add_argument("--bgm-query", default=None)
    ap.add_argument("--bgm-start", type=float, default=None)
    ap.add_argument("--brand", default=None)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--mode", choices=["documentary", "motion"], default="documentary")
    ap.add_argument("--target-dur", type=float, default=None)
    ap.add_argument("--rpm", type=int, default=3)
    ap.add_argument("--vocal-bgm", action="store_true")
    ap.add_argument("--transition-sfx", action="store_true")
    ap.add_argument("--hwaccel", choices=["auto", "nvenc", "qsv", "amf", "cpu"], default="auto")
    ap.add_argument("--cpu-final", action="store_true")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--verify-sheet", default=None)
    args = ap.parse_args()

    t_all = time.time()
    os.makedirs(args.work_dir, exist_ok=True)
    brand_path = args.brand or default_brand
    brand = json.load(open(brand_path, encoding="utf-8"))
    py = sys.executable

    # 1. Clips metadata
    clips_meta = args.clips_meta
    if not clips_meta:
        clips_dir = os.path.join(args.work_dir, "clips")
        clips_meta = os.path.join(clips_dir, "meta.json")
        if not (args.skip_existing and os.path.isfile(clips_meta)):
            cmd = [py, os.path.join(script_dir, "curate_drive_clips.py"), "--out-dir", clips_dir]
            if args.local_dir:
                cmd += ["--local-dir", args.local_dir]
            elif args.folder_id:
                cmd += ["--folder-id", args.folder_id]
            else:
                raise SystemExit("Provide --clips-meta, --local-dir, or --folder-id")
            run_step("1. CURATE", cmd)

    # 2. BGM audio
    bgm_path = args.bgm or os.path.join(args.work_dir, "bgm.wav")
    if not args.bgm and not (args.skip_existing and os.path.isfile(bgm_path)):
        cmd = [py, os.path.join(script_dir, "fetch_youtube_audio.py"), "--duration", str(args.target_dur or 60), "--out", bgm_path]
        if args.bgm_url:
            cmd += ["--url", args.bgm_url]
        elif args.bgm_query:
            cmd += ["--query", args.bgm_query]
        else:
            raise SystemExit("Provide --bgm, --bgm-url, or --bgm-query")
        if args.bgm_start is not None:
            cmd += ["--start", str(args.bgm_start)]
        run_step("2. BGM FETCH", cmd)

    # 3. 3-RPM-safe VO generation & calibration
    vo_dir = os.path.join(args.work_dir, "vo")
    vo_sched = os.path.join(vo_dir, "vo_schedule.json")
    if not (args.skip_existing and os.path.isfile(vo_sched)):
        cmd = [py, os.path.join(script_dir, "generate_modular_vo.py"), "--timeline", args.timeline, "--brand", brand_path, "--rpm", str(args.rpm), "--out-dir", vo_dir]
        if args.target_dur is not None:
            cmd += ["--target-dur", str(args.target_dur), "--update-timeline"]
        run_step("3. VO GENERATION", cmd)

    # 4. Dynamic S-curve audio mix
    final_audio = os.path.join(args.work_dir, "final_audio.mp3")
    if not (args.skip_existing and os.path.isfile(final_audio)):
        cmd = [py, os.path.join(script_dir, "mix_dynamic_audio.py"), "--vo-plan", vo_sched, "--bgm", bgm_path, "--brand", brand_path, "--out", final_audio]
        if args.vocal_bgm:
            cmd.append("--vocal-bgm")
        if args.transition_sfx:
            cmd.append("--transition-sfx")
        run_step("4. AUDIO MIX", cmd)

    # 5. Parallel overlays
    ov_dir = os.path.join(args.work_dir, "overlays")
    ov_concat = os.path.join(ov_dir, "ov_stream.ffconcat")
    if not (args.skip_existing and os.path.isfile(ov_concat)):
        cmd = [py, os.path.join(script_dir, "render_overlays.py"), "--timeline", args.timeline, "--vo-plan", vo_sched, "--brand", brand_path, "--mode", args.mode, "--no-safe-zone-guides", "--out-dir", ov_dir]
        run_step("5. OVERLAYS", cmd)

    # 6. Video render (GPU Stage A/B + High 4.2 Stage C)
    cmd = [
        py, os.path.join(script_dir, "render_reels.py"),
        "--timeline", args.timeline, "--vo-plan", vo_sched, "--clips-meta", clips_meta,
        "--ov-concat", ov_concat, "--audio", final_audio, "--brand", brand_path,
        "--hwaccel", args.hwaccel, "--out", args.out,
    ]
    cmd += ["--draft"] if args.draft else ["--fps", str(args.fps)]
    if args.cpu_final:
        cmd.append("--cpu-final")
    run_step("6. RENDER VIDEO", cmd)

    # 7. Automated verification + 12-frame contact sheet
    sheet_path = args.verify_sheet or os.path.join(args.work_dir, "verify_sheet.jpg")
    verify_output(args.out, ov_dir, brand, sheet_path)
    print(f"\nALL DONE in {time.time() - t_all:.2f}s -> {args.out}")


if __name__ == "__main__":
    main()
