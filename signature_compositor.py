#!/usr/bin/env python3
"""
Silent Archive Autonomous Signature Series Compositor
=====================================================
Synthesizes 100% authentic, broadcast-grade YouTube thumbnails from raw footage
according to CHANNEL_PIPELINE_STANDARDS.md.

Enforces:
1. Single complete image aesthetic: authentic 3D logo, organic typography, zero pasted PIL stickers.
2. Game-specific series blueprints (Crimson Desert, AFK Journey, Marvel Rivals, Witcher 3, etc.).
3. HUD-concealing cinematic feathered vignettes.
4. Hard duration badge exclusion zone in bottom-right (x > 1580, y > 920).
"""

import os
import sys
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
ASSETS_DIR = os.path.join(BASE_DIR, "assets", "logos")

BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
CINZEL_FONT = os.path.join(BASE_DIR, "Cinzel.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
if not os.path.exists(CINZEL_FONT):
    CINZEL_FONT = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

# Logo Registry
LOGO_PATHS = {
    "Crimson Desert": [
        os.path.join(ASSETS_DIR, "official_cd_logo.png"),
        os.path.join(ASSETS_DIR, "cd_logo_clean.png"),
        os.path.join(THUMB_DIR, "cd_logo_clean.png")
    ],
    "AFK Journey": [
        os.path.join(THUMB_DIR, "afk_journey_logo_clean.png"),
        os.path.join(ASSETS_DIR, "afk_logo_official.png")
    ],
    "Marvel Rivals": [
        os.path.join(THUMB_DIR, "marvel_rivals_logo_transparent.png"),
        os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    ],
    "The Witcher 3": [
        os.path.join(THUMB_DIR, "witcher3_logo.svg.png"),
        os.path.join(ASSETS_DIR, "witcher3_logo.png")
    ],
    "It Takes Two": [
        os.path.join(ASSETS_DIR, "it_takes_two_3d_logo.png")
    ],
    "Two-Point Museum": [
        os.path.join(ASSETS_DIR, "two_point_museum_logo.png")
    ],
    "Two-Point Hospital": [
        os.path.join(ASSETS_DIR, "two_point_museum_logo.png")
    ],
    "Ball X Pit": [
        os.path.join(ASSETS_DIR, "ball_x_pit_logo.png")
    ]
}

def get_official_logo(game_title, target_width=450):
    """Finds and resizes the transparent alpha logo for a game series."""
    for key, paths in LOGO_PATHS.items():
        if key.lower() in game_title.lower() or game_title.lower() in key.lower():
            for p in paths:
                if os.path.exists(p):
                    try:
                        raw = Image.open(p).convert("RGBA")
                        # Autocrop transparent borders
                        bbox = raw.getbbox()
                        if bbox:
                            raw = raw.crop(bbox)
                        w, h = raw.size
                        target_h = max(1, int(h * (target_width / w)))
                        return raw.resize((target_width, target_h), Image.Resampling.LANCZOS)
                    except Exception:
                        pass
    return None

def make_glowing_bebas_title(text, size=115, color_theme="cyan"):
    """Renders multi-layered glowing typography with outer and inner gaussian glows."""
    font = ImageFont.truetype(BEBAS_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pad = 60
    w = tw + pad * 2
    h = th + pad * 2

    if color_theme == "gold":
        glow_ambient = (255, 160, 20, 220)
        glow_core = (255, 215, 70, 240)
        core_stroke = (50, 25, 5, 255)
    elif color_theme == "purple":
        glow_ambient = (190, 80, 255, 210)
        glow_core = (225, 160, 255, 240)
        core_stroke = (35, 10, 50, 255)
    elif color_theme == "flame":
        glow_ambient = (255, 80, 20, 230)
        glow_core = (255, 190, 50, 245)
        core_stroke = (65, 15, 5, 255)
    else:  # cyan
        glow_ambient = (0, 210, 255, 210)
        glow_core = (170, 245, 255, 245)
        core_stroke = (10, 45, 55, 255)

    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=glow_ambient, font=font, stroke_width=20, stroke_fill=glow_ambient)
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=14))

    glow_int = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_int)
    gd_int.text((pad, pad), text, fill=glow_core, font=font, stroke_width=8, stroke_fill=glow_core)
    blur_int = glow_int.filter(ImageFilter.GaussianBlur(radius=4))

    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 5, pad + 5), text, fill=(0, 0, 0, 240), font=font, stroke_width=6, stroke_fill=(0, 0, 0, 240))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3))

    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=core_stroke)

    comp = Image.alpha_composite(blur_shadow, blur_wide)
    comp = Image.alpha_composite(comp, blur_int)
    comp = Image.alpha_composite(comp, core)
    return comp, tw, th, pad

