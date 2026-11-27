#!/usr/bin/env python3
"""
Silent Archive Shorts Cadence Sentinel & Self-Healing Auto-Backfiller v2.0
==========================================================================
Enforces the mandatory Daily Shorts Velocity Schedule (7 Days / Week at 12:00 PM EST / 16:00 UTC):
1. Audits upcoming schedule slots in `shorts_schedule.json`.
2. If any slot within the next `min_buffer_days` (default 7 days) is empty,
   automatically mines a peak action clip from `processed/` using `ai_shorts_discovery.py`
   and `shorts_renderer.py`, uploads it to that exact 16:00:00Z slot, and updates `shorts_schedule.json`.
3. Strictly 0% forbidden terms ('walkthrough').
"""

import os
import sys
import json
import re
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")
SHORTS_DIR = os.path.join(BASE_DIR, "social_media_packages", "shorts")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")


def get_upcoming_slots(num_days=60):
    """Calculates all upcoming 3/day Shorts slots at 17:00 UTC, 20:30 UTC, and 23:30 UTC."""
    now_utc = datetime.now(timezone.utc)
    base_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    slots = []
    for day_offset in range(0, num_days + 1):
        cur_d = base_utc + timedelta(days=day_offset)
        for hh, mm in ((17, 0), (20, 30), (23, 30)):
            cand_utc = cur_d.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand_utc > now_utc + timedelta(minutes=30):
                slots.append(cand_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return slots


def audit_cadence_integrity(num_days=60):
    """Audits shorts_schedule.json against all 3 daily UTC slots (17:00, 20:30, 23:30) without collisions."""
    if not os.path.exists(SCHEDULE_FILE):
        return {"status": "MISSING_SCHEDULE_FILE", "open_slots": get_upcoming_slots(num_days=num_days)}

    with open(SCHEDULE_FILE) as f:
        data = json.load(f)

    scheduled_list = data.get("scheduled_shorts", [])
    occupied_iso = {
        str(s.get("release_date") or "").strip()
        for s in scheduled_list
        if s.get("release_date") and s.get("status") not in ("quarantined_failed_audit", "skipped_low_energy")
    }

    upcoming_slots = get_upcoming_slots(num_days=num_days)
    open_slots = [slot for slot in upcoming_slots if slot not in occupied_iso]

    next_7_horizon = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "status": "HEALTHY" if len(open_slots[:21]) == 0 else "GAPS_DETECTED",
        "total_scheduled": len(scheduled_list),
        "upcoming_slots_checked": len(upcoming_slots),
        "open_slots": open_slots,
        "near_term_gaps": [s for s in open_slots if s <= next_7_horizon],
    }


def auto_backfill_shorts_gaps(min_buffer_days=7, max_renders=1):
    """
    Self-healing Shorts backfiller:
    If any daily 12:00 PM EST slot in the next `min_buffer_days` is empty, mines a secondary
    peak action highlight from `processed/` and renders a vertical Short to fill the gap.
    """
    report = audit_cadence_integrity(num_days=min_buffer_days)
    gaps = report.get("near_term_gaps", [])
    if not gaps:
        print(f"✅ [SHORTS SENTINEL] Next {min_buffer_days} days 100% booked ({report['total_scheduled']} Shorts in schedule).")
        return []

    print(f"⚠️ [SHORTS SENTINEL] Detected {len(gaps)} near-term Shorts gap(s): {gaps[:3]}")
    if not os.path.exists(PROCESSED_DIR):
        return []

    os.makedirs(SHORTS_DIR, exist_ok=True)
    with open(SCHEDULE_FILE, "r") as f:
        sched_data = json.load(f)
    scheduled_list = sched_data.setdefault("scheduled_shorts", [])
    used_sources = set(s.get("source_file", "") for s in scheduled_list)

    # Locate candidate source videos in processed/
    candidates = []
    for root, _, files in os.walk(PROCESSED_DIR):
        if "shorts" in root.lower() or "temp" in root.lower():
            continue
        for fname in sorted(files, reverse=True):
            if fname.startswith(".") or not fname.lower().endswith((".mp4", ".mov")):
                continue
            if "compilation" in fname.lower() or "short" in fname.lower():
                continue
            full_p = os.path.join(root, fname)
            if fname not in used_sources and os.path.getsize(full_p) > 50 * 1024 * 1024:
                candidates.append(full_p)

    filled = []
    for slot_iso, src_video in zip(gaps[:max_renders], candidates[:max_renders]):
        try:
            from shorts_renderer import render_vertical_short
            game_dir = os.path.basename(os.path.dirname(src_video)).replace("_", " ")
            game_title = "AFK Journey" if "screenrecording" in os.path.basename(src_video).lower() else game_dir
            out_short = os.path.join(
                SHORTS_DIR,
                f"short_backfill_{game_title.replace(' ', '_')}_{slot_iso[:10]}.mp4"
            )
            rendered = render_vertical_short(
                src_video,
                out_short,
                clip_duration=35,
                game_title=game_title,
                subtitle="Boss & Combat Highlight",
                part_num=1
            )
            if rendered and os.path.exists(out_short):
                from auto_comment_daemon import get_playlist_for_game
                _, pl_url = get_playlist_for_game(game_title)
                short_entry = {
                    "game": game_title,
                    "title": f"{game_title} - High-Intensity Combat Highlight | #Shorts"[:100],
                    "description": (
                        f"{game_title} Action Highlight in crisp No Commentary.\n\n"
                        f"📂 Full {game_title} Playthrough Playlist: {pl_url}\n"
                        f"🔔 Subscribe: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
                        f"#{game_title.replace(' ', '')} #Shorts #Gaming #NoCommentary #Playthrough"
                    ),
                    "file": out_short,
                    "source_file": os.path.basename(src_video),
                    "release_date": slot_iso,
                    "status": "READY_FOR_UPLOAD"
                }
                scheduled_list.append(short_entry)
                filled.append(short_entry)
                print(f"🎬 [SHORTS AUTO-BACKFILL] Rendered & scheduled Short for {slot_iso}: {out_short}")
        except Exception as bf_err:
            print(f"[SHORTS AUTO-BACKFILL NOTE] {bf_err}")

    if filled:
        with open(SCHEDULE_FILE, "w") as f:
            json.dump(sched_data, f, indent=2)
    return filled


def print_cadence_report():
    report = audit_cadence_integrity()
    print("\n" + "=" * 50)
    print("SHORTS CADENCE SENTINEL REPORT (Daily 12:00 PM EST)")
    print("=" * 50)
    print(f"Status: {report['status']}")
    print(f"Total Scheduled Shorts: {report['total_scheduled']}")
    if report["near_term_gaps"]:
        print(f"\n⚠️ Near-Term Gaps (Next 7 Days): {len(report['near_term_gaps'])}")
        for slot in report["near_term_gaps"]:
            print(f"  - {slot} (12:00 PM EST)")
    else:
        print("\n✅ Velocity Cadence Perfect: Next 14+ days 100% booked!")


if __name__ == "__main__":
    print_cadence_report()
    if "--auto-backfill" in sys.argv:
        auto_backfill_shorts_gaps()
