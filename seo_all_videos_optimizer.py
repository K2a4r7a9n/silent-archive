#!/usr/bin/env python3
import os
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token_secondary.json")
if not os.path.exists(TOKEN_FILE):
    TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def clean_game_title_and_part(raw_title):
    t = raw_title.replace("®", "").replace("™", "").strip()
    
    # Try finding Part X
    part_match = re.search(r'Part\s*(\d+)', t, re.IGNORECASE)
    part_num = int(part_match.group(1)) if part_match else 1
    
    if "Cyberpunk" in t:
        game_title = "Cyberpunk 2077"
        subtitle = t.split("-")[-1].strip() if "-" in t else f"Night City Mission Part {part_num}"
    elif "Watch Dogs" in t:
        game_title = "Watch Dogs Legion"
        subtitle = f"London Campaign Objective Part {part_num}"
    elif "Cold War" in t or "Black Ops" in t:
        game_title = "Call of Duty: Black Ops Cold War"
        subtitle = t if "Gameplay" in t else f"Zombies & Campaign Part {part_num}"
    elif "Oceanhorn" in t:
        game_title = "Oceanhorn 2"
        subtitle = "Old Pirate Hideout & Island Exploration"
    elif "Crimson" in t:
        game_title = "Crimson Desert"
        subtitle = t.split(":")[-1].strip() if ":" in t else f"Hernand Region Quests Part {part_num}"
    elif "AFK" in t:
        game_title = "AFK Journey"
        subtitle = "Esperia World & Stage Pushing"
    elif "Two-Point" in t or "Museum" in t:
        game_title = "Two-Point Museum"
        subtitle = "Grand Opening & Artifact Curation"
    elif "Click" in t:
        game_title = "Click The Button"
        subtitle = f"Stage Progression Part {part_num}"
    else:
        game_title = t.split("-")[0].strip() if "-" in t else t
        subtitle = "Full Gameplay Walkthrough"
        
    return game_title, part_num, subtitle

def build_full_seo_title(game_title, part_num, subtitle):
    qualifier = "4K 60FPS No Commentary"
    if "AFK" in game_title:
        qualifier = "Native 120FPS No Commentary"
        
    title = f"{game_title} - Walkthrough Part {part_num}: {subtitle} (Full Gameplay Guide) | {qualifier}"
    if len(title) > 100:
        title = f"{game_title} - Walkthrough Part {part_num}: {subtitle} | {qualifier}"
    if len(title) > 100:
        title = f"{game_title} Part {part_num}: {subtitle} (4K Walkthrough Guide)"
    return title[:100]

def build_full_seo_description(game_title, part_num, subtitle, existing_desc=""):
    lines = existing_desc.split("\n")
    cleaned_lines = []
    skip = False
    
    for line in lines:
        # Strip unwanted developer/internal SEO headers
        if "HIGH-INTENSITY SEARCH GUIDE" in line or "🎯" in line:
            continue
        if "Includes full story missions" in line or "Full 4K Ultra Settings gameplay walkthrough" in line:
            continue
        if "SEARCH KEYWORDS & TOPICS COVERED" in line or "🔍" in line:
            skip = True
            continue
        if skip:
            if line.strip().startswith("- How to") or line.strip().startswith("- ") or "Walkthrough Guide" in line or "Best weapons" in line:
                continue
            if line.strip() == "":
                continue
            # Reset skip when hitting subscribe or hashtags or timestamps
            if "#" in line or "Subscribe" in line or "http" in line or ":" in line:
                skip = False
            else:
                continue
                
        cleaned_lines.append(line)
        
    core_desc = "\n".join(cleaned_lines).strip()
    
    # Collapse multiple blank lines
    core_desc = re.sub(r'\n{3,}', '\n\n', core_desc)
    
    if not core_desc or len(core_desc) < 15:
        core_desc = (
            f"Full 4K 60FPS No Commentary walkthrough of {game_title} covering {subtitle}.\n"
            f"Includes all main story quests, side missions, and full 100% objective completion."
        )
        
    # Clean viewer-facing footer
    footer = (
        f"\n\n🔔 Subscribe to The Silent Game Archive for daily high-quality 4K walkthroughs:\n"
        f"https://www.youtube.com/@thesilentgamearchive\n\n"
        f"#{game_title.replace(' ', '')} #Walkthrough #NoCommentary #Gameplay #4K"
    )
    
    if "#" in core_desc:
        full = core_desc
    else:
        full = f"{core_desc}{footer}"
        
    return full[:4500]

