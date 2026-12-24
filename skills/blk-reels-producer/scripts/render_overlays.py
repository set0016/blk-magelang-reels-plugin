#!/usr/bin/env python3
"""Render Hijau-Putih Humas Pemda DIY overlays: Quote-Box (“), context pills, karaoke subtitles, and @blkmagelang CTA card."""
import argparse
import json
import os
import re
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920

DEFAULT_KEYWORDS = {
    "SOBAT", "KOMPETEN", "PELATIHAN", "LAS", "SATU", "BULAN", "16", "NOVEMBER", "17", "DESEMBER", "2026",
    "BLK", "KABUPATEN", "MAGELANG", "DITEMPA", "NOL", "SIAP", "KERJA", "DISIPLIN", "APD", "PELINDUNG",
    "DIRI", "PLAT", "BAJA", "PRESISI", "FABRIKASI", "POTONG", "MEMOTONG", "BESI", "GERINDA", "MENGGERINDA",
    "OTOMATIS", "INDUSTRI", "MOMEN", "DITUNGGU", "HELM", "PERCIKAN", "API", "MENYALA", "PENGELASAN",
    "BENGKEL", "INSTRUKTUR", "TEORI", "KOLABORASI", "KETELITIAN", "EVALUASI", "NYATA", "BERSAING",
    "KEREN", "SHARE", "TAG", "SKILL", "BERSERTIFIKASI", "GRATIS", "DAFTAR", "BLKMAGELANG"
}


