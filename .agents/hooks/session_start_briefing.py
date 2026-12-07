#!/opt/homebrew/bin/python3.11
"""
SessionStart live-briefing hook for The Silent Game Archive.
Injects a concise live snapshot of daemon freshness, 3-token quota headroom,
Studio backlog counts, and Antigravity spec freshness at conversation startup.
"""

import json
import os
import subprocess
import sys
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


def _get_daemon_pid_and_start() -> tuple:
    """Return (pid_str, start_epoch) for com.silentarchive.folderwatcher."""
    try:
        lc = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=2)
        pid = None
        for line in lc.stdout.splitlines():
            if "com.silentarchive.folderwatcher" in line:
                tok = line.split()[0]
                if tok.isdigit():
                    pid = tok
                break
        if not pid:
            return None, 0.0
        ps_out = subprocess.run(["ps", "-p", pid, "-o", "lstart="], capture_output=True, text=True, timeout=2).stdout.strip()
        if not ps_out:
            return pid, 0.0
        return pid, datetime.strptime(ps_out, "%a %b %d %H:%M:%S %Y").timestamp()
    except Exception:
        return None, 0.0


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}

    cwd = str(payload.get("cwd") or "")
    if not cwd:
        wps = payload.get("workspacePaths") or []
        cwd = str(wps[0]) if wps else ""

    if not cwd or not os.path.isdir(cwd):
        print(json.dumps({"injectSteps": []}))
        return

    parts = []
    pid, start_ep = _get_daemon_pid_and_start()
    if pid:
        stale = [
            fn for fn in CORE_DAEMON_FILES
            if os.path.exists(os.path.join(cwd, fn)) and os.path.getmtime(os.path.join(cwd, fn)) > start_ep > 0
        ]
        stale_note = f" (STALE vs {', '.join(stale)})" if stale else " (fresh)"
        parts.append(f"Daemon PID {pid}{stale_note}")
    else:
        parts.append("Daemon com.silentarchive.folderwatcher NOT RUNNING")

    q_path = os.path.join(cwd, "quota_ledger.json")
    if os.path.exists(q_path):
        try:
            qd = json.load(open(q_path, "r", encoding="utf-8"))
            tokens = qd.get("tokens") or qd
            rem_list = []
            if isinstance(tokens, dict):
                for tk, tv in tokens.items():
                    if isinstance(tv, dict) and "remaining" in tv:
                        rem_list.append(f"{tk}:{tv['remaining']}")
            if rem_list:
                parts.append("Quota[" + ", ".join(rem_list[:3]) + "]")
        except Exception:
            pass

    sig_path = os.path.join(cwd, "channel_growth_signals.json")
    if os.path.exists(sig_path):
        try:
            sd = json.load(open(sig_path, "r", encoding="utf-8"))
            sb = sd.get("studio_backlog") or {}
            if sb:
                parts.append(
                    f"StudioBacklog(endscreens={sb.get('pending_endscreens', 0)}, "
                    f"related={sb.get('pending_related_shorts', 0)}, "
                    f"pins={sb.get('pending_comment_pins', 0)}, "
                    f"polls={sb.get('pending_community_polls', 0)})"
                )
        except Exception:
            pass

    aud_path = os.path.join(cwd, "logs", "customizations_audit_report.json")
    if os.path.exists(aud_path):
        try:
            ad = json.load(open(aud_path, "r", encoding="utf-8"))
            if not ad.get("passed", True):
                parts.append(f"CustomizationsAudit=FAILED({len(ad.get('issues', []))})")
            elif ad.get("antigravity_spec_updated"):
                parts.append("AntigravitySpec=UPDATED(review recommended)")
        except Exception:
            pass

    # Unpushed git commits count
    try:
        gr = subprocess.run(
            ["git", "rev-list", "--count", "origin/main..HEAD"],
            cwd=cwd, capture_output=True, text=True, timeout=2,
        )
        if gr.returncode == 0 and gr.stdout.strip().isdigit() and int(gr.stdout.strip()) > 0:
            parts.append(f"GitUnpushed={int(gr.stdout.strip())}")
    except Exception:
        pass

    # Queued ready_for_upload packages still carrying legacy broll_append outro
    try:
        uq_dir = os.path.join(cwd, "upload_queue")
        if os.path.isdir(uq_dir):
            broll_q = 0
            for qfn in os.listdir(uq_dir):
                if qfn.startswith("package_") and qfn.endswith(".json"):
                    qd = json.load(open(os.path.join(uq_dir, qfn), "r", encoding="utf-8"))
                    if qd.get("status") == "ready_for_upload" and qd.get("studio_outro_mode") == "broll_append":
                        broll_q += 1
            if broll_q > 0:
                parts.append(f"BrollQueued={broll_q}")
    except Exception:
        pass

    # Multi-channel OAuth token readiness summary
    try:
        tok_flags = []
        for label, tf in (("main", "token_secondary.json"), ("amb", "token_ambience.json"), ("mob", "token_mobile.json")):
            tok_flags.append(f"{label}:{'ok' if os.path.exists(os.path.join(cwd, tf)) else 'miss'}")
        parts.append("Tokens(" + ",".join(tok_flags) + ")")
    except Exception:
        pass

    msg = "[Silent Archive Live Briefing] " + " | ".join(parts)
    print(json.dumps({
        "injectSteps": [
            {"systemMessage": {"systemMessage": msg}}
        ]
    }))


if __name__ == "__main__":
    main()