def make_chiseled_gold_badge(text, size=60, font_path=CINZEL_FONT):
    """Renders weathered medieval chiseled gold serif with drop shadow."""
    font = ImageFont.truetype(font_path, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=4, stroke_fill=(0, 0, 0, 240))
    draw.text((pad, pad), text, font=font, fill=(245, 215, 115, 255), stroke_width=3, stroke_fill=(65, 45, 12, 255))
    draw.text((pad, pad - 1), text, font=font, fill=(255, 245, 190, 255), stroke_width=1, stroke_fill=(120, 85, 25, 255))
    return canvas, tw, th, pad

def apply_cinematic_vignette(base_image):
    """Applies soft top and bottom HUD-concealing gradient masks."""
    w, h = base_image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Top header gradient (darkens top 260px for logo/title legibility)
    for y in range(260):
        if y < 140:
            alpha = int(220)
        else:
            alpha = int(220 * (1.0 - (y - 140) / 120.0)**1.2)
        odraw.line([(0, y), (w, y)], fill=(8, 12, 18, alpha))

    # Bottom HUD gradient (darkens bottom 180px)
    for y in range(h - 180, h):
        progress = (y - (h - 180)) / 180.0
        alpha = int(225 * (progress**1.2))
        odraw.line([(0, y), (w, y)], fill=(8, 12, 18, alpha))

    # Left typography vignette
    for x in range(650):
        alpha = int(190 * (1.0 - x / 650.0)**1.5)
        odraw.line([(x, 0), (x, h)], fill=(5, 8, 14, alpha))

    overlay = overlay.filter(ImageFilter.GaussianBlur(12))
    return Image.alpha_composite(base_image.convert("RGBA"), overlay)

