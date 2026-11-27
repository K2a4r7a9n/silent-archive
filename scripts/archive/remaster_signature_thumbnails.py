import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
art_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
thumb_dir = os.path.join(base_dir, "thumbnails")
os.makedirs(thumb_dir, exist_ok=True)

arial_black = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
impact = "/System/Library/Fonts/Supplemental/Impact.ttf"
georgia_bold = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

def draw_clean_text_with_outline(draw, pos, text, font, fill_color, outline_color=(10, 10, 15, 255), outline_w=4, shadow_offset=(4, 4), shadow_color=(0, 0, 0, 230)):
    x, y = pos
    sx, sy = shadow_offset
    # Shadow
    if shadow_offset != (0, 0):
        for dx in range(-outline_w, outline_w + 1):
            for dy in range(-outline_w, outline_w + 1):
                draw.text((x + sx + dx, y + sy + dy), text, font=font, fill=shadow_color)
    # Outline
    for dx in range(-outline_w, outline_w + 1):
        for dy in range(-outline_w, outline_w + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
    # Fill
    draw.text((x, y), text, font=font, fill=fill_color)

def build_little_nightmares_movie():
    raw_path = os.path.join(art_dir, "ln2_full_movie_art_1789430089047.jpg")
    img = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    # Slight grade
    enh_contrast = ImageEnhance.Contrast(img).enhance(1.15)
    enh_sharp = ImageEnhance.Sharpness(enh_contrast).enhance(1.3)
    canvas = enh_sharp.copy()

    # Dark corner vignette for text readability
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for x in range(700):
        alpha = int(190 * (1.0 - x / 700.0)**1.5)
        vdraw.line([(x, 0), (x, 500)], fill=(5, 5, 10, alpha))
    for y in range(950, 1080):
        progress = (y - 950) / 130.0
        alpha = int(220 * (progress**1.2))
        vdraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
    canvas = Image.alpha_composite(canvas, vignette)

    draw = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(georgia_bold if os.path.exists(georgia_bold) else arial_black, 82)
    f_badge = ImageFont.truetype(arial_black, 54)
    f_tag = ImageFont.truetype(arial_black, 32)

    # 1. Elegant Title Top-Left
    draw_clean_text_with_outline(draw, (75, 55), "LITTLE NIGHTMARES II", f_title, (245, 245, 245), outline_w=5)
    
    # 2. Golden Movie Badge
    draw_clean_text_with_outline(draw, (78, 160), "THE COMPLETE MOVIE", f_badge, (255, 210, 60), outline_w=4)

    # 3. Bottom Pill Tag
    badge_w, badge_h = 560, 58
    bx, by = 75, 980
    bg_pill = Image.new("RGBA", (badge_w, badge_h), (12, 14, 20, 220))
    canvas.paste(bg_pill, (bx, by), bg_pill)
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(bx, by), (bx + badge_w, by + badge_h)], outline=(255, 210, 60, 200), width=2)
    bdraw.text((bx + 24, by + 12), "4K 60FPS • NO COMMENTARY", font=f_tag, fill=(255, 255, 255))

    out_path = os.path.join(thumb_dir, "thumb_movie_Little_Nightmares_2_remastered.jpg")
    canvas.convert("RGB").save(out_path, quality=96)
    print("Saved Little Nightmares 2 Movie Remaster:", out_path)
    return out_path

def build_watch_dogs_movie():
    raw_path = os.path.join(art_dir, "wdl_full_movie_art_1789430108811.jpg")
    img = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    enh_contrast = ImageEnhance.Contrast(img).enhance(1.15)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.15)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.3)
    canvas = enh_sharp.copy()

    # Dark corner vignette
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for x in range(700):
        alpha = int(190 * (1.0 - x / 700.0)**1.5)
        vdraw.line([(x, 0), (x, 500)], fill=(5, 5, 10, alpha))
    for y in range(950, 1080):
        progress = (y - 950) / 130.0
        alpha = int(220 * (progress**1.2))
        vdraw.line([(0, y), (1920, y)], fill=(5, 5, 10, alpha))
    canvas = Image.alpha_composite(canvas, vignette)

    draw = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(arial_black, 80)
    f_badge = ImageFont.truetype(arial_black, 52)
    f_tag = ImageFont.truetype(arial_black, 32)

    # 1. Clean Title Top-Left
    draw_clean_text_with_outline(draw, (75, 55), "WATCH DOGS LEGION", f_title, (255, 255, 255), outline_w=5)
    
    # 2. Electric Cyan Movie Badge
    draw_clean_text_with_outline(draw, (78, 155), "THE COMPLETE MOVIE", f_badge, (0, 235, 255), outline_w=4)

    # 3. Bottom Pill Tag
    badge_w, badge_h = 560, 58
    bx, by = 75, 980
    bg_pill = Image.new("RGBA", (badge_w, badge_h), (10, 15, 22, 220))
    canvas.paste(bg_pill, (bx, by), bg_pill)
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rectangle([(bx, by), (bx + badge_w, by + badge_h)], outline=(0, 235, 255, 220), width=2)
    bdraw.text((bx + 24, by + 12), "4K 60FPS • NO COMMENTARY", font=f_tag, fill=(255, 255, 255))

    out_path = os.path.join(thumb_dir, "thumb_movie_Watch_Dogs_Legion_remastered.jpg")
    canvas.convert("RGB").save(out_path, quality=96)
    print("Saved Watch Dogs Legion Movie Remaster:", out_path)
    return out_path

