#!/opt/homebrew/bin/python3.11
"""
Stop hook for The Silent Game Archive:
Prevents ending a turn while com.silentarchive.folderwatcher is still running code older
than a core pipeline .py file edited during the last 5 minutes.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

CORE_DAEMON_FILES = (
    "video_folder_watcher.py",
    "copyright_music_shield.py",
    "audio_mastering.py",
    "thumbnail_studio.py",
    "shorts_renderer.py",
    "youtube_studio_auditor.py",
    "analytics_optimizer.py",
)


def _get_daemon_start_epoch() -> float:
    """Return running com.silentarchive.folderwatcher start time as Unix epoch, or 0.0."""
    try:
        res = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=3)
        pid = None
        for line in res.stdout.splitlines():
            if "com.silentarchive.folderwatcher" in line:
                parts = line.split()
                if parts and parts[0].isdigit():
                    pid = parts[0]
                break
        if not pid:
            return 0.0
        ps_res = subprocess.run(["ps", "-p", pid, "-o", "lstart="], capture_output=True, text=True, timeout=3)
        lstart = ps_res.stdout.strip()
        if not lstart:
            return 0.0
        return datetime.strptime(lstart, "%a %b %d %H:%M:%S %Y").timestamp()
    except Exception:
        return 0.0


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return

    if payload.get("continuationActive") or payload.get("terminationReason") != "NO_TOOL_CALL":
        print(json.dumps({"decision": "allow"}))
        return

    # Never block read-only or media subagents (they lack shell tools to run invariants or launchctl)
    is_subagent = any(
        payload.get(k)
        for k in ("parentConversationId", "parent_conversation_id", "isSubagent", "is_subagent", "subagentType", "subagent_type")
    )
    role_hint = str(payload.get("agentType") or payload.get("role") or payload.get("agentRole") or "").lower()
    if is_subagent or any(tok in role_hint for tok in ("image", "research", "browser", "subagent", "critic", "auditor", "reviewer")):
        print(json.dumps({"decision": "allow"}))
        return

    cwd = str(payload.get("cwd") or "")
    if not cwd or not os.path.isdir(cwd):
        print(json.dumps({"decision": "allow"}))
        return

    now = time.time()
    recent_mtimes = []
    for fname in CORE_DAEMON_FILES:
        fp = os.path.join(cwd, fname)
        if os.path.exists(fp):
            mt = os.path.getmtime(fp)
            if (now - mt) <= 300.0:
                recent_mtimes.append((fname, mt))

    if not recent_mtimes:
        print(json.dumps({"decision": "allow"}))
        return

    daemon_start = _get_daemon_start_epoch()
    if daemon_start <= 0.0:
        print(json.dumps({"decision": "allow"}))
        return

    stale_files = [fn for fn, mt in recent_mtimes if mt > daemon_start]
    if stale_files:
        print(json.dumps({
            "decision": "continue",
            "reason": (
                f"Core pipeline files were edited more recently than running com.silentarchive.folderwatcher "
                f"({', '.join(stale_files)}). Run `python3.11 test_pipeline_invariants.py` and reload "
                f"`launchctl kickstart -k gui/$(id -u)/com.silentarchive.folderwatcher` before completing."
            ),
        }))
        return

    print(json.dumps({"decision": "allow"}))


if __name__ == "__main__":
    main()
