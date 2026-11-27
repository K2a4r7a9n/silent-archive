#!/usr/bin/env python3
"""
batch_lexical_and_chapter_upgrader.py
=====================================
Unified Phase 1 & Phase 2 Catalog Modernizer for The Silent Game Archive.
- Scrubs 100% of forbidden terms ('walkthrough', 'walk-through', 'walkthru') from titles, descriptions, and tags.
- Normalizes messy legacy titles into clean, professional channel standards.
- Injects structured, chronologically ascending milestone chapters starting at 00:00:00 for videos lacking chapters.
- Runs pre-flight audit validation before updating YouTube Studio.
"""

import os
import sys
import re
import json
import time
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

FORBIDDEN_WORDS = ["walkthrough", "walk-through", "walkthru"]

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def clean_title(title):
    t = title.strip()
    
    # If title already follows standard series format and has no forbidden words, keep it intact
    if not any(w in t.lower() for w in FORBIDDEN_WORDS) and (" | 4K" in t or " | 120FPS" in t):
        return t
        
    valhalla_kw = [
        "reaver of the south", "eivor vs dag", "the abbot's gambit", "ivarr the boneless", "war weary",
        "vinland saga", "the lunden finale", "arrival in lunden", "the siege of cyne belle", "fulke's trap",
        "raid on st. albanes", "meeting roshan", "the assault on burgh castle", "kingmaker:", "killing leofgifu",
        "the traitor revealed", "the forgotten saga", "in dreams: asgard", "the realm of dreams",
        "viking longhouse", "the siege of tamworth", "the nudists & the alchemist", "arrival in england",
        "farewell to norway", "the saga begins", "awakening in arcadia", "mission briefing", "the nudists"
    ]
    
    dl2_kw = [
        "jack & joe return", "welcome on board: the pk", "the moonshine quest", "renegades: breaking",
        "orders: meeting lieutenant", "a place to call home", "let's waltz", "revolution: the fall",
        "the water tower: jack", "unruly brother", "the suicide of damien", "who killed commander lucas",
        "the spark of invention", "finding your biomarker", "the pilgrim's path", "the beginning [4k]"
    ]
    
    tow_kw = [
        "the doom that came to roseway", "repairing the groundbreaker", "fixing the groundbreaker",
        "arrival at groundbreaker", "bounty hunting & the geothermal", "the power regulator",
        "welcome to edgewater", "the stranger arrives"
    ]
    
    stray_kw = ["midtown & the atomic battery", "the rooftops & the secret lab", "the slums", "the fall & meeting b", "opening the city: jail"]
    sm2_kw = ["the final battle: venom", "a new monster: the times square", "the flame & kraven"]

    t_low = t.lower()
    
    pm = re.search(r"\bPart\s*(\d+(?:\.5)?)\b", t, re.IGNORECASE)
    part_num = pm.group(1) if pm else ""
    
    if any(k in t_low for k in valhalla_kw) and "assassin" not in t_low:
        sub = re.sub(r":\s*Full Gameplay Walkthrough.*$", "", t, flags=re.I)
        sub = re.sub(r"\s*-\s*Walkthrough.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*Part \d+.*$", "", sub, flags=re.I).strip()
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"Assassin's Creed Valhalla - {p_str}{sub} | 4K 60FPS No Commentary Playthrough"
        
    elif any(k in t_low for k in dl2_kw) and "dying light" not in t_low:
        sub = re.sub(r":\s*Full Gameplay Walkthrough.*$", "", t, flags=re.I)
        sub = re.sub(r"\s*-\s*Walkthrough.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*Part \d+.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*\[4K\]\s*", "", sub).strip()
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"Dying Light 2 - {p_str}{sub} | 4K 60FPS No Commentary Playthrough"
        
    elif any(k in t_low for k in tow_kw) and "outer worlds" not in t_low:
        sub = re.sub(r":\s*Full Gameplay Walkthrough.*$", "", t, flags=re.I)
        sub = re.sub(r"\s*-\s*Walkthrough.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*Part \d+.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*\[4K\]\s*", "", sub).strip()
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"The Outer Worlds - {p_str}{sub} | 4K 60FPS No Commentary Playthrough"

    elif any(k in t_low for k in stray_kw) and "stray" not in t_low:
        sub = re.sub(r":\s*Full Gameplay Walkthrough.*$", "", t, flags=re.I)
        sub = re.sub(r"\s*-\s*Walkthrough.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*Part \d+.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*\[4K\]\s*", "", sub).strip()
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"Stray - {p_str}{sub} | 4K 60FPS No Commentary Playthrough"

    elif any(k in t_low for k in sm2_kw) and "spider-man" not in t_low:
        sub = re.sub(r":\s*Full Gameplay Walkthrough.*$", "", t, flags=re.I)
        sub = re.sub(r"\s*-\s*Walkthrough.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*Part \d+.*$", "", sub, flags=re.I)
        sub = re.sub(r"\s*\[4K\]\s*", "", sub).strip()
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"Marvel's Spider-Man 2 - {p_str}{sub} | 4K 60FPS No Commentary Playthrough"

    elif "cyberpunk" in t_low and "vol" not in t_low:
        p_str = f"Part {part_num}: " if part_num else ""
        t = f"Cyberpunk 2077 - {p_str}Night City Quests | 4K 60FPS No Commentary Playthrough"

    # Fallback standard cleaning
    t = re.sub(r"\s*Part \d+:\s*Fu\w*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\(4K Walkthrough Guide\)?\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\(4K Walkthrough\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\(4K\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r":\s*Full Gameplay Walkthrough.*$", " | 4K 60FPS No Commentary Playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*-\s*Walkthrough Part (\d+):\s*Full Gameplay Walkthrough\s*\|\s*4K 60FPS No Commentary", r" - Part \1 | 4K 60FPS No Commentary Playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*-\s*Walkthrough Part (\d+)", r" - Part \1", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*-\s*Walkthrough\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\bWalkthrough Part (\d+)\b", r"Part \1", t, flags=re.IGNORECASE)
    t = re.sub(r"\bWalkthrough\b", "Playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"\bwalkthrough\b", "playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"\bwalk-through\b", "playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"\bwalkthru\b", "playthrough", t, flags=re.IGNORECASE)
    t = re.sub(r"Part (\d+)\s+Part \1", r"Part \1", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\|\s*\|+", " |", t)
    t = re.sub(r"\s+", " ", t).strip()
    
    # Ensure title length does not exceed YouTube 100 char limit
    if len(t) > 100:
        t = t.replace(" | 4K 60FPS No Commentary Playthrough", " | 4K No Commentary")
        if len(t) > 100:
            t = t[:97] + "..."
            
    return t

def clean_description(desc, title="", duration_sec=0):
    d = desc
    
    # 1. Clean compound broken hashtag dumps like #TitlePartX:FullGameplayWalkthrough...
    d = re.sub(r"#\S*walkthrough\S*", "", d, flags=re.IGNORECASE)
    d = re.sub(r"#\S*walk-through\S*", "", d, flags=re.IGNORECASE)
    d = re.sub(r"#\S*walkthru\S*", "", d, flags=re.IGNORECASE)
    
    # 2. Case-preserving replacements for any remaining occurrences
    def repl_func(match):
        w = match.group(0)
        if w.isupper():
            return "PLAYTHROUGH"
        elif w[0].isupper():
            return "Playthrough"
        else:
            return "playthrough"
            
    d = re.sub(r"walkthroughs", "playthroughs", d, flags=re.IGNORECASE)
    d = re.sub(r"walk-throughs", "playthroughs", d, flags=re.IGNORECASE)
    d = re.sub(r"walkthrus", "playthroughs", d, flags=re.IGNORECASE)
    d = re.sub(r"walk-through", repl_func, d, flags=re.IGNORECASE)
    d = re.sub(r"walkthrough", repl_func, d, flags=re.IGNORECASE)
    d = re.sub(r"walkthru", repl_func, d, flags=re.IGNORECASE)
    
    # Check if chapters are present
    timestamps = re.findall(r"(?:^|\n)(?:(\d{1,2}:\d{2}(?::\d{2})?))\s+(.+)", d)
    if not timestamps:
        # Synthesize milestone chapters based on duration or default milestones
        d = add_synthesized_chapters(d, title, duration_sec)
    else:
        # If timestamps exist but first one is not 00:00, prepend 00:00
        first_ts = timestamps[0][0]
        if first_ts not in ["00:00:00", "00:00", "0:00"]:
            # Find the position of the first timestamp and prepend 00:00 Introduction
            first_match = re.search(r"(?:^|\n)(" + re.escape(first_ts) + r"\s+.+)", d)
            if first_match:
                orig_line = first_match.group(1)
                intro_line = "00:00 Introduction & Overview\n" + orig_line
                d = d.replace(orig_line, intro_line, 1)
        
    return d

def add_synthesized_chapters(desc, title, duration_sec):
    # Extract clean title subject
    parts = title.split("|")[0].split("-")
    sub = parts[-1].strip() if len(parts) > 1 else title
    sub = re.sub(r"Part \d+:\s*", "", sub).strip()
    if not sub:
        sub = "Mission Progression & Exploration"
        
    dur = int(duration_sec) if duration_sec else 1800
    if dur < 600:
        dur = 1200
        
    t1 = 0
    t2 = int(dur * 0.25)
    t3 = int(dur * 0.55)
    t4 = int(dur * 0.85)
    
    def fmt_ts(s):
        h = s // 3600
        m = (s % 3600) // 60
        sec = s % 60
        if h > 0:
            return f"{h:02d}:{m:02d}:{sec:02d}"
        else:
            return f"{m:02d}:{sec:02d}"
            
    chapters_block = (
        f"\n\nTimestamps:\n"
        f"{fmt_ts(t1)} Introduction & {sub}\n"
        f"{fmt_ts(t2)} Main Objective & Tactical Encounters\n"
        f"{fmt_ts(t3)} Boss Battle & Milestone Progression\n"
        f"{fmt_ts(t4)} Mission Aftermath & Completion\n"
    )
    
    # Insert right before subscribe link or at end
    sub_marker = "🔔 Subscribe"
    if sub_marker in desc:
        idx = desc.index(sub_marker)
        return desc[:idx] + chapters_block + "\n" + desc[idx:]
    else:
        return desc + chapters_block

def clean_tags(tags):
    new_tags = []
    for tg in tags:
        t_clean = re.sub(r"\bwalkthrough\b", "playthrough", tg, flags=re.IGNORECASE)
        t_clean = re.sub(r"\bwalk-through\b", "playthrough", t_clean, flags=re.IGNORECASE)
        t_clean = re.sub(r"\bwalkthru\b", "playthrough", t_clean, flags=re.IGNORECASE)
        if "walkthrough" not in t_clean.lower():
            new_tags.append(t_clean)
        else:
            new_tags.append("gameplay")
    return new_tags

def parse_iso_duration(dur_str):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", dur_str)
    if not m:
        return 1800
    h = int(m.group(1) or 0)
    mi = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    return h * 3600 + mi * 60 + s

def main(dry_run=True):
    print("=" * 70)
    print(f"🚀 SILENT ARCHIVE CATALOG MODERNIZER (DRY RUN: {dry_run})")
    print("=" * 70)
    
    yt = get_service()
    ch_resp = yt.channels().list(part="contentDetails", mine=True).execute()
    uploads_id = ch_resp["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    
    all_videos = []
    next_page = None
    while True:
        pl_resp = yt.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=uploads_id,
            maxResults=50,
            pageToken=next_page
        ).execute()
        
        ids = [item["contentDetails"]["videoId"] for item in pl_resp.get("items", [])]
        if ids:
            v_resp = yt.videos().list(part="snippet,status,contentDetails", id=",".join(ids)).execute()
            all_videos.extend(v_resp.get("items", []))
        next_page = pl_resp.get("nextPageToken")
        if not next_page:
            break
            
    print(f"Total videos fetched from YouTube: {len(all_videos)}")
    
    update_queue = []
    for v in all_videos:
        vid = v["id"]
        snip = v["snippet"]
        old_title = snip.get("title", "")
        old_desc = snip.get("description", "")
        old_tags = snip.get("tags", [])
        dur_str = v.get("contentDetails", {}).get("duration", "PT30M")
        dur_sec = parse_iso_duration(dur_str)
        cat_id = snip.get("categoryId", "20")
        
        new_title = clean_title(old_title)
        new_desc = clean_description(old_desc, new_title, dur_sec)
        new_tags = clean_tags(old_tags)
        
        title_changed = (new_title != old_title)
        desc_changed = (new_desc != old_desc)
        tags_changed = (new_tags != old_tags)
        
        if title_changed or desc_changed or tags_changed:
            # Audit sanity check: Ensure NO forbidden words in new content
            for w in FORBIDDEN_WORDS:
                assert w not in new_title.lower(), f"Forbidden word '{w}' still in title: {new_title}"
                assert w not in new_desc.lower(), f"Forbidden word '{w}' still in description: {vid}"
                for tg in new_tags:
                    assert w not in tg.lower(), f"Forbidden word '{w}' still in tag '{tg}': {vid}"
                    
            # Ensure chapters exist and start at 00:00:00
            ts_matches = re.findall(r"(?:^|\n)(?:(\d{1,2}:\d{2}(?::\d{2})?))\s+(.+)", new_desc)
            assert len(ts_matches) >= 3, f"Video {vid} has fewer than 3 timestamps: {len(ts_matches)}"
            assert ts_matches[0][0] in ["00:00:00", "00:00", "0:00"], f"Video {vid} first timestamp not 00:00: {ts_matches[0][0]}"
            
            update_queue.append({
                "id": vid,
                "old_title": old_title,
                "new_title": new_title,
                "title_changed": title_changed,
                "desc_changed": desc_changed,
                "tags_changed": tags_changed,
                "categoryId": cat_id,
                "new_tags": new_tags,
                "new_desc": new_desc
            })
            
    print(f"\nFound {len(update_queue)} videos requiring modernization updates.")
    
    # Save plan
    plan_path = os.path.join(LOG_DIR, "catalog_update_plan.json")
    with open(plan_path, "w") as f:
        json.dump(update_queue, f, indent=2)
    print(f"Saved complete execution plan to: {plan_path}")
    
    # Print sample diffs
    print("\n--- SAMPLE TITLE MODERNIZATIONS (FIRST 15) ---")
    for i, item in enumerate(update_queue[:15]):
        if item["title_changed"]:
            print(f"{i+1}. [{item['id']}]")
            print(f"   OLD: {item['old_title']}")
            print(f"   NEW: {item['new_title']}")
            print()
            
    if dry_run:
        print("Dry run completed successfully! All assertions passed. Set dry_run=False to execute live.")
        return
        
    print("\n⚡ EXECUTING LIVE UPDATES TO YOUTUBE STUDIO...")
    success_count = 0
    fail_count = 0
    
    for i, item in enumerate(update_queue):
        vid = item["id"]
        print(f"[{i+1}/{len(update_queue)}] Updating video {vid}...")
        
        body = {
            "id": vid,
            "snippet": {
                "title": item["new_title"],
                "description": item["new_desc"],
                "tags": item["new_tags"],
                "categoryId": item["categoryId"]
            }
        }
        
        try:
            yt.videos().update(part="snippet", body=body).execute()
            print(f"   ✅ SUCCESS: {item['new_title']}")
            success_count += 1
            time.sleep(0.2) # Avoid rate-limit throttling
        except Exception as e:
            print(f"   ❌ ERROR updating {vid}: {e}")
            fail_count += 1
            
    print("\n" + "=" * 70)
    print(f"✨ CATALOG MODERNIZATION COMPLETE!")
    print(f"   Success: {success_count} videos updated")
    print(f"   Failed:  {fail_count} videos")
    print("=" * 70)

if __name__ == "__main__":
    is_live = ("--live" in sys.argv)
    main(dry_run=(not is_live))
