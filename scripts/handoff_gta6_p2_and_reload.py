#!/opt/homebrew/opt/python@3.11/bin/python3.11
"""
One-shot safe handoff for Grand Theft Auto VI Part 2 -> Reload Watcher for Parts 3-4.
Waits until the currently running legacy watcher finishes Part 2 cleanly (IDLE heartbeat
and no active ffmpeg/music-shield child), stops LaunchAgent before Part 3 starts,
re-runs the upgraded transcript-grounded chapter/subtitle/description extractor on Part 2,
and bootstraps the reloaded LaunchAgent with all upgraded modules.
"""

import json
import os
import re
import subprocess
import sys
import time

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)

PLIST_PATH = os.path.expanduser("~/Library/LaunchAgents/com.silentarchive.folderwatcher.plist")
UID = str(os.getuid())
HEARTBEAT_PATH = os.path.join(BASE_DIR, "logs", "watcher_heartbeat.json")
PKG2_PATH = os.path.join(BASE_DIR, "upload_queue", "package_Grand_Theft_Auto_VI_Part_2.json")
VTT2_PATH = os.path.join(BASE_DIR, "upload_queue", "subtitles_Grand_Theft_Auto_VI_Part_2.vtt")
VIDEO2_PATH = os.path.join(BASE_DIR, "processed", "Grand_Theft_Auto_VI", "Grand_Theft_Auto_VI_part 2.mp4")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
LOG_PATH = os.path.join(BASE_DIR, "logs", "handoff_gta6_p2.log")


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def active_p2_subprocess() -> bool:
    res = subprocess.run(
        ["pgrep", "-f", "Grand_Theft_Auto_VI_part 2|\\.mastering_tmp_Grand_Theft_Auto_VI_part 2|\\.music_shield_tmp"],
        capture_output=True,
        text=True,
    )
    return bool(res.stdout.strip())


def bootout_watcher() -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{UID}", PLIST_PATH], capture_output=True, text=True)
    time.sleep(2.0)


def bootstrap_watcher() -> None:
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{UID}", PLIST_PATH], capture_output=True, text=True)
    if r.returncode != 0:
        log(f"bootstrap stderr: {r.stderr.strip()}")
    else:
        log("Reloaded com.silentarchive.folderwatcher cleanly via launchctl bootstrap.")


def wait_for_part2_boundary(timeout_sec: int = 2400) -> bool:
    start = time.time()
    # Wait until Part 2 package is written AND either watcher hits IDLE or 3s after gatekeeper fail
    while time.time() - start < timeout_sec:
        hb_status = ""
        hb_file = ""
        try:
            with open(HEARTBEAT_PATH, "r") as f:
                hb = json.load(f) or {}
            hb_status = str(hb.get("status") or "")
            hb_file = str(hb.get("current_file") or "")
        except Exception:
            pass

        pkg_ready = os.path.exists(PKG2_PATH)
        p2_done_marker = False
        if pkg_ready:
            try:
                with open(PKG2_PATH, "r") as f:
                    d2 = json.load(f) or {}
                p2_done_marker = bool(d2.get("audio_mastered") or d2.get("_last_gatekeeper_fail_epoch") or d2.get("status") == "uploaded")
            except Exception:
                pass

        if p2_done_marker and (hb_status == "IDLE" or "part 2" not in hb_file.lower()):
            if not active_p2_subprocess():
                log(f"Detected clean Part 2 boundary (hb_status={hb_status!r}, pkg_ready={pkg_ready}).")
                return True
        time.sleep(1.5)
    log("Timed out waiting for Part 2 boundary.")
    return False


