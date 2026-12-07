#!/opt/homebrew/bin/python3.11
"""
Silent Archive Custom MCP Server (v3.0 + MCP App)
=================================================
Exposes Model Context Protocol (MCP) tools and an interactive SEP-1865 MCP App
("Silent Archive Studio") for The Silent Game Archive:
- open_channel_dashboard (MCP App UI)
- fetch_live_channel_thumbnails
- push_live_thumbnail
- inspect_episode_tail_and_cuts
- run_preflight_audit, inspect_video_stream, extract_game_ocr, critique_thumbnail
- generate_social_package, heal_channel_discrepancies, check_shorts_cadence
- audit_and_swap_ctr, dispatch_social_releases, get_quota_status
- get_daemon_health, run_invariant_suite, get_weekly_analytics_brief
- audit_workspace_customizations
"""

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
import urllib.request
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
    {
        "name": "fetch_live_channel_thumbnails",
        "description": "Fetches live YouTube thumbnails from Main, Ambience, or Mobile channel uploads/scheduled queue into a labeled contact sheet JPG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "enum": ["main", "ambience", "mobile"], "description": "Target channel key (default: main)"},
                "max_items": {"type": "integer", "description": "Max recent/scheduled videos to inspect (default: 16)"},
                "output_path": {"type": "string", "description": "Optional output JPG path (defaults to /tmp/sa_live_<channel>.jpg)"},
            },
        },
    },
    {
        "name": "push_live_thumbnail",
        "description": "Uploads a local 1920x1080 thumbnail onto a live/scheduled YouTube video via Data API first, with optional Chrome CDP 9224 A/B Test fallback.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "video_id": {"type": "string", "description": "11-char YouTube video ID"},
                "thumbnail_path": {"type": "string", "description": "Path to local JPEG thumbnail"},
                "channel": {"type": "string", "enum": ["main", "ambience", "mobile"], "description": "Channel key (default: main)"},
                "allow_cdp_fallback": {"type": "boolean", "description": "Try Chrome CDP 9224 Studio upload if API fails (default: true)"},
            },
            "required": ["video_id", "thumbnail_path"],
        },
    },
    {
        "name": "inspect_episode_tail_and_cuts",
        "description": "Inspects an episode's intelligent_cut_report, studio_outro_mode, ffprobe stream duration, last chapters, and extracts tail keyframes into a contact sheet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "package_file": {"type": "string", "description": "Path to upload_queue/package_*.json"},
                "sample_tail_sec": {"type": "integer", "description": "Seconds from end of video to sample frames from (default: 45)"},
            },
            "required": ["package_file"],
        },
    },
    {
        "name": "open_channel_dashboard",
        "description": "Opens the interactive Silent Archive Studio 3-channel dashboard (thumbnails, schedules, daemon health, quotas, and one-click QA flagging).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "enum": ["main", "ambience", "mobile"], "description": "Initial channel tab (default: main)"}
            },
        },
        "_meta": {
            "ui": {"resourceUri": "ui://silent-archive/dashboard.html"},
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "Silent Archive Studio"},
                    {"type": "global", "title": "Silent Archive Studio"},
                ]
            },
        },
    },
    {
        "name": "app_get_dashboard_state",
        "description": "App-only tool returning compact 3-channel state and thumbnail previews for Silent Archive Studio UI.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "enum": ["main", "ambience", "mobile"]}
            },
        },
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "app_run_quick_audit",
        "description": "App-only tool executing a fast non-destructive audit of daemon freshness, broll_append backlog, and thumbnails.",
        "inputSchema": {"type": "object", "properties": {}},
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "send_pipeline_alert",
        "description": "Sends a zero-cost pipeline alert via macOS Notification Center (plus Discord/Telegram webhooks if configured in .env) and logs to logs/pipeline_alerts.jsonl.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "event_type": {"type": "string", "description": "Short alert event tag (e.g. copyright_claim, quota_wall, verification_gate)"},
                "title": {"type": "string", "description": "Alert headline"},
                "message": {"type": "string", "description": "Alert body text"},
                "level": {"type": "string", "enum": ["info", "success", "warning", "error"], "description": "Alert severity (default: info)"},
            },
            "required": ["event_type", "title", "message"],
        },
    },
]

