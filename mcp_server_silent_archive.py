#!/opt/homebrew/bin/python3.11
"""
Silent Archive Custom MCP Server (v2.0)
=======================================
Exposes Model Context Protocol (MCP) tools for The Silent Game Archive:
- run_preflight_audit
- inspect_video_stream
- extract_game_ocr
- critique_thumbnail
- generate_social_package
- heal_channel_discrepancies
- check_shorts_cadence
- audit_and_swap_ctr
- dispatch_social_releases
- get_quota_status
- get_daemon_health
- run_invariant_suite
- get_weekly_analytics_brief
- audit_workspace_customizations
"""

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

PYTHON_BIN = "/opt/homebrew/bin/python3.11"

from audit_gatekeeper import run_preflight_audit
from channel_retroactive_linter import scan_local_environment
from ctr_watchdog import check_and_swap_underperforming_thumbnails
from game_vision_extractor import crop_hud_regions, run_local_ocr_on_image
from quota_ledger import QuotaLedger
from shorts_cadence_sentinel import audit_cadence_integrity
from social_dispatcher import dispatch_pending_releases
from social_media_generator import generate_social_media_package
from thumbnail_critic import critique_thumbnail
from video_analyzer import get_video_info

TOOLS = [
    {
        "name": "run_preflight_audit",
        "description": "Performs pre-flight audit enforcing zero forbidden terms, title specificity, AFK Journey creation dates, 1920x1080 Collector Poster resolution, and <2MB file size.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "metadata_file_or_json": {"type": "string", "description": "Path to metadata JSON file or raw JSON string"}
            },
            "required": ["metadata_file_or_json"],
        },
    },
    {
        "name": "inspect_video_stream",
        "description": "Uses ffprobe to inspect video stream diagnostics: width, height, framerate, duration, and audio channel count.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "video_path": {"type": "string", "description": "Absolute path to video file"}
            },
            "required": ["video_path"],
        },
    },
    {
        "name": "extract_game_ocr",
        "description": "Extracts on-screen ground-truth quest titles, objectives, and boss bars from gameplay keyframes using local Tesseract OCR.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string", "description": "Absolute path to keyframe image"}
            },
            "required": ["image_path"],
        },
    },
    {
        "name": "critique_thumbnail",
        "description": "Audits a Collector Poster thumbnail for 320x180 mobile legibility, bottom-right duration badge clearance, full-bleed corners, and <2MB compliance.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string", "description": "Path to thumbnail image file"}
            },
            "required": ["image_path"],
        },
    },
    {
        "name": "generate_social_package",
        "description": "Generates multi-platform copy for Twitter/X, YouTube Community Posts, and Shorts specs with 0% forbidden terms.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "metadata_file": {"type": "string", "description": "Path to metadata JSON file"}
            },
            "required": ["metadata_file"],
        },
    },
    {
        "name": "heal_channel_discrepancies",
        "description": "Runs channel-wide retroactive linter and auto-healer across local queues and metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "heal": {"type": "boolean", "description": "Set to true to automatically heal found discrepancies"}
            },
        },
    },
    {
        "name": "check_shorts_cadence",
        "description": "Checks the dual-slot daily Shorts velocity cadence (17:00 UTC + priority 23:30 UTC) and returns open schedule gaps.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "audit_and_swap_ctr",
        "description": "Scans recent videos against channel median CTR baseline and evaluates or deploys Variant B thumbnail swaps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "simulate": {"type": "boolean", "description": "Set to false to execute live thumbnail update or queue pending sync"}
            },
        },
    },
    {
        "name": "dispatch_social_releases",
        "description": "Checks outbox and publishes social media packages whose scheduled premiere time has arrived.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_quota_status",
        "description": "Returns current daily YouTube Data API quota consumption across all discovered OAuth tokens in QuotaLedger.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_daemon_health",
        "description": "Inspects com.silentarchive.folderwatcher PID and start time vs. latest .py mtimes, watcher_heartbeat.json, pending_thumbnail_sync.json, and staged upload_queue backlog.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "run_invariant_suite",
        "description": "Executes test_pipeline_invariants.py via Python 3.11 and returns exit status and full summary output.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_weekly_analytics_brief",
        "description": "Returns the latest weekly_channel_brief.md summary and closed-loop channel_growth_signals.json metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "audit_workspace_customizations",
        "description": "Audits workspace .md docs, .agents/skills/, .agents/hooks.json, MCP health, and Antigravity spec hash freshness.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "write_report": {"type": "boolean", "description": "Set to true to write logs/customizations_audit_report.json"}
            },
        },
    },
]


