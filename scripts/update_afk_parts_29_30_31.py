import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from youtube_uploader import get_authenticated_service
from googleapiclient.http import MediaFileUpload

def update_video_metadata_and_thumb(yt, video_id, title, description, tags, thumb_path, make_public=False):
    print(f"\n==================================================")
    print(f"Updating Video: {video_id}")
    print(f"Title: {title} ({len(title)} chars)")
    print(f"==================================================")

    # 1. Fetch current snippet and status
    resp = yt.videos().list(part="snippet,status", id=video_id).execute()
    if not resp.get("items"):
        print(f"Error: Video {video_id} not found!")
        return False
    
    current_item = resp["items"][0]
    snippet = current_item["snippet"]
    status = current_item["status"]

    snippet["title"] = title
    snippet["description"] = description
    snippet["tags"] = tags
    snippet["categoryId"] = "20"  # Gaming

    body = {
        "id": video_id,
        "snippet": snippet
    }

    if make_public and status.get("privacyStatus") != "public":
        # When changing from scheduled to public, we clear publishAt and set privacyStatus = public
        body["status"] = {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
        print("-> Setting privacyStatus to PUBLIC")

    update_resp = yt.videos().update(
        part="snippet" + (",status" if "status" in body else ""),
        body=body
    ).execute()
    print("✅ Metadata updated successfully!")

    # 2. Upload thumbnail
    if thumb_path and os.path.exists(thumb_path):
        print(f"-> Uploading thumbnail: {thumb_path} ({os.path.getsize(thumb_path):,} bytes)")
        media = MediaFileUpload(thumb_path, mimetype="image/jpeg", resumable=True)
        yt.thumbnails().set(videoId=video_id, media_body=media).execute()
        print("✅ Thumbnail uploaded successfully!")

    # 3. Add to playlist PLfbXkLd7HSzY
    playlist_id = "PLfbXkLd7HSzY"
    try:
        # Check if already in playlist
        pl_items = yt.playlistItems().list(playlistId=playlist_id, part="contentDetails", maxResults=50).execute()
        existing_ids = [it["contentDetails"]["videoId"] for it in pl_items.get("items", [])]
        if video_id not in existing_ids:
            print(f"-> Adding to playlist: {playlist_id}")
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id
                        }
                    }
                }
            ).execute()
            print("✅ Added to playlist!")
        else:
            print("ℹ️ Already in AFK Journey playlist.")
    except Exception as e:
        print(f"⚠️ Playlist check/insert note: {e}")

    return True

