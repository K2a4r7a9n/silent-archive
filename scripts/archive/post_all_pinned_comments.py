#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    with open(TOKEN_FILE) as f:
        creds_data = json.load(f)
    creds = Credentials.from_authorized_user_info(creds_data)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def post_comment(yt, video_id, comment_text, title):
    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": comment_text
                }
            }
        }
    }
    try:
        res = yt.commentThreads().insert(part="snippet", body=body).execute()
        cid = res.get("id")
        print(f"✅ Posted navigation comment on {title} ({video_id}) -> Comment ID: {cid}")
        return cid
    except Exception as e:
        print(f"⚠️ Could not post comment on {title} ({video_id}): {e}")
        return None

def main():
    yt = get_service()
    
    videos = [
        {
            "video_id": "pgSrc_w_CBw",
            "title": "Little Nightmares 2 - The Complete Movie",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - The Wilderness & Hunter's Cabin\n"
                "45:12 - The School & The Teacher\n"
                "01:38:20 - The Hospital & The Patients\n"
                "02:26:45 - The Pale City & The Thin Man\n"
                "03:10:00 - The Signal Tower & The Grand Finale\n\n"
                "📺 The Silent Game Archive: Complete Movie Experience (4K 60FPS • No Commentary)\n"
                "🔔 Subscribe for daily uninterrupted cinematic game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "oYAOg2pmDCE",
            "title": "Watch Dogs Legion - The Complete Movie",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Operation Carcani & DedSec Fall\n"
                "35:40 - Rebuilding the Resistance\n"
                "01:42:15 - Clan Kelley Syndicate Infiltration\n"
                "02:55:30 - Albion Military Police Lockdown\n"
                "04:10:00 - Zero-Day Revelation & Final Resolution\n\n"
                "📺 The Silent Game Archive: Complete Story Archive (4K 60FPS • No Commentary)\n"
                "🔔 Subscribe for daily uninterrupted cinematic game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "DfUxKth8K70",
            "title": "Hell Is Us - Part 1: Monolith Valley",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Arrival in the Strife-Torn Region\n"
                "08:45 - Encountering the Mysterious Monoliths\n"
                "18:30 - First Chimera Combat & Blade Mechanics\n"
                "32:15 - Ancient Ruins Exploration & Drone Recon\n\n"
                "▶️ Next Episode: Part 2 (Calamity Combat)\n"
                "https://www.youtube.com/watch?v=gReqpQob_tc\n\n"
                "📺 Hell Is Us Full Series Playlist:\n"
                "https://www.youtube.com/@thesilentgamearchive/playlists\n\n"
                "🔔 Subscribe for daily uninterrupted 4K 60FPS game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "gReqpQob_tc",
            "title": "Hell Is Us - Part 2: Calamity Combat",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Deep Valley Expedition\n"
                "12:20 - Calamity Anomaly Investigation\n"
                "24:50 - Elite Chimera Skirmish\n"
                "38:10 - Monolith Sanctuary Decryption\n\n"
                "📺 Hell Is Us Full Series Playlist:\n"
                "https://www.youtube.com/@thesilentgamearchive/playlists\n\n"
                "🔔 Subscribe for daily uninterrupted 4K 60FPS game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "sESGc5AFHkE",
            "title": "Two-Point Hospital - Part 1: Hospital Management",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Foundation of Lower Cricklewood Hospital\n"
                "09:15 - GP Office & Pharmacy Construction\n"
                "21:40 - Light-Headedness Diagnostic & De-Lux Clinic\n"
                "35:50 - Achieving 1-Star Hospital Rating\n\n"
                "▶️ Next Episode: Part 2 (Clown Clinic & Specialized Treatment)\n"
                "https://www.youtube.com/watch?v=AKzd6Y7aJz8\n\n"
                "📺 Two-Point Hospital Full Series Playlist:\n"
                "https://www.youtube.com/@thesilentgamearchive/playlists\n\n"
                "🔔 Subscribe for daily uninterrupted 4K 60FPS game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "AKzd6Y7aJz8",
            "title": "Two-Point Hospital - Part 2: Clown Clinic",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Clown Clinic Construction & Jester Staffing\n"
                "11:30 - Managing Patient Outbreaks & Treatment Queues\n"
                "25:10 - Hospital Staff Training & Efficiency Optimization\n"
                "39:40 - Achieving 2-Star Hospital Expansion\n\n"
                "📺 Two-Point Hospital Full Series Playlist:\n"
                "https://www.youtube.com/@thesilentgamearchive/playlists\n\n"
                "🔔 Subscribe for daily uninterrupted 4K 60FPS game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "video_id": "R43xxInOVho",
            "title": "AFK Journey - Part 3: Celestial Realm",
            "text": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Journey into the Wilders Domain\n"
                "08:15 - Florabelle & Nature Spirits Progression\n"
                "17:40 - Stage Pushing & Tactical Formation Setup\n"
                "26:10 - Boss Skirmish & Realm Milestone Rewards\n\n"
                "▶️ Next Episode: Part 4 (Ashen Crater)\n"
                "https://www.youtube.com/watch?v=wGLvkeTp7ws\n\n"
                "📺 AFK Journey Full Series Playlist:\n"
                "https://www.youtube.com/@thesilentgamearchive/playlists\n\n"
                "🔔 Subscribe for daily uninterrupted native 120FPS game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        }
    ]
    
    print("🚀 Posting navigation comments across channel releases...")
    for v in videos:
        post_comment(yt, v["video_id"], v["text"], v["title"])
    print("✨ Finished posting comments!")

if __name__ == "__main__":
    main()
