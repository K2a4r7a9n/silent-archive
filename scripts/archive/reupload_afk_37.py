#!/usr/bin/env python3
"""
AFK Journey Part 37 Limbo Remediation Script
===========================================
Re-uploads AFK Journey Part 37 to replace the dead/hung video L-W2biV6sx8.
Sets compliant title, sanitized description, 120FPS tags, master thumbnail,
and inserts cleanly into playlist PLfbXkLd7HSzY scheduled for 2026-10-06T23:00:00Z.
"""

import os
import sys
import json
import time
from googleapiclient.http import MediaFileUpload
from youtube_uploader import get_authenticated_service, upload_video

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OLD_DEAD_VIDEO_ID = "L-W2biV6sx8"
VIDEO_PATH = os.path.join(BASE_DIR, "processed/AFK_Journey/AFK part 37 (10:2:26).MP4")
THUMB_PATH = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_37_fixed.jpg")
SUBTITLE_PATH = os.path.join(BASE_DIR, "upload_queue/subtitles_AFK_Journey_Part_37.vtt")
PLAYLIST_ID = "PLfbXkLd7HSzY"
PUBLISH_ISO = "2026-10-06T23:00:00Z"

metadata = {
    "title": "AFK Journey - Part 37: Dura's Trials & Supreme Arena (OCT 1) | Native Mobile 120FPS No Commentary",
    "description": (
        "Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
        "Episode 37: Dura's Trials & Supreme Arena (Recorded OCT 1).\n\n"
        "CHAPTERS:\n"
        "00:00 - Battle Modes: AFK Stage & Dream Realm\n"
        "03:15 - Dura's Trials: Artifact Strategy & Boss Rushes\n"
        "10:40 - Supreme Arena: Competitive Tactical Formations\n"
        "20:15 - Esperia Stage Clear & Daily Milestones\n\n"
        "Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
        "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
        "#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
    ),
    "tags": [
        "AFK Journey",
        "AFK Journey Gameplay",
        "Duras Trials",
        "Esperia World",
        "F2P Strategy",
        "Native Mobile 120FPS",
        "No Commentary Playthrough",
        "Part 37",
        "Supreme Arena"
    ]
}

def main():
    print(f"🚀 [AFK 37 REMEDIATION] Initiating clean re-upload...")
    service = get_authenticated_service()
    if not service:
        print("❌ Failed to obtain authenticated service.")
        sys.exit(1)

    # 1. Upload video
    new_video_id = upload_video(service, VIDEO_PATH, metadata, THUMB_PATH, PUBLISH_ISO)
    if not new_video_id:
        print("❌ Re-upload failed.")
        sys.exit(1)

    print(f"🎉 New Video Uploaded Successfully! ID: {new_video_id}")

    # 2. Upload thumbnail
    try:
        media_thumb = MediaFileUpload(THUMB_PATH, mimetype="image/jpeg", resumable=False)
        service.thumbnails().set(videoId=new_video_id, media_body=media_thumb).execute()
        print(f"✅ Master thumbnail applied to {new_video_id}!")
    except Exception as e:
        print(f"⚠️ Thumbnail application warning: {e}")

    # 3. Add to Playlist
    try:
        service.playlistItems().insert(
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
    except Exception as e:
        print(f"⚠️ Playlist insert notice: {e}")

    # 4. Upload English subtitles
    if os.path.exists(SUBTITLE_PATH):
        try:
            sub_media = MediaFileUpload(SUBTITLE_PATH, mimetype="text/vtt", resumable=False)
            service.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": new_video_id,
                        "language": "en",
                        "name": "English",
                        "isDraft": False
                    }
                },
                media_body=sub_media
            ).execute()
            print(f"✅ Subtitles applied to {new_video_id}!")
        except Exception as e:
            print(f"⚠️ Caption notice: {e}")

    # 5. Remove old dead video from playlist and delete it
    try:
        # Search for old video in playlist to delete the item
        pl_items = service.playlistItems().list(part="id,snippet", playlistId=PLAYLIST_ID, maxResults=50).execute()
        for item in pl_items.get("items", []):
            if item.get("snippet", {}).get("resourceId", {}).get("videoId") == OLD_DEAD_VIDEO_ID:
                service.playlistItems().delete(id=item["id"]).execute()
                print(f"🧹 Removed old dead video {OLD_DEAD_VIDEO_ID} from playlist {PLAYLIST_ID}")
                break
    except Exception as e:
        print(f"⚠️ Playlist cleanup notice: {e}")

    try:
        service.videos().delete(id=OLD_DEAD_VIDEO_ID).execute()
        print(f"🗑️ Successfully deleted stuck/limbo video {OLD_DEAD_VIDEO_ID} from YouTube!")
    except Exception as e:
        print(f"⚠️ Could not delete old video {OLD_DEAD_VIDEO_ID}: {e}")

    # 6. Update schedule_state.json
    sched_path = os.path.join(BASE_DIR, "schedule_state.json")
    try:
        with open(sched_path) as f:
            sched = json.load(f)
        if "AFK_Journey" in sched and "37" in sched["AFK_Journey"]:
            sched["AFK_Journey"]["37"]["video_id"] = new_video_id
        for item in sched.get("scheduled_items", []):
            if item.get("game_title") == "AFK Journey" and item.get("video_id") == OLD_DEAD_VIDEO_ID:
                item["video_id"] = new_video_id
        with open(sched_path, "w") as f:
            json.dump(sched, f, indent=2)
        print("📅 Updated schedule_state.json with new video ID.")
    except Exception as e:
        print(f"⚠️ Schedule update notice: {e}")

if __name__ == "__main__":
    main()
