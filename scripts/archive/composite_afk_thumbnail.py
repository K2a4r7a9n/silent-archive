#!/usr/bin/env python3
import os
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "thumbnails/afk_journey_logo_clean.png")

def composite_afk_thumbnail(bg_path, part_num, words, color_theme="cyan", out_path=None):
    if out_path is None:
        out_path = os.path.join(BASE_DIR, f"thumbnails/thumb_Afk_Journey_Part_{part_num}_authentic.jpg")
        
    bg = Image.open(bg_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.08)
    bg = ImageEnhance.Color(bg).enhance(1.12)
    
    # Clean official logo
    logo = Image.open(LOGO_PATH).convert("RGBA")
    lw = 360
    lh = int(logo.height * (lw / logo.width))
    logo = logo.resize((lw, lh), Image.Resampling.LANCZOS)
    bg.paste(logo, (70, 45), logo)
    
    # Part Text underneath logo
    draw = ImageDraw.Draw(bg)
    font_part = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", 90)
    part_text = f"PART {part_num}"
    
    # Drop shadow
    draw.text((74, 55 + lh + 5), part_text, font=font_part, fill=(0, 0, 0, 240), stroke_width=8, stroke_fill=(0, 0, 0, 240))
    # Crisp white text
    draw.text((70, 55 + lh), part_text, font=font_part, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(20, 20, 20, 255))
    
    # Right Glowing Subtitle
    font_title = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", 108)
    
    # Theme palettes
    if color_theme == "gold":
        glow_outer = (255, 190, 0, 190)
        glow_core = (255, 240, 180, 245)
        core_stroke = (255, 180, 0, 230)
    elif color_theme == "fire":
        glow_outer = (255, 100, 20, 200)
        glow_core = (255, 220, 150, 245)
        core_stroke = (255, 120, 20, 230)
    else: # cyan
        glow_outer = (0, 220, 255, 190)
        glow_core = (190, 250, 255, 245)
        core_stroke = (0, 230, 255, 230)
        
    for idx, word in enumerate(words):
        y_pos = 55 + idx * 115
        bbox = font_title.getbbox(word)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pad = 60
        
        glow = Image.new("RGBA", (tw + pad*2, th + pad*2), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        
        # Outer wide glow
        gd.text((pad, pad), word, font=font_title, fill=glow_outer, stroke_width=20, stroke_fill=glow_outer)
        glow = glow.filter(ImageFilter.GaussianBlur(14))
        
        # Core bright
        cd = ImageDraw.Draw(glow)
        cd.text((pad, pad), word, font=font_title, fill=glow_core, stroke_width=7, stroke_fill=core_stroke)
        # Crisp white center
        cd.text((pad, pad), word, font=font_title, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=core_stroke)
        
        x_pos = 1850 - tw - pad
        bg.alpha_composite(glow, (x_pos, y_pos - pad))
        
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bg_rgb = bg.convert("RGB")
    bg_rgb.save(out_path, "JPEG", quality=98)
    print(f"✅ Generated authentic thumbnail -> {out_path}")
    return out_path

if __name__ == "__main__":
    if len(sys.argv) > 3:
        bg = sys.argv[1]
        part = sys.argv[2]
        words = sys.argv[3].split()
        theme = sys.argv[4] if len(sys.argv) > 4 else "cyan"
        composite_afk_thumbnail(bg, part, words, theme)