def compose_signature_thumbnail(raw_keyframe_path, metadata, variant="A"):
    """
    Master entrypoint to synthesize a broadcast-grade 1920x1080 thumbnail.
    Seamlessly routes through next-gen thumbnail_studio engine.
    """
    try:
        from thumbnail_studio import compose_studio_thumbnail
        return compose_studio_thumbnail(raw_keyframe_path, metadata, variant=variant)
    except Exception as e:
        print(f"⚠️ [signature_compositor] Fallback to legacy compositor due to: {e}")

    game_title = metadata.get("game_title", "Game")
    part_num = metadata.get("part_num", 1)
    is_movie = metadata.get("is_compilation", False)
    subtitle = metadata.get("dynamic_subtitle", "ADVENTURE")
    creation_date = metadata.get("creation_date") or metadata.get("day_str", "")

    # 1. Load & enhance base keyframe
    if raw_keyframe_path and os.path.exists(raw_keyframe_path):
        bg = Image.open(raw_keyframe_path).convert("RGB")
    else:
        # Fallback dark textured canvas
        bg = Image.new("RGB", (1920, 1080), (12, 16, 24))

    # Color grading
    if variant == "B":
        # Action/Boss combat grading (higher saturation and sharp punch)
        bg = ImageEnhance.Color(bg).enhance(1.22)
        bg = ImageEnhance.Contrast(bg).enhance(1.20)
        bg = ImageEnhance.Sharpness(bg).enhance(1.35)
    else:
        # Story/Landmark grading (atmospheric balance)
        bg = ImageEnhance.Color(bg).enhance(1.15)
        bg = ImageEnhance.Contrast(bg).enhance(1.16)
        bg = ImageEnhance.Sharpness(bg).enhance(1.25)

    bg = bg.resize((1920, 1080), Image.Resampling.LANCZOS)
    canvas = apply_cinematic_vignette(bg)

    # 2. Add Official Logo top-left with enhanced drop-shadow
    logo = get_official_logo(game_title, target_width=440)
    logo_w, logo_h = (440, 140)
    if logo:
        logo_shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        logo_shadow.paste(Image.new("RGBA", logo.size, (0, 0, 0, 220)), (58, 43), logo)
        logo_shadow = logo_shadow.filter(ImageFilter.GaussianBlur(5))
        canvas = Image.alpha_composite(canvas, logo_shadow)
        canvas.paste(logo, (55, 40), logo)
        logo_w, logo_h = logo.size
    else:
        # Fallback text logo
        f_logo = ImageFont.truetype(CINZEL_FONT, 64)
        ldraw = ImageDraw.Draw(canvas)
        ldraw.text((58, 42), game_title.upper(), font=f_logo, fill=(0, 0, 0, 240), stroke_width=4, stroke_fill=(0, 0, 0, 240))
        ldraw.text((55, 40), game_title.upper(), font=f_logo, fill=(245, 245, 245, 255), stroke_width=2, stroke_fill=(30, 30, 40, 255))
        logo_h = 75

    # 3. Add Part Number Badge beneath logo
    part_y = 40 + logo_h + 15
    part_label = "THE COMPLETE MOVIE" if is_movie else f"PART {part_num}"

    if is_movie:
        movie_badge, tw, th, pad = make_chiseled_gold_badge("THE COMPLETE MOVIE", size=48, font_path=CINZEL_FONT)
        canvas.paste(movie_badge, (55 - pad, part_y), movie_badge)
    elif "AFK Journey" in game_title or "AFK" in game_title:
        # AFK Part + Date Badge
        draw = ImageDraw.Draw(canvas)
        f_part = ImageFont.truetype(BEBAS_FONT, 85)
        draw.text((58, part_y + 4), f"PART {part_num}", font=f_part, fill=(0, 0, 0, 240), stroke_width=5, stroke_fill=(0, 0, 0, 240))
        draw.text((55, part_y), f"PART {part_num}", font=f_part, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(20, 20, 25, 255))

        # Yellow outlined creation date badge
        date_badge_str = f"{creation_date} • 120FPS" if creation_date else "120FPS NO COMMENTARY"
        f_badge = ImageFont.truetype(BEBAS_FONT, 38)
        bx, by = 55, part_y + 90
        bbox_b = f_badge.getbbox(date_badge_str)
        bw, bh = bbox_b[2] - bbox_b[0] + 30, bbox_b[3] - bbox_b[1] + 16
        b_img = Image.new("RGBA", (bw, bh), (12, 16, 24, 220))
        canvas.paste(b_img, (bx, by), b_img)
        bdraw = ImageDraw.Draw(canvas)
        bdraw.rectangle([(bx, by), (bx + bw, by + bh)], outline=(255, 215, 40, 230), width=2)
        bdraw.text((bx + 15, by + 6), date_badge_str, font=f_badge, fill=(255, 255, 255, 255))

    elif "Marvel Rivals" in game_title:
        # Comic yellow PART X
        draw = ImageDraw.Draw(canvas)
        f_huge = ImageFont.truetype(BEBAS_FONT, 110)
        draw.text((58, part_y + 6), f"PART {part_num}", font=f_huge, fill=(0, 0, 0, 240), stroke_width=7, stroke_fill=(0, 0, 0, 240))
        draw.text((54, part_y + 3), f"PART {part_num}", font=f_huge, fill=(20, 20, 30, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        draw.text((50, part_y), f"PART {part_num}", font=f_huge, fill=(255, 220, 20, 255), stroke_width=2, stroke_fill=(180, 120, 0, 255))

        # Bottom-left hero / resolution badge (keeping bottom-right completely clear)
        bx, by, bw, bh = 55, 980, 480, 55
        badge_bg = Image.new("RGBA", (bw, bh), (8, 12, 20, 225))
        canvas.paste(badge_bg, (bx, by), badge_bg)
        bdraw = ImageDraw.Draw(canvas)
        bdraw.rectangle([(bx, by), (bx + bw, by + bh)], outline=(0, 220, 255, 230), width=2)
        f_badge = ImageFont.truetype(BEBAS_FONT, 34)
        bdraw.text((bx + 20, by + 10), "COMPETITIVE ARCHIVE • 4K 60FPS", font=f_badge, fill=(255, 255, 255))

    elif "Ball X Pit" in game_title:
        # Ball X Pit glowing neon yellow PART X matching Part 1
        draw = ImageDraw.Draw(canvas)
        f_part = ImageFont.truetype(BEBAS_FONT, 88)
        # Outer amber/orange glow
        for ox, oy in [(-3, -3), (3, -3), (-3, 3), (3, 3), (0, -4), (0, 4), (-4, 0), (4, 0)]:
            draw.text((55 + ox, part_y + oy), f"PART {part_num}", font=f_part, fill=(255, 140, 20, 180), stroke_width=4, stroke_fill=(255, 120, 0, 150))
        # Black drop shadow
        draw.text((58, part_y + 4), f"PART {part_num}", font=f_part, fill=(0, 0, 0, 255), stroke_width=6, stroke_fill=(0, 0, 0, 255))
        # Vibrant core yellow
        draw.text((55, part_y), f"PART {part_num}", font=f_part, fill=(255, 235, 70, 255), stroke_width=2, stroke_fill=(180, 100, 10, 255))

        # Bottom-right 4K 60FPS metallic badge (keeping duration safe zone clear)
        bx, by, bw, bh = 1580, 40, 280, 52
        badge_bg = Image.new("RGBA", (bw, bh), (10, 14, 22, 230))
        canvas.paste(badge_bg, (bx, by), badge_bg)
        bdraw = ImageDraw.Draw(canvas)
        bdraw.rectangle([(bx, by), (bx + bw, by + bh)], outline=(0, 210, 255, 230), width=2)
        f_badge = ImageFont.truetype(BEBAS_FONT, 34)
        bdraw.text((bx + 24, by + 9), "4K 60FPS • ARCHIVE", font=f_badge, fill=(255, 255, 255))

    elif "Crimson Desert" in game_title:
        part_badge, tw, th, pad = make_chiseled_gold_badge(f"PART {part_num}", size=62, font_path=BEBAS_FONT)
        canvas.paste(part_badge, (55 - pad, part_y), part_badge)
    else:
        part_badge, tw, th, pad = make_chiseled_gold_badge(f"PART {part_num}", size=58, font_path=CINZEL_FONT)
        canvas.paste(part_badge, (55 - pad, part_y), part_badge)

    # 4. Add Glowing Top-Right Subtitle
    theme = "cyan"
    if "witcher" in game_title.lower() or "hell" in game_title.lower():
        theme = "flame"
    elif "it takes two" in game_title.lower() or "afk" in game_title.lower():
        theme = "gold"
    elif "nightmares" in game_title.lower():
        theme = "purple"

    sub_clean = subtitle.upper().replace("6V6", "6v6")
    sub_comp, tw, th, pad = make_glowing_bebas_title(sub_clean, size=115, color_theme=theme)
    # Position top-right
    sub_x = 1880 - tw - pad * 2
    canvas.paste(sub_comp, (sub_x, 30), sub_comp)

    # 5. Final polish: Unsharp mask on master composite
    final_rgb = canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.4, percent=115, threshold=2))
    return final_rgb

if __name__ == "__main__":
    test_meta = {
        "game_title": "Crimson Desert",
        "part_num": 31,
        "dynamic_subtitle": "Hernand Town Garrison",
        "creation_date": "SEP 28"
    }
    img = compose_signature_thumbnail(None, test_meta, variant="A")
    out = os.path.join(THUMB_DIR, "test_composed_thumb.jpg")
    img.save(out, "JPEG", quality=95)
    print("Composed test thumbnail successfully:", out)
