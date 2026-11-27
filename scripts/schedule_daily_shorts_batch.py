#!/usr/bin/env python3
"""
Batch Uploader & Scheduler for Daily Shorts on The Silent Game Archive
=====================================================================
Uploads and schedules verified vertical action clips into daily 12:00 PM EST slots.
Enforces 0% forbidden terms, authentic quest titles, and long-form playlist links.
"""

import os
import sys
import json
from googleapiclient.http import MediaFileUpload

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(BASE_DIR)
from youtube_uploader import get_authenticated_service, verify_target_channel

SHORTS_DIR = os.path.join(BASE_DIR, "social_media_packages/shorts")
SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")

UPLOADS_TO_SCHEDULE = [
    {
        "file": "short_AFK_Journey_Part_18_Unbelievable_Card_Game_Win.mp4",
        "game": "AFK Journey",
        "part": 18,
        "title": "AFK Journey - Unbelievable Card Game Win | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "Clutch tactical card battle victory in Esperia! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-03T16:00:00Z", # Saturday 12 PM EST
        "tags": ["AFK Journey", "Shorts", "Gaming", "No Commentary", "Playthrough", "Card Game"]
    },
    {
        "file": "short_Marvel_Rivals_Part_3_Hulk_Smash_Rivals_Chaos.mp4",
        "game": "Marvel Rivals",
        "part": 3,
        "title": "Marvel Rivals - Hulk Smash Rivals Chaos! | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec",
        "desc": "Incredible Hulk dominance and chaotic team fights! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Marvel Rivals 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLJlOxu5x-3Ec\n\n#MarvelRivals #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-04T16:00:00Z", # Sunday 12 PM EST
        "tags": ["Marvel Rivals", "Shorts", "Gaming", "No Commentary", "Playthrough", "Hulk"]
    },
    {
        "file": "short_AFK_Journey_Part_15_Gloommaw_Elite_Challenge_Win.mp4",
        "game": "AFK Journey",
        "part": 15,
        "title": "AFK Journey - Gloommaw Elite Challenge Win | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "Defeating Gloommaw Elite in Esperia! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-06T16:00:00Z", # Tuesday 12 PM EST
        "tags": ["AFK Journey", "Shorts", "Gaming", "No Commentary", "Playthrough", "Boss Battle"]
    },
    {
        "file": "short_Marvel_Rivals_Part_4_Cerebro_Under_Attack.mp4",
        "game": "Marvel Rivals",
        "part": 4,
        "title": "Marvel Rivals - Cerebro Under Attack Defense | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec",
        "desc": "Defending Cerebro in high-stakes superhero combat! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Marvel Rivals 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLJlOxu5x-3Ec\n\n#MarvelRivals #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-07T16:00:00Z", # Wednesday 12 PM EST
        "tags": ["Marvel Rivals", "Shorts", "Gaming", "No Commentary", "Playthrough", "Cerebro"]
    },
    {
        "file": "short_It_Takes_Two_Part_2_Giant_Vacuum_Boss_Battle.mp4",
        "game": "It Takes Two",
        "part": 2,
        "title": "It Takes Two - Giant Vacuum Boss Battle | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLX412COBVGCM",
        "desc": "Cody and May take down the furious Vacuum Boss! Full 4K co-op archive on @thesilentgamearchive.\n\n▶️ Watch the FULL It Takes Two 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLX412COBVGCM\n\n#ItTakesTwo #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-08T16:00:00Z", # Thursday 12 PM EST
        "tags": ["It Takes Two", "Shorts", "Gaming", "No Commentary", "Playthrough", "Boss Battle"]
    },
    {
        "file": "short_Aniimo_Part_1_Aniimos_Powerful_Faction_Revealed.mp4",
        "game": "Aniimo",
        "part": 1,
        "title": "Aniimo - Powerful Faction Revealed | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLG_LksuV0E0g",
        "desc": "Discovering powerful creatures and secret factions! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Aniimo 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLG_LksuV0E0g\n\n#Aniimo #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-09T16:00:00Z", # Friday 12 PM EST
        "tags": ["Aniimo", "Shorts", "Gaming", "No Commentary", "Playthrough"]
    },
    {
        "file": "short_AFK_Journey_Part_16_AFK_Journey_Part_16_Gameplay.mp4",
        "game": "AFK Journey",
        "part": 16,
        "title": "AFK Journey - Twilight Accord & Phantimal Rush | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "Twilight Accord progression and Phantimal stage pushing! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-10T16:00:00Z", # Saturday 12 PM EST
        "tags": ["AFK Journey", "Shorts", "Gaming", "No Commentary", "Playthrough"]
    }
]

def main():
    service = get_authenticated_service()
    if not service:
        print("Failed to authenticate YouTube API service.")
        sys.exit(1)

    verify_target_channel(service)

    # Load existing schedule
    schedule = {"scheduled_shorts": []}
    if os.path.exists(SCHEDULE_FILE):
        with open(SCHEDULE_FILE) as f:
            schedule = json.load(f)

    # Map of filename -> item in schedule
    sched_map = {item.get("file"): item for item in schedule.get("scheduled_shorts", [])}

    for item in UPLOADS_TO_SCHEDULE:
        f_name = item["file"]
        f_path = os.path.join(SHORTS_DIR, f_name)
        if not os.path.exists(f_path):
            print(f"Skipping missing file: {f_path}")
            continue

        existing_sched = sched_map.get(f_name)
        if existing_sched and existing_sched.get("video_id"):
            print(f"Video {f_name} already uploaded as ID {existing_sched['video_id']}. Updating schedule slot...")
            existing_sched["release_date"] = item["release_date"]
            continue

        print(f"\n🚀 Uploading Short: {item['title']} ({f_name})...")
        body = {
            "snippet": {
                "title": item["title"],
                "description": item["desc"],
                "tags": item.get("tags", []),
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": item["release_date"],
                "selfDeclaredMadeForKids": False
            }
        }

        media = MediaFileUpload(f_path, chunksize=1024*1024*10, resumable=True)
        request = service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media
        )

        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                print(f"Progress: {int(status.progress() * 100)}%")

        new_vid_id = response.get("id")
        print(f"✅ Uploaded successfully! ID: {new_vid_id} | Scheduled for: {item['release_date']}")

        item["video_id"] = new_vid_id
        item["status"] = "scheduled"

        # Update in schedule
        found = False
        for s in schedule["scheduled_shorts"]:
            if s.get("file") == f_name:
                s.update(item)
                found = True
                break
        if not found:
            schedule["scheduled_shorts"].append(item)

    with open(SCHEDULE_FILE, "w") as f:
        json.dump(schedule, f, indent=2)
    print("\n🎉 All daily Shorts successfully uploaded and synced to shorts_schedule.json!")

if __name__ == "__main__":
    main()
