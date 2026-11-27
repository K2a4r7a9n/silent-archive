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

def get_or_create_playlist(service, title, description):
    res = service.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in res.get("items", []):
        if item["snippet"]["title"].lower() == title.lower():
            print(f"Found existing playlist: '{title}' ID: {item['id']}")
            return item["id"]
            
    body = {
        "snippet": {
            "title": title,
            "description": description
        },
        "status": {
            "privacyStatus": "public"
        }
    }
    pl = service.playlists().insert(part="snippet,status", body=body).execute()
    pl_id = pl["id"]
    print(f"Created new playlist: '{title}' ID: {pl_id}")
    return pl_id

def add_video_to_playlist(service, video_id, playlist_id):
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
    print(f"Video {video_id} added to playlist {playlist_id}!")

def upload_video():
    service = get_service()
    
    video_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Unprocessed videos/Two-point museum part 1.mp4")
    thumb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnails/thumb_Two_Point_Museum_Part_1.jpg")
    
    title = "Two-Point Museum - Walkthrough Part 1: Grand Opening & Artifact Curation | 4K 60FPS No Commentary"
    
    description = (
        "NOTE: Part 1 marks the official start of our Two-Point Museum playthrough archive series on The Silent Game Archive.\n\n"
        "In this grand opening episode of Two-Point Museum, we establish our initial museum layout, curate rare historical exhibits, "
        "and manage staff operations. The playthrough covers exhibit placement, artifact restoration, expedition planning, "
        "tourist flow optimization, security setup, and museum star rating milestones.\n\n"
        "No commentary gameplay archive — 4K 60fps on PC.\n\n"
        "Chapters:\n"
        "0:00 Grand Opening & Museum Overview\n"
        "12:40 Initial Exhibit Placement & Artifact Setup\n"
        "25:20 Staff Hiring, Security & Facilities Management\n"
        "38:00 Expedition Planning & Relic Discovery\n"
        "50:40 Exhibit Decoration & Tourist Flow Optimization\n"
        "1:03:20 Museum Star Rating Milestone & Wrap-Up\n"
    )
    
    tags = [
        "Two-Point Museum",
        "Two-Point Museum walkthrough",
        "Two-Point Museum gameplay",
        "Two-Point Museum part 1",
        "the silent game archive",
        "no commentary walkthrough",
        "full playthrough"
    ]
    
    publish_iso = "2026-09-14T13:00:00Z" # Mon, Sept 14 @ 9:00 AM EST
    
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False
        }
    }
    
    print(f"Uploading {video_path}...")
    media = MediaFileUpload(video_path, chunksize=1024*1024*8, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Uploaded {int(status.progress() * 100)}%")
            
    video_id = response["id"]
    print(f"Video uploaded successfully! Video ID: {video_id}")
    
    # Set thumbnail
    if os.path.exists(thumb_path):
        print(f"Setting thumbnail: {thumb_path}")
        service.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumb_path)).execute()
        print("Thumbnail set successfully!")
        
    # Playlist management
    pl_title = "Two-Point Museum | Full Gameplay Walkthrough"
    pl_desc = "Complete no commentary 4K 60FPS gameplay walkthrough playthrough archive of Two-Point Museum on The Silent Game Archive."
    pl_id = get_or_create_playlist(service, pl_title, pl_desc)
    add_video_to_playlist(service, video_id, pl_id)
    
    # Move video to processed
    processed_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "processed")
    os.makedirs(processed_dir, exist_ok=True)
    target_path = os.path.join(processed_dir, os.path.basename(video_path))
    os.rename(video_path, target_path)
    print(f"Moved video to: {target_path}")

if __name__ == "__main__":
    upload_video()
