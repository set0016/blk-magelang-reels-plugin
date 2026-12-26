#!/usr/bin/env python3
"""Generate official BLK Kabupaten Magelang Reels/TikTok cover thumbnail (1080x1920, 3:4 grid-safe).

Matches the official 2-template PDF design system:
- style="dokumentasi": white outer bands (0..240, 1680..1920), Electric Cobalt 3-zone radial
  gradient 3:4 card + subtle circle swooshes, official white top logos, large hero cutout or
  tilted rounded photo card on left-center, right tilted yellow eyebrow + white 2-line headline
  + signature white speech-bubble tag pill, and bottom-left fading coral-orange contact bar.
- style="info": deep navy outer bands, Cloud Mist gradient 3:4 card, official navy top logos,
  bold cobalt headline + navy subtitle + framed hero visual, and fading coral contact bar.
"""
import argparse
import json
import math
import os
import subprocess
import tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920


def script_root() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    fonts_dir = os.path.abspath(os.path.join(script_root(), "..", "fonts"))
    p = os.path.join(fonts_dir, name)
    if os.path.isfile(p):
        return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def cover_crop(im: Image.Image, tw: int, th: int, v_bias: float = 0.25) -> Image.Image:
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    r = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = max(0, min(nh - th, int(round((nh - th) * max(0.0, min(1.0, v_bias))))))
    return r.crop((x0, y0, x0 + tw, y0 + th))


def pick_best_frame_from_video(video_path: str) -> Image.Image:
    """Extract 8 candidate frames from the first 80% of video and pick sharpest well-lit frame."""
    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", video_path,
    ], text=True).strip())
    best_im = None
    best_score = -1.0
    # Avoid the CTA card at the end; sample rich documentary activity frames (10%..78%)
    with tempfile.TemporaryDirectory() as td:
        for i, frac in enumerate((0.10, 0.20, 0.29, 0.38, 0.48, 0.58, 0.68, 0.76)):
            t = max(0.4, min(max(0.5, dur - 0.5), dur * frac))
            jpg = os.path.join(td, f"cand_{i:02d}.jpg")
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", video_path,
                "-frames:v", "1", "-q:v", "2", jpg,
            ], check=True, capture_output=True)
            im = Image.open(jpg).convert("RGB")
            arr = np.asarray(im.resize((270, 480)), dtype=np.float32)
            # Crop away top header/bottom caption strips when scoring hero photo quality
            roi = arr[90:380, 20:250]
            gray = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
            gx = np.abs(np.diff(gray, axis=1)).mean()
            gy = np.abs(np.diff(gray, axis=0)).mean()
            sharp = float(gx + gy)
            luma = float(gray.mean())
            sat = float(np.std(roi, axis=-1).mean())
            # Prefer bright, vibrant, sharp frames (penalize overly dark/washed frames)
            luma_penalty = 1.0 - min(0.6, abs(luma - 128.0) / 140.0)
            score = (sharp * 1.2 + sat * 0.4) * luma_penalty
            if score > best_score:
                best_score = score
                best_im = im.copy()
    return best_im