DASHBOARD_URI = "ui://silent-archive/dashboard.html"
DASHBOARD_HTML_PATH = os.path.join(BASE_DIR, "mcp_app", "dist", "dashboard.html")
CHANNEL_TOKEN_ORDER = {
    "main": ["token_secondary.json", "token_3.json", "token.json"],
    "ambience": ["token_ambience.json", "token_ambience_secondary.json", "token_ambience_3.json"],
    "mobile": ["token_mobile.json", "token_mobile_secondary.json", "token_mobile_3.json"],
}
CHANNEL_NAMES = {
    "main": "The Silent Game Archive",
    "ambience": "The Silent Ambience Archive",
    "mobile": "The Silent Mobile Archive",
}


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

    if name == "fetch_live_channel_thumbnails":
        return _fetch_live_channel_thumbnails(
            channel=str(args.get("channel") or "main").lower(),
            max_items=int(args.get("max_items") or 16),
            output_path=str(args.get("output_path") or ""),
        )

    if name == "push_live_thumbnail":
        return _push_live_thumbnail(
            video_id=str(args.get("video_id") or "").strip(),
            thumbnail_path=str(args.get("thumbnail_path") or "").strip(),
            channel=str(args.get("channel") or "main").lower(),
            allow_cdp_fallback=bool(args.get("allow_cdp_fallback", True)),
        )

    if name == "inspect_episode_tail_and_cuts":
        return _inspect_episode_tail_and_cuts(
            package_file=str(args.get("package_file") or "").strip(),
            sample_tail_sec=int(args.get("sample_tail_sec") or 45),
        )

    if name in ("open_channel_dashboard", "app_get_dashboard_state"):
        return _build_dashboard_state(channel=str(args.get("channel") or "main").lower())

    if name == "app_run_quick_audit":
        return _run_quick_dashboard_audit()

    if name == "send_pipeline_alert":
        from pipeline_alerts import send_pipeline_alert
        return send_pipeline_alert(
            event_type=str(args.get("event_type") or "pipeline_event"),
            title=str(args.get("title") or "Pipeline Alert"),
            message=str(args.get("message") or ""),
            level=str(args.get("level") or "info"),
        )

    raise ValueError(f"Unknown tool: {name}")


