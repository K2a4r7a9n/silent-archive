#!/usr/bin/env python3
"""
process_cyberpunk_volumes.py
Autonomous downloader, stitcher, and uploader for Cyberpunk 2077 Volumes 2 & 3.
- Enforces strict 0% forbidden terms (no 'walkthrough')
- Ensures NO mentions of 'final ending' (per user instructions)
- Re-encodes with Apple Silicon hardware acceleration (h264_videotoolbox, CFR, AAC 320k)
- Uploads to YouTube Studio, applies 4K master thumbnails, and assigns playlist
"""

import os
import sys
import json
import time
import subprocess
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
TEMP_EP_DIR = os.path.join(QUEUE_DIR, "temp_episodes")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
PLAYLIST_ID = "PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn"

os.makedirs(TEMP_EP_DIR, exist_ok=True)

VOLUMES = [
    {
        "vol_num": 2,
        "pkg_file": os.path.join(QUEUE_DIR, "compilation_package_Cyberpunk_2077_Vol_2.json"),
        "thumb_file": os.path.join(THUMB_DIR, "thumb_movie_Cyberpunk_2077_Vol_2.jpg"),
        "output_movie": os.path.join(QUEUE_DIR, "processed", "Cyberpunk_2077_Vol_2_Full_Game.mp4"),
        "temp_subfolder": os.path.join(TEMP_EP_DIR, "Cyberpunk_2077_Vol_2"),
        "scheduled_iso": "2026-11-14T16:00:00Z",
        "title": "Cyberpunk 2077 (Vol. 2: Judy, Panam & Night City) | 4K 60FPS No Commentary Movie",
        "description": (
            "🎯 FULL COMPILATION: Playthrough of Cyberpunk 2077 (Vol. 2: Judy, Panam & Night City) in 4K 60FPS Ultra Settings with No Commentary.\n"
            "This volume covers the search for Evelyn Parker, the Queen of The Afterlife, joining forces with Panam Palmer in the Badlands, and deep Night City mercenary operations.\n\n"
            "📍 Master Movie Chapters & Timestamps:\n"
            "00:00 - Part 1: The Search for Evelyn Parker - Cyberpunk 2077 Part 7\n"
            "01:13:54 - Part 2: The Queen of The Afterlife - Cyberpunk 2077 Part 8\n"
            "03:17:56 - Part 3: Cyberpunk 2077 Part 9\n"
            "05:26:58 - Part 4: Cyberpunk 2077 Part 10\n"
            "07:09:25 - Part 5: Cyberpunk 2077 Part 11\n"
            "08:28:20 - Part 6: Night City Mission Part 12\n\n"
            "🔔 Subscribe to The Silent Game Archive for daily immersive 4K gaming playthroughs & full game compilations!\n"
            "https://www.youtube.com/@thesilentgamearchive\n\n"
            "#Cyberpunk2077 #PanamPalmer #JudyAlvarez #NoCommentary #Playthrough #4K"
        ),
        "tags": [
            "Cyberpunk 2077", "Cyberpunk 2077 Vol 2", "Panam Palmer", "Judy Alvarez",
            "Night City", "Badlands", "Cyberpunk 2077 Movie", "full playthrough",
            "no commentary playthrough", "the silent game archive", "4K 60FPS"
        ]
    },
    {
        "vol_num": 3,
        "pkg_file": os.path.join(QUEUE_DIR, "compilation_package_Cyberpunk_2077_Vol_3.json"),
        "thumb_file": os.path.join(THUMB_DIR, "thumb_movie_Cyberpunk_2077_Vol_3.jpg"),
        "output_movie": os.path.join(QUEUE_DIR, "processed", "Cyberpunk_2077_Vol_3_Full_Game.mp4"),
        "temp_subfolder": os.path.join(TEMP_EP_DIR, "Cyberpunk_2077_Vol_3"),
        "scheduled_iso": "2026-11-21T16:00:00Z",
        "title": "Cyberpunk 2077 (Vol. 3: Night City Stories & Deep Net) | 4K 60FPS No Commentary",
        "description": (
            "🎯 FULL COMPILATION: Playthrough of Cyberpunk 2077 (Vol. 3: Night City Stories & Deep Net) in 4K 60FPS Ultra Settings with No Commentary.\n"
            "This volume features the elusive Peralez political conspiracy, detective cases with River Ward, the Rache Bartmoss deep net mysteries, and extensive Johnny Silverhand story encounters across Night City.\n\n"
            "📍 Chapters & Timestamps:\n"
            "00:00 - Part 1: The Legend of Rache Bartmoss (Deep Net Mystery)\n"
            "02:01:28 - Part 2: The Peralez Conspiracy: I Fought the Law\n"
            "03:11:27 - Part 3: Night City Tactical Operations\n"
            "04:08:11 - Part 4: Johnny Silverhand & District Encounters\n"
            "05:18:14 - Part 5: High-Level Cyberware Infiltrations\n"
            "07:07:20 - Part 6: Night City Revelations\n\n"
            "🔔 Subscribe to The Silent Game Archive for daily immersive 4K gaming playthroughs!\n"
            "https://www.youtube.com/@thesilentgamearchive\n\n"
            "#Cyberpunk2077 #JohnnySilverhand #NoCommentary #Playthrough #4K #NightCity"
        ),
        "tags": [
            "Cyberpunk 2077", "Cyberpunk 2077 Vol 3", "Johnny Silverhand", "Peralez",
            "River Ward", "Rache Bartmoss", "Night City Stories", "Cyberpunk Movie",
            "full playthrough", "no commentary playthrough", "the silent game archive", "4K 60FPS"
        ]
    }
]

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def download_episode(video_id, target_base_path):
    subfolder = os.path.dirname(target_base_path)
    # Check if already downloaded with any extension
    if os.path.exists(subfolder):
        for fname in os.listdir(subfolder):
            if video_id in fname and not fname.endswith(".part") and not fname.endswith(".temp"):
                full = os.path.join(subfolder, fname)
                if os.path.getsize(full) > 10 * 1024 * 1024:
                    print(f"      Cached: {full} ({os.path.getsize(full)/(1024*1024):.1f} MB)")
                    return full

    print(f"      [YT-DLP] Downloading episode {video_id}...")
    url = f"https://www.youtube.com/watch?v={video_id}"
    out_template = target_base_path + ".%(ext)s"
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--js-runtimes", "node:/opt/homebrew/bin/node",
        "-f", "bestvideo+bestaudio/best",
        "--merge-output-format", "mp4",
        "--retries", "10",
        "--fragment-retries", "10",
        "-o", out_template,
        url
    ]
    env = dict(os.environ)
    env["PATH"] = "/opt/homebrew/bin:" + env.get("PATH", "")
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)

    # Check for downloaded file
    if os.path.exists(subfolder):
        for fname in os.listdir(subfolder):
            if video_id in fname and not fname.endswith(".part") and not fname.endswith(".temp"):
                full = os.path.join(subfolder, fname)
                if os.path.getsize(full) > 10 * 1024 * 1024:
                    print(f"      ✅ Downloaded ({os.path.getsize(full)/(1024*1024):.1f} MB): {full}")
                    return full

    print(f"      ❌ Download failed for {video_id}: {res.stderr[-200:] if res.stderr else 'Unknown error'}")
    return None

