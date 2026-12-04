#!/opt/homebrew/bin/python3.11
"""
Channel Customizer for The Silent Game Archive 3-Channel Network
================================================================
Applies verified YouTube Data API v3 channel banners, descriptions, and keywords
for:
- `ambience`: The Silent Ambience Archive
- `mobile`: The Silent Mobile Archive
- `main`: The Silent Game Archive

Also tracks local profile picture paths (`800x800` avatars in `channel_branding/`),
which must be uploaded via YouTube Studio Branding UI since YouTube Data API v3
does not expose a channel avatar upload endpoint.
"""

import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from googleapiclient.http import MediaFileUpload
from channel_router import load_channels_config, is_channel_ready_for_upload
from youtube_uploader import get_authenticated_service, verify_target_channel

CHANNEL_BRANDING_SPECS = {
    "ambience": {
        "banner_rel": os.path.join("channel_branding", "Channel_Banner_Silent_Ambience_Archive_2560x1440.jpg"),
        "avatar_rel": os.path.join("channel_branding", "Channel_Avatar_Silent_Ambience_Archive_800x800.jpg"),
        "description": (
            "Welcome to The Silent Ambience Archive — uninterrupted 4K 60FPS gaming world soundscapes, "
            "dynamic weather, twilight forests, rainy neon coastlines, and 1–5+ hour ambient atmospheres "
            "built for studying, deep work, coding, and sleep.\n\n"
            "Zero commentary. Zero distractions. Just pure living game worlds in crystal-clear audio & visual fidelity.\n\n"
            "Explore our sister channels:\n"
            "• Main AAA No-Commentary Archive: The Silent Game Archive (@thesilentgamearchive)\n"
            "• Native 120FPS Mobile Archive: The Silent Mobile Archive\n\n"
            "#GameAmbience #StudyAmbience #SleepAmbience #4K60FPS #NoCommentary"
        ),
        "keywords": (
            '"4K game ambience" "gaming ambience" "video game soundscapes" '
            '"study ambience" "sleep ambience" "GTA 6 ambience" '
            '"open world ambience" "no commentary" "ambient gaming"'
        ),
    },
    "mobile": {
        "banner_rel": os.path.join("channel_branding", "Channel_Banner_Silent_Mobile_Archive_2560x1440.jpg"),
        "avatar_rel": os.path.join("channel_branding", "Channel_Avatar_Silent_Mobile_Archive_800x800.jpg"),
        "description": (
            "Welcome to The Silent Mobile Archive — dedicated to Native 120FPS & 60FPS mobile and strategy "
            "gaming archives with zero commentary.\n\n"
            "Featuring AFK Journey high-deficit Dream Realm & Legend Trial clears, Phantimal Stage pushes, "
            "hero showcases, PlinkIdle runs, Clicky Islands progression, and daily high-retention mobile Shorts.\n\n"
            "Explore our sister channels:\n"
            "• Main AAA No-Commentary Archive: The Silent Game Archive (@thesilentgamearchive)\n"
            "• 1–5 Hour World Soundscapes: The Silent Ambience Archive\n\n"
            "#AFKJourney #MobileGaming #120FPS #NoCommentary #GamingArchive"
        ),
        "keywords": (
            '"AFK Journey" "AFK Journey 120FPS" "mobile gaming no commentary" '
            '"gacha boss fights" "AFK Journey Dream Realm" "native mobile 120FPS" '
            '"mobile gameplay archive" "PlinkIdle" "Clicky Islands"'
        ),
    },
    "main": {
        "banner_rel": os.path.join("assets", "branding", "verified_live_banner_now.jpg"),
        "avatar_rel": os.path.join("channel_branding", "Channel_Avatar_Silent_Game_Archive_800x800.jpg"),
        "description": (
            "Welcome to The Silent Game Archive — pure 4K 60FPS AAA story playthroughs, boss fights, "
            "secret encounters, and Full Game Movies with zero commentary.\n\n"
            "Featured pillars: Grand Theft Auto VI, Call of Duty, story-driven RPGs, and co-op showcases.\n\n"
            "Explore our sister channels:\n"
            "• 1–5 Hour Game World Soundscapes: The Silent Ambience Archive\n"
            "• Native 120FPS Mobile & AFK Journey: The Silent Mobile Archive\n\n"
            "#TheSilentGameArchive #NoCommentary #4K60FPS #GTAVI #GameplayArchive"
        ),
        "keywords": (
            '"The Silent Game Archive" "GTA 6 gameplay" "4K 60FPS no commentary" '
            '"full game movies" "story playthrough" "boss fights no commentary" "AAA gaming archive"'
        ),
    },
}


