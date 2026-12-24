#!/usr/bin/env python3
"""Curate, download, probe, and build visual contact sheets from a Google Drive video folder."""
import argparse
import concurrent.futures
import json
import os
import subprocess
from PIL import Image, ImageDraw, ImageFont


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder-id", required=True, help="Google Drive folder ID")
    ap.add_argument("--out-dir", required=True, help="Local directory for clips & contact sheets")
    ap.add_argument("--max-clips", type=int, default=30, help="Number of evenly sampled clips")
    ap.add_argument("--min-mb", type=float, default=6.0)
    ap.add_argument("--max-mb", type=float, default=60.0)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    thumbs_dir = os.path.join(args.out_dir, "thumbs")
    os.makedirs(thumbs_dir, exist_ok=True)

    vids = list_drive_videos(args.folder_id, args.min_mb, args.max_mb)
    if not vids:
        raise RuntimeError(f"No videos found in Drive folder {args.folder_id}")

    step = max(1, len(vids) // args.max_clips)
    selected = [vids[i] for i in range(0, len(vids), step)][:args.max_clips]
    print(f"Found {len(vids)} eligible videos; sampling {len(selected)} clips...")

    def dl_and_probe(idx_item):
        idx, item = idx_item
        ext = ".mov" if "quicktime" in item["mime"] else ".mp4"
        cid = f"clip_{idx:02d}"
        fname = f"{cid}{ext}"
        out_path = os.path.join(args.out_dir, fname)
        if not (os.path.exists(out_path) and os.path.getsize(out_path) > 100_000):
            subprocess.run(
                ["gdrive", "readonly", "download", item["id"], "--out", out_path],
                check=True, capture_output=True
            )

        p = subprocess.run([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,duration:stream_tags=rotate:stream_side_data=rotation",
            "-show_entries", "format=duration", "-of", "json", out_path
        ], capture_output=True, text=True, check=True)
        info = json.loads(p.stdout)
        st = (info.get("streams") or [{}])[0]
        w, h = int(st.get("width", 0)), int(st.get("height", 0))
        dur = float(st.get("duration") or info.get("format", {}).get("duration") or 0)
        rot = int(st.get("tags", {}).get("rotate", 0))
        for sd in st.get("side_data_list", []):
            if "rotation" in sd:
                rot = int(sd["rotation"])
        disp_w, disp_h = (h, w) if abs(rot) in (90, 270) else (w, h)
        orient = "PORTRAIT" if disp_h >= disp_w else "LANDSCAPE"

        thumbs = []
        for k, frac in enumerate([0.15, 0.50, 0.80]):
            t = max(0.1, dur * frac)
            out_jpg = os.path.join(thumbs_dir, f"{cid}_{k}.jpg")
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", out_path,
                "-frames:v", "1", "-vf", "scale=240:-2", "-q:v", "5", out_jpg
            ], capture_output=True)
            thumbs.append(out_jpg)

        return cid, {
            "file": fname,
            "drive_id": item["id"],
            "original_name": item["name"],
            "w": disp_w,
            "h": disp_h,
            "dur": round(dur, 2),
            "orient": orient,
            "thumbs": thumbs,
        }

    meta = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for cid, d in ex.map(dl_and_probe, enumerate(selected)):
            meta[cid] = d

    meta_path = os.path.join(args.out_dir, "meta.json")
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    font_path = "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf"
    font = ImageFont.truetype(font_path, 19) if os.path.exists(font_path) else ImageFont.load_default()
    sorted_cids = sorted(meta.keys())
    for s_idx in range(0, len(sorted_cids), 10):
        batch = sorted_cids[s_idx:s_idx + 10]
        cell_w, cell_h = 260, 200
        sheet = Image.new("RGB", (cell_w * 3 + 220, cell_h * len(batch)), (18, 20, 22))
        draw = ImageDraw.Draw(sheet)
        for row, cid in enumerate(batch):
            d = meta[cid]
            y0 = row * cell_h
            draw.text(
                (10, y0 + 30),
                f"{cid}\n{d['orient']}\n{d['w']}x{d['h']}\n{d['dur']}s",
                fill=(74, 222, 128), font=font
            )
            for col, tpath in enumerate(d["thumbs"]):
                if os.path.exists(tpath):
                    im = Image.open(tpath)
                    im.thumbnail((cell_w - 10, cell_h - 10))
                    x0 = 220 + col * cell_w + (cell_w - im.width) // 2
                    y_im = y0 + (cell_h - im.height) // 2
                    sheet.paste(im, (x0, y_im))
        out_sheet = os.path.join(args.out_dir, f"sheet_{s_idx // 10 + 1}.jpg")
        sheet.save(out_sheet, quality=85)
        print("Saved contact sheet:", out_sheet)

    print(f"Done! Saved metadata to {meta_path}")


if __name__ == "__main__":
    main()
