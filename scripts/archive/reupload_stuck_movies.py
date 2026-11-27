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

REUPLOAD_CONFIGS = [
    {
        "name": "Stray",
        "old_video_id": "by8pvaqTHG8",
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
    },
    {
        "name": "The Outer Worlds",
        "old_video_id": "uMd1vOYizt4",
        "video_file": os.path.join(BASE_DIR, "upload_queue/processed/The_Outer_Worlds/compilation_The_Outer_Worlds_Full_Game_remuxed.mp4"),
        "title": "The Outer Worlds - FULL GAME Playthrough (4K 60FPS No Commentary) | Complete Movie",
        "scheduled_iso": "2026-10-31T15:00:00Z", # Sat Oct 31 @ 11:00 AM EDT
        "playlist_id": "PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
        "thumbnail": os.path.join(BASE_DIR, "thumbnails/thumb_movie_The_Outer_Worlds.jpg"),
        "description": (
            "🎯 FULL GAME MOVIE: Complete Playthrough of The Outer Worlds in 4K 60FPS Ultra Settings with No Commentary.\n"
            "This complete movie edition includes all main story missions, cinematic cutscenes, side encounters, and full ending.\n\n"
            "📍 Master Movie Chapters & Timestamps:\n"
            "00:00 - Part 1: The Stranger Arrives (Crushing Captain Hawthorne)\n"
            "15:24 - Part 2: Welcome to Edgewater (Silas, Fees & The Plague)\n"
            "01:08:43 - Part 3: The Power Regulator (Meeting Reed Tobson & Parvati)\n"
            "01:35:16 - Part 4: Bounty Hunting & The Geothermal Plant\n"
            "03:45:16 - Part 5: Arrival at Groundbreaker (Gladys & The Nav Key)\n"
            "06:04:50 - Part 6: Fixing The Groundbreaker (Junlei Tennyson & Prismatic Hammer)\n"
            "06:54:14 - Part 7: Repairing The Groundbreaker (The Back Bays)\n"
            "07:34:51 - Part 8: The Doom That Came to Roseway (Anton Crane's Secret)\n\n"
            "🔔 Subscribe to The Silent Game Archive for daily immersive 4K gaming playthroughs & full game compilations!\n"
            "https://www.youtube.com/@thesilentgamearchive\n\n"
            "#TheOuterWorlds #FullGame #NoCommentary #Playthrough #CompleteGame #4K"
        ),
        "tags": [
            "The Outer Worlds", "The Outer Worlds Full Game", "The Outer Worlds Movie", "The Outer Worlds 4K",
            "The Outer Worlds Complete Movie", "Obsidian Entertainment", "the silent game archive",
            "no commentary playthrough", "full playthrough"
        ]
    }
]

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    yt = get_service()
    print("🚀 RE-UPLOADING REMUXED COMPILATIONS (FASTSTART + AAC AUDIO)")
    print("=" * 65)

    for cfg in REUPLOAD_CONFIGS:
        vf = cfg["video_file"]
        if not os.path.exists(vf):
            print(f"⏳ File not ready yet: {vf}")
            continue

        sz_gb = os.path.getsize(vf) / (1024 * 1024 * 1024)
        print(f"\nUploading: {cfg['name']} ({sz_gb:.2f} GB)")
        print(f"Title: {cfg['title']}")
        print(f"Scheduled: {cfg['scheduled_iso']}")

        body = {
            "snippet": {
                "title": cfg["title"],
                "description": cfg["description"],
                "tags": cfg["tags"],
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": cfg["scheduled_iso"],
                "selfDeclaredMadeForKids": False
            }
        }

        try:
            media = MediaFileUpload(vf, chunksize=25 * 1024 * 1024, resumable=True)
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
                        print(f"   Progress: {prog}% ({int(now - start_t)}s elapsed)...")
                        last_t = now

            new_vid = resp.get("id")
            print(f"🎉 SUCCESS! New Video ID: {new_vid}")

            # Set thumbnail
            th = cfg["thumbnail"]
            if os.path.exists(th):
                try:
                    yt.thumbnails().set(videoId=new_vid, media_body=MediaFileUpload(th)).execute()
                    print(f"✅ Master thumbnail applied!")
                except Exception as e:
                    print(f"⚠️ Thumbnail set warning: {e}")

            # Assign playlist
            pl = cfg["playlist_id"]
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
                    print(f"✅ Added to playlist: {pl}")
                except Exception as e:
                    print(f"⚠️ Playlist insert warning: {e}")

            # Delete old stuck limbo video
            old_id = cfg["old_video_id"]
            print(f"🗑️ Deleting stuck limbo video ID: {old_id}...")
            try:
                yt.videos().delete(id=old_id).execute()
                print(f"✅ Successfully deleted old stuck video {old_id}!")
            except Exception as e:
                print(f"⚠️ Could not delete old video {old_id}: {e}")

            # Save state
            state_file = os.path.join(BASE_DIR, "stuck_movies_reupload_status.json")
            state = {}
            if os.path.exists(state_file):
                with open(state_file, "r") as f:
                    state = json.load(f)
            state[cfg["name"]] = {
                "old_id": old_id,
                "new_id": new_vid,
                "title": cfg["title"],
                "scheduled": cfg["scheduled_iso"],
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            with open(state_file, "w") as f:
                json.dump(state, f, indent=2)

        except Exception as e:
            print(f"❌ Upload failed for {cfg['name']}: {e}")
            if "quotaExceeded" in str(e):
                print("🛑 YouTube Data API Daily Quota Exceeded for today. Will need to run at daily quota reset (03:00 AM EDT / midnight PT).")
                break

if __name__ == "__main__":
    main()