def main():
    yt = get_authenticated_service()

    # Part 29: gndUBx4Vcvw
    desc_29 = """Experience smooth native mobile 120FPS gameplay in AFK Journey with zero commentary.
Episode 29: Mysterious Descent & Supreme Arena (Recorded September 25, 2026).

CHAPTERS:
00:00 - Introduction & Mysterious Descent
02:38 - Story Event: Mysterious Descent
05:17 - UI / Menu Navigation & Social Features
07:56 - Hero Build: Starshard Spell Details
10:35 - PvP Combat: Arena II
13:14 - High-Tier PvP: Supreme Arena
15:53 - Guild Hall & Management
18:32 - Tower Challenge: Season Tower of Will Floor 9
21:11 - Auto Battle Victory & Rewards
23:50 - Season Milestones & Objective Progression
26:29 - Campaign Combat: AFK Stage 83

▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:
https://www.youtube.com/playlist?list=PLfbXkLd7HSzY

Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives:
https://www.youtube.com/@thesilentgamearchive

#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS #Playthrough #SupremeArena"""

    tags_afk = [
        "AFK Journey",
        "AFK Journey Gameplay",
        "Native Mobile 120FPS",
        "No Commentary Playthrough",
        "Mysterious Descent",
        "Supreme Arena",
        "Esperia",
        "Tactical RPG",
        "F2P Strategy",
        "Silent Archive"
    ]

    update_video_metadata_and_thumb(
        yt=yt,
        video_id="gndUBx4Vcvw",
        title="AFK Journey - Part 29: Mysterious Descent & Arena (SEP 25) | Native Mobile 120FPS No Commentary",
        description=desc_29,
        tags=tags_afk,
        thumb_path="thumbnails/thumb_AFK_Journey_Part_29.jpg",
        make_public=True
    )

    # Part 30: l8IF91gGRbg
    desc_30 = """Experience smooth native mobile 120FPS gameplay in AFK Journey with zero commentary.
Episode 30: Veil of Memories & Contorted Dream Realm (Recorded September 26, 2026).

CHAPTERS:
00:00:00 - Introduction & Esperia World Entrance
00:07:55 - Guild Progression: Nameless Shade Upgrade
00:15:51 - Tactical Combat & Formation Synergy
00:23:47 - Season Tower of Eternity - Floor 21 Battle
00:31:43 - Alchemy Workshop Resource Management
00:39:39 - Main Story: Upgrade Radiant Spire to Level 11
00:47:35 - Veil of Memories: Lost Voice (Melusina) - Ossuary Square
00:55:30 - Senea Dialogue: Lost Voice Investigation
01:03:26 - Veil of Memories: Audition Script Discovery
01:11:22 - Script Details & Clue Examination
01:19:18 - Senea Revelation & Dramatic Climax
01:27:14 - Behind the Curtain: Talk to Vivi
01:35:10 - Season Phantimal Stage - Stage 143 Battle
01:43:05 - Season Phantimal Stage - Stage 165 Battle
01:51:01 - Ancient Jar Relic Inspection
01:58:57 - Side Activity: Gravebloom Fields Fishing
02:06:53 - Boss Battle: Contorted Season Dream Realm
02:14:49 - Veil of Memories: Full Bloom - Candle Blossoms
02:22:45 - Story Scene: Rainfall Dialogue & Reflection

▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:
https://www.youtube.com/playlist?list=PLfbXkLd7HSzY

Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives:
https://www.youtube.com/@thesilentgamearchive

#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS #Playthrough #BossBattle"""

    update_video_metadata_and_thumb(
        yt=yt,
        video_id="l8IF91gGRbg",
        title="AFK Journey - Part 30: Veil of Memories & Dream Realm (9/26/26) | Native Mobile 120FPS No Commentary",
        description=desc_30,
        tags=tags_afk,
        thumb_path="thumbnails/thumb_AFK_Journey_Part_30.jpg",
        make_public=False
    )

    # Part 31: SfFSWA0f5VU
    desc_31 = """Experience smooth Native Mobile 120FPS gameplay in AFK Journey with zero commentary.
Episode 31: Veil of Memories: Buried Deep (Recorded September 28, 2026).

CHAPTERS:
00:00 - Veil of Memories: Buried Deep - To the Repair House
02:14 - Story Dialogue: Rain - Dialogue Event
04:29 - Story Dialogue: Rain - Dialogue Event
06:44 - Veil of Memories: Buried Deep - Baba Muriel Dialogue
08:59 - Veil of Memories: Secret Dealings - Check Surgical Tools
11:14 - Story Narration: Guard Event - Narrative Event
13:29 - Veil of Memories: Secret Dealings - Repair House Discussion
15:43 - Story Narration: Player Thoughts - Narrative Event
17:58 - Story Dialogue: Baba Muriel - Dialogue Event
20:13 - Story Dialogue: Guard Graven - Dialogue Event
22:28 - Story Dialogue: Baba Muriel - Dialogue Event

▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:
https://www.youtube.com/playlist?list=PLfbXkLd7HSzY

Subscribe to The Silent Game Archive for daily peaceful, ultra-high-fidelity game archives:
https://www.youtube.com/@thesilentgamearchive

#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS #Playthrough"""

    update_video_metadata_and_thumb(
        yt=yt,
        video_id="SfFSWA0f5VU",
        title="AFK Journey - Part 31: Veil of Memories: Buried Deep (SEP 28) | Native Mobile 120FPS No Commentary",
        description=desc_31,
        tags=tags_afk,
        thumb_path="thumbnails/thumb_AFK_Journey_Part_31.jpg",
        make_public=False
    )

if __name__ == "__main__":
    main()
