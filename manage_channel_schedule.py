#!/usr/bin/env python3
import os
import json
import shutil
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from googleapiclient.http import MediaFileUpload
from video_analyzer import build_metadata
from thumbnail_generator import generate_thumbnail

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def find_existing_user_thumbnail(game, part):
    search_dirs = [
        "/Users/karan/Downloads/Silent Archive/Thumbnails",
        "/Users/karan/Downloads",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnails")
    ]
    
    # Target patterns
    game_clean = game.lower()
    patterns = [
        f"{game_clean} part {part}.png",
        f"{game_clean} part {part}.jpg",
        f"{game_clean} part {part}.jpeg",
        f"{game_clean} part{part}.png",
        f"{game_clean} part{part}.jpg",
        f"{game_clean}_part_{part}.jpg",
        f"thumb_{game_clean}_part_{part}.jpg"
    ]
    if "afk" in game_clean:
        patterns.extend([f"afk part {part}.png", f"afk part {part}.jpg", f"afk part {part}.jpeg"])
        
    for sdir in search_dirs:
        if os.path.exists(sdir):
            for fname in os.listdir(sdir):
                fl = fname.lower()
                for pat in patterns:
                    if fl == pat or fl == pat.replace(" ", "_"):
                        return os.path.join(sdir, fname)
    return None

def update_existing_video(service, video_id, title, description, tags, publish_iso, thumbnail_path=None):
    print(f"\n[IN-PLACE UPDATE] ID: {video_id}")
    print(f"Title: {title}")
    body = {
        "id": video_id,
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False
        }
    }
    
    service.videos().update(part="snippet,status", body=body).execute()
    print("Metadata & schedule updated successfully.")
    
    if thumbnail_path and os.path.exists(thumbnail_path):
        print(f"Restoring custom thumbnail graphic: {thumbnail_path}")
        service.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumbnail_path)).execute()
        print("Thumbnail restored successfully!")

if __name__ == "__main__":
    from restore_user_thumbnails import restore_thumbnails
    restore_thumbnails()
