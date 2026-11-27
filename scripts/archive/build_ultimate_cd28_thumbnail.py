#!/usr/bin/env python3
import os
import glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_cyan_neon_text(text, font):
    bbox = font.getbbox(text)
    w = bbox[2] - bbox[0] + 80
    h = bbox[3] - bbox[1] + 80
    
    txt_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt_img)
    
    glow_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_img)
    
    for offset in range(16, 0, -3):
        gd.text((40, 40), text, fill=(0, 220, 255, 220), font=font, stroke_width=offset, stroke_fill=(0, 180, 240, 160))
        
    glow_blur = glow_img.filter(ImageFilter.GaussianBlur(radius=8))
    d.text((40, 40), text, fill=(240, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(0, 40, 70, 255))
    
    return Image.alpha_composite(glow_blur, txt_img)

def extract_transparent_logo():
    src_p = "/Users/karan/Downloads/Silent Archive/Thumbnails/Crimson Desert part 25.png"
    img = Image.open(src_p).convert("RGBA")
    # Crop logo region (Top Left)
    crop = img.crop((20, 20, 480, 210))
    
    # Make background transparent based on brightness/darkness threshold
    datas = crop.getdata()
    new_data = []
    for item in datas:
        # If dark background behind logo text/symbol, make transparent
        r, g, b, a = item
        brightness = (r + g + b) / 3
        if brightness < 35:
            new_data.append((0, 0, 0, 0))
        else:
            # Increase alpha for logo pixels
            new_data.append((r, g, b, min(255, a * 2)))
    crop.putdata(new_data)
    crop.save("cd_logo_transparent.png")
    return crop

def build_cd28_thumbnail():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Find generated AI artwork image in brain folder
    brain_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
    art_files = glob.glob(os.path.join(brain_dir, "cd28_epic_bg_*.jpg"))
    if not art_files:
        art_files = glob.glob(os.path.join(brain_dir, "*.jpg"))
        
    art_path = art_files[0]
    bg = Image.open(art_path).convert("RGBA")
    
    target_w, target_h = 1920, 1080
    bg = bg.resize((target_w, target_h), Image.Resampling.LANCZOS)
    
    # Enhance contrast & color pop
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Color(bg).enhance(1.20)
    
    # Vignette overlay for text legibility
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw_v = ImageDraw.Draw(vignette)
    
    # Top Left dark gradient block
    for x in range(0, 600):
        for y in range(0, 320):
            dist = (x/600 + y/320) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    # Top Right dark gradient block
    for x in range(1200, 1920):
        for y in range(0, 320):
            dist = ((1920 - x)/720 + y/320) / 2
            if dist < 1.0:
                alpha = int((1.0 - dist) * 160)
                draw_v.point((x, y), fill=(0, 0, 0, alpha))
                
    bg = Image.alpha_composite(bg, vignette)
    
    # Transparent Logo
    logo = extract_transparent_logo()
    logo_w = 420
    logo_h = int(logo.height * (logo_w / logo.width))
    logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
    bg.paste(logo, (50, 30), logo)
    
    # PART 28 Badge (Under logo)
    draw_final = ImageDraw.Draw(bg)
    try:
        font_part = ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", 78, index=1)
        font_title = ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", 115, index=1)
    except Exception:
        font_part = font_title = ImageFont.load_default()
        
    draw_final.text((55, 175), "PART 28", fill=(255, 255, 255, 255), font=font_part, stroke_width=6, stroke_fill=(0, 0, 0, 255))

    # Cyan Neon Title: HIGH PASS
    title_text = "HIGH PASS"
    cyan_title_img = make_cyan_neon_text(title_text, font_title)
    
    bg.paste(cyan_title_img, (1200, 30), cyan_title_img)

    out_path = os.path.join(base_dir, "thumbnails/Crimson_Desert_part_28.png")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bg.convert("RGB").save(out_path, "PNG")
    print("Saved ultimate master thumbnail to workspace:", out_path)
    return out_path

if __name__ == "__main__":
    build_cd28_thumbnail()
