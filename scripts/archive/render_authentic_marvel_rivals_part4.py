#!/usr/bin/env python3
"""
render_authentic_marvel_rivals_part4.py
Builds the 100% authentic Marvel Rivals Part 4 thumbnail:
- High-res 4K in-game gameplay frame featuring Scarlet Witch channeling chaos magic (240s)
- Official Marvel Rivals 3D logo asset in top-left
- Distinct PART 4 in bold yellow with comic drop-shadow
- Glowing electric cyan subtitle: ROYAL PALACE DOMINATION
- Bottom-right badge: SCARLET WITCH & PUNISHER | 4K 60FPS
"""

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"

def make_clean_logo_badge(target_width=480):
    logo_path = os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    logo_raw = Image.open(logo_path).convert("RGBA")
    
    # Make black background transparent if needed
    data = np.array(logo_raw)
    r, g, b, a = data.T
    # If black background
    black_areas = (r < 30) & (g < 30) & (b < 30)
    data[..., 3][black_areas.T] = 0
    logo_clean = Image.fromarray(data)
    
    w, h = logo_clean.size
    target_h = int(h * (target_width / w))
    return logo_clean.resize((target_width, target_h), Image.Resampling.LANCZOS)

def build_part4_thumb():
    frame_path = "/tmp/mr4_frame_240s.jpg"
    raw_img = Image.open(frame_path).convert("RGB")
    
    enh_contrast = ImageEnhance.Contrast(raw_img).enhance(1.22)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.20)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.35)
    canvas = enh_sharp.convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    # Overlay layer for HUD concealing and text readability
    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    
    # Top bar gradient
    for y in range(280):
        if y < 180:
            alpha = int(230)
        else:
            alpha = int(230 * (1.0 - (y - 180) / 100.0)**1.2)
        odraw.line([(0, y), (1920, y)], fill=(6, 10, 16, alpha))
        
    # Bottom HUD cover
    for y in range(880, 1080):
        progress = (y - 880) / 200.0
        alpha = int(235 * (progress**1.2))
        odraw.line([(0, y), (1920, y)], fill=(6, 10, 16, alpha))
        
    # Left vignette behind typography
    for x in range(720):
        alpha = int(210 * (1.0 - x / 720.0)**1.5)
        odraw.line([(x, 0), (x, 1080)], fill=(5, 8, 14, alpha))
        
    overlay = overlay.filter(ImageFilter.GaussianBlur(10))
    canvas = Image.alpha_composite(canvas, overlay)
    
    # Paste official logo
    logo = make_clean_logo_badge(480)
    canvas.paste(logo, (55, 40), logo)
    
    draw = ImageDraw.Draw(canvas)
    f_huge = ImageFont.truetype(BEBAS_FONT, 125)
    f_sub = ImageFont.truetype(BEBAS_FONT, 68)
    f_badge = ImageFont.truetype(BEBAS_FONT, 38)
    
    # PART 4 in authentic Marvel yellow comic style
    # Shadow
    draw.text((68, 248), "PART 4", font=f_huge, fill=(0, 0, 0, 240), stroke_width=7, stroke_fill=(0, 0, 0, 240))
    # Comic drop shadow
    draw.text((64, 244), "PART 4", font=f_huge, fill=(20, 20, 30, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
    # Yellow core
    draw.text((60, 240), "PART 4", font=f_huge, fill=(255, 220, 20, 255), stroke_width=2, stroke_fill=(180, 120, 0, 255))
    
    # Subtitle: ROYAL PALACE DOMINATION in glowing cyan
    # Cyan outer glow
    for off in [4, 2]:
        draw.text((62, 362), "ROYAL PALACE DOMINATION", font=f_sub, fill=(0, 220, 255, 180), stroke_width=off+2, stroke_fill=(0, 200, 255, 180))
    # Crisp cyan core
    draw.text((60, 360), "ROYAL PALACE DOMINATION", font=f_sub, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 100, 140, 255))
    
    # Bottom right badge: SCARLET WITCH & PUNISHER | 4K 60FPS
    bx, by, bw, bh = 1360, 970, 500, 65
    badge_bg = Image.new("RGBA", (bw, bh), (8, 12, 20, 225))
    canvas.paste(badge_bg, (bx, by), badge_bg)
    
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(bx, by), (bx + bw, by + bh)], outline=(0, 220, 255, 230), width=2)
    bdraw.text((bx + 25, by + 12), "SCARLET WITCH & PUNISHER • 4K 60FPS", font=f_badge, fill=(255, 255, 255))
    
    out_path = os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_4.jpg")
    canvas_sharp = canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    canvas_sharp.save(out_path, "JPEG", quality=95)
    print("✅ Successfully built authentic Marvel Rivals Part 4 thumbnail:", out_path)
    
    # Companion 1080x1080 square card
    square_path = os.path.join(BASE_DIR, "social_media_packages/graphics/square_1080x1080/series_episodes/community_Marvel_Rivals_Part_4.jpg")
    left = (1920 - 1080) // 2
    im_sq = canvas_sharp.crop((left, 0, left + 1080, 1080))
    im_sq.save(square_path, "JPEG", quality=95)
    print("✅ Successfully built square card:", square_path)
    
    return out_path

if __name__ == "__main__":
    build_part4_thumb()
