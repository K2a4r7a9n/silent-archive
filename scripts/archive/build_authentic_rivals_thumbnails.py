import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
impact_path = "/System/Library/Fonts/Supplemental/Impact.ttf"
arial_black_path = "/System/Library/Fonts/Supplemental/Arial Black.ttf"

def extract_clean_logo():
    intro_path = os.path.join(base_dir, "Unprocessed videos/keyframes/intro_cinematic/intro_04s.jpg")
    intro_img = Image.open(intro_path).convert("RGBA")
    logo_crop = intro_img.crop((590, 165, 1330, 475))
    arr = np.array(logo_crop)
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    bright = np.maximum(np.maximum(r, g), b)
    is_red = (r > 150) & (g < 75) & (b < 75)
    is_bright = bright > 135
    alpha = np.zeros_like(r, dtype=np.uint8)
    alpha[is_bright | is_red] = 255
    logo_im = Image.fromarray(np.dstack([r, g, b, alpha]))
    return logo_im

def add_shadow_text(draw, pos, text, font, fill_color, shadow_color=(0, 0, 0, 240), offset=4):
    x, y = pos
    for dx in range(-offset, offset + 1):
        for dy in range(-offset, offset + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=shadow_color)
    draw.text((x, y), text, font=font, fill=fill_color)

def build_variation_1():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_001_65s.jpg")
    img = Image.open(frame_path).convert("RGBA")
    crop_box = (250, 60, 1550, 1040)
    cropped = img.crop(crop_box).resize((1920, 1080), Image.Resampling.LANCZOS)
    
    enh_contrast = ImageEnhance.Contrast(cropped).enhance(1.22)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.18)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.4)
    canvas = enh_sharp.copy()

    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    
    for y in range(260):
        alpha = int(220 * (1.0 - y / 260.0)**1.5)
        vdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for y in range(850, 1080):
        progress = (y - 850) / 230.0
        alpha = int(240 * (progress**1.4))
        vdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for x in range(550):
        alpha = int(180 * (1.0 - x / 550.0)**1.5)
        vdraw.line([(x, 0), (x, 1080)], fill=(0, 0, 0, alpha))
        
    canvas = Image.alpha_composite(canvas, vignette)

    logo = extract_clean_logo()
    logo_w, logo_h = logo.size
    target_logo_w = 480
    target_logo_h = int(logo_h * (target_logo_w / logo_w))
    logo_resized = logo.resize((target_logo_w, target_logo_h), Image.Resampling.LANCZOS)
    canvas.paste(logo_resized, (60, 45), logo_resized)

    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 115)
    f_impact_sub = ImageFont.truetype(impact_path, 54)
    f_arial_tag = ImageFont.truetype(arial_black_path, 34)

    add_shadow_text(draw, (70, 45 + target_logo_h + 15), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (75, 45 + target_logo_h + 140), "FIRST LOOK & GAMEPLAY", f_impact_sub, (0, 240, 255), offset=4)

    badge_bg = Image.new("RGBA", (340, 70), (10, 15, 25, 220))
    canvas.paste(badge_bg, (1510, 950), badge_bg)
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(1510, 950), (1850, 1020)], outline=(0, 240, 255, 255), width=3)
    bdraw.text((1535, 965), "THE PUNISHER", font=f_arial_tag, fill=(255, 255, 255))

    out_path = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic_v1.jpg")
    canvas.convert("RGB").save(out_path, quality=95)
    print("Saved Variation 1:", out_path)

def build_variation_2():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_002_131s.jpg")
    img = Image.open(frame_path).convert("RGBA")

    crop_box = (60, 60, 1860, 1020)
    cropped = img.crop(crop_box).resize((1920, 1080), Image.Resampling.LANCZOS)

    enh_contrast = ImageEnhance.Contrast(cropped).enhance(1.24)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.20)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.35)
    canvas = enh_sharp.copy()

    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    
    for y in range(250):
        alpha = int(220 * (1.0 - y / 250.0)**1.5)
        vdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for y in range(860, 1080):
        progress = (y - 860) / 220.0
        alpha = int(235 * (progress**1.3))
        vdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for x in range(1200, 1920):
        progress = (x - 1200) / 720.0
        alpha = int(180 * (progress**1.5))
        vdraw.line([(x, 0), (x, 300)], fill=(0, 0, 0, alpha))

    canvas = Image.alpha_composite(canvas, vignette)

    logo = extract_clean_logo()
    logo_w, logo_h = logo.size
    target_logo_w = 460
    target_logo_h = int(logo_h * (target_logo_w / logo_w))
    logo_resized = logo.resize((target_logo_w, target_logo_h), Image.Resampling.LANCZOS)
    canvas.paste(logo_resized, (60, 45), logo_resized)

    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 110)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 32)

    add_shadow_text(draw, (70, 45 + target_logo_h + 15), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (75, 45 + target_logo_h + 135), "INTENSE 6v6 COMBAT", f_impact_sub, (255, 200, 50), offset=4)

    badge_bg = Image.new("RGBA", (470, 65), (15, 10, 10, 220))
    canvas.paste(badge_bg, (1380, 960), badge_bg)
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(1380, 960), (1850, 1025)], outline=(255, 70, 70, 255), width=3)
    bdraw.text((1400, 975), "PUNISHER vs WOLVERINE", font=f_arial_badge, fill=(255, 255, 255))

    out_path = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic_v2.jpg")
    canvas.convert("RGB").save(out_path, quality=95)
    print("Saved Variation 2:", out_path)

if __name__ == "__main__":
    build_variation_1()
    build_variation_2()
