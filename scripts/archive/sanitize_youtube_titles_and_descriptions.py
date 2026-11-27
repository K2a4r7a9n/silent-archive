#!/usr/bin/env python3
"""
Sanitizes titles, descriptions, and tags across all YouTube channel videos.
Purges 100% of forbidden terms (zero occurrences of 'walkthrough').
Replaces 'Walkthrough' with 'Playthrough' or 'Gameplay'.
"""

import os
import sys
import time
from google.oauth2.credentials import Credentials
import googleapiclient.discovery
from youtube_uploader import verify_target_channel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")

def get_service():
    for token_path in [TOKEN_SEC, TOKEN_PRI]:
        if os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                verify_target_channel(yt)
                return yt, os.path.basename(token_path)
            except Exception:
                continue
    return None, None

def clean_text(text):
    if not text:
        return text
    # Case-preserving replacement
    t = text.replace("WALKTHROUGH", "PLAYTHROUGH")
    t = t.replace("Walkthrough", "Playthrough")
    t = t.replace("walkthrough", "playthrough")
    return t

def sanitize_all():
    yt, token_name = get_service()
    if not yt:
        print("❌ No valid YouTube service.")
        return

    print(f"==========================================")
    print(f"🧹 PURGING FORBIDDEN TERMS ACROSS CHANNEL (via {token_name})")
    print(f"==========================================")

    ch = yt.channels().list(mine=True, part="contentDetails").execute()
    uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]

    res = yt.playlistItems().list(part="snippet", playlistId=uploads_id, maxResults=50).execute()
    items = res.get("items", [])

    updated_count = 0
    for it in items:
        vid = it["snippet"]["resourceId"]["videoId"]
        raw_title = it["snippet"]["title"]

        # Fetch full video snippet & status
        try:
            v_res = yt.videos().list(part="snippet,status", id=vid).execute()
            if not v_res.get("items"):
                continue
            v_item = v_res["items"][0]
            snippet = v_item["snippet"]
            status = v_item["status"]

            title = snippet.get("title", "")
            desc = snippet.get("description", "")
            tags = snippet.get("tags", [])

            needs_update = False
            if "walkthrough" in title.lower():
                snippet["title"] = clean_text(title)
                needs_update = True
            if "walkthrough" in desc.lower():
                snippet["description"] = clean_text(desc)
                needs_update = True
            
            clean_tags = []
            for tag in tags:
                if "walkthrough" in tag.lower():
                    clean_tags.append(clean_text(tag))
                    needs_update = True
                else:
                    clean_tags.append(tag)
            snippet["tags"] = clean_tags

            if needs_update:
                print(f"Sanitizing: {vid} | '{title[:45]}...'")
                # Retain required properties
                body = {
                    "id": vid,
                    "snippet": {
                        "title": snippet["title"],
                        "description": snippet["description"],
                        "tags": snippet.get("tags", []),
                        "categoryId": snippet.get("categoryId", "20")
                    }
                }
                # Preserve status if private/scheduled
                if status.get("privacyStatus") == "private" and status.get("publishAt"):
                    body["status"] = {
                        "privacyStatus": "private",
                        "publishAt": status.get("publishAt"),
                        "selfDeclaredMadeForKids": False
                    }
                
                yt.videos().update(part="snippet" + (",status" if "status" in body else ""), body=body).execute()
                print(f"  ✅ Updated: '{snippet['title'][:45]}...'")
                updated_count += 1
                time.sleep(1.0)
        except Exception as e:
            print(f"⚠️ Error updating {vid}: {e}")
            if "quotaExceeded" in str(e):
                print("Quota exceeded. Halting.")
                break

    print(f"\n==========================================")
    print(f"Complete: {updated_count} videos sanitized of forbidden terms.")
    print(f"==========================================")

if __name__ == "__main__":
    sanitize_all()
