#!/usr/bin/env python3
"""
process_afk_batch_21_22.py
Processes today's new AFK Journey intake:
- Part 21: AFK (9:21) part 1.MP4 -> AFK part 21 (9:21:26).MP4 (Dream Realm & Hero Karma)
- Part 22: AFK (9:21) part 2.MP4 -> AFK part 22 (9:21:26).MP4 (Shipwreck Deck & Stage 804)

Generates:
- Formatted descriptions with chapters
- WebVTT subtitles
- Upload queue packages
- Preflight gatekeeper validation
"""

import os
import sys
import json
import shutil
from audit_gatekeeper import PreflightAuditGatekeeper

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
UNPROCESSED_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed/AFK_Journey")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

os.makedirs(PROCESSED_DIR, exist_ok=True)
os.makedirs(QUEUE_DIR, exist_ok=True)

BATCH = [
    {
        "part_num": 21,
        "src_file": "AFK (9:21) part 1.MP4",
        "archive_file": "AFK part 21 (9:21:26).MP4",
        "subtitle": "Dream Realm & Hero Karma",
        "title": "AFK Journey - Part 21: Dream Realm & Hero Karma | Native Mobile 120FPS No Commentary",
        "thumb_file": "thumbnails/thumb_Afk_Journey_Part_21.jpg",
        "chapters_json": "chapters_part21.json",
        "scheduled_iso": "2026-09-28T18:00:00Z", # Mon Sep 28 @ 2:00 PM EDT
        "creation_date": "9/21/26",
    },
    {
        "part_num": 22,
        "src_file": "AFK (9:21) part 2.MP4",
        "archive_file": "AFK part 22 (9:21:26).MP4",
        "subtitle": "Shipwreck Deck & Stage 804",
        "title": "AFK Journey - Part 22: Shipwreck Deck & Stage 804 | Native Mobile 120FPS No Commentary",
        "thumb_file": "thumbnails/thumb_Afk_Journey_Part_22.jpg",
        "chapters_json": "chapters_part22.json",
        "scheduled_iso": "2026-09-29T18:00:00Z", # Tue Sep 29 @ 2:00 PM EDT
        "creation_date": "9/21/26",
    }
]

def make_vtt(part_num, chapters, out_path):
    with open(out_path, "w") as f:
        f.write("WEBVTT\n\n")
        for i, c in enumerate(chapters):
            parts = c.split(" - ", 1)
            ts = parts[0].strip()
            desc = parts[1].strip() if len(parts) > 1 else f"Chapter {i+1}"
            
            ts_parts = ts.split(":")
            if len(ts_parts) == 2:
                start_vtt = f"00:{ts_parts[0]}:{ts_parts[1]}.000"
            else:
                start_vtt = f"{ts_parts[0]}:{ts_parts[1]}:{ts_parts[2]}.000"
            
            f.write(f"{i+1}\n{start_vtt} --> {start_vtt}\n{desc}\n\n")

def process_batch():
    for item in BATCH:
        p_num = item["part_num"]
        src = os.path.join(UNPROCESSED_DIR, item["src_file"])
        dest = os.path.join(PROCESSED_DIR, item["archive_file"])
        
        if os.path.exists(src) and not os.path.exists(dest):
            print(f"📦 Moving {item['src_file']} -> {item['archive_file']}...")
            shutil.move(src, dest)
            print(f"✅ Moved to: {dest}")
        elif os.path.exists(dest):
            print(f"ℹ️ Archived file already present: {dest}")
            
        # Load chapters
        ch_path = os.path.join(BASE_DIR, item["chapters_json"])
        chapters = json.load(open(ch_path))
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
        thumb_abs = os.path.join(BASE_DIR, item["thumb_file"])
        pkg = {
            "video_file": dest,
            "video_path": dest,
            "game_title": "AFK Journey",
            "part_num": p_num,
            "title": item["title"],
            "description": description,
            "tags": [
                "AFK Journey",
                "AFK Journey Gameplay",
                "Native Mobile 120FPS",
                "No Commentary Playthrough",
                "F2P Strategy",
                "Esperia World",
                f"Part {p_num}"
            ],
            "category_id": "20",
            "privacy_status": "private",
            "scheduled_time": item["scheduled_iso"],
            "scheduled_iso": item["scheduled_iso"],
            "scheduled_date": item["scheduled_iso"].split("T")[0],
            "playlist_id": "PLfbXkLd7HSzY",
            "thumbnail_file": thumb_abs,
            "thumbnail_path": thumb_abs,
            "subtitles_file": vtt_path,
            "subtitle_path": vtt_path,
            "status": "ready_for_upload"
        }
        
        pkg_path = os.path.join(QUEUE_DIR, f"package_AFK_Journey_Part_{p_num}.json")
        with open(pkg_path, "w") as f:
            json.dump(pkg, f, indent=2)
        print(f"📦 Upload package created: {os.path.basename(pkg_path)}")
        
        # Run Preflight Gatekeeper Audit
        auditor = PreflightAuditGatekeeper(pkg, base_dir=BASE_DIR)
        audit_res = auditor.run_full_audit()
        print(f"🔎 Audit for Part {p_num}: Passed={audit_res['passed']} | Critical={len(audit_res['critical_failures'])} | Warnings={len(audit_res['warnings'])}")
        for crit in audit_res["critical_failures"]:
            print(f"   ❌ {crit}")
        assert audit_res["passed"], f"Part {p_num} failed preflight gatekeeper audit!"
        print(f"✅ Gatekeeper checks verified for Part {p_num} (0% forbidden terms)!\n")

if __name__ == "__main__":
    process_batch()
