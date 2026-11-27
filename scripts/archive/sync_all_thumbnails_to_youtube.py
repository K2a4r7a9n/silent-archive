#!/usr/bin/env python3
import os
import sys
import json
from youtube_uploader import get_authenticated_service, verify_target_channel
from googleapiclient.http import MediaFileUpload

def sync_thumbnails():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    thumb_dir = os.path.join(base_dir, "thumbnails")

    from google.oauth2.credentials import Credentials
    import googleapiclient.discovery
    
    token_sec = os.path.join(base_dir, "token_secondary.json")
    if os.path.exists(token_sec):
        creds = Credentials.from_authorized_user_file(token_sec)
        yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    else:
        yt = get_authenticated_service()
        
    if not yt:
        print("Error: Could not authenticate YouTube service!")
        return

    verify_target_channel(yt)
    print("\n==========================================")
    print("🔒 [SAFETY LOCK ACTIVE] Syncing Thumbnails strictly to 'The Silent Game Archive'!")
    print("==========================================")

    targets = [
        # AFK Journey Series
        {"title": "AFK Journey Part 3", "video_id": "LCx8zJoU0EQ", "thumb": "thumb_variant_A_AFK_Journey_Part_3.jpg"},
        {"title": "AFK Journey Part 4", "video_id": "1x70NnO1Sro", "thumb": "thumb_variant_A_AFK_Journey_Part_4.jpg"},
        {"title": "AFK Journey Part 5", "video_id": "hXW5oX3V7l4", "thumb": "thumb_variant_A_AFK_Journey_Part_5.jpg"},
        {"title": "AFK Journey Part 6", "video_id": "7_kC3mG9Dks", "thumb": "thumb_variant_A_AFK_Journey_Part_6.jpg"},
        {"title": "AFK Journey Part 7", "video_id": "lnQ_srYiEeg", "thumb": "thumb_variant_A_AFK_Journey_Part_7.jpg"},
        
        # Crimson Desert & Hell Is Us
        {"title": "Crimson Desert Part 29", "video_id": "YatQ-jixTwk", "thumb": "thumb_variant_A_Crimson_Desert_Part_29.jpg"},
        {"title": "Hell Is Us Part 1", "video_id": "DfUxKth8K70", "thumb": "thumb_variant_A_Hell_Is_Us_Part_1.jpg"},

        # Master Compilation Movies
        {"title": "Click The Button Compilation", "video_id": "sJC4lvSQbQ0", "thumb": "thumb_movie_Click_The_Button.jpg"},
        {"title": "Little Nightmares 2 Compilation", "video_id": "X74CnyRj1TQ", "thumb": "thumb_movie_Little_Nightmares_2.jpg"},
        {"title": "Watch Dogs Legion Compilation", "video_id": "_aRl_eSZrQk", "thumb": "thumb_movie_Watch_Dogs_Legion.jpg"}
    ]

    synced_count = 0
    for t in targets:
        thumb_path = os.path.join(thumb_dir, t["thumb"])
        if not os.path.exists(thumb_path):
            print(f"Warning: Thumbnail file {thumb_path} not found. Skipping.")
            continue

        print(f"\nPushing Thumbnail for '{t['title']}' (ID: {t['video_id']})...")
        try:
            yt.thumbnails().set(
                videoId=t["video_id"],
                media_body=MediaFileUpload(thumb_path)
            ).execute()
            print(f"SUCCESS: Thumbnail updated live on YouTube Studio for '{t['title']}'!")
            synced_count += 1
        except Exception as e:
            print(f"Error syncing thumbnail for '{t['title']}' (ID: {t['video_id']}): {e}")

    print("\n==========================================")
    print(f"🎉 [SYNC COMPLETE] Updated {synced_count}/{len(targets)} Thumbnails Live on YouTube Studio!")
    print("==========================================")

if __name__ == "__main__":
    sync_thumbnails()
