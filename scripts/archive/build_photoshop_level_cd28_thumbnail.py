#!/usr/bin/env python3
import os
import glob
import random
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_photoshop_fiery_title(text, font):
    # AAA PlayStation style title card: Bebas Neue with fiery gold/amber halo & crisp drop shadow
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 80
    w = tw + pad * 2
    h = th + pad * 2
    
    # 1. Broad Warm Amber Ambient Glow
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=(255, 140, 20, 220), font=font, stroke_width=24, stroke_fill=(255, 110, 10, 190))
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=15))
    
    # 2. Medium Intense Fiery Gold Glow
    glow_intense = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_intense)
    gd_int.text((pad, pad), text, fill=(255, 195, 45, 245), font=font, stroke_width=10, stroke_fill=(255, 165, 25, 230))
    blur_int = glow_intense.filter(ImageFilter.GaussianBlur(radius=5))
    
    # 3. Deep Black Drop Shadow
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 6, pad + 6), text, fill=(0, 0, 0, 250), font=font, stroke_width=10, stroke_fill=(0, 0, 0, 250))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    
    # 4. Crisp Pure White Core Text with dark bronze outline
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=4, stroke_fill=(50, 15, 10, 255))
    
    result = Image.alpha_composite(blur_shadow, blur_wide)
    result = Image.alpha_composite(result, blur_int)
    result = Image.alpha_composite(result, core)
    return result

def add_glowing_embers_right_only(img):
    # Scatter subtle glowing ember sparks strictly around right side (away from logo)
    draw = ImageDraw.Draw(img)
    w, h = img.size
    random.seed(42)
    
    for _ in range(50):
        x = random.randint(w - 550, w - 20)
        y = random.randint(60, h - 60)
        
        radius = random.randint(2, 5)
        alpha = random.randint(140, 230)
        color = random.choice([
            (255, 140, 30, alpha),
            (255, 190, 50, alpha),
            (255, 90, 20, alpha)
        ])
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color)

def add_sword_clash_lens_flare(img, center_x, center_y):
    # Explosive sword clash spark flare at impact center
    flare = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(flare)
    
    # Outer golden glare
    for r in range(120, 0, -10):
        alpha = int((1.0 - r / 120) ** 2 * 120)
        draw.ellipse([center_x - r, center_y - r, center_x + r, center_y + r], fill=(255, 180, 50, alpha))
        
    # Inner white core spark
    for r in range(45, 0, -5):
        alpha = int((1.0 - r / 45) * 230)
        draw.ellipse([center_x - r, center_y - r, center_x + r, center_y + r], fill=(255, 255, 240, alpha))
        
    # Cross flare rays
    for angle_offset in [0, 45, 90, 135]:
        draw.line([center_x - 140, center_y, center_x + 140, center_y], fill=(255, 240, 180, 160), width=4)
        draw.line([center_x, center_y - 140, center_x, center_y + 140], fill=(255, 240, 180, 160), width=4)

    flare = flare.filter(ImageFilter.GaussianBlur(radius=6))
    return Image.alpha_composite(img, flare)

def make_clean_gold_part_text(text, font):
    # PURE METALLIC 3D GOLD (ZERO GLOW, ZERO BLUR)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 10
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(canvas)
    
    # Crisp 2px offset black drop shadow (sharp, no blur)
    cd.text((pad + 3, pad + 3), text, fill=(0, 0, 0, 255), font=font, stroke_width=4, stroke_fill=(0, 0, 0, 255))
    
    # Metallic Chiseled Gold Body matching Crimson Desert logo
    # Dark bronze chiseled stroke
    cd.text((pad, pad), text, fill=(245, 215, 115, 255), font=font, stroke_width=3, stroke_fill=(65, 45, 12, 255))
    # Bright top golden highlight
    cd.text((pad, pad - 1), text, fill=(255, 240, 175, 255), font=font, stroke_width=1, stroke_fill=(120, 85, 25, 255))
    
    return canvas, tw, th, pad