def _get_youtube_service(channel: str):
    """Build YouTube Data API service for the first existing OAuth token on channel."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    for tok_name in CHANNEL_TOKEN_ORDER.get(channel, ["token_secondary.json"]):
        tok_p = os.path.join(BASE_DIR, tok_name)
        if os.path.exists(tok_p):
            creds = Credentials.from_authorized_user_file(tok_p)
            return build("youtube", "v3", credentials=creds), tok_name
    raise FileNotFoundError(f"No OAuth token found for channel '{channel}'")


def _fetch_live_channel_thumbnails(channel: str = "main", max_items: int = 16, output_path: str = "") -> dict:
    """Download recent/scheduled live YouTube thumbnails for `channel` into a contact sheet JPG."""
    from PIL import Image, ImageDraw

    max_items = max(1, min(32, max_items))
    yt, tok_used = _get_youtube_service(channel)
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()
    items_ch = ch.get("items") or []
    if not items_ch:
        return {"channel": channel, "error": "No channel returned for token", "token": tok_used}
    uploads_pl = items_ch[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    vid_ids = []
    next_tok = None
    while len(vid_ids) < max_items:
        pl_res = yt.playlistItems().list(
            part="contentDetails", playlistId=uploads_pl, maxResults=min(50, max_items), pageToken=next_tok
        ).execute()
        vid_ids.extend(it["contentDetails"]["videoId"] for it in pl_res.get("items", []))
        next_tok = pl_res.get("nextPageToken")
        if not next_tok:
            break
    vid_ids = vid_ids[:max_items]

    out_items = []
    if vid_ids:
        v_res = yt.videos().list(part="snippet,status", id=",".join(vid_ids)).execute()
        for it in v_res.get("items", []):
            thumbs = it.get("snippet", {}).get("thumbnails", {})
            t_url = next((thumbs[k]["url"] for k in ("maxres", "standard", "high", "medium", "default") if k in thumbs), None)
            st = it.get("status", {})
            out_items.append({
                "video_id": it["id"],
                "title": it["snippet"].get("title", ""),
                "privacy": st.get("privacyStatus"),
                "publish_at": st.get("publishAt"),
                "thumbnail_url": t_url,
            })

    out_jpg = output_path or f"/tmp/sa_live_{channel}.jpg"
    cols, cw, ch_h = 4, 420, 275
    rows = max(1, (len(out_items) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * cw + 20, rows * ch_h + 20), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for idx, entry in enumerate(out_items):
        r, c = divmod(idx, cols)
        x0, y0 = 10 + c * cw, 10 + r * ch_h
        if entry["thumbnail_url"]:
            try:
                req = urllib.request.Request(entry["thumbnail_url"], headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
                with urllib.request.urlopen(req, timeout=12) as resp:
                    im = Image.open(io.BytesIO(resp.read())).convert("RGB")
                im.thumbnail((cw - 14, ch_h - 40), Image.Resampling.LANCZOS)
                sheet.paste(im, (x0 + (cw - im.width) // 2, y0 + 4))
            except Exception as err:
                draw.text((x0 + 8, y0 + 18), f"ERR: {err}", fill=(255, 90, 90))
        draw.text((x0 + 8, y0 + ch_h - 28), f"{entry['video_id']} | {entry['title'][:40]}", fill=(235, 235, 235))
    sheet.save(out_jpg, "JPEG", quality=88)
    return {"channel": channel, "token": tok_used, "count": len(out_items), "contact_sheet_path": out_jpg, "items": out_items}


def _push_live_thumbnail(video_id: str, thumbnail_path: str, channel: str = "main", allow_cdp_fallback: bool = True) -> dict:
    """Upload a local thumbnail via YouTube Data API, with optional Studio CDP 9224 fallback."""
    from googleapiclient.http import MediaFileUpload

    thumb_abs = thumbnail_path if os.path.isabs(thumbnail_path) else os.path.join(BASE_DIR, thumbnail_path)
    if not os.path.exists(thumb_abs):
        raise FileNotFoundError(f"Thumbnail not found: {thumb_abs}")

    api_error = None
    for tok_name in CHANNEL_TOKEN_ORDER.get(channel, ["token_secondary.json"]):
        tok_p = os.path.join(BASE_DIR, tok_name)
        if not os.path.exists(tok_p):
            continue
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            yt = build("youtube", "v3", credentials=Credentials.from_authorized_user_file(tok_p))
            res = yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumb_abs, mimetype="image/jpeg")).execute()
            return {"ok": True, "method": "data_api", "token": tok_name, "video_id": video_id, "items": len(res.get("items", []))}
        except Exception as exc:
            api_error = str(exc)
            if "quotaExceeded" in api_error:
                continue
            break

    if not allow_cdp_fallback:
        return {"ok": False, "video_id": video_id, "error": api_error}

    try:
        from playwright.sync_api import sync_playwright

        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
            page = browser.contexts[0].new_page()
            try:
                page.goto(f"https://studio.youtube.com/video/{video_id}/edit", wait_until="domcontentloaded", timeout=45000)
                page.wait_for_selector("ytcp-video-thumbnail-editor", timeout=25000)
                time.sleep(2.5)
                ab_btn = page.locator("ytcp-video-thumbnail-editor button#preview-button[aria-label='A/B Testing']")
                up_btn = page.locator("ytcp-video-thumbnail-editor button#preview-button[aria-label='Uploaded thumbnail']")
                if ab_btn.count() and ab_btn.first.is_visible():
                    ab_btn.first.scroll_into_view_if_needed()
                    ab_btn.first.hover()
                    time.sleep(0.6)
                    page.locator("ytcp-video-thumbnail-editor button[aria-label='Options'], ytcp-video-thumbnail-editor ytcp-icon-button[aria-label='Options']").first.click(force=True)
                    time.sleep(0.6)
                    page.locator("tp-yt-paper-item:has-text('Upload file')").first.click()
                    time.sleep(0.6)
                    with page.expect_file_chooser(timeout=15000) as fc:
                        page.locator("ytcp-button:has-text('Continue'), button:has-text('Continue')").first.click()
                    fc.value.set_files(thumb_abs)
                    method = "studio_cdp_ab_continue"
                elif up_btn.count() and up_btn.first.is_visible():
                    up_btn.first.scroll_into_view_if_needed()
                    up_btn.first.hover()
                    time.sleep(0.6)
                    page.locator("ytcp-video-thumbnail-editor button[aria-label='Options'], ytcp-video-thumbnail-editor ytcp-icon-button[aria-label='Options']").first.click(force=True)
                    time.sleep(0.6)
                    with page.expect_file_chooser(timeout=15000) as fc:
                        page.locator("tp-yt-paper-item:has-text('Change')").first.click()
                    fc.value.set_files(thumb_abs)
                    method = "studio_cdp_uploaded_change"
                else:
                    page.locator("ytcp-video-thumbnail-editor input#file-loader").first.set_input_files(thumb_abs)
                    method = "studio_cdp_file_loader"

                time.sleep(3.0)
                save_btn = page.locator("ytcp-button#save")
                for _ in range(20):
                    if save_btn.get_attribute("disabled") is None and save_btn.get_attribute("aria-disabled") != "true":
                        break
                    time.sleep(0.5)
                save_btn.click(timeout=10000)
                save_done = False
                for _ in range(30):
                    if save_btn.get_attribute("disabled") is not None or save_btn.get_attribute("aria-disabled") == "true":
                        save_done = True
                        break
                    time.sleep(0.5)
                return {"ok": save_done, "method": method, "video_id": video_id, "api_error": api_error}
            finally:
                page.close()
    except Exception as cdp_err:
        return {"ok": False, "video_id": video_id, "api_error": api_error, "cdp_error": str(cdp_err)}


def _inspect_episode_tail_and_cuts(package_file: str, sample_tail_sec: int = 45) -> dict:
    """Return cut report, outro mode, ffprobe duration, last chapters, and tail frames sheet."""
    from PIL import Image, ImageDraw

    pkg_abs = package_file if os.path.isabs(package_file) else os.path.join(BASE_DIR, package_file)
    if not os.path.exists(pkg_abs):
        raise FileNotFoundError(f"Package not found: {pkg_abs}")
    pkg = json.load(open(pkg_abs, "r", encoding="utf-8"))
    vp = pkg.get("video_path") or pkg.get("video_file") or ""
    ff_bin = "/opt/homebrew/bin/ffmpeg" if os.path.exists("/opt/homebrew/bin/ffmpeg") else "ffmpeg"
    fp_bin = "/opt/homebrew/bin/ffprobe" if os.path.exists("/opt/homebrew/bin/ffprobe") else "ffprobe"

    dur_sec = None
    sheet_path = None
    if vp and os.path.exists(vp):
        pr = subprocess.run([fp_bin, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", vp], capture_output=True, text=True, timeout=10)
        if pr.stdout.strip():
            dur_sec = round(float(pr.stdout.strip()), 2)
        if dur_sec and dur_sec > 15:
            sample_tail_sec = max(12, min(90, sample_tail_sec))
            start_t = max(0.0, dur_sec - sample_tail_sec)
            step = max(4.0, sample_tail_sec / 8.0)
            frames = []
            cur_t = start_t
            while cur_t < dur_sec - 0.5 and len(frames) < 8:
                tmp_jpg = f"/tmp/sa_tail_{os.getpid()}_{len(frames)}.jpg"
                subprocess.run([ff_bin, "-y", "-ss", str(round(cur_t, 2)), "-i", vp, "-vframes", "1", "-q:v", "5", tmp_jpg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                if os.path.exists(tmp_jpg):
                    frames.append((f"{int(cur_t//60):02d}:{int(cur_t%60):02d}", tmp_jpg))
                cur_t += step
            if frames:
                cols, cw, ch_h = 4, 360, 230
                rows = (len(frames) + cols - 1) // cols
                sheet = Image.new("RGB", (cols * cw + 16, rows * ch_h + 16), (18, 20, 26))
                draw = ImageDraw.Draw(sheet)
                for idx, (lbl, fpath) in enumerate(frames):
                    r, c = divmod(idx, cols)
                    im = Image.open(fpath).convert("RGB")
                    im.thumbnail((cw - 10, ch_h - 32), Image.Resampling.LANCZOS)
                    sheet.paste(im, (8 + c * cw, 8 + r * ch_h))
                    draw.text((12 + c * cw, 8 + r * ch_h + ch_h - 24), lbl, fill=(235, 235, 235))
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
                sheet_path = f"/tmp/sa_tail_{os.path.basename(pkg_abs).replace('.json', '')}.jpg"
                sheet.save(sheet_path, "JPEG", quality=85)

    return {
        "package_file": os.path.basename(pkg_abs),
        "title": pkg.get("title"),
        "status": pkg.get("status"),
        "video_exists": bool(vp and os.path.exists(vp)),
        "duration_sec": dur_sec,
        "studio_intro_mode": pkg.get("studio_intro_mode"),
        "studio_outro_mode": pkg.get("studio_outro_mode"),
        "intelligent_cut_report": pkg.get("intelligent_cut_report"),
        "last_3_chapters": (pkg.get("chapters") or [])[-3:],
        "tail_contact_sheet_path": sheet_path,
    }


def _thumb_b64_preview(thumb_path: str) -> str:
    """Return a compact base64 JPEG (224x126, q=62) so dashboard state stays well under 1 MiB."""
    from PIL import Image

    if not thumb_path or not os.path.exists(thumb_path):
        return ""
    try:
        with Image.open(thumb_path) as im:
            im = im.convert("RGB").resize((224, 126), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=62, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def _build_dashboard_state(channel: str = "main") -> dict:
    """Build compact 3-channel dashboard snapshot (< 500 KB) for Silent Archive Studio UI."""
    channel = channel if channel in CHANNEL_NAMES else "main"
    dh = _get_daemon_health()
    ledger = QuotaLedger().data
    tokens = ledger.get("tokens") or {}

    unpushed = 0
    try:
        gr = subprocess.run(["git", "rev-list", "--count", "origin/main..HEAD"], cwd=BASE_DIR, capture_output=True, text=True, timeout=3)
        if gr.returncode == 0 and gr.stdout.strip().isdigit():
            unpushed = int(gr.stdout.strip())
    except Exception:
        pass

    q_dir = os.path.join(BASE_DIR, "upload_queue")
    matched = []
    ready_n = uploaded_n = broll_n = 0
    if os.path.isdir(q_dir):
        for qf in sorted(os.listdir(q_dir)):
            if not (qf.startswith("package_") and qf.endswith(".json")):
                continue
            try:
                qd = json.load(open(os.path.join(q_dir, qf), "r", encoding="utf-8"))
            except Exception:
                continue
            st = qd.get("status", "")
            if st in ("retired_rigid_supercut", "quarantined", "superseded"):
                continue
            ch_k = qd.get("target_channel_key") or ("ambience" if qd.get("is_ambiance") else ("mobile" if "afk" in qf.lower() else "main"))
            if ch_k != channel:
                continue
            if st == "ready_for_upload":
                ready_n += 1
                if qd.get("studio_outro_mode") == "broll_append":
                    broll_n += 1
            elif st == "uploaded":
                uploaded_n += 1
            matched.append((0 if st == "ready_for_upload" else 1, str(qd.get("scheduled_time") or qf), qf, qd))

    matched.sort(key=lambda x: (x[0], x[1]))
    cards = []
    for _, sched, qf, qd in matched[:12]:
        tp = qd.get("thumbnail_path") or qd.get("thumbnail_file") or ""
        icr = qd.get("intelligent_cut_report") or {}
        cards.append({
            "package_file": qf,
            "title": qd.get("title") or qf,
            "status": qd.get("status"),
            "scheduled_time": qd.get("scheduled_time") or qd.get("scheduled_iso"),
            "video_id": qd.get("uploaded_video_id") or qd.get("youtube_video_id") or qd.get("video_id"),
            "outro_mode": qd.get("studio_outro_mode"),
            "cut_seconds": float(icr.get("cut_seconds") or 0.0),
            "thumb_kb": int(os.path.getsize(tp) // 1024) if tp and os.path.exists(tp) else 0,
            "thumb_b64": _thumb_b64_preview(tp),
        })

    return {
        "channel": channel,
        "channel_name": CHANNEL_NAMES[channel],
        "daemon": {
            "pid": dh.get("daemon_pid"),
            "stale_count": len(dh.get("stale_modules_newer_than_daemon") or []),
            "unprocessed_count": (dh.get("heartbeat") or {}).get("unprocessed_count", 0),
        },
        "quota": tokens,
        "gemini": dh.get("gemini_spend_today") or {},
        "git_unpushed": unpushed,
        "counts": {"total": len(matched), "ready": ready_n, "uploaded": uploaded_n, "broll_queued": broll_n},
        "cards": cards,
    }


def _run_quick_dashboard_audit() -> dict:
    """Fast non-destructive audit for MCP App UI button."""
    issues = scan_local_environment(heal=False)
    dh = _get_daemon_health()
    stale = dh.get("stale_modules_newer_than_daemon") or []
    summary = (
        f"Daemon PID: {dh.get('daemon_pid')} | Stale modules: {len(stale)} {stale if stale else ''}\n"
        f"Queued packages: {len(dh.get('queued_packages') or [])} | Quarantines: {dh.get('quarantine_counts')}\n"
        f"Linter issues found: {len(issues)}"
    )
    return {"summary": summary, "issues_count": len(issues), "stale_modules": stale}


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
                        "capabilities": {"tools": {}, "resources": {}},
                        "serverInfo": {"name": "silent-archive", "version": "3.0.0"},
                    },
                }
            elif method == "ping":
                resp = {"jsonrpc": "2.0", "id": msg_id, "result": {}}
            elif method == "tools/list":
                resp = {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
            elif method == "resources/list":
                resp = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "resources": [
                            {
                                "uri": DASHBOARD_URI,
                                "name": "Silent Archive Studio Dashboard",
                                "description": "Interactive 3-channel thumbnail, queue, and health dashboard.",
                                "mimeType": "text/html;profile=mcp-app",
                                "_meta": {"ui": {"prefersBorder": False}},
                            }
                        ]
                    },
                }
            elif method == "resources/read":
                r_uri = (req.get("params") or {}).get("uri")
                if r_uri != DASHBOARD_URI or not os.path.exists(DASHBOARD_HTML_PATH):
                    resp = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32002, "message": f"Resource not found: {r_uri}"}}
                else:
                    html_txt = open(DASHBOARD_HTML_PATH, "r", encoding="utf-8").read()
                    resp = {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "result": {
                            "contents": [
                                {
                                    "uri": DASHBOARD_URI,
                                    "mimeType": "text/html;profile=mcp-app",
                                    "text": html_txt,
                                    "_meta": {"ui": {"prefersBorder": False}},
                                }
                            ]
                        },
                    }
            elif method == "tools/call":
                params = req.get("params") or {}
                t_name = params.get("name")
                t_args = params.get("arguments") or {}
                try:
                    res = handle_call_tool(t_name, t_args)
                    text_payload = json.dumps(
                        {k: v for k, v in res.items() if k != "cards"} if isinstance(res, dict) and t_name in ("open_channel_dashboard", "app_get_dashboard_state") else res,
                        indent=2,
                        default=str,
                    )
                    tool_res = {"content": [{"type": "text", "text": text_payload}]}
                    if isinstance(res, dict):
                        tool_res["structuredContent"] = res
                    resp = {"jsonrpc": "2.0", "id": msg_id, "result": tool_res}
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
