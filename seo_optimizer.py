#!/usr/bin/env python3
import os
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def build_seo_title(game_title, part_num, subtitle, is_mobile=False):
    qualifier = "Native 120FPS No Commentary" if is_mobile else "4K 60FPS No Commentary"
    
    # High-intent SEO keywords based on game
    if "crimson" in game_title.lower():
        seo_tag = "Boss Fight & Quest Guide"
    elif "two-point" in game_title.lower() or "museum" in game_title.lower():
        seo_tag = "3-Star Management Guide"
    elif "click" in game_title.lower():
        seo_tag = "Full Stage Ending Guide"
    else:
        seo_tag = "Full Gameplay Guide"
        
    title = f"{game_title} - Walkthrough Part {part_num}: {subtitle} ({seo_tag}) | {qualifier}"
    if len(title) > 100:
        title = f"{game_title} - Walkthrough Part {part_num}: {subtitle} | {qualifier}"
    if len(title) > 100:
        title = f"{game_title} Part {part_num}: {subtitle} ({seo_tag})"
    return title[:100]

def build_seo_description(game_title, part_num, subtitle, existing_desc=""):
    lines = existing_desc.split("\n")
    cleaned_lines = []
    skip = False
    
    for line in lines:
        if "HIGH-INTENSITY SEARCH GUIDE" in line or "🎯" in line:
            continue
        if "Includes full story missions" in line or "Detailed 4K Ultra Settings gameplay" in line:
            continue
        if "SEARCH KEYWORDS & TOPICS COVERED" in line or "🔍" in line:
            skip = True
            continue
        if skip:
            if line.strip().startswith("- How to") or line.strip().startswith("- ") or "Walkthrough Guide" in line or "Best weapons" in line:
                continue
            if line.strip() == "":
                continue
            if "#" in line or "Subscribe" in line or "http" in line or ":" in line:
                skip = False
            else:
                continue
                
        cleaned_lines.append(line)
        
    core_desc = "\n".join(cleaned_lines).strip()
    core_desc = re.sub(r'\n{3,}', '\n\n', core_desc)
    
    if not core_desc or len(core_desc) < 15:
        core_desc = (
            f"Full 4K 60FPS No Commentary walkthrough of {game_title} covering {subtitle}.\n"
            f"Includes all main story quests, side missions, and full 100% objective completion."
        )
        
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

def update_all_videos_seo():
    service = get_service()
    
    video_configs = [
        {
            "video_id": "nbQ4dAIVOsg",
            "game_title": "AFK Journey",
            "part_num": 1,
            "subtitle": "Esperia World & Stage Pushing",
            "is_mobile": True,
            "publish_iso": "2026-09-08T13:00:00Z"
        },
        {
            "video_id": "rWNcd8toOvk",
            "game_title": "Crimson Desert",
            "part_num": 25,
            "subtitle": "The Crow's Warning & Toward the Nest",
            "is_mobile": False,
            "publish_iso": "2026-09-09T13:00:00Z"
        },
        {
            "video_id": "ns0dIgzTGuk",
            "game_title": "AFK Journey",
            "part_num": 2,
            "subtitle": "Esperia World & Stage Pushing",
            "is_mobile": True,
            "publish_iso": "2026-09-10T13:00:00Z"
        },
        {
            "video_id": "-BFFrHE4qLs",
            "game_title": "Crimson Desert",
            "part_num": 26,
            "subtitle": "The Broken Trail & A Rumor at Hills",
            "is_mobile": False,
            "publish_iso": "2026-09-11T13:00:00Z"
        },
        {
            "video_id": "rRXnzP5x5kA",
            "game_title": "Click The Button",
            "part_num": 1,
            "subtitle": "Click the Giant Red Button",
            "is_mobile": False,
            "publish_iso": "2026-09-12T13:00:00Z"
        },
        {
            "video_id": "wLtENBNJexU",
            "game_title": "Click The Button",
            "part_num": 2,
            "subtitle": "Rare Chest Farming",
            "is_mobile": False,
            "publish_iso": "2026-09-13T13:00:00Z"
        },
        {
            "video_id": "vWb_QXnOY2k",
            "game_title": "Two-Point Museum",
            "part_num": 1,
            "subtitle": "Grand Opening & Artifact Curation",
            "is_mobile": False,
            "publish_iso": "2026-09-14T13:00:00Z"
        },
        {
            "video_id": "umkWIIJLYnA",
            "game_title": "Click The Button",
            "part_num": 3,
            "subtitle": "Final Stage & Complete Ending",
            "is_mobile": False,
            "publish_iso": "2026-09-15T13:00:00Z"
        },
        {
            "video_id": "__Kb99URftM",
            "game_title": "Crimson Desert",
            "part_num": 27,
            "subtitle": "The Witch of Wisdom & House Celeste",
            "is_mobile": False,
            "publish_iso": "2026-09-16T13:00:00Z"
        },
        {
            "video_id": "dvypImB8cAk",
            "game_title": "Crimson Desert",
            "part_num": 28,
            "subtitle": "High Pass Fortification & Outlaw Bounty",
            "is_mobile": False,
            "publish_iso": "2026-09-18T13:00:00Z"
        }
    ]
    
    print("\n==========================================")
    print("[SEO OPTIMIZER] Batch Updating Titles, Descriptions & SEO Keywords Across Channel Videos...")
    print("==========================================")
    
    for cfg in video_configs:
        vid = cfg["video_id"]
        game = cfg["game_title"]
        part = cfg["part_num"]
        sub = cfg["subtitle"]
        mob = cfg["is_mobile"]
        pub_iso = cfg["publish_iso"]
        
        # Get existing snippet to preserve categoryId and tags
        try:
            curr = service.videos().list(id=vid, part="snippet,status").execute()
            items = curr.get("items", [])
            if not items:
                print(f"Video {vid} not found.")
                continue
                
            snip = items[0]["snippet"]
            stat = items[0].get("status", {})
            existing_desc = snip.get("description", "")
            tags = snip.get("tags", [])
            privacy = stat.get("privacyStatus", "private")
            
            # Build high-intent SEO title & description
            new_title = build_seo_title(game, part, sub, mob)
            new_desc = build_seo_description(game, part, sub, existing_desc)
            
            # Clean and sanitize tags (remove special characters like <, >, #, commas)
            raw_tags = list(tags) + [
                f"how to complete {sub}",
                f"{game} guide",
                f"{game} playthrough part {part}",
                f"{game} 4k gameplay",
                "no commentary gaming",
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
                "id": vid,
                "snippet": {
                    "title": new_title,
                    "description": new_desc,
                    "tags": clean_tags,
                    "categoryId": snip.get("categoryId", "20")
                },
                "status": status_body
            }
            
            service.videos().update(part="snippet,status", body=body).execute()
            print(f"SUCCESS: Updated SEO for {game} Part {part} ({vid}) -> Title: '{new_title}'")
        except Exception as e:
            print(f"Error updating video {vid}: {e}")

if __name__ == "__main__":
    update_all_videos_seo()
