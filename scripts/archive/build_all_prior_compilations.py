#!/usr/bin/env python3
import os
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from compilation_builder import build_compilation, format_timestamp

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token_secondary.json")
if not os.path.exists(TOKEN_FILE):
    TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def group_channel_videos_by_game():
    yt = get_service()
    res = yt.channels().list(mine=True, part="contentDetails").execute()
    uploads_playlist_id = res["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    
    all_videos = []
    next_token = None
    while True:
        pl_res = yt.playlistItems().list(
            playlistId=uploads_playlist_id,
            part="snippet",
            maxResults=50,
            pageToken=next_token
        ).execute()
        
        for item in pl_res.get("items", []):
            vid_id = item["snippet"]["resourceId"]["videoId"]
            title = item["snippet"]["title"]
            all_videos.append((vid_id, title))
            
        next_token = pl_res.get("nextPageToken")
        if not next_token:
            break
            
    # Fetch durations
    video_details = {}
    for i in range(0, len(all_videos), 50):
        chunk = all_videos[i:i+50]
        ids = ",".join([v[0] for v in chunk])
        v_res = yt.videos().list(id=ids, part="snippet,contentDetails").execute()
        for item in v_res.get("items", []):
            vid = item["id"]
            snip = item["snippet"]
            cd = item["contentDetails"]
            
            # Parse ISO 8601 duration (PT#H#M#S)
            dur_str = cd.get("duration", "PT30M")
            hours = re.search(r'(\d+)H', dur_str)
            mins = re.search(r'(\d+)M', dur_str)
            secs = re.search(r'(\d+)S', dur_str)
            
            h = int(hours.group(1)) if hours else 0
            m = int(mins.group(1)) if mins else 0
            s = int(secs.group(1)) if secs else 0
            total_sec = h * 3600 + m * 60 + s
            if total_sec == 0:
                total_sec = 2400  # default fallback
                
            video_details[vid] = {
                "id": vid,
                "title": snip.get("title", ""),
                "description": snip.get("description", ""),
                "duration_sec": total_sec
            }
            
    # Group prior completed series (excluding active running: Crimson Desert, Two-Point Museum, AFK Journey)
    prior_games = {
        "Click The Button": [],
        "Stray": [],
        "Spider-Man 2": [],
        "Dying Light 2": [],
        "The Outer Worlds": [],
        "Little Nightmares 2": [],
        "Watch Dogs Legion": [],
        "Atomfall": []
    }
    
    for vid, data in video_details.items():
        title = data["title"]
        m = re.search(r'Part\s*(\d+)', title, re.IGNORECASE)
        part_num = int(m.group(1)) if m else 1
        
        for g_name in prior_games.keys():
            if g_name.lower() in title.lower():
                subtitle = title.split(":")[-1].split("|")[0].strip() if ":" in title else title.split("-")[-1].strip()
                prior_games[g_name].append({
                    "id": vid,
                    "part_num": part_num,
                    "title": title,
                    "subtitle": subtitle,
                    "duration": data["duration_sec"]
                })
                break
                
    return prior_games

def generate_prior_compilations():
    print("\n==========================================")
    print("[COMPILATION ENGINE] Generating Master Full-Game Compilations for Prior Series...")
    print("==========================================")
    
    prior_games = group_channel_videos_by_game()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    queue_dir = os.path.join(base_dir, "upload_queue")
    os.makedirs(queue_dir, exist_ok=True)
    
    compilation_results = []
    
    for game_title, parts in prior_games.items():
        if not parts:
            continue
            
        # Sort by part number ascending
        sorted_parts = sorted(parts, key=lambda x: x["part_num"])
        
        print(f"\n🎬 Building Full Game Compilation for '{game_title}' ({len(sorted_parts)} episodes)...")
        
        # Calculate merged chapters
        current_offset = 0
        merged_chapters = []
        for p in sorted_parts:
            ts_str = format_timestamp(current_offset)
            merged_chapters.append(f"{ts_str} - Part {p['part_num']}: {p['subtitle']}")
            current_offset += p["duration"]
            
        comp_title = f"{game_title} - FULL GAME Walkthrough (4K 60FPS No Commentary) | Complete Movie"
        if len(comp_title) > 100:
            comp_title = f"{game_title} - FULL GAME Walkthrough | 4K No Commentary Movie"
            
        comp_desc = (
            f"🎯 FULL GAME MOVIE: Complete Walkthrough of {game_title} in 4K 60FPS Ultra Settings with No Commentary.\n"
            f"Includes all story chapters, main missions, side quests, boss fights, secret collectibles, and full ending.\n\n"
            f"📍 Master Movie Chapters & Timestamps:\n" + "\n".join(merged_chapters) + "\n\n"
            f"🔔 Subscribe to The Silent Game Archive for daily immersive 4K gaming walkthroughs & full game compilations!\n"
            f"https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#{game_title.replace(' ', '')} #FullGame #NoCommentary #Walkthrough #CompleteGame #4K"
        )
        
        meta = {
            "game_title": game_title,
            "is_compilation": True,
            "title": comp_title,
            "description": comp_desc,
            "merged_chapters": merged_chapters,
            "total_duration_sec": current_offset,
            "total_duration_str": format_timestamp(current_offset),
            "parts_included": len(sorted_parts),
            "episodes": sorted_parts
        }
        
        pkg_file = os.path.join(queue_dir, f"compilation_package_{game_title.replace(' ', '_')}.json")
        with open(pkg_file, "w") as f:
            json.dump(meta, f, indent=2)
            
        print(f"SUCCESS: Compilation Package created -> {pkg_file}")
        print(f"Total Duration: {format_timestamp(current_offset)} across {len(sorted_parts)} episodes.")
        compilation_results.append(meta)
        
    print("\n==========================================")
    print(f"[COMPILATION ENGINE FINISHED] Created {len(compilation_results)} Full Game Movie Packages!")
    print("==========================================")
    return compilation_results

if __name__ == "__main__":
    generate_prior_compilations()
