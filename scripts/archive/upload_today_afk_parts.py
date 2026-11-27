#!/usr/bin/env python3
"""
upload_today_afk_parts.py
Uploads today's processed AFK Journey episodes:
- Part 19: Essence Crucible & Phantimal Rush
- Part 20: Tower of Nature & Ore Refinery

Includes:
- Channel safety lock verification
- Resumable video upload with scheduled publishing
- Center-Safe thumbnail upload
- English VTT subtitles upload
- Playlist addition to official AFK Journey playlist
- State tracking and social media companion package generation
"""

import os
import sys
import json
import time
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
SCHEDULE_STATE_FILE = os.path.join(BASE_DIR, "schedule_state.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"
AFK_PLAYLIST_ID = "PLfbXkLd7HSzY"

TARGET_PACKAGES = [
    "package_AFK_Journey_Part_21.json",
    "package_AFK_Journey_Part_22.json"
]

def get_authenticated_service():
    if not os.path.exists(TOKEN_FILE):
        raise FileNotFoundError(f"Token file not found: {TOKEN_FILE}")
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    
    # Verify Safety Lock
    res = yt.channels().list(mine=True, part="id,snippet").execute()
    items = res.get("items", [])
    if not items:
        raise RuntimeError("No channel found for authenticated token!")
    ch_id = items[0]["id"]
    ch_title = items[0]["snippet"]["title"]
    if ch_id != SILENT_ARCHIVE_CHANNEL_ID:
        raise RuntimeError(f"CRITICAL: Connected to '{ch_title}' ({ch_id}), expected {SILENT_ARCHIVE_CHANNEL_ID}!")
    print(f"🔒 [SAFETY LOCK VERIFIED] Authenticated as: '{ch_title}' ({ch_id})", flush=True)
    return yt

def upload_single_package(yt, pkg_path):
    with open(pkg_path, "r") as f:
        pkg = json.load(f)
        
    vid_id = pkg.get("youtube_video_id")
    if vid_id:
        print(f"⏩ Video already uploaded (ID: {vid_id}). Skipping video insert.")
        return vid_id, pkg

    title = pkg["title"]
    description = pkg["description"]
    tags = pkg.get("tags", [])
    scheduled_iso = pkg.get("scheduled_time") or pkg.get("scheduled_iso")
    video_path = pkg.get("video_file") or pkg.get("video_path")
    thumb_path = pkg.get("thumbnail_file") or pkg.get("thumbnail_path")
    sub_path = pkg.get("subtitles_file") or pkg.get("subtitle_path")
    part_num = pkg.get("part_num")

    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file not found: {video_path}")
    if not os.path.exists(thumb_path):
        raise FileNotFoundError(f"Thumbnail file not found: {thumb_path}")

    file_size_gb = os.path.getsize(video_path) / (1024 * 1024 * 1024)
    print("\n" + "=" * 70, flush=True)
    print(f"🎬 Uploading AFK Journey Part {part_num}: {title}", flush=True)
    print(f"📁 Video: {video_path} ({file_size_gb:.2f} GB)", flush=True)
    print(f"⏰ Scheduled Time: {scheduled_iso}", flush=True)
    print(f"🖼️ Thumbnail: {thumb_path}", flush=True)
    print("=" * 70, flush=True)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": scheduled_iso,
            "selfDeclaredMadeForKids": False
        }
    }

    # 20MB chunksize for fast upload of multi-gigabyte files
    media = MediaFileUpload(video_path, chunksize=20 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    last_print = 0
    while response is None:
        status, response = req.next_chunk()
        if status:
            pct = int(status.progress() * 100)
            if pct - last_print >= 5 or pct == 100:
                print(f"   ⏳ Upload Progress: {pct}%", flush=True)
                last_print = pct

    uploaded_id = response.get("id")
    print(f"✅ Video Upload Succeeded! Video ID: {uploaded_id}", flush=True)
    pkg["youtube_video_id"] = uploaded_id
    pkg["status"] = "uploaded"
    with open(pkg_path, "w") as f:
        json.dump(pkg, f, indent=2)

    # Upload Thumbnail
    print("🖼️ Setting Center-Safe Thumbnail...", flush=True)
    try:
        yt.thumbnails().set(
            videoId=uploaded_id,
            media_body=MediaFileUpload(thumb_path, mimetype="image/jpeg")
        ).execute()
        print(f"✅ Thumbnail set successfully for {uploaded_id}!", flush=True)
    except Exception as te:
        print(f"⚠️ Thumbnail upload warning: {te}", flush=True)

    # Upload Subtitles
    if sub_path and os.path.exists(sub_path):
        print("📝 Uploading English subtitles track...", flush=True)
        try:
            yt.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": uploaded_id,
                        "language": "en",
                        "name": "English",
                        "isDraft": False
                    }
                },
                media_body=MediaFileUpload(sub_path, mimetype="text/vtt")
            ).execute()
            print(f"✅ Subtitles uploaded for {uploaded_id}!", flush=True)
        except Exception as se:
            print(f"⚠️ Subtitles upload warning: {se}", flush=True)

    # Add to Playlist
    print("📋 Adding video to AFK Journey Playlist...", flush=True)
    try:
        existing = yt.playlistItems().list(part="snippet", playlistId=AFK_PLAYLIST_ID, maxResults=50).execute()
        existing_vids = {it["snippet"]["resourceId"]["videoId"] for it in existing.get("items", [])}
        if uploaded_id in existing_vids:
            print(f"ℹ️ {uploaded_id} already in playlist {AFK_PLAYLIST_ID}!", flush=True)
        else:
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": AFK_PLAYLIST_ID,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": uploaded_id
                        }
                    }
                }
            ).execute()
            print(f"✅ Added {uploaded_id} to playlist {AFK_PLAYLIST_ID}!", flush=True)
    except Exception as pe:
        print(f"⚠️ Playlist insert warning: {pe}", flush=True)

    return uploaded_id, pkg

