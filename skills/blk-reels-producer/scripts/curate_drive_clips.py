#!/usr/bin/env python3
"""Curate videos & photos from Google Drive (--folder-id) OR a local folder (--local-dir).

Features (v1.4.0):
- Google Drive sampling (original --folder-id behavior preserved)
- Local folder scanning (--local-dir): videos (.mp4/.mov/.mkv) + photos (.jpg/.jpeg/.png)
  * Auto-skips output files (Reels_* / Test_*) and raw IMG_9*.JPG duplicates when IMG_E9*.JPG exists
  * 3 thumbnails for videos <=40s; 6 timestamp-labeled thumbnails for long videos >40s
- Optional --build-photo-clips (all or comma-separated img_XX IDs) to create crisp 1080x1920 Ken Burns MP4s
  * Portrait photos: full-bleed smooth zoom
  * Landscape / group photos: blurred full-bleed backdrop + sharp rounded card (zero cropped faces)
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


def get_label_font(script_dir: str, size: int = 16):
    candidates = [
        os.path.join(script_dir, "..", "fonts", "SpaceGrotesk-Bold.ttf"),
        "/usr/share/fonts/truetype/space-grotesk/SpaceGrotesk-Bold.ttf",
        "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
    ]
    if os.name == "nt":
        win = os.environ.get("WINDIR", r"C:\Windows")
        candidates += [os.path.join(win, "Fonts", "segoeuib.ttf"), os.path.join(win, "Fonts", "arialbd.ttf")]
    for p in candidates:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def list_drive_videos(folder_id: str, min_mb: float, max_mb: float):
    raw = subprocess.check_output(
        ["gdrive", "readonly", "ls", folder_id, "--json"], text=True
    )
    items = json.loads(raw)
    vids = []
    for it in items:
        mime = it.get("mimeType", "")
        if not mime.startswith("video/"):
            continue
        size_mb = int(it.get("size", 0)) / (1024 * 1024)
        if min_mb <= size_mb <= max_mb:
            vids.append({
                "id": it["id"],
                "name": it["name"],
                "mime": mime,
                "size_mb": round(size_mb, 2),
            })
    return vids


def probe_video_info(path: str) -> dict:
    p = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration:stream_tags=rotate:stream_side_data=rotation",
        "-show_entries", "format=duration:format_tags=creation_time", "-of", "json", path,
    ], capture_output=True, text=True, check=True)
    info = json.loads(p.stdout)
    st = (info.get("streams") or [{}])[0]
    w, h = int(st.get("width", 0)), int(st.get("height", 0))
    dur = float(st.get("duration") or info.get("format", {}).get("duration") or 0.0)
    rot = int((st.get("tags") or {}).get("rotate", 0) or 0)
    for sd in st.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(sd["rotation"])
    disp_w, disp_h = (h, w) if abs(rot) in (90, 270) else (w, h)
    ct = (info.get("format", {}).get("tags") or {}).get("creation_time", "")
    return {
        "w": disp_w,
        "h": disp_h,
        "dur": round(dur, 2),
        "orient": "PORTRAIT" if disp_h >= disp_w else "LANDSCAPE",
        "creation_time": ct,
    }


def extract_thumbs(path: str, cid: str, dur: float, thumbs_dir: str, long_threshold: float = 40.0) -> list:
    n_frames = 6 if dur > long_threshold else 3
    fracs = [0.08, 0.24, 0.40, 0.56, 0.72, 0.88] if n_frames == 6 else [0.15, 0.50, 0.82]
    thumbs = []
    for k, frac in enumerate(fracs):
        t = round(max(0.1, min(max(0.1, dur - 0.2), dur * frac)), 1)
        out_jpg = os.path.join(thumbs_dir, f"{cid}_{k}.jpg")
        if not os.path.isfile(out_jpg):
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", path,
                "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "5", out_jpg,
            ], capture_output=True)
        thumbs.append({"path": out_jpg, "t": t})
    return thumbs


def build_video_sheets(meta: dict, sheets_dir: str, font):
    normal_cids = sorted(k for k, v in meta.items() if not v.get("is_photo_clip") and len(v.get("thumbs", [])) <= 3)
    long_cids = sorted(k for k, v in meta.items() if not v.get("is_photo_clip") and len(v.get("thumbs", [])) > 3)
    saved = []
    cell_w, cell_h, label_w = 300, 190, 260

    for s_idx in range(0, len(normal_cids), 10):
        batch = normal_cids[s_idx:s_idx + 10]
        sheet = Image.new("RGB", (label_w + cell_w * 3, cell_h * len(batch)), (16, 20, 28))
        draw = ImageDraw.Draw(sheet)
        for row, cid in enumerate(batch):
            d = meta[cid]
            y0 = row * cell_h
            dt_short = (d.get("creation_time") or "")[:10] or "no-date"
            draw.line([(0, y0), (sheet.width, y0)], fill=(45, 55, 72), width=1)
            draw.text(
                (10, y0 + 18),
                f"{cid}  ({d['orient'][0]})\n{d.get('original_name', '')[:24]}\n{d['w']}x{d['h']}  {d['dur']:.1f}s\n{dt_short}",
                fill=(250, 204, 21), font=font,
            )
            for col, th in enumerate(d.get("thumbs", [])):
                tp = th["path"] if isinstance(th, dict) else th
                ts = th.get("t") if isinstance(th, dict) else None
                if os.path.isfile(tp):
                    im = Image.open(tp)
                    im.thumbnail((cell_w - 10, cell_h - 32))
                    x0 = label_w + col * cell_w + (cell_w - im.width) // 2
                    y_im = y0 + 6 + (cell_h - 32 - im.height) // 2
                    sheet.paste(im, (x0, y_im))
                    if ts is not None:
                        draw.text((label_w + col * cell_w + 8, y0 + cell_h - 24), f"t={ts:.1f}s", fill=(147, 197, 253), font=font)
        out_p = os.path.join(sheets_dir, f"videos_{s_idx // 10 + 1:02d}.jpg")
        sheet.save(out_p, quality=84)
        saved.append(out_p)

    for s_idx in range(0, len(long_cids), 4):
        batch = long_cids[s_idx:s_idx + 4]
        rows = len(batch) * 2
        sheet = Image.new("RGB", (label_w + cell_w * 3, cell_h * rows), (16, 20, 28))
        draw = ImageDraw.Draw(sheet)
        for bi, cid in enumerate(batch):
            d = meta[cid]
            y_top = bi * 2 * cell_h
            dt_short = (d.get("creation_time") or "")[:10] or "no-date"
            draw.line([(0, y_top), (sheet.width, y_top)], fill=(250, 204, 21), width=2)
            draw.text(
                (10, y_top + 22),
                f"{cid} [LONG {d['orient'][0]}]\n{d.get('original_name', '')[:24]}\n{d['w']}x{d['h']}  {d['dur']:.1f}s\n{dt_short}",
                fill=(74, 222, 128), font=font,
            )
            for k, th in enumerate(d.get("thumbs", [])):
                r_off, col = divmod(k, 3)
                y0 = y_top + r_off * cell_h
                tp = th["path"] if isinstance(th, dict) else th
                ts = th.get("t") if isinstance(th, dict) else None
                if os.path.isfile(tp):
                    im = Image.open(tp)
                    im.thumbnail((cell_w - 10, cell_h - 32))
                    x0 = label_w + col * cell_w + (cell_w - im.width) // 2
                    y_im = y0 + 6 + (cell_h - 32 - im.height) // 2
                    sheet.paste(im, (x0, y_im))
                    if ts is not None:
                        draw.text((label_w + col * cell_w + 8, y0 + cell_h - 24), f"t={ts:.1f}s", fill=(250, 204, 21), font=font)
        out_p = os.path.join(sheets_dir, f"videos_long_{s_idx // 4 + 1:02d}.jpg")
        sheet.save(out_p, quality=85)
        saved.append(out_p)
    return saved


def build_photo_sheets(photo_meta: dict, sheets_dir: str, script_dir: str):
    pids = sorted(photo_meta.keys())
    cell_w, cell_h = 310, 250
    font_sm = get_label_font(script_dir, 13)
    saved = []
    for s_idx in range(0, len(pids), 20):
        batch = pids[s_idx:s_idx + 20]
        rows = (len(batch) + 3) // 4
        sheet = Image.new("RGB", (cell_w * 4, cell_h * rows), (16, 20, 28))
        draw = ImageDraw.Draw(sheet)
        for bi, pid in enumerate(batch):
            r, c = divmod(bi, 4)
            d = photo_meta[pid]
            x0, y0 = c * cell_w, r * cell_h
            draw.rectangle([x0, y0, x0 + cell_w - 2, y0 + cell_h - 2], outline=(45, 55, 72), width=1)
            try:
                with Image.open(d["file"]) as im:
                    im2 = ImageOps.exif_transpose(im).convert("RGB")
                    im2.thumbnail((cell_w - 14, cell_h - 48))
                    sheet.paste(im2, (x0 + (cell_w - im2.width) // 2, y0 + 6 + (cell_h - 48 - im2.height) // 2))
            except Exception:
                pass
            lbl = f"{pid} {d['orient'][0]} {d['w']}x{d['h']}\n{d['original_name'][:28]}"
            draw.text((x0 + 8, y0 + cell_h - 40), lbl, fill=(250, 204, 21), font=font_sm)
        out_p = os.path.join(sheets_dir, f"photos_{s_idx // 20 + 1:02d}.jpg")
        sheet.save(out_p, quality=85)
        saved.append(out_p)
    return saved


def build_photo_clip(pid: str, pinfo: dict, out_dir: str, dur: float, fps: int, motion: str = "in"):
    W, H = 1080, 1920
    n_frames = int(round(dur * fps))
    pclips_dir = os.path.join(out_dir, "photo_clips")
    prep_dir = os.path.join(out_dir, "photo_prep")
    os.makedirs(pclips_dir, exist_ok=True)
    os.makedirs(prep_dir, exist_ok=True)

    is_portrait = pinfo["h"] >= pinfo["w"]
    canvas = os.path.join(prep_dir, f"{pid}.png")
    with Image.open(pinfo["file"]) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        iw, ih = im.size
        if is_portrait:
            tw, th = int(W * 1.12), int(H * 1.12)
            scale = max(tw / iw, th / ih)
            nw, nh = int(round(iw * scale)), int(round(ih * scale))
            im_r = im.resize((nw, nh), Image.Resampling.LANCZOS)
            left, top = (nw - tw) // 2, (nh - th) // 2
            im_r.crop((left, top, left + tw, top + th)).save(canvas)
        else:
            bg_scale = max(W / iw, H / ih)
            bw, bh = int(round(iw * bg_scale)), int(round(ih * bg_scale))
            bg = im.resize((bw, bh), Image.Resampling.LANCZOS)
            bl, bt = (bw - W) // 2, (bh - H) // 2
            bg = bg.crop((bl, bt, bl + W, bt + H)).filter(ImageFilter.GaussianBlur(38)).convert("RGBA")
            bg = Image.alpha_composite(bg, Image.new("RGBA", (W, H), (15, 23, 42, 128)))
            f_scale = min(1016 / iw, 860 / ih)
            fw, fh = int(round(iw * f_scale)), int(round(ih * f_scale))
            fg = im.resize((fw, fh), Image.Resampling.LANCZOS)
            fx, fy = (W - fw) // 2, 860 - fh // 2
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([fx - 4, fy + 14, fx + fw + 4, fy + fh + 22], radius=24, fill=(0, 0, 0, 140))
            bg = Image.alpha_composite(bg, sh.filter(ImageFilter.GaussianBlur(18)))
            mask = Image.new("L", (fw, fh), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw, fh], radius=20, fill=255)
            bg.paste(fg, (fx, fy), mask)
            ImageDraw.Draw(bg).rounded_rectangle([fx, fy, fx + fw, fy + fh], radius=20, outline=(255, 255, 255, 190), width=4)
            bg.convert("RGB").save(canvas)

    out_mp4 = os.path.join(pclips_dir, f"pclip_{pid}.mp4")
    span = 0.08 if is_portrait else 0.045
    z_expr = f"1.00+{span}*(on/{n_frames})" if motion == "in" else f"{1.00+span:.3f}-{span}*(on/{n_frames})"
    vf = (
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={n_frames}:s={W}x{H}:fps={fps},format=yuv420p"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", canvas, "-vf", vf, "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-r", str(fps), "-video_track_timescale", str(fps),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-an", out_mp4,
    ], check=True, capture_output=True)
    return f"p_{pid}", {
        "file": out_mp4,
        "original_name": f"{pinfo['original_name']} ({'portrait' if is_portrait else 'framed'})",
        "w": W,
        "h": H,
        "dur": dur,
        "orient": "PORTRAIT",
        "is_photo_clip": True,
    }


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--folder-id", help="Google Drive folder ID")
    src.add_argument("--local-dir", help="Local PC directory containing videos and/or photos")
    ap.add_argument("--out-dir", required=True, help="Output directory for metadata, thumbnails & contact sheets")
    ap.add_argument("--max-clips", type=int, default=60, help="Max videos to curate (default: 60)")
    ap.add_argument("--min-mb", type=float, default=6.0, help="Min video size in MB (Drive mode)")
    ap.add_argument("--max-mb", type=float, default=60.0, help="Max video size in MB (Drive mode)")
    ap.add_argument("--exclude-prefix", default="reels_,test_", help="Comma-separated filename prefixes to skip in --local-dir")
    ap.add_argument("--build-photo-clips", default=None, help="Generate Ken Burns clips for 'all' or comma-separated img_XX IDs")
    ap.add_argument("--photo-dur", type=float, default=6.5, help="Duration of generated Ken Burns photo clips (sec)")
    ap.add_argument("--photo-fps", type=int, default=60, help="FPS of generated Ken Burns photo clips")
    args = ap.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(args.out_dir, exist_ok=True)
    thumbs_dir = os.path.join(args.out_dir, "thumbs")
    sheets_dir = os.path.join(args.out_dir, "sheets")
    os.makedirs(thumbs_dir, exist_ok=True)
    os.makedirs(sheets_dir, exist_ok=True)

    font = get_label_font(script_dir, 16)
    meta = {}
    photo_meta = {}

    if args.folder_id:
        vids = list_drive_videos(args.folder_id, args.min_mb, args.max_mb)
        if not vids:
            raise RuntimeError(f"No videos found in Drive folder {args.folder_id}")
        step = max(1, len(vids) // args.max_clips)
        selected = [vids[i] for i in range(0, len(vids), step)][:args.max_clips]
        print(f"Found {len(vids)} eligible Drive videos; sampling {len(selected)} clips...")

        def dl_and_probe(idx_item):
            idx, item = idx_item
            ext = ".mov" if "quicktime" in item["mime"] else ".mp4"
            cid = f"clip_{idx:02d}"
            out_path = os.path.join(args.out_dir, f"{cid}{ext}")
            if not (os.path.exists(out_path) and os.path.getsize(out_path) > 100_000):
                subprocess.run(["gdrive", "readonly", "download", item["id"], "--out", out_path], check=True, capture_output=True)
            info = probe_video_info(out_path)
            info.update({
                "file": out_path,
                "drive_id": item["id"],
                "original_name": item["name"],
                "thumbs": extract_thumbs(out_path, cid, info["dur"], thumbs_dir),
            })
            return cid, info

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            for cid, d in ex.map(dl_and_probe, enumerate(selected)):
                meta[cid] = d
    else:
        skip_prefixes = tuple(p.strip().lower() for p in args.exclude_prefix.split(",") if p.strip())
        all_files = sorted(
            f for f in os.listdir(args.local_dir)
            if os.path.isfile(os.path.join(args.local_dir, f))
            and not f.lower().startswith(skip_prefixes)
        )
        vid_files = [f for f in all_files if os.path.splitext(f)[1].lower() in (".mp4", ".mov", ".mkv")][:args.max_clips]
        img_files = [f for f in all_files if os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png")]
        # Auto-skip raw IMG_9*.JPG when edited IMG_E9*.JPG duplicate exists
        e_set = {f.replace("IMG_E", "IMG_") for f in img_files if f.startswith("IMG_E")}
        img_files = [f for f in img_files if f not in e_set]
        print(f"Local scan: {len(vid_files)} videos, {len(img_files)} unique photos (skipped prefixes: {skip_prefixes}).")

        def probe_local_vid(idx_fn):
            idx, fn = idx_fn
            cid = f"vid_{idx:02d}"
            path = os.path.abspath(os.path.join(args.local_dir, fn))
            info = probe_video_info(path)
            info.update({
                "file": path,
                "original_name": fn,
                "thumbs": extract_thumbs(path, cid, info["dur"], thumbs_dir),
            })
            return cid, info

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            for cid, d in ex.map(probe_local_vid, enumerate(vid_files)):
                meta[cid] = d

        for i, fn in enumerate(img_files):
            p = os.path.abspath(os.path.join(args.local_dir, fn))
            try:
                with Image.open(p) as im:
                    im2 = ImageOps.exif_transpose(im)
                    exif = im.getexif()
                    dt = str(exif.get(36867) or exif.get(306) or "")
                    entry = {
                        "file": p,
                        "original_name": fn,
                        "w": im2.width,
                        "h": im2.height,
                        "dur": args.photo_dur,
                        "orient": "PORTRAIT" if im2.height >= im2.width else "LANDSCAPE",
                        "dt": dt,
                        "is_image": True,
                    }
                    pid = f"img_{i:02d}"
                    photo_meta[pid] = entry
                    meta[pid] = entry
            except Exception as e:
                print(f"WARN photo {fn}: {e}")

    vsheets = build_video_sheets(meta, sheets_dir, font) if meta else []
    psheets = build_photo_sheets(photo_meta, sheets_dir, script_dir) if photo_meta else []
    for s in vsheets + psheets:
        print("Saved contact sheet:", s)

    if args.build_photo_clips and photo_meta:
        if args.build_photo_clips.strip().lower() == "all":
            pids = sorted(photo_meta.keys())
        else:
            pids = [x.strip() for x in args.build_photo_clips.split(",") if x.strip() in photo_meta]
        print(f"Building {len(pids)} Ken Burns photo clips ({args.photo_dur:.1f}s @ {args.photo_fps}fps)...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [
                ex.submit(build_photo_clip, pid, photo_meta[pid], args.out_dir, args.photo_dur, args.photo_fps, "in" if i % 2 == 0 else "out")
                for i, pid in enumerate(pids)
            ]
            for fut in futs:
                cid, entry = fut.result()
                meta[cid] = entry
                print(f"  OK {cid}: {entry['original_name']}")

    meta_path = os.path.join(args.out_dir, "meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    if photo_meta:
        pmeta_path = os.path.join(args.out_dir, "photos_meta.json")
        with open(pmeta_path, "w", encoding="utf-8") as f:
            json.dump(photo_meta, f, indent=2)
        print(f"Saved photo metadata -> {pmeta_path}")
    print(f"Done! Saved {len(meta)} entries -> {meta_path}")


if __name__ == "__main__":
    main()
