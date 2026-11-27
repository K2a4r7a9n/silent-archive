#!/usr/bin/env python3
"""
sync_all_afk_center_safe_thumbnails.py
Uploads remaining Center-Safe AFK Journey thumbnails to YouTube Studio,
skipping video IDs already recorded in upload_queue/completed_thumbnail_sync_ids.json
and breaking immediately on 429 / uploadRateLimitExceeded.
"""

import json
import os
import time
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILES = [
    os.path.join(BASE_DIR, "token.json"),
    os.path.join(BASE_DIR, "token_secondary.json"),
    os.path.join(BASE_DIR, "token_3.json"),
]
COMPLETED_IDS_FILE = os.path.join(BASE_DIR, "upload_queue", "completed_thumbnail_sync_ids.json")
THUMB_COOLDOWN_FILE = os.path.join(BASE_DIR, "upload_queue", ".yt_thumb_cooldown.json")
MAX_LEGACY_PER_RUN = 3

AFK_EPISODES = [
    ("Part 1", "nbQ4dAIVOsg", "thumbnails/thumb_Afk_Journey_Part_1.jpg"),
    ("Part 2", "ns0dIgzTGuk", "thumbnails/thumb_Afk_Journey_Part_2.jpg"),
    ("Part 3", "R43xxInOVho", "thumbnails/thumb_Afk_Journey_Part_3.jpg"),
    ("Part 4", "wGLvkeTp7ws", "thumbnails/thumb_Afk_Journey_Part_4.jpg"),
    ("Part 5", "owSIh9KrdRU", "thumbnails/thumb_Afk_Journey_Part_5.jpg"),
    ("Part 6", "e0n95AzstVY", "thumbnails/thumb_Afk_Journey_Part_6.jpg"),
    ("Part 7", "lnQ_srYiEeg", "thumbnails/thumb_Afk_Journey_Part_7.jpg"),
    ("Part 8", "2t60Epx0QzY", "thumbnails/thumb_Afk_Journey_Part_8.jpg"),
    ("Part 9", "Ff5vsFXiPls", "thumbnails/thumb_Afk_Journey_Part_9.jpg"),
    ("Part 10", "AhvIhzsChy0", "thumbnails/thumb_Afk_Journey_Part_10.jpg"),
    ("Part 11", "htqbMVgs_xc", "thumbnails/thumb_Afk_Journey_Part_11.jpg"),
    ("Part 11.5", "eN6x_VKWl8I", "thumbnails/thumb_Afk_Journey_Part_11.5.jpg"),
    ("Part 12", "kx2fm4Pcnjo", "thumbnails/thumb_Afk_Journey_Part_12.jpg"),
    ("Part 13", "1-V4jXLSxoc", "thumbnails/thumb_Afk_Journey_Part_13.jpg"),
    ("Part 14", "qwwN3f6YJuM", "thumbnails/thumb_Afk_Journey_Part_14.jpg"),
    ("Part 15", "LlPqwUNauIs", "thumbnails/thumb_Afk_Journey_Part_15.jpg"),
    ("Part 16", "lkgNV8zvGwk", "thumbnails/thumb_Afk_Journey_Part_16.jpg"),
    ("Part 17", "XoEx0ES6eEs", "thumbnails/thumb_Afk_Journey_Part_17.jpg"),
    ("Part 18", "Tc6q2pwaJnA", "thumbnails/thumb_Afk_Journey_Part_18.jpg"),
    ("Part 19", "qNExzpJnXwY", "thumbnails/thumb_Afk_Journey_Part_19.jpg"),
    ("Part 20", "Tikacz6rhL4", "thumbnails/thumb_Afk_Journey_Part_20.jpg"),
    ("Part 21", "ib25JZjQEXM", "thumbnails/thumb_Afk_Journey_Part_21.jpg"),
    ("Part 22", "-Qq7qMoj0Aw", "thumbnails/thumb_Afk_Journey_Part_22.jpg"),
]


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


def get_youtube_services():
    services = []
    for tf in TOKEN_FILES:
        if os.path.exists(tf):
            try:
                creds = Credentials.from_authorized_user_file(tf)
                if creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    with open(tf, "w") as f:
                        f.write(creds.to_json())
                client = build("youtube", "v3", credentials=creds)
                client.channels().list(part="id", mine=True).execute()
                print(f"🔑 Authenticated using: {os.path.basename(tf)}")
                services.append((os.path.basename(tf), client))
            except Exception as e:
                print(f"⚠️ {os.path.basename(tf)} not ready or quota exceeded: {e}")
    return services


