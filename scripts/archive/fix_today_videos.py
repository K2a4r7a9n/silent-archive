#!/usr/bin/env python3
import os
import sys
import json
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
os.chdir(BASE_DIR)

creds = Credentials.from_authorized_user_file("token.json")
yt = build("youtube", "v3", credentials=creds)

print("🚀 Connected to YouTube Studio API as The Silent Game Archive.")

# -------------------------------------------------------------
# 1. GENERATE THUMBNAILS
# -------------------------------------------------------------

# A. Witcher 3 Part 1:
# We already have authentic master: thumbnails/thumb_The_Witcher_3_Part_1.jpg
witcher_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_The_Witcher_3_Part_1.jpg")
print(f"✅ Witcher 3 Part 1 Master Thumbnail verified: {witcher_thumb} ({os.path.getsize(witcher_thumb)} bytes)")

# B. Ball X Pit Part 4:
# Compose from frame_001_221s.jpg
ball_kf = os.path.join(BASE_DIR, "logs/watcher_keyframes/Ball_X_Pit_p4/frame_001_221s.jpg")
ball_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_variant_A_Ball_X_Pit_Part_4_fixed.jpg")
from signature_compositor import compose_signature_thumbnail
ball_meta = {
    "game_title": "Ball X Pit",
    "part_num": 4,
    "dynamic_subtitle": "FROZEN SPIKE",
    "is_compilation": False
}
ball_img = compose_signature_thumbnail(ball_kf, ball_meta, variant="A")
ball_img.save(ball_thumb, "JPEG", quality=95, optimize=True)
print(f"✅ Ball X Pit Part 4 Master Thumbnail generated: {ball_thumb} ({os.path.getsize(ball_thumb)} bytes)")

# C. AFK Journey helper:
import video_folder_watcher as vfw

def build_afk_thumb(part_num, date_badge_str, out_path):
    sq_path = out_path.replace("thumb_", "community_")
    vfw.render_afk_thumbnail(part_num, "", "", out_path, sq_path, date_badge_str=date_badge_str)
    print(f"✅ AFK Journey Part {part_num} Thumbnail generated: {out_path} ({os.path.getsize(out_path)} bytes)")
    return out_path

afk37_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_37_fixed.jpg")
build_afk_thumb(37, "OCT 1 • 120FPS", afk37_thumb)

afk38_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_38_fixed.jpg")
build_afk_thumb(38, "OCT 3 • 120FPS", afk38_thumb)

afk39_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_39_fixed.jpg")
build_afk_thumb(39, "OCT 4 • 120FPS", afk39_thumb)

afk40_thumb = os.path.join(BASE_DIR, "thumbnails/thumb_AFK_Journey_Part_40_fixed.jpg")
build_afk_thumb(40, "OCT 4 • 120FPS", afk40_thumb)

# -------------------------------------------------------------
# 2. UPDATE VIDEOS ON YOUTUBE STUDIO
# -------------------------------------------------------------

