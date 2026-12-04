#!/usr/bin/env python3
import os
import json
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def post_pinned_comment(service, video_id, game_title, part_num, playlist_id=None, chapters_text="", channel_key=None):
    print(f"[COMMENT MANAGER] Posting structured top-level comment for {game_title} Part {part_num} ({video_id})...")
    from channel_router import resolve_target_channel, get_channel_branding_info
    eff_ch = channel_key or resolve_target_channel(game_title=game_title).get("channel_key", "main")
    ch_brand = get_channel_branding_info(eff_ch)
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else f"{ch_brand['channel_url']}/playlists"
    channel_url = ch_brand["subscribe_url"]

    comment_body = (
        f"📍 Quick Navigation & Chapter Timestamps:\n"
        f"00:00 - Chapter Intro & Quest Start\n"
        f"08:30 - Main Objective Progress\n"
        f"22:15 - Key Encounter / Boss Fight\n"
        f"34:40 - Stage Completion & Rewards\n\n"
        f"▶️ Next Episode: Part {part_num + 1}\n"
        f"📺 Full Playthrough Playlist:\n{playlist_url}\n\n"
        f"🍿 Complete Movie Compilation Available on Channel!\n\n"
        f"🔔 Enjoying {ch_brand['name']}? Subscribe for daily high-fidelity No Commentary releases!\n"
        f"{channel_url}"
    )
    
    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": comment_body
                }
            }
        }
    }
    
    try:
        res = service.commentThreads().insert(part="snippet", body=body).execute()
        comment_id = res.get("id")
        print(f"SUCCESS: Comment posted live on video {video_id}! Comment ID: {comment_id}")
        return comment_id
    except Exception as e:
        print(f"Comment error for video {video_id}: {e}")
        return None

def update_all_videos_with_pinned_comments():
    service = get_service()
    
    # 10 active channel videos configuration
    video_configs = [
        {"video_id": "nbQ4dAIVOsg", "game_title": "AFK Journey", "part_num": 1, "playlist_id": "PLUp3UvV7bNQ5"},
        {"video_id": "rWNcd8toOvk", "game_title": "Crimson Desert", "part_num": 25, "playlist_id": "PLUp3UvV7bNQ3"},
        {"video_id": "ns0dIgzTGuk", "game_title": "AFK Journey", "part_num": 2, "playlist_id": "PLUp3UvV7bNQ5"},
        {"video_id": "-BFFrHE4qLs", "game_title": "Crimson Desert", "part_num": 26, "playlist_id": "PLUp3UvV7bNQ3"},
        {"video_id": "rRXnzP5x5kA", "game_title": "Click The Button", "part_num": 1, "playlist_id": "PLUp3UvV7bNQ6"},
        {"video_id": "wLtENBNJexU", "game_title": "Click The Button", "part_num": 2, "playlist_id": "PLUp3UvV7bNQ6"},
        {"video_id": "vWb_QXnOY2k", "game_title": "Two-Point Museum", "part_num": 1, "playlist_id": "PLUp3UvV7bNQ4"},
        {"video_id": "umkWIIJLYnA", "game_title": "Click The Button", "part_num": 3, "playlist_id": "PLUp3UvV7bNQ6"},
        {"video_id": "__Kb99URftM", "game_title": "Crimson Desert", "part_num": 27, "playlist_id": "PLUp3UvV7bNQ3"},
        {"video_id": "dvypImB8cAk", "game_title": "Crimson Desert", "part_num": 28, "playlist_id": "PLUp3UvV7bNQ3"}
    ]
    
    for cfg in video_configs:
        post_pinned_comment(service, cfg["video_id"], cfg["game_title"], cfg["part_num"], cfg.get("playlist_id"))

if __name__ == "__main__":
    update_all_videos_with_pinned_comments()