def apply_channel_customization(
    channel_key: str,
    dry_run: bool = False,
    apply_banner: bool = True,
    apply_description: bool = True,
) -> dict:
    """Applies verified description, keywords, and banner artwork via YouTube Data API v3."""
    if channel_key not in CHANNEL_BRANDING_SPECS:
        return {"channel_key": channel_key, "status": "error", "error": f"Unknown channel key: {channel_key}"}

    spec = CHANNEL_BRANDING_SPECS[channel_key]
    banner_path = os.path.join(BASE_DIR, spec["banner_rel"])
    avatar_path = os.path.join(BASE_DIR, spec["avatar_rel"])

    cfg = load_channels_config()
    entry = (cfg.get("channels") or {}).get(channel_key) or {}
    expected_cid = str(entry.get("channel_id") or "").strip()
    expected_name = str(entry.get("name") or channel_key)

    ready, ready_reason = is_channel_ready_for_upload(channel_key)
    if dry_run:
        return {
            "channel_key": channel_key,
            "channel_id": expected_cid,
            "name": expected_name,
            "status": "dry_run",
            "ready": ready,
            "ready_reason": ready_reason,
            "banner_exists": os.path.exists(banner_path),
            "banner_path": banner_path,
            "avatar_exists": os.path.exists(avatar_path),
            "avatar_path": avatar_path,
        }

    if not ready:
        return {
            "channel_key": channel_key,
            "status": "skipped_not_ready",
            "reason": ready_reason,
            "banner_path": banner_path,
            "avatar_path": avatar_path,
        }

    tok_name = (entry.get("tokens") or [None])[0]
    tok_path = tok_name if (tok_name and os.path.isabs(tok_name)) else (os.path.join(BASE_DIR, tok_name) if tok_name else None)
    service = get_authenticated_service(token_path=tok_path)
    if not service:
        return {"channel_key": channel_key, "status": "error", "error": f"Auth failed for {tok_path}"}

    verify_target_channel(service, expected_channel_id=expected_cid, expected_label=expected_name)

    banner_url = None
    banner_updated = False
    if apply_banner and os.path.exists(banner_path):
        ins_res = service.channelBanners().insert(
            media_body=MediaFileUpload(banner_path, mimetype="image/jpeg", resumable=True)
        ).execute()
        banner_url = ins_res.get("url")
        banner_updated = bool(banner_url)

    ch_res = service.channels().list(mine=True, part="brandingSettings").execute()
    items = ch_res.get("items") or []
    if not items:
        return {"channel_key": channel_key, "status": "error", "error": "channels.list returned 0 items"}

    ch_item = items[0]
    ch_id = ch_item["id"]
    branding = ch_item.get("brandingSettings") or {}
    ch_brand = branding.setdefault("channel", {})
    if apply_description:
        ch_brand["description"] = spec["description"]
        ch_brand["keywords"] = spec["keywords"]
    if banner_url:
        branding.setdefault("image", {})["bannerExternalUrl"] = banner_url

    service.channels().update(
        part="brandingSettings",
        body={"id": ch_id, "brandingSettings": branding},
    ).execute()

    return {
        "channel_key": channel_key,
        "channel_id": ch_id,
        "name": expected_name,
        "status": "updated",
        "banner_updated": banner_updated,
        "banner_path": banner_path,
        "avatar_path": avatar_path,
        "description_updated": bool(apply_description),
        "note": "Profile picture (800x800 avatar) must be uploaded in YouTube Studio Branding UI (not supported by YouTube Data API v3).",
    }


def main():
    parser = argparse.ArgumentParser(description="Customize branding for The Silent Game Archive channels")
    parser.add_argument("--channel", required=True, choices=["ambience", "mobile", "main", "all"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-banner", action="store_true")
    parser.add_argument("--no-description", action="store_true")
    args = parser.parse_args()

    targets = ["ambience", "mobile"] if args.channel == "all" else [args.channel]
    for tgt in targets:
        res = apply_channel_customization(
            tgt,
            dry_run=args.dry_run,
            apply_banner=not args.no_banner,
            apply_description=not args.no_description,
        )
        print(res, flush=True)


if __name__ == "__main__":
    main()
