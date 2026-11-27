#!/usr/bin/env python3
import os
import json
from thumbnail_studio import compose_studio_thumbnail, export_studio_package
from thumbnail_critic import critique_thumbnail

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
ART_BANK_AFK = os.path.join(THUMB_DIR, "art_bank", "afk_journey")
ARTIFACTS_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"

UPCOMING_VIDEOS = [
    {
        "game_title": "AFK Journey",
        "part_num": 37,
        "is_movie": False,
        "subtitle": "DURA'S TRIALS & SUPREME ARENA",
        "creation_date": "OCT 1",
        "video_id": "OgjTg07cS-s",
        "art_path": os.path.join(ART_BANK_AFK, "afk_hero_valkyrie.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_37.jpg")
    },
    {
        "game_title": "AFK Journey",
        "part_num": 38,
        "is_movie": False,
        "subtitle": "RADIANT SPIRE & TOWER OF NATURE",
        "creation_date": "OCT 3",
        "video_id": "QfGy5t_5tWY",
        "art_path": os.path.join(ART_BANK_AFK, "afk_hero_time_rift.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_38.jpg")
    },
    {
        "game_title": "AFK Journey",
        "part_num": 39,
        "is_movie": False,
        "subtitle": "MARSHTOAD ELITE CHALLENGE",
        "creation_date": "OCT 4",
        "video_id": "U81GyDOzAy4",
        "art_path": os.path.join(ART_BANK_AFK, "afk_p20_art_clean_1789962221333.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_39.jpg")
    },
    {
        "game_title": "AFK Journey",
        "part_num": 40,
        "is_movie": False,
        "subtitle": "DOOMSCOURGE ELITE CHALLENGE",
        "creation_date": "OCT 4",
        "video_id": "ZA4aObpDD-Q",
        "art_path": os.path.join(ART_BANK_AFK, "afk_hero_shadow_assassin.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_40.jpg")
    },
    {
        "game_title": "The Witcher 3: Wild Hunt",
        "part_num": 1,
        "is_movie": False,
        "subtitle": "KAER MORHEN & WHITE ORCHARD",
        "creation_date": "",
        "video_id": "yAEaJqweI10",
        "art_path": os.path.join(ARTIFACTS_DIR, "witcher3_part1_art_1789439284677.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_The_Witcher_3_Part_1.jpg")
    },
    {
        "game_title": "Click The Button",
        "part_num": 1,
        "is_movie": True,
        "subtitle": "THE FACILITY & MASTER CORE",
        "creation_date": "",
        "video_id": "aY3ogu3sKA0",
        "art_path": os.path.join(ARTIFACTS_DIR, "click_button_movie_art_1789430166710.jpg"),
        "output_path": os.path.join(THUMB_DIR, "thumb_movie_Click_The_Button.jpg")
    }
]

print("🎨 Rendering Next-Gen Studio Thumbnails for all upcoming videos...")
results = []
for item in UPCOMING_VIDEOS:
    meta = {
        "game_title": item["game_title"],
        "part_num": item["part_num"],
        "is_compilation": item["is_movie"],
        "dynamic_subtitle": item["subtitle"],
        "creation_date": item["creation_date"],
        "is_mobile": "afk" in item["game_title"].lower()
    }
    
    img = compose_studio_thumbnail(item["art_path"], meta, variant="A")
    pkg = export_studio_package(img, item["output_path"], item["game_title"], item["part_num"])
    
    cr = critique_thumbnail(item["output_path"])
    score = cr['legibility'].get('tri_scale_score', 0)
    mobile = cr['legibility'].get('mobile_legibility_score', 0)
    safe = cr['legibility'].get('safe_zone_clear', False)
    
    print(f"✅ {item['game_title']} Part {item['part_num']} ({item['subtitle']})")
    print(f"   Output: {item['output_path']} ({pkg['file_size']/1024:.1f} KB)")
    print(f"   Score: Tri-Scale={score}/100, Mobile={mobile}/100, SafeZone={safe}")
    
    results.append({
        "item": item,
        "score": score,
        "mobile": mobile,
        "safe": safe
    })
