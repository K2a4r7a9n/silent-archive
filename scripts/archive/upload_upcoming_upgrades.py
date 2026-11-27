#!/usr/bin/env python3
"""
Uploads the newly upgraded next-gen thumbnails to YouTube for all upcoming scheduled videos.
Updates quota ledger for token_secondary.json.
"""
import os
import time
from googleapiclient.http import MediaFileUpload
from youtube_uploader import get_authenticated_service
from quota_ledger import QuotaLedger

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

UPCOMING_UPLOADS = [
    {
        "title": "AFK Journey Part 37",
        "video_id": "OgjTg07cS-s",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_37.jpg")
    },
    {
        "title": "AFK Journey Part 38",
        "video_id": "QfGy5t_5tWY",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_38.jpg")
    },
    {
        "title": "AFK Journey Part 39",
        "video_id": "U81GyDOzAy4",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_39.jpg")
    },
    {
        "title": "AFK Journey Part 40",
        "video_id": "ZA4aObpDD-Q",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_AFK_Journey_Part_40.jpg")
    },
    {
        "title": "The Witcher 3: Wild Hunt Part 1",
        "video_id": "yAEaJqweI10",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_The_Witcher_3_Part_1.jpg")
    },
    {
        "title": "Click The Button - Complete Movie",
        "video_id": "aY3ogu3sKA0",
        "thumb_path": os.path.join(THUMB_DIR, "thumb_movie_Click_The_Button.jpg")
    }
]

def main():
    token_name = "token_secondary.json"
    print(f"🚀 Initializing YouTube Service with {token_name}...")
    yt = get_authenticated_service(token_name)
    ledger = QuotaLedger()

    for item in UPCOMING_UPLOADS:
        vid = item["video_id"]
        tpath = item["thumb_path"]
        title = item["title"]

        if not os.path.exists(tpath):
            print(f"❌ Thumbnail not found for {title}: {tpath}")
            continue

        fsize = os.path.getsize(tpath)
        print(f"📤 Uploading upgraded thumbnail for [{title}] ({vid})... ({fsize/1024:.1f} KB)")
        try:
            media = MediaFileUpload(tpath, mimetype="image/jpeg", resumable=False)
            req = yt.thumbnails().set(videoId=vid, media_body=media)
            resp = req.execute()
            ledger.record_usage(token_name, "set_thumbnail")
            print(f"✅ Successfully set thumbnail on YouTube for {title} ({vid})!")
        except Exception as e:
            print(f"❌ Error uploading thumbnail for {title}: {e}")
        time.sleep(2)

    print("\n🎉 All upcoming video thumbnails updated successfully!")

if __name__ == "__main__":
    main()