def generate_photoshop_grade_cd28():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Epic 4K Action Background
    bg_file = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/cd28_epic_gameplay_bg_1788837169538.jpg"
    bg = Image.open(bg_file).convert("RGBA")
    # Cleanly crop top 130px off raw image to eliminate line artifact
    bg = bg.crop((0, 130, bg.width, bg.height))
    
    # Target 1080p
    target_w, target_h = 1920, 1080
    bg = bg.resize((target_w, target_h), Image.Resampling.LANCZOS)
    
    # AAA Color Grading (Slight contrast boost + rich color vibrance + sharp character edges)
    bg = ImageEnhance.Contrast(bg).enhance(1.18)
    bg = ImageEnhance.Color(bg).enhance(1.22)
    bg = ImageEnhance.Sharpness(bg).enhance(1.30)
    
    # Add cinematic sword clash glare burst at impact point
    bg = add_sword_clash_lens_flare(bg, center_x=1075, center_y=420)
    
    # Soft dark vignette top-right ONLY (for title text legibility) - ZERO shadow on top-left
    title_shadow = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    ts_draw = ImageDraw.Draw(title_shadow)
    ts_draw.ellipse([900, -120, 2000, 320], fill=(0, 0, 0, 150))
    title_shadow = title_shadow.filter(ImageFilter.GaussianBlur(radius=45))
    bg = Image.alpha_composite(bg, title_shadow)
    
    # Add glowing embers (right side only)
    add_glowing_embers_right_only(bg)
    
    # Logo placement
    logo_x = 55
    logo_y = 35
    logo_w = 440
    logo_h = 140
    
    # Official High-Res Crimson Desert Logo (clean 3D gold)
    logo_path = os.path.join(base_dir, "official_cd_logo.png")
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_h = int(logo.height * (logo_w / logo.width))
        logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
        
        # Sharp 2px offset drop shadow under logo (no blur glow)
        logo_shadow = Image.new("RGBA", (logo_w + 10, logo_h + 10), (0, 0, 0, 0))
        ls_draw = ImageDraw.Draw(logo_shadow)
        ls_draw.bitmap((3, 3), logo, fill=(0, 0, 0, 230))
        
        bg.paste(logo_shadow, (logo_x - 3, logo_y - 3), logo_shadow)
        bg.paste(logo, (logo_x, logo_y), logo)
        
    # Fonts
    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    cinzel_font = os.path.join(base_dir, "Cinzel.ttf")
    
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    if not os.path.exists(cinzel_font):
        cinzel_font = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
        
    try:
        font_part = ImageFont.truetype(cinzel_font, 62)
        font_title = ImageFont.truetype(bebas_font, 140)
    except Exception:
        font_part = font_title = ImageFont.load_default()

    # PART 28: CLEAN METALLIC GOLD (ZERO GLOW, CENTERED DIRECTLY UNDER DESERT)
    part_text = "PART 28"
    gold_part_comp, tw, th, pad = make_clean_gold_part_text(part_text, font_part)
    
    # Math: Logo center X = logo_x + (logo_w / 2) = 55 + 220 = 275
    # Text center X = part_x + pad + (tw / 2) = 275
    # Therefore part_x = 275 - (tw / 2) - pad
    logo_center_x = logo_x + (logo_w / 2)
    part_x = int(logo_center_x - (tw / 2) - pad)
    part_y = logo_y + logo_h + 8
    
    bg.paste(gold_part_comp, (part_x, part_y), gold_part_comp)

    # Fiery Gold/Amber Bebas Neue Title Overlay: HIGH PASS BOSS
    title_text = "HIGH PASS BOSS"
    fiery_title_comp = make_photoshop_fiery_title(title_text, font_title)
    bg.paste(fiery_title_comp, (980, 15), fiery_title_comp)

    # Apply UnsharpMask to ensure ultra-crisp edges even after YouTube's image compression
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=2))

    out_jpg = os.path.join(base_dir, "thumbnails/Crimson_Desert_part_28_photoshop_grade.jpg")
    os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
    bg_sharp.save(out_jpg, "JPEG", quality=99)
    print("Masterpiece thumbnail generated at:", out_jpg)
    return out_jpg

if __name__ == "__main__":
    generate_photoshop_grade_cd28()
