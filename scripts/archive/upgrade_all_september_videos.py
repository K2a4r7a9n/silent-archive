#!/usr/bin/env python3
"""
upgrade_all_september_videos.py
===============================
Comprehensive upgrade for all September 2026 public uploads on The Silent Game Archive:
1. Video Descriptions: Injects official series playlist link, like CTA, and subscribe hook.
2. Pinned Comments: In-place upgrades or creates the active retention bridge (Next Episode link + Playlist + Chapters).
3. Automatically routes across tokens and records usage via QuotaLedger.
"""

import os
import sys
import json
import time
import re
from datetime import datetime, timezone
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from auto_comment_daemon import PLAYLIST_MAP, get_playlist_for_game, build_comment_text
from quota_ledger import QuotaLedger

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")

def get_clients():
    clients = []
    # Prefer secondary token first to preserve primary
    for p in [TOKEN_SEC, TOKEN_PRI]:
        if os.path.exists(p):
            try:
                creds = Credentials.from_authorized_user_file(p)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                clients.append((os.path.basename(p), yt))
            except Exception as e:
                print(f"[AUTH ERROR] {p}: {e}")
    return clients

def run():
    clients = get_clients()
    if not clients:
        print("No valid YouTube clients available.")
        return

    working_token, working_yt = clients[0]
    ledger = QuotaLedger()

    def call_api(fn):
        nonlocal working_token, working_yt
        try:
            return fn(working_yt)
        except Exception as e:
            if "quotaExceeded" in str(e):
                print(f"⚠️ Quota exceeded on {working_token}! Attempting failover...")
                for t_name, t_yt in clients:
                    if t_name != working_token:
                        working_token = t_name
                        working_yt = t_yt
                        print(f"✅ Successfully failed over to {working_token}!")
                        return fn(working_yt)
            raise e

    print("Fetching channel uploads...")
    ch = call_api(lambda yt: yt.channels().list(mine=True, part="contentDetails").execute())
    ledger.record_usage(working_token, "list")
    uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]

    all_items = []
    pt = None
    seen = set()
    while True:
        res = call_api(lambda yt: yt.playlistItems().list(part="snippet,status", playlistId=uploads_id, maxResults=50, pageToken=pt).execute())
        ledger.record_usage(working_token, "list")
        for it in res.get("items", []):
            vid = it["snippet"]["resourceId"]["videoId"]
            if vid not in seen:
                seen.add(vid)
                all_items.append(it)
        pt = res.get("nextPageToken")
        if not pt:
            break

    # Build episode map across all uploads for Next Episode chaining
    episode_map = {} # (game_key, part_num) -> (vid, title)
    for it in all_items:
        t = it["snippet"]["title"]
        vid = it["snippet"]["resourceId"]["videoId"]
        pm = re.search(r"part\s*(\d+(?:\.5)?)", t, re.IGNORECASE)
        if pm:
            try:
                p_val = float(pm.group(1))
                _, gk = get_playlist_for_game(t)
                episode_map[(gk, p_val)] = (vid, t)
            except Exception:
                pass

    # Filter September public long-form videos
    sept_videos = []
    for it in all_items:
        vid = it["snippet"]["resourceId"]["videoId"]
        title = it["snippet"]["title"]
        status = it.get("status", {}).get("privacyStatus")
        pub_at = it["snippet"].get("publishedAt", "")
        if status == "public" and pub_at.startswith("2026-09") and "#shorts" not in title.lower():
            sept_videos.append(it)

    print(f"\n=======================================================")
    print(f"UPGRADING {len(sept_videos)} SEPTEMBER 2026 PUBLIC VIDEOS")
    print(f"=======================================================\n")

    desc_updated = 0
    comments_updated = 0

    for idx, it in enumerate(sept_videos, 1):
        vid = it["snippet"]["resourceId"]["videoId"]
        title = it["snippet"]["title"]
        desc_snippet = it["snippet"].get("description", "")

        print(f"[{idx}/{len(sept_videos)}] Checking: {title[:55]} ({vid})")

        # 1. Fetch full live video snippet
        try:
            v_res = call_api(lambda yt: yt.videos().list(part="snippet", id=vid).execute())
            ledger.record_usage(working_token, "list")
            if not v_res.get("items"):
                continue
            video_full = v_res["items"][0]
            snippet = video_full["snippet"]
            cur_desc = snippet.get("description", "")
        except Exception as e:
            print(f"  ⚠️ Error fetching video {vid}: {e}")
            continue

        pl_url, game_key = get_playlist_for_game(title)

        # 2. Check Description
        if "playlist?list=" not in cur_desc:
            print(f"  📝 Updating description (injecting playlist & retention CTA)...")
            clean_tag = game_key.title().replace(" ", "").replace(":", "").replace("-", "")
            additions = []
            additions.append(f"\n📂 Full Series Playlist: {pl_url}")
            if "leave a like" not in cur_desc:
                additions.append("👍 If you enjoy peaceful, ultra-high-fidelity 4K gameplay without commentary, leave a like to support the archive!")
            if "sub_confirmation=1" not in cur_desc:
                additions.append("🔔 Subscribe for daily silent releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1")
            if "#" not in cur_desc:
                additions.append(f"\n#{clean_tag} #Gaming #NoCommentary #Playthrough")

            new_desc = cur_desc.rstrip() + "\n" + "\n".join(additions)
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
                call_api(lambda yt: yt.videos().update(part="snippet", body=update_body).execute())
                ledger.record_usage(working_token, "update_video")
                desc_updated += 1
                cur_desc = new_desc
                print(f"  ✅ Description updated!")
                time.sleep(1.0)
            except Exception as de:
                print(f"  ⚠️ Failed to update description: {de}")

        # 3. Check / Update Pinned Comment
        # Resolve Next Episode URL
        next_vid_url = None
        pm = re.search(r"part\s*(\d+(?:\.5)?)", title, re.IGNORECASE)
        if pm:
            try:
                cur_p = float(pm.group(1))
                # Next integer part or .5
                candidates = [cur_p + 0.5, cur_p + 1.0] if cur_p == 11 else [cur_p + 1.0]
                for n_p in candidates:
                    if (game_key, n_p) in episode_map:
                        nxt_id, _ = episode_map[(game_key, n_p)]
                        next_vid_url = f"https://www.youtube.com/watch?v={nxt_id}"
                        break
            except Exception:
                pass

        desired_comment = build_comment_text(title, vid, description=cur_desc, next_video_url=next_vid_url)

        try:
            c_res = call_api(lambda yt: yt.commentThreads().list(part="snippet", videoId=vid, maxResults=5).execute())
            ledger.record_usage(working_token, "list")

            archive_cid = None
            archive_ctext = ""
            for c_it in c_res.get("items", []):
                top_c = c_it["snippet"]["topLevelComment"]
                author = top_c["snippet"].get("authorDisplayName", "")
                if "silent" in author.lower() or "archive" in author.lower():
                    archive_cid = top_c["id"]
                    archive_ctext = top_c["snippet"].get("textOriginal", "")
                    break

            if archive_cid:
                is_generic = "Episode Start & Introduction" in archive_ctext or "Main Objective Progression" in archive_ctext
                missing_next = (next_vid_url is not None) and ("Next Episode" not in archive_ctext)
                missing_pl = "playlist?list=" not in archive_ctext

                if is_generic or missing_next or missing_pl:
                    print(f"  🔄 Upgrading outdated pinned comment...")
                    body = {
                        "id": archive_cid,
                        "snippet": {"textOriginal": desired_comment}
                    }
                    call_api(lambda yt: yt.comments().update(part="snippet", body=body).execute())
                    ledger.record_usage(working_token, "update_comment")
                    comments_updated += 1
                    print(f"  ✅ Comment in-place upgraded!")
                    time.sleep(1.0)
                else:
                    print(f"  ✓ Comment already up-to-date.")
            else:
                print(f"  ➕ Posting new pinned retention comment...")
                body = {
                    "snippet": {
                        "videoId": vid,
                        "topLevelComment": {"snippet": {"textOriginal": desired_comment}}
                    }
                }
                call_api(lambda yt: yt.commentThreads().insert(part="snippet", body=body).execute())
                ledger.record_usage(working_token, "add_comment")
                comments_updated += 1
                print(f"  ✅ Comment posted!")
                time.sleep(1.0)

        except Exception as ce:
            print(f"  ⚠️ Comment error: {ce}")

    print("\n" + "="*60)
    print(f"SEPTEMBER RETENTION PASS COMPLETE!")
    print(f"Descriptions Updated: {desc_updated}")
    print(f"Comments Created/Upgraded: {comments_updated}")
    print("="*60 + "\n")

if __name__ == "__main__":
    run()
