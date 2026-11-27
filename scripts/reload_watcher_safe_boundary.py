#!/opt/homebrew/opt/python@3.11/bin/python3.11
"""
One-shot safe-boundary reloader for `com.silentarchive.folderwatcher`.
Waits until `logs/watcher_heartbeat.json` reports `status == "IDLE"` and no active
ffmpeg / music-shield / trimmer child processes are running, then runs
`launchctl bootout` + `launchctl bootstrap` cleanly so the live watcher picks up
newly deployed thumbnail/poster/vision upgrades without interrupting an in-flight episode.
"""

import json
import os
import subprocess
import time

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
PLIST_PATH = os.path.expanduser("~/Library/LaunchAgents/com.silentarchive.folderwatcher.plist")
UID = str(os.getuid())
HEARTBEAT_PATH = os.path.join(BASE_DIR, "logs", "watcher_heartbeat.json")
LOG_PATH = os.path.join(BASE_DIR, "logs", "reload_watcher_safe_boundary.log")


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def active_worker_children() -> bool:
    res = subprocess.run(
        ["pgrep", "-f", "ffmpeg|ffprobe|\\.music_shield_tmp|\\.mastering_tmp|\\.trimmed_tmp"],
        capture_output=True,
        text=True,
    )
    return bool(res.stdout.strip())


def reload_launchagent() -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{UID}", PLIST_PATH], capture_output=True, text=True)
    time.sleep(2.5)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{UID}", PLIST_PATH], capture_output=True, text=True)
    if r.returncode != 0:
        log(f"bootstrap stderr: {r.stderr.strip()}")
    else:
        log("Reloaded com.silentarchive.folderwatcher cleanly at IDLE boundary via launchctl bootstrap.")


def main() -> None:
    log("Safe-boundary reloader started; waiting for active watcher IDLE boundary...")
    start = time.time()
    # Require 2 consecutive IDLE checks (4 seconds apart) with no active child processes
    consecutive_idle = 0
    while time.time() - start < 7200:
        hb_status = ""
        try:
            with open(HEARTBEAT_PATH, "r") as f:
                hb = json.load(f) or {}
            hb_status = str(hb.get("status") or "")
        except Exception:
            hb_status = ""

        if hb_status == "IDLE" and not active_worker_children():
            consecutive_idle += 1
            if consecutive_idle >= 2:
                log(f"Detected clean IDLE boundary (hb_status={hb_status!r}); reloading LaunchAgent...")
                reload_launchagent()
                return
        else:
            consecutive_idle = 0
        time.sleep(2.0)
    log("Timed out after 2 hours waiting for IDLE boundary; exiting without interrupting active watcher.")


if __name__ == "__main__":
    main()
