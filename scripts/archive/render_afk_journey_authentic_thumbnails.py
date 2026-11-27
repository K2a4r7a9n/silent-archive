#!/usr/bin/env python3
import os
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
ART_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
LOGO_PATH = os.path.join(THUMB_DIR, "afk_journey_logo_clean.png")

BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"

def make_glowing_bebas_title(text, size=135, color_theme="gold"):
    font = ImageFont.truetype(BEBAS_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 70
    w = tw + pad * 2
    h = th + pad * 2
    
    if color_theme == "gold":
        glow_ambient = (255, 170, 20, 210)
        glow_core = (255, 220, 80, 240)
        core_stroke = (60, 25, 5, 255)
    elif color_theme == "purple":
        glow_ambient = (190, 80, 255, 210)
        glow_core = (230, 160, 255, 240)
        core_stroke = (40, 10, 55, 255)
    elif color_theme == "green":
        glow_ambient = (0, 230, 140, 210)
        glow_core = (160, 255, 210, 240)
        core_stroke = (10, 50, 30, 255)
    elif color_theme == "fire":
        glow_ambient = (255, 90, 20, 220)
        glow_core = (255, 190, 60, 240)
        core_stroke = (70, 15, 5, 255)
    else:  # cyan (default)
        glow_ambient = (0, 220, 255, 210)
        glow_core = (180, 250, 255, 240)
        core_stroke = (10, 45, 55, 255)
        
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=glow_ambient, font=font, stroke_width=22, stroke_fill=glow_ambient)
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=15))
    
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

def make_crisp_part_text(text, size=85):
    font = ImageFont.truetype(BEBAS_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=5, stroke_fill=(0, 0, 0, 240))
    draw.text((pad, pad), text, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(25, 25, 30, 255))
    return canvas, tw, th, pad

def composite_afk(part_num, subtitle, art_filename, color_theme="gold"):
    art_path = os.path.join(ART_DIR, art_filename)
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.10)
    bg = ImageEnhance.Color(bg).enhance(1.10)
    bg = ImageEnhance.Sharpness(bg).enhance(1.22)
    
    # Soft corner vignettes for optimal text legibility
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-80, -80, 850, 340], fill=(0, 0, 0, 150))
    vdraw.ellipse([1100, -80, 2100, 340], fill=(0, 0, 0, 150))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    # Clean Official AFK Journey Logo Top-Left
    if os.path.exists(LOGO_PATH):
        logo = Image.open(LOGO_PATH).convert("RGBA")
        lw = 400
        lh = int(logo.height * (lw / logo.width))
        logo = logo.resize((lw, lh), Image.Resampling.LANCZOS)
        
        # Drop shadow behind logo
        logo_shadow = Image.new("RGBA", (lw + 12, lh + 12), (0, 0, 0, 0))
        ls_draw = ImageDraw.Draw(logo_shadow)
        ls_draw.bitmap((4, 4), logo, fill=(0, 0, 0, 220))
        logo_shadow = logo_shadow.filter(ImageFilter.GaussianBlur(3))
        
        bg.paste(logo_shadow, (65 - 2, 45 - 2), logo_shadow)
        bg.paste(logo, (65, 45), logo)
        
        # Part Text directly centered under the logo
        part_str = f"PART {part_num}"
        part_badge, ptw, pth, pad = make_crisp_part_text(part_str, size=82)
        logo_center_x = 65 + (lw // 2)
        px = int(logo_center_x - (ptw // 2) - pad)
        py = 45 + lh + 10
        bg.paste(part_badge, (px, py), part_badge)
        
    # Top-Right Safe Zone Subtitle
    sub_comp, tw, th, pad = make_glowing_bebas_title(subtitle.upper(), size=130, color_theme=color_theme)
    bg.paste(sub_comp, (1860 - tw - pad*2, 45), sub_comp)
    
    out_name = f"thumb_AFK_Journey_Part_{part_num}_authentic.jpg"
    out_path = os.path.join(THUMB_DIR, out_name)
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=93)
    print(f"✅ Generated authentic thumbnail for Part {part_num} -> {out_name}")
    return out_path

if __name__ == "__main__":
    configs = [
        (3, "Celestial Realm", "afk_part3_florabelle_1789436228097.jpg", "green"),
        (4, "Ashen Crater", "afk_part4_cecia_1789436251007.jpg", "purple"),
        (5, "High Tower", "afk_part5_eironn_1789436285844.jpg", "cyan"),
        (6, "Mystic Ruins", "afk_part6_carolina_1789436321969.jpg", "cyan"),
        (7, "Supreme Ascension", "afk_part7_lilymay_1789436345715.jpg", "gold"),
        (8, "Stage Push", "afk_part8_smokey_1789436373120.jpg", "gold"),
        (9, "Stage Push", "afk_part9_brutus_1789436481262.jpg", "fire"),
        (10, "Stage Push", "afk_part10_thoran_1789436506115.jpg", "green"),
        (11, "Stage Push", "afk_part11_scarlita_1789436532360.jpg", "gold"),
        ("11.5", "Stage Push", "afk_part11_5_reinier_1789436557482.jpg", "purple"),
    ]
    
    for part, sub, fn, theme in configs:
        composite_afk(part, sub, fn, theme)
    print("✨ All AFK Journey authentic thumbnails rendered successfully!")