def update_schedule_state(pkg):
    if not os.path.exists(SCHEDULE_STATE_FILE):
        return
    with open(SCHEDULE_STATE_FILE, "r") as f:
        state = json.load(f)

    iso = pkg.get("scheduled_time") or pkg.get("scheduled_iso")
    date_str = iso.split("T")[0] if iso else ""
    vid_id = pkg.get("youtube_video_id")
    part_num = pkg.get("part_num")

    entry = {
        "game_title": "AFK Journey",
        "is_mobile": True,
        "publish_date": date_str,
        "publish_iso": iso,
        "video_id": vid_id,
        "part": part_num
    }

    # Replace any placeholder on the same date or append
    scheduled_items = state.get("scheduled_items", [])
    replaced = False
    for i, item in enumerate(scheduled_items):
        if item.get("publish_date") == date_str and item.get("game_title") == "AFK Journey" and item.get("part") in [None, part_num]:
            scheduled_items[i] = entry
            replaced = True
            break
    if not replaced:
        scheduled_items.append(entry)

    state["scheduled_items"] = scheduled_items
    with open(SCHEDULE_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)
    print(f"📅 Schedule state updated for Part {part_num} on {date_str} ({iso})", flush=True)

def main():
    yt = get_authenticated_service()
    
    for pkg_name in TARGET_PACKAGES:
        pkg_path = os.path.join(QUEUE_DIR, pkg_name)
        if not os.path.exists(pkg_path):
            print(f"❌ Package not found: {pkg_path}")
            continue
            
        vid_id, pkg = upload_single_package(yt, pkg_path)
        update_schedule_state(pkg)
        
        # Social media generation
        try:
            from social_media_generator import generate_social_media_package
            pkg["video_id"] = vid_id
            generate_social_media_package(pkg)
            print(f"📢 Social media package generated for Part {pkg.get('part_num')}!", flush=True)
        except Exception as sme:
            print(f"⚠️ Social media package notice: {sme}", flush=True)
            
    print("\n🎉 All AFK Journey episodes uploaded and synchronized successfully!", flush=True)

if __name__ == "__main__":
    main()
