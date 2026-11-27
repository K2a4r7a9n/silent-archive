#!/usr/bin/env python3
"""
Replace defective Monday Sep 28 Short on YouTube
================================================
Replaces 61s defective video (xFmtWCtBOO0) with pristine 40s action cut
short_Crimson_Desert_Part_31_Deer_Warrior_Epic_Combat.mp4.
"""

import os
import sys
import json
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(BASE_DIR)
from youtube_uploader import get_authenticated_service, verify_target_channel

SHORT_PATH = os.path.join(BASE_DIR, "social_media_packages/shorts/short_Crimson_Desert_Part_31_Deer_Warrior_Epic_Combat.mp4")
SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")
OLD_VIDEO_ID = "xFmtWCtBOO0"

def main():
    service = get_authenticated_service()
    if not service:
        print("Failed to authenticate YouTube API service.")
        sys.exit(1)

    verify_target_channel(service)

    if not os.path.exists(SHORT_PATH):
        print(f"Error: Short file not found at {SHORT_PATH}")
        sys.exit(1)

    title = "Crimson Desert - Deer Warrior Epic Combat | #Shorts"
    playlist_url = "https://www.youtube.com/playlist?list=PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o"
    desc = (
        "Deer Warrior boss battle highlights in Pywel! Full 4K 60FPS archive on @thesilentgamearchive.\n\n"
        f"▶️ Watch the FULL Crimson Desert 4K Playthrough Series:\n{playlist_url}\n\n"
        "#CrimsonDesert #Shorts #Gaming #NoCommentary"
    )
    publish_iso = "2026-09-28T16:00:00Z"
    tags = ["Crimson Desert", "Shorts", "Gaming", "No Commentary", "Playthrough", "Boss Battle", "Action RPG"]

    print(f"Uploading new 40s Short: {os.path.basename(SHORT_PATH)}...")
    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": tags,
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(SHORT_PATH, chunksize=1024*1024*10, resumable=True)
    request = service.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")

    new_video_id = response.get("id")
    print(f"🎉 New Short successfully uploaded! ID: {new_video_id}")

    # Check contentDetails for duration
    check = service.videos().list(id=new_video_id, part="contentDetails,status").execute()
    items = check.get("items", [])
    if items:
        dur = items[0].get("contentDetails", {}).get("duration")
        print(f"Verified Duration: {dur} (Expected PT40S/PT41S)")

    # Delete or unlist old defective video
    try:
        print(f"Deleting defective 61s video {OLD_VIDEO_ID} from YouTube...")
        service.videos().delete(id=OLD_VIDEO_ID).execute()
        print(f"Successfully deleted {OLD_VIDEO_ID}!")
    except Exception as e:
        print(f"Note deleting {OLD_VIDEO_ID}: {e}. Attempting to unlist/private it instead.")
        try:
            service.videos().update(
                part="status",
                body={
                    "id": OLD_VIDEO_ID,
                    "status": {"privacyStatus": "private"}
                }
            ).execute()
            print(f"Successfully set {OLD_VIDEO_ID} to private.")
        except Exception as e2:
            print(f"Could not update status: {e2}")

    # Update shorts_schedule.json
    if os.path.exists(SCHEDULE_FILE):
        with open(SCHEDULE_FILE, "r") as f:
            sched = json.load(f)

        for item in sched.get("scheduled_shorts", []):
            if item.get("video_id") == OLD_VIDEO_ID or item.get("release_date") == publish_iso:
                item["file"] = os.path.basename(SHORT_PATH)
                item["game"] = "Crimson Desert"
                item["part"] = 31
                item["video_id"] = new_video_id
                item["title"] = title
                item["playlist_url"] = playlist_url
                item["desc"] = desc
                item["status"] = "scheduled"
                break

        with open(SCHEDULE_FILE, "w") as f:
            json.dump(sched, f, indent=2)
        print("Updated shorts_schedule.json successfully.")

if __name__ == "__main__":
    main()
