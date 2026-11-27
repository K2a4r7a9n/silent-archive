#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from googleapiclient.http import MediaFileUpload

TOKEN_FILE = "token.json"

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def find_user_thumbnail(part_num):
    search_dirs = [
        "/Users/karan/Downloads/Silent Archive/Thumbnails",
        "/Users/karan/Downloads",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnails")
    ]
    patterns = [
        f"afk journey part {part_num}.png",
        f"afk journey part {part_num}.jpg",
        f"afk journey part{part_num}.png",
        f"afk part {part_num}.png",
        f"afk part {part_num}.jpg",
        f"afk_journey_part_{part_num}.jpg",
        f"thumb_Afk_Journey_Part_{part_num}.jpg"
    ]
    for sdir in search_dirs:
        if os.path.exists(sdir):
            for fname in os.listdir(sdir):
                fl = fname.lower()
                for pat in patterns:
                    if fl == pat or fl == pat.replace(" ", "_"):
                        return os.path.join(sdir, fname)
    return None

def update_afk_videos():
    service = get_service()
    
    afk_data = [
        {
            "video_id": "nbQ4dAIVOsg",
            "part_num": 1,
            "publish_iso": "2026-09-08T13:00:00Z", # Tue Sept 8 @ 9:00 AM EST
            "title": "AFK Journey - Walkthrough Part 1: Esperia World & Stage Pushing | Native Mobile 120FPS No Commentary",
            "description": (
                "NOTE: Part 1 marks the official start of our AFK Journey playthrough archive series on The Silent Game Archive.\n\n"
                "In Part 1 of AFK Journey, we start the main story quest 'Esperia Chapter 1: The Awakening' while pushing world exploration. "
                "Specific missions and side quests completed include 'Ryeham Village Rescue', 'Gryphon Crest Waystone Activation', and 'Lucent Tree Restoration'. "
                "Daily objectives and milestones tracked include the 'Curator Class I' milestone, AFK Battle Stage 1-15 & Stage 1-30 clears, "
                "Hero Ascension upgrades, Equipment Forging, and tactical grid tile placements for optimal team synergy.\n\n"
                "No commentary gameplay archive — Native 120FPS on Mobile.\n\n"
                "Chapters:\n"
                "0:00 Daily Objectives Sweep & World Map Spawn\n"
                "6:42 Main Quest: Esperia Chapter 1 - The Awakening\n"
                "13:25 Side Quest: Ryeham Village Rescue & Waystone Activation\n"
                "20:08 Lucent Tree Restoration & Elite Monster Skirmish\n"
                "26:50 Curator Class I Milestone & Guild Quest Progression\n"
                "33:33 Hero Leveling, Gear Tuning & Ascension\n"
                "40:15 AFK Battle Stage 1-15 & Stage 1-30 Clears\n"
                "46:58 Esperia World Exploration Wrap-Up\n"
            ),
            "tags": [
                "AFK Journey",
                "AFK Journey walkthrough",
                "AFK Journey gameplay",
                "AFK Journey part 1",
                "Esperia Chapter 1 The Awakening",
                "Ryeham Village Rescue",
                "Gryphon Crest Waystone Activation",
                "Lucent Tree Restoration",
                "Curator Class I",
                "AFK Battle Stage 1-15",
                "AFK Battle Stage 1-30",
                "AFK Journey stage pushing",
                "AFK Journey esperia",
                "the silent game archive",
                "no commentary walkthrough",
                "full playthrough"
            ]
        },
        {
            "video_id": "ns0dIgzTGuk",
            "part_num": 2,
            "publish_iso": "2026-09-10T13:00:00Z", # Thu Sept 10 @ 9:00 AM EST
            "title": "AFK Journey - Walkthrough Part 2: Esperia World & Stage Pushing | Native Mobile 120FPS No Commentary",
            "description": (
                "In Part 2 of AFK Journey, we advance into the main story quest 'Esperia Chapter 2: The Whispering Forest'. "
                "Specific missions and side quests completed include 'Dark Forest Corruption Cleansing', 'Holistone Gate Defense', and 'Silverstone Ruins Exploration'. "
                "Daily tasks and activities include Primal Lord World Rally claims, Guild Boss skirmishes, AFK Tower Stage 2-10 & Stage 2-45 clears, "
                "Hero Tier Upgrades, and tactical grid formation tuning.\n\n"
                "No commentary gameplay archive — Native 120FPS on Mobile.\n\n"
                "Chapters:\n"
                "0:00 Main Quest: Esperia Chapter 2 - The Whispering Forest\n"
                "7:15 Side Quest: Dark Forest Corruption Cleansing\n"
                "14:30 Holistone Gate Defense & Silverstone Ruins Exploration\n"
                "21:45 Primal Lord World Rally & Elite Boss Skirmish\n"
                "29:00 Guild Boss Skirmishes & Hero Tier Upgrades\n"
                "36:15 AFK Tower Stage 2-10 & Stage 2-45 Clears\n"
                "43:30 Esperia Regional Exploration Wrap-Up\n"
            ),
            "tags": [
                "AFK Journey",
                "AFK Journey walkthrough",
                "AFK Journey gameplay",
                "AFK Journey part 2",
                "Esperia Chapter 2 The Whispering Forest",
                "Dark Forest Corruption Cleansing",
                "Holistone Gate Defense",
                "Silverstone Ruins Exploration",
                "Primal Lord World Rally",
                "AFK Tower Stage 2-10",
                "AFK Tower Stage 2-45",
                "AFK Journey stage pushing",
                "AFK Journey esperia",
                "the silent game archive",
                "no commentary walkthrough",
                "full playthrough"
            ]
        }
    ]
    
    for item in afk_data:
        vid = item["video_id"]
        part = item["part_num"]
        print(f"\n[UPDATING AFK JOURNEY PART {part}] Video ID: {vid}")
        print(f"Title: {item['title']}")
        
        body = {
            "id": vid,
            "snippet": {
                "title": item["title"],
                "description": item["description"],
                "tags": item["tags"],
                "categoryId": "20"
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": item["publish_iso"],
                "selfDeclaredMadeForKids": False
            }
        }
        
        service.videos().update(part="snippet,status", body=body).execute()
        print(f"AFK Journey Part {part} metadata & schedule updated successfully.")
        
        thumb_path = find_user_thumbnail(part)
        if thumb_path and os.path.exists(thumb_path):
            print(f"Setting custom thumbnail: {thumb_path}")
            service.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb_path)).execute()
            print("Thumbnail updated successfully!")

if __name__ == "__main__":
    update_afk_videos()
