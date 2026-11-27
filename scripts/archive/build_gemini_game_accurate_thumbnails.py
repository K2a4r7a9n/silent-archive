#!/usr/bin/env python3
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
BRAIN_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"

BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
CINZEL_FONT = os.path.join(BASE_DIR, "Cinzel.ttf")
CINZEL_BOLD = os.path.join(BASE_DIR, "Cinzel.ttf")
ROUNDED_FONT = "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf"
IMPACT_FONT = "/System/Library/Fonts/Supplemental/Impact.ttf"

if not os.path.exists(CINZEL_BOLD):
    CINZEL_BOLD = CINZEL_FONT

def create_glowing_text(text, size, font_path, text_color, glow_color, outer_radius=18, inner_radius=5):
    font = ImageFont.truetype(font_path, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = outer_radius + 30
    w = tw + pad * 2
    h = th + pad * 2

    # Glow layer
    glow_mask = Image.new("L", (w, h), 0)
    gdraw = ImageDraw.Draw(glow_mask)
    gdraw.text((pad, pad), text, font=font, fill=255)
    
    glow_layer = Image.new("RGBA", (w, h), glow_color + (255,))
    glow_outer = glow_mask.filter(ImageFilter.GaussianBlur(outer_radius))
    glow_inner = glow_mask.filter(ImageFilter.GaussianBlur(inner_radius))
    
    # Combined glow
    combined_mask = Image.new("L", (w, h), 0)
    c_arr = np.array(combined_mask)
    c_arr = np.maximum(c_arr, (np.array(glow_outer) * 0.7).astype(np.uint8))
    c_arr = np.maximum(c_arr, (np.array(glow_inner) * 0.95).astype(np.uint8))
    glow_layer.putalpha(Image.fromarray(c_arr))

    # Core sharp text
    core_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(core_layer)
    # Drop shadow
    cdraw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=4, stroke_fill=(0, 0, 0, 240))
    # Text fill
    cdraw.text((pad, pad), text, font=font, fill=text_color + (255,), stroke_width=2, stroke_fill=(15, 15, 20, 255))

    final = Image.alpha_composite(glow_layer, core_layer)
    return final, tw, th, pad

def make_chiseled_gold_badge(text, size=60, font_path=CINZEL_BOLD):
    font = ImageFont.truetype(font_path, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 25
    w = tw + pad * 2
    h = th + pad * 2

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    # Shadow
    draw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=5, stroke_fill=(0, 0, 0, 240))
    # Metallic gold bevel
    draw.text((pad, pad), text, font=font, fill=(245, 215, 115, 255), stroke_width=3, stroke_fill=(65, 45, 12, 255))
    draw.text((pad, pad - 1), text, font=font, fill=(255, 245, 190, 255), stroke_width=1, stroke_fill=(120, 85, 25, 255))
    return canvas, tw, th, pad

