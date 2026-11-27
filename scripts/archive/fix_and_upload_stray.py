#!/usr/bin/env python3
"""
fix_and_upload_stray.py
Re-encodes Stray into a constant 60fps (CFR) MP4 with AAC 320k audio and front-loaded moov atom,
resolving YouTube Studio processing limbo once and for all.
Uploads and schedules to Saturday, Oct 17 @ 11:00 AM EDT (2026-10-17T15:00:00Z).
"""

import os
import sys
import json
import time
import subprocess
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
RAW_INPUT = os.path.join(QUEUE_DIR, "processed", "Stray", "compilation_Stray_Full_Game.mp4")
OUTPUT_FILE = os.path.join(QUEUE_DIR, "processed", "Stray", "compilation_Stray_Full_Game_cfr60.mp4")
THUMB_PATH = os.path.join(BASE_DIR, "thumbnails", "thumb_movie_Stray.jpg")
PLAYLIST_ID = "PLI_33jKpBThvraGv082oTi4R0eEUUSqrP"

PACKAGE_JSON = os.path.join(QUEUE_DIR, "compilation_package_Stray.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    print("=" * 70)
    print("🎬 FIXING & UPLOADING STRAY FULL GAME MOVIE")
    print("=" * 70)

    if not os.path.exists(RAW_INPUT):
        print(f"Error: Raw input not found at {RAW_INPUT}")
        sys.exit(1)

    # 1. Hardware Transcode to constant 60 fps CFR
    need_transcode = True
    if os.path.exists(OUTPUT_FILE) and os.path.getsize(OUTPUT_FILE) > 5 * 1024 * 1024 * 1024:
        # Check if already transcoded completely
        probe_cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=r_frame_rate,codec_name",
            OUTPUT_FILE
        ]
        res = subprocess.run(probe_cmd, capture_output=True, text=True)
        if "60/1" in res.stdout and "duration" in res.stdout:
            print("   ℹ️ Valid 60fps CFR transcode already exists on disk. Skipping transcode step.")
            need_transcode = False

    if need_transcode:
        print(f"   ⚙️ Starting Apple Silicon hardware transcode (h264_videotoolbox, 60 FPS CFR, AAC 320k)...")
        t_start = time.time()
        cmd = [
            "ffmpeg", "-y",
            "-i", RAW_INPUT,
            "-c:v", "h264_videotoolbox",
            "-b:v", "8M",
            "-r", "60",
            "-fps_mode", "cfr",
            "-c:a", "aac",
            "-b:a", "320k",
            "-movflags", "+faststart",
            OUTPUT_FILE
        ]
        log_file = os.path.join(BASE_DIR, "ffmpeg_stray.log")
        with open(log_file, "w") as f_err:
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=f_err)
            # Monitor progress
            last_report = time.time()
            while proc.poll() is None:
                time.sleep(10)
                now = time.time()
                if now - last_report >= 30:
                    sz_gb = os.path.getsize(OUTPUT_FILE) / (1024**3) if os.path.exists(OUTPUT_FILE) else 0
                    print(f"      Transcoding in progress... ({sz_gb:.2f} GB written, {int(now - t_start)}s elapsed)")
                    last_report = now
        
        if proc.returncode != 0:
            print("❌ Transcode failed! Check ffmpeg_stray.log for details.")
            sys.exit(1)
        print(f"   ✅ Hardware transcode complete! Output size: {os.path.getsize(OUTPUT_FILE)/(1024**3):.2f} GB in {int(time.time() - t_start)}s")

    # 2. Probe output
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,size:stream=r_frame_rate,avg_frame_rate,codec_name",
        OUTPUT_FILE
    ]
    res = subprocess.run(probe_cmd, capture_output=True, text=True)
    print("   📊 Stream Verification:")
    for line in res.stdout.strip().split("\n"):
        if line and not line.startswith("["):
            print("      " + line)

    # 3. Load Metadata Package
    with open(PACKAGE_JSON) as f:
        pkg = json.load(f)

    title = "Stray - FULL GAME Playthrough (4K 60FPS No Commentary) | Complete Movie"
    sched_iso = "2026-10-17T15:00:00Z" # Saturday, Oct 17 @ 11:00 AM EDT

    body = {
        "snippet": {
            "title": title,
            "description": pkg["description"],
            "tags": [
                "Stray", "Stray Full Game", "Stray Movie", "Stray 4K 60FPS",
                "Annapurna Interactive", "BlueTwelve Studio", "cat game",
                "full playthrough", "no commentary playthrough", "the silent game archive"
            ],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": sched_iso,
            "selfDeclaredMadeForKids": False
        }
    }

    # 4. Upload to YouTube Studio
    yt = get_service()
    print(f"   📤 Uploading clean CFR master to YouTube Studio (Resumable)...")
    media = MediaFileUpload(OUTPUT_FILE, chunksize=50 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    resp = None
    start_t = time.time()
    last_t = start_t
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            prog = int(status.progress() * 100)
            now = time.time()
            if now - last_t >= 20:
                print(f"      Upload Progress: {prog}% ({int(now - start_t)}s elapsed)...")
                last_t = now

    vid_id = resp.get("id")
    print(f"   🎉 SUCCESS! Uploaded Video ID: {vid_id}")

    # 5. Apply Thumbnail
    if os.path.exists(THUMB_PATH):
        try:
            yt.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(THUMB_PATH)).execute()
            print("   ✅ Master 4K thumbnail applied successfully!")
        except Exception as e:
            print(f"   ⚠️ Thumbnail upload error: {e}")

    # 6. Assign Playlist
    if PLAYLIST_ID:
        try:
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": PLAYLIST_ID,
                        "resourceId": {"kind": "youtube#video", "videoId": vid_id}
                    }
                }
            ).execute()
            print(f"   ✅ Added to playlist {PLAYLIST_ID}!")
        except Exception as e:
            print(f"   ⚠️ Playlist insert notice: {e}")

    # 7. Update packages & schedule state
    pkg["youtube_video_id"] = vid_id
    pkg["scheduled_date"] = "2026-10-17"
    pkg["scheduled_iso"] = sched_iso
    with open(PACKAGE_JSON, "w") as f:
        json.dump(pkg, f, indent=2)

    sched_file = os.path.join(BASE_DIR, "schedule_state.json")
    if os.path.exists(sched_file):
        try:
            with open(sched_file, "r") as f:
                sdata = json.load(f)
            # Remove old entries for Stray if any
            sdata["compilation_items"] = [item for item in sdata.get("compilation_items", []) if "Stray" not in item.get("game_title", "")]
            sdata["compilation_items"].append({
                "game_title": "Stray",
                "is_compilation": True,
                "publish_date": "2026-10-17",
                "publish_iso": sched_iso,
                "video_id": vid_id
            })
            with open(sched_file, "w") as f:
                json.dump(sdata, f, indent=2)
            print(f"   📋 Updated schedule_state.json with new Stray Video ID: {vid_id}")
        except Exception as e:
            print(f"   ⚠️ Could not update schedule_state.json: {e}")

    print("\n" + "=" * 70)
    print("✨ STRAY FULL GAME MOVIE RESTORATION COMPLETED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
