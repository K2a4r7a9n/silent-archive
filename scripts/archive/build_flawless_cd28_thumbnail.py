#!/usr/bin/env python3
import os
import glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_cyan_neon_title(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    padding = 100
    w = tw + padding * 2
    h = th + padding * 2
    
    glow_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_img)
    gd.text((padding, padding), text, fill=(0, 240, 255, 255), font=font, stroke_width=26, stroke_fill=(0, 210, 255, 220))
    glow_blur1 = glow_img.filter(ImageFilter.GaussianBlur(radius=16))
    glow_blur2 = glow_layer = glow_img.filter(ImageFilter.GaussianBlur(radius=8))
    
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text((padding + 6, padding + 6), text, fill=(0, 0, 0, 250), font=font, stroke_width=8, stroke_fill=(0, 0, 0, 250))
    shadow_blur = shadow_layer.filter(ImageFilter.GaussianBlur(radius=6))
    
    core_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core_layer)
    cd.text((padding, padding), text, fill=(255, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(0, 35, 55, 255))
    
    comp = Image.alpha_composite(shadow_blur, glow_blur1)
    comp = Image.alpha_composite(comp, glow_blur2)
    comp = Image.alpha_composite(comp, core_layer)
    return comp

def generate_flawless_thumbnail():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Brain artwork
    art_path = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/cd28_epic_bg_1788836513609.jpg"
    bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Color(bg).enhance(1.20)
    
    # Smooth Top-Left Dark Gradient
    gradient = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(gradient)
    for x in range(0, 650):
        for y in range(0, 300):
            dist = max(x / 650, y / 300)
            if dist < 1.0:
                alpha = int((1.0 - dist) * 230)
                g_draw.point((x, y), fill=(0, 0, 0, alpha))
                
    bg = Image.alpha_composite(bg, gradient)
    
    # Part 25 logo crop
    part25_img = Image.open("/Users/karan/Downloads/Silent Archive/Thumbnails/Crimson Desert part 25.png").convert("RGBA")
    logo_crop = part25_img.crop((20, 20, 450, 145))
    
    # Alpha threshold to remove sky box entirely
    datas = logo_crop.get_flattened_data() if hasattr(logo_crop, 'get_flattened_data') else logo_crop.getdata()
    new_data = []
    for item in datas:
        r, g, b, a = item
        brightness = max(r, g, b)
        if brightness < 45:
            new_data.append((0, 0, 0, 0))
        elif brightness < 80:
            alpha = int(((brightness - 45) / 35) * 255)
            new_data.append((r, g, b, alpha))
        else:
            new_data.append((r, g, b, 255))
            
    logo_clean = Image.new("RGBA", logo_crop.size)
    logo_clean.putdata(new_data)
    
    bg.paste(logo_clean, (40, 25), logo_clean)
    
    # PART 28 with Impact Font
    impact_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    try:
        font_part = ImageFont.truetype(impact_font, 76)
        font_title = ImageFont.truetype(impact_font, 125)
    except Exception:
        font_part = font_title = ImageFont.load_default()
        
    draw_final = ImageDraw.Draw(bg)
    draw_final.text((58, 178), "PART 28", fill=(0, 0, 0, 250), font=font_part, stroke_width=6, stroke_fill=(0, 0, 0, 250))
    draw_final.text((52, 172), "PART 28", fill=(255, 255, 255, 255), font=font_part, stroke_width=3, stroke_fill=(0, 0, 0, 255))

    # Cyan Neon Title: HIGH PASS
    cyan_title = make_cyan_neon_title("HIGH PASS", font_title)
    bg.paste(cyan_title, (1150, 0), cyan_title)

    out_jpg = os.path.join(base_dir, "thumbnails/Crimson_Desert_part_28_flawless.jpg")
    bg.convert("RGB").save(out_jpg, "JPEG", quality=98)
    print("Saved Crimson_Desert_part_28_flawless.jpg")
    return out_jpg

if __name__ == "__main__":
    generate_flawless_thumbnail()
