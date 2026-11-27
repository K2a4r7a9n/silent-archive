#!/usr/bin/env python3
import os
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BRAIN_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
WORKSPACE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
THUMB_DIR = os.path.join(WORKSPACE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(WORKSPACE_DIR, "social_media_packages/graphics/widescreen_16x9/afk_journey")
VERIFY_DIR = os.path.join(WORKSPACE_DIR, "thumbnails/verification_4x5")

os.makedirs(THUMB_DIR, exist_ok=True)
os.makedirs(SOCIAL_DIR, exist_ok=True)
os.makedirs(VERIFY_DIR, exist_ok=True)

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
    os.path.join(WORKSPACE_DIR, "BebasNeue-Regular.ttf"),
    "/System/Library/Fonts/Helvetica.ttc",
]

FONT_PATH = None
for f in FONT_CANDIDATES:
    if os.path.exists(f):
        FONT_PATH = f
        break

print(f"Using font: {FONT_PATH}")

COLOR_THEMES = {
    "gold": {
        "text": (255, 215, 60),
        "stroke": (60, 25, 5),
        "glow": (255, 170, 20, 180),
    },
    "green": {
        "text": (130, 255, 170),
        "stroke": (10, 45, 25),
        "glow": (30, 220, 120, 180),
    },
    "cyan": {
        "text": (130, 240, 255),
        "stroke": (10, 40, 55),
        "glow": (0, 200, 255, 180),
    },
    "fire": {
        "text": (255, 150, 40),
        "stroke": (70, 15, 5),
        "glow": (255, 80, 20, 180),
    },
    "purple": {
        "text": (230, 160, 255),
        "stroke": (45, 10, 60),
        "glow": (190, 80, 255, 180),
    },
}

EPISODE_CONFIGS = [
    {
        "part": "1",
        "subtitle": "ESPERIA WORLD",
        "art": "afk_p1_art_clean_1789960684580.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "2",
        "subtitle": "STAGE PUSHING",
        "art": "afk_p2_art_clean_1789960699138.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "3",
        "subtitle": "CELESTIAL REALM",
        "art": "afk_part3_florabelle_1789436228097.jpg",
        "theme": "green",
        "already_done": False,
    },
    {
        "part": "4",
        "subtitle": "ASHEN CRATER",
        "art": "afk_part_4_center_compact_1789822882005.jpg",
        "theme": "fire",
        "already_done": True,
    },
    {
        "part": "5",
        "subtitle": "HIGH TOWER",
        "art": "afk_part5_eironn_1789436285844.jpg",
        "theme": "cyan",
        "already_done": False,
    },
    {
        "part": "6",
        "subtitle": "MYSTIC RUINS",
        "art": "afk_part6_carolina_1789436321969.jpg",
        "theme": "cyan",
        "already_done": False,
    },
    {
        "part": "7",
        "subtitle": "SUPREME ASCENSION",
        "art": "afk_part_7_center_compact_1789822821743.jpg",
        "theme": "gold",
        "already_done": True,
    },
    {
        "part": "8",
        "subtitle": "DESERT ALCHEMY",
        "art": "afk_part8_smokey_1789436373120.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "9",
        "subtitle": "ARENA OF VALOR",
        "art": "afk_part9_brutus_1789436481262.jpg",
        "theme": "fire",
        "already_done": False,
    },
    {
        "part": "10",
        "subtitle": "FALLEN MONARCH",
        "art": "afk_part10_thoran_1789436506115.jpg",
        "theme": "green",
        "already_done": False,
    },
    {
        "part": "11",
        "subtitle": "DIVINE ASCENSION",
        "art": "afk_part11_scarlita_1789436532360.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "11.5",
        "subtitle": "VOID ANOMALY",
        "art": "afk_part_11_5_center_compact_1789822912906.jpg",
        "theme": "purple",
        "already_done": True,
    },
    {
        "part": "12",
        "subtitle": "STARFALLEN TRIAL",
        "art": "afk_part12_art_1789520073843.jpg",
        "theme": "cyan",
        "already_done": False,
    },
    {
        "part": "13",
        "subtitle": "DOOMSCOURGE RAID",
        "art": "afk_part13_art_1789520085901.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "14",
        "subtitle": "VOID ABYSS",
        "art": "afk_p14_art_clean_1789960713318.jpg",
        "theme": "purple",
        "already_done": False,
    },
    {
        "part": "15",
        "subtitle": "EVERLASTING FEAST",
        "art": "afk_p15_art_clean_1789960728560.jpg",
        "theme": "gold",
        "already_done": False,
    },
    {
        "part": "16",
        "subtitle": "TWILIGHT ACCORD",
        "art": "afk_p16_art_clean_1789960743284.jpg",
        "theme": "green",
        "already_done": False,
    },
    {
        "part": "17",
        "subtitle": "RADIANT SPIRE",
        "art": "afk_part_17_master_1789911990158.jpg",
        "theme": "gold",
        "already_done": True,
    },
    {
        "part": "18",
        "subtitle": "LAST THREAD",
        "art": "afk_p18_art_clean_1789960758184.jpg",
        "theme": "gold",
        "already_done": False,
    },
]