def rebuild_part2_metadata() -> None:
    if not os.path.exists(PKG2_PATH) or not os.path.exists(VIDEO2_PATH):
        log(f"Missing PKG2 ({os.path.exists(PKG2_PATH)}) or VIDEO2 ({os.path.exists(VIDEO2_PATH)}); skipping rebuild.")
        return

    with open(PKG2_PATH, "r") as f:
        pkg = json.load(f)

    if pkg.get("status") == "uploaded":
        log("Part 2 already uploaded; skipping local package rebuild.")
        return

    from afk_mission_extractor import extract_afk_mission_chapters, synthesize_story_episode_subtitle
    from video_folder_watcher import build_episode_modes_breakdown, make_vtt
    from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags
    from social_media_generator import generate_social_media_package

    log("Re-extracting Part 2 chapters with transcript-aligned zero-hallucination analyzer...")
    chapters = extract_afk_mission_chapters(VIDEO2_PATH, 2, game_title="Grand Theft Auto VI")
    # Collect Part 1 subtitle so Part 2 never repeats it
    used_subs = set()
    p1_path = os.path.join(BASE_DIR, "upload_queue", "package_Grand_Theft_Auto_VI_Part_1.json")
    if os.path.exists(p1_path):
        try:
            with open(p1_path, "r") as fp1:
                s1 = (json.load(fp1) or {}).get("dynamic_subtitle") or ""
            if s1:
                used_subs.add(s1.strip().lower())
        except Exception:
            pass

    subtitle = synthesize_story_episode_subtitle(
        "Grand Theft Auto VI",
        2,
        chapters,
        VIDEO2_PATH,
        used_subtitles=used_subs,
    )
    subtitle = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", subtitle).strip()
    if len(subtitle) > 35:
        subtitle = subtitle[:35].rsplit(" ", 1)[0].rstrip("&-,: ")
    if not subtitle:
        subtitle = "Keys Drop & Safehouse Setup"

    badge = "1440p 60FPS"
    title = f"Grand Theft Auto VI - {subtitle} (Part 2) | {badge} Live Comms"
    if len(title) > 100:
        title = title[:100].rsplit(" ", 1)[0].rstrip("|&-,: ")

    make_vtt(chapters, VTT2_PATH)
    modes_info = build_episode_modes_breakdown("Grand Theft Auto VI", chapters, subtitle=subtitle)
    highlights = list(modes_info.get("combat_highlights") or [])
    for sp in reversed([p.strip() for p in subtitle.split("&") if p.strip()]):
        if sp.lower() not in [h.lower() for h in highlights]:
            highlights.insert(0, sp)
    hl_summary = ", ".join(highlights[:4]) if highlights else subtitle
    modes_section = (modes_info.get("modes_block", "") + "\n\n") if modes_info.get("modes_block") else ""
    ch_text = "\n".join(chapters)
    playlist_id = pkg.get("playlist_id") or "PLS0Rl7paVxB0"

    tags = build_youtube_tags(
        game_title="Grand Theft Auto VI",
        subtitle=subtitle,
        part_num=2,
        chapter_highlights=highlights,
        chapters_text=ch_text,
        is_short=False,
        is_afk=False,
        res_label="1440p",
        fps_label="60FPS",
        has_live_commentary=True,
    )
    hashtags = build_youtube_hashtags(
        game_title="Grand Theft Auto VI",
        subtitle=subtitle,
        is_short=False,
        is_afk=False,
        res_label="1440p",
        has_live_commentary=True,
    )

    description = (
        f"Grand Theft Auto VI Part 2: {subtitle} — featuring {hl_summary} in uncut {badge} with live commentary and reactions.\n"
        f"Experience every story mission, random world event, side activity, and open-world drive across Leonida from start to finish.\n\n"
        f"{modes_section}"
        f"CHAPTERS:\n{ch_text}\n\n"
        f"📂 Binge the Full Grand Theft Auto VI Series Playlist: https://www.youtube.com/playlist?list={playlist_id}\n"
        f"👍 Drop a Like & comment your favorite moment or world encounter from {subtitle} to support the archive!\n"
        f"🔔 Subscribe to The Silent Game Archive for daily {badge} releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
        f"{hashtags}"
    )

    pkg["dynamic_subtitle"] = subtitle
    pkg["title"] = title
    pkg["description"] = description
    pkg["tags"] = tags
    pkg["chapters"] = chapters
    pkg["subtitle_path"] = VTT2_PATH
    pkg["subtitles_file"] = VTT2_PATH
    pkg.pop("_last_gatekeeper_fail_epoch", None)

    try:
        generate_social_media_package(pkg, SOCIAL_DIR)
    except Exception as se:
        log(f"Social package refresh note for Part 2: {se}")

    with open(PKG2_PATH, "w") as f:
        json.dump(pkg, f, indent=2)
    log(f"Updated Part 2 package cleanly: title={title!r} | chapters={len(chapters)}")


def main() -> None:
    log("Handoff monitor started for GTA VI Part 2 -> LaunchAgent reload.")
    if wait_for_part2_boundary():
        bootout_watcher()
        try:
            rebuild_part2_metadata()
        except Exception as e:
            log(f"Part 2 rebuild error (still bootstrapping reloaded watcher): {e}")
        bootstrap_watcher()
    else:
        log("Boundary wait timed out; exiting without killing active process.")


if __name__ == "__main__":
    main()
