#!/usr/bin/env python3
"""
update_channel_watermark.py
===========================
Uploads and applies the clean vector mascot YouTube Video Corner Watermark
(`channel_branding/youtube_watermark_800x800.png`) across the Entire Video (`offsetFromStart: 0`)
on The Silent Game Archive via the YouTube Data API v3 (`watermarks.set`).
Also updates the X / Twitter (@NewbyGamerz) profile avatar via OAuth 1.0a (`update_profile_image`).
"""

import os
import sys
from googleapiclient.http import MediaFileUpload
from youtube_uploader import get_authenticated_service, verify_target_channel, TOKEN_FILE, TOKEN_SECONDARY
from twitter_publisher import _load_env_var

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WATERMARK_PATH = os.path.join(BASE_DIR, "channel_branding", "youtube_watermark_800x800.png")
DEFAULT_PFP_PATH = os.path.join(BASE_DIR, "channel_branding", "master_pfp_1080x1080.jpg")


def upload_and_set_youtube_watermark(watermark_path=DEFAULT_WATERMARK_PATH):
    if not os.path.exists(watermark_path):
        print(f"❌ Watermark file not found: {watermark_path}")
        return False

    for token_path in [TOKEN_FILE, TOKEN_SECONDARY]:
        if not os.path.exists(token_path):
            continue
        service = get_authenticated_service(token_path)
        if not service:
            continue
        try:
            verify_target_channel(service)
            ch_id = "UCGZKYQYDbCg-xtUVYyShO-A"
            print(f"🎯 Uploading YouTube Video Corner Watermark ({os.path.basename(watermark_path)}) for {ch_id} via {os.path.basename(token_path)}...")
            body = {
                "timing": {
                    "type": "offsetFromStart",
                    "offsetMs": 0,
                },
                "position": {
                    "type": "corner",
                    "cornerPosition": "bottomRight",
                },
            }
            service.watermarks().set(
                channelId=ch_id,
                body=body,
                media_body=MediaFileUpload(watermark_path, mimetype="image/png", resumable=False),
            ).execute()
            print(f"✅ Successfully updated YouTube Video Corner Watermark (Entire Video) for {ch_id}!")
            return True
        except Exception as e:
            print(f"⚠️ {os.path.basename(token_path)} watermark notice: {e}")
            continue

    print("⏳ Deferred: YouTube Watermark will be pushed automatically when YouTube API quota resets.")
    return False


def update_twitter_profile_avatar(pfp_path=DEFAULT_PFP_PATH):
    if not os.path.exists(pfp_path):
        return False
    try:
        import tweepy
        api_key = _load_env_var("TWITTER_API_KEY")
        api_secret = _load_env_var("TWITTER_API_SECRET")
        acc_tok = _load_env_var("TWITTER_ACCESS_TOKEN")
        acc_sec = _load_env_var("TWITTER_ACCESS_SECRET")
        if all([api_key, api_secret, acc_tok, acc_sec]):
            auth = tweepy.OAuth1UserHandler(api_key, api_secret, acc_tok, acc_sec)
            api_v1 = tweepy.API(auth)
            api_v1.update_profile_image(filename=pfp_path)
            print("✅ Successfully updated X / Twitter (@NewbyGamerz) profile picture!")
            return True
    except Exception as e:
        print(f"ℹ️ X/Twitter avatar note: {e}")
    return False


if __name__ == "__main__":
    target_wm = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_WATERMARK_PATH
    upload_and_set_youtube_watermark(target_wm)
    update_twitter_profile_avatar(DEFAULT_PFP_PATH)
