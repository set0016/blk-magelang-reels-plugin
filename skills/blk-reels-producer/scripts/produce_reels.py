#!/usr/bin/env python3
"""Single-command end-to-end BLK Kabupaten Magelang Reels orchestrator + auto-verifier (v1.11.0).

Runs: Preflight validator -> BGM fetch (+auto BPM) -> 3-RPM-safe VO -> optional nat_sound extract
      -> dynamic audio mix (varied SFX + ambient) -> parallel overlays -> CUDA+NVENC 60 fps render
      -> automated verification -> official IG Reels cover (3:4 grid-safe) + ready-to-copy caption.
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def preflight_validate(timeline_path: str, clips_meta_path: str):
    """Fast 0.1s preflight check before launching any heavy render stage."""
    with open(timeline_path, encoding="utf-8") as f:
        tl = json.load(f)
    with open(clips_meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    errors = []
    warnings = []
    img_exts = {".jpg", ".jpeg", ".png", ".webp"}

    for grp in tl.get("clip_groups", []):
        bid = grp.get("block_id", "?")
        for it in grp.get("clips", []):
            cid = it.get("clip_id")
            if cid not in meta:
                errors.append(f"[{bid}] Missing clip_id '{cid}' in clips-meta")
            else:
                info = meta[cid]
                ext = os.path.splitext(info.get("file", ""))[1].lower()
                is_img = bool(info.get("is_image")) or (ext in img_exts)
                src_ss = float(it.get("src_ss", 0.0))
                dur = float(info.get("dur", 999.0))
                if not is_img and src_ss >= dur - 0.1:
                    errors.append(f"[{bid}] {cid} src_ss={src_ss:.2f}s >= dur={dur:.2f}s")
            for ec in it.get("extra_clip_ids", []):
                if ec not in meta:
                    errors.append(f"[{bid}] Missing extra_clip_id '{ec}' in clips-meta")

    for h in tl.get("headers", []):
        lines = [ln for ln in (h.get("headline") or "").split("\n") if ln.strip()]
        if len(lines) > 2:
            warnings.append(f"Header '{h.get('headline','').replace(chr(10),' / ')}' has {len(lines)} lines (recommended <=2)")
    cta = tl.get("cta") or {}
    if cta.get("title"):
        tlines = [ln for ln in cta["title"].split("\n") if ln.strip()]
        if len(tlines) > 2:
            warnings.append(f"CTA title has {len(tlines)} lines (recommended <=2)")

    # Whitelist natural recurring Indonesian institution & date phrases so logs stay noise-free
    wl_phrases = {
        "dua ribu dua", "ribu dua puluh", "dua puluh enam", "dua puluh lima",
        "dinas perindustrian dan", "perindustrian dan tenaga", "dan tenaga kerja",
        "tenaga kerja kabupaten", "kerja kabupaten magelang", "balai latihan kerja",
        "blk kabupaten magelang", "kabupaten magelang", "roti dan kue",
        "pembuatan roti dan", "blk masuk pondok",
    }
    seen_3 = {}
    for b in tl.get("blocks", []):
        if b.get("type") == "vo":
            words = re.findall(r"[a-z0-9]+", (b.get("tts_text") or "").lower())
            for i in range(max(0, len(words) - 2)):
                tri = " ".join(words[i : i + 3])
                if tri in wl_phrases:
                    continue
                prev = seen_3.get(tri)
                if prev and prev != b.get("id"):
                    warnings.append(f"Duplicate 3-word VO phrase '{tri}' in blocks '{prev}' & '{b.get('id')}'")
                else:
                    seen_3[tri] = b.get("id")

    # Transition variety check
    all_tr = [
        str(it.get("transition", "auto")).strip().lower()
        for grp in tl.get("clip_groups", [])
        for it in grp.get("clips", [])
    ]
    explicit_tr = [t for t in all_tr[:-1] if t != "auto"]
    if len(explicit_tr) >= 8 and len(explicit_tr) == len(all_tr[:-1]) and len(set(explicit_tr)) <= 4:
        warnings.append(
            f"Only {len(set(explicit_tr))} unique transition(s) in {len(explicit_tr)} cuts "
            f"({sorted(set(explicit_tr))}); render_reels.py will auto-diversify unless --strict-transitions is passed"
        )

    print("=== [PREFLIGHT VALIDATE] ===", flush=True)
    for w in warnings:
        print(f"  [WARN] {w}", flush=True)
    if errors:
        for e in errors:
            print(f"  [ERROR] {e}", file=sys.stderr, flush=True)
        raise SystemExit(f"Preflight failed with {len(errors)} error(s).")
    print(f"  OK ({len(warnings)} warning(s), 0 error(s))", flush=True)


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
    ys, us, vs, sats = [], [], [], []
    for i in range(12):
        t = min(max(0.25, (i + 0.5) * step), max(0.25, f_dur - 0.35))
        jpg = os.path.join(tmp_vf, f"vf_{i:02d}.jpg")
        subprocess.run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", mp4_path, "-frames:v", "1", "-q:v", "2", jpg], check=True, capture_output=True)
        im = Image.open(jpg).convert("RGB")
        # Sample frame color uniformity in BT.709 TV range (center crop 60% avoids CTA edge bias)
        arr = np.asarray(im, dtype=np.float32)
        h_a, w_a = arr.shape[:2]
        roi = arr[int(h_a * 0.20) : int(h_a * 0.78), int(w_a * 0.10) : int(w_a * 0.90)]
        r_c, g_c, b_c = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
        y_c = 16.0 + (219.0 / 255.0) * (0.2126 * r_c + 0.7152 * g_c + 0.0722 * b_c)
        u_c = 128.0 + (224.0 / 255.0) * (-0.1146 * r_c - 0.3854 * g_c + 0.5000 * b_c)
        v_c = 128.0 + (224.0 / 255.0) * (0.5000 * r_c - 0.4542 * g_c - 0.0458 * b_c)
        s_c = np.sqrt((u_c - 128.0) ** 2 + (v_c - 128.0) ** 2)
        ys.append(float(np.mean(y_c)))
        us.append(float(np.mean(u_c)))
        vs.append(float(np.mean(v_c)))
        sats.append(float(np.mean(s_c)))
        im.thumbnail((cw - 10, ch - 36), Image.Resampling.LANCZOS)
        r_i, c_i = divmod(i, cols)
        sheet.paste(im, (c_i * cw + (cw - im.width) // 2, r_i * ch + 4))
        draw.text((c_i * cw + 10, r_i * ch + ch - 28), f"t={t:5.2f}s Y={ys[-1]:.0f}", fill=(250, 204, 21), font=font)
    sheet.save(verify_sheet_path, quality=90)
    print(
        f"  COLOR UNIFORMITY (12f BT.709): "
        f"Y={np.mean(ys):.1f}+/-{np.std(ys):.1f} ({min(ys):.0f}..{max(ys):.0f}) | "
        f"U={np.mean(us):.1f}+/-{np.std(us):.1f} | "
        f"V={np.mean(vs):.1f}+/-{np.std(vs):.1f} | "
        f"SAT={np.mean(sats):.1f}+/-{np.std(sats):.1f}"
    )
    print(f"  VERIFY SHEET: {verify_sheet_path}")

    ok = faststart and abs(v_dur - a_dur) <= 0.03 and top_bad == 0 and bot_bad == 0
    print(f"  VERDICT: {'PASS' if ok else 'CHECK_WARNINGS'}")
    if not ok:
        print("  [WARN] One or more verification checks reported warnings above.", file=sys.stderr)
    return ok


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
    ap.add_argument("--clean-work", action="store_true", help="Delete intermediate segments/chunks after PASS")
    ap.add_argument("--no-cover", action="store_true", help="Skip auto-generating official *_cover.jpg")
    ap.add_argument("--no-caption", action="store_true", help="Skip auto-generating ready-to-copy *_caption.txt")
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

    # 1b. Fast preflight validation (0.1s)
    preflight_validate(args.timeline, clips_meta)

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

    # 4. Optional nat_sound extraction + Dynamic S-curve audio mix
    tl_data = json.load(open(args.timeline, encoding="utf-8"))
    has_nat = any(
        bool(it.get("nat_sound"))
        for grp in tl_data.get("clip_groups", [])
        for it in grp.get("clips", [])
    )
    nat_wav = os.path.join(args.work_dir, "nat_audio.wav")
    if has_nat and not (args.skip_existing and os.path.isfile(nat_wav)):
        cmd_nat = [
            py, os.path.join(script_dir, "render_reels.py"),
            "--timeline", args.timeline, "--vo-plan", vo_sched, "--clips-meta", clips_meta,
            "--ov-concat", os.path.join(args.work_dir, "overlays", "ov_stream.ffconcat"),
            "--audio", bgm_path, "--brand", brand_path, "--out", args.out,
            "--extract-nat-audio", nat_wav, "--extract-nat-only",
        ]
        run_step("3b. NAT SOUND", cmd_nat)

    final_audio = os.path.join(args.work_dir, "final_audio.mp3")
    if not (args.skip_existing and os.path.isfile(final_audio)):
        cmd = [
            py, os.path.join(script_dir, "mix_dynamic_audio.py"),
            "--vo-plan", vo_sched, "--bgm", bgm_path, "--timeline", args.timeline,
            "--brand", brand_path, "--out", final_audio,
        ]
        if args.vocal_bgm:
            cmd.append("--vocal-bgm")
        if args.transition_sfx:
            cmd.append("--transition-sfx")
        if has_nat and os.path.isfile(nat_wav):
            cmd += ["--nat-audio", nat_wav]
        run_step("4. AUDIO MIX", cmd)

    # Auto-inject BPM from <bgm_stem>.meta.json if present and timeline omits bpm
    bpm_arg = []
    bgm_meta_p = os.path.splitext(bgm_path)[0] + ".meta.json"
    if "bpm" not in tl_data and os.path.isfile(bgm_meta_p):
        try:
            bm = json.load(open(bgm_meta_p, encoding="utf-8"))
            if bm.get("bpm"):
                bpm_arg = ["--bpm", str(bm["bpm"])]
                print(f"[auto-bpm] Injecting detected BPM={bm['bpm']} from {os.path.basename(bgm_meta_p)}", flush=True)
        except Exception:
            pass

    # 5. Parallel overlays
    ov_dir = os.path.join(args.work_dir, "overlays")
    ov_concat = os.path.join(ov_dir, "ov_stream.ffconcat")
    if not (args.skip_existing and os.path.isfile(ov_concat)):
        cmd = [py, os.path.join(script_dir, "render_overlays.py"), "--timeline", args.timeline, "--vo-plan", vo_sched, "--brand", brand_path, "--mode", args.mode, "--no-safe-zone-guides", *bpm_arg, "--out-dir", ov_dir]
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
    ok = verify_output(args.out, ov_dir, brand, sheet_path)

    # 8. Auto-generate official IG Reels cover (1080x1920, 3:4 grid-safe)
    out_stem = os.path.splitext(args.out)[0]
    if not args.no_cover:
        cover_path = out_stem + "_cover.jpg"
        hero_src = args.out
        cov_cfg = tl_data.get("cover", {}) if isinstance(tl_data.get("cover"), dict) else {}
        if cov_cfg.get("hero_clip_id"):
            cm = json.load(open(clips_meta, encoding="utf-8"))
            h_info = cm.get(cov_cfg["hero_clip_id"])
            if h_info and os.path.isfile(h_info["file"]):
                hero_src = h_info["file"]
        cmd_cov = [
            py, os.path.join(script_dir, "generate_cover.py"),
            "--timeline", args.timeline, "--hero", hero_src,
            "--brand", brand_path, "--out", cover_path,
        ]
        if cov_cfg.get("subject_png") and os.path.isfile(cov_cfg["subject_png"]):
            cmd_cov += ["--subject", cov_cfg["subject_png"]]
        run_step("8. OFFICIAL COVER", cmd_cov)

    # 9. Auto-export ready-to-copy IG/TikTok caption
    if not args.no_caption:
        cap_path = out_stem + "_caption.txt"
        greeting = brand.get("greeting", "Sobat Kompeten")
        inst = brand.get("institution", "BLK Kabupaten Magelang")
        ig = brand.get("social", {}).get("instagram", "@blkmagelang")
        title_str = tl_data.get("title", "Dokumentasi Pelatihan")
        bullets = []
        seen_b = set()
        for h in tl_data.get("headers", []):
            pill = (h.get("pill") or "").strip()
            hl = (h.get("headline") or "").replace("\n", " ").strip()
            key = (pill, hl)
            if pill and hl and key not in seen_b and "UPTD" not in pill.upper() and "DISPERINAKER" not in pill.upper():
                bullets.append(f"• {pill}: {hl.title()}")
                seen_b.add(key)
        lines = [
            f"Halo {greeting}! ✨",
            f"Inilah rangkuman {title_str} bersama {inst}!",
            "",
        ]
        if bullets:
            lines.append("🗓️ Highlight Kegiatan:")
            lines.extend(bullets)
            lines.append("")
        lines.extend([
            "🎯 Terus tingkatkan kompetensi, siap kerja dan siap berkarya!",
            "",
            f"Share video ini dan tag teman seperjuanganmu!",
            f"Follow terus info pelatihan resmi di {ig} (IG & TikTok) • WA {brand.get('social', {}).get('whatsapp', '08987143888')}",
            "",
            "#SobatKompeten #BLKMagelang #DisperinakerMagelang #PelatihanVokasi #KabupatenMagelang",
        ])
        with open(cap_path, "w", encoding="utf-8") as cf:
            cf.write("\n".join(lines) + "\n")
        print(f"  CAPTION EXPORT: {cap_path}")

    if args.clean_work and ok:
        for sub in ("segments", "chunks"):
            p = os.path.join(ov_dir, "xfade_work", sub)
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
                print(f"  [clean-work] removed {p}", flush=True)
    print(f"\nALL DONE in {time.time() - t_all:.2f}s -> {args.out}")


if __name__ == "__main__":
    main()
