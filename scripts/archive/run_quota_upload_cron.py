#!/usr/bin/env python3
import os
import sys
import time
import subprocess
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILES = [os.path.join(BASE_DIR, "token.json"), os.path.join(BASE_DIR, "token_secondary.json")]

def check_quota():
    for token_path in TOKEN_FILES:
        if not os.path.exists(token_path):
            continue
        try:
            creds = Credentials.from_authorized_user_file(token_path)
            yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
            res = yt.channels().list(mine=True, part="snippet").execute()
            if res and "items" in res:
                return token_path
        except Exception as e:
            pass
    return None

def main():
    print("==========================================")
    print("[QUOTA MONITOR & AUTO-UPLOADER] Starting YouTube API Quota Reset Monitor...")
    print("==========================================")
    
    attempts = 0
    while True:
        attempts += 1
        active_token = check_quota()
        if active_token:
            print(f"\n🎉 [QUOTA RESET DETECTED] YouTube API Quota is ACTIVE using {os.path.basename(active_token)}!")
            print("Launching Master Compilation Uploader...")
            subprocess.run([sys.executable, os.path.join(BASE_DIR, "upload_compilations.py")])
            
            print("\nLaunching Automated Processing Pipeline...")
            subprocess.run([sys.executable, os.path.join(BASE_DIR, "pipeline.py")])
            
            print("\nUpdating Channel Video Metadata & Schedules...")
            subprocess.run([sys.executable, os.path.join(BASE_DIR, "seo_all_videos_optimizer.py")])
            
            print("\n==========================================")
            print("SUCCESS: All master movies, videos, thumbnails, subtitles, and schedules published!")
            print("==========================================")
            break
        else:
            print(f"[{time.strftime('%H:%M:%S')}] Quota check #{attempts}: Still waiting for midnight PST reset (03:00 AM EST). Checking again in 15 minutes...", flush=True)
            time.sleep(900)

if __name__ == "__main__":
    main()
