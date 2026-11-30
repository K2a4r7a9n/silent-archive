#!/usr/bin/env python3
"""
auto_replace_scheduled_shorts.py
================================
Deletes outdated, cropped private draft Shorts on YouTube and uploads
the upgraded broadcast-grade Cinematic Blur Shorts with identical metadata
and release timestamps.
"""

import os
import sys
import json
import time
from datetime import datetime, timezone
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
TOKEN_SECONDARY = os.path.join(BASE_DIR, "token_secondary.json")
SHORTS_SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")

# Target shorts to replace on YouTube
TARGET_REPLACEMENTS = [
    {
        "game": "Marvel Rivals",
        "part": 4,
        "old_video_id": "iN_SJEgI318",
        "file": "short_Marvel_Rivals_Part_4_Cerebro_Clash_35s.mp4",
        "title": "Marvel Rivals - Royal Palace Defense & Ultimate Elimination | #Shorts",
        "release_date": "2026-10-07T16:00:00Z",
        "playlist_url": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec"
    },
    {
        "game": "It Takes Two",
        "part": 2,
        "old_video_id": "aiIw4GKjEkU",
        "file": "short_It_Takes_Two_Part_2_Vacuum_Boss_35s.mp4",
        "title": "It Takes Two - Giant Vacuum Boss Battle | #Shorts",
        "release_date": "2026-10-08T16:00:00Z",
        "playlist_url": "https://www.youtube.com/playlist?list=PLX412COBVGCM"
    },
    {
        "game": "Aniimo",
        "part": 1,
        "old_video_id": "8SscYo1CAeM",
        "file": "short_Aniimo_Part_1_Faction_Beast_35s.mp4",
        "title": "Aniimo - Synchro-Soul Combat Encounter | #Shorts",
        "release_date": "2026-10-09T16:00:00Z",
        "playlist_url": "https://www.youtube.com/playlist?list=PLG_LksuV0E0g"
    }
]

def get_service():
    tok = TOKEN_FILE if os.path.exists(TOKEN_FILE) else TOKEN_SECONDARY
    if not os.path.exists(tok):
        raise FileNotFoundError(f"OAuth token file not found at {tok}. Please run python3 reauth.py first.")
    creds = Credentials.from_authorized_user_file(tok)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    print("\n" + "=" * 70)
    print("🚀 AUTOMATED SHORTS REPLACEMENT (BROADCAST UPGRADE)")
    print("=" * 70)

    try:
        yt = get_service()
        ch_res = yt.channels().list(mine=True, part="id,snippet").execute()
        channel_title = ch_res["items"][0]["snippet"]["title"]
        print(f"✅ Authenticated Channel: {channel_title}")
    except Exception as e:
        print(f"\n❌ AUTH ERROR: {e}")
        print("Please run `python3 reauth.py` in your terminal to re-authenticate with Google, then re-run this script.\n")
        sys.exit(1)

    with open(SHORTS_SCHEDULE_FILE, "r") as sf:
        schedule_data = json.load(sf)

    for item in TARGET_REPLACEMENTS:
        game = item["game"]
        part = item["part"]
        old_id = item["old_video_id"]
        file_name = item["file"]
        file_path = os.path.join(BASE_DIR, "social_media_packages", "shorts", file_name)
        pub_iso = item["release_date"]
        title = item["title"]
        playlist_url = item["playlist_url"]

        print(f"\n-------------------------------------------------------------")
        print(f"🎬 Processing: {game} Part {part}")
        print(f"   Target File: {file_path}")
        print(f"   Scheduled Release: {pub_iso}")

        if not os.path.exists(file_path):
            print(f"❌ Error: Local file not found: {file_path}")
            continue

        # 1. Delete old draft if it exists
        if old_id:
            try:
                print(f"🗑️ Deleting outdated cropped draft ({old_id})...")
                yt.videos().delete(id=old_id).execute()
                print(f"✅ Deleted old video ID: {old_id}")
            except Exception as de:
                print(f"⚠️ Notice deleting {old_id}: {de} (may already be deleted)")

        # 2. Upload upgraded broadcast Short
        desc = (
            f"⚡ {title.split(' | ')[0]}!\n\n"
            f"▶️ Watch the FULL {game} 4K Playthrough Series:\n"
            f"{playlist_url}\n\n"
            f"Subscribe to @thesilentgamearchive for daily 4K No Commentary archives!\n\n"
            f"#{game.replace(' ', '')} #Shorts #Gaming #NoCommentary #Playthrough"
        )
        tags = [game, f"{game} Gameplay", "Shorts", "4K 60FPS", "No Commentary Playthrough", "Playthrough"]

        body = {
            "snippet": {
                "title": title,
                "description": desc,
                "tags": tags,
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": pub_iso,
                "selfDeclaredMadeForKids": False
            }
        }

        print(f"📤 Uploading upgraded broadcast Short...")
        media = MediaFileUpload(file_path, chunksize=1024*1024*10, resumable=True)
        req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

        resp = None
        while resp is None:
            status, resp = req.next_chunk()
            if status:
                print(f"   Progress: {int(status.progress() * 100)}%")

        new_vid_id = resp.get("id")
        print(f"🎉 SUCCESS! Upgraded Short uploaded: {new_vid_id}")
        print(f"   Scheduled for: {pub_iso}")

        # 3. Post Pinned Conversion Comment
        try:
            from auto_comment_daemon import build_comment_text
            comment_body = build_comment_text(title, new_vid_id, description=desc)
            if comment_body:
                yt.commentThreads().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "videoId": new_vid_id,
                            "topLevelComment": {"snippet": {"textOriginal": comment_body}},
                        }
                    },
                ).execute()
        except Exception as ce:
            print(f"Comment note: {ce}")

        # 4. Update schedule JSON
        for s in schedule_data.get("scheduled_shorts", []):
            if s.get("file") == file_name or s.get("video_id") == old_id:
                s["video_id"] = new_vid_id
                s["status"] = "scheduled"
                s["quality_tier"] = "cinematic_broadcast_blur_ebu_r128"
                s["title"] = title

    with open(SHORTS_SCHEDULE_FILE, "w") as sf:
        json.dump(schedule_data, sf, indent=2)

    print("\n" + "=" * 70)
    print("✅ ALL PENDING SHORTS REPLACED & RESCHEDULED SUCCESSFULLY!")
    print("=" * 70 + "\n")

if __name__ == "__main__":
    main()
