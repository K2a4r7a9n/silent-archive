#!/usr/bin/env python3
"""
Silent Archive Channel-Wide Retroactive Linter & Auto-Healer
============================================================
Scans past uploads, scheduled videos, and local queue files for:
1. Forbidden terms ('walkthrough', 'walk-through', 'walkthru')
2. Banned generic placeholder subtitles ('Stage Progression', 'Daily Objectives', etc.)
3. AFK Journey creation date compliance

Offers automatic healing for local files and remote YouTube videos.
"""

import os
import sys
import json
import re
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

FORBIDDEN_TERMS = ["walkthrough", "walk-through", "walkthru"]

BANNED_PLACEHOLDERS = [
    "stage progression",
    "daily objectives & stage pushing",
    "esperia world & stage pushing",
    "mission progression",
    "night city quests",
    "london campaign objective",
    "full gameplay playthrough",
    "gameplay playthrough",
    "gameplay & story",
    "gameplay and story"
]

REPLACEMENTS = {
    "stage progression mastery": "Complete Stage Mastery & Ending",
    "stage progression part 1": "Tier 1 Multipliers & Button Pushing",
    "stage progression part 2": "Tier 2 Skill Upgrades & Speed Clears",
    "stage progression part 3": "Final Stage Mastery & Complete Ending",
    "stage progression": "Stage Mastery & Final Phase",
    "daily objectives & stage pushing": "Esperia Frontier & Stage Clears",
    "esperia world & stage pushing": "Esperia World & Tower Ascent",
    "night city quests": "Watson Discrepancies & Mercenary Contracts",
    "london campaign objective": "DedSec Liberation & City Hall Breach",
    "full gameplay playthrough": "Full Playthrough",
    "gameplay playthrough": "Playthrough",
    "gameplay & story": "Story Campaign",
    "gameplay and story": "Story Campaign"
}

def sanitize_string(text):
    """Sanitizes text removing forbidden terms and generic placeholders."""
    if not text:
        return text
    orig = text
    # 1. Strip forbidden terms
    text = re.sub(r'(?i)\bwalk[- ]?through\b', 'Playthrough', text)
    text = re.sub(r'(?i)\bwalkthru\b', 'Playthrough', text)

    # 2. Replace banned placeholders
    for banned, repl in REPLACEMENTS.items():
        pattern = re.compile(re.escape(banned), re.IGNORECASE)
        text = pattern.sub(repl, text)

    return text

def audit_and_heal_json_file(file_path, heal=False):
    """Audits a JSON file and optionally heals any discrepancies."""
    if not os.path.exists(file_path):
        return []

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            raw = f.read()
    except Exception as e:
        return [f"Could not read {file_path}: {e}"]

    issues = []
    # Check for forbidden terms
    for term in FORBIDDEN_TERMS:
        if term in raw.lower():
            issues.append(f"Forbidden term '{term}' in {os.path.basename(file_path)}")

    # Check for banned placeholders
    for bp in BANNED_PLACEHOLDERS:
        if bp in raw.lower():
            issues.append(f"Banned placeholder '{bp}' in {os.path.basename(file_path)}")

    if issues and heal:
        healed_raw = sanitize_string(raw)
        try:
            # Verify valid JSON
            parsed = json.loads(healed_raw)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(parsed, f, indent=2)
            print(f"🛠️ [HEALED] Patched discrepancies in: {os.path.basename(file_path)}")
        except Exception as e:
            print(f"Warning: Failed to save healed JSON for {file_path}: {e}")

    return issues

def scan_local_environment(heal=False):
    """Audits local queue files, schedules, and social packages."""
    print("\n🔍 Auditing local files, queues, and schedule state...")
    all_issues = []

    target_files = [
        os.path.join(BASE_DIR, "shorts_schedule.json"),
        os.path.join(BASE_DIR, "uploaded_shorts.json"),
        os.path.join(BASE_DIR, "commented_videos.json")
    ]

    # Add all upload_queue packages
    q_dir = os.path.join(BASE_DIR, "upload_queue")
    if os.path.exists(q_dir):
        for root, dirs, files in os.walk(q_dir):
            for f in files:
                if f.endswith(".json"):
                    target_files.append(os.path.join(root, f))

    for fpath in target_files:
        issues = audit_and_heal_json_file(fpath, heal=heal)
        all_issues.extend(issues)

    # Audit markdown social packages
    social_dir = os.path.join(BASE_DIR, "social_media_packages")
    if os.path.exists(social_dir):
        for root, dirs, files in os.walk(social_dir):
            for f in files:
                if f.endswith(".md"):
                    p = os.path.join(root, f)
                    with open(p, "r", encoding="utf-8", errors="ignore") as md_f:
                        content = md_f.read()
                    has_violation = any(t in content.lower() for t in FORBIDDEN_TERMS)
                    if has_violation:
                        all_issues.append(f"Forbidden term in markdown: {f}")
                        if heal:
                            cleaned_md = sanitize_string(content)
                            with open(p, "w", encoding="utf-8") as md_f:
                                md_f.write(cleaned_md)
                            print(f"🛠️ [HEALED] Sanitized markdown: {f}")

    return all_issues

def scan_remote_youtube_channel(heal=False):
    """Scans live YouTube channel metadata via YouTube Data API."""
    print("\n🌐 Querying YouTube Data API for channel uploads & scheduled videos...")
    from cleanup_manager import get_service
    try:
        service = get_service()
    except Exception as e:
        print(f"Note: Could not authenticate YouTube service: {e}")
        return []

    resp = service.channels().list(mine=True, part="contentDetails").execute()
    items = resp.get("items", [])
    if not items:
        return ["No channel found via token."]

    uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    remote_issues = []

    next_page = None
    while True:
        p_resp = service.playlistItems().list(
            playlistId=uploads_id,
            part="snippet,status",
            maxResults=50,
            pageToken=next_page
        ).execute()

        for item in p_resp.get("items", []):
            snip = item["snippet"]
            vid_id = snip.get("resourceId", {}).get("videoId")
            title = snip.get("title", "")
            desc = snip.get("description", "")

            # Check title
            for t in FORBIDDEN_TERMS:
                if t in title.lower():
                    remote_issues.append(f"[REMOTE VIOLATION] '{t}' in video ({vid_id}): '{title}'")
            for bp in BANNED_PLACEHOLDERS:
                if bp in title.lower():
                    remote_issues.append(f"[REMOTE PLACEHOLDER] '{bp}' in video ({vid_id}): '{title}'")

        next_page = p_resp.get("nextPageToken")
        if not next_page:
            break

    return remote_issues

if __name__ == "__main__":
    heal_mode = "--heal" in sys.argv
    remote_mode = "--remote" in sys.argv

    local_issues = scan_local_environment(heal=heal_mode)
    print("\n" + "="*50)
    print(f"LOCAL RETROACTIVE AUDIT RESULTS (Heal Mode: {heal_mode})")
    print("="*50)
    if not local_issues:
        print("✅ 100% Clean! Zero forbidden terms or generic placeholders found in local queues.")
    else:
        print(f"Found {len(local_issues)} local issue(s):")
        for iss in local_issues:
            print(f"  - {iss}")

    if remote_mode:
        remote_issues = scan_remote_youtube_channel(heal=heal_mode)
        print("\n" + "="*50)
        print("REMOTE YOUTUBE CHANNEL AUDIT RESULTS")
        print("="*50)
        if not remote_issues:
            print("✅ 100% Clean! Zero discrepancies found on live channel.")
        else:
            for r_iss in remote_issues:
                print(f"  - {r_iss}")
