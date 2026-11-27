import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
impact_path = "/System/Library/Fonts/Supplemental/Impact.ttf"
arial_black_path = "/System/Library/Fonts/Supplemental/Arial Black.ttf"

def make_clean_logo_badge(target_width=500):
    logo_raw = Image.open(os.path.join(base_dir, "thumbnails/marvel_rivals_logo_extracted.png")).convert("RGBA")
    w, h = logo_raw.size
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse([(10, 10), (w - 10, h - 10)], fill=255)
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

# Option 1: Wolverine vs Punisher
def render_wolverine_combat():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_002_131s.jpg")
    img = Image.open(frame_path).convert("RGB")
    arr = np.array(img)
    
    # Inpaint center reticle & red chevron cleanly with pavement from adjacent area
    # Center crosshair (x: 975 to 1025, y: 480 to 520)
    arr[480:520, 975:1025, :] = arr[480:520, 910:960, :]
    # Red chevron (x: 1045 to 1095, y: 500 to 585)
    arr[500:585, 1045:1095, :] = arr[500:585, 870:920, :]
    
    clean_im = Image.fromarray(arr)
    
    # Grading
    enh_contrast = ImageEnhance.Contrast(clean_im).enhance(1.24)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.20)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.35)
    canvas = enh_sharp.convert("RGBA")
    
    # Cinematic letterbox bars: 70px top, 80px bottom (100% solid black)
    # plus smooth gradient transitions
    bar_layer = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bar_layer)
    bdraw.rectangle([(0, 0), (1920, 75)], fill=(0, 0, 0, 255))
    bdraw.rectangle([(0, 1000), (1920, 1080)], fill=(0, 0, 0, 255))
    
    # Gradient fade under top bar (75 to 220)
    for y in range(75, 220):
        alpha = int(220 * (1.0 - (y - 75) / 145.0)**1.5)
        bdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    # Gradient fade above bottom bar (880 to 1000)
    for y in range(880, 1000):
        progress = (y - 880) / 120.0
        alpha = int(240 * (progress**1.2))
        bdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    # Left dark vignette for typography
    for x in range(600):
        alpha = int(190 * (1.0 - x / 600.0)**1.4)
        bdraw.line([(x, 0), (x, 1080)], fill=(0, 0, 0, alpha))
        
    canvas = Image.alpha_composite(canvas, bar_layer)
    
    # Logo
    logo = make_clean_logo_badge(490)
    canvas.paste(logo, (60, 40), logo)
    
    # Typography
    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 115)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 32)

    add_shadow_text(draw, (75, 260), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (80, 380), "INTENSE 6v6 COMBAT", f_impact_sub, (0, 230, 255), offset=4)

    # Clean badge
    badge_w, badge_h = 470, 65
    badge_x, badge_y = 1390, 950
    badge_bg = Image.new("RGBA", (badge_w, badge_h), (12, 16, 24, 230))
    canvas.paste(badge_bg, (badge_x, badge_y), badge_bg)
    
    bdraw2 = ImageDraw.Draw(canvas)
    bdraw2.rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + badge_h)], outline=(0, 230, 255, 255), width=3)
    bdraw2.text((badge_x + 25, badge_y + 14), "PUNISHER vs WOLVERINE", font=f_arial_badge, fill=(255, 255, 255))

    out_file = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_Wolverine_Clean.jpg")
    canvas.convert("RGB").save(out_file, quality=96)
    print("Rendered Wolverine Clean:", out_file)

# Option 2: Storm in Tokyo 2099 (Directly from Part 1 footage)
def render_storm_tokyo():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/candidates_part1/frame_00_22_15.jpg")
    img = Image.open(frame_path).convert("RGB")
    
    # Crop Storm centered and upscale cleanly to 1920x1080
    # Original is 640x360. Crop y: 15 to 310, x: 70 to 570
    w, h = img.size
    crop_storm = img.crop((40, 10, 600, 310)).resize((1920, 1080), Image.Resampling.LANCZOS)
    
    # Enhance
    enh_contrast = ImageEnhance.Contrast(crop_storm).enhance(1.22)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.24)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.4)
    canvas = enh_sharp.convert("RGBA")
    
    # Letterbox & dark borders
    bar_layer = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bar_layer)
    bdraw.rectangle([(0, 0), (1920, 75)], fill=(0, 0, 0, 255))
    bdraw.rectangle([(0, 990), (1920, 1080)], fill=(0, 0, 0, 255))
    
    for y in range(75, 220):
        alpha = int(220 * (1.0 - (y - 75) / 145.0)**1.5)
        bdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for y in range(860, 990):
        progress = (y - 860) / 130.0
        alpha = int(245 * (progress**1.2))
        bdraw.line([(0, y), (1920, y)], fill=(0, 0, 0, alpha))
        
    for x in range(650):
        alpha = int(200 * (1.0 - x / 650.0)**1.4)
        bdraw.line([(x, 0), (x, 1080)], fill=(0, 0, 0, alpha))
        
    canvas = Image.alpha_composite(canvas, bar_layer)
    
    # Logo
    logo = make_clean_logo_badge(490)
    canvas.paste(logo, (60, 40), logo)
    
    # Typography
    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 115)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 32)

    add_shadow_text(draw, (75, 260), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (80, 380), "TOKYO 2099 SHOWDOWN", f_impact_sub, (255, 215, 60), offset=4)

    # Clean badge bottom right
    badge_w, badge_h = 390, 65
    badge_x, badge_y = 1470, 950
    badge_bg = Image.new("RGBA", (badge_w, badge_h), (12, 16, 24, 230))
    canvas.paste(badge_bg, (badge_x, badge_y), badge_bg)
    
    bdraw2 = ImageDraw.Draw(canvas)
    bdraw2.rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + badge_h)], outline=(255, 215, 60, 255), width=3)
    bdraw2.text((badge_x + 35, badge_y + 14), "STORM GAMEPLAY", font=f_arial_badge, fill=(255, 255, 255))

    out_file = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_Storm_Clean.jpg")
    canvas.convert("RGB").save(out_file, quality=96)
    print("Rendered Storm Clean:", out_file)

if __name__ == "__main__":
    render_wolverine_combat()
    render_storm_tokyo()
