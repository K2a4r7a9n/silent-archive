#!/usr/bin/env python3
"""
sync_quota_tasks.py
Synchronizes post-quota-reset YouTube tasks with persistent completion tracking,
multi-token rotation, and immediate 429/uploadRateLimitExceeded abort protection.
"""

import json
import os
import time
import warnings

warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.api_core")
import googleapiclient.discovery
from google.auth.transport.requests import Request
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILES = [
    os.path.join(BASE_DIR, "token.json"),
    os.path.join(BASE_DIR, "token_secondary.json"),
    os.path.join(BASE_DIR, "token_3.json"),
]
COMPLETED_IDS_FILE = os.path.join(BASE_DIR, "upload_queue", "completed_thumbnail_sync_ids.json")

# Cleared dead/superseded video IDs that already failed permanently (by8pvaqTHG8, uMd1vOYizt4)
OLD_VIDEOS_TO_DELETE = []

# Cleared missing/already-synced legacy thumbnail targets
THUMBNAIL_TASKS = []

PLAYLIST_TASKS = []


def _load_completed_ids() -> set:
    if os.path.exists(COMPLETED_IDS_FILE):
        try:
            with open(COMPLETED_IDS_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, list):
                return set(str(x) for x in data)
        except Exception:
            pass
    return set()


def _save_completed_ids(completed: set) -> None:
    os.makedirs(os.path.dirname(COMPLETED_IDS_FILE), exist_ok=True)
    with open(COMPLETED_IDS_FILE, "w") as f:
        json.dump(sorted(completed), f, indent=2)


def get_available_services():
    services = []
    for tf in TOKEN_FILES:
        if not os.path.exists(tf):
            continue
        try:
            creds = Credentials.from_authorized_user_file(tf)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                from youtube_uploader import save_oauth_token_atomic
                save_oauth_token_atomic(tf, creds)
            svc = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
            services.append((os.path.basename(tf), svc))
        except Exception as e:
            print(f"   ⚠️ Token {os.path.basename(tf)} skipped: {e}")
    return services


def main():
    services = get_available_services()
    if not services:
        print("❌ No valid YouTube API credentials available.")
        return

    svc_idx = 0
    _, yt = services[svc_idx]
    completed_ids = _load_completed_ids()

    print("🚀 POST-QUOTA-RESET CHANNEL SYNCHRONIZATION")
    print("=" * 60)

    print("\n[1/3] Checking old stuck limbo deletions...")
    for vid, name in OLD_VIDEOS_TO_DELETE:
        try:
            yt.videos().delete(id=vid).execute()
            print(f"   ✅ Deleted: {name} (ID: {vid})")
        except Exception as e:
            print(f"   ⚠️ Delete note for {name} ({vid}): {e}")

    print("\n[2/3] Checking queued master thumbnails...")
    try:
        from scripts.sync_all_afk_center_safe_thumbnails import _has_active_thumbnail_blocker, _write_thumb_cooldown
    except Exception:
        _has_active_thumbnail_blocker = lambda: ""
        _write_thumb_cooldown = lambda _r: None
    blocker = _has_active_thumbnail_blocker() if THUMBNAIL_TASKS else ""
    if blocker:
        print(f"   ⏭️ Deferring [2/3] master thumbnail tasks while active queue/cooldown present ({blocker}).")
    for vid, thumb_rel, title in ([] if blocker else THUMBNAIL_TASKS):
        if vid in completed_ids:
            print(f"   ⏭️ Skipping already-synced thumbnail: {title} ({vid})")
            continue
        thumb_path = os.path.join(BASE_DIR, thumb_rel)
        if not os.path.exists(thumb_path):
            print(f"   ⚠️ Thumbnail file not found (skipping): {thumb_path}")
            continue
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb_path)).execute()
            print(f"   ✅ Set thumbnail for: {title} ({vid})")
            completed_ids.add(vid)
            _save_completed_ids(completed_ids)
        except Exception as e:
            err_s = str(e)
            print(f"   ⚠️ Thumbnail error for {title} ({vid}): {err_s}")
            if "quotaExceeded" in err_s:
                svc_idx += 1
                if svc_idx >= len(services):
                    print("🛑 All tokens hit quotaExceeded — halting thumbnail tasks.")
                    break
                _, yt = services[svc_idx]
            elif any(tok in err_s for tok in ("uploadRateLimitExceeded", "429")):
                _write_thumb_cooldown(err_s)
                print("🛑 Channel daily uploadRateLimitExceeded / 429 hit — halting thumbnail tasks for today.")
                break

    print("\n[3/3] Assigning playlists...")
    for vid, pl_id, pl_name in PLAYLIST_TASKS:
        try:
            existing = yt.playlistItems().list(part="snippet", playlistId=pl_id, maxResults=50).execute()
            existing_vids = {it["snippet"]["resourceId"]["videoId"] for it in existing.get("items", [])}
            if vid in existing_vids:
                print(f"   ℹ️ Already in playlist {pl_name}: {vid}")
                continue
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pl_id,
                        "resourceId": {"kind": "youtube#video", "videoId": vid},
                    }
                },
            ).execute()
            print(f"   ✅ Added to playlist {pl_name}: {vid}")
        except Exception as e:
            print(f"   ⚠️ Playlist error for {vid} ({pl_name}): {e}")

    print("\n✨ All synchronization tasks finished!")

    try:
        from scripts.sync_all_afk_center_safe_thumbnails import sync_thumbnails as sync_afk
        print("\n[4/4] Uploading remaining Center-Safe AFK Journey Thumbnails...")
        sync_afk()
    except Exception as e:
        print(f"   ⚠️ AFK thumbnail sync notice: {e}")

    try:
        from cleanup_manager import cleanup_old_published_videos
        print("\n[5/5] Enforcing One-Week Storage Retention sweep...")
        cleanup_old_published_videos(days_threshold=7, dry_run=False, min_interval_hours=12.0)
    except Exception as ce:
        print(f"   ⚠️ Storage retention sweep notice: {ce}")


if __name__ == "__main__":
    main()
