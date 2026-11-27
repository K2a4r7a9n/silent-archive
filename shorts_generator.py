#!/usr/bin/env python3
import os
import sys
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def generate_short_package(metadata, output_dir):
    """
    Generates a 9:16 vertical Short promo card & metadata package
    for YouTube Shorts / TikTok / Instagram Reels promotion.
    """
    os.makedirs(output_dir, exist_ok=True)
    game_title = metadata.get("game_title", "Playthrough")
    part_num = metadata.get("part_num", 1)
    subtitle = metadata.get("dynamic_subtitle", "Playthrough Highlight")
    
    short_title = f"{game_title} Part {part_num} - {subtitle} #Shorts"
    if len(short_title) > 100:
        short_title = f"{game_title} Part {part_num} #Shorts"
        
    # Look up playlist URL to drive long-form conversion
    playlist_url = metadata.get("playlist_url", "")
    if not playlist_url:
        try:
            from auto_comment_daemon import PLAYLIST_MAP
            playlist_url = PLAYLIST_MAP.get(game_title, "")
        except Exception:
            playlist_url = ""

    playlist_line = f"\n🎬 Full Playthrough Playlist:\n{playlist_url}\n" if playlist_url else ""

    short_desc = (
        f"🔥 {game_title} Playthrough Part {part_num}: {subtitle}!\n"
        f"Full 4K No Commentary Playthrough on @thesilentgamearchive!\n"
        f"{playlist_line}\n"
        f"#{game_title.replace(' ', '')} #Shorts #Gaming #Playthrough #NoCommentary"
    )
    
    img_name = f"short_card_{game_title}_Part_{part_num}.jpg".replace(" ", "_")
    img_path = os.path.join(output_dir, img_name)
    
    # 9:16 Canvas (1080x1920)
    canvas = Image.new("RGBA", (1080, 1920), (12, 16, 24, 255))
    draw = ImageDraw.Draw(canvas)
    
    base_dir = os.path.dirname(os.path.abspath(__file__))
    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    cinzel_font = os.path.join(base_dir, "Cinzel.ttf")
    
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    if not os.path.exists(cinzel_font):
        cinzel_font = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
        
    try:
        font_title = ImageFont.truetype(bebas_font, 110)
        font_sub = ImageFont.truetype(cinzel_font, 56)
        font_badge = ImageFont.truetype(bebas_font, 48)
    except Exception:
        font_title = font_sub = font_badge = ImageFont.load_default()
        
    # Dark Vignette Card
    draw.rectangle([0, 0, 1080, 1920], fill=(15, 20, 30, 255))
    draw.polygon([(0, 0), (1080, 0), (1080, 960)], fill=(22, 28, 42, 255))
    
    draw.text((80, 240), game_title.upper(), fill=(255, 215, 0, 255), font=font_title)
    draw.text((80, 380), f"PART {part_num} HIGHLIGHT", fill=(240, 240, 240, 255), font=font_sub)
    
    # Promo Box
    draw.rounded_rectangle([80, 520, 1000, 1600], radius=30, fill=(28, 36, 52, 235), outline=(255, 140, 0, 255), width=4)
    draw.text((120, 620), "🎬 SILENT GAME ARCHIVE", fill=(255, 180, 30, 255), font=font_badge)
    draw.text((120, 740), f"📍 {subtitle}", fill=(255, 255, 255, 240), font=font_badge)
    draw.text((120, 860), "✨ 4K / 120FPS Ultra Settings", fill=(200, 240, 255, 240), font=font_badge)
    draw.text((120, 980), "🔔 No Commentary Playthrough", fill=(200, 240, 255, 240), font=font_badge)
    draw.text((120, 1100), "📺 Watch Full Episode On Youtube!", fill=(0, 230, 150, 255), font=font_badge)
    
    canvas_rgb = canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    canvas_rgb.save(img_path, "JPEG", quality=99)
    
    json_name = f"short_package_{game_title}_Part_{part_num}.json".replace(" ", "_")
    json_path = os.path.join(output_dir, json_name)
    shorts_meta = {
        "title": short_title,
        "description": short_desc,
        "graphic_card": img_path
    }
    with open(json_path, "w") as f:
        json.dump(shorts_meta, f, indent=2)
        
    print(f"Generated 9:16 Short package at: {img_path}")
    return shorts_meta

if __name__ == "__main__":
    test_meta = {"game_title": "AFK Journey", "part_num": 4, "dynamic_subtitle": "Esperia World"}
    base = os.path.dirname(os.path.abspath(__file__))
    generate_short_package(test_meta, os.path.join(base, "social_media_packages", "shorts"))