def _get_daemon_health() -> dict:
    """Gather launchd PID/start-time freshness, heartbeat, missing-thumbnail count, and queue counts."""
    pid = None
    daemon_start_iso = None
    stale_modules = []
    try:
        lc = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=5)
        for line in lc.stdout.splitlines():
            if "com.silentarchive.folderwatcher" in line:
                tok = line.split()[0]
                if tok.isdigit():
                    pid = int(tok)
                break
        if pid:
            ps_out = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, timeout=5).stdout.strip()
            if ps_out:
                dt = datetime.strptime(ps_out, "%a %b %d %H:%M:%S %Y")
                daemon_start_iso = dt.isoformat()
                d_ep = dt.timestamp()
                for mod_name in (
                    "video_folder_watcher.py",
                    "copyright_music_shield.py",
                    "audio_mastering.py",
                    "thumbnail_studio.py",
                    "shorts_renderer.py",
                    "youtube_studio_auditor.py",
                    "analytics_optimizer.py",
                ):
                    mp = os.path.join(BASE_DIR, mod_name)
                    if os.path.exists(mp) and os.path.getmtime(mp) > d_ep:
                        stale_modules.append(mod_name)
    except Exception as exc:
        return {"error": str(exc)}

    hb_path = os.path.join(BASE_DIR, "logs", "watcher_heartbeat.json")
    heartbeat = {}
    if os.path.exists(hb_path):
        try:
            heartbeat = json.load(open(hb_path, "r", encoding="utf-8"))
        except Exception:
            pass

    pending_thumb_path = os.path.join(BASE_DIR, "pending_thumbnail_sync.json")
    pending_thumbs = 0
    if os.path.exists(pending_thumb_path):
        try:
            pts = json.load(open(pending_thumb_path, "r", encoding="utf-8"))
            pending_thumbs = len(pts) if isinstance(pts, (list, dict)) else 0
        except Exception:
            pass

    q_dir = os.path.join(BASE_DIR, "upload_queue")
    ready_packages = []
    if os.path.isdir(q_dir):
        for qf in sorted(os.listdir(q_dir)):
            if not qf.startswith("package_") or not qf.endswith(".json"):
                continue
            try:
                qd = json.load(open(os.path.join(q_dir, qf), "r", encoding="utf-8"))
                if qd.get("status") in ("ready_for_upload", "awaiting_complete_package"):
                    ready_packages.append({"file": qf, "status": qd.get("status")})
            except Exception:
                pass

    staging_dir = os.path.join(BASE_DIR, "staging")
    staging_job_p = os.path.join(staging_dir, ".active_job.json")
    active_staging_job = None
    if os.path.exists(staging_job_p):
        try:
            active_staging_job = json.load(open(staging_job_p, "r", encoding="utf-8"))
        except Exception:
            pass
    staged_media_files = (
        [f for f in sorted(os.listdir(staging_dir)) if not f.startswith(".") and os.path.isfile(os.path.join(staging_dir, f))]
        if os.path.isdir(staging_dir)
        else []
    )

    quarantine_summary = {}
    quarantine_root = os.path.join(BASE_DIR, "quarantine")
    if os.path.isdir(quarantine_root):
        for sub_q in ("needs_game_id", "failed_processing", "short_clips", "duplicates"):
            sqp = os.path.join(quarantine_root, sub_q)
            if os.path.isdir(sqp):
                quarantine_summary[sub_q] = len([f for f in os.listdir(sqp) if not f.startswith(".")])

    gemini_spend_today = {}
    try:
        from gemini_cost_guard import DEFAULT_LEDGER_PATH, load_budget_limits
        limits = load_budget_limits()
        day_key = datetime.now().strftime("%Y-%m-%d")
        today_b = {}
        if os.path.exists(DEFAULT_LEDGER_PATH):
            ldg = json.load(open(DEFAULT_LEDGER_PATH, "r", encoding="utf-8")) or {}
            today_b = (ldg.get("daily") or {}).get(day_key) or {}
        gemini_spend_today = {
            "date": day_key,
            "estimated_usd": float(today_b.get("estimated_usd", 0.0)),
            "daily_budget_usd": limits.get("daily_budget_usd"),
            "per_episode_budget_usd": limits.get("per_episode_budget_usd"),
            "calls": int(today_b.get("calls", 0)),
            "images": int(today_b.get("images", 0)),
            "daily_image_cap": limits.get("daily_image_cap"),
        }
    except Exception:
        pass

    return {
        "daemon_pid": pid,
        "daemon_started_at": daemon_start_iso,
        "stale_modules_newer_than_daemon": stale_modules,
        "heartbeat": heartbeat,
        "pending_thumbnail_sync_count": pending_thumbs,
        "queued_packages": ready_packages,
        "staging": {"active_job": active_staging_job, "leftover_files": staged_media_files},
        "quarantine_counts": quarantine_summary,
        "gemini_spend_today": gemini_spend_today,
    }


