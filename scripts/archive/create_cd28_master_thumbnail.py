#!/usr/bin/env python3
import os
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_cyan_neon_text(text, font, text_color=(255, 255, 255, 255), glow_color=(0, 230, 255, 240)):
    bbox = font.getbbox(text)
    w = bbox[2] - bbox[0] + 80
    h = bbox[3] - bbox[1] + 80
    
    txt_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt_img)
    
    glow_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_img)
    
    # Outer glow (Cyan/Teal)
    for offset in range(15, 0, -3):
        gd.text((40, 40), text, fill=glow_color, font=font, stroke_width=offset, stroke_fill=(0, 200, 240, 180))
        
    glow_blur = glow_img.filter(ImageFilter.GaussianBlur(radius=8))
    
    # Crisp core text with cyan gradient feel
    d.text((40, 40), text, fill=(220, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(0, 50, 80, 255))
    
    comp = Image.alpha_composite(glow_blur, txt_img)
    return comp

def generate_cd28_thumbnail():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Keyframe choice
    candidates = [
        "processed/keyframes/Crimson_Desert_Part_28/frame_011_1320s.jpg",
        "processed/keyframes/Crimson_Desert_Part_28/frame_012_1440s.jpg",
        "processed/keyframes/Crimson_Desert_Part_28/frame_035_4200s.jpg",
        "processed/keyframes/Crimson_Desert_Part_28/frame_001_120s.jpg"
    ]
    
    bg_path = None
    for c in candidates:
        full_p = os.path.join(base_dir, c)
        if os.path.exists(full_p):
            bg_path = full_p
            break
            
    bg = Image.open(bg_path).convert("RGBA")
    
    target_w, target_h = 1920, 1080
    bg = bg.resize((target_w, target_h), Image.Resampling.LANCZOS)
    
    # Contrast and Color Boost
    bg = ImageEnhance.Contrast(bg).enhance(1.22)
    bg = ImageEnhance.Color(bg).enhance(1.25)
    
    # Dark corner gradients for high legibility
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw_v = ImageDraw.Draw(vignette)
    
    # Top-Left gradient block
    for x in range(0, 700):
        for y in range(0, 350):
            dist = (x/700 + y/350) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    # Top-Right gradient block
    for x in range(1100, 1920):
        for y in range(0, 350):
            dist = ((1920 - x)/820 + y/350) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    bg = Image.alpha_composite(bg, vignette)
    
    # Clean Logo
    logo_path = os.path.join(base_dir, "cd_logo_clean.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_w = 420
        logo_h = int(logo.height * (logo_w / logo.width))
        logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
        bg.paste(logo, (50, 40), logo)
        
    # PART 28 Badge (Under logo)
    draw_final = ImageDraw.Draw(bg)
    try:
        font_part = ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", 75, index=1)
        font_title = ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", 115, index=1)
    except Exception:
        font_part = font_title = ImageFont.load_default()
        
    draw_final.text((55, 175), "PART 28", fill=(255, 255, 255, 255), font=font_part, stroke_width=6, stroke_fill=(0, 0, 0, 255))

    # Cyan Neon Title: HIGH PASS
    title_text = "HIGH PASS"
    cyan_title_img = make_cyan_neon_text(title_text, font_title)
    
    bg.paste(cyan_title_img, (1180, 30), cyan_title_img)

    out_path = os.path.join(base_dir, "thumbnails/Crimson_Desert_part_28_master.jpg")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bg.convert("RGB").save(out_path, "JPEG", quality=98)
    print("Master thumbnail regenerated at:", out_path)
    return out_path

if __name__ == "__main__":
    generate_cd28_thumbnail()
