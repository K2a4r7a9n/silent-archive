import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
impact_path = "/System/Library/Fonts/Supplemental/Impact.ttf"
arial_black_path = "/System/Library/Fonts/Supplemental/Arial Black.ttf"

def make_clean_logo_badge(target_width=520):
    logo_raw = Image.open(os.path.join(base_dir, "thumbnails/marvel_rivals_logo_extracted.png")).convert("RGBA")
    w, h = logo_raw.size
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse([(15, 15), (w - 15, h - 15)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(16))
    
    logo_clean = logo_raw.copy()
    logo_clean.putalpha(mask)
    target_h = int(h * (target_width / w))
    return logo_clean.resize((target_width, target_h), Image.Resampling.LANCZOS)

def add_shadow_text(draw, pos, text, font, fill_color, shadow_color=(0, 0, 0, 255), offset=5):
    x, y = pos
    for dx in range(-offset, offset + 1):
        for dy in range(-offset, offset + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=shadow_color)
    draw.text((x, y), text, font=font, fill=fill_color)

def main():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_002_131s.jpg")
    img = Image.open(frame_path).convert("RGB")
    arr = np.array(img)
    
    # 1. Seamless local patch for the small reticle ring at (y: 520 to 555, x: 940 to 975)
    # The background right above it is clean road at y: 565 to 600, x: 940 to 975
    arr[520:555, 940:975, :] = arr[565:600, 940:975, :]
    
    # 2. Local patch for red chevron at (y: 510 to 570, x: 1045 to 1080)
    # Background right next to it is clean road at y: 510 to 570, x: 1100 to 1135
    arr[510:570, 1045:1080, :] = arr[510:570, 1100:1135, :]
    
    clean_im = Image.fromarray(arr)
    
    # Grading: High Dynamic Range, crisp clarity
    enh_contrast = ImageEnhance.Contrast(clean_im).enhance(1.24)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.20)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.4)
    canvas = enh_sharp.convert("RGBA")
    
    # Cinematic Letterbox bars directly on canvas (solid black top 80px and bottom 95px)
    draw_base = ImageDraw.Draw(canvas)
    draw_base.rectangle([(0, 0), (1920, 85)], fill=(0, 0, 0, 255))
    draw_base.rectangle([(0, 985), (1920, 1080)], fill=(0, 0, 0, 255))
    
    # Soft gradients blending from the bars into the game action
    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for y in range(85, 250):
        alpha = int(210 * (1.0 - (y - 85) / 165.0)**1.5)
        odraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for y in range(840, 985):
        progress = (y - 840) / 145.0
        alpha = int(230 * (progress**1.2))
        odraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for x in range(650):
        alpha = int(200 * (1.0 - x / 650.0)**1.4)
        odraw.line([(x, 0), (x, 1080)], fill=(0, 0, 0, alpha))
        
    canvas = Image.alpha_composite(canvas, overlay)
    
    # Logo
    logo = make_clean_logo_badge(520)
    canvas.paste(logo, (55, 30), logo)
    
    # Typography
    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 120)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 32)

    add_shadow_text(draw, (75, 270), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (80, 395), "INTENSE 6v6 COMBAT", f_impact_sub, (0, 230, 255), offset=4)

    # Clean badge bottom right
    badge_w, badge_h = 470, 65
    badge_x, badge_y = 1390, 960
    badge_bg = Image.new("RGBA", (badge_w, badge_h), (18, 22, 32, 240))
    canvas.paste(badge_bg, (badge_x, badge_y), badge_bg)
    
    bdraw2 = ImageDraw.Draw(canvas)
    bdraw2.rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + badge_h)], outline=(0, 230, 255, 255), width=3)
    bdraw2.text((badge_x + 25, badge_y + 14), "PUNISHER vs WOLVERINE", font=f_arial_badge, fill=(255, 255, 255))

    out_master = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic.jpg")
    canvas.convert("RGB").save(out_master, quality=96)
    print("Master thumbnail updated successfully!")

if __name__ == "__main__":
    main()
