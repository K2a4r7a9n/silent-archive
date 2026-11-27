#!/usr/bin/env python3
import os
import sys
import json
import time
from datetime import datetime, timezone
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from youtube_uploader import get_authenticated_service, verify_target_channel

OLD_VIDEO_ID = "FNUl-uREQes"
VIDEO_PATH = os.path.join(BASE_DIR, "processed/AFK_Journey/AFK part 32 (9:28:26).MP4")
THUMB_PATH = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_32.jpg")
VTT_PATH = os.path.join(BASE_DIR, "upload_queue/subtitles_AFK_Journey_Part_32.vtt")
PLAYLIST_ID = "PLfbXkLd7HSzY"
PUBLISH_ISO = "2026-10-02T18:00:00Z"
TITLE = "AFK Journey - Part 32: Talking Root Boss & Dream Hunt (SEP 28) | Native Mobile 120FPS No Commentary"

def main():
    print("=" * 60)
    print("THE SILENT GAME ARCHIVE — RE-UPLOAD & RECOVERY ENGINE")
    print(f"Target: AFK Journey Part 32 ({os.path.basename(VIDEO_PATH)})")
    print(f"File Size: {os.path.getsize(VIDEO_PATH):,} bytes")
    print("=" * 60)

    yt = get_authenticated_service()
    verify_target_channel(yt)

    # 1. Delete dead/incomplete container on YouTube
    print(f"\n🗑️ Deleting incomplete draft container: {OLD_VIDEO_ID}...")
    try:
        yt.videos().delete(id=OLD_VIDEO_ID).execute()
        print("✅ Incomplete container deleted successfully from YouTube Studio!")
    except Exception as e:
        print(f"⚠️ Note on deleting {OLD_VIDEO_ID}: {e}")

    # 2. Prepare metadata
    desc = """Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.
Episode 32: Talking Root Boss & Dream Hunt (Recorded September 28, 2026).

CHAPTERS:
00:00:00 - Game Start: AFK Journey - Title Screen
00:07:08 - Main Quest / AFK Progress: Upgrade Radiant Spire - Farming & Upgrade Quest
00:14:16 - Elite Challenge: Talking Root - Battle Preparation
00:21:25 - Elite Challenge: Talking Root - Boss Battle
00:28:33 - Arena / PvP: Arena Battle - Selecting Opponent
00:35:42 - Elite Challenge: Dream Hunt - Boss Battle
00:42:50 - Story Combat / Exploration: Verdshroom Grove - Stronghold Guards Battle
00:49:59 - Character Management: Equipment - Managing Support Equipment
00:57:07 - Seasonal Event / Tower: Season Tower of Light - Floor 22 Battle
01:04:15 - Union Campaign: Union Campaign - Floor 7 Battle Preparation
01:11:24 - Guild Activities: Guild Quests - Claiming Guild Quest Rewards
01:18:32 - AFK Progression: Stage Battle - Beginning Stage Battle
01:25:41 - AFK Progression: Stage Battle - Battle Victory & AFK Rewards
01:32:49 - Event: Lucky Flip - Using Lucky Keys
01:39:58 - Story Quest / Veil of Memories: Full Bloom - Challenge Jenkin
01:47:06 - Story Dialogue: Full Bloom - Dialogue with Rain
01:54:15 - Story Cutscene: Full Bloom - Story Scene

Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY
Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive

#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"""

    tags = [
        "AFK Journey",
        "AFK Journey Gameplay",
        "Native Mobile 120FPS",
        "No Commentary Playthrough",
        "Talking Root Boss",
        "Dream Hunt",
        "Esperia World",
        "F2P Strategy",
        "Part 32"
    ]

    body = {
        "snippet": {
            "title": TITLE,
            "description": desc,
            "tags": tags,
            "categoryId": "20",
            "defaultAudioLanguage": "en-US"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": PUBLISH_ISO,
            "selfDeclaredMadeForKids": False
        }
    }

    # 3. Stream Upload with chunk tracking
    chunk_size = 256 * 1024 * 100  # 25.6 MB chunks
    media = MediaFileUpload(VIDEO_PATH, chunksize=chunk_size, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"\n🚀 Initiating clean chunk streaming for {os.path.basename(VIDEO_PATH)}...")
    start_time = time.time()
    response = None
    last_pct = 0

    while response is None:
        try:
            status, response = req.next_chunk()
            if status:
                pct = int(status.progress() * 100)
                elapsed = time.time() - start_time
                mb_sent = (status.progress() * os.path.getsize(VIDEO_PATH)) / (1024 * 1024)
                speed_mb_s = mb_sent / elapsed if elapsed > 0 else 0
                if pct - last_pct >= 5 or pct >= 100:
                    print(f"⏳ Upload Progress: {pct}% | {mb_sent:,.1f} MB uploaded | Speed: {speed_mb_s:.2f} MB/s | Elapsed: {int(elapsed)}s", flush=True)
                    last_pct = pct
        except HttpError as he:
            if he.resp.status in [500, 502, 503, 504]:
                print(f"⚠️ Transient HTTP {he.resp.status}. Backing off 5s...", flush=True)
                time.sleep(5)
            else:
                raise
        except Exception as e:
            print(f"⚠️ Network error ({e}). Backing off 5s...", flush=True)
            time.sleep(5)

    new_video_id = response.get("id")
    total_time = time.time() - start_time
    print(f"\n🎉 VIDEO FULLY UPLOADED TO 100%!")
    print(f"New Video ID: {new_video_id} (Upload Time: {int(total_time)}s)")

    # 4. Upload Master Thumbnail
    if os.path.exists(THUMB_PATH):
        print(f"🎨 Applying Master Thumbnail: {os.path.basename(THUMB_PATH)}...")
        try:
            thumb_media = MediaFileUpload(THUMB_PATH, mimetype="image/jpeg", resumable=True)
            yt.thumbnails().set(videoId=new_video_id, media_body=thumb_media).execute()
            print("✅ Master Center-Safe thumbnail applied!")
        except Exception as te:
            print(f"⚠️ Thumbnail upload note: {te}")

    # 5. Upload Subtitles / Captions
    if os.path.exists(VTT_PATH):
        print(f"📝 Uploading Chapter Subtitles: {os.path.basename(VTT_PATH)}...")
        try:
            sub_media = MediaFileUpload(VTT_PATH, mimetype="text/vtt", resumable=True)
            yt.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": new_video_id,
                        "language": "en",
                        "name": "English (Chapters & Transcripts)",
                        "isDraft": False
                    }
                },
                media_body=sub_media
            ).execute()
            print("✅ English subtitles uploaded!")
        except Exception as se:
            print(f"⚠️ Subtitles note: {se}")

    # 6. Add to Playlist
    print(f"📋 Adding {new_video_id} to playlist {PLAYLIST_ID}...")
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": PLAYLIST_ID,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": new_video_id
                    }
                }
            }
        ).execute()
        print(f"✅ Added {new_video_id} to playlist {PLAYLIST_ID}!")
    except Exception as pe:
        print(f"⚠️ Playlist note: {pe}")

    # 7. Update Configurations & State
    # A. upload_queue/package_AFK_Journey_Part_32.json
    pkg_file = os.path.join(BASE_DIR, "upload_queue/package_AFK_Journey_Part_32.json")
    if os.path.exists(pkg_file):
        with open(pkg_file) as f:
            pkg_data = json.load(f)
        pkg_data["youtube_video_id"] = new_video_id
        pkg_data["status"] = "uploaded"
        with open(pkg_file, "w") as f:
            json.dump(pkg_data, f, indent=2)
        print("✅ Updated package_AFK_Journey_Part_32.json")

    # B. schedule_state.json
    state_file = os.path.join(BASE_DIR, "schedule_state.json")
    if os.path.exists(state_file):
        with open(state_file) as f:
            st = json.load(f)
        for it in st.get("scheduled_items", []):
            if it.get("video_id") == OLD_VIDEO_ID or (it.get("game_title") == "AFK Journey" and it.get("part") == 32):
                it["video_id"] = new_video_id
        with open(state_file, "w") as f:
            json.dump(st, f, indent=2)
        print("✅ Updated schedule_state.json")

    # C. shorts_to_longform_mapping.json
    mapping_file = os.path.join(BASE_DIR, "shorts_to_longform_mapping.json")
    if os.path.exists(mapping_file):
        with open(mapping_file) as f:
            mp = json.load(f)
        for entry in mp.get("mappings", []):
            if entry.get("longform_id") == OLD_VIDEO_ID or (entry.get("game") == "AFK Journey" and entry.get("part") == 32):
                entry["longform_id"] = new_video_id
                entry["longform_url"] = f"https://www.youtube.com/watch?v={new_video_id}"
        with open(mapping_file, "w") as f:
            json.dump(mp, f, indent=2)
        print("✅ Updated shorts_to_longform_mapping.json")

    # D. endscreen_blueprints.json
    bp_file = os.path.join(BASE_DIR, "endscreen_blueprints.json")
    if os.path.exists(bp_file):
        with open(bp_file) as f:
            bp_data = json.load(f)
        for b in bp_data.get("blueprints", []):
            if b.get("video_id") == OLD_VIDEO_ID:
                b["video_id"] = new_video_id
        with open(bp_file, "w") as f:
            json.dump(bp_data, f, indent=2)
        print("✅ Updated endscreen_blueprints.json")

    print("\n" + "=" * 60)
    print("🎯 RE-UPLOAD AND RECOVERY COMPLETED SUCCESSFULLY!")
    print(f"Live Video ID: {new_video_id}")
    print(f"Scheduled Slot: {PUBLISH_ISO}")
    print("=" * 60)

if __name__ == "__main__":
    main()
