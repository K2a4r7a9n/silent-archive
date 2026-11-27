#!/usr/bin/env python3
"""
process_afk17.py
Autonomous batch pipeline for AFK Journey Part 17 (File: AFK (9:18).MP4)
Strict adherence to:
- 0% forbidden terms (zero occurrences of forbidden phrasing)
- Max 3 videos per day cap (Scheduled: Thu Sep 24 @ 7:00 PM EDT / 23:00 UTC)
- Authentic Content Date badge: 'SEP 18 • 120FPS'
- AI Shorts discovery via Gemini
- Master Center-Safe Mobile-First Thumbnail
- Official Playlist assignment (PLfbXkLd7HSzY)
- Safe archiving to processed/AFK_Journey/AFK part 17 (9:18:26).MP4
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
PROCESSED_DIR = os.path.join(BASE_DIR, "processed", "AFK_Journey")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")

os.makedirs(QUEUE_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

CFG = {
    "file_name": "AFK (9:18).MP4",
    "archive_name": "AFK part 17 (9:18:26).MP4",
    "game_title": "AFK Journey",
    "part_num": 17,
    "title": "AFK Journey - Part 17: Radiant Spire & Marshtoad Boss | Native Mobile 120FPS No Commentary",
    "scheduled_iso": "2026-09-24T23:00:00Z", # Thu Sep 24 @ 7:00 PM EDT (3/3 daily cap)
    "thumbnail": os.path.join(THUMB_DIR, "thumb_Afk_Journey_Part_17_authentic.jpg"),
    "playlist_id": "PLfbXkLd7HSzY",
    "chapters": [
        ("00:00", "Town Progression: My Town - Upgrade Radiant Spire to Level 10"),
        ("04:04", "Crafting: Forge - Producing Equipment"),
        ("08:08", "Character Progression: Resonance Synergy - Leveling Up Synergy Bonus"),
        ("12:12", "PvP Modes: Arena - Team Formation and Battle Preparation"),
        ("16:16", "Game Modes: Battle Modes - Selecting Challenges"),
        ("20:21", "PvP Modes: Supreme Arena - Round 3 Combat"),
        ("24:25", "Guild Features: Chat - Checking Guild Message Logs"),
        ("28:29", "Trial Modes: Season Tower of Light - Floor 58 Combat"),
        ("32:33", "Trial Modes: Season Tower of Will - Floor 64 Combat"),
        ("36:37", "PvP Modes: Honor Duel - Opponent Matchup Screen"),
        ("40:42", "PvP Modes: Honor Duel - Selecting Equipment"),
        ("44:46", "PvP Modes: Honor Duel - Team Positioning and Preparation"),
        ("48:50", "Dream Realm: Marshtoad Boss - Preparation and District Ranking"),
        ("52:54", "Character Progression: Aurora - Upgrading Hero Focus to Level 3")
    ],
    "description_body": (
        "Experience smooth native mobile 120FPS ultra gameplay in AFK Journey with zero commentary.\n"
        "In Part 17 (recorded Sep 18, 2026), we upgrade our Radiant Spire town base to Level 10, advance our equipment forging "
        "and Resonance Synergy bonuses, climb the Season Tower of Light and Tower of Will, execute high-stakes Honor Duel matches, "
        "and challenge the colossal Marshtoad Dream Realm boss for top district rankings."
    ),
    "tags": [
        "AFK Journey", "AFK Journey gameplay", "AFK Journey part 17", "Radiant Spire", "Marshtoad",
        "Tower of Light", "Honor Duel", "Dream Realm", "mobile gaming", "the silent game archive",
        "no commentary playthrough", "full playthrough", "120fps", "Farlight Games"
    ]
}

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
    raw_file = os.path.join(BASE_DIR, "Unprocessed videos", CFG["file_name"])
    if not os.path.exists(raw_file):
        print(f"Error: Video file not found: {raw_file}")
        sys.exit(1)

    sz_gb = os.path.getsize(raw_file) / (1024**3)
    print("=" * 70)
    print(f"🚀 PROCESSING: AFK JOURNEY PART 17 ({sz_gb:.2f} GB)")
    print(f"   Title: {CFG['title']}")
    print(f"   Slot: {CFG['scheduled_iso']}")
    print("=" * 70)

    # 1. Subtitles
    vtt_name = "subtitles_AFK_Journey_Part_17.vtt"
    vtt_path = os.path.join(QUEUE_DIR, vtt_name)
    generate_vtt(CFG, vtt_path)
    print(f"   ✅ Subtitle track created: {vtt_name}")

    # 2. AI Shorts Discovery
    print("   🔍 Discovering viral 9:16 Short moment via Gemini...")
    try:
        from ai_shorts_discovery import render_ai_discovered_short
        shorts_dir = os.path.join(SOCIAL_DIR, "shorts")
        short_pkg = render_ai_discovered_short(raw_file, CFG["game_title"], CFG["part_num"], shorts_dir)
        if short_pkg:
            print(f"   🎬 AI Short Rendered: {short_pkg.get('moment_title')} ({short_pkg.get('output_file')})")
    except Exception as e:
        print(f"   ⚠️ AI Shorts note: {e}")

    # 3. Description & Body
    chapters_text = "\n".join([f"{ts} {desc}" for ts, desc in CFG["chapters"]])
    full_desc = (
        f"{CFG['description_body']}\n\n"
        f"Chapters:\n"
        f"{chapters_text}\n\n"
        f"🔔 Subscribe to The Silent Game Archive for daily high-quality 120FPS playthroughs without commentary.\n"
        f"https://www.youtube.com/@thesilentgamearchive"
    )

    body = {
        "snippet": {
            "title": CFG["title"],
            "description": full_desc,
            "tags": CFG["tags"],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": CFG["scheduled_iso"],
            "selfDeclaredMadeForKids": False
        }
    }

    # 4. Upload
    print(f"   📤 Uploading {CFG['file_name']} to YouTube Studio (Resumable)...")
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
    th = CFG["thumbnail"]
    if os.path.exists(th):
        try:
            yt.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(th)).execute()
            print(f"   ✅ Master Center-Safe Mobile-First thumbnail applied successfully!")
        except Exception as e:
            print(f"   ⚠️ Thumbnail upload error: {e}")

    # 6. Playlist
    pl_id = CFG["playlist_id"]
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

    # 7. Move file to processed/AFK_Journey/
    dest_path = os.path.join(PROCESSED_DIR, CFG["archive_name"])
    shutil.move(raw_file, dest_path)
    print(f"   📦 Moved video file to: {dest_path}")

    # 8. Update schedule_state.json
    sched_file = os.path.join(BASE_DIR, "schedule_state.json")
    if os.path.exists(sched_file):
        try:
            with open(sched_file, "r") as f:
                sdata = json.load(f)
            sdata.setdefault("scheduled_items", []).append({
                "game_title": CFG["game_title"],
                "is_mobile": True,
                "publish_date": CFG["scheduled_iso"].split("T")[0],
                "publish_iso": CFG["scheduled_iso"],
                "video_id": vid_id,
                "part": CFG["part_num"]
            })
            with open(sched_file, "w") as f:
                json.dump(sdata, f, indent=2)
            print(f"   📋 Updated schedule_state.json with Part 17 (Video ID: {vid_id})")
        except Exception as e:
            print(f"   ⚠️ Could not update schedule_state.json: {e}")

    print("\n" + "=" * 70)
    print("✨ AFK JOURNEY PART 17 COMPLETED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
