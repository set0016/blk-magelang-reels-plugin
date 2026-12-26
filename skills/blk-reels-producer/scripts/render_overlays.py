#!/usr/bin/env python3
"""Render BLK Magelang 9:16 Reels Design System overlays (Electric Cobalt / Cloud Mist).

Features:
- 3-zone radial gradient (spotlight -> midtone -> vignette) + subtle noise grain (0.03-0.05)
- Alternating Dark (Electric Cobalt) <-> Light (Cloud Mist) themes (+ optional Petrol / Krem Klasik)
- Strict IG Reels Safe Zone (Top 0-288px & Bottom 1500-1920px empty, Right UI margin x<=940 for y>960)
- Schema toggles: showSafeZoneGuides (mandatory False for final) & showFooterContact (default False)
- Plus Jakarta Sans (display, -0.03em) & Space Grotesk (eyebrow uppercase, +0.08em)
- Kinetic typography (useVoice): active word highlighted in #FACC15 (dark) / #FF6B35 (light)
- Easing.out(Easing.exp) entrances & useBeat pulse (scale 1.0->1.05, rotation +/-1.5deg)
- Two modes: documentary (translucent edge gradients + lower-third) & motion (full radial gradient)
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import sys
import threading
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920


def rgba(v):
    return tuple(int(c) for c in v)


def ease_out_exp(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 if x >= 1.0 else (1.0 - math.pow(2.0, -10.0 * x))


def beat_phase(t: float, bpm: float) -> float:
    """Return 0..1 envelope pulsing at each beat peak."""
    if bpm <= 0:
        return 0.0
    period = 60.0 / bpm
    frac = (t % period) / period
    return math.exp(-frac * 7.5)


def resolve_theme(brand: dict, theme_name: str, scene_idx: int) -> dict:
    themes = brand["themes"]
    if theme_name in ("electric_cobalt", "cloud_mist"):
        return themes[theme_name]
    opt = themes.get("optional", {})
    if theme_name in opt:
        return opt[theme_name]
    return themes["electric_cobalt"] if (scene_idx % 2 == 0) else themes["cloud_mist"]


def _font_search_dirs(script_dir: str) -> list:
    dirs = [
        os.path.join(script_dir, "..", "fonts"),
        os.path.join(script_dir, "..", "..", "..", "fonts"),
        "/usr/share/fonts/truetype/plus-jakarta-sans",
        "/usr/share/fonts/truetype/jakarta",
        "/usr/share/fonts/truetype/space-grotesk",
        "/usr/share/fonts/truetype/montserrat",
        "/usr/share/fonts/truetype/dejavu",
        os.path.expanduser("~/.local/share/fonts"),
    ]
    if os.name == "nt":
        win_dir = os.environ.get("WINDIR", r"C:\Windows")
        local_app = os.environ.get("LOCALAPPDATA", "")
        dirs.append(os.path.join(win_dir, "Fonts"))
        if local_app:
            dirs.append(os.path.join(local_app, "Microsoft", "Windows", "Fonts"))
    return [os.path.abspath(d) for d in dirs if d]


class FontManager:
    FALLBACKS = {
        "display_extrabold": [
            "PlusJakartaSans-ExtraBold.ttf",
            "PlusJakartaSans-Bold.ttf",
            "Montserrat-Black.ttf",
            "Montserrat-ExtraBold.ttf",
            "segoeuib.ttf",
            "arialbd.ttf",
            "DejaVuSans-Bold.ttf",
        ],
        "display_bold": [
            "PlusJakartaSans-Bold.ttf",
            "PlusJakartaSans-SemiBold.ttf",
            "Montserrat-Bold.ttf",
            "segoeuib.ttf",
            "arialbd.ttf",
            "DejaVuSans-Bold.ttf",
        ],
        "label_bold": [
            "SpaceGrotesk-Bold.ttf",
            "SpaceGrotesk-SemiBold.ttf",
            "Montserrat-ExtraBold.ttf",
            "segoeuib.ttf",
            "arialbd.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    }

    def __init__(self, brand_fonts: dict, script_dir: str):
        self.brand_fonts = brand_fonts or {}
        self.search_dirs = _font_search_dirs(script_dir)
        self.resolved_paths = {}
        self.cache = {}
        self.warned = set()

    def _find_path(self, key: str) -> str:
        if key in self.resolved_paths:
            return self.resolved_paths[key]

        candidates = []
        raw = self.brand_fonts.get(key)
        if isinstance(raw, str):
            candidates.append(raw)
        elif isinstance(raw, list):
            candidates.extend(raw)
        candidates.extend(self.FALLBACKS.get(key, []))

        for cand in candidates:
            if os.path.isabs(cand) and os.path.isfile(cand):
                self.resolved_paths[key] = cand
                return cand
            fname = os.path.basename(cand)
            for d in self.search_dirs:
                p = os.path.join(d, fname)
                if os.path.isfile(p):
                    if key not in self.warned and (
                        ("PlusJakarta" in (raw[0] if isinstance(raw, list) and raw else str(raw)) and "Jakarta" not in fname)
                        or ("SpaceGrotesk" in (raw[0] if isinstance(raw, list) and raw else str(raw)) and "SpaceGrotesk" not in fname)
                    ):
                        print(f"[WARN] Font '{key}' preferred not found; using fallback: {p}", file=sys.stderr, flush=True)
                        self.warned.add(key)
                    self.resolved_paths[key] = p
                    return p

        self.resolved_paths[key] = ""
        return ""

    def get(self, key: str, size: int):
        ck = (key, int(size))
        if ck not in self.cache:
            p = self._find_path(key)
            if p:
                self.cache[ck] = ImageFont.truetype(p, int(size))
            else:
                if key not in self.warned:
                    print(f"[WARN] No TTF font found for '{key}'; using PIL default font.", file=sys.stderr, flush=True)
                    self.warned.add(key)
                self.cache[ck] = ImageFont.load_default()
        return self.cache[ck]


def measure_tracked_text(draw: ImageDraw.ImageDraw, text: str, font, tracking_px: float) -> float:
    if not text:
        return 0.0
    total = 0.0
    for i, ch in enumerate(text):
        bb = draw.textbbox((0, 0), ch, font=font)
        adv = draw.textlength(ch, font=font) if hasattr(draw, "textlength") else (bb[2] - bb[0])
        total += adv
        if i < len(text) - 1:
            total += tracking_px
    return total


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    pos: tuple,
    text: str,
    font,
    fill,
    tracking_em: float = 0.0,
    anchor: str = "lm",
    stroke_width: int = 0,
    stroke_fill=None,
):
    if not text:
        return
    size = getattr(font, "size", 32)
    tracking_px = size * tracking_em
    total_w = measure_tracked_text(draw, text, font, tracking_px)
    x, y = pos
    if anchor[0] == "m":
        cur_x = x - total_w * 0.5
    elif anchor[0] == "r":
        cur_x = x - total_w
    else:
        cur_x = x

    v_anchor = anchor[1] if len(anchor) > 1 else "m"
    ch_anchor = "l" + v_anchor
    for i, ch in enumerate(text):
        kwargs = {"font": font, "fill": fill, "anchor": ch_anchor}
        if stroke_width > 0 and stroke_fill is not None:
            kwargs["stroke_width"] = stroke_width
            kwargs["stroke_fill"] = stroke_fill
        draw.text((cur_x, y), ch, **kwargs)
        adv = draw.textlength(ch, font=font) if hasattr(draw, "textlength") else (draw.textbbox((0, 0), ch, font=font)[2])
        cur_x += adv + (tracking_px if i < len(text) - 1 else 0.0)


def wrap_headline(text: str, max_lines: int = 2) -> list:
    """Respect Headline Budget: split explicit '\\n' or '/' or wrap nicely into <=2 lines."""
    if "\n" in text:
        return [ln.strip() for ln in text.splitlines() if ln.strip()][:max_lines]
    if " / " in text:
        return [ln.strip() for ln in text.split(" / ") if ln.strip()][:max_lines]
    words = text.strip().split()
    if len(words) <= 2 or max_lines <= 1:
        return [" ".join(words)]
    mid = max(1, (len(words) + 1) // 2)
    return [" ".join(words[:mid]), " ".join(words[mid:])][:max_lines]


class BackgroundFactory:
    """Caches vectorized 3-zone radial gradients + deterministic grain (0.03-0.05 opacity)."""

    def __init__(self, noise_opacity: float = 0.04):
        self.noise_opacity = max(0.03, min(0.05, float(noise_opacity)))
        self.cache = {}
        rng = np.random.default_rng(42)
        self.grain = rng.normal(0.0, 255.0 * self.noise_opacity, (H, W, 1)).astype(np.float32)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        self.xx = xx / float(W)
        self.yy = yy / float(H)

    def get_motion_bg(self, theme_key: str, theme: dict) -> Image.Image:
        if theme_key in self.cache:
            return self.cache[theme_key].copy()

        cx, cy = theme.get("spotlight_center", [0.50, 0.38])
        mid_stop = float(theme.get("midtone_stop", 0.48))
        # Normalize aspect ratio so radial gradient forms a natural circle
        dx = (self.xx - cx) * (W / H)
        dy = (self.yy - cy)
        r = np.sqrt(dx * dx + dy * dy)
        max_r = 0.82
        t = np.clip(r / max_r, 0.0, 1.0)

        c0 = np.array(theme["spotlight"][:3], dtype=np.float32)
        c1 = np.array(theme["midtone"][:3], dtype=np.float32)
        c2 = np.array(theme["vignette"][:3], dtype=np.float32)

        t1 = np.clip(t / max(0.05, mid_stop), 0.0, 1.0)[..., None]
        t2 = np.clip((t - mid_stop) / max(0.05, 1.0 - mid_stop), 0.0, 1.0)[..., None]
        rgb = np.where(t[..., None] <= mid_stop, c0 + (c1 - c0) * t1, c1 + (c2 - c1) * t2)
        rgb = np.clip(rgb + self.grain, 0.0, 255.0).astype(np.uint8)
        alpha = np.full((H, W, 1), 255, dtype=np.uint8)
        img = Image.fromarray(np.concatenate([rgb, alpha], axis=2), mode="RGBA")
        self.cache[theme_key] = img
        return img.copy()


def build_doc_edge_scrim(theme: dict, top_y: int, bottom_y: int) -> Image.Image:
    """Translucent themed edge gradients strictly INSIDE [top_y, bottom_y) so center faces stay 100% clear."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    base_rgb = theme["doc_scrim"][:3]
    peak_a = float(theme["doc_scrim"][3]) if len(theme["doc_scrim"]) > 3 else 185.0

    # Top safe-box band (fade smoothly at 288->330, hold mildly, fade out cleanly to 0 at 660)
    t_fade_in_end = top_y + 32
    t_fade_out_start = top_y + 200
    t_fade_out_end = top_y + 380
    for y in range(top_y, min(bottom_y, t_fade_out_end)):
        if y < t_fade_in_end:
            u = (y - top_y) / max(1.0, t_fade_in_end - top_y)
            a = peak_a * 0.52 * math.sin(u * math.pi * 0.5)
        elif y < t_fade_out_start:
            a = peak_a * 0.52
        else:
            u = (y - t_fade_out_start) / max(1.0, t_fade_out_end - t_fade_out_start)
            a = peak_a * 0.52 * (1.0 - u) ** 1.7
        arr[y, :, 0] = base_rgb[0]
        arr[y, :, 1] = base_rgb[1]
        arr[y, :, 2] = base_rgb[2]
        arr[y, :, 3] = int(max(0, min(255, round(a))))

    # Bottom safe-box lower-third band (fade in 1140->1280, hold, fade to 0 strictly before 1500)
    b_start = max(top_y, bottom_y - 360)
    b_peak = bottom_y - 170
    b_end = bottom_y - 1
    for y in range(b_start, bottom_y):
        if y < b_peak:
            u = (y - b_start) / max(1.0, b_peak - b_start)
            a = peak_a * 0.78 * (u ** 1.4)
        else:
            u = (y - b_peak) / max(1.0, b_end - b_peak)
            a = peak_a * 0.78 * max(0.0, 1.0 - (u ** 2.2))
        arr[y, :, 0] = base_rgb[0]
        arr[y, :, 1] = base_rgb[1]
        arr[y, :, 2] = base_rgb[2]
        arr[y, :, 3] = int(max(0, min(255, round(a))))

    return Image.fromarray(arr, mode="RGBA")


