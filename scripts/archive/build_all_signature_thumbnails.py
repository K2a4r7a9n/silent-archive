#!/usr/bin/env python3
import os
import sys
import json
import shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def make_cyan_glowing_title(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 80
    w = tw + pad * 2
    h = th + pad * 2
    
    # Wide cyan glow
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=(0, 220, 255, 240), font=font, stroke_width=24, stroke_fill=(0, 180, 240, 200))
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=18))
    
    # Intense core glow
    glow_intense = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_intense)
    gd_int.text((pad, pad), text, fill=(200, 250, 255, 255), font=font, stroke_width=10, stroke_fill=(0, 200, 255, 240))
    blur_int = glow_intense.filter(ImageFilter.GaussianBlur(radius=6))
    
    # Shadow
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 5, pad + 5), text, fill=(0, 0, 0, 250), font=font, stroke_width=10, stroke_fill=(0, 0, 0, 250))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    
    # White core
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 100, 150, 255))
    
    result = Image.alpha_composite(blur_shadow, blur_wide)
    result = Image.alpha_composite(result, blur_int)
    result = Image.alpha_composite(result, core)
    return result

def make_clean_white_part_text(text, font):
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(canvas)
    
    # Drop shadow
    cd.text((pad + 4, pad + 4), text, fill=(0, 0, 0, 250), font=font, stroke_width=8, stroke_fill=(0, 0, 0, 250))
    # White fill with dark outline
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=5, stroke_fill=(15, 15, 15, 255))
    
    return canvas, tw, th, pad

def generate_afk_signature_thumbnail(part_num, title_text, bg_file, output_path):
    target_w, target_h = 1920, 1080
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    if os.path.exists(bg_file):
        img = Image.open(bg_file).convert("RGBA")
    else:
        img = Image.new("RGBA", (target_w, target_h), (15, 20, 30, 255))

    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.20)
    img = ImageEnhance.Color(img).enhance(1.25)
    img = ImageEnhance.Sharpness(img).enhance(1.25)

    # Dark Torn Vignette Edge Frame (matching AFK Part 2)
    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    v_draw = ImageDraw.Draw(vignette)
    
    # Left edge shadow
    v_draw.polygon([(0, 0), (550, 0), (450, 1080), (0, 1080)], fill=(0, 0, 0, 110))
    # Right edge shadow
    v_draw.polygon([(1350, 0), (1920, 0), (1920, 1080), (1450, 1080)], fill=(0, 0, 0, 110))
    
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=25))
    img = Image.alpha_composite(img, vignette)

    # 1. Top-Left Official AFK Journey Logo
    logo_path = os.path.join(base_dir, "afk_logo_official.png")
    logo_x = 55
    logo_y = 35
    logo_w = 420
    
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_h = int(logo.height * (logo_w / logo.width))
        logo = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
        
        logo_shadow = Image.new("RGBA", (logo_w + 10, logo_h + 10), (0, 0, 0, 0))
        ls_draw = ImageDraw.Draw(logo_shadow)
        ls_draw.bitmap((3, 3), logo, fill=(0, 0, 0, 230))
        
        img.paste(logo_shadow, (logo_x - 3, logo_y - 3), logo_shadow)
        img.paste(logo, (logo_x, logo_y), logo)
    else:
        logo_h = 160

    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
        
    try:
        font_part = ImageFont.truetype(bebas_font, 96)
        font_title = ImageFont.truetype(bebas_font, 140)
    except Exception:
        font_part = font_title = ImageFont.load_default()

    # 2. Bold Clean White PART X Text under logo
    part_text = f"PART {part_num}"
    white_part_comp, tw, th, pad = make_clean_white_part_text(part_text, font_part)
    img.paste(white_part_comp, (logo_x + 10, logo_y + logo_h + 5), white_part_comp)

    # 3. Top-Right Cyan Glowing Title Card
    cyan_title_comp = make_cyan_glowing_title(title_text.upper(), font_title)
    img.paste(cyan_title_comp, (1000, 15), cyan_title_comp)

    # UnsharpMask filter & 99% JPEG quality
    img_sharp = img.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=2))
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img_sharp.save(output_path, "JPEG", quality=99)
    print(f"Generated AFK Part {part_num} Signature Thumbnail at: {output_path}")
    return output_path