def _load_audit_customizations():
    mod_path = os.path.join(BASE_DIR, ".agents", "skills", "customizations-audit", "scripts", "audit_customizations.py")
    spec = importlib.util.spec_from_file_location("audit_customizations", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def handle_call_tool(name: str, args: dict):
    """Dispatch a single MCP tool invocation inside BASE_DIR context."""
    args = args or {}
    if name == "run_preflight_audit":
        inp = args.get("metadata_file_or_json", "")
        cand = inp if os.path.isabs(inp) else os.path.join(BASE_DIR, inp)
        if os.path.exists(cand):
            meta = json.load(open(cand, "r", encoding="utf-8"))
        elif os.path.exists(inp):
            meta = json.load(open(inp, "r", encoding="utf-8"))
        else:
            meta = json.loads(inp)
        return run_preflight_audit(meta)

    if name == "inspect_video_stream":
        return get_video_info(args.get("video_path"))

    if name == "extract_game_ocr":
        ipath = args.get("image_path")
        crops = crop_hud_regions(ipath, "/tmp/hud_crops_mcp")
        return {region: run_local_ocr_on_image(crop_p) for region, crop_p in crops.items()}

    if name == "critique_thumbnail":
        return critique_thumbnail(args.get("image_path"))

    if name == "generate_social_package":
        mf = args.get("metadata_file")
        cand = mf if os.path.isabs(mf) else os.path.join(BASE_DIR, mf)
        meta = json.load(open(cand, "r", encoding="utf-8"))
        pkg_path = generate_social_media_package(meta, os.path.join(BASE_DIR, "social_media_packages"))
        return {"package_file": pkg_path}

    if name == "heal_channel_discrepancies":
        issues = scan_local_environment(heal=args.get("heal", True))
        return {"issues_found": len(issues), "details": issues}

    if name == "check_shorts_cadence":
        return audit_cadence_integrity()

    if name == "audit_and_swap_ctr":
        return check_and_swap_underperforming_thumbnails(simulate=args.get("simulate", True))

    if name == "dispatch_social_releases":
        return dispatch_pending_releases()

    if name == "get_quota_status":
        ledger = QuotaLedger()
        return ledger.data

    if name == "get_daemon_health":
        return _get_daemon_health()

    if name == "run_invariant_suite":
        py_exe = PYTHON_BIN if os.path.exists(PYTHON_BIN) else sys.executable
        proc = subprocess.run(
            [py_exe, os.path.join(BASE_DIR, "test_pipeline_invariants.py")],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return {"passed": proc.returncode == 0, "returncode": proc.returncode, "output": proc.stdout, "stderr": proc.stderr}

    if name == "get_weekly_analytics_brief":
        brief_p = os.path.join(BASE_DIR, "weekly_channel_brief.md")
        sig_p = os.path.join(BASE_DIR, "channel_growth_signals.json")
        return {
            "brief_markdown": open(brief_p, "r", encoding="utf-8").read() if os.path.exists(brief_p) else None,
            "growth_signals": json.load(open(sig_p, "r", encoding="utf-8")) if os.path.exists(sig_p) else None,
        }

    if name == "audit_workspace_customizations":
        mod = _load_audit_customizations()
        return mod.run_customizations_audit(
            base_dir=BASE_DIR,
            check_mcp_live=False,
            write_report=bool(args.get("write_report", False)),
        )

    raise ValueError(f"Unknown tool: {name}")


def run_stdio_server() -> None:
    """MCP JSON-RPC 2.0 stdio transport loop supporting initialize, notifications, ping, tools/list, and tools/call."""
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        if not line.strip():
            continue
        msg_id = None
        try:
            req = json.loads(line)
            method = req.get("method")
            msg_id = req.get("id")

            # Ignore JSON-RPC notifications (no id) such as notifications/initialized
            if msg_id is None:
                continue

            if method == "initialize":
                resp = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "silent-archive", "version": "2.0.0"},
                    },
                }
            elif method == "ping":
                resp = {"jsonrpc": "2.0", "id": msg_id, "result": {}}
            elif method == "tools/list":
                resp = {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
            elif method == "tools/call":
                params = req.get("params") or {}
                t_name = params.get("name")
                t_args = params.get("arguments") or {}
                try:
                    res = handle_call_tool(t_name, t_args)
                    resp = {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]},
                    }
                except Exception as tool_err:
                    resp = {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {
                            "content": [{"type": "text", "text": f"Tool error: {tool_err}"}],
                            "isError": True,
                        },
                    }
            else:
                resp = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        except Exception as e:
            err_resp = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32603, "message": str(e)}}
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        print(f"MCP Server valid. Loaded {len(TOOLS)} tools:")
        for t in TOOLS:
            print(f"  - {t['name']}: {t['description'][:60]}...")
    else:
        run_stdio_server()
