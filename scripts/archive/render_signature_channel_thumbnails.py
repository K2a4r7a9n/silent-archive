#!/usr/bin/env python3
import os
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
ART_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
os.makedirs(THUMB_DIR, exist_ok=True)

BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
CINZEL_FONT = os.path.join(BASE_DIR, "Cinzel.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
if not os.path.exists(CINZEL_FONT):
    CINZEL_FONT = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

def make_glowing_bebas_title(text, size=125, color_theme="cyan"):
    font = ImageFont.truetype(BEBAS_FONT, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad = 70
    w = tw + pad * 2
    h = th + pad * 2
    
    if color_theme == "gold":
        glow_ambient = (255, 150, 20, 210)
        glow_core = (255, 210, 60, 240)
        core_stroke = (50, 20, 5, 255)
    elif color_theme == "purple":
        glow_ambient = (180, 80, 255, 200)
        glow_core = (220, 160, 255, 240)
        core_stroke = (30, 10, 45, 255)
    elif color_theme == "flame":
        glow_ambient = (255, 80, 20, 220)
        glow_core = (255, 180, 50, 240)
        core_stroke = (60, 15, 5, 255)
    else:  # cyan
        glow_ambient = (0, 210, 255, 200)
        glow_core = (170, 245, 255, 240)
        core_stroke = (10, 40, 50, 255)
        
    glow_wide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_wide = ImageDraw.Draw(glow_wide)
    gd_wide.text((pad, pad), text, fill=glow_ambient, font=font, stroke_width=20, stroke_fill=glow_ambient)
    blur_wide = glow_wide.filter(ImageFilter.GaussianBlur(radius=14))
    
    glow_int = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd_int = ImageDraw.Draw(glow_int)
    gd_int.text((pad, pad), text, fill=glow_core, font=font, stroke_width=8, stroke_fill=glow_core)
    blur_int = glow_int.filter(ImageFilter.GaussianBlur(radius=4))
    
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((pad + 5, pad + 5), text, fill=(0, 0, 0, 240), font=font, stroke_width=6, stroke_fill=(0, 0, 0, 240))
    blur_shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3))
    
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    cd.text((pad, pad), text, fill=(255, 255, 255, 255), font=font, stroke_width=3, stroke_fill=core_stroke)
    
    comp = Image.alpha_composite(blur_shadow, blur_wide)
    comp = Image.alpha_composite(comp, blur_int)
    comp = Image.alpha_composite(comp, core)
    return comp, tw, th, pad

def make_chiseled_gold_badge(text, size=65, font_path=CINZEL_FONT):
    font = ImageFont.truetype(font_path, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=4, stroke_fill=(0, 0, 0, 240))
    draw.text((pad, pad), text, font=font, fill=(245, 215, 115, 255), stroke_width=3, stroke_fill=(65, 45, 12, 255))
    draw.text((pad, pad - 1), text, font=font, fill=(255, 245, 190, 255), stroke_width=1, stroke_fill=(120, 85, 25, 255))
    return canvas, tw, th, pad

def make_crisp_white_badge(text, size=68, font_path=BEBAS_FONT):
    font = ImageFont.truetype(font_path, size)
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = 20
    w = tw + pad * 2
    h = th + pad * 2
    
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad + 4, pad + 4), text, font=font, fill=(0, 0, 0, 240), stroke_width=5, stroke_fill=(0, 0, 0, 240))
    draw.text((pad, pad), text, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(20, 20, 25, 255))
    return canvas, tw, th, pad

