#!/usr/bin/env python3
import os
import glob
import random
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_photoshop_fiery_title(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 80
    w = tw + pad * 2
    h = th + pad * 2
    
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=(255, 140, 20, 220), font=font, stroke_width=24, stroke_fill=(255, 110, 10, 190))
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=15))
    
    glow_intense = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_intense)
    gd_int.text((pad, pad), text, fill=(255, 195, 45, 245), font=font, stroke_width=10, stroke_fill=(255, 165, 25, 230))
    blur_int = glow_intense.filter(ImageFilter.GaussianBlur(radius=5))
    
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 6, pad + 6), text, fill=(0, 0, 0, 250), font=font, stroke_width=10, stroke_fill=(0, 0, 0, 250))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(50, 15, 10, 255))
    
    result = Image.alpha_composite(blur_shadow, blur_wide)
    result = Image.alpha_composite(result, blur_int)
    result = Image.alpha_composite(result, core)
    return result

def make_clean_gold_part_text(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 10
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(canvas)
    
    cd.text((pad + 3, pad + 3), text, fill=(0, 0, 0, 255), font=font, stroke_width=4, stroke_fill=(0, 0, 0, 255))
    cd.text((pad, pad), text, fill=(245, 215, 115, 255), font=font, stroke_width=3, stroke_fill=(65, 45, 12, 255))
    cd.text((pad, pad - 1), text, fill=(255, 240, 175, 255), font=font, stroke_width=1, stroke_fill=(120, 85, 25, 255))
    
    return canvas, tw, th, pad

def generate_two_point_museum_part1_thumbnail():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    bg_file = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/two_point_museum_bg_1788838630544.jpg"
    bg = Image.open(bg_file).convert("RGBA")
    
    # Crop top 220px to completely trim top HUD box
    bg = bg.crop((0, 220, bg.width, bg.height))
    
    target_w, target_h = 1920, 1080
    bg = bg.resize((target_w, target_h), Image.Resampling.LANCZOS)
    
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Color(bg).enhance(1.20)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    v_draw = ImageDraw.Draw(vignette)
    v_draw.ellipse([900, -120, 2000, 320], fill=(0, 0, 0, 140))
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=40))
    bg = Image.alpha_composite(bg, vignette)
    
    logo_x = 55
    logo_y = 35
    logo_w = 460
    
    logo_path = os.path.join(base_dir, "two_point_museum_logo.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_h = int(logo.height * (logo_w / logo.width))
        logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
        
        logo_shadow = Image.new("RGBA", (logo_w + 10, logo_h + 10), (0, 0, 0, 0))
        ls_draw = ImageDraw.Draw(logo_shadow)
        ls_draw.bitmap((3, 3), logo, fill=(0, 0, 0, 220))
        
        bg.paste(logo_shadow, (logo_x - 3, logo_y - 3), logo_shadow)
        bg.paste(logo, (logo_x, logo_y), logo)
    else:
        logo_h = 160
        
    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    cinzel_font = os.path.join(base_dir, "Cinzel.ttf")
    
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    if not os.path.exists(cinzel_font):
        cinzel_font = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
        
    try:
        font_part = ImageFont.truetype(cinzel_font, 64)
        font_title = ImageFont.truetype(bebas_font, 140)
    except Exception:
        font_part = font_title = ImageFont.load_default()

    # PART 1: CLEAN METALLIC GOLD (ZERO GLOW, CENTERED DIRECTLY UNDER MUSEUM)
    part_text = "PART 1"
    gold_part_comp, tw, th, pad = make_clean_gold_part_text(part_text, font_part)
    
    logo_center_x = logo_x + (logo_w / 2)
    part_x = int(logo_center_x - (tw / 2) - pad)
    part_y = logo_y + logo_h + 8
    
    bg.paste(gold_part_comp, (part_x, part_y), gold_part_comp)

    # Bebas Neue Title Overlay: GRAND OPENING
    title_text = "GRAND OPENING"
    fiery_title_comp = make_photoshop_fiery_title(title_text, font_title)
    bg.paste(fiery_title_comp, (960, 15), fiery_title_comp)

    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=2))

    out_jpg = os.path.join(base_dir, "thumbnails/thumb_Two_Point_Museum_Part_1.jpg")
    os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
    bg_sharp.save(out_jpg, "JPEG", quality=99)
    print("Two-Point Museum Part 1 thumbnail generated at:", out_jpg)
    return out_jpg

if __name__ == "__main__":
    generate_two_point_museum_part1_thumbnail()
