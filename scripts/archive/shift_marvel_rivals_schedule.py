#!/usr/bin/env python3
"""
Reschedules Marvel Rivals Part 2 (pf7Pc7BZP0E) to air on 2026-10-07T13:00:00Z
(the day after Part 1 airs on 2026-10-06T13:00:00Z).
Supports dual-token failover.
"""

import os
import sys
from google.oauth2.credentials import Credentials
import googleapiclient.discovery
from youtube_uploader import verify_target_channel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
VIDEO_ID = "pf7Pc7BZP0E"
TARGET_PUBLISH_AT = "2026-10-07T13:00:00Z"

def get_service():
    for token_path in [TOKEN_PRI, TOKEN_SEC]:
        if os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                verify_target_channel(yt)
                return yt, token_path
            except Exception:
                continue
    return None, None

def shift_schedule():
    yt, token_used = get_service()
    if not yt:
        print("❌ No valid YouTube authenticated service available.")
        return False

    print(f"Checking video {VIDEO_ID} schedule using {os.path.basename(token_used)}...")
    try:
        res = yt.videos().list(part="snippet,status", id=VIDEO_ID).execute()
        items = res.get("items", [])
        if not items:
            print(f"Video {VIDEO_ID} not found.")
            return False

        item = items[0]
        status = item["status"]
        snippet = item["snippet"]
        
        current_pub = status.get("publishAt")
        print(f"Current publishAt: {current_pub}")
        if current_pub == TARGET_PUBLISH_AT:
            print("✅ Already correctly scheduled to Oct 7, 2026!")
            return True

        status["publishAt"] = TARGET_PUBLISH_AT
        status["privacyStatus"] = "private"

        body = {
            "id": VIDEO_ID,
            "snippet": snippet,
            "status": status
        }

        update_res = yt.videos().update(part="snippet,status", body=body).execute()
        new_pub = update_res["status"].get("publishAt")
        print(f"✅ Successfully rescheduled Marvel Rivals Part 2 to: {new_pub}")
        return True
    except Exception as e:
        print(f"⚠️ Error shifting Marvel Rivals Part 2 schedule: {e}")
        return False

if __name__ == "__main__":
    shift_schedule()
