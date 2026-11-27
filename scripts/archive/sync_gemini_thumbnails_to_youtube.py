#!/usr/bin/env python3
import os
import sys
from google.oauth2.credentials import Credentials
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

def get_service():
    # Try secondary first if primary is known to be quota-limited, or try both
    for token_path in [TOKEN_SEC, TOKEN_PRI]:
        if os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                res = yt.channels().list(mine=True, part="id,snippet").execute()
                if res.get("items") and res["items"][0]["id"] == SILENT_ARCHIVE_CHANNEL_ID:
                    print(f"Using authenticated service with token: {os.path.basename(token_path)}")
                    return yt
            except Exception as e:
                print(f"Token {os.path.basename(token_path)} check failed: {e}")
                continue
    return None

def main():
    yt = get_service()
    if not yt:
        print("❌ No valid authenticated YouTube service available.")
        sys.exit(1)

    targets = [
        {"title": "Marvel Rivals Part 1", "video_id": "cd-gHk7l97A", "file": "thumb_Marvel_Rivals_Part_1_authentic.jpg"},
        {"title": "Marvel Rivals Part 2", "video_id": "pf7Pc7BZP0E", "file": "thumb_Marvel_Rivals_Part_2_authentic.jpg"},
        {"title": "The Witcher 3 Part 1", "video_id": "yNVME27qw00", "file": "thumb_The_Witcher_3_Part_1_signature.jpg"},
        {"title": "Two-Point Hospital Part 1", "video_id": "sESGc5AFHkE", "file": "thumb_Two_Point_Hospital_Part_1_signature.jpg"},
        {"title": "Two-Point Hospital Part 2", "video_id": "AKzd6Y7aJz8", "file": "thumb_Two_Point_Hospital_Part_2_signature.jpg"},
        {"title": "Hell Is Us Part 1", "video_id": "DfUxKth8K70", "file": "thumb_Hell_Is_Us_Part_1_signature.jpg"},
        {"title": "Hell Is Us Part 2", "video_id": "gReqpQob_tc", "file": "thumb_Hell_Is_Us_Part_2_signature.jpg"},
        {"title": "Little Nightmares 2 Movie", "video_id": "pgSrc_w_CBw", "file": "thumb_movie_Little_Nightmares_2_signature.jpg"},
        {"title": "Watch Dogs: Legion Movie", "video_id": "oYAOg2pmDCE", "file": "thumb_movie_Watch_Dogs_Legion_signature.jpg"},
        {"title": "Crimson Desert Part 28", "video_id": "dvypImB8cAk", "file": "thumb_Crimson_Desert_Part_28_authentic.jpg"},
        {"title": "Crimson Desert Part 29", "video_id": "YatQ-jixTwk", "file": "thumb_Crimson_Desert_Part_29_authentic.jpg"},
    ]

    print("\n==========================================")
    print("🚀 PUSHING ALL-IN-ONE GEMINI THUMBNAILS TO YOUTUBE")
    print("==========================================")

    success_count = 0
    for t in targets:
        thumb_path = os.path.join(BASE_DIR, "thumbnails", t["file"])
        if not os.path.exists(thumb_path):
            print(f"Skipping missing file: {thumb_path}")
            continue
        print(f"Pushing thumbnail for {t['title']} ({t['video_id']})...")
        try:
            res = yt.thumbnails().set(
                videoId=t["video_id"],
                media_body=MediaFileUpload(thumb_path)
            ).execute()
            print(f"✅ Success for {t['title']}!")
            success_count += 1
        except Exception as e:
            print(f"⚠️ Error for {t['title']}: {e}")

    print(f"\nCompleted: {success_count}/{len(targets)} thumbnails synced.")

if __name__ == "__main__":
    main()