def draw_safe_zone_guides(img: Image.Image, sz: dict, fonts: FontManager):
    """Draw preview-only IG Reels Safe Zone guides (MUST be False on final render)."""
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    top_y = int(sz["top_px"])
    bottom_y = int(sz["bottom_y"])
    pad_l = int(sz["padding_left"])
    pad_r = int(sz["padding_right"])
    right_ui_x = int(sz["right_ui_limit_x"])
    right_ui_y = int(sz["right_ui_start_y"])

    # Shaded forbidden regions
    d.rectangle([0, 0, W, top_y], fill=(239, 68, 68, 52))
    d.rectangle([0, bottom_y, W, H], fill=(239, 68, 68, 52))
    d.rectangle([right_ui_x, right_ui_y, W, bottom_y], fill=(250, 204, 21, 38))

    # Active Safe Box border
    d.rectangle([pad_l, top_y, W - pad_r, bottom_y], outline=(34, 197, 94, 210), width=3)
    d.line([(0, top_y), (W, top_y)], fill=(239, 68, 68, 220), width=3)
    d.line([(0, bottom_y), (W, bottom_y)], fill=(239, 68, 68, 220), width=3)
    d.line([(right_ui_x, right_ui_y), (right_ui_x, bottom_y)], fill=(250, 204, 21, 220), width=3)

    fl = fonts.get("label_bold", 22)
    d.text((W // 2, top_y // 2), f"TOP SAFE ZONE (0-{top_y}px) — KOSONG BERSIH", font=fl, fill=(255, 255, 255, 225), anchor="mm")
    d.text((W // 2, bottom_y + (H - bottom_y) // 2), f"BOTTOM SAFE ZONE ({bottom_y}-1920px) — KOSONG BERSIH", font=fl, fill=(255, 255, 255, 225), anchor="mm")
    img.alpha_composite(overlay)


def draw_eyebrow_pill(
    img: Image.Image,
    label: str,
    x: int,
    y: int,
    fonts: FontManager,
    bg_color,
    text_color,
    font_size: int = 28,
    max_right: int = 940,
    pulse_scale: float = 1.0,
    pulse_deg: float = 0.0,
):
    label = label.upper().strip()
    if not label:
        return 0
    fp = fonts.get("label_bold", font_size)
    tmp = ImageDraw.Draw(img)
    tw = measure_tracked_text(tmp, label, fp, font_size * 0.08)
    pad_h_pill = 38 if font_size <= 25 else 52
    pw = int(round(tw + pad_h_pill))
    ph = int(round(font_size + (20 if font_size <= 25 else 28)))
    if x + pw > max_right:
        pw = max(120, max_right - x)

    badge = Image.new("RGBA", (pw + 32, ph + 32), (0, 0, 0, 0))
    # Subtle drop shadow so pill pops crisply on any bright or dark footage
    sh = Image.new("RGBA", (pw + 32, ph + 32), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([16, 19, 16 + pw, 19 + ph], radius=ph // 2, fill=(0, 0, 0, 135))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    badge.alpha_composite(sh)
    bd = ImageDraw.Draw(badge)
    bd.rounded_rectangle(
        [16, 16, 16 + pw, 16 + ph],
        radius=ph // 2,
        fill=bg_color,
        outline=(255, 255, 255, 60),
        width=2,
    )
    draw_tracked_text(bd, (16 + pw * 0.5, 16 + ph * 0.5), label, fp, text_color, tracking_em=0.08, anchor="mm")

    if abs(pulse_scale - 1.0) > 0.002 or abs(pulse_deg) > 0.05:
        nw = max(1, int(round(badge.width * pulse_scale)))
        nh = max(1, int(round(badge.height * pulse_scale)))
        badge = badge.resize((nw, nh), Image.Resampling.BICUBIC)
        if abs(pulse_deg) > 0.05:
            badge = badge.rotate(pulse_deg, resample=Image.Resampling.BICUBIC, expand=True)

    bx = x - 16 - (badge.width - (pw + 32)) // 2
    by = y - 16 - (badge.height - (ph + 32)) // 2
    img.alpha_composite(badge, (bx, by))
    return ph


def draw_theme_shape(img: Image.Image, theme: dict, mode: str, pulse_scale: float = 1.0):
    """Draw halo (#93C5FD glow) on dark themes or contrast arch (#2563EB) on light themes (motion mode)."""
    if mode != "motion":
        return
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if theme.get("is_dark", True):
        halo_col = rgba(theme.get("halo", [147, 197, 253, 56]))
        r = int(round(300 * pulse_scale))
        cx, cy = 510, 760
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=halo_col)
        layer = layer.filter(ImageFilter.GaussianBlur(58))
        # Subtle crisp ring inside safe zone
        rd = ImageDraw.Draw(layer)
        r_ring = int(round(315 * pulse_scale))
        rd.ellipse([cx - r_ring, cy - r_ring, cx + r_ring, cy + r_ring], outline=(255, 255, 255, 34), width=3)
    else:
        arch_col = rgba(theme.get("arch", [37, 99, 235, 255]))
        # Clean rounded geometric arch strictly inside [288, 1500)
        arch_alpha = (arch_col[0], arch_col[1], arch_col[2], 32)
        cx, cy = 510, 810
        r = int(round(330 * pulse_scale))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=arch_alpha)
        d.rounded_rectangle([140, 1080, 880, 1290], radius=38, fill=(arch_col[0], arch_col[1], arch_col[2], 18))
    img.alpha_composite(layer)


def draw_header_block(
    img: Image.Image,
    hdr: dict,
    theme: dict,
    accents: dict,
    fonts: FontManager,
    sz: dict,
    mode: str,
    enter_u: float = 1.0,
    exit_u: float = 1.0,
    pulse: float = 0.0,
    doc_cfg: dict = None,
):
    doc_cfg = doc_cfg or {}
    top_y = int(sz["top_px"])
    left_x = int(sz["padding_left"])
    max_right = int(sz["right_ui_limit_x"])
    max_w = min(int(sz["max_width"]), max_right - left_x)
    is_dark = theme.get("is_dark", True)

    eased = ease_out_exp(enter_u)
    exit_clamped = max(0.0, min(1.0, exit_u))
    y_offset = int(round((1.0 - eased) * 34 - (1.0 - exit_clamped) * 20))
    target = Image.new("RGBA", (W, H), (0, 0, 0, 0)) if exit_clamped < 0.999 else img

    pill_text = hdr.get("pill", "")
    hl_text = hdr.get("headline")
    if not hl_text:
        l1 = hdr.get("line1", "").strip()
        l2 = hdr.get("line2", "").strip()
        hl_text = f"{l1}\n{l2}" if l2 else l1
    lines = wrap_headline(hl_text, max_lines=2)

    if mode == "motion":
        base_y = max(top_y + 72, 430) + y_offset
        hl_size = 86 if len(lines) >= 2 else 98
        pill_fs = 28
        pill_gap = 34
    else:
        # v1.5.0 IG Reels safe-zone spec: top:11% (211px), left:6% (65px), ~15% smaller for sleek look
        h_scale = float(doc_cfg.get("header_scale", 0.85))
        base_y = max(top_y, top_y + y_offset)
        hl_size = int(round((54 if len(lines) >= 2 else 62) * h_scale))  # ~46px / ~53px
        pill_fs = int(round(28 * h_scale))  # ~24px
        pill_gap = 12

    # Eyebrow / Pill Badge (Space Grotesk Bold uppercase +0.08em)
    if pill_text:
        if is_dark:
            p_bg = rgba(accents["yellow"])
            p_fg = rgba(accents["yellow_text"])
        else:
            p_bg = rgba(accents["coral_orange"])
            p_fg = rgba(accents["coral_text"])
        ph = draw_eyebrow_pill(
            target,
            pill_text,
            left_x,
            base_y,
            fonts,
            p_bg,
            p_fg,
            font_size=pill_fs,
            max_right=max_right,
            pulse_scale=1.0 + 0.03 * pulse,
            pulse_deg=0.8 * math.sin(pulse * math.pi) if pulse > 0.2 else 0.0,
        )
        text_y = base_y + ph + pill_gap
    else:
        text_y = base_y

    # Stat callout (optional in motion mode)
    stat_text = hdr.get("stat")
    if mode == "motion" and stat_text:
        fstat = fonts.get("display_extrabold", 112)
        d = ImageDraw.Draw(target)
        stat_col = rgba(accents["yellow"]) if is_dark else rgba(theme.get("text_accent", theme["text_primary"]))
        draw_tracked_text(d, (left_x, text_y + 52), str(stat_text), fstat, stat_col, tracking_em=-0.03, anchor="lm")
        text_y += 126

    # Headline (Plus Jakarta Sans ExtraBold, max 2 lines, tracking -0.03em, line-height 1.08)
    text_max_w = (max_w - 64) if mode == "documentary" else max_w
    fhl = fonts.get("display_extrabold", hl_size)
    tmp = ImageDraw.Draw(target)
    widest = 0.0
    while hl_size > 38:
        fhl = fonts.get("display_extrabold", hl_size)
        widest = max((measure_tracked_text(tmp, ln, fhl, hl_size * -0.03) for ln in lines), default=0.0)
        if widest <= text_max_w:
            break
        hl_size -= 4

    line_h = int(round(hl_size * 1.12))

    if mode == "documentary":
        # Compact tight-fitting dark frosted backdrop chip behind headline (zero video wash!)
        radius = int(doc_cfg.get("header_radius", 18))
        chip_bg = rgba(doc_cfg.get("chip_bg", [15, 23, 42, 214]))
        chip_border = rgba(doc_cfg.get("chip_border", [255, 255, 255, 48]))
        chip_shadow = rgba(doc_cfg.get("chip_shadow", [0, 0, 0, 150]))
        accent_bar = rgba(
            doc_cfg.get("chip_accent_bar_dark", [250, 204, 21, 255])
            if is_dark
            else doc_cfg.get("chip_accent_bar_light", [255, 107, 53, 255])
        )
        pad_right_chip = 24
        pad_left_text = 26  # room for 6px accent bar + clean breathing gap
        x0 = left_x
        x1 = min(left_x + max_w, int(round(left_x + pad_left_text + widest + pad_right_chip)))
        y0 = int(text_y - 10)
        y1 = int(text_y + len(lines) * line_h + 10)

        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + 6, x1, y1 + 6], radius=radius, fill=chip_shadow)
        sh = sh.filter(ImageFilter.GaussianBlur(8))
        target.alpha_composite(sh)

        cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cl)
        cd.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=chip_bg, outline=chip_border, width=2)
        cd.rounded_rectangle([x0 + 11, y0 + 12, x0 + 17, y1 - 12], radius=3, fill=accent_bar)
        target.alpha_composite(cl)

        d = ImageDraw.Draw(target)
        fg_line1 = (255, 255, 255, 255)
        fg_line2 = rgba(doc_cfg.get("caption_active", [250, 204, 21, 255]))
        for idx, ln in enumerate(lines):
            cy = text_y + idx * line_h + line_h * 0.5
            col = fg_line1 if idx == 0 else fg_line2
            draw_tracked_text(d, (x0 + pad_left_text, cy), ln, fhl, col, tracking_em=-0.03, anchor="lm")
    else:
        fg_main = rgba(theme["text_primary"])
        fg_accent = rgba(accents["yellow"]) if is_dark else rgba(theme.get("text_accent", theme["text_primary"]))
        d = ImageDraw.Draw(target)
        for idx, ln in enumerate(lines):
            cy = text_y + idx * line_h + hl_size // 2
            col = fg_main if idx == 0 else fg_accent
            draw_tracked_text(d, (left_x, cy), ln, fhl, col, tracking_em=-0.03, anchor="lm")

    # Optional short sublabel body (only in motion mode to keep documentary clean)
    sub_text = hdr.get("sub")
    if mode == "motion" and sub_text:
        fsub = fonts.get("display_bold", 38)
        sub_y = text_y + len(lines) * line_h + 36
        sub_col = rgba(theme.get("text_secondary", theme["text_primary"]))
        # Card surface for body in motion mode
        card_box = [left_x, sub_y, left_x + max_w, sub_y + 104]
        cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cl)
        if not is_dark:
            shc = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(shc).rounded_rectangle(
                [card_box[0], card_box[1] + 12, card_box[2], card_box[3] + 12],
                radius=24,
                fill=rgba(theme.get("card_shadow", [30, 58, 138, 26])),
            )
            shc = shc.filter(ImageFilter.GaussianBlur(14))
            target.alpha_composite(shc)
        cd.rounded_rectangle(
            card_box,
            radius=24,
            fill=rgba(theme["card_bg"]),
            outline=rgba(theme["card_border"]),
            width=2,
        )
        target.alpha_composite(cl)
        draw_tracked_text(
            ImageDraw.Draw(target),
            (left_x + 30, (card_box[1] + card_box[3]) * 0.5),
            sub_text,
            fsub,
            sub_col,
            tracking_em=-0.02,
            anchor="lm",
        )

    if exit_clamped < 0.999:
        r_ch, g_ch, b_ch, a_ch = target.split()
        a_ch = a_ch.point(lambda p: int(p * exit_clamped))
        img.alpha_composite(Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch)))