def _has_active_thumbnail_blocker() -> str:
    q_dir = os.path.join(BASE_DIR, "upload_queue")
    pt_file = os.path.join(q_dir, "pending_thumbnail_sync.json")
    try:
        if os.path.exists(pt_file):
            with open(pt_file, "r") as f:
                if json.load(f):
                    return "pending_thumbnail_sync.json is non-empty"
    except Exception:
        pass
    try:
        if os.path.exists(THUMB_COOLDOWN_FILE):
            with open(THUMB_COOLDOWN_FILE, "r") as f:
                until = float(json.load(f).get("cooldown_until_epoch", 0))
            if until > time.time():
                return ".yt_thumb_cooldown.json is active"
    except Exception:
        pass
    if os.path.exists(q_dir):
        for fn in os.listdir(q_dir):
            if fn.startswith("package_") and fn.endswith(".json"):
                try:
                    with open(os.path.join(q_dir, fn), "r") as f:
                        if json.load(f).get("status") in ("ready_for_upload", "awaiting_complete_package"):
                            return f"queued package {fn} waiting for upload"
                except Exception:
                    pass
    return ""


def _write_thumb_cooldown(reason: str) -> None:
    try:
        os.makedirs(os.path.dirname(THUMB_COOLDOWN_FILE), exist_ok=True)
        payload = json.dumps({"cooldown_until_epoch": time.time() + 3600, "reason": str(reason)[:200]}, indent=2)
        with open(THUMB_COOLDOWN_FILE, "w") as f:
            f.write(payload)
    except Exception:
        pass


def sync_thumbnails():
    blocker = _has_active_thumbnail_blocker()
    if blocker:
        print(f"⏭️ Deferring legacy AFK thumbnail backfill while active upload/Tier-1 queue is non-empty ({blocker}).")
        return True

    completed_ids = _load_completed_ids()
    pending = [(l, v, p) for (l, v, p) in AFK_EPISODES if v not in completed_ids]
    if not pending:
        print("✅ All AFK Journey Center-Safe thumbnails are already synced.")
        return True

    pending = pending[:MAX_LEGACY_PER_RUN]
    services = get_youtube_services()
    if not services:
        print("❌ Cannot sync thumbnails right now: all tokens have exceeded quota or are invalid.")
        return False

    svc_idx = 0
    _, yt = services[svc_idx]
    print(f"\n🚀 Syncing up to {len(pending)} Center-Safe Thumbnails ({len(AFK_EPISODES) - len(completed_ids)} total remaining)...\n")
    success_count = 0

    for label, vid, rel_path in pending:
        abs_path = os.path.join(BASE_DIR, rel_path)
        if not os.path.exists(abs_path):
            print(f"❌ File missing for {label}: {rel_path}")
            continue

        try:
            media = MediaFileUpload(abs_path, mimetype="image/jpeg", resumable=True)
            yt.thumbnails().set(videoId=vid, media_body=media).execute()
            print(f"✅ Uploaded {label:10} (ID: {vid}) -> {os.path.basename(rel_path)}")
            completed_ids.add(vid)
            _save_completed_ids(completed_ids)
            success_count += 1
            time.sleep(1)
        except Exception as e:
            err_s = str(e)
            print(f"⚠️ Failed uploading {label} (ID: {vid}): {err_s}")
            if "quotaExceeded" in err_s:
                svc_idx += 1
                if svc_idx >= len(services):
                    print("🛑 All tokens hit quotaExceeded — stopping AFK thumbnail sync.")
                    break
                _, yt = services[svc_idx]
            elif any(tok in err_s for tok in ("uploadRateLimitExceeded", "429")):
                _write_thumb_cooldown(err_s)
                print("🛑 Channel daily uploadRateLimitExceeded / 429 hit — halting AFK thumbnail sync for today.")
                break

    print(f"\n✨ Sync completed: {success_count}/{len(pending)} uploaded in this run.")
    return len(_load_completed_ids().intersection({v for _, v, _ in AFK_EPISODES})) == len(AFK_EPISODES)


if __name__ == "__main__":
    sync_thumbnails()
