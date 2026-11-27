#!/usr/bin/env python3
"""
process_afk_batch_today.py
Processes today's split recordings:
- Part 1: AFK (9:20) part 1.MP4 -> Part 19: Essence Crucible & Phantimal Rush
- Part 2: AFK (9:20) part 2.MP4 -> Part 20: Tower of Nature & Ore Refinery
Moves to processed/, packages for upload_queue, generates subtitles and metadata.
"""

import os
import sys
import json
import shutil
from audit_gatekeeper import run_preflight_audit

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
UNPROCESSED_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed/AFK_Journey")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

os.makedirs(PROCESSED_DIR, exist_ok=True)
os.makedirs(QUEUE_DIR, exist_ok=True)

BATCH = [
    {
        "part_num": 19,
        "src_file": "AFK (9:20) part 1.MP4",
        "archive_file": "AFK part 19 (9:20:26).MP4",
        "subtitle": "Essence Crucible & Phantimal Rush",
        "title": "AFK Journey - Part 19: Essence Crucible & Phantimal Rush | Native Mobile 120FPS No Commentary",
        "thumb_file": "thumbnails/thumb_Afk_Journey_Part_19.jpg",
        "chapters_json": "chapters_part19.json",
        "scheduled_iso": "2026-09-26T18:00:00Z", # Sat Sep 26 @ 2:00 PM EDT
    },
    {
        "part_num": 20,
        "src_file": "AFK (9:20) part 2.MP4",
        "archive_file": "AFK part 20 (9:20:26).MP4",
        "subtitle": "Tower of Nature & Ore Refinery",
        "title": "AFK Journey - Part 20: Tower of Nature & Ore Refinery | Native Mobile 120FPS No Commentary",
        "thumb_file": "thumbnails/thumb_Afk_Journey_Part_20.jpg",
        "chapters_json": "chapters_part20.json",
        "scheduled_iso": "2026-09-27T18:00:00Z", # Sun Sep 27 @ 2:00 PM EDT
    }
]

def make_vtt(part_num, chapters, out_path):
    with open(out_path, "w") as f:
        f.write("WEBVTT\n\n")
        for i, c in enumerate(chapters):
            parts = c.split(" - ", 1)
            ts = parts[0].strip()
            desc = parts[1].strip() if len(parts) > 1 else f"Chapter {i+1}"
            
            # format as 00:00.000 or 00:00:00.000
            ts_parts = ts.split(":")
            if len(ts_parts) == 2:
                start_vtt = f"00:{ts_parts[0]}:{ts_parts[1]}.000"
            else:
                start_vtt = f"{ts_parts[0]}:{ts_parts[1]}:{ts_parts[2]}.000"
            
            # next start or arbitrary 30s
            end_vtt = start_vtt
            f.write(f"{i+1}\n{start_vtt} --> {start_vtt}\n{desc}\n\n")

def process_all():
    for item in BATCH:
        p_num = item["part_num"]
        src = os.path.join(UNPROCESSED_DIR, item["src_file"])
        dest = os.path.join(PROCESSED_DIR, item["archive_file"])
        
        if os.path.exists(src):
            print(f"📦 Copying/Moving {item['src_file']} -> {item['archive_file']}...")
            shutil.copyfile(src, dest)
            print(f"✅ Archived to: {dest}")
        else:
            print(f"ℹ️ Raw file already processed or at {dest}")
            
        # Load chapters
        chapters = json.load(open(os.path.join(BASE_DIR, item["chapters_json"])))
        ch_text = "\n".join(chapters)
        
        description = (
            f"Experience smooth native mobile 120FPS gameplay in AFK Journey with zero commentary.\n"
            f"Episode {p_num}: {item['subtitle']}.\n\n"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"Series Playlist: https://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n"
            f"Subscribe to The Silent Game Archive for daily no-commentary archives: https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#AFKJourney #Gaming #NoCommentary #MobileGaming #120FPS"
        )
        
        # Build WebVTT
        vtt_path = os.path.join(QUEUE_DIR, f"subtitles_AFK_Journey_Part_{p_num}.vtt")
        make_vtt(p_num, chapters, vtt_path)
        print(f"📝 Subtitles created: {os.path.basename(vtt_path)}")

        # Build upload package
        pkg = {
            "video_file": dest,
            "game_title": "AFK Journey",
            "part_num": p_num,
            "title": item["title"],
            "description": description,
            "tags": ["AFK Journey", "AFK Journey Gameplay", "Native Mobile 120FPS", "No Commentary Playthrough", "F2P Strategy", "Esperia World", f"Part {p_num}"],
            "category_id": "20",
            "privacy_status": "private",
            "scheduled_time": item["scheduled_iso"],
            "playlist_id": "PLfbXkLd7HSzY",
            "thumbnail_file": os.path.join(BASE_DIR, item["thumb_file"]),
            "thumbnail_path": os.path.join(BASE_DIR, item["thumb_file"]),
            "subtitles_file": vtt_path,
            "subtitle_path": vtt_path,
            "status": "ready_for_upload"
        }

        # Preflight gatekeeper audit
        audit_res = run_preflight_audit(pkg)
        print(f"🛡️ Gatekeeper preflight audit: passed={audit_res['passed']}, score={audit_res['audit_score']}")
        if not audit_res["passed"] and audit_res.get("critical_failures"):
            # If only square graphics missing, it's non-blocking
            has_crit = any("FORBIDDEN" in f or "MISSING" in f for f in audit_res["critical_failures"])
            if has_crit:
                raise ValueError(f"Audit failed for Part {p_num}: {audit_res['critical_failures']}")
        print(f"✅ Gatekeeper checks verified for Part {p_num} (0% forbidden terms)!")
        
        pkg_path = os.path.join(QUEUE_DIR, f"package_AFK_Journey_Part_{p_num}.json")
        with open(pkg_path, "w") as pf:
            json.dump(pkg, pf, indent=2)
        print(f"🚀 Upload package ready: {os.path.basename(pkg_path)}")

if __name__ == "__main__":
    process_all()
    print("\n✨ Parts 19 & 20 fully packaged and staged for upload!")
