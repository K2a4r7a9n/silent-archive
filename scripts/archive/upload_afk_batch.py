#!/usr/bin/env python3
import os
import sys
import json
import time
import shutil
import googleapiclient.errors
from youtube_uploader import get_authenticated_service, verify_target_channel, upload_video

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
AFK_PLAYLIST_ID = "PLfbXkLd7HSzY"

BATCH_PACKAGES = [
    "package_AFK_Journey_Part_8.json",
    "package_AFK_Journey_Part_9.json",
    "package_AFK_Journey_Part_10.json",
    "package_AFK_Journey_Part_11.json",
    "package_AFK_Journey_Part_11.5.json"
]

def get_service_with_fallback(token_index=0):
    tokens = [
        os.path.join(BASE_DIR, "token.json"),
        os.path.join(BASE_DIR, "token_secondary.json")
    ]
    for idx in range(token_index, len(tokens)):
        tpath = tokens[idx]
        if not os.path.exists(tpath):
            continue
        try:
            yt = get_authenticated_service(tpath)
            verify_target_channel(yt)
            print(f"✅ Authenticated using {os.path.basename(tpath)} (Token {idx+1})")
            return yt, idx
        except Exception as e:
            print(f"⚠️ Failed with {os.path.basename(tpath)}: {e}")
    return None, -1

def add_to_playlist(yt, video_id, playlist_id=AFK_PLAYLIST_ID):
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": video_id
                    }
                }
            }
        ).execute()
        print(f"📋 Added video {video_id} to playlist {playlist_id}")
    except Exception as e:
        print(f"Note on playlist insert for {video_id}: {e}")

def run_batch():
    current_token_idx = 0
    yt, current_token_idx = get_service_with_fallback(current_token_idx)
    if not yt:
        print("❌ CRITICAL: Could not authenticate with any YouTube token.")
        sys.exit(1)

    for pkg_filename in BATCH_PACKAGES:
        pkg_path = os.path.join(QUEUE_DIR, pkg_filename)
        if not os.path.exists(pkg_path):
            print(f"Skipping missing package: {pkg_filename}")
            continue

        with open(pkg_path, "r") as f:
            pkg = json.load(f)

        # Check if already successfully uploaded
        existing_vid = pkg.get("youtube_video_id")
        if existing_vid:
            print(f"Package {pkg_filename} already has video ID {existing_vid}. Skipping.")
            continue

        video_path = pkg.get("video_path")
        if not os.path.isabs(video_path):
            video_path = os.path.join(BASE_DIR, video_path)

        if not os.path.exists(video_path):
            print(f"Warning: Video file {video_path} not found. Skipping.")
            continue

        thumb_path = pkg.get("thumbnail_path")
        if thumb_path and not os.path.isabs(thumb_path):
            thumb_path = os.path.join(BASE_DIR, thumb_path)

        iso = pkg.get("scheduled_iso")
        title = pkg.get("title")

        print("\n" + "="*70)
        print(f"🚀 Uploading: {title}")
        print(f"📁 Video File: {video_path} ({os.path.getsize(video_path) / (1024*1024*1024):.2f} GB)")
        print(f"⏰ Scheduled Slot: {iso}")
        print("="*70, flush=True)

        success = False
        while not success and current_token_idx < 2:
            try:
                vid = upload_video(yt, video_path, pkg, thumb_path, iso)
                print(f"🎉 SUCCESS! Uploaded {pkg_filename} -> Video ID: {vid}", flush=True)
                
                pkg["youtube_video_id"] = vid
                with open(pkg_path, "w") as f:
                    json.dump(pkg, f, indent=2)

                add_to_playlist(yt, vid, AFK_PLAYLIST_ID)
                success = True
            except googleapiclient.errors.HttpError as err:
                if "quotaExceeded" in str(err) or err.resp.status in (403, 429):
                    print(f"\n⚠️ Quota exceeded on current token ({err}). Switching to secondary token...")
                    current_token_idx += 1
                    yt, current_token_idx = get_service_with_fallback(current_token_idx)
                    if not yt:
                        print("❌ All tokens exhausted for today. Halting batch.")
                        return
                else:
                    print(f"❌ Error uploading {pkg_filename}: {err}")
                    break
            except Exception as e:
                print(f"❌ Unexpected error uploading {pkg_filename}: {e}")
                break

if __name__ == "__main__":
    run_batch()
