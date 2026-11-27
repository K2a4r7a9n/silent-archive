#!/usr/bin/env python3
import os
import json
import subprocess
from youtube_uploader import get_authenticated_service, upload_video
from compilation_builder import build_compilation
from thumbnail_generator import generate_thumbnail

def process_and_upload_compilations():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    queue_dir = os.path.join(base_dir, "upload_queue")
    thumb_dir = os.path.join(base_dir, "thumbnails")
    
    yt_service = None
    try:
        from youtube_uploader import verify_target_channel
        yt_service = get_authenticated_service()
        verify_target_channel(yt_service)
        print("YouTube API Authenticated & Locked to The Silent Game Archive!")
    except Exception as e:
        print("YouTube Auth Note:", e)
        return
        
    compilation_files = [
        "compilation_package_Click_The_Button.json",
        "compilation_package_Little_Nightmares_2.json",
        "compilation_package_Watch_Dogs_Legion.json"
    ]
    
    for cfile in compilation_files:
        cpath = os.path.join(queue_dir, cfile)
        if not os.path.exists(cpath):
            continue
            
        with open(cpath) as f:
            meta = json.load(f)
            
        game_title = meta["game_title"]
        episodes = meta.get("episodes", [])
        pub_iso = meta.get("scheduled_iso", "2026-09-19T15:00:00Z")
        
        print(f"\n==========================================", flush=True)
        print(f"[COMPILATION UPLOADER] Processing & Uploading: {game_title} Full Game Movie", flush=True)
        print(f"==========================================", flush=True)
        
        # 1. Download & Stitch Video File
        comp_meta = build_compilation(game_title, episodes, queue_dir)
        vid_file = comp_meta.get("video_path")
        
        if not vid_file or not os.path.exists(vid_file):
            print(f"Warning: Master video file not rendered for {game_title}. Skipping upload.", flush=True)
            continue
            
        # 2. Thumbnail & Subtitle Track
        thumb_name = f"thumb_{game_title}_Compilation.jpg".replace(" ", "_")
        thumb_path = os.path.join(thumb_dir, thumb_name)
        generate_thumbnail(meta, thumb_path)

        from subtitle_generator import generate_subtitles
        sub_name = f"subtitles_{game_title}_Compilation.vtt".replace(" ", "_")
        sub_path = os.path.join(queue_dir, sub_name)
        generate_subtitles(meta, sub_path)
        meta["subtitle_path"] = sub_path
        
        # 3. Upload to YouTube Studio via YouTube API
        print(f"Uploading Master 4K Movie to YouTube Studio: {meta['title']}...", flush=True)
        print(f"Schedule Slot: {meta.get('scheduled_date')} at 3:00 PM EST ({pub_iso})", flush=True)
        
        try:
            vid_id = upload_video(yt_service, vid_file, meta, thumb_path, pub_iso)
            meta["youtube_video_id"] = vid_id
            print(f"SUCCESS: Uploaded to YouTube Studio! Video ID: {vid_id}", flush=True)
            
            # Save updated package
            with open(cpath, "w") as f:
                json.dump(meta, f, indent=2)
        except Exception as upload_err:
            print(f"Upload error for {game_title} compilation: {upload_err}")

if __name__ == "__main__":
    process_and_upload_compilations()
