#!/opt/homebrew/bin/python3.11
"""
PreToolUse guard for The Silent Game Archive:
1. 7-Day Storage Retention Guard on run_command deletions under processed/ or Unprocessed videos/.
2. Font & drawbox ban inside shorts_renderer.py edits.
3. Forbidden 'walkthrough' lexical ban in queue metadata, Shorts schedule, or social copy edits.
"""

import json
import os
import re
import sys


DELETE_RE = re.compile(r"(?:^|[;&|\s])(rm|unlink|shutil\.rmtree)\b")
RETENTION_DIR_RE = re.compile(r"(processed/|Unprocessed videos/)", re.IGNORECASE)
YOUTUBE_LIVE_WRITE_RE = re.compile(
    r"(videos\(\)\.(insert|update)|thumbnails\(\)\.set|simulate\s*=\s*False|upload_pending_shorts_from_queue|process_staged_package)",
    re.IGNORECASE,
)
SAFE_YT_EXEMPT_RE = re.compile(r"(test_pipeline_invariants\.py|audit_customizations\.py|--dry-run|simulate\s*=\s*True)")
FORBIDDEN_TERM_RE = re.compile(r"\bwalk[- ]?throughs?\b|walkthru", re.IGNORECASE)
SHORTS_RENDERER_BAN_RE = re.compile(r"drawbox|\barial\b|\bhelvetica\b", re.IGNORECASE)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return

    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}

    if tool_name == "run_command":
        cmd = str(args.get("CommandLine") or "")
        if DELETE_RE.search(cmd) and RETENTION_DIR_RE.search(cmd):
            print(json.dumps({
                "decision": "ask",
                "reason": "7-Day Storage Retention Guard: verify target media is >7 days post-release before deleting.",
            }))
            return
        if YOUTUBE_LIVE_WRITE_RE.search(cmd) and not SAFE_YT_EXEMPT_RE.search(cmd):
            print(json.dumps({
                "decision": "ask",
                "reason": "YouTube Live-Write Gate: confirm quota & dry-run safety before executing direct YouTube API write commands.",
            }))
            return

    if tool_name in ("edit_file", "write_file"):
        target_path = str(args.get("Path") or "")
        body = str(args.get("Replacement") or args.get("Content") or "")
        base_name = os.path.basename(target_path)

        if base_name == "shorts_renderer.py" and SHORTS_RENDERER_BAN_RE.search(body):
            print(json.dumps({
                "decision": "deny",
                "reason": "Silent Archive invariant violation: shorts_renderer.py must never contain drawbox, Arial, or Helvetica.",
            }))
            return

        norm_path = target_path.replace("\\", "/")
        if (
            "/upload_queue/" in norm_path
            or "/social_media_packages/" in norm_path
            or base_name == "shorts_schedule.json"
        ) and FORBIDDEN_TERM_RE.search(body):
            print(json.dumps({
                "decision": "deny",
                "reason": "Zero-Tolerance Lexical Sanitation: forbidden term detected in metadata/social content.",
            }))
            return

    print(json.dumps({"decision": "allow"}))


if __name__ == "__main__":
    main()
