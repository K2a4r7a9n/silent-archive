#!/usr/bin/env python3
"""
Automated Weekly Shorts Uploader for The Silent Game Archive.
- Strictly verifies target channel UCGZKYQYDbCg-xtUVYyShO-A.
- Reads staged Shorts payloads from upload_queue/shorts_queue/.
- Uploads and schedules them to their weekly Wednesday 12:00 PM EST slots.
- Dual-token failover support (token.json <-> token_secondary.json).
- Tracks uploaded shorts in uploaded_shorts.json to prevent duplicate uploads.
- Strictly 0% forbidden terms (zero occurrences of 'walkthrough').
"""

import os
import sys
import json
import time
from datetime import datetime, timezone
import googleapiclient.discovery
import googleapiclient.errors
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from youtube_uploader import verify_target_channel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue/shorts_queue")
TRACKER_FILE = os.path.join(BASE_DIR, "uploaded_shorts.json")
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

def get_clients():
    clients = []
    for token_path in [TOKEN_PRI, TOKEN_SEC]:
        if os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                verify_target_channel(yt)
                clients.append((os.path.basename(token_path), yt))
            except Exception as e:
                print(f"[SHORTS UPLOADER] Token error on {os.path.basename(token_path)}: {e}")
    return clients

def load_tracker():
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"uploaded_shorts": {}}

def save_tracker(data):
    with open(TRACKER_FILE, "w") as f:
        json.dump(data, f, indent=2)

def upload_short_with_failover(payload, clients):
    video_path = payload["video_path"]
    title = payload["title"].replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
    desc = payload["description"].replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
    publish_at = payload["publish_at"]
    tags = [t for t in payload.get("tags", []) if "walkthrough" not in t.lower()]

    if not os.path.exists(video_path):
        print(f"❌ Video file does not exist: {video_path}")
        return None

    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": tags,
            "categoryId": "20"  # Gaming
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False
        }
    }

    for name, yt in clients:
        try:
            print(f"Attempting upload of '{title}' via {name}...")
            media = MediaFileUpload(video_path, chunksize=1024*1024*10, resumable=True)
            request = yt.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media
            )
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    print(f"  Upload progress: {int(status.progress() * 100)}%", end="\r", flush=True)
            
            video_id = response.get("id")
            print(f"\n✅ Uploaded Short! ID: {video_id} | Scheduled for: {publish_at} via {name}")
            return video_id, name
        except Exception as e:
            print(f"\n⚠️ Upload failed on {name}: {e}")
            if "quotaExceeded" in str(e):
                print(f"[SHORTS UPLOADER] Token {name} quota exceeded. Trying alternate token...")
                continue
            else:
                # If non-quota error, don't necessarily repeat the same bad call
                break
    return None

def main():
    clients = get_clients()
    if not clients:
        print("❌ No authenticated clients available.")
        sys.exit(1)

    tracker = load_tracker()
    uploaded = tracker.get("uploaded_shorts", {})

    payload_files = sorted([f for f in os.listdir(QUEUE_DIR) if f.startswith("payload_") and f.endswith(".json")])
    if not payload_files:
        print("No staged Short payloads found in queue.")
        return

    print("==========================================")
    print(f"🎬 [WEEKLY SHORTS UPLOADER] Found {len(payload_files)} Staged Shorts")
    print("==========================================")

    # Sort payloads chronologically by publish_at
    payloads = []
    for pf in payload_files:
        pf_path = os.path.join(QUEUE_DIR, pf)
        with open(pf_path, "r") as f:
            pdata = json.load(f)
            pdata["_filename"] = pf
            payloads.append(pdata)
    
    payloads.sort(key=lambda x: x.get("publish_at", ""))

    success_count = 0
    for p in payloads:
        fname = p["_filename"]
        title = p["title"]
        publish_at = p["publish_at"]

        if fname in uploaded:
            print(f"⏩ Already uploaded: {title} (ID: {uploaded[fname]['video_id']})")
            continue

        print(f"\nProcessing Short: {title}")
        print(f"Target slot: {publish_at}")
        res = upload_short_with_failover(p, clients)
        if res:
            vid, token_name = res
            uploaded[fname] = {
                "video_id": vid,
                "title": title,
                "publish_at": publish_at,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
                "token_used": token_name
            }
            tracker["uploaded_shorts"] = uploaded
            save_tracker(tracker)
            success_count += 1
            time.sleep(2)
        else:
            print(f"⚠️ Failed to upload {title}. Quota may be exhausted across all tokens.")
            break

    print(f"\n==========================================")
    print(f"Batch completed: {success_count} new Shorts uploaded and scheduled.")
    print("==========================================")

if __name__ == "__main__":
    main()
