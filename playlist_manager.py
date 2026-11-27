#!/usr/bin/env python3
import os
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def get_or_create_playlist(service, game_title):
    print(f"[PLAYLIST MANAGER] Checking playlist for: '{game_title}'...")
    
    # 1. Fetch channel playlists
    playlists_resp = service.playlists().list(mine=True, maxResults=50, part="snippet").execute()
    items = playlists_resp.get("items", [])
    
    for item in items:
        p_title = item["snippet"]["title"]
        if p_title.lower() == game_title.lower() or game_title.lower() in p_title.lower():
            p_id = item["id"]
            print(f"Found existing playlist: '{p_title}' (ID: {p_id})")
            return p_id
            
    # 2. Create playlist if not found
    print(f"Playlist for '{game_title}' not found. Creating new public playlist...")
    body = {
        "snippet": {
            "title": game_title,
            "description": f"Full no commentary gameplay playthrough archive series of {game_title} on The Silent Game Archive."
        },
        "status": {
            "privacyStatus": "public"
        }
    }
    
    new_playlist = service.playlists().insert(part="snippet,status", body=body).execute()
    p_id = new_playlist["id"]
    print(f"SUCCESS: Created new playlist '{game_title}' (ID: {p_id})")
    return p_id

def add_video_to_playlist(service, video_id, playlist_id):
    print(f"Adding video {video_id} to playlist {playlist_id}...")
    try:
        chk = service.playlistItems().list(
            part="id", playlistId=playlist_id, videoId=video_id, maxResults=1
        ).execute()
        if chk.get("items"):
            print(f"ℹ️ Video {video_id} is already in playlist {playlist_id}; skipping duplicate insert.")
            return True
        body = {
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {
                    "kind": "youtube#video",
                    "videoId": video_id
                }
            }
        }
        service.playlistItems().insert(part="snippet", body=body).execute()
        print("Video added to playlist successfully!")
        return True
    except Exception as e:
        print(f"Playlist assignment note: {e}")
        return False

if __name__ == "__main__":
    service = get_service()
    pid = get_or_create_playlist(service, "Two-Point Museum")
    print(f"Playlist ID: {pid}")
