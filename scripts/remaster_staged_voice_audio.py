#!/opt/homebrew/opt/python@3.11/bin/python3.11
"""
Retroactive Quiet-Voice & Broadcast Audio Remastering (v3.0)
============================================================
1. Waits cleanly for com.silentarchive.folderwatcher to finish its active file (`IDLE`)
   before unloading LaunchAgent (or stops safely within 8 minutes).
2. Re-runs `get_video_speech_profile(..., full_timeline=True)` +
   `master_video_audio(..., in_place=True, force=True)` across un-uploaded staged
   `Clicky Islands` (Parts 2-5) and `Call of Duty: Modern Warfare 4` (MP 15-16, DMZ 28+),
   plus local archived `Clicky Islands Part 1` and `DMZ Parts 22-27` MP4s (without modifying
   or deleting already-uploaded YouTube videos).
3. Updates package metadata flags (`has_live_commentary`, `Live Comms` title/description wording
   when true creator speech is detected, `audio_mastered`, `audio_mastering_version`,
   `audio_mastering_metrics`), mixes any needed end-screen outro on live-intro videos,
   verifies every updated package via `audit_gatekeeper.py`, prunes completed intro scripts,
   and restarts `com.silentarchive.folderwatcher`.
"""

import glob
import json
import os
import re
import subprocess
import sys
import time

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
os.chdir(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from audio_mastering import get_video_speech_profile, master_video_audio
from voice_intro_outro_mixer import (
    resolve_effective_voice_tracks,
    auto_mix_available_voice_tracks,
    sync_pending_intro_scripts,
)
from audit_gatekeeper import PreflightAuditGatekeeper

HEARTBEAT_PATH = os.path.join(BASE_DIR, "logs", "watcher_heartbeat.json")
PLIST_PATH = os.path.expanduser("~/Library/LaunchAgents/com.silentarchive.folderwatcher.plist")
UID = str(os.getuid())
LABEL = "com.silentarchive.folderwatcher"


def wait_for_watcher_idle(max_wait_sec: int = 480) -> bool:
    start = time.time()
    initial_file = None
    last_print = 0.0
    while time.time() - start < max_wait_sec:
        try:
            with open(HEARTBEAT_PATH, "r") as f:
                hb = json.load(f) or {}
            status = str(hb.get("status", ""))
            cur_file = hb.get("current_file")
            if initial_file is None and status.startswith("PROCESSING"):
                initial_file = cur_file
            if status == "IDLE" or status.startswith("ERROR") or not status.startswith("PROCESSING"):
                print(f"[WATCHER] Status is safe ({status}); proceeding to pause LaunchAgent.")
                return True
            if initial_file and cur_file and cur_file != initial_file:
                print(f"[WATCHER] File boundary reached ({initial_file} -> {cur_file}); pausing LaunchAgent cleanly.")
                return True
            if time.time() - last_print >= 15.0:
                print(f"[WATCHER] Waiting for active job to finish: {status}")
                last_print = time.time()
        except Exception as e:
            print(f"[WATCHER] Heartbeat read notice: {e}")
            return True
        time.sleep(0.5)
    return False


def stop_watcher():
    subprocess.run(["launchctl", "bootout", f"gui/{UID}/{LABEL}"], capture_output=True, text=True)
    time.sleep(2)


def start_watcher():
    subprocess.run(["launchctl", "bootstrap", f"gui/{UID}", PLIST_PATH], capture_output=True, text=True)
    subprocess.run(["launchctl", "kickstart", "-k", f"gui/{UID}/{LABEL}"], capture_output=True, text=True)
    time.sleep(2)
    res = subprocess.run(["launchctl", "list"], capture_output=True, text=True)
    for line in res.stdout.splitlines():
        if LABEL in line:
            print(f"[WATCHER] Active: {line.strip()}")


def update_metadata_for_live_comms(pkg: dict) -> dict:
    title = str(pkg.get("title") or "")
    desc = str(pkg.get("description") or "")
    subtitle = str(pkg.get("dynamic_subtitle") or "")
    game_title = str(pkg.get("game_title") or "")
    g_low = game_title.lower()

    if "multiplayer" in g_low:
        if "live comms" not in title.lower():
            cand = re.sub(r"\s*\bNo Commentary\b", " Live Comms", title, flags=re.I)
            if cand == title:
                cand = f"{title} Live Comms"
            if len(cand) <= 100:
                title = cand
    elif "dmz" in g_low:
        if "live comms" not in title.lower():
            cand = re.sub(r"\bNo Commentary\b", "Live Comms", title, flags=re.I)
            if cand == title and len(f"{title} Live Comms") <= 100:
                cand = f"{title} Live Comms"
            if len(cand) <= 100:
                title = cand
    else:
        if "no commentary" in title.lower():
            cand = re.sub(r"\bNo Commentary\b", "Live Comms", title, flags=re.I)
            if len(cand) <= 100:
                title = cand

    desc = re.sub(r"with zero commentary", "with live creator commentary", desc, flags=re.I)
    desc = re.sub(r"with zero voiceover chatter", "featuring live creator commentary & gameplay reaction", desc, flags=re.I)
    desc = re.sub(r"\bno_commentary\b", "live_commentary", desc, flags=re.I)

    tags = []
    seen = set()
    for t in (pkg.get("tags") or []):
        ts = str(t).strip()
        if not ts:
            continue
        if "no commentary" in ts.lower():
            ts = re.sub(r"\bNo Commentary\b", "Live Commentary", ts, flags=re.I)
        if ts.lower() not in seen:
            seen.add(ts.lower())
            tags.append(ts)
    for extra in (f"{game_title} Live Commentary", "Live Comms"):
        if extra.lower() not in seen and len(", ".join(tags + [extra])) < 480:
            seen.add(extra.lower())
            tags.append(extra)

    pkg["title"] = title
    pkg["description"] = desc
    pkg["tags"] = tags
    return pkg


def measure_slice_db(path: str, ss: float, dur: float = 25.0) -> dict:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-ss", str(ss), "-t", str(dur), "-i", path, "-vn", "-af", "volumedetect,ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    mn = re.findall(r"mean_volume:\s*(-?[0-9.]+)", r.stderr)
    iu = re.findall(r"I:\s*(-?[0-9.]+)\s*LUFS", r.stderr)
    tp = re.findall(r"Peak:\s*(-?[0-9.]+)\s*dBFS", r.stderr)
    return {
        "mean_db": float(mn[-1]) if mn else None,
        "lufs": float(iu[-1]) if iu else None,
        "tp": float(tp[-1]) if tp else None,
    }


def main():
    if not wait_for_watcher_idle(max_wait_sec=480):
        print("ABORT: Watcher stayed PROCESSING > 480s; handing back.")
        sys.exit(2)

    stop_watcher()
    try:
        target_pkgs = sorted(
            glob.glob("upload_queue/package_Clicky_Islands_Part_*.json")
            + glob.glob("upload_queue/package_Call_of_Duty_Modern_Warfare_4_*.json")
        )

        # Separate un-uploaded packages vs local already-uploaded archive copies
        unuploaded = []
        uploaded_local = []
        for p in target_pkgs:
            with open(p, "r") as f:
                d = json.load(f)
            vid = d.get("youtube_video_id") or d.get("video_id")
            if not vid:
                unuploaded.append((p, d))
            else:
                gt = str(d.get("game_title") or "")
                try:
                    pn = int(float(d.get("part_num") or 0))
                except (TypeError, ValueError):
                    pn = 0
                if (gt == "Clicky Islands" and pn == 1) or ("dmz" in gt.lower() and 22 <= pn <= 27):
                    uploaded_local.append((p, d))

        print(f"Found {len(unuploaded)} un-uploaded staged packages and {len(uploaded_local)} local archive copies to upgrade to v3.")

        # 1. Process un-uploaded staged packages completely (re-probe, re-master v3, voice mix, metadata update, gatekeeper)
        for pkg_path, pkg in unuploaded:
            vpath = pkg.get("video_path") or pkg.get("video_file") or ""
            gt = str(pkg.get("game_title") or "")
            pn = pkg.get("part_num") or 1
            sub = str(pkg.get("dynamic_subtitle") or "")
            if not vpath or not os.path.exists(vpath):
                print(f"[SKIP] Missing video_path for {os.path.basename(pkg_path)}: {vpath}")
                continue

            print(f"\n=== [STAGED] {os.path.basename(pkg_path)} ({os.path.basename(vpath)}) ===")
            sp_full = get_video_speech_profile(vpath, game_title=gt, full_timeline=True)
            dur_s = float(sp_full.get("duration_sec") or 0.0)
            already_ext_mixed = bool(pkg.get("voice_intro_mixed") or pkg.get("voice_outro_mixed"))
            if already_ext_mixed and not pkg.get("has_live_commentary"):
                interior_segs = [
                    s for s in (sp_full.get("segments") or [])
                    if 20.0 <= float(s.get("start", 0.0)) <= max(25.0, dur_s - 24.0)
                ]
                interior_sec = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in interior_segs)
                has_live = len(interior_segs) >= 3 or interior_sec >= 12.0
            else:
                has_live = bool(sp_full.get("has_live_commentary"))
            print(f"  Speech v3: has_live={has_live} (ext_mixed={already_ext_mixed}), src={sp_full.get('detection_source')}, segs={sp_full.get('segment_count')}, intro={sp_full.get('has_in_video_intro')}, outro={sp_full.get('has_in_video_outro')}")

            res = master_video_audio(vpath, in_place=True, force=True, has_live_commentary=has_live, game_title=gt)
            print(f"  Master v3 ({res.get('status')}): {res.get('before', {}).get('integrated_lufs')} -> {res.get('after', {}).get('integrated_lufs')} LUFS | TP={res.get('after', {}).get('true_peak_dbtp')} dBTP")

            if has_live:
                pkg["has_live_commentary"] = True
                pkg = update_metadata_for_live_comms(pkg)
                eff_v = resolve_effective_voice_tracks(vpath, gt, pn, speech_profile=sp_full)
                already_ext_intro = bool(pkg.get("voice_intro_mixed"))
                already_ext_outro = bool(pkg.get("voice_outro_mixed"))
                need_ext_intro = bool(eff_v["effective_intro"]) and not already_ext_intro and not eff_v["in_video_intro"]
                need_ext_outro = bool(eff_v["effective_outro"]) and not already_ext_outro and not eff_v["in_video_outro"]
                if need_ext_intro or need_ext_outro:
                    if auto_mix_available_voice_tracks(
                        vpath,
                        gt,
                        pn,
                        sub,
                        require_both=False,
                        speech_profile=sp_full,
                        allow_live_partial=True,
                    ):
                        pkg["voice_intro_mixed"] = bool(pkg.get("voice_intro_mixed") or need_ext_intro)
                        pkg["voice_outro_mixed"] = bool(pkg.get("voice_outro_mixed") or need_ext_outro)
                        print(f"  Mixed missing partial voice track: intro={need_ext_intro}, outro={need_ext_outro}")
            else:
                pkg["has_live_commentary"] = bool(pkg.get("has_live_commentary"))

            if res.get("status") in ("mastered", "already_optimal"):
                pkg["audio_mastered"] = True
                pkg["audio_mastering_version"] = "v3"
                pkg["audio_mastering_profile"] = res.get("voice_mode") or ("single_track_mixed_mic" if has_live else "no_commentary")
                pkg["audio_mastering_metrics"] = {
                    "before_i_lufs": res.get("before", {}).get("integrated_lufs"),
                    "after_i_lufs": res.get("after", {}).get("integrated_lufs"),
                    "after_tp_dbtp": res.get("after", {}).get("true_peak_dbtp"),
                }
                pkg["audio_mastering"] = res

            # Evaluate completeness status without relaxing gatekeeper rules
            gk = PreflightAuditGatekeeper(pkg, base_dir=BASE_DIR).run_full_audit()
            print(f"  Gatekeeper: passed={gk['passed']} score={gk['audit_score']} failures={gk['critical_failures']}")
            if gk["passed"] and pkg.get("status") == "awaiting_complete_package":
                pkg["status"] = "ready_for_upload"
                print(f"  Promoted status -> ready_for_upload")

            with open(pkg_path, "w") as f:
                json.dump(pkg, f, indent=2)

            if not gk["passed"]:
                if pkg.get("status") == "ready_for_upload":
                    print(f"  [ERROR] Unexpected Gatekeeper critical failure on ready_for_upload {pkg_path}: {gk['critical_failures']}")
                    sys.exit(3)
                unexpected = [
                    x for x in gk["critical_failures"]
                    if not any(
                        tok in x
                        for tok in ("COMPLETE-PACKAGE", "INCOMPLETE PACKAGE", "VOICE", "THUMBNAIL INTEGRITY FAILURE")
                    )
                ]
                if unexpected:
                    print(f"  [ERROR] Unexpected Gatekeeper critical failure on {pkg_path}: {unexpected}")
                    sys.exit(3)

        # 2. Local archive upgrade only for Clicky Part 1 & DMZ Parts 22-27 (do not touch YouTube video IDs)
        for pkg_path, pkg in uploaded_local:
            vpath = pkg.get("video_path") or pkg.get("video_file") or ""
            gt = str(pkg.get("game_title") or "")
            if not vpath or not os.path.exists(vpath):
                continue
            print(f"\n=== [LOCAL ARCHIVE] {os.path.basename(pkg_path)} ({os.path.basename(vpath)}) ===")
            sp_full = get_video_speech_profile(vpath, game_title=gt, full_timeline=True)
            has_live = bool(sp_full.get("has_live_commentary") or pkg.get("has_live_commentary"))
            res = master_video_audio(vpath, in_place=True, force=True, has_live_commentary=has_live, game_title=gt)
            print(f"  Local Archive Master v3 ({res.get('status')}): {res.get('before', {}).get('integrated_lufs')} -> {res.get('after', {}).get('integrated_lufs')} LUFS | TP={res.get('after', {}).get('true_peak_dbtp')} dBTP")
            if res.get("status") in ("mastered", "already_optimal"):
                pkg["audio_mastered"] = True
                pkg["audio_mastering_version"] = "v3"
                pkg["audio_mastering_profile"] = res.get("voice_mode")
                pkg["audio_mastering_metrics"] = {
                    "before_i_lufs": res.get("before", {}).get("integrated_lufs"),
                    "after_i_lufs": res.get("after", {}).get("integrated_lufs"),
                    "after_tp_dbtp": res.get("after", {}).get("true_peak_dbtp"),
                }
                pkg["audio_mastering"] = res
                with open(pkg_path, "w") as f:
                    json.dump(pkg, f, indent=2)

        sync_res = sync_pending_intro_scripts()
        print(f"\nSynced pending intro scripts: {sync_res}")
    finally:
        start_watcher()


if __name__ == "__main__":
    main()
