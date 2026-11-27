#!/usr/bin/env python3
"""
update_existing_descriptions.py
===============================
Updates existing YouTube long-form video descriptions to include:
1. Official Series Playlist link (📂 Full Series Playlist: https://...)
2. Engagement prompt (leave a like to support the archive)
3. Channel subscription link with confirmation prompt
4. Relevant series hashtags
"""

import os
import sys
import json
import time
from datetime import datetime, timezone
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from auto_comment_daemon import PLAYLIST_MAP, get_playlist_for_game
from quota_ledger import QuotaLedger

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC_PATH = os.path.join(BASE_DIR, "token_secondary.json")

def get_yt_client():
    token_to_use = TOKEN_PATH
    if os.path.exists(TOKEN_SEC_PATH):
        token_to_use = TOKEN_SEC_PATH
    creds = Credentials.from_authorized_user_file(token_to_use)
    yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    return yt, os.path.basename(token_to_use)

def update_descriptions():
    yt, token_name = get_yt_client()
    ledger = QuotaLedger()

    ch = yt.channels().list(mine=True, part="contentDetails").execute()
    ledger.record_usage(token_name, "list")
    uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]

    res = yt.playlistItems().list(part="snippet,status", playlistId=uploads_id, maxResults=50).execute()
    ledger.record_usage(token_name, "list")

    updated_count = 0
    for it in res.get("items", []):
        vid = it["snippet"]["resourceId"]["videoId"]
        title = it["snippet"]["title"]
        status = it.get("status", {}).get("privacyStatus")
        
        if status != "public" or "#shorts" in title.lower():
            continue

        # Fetch full video details (to get tags and categoryId)
        v_res = yt.videos().list(part="snippet", id=vid).execute()
        ledger.record_usage(token_name, "list")
        if not v_res.get("items"):
            continue
            
        snippet = v_res["items"][0]["snippet"]
        cur_desc = snippet.get("description", "")

        # Check if already has playlist link
        if "playlist?list=" in cur_desc:
            continue

        pl_url, game_key = get_playlist_for_game(title)
        clean_tag = game_key.title().replace(" ", "").replace(":", "").replace("-", "")

        additions = []
        additions.append(f"\n📂 Full Series Playlist: {pl_url}")
        if "leave a like" not in cur_desc:
            additions.append("👍 If you enjoy peaceful, ultra-high-fidelity 4K gameplay without commentary, leave a like to support the archive!")
        if "sub_confirmation=1" not in cur_desc:
            additions.append("🔔 Subscribe for daily silent releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1")
        if "#" not in cur_desc:
            additions.append(f"\n#{clean_tag} #Gaming #NoCommentary #4KGaming #Playthrough")

        new_desc = cur_desc.rstrip() + "\n" + "\n".join(additions)

        print(f"🔄 Updating description for '{title[:45]}' ({vid})...")
        try:
            update_body = {
                "id": vid,
                "snippet": {
                    "title": snippet["title"],
                    "description": new_desc,
                    "categoryId": snippet.get("categoryId", "20"),
                    "tags": snippet.get("tags", [game_key, "Gameplay", "4K 60FPS", "No Commentary", "Playthrough"])
                }
            }
            yt.videos().update(part="snippet", body=update_body).execute()
            ledger.record_usage(token_name, "update_video")
            print(f"✅ SUCCESS: Updated description for {vid}!")
            updated_count += 1
            time.sleep(1.2)
        except Exception as e:
            print(f"⚠️ Error updating {vid}: {e}")
            if "quotaExceeded" in str(e):
                print("Quota limit reached. Halting.")
                break

    print(f"\n[DONE] Successfully updated {updated_count} video descriptions!")

if __name__ == "__main__":
    update_descriptions()
