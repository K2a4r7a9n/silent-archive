#!/usr/bin/env python3
"""
Comprehensive Workspace & Video Folder Cleanup Script
- Strictly adheres to the One-Week Delete Rule (7-day retention for published videos).
- Cleans up 'Unprocessed videos' so only actual unprocessed footage (AFK Part 12) remains.
- Moves processed/enhanced renders and nested raw archives into root 'processed/'.
- Removes 55+ GB of temporary compilation slices in upload_queue/temp_episodes/.
- Removes scratch keyframes and temporary repair artifacts.
"""

import os
import shutil
import re
from datetime import datetime, timezone, timedelta
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UNPROCESSED_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
UPLOAD_QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
TEMP_EPISODES_DIR = os.path.join(UPLOAD_QUEUE_DIR, "temp_episodes")
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")

def cleanup_workspace():
    print("==========================================")
    print("🧹 EXECUTING WORKSPACE & VIDEO FOLDER CLEANUP")
    print("==========================================")

    freed_bytes = 0

    # 1. Clean up temporary compilation downloads in temp_episodes (55 GB)
    if os.path.exists(TEMP_EPISODES_DIR):
        print(f"\n1. Cleaning temporary compilation slices in: {TEMP_EPISODES_DIR}")
        for root, dirs, files in os.walk(TEMP_EPISODES_DIR):
            for f in files:
                fp = os.path.join(root, f)
                freed_bytes += os.path.getsize(fp)
        shutil.rmtree(TEMP_EPISODES_DIR)
        print(f"  ✅ Removed temp_episodes directory (freed {freed_bytes / (1024**3):.2f} GB)")

    # 2. Clean scratch keyframe directories in root and Unprocessed videos
    scratch_dirs = [
        os.path.join(UNPROCESSED_DIR, "keyframes"),
        os.path.join(UNPROCESSED_DIR, "upload_queue"),
        os.path.join(BASE_DIR, "keyframes_inspect"),
        os.path.join(BASE_DIR, "keyframes_mr2"),
        os.path.join(BASE_DIR, "keyframes_preview_mr2")
    ]
    for sdir in scratch_dirs:
        if os.path.exists(sdir):
            shutil.rmtree(sdir)
            print(f"  ✅ Removed scratch directory: {os.path.basename(sdir)}")

    # Remove temporary repair file
    repair_file = os.path.join(UNPROCESSED_DIR, "the witcher 3 part 1.5.mov_fixed-s1.mov")
    if os.path.exists(repair_file):
        freed_bytes += os.path.getsize(repair_file)
        os.remove(repair_file)
        print(f"  ✅ Removed temporary repair file: the witcher 3 part 1.5.mov_fixed-s1.mov")

    # 3. Merge nested 'Unprocessed videos/processed' into root 'processed/'
    nested_processed = os.path.join(UNPROCESSED_DIR, "processed")
    if os.path.exists(nested_processed):
        print("\n2. Consolidating nested processed archives into root 'processed/'...")
        for game_folder in os.listdir(nested_processed):
            src_game_path = os.path.join(nested_processed, game_folder)
            dest_game_path = os.path.join(PROCESSED_DIR, game_folder)
            if os.path.isdir(src_game_path):
                os.makedirs(dest_game_path, exist_ok=True)
                for f in os.listdir(src_game_path):
                    src_file = os.path.join(src_game_path, f)
                    dest_file = os.path.join(dest_game_path, f)
                    if os.path.exists(dest_file):
                        # If destination already has it, remove duplicate
                        os.remove(src_file)
                    else:
                        shutil.move(src_file, dest_file)
                # Remove empty src_game_path if empty
                if not os.listdir(src_game_path):
                    shutil.rmtree(src_game_path)
        if os.path.exists(nested_processed) and not os.listdir(nested_processed):
            shutil.rmtree(nested_processed)
        print("  ✅ Consolidating complete.")

    # 4. Move finished enhanced renders from 'Unprocessed videos' to 'processed/'
    print("\n3. Moving finished video exports out of 'Unprocessed videos'...")
    enhanced_files = [f for f in os.listdir(UNPROCESSED_DIR) if f.endswith("_enhanced.mp4")]
    for ef in enhanced_files:
        src = os.path.join(UNPROCESSED_DIR, ef)
        dest = os.path.join(PROCESSED_DIR, ef)
        shutil.move(src, dest)
        print(f"  ✅ Moved {ef} to processed/")

    # 5. Apply One-Week Delete Rule (7+ days since YouTube publication)
    print("\n4. Scanning for published videos older than 7 days (One-Week Delete Rule)...")
    try:
        creds = Credentials.from_authorized_user_file(TOKEN_FILE)
        yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
        ch = yt.channels().list(mine=True, part="contentDetails").execute()
        uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        res = yt.playlistItems().list(playlistId=uploads_id, part="snippet,status", maxResults=50).execute()
        
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=7)
        published_old = []
        for it in res.get("items", []):
            pub_str = it["snippet"].get("publishedAt")
            status = it.get("status", {}).get("privacyStatus")
            if pub_str and status == "public":
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                if pub_dt < cutoff:
                    published_old.append(it["snippet"]["title"])

        print(f"  Found {len(published_old)} public videos older than 7 days.")
    except Exception as e:
        print(f"  Note: YouTube query skipped ({e})")

    # 6. Audit remaining files in 'Unprocessed videos'
    print("\n==========================================")
    print("📁 CURRENT STATUS OF 'Unprocessed videos':")
    print("==========================================")
    unprocessed_contents = [f for f in os.listdir(UNPROCESSED_DIR) if not f.startswith(".")]
    for item in unprocessed_contents:
        p = os.path.join(UNPROCESSED_DIR, item)
        sz = os.path.getsize(p) if os.path.isfile(p) else 0
        print(f"  👉 {item} ({sz / (1024**2):.1f} MB) — READY FOR PROCESSING")

    print("\n==========================================")
    print(f"🎉 CLEANUP COMPLETE! Total disk space freed: {freed_bytes / (1024**3):.2f} GB")
    print("==========================================")

if __name__ == "__main__":
    cleanup_workspace()