def generate_general_signature_thumbnail(game_title, sub_title, is_comp, bg_file, output_path):
    target_w, target_h = 1920, 1080
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    if os.path.exists(bg_file):
        img = Image.open(bg_file).convert("RGBA")
    else:
        img = Image.new("RGBA", (target_w, target_h), (15, 20, 30, 255))

    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.25)
    img = ImageEnhance.Color(img).enhance(1.30)
    img = ImageEnhance.Sharpness(img).enhance(1.25)

    vignette = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    v_draw = ImageDraw.Draw(vignette)
    v_draw.polygon([(0, 0), (600, 0), (480, 1080), (0, 1080)], fill=(0, 0, 0, 120))
    v_draw.polygon([(1300, 0), (1920, 0), (1920, 1080), (1400, 1080)], fill=(0, 0, 0, 120))
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=30))
    img = Image.alpha_composite(img, vignette)

    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
        
    try:
        font_part = ImageFont.truetype(bebas_font, 96)
        font_title = ImageFont.truetype(bebas_font, 130)
    except Exception:
        font_part = font_title = ImageFont.load_default()

    # Top-Left Game Logo Text
    logo_x = 55
    logo_y = 35
    logo_img = make_cyan_glowing_title(game_title.upper(), font_part)
    logo_h = logo_img.height // 2
    img.paste(logo_img, (logo_x - 40, logo_y - 40), logo_img)

    # Subtitle Badge (FULL MOVIE or PART 1)
    badge_text = "FULL MOVIE" if is_comp else "PART 1"
    white_part_comp, tw, th, pad = make_clean_white_part_text(badge_text, font_part)
    img.paste(white_part_comp, (logo_x + 10, logo_y + logo_h + 5), white_part_comp)

    # Top-Right Title Overlay
    cyan_title_comp = make_cyan_glowing_title(sub_title.upper(), font_title)
    img.paste(cyan_title_comp, (950, 15), cyan_title_comp)

    img_sharp = img.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=2))
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img_sharp.save(output_path, "JPEG", quality=99)
    print(f"Generated General Signature Thumbnail at: {output_path}")
    return output_path

def build_all_thumbnails():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    thumb_dir = os.path.join(base_dir, "thumbnails")
    os.makedirs(thumb_dir, exist_ok=True)
    
    # 2D cell-shaded character artwork background matching AFK Part 2
    afk_char_bg = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part3_character_bg_1788971190340.jpg"

    afk_items = [
        (3, "CELESTIAL REALM", "thumb_variant_A_AFK_Journey_Part_3.jpg"),
        (4, "ASHEN CRATER", "thumb_variant_A_AFK_Journey_Part_4.jpg"),
        (5, "HIGH TOWER", "thumb_variant_A_AFK_Journey_Part_5.jpg"),
        (6, "MYSTIC RUINS", "thumb_variant_A_AFK_Journey_Part_6.jpg"),
        (7, "SUPREME ASCENSION", "thumb_variant_A_AFK_Journey_Part_7.jpg")
    ]

    for part_num, title, filename in afk_items:
        out_path = os.path.join(thumb_dir, filename)
        generate_afk_signature_thumbnail(part_num, title, afk_char_bg, out_path)
        # Also copy to variant B
        b_path = os.path.join(thumb_dir, filename.replace("variant_A", "variant_B"))
        shutil.copy(out_path, b_path)

    # General & Movie Thumbnails
    general_items = [
        ("Hell Is Us", "MONOLITH VALLEY", False, "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/hell_part1_concept_bg_1788970811357.jpg", "thumb_variant_A_Hell_Is_Us_Part_1.jpg"),
        ("Click The Button", "FULL GAME PLAYTHROUGH", True, "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/click_comp_concept_bg_1788970832007.jpg", "thumb_movie_Click_The_Button.jpg"),
        ("Little Nightmares 2", "FULL GAME PLAYTHROUGH", True, "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/ln2_comp_concept_bg_1788970850181.jpg", "thumb_movie_Little_Nightmares_2.jpg"),
        ("Watch Dogs Legion", "FULL GAME PLAYTHROUGH", True, "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/wdl_comp_concept_bg_1788970882170.jpg", "thumb_movie_Watch_Dogs_Legion.jpg")
    ]

    for g_title, s_title, is_comp, bg, filename in general_items:
        out_path = os.path.join(thumb_dir, filename)
        generate_general_signature_thumbnail(g_title, s_title, is_comp, bg, out_path)
        if "variant_A" in filename:
            b_path = os.path.join(thumb_dir, filename.replace("variant_A", "variant_B"))
            shutil.copy(out_path, b_path)

    print("\n==========================================")
    print("SUCCESS: All 9 Master Signature Thumbnails Rendered!")
    print("==========================================")

if __name__ == "__main__":
    build_all_thumbnails()