def render_little_nightmares_movie():
    raw_path = os.path.join(ART_DIR, "ln2_full_movie_art_1789430089047.jpg")
    bg = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.16)
    bg = ImageEnhance.Color(bg).enhance(1.10)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-100, -100, 850, 350], fill=(0, 0, 0, 150))
    vdraw.ellipse([1200, -100, 2100, 350], fill=(0, 0, 0, 150))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    f_title = ImageFont.truetype(CINZEL_FONT, 78)
    t_comp = Image.new("RGBA", (1100, 140), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "LITTLE NIGHTMARES II", font=f_title, fill=(0, 0, 0, 230), stroke_width=5, stroke_fill=(0, 0, 0, 230))
    td.text((10, 10), "LITTLE NIGHTMARES II", font=f_title, fill=(245, 245, 245, 255), stroke_width=2, stroke_fill=(30, 30, 40, 255))
    bg.paste(t_comp, (55, 45), t_comp)
    
    movie_badge, tw, th, pad = make_chiseled_gold_badge("THE COMPLETE MOVIE", size=54, font_path=CINZEL_FONT)
    bg.paste(movie_badge, (55 - pad + 10, 45 + 105), movie_badge)
    
    sub_comp, tw, th, pad = make_glowing_bebas_title("THE PALE CITY", size=125, color_theme="purple")
    bg.paste(sub_comp, (1870 - tw - pad*2, 35), sub_comp)
    
    out_path = os.path.join(THUMB_DIR, "thumb_movie_Little_Nightmares_2_signature.jpg")
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=99)
    print("✅ Rendered Little Nightmares 2 Signature Thumbnail:", out_path)
    return out_path

def render_watch_dogs_movie():
    raw_path = os.path.join(ART_DIR, "wdl_full_movie_art_1789430108811.jpg")
    bg = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.18)
    bg = ImageEnhance.Color(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-100, -100, 750, 350], fill=(0, 0, 0, 150))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    f_title = ImageFont.truetype(BEBAS_FONT, 95)
    t_comp = Image.new("RGBA", (850, 150), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "WATCH DOGS: LEGION", font=f_title, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "WATCH DOGS: LEGION", font=f_title, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(20, 20, 30, 255))
    bg.paste(t_comp, (55, 40), t_comp)
    
    movie_badge, tw, th, pad = make_glowing_bebas_title("THE COMPLETE MOVIE", size=65, color_theme="cyan")
    bg.paste(movie_badge, (55 - pad + 10, 40 + 105), movie_badge)
    
    sub_comp, tw, th, pad = make_glowing_bebas_title("LONDON RESISTANCE", size=115, color_theme="cyan")
    bg.paste(sub_comp, (55 - pad + 10, 920 - pad), sub_comp)
    
    out_path = os.path.join(THUMB_DIR, "thumb_movie_Watch_Dogs_Legion_signature.jpg")
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=99)
    print("✅ Rendered Watch Dogs Legion Signature Thumbnail:", out_path)
    return out_path

def render_hell_is_us(part_num, subtitle, art_filename, out_filename):
    raw_path = os.path.join(ART_DIR, art_filename)
    bg = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.18)
    bg = ImageEnhance.Color(bg).enhance(1.12)
    bg = ImageEnhance.Sharpness(bg).enhance(1.30)
    
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-100, -100, 650, 320], fill=(0, 0, 0, 150))
    vdraw.ellipse([1100, -100, 2100, 320], fill=(0, 0, 0, 150))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    f_title = ImageFont.truetype(CINZEL_FONT, 82)
    t_comp = Image.new("RGBA", (700, 130), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "HELL IS US", font=f_title, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "HELL IS US", font=f_title, fill=(245, 240, 235, 255), stroke_width=2, stroke_fill=(40, 30, 25, 255))
    bg.paste(t_comp, (65, 45), t_comp)
    
    part_comp, tw, th, pad = make_chiseled_gold_badge(f"PART {part_num}", size=62, font_path=CINZEL_FONT)
    bg.paste(part_comp, (65 - pad + 10, 45 + 95), part_comp)
    
    sub_comp, tw, th, pad = make_glowing_bebas_title(subtitle.upper(), size=125, color_theme="gold")
    bg.paste(sub_comp, (1860 - tw - pad*2, 40), sub_comp)
    
    out_path = os.path.join(THUMB_DIR, out_filename)
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=99)
    print(f"✅ Rendered Hell Is Us Part {part_num} Signature Thumbnail:", out_path)
    return out_path

