#!/usr/bin/env python3
import os
import json
import shutil
from youtube_uploader import get_authenticated_service, verify_target_channel, upload_video

def upload_all_queued_packages():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    queue_dir = os.path.join(base_dir, "upload_queue")
    
    yt_service = get_authenticated_service()
    if not yt_service:
        print("Error: Could not authenticate YouTube service.")
        return
        
    # Enforce Channel Safety Lock
    verify_target_channel(yt_service)
    print("\n==========================================")
    print("🔒 [SAFETY LOCK ACTIVE] Strictly uploading to 'The Silent Game Archive'!")
    print("==========================================")
    
    queued_packages = [
        "package_AFK_Journey_Part_3.json",
        "package_AFK_Journey_Part_4.json",
        "package_AFK_Journey_Part_5.json",
        "package_AFK_Journey_Part_6.json",
        "package_AFK_Journey_Part_7.json",
        "package_Crimson_Desert_Part_29.json",
        "package_Hell_Is_Us_Part_1.json"
    ]
    
    uploaded_results = []
    
    for pkg_file in queued_packages:
        pkg_path = os.path.join(queue_dir, pkg_file)
        if not os.path.exists(pkg_path):
            print(f"Skipping missing package: {pkg_path}")
            continue
            
        with open(pkg_path) as f:
            meta = json.load(f)
            
        video_path = meta.get("video_path")
        if not video_path or not os.path.exists(video_path):
            print(f"Warning: Video file {video_path} not found. Skipping.")
            continue
            
        pub_iso = meta.get("scheduled_iso")
        thumb_path = meta.get("thumbnail_path")
        game_title = meta.get("game_title")
        part_num = meta.get("part_num")
        
        print(f"\n🎬 Uploading to YouTube Studio: {meta['title']}...", flush=True)
        print(f"Schedule Slot: {meta.get('scheduled_date')} at 09:00 AM EST ({pub_iso})", flush=True)
        
        try:
            vid_id = upload_video(yt_service, video_path, meta, thumb_path, pub_iso)
            meta["youtube_video_id"] = vid_id
            print(f"SUCCESS: Uploaded '{game_title} Part {part_num}' to YouTube Studio! Video ID: {vid_id}", flush=True)
            
            # Save updated package with video ID
            with open(pkg_path, "w") as f:
                json.dump(meta, f, indent=2)
                
            uploaded_results.append({
                "game": game_title,
                "part": part_num,
                "video_id": vid_id,
                "publish_iso": pub_iso
            })
        except Exception as e:
            print(f"ERROR uploading {game_title} Part {part_num}: {e}")
            
    print("\n==========================================")
    print(f"[UPLOADER COMPLETED] Successfully uploaded {len(uploaded_results)} videos to The Silent Game Archive!")
    print("==========================================")
    return uploaded_results

if __name__ == "__main__":
    upload_all_queued_packages()