def rgba(v):
    return tuple(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--vo-plan", required=True)
    ap.add_argument("--brand", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    frames_dir = os.path.join(args.out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    with open(args.timeline) as f:
        tl = json.load(f)
    with open(args.vo_plan) as f:
        vp = json.load(f)
    with open(args.brand) as f:
        brand = json.load(f)

    pal = brand["palette"]
    GREEN_MAIN = rgba(pal["green_main"])
    GREEN_DEEP = rgba(pal["green_deep"])
    GREEN_PILL = rgba(pal["green_pill"])
    GREEN_BRIGHT = rgba(pal["green_bright"])
    WHITE = rgba(pal["white"])
    WHITE_BOX = rgba(pal["white_box"])
    CHARCOAL = rgba(pal["charcoal"])
    SOFT_MINT = rgba(pal["soft_mint"])

    fonts = brand["fonts"]
    fnt = lambda k, sz: ImageFont.truetype(fonts[k], sz)

    total_dur = float(vp["total_dur"])
    sched_by_id = {b["id"]: b for b in vp["schedule"]}
    keywords = set(DEFAULT_KEYWORDS) | {k.upper() for k in tl.get("highlight_keywords", [])}

    # --- Group words per VO block into crisp 3-4 word karaoke phrases ---
    words = vp["words"]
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
        if len(cur) >= 4 or (len(cur) >= 2 and (end_punct or gap_next > 0.30)) or not same_blk or i == len(words) - 1:
            phrases.append({"words": cur, "st": cur[0]["st"], "et": cur[-1]["et"], "block_id": wd["block_id"]})
            cur = []

    # Smooth intra-block gaps without spilling into NO-VO music_break windows!
    for i in range(len(phrases) - 1):
        if phrases[i]["block_id"] == phrases[i + 1]["block_id"]:
            gap = phrases[i + 1]["st"] - phrases[i]["et"]
            if gap < 0.42:
                phrases[i]["et"] = phrases[i + 1]["st"]
            else:
                phrases[i]["et"] = min(phrases[i]["et"] + 0.16, phrases[i + 1]["st"])
        else:
            phrases[i]["et"] = min(total_dur, phrases[i]["et"] + 0.12)

    # Map headers from timeline.json using schedule block IDs
    headers = []
    for h in tl.get("headers", []):
        st = sched_by_id[h["start_block"]]["start"] if "start_block" in h else float(h["start"])
        en = sched_by_id[h["end_block"]]["end"] if "end_block" in h else float(h["end"])
        headers.append({
            "st": st, "en": en,
            "line1": h["line1"], "line2": h["line2"],
            "pill": h["pill"],
            "compact_on_break": h.get("compact_on_break", True),
        })

    cta_cfg = tl.get("cta", {})
    cta_start = sched_by_id[cta_cfg["start_block"]]["start"] if "start_block" in cta_cfg else total_dur - 6.0

    # --- Drawing functions ---
    def draw_context_pill(img, pill_label, x0=56, y0=215):
        d = ImageDraw.Draw(img)
        fp = fnt("extrabold", 25)
        bb = d.textbbox((0, 0), pill_label, font=fp)
        pw = bb[2] - bb[0]
        pill_box = [x0, y0, x0 + 44 + pw + 26, y0 + 48]
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.rounded_rectangle(pill_box, radius=24, fill=GREEN_DEEP, outline=(255, 255, 255, 135), width=2)
        ld.ellipse([x0 + 16, y0 + 16, x0 + 32, y0 + 32], fill=GREEN_BRIGHT)
        img.alpha_composite(layer)
        d = ImageDraw.Draw(img)
        d.text((x0 + 44, y0 + 24), pill_label, font=fp, fill=WHITE, anchor="lm")

    def draw_quote_box(img, line1, line2, pill_label):
        draw_context_pill(img, pill_label, 56, 215)
        d = ImageDraw.Draw(img)
        x0, qy = 56, 281
        fh = fnt("extrabold", 34)
        b1 = d.textbbox((0, 0), line1, font=fh)
        w1 = min(865, (b1[2] - b1[0]) + 42)
        b2 = d.textbbox((0, 0), line2, font=fh)
        w2 = min(865, (b2[2] - b2[0]) + 42)

        q_size = 58
        bar1_x = x0 + 54
        bar1_box = [bar1_x, qy + 8, bar1_x + w1, qy + 68]
        bar2_box = [bar1_x, qy + 72, bar1_x + w2, qy + 132]
        q_box = [x0, qy, x0 + q_size, qy + q_size]

        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shd = ImageDraw.Draw(sh)
        for bx in (bar1_box, bar2_box, q_box):
            shd.rounded_rectangle([bx[0] + 3, bx[1] + 6, bx[2] + 3, bx[3] + 6], radius=12, fill=(0, 0, 0, 125))
        sh = sh.filter(ImageFilter.GaussianBlur(7))
        img.alpha_composite(sh)

        bl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bl)
        bd.rounded_rectangle(bar1_box, radius=12, fill=WHITE_BOX)
        bd.rounded_rectangle(bar2_box, radius=12, fill=WHITE_BOX)
        bd.rounded_rectangle([bar2_box[0], bar2_box[1] + 10, bar2_box[0] + 7, bar2_box[3] - 10], radius=3, fill=GREEN_MAIN)
        bd.rounded_rectangle(q_box, radius=14, fill=GREEN_MAIN, outline=WHITE, width=3)
        img.alpha_composite(bl)

        d = ImageDraw.Draw(img)
        d.text((x0 + q_size // 2, qy + q_size // 2 + 12), "“", font=fnt("black", 54), fill=WHITE, anchor="mm")
        d.text((bar1_x + 22, (bar1_box[1] + bar1_box[3]) // 2), line1, font=fh, fill=CHARCOAL, anchor="lm")
        d.text((bar1_x + 22, (bar2_box[1] + bar2_box[3]) // 2), line2, font=fh, fill=GREEN_DEEP, anchor="lm")

    def draw_karaoke_subtitle(img, phrase_words):
        fsub = fnt("black", 50)
        d = ImageDraw.Draw(img)
        tokens = []
        has_hl = False
        for wd in phrase_words:
            txt = wd["w"].upper()
            clean = re.sub(r"[^A-Z0-9]", "", txt)
            hl = clean in keywords
            if hl:
                has_hl = True
            tokens.append((txt, hl))
        if not has_hl and tokens:
            tokens[-1] = (tokens[-1][0], True)

        hl_cnt = 0
        final_tokens = []
        for txt, hl in tokens:
            if hl and hl_cnt < 2:
                final_tokens.append((txt, True))
                hl_cnt += 1
            else:
                final_tokens.append((txt, False))

        max_w, space_w = 840, 18
        lines, cur_ln, cur_w = [], [], 0
        for txt, hl in final_tokens:
            bb = d.textbbox((0, 0), txt, font=fsub)
            tw = (bb[2] - bb[0]) + (28 if hl else 0)
            if cur_ln and cur_w + space_w + tw > max_w:
                lines.append(cur_ln)
                cur_ln, cur_w = [(txt, hl, tw)], tw
            else:
                cur_w = (cur_w + space_w + tw) if cur_ln else tw
                cur_ln.append((txt, hl, tw))
        if cur_ln:
            lines.append(cur_ln)

        line_h = 74
        base_y = brand["video"]["safe_zone"]["y_subtitle_center"] - (len(lines) * line_h) // 2
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shd = ImageDraw.Draw(sh)
        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        cmds = []

        for li, ln in enumerate(lines):
            row_w = sum(x[2] for x in ln) + space_w * (len(ln) - 1)
            x = (W - row_w) // 2
            cy = base_y + li * line_h + line_h // 2
            for txt, hl, tw in ln:
                if hl:
                    pbox = [x, cy - 33, x + tw, cy + 33]
                    shd.rounded_rectangle([pbox[0] + 2, pbox[1] + 5, pbox[2] + 2, pbox[3] + 5], radius=16, fill=(0, 0, 0, 165))
                    pd.rounded_rectangle(pbox, radius=16, fill=GREEN_PILL, outline=(255, 255, 255, 195), width=2)
                    cmds.append((x + tw // 2, cy, txt, True))
                else:
                    shd.text((x + tw // 2 + 2, cy + 5), txt, font=fsub, fill=(0, 0, 0, 215), anchor="mm")
                    cmds.append((x + tw // 2, cy, txt, False))
                x += tw + space_w

        sh = sh.filter(ImageFilter.GaussianBlur(6))
        img.alpha_composite(sh)
        img.alpha_composite(pl)
        d = ImageDraw.Draw(img)
        for cx, cy, txt, hl in cmds:
            if hl:
                d.text((cx, cy), txt, font=fsub, fill=WHITE, anchor="mm")
            else:
                d.text((cx, cy), txt, font=fsub, fill=WHITE, stroke_width=4, stroke_fill=(10, 18, 12, 230), anchor="mm")

    def draw_cta_card(img):
        scrim = Image.new("RGBA", (W, H), (6, 22, 12, 148))
        img.alpha_composite(scrim)
        cx = W // 2
        cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cl)
        cd.rounded_rectangle([78, 455, W - 78, 1210], radius=36, fill=(255, 255, 255, 246), outline=GREEN_MAIN, width=6)
        cd.rounded_rectangle([78, 455, W - 78, 568], radius=36, fill=GREEN_MAIN)
        cd.rectangle([78, 520, W - 78, 568], fill=GREEN_MAIN)
        img.alpha_composite(cl)

        d = ImageDraw.Draw(img)
        d.text((cx, 512), cta_cfg.get("kicker", "DOKUMENTASI PELATIHAN VOKASI"), font=fnt("extrabold", 29), fill=WHITE, anchor="mm")
        d.text((cx, 648), cta_cfg.get("title", "PELATIHAN LAS"), font=fnt("black", 76), fill=CHARCOAL, anchor="mm")
        d.text((cx, 728), brand["institution"].upper(), font=fnt("extrabold", 41), fill=GREEN_DEEP, anchor="mm")

        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        pd.rounded_rectangle([140, 785, W - 140, 858], radius=36, fill=SOFT_MINT, outline=GREEN_MAIN, width=3)
        pd.rounded_rectangle([126, 905, W - 126, 1002], radius=48, fill=GREEN_MAIN)
        # @blkmagelang official social badge pill!
        pd.rounded_rectangle([205, 1045, W - 205, 1110], radius=32, fill=(243, 244, 246, 255), outline=(209, 213, 219, 255), width=2)
        img.alpha_composite(pl)

        d = ImageDraw.Draw(img)
        d.text((cx, 821), cta_cfg.get("period", "16 NOVEMBER – 17 DESEMBER 2026"), font=fnt("extrabold", 32), fill=GREEN_DEEP, anchor="mm")
        d.text((cx, 954), cta_cfg.get("button", "SHARE & TAG TEMAN SEPERJUANGANMU!"), font=fnt("black", 31), fill=WHITE, anchor="mm")
        ig = brand["social"]["instagram"]
        d.text((cx, 1077), f"IG & TikTok:  {ig}", font=fnt("extrabold", 31), fill=GREEN_DEEP, anchor="mm")
        d.text((cx, 1162), f"{brand['greeting']}  •  Skill Nyata & Siap Kerja", font=fnt("bold", 28), fill=(55, 65, 81, 255), anchor="mm")

    # Collect all visual transition events
    events = {0.0, round(total_dur, 3), round(cta_start, 3)}
    for blk in vp["schedule"]:
        events.add(round(blk["start"], 3))
        events.add(round(blk["end"], 3))
    for h in headers:
        events.add(round(h["st"], 3))
        events.add(round(h["en"], 3))
    for ph in phrases:
        events.add(round(max(0.0, min(total_dur, ph["st"])), 3))
        events.add(round(max(0.0, min(total_dur, ph["et"])), 3))

    ts_sorted = sorted(events)
    clean_ts = [ts_sorted[0]]
    for t in ts_sorted[1:]:
        if t - clean_ts[-1] >= 0.04:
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

    def get_phrase(t_mid):
        for ph in phrases:
            if ph["st"] <= t_mid < ph["et"]:
                return ph["words"]
        return None

    ffconcat = ["ffconcat version 1.0"]
    cnt = 0
    for i in range(len(clean_ts) - 1):
        t0, t1 = clean_ts[i], clean_ts[i + 1]
        dur = t1 - t0
        t_mid = 0.5 * (t0 + t1)

        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        blk = get_block(t_mid)

        if t_mid >= cta_start:
            draw_cta_card(img)
        elif blk and blk["type"] == "music_break":
            # CLEAN SCREEN during NO-VO music swell! Only sleek top-left emerald context pill!
            lbl = blk.get("label") or f"{brand['institution_short'].upper()}  •  {brand['social']['instagram']}"
            draw_context_pill(img, lbl, 56, 215)
        else:
            hdr = get_header(t_mid)
            if hdr:
                draw_quote_box(img, hdr["line1"], hdr["line2"], hdr["pill"])

        ph_w = get_phrase(t_mid)
        if ph_w:
            draw_karaoke_subtitle(img, ph_w)

        p = os.path.join(frames_dir, f"ov_{i:03d}.png")
        img.save(p, compress_level=1)
        ffconcat.append(f"file '{p}'")
        ffconcat.append(f"duration {dur:.4f}")
        cnt += 1

    ffconcat.append(f"file '{os.path.join(frames_dir, f'ov_{cnt - 1:03d}.png')}'")
    concat_path = os.path.join(args.out_dir, "ov_stream.ffconcat")
    with open(concat_path, "w") as f:
        f.write("\n".join(ffconcat) + "\n")

    print(f"SUCCESS! Generated {cnt} overlay states ({len(phrases)} karaoke phrases) -> {concat_path}")


if __name__ == "__main__":
    main()
