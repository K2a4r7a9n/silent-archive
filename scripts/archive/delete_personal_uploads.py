#!/usr/bin/env python3
import os
import sys
import json
import google_auth_oauthlib.flow
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
PERSONAL_TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token_personal.json")
SCOPES = ["https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.force-ssl"]

ACCIDENTAL_VIDEO_IDS = [
    "_aRl_eSZrQk",  # Watch Dogs Legion Compilation
    "X74CnyRj1TQ",  # Little Nightmares 2 Compilation
    "sJC4lvSQbQ0",  # Pacific Drive Compilation
    "iMjI0Zw2qek"   # Pacific Drive Compilation (duplicate)
]

def delete_personal_accidental_uploads():
    creds = None
    if os.path.exists(PERSONAL_TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(PERSONAL_TOKEN_FILE, SCOPES)
        
    if not creds or not creds.valid:
        if not os.path.exists(CLIENT_SECRETS_FILE):
            print(f"Error: {CLIENT_SECRETS_FILE} not found!")
            return
        try:
            flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
                CLIENT_SECRETS_FILE, SCOPES)
            creds = flow.run_local_server(port=8080)
            with open(PERSONAL_TOKEN_FILE, "w") as token:
                token.write(creds.to_json())
        except Exception as flow_err:
            print("Auth flow error:", flow_err)
            return
            
    yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
    
    # Verify channel
    res = yt.channels().list(mine=True, part="id,snippet").execute()
    ch_items = res.get("items", [])
    if not ch_items:
        print("No channel found.")
        return
        
    ch_title = ch_items[0]["snippet"]["title"]
    ch_id = ch_items[0]["id"]
    print(f"Authenticated Channel: {ch_title} ({ch_id})")
    
    for vid_id in ACCIDENTAL_VIDEO_IDS:
        try:
            print(f"Deleting accidental upload {vid_id} from {ch_title}...")
            yt.videos().delete(id=vid_id).execute()
            print(f"SUCCESS: Deleted {vid_id} from personal channel {ch_title}!")
        except Exception as e:
            print(f"Note for video {vid_id}: {e}")

if __name__ == "__main__":
    delete_personal_accidental_uploads()
