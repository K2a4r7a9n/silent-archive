#!/usr/bin/env python3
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
        "file_name": "Aniimo_20260916002429.webm",
        "game_title": "Aniimo",
        "part_num": 1,
        "title": "Aniimo - Part 1: Character Creation & Awakening | 4K 60FPS Ultra No Commentary",
        "scheduled_iso": "2026-09-17T13:00:00Z", # Thu Sep 17 @ 9:00 AM EDT (Earliest slot, 2/3 daily cap)
        "thumbnail": os.path.join(THUMB_DIR, "thumb_Aniimo_Part_1.jpg"),
        "playlist_name": "Aniimo | Complete 4K Playthrough",
        "playlist_id": None, # Will auto-create or find
        "processed_subfolder": "Aniimo",
        "chapters": [
            ("00:00", "Main Menu & Character Creation Initiation"),
            ("05:15", "Detailed Face Blend & Aesthetic Sculpting"),
            ("15:40", "Hairstyles, Cosmetics & Color Customization"),
            ("28:20", "Body Sliders, Outfits & Fashion Selection"),
            ("38:15", "Character Finalization & Awakening Cutscene"),
            ("42:30", "Opening World Exploration & Movement Mechanics"),
            ("48:10", "First Encounter & Synchro-Soul Combat Tutorial")
        ],
        "description_body": (
            "Experience the brand new Action RPG release 'Aniimo' in native 4K 60FPS with zero commentary.\n"
            "In Part 1, we dive deep into the comprehensive character creation suite, crafting our protagonist "
            "with granular aesthetic sliders, facial blending, futuristic street fashion, and hairstyles before witnessing "
            "the dramatic opening awakening cutscene and diving into introductory exploration and combat."
        ),
        "tags": [
            "Aniimo", "Aniimo gameplay", "Aniimo part 1", "Aniimo character creation",
            "Aniimo 4k 60fps", "the silent game archive", "no commentary playthrough",
            "full playthrough", "anime action rpg", "action rpg", "new game release"
        ]
    },
    {
        "file_name": "Marvel Rivals_part 3.webm",
        "game_title": "Marvel Rivals",
        "part_num": 3,
        "title": "Marvel Rivals - Part 3: Competitive 6v6 Matches & Team Fights | 4K 60FPS No Commentary",
        "scheduled_iso": "2026-09-27T13:00:00Z", # Sun Sep 27 @ 9:00 AM EDT
        "thumbnail": os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_3.jpg"),
        "playlist_name": "The Variety Vault | FPS, Multiplayer & One-Offs",
        "playlist_id": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
        "processed_subfolder": "Marvel_Rivals",
        "chapters": [
            ("00:00", "Competitive Queue & Hero Selection"),
            ("01:45", "Tokyo 2099 Round 1: Point Capture Defense"),
            ("04:30", "Team Fights & Ultimate Ability Combos"),
            ("07:15", "Overtime Push & Payload Escort"),
            ("09:20", "Victory Screen & Match Statistics")
        ],
        "description_body": (
            "High-octane 6v6 team combat in Marvel Rivals captured in 4K 60FPS Ultra settings with no commentary.\n"
            "Part 3 features intense competitive matches across the futuristic neon rooftops of Tokyo 2099, "
            "showcasing aggressive objective defense, synchronized team ultimates, and clutch overtime pushes."
        ),
        "tags": [
            "Marvel Rivals", "Marvel Rivals gameplay", "Marvel Rivals part 3", "Tokyo 2099",
            "Marvel Rivals 4k", "the silent game archive", "no commentary playthrough",
            "competitive 6v6", "superhero shooter", "NetEase Games", "Marvel"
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

def get_or_create_playlist(yt, title):
    # List playlists to find match
    try:
        res = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        for pl in res.get("items", []):
            if title.lower() in pl["snippet"]["title"].lower():
                return pl["id"]
        # Create new playlist
        create_res = yt.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": title,
                    "description": f"Complete 4K 60FPS No Commentary playthrough archive of {title} on The Silent Game Archive."
                },
                "status": {"privacyStatus": "public"}
            }
        ).execute()
        return create_res["id"]
    except Exception as e:
        print(f"⚠️ Playlist creation notice: {e}")
        return None

def main():
    yt = get_service()
    print("🚀 PROCESSING NEW INTAKE BATCH: ANIIMO (DAY 1) + MARVEL RIVALS PART 3")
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

        # 1. Generate Subtitles
        vtt_name = f"subtitles_{cfg['game_title'].replace(' ', '_')}_Part_{cfg['part_num']}.vtt"
        vtt_path = os.path.join(QUEUE_DIR, vtt_name)
        generate_vtt(cfg, vtt_path)
        print(f"   ✅ Subtitle track created: {vtt_name}")

        # 2. AI Shorts Discovery
        print("   🔍 Discovering viral 9:16 Short moment via Gemini 2.5 Flash...")
        try:
            from ai_shorts_discovery import render_ai_discovered_short
            shorts_dir = os.path.join(SOCIAL_DIR, "shorts")
            # Check if short already exists
            existing_shorts = [f for f in os.listdir(shorts_dir) if cfg["game_title"].replace(" ", "_") in f and f"Part_{cfg['part_num']}" in f and f.endswith(".mp4")]
            if existing_shorts:
                print(f"   🎬 AI Short already exists: {existing_shorts[0]} (skipping re-render)")
            else:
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
        if not pl_id:
            pl_id = get_or_create_playlist(yt, cfg["playlist_name"])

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
                print(f"   ⚠️ Playlist insert error: {e}")

        # 7. Move file to processed/
        dest_dir = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"])
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, cfg["file_name"])
        shutil.move(raw_file, dest_path)
        print(f"   📦 Moved video file to: {dest_path}")

    print("\n" + "=" * 70)
    print("✨ BATCH PROCESSING COMPLETED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
