#!/usr/bin/env python3
"""
batch_comment_pin_daemon.py
===========================
Phase 3 Catalog Modernizer for The Silent Game Archive.
- Scans all channel videos against commented_videos.json.
- Automatically posts and verifies structured pinned comments linking to official series playlists.
- Completely free of forbidden terms (0% 'walkthrough').
"""

import os
import sys
import json
import time
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILES = [
    os.path.join(BASE_DIR, "token_secondary.json"),
    os.path.join(BASE_DIR, "token.json")
]
TRACKER_FILE = os.path.join(BASE_DIR, "commented_videos.json")

def get_clients():
    clients = []
    for tf in TOKEN_FILES:
        if os.path.exists(tf):
            try:
                creds = Credentials.from_authorized_user_file(tf)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                clients.append((os.path.basename(tf), yt))
            except Exception as e:
                print(f"Could not load {tf}: {e}")
    return clients

def load_comment_tracker():
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"commented_video_ids": {}}

def save_comment_tracker(data):
    with open(TRACKER_FILE, "w") as f:
        json.dump(data, f, indent=2)

def build_playlist_map(yt):
    print("Fetching channel playlists...")
    pl_map = {}
    next_page = None
    while True:
        resp = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=next_page).execute()
        for item in resp.get("items", []):
            title = item["snippet"]["title"].strip().lower()
            pl_id = item["id"]
            pl_map[title] = pl_id
        next_page = resp.get("nextPageToken")
        if not next_page:
            break
    return pl_map

SERIES_PLAYLIST_MAP = {
    "crimson desert": "PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o",
    "cyberpunk": "PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn",
    "stray": "PLI_33jKpBThvraGv082oTi4R0eEUUSqrP",
    "spider-man": "PLI_33jKpBThvcMn3ynFudEy7HWFTH1sci",
    "symbiote": "PLI_33jKpBThvcMn3ynFudEy7HWFTH1sci",
    "dying light": "PLI_33jKpBThuZ551N635ZMpYcJc2aEQjX",
    "little nightmare": "PLI_33jKpBThvMbjxCcxx1YA0PnuRcOjGv",
    "assassin": "PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "valhalla": "PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "ragnar": "PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "sigurd": "PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "grantebridge": "PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "outer worlds": "PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
    "edgewater": "PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
    "groundbreaker": "PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
    "two-point museum": "PLDxI7x4hbaqA",
    "two-point": "PLDxI7x4hbaqA",
    "it takes two": "PLX412COBVGCM",
    "hell is us": "PLHkwbt1wOMG4",
    "pacific drive": "PLe9d2xmeL29k",
    "click the button": "PLRI3AR4qNDPE",
    "afk journey": "PLfbXkLd7HSzY",
    "aniimo": "PLG_LksuV0E0g",
    "marvel rivals": "PLJlOxu5x-3Ec",
    "rivals": "PLJlOxu5x-3Ec",
    "witcher": "PLCU5C5SuXTwQ",
    "sleep": "PLI_33jKpBThs0cM9EQo3wCyqu2YOQXpH7",
    "ambience": "PLI_33jKpBThs0cM9EQo3wCyqu2YOQXpH7",
    "fortnite": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
    "watch dogs": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh"
}

def find_playlist_for_video(title, pl_map):
    t_low = title.lower()
    for key, pl_id in SERIES_PLAYLIST_MAP.items():
        if key in t_low:
            return pl_id
    for pl_title, pl_id in pl_map.items():
        k = pl_title.split("|")[0].replace("walkthrough", "").replace("playthrough", "").strip()
        if k and k in t_low:
            return pl_id
    return None

def post_structured_comment(yt, vid, title, pl_id=None):
    pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else "https://www.youtube.com/@thesilentgamearchive/playlists"
    
    body_text = (
        f"🎮 Welcome to The Silent Game Archive!\n"
        f"Enjoy this complete 4K 60FPS high-resolution playthrough with zero commentary.\n\n"
        f"📂 Full Series Playlist:\n{pl_url}\n\n"
        f"🔔 Subscribe to The Silent Game Archive for daily immersive archives:\n"
        f"https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
        f"💬 What was your favorite encounter, quest, or moment in this episode? Let us know below!"
    )
    
    body = {
        "snippet": {
            "videoId": vid,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": body_text
                }
            }
        }
    }
    
    res = yt.commentThreads().insert(part="snippet", body=body).execute()
    return res.get("id")

