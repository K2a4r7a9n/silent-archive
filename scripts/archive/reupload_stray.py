#!/usr/bin/env python3
import os
import sys
import json
import time
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")

CONFIG = {
    "name": "Stray",
    "video_file": os.path.join(BASE_DIR, "upload_queue/processed/Stray/compilation_Stray_Full_Game_remuxed.mp4"),
    "title": "Stray - FULL GAME Playthrough (4K 60FPS No Commentary) | Complete Movie",
    "scheduled_iso": "2026-10-17T15:00:00Z", # Sat Oct 17 @ 11:00 AM EDT
    "playlist_id": "PLI_33jKpBThvraGv082oTi4R0eEUUSqrP",
    "thumbnail": os.path.join(BASE_DIR, "thumbnails/thumb_movie_Stray.jpg"),
    "description": (
        "🎯 FULL GAME MOVIE: Complete Playthrough of Stray in 4K 60FPS Ultra Settings with No Commentary.\n"
        "This complete movie edition includes all main story missions, cinematic cutscenes, side encounters, and full ending.\n\n"
        "📍 Master Movie Chapters & Timestamps:\n"
        "00:00 - Part 1: Inside the Wall & The Fall\n"
        "44:49 - Part 2: Dead City & Flat Meetup with B-12\n"
        "01:46:29 - Part 3: The Slums & Guardian Memories\n"
        "04:10:47 - Part 4: Rooftops, Zurk Chases & Dead End\n"
        "05:42:25 - Part 5: Midtown, Jailbreak & Control Room Finale\n\n"
        "🔔 Subscribe to The Silent Game Archive for daily immersive 4K gaming playthroughs & full game compilations!\n"
        "https://www.youtube.com/@thesilentgamearchive\n\n"
        "#Stray #FullGame #NoCommentary #Playthrough #CompleteGame #4K"
    ),
    "tags": [
        "Stray", "Stray Full Game", "Stray Movie", "Stray Complete Movie",
        "Stray 4k 60fps", "Stray gameplay", "the silent game archive",
        "no commentary playthrough", "full playthrough", "Annapurna Interactive", "BlueTwelve Studio"
    ]
}

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    yt = get_service()
    vf = CONFIG["video_file"]
    if not os.path.exists(vf):
        print(f"❌ Video file does not exist: {vf}")
        return

    sz_gb = os.path.getsize(vf) / (1024 * 1024 * 1024)
    print("🚀 RE-UPLOADING STRAY FULL GAME MOVIE (AAC + FASTSTART)")
    print("=" * 65)
    print(f"File: {vf} ({sz_gb:.2f} GB)")
    print(f"Title: {CONFIG['title']}")
    print(f"Scheduled Slot: {CONFIG['scheduled_iso']}")

    body = {
        "snippet": {
            "title": CONFIG["title"],
            "description": CONFIG["description"],
            "tags": CONFIG["tags"],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": CONFIG["scheduled_iso"],
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(vf, chunksize=25 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    resp = None
    start_t = time.time()
    last_t = start_t
    print("📤 Uploading chunks to YouTube Studio...")
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            prog = int(status.progress() * 100)
            now = time.time()
            if now - last_t >= 15:
                print(f"   Progress: {prog}% ({int(now - start_t)}s elapsed)...")
                last_t = now

    new_vid = resp.get("id")
    print(f"\n🎉 SUCCESS! Uploaded Stray New Video ID: {new_vid}")

    # Set master thumbnail
    th = CONFIG["thumbnail"]
    if os.path.exists(th):
        try:
            yt.thumbnails().set(videoId=new_vid, media_body=MediaFileUpload(th)).execute()
            print(f"✅ Master 4K thumbnail successfully applied!")
        except Exception as e:
            print(f"⚠️ Thumbnail error: {e}")

    # Assign playlist
    pl = CONFIG["playlist_id"]
    if pl:
        try:
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pl,
                        "resourceId": {"kind": "youtube#video", "videoId": new_vid}
                    }
                }
            ).execute()
            print(f"✅ Successfully added to playlist: {pl}")
        except Exception as e:
            print(f"⚠️ Playlist error: {e}")

    # Save state
    state_file = os.path.join(BASE_DIR, "stuck_movies_reupload_status.json")
    state = {}
    if os.path.exists(state_file):
        with open(state_file, "r") as f:
            state = json.load(f)
    state["Stray"] = {
        "old_id": "by8pvaqTHG8",
        "new_id": new_vid,
        "title": CONFIG["title"],
        "scheduled": CONFIG["scheduled_iso"],
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    with open(state_file, "w") as f:
        json.dump(state, f, indent=2)

    print("✨ Stray re-upload and configuration completely finished!")

if __name__ == "__main__":
    main()