def render_witcher_3():
    raw_path = os.path.join(ART_DIR, "witcher_part1_art_1789428785882.jpg")
    bg = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.15)
    bg = ImageEnhance.Sharpness(bg).enhance(1.25)
    
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-80, -80, 750, 320], fill=(0, 0, 0, 160))
    vdraw.ellipse([1100, -80, 2100, 320], fill=(0, 0, 0, 160))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    f_w = ImageFont.truetype(CINZEL_FONT, 76)
    t_comp = Image.new("RGBA", (800, 140), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "THE WITCHER III", font=f_w, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "THE WITCHER III", font=f_w, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(40, 20, 20, 255))
    bg.paste(t_comp, (65, 45), t_comp)
    
    part_comp, tw, th, pad = make_chiseled_gold_badge("PART 1", size=60, font_path=CINZEL_FONT)
    bg.paste(part_comp, (65 - pad + 10, 45 + 95), part_comp)
    
    sub_comp, tw, th, pad = make_glowing_bebas_title("WHITE ORCHARD", size=130, color_theme="flame")
    bg.paste(sub_comp, (1860 - tw - pad*2, 40), sub_comp)
    
    out_path = os.path.join(THUMB_DIR, "thumb_The_Witcher_3_Part_1_signature.jpg")
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=99)
    print("✅ Rendered The Witcher 3 Part 1 Signature Thumbnail:", out_path)
    return out_path

def render_two_point_hospital(part_num, subtitle, art_filename, out_filename):
    raw_path = os.path.join(ART_DIR, art_filename)
    bg = Image.open(raw_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    bg = ImageEnhance.Contrast(bg).enhance(1.10)
    bg = ImageEnhance.Color(bg).enhance(1.12)
    bg = ImageEnhance.Sharpness(bg).enhance(1.20)
    
    vignette = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse([-80, -80, 850, 320], fill=(0, 0, 0, 150))
    vdraw.ellipse([1000, -80, 2100, 320], fill=(0, 0, 0, 150))
    vignette = vignette.filter(ImageFilter.GaussianBlur(35))
    bg = Image.alpha_composite(bg, vignette)
    
    f_tph = ImageFont.truetype(BEBAS_FONT, 95)
    t_comp = Image.new("RGBA", (850, 140), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_comp)
    td.text((14, 14), "TWO-POINT HOSPITAL", font=f_tph, fill=(0, 0, 0, 240), stroke_width=6, stroke_fill=(0, 0, 0, 240))
    td.text((10, 10), "TWO-POINT HOSPITAL", font=f_tph, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(15, 60, 80, 255))
    bg.paste(t_comp, (65, 45), t_comp)
    
    part_comp, tw, th, pad = make_crisp_white_badge(f"PART {part_num}", size=70, font_path=BEBAS_FONT)
    bg.paste(part_comp, (65 - pad + 10, 45 + 105), part_comp)
    
    sub_comp, tw, th, pad = make_glowing_bebas_title(subtitle.upper(), size=120, color_theme="cyan")
    bg.paste(sub_comp, (1860 - tw - pad*2, 45), sub_comp)
    
    out_path = os.path.join(THUMB_DIR, out_filename)
    bg_sharp = bg.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=2))
    bg_sharp.save(out_path, "JPEG", quality=99)
    print(f"✅ Rendered Two-Point Hospital Part {part_num} Signature Thumbnail:", out_path)
    return out_path

if __name__ == "__main__":
    print("🎨 Rendering signature channel thumbnails with Photoshop-grade typography from RAW art...")
    render_little_nightmares_movie()
    render_watch_dogs_movie()
    render_hell_is_us(1, "Monolith Valley", "hell_part1_art_1789430127875.jpg", "thumb_Hell_Is_Us_Part_1_signature.jpg")
    render_hell_is_us(2, "Calamity Combat", "hell_part2_art_1789430144520.jpg", "thumb_Hell_Is_Us_Part_2_signature.jpg")
    render_witcher_3()
    render_two_point_hospital(1, "Hospital Management", "hospital_part1_art_1789428770282.jpg", "thumb_Two_Point_Hospital_Part_1_signature.jpg")
    render_two_point_hospital(2, "Clown Clinic", "hospital_part2_art_1789428813330.jpg", "thumb_Two_Point_Hospital_Part_2_signature.jpg")
    print("✨ All signature thumbnails rendered successfully!")
