#!/usr/bin/env python3
import os
import sys
import json
from video_analyzer import build_metadata
from youtube_uploader import get_authenticated_service, upload_video, verify_target_channel

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    yt = get_authenticated_service()
    if not yt:
        print("Error: Could not authenticate with YouTube.")
        return

    verify_target_channel(yt)

    tasks = [
        {
            "video_path": os.path.join(base_dir, "Unprocessed videos/Two-point Hospital part 1.mov"),
            "thumbnail_path": os.path.join(base_dir, "thumbnails/thumb_Two_Point_Hospital_Part_1.jpg"),
            "publish_iso": "2026-10-02T13:00:00Z",
            "subtitle": "Hospital Management & Cure Progression"
        },
        {
            "video_path": os.path.join(base_dir, "Unprocessed videos/Two point hospital part 2.mov"),
            "thumbnail_path": os.path.join(base_dir, "thumbnails/thumb_Two_Point_Hospital_Part_2.jpg"),
            "publish_iso": "2026-10-04T13:00:00Z",
            "subtitle": "Clown Clinic & Specialized Treatment"
        },
        {
            "video_path": os.path.join(base_dir, "Unprocessed videos/the witcher 3 part 1.mov"),
            "thumbnail_path": os.path.join(base_dir, "thumbnails/thumb_The_Witcher_3_Part_1.jpg"),
            "publish_iso": "2026-10-05T13:00:00Z",
            "subtitle": "Kaer Morhen & White Orchard"
        },
        {
            "video_path": os.path.join(base_dir, "Unprocessed videos/Marvel Rivals part 1.mov"),
            "thumbnail_path": os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic.jpg"),
            "publish_iso": "2026-10-06T13:00:00Z",
            "subtitle": "Competitive 6v6 Matches & Team Fights"
        },
        {
            "video_path": os.path.join(base_dir, "Unprocessed videos/Marvel Rivals part 2.mov"),
            "thumbnail_path": os.path.join(base_dir, "thumbnails/thumb_Marvel_Rivals_Part_2_authentic.jpg"),
            "publish_iso": "2026-10-07T13:00:00Z",
            "subtitle": "Competitive 6v6 Matches & Team Fights"
        }
    ]

    for item in tasks:
        vpath = item["video_path"]
        enhanced_vpath = f"{os.path.splitext(vpath)[0]}_enhanced.mp4"
        if os.path.exists(enhanced_vpath):
            vpath = enhanced_vpath
            print(f"✨ Found broadcast enhanced version with Intro/Outro: {os.path.basename(vpath)}")

        if not os.path.exists(vpath):
            print(f"Skipping missing or already moved video: {vpath}")
            continue

        print(f"\n==========================================")
        print(f"Processing & Uploading: {os.path.basename(vpath)}")
        print(f"==========================================")

        meta = build_metadata(vpath, default_dynamic_subtitle=item["subtitle"])
        print(f"Title: {meta['title']}")
        print(f"Slot: {item['publish_iso']}")

        try:
            vid_id = upload_video(
                yt,
                vpath,
                meta,
                item["thumbnail_path"],
                item["publish_iso"]
            )
            print(f"SUCCESS: Uploaded {meta['title']} -> Video ID: {vid_id}")
        except Exception as e:
            print(f"Error uploading {os.path.basename(vpath)}: {e}")
            if "quotaExceeded" in str(e):
                print("YouTube API daily upload quota reached. Stopping batch.")
                break

if __name__ == "__main__":
    main()
