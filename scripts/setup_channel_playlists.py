#!/opt/homebrew/bin/python3.11
"""
Channel Playlist Bootstrapper (`scripts/setup_channel_playlists.py`)
=====================================================================
Idempotently ensures dedicated YouTube playlists exist on:
- `mobile`: The Silent Mobile Archive (`UCq_SQi47_e2wLNxPuiqfiXQ`)
- `ambience`: The Silent Ambience Archive (`UC-sSy5W8LmSA9t0TpMncidQ`)

Saves the resulting per-channel playlist mapping into
`config/channel_playlists_by_channel.json`.
"""

import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from channel_router import (
    load_channel_playlists,
    load_channels_config,
    save_channel_playlist_id,
)
from youtube_uploader import get_authenticated_service, verify_target_channel

CHANNEL_PLAYLIST_TEMPLATES = {
    "mobile": [
        (
            "afk journey",
            "AFK Journey | Native Mobile 120FPS No Commentary",
            "Complete AFK Journey Native Mobile 120FPS archive — daily progression, Dream Realm, Legend Trials, Phantimal Stages, and boss clears with zero commentary.",
        ),
        (
            "afk journey dream realm",
            "AFK Journey — Dream Realm & Boss Clears (120FPS)",
            "Focused AFK Journey Dream Realm bosses, Primal Lord encounters, and high-damage clears in 120FPS with zero commentary.",
        ),
        (
            "afk journey trials",
            "AFK Journey — Dura's Trials, Legend Trials & Stages (120FPS)",
            "Focused AFK Journey Dura's Trials, Legend Trials, Tower floors, and AFK Stage clears in Native 120FPS.",
        ),
        (
            "plinkidle",
            "PlinkIdle | 60FPS No Commentary Gameplay",
            "Relaxing PlinkIdle pegboard physics cascades, multiplier builds, and prestige runs in crisp 60FPS with zero commentary.",
        ),
        (
            "clicky islands",
            "Clicky Islands | 60FPS No Commentary Gameplay",
            "Clicky Islands settlement expansion, production upgrades, and island unlocks in 60FPS with zero commentary.",
        ),
        (
            "shred dead",
            "Shred Dead | No Commentary Gameplay",
            "Shred Dead high-intensity action runs and upgrades with zero commentary.",
        ),
    ],
    "ambience": [
        (
            "grand theft auto vi",
            "Grand Theft Auto VI — 4K 60FPS World Ambience & Soundscapes",
            "Long-form uninterrupted 4K 60FPS GTA VI ambient cityscapes, coastal sunsets, weather, and living world soundscapes for studying, sleeping, and focus.",
        ),
        (
            "default",
            "4K 60FPS Gaming World Ambience — Study, Sleep & Focus",
            "Immersive 1–5+ hour 4K 60FPS open-world gaming soundscapes built for studying, coding, reading, and sleep with zero commentary.",
        ),
    ],
}


def ensure_playlists_for_channel(channel_key: str, dry_run: bool = False) -> dict:
    if channel_key not in CHANNEL_PLAYLIST_TEMPLATES:
        return {"channel_key": channel_key, "status": "skipped_unsupported"}

    cfg = load_channels_config()
    ent = (cfg.get("channels") or {}).get(channel_key) or {}
    expected_cid = str(ent.get("channel_id") or "").strip()
    expected_name = str(ent.get("name") or channel_key)
    tokens = ent.get("tokens") or []
    if not expected_cid or not tokens:
        return {"channel_key": channel_key, "status": "error", "error": "channel_not_configured"}

    tok_path = tokens[0] if os.path.isabs(tokens[0]) else os.path.join(BASE_DIR, tokens[0])
    if dry_run:
        return {
            "channel_key": channel_key,
            "channel_id": expected_cid,
            "name": expected_name,
            "status": "dry_run",
            "planned": [t[0] for t in CHANNEL_PLAYLIST_TEMPLATES[channel_key]],
        }

    svc = get_authenticated_service(token_path=tok_path)
    if not svc:
        return {"channel_key": channel_key, "status": "error", "error": f"auth_failed: {tok_path}"}
    verify_target_channel(svc, expected_channel_id=expected_cid, expected_label=expected_name)

    existing_by_title = {}
    page_token = None
    while True:
        resp = svc.playlists().list(
            mine=True,
            part="id,snippet",
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for item in resp.get("items") or []:
            t_norm = str((item.get("snippet") or {}).get("title") or "").strip().lower()
            if t_norm:
                existing_by_title[t_norm] = item["id"]
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    created = []
    reused = []
    for g_key, pl_title, pl_desc in CHANNEL_PLAYLIST_TEMPLATES[channel_key]:
        ex_id = existing_by_title.get(pl_title.strip().lower())
        if ex_id:
            save_channel_playlist_id(channel_key, g_key, ex_id)
            reused.append((g_key, ex_id))
            continue
        ins = svc.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {"title": pl_title[:140], "description": pl_desc[:4900]},
                "status": {"privacyStatus": "public"},
            },
        ).execute()
        new_id = ins.get("id")
        if new_id:
            save_channel_playlist_id(channel_key, g_key, new_id)
            created.append((g_key, new_id))

    return {
        "channel_key": channel_key,
        "channel_id": expected_cid,
        "name": expected_name,
        "status": "ok",
        "created": created,
        "reused": reused,
        "playlists": (load_channel_playlists().get(channel_key) or {}),
    }


def main():
    parser = argparse.ArgumentParser(description="Create/sync dedicated playlists on Mobile & Ambience channels")
    parser.add_argument("--channel", default="all", choices=["mobile", "ambience", "all"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    targets = ["mobile", "ambience"] if args.channel == "all" else [args.channel]
    for tgt in targets:
        print(ensure_playlists_for_channel(tgt, dry_run=args.dry_run), flush=True)


if __name__ == "__main__":
    main()
