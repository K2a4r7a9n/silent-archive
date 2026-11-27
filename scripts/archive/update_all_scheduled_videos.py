#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from googleapiclient.http import MediaFileUpload
from video_analyzer import generate_granular_chapters_and_narrative

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def find_user_thumbnail(game, part):
    artifact_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
    if "crimson" in game.lower() and part == 28:
        master = os.path.join(artifact_dir, "cd28_photoshop_grade.jpg")
        if os.path.exists(master):
            return master
    if "two-point" in game.lower() or "two point" in game.lower():
        master = os.path.join(artifact_dir, "two_point_museum_part_1.jpg")
        if os.path.exists(master):
            return master

    search_dirs = [
        "/Users/karan/Downloads/Silent Archive/Thumbnails",
        "/Users/karan/Downloads",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnails"),
        os.path.dirname(os.path.abspath(__file__))
    ]
    game_clean = game.lower()
    patterns = [
        f"{game_clean} part {part}.png",
        f"{game_clean} part {part}.jpg",
        f"{game_clean} part {part}.jpeg",
        f"{game_clean} part{part}.png",
        f"{game_clean} part{part}.jpg",
        f"{game_clean}_part_{part}.jpg",
        f"thumb_{game_clean}_part_{part}.jpg"
    ]
    if "afk" in game_clean:
        patterns.extend([f"afk part {part}.png", f"afk part {part}.jpg", f"afk part {part}.jpeg"])

    found_path = None
    for sdir in search_dirs:
        if os.path.exists(sdir):
            for fname in os.listdir(sdir):
                fl = fname.lower()
                for pat in patterns:
                    if fl == pat or fl == pat.replace(" ", "_"):
                        found_path = os.path.join(sdir, fname)
                        break
                if found_path:
                    break
        if found_path:
            break

    if found_path and os.path.getsize(found_path) > 2000000:
        from PIL import Image
        jpg_out = os.path.join("/tmp", f"compressed_thumb_{game_clean}_{part}.jpg")
        with Image.open(found_path) as img:
            img.convert("RGB").save(jpg_out, "JPEG", quality=95)
        return jpg_out

    return found_path

def main():
    service = get_service()

    # Verified seamless schedule (09:00 AM EST = 13:00 UTC)
    video_configs = [
        {
            "video_id": "nbQ4dAIVOsg",
            "game_title": "AFK Journey",
            "part_num": 1,
            "duration": 3120,
            "subtitle": "Esperia World & Stage Pushing",
            "publish_iso": "2026-09-08T13:00:00Z", # Tue Sept 8
            "is_mobile": True
        },
        {
            "video_id": "rWNcd8toOvk",
            "game_title": "Crimson Desert",
            "part_num": 25,
            "duration": 2880,
            "subtitle": "The Crow's Warning & Toward the Nest",
            "publish_iso": "2026-09-09T13:00:00Z", # Wed Sept 9
            "is_mobile": False
        },
        {
            "video_id": "ns0dIgzTGuk",
            "game_title": "AFK Journey",
            "part_num": 2,
            "duration": 3100,
            "subtitle": "Esperia World & Stage Pushing",
            "publish_iso": "2026-09-10T13:00:00Z", # Thu Sept 10
            "is_mobile": True
        },
        {
            "video_id": "-BFFrHE4qLs",
            "game_title": "Crimson Desert",
            "part_num": 26,
            "duration": 2950,
            "subtitle": "The Broken Trail & A Rumor at Hills",
            "publish_iso": "2026-09-11T13:00:00Z", # Fri Sept 11
            "is_mobile": False
        },
        {
            "video_id": "rRXnzP5x5kA",
            "game_title": "Click The Button",
            "part_num": 1,
            "duration": 2400,
            "subtitle": "Click the Giant Red Button",
            "publish_iso": "2026-09-12T13:00:00Z", # Sat Sept 12
            "is_mobile": False
        },
        {
            "video_id": "wLtENBNJexU",
            "game_title": "Click The Button",
            "part_num": 2,
            "duration": 2600,
            "subtitle": "Rare Chest Farming",
            "publish_iso": "2026-09-13T13:00:00Z", # Sun Sept 13
            "is_mobile": False
        },
        {
            "video_id": "vWb_QXnOY2k",
            "game_title": "Two-Point Museum",
            "part_num": 1,
            "duration": 3600,
            "subtitle": "Grand Opening & Artifact Curation",
            "publish_iso": "2026-09-14T13:00:00Z", # Mon Sept 14
            "is_mobile": False
        },
        {
            "video_id": "umkWIIJLYnA",
            "game_title": "Click The Button",
            "part_num": 3,
            "duration": 2800,
            "subtitle": "Final Stage & Complete Ending",
            "publish_iso": "2026-09-15T13:00:00Z", # Tue Sept 15
            "is_mobile": False
        },
        {
            "video_id": "__Kb99URftM",
            "game_title": "Crimson Desert",
            "part_num": 27,
            "duration": 3100,
            "subtitle": "The Witch of Wisdom & House Celeste",
            "publish_iso": "2026-09-16T13:00:00Z", # Wed Sept 16
            "is_mobile": False
        },
        {
            "video_id": "dvypImB8cAk",
            "game_title": "Crimson Desert",
            "part_num": 28,
            "duration": 3400,
            "subtitle": "High Pass Fortification & Outlaw Bounty",
            "publish_iso": "2026-09-18T13:00:00Z", # Fri Sept 18
            "is_mobile": False
        }
    ]

    for cfg in video_configs:
        vid = cfg["video_id"]
        game = cfg["game_title"]
        part = cfg["part_num"]
        dur = cfg["duration"]
        sub = cfg["subtitle"]
        pub_iso = cfg["publish_iso"]
        is_mob = cfg["is_mobile"]

        quality_tag = "Native Mobile 120FPS No Commentary" if is_mob else "4K 60FPS No Commentary"
        title = f"{game} - Walkthrough Part {part}: {sub} | {quality_tag}"
        if len(title) > 100:
            title = f"{game} - Walkthrough Part {part} | {quality_tag}"

        desc, narrative, quest_tags = generate_granular_chapters_and_narrative(game, part, dur, [])

        tags = [
            game,
            f"{game} walkthrough",
            f"{game} gameplay",
            f"{game} part {part}"
        ] + quest_tags + [
            "the silent game archive",
            "no commentary walkthrough",
            "full playthrough"
        ]

        print(f"\n[UPDATING] {game} Part {part} ({vid}) -> Schedule: {pub_iso}")
        print(f"Title: {title}")
        print(f"Tags count: {len(tags)}")

        body = {
            "id": vid,
            "snippet": {
                "title": title,
                "description": desc,
                "tags": tags,
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": pub_iso,
                "selfDeclaredMadeForKids": False
            }
        }

        service.videos().update(part="snippet,status", body=body).execute()
        print("Video snippet, description, chapters, tags, and publish date updated successfully.")

        thumb_path = find_user_thumbnail(game, part)
        if thumb_path and os.path.exists(thumb_path):
            print(f"Updating thumbnail: {thumb_path}")
            service.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb_path)).execute()
            print("Thumbnail updated successfully!")

    print("\n[GOOGLE SHEET SYNC] Triggering automatic Google Sheet tracker update...")
    from sync_google_sheet import sync_sheet
    sync_sheet()

if __name__ == "__main__":
    main()
