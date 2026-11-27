#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    service = get_service()
    
    video_ids = [
        "nbQ4dAIVOsg", # AFK Part 1
        "rWNcd8toOvk", # CD 25
        "ns0dIgzTGuk", # AFK Part 2
        "-BFFrHE4qLs", # CD 26
        "vWb_QXnOY2k", # Two Point Museum Part 1
        "__Kb99URftM", # CD 27
        "rRXnzP5x5kA", # Click The Button Part 1
        "wLtENBNJexU", # Click The Button Part 2
        "umkWIIJLYnA", # Click The Button Part 3
        "dvypImB8cAk"  # CD 28
    ]
    
    resp = service.videos().list(part="snippet,status", id=",".join(video_ids)).execute()
    items = resp.get("items", [])
    
    print(f"Total videos fetched: {len(items)}\n")
    
    sorted_items = sorted(items, key=lambda x: x.get("status", {}).get("publishAt", ""))
    
    for item in sorted_items:
        vid = item["id"]
        snip = item["snippet"]
        stat = item["status"]
        pub_at = stat.get("publishAt", "UNSCHEDULED")
        title = snip.get("title", "")
        desc = snip.get("description", "")
        tags = snip.get("tags", [])
        
        print("="*60)
        print(f"ID: {vid} | PublishAt: {pub_at}")
        print(f"Title: {title}")
        print(f"Tags ({len(tags)}): {tags[:8]}")
        first_few_lines = desc.split("\n")[:4]
        print("Desc start:")
        for line in first_few_lines:
            print(f"  {line}")
        print("="*60)

if __name__ == "__main__":
    main()