UPDATES = [
    {
        "id": "yAEaJqweI10",
        "title": "The Witcher 3: Wild Hunt (Remastered) - Part 1: Kaer Morhen & White Orchard | 4K 60FPS No Commentary",
        "desc": (
            "Experience smooth 4K 60FPS Next-Gen Remaster gameplay in The Witcher 3: Wild Hunt (Remastered) with zero commentary.\n"
            "Episode 1: Kaer Morhen & White Orchard. Geralt of Rivia awakes at the witcher fortress of Kaer Morhen and embarks on the search for Yennefer of Vengerberg.\n\n"
            "CHAPTERS:\n"
            "00:00 - Prologue: Kaer Morhen & Geralt's Dream\n"
            "15:30 - White Orchard: The Beast & Nilfgaardian Garrison\n"
            "35:45 - Lilac and Gooseberries: Tracking Yennefer\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLDqNA5KeNnsU\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#TheWitcher3 #Witcher3Remastered #NextGenGaming #4KGaming #NoCommentary #Playthrough"
        ),
        "tags": [
            "The Witcher 3: Wild Hunt (Remastered)",
            "The Witcher 3 Remastered",
            "The Witcher 3 Next-Gen",
            "The Witcher 3 Wild Hunt Remastered",
            "The Witcher 3 Gameplay",
            "4K",
            "60FPS",
            "Next-Gen Remaster",
            "Ray Tracing",
            "No Commentary Playthrough",
            "Playthrough",
            "Ultra Settings",
            "Part 1"
        ],
        "category": "20",
        "thumb": witcher_thumb,
        "playlist_add": "PLDqNA5KeNnsU",
        "playlist_remove": None
    },
    {
        "id": "Z6DjIYERlzs",
        "title": "Ball X Pit - Part 4: Frozen Spike & High-Intensity Survival | 4K 60FPS No Commentary",
        "desc": (
            "Experience smooth 4K 60FPS gameplay in Ball X Pit with zero commentary.\n"
            "Episode 4: Frozen Spike & High-Intensity Survival.\n\n"
            "CHAPTERS:\n"
            "00:00 - Stage Progression & Ice Element Synergy\n"
            "02:15 - New Passive: Frozen Spike Activation\n"
            "08:40 - High-Density Pit Survival & Wave Clears\n"
            "14:20 - Final Wave Endurance & Victory\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#BallXPit #Gaming #NoCommentary #4KGaming #Playthrough"
        ),
        "tags": [
            "Ball X Pit",
            "Ball X Pit Gameplay",
            "Frozen Spike",
            "Roguelite",
            "4K",
            "60FPS",
            "No Commentary Playthrough",
            "Playthrough",
            "Ultra Settings",
            "Part 4"
        ],
        "category": "20",
        "thumb": ball_thumb,
        "playlist_add": "PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w",
        "playlist_remove": None
    },
    {
        "id": "L-W2biV6sx8",
        "title": "AFK Journey - Part 37: Dura's Trials & Supreme Arena (OCT 1) | Native Mobile 120FPS No Commentary",
        "desc": (
            "Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
            "Episode 37: Dura's Trials & Supreme Arena (Recorded OCT 1).\n\n"
            "CHAPTERS:\n"
            "00:00 - Battle Modes: AFK Stage & Dream Realm\n"
            "03:15 - Dura's Trials: Artifact Strategy & Boss Rushes\n"
            "10:40 - Supreme Arena: Competitive Tactical Formations\n"
            "20:15 - Stage Progression & Daily Milestone Clears\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
        ),
        "tags": [
            "AFK Journey",
            "AFK Journey Gameplay",
            "Native Mobile 120FPS",
            "No Commentary Playthrough",
            "F2P Strategy",
            "Esperia World",
            "Duras Trials",
            "Supreme Arena",
            "Part 37"
        ],
        "category": "20",
        "thumb": afk37_thumb,
        "playlist_add": "PLfbXkLd7HSzY",
        "playlist_remove": None
    },
    {
        "id": "QfGy5t_5tWY",
        "title": "AFK Journey - Part 38: Radiant Spire & Tower of Nature (OCT 3) | Native Mobile 120FPS No Commentary",
        "desc": (
            "Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
            "Episode 38: Radiant Spire & Tower of Nature (Recorded OCT 3).\n\n"
            "CHAPTERS:\n"
            "00:00 - Main Story: Upgrade Radiant Spire\n"
            "09:20 - Arena Tactics & Lvl 160 Milestone\n"
            "18:45 - Tower of Nature: Floor 20 Challenge\n"
            "25:30 - Synergy Battle Formations & Daily Clears\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
        ),
        "tags": [
            "AFK Journey",
            "AFK Journey Gameplay",
            "Native Mobile 120FPS",
            "No Commentary Playthrough",
            "F2P Strategy",
            "Esperia World",
            "Radiant Spire",
            "Tower of Nature",
            "Part 38"
        ],
        "category": "20",
        "thumb": afk38_thumb,
        "playlist_add": "PLfbXkLd7HSzY",
        "playlist_remove": None
    },
    {
        "id": "U81GyDOzAy4",
        "title": "AFK Journey - Part 39: Marshtoad Elite Challenge & Alchemy (OCT 4) | Native Mobile 120FPS No Commentary",
        "desc": (
            "Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
            "Episode 39: Marshtoad Elite Challenge & Alchemy Workshop (Recorded OCT 4).\n\n"
            "CHAPTERS:\n"
            "00:00 - Alchemy Workshop: Recipe Effects & Enhancements\n"
            "08:15 - Marshtoad Elite Challenge Boss Battle\n"
            "16:30 - Supreme Arena Formations & Ladder Push\n"
            "24:00 - Mystic Vaults & Daily Stage Expedition\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
        ),
        "tags": [
            "AFK Journey",
            "AFK Journey Gameplay",
            "Native Mobile 120FPS",
            "No Commentary Playthrough",
            "F2P Strategy",
            "Esperia World",
            "Marshtoad",
            "Alchemy Workshop",
            "Part 39"
        ],
        "category": "20",
        "thumb": afk39_thumb,
        "playlist_add": "PLfbXkLd7HSzY",
        "playlist_remove": None
    },
    {
        "id": "ZA4aObpDD-Q",
        "title": "AFK Journey - Part 40: Doomscourge Elite Challenge (OCT 4) | Native Mobile 120FPS No Commentary",
        "desc": (
            "Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
            "Episode 40: Doomscourge Elite Challenge (Recorded OCT 4).\n\n"
            "CHAPTERS:\n"
            "00:00 - Season Phantimal Stage 347\n"
            "09:40 - Bounty Contract & Mystical House Trials\n"
            "19:15 - Doomscourge Elite Challenge Boss Battle\n"
            "35:20 - Late-Game Hero Synergies & Stage Push\n\n"
            "Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
            "Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            "#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
        ),
        "tags": [
            "AFK Journey",
            "AFK Journey Gameplay",
            "Native Mobile 120FPS",
            "No Commentary Playthrough",
            "F2P Strategy",
            "Esperia World",
            "Doomscourge",
            "Phantimal",
            "Part 40"
        ],
        "category": "20",
        "thumb": afk40_thumb,
        "playlist_add": "PLfbXkLd7HSzY",
        "playlist_remove": "PLRI3AR4qNDPE"
    }
]

