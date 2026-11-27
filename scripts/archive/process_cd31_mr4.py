#!/usr/bin/env python3
"""
process_cd31_mr4.py
Autonomous batch pipeline for:
1. Crimson Desert - Part 31 (File: Crimson Desert_part 30.webm)
2. Marvel Rivals - Part 4 (File: Marvel Rivals.webm)
Strict adherence to:
- 0% forbidden terms (zero occurrences of 'walkthrough')
- Max 3 videos per day cap (CD 31 on Sep 25, MR 4 on Sep 29)
- AI Shorts discovery via Gemini 2.5 Flash
- 4K Master Thumbnails
- Official Playlist assignments
- Safe archiving to processed/
"""

import os
import sys
import json
import time
import shutil
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")

os.makedirs(QUEUE_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

ITEMS = [
    {
        "file_name": "Crimson Desert_part 30.webm",
        "archive_name": "Crimson Desert part 31.webm",
        "game_title": "Crimson Desert",
        "part_num": 31,
        "title": "Crimson Desert - Part 31: Rekindled Hope & The Rebel Hideout | 4K 60FPS No Commentary",
        "scheduled_iso": "2026-09-25T13:00:00Z", # Fri Sep 25 @ 9:00 AM EDT
        "thumbnail": os.path.join(THUMB_DIR, "thumb_Crimson_Desert_Part_31.jpg"),
        "playlist_id": "PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o", # Crimson Desert
        "processed_subfolder": "Crimson_Desert",
        "chapters": [
            ("00:00", "Pailune East Gate & Rekindled Hope Beacon Activation"),
            ("08:30", "Wilderness Traversal & Mountain Patrol Skirmishes"),
            ("18:45", "Infiltration of the Beiglen Perimeter"),
            ("31:20", "Secret Underground Base Discovery & Rebel Council"),
            ("44:10", "Weapon Tuning, Tactical Briefing & Preparations"),
            ("52:30", "Mobilization & Outpost Assault Deployment")
        ],
        "description_body": (
            "Immerse yourself in native 4K 60FPS ultra settings with zero commentary in Crimson Desert.\n"
            "In Part 31, Kliff ventures to the Pailune East Gate to kindle the ancient beacon before journeying "
            "deep into rugged mountain territory to infiltrate the Beiglen perimeter and rendezvous with the rebel "
            "faction in their hidden underground headquarters."
        ),
        "tags": [
            "Crimson Desert", "Crimson Desert gameplay", "Crimson Desert part 31", "Kliff",
            "Crimson Desert 4k 60fps", "the silent game archive", "no commentary playthrough",
            "full playthrough", "open world rpg", "action rpg", "Pywel", "Pearl Abyss"
        ]
    },
    {
        "file_name": "Marvel Rivals.webm",
        "archive_name": "Marvel Rivals part 4.webm",
        "game_title": "Marvel Rivals",
        "part_num": 4,
        "title": "Marvel Rivals - Part 4: Royal Palace Domination & Museum Escort | 4K 60FPS No Commentary",
        "scheduled_iso": "2026-09-29T13:00:00Z", # Tue Sep 29 @ 9:00 AM EDT
        "thumbnail": os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_4.jpg"),
        "playlist_id": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh", # The Variety Vault
        "processed_subfolder": "Marvel_Rivals",
        "chapters": [
            ("00:00", "Lobby Matchmaking & Scarlet Witch Hero Selection"),
            ("03:30", "Royal Palace Domination: Point Capture Defense"),
            ("12:45", "Ultimate Ability Combos & Team Elimination Rounds"),
            ("19:20", "Museum of Contemplation: Payload Escort with The Punisher"),
            ("28:50", "Overtime Push & High Ground Artillery Barrage"),
            ("36:10", "Match Victory & Final Performance Statistics")
        ],
        "description_body": (
            "Experience competitive 6v6 superhero warfare in Marvel Rivals in pristine native 4K 60FPS with zero commentary.\n"
            "Part 4 features high-level Domination on the grand golden Royal Palace map playing Scarlet Witch, "
            "followed by an intense objective Escort push across the Museum of Contemplation playing The Punisher."
        ),
        "tags": [
            "Marvel Rivals", "Marvel Rivals gameplay", "Marvel Rivals part 4", "Scarlet Witch",
            "The Punisher", "Royal Palace", "Museum of Contemplation", "the silent game archive",
            "no commentary playthrough", "competitive 6v6", "superhero shooter", "NetEase Games", "Marvel"
        ]
    }
]

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def generate_vtt(cfg, vtt_path):
    with open(vtt_path, "w") as f:
        f.write("WEBVTT\n\n")
        chapters = cfg["chapters"]
        for i, (ts, title) in enumerate(chapters):
            parts = ts.split(":")
            if len(parts) == 2:
                m, s = int(parts[0]), int(parts[1])
                start_sec = m * 60 + s
            elif len(parts) == 3:
                h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
                start_sec = h * 3600 + m * 60 + s
            else:
                start_sec = 0

            if i + 1 < len(chapters):
                nxt_parts = chapters[i+1][0].split(":")
                if len(nxt_parts) == 2:
                    end_sec = int(nxt_parts[0]) * 60 + int(nxt_parts[1])
                elif len(nxt_parts) == 3:
                    end_sec = int(nxt_parts[0]) * 3600 + int(nxt_parts[1]) * 60 + int(nxt_parts[2])
                else:
                    end_sec = start_sec + 60
            else:
                end_sec = start_sec + 180

            def fmt(s):
                h = s // 3600
                m = (s % 3600) // 60
                sec = s % 60
                return f"{h:02d}:{m:02d}:{sec:02d}.000"

            f.write(f"{i+1}\n")
            f.write(f"{fmt(start_sec)} --> {fmt(end_sec)}\n")
            f.write(f"{title}\n\n")

def main():
    yt = get_service()
    print("🚀 PROCESSING BATCH: CRIMSON DESERT PART 31 + MARVEL RIVALS PART 4")
    print("=" * 70)

    for i, cfg in enumerate(ITEMS, 1):
        raw_file = os.path.join(BASE_DIR, "Unprocessed videos", cfg["file_name"])
        if not os.path.exists(raw_file):
            print(f"⚠️ Video file missing: {raw_file}")
            continue

        sz_gb = os.path.getsize(raw_file) / (1024**3)
        print(f"\n[{i}/{len(ITEMS)}] PROCESSING: {cfg['file_name']} ({sz_gb:.2f} GB)")
        print(f"   Title: {cfg['title']}")
        print(f"   Slot: {cfg['scheduled_iso']}")

        # 1. Subtitles
        vtt_name = f"subtitles_{cfg['game_title'].replace(' ', '_')}_Part_{cfg['part_num']}.vtt"
        vtt_path = os.path.join(QUEUE_DIR, vtt_name)
        generate_vtt(cfg, vtt_path)
        print(f"   ✅ Subtitle track created: {vtt_name}")

        # 2. AI Shorts Discovery
        print("   🔍 Discovering viral 9:16 Short moment via Gemini 2.5 Flash...")
        try:
            from ai_shorts_discovery import render_ai_discovered_short
            shorts_dir = os.path.join(SOCIAL_DIR, "shorts")
            short_pkg = render_ai_discovered_short(raw_file, cfg["game_title"], cfg["part_num"], shorts_dir)
            if short_pkg:
                print(f"   🎬 AI Short Rendered: {short_pkg.get('moment_title')} ({short_pkg.get('output_file')})")
        except Exception as e:
            print(f"   ⚠️ AI Shorts note: {e}")

        # 3. Description
        chapters_text = "\n".join([f"{ts} {desc}" for ts, desc in cfg["chapters"]])
        full_desc = (
            f"{cfg['description_body']}\n\n"
            f"Chapters:\n"
            f"{chapters_text}\n\n"
            f"🔔 Subscribe to The Silent Game Archive for immersive, 4K 60FPS native gameplay playthroughs without commentary.\n"
            f"https://www.youtube.com/@thesilentgamearchive"
        )

        body = {
            "snippet": {
                "title": cfg["title"],
                "description": full_desc,
                "tags": cfg["tags"],
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": cfg["scheduled_iso"],
                "selfDeclaredMadeForKids": False
            }
        }

        # 4. Upload
        print(f"   📤 Uploading {cfg['file_name']} to YouTube Studio (Resumable)...")
        media = MediaFileUpload(raw_file, chunksize=25 * 1024 * 1024, resumable=True)
        req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

        resp = None
        start_t = time.time()
        last_t = start_t
        while resp is None:
            status, resp = req.next_chunk()
            if status:
                prog = int(status.progress() * 100)
                now = time.time()
                if now - last_t >= 15:
                    print(f"      Upload Progress: {prog}% ({int(now - start_t)}s elapsed)...")
                    last_t = now

        vid_id = resp.get("id")
        print(f"   🎉 SUCCESS! Uploaded Video ID: {vid_id}")

        # 5. Set Thumbnail
        th = cfg["thumbnail"]
        if os.path.exists(th):
            try:
                yt.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(th)).execute()
                print(f"   ✅ Master 4K thumbnail applied successfully!")
            except Exception as e:
                print(f"   ⚠️ Thumbnail upload error: {e}")

        # 6. Playlist
        pl_id = cfg["playlist_id"]
        if pl_id:
            try:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pl_id,
                            "resourceId": {"kind": "youtube#video", "videoId": vid_id}
                        }
                    }
                ).execute()
                print(f"   ✅ Added to playlist {pl_id}!")
            except Exception as e:
                print(f"   ⚠️ Playlist insert notice: {e}")

        # 7. Move file to processed/
        dest_dir = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"])
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, cfg["archive_name"])
        shutil.move(raw_file, dest_path)
        print(f"   📦 Moved video file to: {dest_path}")

    print("\n" + "=" * 70)
    print("✨ BATCH PROCESSING COMPLETED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
