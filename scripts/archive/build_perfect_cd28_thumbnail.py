#!/usr/bin/env python3
import os
import glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def create_photoshop_cyan_text(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    padding = 100
    w = tw + padding * 2
    h = th + padding * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    
    # 1. Soft Cyan Glow (Multi-pass Gaussian Blur)
    glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    gd.text((padding, padding), text, fill=(0, 240, 255, 255), font=font, stroke_width=24, stroke_fill=(0, 210, 255, 200))
    glow_blur1 = glow_layer.filter(ImageFilter.GaussianBlur(radius=16))
    glow_blur2 = glow_layer.filter(ImageFilter.GaussianBlur(radius=8))
    
    # 2. Heavy Drop Shadow
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text((padding + 6, padding + 6), text, fill=(0, 0, 0, 240), font=font, stroke_width=8, stroke_fill=(0, 0, 0, 240))
    shadow_blur = shadow_layer.filter(ImageFilter.GaussianBlur(radius=6))
    
    # 3. Sharp Core Cyan/White Text
    core_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core_layer)
    cd.text((padding, padding), text, fill=(255, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(0, 30, 50, 255))
    
    comp = Image.alpha_composite(shadow_blur, glow_blur1)
    comp = Image.alpha_composite(comp, glow_blur2)
    comp = Image.alpha_composite(comp, core_layer)
    return comp

def generate_perfect_thumbnail():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    brain_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
    art_files = glob.glob(os.path.join(brain_dir, "cd28_epic_bg_*.jpg"))
    if not art_files:
        art_files = glob.glob(os.path.join(brain_dir, "*.jpg"))
        
    bg = Image.open(art_files[0]).convert("RGBA")
    target_w, target_h = 1920, 1080
    bg = bg.resize((target_w, target_h), Image.Resampling.LANCZOS)
    
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Color(bg).enhance(1.20)
    
    # Dark corner vignettes
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw_v = ImageDraw.Draw(vignette)
    
    # Top-Left dark gradient block
    for x in range(0, 650):
        for y in range(0, 300):
            dist = (x/650 + y/300) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    # Top-Right dark gradient block
    for x in range(1100, 1920):
        for y in range(0, 300):
            dist = ((1920 - x)/820 + y/300) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    bg = Image.alpha_composite(bg, vignette)
    
    # Tight logo cutout
    logo_path = os.path.join(base_dir, "cd_logo_tight.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_w = 420
        logo_h = int(logo.height * (logo_w / logo.width))
        logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
        bg.paste(logo, (50, 35), logo)
        
    # PART 28 with Impact Font & Drop Shadow
    impact_font_path = "/System/Library/Fonts/Supplemental/Impact.ttf"
    try:
        font_part = ImageFont.truetype(impact_font_path, 76)
        font_title = ImageFont.truetype(impact_font_path, 125)
    except Exception:
        font_part = font_title = ImageFont.load_default()
        
    draw_final = ImageDraw.Draw(bg)
    
    # PART 28
    draw_final.text((58, 178), "PART 28", fill=(0, 0, 0, 240), font=font_part, stroke_width=6, stroke_fill=(0, 0, 0, 240))
    draw_final.text((52, 172), "PART 28", fill=(255, 255, 255, 255), font=font_part, stroke_width=3, stroke_fill=(0, 0, 0, 255))

    # Cyan Neon Title: HIGH PASS
    title_text = "HIGH PASS"
    cyan_text_comp = create_photoshop_cyan_text(title_text, font_title)
    
    bg.paste(cyan_text_comp, (1150, 0), cyan_text_comp)

    out_jpg = os.path.join(base_dir, "thumbnails/Crimson_Desert_part_28_perfect.jpg")
    os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
    bg.convert("RGB").save(out_jpg, "JPEG", quality=98)
    print("Perfect thumbnail generated at:", out_jpg)
    return out_jpg

if __name__ == "__main__":
    generate_perfect_thumbnail()