def optimize_entire_channel():
    yt = get_service()
    
    print("\n==========================================")
    print("[CHANNEL-WIDE SEO OPTIMIZER] Scanning & Updating Every Video on The Silent Game Archive...")
    print("==========================================")
    
    res = yt.channels().list(mine=True, part="contentDetails").execute()
    uploads_playlist_id = res["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    
    all_videos = []
    next_token = None
    while True:
        pl_res = yt.playlistItems().list(
            playlistId=uploads_playlist_id,
            part="snippet,status",
            maxResults=50,
            pageToken=next_token
        ).execute()
        
        for item in pl_res.get("items", []):
            vid_id = item["snippet"]["resourceId"]["videoId"]
            raw_title = item["snippet"]["title"]
            all_videos.append((vid_id, raw_title))
            
        next_token = pl_res.get("nextPageToken")
        if not next_token:
            break
            
    print(f"Total Videos Found on Channel: {len(all_videos)}")
    
    success_count = 0
    error_count = 0
    
    for vid_id, raw_title in all_videos:
        try:
            v_res = yt.videos().list(id=vid_id, part="snippet,status").execute()
            items = v_res.get("items", [])
            if not items:
                continue
                
            snip = items[0]["snippet"]
            stat = items[0].get("status", {})
            
            existing_desc = snip.get("description", "")
            tags = snip.get("tags", [])
            privacy = stat.get("privacyStatus", "private")
            pub_iso = stat.get("publishAt")
            
            game_title, part_num, subtitle = clean_game_title_and_part(snip.get("title", raw_title))
            
            new_title = build_full_seo_title(game_title, part_num, subtitle)
            new_desc = build_full_seo_description(game_title, part_num, subtitle, existing_desc)
            
            raw_tags = list(tags) + [
                game_title,
                f"{game_title} walkthrough",
                f"{game_title} gameplay",
                f"{game_title} part {part_num}",
                f"how to complete {subtitle}",
                f"{game_title} guide 4k",
                "no commentary walkthrough",
                "the silent game archive"
            ]
            
            clean_tags = []
            seen = set()
            total_char = 0
            for t in raw_tags:
                ct = re.sub(r'[^a-zA-Z0-9 -]', '', str(t)).strip()
                if ct and ct.lower() not in seen and len(ct) <= 80:
                    if total_char + len(ct) + 1 <= 450:
                        clean_tags.append(ct)
                        seen.add(ct.lower())
                        total_char += len(ct) + 1
                        
            status_body = {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False
            }
            if privacy != "public" and pub_iso:
                status_body["publishAt"] = pub_iso
                
            body = {
                "id": vid_id,
                "snippet": {
                    "title": new_title,
                    "description": new_desc,
                    "tags": clean_tags,
                    "categoryId": snip.get("categoryId", "20")
                },
                "status": status_body
            }
            
            yt.videos().update(part="snippet,status", body=body).execute()
            success_count += 1
            print(f"[{success_count}/{len(all_videos)}] UPDATED ({vid_id}) -> {new_title}", flush=True)
        except Exception as e:
            error_count += 1
            print(f"Error updating video {vid_id} ('{raw_title}'): {e}", flush=True)
            
    print(f"\n==========================================", flush=True)
    print(f"[CHANNEL-WIDE SEO FINISHED] Successfully updated {success_count} videos! ({error_count} warnings)", flush=True)
    print(f"==========================================", flush=True)

if __name__ == "__main__":
    optimize_entire_channel()