def build_hell_is_us_part1():
    raw_path = os.path.join(art_dir, "hell_part1_art_1789430127875.jpg")
    img = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    enh_contrast = ImageEnhance.Contrast(img).enhance(1.18)
    enh_sharp = ImageEnhance.Sharpness(enh_contrast).enhance(1.3)
    canvas = enh_sharp.copy()

    # Dark corner vignettes
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for x in range(650):
        alpha = int(180 * (1.0 - x / 650.0)**1.5)
        vdraw.line([(x, 0), (x, 450)], fill=(5, 5, 10, alpha))
    # Top-right vignette for subtitle
    for x in range(1250, 1920):
        progress = (x - 1250) / 670.0
        alpha = int(180 * (progress**1.5))
        vdraw.line([(x, 0), (x, 450)], fill=(5, 5, 10, alpha))
    canvas = Image.alpha_composite(canvas, vignette)

    draw = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(arial_black, 86)
    f_part = ImageFont.truetype(impact, 90)
    f_sub = ImageFont.truetype(arial_black, 64)

    # 1. Top-Left: Game Title & Part
    draw_clean_text_with_outline(draw, (75, 50), "HELL IS US", f_title, (255, 255, 255), outline_w=5)
    draw_clean_text_with_outline(draw, (78, 150), "PART 1", f_part, (255, 255, 255), outline_w=5)

    # 2. Top-Right: Monolith Valley in Warm Amber/Gold (matching the monolith runes)
    draw_clean_text_with_outline(draw, (1260, 60), "MONOLITH", f_sub, (255, 210, 60), outline_w=5)
    draw_clean_text_with_outline(draw, (1320, 140), "VALLEY", f_sub, (255, 210, 60), outline_w=5)

    out_path = os.path.join(thumb_dir, "thumb_Hell_Is_Us_Part_1_remastered.jpg")
    canvas.convert("RGB").save(out_path, quality=96)
    print("Saved Hell Is Us Part 1 Remaster:", out_path)
    return out_path

def build_hell_is_us_part2():
    raw_path = os.path.join(art_dir, "hell_part2_art_1789430144520.jpg")
    img = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    enh_contrast = ImageEnhance.Contrast(img).enhance(1.18)
    enh_color = ImageEnhance.Color(enh_contrast).enhance(1.15)
    enh_sharp = ImageEnhance.Sharpness(enh_color).enhance(1.3)
    canvas = enh_sharp.copy()

    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for x in range(650):
        alpha = int(180 * (1.0 - x / 650.0)**1.5)
        vdraw.line([(x, 0), (x, 450)], fill=(5, 5, 10, alpha))
    for x in range(1250, 1920):
        progress = (x - 1250) / 670.0
        alpha = int(180 * (progress**1.5))
        vdraw.line([(x, 0), (x, 450)], fill=(5, 5, 10, alpha))
    canvas = Image.alpha_composite(canvas, vignette)

    draw = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(arial_black, 86)
    f_part = ImageFont.truetype(impact, 90)
    f_sub = ImageFont.truetype(arial_black, 64)

    # 1. Top-Left: Game Title & Part
    draw_clean_text_with_outline(draw, (75, 50), "HELL IS US", f_title, (255, 255, 255), outline_w=5)
    draw_clean_text_with_outline(draw, (78, 150), "PART 2", f_part, (255, 255, 255), outline_w=5)

    # 2. Top-Right: Calamity Combat in Warm Amber/Gold
    draw_clean_text_with_outline(draw, (1260, 60), "CALAMITY", f_sub, (255, 210, 60), outline_w=5)
    draw_clean_text_with_outline(draw, (1300, 140), "COMBAT", f_sub, (255, 210, 60), outline_w=5)

    out_path = os.path.join(thumb_dir, "thumb_Hell_Is_Us_Part_2_remastered.jpg")
    canvas.convert("RGB").save(out_path, quality=96)
    print("Saved Hell Is Us Part 2 Remaster:", out_path)
    return out_path

if __name__ == "__main__":
    build_little_nightmares_movie()
    build_watch_dogs_movie()
    build_hell_is_us_part1()
    build_hell_is_us_part2()