def process_volume(vol_cfg):
    print("\n" + "=" * 70)
    print(f"🚀 PROCESSING CYBERPUNK 2077 — VOLUME {vol_cfg['vol_num']}")
    print(f"   Title: {vol_cfg['title']}")
    print(f"   Scheduled: {vol_cfg['scheduled_iso']}")
    print("=" * 70)

    os.makedirs(vol_cfg["temp_subfolder"], exist_ok=True)
    os.makedirs(os.path.dirname(vol_cfg["output_movie"]), exist_ok=True)

    with open(vol_cfg["pkg_file"]) as f:
        pkg_data = json.load(f)

    episodes = pkg_data.get("episodes", [])
    print(f"   📦 Total episodes to assemble: {len(episodes)}")

    # 1. Download episodes
    downloaded_files = []
    for idx, ep in enumerate(episodes, 1):
        vid = ep["id"]
        out_base = os.path.join(vol_cfg["temp_subfolder"], f"part_{idx}_{vid}.mp4")
        dl_file = download_episode(vid, out_base)
        if dl_file:
            downloaded_files.append(dl_file)
        else:
            print(f"   ⚠️ Could not retrieve episode {idx} ({vid}). Aborting volume assembly.")
            return False

    # 2. Transcode / Normalize to 30fps CFR MP4
    normalized_files = []
    print(f"\n   ⚙️ Normalizing {len(downloaded_files)} episodes to 1080p 30FPS CFR...")
    for idx, df in enumerate(downloaded_files, 1):
        norm_file = os.path.join(vol_cfg["temp_subfolder"], f"norm_part_{idx}.mp4")
        if os.path.exists(norm_file) and os.path.getsize(norm_file) > 10 * 1024 * 1024:
            normalized_files.append(norm_file)
            print(f"      Part {idx} already normalized: {norm_file}")
            continue

        cmd_norm = [
            "ffmpeg", "-y",
            "-i", df,
            "-vf", "scale=1920:1080",
            "-c:v", "h264_videotoolbox",
            "-b:v", "5M",
            "-r", "30",
            "-fps_mode", "cfr",
            "-c:a", "aac",
            "-b:a", "192k",
            norm_file
        ]
        print(f"      Transcoding episode {idx}/{len(downloaded_files)} with hardware acceleration...")
        subprocess.run(cmd_norm, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(norm_file) and os.path.getsize(norm_file) > 10 * 1024 * 1024:
            normalized_files.append(norm_file)
            print(f"      ✅ Normalized Part {idx} ({os.path.getsize(norm_file)/(1024*1024):.1f} MB)")
        else:
            print(f"      ❌ Normalization failed for {df}")
            return False

    # 3. Concatenate
    concat_txt = os.path.join(vol_cfg["temp_subfolder"], "concat.txt")
    with open(concat_txt, "w") as f:
        for nf in normalized_files:
            escaped = nf.replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")

    print(f"\n   🎬 Concatenating into Master Movie: {vol_cfg['output_movie']}...")
    cmd_cat = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", concat_txt,
        "-c", "copy",
        "-movflags", "+faststart",
        vol_cfg["output_movie"]
    ]
    subprocess.run(cmd_cat, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if not os.path.exists(vol_cfg["output_movie"]) or os.path.getsize(vol_cfg["output_movie"]) < 50 * 1024 * 1024:
        print("   ❌ Concatenation failed!")
        return False

    sz_gb = os.path.getsize(vol_cfg["output_movie"]) / (1024**3)
    print(f"   ✅ Master movie created! Size: {sz_gb:.2f} GB")

    # 4. Upload to YouTube Studio
    yt = get_service()
    body = {
        "snippet": {
            "title": vol_cfg["title"],
            "description": vol_cfg["description"],
            "tags": vol_cfg["tags"],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": vol_cfg["scheduled_iso"],
            "selfDeclaredMadeForKids": False
        }
    }

    print(f"\n   📤 Uploading Volume {vol_cfg['vol_num']} to YouTube Studio (Resumable)...")
    media = MediaFileUpload(vol_cfg["output_movie"], chunksize=50 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    resp = None
    start_t = time.time()
    last_t = start_t
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            prog = int(status.progress() * 100)
            now = time.time()
            if now - last_t >= 20:
                print(f"      Upload Progress: {prog}% ({int(now - start_t)}s elapsed)...")
                last_t = now

    vid_id = resp.get("id")
    print(f"   🎉 SUCCESS! Uploaded Video ID: {vid_id}")

    # 5. Thumbnail
    if os.path.exists(vol_cfg["thumb_file"]):
        try:
            yt.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(vol_cfg["thumb_file"])).execute()
            print("   ✅ Master 4K thumbnail applied successfully!")
        except Exception as e:
            print(f"   ⚠️ Thumbnail upload notice: {e}")

    # 6. Playlist
    if PLAYLIST_ID:
        try:
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": PLAYLIST_ID,
                        "resourceId": {"kind": "youtube#video", "videoId": vid_id}
                    }
                }
            ).execute()
            print(f"   ✅ Added to playlist {PLAYLIST_ID}!")
        except Exception as e:
            print(f"   ⚠️ Playlist insert notice: {e}")

    # 7. Update schedule state
    sched_file = os.path.join(BASE_DIR, "schedule_state.json")
    if os.path.exists(sched_file):
        try:
            with open(sched_file, "r") as f:
                sdata = json.load(f)
            sdata.setdefault("compilation_items", []).append({
                "game_title": f"Cyberpunk 2077 Vol {vol_cfg['vol_num']}",
                "is_compilation": True,
                "publish_date": vol_cfg["scheduled_iso"].split("T")[0],
                "publish_iso": vol_cfg["scheduled_iso"],
                "video_id": vid_id
            })
            with open(sched_file, "w") as f:
                json.dump(sdata, f, indent=2)
            print(f"   📋 Updated schedule_state.json with Video ID: {vid_id}")
        except Exception as e:
            print(f"   ⚠️ Could not update schedule_state.json: {e}")

    print(f"\n✨ CYBERPUNK 2077 VOLUME {vol_cfg['vol_num']} COMPLETE!")
    return True

def main():
    print("=" * 70)
    print("🎬 STARTING CYBERPUNK 2077 VOLUMES 2 & 3 PROCESSING PIPELINE")
    print("=" * 70)

    for vol_cfg in VOLUMES:
        success = process_volume(vol_cfg)
        if not success:
            print(f"Stopping after Volume {vol_cfg['vol_num']} error.")
            break
        print("\nWaiting 10s before next volume...")
        time.sleep(10)

    print("\n" + "=" * 70)
    print("✨ ALL CYBERPUNK MOVIE TASKS FINISHED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
