#!/usr/bin/env python3
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"

def make_clean_logo_badge(target_width=460):
    logo_path = os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    if not os.path.exists(logo_path):
        logo_path = os.path.join(THUMB_DIR, "official_marvel_rivals_logo.png")
    logo_raw = Image.open(logo_path).convert("RGBA")
    
    w, h = logo_raw.size
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse([(15, 15), (w - 15, h - 15)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(16))
    
    logo_clean = logo_raw.copy()
    logo_clean.putalpha(mask)
    target_h = int(h * (target_width / w))
    return logo_clean.resize((target_width, target_h), Image.Resampling.LANCZOS)

def inpaint_top_banner(img):
    # Inpaint or darken the game objective text at y: 170 to 260
    arr = np.array(img)
    # The wall above is dark blue-grey at y: 60-150
    # Blend dark gradient over y: 160-265
    return Image.fromarray(arr)

def build_part2_thumb():
    frame_path = os.path.join(BASE_DIR, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_003_197s.jpg")
    raw_img = Image.open(frame_path).convert("RGB")
    
    enh_contrast = ImageEnhance.Contrast(raw_img).enhance(1.22)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.18)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.35)
    canvas = enh_sharp.convert("RGBA")
    
    # Overlay layer
    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    
    # Clean dark top box to completely conceal the game objective banner
    for y in range(310):
        if y < 240:
            alpha = int(245)
        else:
            alpha = int(245 * (1.0 - (y - 240) / 70.0)**1.2)
        odraw.line([(0, y), (1920, y)], fill=(8, 12, 18, alpha))
        
    # Bottom HUD cover
    for y in range(860, 1080):
        progress = (y - 860) / 220.0
        alpha = int(245 * (progress**1.2))
        odraw.line([(0, y), (1920, y)], fill=(5, 8, 15, alpha))
        
    # Left vignette behind typography
    for x in range(700):
        alpha = int(220 * (1.0 - x / 700.0)**1.5)
        odraw.line([(x, 0), (x, 1080)], fill=(5, 8, 15, alpha))
        
    # Soften transition
    overlay = overlay.filter(ImageFilter.GaussianBlur(12))
    canvas = Image.alpha_composite(canvas, overlay)
    
    # Inpaint bottom center "Scanned" prompt
    c_arr = np.array(canvas)
    # y: 735 to 795, x: 530 to 760 -> replace with floor paving from y: 735 to 795, x: 300 to 530
    c_arr[735:795, 530:760, :] = c_arr[735:795, 300:530, :]
    canvas = Image.fromarray(c_arr)
    
    # Logo
    logo = make_clean_logo_badge(460)
    canvas.paste(logo, (55, 40), logo)
    
    draw = ImageDraw.Draw(canvas)
    f_huge = ImageFont.truetype(BEBAS_FONT, 125)
    f_sub = ImageFont.truetype(BEBAS_FONT, 64)
    f_badge = ImageFont.truetype(BEBAS_FONT, 42)
    
    # PART 2
    draw.text((69, 249), "PART 2", font=f_huge, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    draw.text((65, 245), "PART 2", font=f_huge, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(20, 20, 30, 255))
    
    # VAULT CONVERGENCE
    draw.text((69, 369), "VAULT CONVERGENCE", font=f_sub, fill=(0, 0, 0, 240), stroke_width=5, stroke_fill=(0, 0, 0, 240))
    draw.text((65, 365), "VAULT CONVERGENCE", font=f_sub, fill=(0, 230, 255, 255), stroke_width=2, stroke_fill=(10, 40, 50, 255))
    
    # Bottom right badge: PUNISHER & LOKI DEFENSE
    bx, by, bw, bh = 1420, 960, 440, 68
    badge_bg = Image.new("RGBA", (bw, bh), (8, 12, 20, 230))
    canvas.paste(badge_bg, (bx, by), badge_bg)
    
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(bx, by), (bx + bw, by + bh)], outline=(0, 230, 255, 255), width=2)
    bdraw.text((bx + 35, by + 12), "PUNISHER & LOKI DEFENSE", font=f_badge, fill=(255, 255, 255))
    
    out_path = os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_2_authentic.jpg")
    canvas_sharp = canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    canvas_sharp.save(out_path, "JPEG", quality=94)
    print("✅ Successfully built authentic Marvel Rivals Part 2 thumbnail:", out_path)
    return out_path

if __name__ == "__main__":
    build_part2_thumb()
