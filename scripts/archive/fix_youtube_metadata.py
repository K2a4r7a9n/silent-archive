#!/usr/bin/env python3
"""
fix_youtube_metadata.py
Directly patches metadata and broadcast thumbnails on YouTube Studio for AFK Journey Parts 45, 46, and 47.
"""

import os
import sys
import json
from googleapiclient.http import MediaFileUpload
from video_folder_watcher import get_authenticated_service

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPDATES = [
    {
        "part": 45,
        "video_id": "5HckovP1Te4",
        "package": "upload_queue/package_AFK_Journey_Part_45.json",
        "thumb": "thumbnails/thumb_AFK_Journey_Part_45.jpg"
    },
    {
        "part": 46,
        "video_id": "PQ45q63Fd6o",
        "package": "upload_queue/package_AFK_Journey_Part_46.json",
        "thumb": "thumbnails/thumb_AFK_Journey_Part_46.jpg"
    },
    {
        "part": 47,
        "video_id": "JSvWbMLI5EM",
        "package": "upload_queue/package_AFK_Journey_Part_47.json",
        "thumb": "thumbnails/thumb_AFK_Journey_Part_47.jpg"
    }
]

def main():
    print("🔑 Authenticating with YouTube API...")
    yt = get_authenticated_service()
    
    for item in UPDATES:
        part = item["part"]
        vid = item["video_id"]
        pkg_path = os.path.join(BASE_DIR, item["package"])
        thumb_path = os.path.join(BASE_DIR, item["thumb"])
        
        with open(pkg_path) as f:
            pkg = json.load(f)
            
        title = pkg["title"]
        desc = pkg["description"]
        tags = pkg["tags"]
        
        print(f"\n📺 Updating YouTube Video Part {part} (ID: {vid})...")
        print(f"   Title: {title}")
        
        # 1. Update snippet
        body = {
            "id": vid,
            "snippet": {
                "title": title,
                "description": desc,
                "tags": tags,
                "categoryId": "20"
            }
        }
        res = yt.videos().update(part="snippet", body=body).execute()
        print(f"   ✅ YouTube Snippet Updated: {res['snippet']['title']}")
        
        # 2. Update thumbnail
        if os.path.exists(thumb_path):
            media = MediaFileUpload(thumb_path, mimetype="image/jpeg")
            yt.thumbnails().set(videoId=vid, media_body=media).execute()
            print(f"   ✅ Broadcast-grade thumbnail applied: {os.path.basename(thumb_path)}")

    print("\n🎉 ALL METADATA AND THUMBNAILS HAVE BEEN FIXED ON YOUTUBE STUDIO!")

if __name__ == "__main__":
    main()
