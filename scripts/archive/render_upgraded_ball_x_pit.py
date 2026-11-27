#!/usr/bin/env python3
import os
import json
from thumbnail_studio import compose_studio_thumbnail, export_studio_package
from thumbnail_critic import critique_thumbnail

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

ARTIFACTS_DIR = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"

EPISODES = [
    {
        "part_num": 1,
        "subtitle": "DESCENT INTO THE PIT",
        "video_id": "Z46spTPd9Nc",
        "art": os.path.join(ARTIFACTS_DIR, "ball_x_pit_p1_clean_art_1791310559542.jpg")
    },
    {
        "part_num": 2,
        "subtitle": "TIER FUSION & BOSS WAVE",
        "video_id": "ZV4xD7Cc7Ng",
        "art": os.path.join(ARTIFACTS_DIR, "ball_x_pit_clean_art_1791310509260.jpg")
    },
    {
        "part_num": 3,
        "subtitle": "STORAGE & VOID CHAMBER",
        "video_id": "R0FAF-_xzK8",
        "art": os.path.join(ARTIFACTS_DIR, "ball_x_pit_p3_clean_art_1791310582978.jpg")
    },
    {
        "part_num": 4,
        "subtitle": "FROZEN SPIKE",
        "video_id": "Z6DjIYERlzs",
        "art": os.path.join(ARTIFACTS_DIR, "ball_x_pit_p4_clean_art_1791310605253.jpg")
    }
]

for ep in EPISODES:
    part = ep["part_num"]
    sub = ep["subtitle"]
    art_path = ep["art"]
    out_master = os.path.join(THUMB_DIR, f"thumb_Ball_X_Pit_Part_{part}.jpg")
    
    meta = {
        "game_title": "Ball X Pit",
        "part_num": part,
        "dynamic_subtitle": sub
    }
    
    img = compose_studio_thumbnail(art_path, meta)
    pkg = export_studio_package(img, out_master, "Ball X Pit", part)
    
    critique = critique_thumbnail(out_master)
    print(f"✅ Part {part}: {sub}")
    print(f"   Output: {out_master} ({pkg['file_size']/1024:.1f} KB)")
    print(f"   Score: Tri-Scale={critique['legibility'].get('tri_scale_score')}/100, Mobile={critique['legibility']['mobile_legibility_score']}/100, SafeZone={critique['legibility']['safe_zone_clear']}")
