#!/usr/bin/env python3
import os
import sys
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

def generate_community_post(metadata, output_dir):
    """
    Generates high-engagement YouTube Community Post copy and promo graphics
    for Full-Game Compilations and major episode releases.
    """
    os.makedirs(output_dir, exist_ok=True)
    game_title = metadata.get("game_title", "Playthrough")
    part_num = metadata.get("part_num", 1)
    is_comp = metadata.get("is_compilation", False)
    
    if is_comp:
        post_text = (
            f"🍿 FULL MOVIE RELEASE ALERT! 🍿\n\n"
            f"The complete {game_title} Full Game Movie compilation is scheduled and ready on The Silent Game Archive!\n\n"
            f"✨ Crisp 4K 60FPS Ultra Settings with No Commentary\n"
            f"📍 Includes all main story chapters, side quests, boss fights, and full ending.\n\n"
            f"📅 Scheduled Release: Saturday at 3:00 PM EST\n"
            f"📺 Watch here: https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#{game_title.replace(' ', '')} #FullGame #Playthrough #Gaming #TheSilentGameArchive"
        )
        graphic_name = f"community_post_{game_title}_Compilation.jpg".replace(" ", "_")
    else:
        post_text = (
            f"🎮 NEW PLAYTHROUGH EPISODE: {game_title} - Part {part_num}!\n\n"
            f"The next chapter in our {game_title} playthrough archive is scheduled and ready to watch.\n\n"
            f"📍 Chapter Highlights: {metadata.get('dynamic_subtitle', 'Full Gameplay Playthrough')}\n"
            f"📺 Watch in 4K: https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#{game_title.replace(' ', '')} #Playthrough #NoCommentary #Gaming"
        )
        graphic_name = f"community_post_{game_title}_Part_{part_num}.jpg".replace(" ", "_")
        
    graphic_path = os.path.join(output_dir, graphic_name)
    
    # Render square 1:1 Community Post Promo Graphic (1080x1080)
    canvas = Image.new("RGBA", (1080, 1080), (15, 20, 30, 255))
    draw = ImageDraw.Draw(canvas)
    
    # Add subtle background pattern
    draw.rectangle([0, 0, 1080, 1080], fill=(18, 24, 36, 255))
    draw.polygon([(0, 0), (1080, 0), (1080, 540)], fill=(25, 32, 48, 255))
    
    base_dir = os.path.dirname(os.path.abspath(__file__))
    bebas_font = os.path.join(base_dir, "BebasNeue-Regular.ttf")
    cinzel_font = os.path.join(base_dir, "Cinzel.ttf")
    
    if not os.path.exists(bebas_font):
        bebas_font = "/System/Library/Fonts/Supplemental/Impact.ttf"
    if not os.path.exists(cinzel_font):
        cinzel_font = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
        
    try:
        font_title = ImageFont.truetype(bebas_font, 96)
        font_sub = ImageFont.truetype(cinzel_font, 48)
        font_badge = ImageFont.truetype(bebas_font, 42)
    except Exception:
        font_title = font_sub = font_badge = ImageFont.load_default()
        
    # Title Text
    draw.text((60, 120), game_title.upper(), fill=(255, 215, 0, 255), font=font_title)
    
    sub_label = "FULL GAME MOVIE" if is_comp else f"PART {part_num} PLAYTHROUGH"
    draw.text((60, 240), sub_label, fill=(240, 240, 240, 255), font=font_sub)
    
    # Center Badge Card
    badge_rect = [60, 360, 1020, 960]
    draw.rounded_rectangle(badge_rect, radius=20, fill=(28, 36, 52, 230), outline=(255, 140, 0, 255), width=3)
    
    draw.text((100, 420), "📺 THE SILENT GAME ARCHIVE", fill=(255, 180, 30, 255), font=font_badge)
    draw.text((100, 500), "✨ 4K 60FPS / 120FPS Ultra Settings", fill=(255, 255, 255, 240), font=font_badge)
    draw.text((100, 570), "📍 No Commentary Cinematic Playthrough", fill=(255, 255, 255, 240), font=font_badge)
    draw.text((100, 640), "🔔 Subtitles & Granular Chapter Timestamps", fill=(255, 255, 255, 240), font=font_badge)
    
    if is_comp:
        draw.text((100, 740), "🍿 Complete Story, Side Quests & Ending", fill=(0, 230, 150, 255), font=font_badge)
    else:
        draw.text((100, 740), f"📍 {metadata.get('dynamic_subtitle', 'Full Chapter Guide')}", fill=(0, 230, 150, 255), font=font_badge)
        
    canvas_rgb = canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    canvas_rgb.save(graphic_path, "JPEG", quality=99)
    
    # Save post copy text file
    txt_name = f"community_post_{game_title}_Part_{part_num}.txt".replace(" ", "_") if not is_comp else f"community_post_{game_title}_Compilation.txt".replace(" ", "_")
    txt_path = os.path.join(output_dir, txt_name)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(post_text)
        
    print(f"Generated Community Post package at: {graphic_path}")
    return {"text_file": txt_path, "graphic_file": graphic_path, "post_text": post_text}

if __name__ == "__main__":
    test_meta = {
        "game_title": "AFK Journey",
        "part_num": 4,
        "dynamic_subtitle": "Esperia Chapter 4 - Ashen Crater Expedition"
    }
    base = os.path.dirname(os.path.abspath(__file__))
    generate_community_post(test_meta, os.path.join(base, "social_media_packages", "community_posts"))
