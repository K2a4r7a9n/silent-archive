import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
impact_path = "/System/Library/Fonts/Supplemental/Impact.ttf"
arial_black_path = "/System/Library/Fonts/Supplemental/Arial Black.ttf"

def make_clean_logo_badge(target_width=520):
    # Load extracted logo
    logo_raw = Image.open(os.path.join(base_dir, "thumbnails/marvel_rivals_logo_extracted.png")).convert("RGBA")
    
    # We want a smooth radial alpha mask so the outer background fades to 0 smoothly
    w, h = logo_raw.size
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    # Draw an ellipse filling the logo with smooth margin
    mdraw.ellipse([(15, 15), (w - 15, h - 15)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(18))
    
    logo_clean = logo_raw.copy()
    logo_clean.putalpha(mask)
    
    # Resize to target
    target_h = int(h * (target_width / w))
    return logo_clean.resize((target_width, target_h), Image.Resampling.LANCZOS)

def inpaint_crosshair(img):
    # Inpaint the center crosshair circle around x=998, y=500
    # The ground underneath is asphalt/road paving
    arr = np.array(img)
    # Target region: y: 470 to 535, x: 970 to 1030
    # Replace with clean pavement patch from y: 470 to 535, x: 910 to 970
    patch = arr[470:535, 910:970, :]
    arr[470:535, 970:1030, :] = patch
    
    # Also clean the red directional chevron at x: 1040 to 1100, y: 490 to 590
    chevron_patch = arr[490:590, 890:950, :]
    arr[490:590, 1040:1100, :] = chevron_patch
    
    return Image.fromarray(arr)

def add_shadow_text(draw, pos, text, font, fill_color, shadow_color=(0, 0, 0, 255), offset=4):
    x, y = pos
    for dx in range(-offset, offset + 1):
        for dy in range(-offset, offset + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=shadow_color)
    draw.text((x, y), text, font=font, fill=fill_color)

def build_wolverine_action():
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_002_131s.jpg")
    raw_img = Image.open(frame_path).convert("RGB")
    
    # Clean in-game reticles
    cleaned = inpaint_crosshair(raw_img)
    
    # Color grading: High dynamic range look
    enh_contrast = ImageEnhance.Contrast(cleaned).enhance(1.25)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.22)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.4)
    canvas = enh_sharp.convert("RGBA")

    # Cinematic Widescreen Letterbox + Atmospheric Vignette
    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    
    # Top subtle dark gradient
    for y in range(260):
        alpha = int(220 * (1.0 - y / 260.0)**1.6)
        odraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
        
    # Bottom HUD gradient (cleanly covers health bars & cooldowns)
    for y in range(860, 1080):
        progress = (y - 860) / 220.0
        alpha = int(245 * (progress**1.2))
        odraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
        
    # Left vignette behind typography
    for x in range(650):
        alpha = int(190 * (1.0 - x / 650.0)**1.5)
        odraw.line([(x, 0), (x, 1080)], fill=(5, 5, 10, alpha))

    canvas = Image.alpha_composite(canvas, overlay)

    # Marvel Rivals Logo
    logo = make_clean_logo_badge(520)
    canvas.paste(logo, (50, 40), logo)

    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 115)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 34)

    # Clean Typography
    add_shadow_text(draw, (65, 275), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (70, 395), "6v6 COMPETITIVE MATCH", f_impact_sub, (0, 230, 255), offset=4)

    # Clean character highlight badge bottom right
    badge_w, badge_h = 490, 70
    badge_x, badge_y = 1380, 960
    badge_overlay = Image.new("RGBA", (badge_w, badge_h), (10, 15, 25, 230))
    canvas.paste(badge_overlay, (badge_x, badge_y), badge_overlay)
    
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + badge_h)], outline=(0, 230, 255, 255), width=3)
    bdraw.text((badge_x + 25, badge_y + 15), "PUNISHER vs WOLVERINE", font=f_arial_badge, fill=(255, 255, 255))

    out_file = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_Wolverine_Combat.jpg")
    canvas.convert("RGB").save(out_file, quality=96)
    print("Saved:", out_file)

def build_punisher_showcase():
    # Frame 1: Frank Castle high-res character portrait from frame_001_65s.jpg
    frame_path = os.path.join(base_dir, "Unprocessed videos/keyframes/Marvel_Rivals_Part_2/frame_001_65s.jpg")
    raw_img = Image.open(frame_path).convert("RGBA")
    
    # We want Frank Castle prominent on the right side
    # Crop and shift so Frank is hero-sized on the right 60% of the screen
    w, h = raw_img.size
    # Crop: x from 200 to 1700, y from 60 to 1060
    cropped = raw_img.crop((200, 60, 1700, 1060)).resize((1920, 1080), Image.Resampling.LANCZOS)
    
    # Inpaint the central text box:
    # "AMMO OVERLOAD" text box is located roughly at x: 600 to 1300, y: 550 to 760
    # In the actual scene, behind it is Frank's tactical vest / belt.
    # But notice: in frame_00_50_30.jpg from Part 1, we have Frank Castle in the BLOOD HUNT menu completely unobstructed!
    # Let us check if we can composite or use the clean character model!
    
    enh_contrast = ImageEnhance.Contrast(cropped).enhance(1.22)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.18)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.4)
    canvas = enh_sharp.copy()

    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    
    for y in range(280):
        alpha = int(225 * (1.0 - y / 280.0)**1.6)
        odraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
        
    for y in range(840, 1080):
        progress = (y - 840) / 240.0
        alpha = int(245 * (progress**1.2))
        odraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
        
    for x in range(700):
        alpha = int(210 * (1.0 - x / 700.0)**1.5)
        odraw.line([(x, 0), (x, 1080)], fill=(5, 5, 10, alpha))

    canvas = Image.alpha_composite(canvas, overlay)

    logo = make_clean_logo_badge(520)
    canvas.paste(logo, (50, 40), logo)

    draw = ImageDraw.Draw(canvas)
    f_impact_huge = ImageFont.truetype(impact_path, 115)
    f_impact_sub = ImageFont.truetype(impact_path, 52)
    f_arial_badge = ImageFont.truetype(arial_black_path, 34)

    add_shadow_text(draw, (65, 275), "PART 1", f_impact_huge, (255, 255, 255), offset=6)
    add_shadow_text(draw, (70, 395), "FRANK CASTLE / THE PUNISHER", f_impact_sub, (255, 205, 50), offset=4)

    out_file = os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_Punisher_Hero.jpg")
    canvas.convert("RGB").save(out_file, quality=96)
    print("Saved:", out_file)

if __name__ == "__main__":
    build_wolverine_action()
    build_punisher_showcase()
