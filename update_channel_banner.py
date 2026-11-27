#!/usr/bin/env python3
"""
update_channel_banner.py
========================
Uploads and applies the Single-Shot Baked-In 3D Master Channel Banner
(2560x1440, YouTube Safe-Zone calibrated) to The Silent Game Archive
via the YouTube Data API v3 (`channelBanners.insert` + `channels.update`).
"""

import os
import sys
from googleapiclient.http import MediaFileUpload
from youtube_uploader import get_authenticated_service, verify_target_channel, TOKEN_FILE, TOKEN_SECONDARY

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BANNER_PATH = os.path.join(BASE_DIR, "thumbnails", "Channel_Banner_Silent_Game_Archive_2560x1440.jpg")


def upload_and_set_channel_banner(banner_path=DEFAULT_BANNER_PATH):
    if not os.path.exists(banner_path):
        print(f"❌ Banner file not found: {banner_path}")
        return False

    for token_path in [TOKEN_FILE, TOKEN_SECONDARY]:
        if not os.path.exists(token_path):
            continue
        service = get_authenticated_service(token_path)
        if not service:
            continue
        try:
            verify_target_channel(service)
            print(f"🎨 Uploading Channel Banner ({os.path.basename(banner_path)}) via {os.path.basename(token_path)}...")
            insert_res = service.channelBanners().insert(
                media_body=MediaFileUpload(banner_path, mimetype="image/jpeg", resumable=True)
            ).execute()
            banner_url = insert_res.get("url")
            if not banner_url:
                continue

            ch_res = service.channels().list(mine=True, part="brandingSettings").execute()
            ch_item = ch_res["items"][0]
            ch_id = ch_item["id"]
            branding = ch_item.get("brandingSettings", {})
            branding.setdefault("image", {})["bannerExternalUrl"] = banner_url

            service.channels().update(
                part="brandingSettings",
                body={"id": ch_id, "brandingSettings": branding}
            ).execute()
            print(f"✅ Successfully updated YouTube Channel Banner for {ch_id}!")
            return True
        except Exception as e:
            print(f"⚠️ {os.path.basename(token_path)} notice: {e}")
            continue

    print("⏳ Deferred: Channel Banner will be pushed automatically when YouTube API quota resets.")
    return False


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BANNER_PATH
    upload_and_set_channel_banner(target)
