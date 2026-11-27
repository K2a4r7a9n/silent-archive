#!/usr/bin/env python3
import os
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from googleapiclient.http import MediaFileUpload

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def restore_thumbnails():
    service = get_service()
    
    # Exact mapping of YouTube Video ID -> User's downloaded thumbnail file
    thumb_map = {
        "nbQ4dAIVOsg": "/Users/karan/Downloads/AFK part 1.png",
        "ns0dIgzTGuk": "/Users/karan/Downloads/AFK part 2.jpg",
        "rWNcd8toOvk": "/Users/karan/Downloads/Silent Archive/Thumbnails/Crimson Desert part 25.png",
        "-BFFrHE4qLs": "/Users/karan/Downloads/Silent Archive/Thumbnails/Crimson Desert part 26.png",
        "__Kb99URftM": "/Users/karan/Downloads/Silent Archive/Thumbnails/Crimson Desert part 27.jpg",
        "rRXnzP5x5kA": "/Users/karan/Downloads/Silent Archive/Thumbnails/Click the button part 1.png",
        "wLtENBNJexU": "/Users/karan/Downloads/Silent Archive/Thumbnails/Click the button part 2.png",
        "umkWIIJLYnA": "/Users/karan/Downloads/Silent Archive/Thumbnails/Click the button part 3.png"
    }
    
    print("Restoring original user thumbnails from Downloads folder...")
    for vid_id, thumb_path in thumb_map.items():
        if os.path.exists(thumb_path):
            print(f"Uploading original thumbnail for Video ID {vid_id}: {thumb_path}")
            try:
                service.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(thumb_path)).execute()
                print(f"SUCCESS: Restored thumbnail for Video ID {vid_id} ({os.path.basename(thumb_path)})")
            except Exception as e:
                print(f"Error restoring thumbnail for {vid_id}: {e}")
        else:
            print(f"Notice: Thumbnail file not found: {thumb_path}")

if __name__ == "__main__":
    restore_thumbnails()