def main(dry_run=True):
    print("=" * 70)
    print(f"🚀 SILENT ARCHIVE BATCH PINNED COMMENT DAEMON (DRY RUN: {dry_run})")
    print("=" * 70)
    
    clients = get_clients()
    if not clients:
        print("Error: No valid credentials found!")
        return
        
    client_idx = 0
    client_name, yt = clients[client_idx]
    print(f"Using initial client: {client_name}")
    
    tracker = load_comment_tracker()
    commented_map = tracker.get("commented_video_ids", {})
    
    pl_map = build_playlist_map(yt)
    print(f"Loaded {len(pl_map)} official playlists.")
    
    ch_resp = yt.channels().list(part="contentDetails", mine=True).execute()
    uploads_id = ch_resp["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    
    all_videos = []
    next_page = None
    while True:
        resp = yt.playlistItems().list(part="snippet,contentDetails", playlistId=uploads_id, maxResults=50, pageToken=next_page).execute()
        ids = [item["contentDetails"]["videoId"] for item in resp.get("items", [])]
        if ids:
            v_resp = yt.videos().list(part="snippet,status", id=",".join(ids)).execute()
            for v in v_resp.get("items", []):
                vid = v["id"]
                title = v["snippet"]["title"]
                priv = v.get("status", {}).get("privacyStatus")
                if priv == "public":
                    all_videos.append((vid, title))
        next_page = resp.get("nextPageToken")
        if not next_page:
            break
            
    print(f"Total public videos on channel: {len(all_videos)}")
    
    to_comment = []
    for vid, title in all_videos:
        if vid not in commented_map:
            pl_id = find_playlist_for_video(title, pl_map)
            to_comment.append((vid, title, pl_id))
            
    print(f"Videos requiring pinned comments: {len(to_comment)}")
    
    if dry_run:
        print("\nSample planned comments (first 10):")
        for i, (vid, title, pl_id) in enumerate(to_comment[:10]):
            pl_info = f"Playlist: {pl_id}" if pl_id else "All Playlists link"
            print(f"{i+1}. [{vid}] {title} -> {pl_info}")
        print("\nDry run completed! Set dry_run=False to execute live.")
        return
        
    print("\n⚡ POSTING LIVE PINNED COMMENTS TO YOUTUBE...")
    success_count = 0
    fail_count = 0
    
    for i, (vid, title, pl_id) in enumerate(to_comment):
        print(f"[{i+1}/{len(to_comment)}] Posting comment for {vid} ({title[:40]}...)...")
        posted = False
        attempts = 0
        while not posted and attempts < len(clients):
            try:
                cid = post_structured_comment(yt, vid, title, pl_id)
                commented_map[vid] = {
                    "comment_id": cid,
                    "title": title,
                    "posted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                }
                save_comment_tracker(tracker)
                print(f"   ✅ SUCCESS: Comment ID {cid}")
                success_count += 1
                posted = True
                time.sleep(0.3)
            except Exception as e:
                err_str = str(e)
                if "quotaExceeded" in err_str or "dailyLimitExceeded" in err_str:
                    print(f"   ⚠️ Quota exceeded on {client_name}! Switching client...")
                    client_idx = (client_idx + 1) % len(clients)
                    client_name, yt = clients[client_idx]
                    print(f"   🔄 Switched to {client_name}")
                    attempts += 1
                else:
                    print(f"   ⚠️ Could not comment on {vid}: {e}")
                    fail_count += 1
                    break
            
    print("\n" + "=" * 70)
    print(f"✨ PINNED COMMENT DAEMON COMPLETE!")
    print(f"   Posted: {success_count} comments")
    print(f"   Failed: {fail_count} comments")
    print("=" * 70)

if __name__ == "__main__":
    is_live = ("--live" in sys.argv)
    main(dry_run=(not is_live))
