#!/usr/bin/env python3
"""
Uploads and schedules the next 2 verified vertical Shorts (Oct 11 and Oct 12)
to YouTube Studio under strict channel standards.
"""

import os
import sys
import json
import time
from googleapiclient.http import MediaFileUpload
from youtube_uploader import get_authenticated_service
from quota_ledger import QuotaLedger

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")
SHORTS_DIR = os.path.join(BASE_DIR, "social_media_packages", "shorts")
TOKEN_NAME = "token.json"

def upload_short(service, short_entry, ledger):
    f_path = os.path.join(SHORTS_DIR, short_entry["file"])
    title = short_entry["title"]
    desc = short_entry["desc"]
    pub_at = short_entry["release_date"]
    pl_url = short_entry["playlist_url"]

    print(f"\n=======================================================")
    print(f"🚀 UPLOADING SHORT: {short_entry['file']}")
    print(f"   Title: {title}")
    print(f"   Slot:  {pub_at} (12:00 PM EST)")
    print(f"=======================================================")

    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": [short_entry["game"], "Shorts", "Gaming", "No Commentary"],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": pub_at,
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(f_path, chunksize=20*1024*1024, resumable=True)
    req = service.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retry_count = 0
    max_retries = 8

    while response is None:
        try:
            status, response = req.next_chunk()
            if status:
                print(f"   ⏳ Progress: {int(status.progress() * 100)}%", flush=True)
        except Exception as net_err:
            retry_count += 1
            if retry_count > max_retries:
                raise net_err
            time.sleep(2 ** retry_count)

    vid_id = response.get("id")
    print(f"✅ Short Uploaded! ID: {vid_id}", flush=True)
    ledger.record_usage(TOKEN_NAME, "upload")

    short_entry["video_id"] = vid_id
    short_entry["status"] = "scheduled"
    return vid_id

def main():
    ledger = QuotaLedger()
    rem = ledger.data.get("tokens", {}).get(TOKEN_NAME, {}).get("remaining", 10000)
    print(f"📊 Token '{TOKEN_NAME}' has {rem:,} units remaining.")
    if rem < 3300:
        print("Holding upload until next quota reset.")
        sys.exit(0)

    with open(SCHEDULE_FILE) as f:
        data = json.load(f)

    service = get_authenticated_service()

    # Upload items 16 and 17 (Oct 11 and Oct 12)
    to_upload = [data["scheduled_shorts"][15], data["scheduled_shorts"][16]]

    for item in to_upload:
        if item.get("status") == "ready_for_upload":
            upload_short(service, item, ledger)

    with open(SCHEDULE_FILE, "w") as f:
        json.dump(data, f, indent=2)

    print("\n🎉 SUCCESS: Oct 11 & Oct 12 Shorts Scheduled on YouTube Studio!")

if __name__ == "__main__":
    main()
