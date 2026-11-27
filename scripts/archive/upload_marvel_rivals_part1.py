#!/usr/bin/env python3
import os
import sys
import json
import shutil
from google.oauth2.credentials import Credentials
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from video_analyzer import build_metadata
from youtube_uploader import verify_target_channel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")

def get_service():
    if os.path.exists(TOKEN_SEC):
        creds = Credentials.from_authorized_user_file(TOKEN_SEC)
        return googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    elif os.path.exists(TOKEN_PRI):
        creds = Credentials.from_authorized_user_file(TOKEN_PRI)
        return googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    return None

def reschedule_part2(yt):
    part2_id = "pf7Pc7BZP0E"
    new_slot = "2026-10-07T13:00:00Z"
    print(f"Adjusting Marvel Rivals Part 2 ({part2_id}) schedule to {new_slot}...")
    try:
        res = yt.videos().list(part="status,snippet", id=part2_id).execute()
        items = res.get("items", [])
        if not items:
            print("Part 2 video not found on YouTube.")
            return
        item = items[0]
        status = item["status"]
        status["publishAt"] = new_slot
        status["privacyStatus"] = "private"
        
        yt.videos().update(
            part="status",
            body={
                "id": part2_id,
                "status": status
            }
        ).execute()
        print(f"Successfully rescheduled Marvel Rivals Part 2 to {new_slot}!")
    except Exception as e:
        print(f"Note on rescheduling Part 2: {e}")

def main():
    yt = get_service()
    if not yt:
        print("Error: Could not authenticate YouTube service.")
        return

    verify_target_channel(yt)
    print("\n==========================================")
    print("🎬 Uploading Marvel Rivals Part 1 to The Silent Game Archive")
    print("==========================================")

    # First ensure Part 2 is shifted to Oct 7
    reschedule_part2(yt)

    raw_video = os.path.join(BASE_DIR, "Unprocessed videos/Marvel Rivals part 1.mov")
    enhanced_video = os.path.join(BASE_DIR, "Unprocessed videos/Marvel Rivals part 1_enhanced.mp4")
    
    upload_target = enhanced_video if os.path.exists(enhanced_video) else raw_video
    if not os.path.exists(upload_target):
        print(f"Error: Video file {upload_target} does not exist!")
        return

    thumb_path = os.path.join(BASE_DIR, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic.jpg")
    publish_iso = "2026-10-06T13:00:00Z"

    meta = build_metadata(upload_target, default_dynamic_subtitle="Tokyo 2099 & Competitive 6v6 Combat")
    # Clean any accidental 'walkthrough' words
    meta["title"] = meta["title"].replace("Walkthrough", "").replace("walkthrough", "").strip()
    meta["description"] = meta["description"].replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
    meta["tags"] = [t for t in meta.get("tags", []) if "walkthrough" not in t.lower()]

    print(f"Uploading file: {upload_target} ({os.path.getsize(upload_target)/(1024*1024):.1f} MB)")
    print(f"Title: {meta['title']}")
    print(f"Scheduled for: {publish_iso}")

    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta.get("tags", []),
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(upload_target, chunksize=1024*1024*10, resumable=True)
    request = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Uploaded {int(status.progress() * 100)}%", flush=True)

    video_id = response.get("id")
    print(f"Marvel Rivals Part 1 uploaded successfully! Video ID: {video_id}")

    # Set thumbnail
    if os.path.exists(thumb_path):
        print("Pushing authentic signature thumbnail...")
        yt.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(thumb_path)
        ).execute()
        print("Thumbnail set successfully!")

    # Subtitles
    try:
        from subtitle_generator import generate_subtitles
        sub_dir = os.path.join(BASE_DIR, "Unprocessed videos/upload_queue")
        os.makedirs(sub_dir, exist_ok=True)
        sub_path = os.path.join(sub_dir, f"subtitles_Marvel_Rivals_Part_1.vtt")
        generate_subtitles(meta, sub_path)
        if os.path.exists(sub_path):
            print("Uploading subtitles...")
            cap_body = {
                "snippet": {
                    "videoId": video_id,
                    "language": "en",
                    "name": "English",
                    "isDraft": False
                }
            }
            yt.captions().insert(
                part="snippet",
                body=cap_body,
                media_body=MediaFileUpload(sub_path, mimetype="text/vtt")
            ).execute()
            print("Subtitles uploaded successfully!")
    except Exception as s_err:
        print(f"Subtitle note: {s_err}")

    # Move raw to processed folder
    proc_dir = os.path.join(BASE_DIR, "Unprocessed videos/processed/Marvel_Rivals")
    os.makedirs(proc_dir, exist_ok=True)
    if os.path.exists(raw_video):
        dest = os.path.join(proc_dir, os.path.basename(raw_video))
        shutil.move(raw_video, dest)
        print(f"Moved raw video to {dest}")

    print("\n🎉 MARVEL RIVALS PART 1 COMPLETE!")

if __name__ == "__main__":
    main()
