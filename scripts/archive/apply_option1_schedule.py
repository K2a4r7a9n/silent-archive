#!/usr/bin/env python3
"""
Applies Option 1 Channel Schedule to YouTube Studio:
- Tier 1: Morning 9:00 AM EDT (13:00:00Z) Flagship 4K Showcase (MWF RPGs, T/Th Marvel Rivals & Simulation, Saturday Movies @ 11:00 AM EDT).
- Tier 2: Afternoon 2:00 PM EDT (18:00:00Z) Daily Mobile Progression (AFK Journey Parts 3-11.5).
"""

import os
import sys
import time
from google.oauth2.credentials import Credentials
import googleapiclient.discovery
from youtube_uploader import verify_target_channel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILES = [os.path.join(BASE_DIR, "token_secondary.json"), os.path.join(BASE_DIR, "token.json")]

SCHEDULE_MAP = [
    # --- Tier 1: Morning 9:00 AM EDT (13:00:00Z) ---
    {"vid": "__Kb99URftM", "title": "Crimson Desert Part 27", "publishAt": "2026-09-16T13:00:00Z"},  # Wed
    {"vid": "sESGc5AFHkE", "title": "Two-Point Hospital Part 1", "publishAt": "2026-09-17T13:00:00Z"},# Thu
    {"vid": "dvypImB8cAk", "title": "Crimson Desert Part 28", "publishAt": "2026-09-18T13:00:00Z"},  # Fri
    {"vid": "AKzd6Y7aJz8", "title": "Two-Point Hospital Part 2", "publishAt": "2026-09-20T13:00:00Z"},# Sun
    {"vid": "YatQ-jixTwk", "title": "Crimson Desert Part 29", "publishAt": "2026-09-21T13:00:00Z"},  # Mon
    {"vid": "cd-gHk7l97A", "title": "Marvel Rivals Part 1", "publishAt": "2026-09-22T13:00:00Z"},     # Tue
    {"vid": "DfUxKth8K70", "title": "Hell Is Us Part 1", "publishAt": "2026-09-23T13:00:00Z"},        # Wed
    {"vid": "pf7Pc7BZP0E", "title": "Marvel Rivals Part 2", "publishAt": "2026-09-24T13:00:00Z"},     # Thu
    {"vid": "gReqpQob_tc", "title": "Hell Is Us Part 2", "publishAt": "2026-09-25T13:00:00Z"},        # Fri
    {"vid": "pgSrc_w_CBw", "title": "Little Nightmares 2 Movie", "publishAt": "2026-09-26T15:00:00Z"},# Sat @ 11 AM EDT
    {"vid": "yNVME27qw00", "title": "The Witcher 3 Part 1", "publishAt": "2026-09-28T13:00:00Z"},     # Mon
    {"vid": "oYAOg2pmDCE", "title": "Watch Dogs: Legion Movie", "publishAt": "2026-10-03T15:00:00Z"}, # Sat @ 11 AM EDT

    # --- Tier 2: Afternoon 2:00 PM EDT (18:00:00Z) AFK Journey Daily ---
    {"vid": "R43xxInOVho", "title": "AFK Journey Part 3", "publishAt": "2026-09-16T18:00:00Z"},      # Wed 2 PM
    {"vid": "wGLvkeTp7ws", "title": "AFK Journey Part 4", "publishAt": "2026-09-17T18:00:00Z"},      # Thu 2 PM
    {"vid": "owSIh9KrdRU", "title": "AFK Journey Part 5", "publishAt": "2026-09-18T18:00:00Z"},      # Fri 2 PM
    {"vid": "e0n95AzstVY", "title": "AFK Journey Part 6", "publishAt": "2026-09-19T18:00:00Z"},      # Sat 2 PM
    {"vid": "lnQ_srYiEeg", "title": "AFK Journey Part 7", "publishAt": "2026-09-20T18:00:00Z"},      # Sun 2 PM
    {"vid": "2t60Epx0QzY", "title": "AFK Journey Part 8", "publishAt": "2026-09-21T18:00:00Z"},      # Mon 2 PM
    {"vid": "Ff5vsFXiPls", "title": "AFK Journey Part 9", "publishAt": "2026-09-22T18:00:00Z"},      # Tue 2 PM
    {"vid": "AhvIhzsChy0", "title": "AFK Journey Part 10", "publishAt": "2026-09-23T18:00:00Z"},     # Wed 2 PM
    {"vid": "htqbMVgs_xc", "title": "AFK Journey Part 11", "publishAt": "2026-09-24T18:00:00Z"},     # Thu 2 PM
    {"vid": "eN6x_VKWl8I", "title": "AFK Journey Part 11.5", "publishAt": "2026-09-25T18:00:00Z"},   # Fri 2 PM
]

def get_service():
    for tf in TOKEN_FILES:
        if os.path.exists(tf):
            try:
                creds = Credentials.from_authorized_user_file(tf)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                verify_target_channel(yt)
                return yt, os.path.basename(tf)
            except Exception:
                continue
    return None, None

def main():
    yt, token_used = get_service()
    if not yt:
        print("❌ No valid YouTube authenticated service.")
        sys.exit(1)

    print("==========================================")
    print(f"🚀 APPLYING OPTION 1 SCHEDULE VIA {token_used}")
    print("==========================================")

    updated_count = 0
    already_correct = 0

    for item in SCHEDULE_MAP:
        vid = item["vid"]
        title = item["title"]
        target_pub = item["publishAt"]

        try:
            v_res = yt.videos().list(part="snippet,status", id=vid).execute()
            if not v_res.get("items"):
                print(f"Video {vid} not found.")
                continue

            v_item = v_res["items"][0]
            status = v_item["status"]
            snippet = v_item["snippet"]

            current_pub = status.get("publishAt")
            if current_pub == target_pub:
                print(f"⏩ {title} ({vid}) already scheduled for {target_pub}")
                already_correct += 1
                continue

            print(f"Updating {title} ({vid}): {current_pub} -> {target_pub}")
            status["publishAt"] = target_pub
            status["privacyStatus"] = "private"

            body = {
                "id": vid,
                "snippet": snippet,
                "status": status
            }

            yt.videos().update(part="snippet,status", body=body).execute()
            print(f"  ✅ Updated: {target_pub}")
            updated_count += 1
            time.sleep(1.0)
        except Exception as e:
            print(f"⚠️ Error updating {title} ({vid}): {e}")
            if "quotaExceeded" in str(e):
                print("Quota limit reached. Halting.")
                break

    print("\n==========================================")
    print(f"Option 1 Schedule Applied: {updated_count} updated, {already_correct} already matched.")
    print("==========================================")

if __name__ == "__main__":
    main()