def build_radial_cobalt_bg(card_h: int) -> Image.Image:
    """Official 3-zone radial Electric Cobalt backdrop + 2 subtle giant translucent blue swooshes."""
    yy, xx = np.mgrid[0:card_h, 0:W].astype(np.float32)
    # Brighter electric cobalt spotlight centered slightly left-lower, darker royal blue top
    dx = (xx - W * 0.44) / (W * 0.72)
    dy = (yy - card_h * 0.58) / (card_h * 0.62)
    d = np.clip(np.sqrt(dx * dx + dy * dy), 0.0, 1.35)
    t = np.clip(d / 1.15, 0.0, 1.0)
    # Smooth gradient: #2D6FF2 (center) -> #1D4ED8 (mid) -> #1C3A8E (top/outer)
    c0 = np.array([45.0, 111.0, 242.0], dtype=np.float32)
    c1 = np.array([29.0, 78.0, 216.0], dtype=np.float32)
    c2 = np.array([28.0, 58.0, 142.0], dtype=np.float32)
    rgb = np.where(
        (t < 0.5)[:, :, None],
        c0 + (c1 - c0) * (t[:, :, None] * 2.0),
        c1 + (c2 - c1) * ((t[:, :, None] - 0.5) * 2.0),
    )
    bg = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    # Signature oversized subtle circle swooshes like Page 1 PDF
    swoosh = Image.new("RGBA", (W, card_h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(swoosh)
    sd.ellipse([int(W * 0.28), int(card_h * 0.50), int(W * 1.48), int(card_h * 1.28)], fill=(59, 130, 246, 58))
    sd.ellipse([-int(W * 0.48), int(card_h * 0.34), int(W * 0.62), int(card_h * 1.08)], fill=(56, 116, 246, 36))
    return Image.alpha_composite(bg, swoosh)


def build_cloud_mist_bg(card_h: int) -> Image.Image:
    """Official light Cloud Mist backdrop matching Page 2 PDF."""
    yy, xx = np.mgrid[0:card_h, 0:W].astype(np.float32)
    dx = (xx - W * 0.32) / (W * 0.85)
    dy = (yy - card_h * 0.35) / (card_h * 0.78)
    t = np.clip(np.sqrt(dx * dx + dy * dy), 0.0, 1.0)
    c0 = np.array([248.0, 250.0, 252.0], dtype=np.float32)
    c1 = np.array([222.0, 230.0, 240.0], dtype=np.float32)
    rgb = c0 + (c1 - c0) * t[:, :, None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")


def draw_social_icons(size: int = 34) -> tuple:
    """Draw crisp 4x-supersampled white outline icons (Instagram, TikTok, WhatsApp)."""
    s4 = size * 4
    lw = max(6, int(round(s4 * 0.068)))
    pad = int(round(s4 * 0.06))
    icons = []

    # 1. Instagram circle icon
    ig = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    d = ImageDraw.Draw(ig)
    d.ellipse([pad, pad, s4 - pad, s4 - pad], outline=(255, 255, 255, 255), width=lw)
    p2 = int(s4 * 0.27)
    d.rounded_rectangle([p2, p2, s4 - p2, s4 - p2], radius=int(s4 * 0.13), outline=(255, 255, 255, 255), width=lw)
    r_lens = int(s4 * 0.11)
    c = s4 // 2
    d.ellipse([c - r_lens, c - r_lens, c + r_lens, c + r_lens], outline=(255, 255, 255, 255), width=lw)
    dot = int(s4 * 0.032)
    dx, dy = int(s4 * 0.625), int(s4 * 0.375)
    d.ellipse([dx - dot, dy - dot, dx + dot, dy + dot], fill=(255, 255, 255, 255))
    icons.append(ig.resize((size, size), Image.Resampling.LANCZOS))

    # 2. TikTok music-note circle icon
    tt = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    d = ImageDraw.Draw(tt)
    d.ellipse([pad, pad, s4 - pad, s4 - pad], outline=(255, 255, 255, 255), width=lw)
    # Stylized note
    d.line([(int(s4 * 0.54), int(s4 * 0.27)), (int(s4 * 0.54), int(s4 * 0.61))], fill=(255, 255, 255, 255), width=int(lw * 1.15))
    d.arc([int(s4 * 0.33), int(s4 * 0.51), int(s4 * 0.56), int(s4 * 0.72)], start=15, end=270, fill=(255, 255, 255, 255), width=int(lw * 1.1))
    d.arc([int(s4 * 0.53), int(s4 * 0.20), int(s4 * 0.75), int(s4 * 0.42)], start=90, end=200, fill=(255, 255, 255, 255), width=int(lw * 1.1))
    icons.append(tt.resize((size, size), Image.Resampling.LANCZOS))

    # 3. WhatsApp circle icon
    wa = Image.new("RGBA", (s4, s4), (0, 0, 0, 0))
    d = ImageDraw.Draw(wa)
    d.arc([pad, pad, s4 - pad, s4 - pad], start=245, end=200, fill=(255, 255, 255, 255), width=lw)
    d.line([(int(s4 * 0.14), int(s4 * 0.86)), (int(s4 * 0.25), int(s4 * 0.74))], fill=(255, 255, 255, 255), width=lw)
    d.line([(int(s4 * 0.14), int(s4 * 0.86)), (int(s4 * 0.31), int(s4 * 0.82))], fill=(255, 255, 255, 255), width=lw)
    d.arc([int(s4 * 0.31), int(s4 * 0.31), int(s4 * 0.69), int(s4 * 0.69)], start=40, end=235, fill=(255, 255, 255, 255), width=int(lw * 1.15))
    icons.append(wa.resize((size, size), Image.Resampling.LANCZOS))

    return tuple(icons)


def draw_coral_contact_bar(canvas: Image.Image, y1: int, handle: str, whatsapp: str):
    """Official bottom-left fading coral-orange bar with IG/TikTok/WA icons."""
    bar_h = 49
    bar_y0 = y1 - 116
    bar_w = 650
    grad = np.zeros((bar_h, bar_w, 4), dtype=np.uint8)
    xs = np.arange(bar_w, dtype=np.float32)
    # Warm coral-orange matching official PDF (#E86A3D solid -> smooth fade out x=450..640)
    grad[:, :, 0] = 232
    grad[:, :, 1] = 104
    grad[:, :, 2] = 56
    alpha = np.where(xs <= 440.0, 246.0, np.clip((640.0 - xs) / 200.0, 0.0, 1.0) ** 1.4 * 246.0)
    grad[:, :, 3] = np.round(alpha).astype(np.uint8)[None, :]
    canvas.alpha_composite(Image.fromarray(grad, mode="RGBA"), (0, bar_y0))

    ig, tt, wa = draw_social_icons(32)
    cy = bar_y0 + bar_h // 2
    font = load_font("PlusJakartaSans-Bold.ttf", 22)
    draw = ImageDraw.Draw(canvas)

    cur_x = 18
    canvas.alpha_composite(ig, (cur_x, cy - 16))
    cur_x += 38
    canvas.alpha_composite(tt, (cur_x, cy - 16))
    cur_x += 40
    draw.text((cur_x, cy), handle, fill=(255, 255, 255, 255), font=font, anchor="lm")
    bb = draw.textbbox((cur_x, cy), handle, font=font, anchor="lm")
    cur_x = bb[2] + 34
    canvas.alpha_composite(wa, (cur_x, cy - 16))
    cur_x += 40
    draw.text((cur_x, cy), whatsapp, fill=(255, 255, 255, 255), font=font, anchor="lm")


def draw_official_headers(canvas: Image.Image, y0: int, is_dark: bool, assets_dir: str):
    """Composite crisp official BLK + Kemnaker/SIAPkerja header logos matching PDF positions."""
    l_name = "header_left_white.png" if is_dark else "header_left_navy.png"
    r_name = "header_right_white.png" if is_dark else "header_right_navy.png"
    lp = os.path.join(assets_dir, l_name)
    rp = os.path.join(assets_dir, r_name)
    if os.path.isfile(lp):
        lim = Image.open(lp).convert("RGBA")
        tw = 380
        th = int(round(lim.height * (tw / lim.width)))
        lim = lim.resize((tw, th), Image.Resampling.LANCZOS)
        canvas.alpha_composite(lim, (20, y0 + 45))
    if os.path.isfile(rp):
        rim = Image.open(rp).convert("RGBA")
        tw = 320
        th = int(round(rim.height * (tw / rim.width)))
        rim = rim.resize((tw, th), Image.Resampling.LANCZOS)
        canvas.alpha_composite(rim, (W - tw - 20, y0 + 60))


def draw_tilted_title_block(canvas: Image.Image, eyebrow: str, title: str, tag: str, cy: int):
    """Signature right-side tilted yellow eyebrow + white headline + white speech-bubble tag pill."""
    bw, bh = 510, 420
    block = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(block)

    f_eye = load_font("PlusJakartaSans-ExtraBold.ttf", 29)
    f_hl = load_font("PlusJakartaSans-ExtraBold.ttf", 58)
    f_tag = load_font("PlusJakartaSans-ExtraBold.ttf", 31)

    cx = bw // 2 + 12
    cur_y = 48
    if eyebrow:
        eye_up = eyebrow.upper().strip()
        d.text((cx + 2, cur_y + 2), eye_up, fill=(10, 22, 62, 120), font=f_eye, anchor="mm")
        d.text((cx, cur_y), eye_up, fill=(250, 204, 21, 255), font=f_eye, anchor="mm")
        cur_y += 62

    lines = [ln.strip() for ln in title.split("\n") if ln.strip()][:2]
    # Fit strictly inside right half so it never touches the tilted hero photo frame
    max_lw = max((d.textbbox((0, 0), ln, font=f_hl)[2] for ln in lines), default=100)
    if max_lw > 420:
        f_hl = load_font("PlusJakartaSans-ExtraBold.ttf", max(40, int(round(58 * 420 / max_lw))))

    for ln in lines:
        d.text((cx + 3, cur_y + 4), ln, fill=(10, 22, 62, 145), font=f_hl, anchor="mm")
        d.text((cx, cur_y), ln, fill=(255, 255, 255, 255), font=f_hl, anchor="mm")
        cur_y += int(f_hl.size * 1.10)

    if tag:
        cur_y += 28
        tag_str = tag.strip()
        tbb = d.textbbox((0, 0), tag_str, font=f_tag)
        tw_txt = tbb[2] - tbb[0]
        if tw_txt > 370:
            f_tag = load_font("PlusJakartaSans-ExtraBold.ttf", max(24, int(round(31 * 370 / tw_txt))))
            tbb = d.textbbox((0, 0), tag_str, font=f_tag)
            tw_txt = tbb[2] - tbb[0]
        pw = tw_txt + 48
        ph = 70
        px0 = cx - pw // 2
        py0 = cur_y - ph // 2
        sh = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        poly = [
            (px0 + 4, py0 + 2),
            (px0 + pw, py0),
            (px0 + pw - 6, py0 + ph),
            (px0, py0 + ph - 2),
        ]
        pointer = [(px0 + 4, py0 + 16), (px0 - 28, py0 + 32), (px0 + 4, py0 + 48)]
        sd.polygon([(x + 3, y + 6) for x, y in poly], fill=(10, 22, 62, 130))
        sd.polygon([(x + 3, y + 6) for x, y in pointer], fill=(10, 22, 62, 130))
        block = Image.alpha_composite(block, sh.filter(ImageFilter.GaussianBlur(7)))
        d = ImageDraw.Draw(block)
        d.polygon(poly, fill=(255, 255, 255, 255))
        d.polygon(pointer, fill=(255, 255, 255, 255))
        d.text((cx, cur_y + 1), tag_str, fill=(30, 58, 138, 255), font=f_tag, anchor="mm")

    rot = block.rotate(5.0, resample=Image.Resampling.BICUBIC, expand=True)
    tx = min(W - rot.width - 14, max(548, int(W - rot.width - 18)))
    ty = int(cy - rot.height // 2)
    canvas.alpha_composite(rot, (tx, ty))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="Output JPEG path")
    ap.add_argument("--style", choices=["dokumentasi", "info"], default=None)
    ap.add_argument("--eyebrow", default=None)
    ap.add_argument("--title", default=None)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--subtitle", default=None)
    ap.add_argument("--hero", default=None, help="Hero image OR MP4 video path")
    ap.add_argument("--subject", default=None, help="Optional transparent cutout PNG hero (Page 1 style)")
    ap.add_argument("--timeline", default=None, help="Optional timeline.json to auto-read cover metadata")
    ap.add_argument("--brand", default=None, help="Optional brand.json")
    args = ap.parse_args()

    root = script_root()
    default_brand = os.path.abspath(os.path.join(root, "..", "resources", "brand.json"))
    brand = json.load(open(args.brand or default_brand, encoding="utf-8"))
    assets_dir = os.path.abspath(os.path.join(root, "..", "assets"))
    cov_cfg = brand.get("cover", {})

    tl = json.load(open(args.timeline, encoding="utf-8")) if (args.timeline and os.path.isfile(args.timeline)) else {}
    tl_cov = tl.get("cover", {}) if isinstance(tl.get("cover"), dict) else {}

    style = args.style or tl_cov.get("style") or cov_cfg.get("default_style", "dokumentasi")
    y0 = int(cov_cfg.get("grid_y0", 240))
    y1 = int(cov_cfg.get("grid_y1", 1680))
    card_h = y1 - y0
    handle = cov_cfg.get("social_handle", brand.get("social", {}).get("instagram", "blkmagelang").lstrip("@"))
    whatsapp = cov_cfg.get("whatsapp", brand.get("social", {}).get("whatsapp", "08987143888"))

    first_hdr = (tl.get("headers") or [{}])[0]
    eyebrow = args.eyebrow or tl_cov.get("eyebrow") or first_hdr.get("pill", "BLK KAB. MAGELANG")
    title = args.title or tl_cov.get("title") or ("Dokumentasi\nPelatihan" if style == "dokumentasi" else (first_hdr.get("headline") or "Info\nPelatihan"))
    tag = args.tag or tl_cov.get("tag") or tl.get("title", "BLK Masuk Pondok")
    if len(tag) > 22 and not args.tag and not tl_cov.get("tag"):
        tag = "BLK Masuk Pondok"
    subtitle = args.subtitle or tl_cov.get("subtitle") or f"Program resmi {brand.get('institution', 'BLK Kabupaten Magelang')}"

    # Load hero image if provided
    hero_im = None
    if args.subject and os.path.isfile(args.subject):
        subj_im = Image.open(args.subject).convert("RGBA")
    else:
        subj_im = None
    if args.hero and os.path.isfile(args.hero):
        ext = os.path.splitext(args.hero)[1].lower()
        if ext in (".mp4", ".mov", ".mkv", ".webm"):
            hero_im = pick_best_frame_from_video(args.hero)
        else:
            hero_im = ImageOps.exif_transpose(Image.open(args.hero)).convert("RGB")
        # Crisp editorial brightness & vibrancy lift for thumbnail clickability
        hero_im = ImageEnhance.Color(ImageEnhance.Contrast(hero_im).enhance(1.06)).enhance(1.08)

    if style == "dokumentasi":
        outer = (238, 241, 246, 255)
        canvas = Image.new("RGBA", (W, H), outer)
        card = build_radial_cobalt_bg(card_h)
        canvas.alpha_composite(card, (0, y0))

        # Hero visual on left-center
        if subj_im is not None:
            tw = 740
            th = int(round(subj_im.height * (tw / subj_im.width)))
            if th > card_h - 260:
                th = card_h - 260
                tw = int(round(subj_im.width * (th / subj_im.height)))
            s_res = subj_im.resize((tw, th), Image.Resampling.LANCZOS)
            canvas.alpha_composite(s_res, (-10, y1 - th))
        elif hero_im is not None:
            fw, fh = 486, 864
            fg = cover_crop(hero_im, fw, fh, v_bias=0.25).convert("RGBA")
            pad_b = 11
            framed = Image.new("RGBA", (fw + pad_b * 2, fh + pad_b * 2), (0, 0, 0, 0))
            fd = ImageDraw.Draw(framed)
            fd.rounded_rectangle([0, 0, fw + pad_b * 2 - 1, fh + pad_b * 2 - 1], radius=32, fill=(255, 255, 255, 255))
            mask = Image.new("L", (fw, fh), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw, fh], radius=22, fill=255)
            framed.paste(fg, (pad_b, pad_b), mask)

            rot_f = framed.rotate(2.4, resample=Image.Resampling.BICUBIC, expand=True)
            sh = Image.new("RGBA", rot_f.size, (0, 0, 0, 0))
            sh.paste((10, 22, 62, 130), (0, 0), rot_f.split()[3])
            sh = sh.filter(ImageFilter.GaussianBlur(18))
            fx, fy = 22, y0 + 235
            canvas.alpha_composite(sh, (fx + 10, fy + 16))
            canvas.alpha_composite(rot_f, (fx, fy))

        draw_official_headers(canvas, y0, is_dark=True, assets_dir=assets_dir)
        draw_tilted_title_block(canvas, eyebrow, title, tag, cy=y0 + 640)
        draw_coral_contact_bar(canvas, y1, handle, whatsapp)
    else:
        # Official Page 2 "info" style (navy outer bands + Cloud Mist card + bold cobalt headline)
        outer = (34, 73, 123, 255)
        canvas = Image.new("RGBA", (W, H), outer)
        card = build_cloud_mist_bg(card_h)
        canvas.alpha_composite(card, (0, y0))
        draw_official_headers(canvas, y0, is_dark=False, assets_dir=assets_dir)

        d = ImageDraw.Draw(canvas)
        f_hl = load_font("PlusJakartaSans-ExtraBold.ttf", 98)
        f_sub = load_font("PlusJakartaSans-Bold.ttf", 36)
        hy = y0 + 210
        for ln in [x.strip() for x in title.split("\n") if x.strip()][:2]:
            d.text((54, hy), ln, fill=(29, 78, 216, 255), font=f_hl, anchor="lt")
            hy += 108
        if subtitle:
            d.text((56, hy + 18), subtitle[:48], fill=(30, 58, 138, 255), font=f_sub, anchor="lt")

        if hero_im is not None:
            fw, fh = 968, 720
            fg = cover_crop(hero_im, fw, fh, v_bias=0.25).convert("RGBA")
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([52, hy + 98, 52 + fw + 8, hy + 98 + fh + 10], radius=30, fill=(30, 58, 138, 75))
            canvas = Image.alpha_composite(canvas, sh.filter(ImageFilter.GaussianBlur(14)))
            mask = Image.new("L", (fw, fh), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw, fh], radius=26, fill=255)
            canvas.paste(fg, (56, hy + 90), mask)
            ImageDraw.Draw(canvas).rounded_rectangle([56, hy + 90, 56 + fw, hy + 90 + fh], radius=26, outline=(255, 255, 255, 255), width=6)

        draw_coral_contact_bar(canvas, y1, handle, whatsapp)

    # Guarantee outer bands are solid exact borders
    arr = np.asarray(canvas.convert("RGB")).copy()
    arr[:y0, :, :] = outer[:3]
    arr[y1:, :, :] = outer[:3]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    Image.fromarray(arr, mode="RGB").save(args.out, format="JPEG", quality=94, optimize=True)
    print(f"SUCCESS! Saved official cover ({style}, 1080x1920, 3:4 grid y={y0}..{y1}) -> {args.out}")


if __name__ == "__main__":
    main()