def make_comic_bold_badge(text, size=85, fill_color=(255, 255, 255), stroke_color=(0, 230, 255)):
    font = ImageFont.truetype(BEBAS_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 25
    w = tw + pad * 2
    h = th + pad * 2

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    # Heavy comic drop shadow
    draw.text((pad + 6, pad + 6), text, font=font, fill=(0, 0, 0, 255), stroke_width=8, stroke_fill=(0, 0, 0, 255))
    # Outer colored comic stroke
    draw.text((pad, pad), text, font=font, fill=fill_color + (255,), stroke_width=4, stroke_fill=stroke_color + (255,))
    draw.text((pad, pad), text, font=font, fill=fill_color + (255,), stroke_width=1, stroke_fill=(255, 255, 255, 255))
    return canvas, tw, th, pad

def make_rounded_bubble_badge(text, size=75, fill_color=(255, 255, 255), stroke_color=(0, 200, 230)):
    font = ImageFont.truetype(ROUNDED_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 25
    w = tw + pad * 2
    h = th + pad * 2

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    # Soft drop shadow
    draw.text((pad + 5, pad + 5), text, font=font, fill=(10, 20, 30, 220), stroke_width=7, stroke_fill=(10, 20, 30, 220))
    # Vibrant medical cyan/white pill stroke
    draw.text((pad, pad), text, font=font, fill=fill_color + (255,), stroke_width=4, stroke_fill=stroke_color + (255,))
    draw.text((pad, pad), text, font=font, fill=fill_color + (255,), stroke_width=1, stroke_fill=(255, 255, 255, 255))
    return canvas, tw, th, pad

def apply_cinematic_vignette(bg, top_alpha=180, bottom_alpha=200):
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for y in range(250):
        alpha = int(top_alpha * (1.0 - y / 250.0)**1.3)
        vdraw.line([(0, y), (1920, y)], fill=(5, 8, 12, alpha))
    for y in range(860, 1080):
        progress = (y - 860) / 220.0
        alpha = int(bottom_alpha * (progress**1.2))
        vdraw.line([(0, y), (1920, y)], fill=(5, 8, 12, alpha))
    for x in range(500):
        alpha = int(140 * (1.0 - x / 500.0)**1.4)
        vdraw.line([(x, 0), (x, 1080)], fill=(5, 8, 12, alpha))
    vignette = vignette.filter(ImageFilter.GaussianBlur(10))
    return Image.alpha_composite(bg, vignette)

# 1. Marvel Rivals Part 1
def render_rivals_part1():
    art_path = os.path.join(BRAIN_DIR, "rivals_part1_stylized_1789439373047.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.20)
    bg = apply_cinematic_vignette(bg, top_alpha=160, bottom_alpha=180)

    # Logo
    logo_path = os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        lw, lh = logo.size
        target_w = 460
        target_h = int(lh * (target_w / lw))
        logo_resized = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        bg.paste(logo_resized, (60, 45), logo_resized)

    # Game-Matched Comic Part Number
    part_badge, tw, th, pad = make_comic_bold_badge("PART 1", size=110, fill_color=(255, 255, 255), stroke_color=(0, 230, 255))
    bg.paste(part_badge, (60 - pad + 10, 45 + 175), part_badge)

    # Glowing Comic Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("TOKYO 2099 CLASH", size=92, font_path=BEBAS_FONT, text_color=(0, 240, 255), glow_color=(0, 180, 255))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_1_authentic.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Marvel Rivals Part 1 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 2. Marvel Rivals Part 2
def render_rivals_part2():
    art_path = os.path.join(BRAIN_DIR, "rivals_part2_clean_art_1789439456473.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.20)
    bg = apply_cinematic_vignette(bg, top_alpha=160, bottom_alpha=180)

    # Logo
    logo_path = os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        lw, lh = logo.size
        target_w = 460
        target_h = int(lh * (target_w / lw))
        logo_resized = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        bg.paste(logo_resized, (60, 45), logo_resized)

    # Game-Matched Comic Part Number
    part_badge, tw, th, pad = make_comic_bold_badge("PART 2", size=110, fill_color=(255, 255, 255), stroke_color=(50, 240, 120))
    bg.paste(part_badge, (60 - pad + 10, 45 + 175), part_badge)

    # Glowing Comic Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("VAULT CONVERGENCE", size=92, font_path=BEBAS_FONT, text_color=(50, 255, 150), glow_color=(0, 200, 100))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_2_authentic.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Marvel Rivals Part 2 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 3. The Witcher 3: Wild Hunt Part 1
def render_witcher3():
    art_path = os.path.join(BRAIN_DIR, "witcher3_part1_art_1789439284677.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.16)
    bg = ImageEnhance.Sharpness(bg).enhance(1.22)
    bg = apply_cinematic_vignette(bg, top_alpha=170, bottom_alpha=190)

    # Official Witcher 3 Logo / Title
    f_w = ImageFont.truetype(CINZEL_BOLD, 78)
    t_comp = Image.new("RGBA", (850, 140), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "THE WITCHER III", font=f_w, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "THE WITCHER III", font=f_w, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(40, 20, 20, 255))
    bg.paste(t_comp, (65, 45), t_comp)

    # Medieval Chiseled Gold Part 1
    part_badge, tw, th, pad = make_chiseled_gold_badge("PART 1", size=62, font_path=CINZEL_BOLD)
    bg.paste(part_badge, (65 - pad + 10, 45 + 105), part_badge)

    # Glowing Gold Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("KAER MORHEN & WHITE ORCHARD", size=78, font_path=CINZEL_BOLD, text_color=(255, 215, 90), glow_color=(200, 140, 20))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_The_Witcher_3_Part_1_signature.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered The Witcher 3 Part 1 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 4. Two-Point Hospital Part 1
def render_twopoint_part1():
    art_path = os.path.join(BRAIN_DIR, "twopoint_part1_art_1789439297626.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.12)
    bg = ImageEnhance.Sharpness(bg).enhance(1.20)
    bg = apply_cinematic_vignette(bg, top_alpha=150, bottom_alpha=170)

    # Logo badge
    logo_path = os.path.join(THUMB_DIR, "two_point_hospital_badge.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        lw, lh = logo.size
        target_w = 420
        target_h = int(lh * (target_w / lw))
        logo_resized = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        bg.paste(logo_resized, (60, 45), logo_resized)

    # Game-Matched Playful Rounded Bubble Part Number
    part_badge, tw, th, pad = make_rounded_bubble_badge("PART 1", size=82, fill_color=(255, 255, 255), stroke_color=(0, 210, 255))
    bg.paste(part_badge, (60 - pad + 10, 45 + 185), part_badge)

    # Glowing Cyan Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("HOSPITAL MANAGEMENT", size=86, font_path=BEBAS_FONT, text_color=(0, 230, 255), glow_color=(0, 160, 240))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Two_Point_Hospital_Part_1_signature.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Two-Point Hospital Part 1 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 5. Two-Point Hospital Part 2
def render_twopoint_part2():
    art_path = os.path.join(BRAIN_DIR, "twopoint_part2_art_1789439310761.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.12)
    bg = ImageEnhance.Sharpness(bg).enhance(1.20)
    bg = apply_cinematic_vignette(bg, top_alpha=150, bottom_alpha=170)

    # Logo badge
    logo_path = os.path.join(THUMB_DIR, "two_point_hospital_badge.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        lw, lh = logo.size
        target_w = 420
        target_h = int(lh * (target_w / lw))
        logo_resized = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        bg.paste(logo_resized, (60, 45), logo_resized)

    # Game-Matched Playful Rounded Bubble Part Number
    part_badge, tw, th, pad = make_rounded_bubble_badge("PART 2", size=82, fill_color=(255, 255, 255), stroke_color=(255, 180, 0))
    bg.paste(part_badge, (60 - pad + 10, 45 + 185), part_badge)

    # Glowing Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("CLOWN CLINIC & SPECIALIZED CARE", size=82, font_path=BEBAS_FONT, text_color=(255, 205, 40), glow_color=(230, 120, 0))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Two_Point_Hospital_Part_2_signature.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Two-Point Hospital Part 2 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 6. Hell Is Us Part 1
def render_hell_is_us_part1():
    art_path = os.path.join(BRAIN_DIR, "hell_is_us_game_style_1789439473692.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    bg = apply_cinematic_vignette(bg, top_alpha=160, bottom_alpha=180)

    # Title in Cinzel stone serif
    f_title = ImageFont.truetype(CINZEL_BOLD, 82)
    t_comp = Image.new("RGBA", (750, 130), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "HELL IS US", font=f_title, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "HELL IS US", font=f_title, fill=(245, 240, 235, 255), stroke_width=2, stroke_fill=(40, 30, 25, 255))
    bg.paste(t_comp, (65, 45), t_comp)

    # Chiseled Stone Serif Part 1
    part_badge, tw, th, pad = make_chiseled_gold_badge("PART 1", size=62, font_path=CINZEL_BOLD)
    bg.paste(part_badge, (65 - pad + 10, 45 + 105), part_badge)

    # Glowing Amber Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("MONOLITH VALLEY", size=88, font_path=CINZEL_BOLD, text_color=(255, 210, 110), glow_color=(190, 110, 20))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Hell_Is_Us_Part_1_signature.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Hell Is Us Part 1 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

# 7. Hell Is Us Part 2
def render_hell_is_us_part2():
    art_path = os.path.join(BRAIN_DIR, "hell_is_us_part2_game_style_1789439494004.jpg")
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    bg = apply_cinematic_vignette(bg, top_alpha=160, bottom_alpha=180)

    # Title in Cinzel stone serif
    f_title = ImageFont.truetype(CINZEL_BOLD, 82)
    t_comp = Image.new("RGBA", (750, 130), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "HELL IS US", font=f_title, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "HELL IS US", font=f_title, fill=(245, 240, 235, 255), stroke_width=2, stroke_fill=(40, 30, 25, 255))
    bg.paste(t_comp, (65, 45), t_comp)

    # Chiseled Stone Serif Part 2
    part_badge, tw, th, pad = make_chiseled_gold_badge("PART 2", size=62, font_path=CINZEL_BOLD)
    bg.paste(part_badge, (65 - pad + 10, 45 + 105), part_badge)

    # Glowing Amber Subtitle
    sub_comp, stw, sth, spad = create_glowing_text("CALAMITY COMBAT", size=88, font_path=CINZEL_BOLD, text_color=(255, 210, 110), glow_color=(190, 110, 20))
    bg.paste(sub_comp, (1870 - stw - spad * 2, 45), sub_comp)

    out_path = os.path.join(THUMB_DIR, "thumb_Hell_Is_Us_Part_2_signature.jpg")
    bg.convert("RGB").save(out_path, "JPEG", quality=94)
    print(f"✅ Rendered Hell Is Us Part 2 ({os.path.getsize(out_path)/1024:.1f} KB)")
    return out_path

if __name__ == "__main__":
    render_rivals_part1()
    render_rivals_part2()
    render_witcher3()
    render_twopoint_part1()
    render_twopoint_part2()
    render_hell_is_us_part1()
    render_hell_is_us_part2()
    print("\n🎉 ALL MASTER GEMINI GAME-ACCURATE THUMBNAILS RENDERED!")