def draw_kinetic_subtitle(
    img: Image.Image,
    phrase_words: list,
    active_idx: int,
    theme: dict,
    fonts: FontManager,
    sz: dict,
    mode: str,
    doc_cfg: dict = None,
):
    """Kinetic typography (useVoice): bottom:21% centered max-width:78%, max 2 lines, thin dark chip."""
    if not phrase_words:
        return
    doc_cfg = doc_cfg or {}
    consistent_doc = (mode == "documentary") and bool(doc_cfg.get("consistent_caption_style", True))
    is_dark = theme.get("is_dark", True)
    tmp = ImageDraw.Draw(img)

    strip_punct = consistent_doc and bool(doc_cfg.get("strip_caption_punct", True))
    tokens = []
    for w in phrase_words:
        tok = w["w"].upper()
        if strip_punct:
            tok = re.sub(r"[.,;:\u2013\u2014]+$", "", tok).strip()
        tokens.append(tok or w["w"].upper())

    if consistent_doc:
        # Exact IG Reels safe zone: centered, max-width 78% (842px), max 2 lines, thin padding, bottom: 21%
        max_box_w = int(sz.get("max_width", 842))
        pad_x = int(doc_cfg.get("caption_pad_x", 18))
        pad_y = int(doc_cfg.get("caption_pad_y", 7))
        radius = int(doc_cfg.get("caption_radius", 16))
        max_lines = int(doc_cfg.get("caption_max_lines", 2))
        pop_scale = float(doc_cfg.get("active_word_pop_scale", 1.07))
        wrap_max_w = max_box_w - 2 * pad_x
        center_x = W * 0.5

        font_size = int(doc_cfg.get("caption_font_size", 40))
        while font_size >= 28:
            fsub = fonts.get("display_extrabold", font_size)
            fsub_active = fonts.get("display_extrabold", int(round(font_size * pop_scale)))
            space_w = max(11, int(round(font_size * 0.34)))
            lines = []
            cur_ln, cur_w = [], 0.0
            for idx, txt in enumerate(tokens):
                use_f = fsub_active if (idx == active_idx) else fsub
                use_fs = int(round(font_size * pop_scale)) if (idx == active_idx) else font_size
                tw = measure_tracked_text(tmp, txt, use_f, use_fs * -0.02)
                if cur_ln and cur_w + space_w + tw > wrap_max_w:
                    lines.append(cur_ln)
                    cur_ln, cur_w = [(idx, txt, tw, idx == active_idx)], tw
                else:
                    cur_w = (cur_w + space_w + tw) if cur_ln else tw
                    cur_ln.append((idx, txt, tw, idx == active_idx))
            if cur_ln:
                lines.append(cur_ln)
            if len(lines) <= max_lines:
                break
            font_size -= 2

        lines = lines[:max_lines]
        line_h = int(round(font_size * 1.24))
        total_h = len(lines) * line_h
        row_widths = [sum(x[2] for x in ln) + space_w * (len(ln) - 1) for ln in lines]
        max_row_w = max(row_widths, default=0.0)

        y1 = min(int(sz.get("y_subtitle_bottom", 1626)), int(sz["bottom_y"]) - 4)
        y0 = max(int(sz["top_px"]), y1 - (total_h + 2 * pad_y))
        base_y = y0 + pad_y
        x0 = max(int(round(center_x - max_box_w * 0.5)), int(round(center_x - max_row_w * 0.5 - pad_x)))
        x1 = min(int(round(center_x + max_box_w * 0.5)), int(round(center_x + max_row_w * 0.5 + pad_x)))

        cap_bg = rgba(doc_cfg.get("caption_bg", [15, 23, 42, 216]))
        cap_border = rgba(doc_cfg.get("caption_border", [255, 255, 255, 48]))
        cap_shadow = rgba(doc_cfg.get("chip_shadow", [0, 0, 0, 155]))
        inactive_col = rgba(doc_cfg.get("caption_text", [255, 255, 255, 255]))
        active_col = rgba(doc_cfg.get("caption_active", [250, 204, 21, 255]))

        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([x0, y0 + 5, x1, y1 + 5], radius=radius, fill=cap_shadow)
        sh = sh.filter(ImageFilter.GaussianBlur(7))
        img.alpha_composite(sh)

        pill_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(pill_layer).rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=cap_bg, outline=cap_border, width=2)
        img.alpha_composite(pill_layer)

        d = ImageDraw.Draw(img)
        for li, ln in enumerate(lines):
            row_w = row_widths[li]
            x = center_x - row_w * 0.5
            cy = base_y + li * line_h + line_h * 0.5
            for idx, txt, tw, is_act in ln:
                col = active_col if is_act else inactive_col
                draw_tracked_text(
                    d,
                    (x + tw * 0.5, cy - (1 if is_act else 0)),
                    txt,
                    fsub_active if is_act else fsub,
                    col,
                    tracking_em=-0.02,
                    anchor="mm",
                )
                x += tw + space_w
        return

    # Motion mode: theme-aware highlight (#FACC15 dark, #FF6B35 light)
    font_size = 50
    fsub = fonts.get("display_extrabold", font_size)
    max_w = min(int(sz["max_width"]), int(sz["right_ui_limit_x"]) - int(sz["padding_left"]))
    space_w = 18
    lines, cur_ln, cur_w = [], [], 0.0
    for idx, txt in enumerate(tokens):
        tw = measure_tracked_text(tmp, txt, fsub, font_size * -0.02)
        if cur_ln and cur_w + space_w + tw > max_w:
            lines.append(cur_ln)
            cur_ln, cur_w = [(idx, txt, tw)], tw
        else:
            cur_w = (cur_w + space_w + tw) if cur_ln else tw
            cur_ln.append((idx, txt, tw))
    if cur_ln:
        lines.append(cur_ln)
    line_h = int(round(font_size * 1.30))
    total_h = len(lines) * line_h
    center_y = min(int(sz["y_subtitle_center"]), int(sz["bottom_y"]) - 60 - total_h // 2)
    base_y = center_y - total_h // 2
    center_x = W * 0.5
    active_col = rgba(theme["kinetic_highlight"])
    inactive_col = (255, 255, 255, 255) if is_dark else rgba(theme["text_primary"])
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    cmds = []
    for li, ln in enumerate(lines):
        row_w = sum(x[2] for x in ln) + space_w * (len(ln) - 1)
        x = center_x - row_w * 0.5
        cy = base_y + li * line_h + line_h * 0.5
        for idx, txt, tw in ln:
            is_active = (idx == active_idx)
            if is_dark:
                sd.text((x + tw * 0.5 + 2, cy + 4), txt, font=fsub, fill=(0, 0, 0, 170), anchor="mm")
            cmds.append((x + tw * 0.5, cy, txt, is_active))
            x += tw + space_w
    if is_dark:
        sh = sh.filter(ImageFilter.GaussianBlur(6))
        img.alpha_composite(sh)
    d = ImageDraw.Draw(img)
    for cx, cy, txt, is_active in cmds:
        col = active_col if is_active else inactive_col
        draw_tracked_text(d, (cx, cy), txt, fsub, col, tracking_em=-0.02, anchor="mm")


def draw_cta_card(
    img: Image.Image,
    cta_cfg: dict,
    brand: dict,
    theme: dict,
    accents: dict,
    fonts: FontManager,
    sz: dict,
    mode: str,
    enter_u: float = 1.0,
    pulse: float = 0.0,
    doc_cfg: dict = None,
):
    doc_cfg = doc_cfg or {}
    is_dark = theme.get("is_dark", True)
    eased = ease_out_exp(enter_u)
    y_shift = int(round((1.0 - eased) * 44))

    cx = W * 0.5
    card_w = int(sz.get("max_width", 842))
    x0 = int(cx - card_w * 0.5)
    x1 = int(cx + card_w * 0.5)

    use_dark_frosted_cta = (mode == "documentary") and (doc_cfg.get("cta_style", "dark_frosted") == "dark_frosted")
    if use_dark_frosted_cta:
        # Compact lower-half dark frosted glass card (keeps faces/framed outro photo clearly visible above!)
        y0 = int(doc_cfg.get("cta_y0", 960)) + y_shift
        y1 = min(int(doc_cfg.get("cta_y1", 1540)) + y_shift, int(sz["bottom_y"]) - 15)
        card_fill = rgba(doc_cfg.get("cta_bg", [15, 23, 42, 226]))
        card_border = rgba(doc_cfg.get("cta_border", [255, 255, 255, 56]))
        title_col = (255, 255, 255, 255)
        title_col2 = rgba(doc_cfg.get("caption_active", [250, 204, 21, 255]))
        sub_col = (219, 234, 254, 240)
        period_bg = (255, 255, 255, 26)
        kicker_bg, kicker_fg = rgba(accents["yellow"]), rgba(accents["yellow_text"])
    else:
        y0 = 490 + y_shift
        y1 = 1235 + y_shift
        card_fill = rgba(theme["card_bg"]) if mode == "motion" else ((15, 35, 92, 225) if is_dark else (255, 255, 255, 246))
        card_border = rgba(theme["card_border"])
        title_col = rgba(theme["text_primary"])
        title_col2 = title_col
        sub_col = rgba(theme.get("text_secondary" if is_dark else "text_accent", theme["text_primary"]))
        period_bg = (255, 255, 255, 34) if is_dark else (238, 242, 246, 255)
        kicker_bg = rgba(accents["yellow"]) if is_dark else rgba(theme.get("arch", [37, 99, 235, 255]))
        kicker_fg = rgba(accents["yellow_text"]) if is_dark else (255, 255, 255, 255)

    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [x0, y0 + 14, x1, y1 + 14],
        radius=32 if use_dark_frosted_cta else 36,
        fill=(0, 0, 0, 150) if use_dark_frosted_cta else rgba(theme.get("card_shadow", [30, 58, 138, 26])),
    )
    sh = sh.filter(ImageFilter.GaussianBlur(20))
    img.alpha_composite(sh)

    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(cl).rounded_rectangle([x0, y0, x1, y1], radius=32 if use_dark_frosted_cta else 36, fill=card_fill, outline=card_border, width=2)
    img.alpha_composite(cl)

    # Centered eyebrow pill
    kicker = cta_cfg.get("kicker", "PELATIHAN VOKASI")
    fk_tmp = fonts.get("label_bold", 26 if use_dark_frosted_cta else 28)
    kw = measure_tracked_text(ImageDraw.Draw(img), kicker.upper(), fk_tmp, (26 if use_dark_frosted_cta else 28) * 0.08) + 52
    draw_eyebrow_pill(
        img,
        kicker,
        int(cx - kw * 0.5),
        y0 + (34 if use_dark_frosted_cta else 62),
        fonts,
        kicker_bg,
        kicker_fg,
        font_size=26 if use_dark_frosted_cta else 28,
        max_right=x1 - 20,
    )

    # Headline (max 2 lines)
    title_lines = wrap_headline(cta_cfg.get("title", "SANTRI\nKOMPETEN"), max_lines=2)
    ft_size = (62 if len(title_lines) >= 2 else 74) if use_dark_frosted_cta else (76 if len(title_lines) >= 2 else 88)
    ft = fonts.get("display_extrabold", ft_size)
    d = ImageDraw.Draw(img)
    t_y = y0 + (142 if use_dark_frosted_cta else 215)
    t_step = int(ft_size * 1.08)
    for idx, ln in enumerate(title_lines):
        draw_tracked_text(d, (cx, t_y + idx * t_step), ln, ft, title_col if idx == 0 else title_col2, tracking_em=-0.03, anchor="mm")

    inst_y = t_y + len(title_lines) * t_step + (18 if use_dark_frosted_cta else 42)
    draw_tracked_text(
        d,
        (cx, inst_y),
        brand["institution"].upper(),
        fonts.get("label_bold", 26 if use_dark_frosted_cta else 30),
        sub_col,
        tracking_em=0.08,
        anchor="mm",
    )

    period = cta_cfg.get("period", "")
    btn_y = inst_y + (76 if use_dark_frosted_cta else 135)
    if period:
        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        p_h = 54 if use_dark_frosted_cta else 70
        p_top = inst_y + (26 if use_dark_frosted_cta else 42)
        pd.rounded_rectangle(
            [x0 + 80, p_top, x1 - 80, p_top + p_h],
            radius=p_h // 2,
            fill=period_bg,
            outline=card_border,
            width=2,
        )
        img.alpha_composite(pl)
        draw_tracked_text(
            ImageDraw.Draw(img),
            (cx, p_top + p_h * 0.5),
            period.upper(),
            fonts.get("label_bold", 25 if use_dark_frosted_cta else 28),
            (255, 255, 255, 255) if use_dark_frosted_cta else rgba(theme["text_primary"]),
            tracking_em=0.06,
            anchor="mm",
        )
        btn_y = p_top + p_h + (22 if use_dark_frosted_cta else 38)

    # Pulsing Coral Orange CTA Button
    btn_text = cta_cfg.get("button", "SHARE & TAG TEMANMU!").upper()
    bw, bh = int(card_w - 96), (82 if use_dark_frosted_cta else 94)
    btn_img = Image.new("RGBA", (bw + 40, bh + 40), (0, 0, 0, 0))
    bd = ImageDraw.Draw(btn_img)
    bd.rounded_rectangle([20, 20, 20 + bw, 20 + bh], radius=bh // 2, fill=rgba(accents["coral_orange"]))
    draw_tracked_text(bd, (20 + bw * 0.5, 20 + bh * 0.5), btn_text, fonts.get("label_bold", 27 if use_dark_frosted_cta else 29), rgba(accents["coral_text"]), tracking_em=0.06, anchor="mm")

    p_scale = 1.0 + 0.045 * pulse
    p_deg = 1.2 * math.sin(pulse * math.pi) if pulse > 0.2 else 0.0
    if p_scale > 1.003:
        btn_img = btn_img.resize((int(btn_img.width * p_scale), int(btn_img.height * p_scale)), Image.Resampling.BICUBIC)
        if abs(p_deg) > 0.05:
            btn_img = btn_img.rotate(p_deg, resample=Image.Resampling.BICUBIC, expand=True)

    bx = int(cx - btn_img.width * 0.5)
    by = int(min(btn_y, y1 - (132 if use_dark_frosted_cta else 150)) - (btn_img.height - (bh + 40)) * 0.5)
    img.alpha_composite(btn_img, (bx, by))

    draw_tracked_text(
        ImageDraw.Draw(img),
        (cx, y1 - (34 if use_dark_frosted_cta else 52)),
        f"{brand['greeting']}  •  {brand['social']['instagram']}",
        fonts.get("display_bold", 25 if use_dark_frosted_cta else 28),
        (219, 234, 254, 235) if use_dark_frosted_cta else rgba(theme.get("text_secondary" if is_dark else "text_primary")),
        tracking_em=-0.01,
        anchor="mm",
    )


def draw_footer_contact(img: Image.Image, text: str, theme: dict, fonts: FontManager, sz: dict, mode: str = "documentary"):
    """Optional footer contact strictly ABOVE bottom safe margin (bottom: 420px -> y<=1490)."""
    y_center = min(int(sz.get("y_footer_contact", 1468)), int(sz["bottom_y"]) - 28)
    cx = (int(sz["padding_left"]) + int(sz["right_ui_limit_x"])) * 0.5
    fnt = fonts.get("label_bold", 24)
    label = text.upper()
    if mode == "documentary":
        tmp = ImageDraw.Draw(img)
        tw = measure_tracked_text(tmp, label, fnt, 24 * 0.06)
        pw = int(round(tw + 40))
        ph = 38
        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(pl).rounded_rectangle(
            [cx - pw * 0.5, y_center - ph * 0.5, cx + pw * 0.5, y_center + ph * 0.5],
            radius=ph // 2,
            fill=(15, 23, 42, 200),
            outline=(255, 255, 255, 48),
            width=1,
        )
        img.alpha_composite(pl)
        draw_tracked_text(ImageDraw.Draw(img), (cx, y_center), label, fnt, (255, 255, 255, 245), tracking_em=0.06, anchor="mm")
    else:
        fg = (255, 255, 255, 235) if theme.get("is_dark", True) else rgba(theme["text_primary"])
        d = ImageDraw.Draw(img)
        if theme.get("is_dark", True):
            draw_tracked_text(d, (cx + 1, y_center + 2), label, fnt, (0, 0, 0, 155), tracking_em=0.06, anchor="mm")
        draw_tracked_text(d, (cx, y_center), label, fnt, fg, tracking_em=0.06, anchor="mm")


def parse_bool_flag(cli_val, timeline_val, default_val: bool) -> bool:
    if cli_val is not None:
        return bool(cli_val)
    if timeline_val is not None:
        return bool(timeline_val)
    return bool(default_val)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--vo-plan", required=True)
    ap.add_argument("--brand", default=None, help="Optional brand.json (defaults to bundled resources/brand.json)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4), help="Parallel PNG render workers")
    ap.add_argument("--mode", choices=["documentary", "motion"], default=None, help="Override visual mode")
    ap.add_argument("--bpm", type=float, default=None, help="Override music BPM for useBeat pulse")
    ap.add_argument("--preview", action="store_true", help="Enable safe-zone guides for preview review")
    sg = ap.add_mutually_exclusive_group()
    sg.add_argument("--show-safe-zone-guides", dest="safe_guides", action="store_true", default=None)
    sg.add_argument("--no-safe-zone-guides", dest="safe_guides", action="store_false", default=None)
    fc = ap.add_mutually_exclusive_group()
    fc.add_argument("--show-footer-contact", dest="footer_contact", action="store_true", default=None)
    fc.add_argument("--no-footer-contact", dest="footer_contact", action="store_false", default=None)
    es = ap.add_mutually_exclusive_group()
    es.add_argument("--edge-scrim", dest="edge_scrim", action="store_true", default=None)
    es.add_argument("--no-edge-scrim", dest="edge_scrim", action="store_false", default=None)
    pb = ap.add_mutually_exclusive_group()
    pb.add_argument("--show-progress-bar", dest="progress_bar", action="store_true", default=None)
    pb.add_argument("--no-progress-bar", dest="progress_bar", action="store_false", default=None)
    cl = ap.add_mutually_exclusive_group()
    cl.add_argument("--show-corner-logo", dest="corner_logo", action="store_true", default=None)
    cl.add_argument("--no-corner-logo", dest="corner_logo", action="store_false", default=None)
    args = ap.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(args.out_dir, exist_ok=True)
    frames_dir = os.path.join(args.out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    brand_path = args.brand or os.path.abspath(os.path.join(script_dir, "..", "resources", "brand.json"))
    with open(args.timeline, encoding="utf-8") as f:
        tl = json.load(f)
    with open(args.vo_plan, encoding="utf-8") as f:
        vp = json.load(f)
    with open(brand_path, encoding="utf-8") as f:
        brand = json.load(f)

    sz = brand["video"]["safe_zone"]
    top_y = int(sz["top_px"])
    bottom_y = int(sz["bottom_y"])
    accents = brand["accents"]
    doc_cfg = brand.get("documentary_overlay", {})
    schema_defaults = brand["video"].get("schema_defaults", {})

    mode = args.mode or tl.get("mode", "documentary")
    use_edge_scrim = parse_bool_flag(args.edge_scrim, tl.get("edge_scrim"), doc_cfg.get("edge_scrim", False))
    bpm = float(args.bpm if args.bpm is not None else tl.get("bpm", 124.0))
    cli_guides = True if args.preview else args.safe_guides
    show_guides = parse_bool_flag(cli_guides, tl.get("showSafeZoneGuides"), schema_defaults.get("showSafeZoneGuides", False))
    show_footer = parse_bool_flag(args.footer_contact, tl.get("showFooterContact"), schema_defaults.get("showFooterContact", False))
    show_progress = parse_bool_flag(args.progress_bar, tl.get("showProgressBar"), schema_defaults.get("showProgressBar", False))
    show_corner_logo = parse_bool_flag(args.corner_logo, tl.get("showCornerLogo"), schema_defaults.get("showCornerLogo", False))
    footer_text = brand["social"].get("footer_contact", f"{brand['social']['instagram']} • WA {brand['social'].get('whatsapp', '08987143888')}")
    corner_logo_img = None
    if show_corner_logo:
        logo_p = os.path.abspath(os.path.join(script_dir, "..", "assets", "header_left_white.png"))
        if os.path.isfile(logo_p):
            lim = Image.open(logo_p).convert("RGBA")
            lh = 38
            lw = int(round(lim.width * (lh / lim.height)))
            lim = lim.resize((lw, lh), Image.Resampling.LANCZOS)
            la = np.asarray(lim).copy()
            la[:, :, 3] = np.round(la[:, :, 3] * 0.90).astype(np.uint8)
            corner_logo_img = Image.fromarray(la, mode="RGBA")

    fonts = FontManager(brand.get("fonts", {}), script_dir)
    bg_factory = BackgroundFactory(accents.get("noise_opacity", 0.04))

    total_dur = float(vp["total_dur"])
    sched_by_id = {b["id"]: b for b in vp["schedule"]}

    # Build kinetic subtitle phrases (3-4 words per phrase, active word tracked by st..et)
    words = vp.get("words", [])
    display_fix = {"praktek": "praktik", "Praktek": "Praktik"}
    for wd in words:
        for k, v in display_fix.items():
            if wd["w"].startswith(k):
                wd["w"] = v + wd["w"][len(k):]

    phrases = []
    cur = []
    for i, wd in enumerate(words):
        cur.append(wd)
        end_punct = wd["w"][-1] in ".?!,"
        same_blk = (i + 1 < len(words)) and (words[i + 1]["block_id"] == wd["block_id"])
        gap_next = (words[i + 1]["st"] - wd["et"]) if same_blk else 9.9
        cur_chars = sum(len(x["w"]) for x in cur) + max(0, len(cur) - 1)
        if len(cur) >= 4 or cur_chars >= 28 or (len(cur) >= 2 and (end_punct or gap_next > 0.30)) or not same_blk or i == len(words) - 1:
            phrases.append({"words": cur, "st": cur[0]["st"], "et": cur[-1]["et"], "block_id": wd["block_id"]})
            cur = []

    for i in range(len(phrases) - 1):
        if phrases[i]["block_id"] == phrases[i + 1]["block_id"]:
            gap = phrases[i + 1]["st"] - phrases[i]["et"]
            if gap < 0.42:
                phrases[i]["et"] = phrases[i + 1]["st"]
            else:
                phrases[i]["et"] = min(phrases[i]["et"] + 0.16, phrases[i + 1]["st"])
        else:
            phrases[i]["et"] = min(total_dur, phrases[i]["et"] + 0.12)

    # Map headers with alternating Dark <-> Light themes
    headers = []
    for idx, h in enumerate(tl.get("headers", [])):
        st = sched_by_id[h["start_block"]]["start"] if "start_block" in h else float(h["start"])
        en = sched_by_id[h["end_block"]]["end"] if "end_block" in h else float(h["end"])
        th_name = h.get("theme") or ("electric_cobalt" if idx % 2 == 0 else "cloud_mist")
        headers.append({
            "st": st,
            "en": en,
            "theme_name": th_name,
            "idx": idx,
            "headline": h.get("headline"),
            "line1": h.get("line1", ""),
            "line2": h.get("line2", ""),
            "pill": h.get("pill", ""),
            "stat": h.get("stat"),
            "sub": h.get("sub"),
        })

    cta_cfg = tl.get("cta", {})
    cta_start = sched_by_id[cta_cfg["start_block"]]["start"] if "start_block" in cta_cfg else max(0.0, total_dur - 5.0)
    cta_theme_name = cta_cfg.get("theme", "cloud_mist")

    # Collect visual transition events (blocks, headers, Easing.out(Easing.exp) entrances, kinetic words)
    events = {0.0, round(total_dur, 3), round(cta_start, 3)}
    for blk in vp["schedule"]:
        events.add(round(blk["start"], 3))
        events.add(round(blk["end"], 3))
        if blk.get("type") == "music_break":
            for step in (0.05, 0.10, 0.16):
                if blk["start"] + step < blk["end"]:
                    events.add(round(blk["start"] + step, 3))
    exit_anim_sec = float(doc_cfg.get("exit_anim_sec", 0.15))
    for h in headers:
        events.add(round(h["st"], 3))
        events.add(round(h["en"], 3))
        for step in (0.05, 0.10, 0.16):
            if h["st"] + step < h["en"]:
                events.add(round(h["st"] + step, 3))
        if exit_anim_sec > 0.04:
            for step in (exit_anim_sec * 0.66, exit_anim_sec * 0.33):
                if h["en"] - step > h["st"] + 0.25:
                    events.add(round(h["en"] - step, 3))
    # CTA entrance + lightweight beat pulse steps
    for step in (0.05, 0.10, 0.16, 0.22):
        if cta_start + step < total_dur:
            events.add(round(cta_start + step, 3))
    if bpm > 0:
        b_period = 60.0 / bpm
        t_b = cta_start
        while t_b < total_dur:
            events.add(round(t_b, 3))
            if t_b + 0.14 < total_dur:
                events.add(round(t_b + 0.14, 3))
            t_b += b_period

    # Kinetic word-level events (useVoice)
    for ph in phrases:
        events.add(round(max(0.0, min(total_dur, ph["st"])), 3))
        events.add(round(max(0.0, min(total_dur, ph["et"])), 3))
        for wd in ph["words"]:
            events.add(round(max(0.0, min(total_dur, wd["st"])), 3))
            events.add(round(max(0.0, min(total_dur, wd["et"])), 3))

    ts_sorted = sorted(events)
    clean_ts = [ts_sorted[0]]
    for t in ts_sorted[1:]:
        if t - clean_ts[-1] >= 0.035:
            clean_ts.append(t)
    if clean_ts[-1] < total_dur:
        clean_ts[-1] = round(total_dur, 3)

    def get_block(t_mid):
        for blk in vp["schedule"]:
            if blk["start"] <= t_mid < blk["end"]:
                return blk
        return None

    def get_header(t_mid):
        for h in headers:
            if h["st"] <= t_mid < h["en"]:
                return h
        return None

    def get_active_phrase_and_word(t_mid):
        for ph in phrases:
            if ph["st"] <= t_mid < ph["et"]:
                active_idx = -1
                for wi, wd in enumerate(ph["words"]):
                    if wd["st"] <= t_mid < wd["et"]:
                        active_idx = wi
                        break
                    elif t_mid >= wd["et"]:
                        active_idx = wi
                return ph["words"], active_idx
        return None, -1

    # Parallel multi-worker overlay rendering (thread-local FontManager for safe Pillow FreeType usage)
    tl_store = threading.local()
    doc_scrim_cache = {}
    if use_edge_scrim and mode == "documentary":
        for th_k in ("electric_cobalt", "cloud_mist", "petrol_klasik", "krem_klasik"):
            doc_scrim_cache[th_k] = build_doc_edge_scrim(resolve_theme(brand, th_k, 0), top_y, bottom_y)

    def render_one(i):
        if not hasattr(tl_store, "fonts"):
            tl_store.fonts = FontManager(brand.get("fonts", {}), script_dir)
        f_mgr = tl_store.fonts

        t0, t1 = clean_ts[i], clean_ts[i + 1]
        dur = t1 - t0
        t_mid = 0.5 * (t0 + t1)

        blk = get_block(t_mid)
        hdr = get_header(t_mid)
        is_cta = t_mid >= cta_start

        if is_cta:
            th_name = cta_theme_name
            th_idx = 1
        elif hdr:
            th_name = hdr["theme_name"]
            th_idx = hdr["idx"]
        elif blk and blk.get("theme"):
            th_name = blk["theme"]
            th_idx = 0
        else:
            th_idx = 0 if (blk and blk["id"] in ("hook", "brk_intro", "climax_intro", "brk_climax")) else 1
            th_name = "electric_cobalt" if th_idx % 2 == 0 else "cloud_mist"

        theme = resolve_theme(brand, th_name, th_idx)
        # Only pulse CTA button on beat; keep headers & music_break pills crisp and jitter-free
        pulse = beat_phase(t_mid, bpm) if is_cta else 0.0

        if mode == "motion":
            img = bg_factory.get_motion_bg(th_name, theme)
            draw_theme_shape(img, theme, mode, pulse_scale=1.0 + 0.04 * pulse)
        else:
            img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            if use_edge_scrim and th_name in doc_scrim_cache and (is_cta or hdr or (blk and blk["type"] == "vo")):
                img.alpha_composite(doc_scrim_cache[th_name])

        if is_cta:
            enter_u = min(1.0, max(0.0, (t_mid - cta_start) / 0.24))
            draw_cta_card(img, cta_cfg, brand, theme, accents, f_mgr, sz, mode, enter_u=enter_u, pulse=pulse, doc_cfg=doc_cfg)
        elif blk and blk["type"] == "music_break":
            lbl = blk.get("label") or f"{brand['institution_short']}  •  {brand['social']['instagram']}"
            p_bg = rgba(accents["yellow"]) if theme.get("is_dark", True) else rgba(accents["coral_orange"])
            p_fg = rgba(accents["yellow_text"]) if theme.get("is_dark", True) else rgba(accents["coral_text"])
            enter_u = min(1.0, max(0.0, (t_mid - blk["start"]) / 0.18))
            e_val = ease_out_exp(enter_u)
            y_slide = int(round((1.0 - e_val) * -18))
            pill_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            draw_eyebrow_pill(
                pill_layer,
                lbl,
                int(sz["padding_left"]),
                max(top_y, top_y + y_slide),
                f_mgr,
                p_bg,
                p_fg,
                font_size=int(round(26 * float(doc_cfg.get("header_scale", 0.85)))),
                max_right=int(sz["right_ui_limit_x"]),
                pulse_scale=1.0,
            )
            if e_val < 0.99:
                pa = np.asarray(pill_layer).copy()
                pa[:, :, 3] = np.round(pa[:, :, 3] * e_val).astype(np.uint8)
                pill_layer = Image.fromarray(pa, mode="RGBA")
            img.alpha_composite(pill_layer)
        elif hdr:
            enter_u = min(1.0, max(0.0, (t_mid - hdr["st"]) / 0.20))
            exit_u = min(1.0, max(0.0, (hdr["en"] - t_mid) / max(0.01, exit_anim_sec))) if exit_anim_sec > 0.04 else 1.0
            draw_header_block(img, hdr, theme, accents, f_mgr, sz, mode, enter_u=enter_u, exit_u=exit_u, pulse=pulse, doc_cfg=doc_cfg)

        ph_w, act_i = get_active_phrase_and_word(t_mid)
        if ph_w and not is_cta:
            draw_kinetic_subtitle(img, ph_w, act_i, theme, f_mgr, sz, mode, doc_cfg=doc_cfg)

        if show_corner_logo and corner_logo_img is not None and not is_cta:
            img.alpha_composite(corner_logo_img, (int(sz["right_ui_limit_x"]) - corner_logo_img.width, top_y))

        if show_progress:
            px0, px1 = int(sz["padding_left"]), int(sz["right_ui_limit_x"])
            py_b = bottom_y - 6
            prog = max(0.0, min(1.0, t_mid / max(0.1, total_dur)))
            pd = ImageDraw.Draw(img)
            pd.rounded_rectangle([px0, py_b, px1, py_b + 5], radius=3, fill=(15, 23, 42, 140))
            if prog > 0.01:
                pd.rounded_rectangle([px0, py_b, int(px0 + (px1 - px0) * prog), py_b + 5], radius=3, fill=rgba(accents["yellow"]))

        if show_footer:
            draw_footer_contact(img, footer_text, theme, f_mgr, sz, mode=mode)

        if mode == "documentary":
            arr = np.array(img)
            arr[:top_y, :, :] = 0
            arr[bottom_y:, :, :] = 0
            img = Image.fromarray(arr, mode="RGBA")

        if show_guides:
            draw_safe_zone_guides(img, sz, f_mgr)

        p = os.path.join(frames_dir, f"ov_{i:04d}.png")
        img.save(p, compress_level=1)
        return i, p.replace("\\", "/"), dur

    workers = max(1, int(args.workers))
    n_states = len(clean_ts) - 1
    print(f"Rendering {n_states} overlay states using {workers} parallel worker(s)...", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        results = sorted(ex.map(render_one, range(n_states)), key=lambda r: r[0])

    ffconcat = ["ffconcat version 1.0"]
    for _, p_ff, dur in results:
        ffconcat.append(f"file '{p_ff}'")
        ffconcat.append(f"duration {dur:.4f}")
    ffconcat.append(f"file '{results[-1][1]}'")
    cnt = len(results)
    concat_path = os.path.join(args.out_dir, "ov_stream.ffconcat")
    with open(concat_path, "w", encoding="utf-8") as f:
        f.write("\n".join(ffconcat) + "\n")

    print(
        f"SUCCESS! Generated {cnt} overlay states ({len(phrases)} kinetic phrases, mode={mode}, "
        f"edge_scrim={use_edge_scrim}, guides={show_guides}, footer={show_footer}, workers={workers}) -> {concat_path}"
    )


if __name__ == "__main__":
    main()
