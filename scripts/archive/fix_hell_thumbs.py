import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

base_dir = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
art_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
thumb_dir = os.path.join(base_dir, "thumbnails")

arial_black = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
impact = "/System/Library/Fonts/Supplemental/Impact.ttf"

def draw_clean_text_with_outline(draw, pos, text, font, fill_color, outline_color=(10, 10, 15, 255), outline_w=4, shadow_offset=(4, 4), shadow_color=(0, 0, 0, 230)):
    x, y = pos
    sx, sy = shadow_offset
    if shadow_offset != (0, 0):
        for dx in range(-outline_w, outline_w + 1):
            for dy in range(-outline_w, outline_w + 1):
                draw.text((x + sx + dx, y + sy + dy), text, font=font, fill=shadow_color)
    for dx in range(-outline_w, outline_w + 1):
        for dy in range(-outline_w, outline_w + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
    draw.text((x, y), text, font=font, fill=fill_color)

def render_hell(part_num, subtitle, art_filename, out_filename):
    raw_path = os.path.join(art_dir, art_filename)
    img = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    
    enh_contrast = ImageEnhance.Contrast(img).enhance(1.18)
    enh_sharp = ImageEnhance.Sharpness(enh_contrast).enhance(1.3)
    canvas = enh_sharp.copy()

    # Left vignette only so the art on the center and right breathes completely free
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    for x in range(750):
        alpha = int(210 * (1.0 - x / 750.0)**1.5)
        vdraw.line([(x, 0), (x, 500)], fill=(5, 5, 10, alpha))
    canvas = Image.alpha_composite(canvas, vignette)

    draw = ImageDraw.Draw(canvas)
    f_title = ImageFont.truetype(arial_black, 86)
    f_part = ImageFont.truetype(arial_black, 58)
    f_sub = ImageFont.truetype(arial_black, 48)

    # Clean left hierarchy matching AFK Part 2 style
    # 1. Game Title
    draw_clean_text_with_outline(draw, (75, 55), "HELL IS US", f_title, (255, 255, 255), outline_w=5)
    # 2. Part Number
    draw_clean_text_with_outline(draw, (78, 160), f"PART {part_num}", f_part, (255, 255, 255), outline_w=4)
    # 3. Subtitle in warm amber gold matching rune monoliths
    draw_clean_text_with_outline(draw, (80, 235), subtitle.upper(), f_sub, (255, 210, 60), outline_w=4)

    out_path = os.path.join(thumb_dir, out_filename)
    canvas.convert("RGB").save(out_path, quality=96)
    print("Saved:", out_path)
    return out_path

render_hell(1, "Monolith Valley", "hell_part1_art_1789430127875.jpg", "thumb_Hell_Is_Us_Part_1_remastered.jpg")
render_hell(2, "Calamity Combat", "hell_part2_art_1789430144520.jpg", "thumb_Hell_Is_Us_Part_2_remastered.jpg")
