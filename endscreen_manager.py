#!/usr/bin/env python3
"""
endscreen_manager.py
====================
The Silent Game Archive End Screen & Binge-Loop Engine
1. Enforces YouTube 20-second End Screen window timing (duration - 20s to duration).
2. Defines 3-element standard layout:
   - Element A: Next Episode / Most Recent Upload Video Card (Top-Left)
   - Element B: Series Playthrough Binge Playlist Card (Top-Right)
   - Element C: Channel Subscribe Circular Stamp (Center-Bottom)
3. Provides FFmpeg outro stitching to append assets/channel_outro_10s.mp4 to videos needing a dedicated outro buffer.
4. Generates endscreen_blueprints.json with exact millisecond timings and playlist IDs for YouTube Studio.
"""

import os
import sys
import json
import subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTRO_VIDEO = os.path.join(BASE_DIR, "assets", "channel_outro_10s.mp4")
BLUEPRINT_FILE = os.path.join(BASE_DIR, "endscreen_blueprints.json")

def get_video_duration(video_path):
    """Returns video duration in seconds via ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())
    except Exception:
        return 0.0

def calculate_endscreen_window(duration_sec, window_sec=20.0):
    """Calculates start and end timestamps in seconds and mm:ss format."""
    end_s = max(0.0, duration_sec)
    start_s = max(0.0, end_s - min(window_sec, end_s))
    
    def to_ts(s):
        m, sec = divmod(int(s), 60)
        h, m = divmod(m, 60)
        return f"{h:02d}:{m:02d}:{sec:02d}"
        
    return {
        "start_sec": round(start_s, 2),
        "end_sec": round(end_s, 2),
        "start_timestamp": to_ts(start_s),
        "end_timestamp": to_ts(end_s),
        "duration_sec": round(end_s - start_s, 2)
    }

def generate_endscreen_blueprint(video_id, title, duration_sec, playlist_id=None, next_video_id=None, channel_key=None):
    """Creates a complete 3-element YouTube Studio End Screen blueprint scoped to the target channel."""
    window = calculate_endscreen_window(duration_sec, window_sec=15.0)
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        eff_ch = (channel_key or "").strip().lower() or resolve_target_channel(game_title=title or "", is_short=False).get("channel_key", "main")
        ch_id = get_channel_branding_info(eff_ch).get("channel_id") or "UCGZKYQYDbCg-xtUVYyShO-A"
    except Exception:
        eff_ch = (channel_key or "main").strip().lower()
        ch_id = "UCGZKYQYDbCg-xtUVYyShO-A"

    elements = [
        {
            "type": "VIDEO",
            "position": "TOP_LEFT",
            "coordinates": {"left": 0.05, "top": 0.10, "width": 0.40, "height": 0.40},
            "video_target": next_video_id if next_video_id else "BEST_FOR_VIEWER",
            "start_time": window["start_timestamp"],
            "end_time": window["end_timestamp"]
        },
        {
            "type": "PLAYLIST",
            "position": "TOP_RIGHT",
            "coordinates": {"left": 0.55, "top": 0.10, "width": 0.40, "height": 0.40},
            "playlist_id": playlist_id if playlist_id else "SERIES_PLAYLIST",
            "start_time": window["start_timestamp"],
            "end_time": window["end_timestamp"]
        },
        {
            "type": "SUBSCRIBE",
            "position": "CENTER_BOTTOM",
            "coordinates": {"left": 0.42, "top": 0.60, "width": 0.16, "height": 0.28},
            "channel_id": ch_id,
            "start_time": window["start_timestamp"],
            "end_time": window["end_timestamp"]
        }
    ]

    return {
        "video_id": video_id,
        "title": title,
        "target_channel_key": eff_ch,
        "target_channel_id": ch_id,
        "total_duration": duration_sec,
        "endscreen_window": window,
        "elements": elements
    }

def append_outro_card(input_video_path, output_video_path):
    """
    Appends the 10-second channel outro (assets/channel_outro_10s.mp4) to the end of input_video_path.
    Uses ffmpeg concat filter with matching resolution and frame rate.
    """
    if not os.path.exists(OUTRO_VIDEO):
        print(f"Error: Outro video not found at {OUTRO_VIDEO}")
        return False
        
    print(f"🎬 Appending 10s End Screen Outro Card to {os.path.basename(input_video_path)}...")
    concat_filter = "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[outv][outa]"
    
    cmd = [
        "ffmpeg", "-y",
        "-i", input_video_path,
        "-i", OUTRO_VIDEO,
        "-filter_complex", concat_filter,
        "-map", "[outv]",
        "-map", "[outa]",
        "-c:v", "h264_videotoolbox", "-b:v", "18M",
        "-c:a", "aac", "-b:a", "192k",
        output_video_path
    ]
    
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and os.path.exists(output_video_path):
        print(f"✅ Successfully appended outro buffer: {output_video_path}")
        return True
    else:
        print(f"❌ Concat note: {res.stderr[-300:]}")
        return False

def build_channel_blueprints():
    print("\n" + "="*70)
    print("END SCREEN & AUTOPLAY BINGE LOOP GENERATOR")
    print("="*70)
    
    from youtube_uploader import get_authenticated_service
    service = get_authenticated_service()
    if not service:
        print("Could not authenticate YouTube service.")
        return
        
    res = service.channels().list(mine=True, part="contentDetails").execute()
    uploads_id = res["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    
    # Fetch recent uploads
    p_res = service.playlistItems().list(
        playlistId=uploads_id,
        part="snippet,contentDetails",
        maxResults=25
    ).execute()
    
    blueprints = []
    for item in p_res.get("items", []):
        vid = item["contentDetails"]["videoId"]
        title = item["snippet"]["title"]
        if "#Shorts" in title or "#shorts" in title:
            continue
            
        # Get contentDetails duration
        v_det = service.videos().list(id=vid, part="contentDetails").execute()
        v_items = v_det.get("items", [])
        if not v_items:
            continue
            
        iso_dur = v_items[0]["contentDetails"]["duration"]
        import re
        m = re.match(r'P(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?', iso_dur)
        if m:
            h = int(m.group(1) or 0)
            m_val = int(m.group(2) or 0)
            s = int(m.group(3) or 0)
            dur_sec = float(h * 3600 + m_val * 60 + s)
        else:
            dur_sec = 3600.0
            
        # Resolve series playlist ID
        matched_playlist = None
        try:
            from auto_comment_daemon import PLAYLIST_MAP
            for k, pl_url in PLAYLIST_MAP.items():
                if k in title.lower():
                    if "list=" in pl_url:
                        matched_playlist = pl_url.split("list=")[-1]
                    else:
                        matched_playlist = pl_url
                    break
        except Exception:
            pass
        if not matched_playlist and "AFK Journey" in title:
            matched_playlist = "PLfbXkLd7HSzY"

        bp = generate_endscreen_blueprint(
            video_id=vid,
            title=title,
            duration_sec=dur_sec,
            playlist_id=matched_playlist
        )
        blueprints.append(bp)
        
    with open(tmp_out := f"{BLUEPRINT_FILE}.tmp.{os.getpid()}", "w") as f:
        json.dump({"blueprints": blueprints}, f, indent=2)
    os.replace(tmp_out, BLUEPRINT_FILE)
        
    print(f"✅ Generated {len(blueprints)} End Screen Binge Loop Blueprints!")
    print(f"📁 Blueprint File: {BLUEPRINT_FILE}")
    print("="*70 + "\n")


def _atomic_write_blueprints(data: dict, blueprint_file: str = BLUEPRINT_FILE) -> None:
    tmp_p = f"{blueprint_file}.tmp.{os.getpid()}"
    with open(tmp_p, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_p, blueprint_file)


def upsert_endscreen_blueprint(bp: dict, blueprint_file: str = BLUEPRINT_FILE) -> None:
    """
    Inserts or replaces a video's End Screen blueprint by `video_id` atomically,
    preventing duplicate entries in `endscreen_blueprints.json`.
    """
    if not bp or not bp.get("video_id"):
        return
    blueprints = []
    if os.path.exists(blueprint_file):
        try:
            with open(blueprint_file, "r") as bf:
                blueprints = json.load(bf).get("blueprints", [])
        except Exception:
            blueprints = []

    vid = bp["video_id"]
    updated = [row for row in blueprints if row.get("video_id") != vid]
    updated.append(bp)
    _atomic_write_blueprints({"blueprints": updated}, blueprint_file=blueprint_file)


def update_blueprint_next_video(prev_video_id: str, next_video_id: str, blueprint_file: str = BLUEPRINT_FILE, channel_key: str = None) -> bool:
    """
    Updates an earlier episode's End Screen VIDEO element from `BEST_FOR_VIEWER`
    (or an older target) directly to `next_video_id` on the same channel when the sequel goes live.
    """
    if not prev_video_id or not next_video_id or not os.path.exists(blueprint_file):
        return False
    try:
        with open(blueprint_file, "r") as bf:
            data = json.load(bf)
    except Exception:
        return False

    from datetime import datetime, timezone
    blueprints = data.get("blueprints", [])
    eff_ch = (channel_key or "").strip().lower() or None
    changed = False
    for bp in blueprints:
        if bp.get("video_id") != prev_video_id:
            continue
        if eff_ch and (bp.get("target_channel_key") or "main").strip().lower() != eff_ch:
            continue
        for el in bp.get("elements", []):
            if str(el.get("type") or "").upper() == "VIDEO":
                if el.get("video_target") != next_video_id:
                    el["video_target"] = next_video_id
                    bp["next_video_updated_at"] = datetime.now(timezone.utc).isoformat()
                    changed = True
                break
        break

    if changed:
        _atomic_write_blueprints({"blueprints": blueprints}, blueprint_file=blueprint_file)
    return changed

if __name__ == "__main__":
    build_channel_blueprints()
