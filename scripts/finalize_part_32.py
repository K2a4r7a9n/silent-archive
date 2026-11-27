#!/usr/bin/env python3
import os
import sys
import json
from datetime import datetime, timezone, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

pkg_path = os.path.join(BASE_DIR, "upload_queue/package_AFK_Journey_Part_32.json")
with open(pkg_path) as f:
    pkg = json.load(f)

# 1. Update package
pkg["title"] = "AFK Journey - Part 32: Talking Root Boss & Dream Hunt (SEP 28) | Native Mobile 120FPS No Commentary"
pkg["description"] = pkg["description"].replace("Episode 32: Game Start: AFK Journey.", "Episode 32: Talking Root Boss & Dream Hunt (Recorded September 28, 2026).")
pkg["status"] = "uploaded"
pkg["youtube_video_id"] = "FNUl-uREQes"
with open(pkg_path, "w") as f:
    json.dump(pkg, f, indent=2)
print("✅ Updated package_AFK_Journey_Part_32.json")

# 2. Update schedule_state.json
state_path = os.path.join(BASE_DIR, "schedule_state.json")
with open(state_path) as f:
    state = json.load(f)

items = state.get("scheduled_items", [])
# Remove duplicate if exists
items = [it for it in items if it.get("video_id") != "FNUl-uREQes"]
items.append({
    "game_title": "AFK Journey",
    "is_mobile": True,
    "publish_date": "2026-10-02",
    "publish_iso": "2026-10-02T18:00:00Z",
    "video_id": "FNUl-uREQes",
    "part": 32
})
state["scheduled_items"] = items
state.setdefault("series_counters", {})["AFK Journey"] = 33
with open(state_path, "w") as f:
    json.dump(state, f, indent=2)
print("✅ Updated schedule_state.json with Part 32!")

# 3. Generate Social Media Package
try:
    from social_media_generator import generate_social_media_package
    generate_social_media_package(pkg)
    print("✅ Created social media distribution package for Part 32!")
except Exception as e:
    print(f"⚠️ Social media package note: {e}")

# 4. Generate Autonomic 35s action Short for Part 32
try:
    from ai_shorts_discovery import render_ai_discovered_short
    dest_path = pkg["video_path"]
    print(f"⚡ Discovering climax action hook and rendering 35s Short for Part 32...")
    short_moment = render_ai_discovered_short(dest_path, "AFK Journey", 32)
    if short_moment and short_moment.get("output_file"):
        short_file = short_moment["output_file"]
        moment_title = short_moment.get("moment_title", "Elite Boss Battle")
        print(f"🎉 Autonomic Short rendered: {short_file} (Title: {moment_title})")

        # Add to shorts_schedule.json
        shorts_sched_file = os.path.join(BASE_DIR, "shorts_schedule.json")
        if os.path.exists(shorts_sched_file):
            with open(shorts_sched_file) as sf:
                sched_data = json.load(sf)
            from shorts_cadence_sentinel import audit_cadence_integrity
            cadence = audit_cadence_integrity()
            open_slots = cadence.get("open_slots", [])
            # Assign first open slot or Oct 11 12:00 PM EST (16:00 UTC)
            assigned_slot = open_slots[0] if open_slots else "2026-10-11T16:00:00Z"
            
            sched_data.setdefault("scheduled_shorts", []).append({
                "file": os.path.basename(short_file),
                "game": "AFK Journey",
                "part": 32,
                "title": f"AFK Journey - {moment_title} (SEP 28) | #Shorts",
                "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
                "desc": f"{moment_title}! Full 120FPS archive on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary #MobileGaming #120FPS",
                "release_date": assigned_slot,
                "status": "ready_for_upload",
                "quality_tier": "cinematic_action_hook_ebu_r128"
            })
            with open(shorts_sched_file, "w") as sf:
                json.dump(sched_data, sf, indent=2)
            print(f"✅ Short scheduled for: {assigned_slot}")
except Exception as e:
    print(f"⚠️ Short generation note: {e}")

# 5. Generate End Screen Blueprint
try:
    from endscreen_manager import generate_blueprint_for_video
    bp = generate_blueprint_for_video(
        video_id="FNUl-uREQes",
        title=pkg["title"],
        video_path=pkg["video_path"],
        playlist_id="PLfbXkLd7HSzY"
    )
    bp_file = os.path.join(BASE_DIR, "endscreen_blueprints.json")
    with open(bp_file) as bf:
        bp_data = json.load(bf)
    bp_data["blueprints"].append(bp)
    with open(bp_file, "w") as bf:
        json.dump(bp_data, bf, indent=2)
    print("✅ Created End Screen blueprint for Part 32!")
except Exception as e:
    print(f"⚠️ End screen blueprint note: {e}")