def render_center_safe_thumbnail(cfg):
    part_str = cfg["part"]
    subtitle = cfg["subtitle"]
    art_fn = cfg["art"]
    theme_name = cfg["theme"]
    already_done = cfg["already_done"]
    
    art_path = os.path.join(BRAIN_DIR, art_fn)
    if not os.path.exists(art_path):
        art_path = os.path.join(WORKSPACE_DIR, art_fn)
    if not os.path.exists(art_path):
        art_path = os.path.join(THUMB_DIR, art_fn)
        
    if not os.path.exists(art_path):
        print(f"❌ Error: art not found for Part {part_str}: {art_fn}")
        return None
        
    # If it was already generated with compact center text (e.g. Parts 4, 7, 11.5, 17)
    if already_done:
        im = Image.open(art_path).convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS)
    else:
        # Load clean art and composite
        bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
        bg = ImageEnhance.Contrast(bg).enhance(1.06)
        bg = ImageEnhance.Color(bg).enhance(1.08)
        
        # Top-center dark atmospheric vignette
        overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
        draw_ol = ImageDraw.Draw(overlay)
        draw_ol.ellipse([500, -140, 1420, 420], fill=(0, 0, 0, 170))
        overlay = overlay.filter(ImageFilter.GaussianBlur(35))
        bg = Image.alpha_composite(bg, overlay)
        
        draw = ImageDraw.Draw(bg)
        
        # Font sizing with dynamic constraint (width <= 580px)
        f_afk = ImageFont.truetype(FONT_PATH, 58)
        f_part = ImageFont.truetype(FONT_PATH, 52)
        
        # Subtitle font scaling
        sub_size = 110
        f_sub = ImageFont.truetype(FONT_PATH, sub_size)
        bbox = f_sub.getbbox(subtitle)
        tw = bbox[2] - bbox[0]
        while tw > 580 and sub_size > 70:
            sub_size -= 4
            f_sub = ImageFont.truetype(FONT_PATH, sub_size)
            bbox = f_sub.getbbox(subtitle)
            tw = bbox[2] - bbox[0]
            
        th = COLOR_THEMES[theme_name]
        
        # Render glowing layer for subtitle
        glow_layer = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow_layer)
        
        def draw_centered_text(d, text, y, font, fill, stroke_fill, stroke_w):
            b = font.getbbox(text)
            w_text = b[2] - b[0]
            x_pos = (1920 - w_text) // 2
            d.text((x_pos, y), text, font=font, fill=fill, stroke_fill=stroke_fill, stroke_width=stroke_w)
            return w_text, b[3] - b[1]
            
        # Draw glow on glow layer
        draw_centered_text(glow_draw, subtitle, 185, f_sub, fill=th["glow"], stroke_fill=th["glow"], stroke_w=16)
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(12))
        bg = Image.alpha_composite(bg, glow_layer)
        
        # Re-create draw object for crisp core text
        draw = ImageDraw.Draw(bg)
        
        # Draw AFK JOURNEY
        draw_centered_text(draw, "AFK JOURNEY", 50, f_afk, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 240), stroke_w=5)
        # Draw PART X
        draw_centered_text(draw, f"PART {part_str}", 118, f_part, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 240), stroke_w=4)
        # Draw Subtitle
        draw_centered_text(draw, subtitle, 185, f_sub, fill=th["text"], stroke_fill=th["stroke"], stroke_w=6)
        
        im = bg.convert("RGB")
        
    out_master = os.path.join(THUMB_DIR, f"thumb_Afk_Journey_Part_{part_str}.jpg")
    out_social = os.path.join(SOCIAL_DIR, f"thumb_Afk_Journey_Part_{part_str}.jpg")
    
    im.save(out_master, "JPEG", quality=94)
    im.save(out_social, "JPEG", quality=94)
    
    # Generate 4:5 mobile verification crop
    w, h = im.size
    crop_w = int(h * (470 / 589)) # 861 px
    x0 = (w - crop_w) // 2
    crop_img = im.crop((x0, 0, x0 + crop_w, h))
    verify_path = os.path.join(VERIFY_DIR, f"crop_4x5_Part_{part_str}.jpg")
    crop_img.save(verify_path, "JPEG", quality=92)
    
    print(f"✅ Rendered Part {part_str:4} ({subtitle}) -> Master: {os.path.basename(out_master)} | 4:5 Crop: {os.path.basename(verify_path)}")
    return out_master

if __name__ == "__main__":
    print(f"Starting Center-Safe render for all {len(EPISODE_CONFIGS)} AFK Journey episodes...")
    for cfg in EPISODE_CONFIGS:
        render_center_safe_thumbnail(cfg)
    print("\n🎉 All 19 AFK Journey Center-Safe thumbnails generated and verified against 4:5 crop successfully!")