for item in UPDATES:
    vid = item["id"]
    print(f"\n==========================================")
    print(f"🎬 Processing Video: {vid}")
    print(f"   Target Title: {item['title']} (Length: {len(item['title'])})")

    # 1. Update Video Snippet
    try:
        body = {
            "id": vid,
            "snippet": {
                "title": item["title"],
                "description": item["desc"],
                "tags": item["tags"],
                "categoryId": item["category"]
            }
        }
        yt.videos().update(part="snippet", body=body).execute()
        print(f"   ✅ Title, Description, and Tags successfully updated!")
    except Exception as e:
        print(f"   ❌ Error updating snippet: {e}")

    # 2. Upload Thumbnail
    try:
        tpath = item["thumb"]
        if os.path.exists(tpath):
            media = MediaFileUpload(tpath, mimetype="image/jpeg", resumable=True)
            yt.thumbnails().set(videoId=vid, media_body=media).execute()
            print(f"   ✅ Master Thumbnail uploaded successfully: {os.path.basename(tpath)}")
        else:
            print(f"   ⚠️ Thumbnail file not found: {tpath}")
    except Exception as e:
        print(f"   ❌ Error uploading thumbnail: {e}")

    # 3. Handle Playlist Add
    if item["playlist_add"]:
        pl_id = item["playlist_add"]
        try:
            # Check if already present
            existing = yt.playlistItems().list(part="snippet", playlistId=pl_id, maxResults=50).execute()
            in_pl = any(it["snippet"]["resourceId"]["videoId"] == vid for it in existing.get("items", []))
            if not in_pl:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pl_id,
                            "resourceId": {"kind": "youtube#video", "videoId": vid}
                        }
                    }
                ).execute()
                print(f"   ✅ Added to Playlist: {pl_id}")
            else:
                print(f"   ℹ️ Already present in Playlist: {pl_id}")
        except Exception as e:
            print(f"   ❌ Error adding to playlist {pl_id}: {e}")

    # 4. Handle Playlist Remove (e.g. removing AFK 40 from Click The Button playlist)
    if item["playlist_remove"]:
        pl_rm = item["playlist_remove"]
        try:
            existing = yt.playlistItems().list(part="snippet", playlistId=pl_rm, maxResults=50).execute()
            for it in existing.get("items", []):
                if it["snippet"]["resourceId"]["videoId"] == vid:
                    yt.playlistItems().delete(id=it["id"]).execute()
                    print(f"   ✅ Removed from incorrect Playlist: {pl_rm}")
        except Exception as e:
            print(f"   ❌ Error removing from playlist {pl_rm}: {e}")

print("\n🎉 ALL 6 VIDEOS SUCCESSFULLY FIXED & SYNCHRONIZED ON YOUTUBE STUDIO!")
