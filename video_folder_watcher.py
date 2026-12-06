#!/usr/bin/env python3
"""
video_folder_watcher.py
======================
Autonomous Folder Watcher Daemon for The Silent Game Archive.
Monitors 'Unprocessed videos/' continuously.
As soon as a new video file is detected and stabilized:
1. Detects series and calculates the next sequential part number.
2. Extracts in-game HUD quests and chapters via vision AI.
3. Renders the Universal Center-Safe master thumbnail and 1:1 square companion card.
4. Generates English WebVTT subtitles.
5. Evacuates footage to processed/ (shutil.move) so Unprocessed videos stays clean.
6. Validates against PreflightAuditGatekeeper (0% forbidden terms).
7. Determines the next available schedule slot (max 3 videos/day).
8. Uploads to YouTube Studio under target channel safety lock (UCGZKYQYDbCg-xtUVYyShO-A).
9. Sets thumbnail, captions, and adds to official playlist.
10. Updates schedule_state.json and generates social media package.
"""

import os
import sys
import warnings

warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.api_core")

# Ensure Homebrew and standard tool paths are accessible (vital when spawned via launchd)
HOMEBREW_PATHS = ["/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin"]
_current_path = os.environ.get("PATH", "")
for _p in reversed(HOMEBREW_PATHS):
    if _p not in _current_path:
        _current_path = f"{_p}:{_current_path}"
os.environ["PATH"] = _current_path

import time
import json
import re
import glob
import fcntl
import shutil
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload

# Pipeline Upgrade Modules
from video_analyzer import extract_keyframes, score_keyframe_aesthetic
from game_vision_extractor import extract_game_ground_truth, fuzzy_match_quest
from thumbnail_generator import generate_thumbnail_package, calculate_saliency_centroid_x
from thumbnail_critic import critique_thumbnail, enforce_file_size_limit, audit_thumbnail_integrity
from audit_gatekeeper import PreflightAuditGatekeeper
from pipeline_state_machine import PipelineStateMachine
from quota_ledger import QuotaLedger
from social_dispatcher import queue_social_release
from cleanup_manager import cleanup_old_published_videos

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WATCH_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
STAGING_DIR = os.path.join(BASE_DIR, "staging")
STAGING_JOB_FILE = os.path.join(STAGING_DIR, ".active_job.json")
PROCESSED_BASE = os.path.join(BASE_DIR, "processed")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")
SQ_DIR = os.path.join(SOCIAL_DIR, "graphics/square_1080x1080/afk_journey")
VERIFY_DIR = os.path.join(THUMB_DIR, "verification_4x5")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
TOKEN_FALLBACK = os.path.join(BASE_DIR, "token_secondary.json")
SCHEDULE_STATE_FILE = os.path.join(BASE_DIR, "schedule_state.json")
SCHEDULE_FILE = os.path.join(BASE_DIR, "schedule.json")

SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"
AFK_PLAYLIST_ID = "PLfbXkLd7HSzY"
ENABLE_STUDIO_VOICE_INTROS_OUTROS = os.environ.get("ENABLE_STUDIO_VOICE_INTROS_OUTROS", "0").strip().lower() in ("1", "true", "yes")
ENABLE_COLD_OPEN_HOOKS = os.environ.get("ENABLE_COLD_OPEN_HOOKS", "0").strip().lower() in ("1", "true", "yes")

for d in [WATCH_DIR, STAGING_DIR, PROCESSED_BASE, QUEUE_DIR, THUMB_DIR, SOCIAL_DIR, SQ_DIR, VERIFY_DIR, LOGS_DIR]:
    os.makedirs(d, exist_ok=True)

# Setup Rotating Logging (10 MB x 3 backups) and suppress duplicate stdout under launchd + noisy SDK warnings
from logging.handlers import RotatingFileHandler

log_file = os.path.join(LOGS_DIR, "folder_watcher.log")
_log_handlers = [RotatingFileHandler(log_file, maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8")]
if sys.stdout.isatty() and not os.environ.get("XPC_SERVICE_NAME"):
    _log_handlers.append(logging.StreamHandler(sys.stdout))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_log_handlers,
)
logging.getLogger("google_genai._api_client").setLevel(logging.ERROR)
logger = logging.getLogger("FolderWatcher")

LOCK_FILE = os.path.join(LOGS_DIR, "folder_watcher.lock")
HEARTBEAT_FILE = os.path.join(LOGS_DIR, "watcher_heartbeat.json")
HEALTH_ALERTS_FILE = os.path.join(LOGS_DIR, "health_alerts.json")


def enhance_grounded_ctr_hook(
    sub_val: str,
    chapters: list = None,
    game_title: str = "",
    part_num=None,
) -> str:
    """
    Rewrites an episode subtitle into a punchy, curiosity-gap / high-CTR hook
    strictly grounded in actual episode events or chapters (never fabricated,
    0% forbidden terms, Ambience/AFK Journey untouched).
    """
    raw_sub = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(sub_val or "")).strip()
    raw_sub = re.sub(r"\s+", " ", raw_sub).strip(" -:|")
    if not raw_sub:
        return "Story Progression"

    gl = str(game_title or "").lower()
    if "afk" in gl or "ambience" in gl or "ambiance" in gl:
        return raw_sub

    up_prefixes = ("INSANE ", "CRAZY ", "WE MADE IT", "NEW ", "END OF", "THE CRAZIEST", "A BRAND NEW")
    if raw_sub.startswith(up_prefixes):
        return raw_sub

    corpus = (raw_sub + " " + " ".join(str(c or "") for c in (chapters or []))).lower()
    is_plural_end = bool(re.search(r"(?:kills|fights|brawls|cars|heists|raids|chases)\s*$", raw_sub.lower()))

    def _fit_hook(cand: str, limit: int = 48) -> str:
        c = re.sub(r"\s+", " ", cand).strip()
        if len(c) <= limit:
            return c
        trimmed = c[:limit].rsplit(" ", 1)[0].rstrip(" -:,;&(")
        return trimmed + ("!" if c.endswith("!") and not trimmed.endswith("!") else "")

    # 1. Major location / arrival milestones
    if any(k in corpus for k in ("entering vice city", "arriving in vice city", "going to vice city", "welcome to vice city", "first time in vice")):
        return _fit_hook(f"WE MADE IT TO VICE CITY! {raw_sub}")

    # 2. New apartment / safehouse / base upgrade
    if any(k in corpus for k in ("new apartment", "new safehouse", "new hideout", "penthouse", "mansion", "moving in")):
        return _fit_hook(f"NEW Safehouse Upgrade! {raw_sub}")

    # 3. End of an Era / Finale / New Chapter
    if any(k in corpus for k in ("end of an era", "final mission", "grand finale", "season finale")):
        return _fit_hook(f"End of an Era — {raw_sub}!")
    if any(k in corpus for k in ("new chapter", "chapter 2", "chapter 3", "act 2", "act 3", "act ii", "act iii")):
        return _fit_hook(f"A Brand New Chapter: {raw_sub}!")

    # 4. Crazy death / crash / instant karma
    if any(k in corpus for k in ("crazy death", "flipped car crash", "car crash", "instant karma", "wasted", "fatal crash")):
        return _fit_hook(f"CRAZY {raw_sub}!")

    # 5. New car / rare ride / vehicle steal or boost
    if any(k in corpus for k in ("new car", "supercar", "crawler", "karin", "enduro", "car boost", "respray")):
        if raw_sub.lower().startswith("steal"):
            return _fit_hook(f"Stealing {raw_sub.split(' ', 1)[1]}!")
        return _fit_hook(f"NEW Ride & {raw_sub}!") if len(raw_sub) <= 34 else _fit_hook(f"INSANE New Ride — {raw_sub}")

    # 6. High-intensity combat / chase / heist hooks
    if any(k in corpus for k in ("shootout", "heist", "raid", "ambush", "gunfight", "police chase", "police escape", "brawl", "boss")):
        p_int = 0
        try:
            p_int = int(float(part_num or 0))
        except Exception:
            p_int = 0
        variant_idx = p_int % 3
        if variant_idx == 1 and not is_plural_end and ":" not in raw_sub:
            return _fit_hook(f"{raw_sub} Goes Sideways!")
        if variant_idx == 2 and ":" not in raw_sub:
            return _fit_hook(f"The Craziest {raw_sub}!")
        return _fit_hook(f"INSANE {raw_sub}!")

    return raw_sub


def format_hook_first_episode_title(
    game_title: str,
    sub_val: str,
    part_num,
    badge: str = "1440p 60FPS",
    has_live_commentary: bool = False,
    chapters: list = None,
    enable_ctr_hook: bool = True,
) -> str:
    """
    Formats Browse-first episode titles (<=100 chars, 0% forbidden terms) by putting
    the focal quest/heist/moment hook in the first ~40 characters before the series & part.
    """
    clean_hook = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(sub_val or "")).strip()
    clean_hook = re.sub(r"\s+", " ", clean_hook).strip(" -:|") or "Story Progression"
    if enable_ctr_hook:
        sub_l = clean_hook.lower()
        explicit_milestone = any(
            k in sub_l for k in (
                "entering vice city", "arriving in vice city", "going to vice city", "welcome to vice city",
                "new apartment", "new safehouse", "new hideout", "end of an era", "new chapter",
                "crazy death", "flipped car crash", "new car",
            )
        )
        if chapters or explicit_milestone:
            clean_hook = enhance_grounded_ctr_hook(clean_hook, chapters=chapters, game_title=game_title, part_num=part_num)
    mode_suffix = "Live Comms" if has_live_commentary else "No Commentary"
    g_clean = str(game_title or "Gameplay").strip()
    p_str = str(part_num).strip()

    candidates = [
        f"{clean_hook} — {g_clean} (Part {p_str}) | {badge} {mode_suffix}",
        f"{clean_hook} — {g_clean} (Part {p_str}) | {badge}",
        f"{clean_hook} — {g_clean} (Part {p_str})",
    ]
    for cand in candidates:
        if len(cand) <= 100:
            return cand

    # Whole-word trim on clean_hook while keeping `(Part N)` intact
    hook_w = clean_hook
    suffix = f" — {g_clean} (Part {p_str})"
    max_hook = max(12, 100 - len(suffix))
    while len(hook_w) > max_hook and " " in hook_w:
        hook_w = hook_w.rsplit(" ", 1)[0].rstrip("&-,: ")
    return f"{hook_w[:max_hook].rstrip()} {suffix.lstrip()}"[:100].strip()


def send_macos_notification(title, message, sound="Hero"):
    """Dispatches a native macOS User Notification with custom sound."""
    try:
        msg_clean = message.replace('"', '\\"').replace("'", "’")
        title_clean = title.replace('"', '\\"').replace("'", "’")
        script = f'display notification "{msg_clean}" with title "The Silent Game Archive" subtitle "{title_clean}" sound name "{sound}"'
        subprocess.run(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _read_env_value(key: str) -> str:
    val = os.environ.get(key)
    if val:
        return val.strip()
    env_p = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_p):
        try:
            with open(env_p, "r", encoding="utf-8") as ef:
                for ln in ef:
                    ln_s = ln.strip()
                    if ln_s.startswith(f"{key}="):
                        return ln_s.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def send_remote_push_alert(title: str, message: str, priority: str = "default", tags: str = "bell") -> dict:
    """
    Dispatches an optional non-blocking remote push alert via ntfy (`NTFY_TOPIC`)
    and/or Discord webhook (`ALERT_DISCORD_WEBHOOK_URL` / `DISCORD_HEALTH_WEBHOOK_URL`).
    Silent no-op when unconfigured.
    """
    import urllib.request
    sent = {}
    ntfy_topic = _read_env_value("NTFY_TOPIC")
    if ntfy_topic:
        ntfy_srv = (_read_env_value("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
        try:
            req = urllib.request.Request(
                f"{ntfy_srv}/{ntfy_topic.lstrip('/')}",
                data=str(message or "").encode("utf-8"),
                headers={
                    "Title": str(title or "Silent Archive")[:120],
                    "Priority": str(priority or "default"),
                    "Tags": str(tags or "bell"),
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                sent["ntfy"] = resp.status
        except Exception as ne:
            sent["ntfy_err"] = str(ne)[:80]

    wh_url = _read_env_value("ALERT_DISCORD_WEBHOOK_URL") or _read_env_value("DISCORD_HEALTH_WEBHOOK_URL")
    if wh_url:
        try:
            payload = json.dumps({"content": f"**{title}**\n{message}"[:1900]}).encode("utf-8")
            req_d = urllib.request.Request(
                wh_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "SilentArchiveBot/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req_d, timeout=6) as resp_d:
                sent["discord"] = resp_d.status
        except Exception as de:
            sent["discord_err"] = str(de)[:80]
    return sent


def emit_deduped_health_alert(alert_key: str, title: str, message: str, cooldown_hours: float = 12.0, sound: str = "Basso") -> bool:
    """Fires a macOS notification (and optional ntfy/Discord push) at most once per `cooldown_hours` per `alert_key`."""
    now_ts = time.time()
    alerts = {}
    if os.path.exists(HEALTH_ALERTS_FILE):
        try:
            with open(HEALTH_ALERTS_FILE, "r", encoding="utf-8") as af:
                alerts = json.load(af) or {}
        except Exception:
            alerts = {}
    last_sent = float((alerts.get(alert_key) or {}).get("last_sent_epoch", 0.0))
    if (now_ts - last_sent) < float(cooldown_hours) * 3600.0:
        return False
    alerts[alert_key] = {
        "last_sent_epoch": now_ts,
        "last_sent_iso": datetime.now(timezone.utc).isoformat(),
        "title": title,
        "message": message[:240],
    }
    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        tmp_a = f"{HEALTH_ALERTS_FILE}.tmp.{os.getpid()}"
        with open(tmp_a, "w", encoding="utf-8") as aw:
            json.dump(alerts, aw, indent=2)
        os.replace(tmp_a, HEALTH_ALERTS_FILE)
    except Exception:
        pass
    send_macos_notification(title, message, sound=sound)
    send_remote_push_alert(title, message, priority="high" if sound == "Basso" else "default", tags="warning" if sound == "Basso" else "bell")
    return True


def run_periodic_health_watchdog() -> dict:
    """Checks OAuth tokens, X API credit backoff, disk space, and log bloat."""
    issues = []
    # 1. YouTube OAuth tokens
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request as GoogleRequest
        from quota_ledger import discover_token_files
        for tn in discover_token_files(BASE_DIR):
            tp = os.path.join(BASE_DIR, tn)
            if not os.path.exists(tp):
                continue
            try:
                creds = Credentials.from_authorized_user_file(tp)
                if creds and creds.expired:
                    if creds.refresh_token:
                        creds.refresh(GoogleRequest())
                        from youtube_uploader import save_oauth_token_atomic
                        save_oauth_token_atomic(tp, creds)
                    else:
                        issues.append(f"oauth_invalid:{tn}")
                        emit_deduped_health_alert(
                            f"oauth_token_invalid_{tn}",
                            "YouTube OAuth Token Invalid",
                            f"{tn} is expired without a refresh_token — re-authorize.",
                            cooldown_hours=12.0,
                        )
            except Exception as tok_err:
                issues.append(f"oauth_err:{tn}")
                emit_deduped_health_alert(
                    f"oauth_token_invalid_{tn}",
                    "YouTube OAuth Refresh Failed",
                    f"{tn} failed refresh ({str(tok_err)[:90]}).",
                    cooldown_hours=12.0,
                )
    except Exception:
        pass

    # 2. X API credits backoff (skip cleanly when ENABLE_X_AUTO_POST=0)
    try:
        from twitter_publisher import is_x_auto_post_enabled
        if is_x_auto_post_enabled():
            from twitter_growth_daemon import is_x_credits_depleted
            if is_x_credits_depleted(write_only=True):
                issues.append("x_credits_depleted")
                emit_deduped_health_alert(
                    "x_credits_depleted",
                    "X API Credits Depleted",
                    "X Growth Daemon paused (402 credits_depleted_backoff). Top up X API credits to resume.",
                    cooldown_hours=24.0,
                )
    except Exception:
        pass

    # 3. Free disk space (< 50 GB)
    try:
        usage = shutil.disk_usage(BASE_DIR)
        free_gb = usage.free / (1024 ** 3)
        if usage.free < 50 * (1024 ** 3):
            issues.append(f"low_disk:{free_gb:.1f}GB")
            emit_deduped_health_alert(
                "low_disk_space",
                "Low Disk Space Warning",
                f"Only {free_gb:.1f} GB free on workspace volume.",
                cooldown_hours=12.0,
            )
    except Exception:
        pass

    # 4. Log bloat guard (> 15 MB -> keep last 2 MB)
    trimmed_logs = []
    for lname in ("launchd_stdout.log", "auto_comment.log"):
        lp = os.path.join(LOGS_DIR, lname)
        try:
            if os.path.exists(lp) and os.path.getsize(lp) > 15 * 1024 * 1024:
                keep_bytes = 2 * 1024 * 1024
                with open(lp, "rb") as lr:
                    lr.seek(-keep_bytes, os.SEEK_END)
                    tail_data = lr.read()
                nl_idx = tail_data.find(b"\n")
                if nl_idx != -1:
                    tail_data = tail_data[nl_idx + 1:]
                tmp_l = f"{lp}.tmp.{os.getpid()}"
                with open(tmp_l, "wb") as lw:
                    lw.write(tail_data)
                os.replace(tmp_l, lp)
                trimmed_logs.append(lname)
        except Exception:
            pass

    # 5. Continuous live pending-upload audit across all 3 channels (every 3h; low quota cost)
    try:
        audit_report_path = os.path.join(LOGS_DIR, "live_pending_audit.json")
        last_audit_ts = 0.0
        if os.path.exists(audit_report_path):
            try:
                with open(audit_report_path, "r", encoding="utf-8") as af_in:
                    last_audit_ts = float((json.load(af_in) or {}).get("checked_at_epoch", 0.0))
            except Exception:
                last_audit_ts = os.path.getmtime(audit_report_path)
        if (time.time() - last_audit_ts) >= 3.0 * 3600.0:
            live_res = audit_live_pending_uploads(auto_heal=True)
            if live_res.get("issues_count", 0) > 0:
                issues.append(f"live_pending_issues:{live_res['issues_count']}")
    except Exception:
        pass

    return {"status": "warn" if issues else "ok", "issues": issues, "trimmed_logs": trimmed_logs}


def audit_live_pending_uploads(
    auto_heal: bool = True,
    min_dead_age_sec: float = 7200.0,
    base_dir: str = BASE_DIR,
    queue_dir: str = QUEUE_DIR,
    yt_clients: dict = None,
    logs_dir: str = LOGS_DIR,
) -> dict:
    """
    Continuously audits all non-public/scheduled uploads across enabled channels (`main`, `ambience`, `mobile`):
    - Detects broken `P0D`/`PT0S` or `failed`/`rejected` uploads past the 2h transcode grace window, deletes
      them when `auto_heal=True`, and resets matching local packages with intact `.mp4` files to `ready_for_upload`.
    - Flags duplicate scheduled titles, mobile-only games on `main`, low-res thumbnails on non-Shorts, and
      forbidden/policy title terms, persisting the report atomically to `logs/live_pending_audit.json`.
    """
    from channel_router import load_channels_config
    from quota_ledger import QuotaLedger

    now_dt = datetime.now(timezone.utc)
    now_ts = now_dt.timestamp()
    is_live_run = yt_clients is None
    ledger = QuotaLedger(base_dir=base_dir) if is_live_run else None

    if yt_clients is not None:
        channel_keys = list(yt_clients.keys())
    else:
        cfg = load_channels_config(config_path=os.path.join(base_dir, "config", "channels.json"))
        channel_keys = [
            k for k, v in (cfg.get("channels") or {}).items()
            if isinstance(v, dict) and v.get("enabled", True) and v.get("channel_id")
        ]

    mobile_only_markers = ("afk journey", "plinkidle", "clicky islands")
    forbidden_policy_markers = ("walkthrough", "walk-through", "walkthru", "cocaine", "lost drugs")

    report_channels = {}
    all_issues = []
    healed = []
    processing_grace = []

    for ch_key in channel_keys:
        tok_name = None
        yt = None
        if yt_clients is not None:
            yt = yt_clients.get(ch_key)
        else:
            try:
                from google.oauth2.credentials import Credentials
                import googleapiclient.discovery

                tok_name, rem = ledger.select_token_for_channel(ch_key, "upload")
                if not tok_name or rem < 200:
                    tok_name, rem = ledger.select_token_for_channel(ch_key, "list")
                if not tok_name or rem < 200:
                    report_channels[ch_key] = {"status": "skipped_low_quota", "remaining": rem}
                    continue
                tok_path = os.path.join(base_dir, tok_name)
                if not os.path.exists(tok_path):
                    report_channels[ch_key] = {"status": "skipped_missing_token"}
                    continue
                creds = Credentials.from_authorized_user_file(tok_path)
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
            except Exception as ce:
                report_channels[ch_key] = {"status": f"auth_error:{str(ce)[:80]}"}
                continue

        if yt is None:
            continue

        try:
            ch_res = yt.channels().list(mine=True, part="contentDetails").execute()
            if ledger and tok_name:
                ledger.record_usage(tok_name, "list")
            uploads_pl = (
                (ch_res.get("items") or [{}])[0]
                .get("contentDetails", {})
                .get("relatedPlaylists", {})
                .get("uploads")
            )
            if not uploads_pl:
                report_channels[ch_key] = {"status": "no_uploads_playlist"}
                continue

            vids = []
            page_token = None
            while len(vids) < 150:
                pl_res = yt.playlistItems().list(
                    playlistId=uploads_pl,
                    part="contentDetails",
                    maxResults=50,
                    pageToken=page_token,
                ).execute()
                if ledger and tok_name:
                    ledger.record_usage(tok_name, "list")
                for it in pl_res.get("items", []):
                    vid_id = (it.get("contentDetails") or {}).get("videoId")
                    if vid_id:
                        vids.append(vid_id)
                page_token = pl_res.get("nextPageToken")
                if not page_token:
                    break

            pending_rows = []
            for i in range(0, len(vids), 50):
                batch = vids[i:i + 50]
                if not batch:
                    continue
                v_res = yt.videos().list(id=",".join(batch), part="snippet,status,contentDetails").execute()
                if ledger and tok_name:
                    ledger.record_usage(tok_name, "list")
                for v in v_res.get("items", []):
                    st = v.get("status") or {}
                    priv = st.get("privacyStatus")
                    pub_at = st.get("publishAt")
                    if priv != "public" or pub_at:
                        pending_rows.append(v)

            seen_norm_titles = {}
            ch_issues = []

            for v in pending_rows:
                vid = v.get("id")
                sn = v.get("snippet") or {}
                st = v.get("status") or {}
                cd = v.get("contentDetails") or {}
                title = str(sn.get("title") or "")
                title_low = title.lower()
                dur = cd.get("duration")
                up_status = str(st.get("uploadStatus") or "").lower()

                age_sec = 999999.0
                pub_iso = sn.get("publishedAt") or ""
                if pub_iso:
                    try:
                        dt_pub = datetime.fromisoformat(pub_iso.replace("Z", "+00:00"))
                        age_sec = max(0.0, (now_dt - dt_pub).total_seconds())
                    except Exception:
                        age_sec = 999999.0

                # 1. Dead / failed upload check (respecting 2h transcode grace window)
                is_dead = (dur in ("P0D", "PT0S", None, "")) or (up_status in ("failed", "rejected"))
                if is_dead:
                    if age_sec < float(min_dead_age_sec):
                        processing_grace.append({"channel": ch_key, "video_id": vid, "age_sec": round(age_sec, 1), "duration": dur, "uploadStatus": up_status})
                    else:
                        iss = {"channel": ch_key, "video_id": vid, "type": "dead_upload", "title": title, "duration": dur, "uploadStatus": up_status}
                        ch_issues.append(iss)
                        all_issues.append(iss)
                        if is_live_run:
                            emit_deduped_health_alert(
                                f"dead_pending_upload_{ch_key}_{vid}",
                                "Dead Pending Upload Detected",
                                f"[{ch_key}] {vid} ({title[:70]}) stuck as duration={dur} status={up_status}",
                                cooldown_hours=12.0,
                            )
                        if auto_heal:
                            healed_ok = False
                            try:
                                yt.videos().delete(id=vid).execute()
                                if ledger and tok_name:
                                    ledger.record_usage(tok_name, "delete")
                                healed_ok = True
                            except Exception:
                                healed_ok = False
                            reset_pkg = None
                            if healed_ok and os.path.exists(queue_dir):
                                for qfn in sorted(os.listdir(queue_dir)):
                                    if not (qfn.startswith("package_") and qfn.endswith(".json")):
                                        continue
                                    qp = os.path.join(queue_dir, qfn)
                                    try:
                                        with open(qp, "r", encoding="utf-8") as qf:
                                            qd = json.load(qf)
                                        if qd.get("youtube_video_id") == vid or qd.get("video_id") == vid:
                                            vp = qd.get("video_path") or ""
                                            if vp and os.path.exists(vp):
                                                qd["status"] = "ready_for_upload"
                                                qd.pop("youtube_video_id", None)
                                                qd.pop("video_id", None)
                                                qd["last_error"] = f"auto_healed_dead_upload_{vid}"
                                                tmp_q = f"{qp}.tmp.{os.getpid()}"
                                                with open(tmp_q, "w", encoding="utf-8") as qw:
                                                    json.dump(qd, qw, indent=2, ensure_ascii=False)
                                                os.replace(tmp_q, qp)
                                                reset_pkg = qfn
                                            break
                                    except Exception:
                                        pass
                            healed.append({"channel": ch_key, "video_id": vid, "deleted": healed_ok, "reset_package": reset_pkg})
                        continue

                # 2. Duplicate scheduled titles on the same channel
                norm_title = re.sub(r"\s+", " ", title_low).strip()
                if norm_title:
                    if norm_title in seen_norm_titles:
                        iss = {"channel": ch_key, "video_id": vid, "type": "duplicate_scheduled_title", "duplicate_of": seen_norm_titles[norm_title], "title": title}
                        ch_issues.append(iss)
                        all_issues.append(iss)
                    else:
                        seen_norm_titles[norm_title] = vid

                # 3. Wrong-channel routing (mobile-only game pending on main)
                if ch_key == "main" and any(m in title_low for m in mobile_only_markers):
                    iss = {"channel": ch_key, "video_id": vid, "type": "mobile_game_on_main", "title": title}
                    ch_issues.append(iss)
                    all_issues.append(iss)

                # 4. Low-resolution / missing thumbnail on non-Shorts (past 1h grace)
                is_short = "#shorts" in title_low or bool(re.fullmatch(r"PT(?:[1-5]?\dS)", str(dur or "")))
                if (not is_short) and age_sec >= 3600.0:
                    thumbs = sn.get("thumbnails") or {}
                    max_th = thumbs.get("maxres") or thumbs.get("standard") or thumbs.get("high") or {}
                    th_w = int(max_th.get("width") or 0)
                    if th_w < 1280:
                        iss = {"channel": ch_key, "video_id": vid, "type": "low_res_or_missing_thumbnail", "thumb_width": th_w, "title": title}
                        ch_issues.append(iss)
                        all_issues.append(iss)

                # 5. Forbidden / policy title terms
                hit_terms = [m for m in forbidden_policy_markers if m in title_low]
                if hit_terms:
                    iss = {"channel": ch_key, "video_id": vid, "type": "forbidden_or_policy_title", "terms": hit_terms, "title": title}
                    ch_issues.append(iss)
                    all_issues.append(iss)

            report_channels[ch_key] = {
                "status": "ok",
                "scanned": len(vids),
                "pending_count": len(pending_rows),
                "issues": ch_issues,
            }
        except Exception as e:
            report_channels[ch_key] = {"status": f"error:{str(e)[:120]}"}

    report = {
        "checked_at_epoch": now_ts,
        "checked_at_iso": now_dt.isoformat(),
        "auto_heal": bool(auto_heal),
        "channels": report_channels,
        "issues_count": len(all_issues),
        "issues": all_issues,
        "healed": healed,
        "processing_grace": processing_grace,
    }
    try:
        os.makedirs(logs_dir, exist_ok=True)
        out_p = os.path.join(logs_dir, "live_pending_audit.json")
        tmp_o = f"{out_p}.tmp.{os.getpid()}"
        with open(tmp_o, "w", encoding="utf-8") as ow:
            json.dump(report, ow, indent=2, ensure_ascii=False)
        os.replace(tmp_o, out_p)
    except Exception:
        pass
    return report


def drain_pending_metadata_sync(max_updates: int = 10, base_dir: str = BASE_DIR, queue_dir: str = QUEUE_DIR) -> dict:
    """
    Quota-safe background drain for `upload_queue/pending_metadata_sync.json`.
    Pushes cleaned dynamic CHAPTERS descriptions to already-uploaded/scheduled videos via `videos.update`,
    reserving >= 150 quota units so Shorts and essential reads never starve.
    """
    sync_path = os.path.join(queue_dir, "pending_metadata_sync.json")
    if not os.path.exists(sync_path):
        return {"updated": 0, "remaining": 0, "skipped_quota": 0}
    try:
        with open(sync_path, "r", encoding="utf-8") as sf:
            items = json.load(sf) or []
    except Exception:
        return {"updated": 0, "remaining": 0, "error": "read_failed"}
    if not items:
        try:
            os.remove(sync_path)
        except Exception:
            pass
        return {"updated": 0, "remaining": 0, "skipped_quota": 0}

    from youtube_uploader import sanitize_youtube_description

    ledger = QuotaLedger()
    updated_count = 0
    remaining_items = []
    quota_exhausted = False

    for idx_m, item in enumerate(items):
        if quota_exhausted or updated_count >= max_updates:
            remaining_items.extend(items[idx_m:])
            break
        vid_id = str(item.get("video_id") or "").strip()
        pkg_p = item.get("package_path") or ""
        if pkg_p and not os.path.isabs(pkg_p):
            pkg_p = os.path.join(base_dir, pkg_p)
        if not vid_id:
            continue

        all_rem = ledger.get_all_remaining() or {}
        eligible = sorted((rem, tname) for tname, rem in all_rem.items() if int(rem) >= 200)
        if not eligible:
            quota_exhausted = True
            remaining_items.extend(items[idx_m:])
            break
        tok_rem, tok_name = eligible[0]

        try:
            pkg_d = {}
            if pkg_p and os.path.exists(pkg_p):
                with open(pkg_p, "r", encoding="utf-8") as pf:
                    pkg_d = json.load(pf) or {}
            clean_chs = pkg_d.get("chapters") or item.get("chapters") or []
            ch_text = "\n".join(str(c) for c in clean_chs if str(c).strip())
            if not ch_text and not pkg_d.get("description"):
                continue

            yt_svc = get_authenticated_service(preferred_token=os.path.join(base_dir, tok_name))
            v_resp = yt_svc.videos().list(part="snippet", id=vid_id).execute()
            ledger.record_usage(tok_name, "list")
            v_items = v_resp.get("items") or []
            if not v_items:
                continue
            live_snip = v_items[0].get("snippet") or {}
            live_desc = str(live_snip.get("description") or "")

            if ch_text and "CHAPTERS:\n" in live_desc:
                new_desc = re.sub(
                    r"CHAPTERS:\n.*?(?=\n\n(?:👍|🔔|#|$))",
                    f"CHAPTERS:\n{ch_text}",
                    live_desc,
                    flags=re.DOTALL,
                )
            else:
                new_desc = pkg_d.get("description") or live_desc
            new_desc = sanitize_youtube_description(new_desc, max_bytes=4750)

            if new_desc.strip() == live_desc.strip():
                updated_count += 1
                continue

            upd_snip = {
                "title": live_snip.get("title") or pkg_d.get("title") or "",
                "categoryId": live_snip.get("categoryId") or "20",
                "description": new_desc,
            }
            if live_snip.get("tags"):
                upd_snip["tags"] = live_snip["tags"]
            if live_snip.get("defaultLanguage"):
                upd_snip["defaultLanguage"] = live_snip["defaultLanguage"]

            yt_svc.videos().update(part="snippet", body={"id": vid_id, "snippet": upd_snip}).execute()
            ledger.record_usage(tok_name, "update_video")
            updated_count += 1
            logger.info(
                f"🔄 [METADATA SYNC] Pushed cleaned dynamic chapters to YouTube for {item.get('game_title', '')} "
                f"Part {item.get('part_num', '?')} ({vid_id}) via {tok_name}."
            )
        except Exception as ms_err:
            err_l = str(ms_err).lower()
            if "quotaexceeded" in err_l or "403" in err_l or "ratelimit" in err_l:
                quota_exhausted = True
                remaining_items.extend(items[idx_m:])
                logger.warning(f"⏸️ [METADATA SYNC] Quota/rate pause ({str(ms_err)[:100]}); {len(remaining_items)} item(s) kept for retry.")
                break
            logger.warning(f"⚠️ [METADATA SYNC] Failed for {vid_id} ({str(ms_err)[:100]}); keeping in queue.")
            remaining_items.append(item)

    if remaining_items:
        tmp_s = f"{sync_path}.tmp.{os.getpid()}"
        with open(tmp_s, "w", encoding="utf-8") as sw:
            json.dump(remaining_items, sw, indent=2)
        os.replace(tmp_s, sync_path)
    else:
        try:
            if os.path.exists(sync_path):
                os.remove(sync_path)
            logger.info("✅ [METADATA SYNC] All queued chapter/description updates synced to YouTube!")
        except Exception:
            pass
    return {"updated": updated_count, "remaining": len(remaining_items), "quota_paused": quota_exhausted}


def process_studio_copyright_claims(
    audit_result: dict | None = None,
    base_dir: str = BASE_DIR,
    queue_dir: str = QUEUE_DIR,
) -> dict:
    """
    Persists active YouTube Studio Content ID claims into `logs/copyright_claims_action_queue.json`,
    emits deduplicated macOS desktop alerts on new claims, and holds unreleased scheduled packages (`copyright_claim_hold=True`).
    """
    logs_dir = os.path.join(base_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    claims_file = os.path.join(logs_dir, "copyright_claims_action_queue.json")
    try:
        queue_map = json.load(open(claims_file, "r", encoding="utf-8")) if os.path.exists(claims_file) else {}
        if not isinstance(queue_map, dict):
            queue_map = {}
    except Exception:
        queue_map = {}

    claimed_rows = []
    if isinstance(audit_result, dict):
        for r in (audit_result.get("claimed") or []):
            if isinstance(r, dict) and r.get("video_id"):
                claimed_rows.append(r)

    if os.path.isdir(queue_dir):
        for qf in sorted(os.listdir(queue_dir)):
            if not (qf.startswith("package_") and qf.endswith(".json")):
                continue
            qp = os.path.join(queue_dir, qf)
            try:
                qd = json.load(open(qp, "r", encoding="utf-8")) or {}
                sa = qd.get("studio_copyright_audit")
                if isinstance(sa, dict) and sa.get("status") == "claimed":
                    vid = qd.get("youtube_video_id") or sa.get("video_id")
                    if vid and not any(c.get("video_id") == vid for c in claimed_rows):
                        claimed_rows.append({
                            "video_id": vid,
                            "package_path": qp,
                            "game_title": qd.get("game_title", ""),
                            "part_num": qd.get("part_num"),
                            "title": qd.get("title", ""),
                            "claims": sa.get("claims") or [],
                            "checked_at": sa.get("checked_at", ""),
                        })
            except Exception:
                continue

    now_utc = datetime.now(timezone.utc)
    newly_added = 0
    held_scheduled = 0

    for row in claimed_rows:
        vid = str(row.get("video_id") or "").strip()
        if not vid:
            continue
        is_new = vid not in queue_map
        pkg_p = row.get("package_path") or ""
        if not pkg_p and os.path.isdir(queue_dir):
            for qf in os.listdir(queue_dir):
                if qf.startswith("package_") and qf.endswith(".json"):
                    cand_p = os.path.join(queue_dir, qf)
                    try:
                        qd_c = json.load(open(cand_p, "r", encoding="utf-8")) or {}
                        if qd_c.get("youtube_video_id") == vid:
                            pkg_p = cand_p
                            break
                    except Exception:
                        pass

        pkg_d = {}
        is_sched_unreleased = False
        if pkg_p and os.path.exists(pkg_p):
            try:
                pkg_d = json.load(open(pkg_p, "r", encoding="utf-8")) or {}
                sched_s = pkg_d.get("publish_at") or pkg_d.get("scheduled_publish_at") or pkg_d.get("scheduled_iso") or ""
                if sched_s:
                    dt_s = datetime.fromisoformat(str(sched_s).replace("Z", "+00:00"))
                    if dt_s.tzinfo is None:
                        dt_s = dt_s.replace(tzinfo=timezone.utc)
                    if dt_s > now_utc:
                        is_sched_unreleased = True
            except Exception:
                pass

        action_needed = "re_shield_before_release" if is_sched_unreleased else "manual_review_or_studio_erase_song"
        existing = queue_map.get(vid) or {}
        if existing.get("status") == "resolved":
            continue

        queue_map[vid] = {
            "video_id": vid,
            "game_title": row.get("game_title") or pkg_d.get("game_title", ""),
            "part_num": row.get("part_num") or pkg_d.get("part_num"),
            "title": row.get("title") or pkg_d.get("title", ""),
            "package_path": pkg_p,
            "detected_at": existing.get("detected_at") or row.get("checked_at") or now_utc.isoformat(),
            "last_checked_at": row.get("checked_at") or now_utc.isoformat(),
            "is_scheduled_unreleased": is_sched_unreleased,
            "claims": row.get("claims") or existing.get("claims") or [],
            "status": "pending_action",
            "action_needed": action_needed,
        }
        if is_new:
            newly_added += 1
            if base_dir == BASE_DIR:
                emit_deduped_health_alert(
                    f"copyright_claim_{vid}",
                    "YouTube Content ID Claim Detected",
                    f"{queue_map[vid]['title'][:70]} ({vid}) — {action_needed}",
                    cooldown_hours=24.0,
                )
        if is_sched_unreleased and pkg_p and os.path.exists(pkg_p) and not pkg_d.get("copyright_claim_hold"):
            pkg_d["copyright_claim_hold"] = True
            pkg_d["copyright_claim_action_needed"] = action_needed
            tmp_pk = f"{pkg_p}.tmp.{os.getpid()}"
            with open(tmp_pk, "w", encoding="utf-8") as fw:
                json.dump(pkg_d, fw, indent=2)
            os.replace(tmp_pk, pkg_p)
            held_scheduled += 1

    tmp_cf = f"{claims_file}.tmp.{os.getpid()}"
    with open(tmp_cf, "w", encoding="utf-8") as cw:
        json.dump(queue_map, cw, indent=2)
    os.replace(tmp_cf, claims_file)
    return {"total_claims": len(queue_map), "newly_added": newly_added, "held_scheduled": held_scheduled, "claims_file": claims_file}


def write_daily_pipeline_digest(force: bool = False, base_dir: str = BASE_DIR) -> str | None:
    """Writes a concise once-daily markdown health summary to `logs/daily_pipeline_digest.md`."""
    logs_dir = os.path.join(base_dir, "logs")
    queue_dir = os.path.join(base_dir, "upload_queue")
    os.makedirs(logs_dir, exist_ok=True)
    today_str = datetime.now().strftime("%Y-%m-%d")
    stamp_p = os.path.join(logs_dir, ".daily_digest_date.txt")
    digest_p = os.path.join(logs_dir, "daily_pipeline_digest.md")
    if not force and os.path.exists(stamp_p) and os.path.exists(digest_p):
        try:
            if open(stamp_p, "r", encoding="utf-8").read().strip() == today_str:
                return digest_p
        except Exception:
            pass

    counts = {"ready_for_upload": 0, "awaiting_complete_package": 0, "uploaded": 0, "failed": 0}
    if os.path.isdir(queue_dir):
        for fn in os.listdir(queue_dir):
            if fn.startswith("package_") and fn.endswith(".json"):
                try:
                    st = (json.load(open(os.path.join(queue_dir, fn), "r", encoding="utf-8")) or {}).get("status", "unknown")
                    if st in counts:
                        counts[st] += 1
                except Exception:
                    pass

    def _json_len(p):
        if os.path.exists(p):
            try:
                v = json.load(open(p, "r", encoding="utf-8"))
                return len(v) if isinstance(v, (list, dict)) else 0
            except Exception:
                return 0
        return 0

    poster_regen_cnt = _json_len(os.path.join(queue_dir, "pending_poster_regen.json"))
    meta_sync_cnt = _json_len(os.path.join(queue_dir, "pending_metadata_sync.json"))
    claims_cnt = _json_len(os.path.join(logs_dir, "copyright_claims_action_queue.json"))

    shorts_ready = 0
    sh_p = os.path.join(queue_dir, "shorts_schedule.json")
    if os.path.exists(sh_p):
        try:
            sh_data = json.load(open(sh_p, "r", encoding="utf-8"))
            sh_items = sh_data if isinstance(sh_data, list) else (sh_data.get("shorts") or [])
            shorts_ready = sum(1 for it in sh_items if it.get("status") in ("ready", "pending", "queued"))
        except Exception:
            pass

    gem_today = {}
    gem_p = os.path.join(logs_dir, "gemini_spend_ledger.json")
    if os.path.exists(gem_p):
        try:
            gem_today = (json.load(open(gem_p, "r", encoding="utf-8")).get("daily") or {}).get(today_str, {})
        except Exception:
            pass

    q_lines = []
    try:
        for tname, trem in (QuotaLedger().get_all_remaining() or {}).items():
            q_lines.append(f"- `{tname}`: {trem} units remaining")
    except Exception:
        pass

    quarantine_files = []
    q_root = os.path.join(base_dir, "quarantine")
    if os.path.isdir(q_root):
        for root_q, _, files_q in os.walk(q_root):
            for fq in files_q:
                if not fq.startswith("."):
                    quarantine_files.append(os.path.relpath(os.path.join(root_q, fq), base_dir))

    x_status = "enabled"
    try:
        from twitter_publisher import is_x_auto_post_enabled
        x_status = "enabled" if is_x_auto_post_enabled() else "paused (`ENABLE_X_AUTO_POST=0`, local copy still active)"
    except Exception:
        pass

    local_llm_line = "- Today Local Gemma 4 (Ollama): unavailable"
    try:
        from local_llm_router import get_local_llm_daily_summary, is_local_gemma4_enabled
        if not is_local_gemma4_enabled():
            local_llm_line = "- Today Local Gemma 4 (Ollama): disabled (`ENABLE_LOCAL_GEMMA4=0`)"
        else:
            ll_sum = get_local_llm_daily_summary(today_str, ledger_path=os.path.join(logs_dir, "local_llm_usage.json"))
            local_llm_line = (
                f"- Today Local Gemma 4 (Ollama): `{int(ll_sum.get('calls', 0))}` calls (`$0.00`) "
                f"| model=`{ll_sum.get('active_model', 'gemma4:e4b')}`"
            )
    except Exception:
        pass

    md_lines = [
        f"# Silent Archive Daily Pipeline Digest ({today_str})",
        "",
        f"- Generated: `{datetime.now(timezone.utc).isoformat()}` (PID `{os.getpid()}`)",
        f"- Long-Form Queue: `ready_for_upload={counts['ready_for_upload']}`, `awaiting_complete_package={counts['awaiting_complete_package']}`, `uploaded={counts['uploaded']}`, `failed={counts['failed']}`",
        f"- Pending Watercolor Poster Regen: `{poster_regen_cnt}` | Pending YouTube Metadata Sync: `{meta_sync_cnt}`",
        f"- Shorts Queue Remaining: `{shorts_ready}`",
        f"- Today Gemini Spend: `${float(gem_today.get('estimated_usd', 0.0)):.4f}` | Images: `{int(gem_today.get('images', 0))}/5` | Calls: `{int(gem_today.get('calls', 0))}`",
        local_llm_line,
        f"- X/Twitter Auto-Post: {x_status}",
        f"- Action-Needed Content ID Claims (`logs/copyright_claims_action_queue.json`): `{claims_cnt}`",
        f"- Quarantined Files (`quarantine/`): `{len(quarantine_files)}`",
        "",
        "## YouTube Quota Tokens",
        *(q_lines or ["- unavailable"]),
    ]
    if quarantine_files:
        md_lines.extend(["", "## Quarantined Files", *[f"- `{qf}`" for qf in quarantine_files[:20]]])

    tmp_d = f"{digest_p}.tmp.{os.getpid()}"
    with open(tmp_d, "w", encoding="utf-8") as df:
        df.write("\n".join(md_lines) + "\n")
    os.replace(tmp_d, digest_p)
    tmp_st = f"{stamp_p}.tmp.{os.getpid()}"
    with open(tmp_st, "w", encoding="utf-8") as sf:
        sf.write(today_str)
    os.replace(tmp_st, stamp_p)
    return digest_p

def clean_deleted_playlist_items(max_deletes: int = 20, force: bool = False, base_dir: str = BASE_DIR) -> dict:
    """
    Once-daily YouTube playlist hygiene pass that removes any `'Deleted video'` / unavailable stubs
    while preserving at least 1,500 quota units on the selected token.
    """
    logs_dir = os.path.join(base_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    today_str = datetime.now().strftime("%Y-%m-%d")
    stamp_p = os.path.join(logs_dir, ".playlist_hygiene_date.txt")
    if not force and os.path.exists(stamp_p):
        try:
            if open(stamp_p, "r", encoding="utf-8").read().strip() == today_str:
                return {"skipped": "already_ran_today", "deleted": 0}
        except Exception:
            pass

    ledger = QuotaLedger()
    all_rem = ledger.get_all_remaining() or {}
    if not all_rem:
        return {"skipped": "no_quota_token", "deleted": 0}
    best_tok, best_rem = max(all_rem.items(), key=lambda kv: int(kv[1]))
    if int(best_rem) < 1500:
        return {"skipped": "low_quota_reserve", "deleted": 0, "remaining": best_rem}

    yt_svc = get_authenticated_service(preferred_token=os.path.join(base_dir, best_tok))
    if not yt_svc:
        return {"skipped": "auth_unavailable", "deleted": 0}

    playlists = []
    ptok = None
    while True:
        pr = yt_svc.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=ptok).execute()
        ledger.record_usage(best_tok, "list")
        playlists.extend(pr.get("items") or [])
        ptok = pr.get("nextPageToken")
        if not ptok:
            break

    deleted_count = 0
    cleaned_playlists = []
    for pl in playlists:
        if deleted_count >= max_deletes:
            break
        pl_id = pl.get("id")
        pl_title = (pl.get("snippet") or {}).get("title", pl_id)
        if not pl_id:
            continue
        pl_items = []
        itok = None
        while True:
            ir = yt_svc.playlistItems().list(part="snippet,contentDetails", playlistId=pl_id, maxResults=50, pageToken=itok).execute()
            ledger.record_usage(best_tok, "list")
            pl_items.extend(ir.get("items") or [])
            itok = ir.get("nextPageToken")
            if not itok:
                break
        vids = [it["contentDetails"]["videoId"] for it in pl_items if (it.get("contentDetails") or {}).get("videoId")]
        live_set = set()
        for i in range(0, len(vids), 50):
            batch = vids[i:i + 50]
            if batch:
                vr = yt_svc.videos().list(part="id", id=",".join(batch)).execute()
                ledger.record_usage(best_tok, "list")
                for v in vr.get("items") or []:
                    if v.get("id"):
                        live_set.add(v["id"])
        removed_here = 0
        for it in pl_items:
            if deleted_count >= max_deletes:
                break
            vid = (it.get("contentDetails") or {}).get("videoId")
            cur_rem = int((ledger.get_all_remaining() or {}).get(best_tok, 0))
            if cur_rem < 1500:
                break
            if vid and vid not in live_set:
                try:
                    yt_svc.playlistItems().delete(id=it["id"]).execute()
                    ledger.record_usage(best_tok, "delete")
                    deleted_count += 1
                    removed_here += 1
                except Exception as del_err:
                    logger.warning(f"⚠️ [PLAYLIST HYGIENE] Failed removing {vid} from {pl_title}: {del_err}")
        if removed_here:
            cleaned_playlists.append(f"{pl_title} (-{removed_here})")

    try:
        tmp_st = f"{stamp_p}.tmp.{os.getpid()}"
        with open(tmp_st, "w", encoding="utf-8") as sf:
            sf.write(today_str)
        os.replace(tmp_st, stamp_p)
    except Exception:
        pass
    if deleted_count:
        logger.info(f"🧹 [PLAYLIST HYGIENE] Removed {deleted_count} deleted video stub(s): {cleaned_playlists}")
    return {"deleted": deleted_count, "cleaned": cleaned_playlists, "playlists_scanned": len(playlists)}


def acquire_instance_lock():
    """Acquires a single-instance file lock using fcntl to prevent duplicate watcher daemons."""
    try:
        lock_fd = open(LOCK_FILE, "w")
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_fd.write(f"{os.getpid()}\n")
        lock_fd.flush()
        return lock_fd
    except (BlockingIOError, IOError):
        logger.error("🛑 [LOCK CONFLICT] Another instance of video_folder_watcher is already active!")
        send_macos_notification("Watcher Collision", "Another folder watcher instance is already running.", sound="Basso")
        sys.exit(1)

def write_heartbeat(status="IDLE", current_file=None, last_success=None, details=None):
    """Writes a persistent heartbeat JSON file for real-time monitoring and dashboards."""
    try:
        ledger = QuotaLedger()
        active_units = ledger.data.get("tokens", {}).get(ACTIVE_TOKEN_NAME, {}).get("remaining", 10000)
        unprocessed_candidates = []
        if os.path.exists(WATCH_DIR):
            for f in os.listdir(WATCH_DIR):
                if not f.startswith(".") and f != "keyframes" and f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm", ".icloud")):
                    unprocessed_candidates.append(f)
        
        heartbeat_data = {
            "status": status,
            "pid": os.getpid(),
            "last_heartbeat": datetime.now(timezone.utc).isoformat(),
            "current_file": current_file,
            "last_successful_upload": last_success,
            "active_token": ACTIVE_TOKEN_NAME,
            "quota_units_remaining": active_units,
            "unprocessed_count": len(unprocessed_candidates),
            "details": details or {}
        }
        with open(HEARTBEAT_FILE, "w") as f:
            json.dump(heartbeat_data, f, indent=2)
    except Exception:
        pass

def install_launchd_service():
    """Registers com.silentarchive.folderwatcher as a native macOS user daemon."""
    plist_dir = os.path.expanduser("~/Library/LaunchAgents")
    os.makedirs(plist_dir, exist_ok=True)
    plist_path = os.path.join(plist_dir, "com.silentarchive.folderwatcher.plist")
    python_bin = sys.executable
    script_path = os.path.abspath(__file__)
    working_dir = BASE_DIR
    stdout_log = os.path.join(LOGS_DIR, "launchd_stdout.log")
    stderr_log = os.path.join(LOGS_DIR, "launchd_stderr.log")

    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.silentarchive.folderwatcher</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python_bin}</string>
        <string>{script_path}</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{working_dir}</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{stdout_log}</string>
    <key>StandardErrorPath</key>
    <string>{stderr_log}</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
</dict>
</plist>
"""
    with open(plist_path, "w") as f:
        f.write(plist_content)
    
    subprocess.run(["launchctl", "unload", plist_path], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    res = subprocess.run(["launchctl", "load", plist_path], capture_output=True, text=True)
    if res.returncode == 0:
        print(f"✅ Successfully registered and started LaunchAgent: {plist_path}")
        print("The Silent Archive folder watcher is now running automatically in the background.")
        send_macos_notification("Service Installed", "The Silent Archive folder watcher daemon is active.")
    else:
        print(f"⚠️ Installed plist to {plist_path}, but launchctl reported: {res.stderr}")

def uninstall_launchd_service():
    """Unloads and removes the com.silentarchive.folderwatcher daemon."""
    plist_path = os.path.expanduser("~/Library/LaunchAgents/com.silentarchive.folderwatcher.plist")
    if os.path.exists(plist_path):
        subprocess.run(["launchctl", "unload", plist_path], check=False)
        os.remove(plist_path)
        print(f"✅ Successfully uninstalled LaunchAgent: {plist_path}")
        send_macos_notification("Service Uninstalled", "The Silent Archive folder watcher daemon was stopped.")
    else:
        print(f"ℹ️ No LaunchAgent found at {plist_path}")

def print_status():
    """Displays human-readable status from the watcher heartbeat."""
    if os.path.exists(HEARTBEAT_FILE):
        try:
            with open(HEARTBEAT_FILE) as f:
                hb = json.load(f)
            print("\n" + "="*55)
            print("THE SILENT GAME ARCHIVE — FOLDER WATCHER STATUS")
            print("="*55)
            print(f"Daemon Status:       {hb.get('status')}")
            print(f"Process PID:         {hb.get('pid')}")
            print(f"Last Heartbeat:      {hb.get('last_heartbeat')}")
            print(f"Active Auth Token:   {hb.get('active_token')}")
            print(f"Quota Remaining:     {hb.get('quota_units_remaining'):,} units")
            print(f"Current Activity:    {hb.get('current_file') or 'Idle (Awaiting footage)'}")
            print(f"Last Success:        {hb.get('last_successful_upload') or 'None yet'}")
            print(f"Unprocessed Queue:   {hb.get('unprocessed_count')} file(s)")
            print("="*55 + "\n")
        except Exception as e:
            print(f"Error reading heartbeat file: {e}")
    else:
        print("No heartbeat file found. Is the folder watcher running?")

FONT_PATH = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
if not os.path.exists(FONT_PATH):
    FONT_PATH = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")

COLOR_THEMES = {
    "purple": {"text": (235, 170, 255), "stroke": (45, 10, 60), "glow": (190, 80, 255, 180)},
    "green": {"text": (130, 255, 180), "stroke": (10, 45, 25), "glow": (30, 220, 120, 180)},
    "gold": {"text": (255, 215, 60), "stroke": (60, 25, 5), "glow": (255, 170, 20, 180)},
    "cyan": {"text": (130, 240, 255), "stroke": (10, 40, 55), "glow": (0, 200, 255, 180)},
    "fire": {"text": (255, 150, 40), "stroke": (70, 15, 5), "glow": (255, 80, 20, 180)}
}

ACTIVE_TOKEN_NAME = "token_secondary.json"
_LAST_OAUTH_ALERT_TS = 0.0
_LAST_PARTIAL_OAUTH_WRITE_TS = 0.0
_VERIFIED_TOKEN_CHANNEL_CACHE = {}  # {token_abs_path: mtime_float}


def _discover_all_token_paths():
    """Returns ordered list of absolute paths for all configured usable token*.json files."""
    try:
        from quota_ledger import discover_token_files
        names = discover_token_files(BASE_DIR)
        paths = [os.path.join(BASE_DIR, n) for n in names if os.path.exists(os.path.join(BASE_DIR, n))]
        if paths:
            return paths
    except Exception:
        pass
    return [p for p in (TOKEN_FILE, TOKEN_FALLBACK) if os.path.exists(p)]


def trigger_automatic_oauth_reauth_alert(open_browser=True, unhealthy_tokens=None):
    """
    Whenever YouTube OAuth tokens expire or return invalid_grant:
    1. Ensures background local callback servers are listening on localhost:8080 (Primary -> token.json),
       localhost:8081 (Secondary -> token_secondary.json), and 8082+ for any client_secret_N.json slots.
    2. Writes the exact clickable Google OAuth authorization links to YOUTUBE_AUTH_REQUIRED.md.
    3. Fires a macOS desktop notification + opens the authorization URL automatically (at most once per 2 hours when open_browser=True).
    """
    global _LAST_OAUTH_ALERT_TS
    import shutil
    now_ts = time.time()

    lsof_bin = shutil.which("lsof") or "/usr/sbin/lsof"

    def _port_listening(p):
        if os.path.exists(lsof_bin):
            try:
                r = subprocess.run(
                    [lsof_bin, "-nP", f"-iTCP:{int(p)}", "-sTCP:LISTEN", "-t"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                return r.returncode == 0 and bool(r.stdout.strip())
            except Exception:
                return False
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", p)) == 0:
                try:
                    s.sendall(b"GET /ping HTTP/1.0\r\nHost: localhost\r\n\r\n")
                except Exception:
                    pass
                return True
            return False

    reauth_script = os.path.join(BASE_DIR, "reauth.py")
    slot_specs = [
        ("Primary (token.json)", ["--primary"], 8080, "token.json"),
        ("Secondary (token_secondary.json)", ["--secondary"], 8081, "token_secondary.json"),
    ]
    for fn in sorted(os.listdir(BASE_DIR)):
        m_cs = re.match(r"^client_secret_(\d+)\.json$", fn)
        if m_cs:
            s_num = int(m_cs.group(1))
            if s_num >= 3:
                slot_specs.append((f"Slot {s_num} (token_{s_num}.json)", ["--slot", str(s_num)], 8079 + s_num, f"token_{s_num}.json"))

    if unhealthy_tokens is not None:
        filtered_specs = [spec for spec in slot_specs if spec[3] in unhealthy_tokens]
        if filtered_specs:
            slot_specs = filtered_specs

    links = {}
    for label, flags, port, _tok_fn in slot_specs:
        log_p = os.path.join(LOGS_DIR, f"reauth_{port}.log")
        if not _port_listening(port):
            start_offset = os.path.getsize(log_p) if os.path.exists(log_p) else 0
            try:
                with open(log_p, "a") as lf:
                    subprocess.Popen(
                        [sys.executable, reauth_script, *flags, "--port", str(port)],
                        cwd=BASE_DIR,
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                deadline = time.time() + 3.0
                while time.time() < deadline:
                    time.sleep(0.15)
                    if os.path.exists(log_p) and os.path.getsize(log_p) > start_offset:
                        with open(log_p, "r", encoding="utf-8", errors="ignore") as rf:
                            rf.seek(start_offset)
                            if "https://accounts.google.com/" in rf.read():
                                break
            except Exception as e:
                logger.warning(f"Failed to start local OAuth callback server on port {port}: {e}")

        try:
            out = subprocess.check_output(
                [sys.executable, reauth_script, *flags, "--port", str(port), "--get-url"],
                cwd=BASE_DIR,
                text=True,
                timeout=10,
            )
            for line in out.splitlines():
                if line.strip().startswith("https://accounts.google.com/"):
                    links[label] = (port, line.strip())
                    break
        except Exception as e:
            logger.warning(f"Failed to generate OAuth URL for {label}: {e}")

    if links:
        md_path = os.path.join(BASE_DIR, "YOUTUBE_AUTH_REQUIRED.md")
        md_lines = [
            "# 🔑 YouTube OAuth Re-Authentication Required",
            "",
            "One or more YouTube OAuth tokens expired (`invalid_grant`).",
            "Local callback servers are actively listening right now — click the link(s) below and select **The Silent Game Archive** brand account:",
            "",
        ]
        for label, (port, url) in links.items():
            md_lines.append(f"### {label} (Listening on `http://localhost:{port}/`)")
            md_lines.append(f"- **Click to Authorize:** [{label} Google OAuth Link]({url})")
            md_lines.append(f"- Raw URL: `{url}`")
            md_lines.append("")
        try:
            with open(md_path, "w") as f:
                f.write("\n".join(md_lines))
        except Exception:
            pass

        if open_browser and (now_ts - _LAST_OAUTH_ALERT_TS >= 7200):
            _LAST_OAUTH_ALERT_TS = now_ts
            first_url = next(iter(links.values()))[1]
            logger.error(f"🚨 YOUTUBE OAUTH TOKEN EXPIRED! Click to re-authenticate: {first_url}")
            try:
                subprocess.run([
                    "osascript", "-e",
                    'display notification "YouTube OAuth Token Expired! Browser opened & link saved to YOUTUBE_AUTH_REQUIRED.md" with title "The Silent Game Archive" sound name "Glass"'
                ], check=False, timeout=5)
                subprocess.run(["open", first_url], check=False, timeout=5)
            except Exception:
                pass


def get_authenticated_service(preferred_token=None, expected_channel_id=None):
    global ACTIVE_TOKEN_NAME, _LAST_PARTIAL_OAUTH_WRITE_TS
    target_cid = str(expected_channel_id or SILENT_ARCHIVE_CHANNEL_ID).strip()
    strict_single_channel = bool(expected_channel_id and target_cid != SILENT_ARCHIVE_CHANNEL_ID)
    tokens_to_try = [preferred_token] if preferred_token else []
    if not strict_single_channel:
        for tf in _discover_all_token_paths():
            if tf not in tokens_to_try:
                tokens_to_try.append(tf)

    try:
        from quota_ledger import discover_all_token_files, _is_token_usable
        all_tok_names = discover_all_token_files(BASE_DIR)
        unhealthy_names = [tn for tn in all_tok_names if not _is_token_usable(os.path.join(BASE_DIR, tn))]
    except Exception:
        unhealthy_names = []

    for tf in tokens_to_try:
        if tf and os.path.exists(tf):
            try:
                creds = Credentials.from_authorized_user_file(tf)
                if creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    try:
                        from youtube_uploader import save_oauth_token_atomic
                        save_oauth_token_atomic(tf, creds)
                    except Exception:
                        pass
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                cur_mtime = os.path.getmtime(tf)
                cache_key = f"{tf}::{target_cid}"
                if _VERIFIED_TOKEN_CHANNEL_CACHE.get(cache_key) == cur_mtime:
                    if not strict_single_channel:
                        ACTIVE_TOKEN_NAME = os.path.basename(tf)
                        if unhealthy_names and (time.time() - _LAST_PARTIAL_OAUTH_WRITE_TS >= 1800 or not os.path.exists(os.path.join(BASE_DIR, "YOUTUBE_AUTH_REQUIRED.md"))):
                            _LAST_PARTIAL_OAUTH_WRITE_TS = time.time()
                            trigger_automatic_oauth_reauth_alert(open_browser=False, unhealthy_tokens=unhealthy_names)
                    return yt
                res = yt.channels().list(mine=True, part="id,snippet").execute()
                items = res.get("items", [])
                if items and items[0]["id"] == target_cid:
                    _VERIFIED_TOKEN_CHANNEL_CACHE[cache_key] = cur_mtime
                    if not strict_single_channel:
                        ACTIVE_TOKEN_NAME = os.path.basename(tf)
                        md_path = os.path.join(BASE_DIR, "YOUTUBE_AUTH_REQUIRED.md")
                        if not unhealthy_names:
                            if os.path.exists(md_path):
                                try:
                                    os.remove(md_path)
                                except Exception:
                                    pass
                        elif time.time() - _LAST_PARTIAL_OAUTH_WRITE_TS >= 1800 or not os.path.exists(md_path):
                            _LAST_PARTIAL_OAUTH_WRITE_TS = time.time()
                            trigger_automatic_oauth_reauth_alert(open_browser=False, unhealthy_tokens=unhealthy_names)
                    return yt
            except Exception as e:
                _VERIFIED_TOKEN_CHANNEL_CACHE.pop(f"{tf}::{target_cid}", None)
                logger.warning(f"Failed to authenticate with {os.path.basename(tf)} for {target_cid}: {e}")
    if strict_single_channel:
        raise RuntimeError(f"Channel '{target_cid}' token authentication failed (token={preferred_token})!")
    trigger_automatic_oauth_reauth_alert(open_browser=True)
    raise RuntimeError("Could not authenticate YouTube API for The Silent Game Archive!")

def get_next_afk_part_num(
    channel_key: str = "mobile",
    queue_dir: str = QUEUE_DIR,
    schedule_state_file: str = SCHEDULE_STATE_FILE,
    processed_base: str = PROCESSED_BASE,
):
    max_part = 0
    if channel_key == "mobile":
        if os.path.exists(queue_dir):
            for f in os.listdir(queue_dir):
                if not (f.startswith("package_AFK_Journey") and f.endswith(".json")):
                    continue
                try:
                    with open(os.path.join(queue_dir, f), "r", encoding="utf-8") as qf:
                        qd = json.load(qf)
                    if (qd.get("target_channel_key") or "main") != "mobile":
                        continue
                    p_val = qd.get("part_num") or qd.get("part")
                    if p_val:
                        max_part = max(max_part, int(float(p_val)))
                except Exception:
                    pass
        if os.path.exists(schedule_state_file):
            try:
                with open(schedule_state_file, "r", encoding="utf-8") as sf:
                    state = json.load(sf)
                for it in state.get("scheduled_items", []):
                    if (
                        it.get("game_title") == "AFK Journey"
                        and (it.get("target_channel_key") or "main") == "mobile"
                        and it.get("part")
                    ):
                        try:
                            max_part = max(max_part, int(float(it.get("part"))))
                        except (ValueError, TypeError):
                            pass
            except Exception:
                pass
        return max_part + 1

    proc_dir = os.path.join(processed_base, "AFK_Journey")
    if os.path.exists(proc_dir):
        for f in os.listdir(proc_dir):
            m = re.search(r"part\s*(\d+)", f, re.IGNORECASE)
            if m:
                max_part = max(max_part, int(m.group(1)))

    if os.path.exists(queue_dir):
        for f in os.listdir(queue_dir):
            m_q = re.search(r"package_AFK_Journey_Part_(\d+)\.json", f, re.IGNORECASE)
            if m_q:
                max_part = max(max_part, int(m_q.group(1)))

    if os.path.exists(schedule_state_file):
        try:
            with open(schedule_state_file, "r", encoding="utf-8") as sf:
                state = json.load(sf)
                for it in state.get("scheduled_items", []):
                    if it.get("game_title") == "AFK Journey" and it.get("part"):
                        try:
                            max_part = max(max_part, int(it.get("part")))
                        except (ValueError, TypeError):
                            pass
        except Exception:
            pass
    return max_part + 1

def is_priority_launch_game(name: str) -> bool:
    """Returns True for launch-priority Grand Theft Auto VI / Vice City / Leonida titles or filenames."""
    low = (name or "").lower()
    if not low:
        return False
    if any(k in low for k in ("grand theft auto", "grand_theft_auto", "vice city", "leonida", "gta_vi", "gta_6", "gtavi", "gta6")):
        return True
    return bool(re.search(r"\bgta[\s_-]*(?:vi|6)\b", low))


GAME_SIGNATURES = {
    "Grand Theft Auto VI": {
        "keywords": [
            "grand theft auto vi", "grand theft auto 6", "grand_theft_auto_vi", "grand_theft_auto_6",
            "gta vi", "gta 6", "gta_vi", "gta_6", "gtavi", "gta6", "vice city", "leonida"
        ],
        "ocr_keywords": [
            "vice city", "leonida", "lucia", "jason", "leonida keys", "port gellhorn",
            "grassrivers", "mount kalaga", "vice beach", "ocean beach", "wasted", "busted",
            "rockstar games", "starfish island", "vice-dale", "ambrosia"
        ],
        "is_mobile": False,
        "playlist_id": "PLS0Rl7paVxB0"
    },
    "AFK Journey": {
        "keywords": ["afk", "esperia", "journey"],
        "ocr_keywords": [
            "esperia", "resonance", "dream realm", "farlight", "lilith", "synergy",
            "recruitment", "ascension", "celestial", "hypogean", "dura", "phantimal",
            "radiant spire", "gloommaw", "gravebloom", "nameless shade", "season tower",
            "auto battling", "veil of memories"
        ],
        "is_mobile": True,
        "playlist_id": "PLfbXkLd7HSzY"
    },
    "Marvel Rivals": {
        "keywords": ["rivals", "marvel rivals", "marvel"],
        "ocr_keywords": [
            "tokyo 2099", "klyntar", "ygdrasil", "doctor strange", "iron man",
            "galacta", "hulk", "spider-man", "magneto", "cerebro", "chronovium",
            "dueling ground", "hydra erebus", "vampire army"
        ],
        "is_mobile": False,
        "playlist_id": "PLJlOxu5x-3Ec"
    },
    "Two-Point Museum": {
        "keywords": ["two-point museum", "two point museum", "museum"],
        "ocr_keywords": [
            "two point", "museum", "exhibition", "donation", "curator", "relic", "tourist", "archaeology"
        ],
        "is_mobile": False,
        "playlist_id": "PLDxI7x4hbaqA"
    },
    "Aniimo": {
        "keywords": ["aniimo"],
        "ocr_keywords": [
            "aniimo", "sanctum", "spark", "bloomville", "faction"
        ],
        "is_mobile": False,
        "playlist_id": "PLG_LksuV0E0g"
    },
    "It Takes Two": {
        "keywords": ["it takes two", "takes two"],
        "ocr_keywords": [
            "it takes two", "cody and may", "dr. hakim", "book of love", "rose's room", "the shed"
        ],
        "is_mobile": False,
        "playlist_id": "PLX412COBVGCM"
    },
    "Clicky Islands": {
        "keywords": ["clicky islands", "clicky_islands"],
        "ocr_keywords": [
            "clicky islands", "ship cargo", "click strength", "new island stage",
            "primitive tower", "barrel workshop", "sweet bakery", "scarecrow token", "jam factory"
        ],
        "is_mobile": False,
        "playlist_id": "PLdt0S97v2RS4"
    },
    "The Witcher 3: Wild Hunt": {
        "keywords": ["witcher", "wild hunt"],
        "ocr_keywords": [
            "geralt", "witcher", "gwent", "nilfgaard", "novigrad", "skellige", "white wolf", "yennefer", "ciri"
        ],
        "is_mobile": False,
        "playlist_id": "PLDqNA5KeNnsU"
    },
    "Crimson Desert": {
        "keywords": ["crimson desert", "crimson"],
        "ocr_keywords": [
            "pywel", "kliff", "greymane", "hernand", "pailune"
        ],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o"
    },
    "Hell Is Us": {
        "keywords": ["hell is us"],
        "ocr_keywords": [
            "calamity", "hollow", "monolith", "trench", "remi", "pal", "drone"
        ],
        "is_mobile": False,
        "playlist_id": "PLHkwbt1wOMG4"
    },
    "Ball X Pit": {
        "keywords": ["ball x pit", "ball pit"],
        "ocr_keywords": ["ball x pit", "tier fusion", "void chamber", "descent into the pit"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w"
    },
    "RuneScape: Dragonwilds": {
        "keywords": ["runescape", "dragonwilds"],
        "ocr_keywords": ["runescape", "dragonwilds", "survival"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh"
    },
    "Cyberpunk 2077": {
        "keywords": ["cyberpunk 2077", "cyberpunk", "cp2077"],
        "ocr_keywords": ["night city", "arasaka", "johnny", "silverhand", "fixer", "ripperdoc", "braindance", "watson", "badlands"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn"
    },
    "Stray": {
        "keywords": ["stray"],
        "ocr_keywords": ["walled city", "b-12", "zurks", "momo", "clementina", "antvillage", "midtown", "sewers"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThvraGv082oTi4R0eEUUSqrP"
    },
    "Little Nightmares II": {
        "keywords": ["little nightmares ii", "little nightmares 2", "little nightmares"],
        "ocr_keywords": ["mono", "six", "pale city", "hunter", "thin man", "signal tower", "teacher", "doctor"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThvMbjxCcxx1YA0PnuRcOjGv"
    },
    "Watch Dogs: Legion": {
        "keywords": ["watch dogs: legion", "watch dogs legion", "watch dogs"],
        "ocr_keywords": ["dedsec", "albion", "zero-day", "london", "camden", "westminster", "clan kelley"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThvtc3qD7iE-mN31Y4e7_v0P"
    },
    "Marvel's Spider-Man 2": {
        "keywords": ["spider-man 2", "spiderman 2", "spider man 2"],
        "ocr_keywords": ["peter parker", "miles morales", "kraven", "venom", "symbiote", "brooklyn", "queens"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThv_Spiderman2_Archive"
    },
    "The Outer Worlds": {
        "keywords": ["the outer worlds", "outer worlds"],
        "ocr_keywords": ["halcyon", "spacer's choice", "groundbreaker", "monarch", "edgewater", "phineas", "unreliable"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThu_OuterWorlds_Archive"
    },
    "Two-Point Hospital": {
        "keywords": ["two-point hospital", "two point hospital"],
        "ocr_keywords": ["two point hospital", "cure", "diagnosis", "lightheadedness", "pandemia", "general practitioner", "nurse"],
        "is_mobile": False,
        "playlist_id": "PLLAN0KBpxe3s"
    },
    "Click The Button": {
        "keywords": ["click the button", "click button"],
        "ocr_keywords": ["click the button", "clicks per second", "auto clicker", "button skin"],
        "is_mobile": False,
        "playlist_id": "PLRI3AR4qNDPE"
    },
    "Shred Dead": {
        "keywords": ["shred dead", "shreddead", "2912763554", "2912795739"],
        "ocr_keywords": [
            "shred dead", "shreddead", "rotten zombie", "rifleman - 5.56", "rifleman - 7.62",
            "shotgunner", "crossbowman", "flamethrower", "your weapon: machine gun",
            "ctrl + click sell item", "auto-sell new items", "drop item here to sell", "show stats"
        ],
        "is_mobile": False,
        "playlist_id": ""
    },
    "PlinkIdle": {
        "keywords": ["plinkidle", "plink idle", "2026-11-03 01-11-07", "2026-11-03_01-11-07", "2026-11-04 13-12-08", "2026-11-04_13-12-08"],
        "ocr_keywords": [
            "plinkidle", "autoball upgrades", "peg upgrades", "drop button", "stage 2-0", "stage 5-1", "stage 6-2"
        ],
        "is_mobile": False,
        "playlist_id": ""
    },
    "Dying Light": {
        "keywords": ["dying light"],
        "ocr_keywords": ["harran", "kyle crane", "volatile", "airdrop", "rais", "slums", "brecken"],
        "is_mobile": False,
        "playlist_id": "PLI_33jKpBThuZ551N635ZMpYcJc2aEQjX"
    },
    "Poppy Playtime: Chapter 1": {
        "keywords": ["poppy playtime: chapter 1", "poppy playtime_ chapter 1", "poppy playtime chapter 1", "poppy playtime"],
        "ocr_keywords": ["playtime co", "huggy wuggy", "grabpack", "make-a-friend", "elliot ludwig", "poppy"],
        "is_mobile": False,
        "is_full_playthrough": True,
        "playlist_id": "PLF15mCKZXT4k"
    },
    "Call of Duty: Modern Warfare 4 Multiplayer": {
        "keywords": ["modern warfare 4 multiplayer", "mw4 multiplayer", "call of duty multiplayer", "cod multiplayer", "cod mw4 multiplayer", "cod_mw4_multiplayer", "road to prestige", "road to master prestige", "_mp_split"],
        "ocr_keywords": [
            "hardpoint", "domination", "team deathmatch", "kill confirmed", "search and destroy",
            "inflation", "cash collected", "create a class", "edit custom class", "iso nightshade",
            "gunsmith", "lethal reach", "high alert", "hardline", "quick fix",
            "frontline", "nautical", "passenger cabin", "killstreak", "multiplayer", "gunfight"
        ],
        "is_mobile": False,
        "prestige_target": 1,
        "series_arc_title": "Road to Master Prestige",
        "playlist_id": "PLCroiscNGaGQ"
    },
    "Call of Duty: Modern Warfare 4 DMZ": {
        "keywords": ["modern warfare 4 dmz", "mw4 dmz", "call of duty dmz", "cod dmz", "cod mw4 dmz", "cod_mw4_dmz", "_dmz_split"],
        "ocr_keywords": [
            "dmz orders", "radiation countdown", "toxic gas spreading", "hostiles killed",
            "operation silent ledger", "operation shopping hacks", "operation special delivery",
            "operation critical extraction", "operation broken resupply", "operation iron citadel",
            "extraction successful", "extraction summary", "failed to exfil", "exfil chopper",
            "exfil activated", "exfil departing", "cheongun village", "heavenly luck casino",
            "nurigo mall", "songdo wharf", "stash/loadout", "side-ops", "side ops"
        ],
        "is_mobile": False,
        "playlist_id": "PLCroiscNGaGQ"
    },
    "Call of Duty: Modern Warfare 4": {
        "keywords": ["call of duty", "modern warfare 4", "modern warfare", "cod mw4", "mw4", "2026-10-27 19-07-37"],
        "ocr_keywords": [
            "mactavish", "john price", "ghost", "alejandro", "valeria", "graves",
            "task force 141", "netshin wolves", "seoul", "trainyard",
            "astaroth", "kal", "nk soldier", "heartbeat sensor",
            "tactical gloves", "night vision goggles", "missile"
        ],
        "is_mobile": False,
        "playlist_id": "PLJSY7Y-vyILs"
    },
    "PokeBonk": {
        "keywords": ["pokebonk", "pokébonk", "poke bonk"],
        "ocr_keywords": [
            "pokebonk.com", "pokébonk", "viridian forest", "charmander", "charmeleon",
            "charizard", "rocket casino", "lavender tower", "fire spin", "giga blaze"
        ],
        "is_mobile": False,
        "playlist_id": "PLPdobxgAKZXQ"
    },
    "Ant Colony: Wild Forest": {
        "keywords": ["ant colony", "wild forest", "anthill"],
        "ocr_keywords": [
            "anthill", "buy ants", "loaders created", "tiles excavated", "food stock", "workers", "queen"
        ],
        "is_mobile": True,
        "playlist_id": "PLJZ-YzSlNxMg"
    },
    "Fuck the Ocean": {
        "keywords": ["fuck the ocean", "f*ck the ocean", "fto", "2026-10-28 19-57-23"],
        "ocr_keywords": [
            "fuck the ocean", "the puddle", "operation: dry socks", "leaking sandbag",
            "garden gnome catapult", "league of thalassophobians", "operation: the lake",
            "operation: the reservoir", "plastic baler", "broken printer launcher"
        ],
        "is_mobile": False,
        "playlist_id": "PLLtAQ0RvkvXI"
    }
}

def probe_video_stream(video_path):
    """
    Performs deep technical stream analysis using ffprobe:
    - True resolution (4K UHD, 1440p, 1080p)
    - True framerate (120FPS, 60FPS, 30FPS)
    - HDR vs SDR color space (BT.2020 / SMPTE 2084 / HLG)
    - Audio stream presence and codec
    Returns dict with resolution, fps, is_hdr, format_badge, has_audio, duration.
    """
    info = {
        "width": 1920,
        "height": 1080,
        "fps": 60,
        "duration": 60.0,
        "is_hdr": False,
        "res_label": "1080p",
        "fps_label": "60FPS",
        "has_audio": False,
        "audio_codec": None,
        "format_badge": "4K 60FPS",
        "probe_successful": False
    }
    try:
        st_p = os.stat(video_path)
        if st_p.st_blocks == 0 and "Mobile Documents" in os.path.abspath(video_path):
            return info
    except OSError:
        return info

    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=width,height,r_frame_rate,pix_fmt,color_space,color_transfer,codec_type,codec_name:format=duration:format_tags=creation_time,com.apple.quicktime.creationdate",
            "-of", "json", video_path
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        p = json.loads(res.stdout)
        info["probe_successful"] = True

        fmt_tags = p.get("format", {}).get("tags", {}) or {}
        info["creation_time"] = fmt_tags.get("com.apple.quicktime.creationdate") or fmt_tags.get("creation_time") or ""

        streams = p.get("streams", [])
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        if a_stream:
            info["has_audio"] = True
            info["audio_codec"] = a_stream.get("codec_name")

        if v_stream:
            w = int(v_stream.get("width", 1920))
            h = int(v_stream.get("height", 1080))
            info["width"] = w
            info["height"] = h

            # Accurate framerate calculation
            r_fps = v_stream.get("r_frame_rate", "60/1")
            if "/" in r_fps:
                num, den = r_fps.split("/")
                fps_val = float(num) / max(1.0, float(den))
            else:
                fps_val = float(r_fps)

            if fps_val >= 110:
                info["fps"] = 120
                info["fps_label"] = "120FPS"
            elif fps_val >= 50:
                info["fps"] = 60
                info["fps_label"] = "60FPS"
            else:
                info["fps"] = 30
                info["fps_label"] = "30FPS"

            # Resolution classification
            max_dim = max(w, h)
            min_dim = min(w, h)
            if max_dim >= 3800 or min_dim >= 2100:
                info["res_label"] = "4K"
            elif max_dim >= 2500 or min_dim >= 1400:
                info["res_label"] = "1440p"
            else:
                info["res_label"] = "1080p"

            # HDR Detection (BT.2020 / SMPTE 2084 / HLG / 10-bit)
            color_transfer = str(v_stream.get("color_transfer", "")).lower()
            color_space = str(v_stream.get("color_space", "")).lower()
            pix_fmt = str(v_stream.get("pix_fmt", "")).lower()
            if any(k in color_transfer for k in ["smpte2084", "arib-std-b67", "hlg", "pq"]) or "bt2020" in color_space or "10le" in pix_fmt:
                info["is_hdr"] = True

        dur = float(p.get("format", {}).get("duration", 60.0))
        info["duration"] = dur

        # Format Badge
        hdr_tag = " HDR" if info["is_hdr"] else ""
        info["format_badge"] = f"{info['res_label']}{hdr_tag} {info['fps_label']}"
    except Exception as e:
        logger.warning(f"Stream probe note: {e}")

    return info

def audit_stream_health(video_path):
    """
    Pre-flight integrity auditor verifying audio track presence and detecting blank video.
    Returns (passed: bool, message: str)
    """
    info = probe_video_stream(video_path)
    if not info.get("probe_successful", False):
        logger.warning(f"⚠️ Stream probe did not complete cleanly for '{os.path.basename(video_path)}'. Skipping audio-absence quarantine check.")
    elif not info["has_audio"]:
        return False, "CORRUPTION: Video file contains no active audio stream (silent/muted recording)."

    # Verify video is not frozen on a blank black screen across active gameplay
    try:
        duration = info.get("duration", 0)
        # Sample mid-video to avoid false positives on legitimate game intro title fades
        mid_seek = max(5.0, duration * 0.4) if duration > 30 else 2.0
        check_dur = min(8.0, duration - mid_seek) if duration > mid_seek else 3.0
        
        cmd = [
            "ffmpeg", "-ss", str(int(mid_seek)), "-t", str(int(check_dur)), "-i", video_path,
            "-vf", "blackdetect=d=1.5:pix_th=0.10",
            "-an", "-f", "null", "-"
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        black_matches = re.findall(r"black_duration:([0-9\.]+)", res.stderr)
        total_black = sum(float(b) for b in black_matches)
        if total_black >= check_dur * 0.95 and duration > 30.0:
            return False, f"CORRUPTION: Gameplay at {int(mid_seek)}s is 100% pitch-black screen (capture card/OBS failure)."
    except Exception:
        pass

    # Verify audio volume is not dead silence across 3 multi-point windows (15%, 45%, 75%)
    try:
        probe_points = [max(2.0, duration * p) for p in (0.15, 0.45, 0.75)] if duration > 30 else [2.0]
        silent_count = 0
        last_mean, last_max = -91.0, -91.0
        for pt in probe_points:
            cmd_vol = [
                "ffmpeg", "-ss", str(int(pt)), "-t", str(int(check_dur)), "-i", video_path,
                "-af", "volumedetect",
                "-vn", "-sn", "-dn", "-f", "null", "-"
            ]
            res_vol = subprocess.run(cmd_vol, capture_output=True, text=True, timeout=20)
            mean_m = re.search(r"mean_volume:\s*(-?[0-9\.]+)\s*dB", res_vol.stderr)
            max_m = re.search(r"max_volume:\s*(-?[0-9\.]+)\s*dB", res_vol.stderr)
            if mean_m and max_m:
                mean_vol = float(mean_m.group(1))
                max_vol = float(max_m.group(1))
                last_mean, last_max = mean_vol, max_vol
                if mean_vol < -85.0 and max_vol < -70.0:
                    silent_count += 1
                else:
                    break
        if silent_count == len(probe_points) and silent_count > 0:
            return False, f"CORRUPTION: Audio track contains dead silence across all sample points (mean {last_mean:.1f} dB, max {last_max:.1f} dB)."
    except Exception:
        pass

    return True, "HEALTH_OK"


def _detect_pillarbox_crop_filter(video_path: str):
    """Detects ultrawide pillarbox sidebars (e.g. 3440x1440 -> 2560x1440) and returns an FFmpeg crop filter."""
    try:
        info = probe_video_stream(video_path)
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        dur = float(info.get("duration") or 0.0)
        if w <= int(h * 1.9) or h < 720:
            return None
        target_w = int(round(h * (16.0 / 9.0)))
        if target_w % 2 != 0:
            target_w -= 1
        x_off = max(0, (w - target_w) // 2)
        if x_off < 80:
            return None

        tmp_p = os.path.join(LOGS_DIR, f".pillarbox_chk_{os.getpid()}.jpg")
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", str(int(max(5.0, min(dur * 0.25, 180.0)))),
                "-i", video_path, "-frames:v", "1", "-q:v", "3", tmp_p,
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if not os.path.exists(tmp_p):
            return None
        import numpy as np
        from PIL import Image as _PILImage
        with _PILImage.open(tmp_p) as im_pb:
            arr = np.asarray(im_pb.convert("L"), dtype=np.float32)
        try:
            os.remove(tmp_p)
        except OSError:
            pass
        if arr.shape[1] < w * 0.9:
            return None
        bar_w = max(8, int(x_off * 0.85))
        left_mean = float(arr[:, :bar_w].mean())
        right_mean = float(arr[:, -bar_w:].mean())
        center_mean = float(arr[:, x_off:x_off + target_w].mean())
        if left_mean < 12.0 and right_mean < 12.0 and center_mean >= 18.0:
            return f"crop={target_w}:{h}:{x_off}:0"
    except Exception:
        return None
    return None


def _apply_pillarbox_crop_inplace(video_path: str, crop_filter: str) -> bool:
    """Crops pillarboxed ultrawide video cleanly to 16:9 full-bleed while copying audio."""
    if not crop_filter or not os.path.exists(video_path):
        return False
    os.makedirs(STAGING_DIR, exist_ok=True)
    ext = os.path.splitext(video_path)[1] or ".mp4"
    tmp_out = os.path.join(STAGING_DIR, f".crop_{os.getpid()}_{os.path.basename(video_path)}{ext}")
    for enc_args in (
        ["-c:v", "h264_videotoolbox", "-b:v", "18M", "-allow_sw", "1"],
        ["-c:v", "libx264", "-preset", "fast", "-crf", "18"],
    ):
        try:
            res = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video_path, "-vf", crop_filter,
                    *enc_args, "-pix_fmt", "yuv420p", "-c:a", "copy",
                    "-map_metadata", "0", "-movflags", "+faststart", tmp_out,
                ],
                capture_output=True, text=True, timeout=7200,
            )
            if res.returncode == 0 and os.path.exists(tmp_out) and os.path.getsize(tmp_out) > 1024 * 1024:
                shutil.move(tmp_out, video_path)
                return True
        except Exception as ce:
            logger.warning(f"Pillarbox crop attempt ({enc_args[1]}) notice: {ce}")
        if os.path.exists(tmp_out):
            try:
                os.remove(tmp_out)
            except OSError:
                pass
    return False

def get_next_part_num(game_title):
    """
    Multi-source Part number resolver: scans processed/, upload_queue/, schedule_state.json,
    and schedule.json to guarantee zero duplicate part numbers across all channel titles,
    while automatically filling sequential gaps (e.g., Parts 3..6 when Part 7 already exists).
    """
    if game_title == "AFK Journey":
        return get_next_afk_part_num()

    used_parts = set()
    clean_name = game_title.replace(" ", "_").replace(":", "")

    # 1. Check processed/
    proc_dir = os.path.join(PROCESSED_BASE, clean_name)
    if os.path.exists(proc_dir):
        for f in os.listdir(proc_dir):
            m = re.search(r"part\s*(\d+(?:\.\d+)?)", f, re.IGNORECASE)
            if m:
                try:
                    used_parts.add(int(float(m.group(1))))
                except ValueError:
                    pass

    # 2. Check upload_queue/ (only package_*.json or final video files, never orphaned .vtt/.srt subtitle files)
    if os.path.exists(QUEUE_DIR):
        for f in os.listdir(QUEUE_DIR):
            if f.startswith("subtitles_") or f.endswith((".vtt", ".srt")):
                continue
            m = re.search(rf"(?:package_|^){re.escape(clean_name)}_part[_\s]*(\d+(?:\.\d+)?)", f, re.IGNORECASE)
            if m:
                try:
                    used_parts.add(int(float(m.group(1))))
                except ValueError:
                    pass

    # 3. Check schedule_state.json
    if os.path.exists(SCHEDULE_STATE_FILE):
        try:
            with open(SCHEDULE_STATE_FILE) as sf:
                state = json.load(sf)
                for it in state.get("scheduled_items", []):
                    if it.get("game_title", "").lower() == game_title.lower() and it.get("part"):
                        try:
                            used_parts.add(int(it.get("part")))
                        except (ValueError, TypeError):
                            pass
        except Exception:
            pass

    # 4. Check schedule.json
    if os.path.exists(SCHEDULE_FILE):
        try:
            with open(SCHEDULE_FILE) as sf:
                s_data = json.load(sf)
                for it in s_data.get("scheduled_videos", []):
                    if it.get("game", "").lower() == game_title.lower() and it.get("part"):
                        try:
                            used_parts.add(int(it.get("part")))
                        except (ValueError, TypeError):
                            pass
        except Exception:
            pass

    if not used_parts:
        return 1
    next_p = min(used_parts)
    while next_p in used_parts:
        next_p += 1
    return next_p

def _sanitize_monotonic_chapters(raw_chapters, video_duration=None):
    """Enforces 00:00 start, strictly monotonic ascending timestamps, and `< video_duration - 1.0`."""
    if not raw_chapters:
        return []
    cleaned = []
    prev_sec = -1
    max_sec = (float(video_duration) - 1.0) if (video_duration and float(video_duration) > 5.0) else None
    for idx_mc, ch in enumerate(raw_chapters):
        ch_str = str(ch or "").strip()
        m_ts = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", ch_str)
        if not m_ts:
            continue
        ts_p = m_ts.group(1).strip()
        lbl_p = m_ts.group(2).strip(" -:")
        parts_ts = [int(p) for p in ts_p.split(":") if p.isdigit()]
        sec = parts_ts[0] * 3600 + parts_ts[1] * 60 + parts_ts[2] if len(parts_ts) == 3 else (parts_ts[0] * 60 + parts_ts[1] if len(parts_ts) == 2 else None)
        if sec is None or not lbl_p:
            continue
        if max_sec is not None and sec >= max_sec:
            continue
        if idx_mc == 0:
            sec = 0
            ts_p = "00:00:00" if (video_duration and float(video_duration) >= 3600) else "00:00"
        elif sec <= prev_sec:
            continue
        prev_sec = sec
        cleaned.append(f"{ts_p} - {lbl_p}")
    return cleaned


def synthesize_dynamic_chapters(duration, game_title, part_num, detected_quest=None, ground_truth=None):
    """
    Constructs high-fidelity, duration-scaled chapters for YouTube long-form videos:
    - Starts strictly at 00:00 (or 00:00:00)
    - Scales chapter count dynamically with video duration (3 to 10 chapters)
    - Incorporates real OCR/Gemini detected quest objectives and timestamps
    - Pulls part-correlated authentic quest/boss names from game_missions_db.json
    - Guarantees 0% forbidden terms (walkthrough) and 0% generic banned placeholders
    """
    from game_vision_extractor import load_missions_db
    use_hours = duration >= 3600

    def fmt_ts(sec):
        sec = max(0, int(sec))
        if use_hours:
            h = sec // 3600
            m = (sec % 3600) // 60
            s = sec % 60
            return f"{h:02d}:{m:02d}:{s:02d}"
        else:
            m = sec // 60
            s = sec % 60
            return f"{m:02d}:{s:02d}"

    # Determine optimal chapter count based on duration
    if duration < 600:       # < 10 mins
        num_ch = 3
    elif duration < 1200:    # 10 - 20 mins
        num_ch = 4
    elif duration < 2400:    # 20 - 40 mins
        num_ch = 5
    elif duration < 3600:    # 40 - 60 mins
        num_ch = 6
    else:                    # > 60 mins
        num_ch = min(10, max(6, int(duration // 600)))

    # Fetch mission database candidates
    db = load_missions_db()
    g_data = {}
    for k, v in db.items():
        if k.lower() in game_title.lower() or game_title.lower() in k.lower():
            g_data = v
            break

    db_quests = g_data.get("quests", [])
    db_bosses = g_data.get("bosses", [])
    db_locs = g_data.get("locations", [])

    # Collect ground-truth objectives if available
    gt_objs = []
    if ground_truth and isinstance(ground_truth.get("objectives"), list):
        for obj in ground_truth["objectives"]:
            if isinstance(obj, dict):
                gt_objs.append((obj.get("timestamp_sec", 0), obj.get("objective", "")))
            elif isinstance(obj, (list, tuple)) and len(obj) >= 2:
                ts_str = str(obj[0])
                parts = [int(p) for p in ts_str.split(":") if p.isdigit()]
                sec = parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else (parts[0] * 60 + parts[1] if len(parts) == 2 else 0)
                gt_objs.append((sec, str(obj[1])))

    # Filter gt_objs with valid text and strip forbidden phrases
    banned_words = [
        "walkthrough", "walk-through", "walkthru", "tactical engagement", "milestone",
        "progression", "combat & tactical", "campaign encounter", "stage progression",
        "daily objectives", "exploration & world", "gameplay & story"
    ]
    clean_gt_objs = []
    for s, t in gt_objs:
        t_clean = t.strip()
        if len(t_clean) > 3 and not any(bw in t_clean.lower() for bw in banned_words):
            clean_gt_objs.append((s, t_clean))

    # Generate time points
    timestamps = [0]
    interval = duration / num_ch
    for i in range(1, num_ch):
        ts = int(i * interval)
        if ts < duration - 15:
            timestamps.append(ts)

    # Resolve primary quest name
    main_quest = detected_quest
    if not main_quest and db_quests:
        main_quest = db_quests[(part_num - 1) % len(db_quests)]
    if not main_quest:
        main_quest = f"{game_title} Encounter"

    # Assemble chapter labels
    chapters = []
    q_offset = (part_num - 1) * 2

    for idx, ts in enumerate(timestamps):
        ts_str = fmt_ts(ts)
        matching_obj = next((t for s, t in clean_gt_objs if abs(s - ts) <= interval * 0.45), None)

        if matching_obj:
            label = matching_obj
        elif idx == 0:
            label = f"{main_quest} - Prologue & Awakening"
        elif idx == len(timestamps) - 1:
            boss_candidate = db_bosses[(part_num - 1) % len(db_bosses)] if db_bosses else None
            if boss_candidate:
                label = f"{boss_candidate} Clash & Victory"
            else:
                label = f"{main_quest} - Climax & Resolution"
        else:
            cand_idx = (q_offset + idx) % max(1, len(db_quests))
            q_name = db_quests[cand_idx] if db_quests else None
            loc_candidate = db_locs[(part_num - 1 + idx) % len(db_locs)] if db_locs else None

            if q_name and loc_candidate:
                label = f"{q_name} ({loc_candidate})"
            elif q_name:
                label = q_name
            elif loc_candidate:
                label = f"{loc_candidate} Discovery"
            else:
                label = f"Act {idx + 1}: Expedition"

        # Sanitize against forbidden terms
        label = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", label)
        label = re.sub(r"(?i)\bwalkthru\b", "Playthrough", label)
        chapters.append(f"{ts_str} - {label.strip(' -:')}")

    return chapters

def _get_allowlisted_game_map() -> dict:
    """Returns {lowercase_key: canonical_title} for all approved series in GAME_SIGNATURES and game_missions_db.json."""
    allowed = {"afk journey": "AFK Journey"}
    for gk in GAME_SIGNATURES.keys():
        allowed[gk.strip().lower()] = gk
    db_p = os.path.join(BASE_DIR, "game_missions_db.json")
    if os.path.exists(db_p):
        try:
            with open(db_p, "r", encoding="utf-8") as df:
                db_data = json.load(df) or {}
            if isinstance(db_data, dict):
                for dk in db_data.keys():
                    clean_k = str(dk or "").strip()
                    if clean_k:
                        allowed.setdefault(clean_k.lower(), clean_k)
        except Exception:
            pass
    return allowed


def is_allowlisted_game(game_title: str) -> bool:
    """Fail-closed allowlist check preventing stray auto-onboarded series from entering production."""
    if os.environ.get("ALLOW_AUTO_ONBOARD_NEW_GAMES") == "1":
        return bool(str(game_title or "").strip())
    low = re.sub(r"\s+", " ", str(game_title or "").strip().lower())
    if not low:
        return False
    return low in _get_allowlisted_game_map()


def detect_game_from_video(video_path, filename):
    fn_lower = filename.lower()
    m_split_stem = re.match(r"^(.+?)_SPLIT_PT\d+$", os.path.splitext(filename)[0], re.IGNORECASE)
    parent_split_stem = m_split_stem.group(1) if m_split_stem else ""
    split_cache_path = os.path.join(LOGS_DIR, ".split_series_cache.json")

    def _persist_split_cache(resolved_game):
        if not parent_split_stem or not resolved_game:
            return
        try:
            cache_d = {}
            if os.path.exists(split_cache_path):
                with open(split_cache_path, "r") as scf:
                    cache_d = json.load(scf) or {}
            cache_d[parent_split_stem] = resolved_game
            tmp_sc = f"{split_cache_path}.tmp.{os.getpid()}"
            with open(tmp_sc, "w") as scf:
                json.dump(cache_d, scf, indent=2)
            os.replace(tmp_sc, split_cache_path)
        except Exception:
            pass

    # Helper for quick 3-frame OCR probe
    def _quick_ocr_probe():
        from game_vision_extractor import run_local_ocr_on_image
        s_info = probe_video_stream(video_path)
        d_sec = s_info.get("duration", 60.0)
        t_dir = os.path.join(LOGS_DIR, "watcher_samples")
        os.makedirs(t_dir, exist_ok=True)
        agg = ""
        for idx, ts in enumerate([max(3, int(d_sec * 0.05)), max(10, int(d_sec * 0.25)), max(20, int(d_sec * 0.55))]):
            f_out = os.path.join(t_dir, f"probe_{idx}.jpg")
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-pix_fmt", "yuvj420p", "-vframes", "1", "-q:v", "2", f_out],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15
                )
                if os.path.exists(f_out):
                    agg += " " + (run_local_ocr_on_image(f_out, psm=11) or "").lower()
            except Exception:
                pass
        return agg

    # 0. iOS Screen Recording check (Check for Ant Colony / PokeBonk HUD before defaulting to AFK Journey)
    if filename.startswith("ScreenRecording_"):
        ocr_sample = _quick_ocr_probe()
        if any(k in ocr_sample for k in ["anthill", "buy ants", "loaders created", "tiles excavated", "food stock"]):
            logger.info("🐜 Native iOS recording detected as 'Ant Colony: Wild Forest' via HUD OCR")
            _persist_split_cache("Ant Colony: Wild Forest")
            return "Ant Colony: Wild Forest", 1.0
        if any(k in ocr_sample for k in ["pokebonk", "pokébonk", "viridian forest", "charmander", "charizard"]):
            logger.info("⚡ Native iOS recording detected as 'PokeBonk' via HUD OCR")
            _persist_split_cache("PokeBonk")
            return "PokeBonk", 1.0
        logger.info("📱 Native iOS screen recording detected: Auto-classifying as AFK Journey")
        _persist_split_cache("AFK Journey")
        return "AFK Journey", 1.0

    # 1. Filename keyword check BEFORE split cache (with Call of Duty Campaign vs Multiplayer vs DMZ disambiguation)
    for gname, ginfo in GAME_SIGNATURES.items():
        for kw in ginfo["keywords"]:
            if re.search(r'\b' + re.escape(kw) + r'\b', fn_lower) or kw in fn_lower:
                if gname == "Call of Duty: Modern Warfare 4" and "multiplayer" not in fn_lower and "dmz" not in fn_lower and "campaign" not in fn_lower:
                    ocr_sample = _quick_ocr_probe()
                    if any(k in ocr_sample for k in GAME_SIGNATURES["Call of Duty: Modern Warfare 4 DMZ"]["ocr_keywords"]):
                        logger.info("🪖 Call of Duty recording classified as DMZ mode via HUD OCR")
                        _persist_split_cache("Call of Duty: Modern Warfare 4 DMZ")
                        return "Call of Duty: Modern Warfare 4 DMZ", 1.0
                    if any(k in ocr_sample for k in GAME_SIGNATURES["Call of Duty: Modern Warfare 4 Multiplayer"]["ocr_keywords"]):
                        logger.info("🎯 Call of Duty recording classified as Multiplayer mode via HUD OCR")
                        _persist_split_cache("Call of Duty: Modern Warfare 4 Multiplayer")
                        return "Call of Duty: Modern Warfare 4 Multiplayer", 1.0
                logger.info(f"🔍 Game identified by filename match '{kw}': {gname}")
                _persist_split_cache(gname)
                return gname, 1.0

    # 1.5 Split Sibling Cache: reuse verified game identity across _SPLIT_PT1..PTN segments of identical mode/stem
    if parent_split_stem and os.path.exists(split_cache_path):
        try:
            with open(split_cache_path, "r") as scf:
                split_cache = json.load(scf) or {}
            cached_game = split_cache.get(parent_split_stem)
            if cached_game:
                logger.info(f"🔗 [SPLIT SIBLING CACHE] Reusing '{cached_game}' from sibling recording '{parent_split_stem}'")
                return cached_game, 0.98
        except Exception:
            pass

    # 2. Probe dimensions & aspect ratio
    stream_info = probe_video_stream(video_path)
    w, h, dur = stream_info["width"], stream_info["height"], stream_info["duration"]
    aspect = (max(w, h) / min(w, h)) if (w > 0 and h > 0) else 1.77
    is_mobile_aspect = (h > w) or (1.25 <= aspect <= 1.65) or filename.startswith("ScreenRecording_")

    from game_vision_extractor import run_local_ocr_on_image, get_or_discover_game_data
    temp_sample_dir = os.path.join(LOGS_DIR, "watcher_samples")
    os.makedirs(temp_sample_dir, exist_ok=True)

    # 2.5 macOS Window Title Bar OCR (catches exact game window title for indie/windowed PC captures)
    if not is_mobile_aspect and w > 0 and h > 0:
        try:
            import pytesseract
            from PIL import Image, ImageOps
            bar_frame = os.path.join(temp_sample_dir, "window_bar_sample.jpg")
            bar_ts = max(15, int(dur * 0.25))
            subprocess.run([
                "ffmpeg", "-y", "-ss", str(bar_ts), "-i", video_path,
                "-pix_fmt", "yuvj420p", "-vframes", "1", "-q:v", "2", bar_frame
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            if os.path.exists(bar_frame):
                with Image.open(bar_frame) as im_b:
                    crop_box = (int(w * 0.35), 0, int(w * 0.65), max(26, int(h * 0.032)))
                    bar_crop = im_b.crop(crop_box).convert("L")
                    bar_3x = bar_crop.resize((max(60, bar_crop.width * 3), max(30, bar_crop.height * 3)), Image.Resampling.LANCZOS)
                    raw_lines = []
                    for bar_pass in (ImageOps.autocontrast(bar_3x), ImageOps.autocontrast(ImageOps.invert(bar_3x))):
                        txt_b = pytesseract.image_to_string(bar_pass, config="--psm 7") or ""
                        raw_lines.extend(ln.strip() for ln in txt_b.splitlines() if ln.strip())

                    generic_bar_words = {
                        "quicktime", "obs", "chrome", "safari", "finder", "untitled", "recording",
                        "window", "player", "google", "apple", "desktop", "screen", "system",
                        "settings", "firefox", "preview", "vlc", "steam", "finder"
                    }
                    for raw_ln in raw_lines:
                        clean_bar = re.sub(r"[^A-Za-z0-9':\-\s]", " ", raw_ln)
                        clean_bar = re.sub(r"\s+", " ", clean_bar).strip(" :-|")
                        if not clean_bar:
                            continue
                        low_bar = clean_bar.lower()
                        for gname, ginfo in GAME_SIGNATURES.items():
                            if gname.lower() in low_bar or any(len(kw) >= 4 and re.search(r"\b" + re.escape(kw) + r"\b", low_bar) for kw in ginfo["keywords"]):
                                logger.info(f"🪟 [WINDOW BAR OCR] Matched known game '{gname}' from title bar ('{clean_bar}')")
                                _persist_split_cache(gname)
                                return gname, 0.96
        except Exception as wb_err:
            logger.debug(f"Window bar OCR note: {wb_err}")

    # 3. Apple Neural Engine + Tesseract OCR sampling across 3 frames
    sample_timestamps = [max(5, int(dur * 0.05)), max(10, int(dur * 0.20)), max(15, int(dur * 0.45))]
    ocr_aggregated = ""

    for idx, ts in enumerate(sample_timestamps):
        frame_out = os.path.join(temp_sample_dir, f"sample_{idx}.jpg")
        try:
            subprocess.run([
                "ffmpeg", "-y", "-ss", str(ts), "-i", video_path,
                "-pix_fmt", "yuvj420p", "-vframes", "1", "-q:v", "2", frame_out
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)

            if os.path.exists(frame_out):
                ocr_txt = run_local_ocr_on_image(frame_out, psm=11)
                ocr_aggregated += " " + (ocr_txt or "").lower()
        except Exception:
            pass

    # Score each game using strict word-boundary OCR matching (never substring 'may' in 'buy max'!)
    scores = {}
    matched_terms_map = {}
    for gname, ginfo in GAME_SIGNATURES.items():
        matched_kws = [
            okw for okw in ginfo["ocr_keywords"]
            if re.search(r"\b" + re.escape(okw) + r"\b", ocr_aggregated)
        ]
        scores[gname] = len(matched_kws)
        matched_terms_map[gname] = matched_kws

    best_game, best_score = max(scores.items(), key=lambda x: x[1]) if scores else (None, 0)
    best_matched = [m.lower() for m in matched_terms_map.get(best_game, [])] if best_game else []
    if best_score >= 2 or (best_score >= 1 and best_game and best_game.lower() in best_matched):
        logger.info(f"🎯 Game identified via Apple Vision / HUD OCR ({best_score} matches: {best_matched}): {best_game}")
        _persist_split_cache(best_game)
        return best_game, min(1.0, best_score * 0.35 + 0.5)

    # 3.5 Visual Game Identification via Gemini Flash-Lite on non-mobile HUD-free / cinematic frames (catches Launch-Day GTA VI in timestamp OBS captures)
    if not is_mobile_aspect:
        try:
            from PIL import Image
            from thumbnail_studio import _get_gemini_client
            vis_client = _get_gemini_client(timeout_ms=25000)
            vis_frames = [
                os.path.join(temp_sample_dir, nm)
                for nm in ("sample_1.jpg", "sample_2.jpg", "sample_0.jpg")
                if os.path.exists(os.path.join(temp_sample_dir, nm))
            ][:2]
            if vis_client and vis_frames:
                from gemini_cost_guard import guarded_generate_content
                vis_imgs = []
                for vf in vis_frames:
                    with Image.open(vf) as im_v:
                        vis_imgs.append(im_v.convert("RGB").resize((960, 540), Image.Resampling.LANCZOS))
                v_resp = guarded_generate_content(
                    vis_client,
                    model="gemini-3.5-flash-lite",
                    contents=vis_imgs + [
                        "Identify the exact video game shown in these screenshots "
                        "(e.g. Grand Theft Auto VI, Call of Duty: Modern Warfare 4 DMZ, AFK Journey, Shred Dead, Poppy Playtime). "
                        "Note: Leonida/Vice City beaches, ocean night vistas, motels, or a 'VI / Map / Game / Store / Photo Studio' "
                        "pause menu are Grand Theft Auto VI. Reply with ONLY the canonical game title."
                    ],
                    task="watcher_game_id",
                    thinking_budget=0,
                    max_output_tokens=48,
                )
                vis_raw = re.sub(r"[\"'`]+", "", (v_resp.text or "").strip().splitlines()[0]).strip(" .:")
                vis_low = vis_raw.lower()
                try:
                    _rec_mtime = os.path.getmtime(video_path)
                except Exception:
                    _rec_mtime = 0
                if _rec_mtime >= 1795046400 and re.fullmatch(r"(?:grand theft auto\s*v|gta\s*(?:v|5))", vis_low):
                    vis_raw = "Grand Theft Auto VI"
                    vis_low = vis_raw.lower()
                if vis_raw and "unknown" not in vis_low and len(vis_raw) <= 55:
                    if is_priority_launch_game(vis_raw) or "grand theft auto" in vis_low or "gta 6" in vis_low or "gta vi" in vis_low:
                        logger.info(f"🌴 [GEMINI VISION GAME DETECT] Identified Launch-Priority 'Grand Theft Auto VI' from frame ('{vis_raw}')")
                        _persist_split_cache("Grand Theft Auto VI")
                        return "Grand Theft Auto VI", 0.96
                    for gname, ginfo in GAME_SIGNATURES.items():
                        if gname.lower() in vis_low or any(len(kw) >= 4 and re.search(r"\b" + re.escape(kw) + r"\b", vis_low) for kw in ginfo["keywords"]):
                            logger.info(f"👁️ [GEMINI VISION GAME DETECT] Identified known game '{gname}' from frame ('{vis_raw}')")
                            _persist_split_cache(gname)
                            return gname, 0.94
                    allowed_map = _get_allowlisted_game_map()
                    if vis_low in allowed_map:
                        canon_vis = allowed_map[vis_low]
                        logger.info(f"👁️ [GEMINI VISION GAME DETECT] Identified allowlisted game '{canon_vis}' from frame ('{vis_raw}')")
                        _persist_split_cache(canon_vis)
                        return canon_vis, 0.92
                    if os.environ.get("ALLOW_AUTO_ONBOARD_NEW_GAMES") == "1" and len(vis_raw) >= 4 and len(vis_raw.split()) <= 6:
                        logger.info(f"🌟 [GEMINI VISION AUTO-DISCOVERY] Onboarding game '{vis_raw}' from gameplay frame")
                        get_or_discover_game_data(vis_raw)
                        _persist_split_cache(vis_raw)
                        return vis_raw, 0.90
                    logger.warning(
                        f"🛑 [FAIL-CLOSED GAME ID] Unrecognized game candidate '{vis_raw}' for '{filename}' — refusing blind auto-onboarding."
                    )
        except Exception as gv_err:
            logger.debug(f"Gemini Vision game detection note: {gv_err}")

    # 4. Allowlisted Series Filename Prefix Match (Fail-Closed: never auto-onboard unknown filenames unless ALLOW_AUTO_ONBOARD_NEW_GAMES=1)
    name_no_ext = os.path.splitext(filename)[0]
    name_no_ext = re.sub(r"[_\-\s]*spliced$", "", name_no_ext, flags=re.I)
    name_no_ext = re.sub(r"[_\-\s]*\d{14}$", "", name_no_ext)
    name_no_ext = re.sub(r"[_\-\s]*\d{4}-\d{2}-\d{2}[\s_]\d{2}-\d{2}-\d{2}$", "", name_no_ext)
    m_new = re.match(r"^([A-Za-z][A-Za-z0-9\s_\-':]+?)(?:[\s_\-]+(?:part|ep|episode)[\s_\-]*\d+)?$", name_no_ext, re.I)
    if m_new:
        cand_raw = re.sub(r"[\s_\-]+", " ", m_new.group(1)).strip()
        if len(cand_raw) >= 4 and not any(g_bad in cand_raw.lower() for g_bad in ["recording", "video", "clip", "replay", "desktop", "capture", "untitled", "split pt"]):
            allowed_map = _get_allowlisted_game_map()
            if cand_raw.lower() in allowed_map:
                canon_fn = allowed_map[cand_raw.lower()]
                logger.info(f"🔍 Game identified by allowlisted filename prefix: '{canon_fn}'")
                _persist_split_cache(canon_fn)
                return canon_fn, 0.90
            if os.environ.get("ALLOW_AUTO_ONBOARD_NEW_GAMES") == "1":
                cand_title = " ".join(w.capitalize() for w in cand_raw.split())
                logger.info(f"🌟 [NEW SERIES AUTO-DISCOVERY] Onboarding new game series: '{cand_title}'")
                get_or_discover_game_data(cand_title)
                _persist_split_cache(cand_title)
                return cand_title, 0.85
            logger.warning(
                f"🛑 [FAIL-CLOSED GAME ID] Unlisted filename series '{cand_raw}' for '{filename}' — refusing blind auto-onboarding."
            )

    # 5. Fallback for unnamed iOS/iPad mobile recordings:
    if is_mobile_aspect:
        logger.info(f"📱 Native mobile/iPad screen recording detected ({w}x{h}, aspect {aspect:.2f}): Auto-classifying as AFK Journey")
        _persist_split_cache("AFK Journey")
        return "AFK Journey", 0.90

    return None, 0.0

def get_channel_standard_schedule_slot(game_title, is_compilation=False, content_dt=None, part_num=None, is_ambiance=False):
    """
    Adaptive 4-Window Daily Scheduling Engine (`09:00`, `13:30`, `17:30`, `21:00` America/New_York):
    - Designed for ~30-minute PC/Console split episodes (3-4 parts per 1.5-2h recording) + ~35-45m AFK Journey (1-2 parts/day).
    - Daily Windows (America/New_York):
      * Window 1 — 09:00 AM NY: Morning Flagship PC/Console Campaign Slot (Part A)
      * [12:00 PM NY: Daily Vertical Short — managed by shorts_manager.py]
      * Window 2 — 01:30 PM NY (13:30): Early Afternoon Variety / Co-Op / Secondary PC Slot
      * Window 3 — 05:30 PM NY (17:30): Prime-Time Afternoon PC/Console Slot (Part B, 8.5h after 09:00 AM) or AFK Part 1
      * Window 4 — 09:00 PM NY (21:00 / 19:00): Nightly AFK Journey Anchor (or Late Prime-Time overflow)
    - Anti-Cannibalization & Pacing Rules:
      * Each PC/Console series releases up to 2 parts/day spaced at least 4 hours apart (e.g. 09:00 + 17:30, or 13:30 + 21:00),
        and automatically expands to 3 parts/day if that series' future backlog exceeds 6 queued parts.
      * AFK Journey releases 1-2 parts/day (21:00 / 19:00 primary + 17:30 / 13:30 secondary) so recorded dates never lag.
      * Saturday 15:00 NY (3:00 PM EST/EDT): Full Game Movie / Mega-Arc Compilations.
    """
    import zoneinfo
    tz_ny = zoneinfo.ZoneInfo("America/New_York")
    now_ny = datetime.now(tz_ny)

    from channel_router import resolve_target_channel as _rtc_slot
    target_ch_key = _rtc_slot(
        game_title=game_title,
        is_ambiance=bool(is_ambiance),
        is_short=False,
    ).get("channel_key", "main")

    # Track occupied (date_str, hour_int) and per-series daily counts/hours STRICTLY per target channel
    occupied_slots = set()          # (date_str, hour_int)
    series_daily_hours = {}         # (date_str, norm_series) -> list of hours
    all_daily_hours = {}            # date_str -> list of hours

    def _norm_series(g_str: str) -> str:
        gl = (g_str or "").lower()
        if "afk" in gl:
            return "afk_journey"
        return re.sub(r"[^a-z0-9]+", "_", gl).strip("_")

    target_norm = _norm_series(game_title)
    last_series_dt = None
    today_str = now_ny.strftime("%Y-%m-%d")
    series_future_backlog = 0
    target_part_int = None
    try:
        if part_num is not None and not is_ambiance and not is_compilation:
            target_part_int = int(float(part_num))
    except Exception:
        target_part_int = None

    schedule_sources = [SCHEDULE_STATE_FILE, SCHEDULE_FILE] + glob.glob(os.path.join(QUEUE_DIR, "package_*.json"))
    for s_path in schedule_sources:
        if os.path.exists(s_path):
            try:
                with open(s_path) as f:
                    data = json.load(f)
                items = [data] if (isinstance(data, dict) and ("scheduled_time" in data or "scheduled_iso" in data)) else (
                    data.get("scheduled_items", []) + data.get("scheduled_videos", []) + data.get("compilation_items", [])
                    if isinstance(data, dict) else []
                )
                for it in items:
                    if isinstance(it, dict) and it.get("status") == "retired_rigid_supercut":
                        continue
                    st = it.get("scheduled_time") or it.get("publish_at") or it.get("publish_iso") or it.get("scheduled_iso")
                    if not st:
                        continue
                    t_title = (it.get("title") or "")
                    if "#shorts" in t_title.lower():
                        continue
                    g_name = (it.get("game_title") or it.get("game") or t_title.split(" - ")[0] or "")
                    it_is_amb = bool(it.get("is_ambiance") or "ambien" in t_title.lower() or "ambian" in t_title.lower())
                    it_ch_key = it.get("target_channel_key") or _rtc_slot(
                        game_title=g_name, is_ambiance=it_is_amb, is_short=False
                    ).get("channel_key", "main")
                    if it_ch_key != target_ch_key:
                        continue
                    s_key = _norm_series(g_name)
                    it_part = it.get("part_num") or it.get("part")
                    it_part_int = None
                    try:
                        if it_part is not None:
                            it_part_int = int(float(it_part))
                    except Exception:
                        it_part_int = None
                    # Skip self when refreshing a part's own slot
                    if s_key == target_norm and target_part_int is not None and it_part_int == target_part_int:
                        continue
                    utc_dt = datetime.strptime(st[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                    if utc_dt.year >= 2099:
                        continue
                    ny_dt = utc_dt.astimezone(tz_ny)
                    d_str = ny_dt.strftime("%Y-%m-%d")
                    h_val = ny_dt.hour
                    occupied_slots.add((d_str, h_val))
                    all_daily_hours.setdefault(d_str, []).append(h_val)

                    if s_key:
                        series_daily_hours.setdefault((d_str, s_key), []).append(h_val)
                        if s_key == target_norm:
                            if d_str >= today_str:
                                series_future_backlog += 1
                            if target_part_int is None or it_part_int is None or it_part_int < target_part_int:
                                if last_series_dt is None or ny_dt > last_series_dt:
                                    last_series_dt = ny_dt
            except Exception:
                pass

    is_afk = (target_norm == "afk_journey")
    is_mp_or_dmz = any(k in game_title.lower() for k in ("multiplayer", "dmz"))
    is_indie_or_variety = game_title in [
        "PokeBonk", "Ant Colony: Wild Forest", "Ball X Pit", "It Takes Two",
        "Two-Point Hospital", "Two-Point Museum", "Aniimo", "Click The Button",
        "Clicky Islands", "Poppy Playtime: Chapter 1", "Shred Dead", "PlinkIdle"
    ]

    min_future_dt = (
        now_ny.replace(hour=0, minute=0, second=0, microsecond=0)
        if now_ny.hour < 20
        else (now_ny + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    )
    start_dt = min_future_dt
    if is_afk and content_dt:
        try:
            c_date = content_dt.date() if isinstance(content_dt, datetime) else content_dt
            if c_date >= now_ny.date():
                start_dt = max(start_dt, datetime.combine(c_date + timedelta(days=1), datetime.min.time(), tzinfo=tz_ny))
        except Exception:
            pass

    # Sequential ordering guarantee: never schedule Part N+1 earlier than Part N of the same series
    if last_series_dt and last_series_dt > now_ny:
        start_dt = max(start_dt, datetime.combine(last_series_dt.date(), datetime.min.time(), tzinfo=tz_ny))

    candidate_dt = start_dt.replace(minute=0, second=0, microsecond=0)

    if is_ambiance:
        # Ambiance Archive: next open non-colliding prime/evening slot starting today/tomorrow
        amb_windows = [(21, 0), (23, 0), (17, 30), (15, 0), (13, 30), (9, 0)]
        probe_d = now_ny.replace(hour=0, minute=0, second=0, microsecond=0)
        found_amb = None
        for _ in range(90):
            d_str = probe_d.strftime("%Y-%m-%d")
            for hh, mm in amb_windows:
                slot_dt = probe_d.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if (d_str, hh) not in occupied_slots and slot_dt > now_ny + timedelta(minutes=30):
                    found_amb = slot_dt
                    break
            if found_amb:
                break
            probe_d += timedelta(days=1)
        candidate_dt = found_amb or (now_ny + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)

    elif is_compilation:
        # Saturday 15:00 NY (3:00 PM EST/EDT) Mega-Arc / Full Game Movie slot
        while True:
            d_str = candidate_dt.strftime("%Y-%m-%d")
            slot_dt = candidate_dt.replace(hour=15, minute=0, second=0, microsecond=0)
            if candidate_dt.weekday() == 5 and (d_str, 15) not in occupied_slots and slot_dt > now_ny + timedelta(minutes=30):
                if not last_series_dt or slot_dt > last_series_dt:
                    candidate_dt = slot_dt
                    break
            candidate_dt += timedelta(days=1)

    elif is_priority_launch_game(game_title):
        # Flagship Launch (Grand Theft Auto VI): Clean 1/day at prime 14:30 NY (17:30 NY fallback)
        # on the earliest future day with 0 existing GTA VI slots and < 2 total long-form uploads.
        gta_windows = [(14, 30), (17, 30), (13, 30), (21, 0)]
        probe_d = max(
            candidate_dt,
            (now_ny + timedelta(minutes=30)).replace(hour=0, minute=0, second=0, microsecond=0),
        )
        chosen_gta = None
        for _ in range(180):
            d_str = probe_d.strftime("%Y-%m-%d")
            existing_gta_hrs = series_daily_hours.get((d_str, target_norm), [])
            total_day_slots = len(set(all_daily_hours.get(d_str, [])))
            if len(existing_gta_hrs) < 1 and total_day_slots < 2:
                for hr_c, min_c in gta_windows:
                    slot_dt = probe_d.replace(hour=hr_c, minute=min_c, second=0, microsecond=0)
                    if (d_str, hr_c) not in occupied_slots and slot_dt > now_ny + timedelta(minutes=30):
                        if not last_series_dt or slot_dt > last_series_dt:
                            chosen_gta = slot_dt
                            break
                if chosen_gta:
                    break
            probe_d += timedelta(days=1)
        candidate_dt = chosen_gta or (now_ny + timedelta(days=1)).replace(hour=14, minute=30, second=0, microsecond=0)

    elif is_afk:
        # AFK Journey: Max 1 part/day and max 2 long-form uploads/day total so episodes don't self-cannibalize.
        is_catchup_afk = False
        if content_dt:
            try:
                c_date_chk = content_dt.date() if isinstance(content_dt, datetime) else content_dt
                is_catchup_afk = (c_date_chk < now_ny.date())
            except Exception:
                is_catchup_afk = False
        afk_windows = [(13, 30), (17, 30), (19, 0), (21, 0)] if is_catchup_afk else [(19, 0), (21, 0), (17, 30), (13, 30)]
        while True:
            d_str = candidate_dt.strftime("%Y-%m-%d")
            existing_afk_hrs = series_daily_hours.get((d_str, "afk_journey"), [])
            if len(existing_afk_hrs) < 1 and len(set(all_daily_hours.get(d_str, []))) < 2:
                chosen_slot = None
                for hr_c, min_c in afk_windows:
                    # Treat 19:00 and 21:00 as the same evening anchor unless catching up on a 2-part day
                    if not is_catchup_afk and hr_c in (19, 21) and any(h in (19, 21) for h in existing_afk_hrs) and len(existing_afk_hrs) >= 1:
                        continue
                    slot_dt = candidate_dt.replace(hour=hr_c, minute=min_c, second=0, microsecond=0)
                    if (d_str, hr_c) not in occupied_slots and slot_dt > now_ny + timedelta(minutes=30):
                        if not last_series_dt or slot_dt > last_series_dt:
                            if all(abs(hr_c - eh) >= 2 for eh in existing_afk_hrs):
                                chosen_slot = slot_dt
                                break
                if chosen_slot:
                    candidate_dt = chosen_slot
                    break
            candidate_dt += timedelta(days=1)

    else:
        # PC/Console Story Campaigns, Multiplayer/DMZ & Indie/Variety:
        # Multi-Lane Daily Grid:
        # - Flagship Campaigns: (09:00, 17:30 NY)
        # - Call of Duty MP & DMZ Dedicated Fast-Track Lane: (11:30, 15:30, 09:00, 17:30 NY) — never starved by Indie/PlinkIdle!
        # - Indie / Variety (PlinkIdle, Shred Dead): (13:30, 17:30, 09:00 NY)
        # - Evening AFK Journey Anchor: (19:00 / 21:00 NY)
        max_parts_per_day_for_series = 1
        min_hour_gap_same_series = 4

        if is_mp_or_dmz:
            window_priority = [(11, 30), (15, 30), (9, 0), (13, 30), (17, 30), (21, 0)]
        elif is_indie_or_variety:
            window_priority = [(13, 30), (17, 30), (9, 0), (21, 0)]
        else:
            # Flagship AAA Campaign: Morning 09:00 AM + Prime-Time 05:30 PM (17:30) first, then 13:30 / 21:00
            window_priority = [(9, 0), (17, 30), (13, 30), (21, 0)]

        # Reorder grid anchors using proven peak NY publish hours from closed-loop analytics when available
        sig_path = os.path.join(BASE_DIR, "channel_growth_signals.json")
        if os.path.exists(sig_path):
            try:
                sig_data = json.load(open(sig_path))
                peak_hrs = [int(h) for h in (sig_data.get("peak_ny_hours") or [])]
                if peak_hrs:
                    hour_rank = {hr: idx for idx, hr in enumerate(peak_hrs)}
                    window_priority = sorted(
                        window_priority,
                        key=lambda hm: (hour_rank.get(hm[0], 99), window_priority.index(hm)),
                    )
            except Exception:
                pass

        while True:
            d_str = candidate_dt.strftime("%Y-%m-%d")
            existing_series_hrs = series_daily_hours.get((d_str, target_norm), [])
            total_day_slots = len(set(all_daily_hours.get(d_str, [])))
            max_day_slots = 2

            if len(existing_series_hrs) < max_parts_per_day_for_series and total_day_slots < max_day_slots:
                chosen_slot = None
                for hr_c, min_c in window_priority:
                    # Leave 21:00 open for AFK Journey unless AFK is already scheduled that day
                    if hr_c == 21 and not series_daily_hours.get((d_str, "afk_journey")):
                        continue
                    slot_dt = candidate_dt.replace(hour=hr_c, minute=min_c, second=0, microsecond=0)
                    if (d_str, hr_c) not in occupied_slots and slot_dt > now_ny + timedelta(minutes=30):
                        if not last_series_dt or slot_dt > last_series_dt:
                            if all(abs(hr_c - eh) >= min_hour_gap_same_series for eh in existing_series_hrs):
                                chosen_slot = slot_dt
                                break
                if chosen_slot:
                    candidate_dt = chosen_slot
                    break
            candidate_dt += timedelta(days=1)

    candidate_utc = candidate_dt.astimezone(timezone.utc)
    publish_iso = candidate_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    publish_date = candidate_dt.strftime("%Y-%m-%d")

    return publish_date, publish_iso

ART_BANK_AFK = os.path.join(BASE_DIR, "thumbnails/art_bank/afk_journey")
os.makedirs(ART_BANK_AFK, exist_ok=True)

def resolve_afk_art(part_num, subtitle=""):
    """
    Finds the highest quality authentic storybook anime key art for this AFK Journey part.
    1. Exact part match: afk_p{part_num}_art_clean*.jpg
    2. Semantic boss/quest keyword match against subtitle
    3. Curated rotation strictly across verified un-lettered afk_p*_art_clean* and afk_hero_* files
    """
    if os.path.exists(ART_BANK_AFK):
        files = [f for f in os.listdir(ART_BANK_AFK) if not f.startswith(".") and f.lower().endswith((".jpg", ".png"))]
        # 1. Exact clean part art in art bank
        for f in sorted(files):
            fl = f.lower()
            if any(bad in fl for bad in ["master", "compact", "safe", "preview", "crop", "bad", "120fps", "mobile"]):
                continue
            m = re.search(r"afk_p(\d+)_art_clean", fl)
            if m:
                try:
                    if int(m.group(1)) == int(float(part_num)):
                        return os.path.join(ART_BANK_AFK, f)
                except ValueError:
                    pass

        # 2. Semantic boss/quest match against subtitle
        sub_low = (subtitle or "").lower()
        semantic_map = [
            (["titan reaver", "glyphshade", "ironwall", "golem"], "afk_p53_art_clean.jpg"),
            (["snow stomper", "frost", "blizzard"], "afk_p51_art_clean.jpg"),
            (["marshtoad", "croaker", "swamp", "alchemy"], "afk_p48_art_clean.jpg"),
            (["phantimal", "safekeeping", "spirit"], "afk_p49_art_clean.jpg"),
            (["talking root", "treant", "ancient tree"], "afk_p50_art_clean.jpg"),
            (["supreme arena", "arena"], "afk_p52_art_clean.jpg"),
        ]
        for keywords, target_file in semantic_map:
            if any(k in sub_low for k in keywords):
                cand_p = os.path.join(ART_BANK_AFK, target_file)
                if os.path.exists(cand_p):
                    return cand_p

        # 3. Pick strictly from verified un-lettered clean art bank (afk_p*_art_clean* and afk_hero_*)
        clean_pool = sorted([
            os.path.join(ART_BANK_AFK, f) for f in files
            if (f.lower().startswith("afk_p") and "_art_clean" in f.lower())
            or f.lower().startswith("afk_hero_")
        ])
        if clean_pool:
            return clean_pool[int(float(part_num)) % len(clean_pool)]

    return None

def render_afk_thumbnail(part_num, subtitle_text, video_path, out_master_path, out_sq_path, date_badge_str="120FPS"):
    # Check if an authentic master thumbnail was already pre-crafted
    if os.path.exists(out_master_path) and os.path.getsize(out_master_path) > 200 * 1024:
        logger.info(f"✅ Utilizing pre-existing authentic master thumbnail: {os.path.basename(out_master_path)}")
        if not os.path.exists(out_sq_path):
            im = Image.open(out_master_path).convert("RGB")
            w, h = im.size
            sq_left = (w - 1080) // 2
            im.crop((sq_left, 0, sq_left + 1080, 1080)).save(out_sq_path, "JPEG", quality=94)
        return

    art_path = resolve_afk_art(part_num)
    if art_path and os.path.exists(art_path):
        logger.info(f"🎨 Rendering from authentic AFK art bank: {os.path.basename(art_path)}")
        bg = Image.open(art_path).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    else:
        logger.warning(f"⚠️ No key art found in art bank! Initializing dark fantasy gradient canvas.")
        bg = Image.new("RGBA", (1920, 1080), (20, 25, 45))

    bg = ImageEnhance.Contrast(bg).enhance(1.08)
    bg = ImageEnhance.Color(bg).enhance(1.10)

    # Top-center vignette overlay
    overlay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw_ol = ImageDraw.Draw(overlay)
    draw_ol.ellipse([450, -180, 1470, 440], fill=(0, 0, 0, 195))
    overlay = overlay.filter(ImageFilter.GaussianBlur(40))
    bg = Image.alpha_composite(bg, overlay)

    logo_path = os.path.join(BASE_DIR, "assets/logos/afk_logo_official.png")
    if os.path.exists(logo_path):
        logo_im = Image.open(logo_path).convert("RGBA")
        lw, lh = logo_im.size
        target_lw = 400
        target_lh = int(lh * (target_lw / lw))
        scaled_logo = logo_im.resize((target_lw, target_lh), Image.Resampling.LANCZOS)
        lx = (1920 - target_lw) // 2
        ly = 40
        bg.alpha_composite(scaled_logo, (lx, ly))
        top_offset = ly + target_lh + 10
    else:
        f_afk = ImageFont.truetype(FONT_PATH, 58)
        b_afk = f_afk.getbbox("AFK JOURNEY")
        afk_w = b_afk[2] - b_afk[0]
        d_temp = ImageDraw.Draw(bg)
        d_temp.text(((1920 - afk_w) // 2, 45), "AFK JOURNEY", font=f_afk, fill=(255, 255, 255), stroke_fill=(0, 0, 0), stroke_width=5)
        top_offset = 115

    f_part = ImageFont.truetype(FONT_PATH, 54)
    f_badge = ImageFont.truetype(FONT_PATH, 34)

    part_text = f"PART {part_num}"
    b_part = f_part.getbbox(part_text)
    pw = b_part[2] - b_part[0]
    px = (1920 - pw) // 2
    py = top_offset

    d = ImageDraw.Draw(bg)
    d.text((px, py), part_text, font=f_part, fill=(255, 255, 255), stroke_fill=(0, 0, 0), stroke_width=4)

    # Date badge pill
    b_b = f_badge.getbbox(date_badge_str)
    bw = b_b[2] - b_b[0]
    bh = b_b[3] - b_b[1]
    pill_w = bw + 28
    pill_h = bh + 14
    pill_x = (1920 - pill_w) // 2
    pill_y = py + 62

    d.rounded_rectangle([pill_x, pill_y, pill_x + pill_w, pill_y + pill_h], radius=7, fill=(0, 0, 0, 220), outline=(255, 215, 0), width=2)
    d.text((pill_x + 14, pill_y + 4), date_badge_str, font=f_badge, fill=(255, 225, 50))

    sub_clean = subtitle_text.upper().replace("PLAYTHROUGH", "").replace("WALKTHROUGH", "").strip()
    sub_size = 105
    f_sub = ImageFont.truetype(FONT_PATH, sub_size)
    bbox = f_sub.getbbox(sub_clean)
    tw = bbox[2] - bbox[0]
    while tw > 620 and sub_size > 60:
        sub_size -= 4
        f_sub = ImageFont.truetype(FONT_PATH, sub_size)
        bbox = f_sub.getbbox(sub_clean)
        tw = bbox[2] - bbox[0]

    # Theme rotation: cyan, gold, purple, green, fire
    themes_list = ["cyan", "gold", "purple", "green", "fire"]
    th = COLOR_THEMES[themes_list[part_num % len(themes_list)]]

    sx = (1920 - tw) // 2
    sy = pill_y + 60

    glow_layer = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d_glow = ImageDraw.Draw(glow_layer)
    d_glow.text((sx, sy), sub_clean, font=f_sub, fill=th["glow"], stroke_fill=th["glow"], stroke_width=18)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(14))
    bg = Image.alpha_composite(bg, glow_layer)

    d_final = ImageDraw.Draw(bg)
    d_final.text((sx, sy), sub_clean, font=f_sub, fill=th["text"], stroke_fill=th["stroke"], stroke_width=6)

    im = bg.convert("RGB")
    im.save(out_master_path, "JPEG", quality=95)

    # 1:1 Square card
    w, h = im.size
    sq_left = (w - 1080) // 2
    sq_crop = im.crop((sq_left, 0, sq_left + 1080, 1080))
    sq_crop.save(out_sq_path, "JPEG", quality=94)

    # 4:5 verification crop
    crop_w = int(h * (470 / 589))
    x0 = (w - crop_w) // 2
    im.crop((x0, 0, x0 + crop_w, h)).save(os.path.join(VERIFY_DIR, f"crop_4x5_Part_{part_num}.jpg"), "JPEG", quality=92)


def make_vtt(chapters, out_path, video_path=None, is_ambiance: bool = False):
    speech_segs = None
    if video_path and os.path.exists(video_path) and not is_ambiance:
        try:
            from audio_mastering import get_video_speech_profile
            sp = get_video_speech_profile(video_path, full_timeline=False)
            if sp and sp.get("has_live_commentary"):
                speech_segs = sp.get("segments") or []
        except Exception:
            speech_segs = None
    try:
        from subtitle_generator import generate_hybrid_vtt
        return generate_hybrid_vtt(chapters, out_path, speech_segments=speech_segs, is_ambiance=is_ambiance)
    except Exception:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n")
            for i, c in enumerate(chapters or []):
                parts = str(c).split(" - ", 1)
                ts = parts[0].strip()
                desc = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", parts[1].strip() if len(parts) > 1 else f"Chapter {i+1}")
                ts_parts = ts.split(":")
                if len(ts_parts) == 2:
                    start_vtt = f"00:{ts_parts[0]}:{ts_parts[1]}.000"
                    end_sec_val = int(ts_parts[0]) * 60 + int(ts_parts[1]) + 5
                else:
                    start_vtt = f"{ts_parts[0]}:{ts_parts[1]}:{ts_parts[2]}.000"
                    end_sec_val = int(ts_parts[0]) * 3600 + int(ts_parts[1]) * 60 + int(ts_parts[2]) + 5
                eh, em = divmod(end_sec_val, 3600)
                em, es = divmod(em, 60)
                end_vtt = f"{eh:02d}:{em:02d}:{es:02d}.000"
                f.write(f"{i+1}\n{start_vtt} --> {end_vtt}\n{desc}\n\n")
        return out_path

def get_afk_creation_date_info(video_path):
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', video_path]
        d = json.loads(subprocess.check_output(cmd))
        tags = d.get('format', {}).get('tags', {})
        apple_date = tags.get('com.apple.quicktime.creationdate')
        raw_dt = None
        if apple_date:
            try:
                raw_dt = datetime.fromisoformat(apple_date)
            except Exception:
                pass
        if not raw_dt:
            ctime = tags.get('creation_time')
            if ctime:
                try:
                    raw_dt = datetime.fromisoformat(ctime.replace('Z', '+00:00'))
                except Exception:
                    pass
        if not raw_dt:
            m_fn = re.search(r"(\d{2})-(\d{2})-(\d{4})", os.path.basename(video_path))
            if m_fn:
                try:
                    raw_dt = datetime(int(m_fn.group(3)), int(m_fn.group(1)), int(m_fn.group(2)), 12, 0, 0, tzinfo=timezone.utc)
                except Exception:
                    pass
        if not raw_dt:
            raw_dt = datetime.fromtimestamp(os.path.getmtime(video_path), tz=timezone.utc)
        
        import zoneinfo
        tz_ny = zoneinfo.ZoneInfo("America/New_York")
        local_dt = raw_dt.astimezone(tz_ny)

        month_str = local_dt.strftime('%b').upper()
        day_num = local_dt.day
        date_badge = f"{month_str} {day_num}"
        date_title = f"{month_str} {day_num}"
        return date_badge, date_title, local_dt
    except Exception:
        return "SEP 28", datetime.now().strftime('%b %d').upper(), datetime.now()


def _find_previous_episode_video_id(game_title: str, part_num: int, channel_key: str = "main"):
    """Locates the uploaded YouTube video_id for (game_title, part_num - 1) on the same channel across queue/processed packages."""
    try:
        target_part = int(float(part_num or 1)) - 1
    except Exception:
        return None
    if target_part < 1 or not os.path.exists(QUEUE_DIR):
        return None

    import glob as _glob
    g_norm = re.sub(r"[^a-z0-9]", "", str(game_title or "").lower())
    eff_ch = (channel_key or "main").strip().lower()
    pkg_files = (
        [os.path.join(QUEUE_DIR, f) for f in os.listdir(QUEUE_DIR) if f.startswith("package_") and f.endswith(".json")]
        + _glob.glob(os.path.join(QUEUE_DIR, "processed", "**", "package_*.json"), recursive=True)
    )
    for pf_path in pkg_files:
        try:
            with open(pf_path, "r") as pf:
                pd = json.load(pf)
            if not isinstance(pd, dict) or pd.get("is_ambiance") or pd.get("is_compilation"):
                continue
            pd_ch = (pd.get("target_channel_key") or "main").strip().lower()
            if pd_ch != eff_ch:
                continue
            vid = pd.get("youtube_video_id") or pd.get("video_id")
            if not vid:
                continue
            pd_norm = re.sub(r"[^a-z0-9]", "", str(pd.get("game_title") or "").lower())
            pd_part = int(float(pd.get("part_num") or -1))
            if pd_norm == g_norm and pd_part == target_part:
                return vid
        except Exception:
            continue
    return None


def build_episode_modes_breakdown(game_title: str, chapters: list, subtitle: str = "") -> dict:
    """
    Aggregates all authentic modes, maps, tower floors, stage ranges, bosses, and challenges
    from `chapters` + `subtitle` so:
    1. `combat_highlights`: prioritizes major boss/tower/stage/contract/mode highlights for the
       above-the-fold opening sentence (never leading with routine menus like Homestead Forge).
    2. `modes_block`: produces a complete structured breakdown listing every specific mode played
       across the episode (critical for AFK Journey mode coverage & CoD/RPG retention).
    """
    g_low = (game_title or "").lower()
    is_afk = "afk journey" in g_low
    is_cod = ("call of duty" in g_low) or ("modern warfare" in g_low)

    mode_buckets = {}
    combat_highlights = []
    seen_comb = set()
    info_callout_lines = []
    info_hl_labels = []

    def _clean_item_text(raw_s: str) -> str:
        s = re.sub(r"^\d{1,2}:\d{2}(?::\d{2})?\s*[-–—]\s*", "", str(raw_s or "")).strip()
        s = re.sub(r"(?i)\bwalk[- ]?through\b|\bwalkthru\b", "Playthrough", s)
        s = re.sub(r"\s+", " ", s).strip(" -|:")
        return s

    afk_mode_order = [
        ("Dream Realm", ("dream realm", "marshtoad", "croaker", "skyclops", "snow stomper", "necrodrakon", "lone gaze", "harvester", "orvonia", "thalassa", "talking root", "plague")),
        ("Primal Lord & Guild Raid", ("primal lord", "guild battle", "guild raid", "desolate grounds", "doomscourge", "battle drill", "ravaged realm")),
        ("Legend Trial Towers & Treasures", ("legend trial", "tower of", "treasure", "floor", "spire")),
        ("Phantimal & AFK Stages", ("phantimal", "afk stage", "deficit")),
        ("Season Events & Clashfronts", ("season event", "clashfront", "relentless rumble", "showdown smackdown", "crystal defense", "wandering echoes", "fabled road")),
        ("Supreme Arena & PvP", ("supreme arena", "arena", "honor duel")),
        ("Arcane Labyrinth & Dura's Trials", ("arcane labyrinth", "labyrinth", "dura's trial", "duras trial")),
        ("Story Quests & Resonating Hall", ("esperia story", "main quest", "resonating hall", "soul pact", "story")),
        ("Redeem Codes", ("redeem code", "gift code", "promo code", "redemption code")),
        ("Patch Notes & Game Updates", ("patch notes", "patch note", "game update", "update notice", "update details", "hotfix", "dev letter", "developer mail", "developer notes")),
        ("Guild, Alliance & League Mail", ("guild & alliance mail", "guild mail", "alliance mail", "league mail", "guild notice", "alliance notice", "league update")),
        ("Homestead & Daily Routine", ("daily routine", "homestead", "alchemy workshop", "forge", "kitchen", "essenc", "bounty")),
    ]

    for ch in (chapters or []):
        ts_m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-–—:]", str(ch or "").strip())
        ts_str = ts_m.group(1) if ts_m else ""
        body = _clean_item_text(ch)
        if not body or len(body) < 4:
            continue
        m_br = re.match(r"^\[([^\]]+)\]:?\s*(.+)$", body)
        br_tag = m_br.group(1).strip() if m_br else ""
        detail = m_br.group(2).strip() if m_br else body
        combined_low = f"{br_tag} {detail}".lower()

        ts_part = f" ({ts_str})" if ts_str else ""
        if any(k in combined_low for k in ("redeem code", "gift code", "promo code", "redemption code")):
            info_callout_lines.append(f"• 🎁 Redeem Codes{ts_part}: {detail}")
            if "Redeem Codes" not in info_hl_labels:
                info_hl_labels.append("Redeem Codes")
        elif any(k in combined_low for k in ("patch notes", "patch note", "game update", "update notice", "update details", "hotfix", "dev letter", "developer mail", "developer notes")):
            info_callout_lines.append(f"• 📜 Patch Notes & Game Update{ts_part}: {detail}")
            if "Patch Notes" not in info_hl_labels:
                info_hl_labels.append("Patch Notes")
        elif any(k in combined_low for k in ("guild & alliance mail", "guild mail", "alliance mail", "league mail", "guild notice", "alliance notice", "league update")):
            info_callout_lines.append(f"• 🛡️ Guild / Alliance / League Mail{ts_part}: {detail}")
            if "Guild & Alliance Mail" not in info_hl_labels:
                info_hl_labels.append("Guild & Alliance Mail")

        if is_afk:
            bucket_name = "Other Esperia Modes"
            for m_label, kws in afk_mode_order:
                if any(k in combined_low for k in kws):
                    bucket_name = m_label
                    break
            mode_buckets.setdefault(bucket_name, [])
            if detail.lower() not in [x.lower() for x in mode_buckets[bucket_name]]:
                mode_buckets[bucket_name].append(detail)
            is_routine = bucket_name == "Homestead & Daily Routine"
            hl_cand = detail.split(" - ", 1)[0].strip() if " - " in detail else detail
            if not is_routine and len(hl_cand) <= 46 and hl_cand.lower() not in seen_comb:
                seen_comb.add(hl_cand.lower())
                combat_highlights.append(hl_cand)
        elif is_cod:
            if br_tag:
                bucket_name = br_tag.split(" - ")[0].strip() if " - " in br_tag else br_tag
            elif "dmz" in g_low:
                bucket_name = "Operations & Contracts" if any(k in combined_low for k in ("operation", "contract", "safe", "hostage", "sam", "stronghold")) else ("Exfil Showdowns" if "exfil" in combined_low else "Tactical Zone Sweeps")
            else:
                bucket_name = "Match Modes & Maps"
            mode_buckets.setdefault(bucket_name, [])
            entry_txt = f"{br_tag}: {detail}" if br_tag and br_tag.lower() not in detail.lower() and len(br_tag) <= 34 else detail
            if entry_txt.lower() not in [x.lower() for x in mode_buckets[bucket_name]]:
                mode_buckets[bucket_name].append(entry_txt)
            hl_cand = br_tag if (br_tag and len(br_tag) <= 38) else detail.split(" - ", 1)[0].strip()
            if hl_cand.lower() not in seen_comb and len(hl_cand) <= 44:
                seen_comb.add(hl_cand.lower())
                combat_highlights.append(hl_cand)
        else:
            bucket_name = br_tag or "Key Milestones"
            mode_buckets.setdefault(bucket_name, [])
            if detail.lower() not in [x.lower() for x in mode_buckets[bucket_name]]:
                mode_buckets[bucket_name].append(detail)
            hl_cand = detail.split(" - ", 1)[0].strip()
            if hl_cand.lower() not in seen_comb and len(hl_cand) <= 44:
                seen_comb.add(hl_cand.lower())
                combat_highlights.append(hl_cand)

    sub_clauses = [p.strip() for p in re.split(r"[&,+]", str(subtitle or "")) if len(p.strip()) >= 3]
    for sc in reversed(sub_clauses):
        if sc.lower() not in seen_comb and len(sc) <= 44:
            seen_comb.add(sc.lower())
            combat_highlights.insert(0, sc)

    for hl_info in reversed(info_hl_labels):
        if hl_info.lower() not in seen_comb:
            seen_comb.add(hl_info.lower())
            combat_highlights.insert(min(2, len(combat_highlights)), hl_info)

    lines_out = []
    if is_afk:
        ordered_keys = [m_lbl for m_lbl, _ in afk_mode_order if m_lbl in mode_buckets]
        for k_other in mode_buckets:
            if k_other not in ordered_keys:
                ordered_keys.append(k_other)
        if ordered_keys:
            lines_out.append("⚔️ AFK JOURNEY MODES, STAGES & CHALLENGES IN THIS EPISODE:")
            for k in ordered_keys:
                vals = mode_buckets[k][:5]
                lines_out.append(f"• {k}: {' | '.join(vals)}")
    elif is_cod and mode_buckets:
        lines_out.append("🎯 MAPS, MODES & CHALLENGES IN THIS EPISODE:")
        for k, vals in list(mode_buckets.items())[:8]:
            lines_out.append(f"• {k}: {' | '.join(vals[:4])}")
    elif "grand theft auto" in g_low and mode_buckets:
        lines_out.append("🌴 MISSIONS, WORLD EVENTS & ACTIVITIES IN THIS EPISODE:")
        for k, vals in list(mode_buckets.items())[:8]:
            lines_out.append(f"• {k}: {' | '.join(vals[:4])}")
    elif mode_buckets:
        lines_out.append("🎮 STAGES, BOSSES & CHALLENGES IN THIS EPISODE:")
        for k, vals in list(mode_buckets.items())[:8]:
            lines_out.append(f"• {k}: {' | '.join(vals[:4])}")

    info_callout_block = (
        "📬 IN-GAME MAIL, CODES & UPDATES IN THIS EPISODE:\n" + "\n".join(info_callout_lines)
        if info_callout_lines else ""
    )
    return {
        "combat_highlights": combat_highlights[:5],
        "modes_block": "\n".join(lines_out),
        "info_callout_block": info_callout_block,
    }


def recover_interrupted_staging_jobs() -> int:
    """Restores any interrupted video files from `staging/` back into `Unprocessed videos/`."""
    os.makedirs(STAGING_DIR, exist_ok=True)
    restored = 0
    orig_hint = ""
    staging_hint = ""
    if os.path.exists(STAGING_JOB_FILE):
        try:
            with open(STAGING_JOB_FILE, "r", encoding="utf-8") as sjf:
                job = json.load(sjf) or {}
            orig_hint = str(job.get("orig_path") or "")
            staging_hint = str(job.get("staging_path") or "")
        except Exception:
            pass

    if staging_hint and os.path.exists(staging_hint):
        restore_name = os.path.basename(orig_hint) if orig_hint else os.path.basename(staging_hint)
        restore_dst = os.path.join(WATCH_DIR, restore_name)
        if not os.path.exists(restore_dst):
            shutil.move(staging_hint, restore_dst)
            restored += 1
            logger.info(f"♻️ [CRASH RECOVERY] Restored interrupted staged file -> Unprocessed videos/{restore_name}")

    for rem_fn in os.listdir(STAGING_DIR):
        if rem_fn.startswith("."):
            continue
        rem_p = os.path.join(STAGING_DIR, rem_fn)
        if os.path.isfile(rem_p) and rem_fn.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
            restore_dst = os.path.join(WATCH_DIR, rem_fn)
            if not os.path.exists(restore_dst):
                shutil.move(rem_p, restore_dst)
                restored += 1
                logger.info(f"♻️ [CRASH RECOVERY] Restored orphaned staged file -> Unprocessed videos/{rem_fn}")

    if os.path.exists(STAGING_JOB_FILE):
        try:
            os.remove(STAGING_JOB_FILE)
        except OSError:
            pass
    return restored


def process_video_file(video_path):
    """Per-episode budget-bounded & crash-recoverable wrapper around `_process_video_file_impl`."""
    from gemini_cost_guard import episode_spend_scope
    filename = os.path.basename(video_path)
    with episode_spend_scope(filename):
        try:
            return _process_video_file_impl(video_path)
        except Exception:
            try:
                recover_interrupted_staging_jobs()
            except Exception:
                pass
            raise


def _process_video_file_impl(video_path):
    filename = os.path.basename(video_path)
    logger.info(f"🚀 INITIATING AUTOMATED PIPELINE FOR: {filename}")

    # 0.0 AFK Journey Continuous Game-Audio Guarantee (heals silent iOS drops before health check)
    if filename.lower().startswith("screenrecording_") or "afk" in filename.lower():
        try:
            from audio_mastering import ensure_afk_audio_continuity
            heal_pre = ensure_afk_audio_continuity(video_path, min_silence_sec=10.0, silence_thresh_db=-48.0, in_place=True)
            if heal_pre.get("healed_seconds", 0) > 0:
                logger.info(
                    f"🔊 [AFK AUDIO CONTINUITY] Restored {heal_pre['healed_seconds']:.1f}s silent span(s) "
                    f"({heal_pre.get('status')}) in {filename}"
                )
        except Exception as heal_err:
            logger.warning(f"AFK audio continuity pre-heal notice: {heal_err}")

    # 0. Pre-Flight Video & Audio Health Audit
    healthy, health_msg = audit_stream_health(video_path)
    if not healthy:
        quarantine_dir = os.path.join(BASE_DIR, "quarantine")
        os.makedirs(quarantine_dir, exist_ok=True)
        q_dest = os.path.join(quarantine_dir, filename)
        logger.error(
            f"🛑 [CORRUPTION QUARANTINE] Pre-flight stream health audit failed for '{filename}': {health_msg}\n"
            f"Quarantining file to '{q_dest}'."
        )
        emit_deduped_health_alert(f"quarantine_corrupt_{filename}", "Video Quarantined", f"{filename}: {health_msg}", cooldown_hours=24.0)
        try:
            shutil.move(video_path, q_dest)
        except Exception as qe:
            logger.error(f"Failed to move corrupted file to quarantine: {qe}")
        return False

    # Deep Technical Stream Profiling
    stream_info = probe_video_stream(video_path)
    logger.info(
        f"📊 Stream Profile for '{filename}': {stream_info['res_label']} ({stream_info['width']}x{stream_info['height']}), "
        f"{stream_info['fps_label']} ({stream_info['fps']:.1f} fps), Codec: {stream_info.get('audio_codec')}, "
        f"Duration: {stream_info['duration']:.1f}s, Audio: {stream_info['has_audio']}"
    )

    # Duration Guard: Skip and quarantine accidental short test clips (< 180s)
    if stream_info["duration"] < 180:
        quarantine_dir = os.path.join(BASE_DIR, "quarantine", "short_clips")
        os.makedirs(quarantine_dir, exist_ok=True)
        q_dest = os.path.join(quarantine_dir, filename)
        logger.warning(
            f"⚠️ [DURATION GUARD] File '{filename}' is only {stream_info['duration']:.1f}s (< 180s).\n"
            f"Quarantining to '{q_dest}' to prevent publishing incomplete / test recordings as episodes."
        )
        try:
            shutil.move(video_path, q_dest)
        except Exception as qe:
            logger.error(f"Failed to move short clip to quarantine: {qe}")
        return False

    # Hardware Recording Fingerprint Guard: Prevent iCloud re-sync duplicate uploads
    try:
        cand_size = os.path.getsize(video_path)
        cand_dur = round(float(stream_info.get("duration", 0)), 1)
        cand_ct = (stream_info.get("creation_time") or "").split(";")[0].strip()
        is_amb_fn = any(k in filename.lower() for k in ("ambien", "ambian", "soundscape", "timelapse", "day_to_night", "day-to-night"))
        skip_walk_dirs = {"split_originals", "duplicates_skipped", "spliced_segments", "temp_episodes"}
        for root_p, dirs_p, files_p in os.walk(PROCESSED_BASE):
            dirs_p[:] = [d_sub for d_sub in dirs_p if d_sub not in skip_walk_dirs]
            for fp in files_p:
                if not fp.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".avi")):
                    continue
                if is_amb_fn and "ambien" not in fp.lower() and "ambian" not in fp.lower():
                    continue
                existing_p = os.path.join(root_p, fp)
                try:
                    ex_size = os.path.getsize(existing_p)
                    # Check if creation_time matches or size is within 250MB (accounting for audio mastering + head/tail/homescreen trimming)
                    if cand_dur > 0:
                        ex_info = probe_video_stream(existing_p)
                        ex_dur = round(float(ex_info.get("duration", 0)), 1)
                        ex_ct = (ex_info.get("creation_time") or "").split(";")[0].strip()
                        same_ct_or_missing = (not cand_ct or not ex_ct or cand_ct == ex_ct)
                        if "_split_pt" not in filename.lower() and (
                            (cand_ct and ex_ct and cand_ct == ex_ct and abs(cand_dur - ex_dur) <= 600.0) or (
                                same_ct_or_missing and abs(cand_dur - ex_dur) <= 6.0 and abs(cand_size - ex_size) < 120 * 1024 * 1024
                            )
                        ):
                            dup_dir = os.path.join(BASE_DIR, "quarantine", "duplicates")
                            os.makedirs(dup_dir, exist_ok=True)
                            dup_dest = os.path.join(dup_dir, filename)
                            logger.warning(
                                f"🛑 [DUPLICATE RECORDING GUARD] '{filename}' ({cand_size:,}B, {cand_dur}s, ct={cand_ct}) "
                                f"matches already-processed episode '{fp}' ({ex_size:,}B, {ex_dur}s, ct={ex_ct}). "
                                f"Moving duplicate to '{dup_dest}'."
                            )
                            shutil.move(video_path, dup_dest)
                            return False
                except Exception:
                    continue
    except Exception as dup_e:
        logger.warning(f"Duplicate check warning: {dup_e}")

    game_title, confidence = detect_game_from_video(video_path, filename)
    if not game_title or not is_allowlisted_game(game_title):
        quarantine_dir = os.path.join(BASE_DIR, "quarantine", "needs_game_id")
        os.makedirs(quarantine_dir, exist_ok=True)
        q_dest = os.path.join(quarantine_dir, filename)
        logger.error(
            f"🛑 [SAFETY QUARANTINE] Unrecognized or non-allowlisted game '{game_title}' for '{filename}'.\n"
            f"Quarantining file to '{q_dest}' to prevent publishing generic or misclassified episodes."
        )
        send_macos_notification(
            "Unknown Game Quarantined",
            f"Moved {filename} to quarantine/needs_game_id/ — confirm game title before publishing.",
            sound="Basso",
        )
        try:
            shutil.move(video_path, q_dest)
        except Exception as qe:
            logger.error(f"Failed to move file to quarantine: {qe}")
        return False

    is_afk = (game_title == "AFK Journey")
    is_ambiance = False
    amb_info = {}
    if not is_afk:
        try:
            from video_editor import detect_ambiance_recording
            amb_info = detect_ambiance_recording(video_path, game_title=game_title) or {}
            if amb_info.get("is_pause_menu"):
                pm_dir = os.path.join(BASE_DIR, "quarantine", "pause_menus")
                os.makedirs(pm_dir, exist_ok=True)
                pm_dest = os.path.join(pm_dir, filename)
                logger.warning(
                    f"🛑 [PAUSE MENU QUARANTINE] '{filename}' is a stuck pause menu ({amb_info.get('reason')}) — moving to '{pm_dest}'."
                )
                try:
                    shutil.move(video_path, pm_dest)
                except Exception as pme:
                    logger.error(f"Failed moving pause menu {filename} to quarantine: {pme}")
                return False
            is_ambiance = bool(amb_info.get("is_ambiance"))
        except Exception as amb_e:
            logger.warning(f"Ambiance detection notice for {filename}: {amb_e}")

    logger.info(f"🎮 Target Game Series Confirmed: '{game_title}' (Confidence: {confidence:.0%}, Mobile: {is_afk}, Ambiance: {is_ambiance})")

    if not is_afk:
        crop_filter_pb = _detect_pillarbox_crop_filter(video_path)
        if crop_filter_pb:
            crop_tag = "AMBIANCE 16:9 CROP" if is_ambiance else "GAMEPLAY 16:9 CROP"
            logger.info(f"✂️ [{crop_tag}] Removing black pillarbox sidebars from '{filename}' via '{crop_filter_pb}'...")
            if _apply_pillarbox_crop_inplace(video_path, crop_filter_pb):
                stream_info = probe_video_stream(video_path)
                logger.info(f"✅ [{crop_tag}] Cropped '{filename}' -> {stream_info.get('width')}x{stream_info.get('height')} ({stream_info.get('format_badge')})")

    clean_game_dir = game_title.replace(" ", "_").replace(":", "")
    amb_key = ""
    amb_date_tag = ""
    if is_ambiance:
        logger.info(
            f"🌅 [AMBIANCE ARCHIVE MODE] Keeping '{filename}' as ONE uncut {game_title} Ambiance Archive video "
            f"({amb_info.get('reason', 'static_camera')}) — preserving episodic Part numbers!"
        )
        part_num = 0
        _, _, eff_dt_amb = get_afk_creation_date_info(video_path)
        amb_date_tag = eff_dt_amb.strftime("%Y%m%d") if eff_dt_amb else datetime.now().strftime("%Y%m%d")
        date_badge, date_title = stream_info["format_badge"], ""
        eff_dt = eff_dt_amb
        dest_dir = os.path.join(PROCESSED_BASE, clean_game_dir)
        ext_in = os.path.splitext(filename)[1] or ".mp4"
        amb_key = f"Ambience_{amb_date_tag}"
        idx_amb = 1
        while (
            os.path.exists(os.path.join(dest_dir, f"{game_title.replace(' ', '_')}_{amb_key}{ext_in}"))
            or os.path.exists(os.path.join(QUEUE_DIR, f"package_{clean_game_dir}_{amb_key}.json"))
        ):
            idx_amb += 1
            amb_key = f"Ambience_{amb_date_tag}_{idx_amb}"
        dest_filename = f"{game_title.replace(' ', '_')}_{amb_key}{ext_in}"
    elif is_afk:
        part_num = get_next_afk_part_num()
        date_badge, date_title, eff_dt = get_afk_creation_date_info(video_path)
        dest_filename = f"AFK part {part_num} ({eff_dt.strftime('%-m:%-d:%y')}).MP4"
        dest_dir = os.path.join(PROCESSED_BASE, "AFK_Journey")
    else:
        date_badge, date_title = stream_info["format_badge"], ""
        eff_dt = None
        is_split_child = "_split_pt" in filename.lower()
        part_match = None if is_split_child else re.search(r"part\s*(\d+(?:\.\d+)?)", filename, re.IGNORECASE)
        if part_match:
            cand_p = int(float(part_match.group(1)))
            clean_g_chk = game_title.replace(" ", "_").replace(":", "")
            already_used = (
                os.path.exists(
                    os.path.join(
                        PROCESSED_BASE,
                        clean_g_chk,
                        f"{game_title.replace(' ', '_')}_part {cand_p}{os.path.splitext(filename)[1]}",
                    )
                )
                or os.path.exists(os.path.join(QUEUE_DIR, f"package_{clean_g_chk}_Part_{cand_p}.json"))
            )
            part_num = get_next_part_num(game_title) if already_used else cand_p
        else:
            part_num = get_next_part_num(game_title)
        if "multiplayer" in filename.lower() or "multiplayer" in game_title.lower() or (game_title == "Call of Duty: Modern Warfare 4" and part_num >= 3):
            _, date_title, eff_dt = get_afk_creation_date_info(video_path)
        dest_filename = f"{game_title.replace(' ', '_')}_part {part_num}{os.path.splitext(filename)[1]}"
        dest_dir = os.path.join(PROCESSED_BASE, clean_game_dir)

    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, dest_filename)

    # 0. Initialize Atomic State Machine
    state_machine = PipelineStateMachine()
    state_machine.transition(game_title, part_num if not is_ambiance else amb_key, "INGESTED", {"file": filename, "dest": dest_filename})

    # 0.4 Pre-Edit Speech & Live Commentary Audit (maps every spoken sentence BEFORE any trimming or splicing runs)
    # Pure No-Commentary default (`FORCE_NO_COMMENTARY_DEFAULT=1` by default): skip live-voice classification
    # unless explicitly opted back in with `FORCE_NO_COMMENTARY_DEFAULT=0`.
    sp_full = None
    has_live_commentary = False
    live_voice_info = {"has_live_commentary": False, "detection_source": "none"}
    if not is_ambiance and os.getenv("FORCE_NO_COMMENTARY_DEFAULT", "1") != "1":
        try:
            from audio_mastering import detect_live_voice_commentary, get_video_speech_profile
            live_voice_info = detect_live_voice_commentary(video_path, game_title=game_title)
            has_live_commentary = bool(live_voice_info.get("has_live_commentary", False))
            if has_live_commentary:
                sp_full = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
                logger.info(
                    f"🎙️ [LIVE COMMS DETECTED] {game_title} Part {part_num}: "
                    f"source={live_voice_info.get('detection_source')} | "
                    f"speech_density={sp_full.get('speech_density_pct')}% | "
                    f"in_video_intro={sp_full.get('has_in_video_intro')} | "
                    f"in_video_outro={sp_full.get('has_in_video_outro')}"
                )
        except Exception as lv_err:
            logger.warning(f"Live voice commentary pre-edit probe notice: {lv_err}")

    # 0.5 Automated Lossless Head/Tail Trimming, Mid-Video AFK Freeze Excision & 2.5x Menu Fast-Forward
    edit_res = None
    try:
        from video_editor import smart_trim_and_excise_dead_air
        logger.info(f"✂️ Running Smart Head/Tail Trimmer & Dead-Air Exciser on {filename}...")
        edit_res = smart_trim_and_excise_dead_air(video_path, is_afk=is_afk, enable_cold_open=ENABLE_COLD_OPEN_HOOKS, in_place=True, logger=logger, is_ambiance=is_ambiance)
        if edit_res.get("status") == "edited" and edit_res.get("new_duration"):
            stream_info["duration"] = float(edit_res["new_duration"])
    except Exception as ed_err:
        logger.warning(f"Video editor notice for {filename}: {ed_err}")

    # 0.5 Call of Duty Multiplayer & DMZ Smart Match/Raid Splicer (Excises Dead Lobbies, Stash Bloat & Prolonged Spectating)
    if (not is_ambiance) and (any(k in game_title.lower() for k in ("multiplayer", "dmz")) or any(k in filename.lower() for k in ("multiplayer", "_mp_split", "_dmz_split")) or (
        "modern warfare" in game_title.lower() and float(stream_info.get("duration", 0)) > 1200
    )):
        try:
            from ai_shorts_discovery import analyze_and_splice_multiplayer_session
            mp_batch = [video_path]
            cum_raw_dur = float(stream_info.get("duration", 0))
            if cum_raw_dur < 1200 and "_split_pt" not in filename.lower() and os.path.exists(WATCH_DIR):
                is_dmz_mode = "dmz" in game_title.lower() or "_dmz" in filename.lower()
                for sib in sorted(os.listdir(WATCH_DIR), key=get_file_chronological_key):
                    sib_p = os.path.join(WATCH_DIR, sib)
                    sib_low = sib.lower()
                    if sib_p != video_path and "_split_pt" not in sib_low and sib_low.endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v")):
                        sib_is_dmz = "dmz" in sib_low
                        sib_is_mp = "multiplayer" in sib_low or "_mp_" in sib_low
                        if (is_dmz_mode and sib_is_dmz) or (not is_dmz_mode and sib_is_mp):
                            sib_info = probe_video_stream(sib_p)
                            sib_dur = float(sib_info.get("duration", 0))
                            if 120 <= sib_dur <= 1500 and (cum_raw_dur + sib_dur) <= 2700:
                                mp_batch.append(sib_p)
                                cum_raw_dur += sib_dur
                                if len(mp_batch) >= 3 or cum_raw_dur >= 2100:
                                    break
            logger.info(
                f"🎯 [COD SMART SPLICER] Analyzing {len(mp_batch)} Call of Duty recording(s) ({cum_raw_dur/60:.1f}m raw) to excise lobby waits & dead spectating..."
            )
            tmp_spliced_out = os.path.join(WATCH_DIR, f".spliced_tmp_{os.path.basename(video_path)}") if len(mp_batch) == 1 else os.path.join(WATCH_DIR, f"Spliced_{os.path.splitext(filename)[0]}.mp4")
            splice_res = analyze_and_splice_multiplayer_session(
                mp_batch,
                output_path=tmp_spliced_out,
                segment_window_sec=30,
                min_action_score=34.0,
                max_target_duration_sec=3600,
            )
            if splice_res.get("status") == "spliced" and splice_res.get("output_path") and os.path.exists(splice_res["output_path"]):
                out_sp = splice_res["output_path"]
                if out_sp != video_path:
                    shutil.move(out_sp, video_path)
                if len(mp_batch) > 1:
                    spliced_src_dir = os.path.join(PROCESSED_BASE, "Spliced_MP_Sources")
                    os.makedirs(spliced_src_dir, exist_ok=True)
                    for sib_p in mp_batch[1:]:
                        if os.path.exists(sib_p):
                            shutil.move(sib_p, os.path.join(spliced_src_dir, os.path.basename(sib_p)))
                stream_info = probe_video_stream(video_path)
                logger.info(
                    f"🔥 [COD SMART SPLICER COMPLETE] Trimmed {splice_res.get('trimmed_dead_seconds', 0)/60:.1f}m of lobby/spectating downtime; "
                    f"new duration: {stream_info.get('duration', 0)/60:.1f}m ({len(splice_res.get('killstreak_peaks', []))} killstreaks locked)."
                )
        except Exception as mp_sp_err:
            logger.warning(f"CoD Smart Splicer notice: {mp_sp_err}")

    # 0.6 Mid-Video Pause/Break Excision & Menu Dead-Air Optimizer (Universal across AFK Journey, CoD, and all games)
    if not is_ambiance:
        try:
            from voice_intro_outro_mixer import trim_extended_menu_dead_air
            menu_res = trim_extended_menu_dead_air(video_path, min_dead_duration_sec=30.0, mode="fastforward", game_title=game_title)
            if menu_res.get("status") == "trimmed":
                stream_info = probe_video_stream(video_path)
                logger.info(f"⏩ [PAUSE/MENU OPTIMIZER] Cut/accelerated {menu_res.get('trimmed_seconds', 0):.1f}s of downtime in {filename}")
        except Exception as m_err:
            logger.warning(f"Pause/menu optimizer notice for {filename}: {m_err}")

    # 1. Keyframe Extraction & Aesthetic Scorer
    logger.info(f"📸 Extracting keyframes and scoring aesthetics for {game_title} {'(' + amb_key + ')' if is_ambiance else f'Part {part_num}'}...")
    kf_dir = os.path.join(LOGS_DIR, "watcher_keyframes", f"{game_title.replace(' ', '_')}_{amb_key if is_ambiance else f'p{part_num}'}")
    os.makedirs(kf_dir, exist_ok=True)
    dur = stream_info.get("duration", 60.0)
    if dur < 900:
        sample_count = 10
    elif dur < 1800:
        sample_count = 16
    elif dur < 3600:
        sample_count = 24
    else:
        sample_count = 32
    raw_kfs = extract_keyframes(video_path, kf_dir, count=sample_count)
    scored_keyframes = []
    for kf in raw_kfs:
        score_info = score_keyframe_aesthetic(kf.get("file_path"))
        scored_keyframes.append({
            "timestamp": kf.get("timestamp"),
            "file_path": kf.get("file_path"),
            "aesthetic_score": score_info.get("score", 0),
            "is_usable": score_info.get("is_usable", True),
            "metrics": score_info
        })
    scored_keyframes.sort(key=lambda x: x.get("aesthetic_score", 0), reverse=True)

    # 2. Extract In-Game Mission Chapters & Ground-Truth Quests via Vision AI (All PC, Console, & Mobile Games)
    if is_ambiance:
        logger.info(f"🌅 Extracting sparse day-to-night time-of-day chapters for {game_title} Ambience ({dur/3600:.2f}h)...")
        num_amb_ch = min(8, max(4, int(round(dur / 3600.0)) + 2))
        use_hrs_amb = dur >= 3600.0
        amb_phases = ["Evening Dusk", "Early Nightfall", "Midnight Calm", "Pre-Dawn Glow", "Sunrise Overlook", "Morning Light", "Midday Breeze", "Golden Hour"]
        chapters = []
        for idx_ac in range(num_amb_ch):
            ts_ac = int((dur * idx_ac) / max(1, num_amb_ch))
            if use_hrs_amb:
                ts_s = f"{ts_ac // 3600:02d}:{(ts_ac % 3600) // 60:02d}:{ts_ac % 60:02d}"
            else:
                ts_s = f"{ts_ac // 60:02d}:{ts_ac % 60:02d}"
            lbl_ac = amb_phases[idx_ac % len(amb_phases)]
            chapters.append(f"{ts_s} - [World Ambience]: {lbl_ac} - Uncut Soundscape")
        ground_truth = extract_game_ground_truth(scored_keyframes, game_title, kf_dir, use_gemini_vision=False)
        detected_quest = "Leonida Waterfront"
        db_bosses_for_game = []
    else:
        logger.info(f"🔍 Extracting in-game ground-truth quests via Vision AI for {game_title} Part {part_num}...")
        from afk_mission_extractor import extract_afk_mission_chapters
        chapters = extract_afk_mission_chapters(video_path, part_num, game_title=game_title)

        ground_truth = extract_game_ground_truth(
            scored_keyframes,
            game_title,
            kf_dir,
            use_gemini_vision=(not chapters),
        )
        detected_quest = ground_truth.get("primary_quest")
        if not detected_quest and ground_truth.get("bosses"):
            detected_quest = ground_truth["bosses"][0]
        if not detected_quest and ground_truth.get("locations"):
            detected_quest = ground_truth["locations"][0]

        # Mission DB fallback for authentic quest/boss names
        from game_vision_extractor import load_missions_db
        missions_db = load_missions_db()
        db_bosses_for_game = []
        for g_k, g_v in missions_db.items():
            if g_k.lower() in game_title.lower() or game_title.lower() in g_k.lower():
                db_bosses_for_game = [b.lower() for b in g_v.get("bosses", []) if b]
                if not detected_quest:
                    q_list = g_v.get("quests", [])
                    if q_list:
                        idx = (part_num - 1) % len(q_list)
                        detected_quest = q_list[idx]
                break

        if not chapters:
            chapters = synthesize_dynamic_chapters(
                duration=dur,
                game_title=game_title,
                part_num=part_num,
                detected_quest=detected_quest,
                ground_truth=ground_truth
            )

    def _infer_afk_mode_tag(label_text):
        """Maps an AFK Journey chapter label to a clean [Mode] jump-to tag for live-service viewers."""
        ll = (label_text or "").lower()
        if any(k in ll for k in ("croaker", "skyclops", "snow stomper", "necrodrakon", "lone gaze", "dream realm", "orvonia", "thalassa", "plague")):
            return "[Dream Realm]"
        if any(k in ll for k in ("primal lord", "doomscourge", "wolf", "bear", "beetle", "crystal beetle")):
            return "[Primal Lord]"
        if any(k in ll for k in ("supreme arena", "arena", "pvp", "showdown")):
            return "[Supreme Arena]"
        if any(k in ll for k in ("honor duel", "duel")):
            return "[Honor Duel]"
        if any(k in ll for k in ("trial", "tower", "floor", "spire", "will tower", "nature", "light", "eternal")):
            return "[Legend Trial]"
        if any(k in ll for k in ("labyrinth", "arcane", "crest", "relic")):
            return "[Arcane Labyrinth]"
        if any(k in ll for k in ("drill", "clashfront", "guild", "stronghold", "supremacy")):
            return "[Guild Battle]"
        if any(k in ll for k in ("homestead", "alchemy", "kitchen", "forge", "lumbermill", "refinery", "incense", "estate")):
            return "[Homestead]"
        if any(k in ll for k in ("phantimal", "crystal defense", "corrupt", "co-op")):
            return "[World Event]"
        if any(k in ll for k in ("stage", "deficit", "auto battle")):
            return "[AFK Stages]"
        return "[Esperia Story]"

    def clean_and_dedupe_chapters(raw_chapters, video_duration=None):
        if not raw_chapters:
            return []
        cleaned_list = []
        last_label = None
        noise_phrases = [
            "loading screen", "no specific quest", "(next battle)",
            "battle transition", "game transition",
            "battle ended - rewards screen", "combat result: battle ended",
            "combat start: battle begin", "battle begin - standard combat",
            "[system]", "home screen", "app display", "control center"
        ]
        for idx, ch in enumerate(raw_chapters):
            ch_str = str(ch).strip()
            # Clean literal ': N/A - ' or 'N/A - ' artifacts from Vision AI
            ch_str = re.sub(r":\s*N/A\s*-\s*", ": ", ch_str, flags=re.I)
            ch_str = re.sub(r"\bN/A\s*-\s*", "", ch_str, flags=re.I)
            ch_lower = ch_str.lower()
            if idx > 0 and any(np in ch_lower for np in noise_phrases):
                continue
            parts = ch_str.split(" - ", 1)
            ts_part = parts[0].strip()
            label_part = parts[1].strip() if len(parts) > 1 else ch_str
            # If the 00:00 chapter happened to be a loading screen or generic 'Video Start', rename cleanly
            if idx == 0 and (any(np in ch_lower for np in noise_phrases) or "video start:" in ch_lower):
                label_part = "Esperia World & Opening Progression" if is_afk else f"{game_title} Opening & World Encounter"
            if label_part.lower() == last_label:
                continue
            last_label = label_part.lower()
            if is_afk and not label_part.startswith("["):
                mode_tag = _infer_afk_mode_tag(label_part)
                ch_str = f"{ts_part} - {mode_tag} {label_part}"
            else:
                ch_str = f"{ts_part} - {label_part}"
            cleaned_list.append(ch_str)
        return _sanitize_monotonic_chapters(cleaned_list, video_duration=video_duration)

    chapters = clean_and_dedupe_chapters(chapters, video_duration=dur)

    def is_clean_readable(text):
        if not text or len(text.strip()) < 3:
            return False
        cleaned = re.sub(r'^[^\w]+|[^\w]+$', '', text.strip())
        words = cleaned.split()
        if not words:
            return False
        allowed_alnum = {"4k", "60fps", "120fps", "15x", "10x", "5x", "3x", "2x", "3d", "lv1", "lv2", "lv3", "lv12", "mw4", "mp4", "v1", "v2"}
        short_caps_run = 0
        for w in words:
            clean_alnum = re.sub(r'[^a-zA-Z0-9]', '', w)
            clean_w = re.sub(r'[^a-zA-Z]', '', w)
            if len(clean_w) == 1 and clean_w.upper() not in ('A', 'I'):
                return False
            if re.search(r'[aeiouAEIOU]{3,}', clean_w) or re.search(r'[^aeiouAEIOU]{5,}', clean_w):
                return False
            # Reject mixed digit+letter OCR garbage like '9LK'
            if re.search(r'\d', clean_alnum) and re.search(r'[a-zA-Z]', clean_alnum):
                if clean_alnum.lower() not in allowed_alnum and not re.match(r'^(?:lv|rank|stage|floor)\d+$', clean_alnum.lower()):
                    return False
            if len(clean_w) == 2 and clean_w.isupper() and clean_w not in ("LV", "VS", "II", "IV", "VI"):
                short_caps_run += 1
                if short_caps_run >= 2:
                    return False
            else:
                short_caps_run = 0
        last_w = re.sub(r'[^a-zA-Z]', '', words[-1]).lower()
        if last_w in ("of", "the", "in", "to", "for", "with", "on", "at", "by", "from", "a", "an", "and", "or", "rankin"):
            return False
        alpha = sum(c.isalpha() for c in text)
        if alpha / max(1, len(text)) < 0.72:
            return False
        if re.search(r"\d+:\d+", text):
            return False
        bad_terms = [
            "progression", "progress", "objective", "playthrough", "gameplay", "full movie",
            "special rule", "results are", "results", "victory rewards", "loading",
            "prepare for battle", "battle ended", "world chat", "channel world", "help request",
            "auto battle cleared", "claimed", "rewards obtained", "sweep complete",
            "no specific quest", "next battle", "general battle", "request completed",
            "battle begin", "standard combat", "rewards screen", "part ", "overview", "home screen",
            "main menu", "title screen", "game start", "game launch", "season initiate", "rankin"
        ]
        if any(b in text.lower() for b in bad_terms):
            return False
        if text.strip().lower() in ["velen", "white orchard", "novigrad", "skellige", "esperia", "kaer morhen"]:
            return False
        return True

    def extract_clean_chapter_quest(ch_line):
        if " - " not in ch_line:
            return ""
        parts = [p.strip() for p in ch_line.split(" - ") if p.strip()]
        if len(parts) < 2:
            return ""
        m_bracket = re.match(r"^\[([^\]]+)\]\s*(.*)$", parts[1])
        bracket_tag = m_bracket.group(1).strip() if m_bracket else ""
        cand = m_bracket.group(2).strip() if m_bracket else parts[1].strip()
        sub_detail = parts[2] if len(parts) >= 3 else ""
        generic_containers = [
            "elite challenge", "battle mode", "main story", "tower progress", "season event",
            "crafting & alchemy", "boss introduction", "jura tempest", "character showcase",
            "bounty contract", "guild store", "lucky flip", "kitchen", "forge", "n/a",
            "boss encounter", "main quest", "contract", "combat encounter", "story cinematic",
            "tactical engagement", "world exploration", "puzzle & traversal", "main menu", "exploration"
        ]
        if ":" in cand:
            prefix, rest = cand.split(":", 1)
            rest = rest.strip()
            if rest.lower() in generic_containers and sub_detail:
                cand = sub_detail
            elif bracket_tag and re.match(r"^(?:stage|floor)\s+\d+", rest, re.I) and bracket_tag.lower() not in generic_containers + ["system", "afk progress", "afk stage", "overworld", "menu"]:
                cand = f"{bracket_tag} {rest}"
            else:
                cand = rest
        # Clean verbose prefixes/suffixes like "Battling ", "Challenging ", " Boss"
        cand = re.sub(r"^(?:Battling|Crafting|Clearing|Fulfilling|Manage|Managing|Challenging|Making|Searching|Inspecting|Defeating|Fighting)\s+", "", cand, flags=re.I).strip()
        if sub_detail and cand.lower() in ["alchemy workshop", "requests", "affinity", "arena mode", "arena i"] + generic_containers:
            sub_clean = re.sub(r"^(?:Battling|Crafting|Clearing|Fulfilling|Manage|Managing|Challenging|Making|Searching|Inspecting|Defeating|Fighting)\s+", "", sub_detail, flags=re.I).strip()
            if is_clean_readable(sub_clean):
                cand = sub_clean
        cand = re.sub(r"\s+(?:Boss|Combat|Event|Overview)$", "", cand, flags=re.I).strip()
        # If candidate has a parenthetical modifier like 'Titan Reaver (Mirage Frostspike)', prefer the specific modifier if clean
        m_paren = re.match(r"^(.+?)\s*\(([^)]+)\)$", cand)
        if m_paren:
            base_part, inner_part = m_paren.group(1).strip(), m_paren.group(2).strip()
            if is_clean_readable(inner_part) and len(inner_part) >= 6:
                cand = inner_part
            else:
                cand = base_part
        return cand

    # Collect previously used dynamic subtitles AND recent 12-episode AFK tokens for Novelty-First De-Duplication
    used_subtitles = set()
    recent_afk_tokens = set()
    routine_afk_bosses = [
        "king croaker", "snow stomper", "skyclops", "necrodrakon", "lone gaze",
        "phantimal", "marshtoad", "talking root", "titan reaver", "undead giant",
        "novik", "doomscourge", "harvester", "baba muriel"
    ]
    try:
        g_slug_check = game_title.replace(" ", "_").replace(":", "")
        cur_p_int = int(float(part_num))
        for p_existing in glob.glob(os.path.join(QUEUE_DIR, f"package_{g_slug_check}_Part_*.json")):
            with open(p_existing) as f_ex:
                ex_data = json.load(f_ex)
                ex_p = int(float(ex_data.get("part_num", 0) or 0))
                if ex_p != cur_p_int:
                    ex_sub = (ex_data.get("dynamic_subtitle") or "").strip().lower()
                    if ex_sub:
                        used_subtitles.add(ex_sub)
                        if is_afk and (cur_p_int - 12 <= ex_p < cur_p_int):
                            for rb in routine_afk_bosses:
                                if rb in ex_sub:
                                    recent_afk_tokens.add(rb)
                            for tok_part in [x.strip() for x in ex_sub.split("&") if len(x.strip()) >= 4]:
                                recent_afk_tokens.add(tok_part)
    except Exception:
        pass

    def score_quest_candidate(cand, raw_line=""):
        low = (cand + " " + raw_line).lower()
        cand_low = cand.strip().lower()
        score = 10
        high_tier = [
            "boss", "elite", "primal", "marshtoad", "talking root", "king croaker",
            "novik", "doomscourge", "harvester", "desolate grounds", "corrupt",
            "showdown", "trial", "spire", "will tower", "tower of", "supreme arena",
            "main story", "safekeeping", "infinite front", "baba muriel",
            "titan reaver", "glyphshade", "undead giant", "snow stomper", "ironwall treasure",
            # Universal PC/Console Boss & High-Action Quest Keywords
            "witcher", "griffin", "leshen", "fiend", "wild hunt", "eredin", "imlerith",
            "devil by the well", "twisted firestarter", "precious cargo", "funeral pyres",
            "woodland beast", "king of the wolves", "bloody baron", "hunting a witch",
            "imperial audience", "huggy wuggy", "tight squeeze",
            "cyberpsycho", "arasaka", "smash", "warden", "guardian", "colossus",
            "commander", "calamity", "final boss", "overlord", "leviathan", "behemoth",
            "drake", "wyvern", "archdemon", "valkyrie", "berserker", "inquisitor"
        ] + db_bosses_for_game
        mid_tier = [
            "phantimal", "incense", "calmwind", "alchemy", "labyrinth", "floor",
            "dream", "chamber", "void", "fusion", "valley", "crystal defense", "arena",
            "citadel", "sanctuary", "fortress", "stronghold", "catacombs", "ruins",
            "ambush", "siege", "heist", "infiltration", "extraction", "contract", "hunt",
            "world event", "police chase", "seaplane", "speedboat", "gun shop", "shotgun",
            "safehouse", "robbery", "rent", "storm"
        ]
        is_gta_score = "grand theft auto" in (game_title or "").lower()
        low_tier = [
            "upgrade the lumbermill", "upgrade the ore refinery", "upgrade the",
            "estate", "requests", "affinity", "afk stage", "auto battling",
            "equipment", "bounty", "guild store", "corn chips", "forging", "lucky flip",
            "inventory", "settings", "skill tree", "merchant", "main menu", "velen"
        ]
        if not is_gta_score:
            low_tier.append("shop")
        # Novelty-First AFK Journey Milestones (Floor numbers, Clashfronts, Ravaged Realm, Honor Duel, Endless Mode)
        afk_novelty_tier = [
            "clashfront", "ravaged realm", "honor duel", "endless", "supreme+",
            "crystal defense", "battle drill", "arcane labyrinth", "floor ",
            "abyssal", "ascension", "celestial", "hypogean", "dura's trial"
        ]
        if is_afk and any(nt in low for nt in afk_novelty_tier):
            score += 50
        if any(ht in low for ht in high_tier):
            score += 45
        elif any(mt in low for mt in mid_tier):
            score += 20
        if any(lt in low for lt in low_tier):
            score -= 25
        if cand_low in used_subtitles:
            score -= 60
        # Penalize routine AFK bosses/tokens that were already headlined in the last 12 episodes
        if is_afk and recent_afk_tokens:
            if any(rt in cand_low for rt in recent_afk_tokens):
                score -= 55
        return score

    # Derive Subtitle using Action/Boss Priority Ranker across all chapters
    subtitle = ""
    if chapters:
        scored_cands = []
        seen_cands = set()
        for idx, c in enumerate(chapters):
            cand = extract_clean_chapter_quest(c)
            if cand and is_clean_readable(cand):
                norm_c = cand.lower()
                if norm_c not in seen_cands:
                    seen_cands.add(norm_c)
                    sc = score_quest_candidate(cand, c)
                    scored_cands.append((sc, -idx, cand))
        if scored_cands:
            scored_cands.sort(reverse=True)
            primary_q = scored_cands[0][2]
            if len(scored_cands) >= 2 and scored_cands[1][0] >= 25:
                secondary_q = scored_cands[1][2]
                # Combine top 2 if they are distinct and fit cleanly
                if primary_q.lower() not in secondary_q.lower() and secondary_q.lower() not in primary_q.lower():
                    combined = f"{primary_q} & {secondary_q}"
                    if len(combined) <= 30:
                        subtitle = combined
            if not subtitle:
                subtitle = primary_q
            # If the winning AFK candidate was still a recently repeated boss/mode, pair it with a rotating mode/tier qualifier
            if is_afk and subtitle and (subtitle.lower() in used_subtitles or any(rt == subtitle.lower() for rt in recent_afk_tokens)):
                afk_tier_qualifiers = [
                    "Endless Push", "Supreme Clash", "Apex Trial", "Vanguard Run", "Mythic Siege", "Ascended Clear"
                ]
                qual = afk_tier_qualifiers[int(float(part_num)) % len(afk_tier_qualifiers)]
                cand_with_qual = f"{primary_q} {qual}"
                if len(cand_with_qual) <= 30:
                    subtitle = cand_with_qual

    # Verified ground-truth subtitles for Call of Duty: Modern Warfare 4 Campaign vs Multiplayer vs DMZ and Shred Dead
    if is_ambiance:
        dur_hr_amb = max(1, int(round(dur / 3600.0)))
        dur_lbl_amb = f"{dur_hr_amb}-Hour" if dur >= 3000.0 else f"{max(1, int(round(dur / 60.0)))} Min"
        if "waterfront" in filename.lower():
            amb_scene_label = "Leonida Waterfront Day-to-Night" if "grand theft auto" in game_title.lower() else "Waterfront Day-to-Night"
        elif "grand theft auto" in game_title.lower():
            amb_scene_label = "Leonida Waterfront Day-to-Night"
        else:
            amb_scene_label = "Scenic Day-to-Night"
        subtitle = f"{dur_lbl_amb} {amb_scene_label} Ambience"
    elif game_title == "Call of Duty: Modern Warfare 4":
        cod_mw4_subs = {
            1: "Seoul Stadium Siege & Recap",
            2: "Trainyard & Shipyard Assault",
            3: "Bunker & Missile Silo Sabotage",
            4: "Mountain Cable Car & Astaroth",
        }
        if int(float(part_num)) in cod_mw4_subs:
            subtitle = cod_mw4_subs[int(float(part_num))]
    elif game_title == "Call of Duty: Modern Warfare 4 Multiplayer":
        # Always include BOTH the Map(s) AND the Game Mode(s) played in the episode;
        # never let custom class names ('MILSIM KSK ARCTIC Class'), faction names ('Shipyard Container Strike Team'),
        # or minimap callouts ('Port Spawn & Back Wall') replace the Map + Mode subtitle.
        ch_corpus = " ".join(chapters or []).lower() + " " + str(subtitle or "").lower()
        detected_maps = []
        for m_key, m_disp in [
            ("shoot house", "Shoot House"),
            ("transit", "Transit"),
            ("farm 18", "Farm 18"),
            ("wolves stadium", "Wolves Stadium"),
            ("hanex bank", "Hanex Bank"),
            ("the citadel", "The Citadel"),
            ("revolution dam", "Revolution Dam"),
            ("deadtown", "Deadtown"),
            ("hajin river", "Hajin River"),
            ("nautical", "Nautical"),
            ("highrise", "Highrise"),
            ("coal", "Coal"),
            ("power station", "Power Station"),
            ("crown raceway", "Crown Raceway"),
            ("shipment", "Shipment"),
            ("shipyard container", "Shipment"),
            ("shipyard", "Shipment"),
            ("rust", "Rust"),
            ("terminal", "Terminal"),
            ("scrapyard", "Scrapyard"),
        ]:
            if m_key in ch_corpus and m_disp not in detected_maps:
                detected_maps.append(m_disp)
        detected_modes = []
        for md_key, md_disp in [
            ("drop zone", "Drop Zone"),
            ("grind", "Grind"),
            ("possession", "Possession"),
            ("inflation", "Inflation"),
            ("hardpoint", "Hardpoint"),
            ("hijack", "Hijack"),
            ("kill confirmed", "Kill Confirmed"),
            ("team deathmatch", "TDM"),
            ("domination", "Domination"),
            ("search and destroy", "S&D"),
            ("gunfight", "Gunfight"),
            ("headquarters", "HQ"),
            ("control", "Control"),
        ]:
            if md_key in ch_corpus and md_disp not in detected_modes:
                detected_modes.append(md_disp)

        cod_mp_subs = {
            1: "Nautical Inflation & Highrise TDM",
            2: "Coal Hardpoint & Power Station Hijack",
            3: "Shipment TDM & Inflation",
            4: "Shipment Kill Confirmed & Domination",
            5: "Shipment Kill Confirmed & Hardpoint",
            6: "Shipment TDM & Kill Confirmed",
            7: "Crown Raceway KC & Shipment Hardpoint",
            8: "Shipment Hardpoint, KC & Domination",
        }
        p_idx = int(float(part_num))
        if p_idx in cod_mp_subs:
            subtitle = cod_mp_subs[p_idx]
        elif detected_maps and detected_modes:
            map_str = " & ".join(detected_maps[:2])
            mode_str = " & ".join(detected_modes[:2])
            cand_mp_sub = f"{map_str} {mode_str}"
            if cand_mp_sub.lower() in used_subtitles and len(detected_modes) >= 3:
                cand_mp_sub = f"{map_str} {detected_modes[0]} & {detected_modes[2]}"
            subtitle = cand_mp_sub
        elif detected_modes:
            subtitle = f"{' & '.join(detected_modes[:2])} Streak Run"
    elif game_title == "Call of Duty: Modern Warfare 4 DMZ":
        # Extract authentic DMZ Missions/Operations AND Hajin City POIs from the episode's chapters & OCR
        ch_corpus = " ".join(chapters or []).lower() + " " + str(subtitle or "").lower() + " " + filename.lower()
        p_idx = int(float(part_num))
        if p_idx == 1:
            subtitle = "Operation Silent Ledger & Casino Exfil"
        elif p_idx == 2:
            subtitle = "Shopping Hacks & Songdo Wharf Exfil"
        else:
            dmz_highlights = []
            for m_k, m_label in [
                ("counterfeit", "Operation Counterfeit"),
                ("ignition point", "Operation Ignition Point"),
                ("breaking new ground", "Breaking New Ground"),
                ("critical extraction", "Critical Extraction"),
                ("general kang", "General Kang Rescue"),
                ("gen. kang", "General Kang Rescue"),
                ("black box", "Black Box Recovery"),
                ("plant the bomb", "WMD Sabotage"),
                ("wmd", "WMD Sabotage"),
                ("silent ledger", "Operation Silent Ledger"),
                ("shopping hacks", "Shopping Hacks"),
                ("special delivery", "Special Delivery"),
                ("revolution dam", "Revolution Dam"),
                ("deadtown", "Deadtown Safe Raid"),
                ("hajin river", "Hajin River"),
                ("police station", "Police Station Raid"),
                ("weapons case", "Weapons Case Exfil"),
                ("hostage", "Hostage Rescue"),
                ("destroy supplies", "Destroy Supplies"),
                ("x01 bunker", "X01 Bunker"),
                ("bunker", "Bunker Raid"),
                ("cheonwang peak", "Cheonwang Peak Array"),
                ("heavenly luck casino", "Heavenly Luck Casino"),
                ("casino", "Casino Stronghold"),
                ("compound alpha", "Compound Alpha"),
                ("nurigo mall", "Nurigo Mall Raid"),
                ("cheongun village", "Cheongun Village"),
                ("the grid", "The Grid Radiation Zone"),
                ("radiation", "Radiation Zone Push"),
                ("songdo wharf", "Songdo Wharf"),
                ("sam site", "SAM Site Capture"),
                ("uav tower", "UAV Tower Recon"),
                ("exfil", "Final Exfil Clutch"),
            ]:
                if m_k in ch_corpus and m_label not in dmz_highlights:
                    dmz_highlights.append(m_label)

            # Pick the top 2 combination that has not yet been used by an earlier DMZ episode
            chosen_dmz_sub = ""
            for i_h in range(len(dmz_highlights)):
                for j_h in range(i_h + 1, len(dmz_highlights)):
                    h1, h2 = dmz_highlights[i_h], dmz_highlights[j_h]
                    # Shorten 'Operation Ignition Point' -> 'Ignition Point' when combining two long phrases
                    h1_s = re.sub(r"^Operation\s+", "", h1) if len(h1) + len(h2) + 3 > 34 else h1
                    h2_s = re.sub(r"^Operation\s+", "", h2) if len(h1_s) + len(h2) + 3 > 34 else h2
                    comb = f"{h1_s} & {h2_s}"
                    if len(comb) <= 35 and comb.lower() not in used_subtitles:
                        chosen_dmz_sub = comb
                        break
                if chosen_dmz_sub:
                    break
            if not chosen_dmz_sub and dmz_highlights:
                chosen_dmz_sub = dmz_highlights[0]
                if chosen_dmz_sub.lower() in used_subtitles and len(dmz_highlights) >= 2:
                    chosen_dmz_sub = f"{re.sub(r'^Operation ', '', dmz_highlights[0])} & {dmz_highlights[-1]}"[:35]
            if chosen_dmz_sub:
                subtitle = chosen_dmz_sub
            elif not subtitle or "free roam" in subtitle.lower():
                subtitle = f"Hajin City Tactical Raid & Exfil"
    elif game_title == "Shred Dead":
        shred_subs = {
            1: "Machine Gun & Rookie Squad",
            2: "Rotten Zombie Swarm & DNA Tree",
            3: "Rifleman 5.56 & Shotgunner",
            4: "Crossbowman & Rifleman 7.62",
            5: "Flamethrower & First Prestige",
            6: "Elite Horde & Max Firepower",
            7: "Prestige II & Boss Onslaught",
        }
        if int(float(part_num)) in shred_subs:
            subtitle = shred_subs[int(float(part_num))]
    elif game_title == "PlinkIdle":
        plink_subs = {
            1: "Stage 1-1 to 2-0 & Autoball Upgrades",
            2: "Rainbow Board & Peg Multipliers",
            3: "Stage 5-1 Snow Board & Rank 2 Push",
            4: "Stage 1-1 Prestige & Rainbow Pegs",
            5: "Stage 1-2 & Gravity Peg Surge",
            6: "Stage 3-1 & Multiplier Matrix",
            7: "Stage 3-2 & Black Hole Vortex",
            8: "Stage 5-1 & Rank 6 Breakthrough",
            9: "Stage 5-1 & Rank 7 Hub",
            10: "Stage 6-1 & Gravity Vortex",
            11: "Stage 6-2 & Peg Upgrades",
            12: "Stage 8-1 & Autoball Surge",
            13: "Stage 8-2 & Rank 8 Breakthrough",
            14: "Stage 10-1 & Black Hole Matrix",
            15: "Stage 10-2 & Final Prestige Surge",
        }
        if int(float(part_num)) in plink_subs:
            subtitle = plink_subs[int(float(part_num))]
    elif game_title == "AFK Journey":
        afk_verified_subs = {
            68: "Verdshroom Grove & Stage 380",
            69: "Ironwall Floor 21 & Phantimal 746",
            70: "Veil of Memories & Phantimal 771",
            71: "Tower of Eternity Floor 99",
            72: "Whispers of the Past & Stage 403",
        }
        if int(float(part_num)) in afk_verified_subs:
            subtitle = afk_verified_subs[int(float(part_num))]
    elif game_title == "Grand Theft Auto VI" and not is_ambiance:
        try:
            from afk_mission_extractor import synthesize_story_episode_subtitle
            gta_sub = synthesize_story_episode_subtitle(
                game_title,
                int(float(part_num)),
                chapters,
                video_path,
                used_subtitles=used_subtitles,
            )
            if gta_sub:
                subtitle = gta_sub
        except Exception as gta_sub_err:
            logger.warning(f"GTA VI story subtitle synthesis notice: {gta_sub_err}")

    # If still empty, check detected_quest if clean
    if not subtitle and detected_quest and is_clean_readable(detected_quest):
        subtitle = detected_quest

    if not subtitle and is_afk:
        art_match = resolve_afk_art(part_num)
        if art_match:
            art_base = os.path.basename(art_match)
            name_m = re.search(r"afk_(?:part\d+_|p\d+_)?([a-z0-9_]+)", art_base, re.I)
            if name_m:
                c_name = name_m.group(1).replace("_", " ").title()
                c_name = re.sub(r"\d+", "", c_name).strip()
                if c_name and c_name.lower() not in ["art clean", "p art clean", "clean", "art", "master", "full atmos"]:
                    subtitle = f"{c_name} & Mystic Trials"
        if not subtitle:
            subtitle = "Mystic Trials & Story Quest"
    elif not subtitle:
        db_quests_for_game = []
        try:
            db_p = os.path.join(BASE_DIR, "game_missions_db.json")
            if os.path.exists(db_p):
                with open(db_p, "r", encoding="utf-8") as dbf:
                    gm_db = json.load(dbf) or {}
                g_entry = gm_db.get(game_title) or {}
                if not g_entry:
                    for k_g, v_g in gm_db.items():
                        if k_g.lower() == game_title.lower() or k_g.lower() in game_title.lower():
                            g_entry = v_g or {}
                            break
                db_quests_for_game = list(g_entry.get("quests") or [])
        except Exception:
            db_quests_for_game = []
        if db_quests_for_game:
            q_idx = (max(1, int(float(part_num))) - 1) % len(db_quests_for_game)
            subtitle = db_quests_for_game[q_idx]
        else:
            subtitle = f"{game_title} Boss & Story"

    subtitle = re.sub(r"(?i)\bwalk[- ]?through\b", "", subtitle).strip()
    subtitle = re.sub(r"(?i)\bplaythrough\b", "", subtitle).strip()
    subtitle = re.sub(r"(?i)\besperia world & stage battles\b", "", subtitle).strip()

    if len(subtitle) > (48 if is_ambiance else 35):
        lim_s = 48 if is_ambiance else 35
        subtitle = subtitle[:lim_s].rsplit(" ", 1)[0].rstrip("&-,: ")
    if "(" in subtitle and ")" not in subtitle:
        subtitle = subtitle.split("(")[0].strip()

    if subtitle and not is_afk and not is_ambiance:
        from game_vision_extractor import update_missions_db
        update_missions_db(game_title, quests=[subtitle])

    state_machine.transition(game_title, amb_key if is_ambiance else part_num, "VISION_EXTRACTED", {"subtitle": subtitle, "chapters": len(chapters) if chapters else 0})

    # Pure No-Commentary default moving forward (keeps existing live-comms clips intact unless opted out via FORCE_NO_COMMENTARY_DEFAULT=0)
    commentary_policy = "no_commentary_default"
    if os.getenv("FORCE_NO_COMMENTARY_DEFAULT", "1") == "1":
        has_live_commentary = False
    elif not has_live_commentary and not is_ambiance:
        try:
            from audio_mastering import detect_live_voice_commentary
            live_voice_info = detect_live_voice_commentary(video_path, game_title=game_title)
            has_live_commentary = bool(live_voice_info.get("has_live_commentary", False))
            if has_live_commentary:
                logger.info(
                    f"🎙️ [LIVE COMMS DETECTED] {game_title} Part {part_num}: "
                    f"source={live_voice_info.get('detection_source')} | tracks={live_voice_info.get('audio_track_count')}"
                )
        except Exception as lv_err:
            logger.warning(f"Live voice commentary probe notice: {lv_err}")

    # 2.5 Story-Aware Intelligent Content Cutter ("Both" Mode) + Verification Gate
    # Preserves ALL mission walking/driving & spoken story-building dialogue while cutting silent menu/idle filler,
    # and extracts standalone 2-10 min Boss/Mission/Secret/Encounter highlights (in canary preview mode).
    intelligent_cut_report = None
    standalone_highlights = []
    hl_canary_mode = (os.getenv("INTELLIGENT_HIGHLIGHT_CANARY", "0") == "1")
    if (not is_ambiance) and os.getenv("ENABLE_INTELLIGENT_CUTTER", "1") == "1":
        try:
            from intelligent_cutter import run_intelligent_both_mode, stage_standalone_highlight_packages
            speech_segs_for_cut = (sp_full or {}).get("segments") or []
            if not speech_segs_for_cut:
                from audio_mastering import get_video_speech_profile
                sp_cut = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
                speech_segs_for_cut = (sp_cut or {}).get("segments") or []
            icut_res = run_intelligent_both_mode(
                video_path=video_path,
                game_title=game_title,
                part_num=part_num,
                chapters=chapters,
                speech_segments=speech_segs_for_cut,
                is_ambiance=is_ambiance,
                res_label=stream_info.get("format_badge") or "1440p 60FPS",
                has_live_commentary=has_live_commentary,
                base_dir=BASE_DIR,
                extract_highlights=(os.getenv("INTELLIGENT_EXTRACT_HIGHLIGHTS", "1") == "1"),
                canary_mode=hl_canary_mode,
                creation_date=date_badge if is_afk else "",
            )
            intelligent_cut_report = {
                "status": icut_res.get("status"),
                "cut_seconds": icut_res.get("cut_seconds", 0.0),
                "verified": bool((icut_res.get("verification") or {}).get("passed", True)),
                "report_path": icut_res.get("report_path"),
            }
            standalone_highlights = icut_res.get("highlights") or []
            if standalone_highlights and not hl_canary_mode:
                try:
                    staged_hl = stage_standalone_highlight_packages(
                        standalone_highlights,
                        game_title=game_title,
                        part_num=part_num,
                        base_dir=BASE_DIR,
                        is_ambiance=is_ambiance,
                        res_label=stream_info.get("format_badge") or "1440p 60FPS",
                        has_live_commentary=has_live_commentary,
                        creation_date=(date_title or date_badge) if is_afk else "",
                        chapters=chapters,
                        logger=logger,
                    )
                    intelligent_cut_report["staged_highlights"] = len(staged_hl)
                except Exception as st_hl_err:
                    logger.warning(f"Standalone highlight staging notice for {filename}: {st_hl_err}")
            if (
                icut_res.get("trimmed")
                and icut_res.get("trimmed_output_path")
                and os.path.exists(icut_res["trimmed_output_path"])
                and (icut_res.get("verification") or {}).get("passed", False)
            ):
                shutil.move(icut_res["trimmed_output_path"], video_path)
                chapters = icut_res.get("chapters") or chapters
                stream_info = probe_video_stream(video_path)
                logger.info(
                    f"✂️ [INTELLIGENT CUTTER VERIFIED] Trimmed {icut_res.get('cut_seconds', 0):.1f}s of silent non-mission filler; "
                    f"remapped {len(chapters)} chapter(s), preserved story/dialogue, extracted {len(standalone_highlights)} highlight(s)."
                )
        except Exception as icut_err:
            logger.warning(f"Intelligent cutter notice for {filename}: {icut_err}")

    def _build_episode_title(sub_val):
        if is_ambiance:
            badge = stream_info.get("format_badge") or "1440p 60FPS"
            cand_amb = f"{game_title} - {sub_val} | {badge} World Soundscape"
            if len(cand_amb) <= 100:
                return cand_amb
            cand_amb2 = f"{game_title} - {sub_val} | {badge}"
            return cand_amb2[:100] if len(cand_amb2) > 100 else cand_amb2
        if is_afk:
            fps_str = "120FPS"
            if date_title:
                return f"{game_title} - Part {part_num}: {sub_val} ({date_title}) | Native Mobile {fps_str} No Commentary"
            return f"{game_title} - Part {part_num}: {sub_val} | Native Mobile {fps_str} No Commentary"
        badge = stream_info.get("format_badge") or "4K 60FPS"
        p_int = int(float(part_num))
        is_witcher_remaster = "witcher" in game_title.lower() or "remaster" in filename.lower()
        if is_witcher_remaster:
            if p_int == 1:
                t_cand = f"The Witcher 3: Wild Hunt (Remastered) - Part 1: {sub_val} | {badge} No Commentary"
            else:
                t_cand = f"The Witcher 3: Wild Hunt (Remastered) - {sub_val} (Part {part_num}) | {badge} No Commentary"
            if len(t_cand) > 100:
                t_cand = (
                    f"The Witcher 3: Wild Hunt (Remastered) - Part 1: {sub_val}"
                    if p_int == 1 else
                    f"The Witcher 3: Wild Hunt (Remastered) - {sub_val} (Part {part_num})"
                )
            return t_cand
        if GAME_SIGNATURES.get(game_title, {}).get("is_full_playthrough") and p_int == 1:
            t_cand = f"{game_title} - Complete Game: {sub_val} | {badge} No Commentary"
            if len(t_cand) <= 100:
                return t_cand
        if "modern warfare 4 multiplayer" in game_title.lower():
            prestige_target = GAME_SIGNATURES.get(game_title, {}).get("prestige_target", 1)
            # Check OCR corpus for explicit higher Prestige rank progression if player leveled up
            ocr_corpus_low = " ".join(
                str(kf.get("ocr_text") or "") for kf in (scored_keyframes or [])
            ).lower()
            for p_rank in range(10, 0, -1):
                if f"prestige {p_rank}" in ocr_corpus_low:
                    prestige_target = max(prestige_target, p_rank + 1)
                    break
            mp_sub = re.sub(r"^(?:multiplayer|mp)\s*[:\-–—]?\s*", "", sub_val, flags=re.I).strip()
            if not mp_sub or mp_sub.lower() == "multiplayer":
                mp_sub = "Hardpoint & Kill Confirmed"
            # Strategy A: Front-load map/mode hook within first 50 chars for Mobile Home/Suggested feeds
            base_cod_short = "Call of Duty: MW4"
            comms_tag = " Live Comms" if has_live_commentary else ""
            full_fps_badge = f"{stream_info.get('res_label') or '4K'} {stream_info.get('fps_label') or '60FPS'}"
            res_only_badge = stream_info.get("res_label") or "4K"
            badge_candidates = []
            for bc in [badge, full_fps_badge, res_only_badge]:
                if bc and bc not in badge_candidates:
                    badge_candidates.append(bc)
            # 1) Full Road to Prestige arc + full FPS badge
            for b_cand in badge_candidates[:2]:
                t_mp = f"{base_cod_short} - {mp_sub} | Road to Prestige {prestige_target} (Part {part_num}) | {b_cand}{comms_tag}"
                if len(t_mp) <= 100:
                    return t_mp
            # 2) Compact Prestige arc + full FPS badge (preserves 60FPS before dropping to res-only)
            for b_cand in badge_candidates[:2]:
                t_mp = f"{base_cod_short} - {mp_sub} (Part {part_num} • Prestige {prestige_target}) | {b_cand}{comms_tag}"
                if len(t_mp) <= 100:
                    return t_mp
            # 3) Res-only fallback
            for b_cand in badge_candidates:
                t_mp = f"{base_cod_short} - {mp_sub} (Part {part_num} • Prestige {prestige_target}) | {b_cand}"
                if len(t_mp) <= 100:
                    return t_mp
            return f"{base_cod_short} - {mp_sub} (Part {part_num} • Prestige {prestige_target})"[:100]
        if "modern warfare 4 dmz" in game_title.lower():
            dmz_sub = re.sub(r"^(?:dmz(?:\s+extraction)?)\s*[:\-–—]?\s*", "", sub_val, flags=re.I).strip()
            if not dmz_sub or dmz_sub.lower() == "dmz":
                dmz_sub = "Infil, Contracts & Exfil"
            # Strategy A: Front-load tactical contract/landmark hook within first 50 chars for Mobile feeds
            base_dmz_short = "Call of Duty: MW4 DMZ"
            mode_suffix = "Live Comms" if has_live_commentary else "No Commentary"
            comms_tag = " Live Comms" if has_live_commentary else ""
            full_fps_badge = f"{stream_info.get('res_label') or '4K'} {stream_info.get('fps_label') or '60FPS'}"
            res_only_badge = stream_info.get("res_label") or "4K"
            badge_candidates = []
            for bc in [badge, full_fps_badge, res_only_badge]:
                if bc and bc not in badge_candidates:
                    badge_candidates.append(bc)
            # 1) Full FPS badge + No Commentary / Live Comms when it fits <= 100 chars
            for b_cand in badge_candidates[:2]:
                t_dmz = f"{base_dmz_short} - {dmz_sub} (Part {part_num}) | {b_cand} {mode_suffix}"
                if len(t_dmz) <= 100:
                    return t_dmz
            # 2) Full FPS badge (+ Live Comms if present)
            for b_cand in badge_candidates[:2]:
                t_dmz = f"{base_dmz_short} - {dmz_sub} (Part {part_num}) | {b_cand}{comms_tag}"
                if len(t_dmz) <= 100:
                    return t_dmz
            # 3) Res-only fallback
            for b_cand in badge_candidates:
                t_dmz = f"{base_dmz_short} - {dmz_sub} (Part {part_num}) | {b_cand}"
                if len(t_dmz) <= 100:
                    return t_dmz
            return f"{base_dmz_short} - {dmz_sub} (Part {part_num})"[:100]
        if date_title and any(k in (sub_val + " " + game_title).lower() for k in ("multiplayer", "dmz")):
            mode_suffix = "Live Comms" if has_live_commentary else "No Commentary"
            for b_cand in [badge, stream_info.get("res_label") or "4K"]:
                t_mp = (
                    f"{game_title} - Part 1: {sub_val} ({date_title}) | {b_cand} {mode_suffix}"
                    if p_int == 1 else
                    f"{game_title} - {sub_val} (Part {part_num} • {date_title}) | {b_cand} {mode_suffix}"
                )
                if len(t_mp) <= 100:
                    return t_mp
        mode_suffix = "Live Comms" if has_live_commentary else "No Commentary"
        is_gta_hook = "grand theft auto" in game_title.lower() or "gta" in game_title.lower()
        if p_int >= 2 or is_gta_hook:
            return format_hook_first_episode_title(
                game_title, sub_val, part_num, badge,
                has_live_commentary=has_live_commentary,
                chapters=chapters,
            )
        return f"{game_title} - Part 1: {sub_val} | {badge} {mode_suffix}"

    full_title = _build_episode_title(subtitle)

    # Smart Mode/Quest Abbreviation before word-boundary truncation (prevents 'Kill Confirmed' -> 'Kill')
    if len(full_title) > 100:
        for long_tok, short_tok in [
            ("Kill Confirmed", "KC"),
            ("Team Deathmatch", "TDM"),
            ("Search and Destroy", "S&D"),
            ("Domination", "Dom"),
            ("Operation ", ""),
        ]:
            if long_tok in subtitle:
                subtitle = subtitle.replace(long_tok, short_tok).strip()
                full_title = _build_episode_title(subtitle)
                if len(full_title) <= 100:
                    break

    # Strictly truncate on whole-word boundaries (NEVER chop a syllable)
    while len(full_title) > 100 and " " in subtitle:
        subtitle = subtitle.rsplit(" ", 1)[0].rstrip("&-,: ")
        if "(" in subtitle and ")" not in subtitle:
            subtitle = subtitle.split("(")[0].strip()
        full_title = _build_episode_title(subtitle)

    if len(full_title) > 100:
        full_title = full_title[:100].rsplit(" ", 1)[0].rstrip("|&-,: ")

    # 3. Master Thumbnail Generation via Next-Gen Studio Compositor (deferring 8-image Keyframe Director to fallback only)
    logger.info(f"🎨 Generating Next-Gen Studio Thumbnail (Variant A + Variant B) for {game_title} Part {part_num}...")
    from thumbnail_studio import (
        compose_studio_thumbnail,
        export_studio_package,
        resolve_art_bank_background,
        select_best_keyframes_with_gemini,
        save_optimal_jpeg,
    )
    sorted_kfs = sorted(scored_keyframes, key=lambda x: x.get("aesthetic_score", 0), reverse=True) if scored_keyframes else []

    thumb_meta = {
        "game_title": game_title,
        "part_num": amb_key if is_ambiance else part_num,
        "dynamic_subtitle": subtitle,
        "creation_date": date_badge if is_afk else "",
        "is_mobile": is_afk,
        "is_compilation": bool(is_ambiance),
        "is_ambiance": bool(is_ambiance),
        "keyframes": scored_keyframes,
        "chapters": chapters if "chapters" in locals() else [],
        "video_path": video_path,
        "primary_crop_box": None,
        "secondary_crop_box": None,
    }

    # Resolve Variant A background art first (Art Bank -> heuristic keyframe); only invoke 8-image Gemini
    # Keyframe Director when falling back from Collector Poster to raw gameplay keyframes.
    bg_art_path = resolve_art_bank_background(game_title, part_num, subtitle) if not is_ambiance else None
    if not bg_art_path and is_afk:
        bg_art_path = resolve_afk_art(part_num, subtitle)
    if not bg_art_path:
        bg_art_path = sorted_kfs[0].get("file_path") if sorted_kfs else None

    clean_game_slug = game_title.replace(" ", "_").replace(":", "")
    thumb_id_slug = amb_key if is_ambiance else f"Part_{part_num}"
    master_out = os.path.join(THUMB_DIR, f"thumb_{clean_game_slug}_{thumb_id_slug}.jpg")

    studio_img = compose_studio_thumbnail(bg_art_path, thumb_meta, variant="A")

    gemini_kf = {}
    if not thumb_meta.get("is_collector_poster") and scored_keyframes:
        gemini_kf = select_best_keyframes_with_gemini(
            scored_keyframes,
            game_title,
            part_num=amb_key if is_ambiance else part_num,
            subtitle=subtitle,
            chapters=chapters if "chapters" in locals() else None,
        ) or {}
        if gemini_kf.get("model_used"):
            logger.info(
                f"🧠 Gemini Thumbnail Director ({gemini_kf['model_used']}): "
                f"Primary={os.path.basename(gemini_kf.get('primary_path') or '')} | "
                f"Secondary={os.path.basename(gemini_kf.get('secondary_path') or '')} | "
                f"Reason: {gemini_kf.get('reasoning', '')[:140]}"
            )
        thumb_meta["primary_crop_box"] = gemini_kf.get("primary_crop_box")
        thumb_meta["secondary_crop_box"] = gemini_kf.get("secondary_crop_box")
        thumb_meta["_skip_gemini_poster_gen"] = True
        if gemini_kf.get("primary_path") and not is_afk and (is_ambiance or not resolve_art_bank_background(game_title, part_num, subtitle)):
            bg_art_path = gemini_kf["primary_path"]
        studio_img = compose_studio_thumbnail(bg_art_path, thumb_meta, variant="A")

    studio_pkg = export_studio_package(studio_img, master_out, game_title, part_num, metadata=thumb_meta)

    # Render distinct High-Contrast Native Gaming Showdown Variant B (Watercolor A vs Gaming B CTR Test & Compare)
    alt_kf_path = (
        gemini_kf.get("secondary_path")
        or (sorted_kfs[1].get("file_path") if len(sorted_kfs) >= 2 else None)
        or (sorted_kfs[0].get("file_path") if sorted_kfs else bg_art_path)
    )
    variant_b_out = os.path.join(THUMB_DIR, f"thumb_variant_B_{clean_game_slug}_{thumb_id_slug}.jpg")
    try:
        if not is_ambiance:
            from thumbnail_studio import compose_gaming_showdown_variant_b
            studio_img_b = compose_gaming_showdown_variant_b(alt_kf_path, thumb_meta, fallback_img=studio_img)
        else:
            studio_img_b = compose_studio_thumbnail(alt_kf_path, thumb_meta, variant="B")
        save_optimal_jpeg(studio_img_b, variant_b_out)
        enforce_file_size_limit(variant_b_out)
        try:
            vb_meta_path = f"{variant_b_out}.meta.json"
            with open(vb_meta_path, "w") as vmf:
                json.dump({
                    "game_title": game_title,
                    "part_num": None if is_ambiance else part_num,
                    "subtitle": subtitle,
                    "variant": "B",
                    "ab_showdown_mode": thumb_meta.get("ab_showdown_mode"),
                    "distinct_collector_poster": bool(thumb_meta.get("variant_b_distinct_collector", False)),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }, vmf, indent=2)
        except Exception:
            pass
        studio_pkg["variant_b_16_9"] = variant_b_out
    except Exception as vb_err:
        logger.warning(f"Variant B thumbnail render notice: {vb_err}")
        variant_b_out = studio_pkg["master_16_9"]

    thumb_path = studio_pkg["master_16_9"]
    thumb_variant_b = variant_b_out
    sq_path = studio_pkg.get("community_1_1")
    thumb_package = studio_pkg

    # Enforce 2.0 MB ceiling + Collector Poster integrity gate
    try:
        size_ok, final_bytes = enforce_file_size_limit(thumb_path)
        if not size_ok:
            logger.warning(f"⚠️ Thumbnail size limit exceeded ({final_bytes:,} bytes): {thumb_path}")
        int_res = audit_thumbnail_integrity(
            thumb_path,
            expected_game=game_title,
            expected_part=None if is_ambiance else part_num,
            expected_subtitle=subtitle,
            expected_date=date_badge if is_afk else "",
        )
        if not int_res.get("passed", True):
            logger.warning(f"⚠️ Thumbnail integrity warning for {os.path.basename(thumb_path)}: {int_res.get('issues')} — triggering automatic regeneration/fallback...")
            if thumb_meta.get("poster_source") != "gemini_escalated_poster":
                try:
                    retry_meta = dict(thumb_meta)
                    retry_meta["force_regen"] = True
                    retry_meta["corrective_prompt_addition"] = (
                        (int_res.get("corrective_prompt_addition") or "")
                        + " CRITICAL: Paint all four corners edge-to-edge with rich watercolor/ink environmental detail — zero solid black corners or dark corner smudges."
                    ).strip()
                    retry_img = compose_studio_thumbnail(bg_art_path, retry_meta, variant="A")
                    retry_pkg = export_studio_package(retry_img, master_out, game_title, part_num, metadata=retry_meta)
                    thumb_path = retry_pkg["master_16_9"]
                    sq_path = retry_pkg.get("community_1_1") or sq_path
                    thumb_package = retry_pkg
                    enforce_file_size_limit(thumb_path)
                    int_res = audit_thumbnail_integrity(
                        thumb_path,
                        expected_game=game_title,
                        expected_part=None if is_ambiance else part_num,
                        expected_subtitle=subtitle,
                        expected_date=date_badge if is_afk else "",
                    )
                except Exception as regen_err:
                    logger.warning(f"Thumbnail integrity auto-regeneration notice: {regen_err}")
            else:
                logger.info("ℹ️ Skipping paid Gemini retry on already-escalated poster; checking clean Variant B fallback.")
            if (
                not int_res.get("passed", True)
                and thumb_meta.get("ab_showdown_mode") != "watercolor_vs_gaming"
                and thumb_variant_b
                and thumb_variant_b != thumb_path
                and os.path.exists(thumb_variant_b)
            ):
                try:
                    vb_chk = audit_thumbnail_integrity(
                        thumb_variant_b,
                        expected_game=game_title,
                        expected_part=None if is_ambiance else part_num,
                        expected_subtitle=subtitle,
                        expected_date=date_badge if is_afk else "",
                        use_vision_llm=False,
                    )
                    if vb_chk.get("passed", True):
                        logger.info(f"🔄 Promoting clean Variant B thumbnail -> master {os.path.basename(thumb_path)}")
                        with Image.open(thumb_variant_b) as vb_im:
                            promo_pkg = export_studio_package(vb_im.convert("RGB"), master_out, game_title, part_num, metadata=thumb_meta)
                        thumb_path = promo_pkg["master_16_9"]
                        sq_path = promo_pkg.get("community_1_1") or sq_path
                        thumb_package = promo_pkg
                        enforce_file_size_limit(thumb_path)
                except Exception as vb_promo_err:
                    logger.warning(f"Variant B promotion notice: {vb_promo_err}")
    except Exception as ti_err:
        logger.warning(f"Thumbnail integrity check notice: {ti_err}")

    # Tri-Scale Legibility & Safe-Zone Critique
    critique = critique_thumbnail(thumb_path, generate_preview=True)
    logger.info(
        f"💎 Master Thumbnail Critiqued: Tri-Scale={critique['legibility'].get('tri_scale_score')}/100 "
        f"(Mobile: {critique['legibility']['mobile_legibility_score']}/100) | "
        f"Safe-Zone Clear: {critique['legibility']['safe_zone_clear']} | "
        f"Size: {critique['file_size_bytes']:,} bytes"
    )
    state_machine.transition(game_title, amb_key if is_ambiance else part_num, "THUMBNAILS_CRITIQUED", {
        "tri_scale_score": critique["legibility"].get("tri_scale_score"),
        "safe_zone": critique["legibility"]["safe_zone_clear"]
    })

    # 4. Subtitles (Hybrid Chapter + Cached Whisper Dialogue WebVTT)
    vtt_path = os.path.join(QUEUE_DIR, f"subtitles_{clean_game_slug}_{thumb_id_slug}.vtt")
    make_vtt(chapters, vtt_path, video_path=video_path, is_ambiance=is_ambiance)

    # 5. Schedule Slot (Channel Standard zero-quota scheduling; Multiplayer & DMZ use daily fast-track like AFK Journey)
    is_mp_ep = (not is_ambiance) and ("multiplayer" in subtitle.lower() or "multiplayer" in game_title.lower() or "multiplayer" in filename.lower())
    is_dmz_ep = (not is_ambiance) and ("dmz" in subtitle.lower() or "dmz" in game_title.lower() or "dmz" in filename.lower())
    sched_game_key = (
        game_title if ("multiplayer" in game_title.lower() or "dmz" in game_title.lower())
        else (f"{game_title} Multiplayer" if is_mp_ep else (f"{game_title} DMZ" if is_dmz_ep else game_title))
    )
    pub_date, pub_iso = get_channel_standard_schedule_slot(
        sched_game_key,
        is_compilation=False,
        content_dt=eff_dt if (is_afk or is_mp_ep or is_dmz_ep) else None,
        part_num=None if is_ambiance else part_num,
        is_ambiance=is_ambiance,
    )
    logger.info(f"📅 Assigned channel standard schedule slot: {pub_date} ({pub_iso})")

    # 6. Move raw video into atomic staging (`staging/`) & Run Shield + EBU R128 + Voice Intro/Outro
    orig_source_size = 0
    try:
        orig_source_size = os.path.getsize(video_path)
    except OSError:
        pass
    os.makedirs(STAGING_DIR, exist_ok=True)
    working_path = os.path.join(STAGING_DIR, dest_filename)
    logger.info(f"📦 Staging {filename} -> staging/{dest_filename} before atomic commit...")
    shutil.move(video_path, working_path)
    try:
        tmp_sj = f"{STAGING_JOB_FILE}.tmp.{os.getpid()}"
        with open(tmp_sj, "w", encoding="utf-8") as sjw:
            json.dump({
                "orig_path": video_path,
                "staging_path": working_path,
                "dest_path": dest_path,
                "game_title": game_title,
                "part_num": part_num,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }, sjw, indent=2)
        os.replace(tmp_sj, STAGING_JOB_FILE)
    except Exception:
        pass

    if is_afk:
        try:
            from audio_mastering import ensure_afk_audio_continuity
            heal_post = ensure_afk_audio_continuity(working_path, min_silence_sec=10.0, silence_thresh_db=-48.0, in_place=True)
            if heal_post.get("healed_seconds", 0) > 0:
                logger.info(
                    f"🔊 [AFK AUDIO CONTINUITY] Restored {heal_post['healed_seconds']:.1f}s silent span(s) in {dest_filename}"
                )
        except Exception as heal_e:
            logger.warning(f"Post-trim AFK audio heal notice: {heal_e}")

    eff_target_lufs = -15.0 if is_ambiance else -14.2
    eff_max_gain = 20.0 if is_ambiance else 22.0
    shield_res = None
    from copyright_music_shield import requires_copyright_music_shield, strip_copyrighted_music_from_video
    shield_required = requires_copyright_music_shield(game_title, working_path)
    try:
        if shield_required:
            logger.info(
                f"🛡️ [COPYRIGHT MUSIC SHIELD] Scanning & stripping copyrighted/radio music while "
                f"preserving SFX + voice on {dest_filename}..."
            )
            shield_res = strip_copyrighted_music_from_video(
                working_path,
                game_title=game_title,
                in_place=True,
                speech_profile=sp_full,
                target_lufs=eff_target_lufs,
                max_gain_db=eff_max_gain,
            )
            if not isinstance(shield_res, dict) or shield_res.get("status") == "error":
                raise RuntimeError(f"Copyright Music Shield returned invalid/error status: {shield_res}")
            logger.info(
                f"🛡️ [COPYRIGHT MUSIC SHIELD] {dest_filename}: status={shield_res.get('status')} | "
                f"windows={len(shield_res.get('music_windows') or [])} | "
                f"removed={shield_res.get('music_seconds_removed', 0.0)}s | "
                f"tracks={shield_res.get('recognized_tracks') or []}"
            )
            if shield_res.get("status") == "cleaned" and not is_ambiance and os.getenv("FORCE_NO_COMMENTARY_DEFAULT", "1") != "1":
                if not (sp_full and sp_full.get("is_full_timeline") and has_live_commentary):
                    from audio_mastering import get_video_speech_profile
                    sp_full = get_video_speech_profile(working_path, game_title=game_title, full_timeline=True)
                    if sp_full.get("has_live_commentary") and not has_live_commentary:
                        has_live_commentary = True
                        full_title = re.sub(r"\bNo Commentary\b", "Live Comms", full_title, flags=re.I)
                        logger.info(f"🔄 [POST-SHIELD TITLE SYNC] Updated title to Live Comms: {full_title}")
    except Exception as sh_e:
        if shield_required:
            raise RuntimeError(f"Copyright Music Shield failed for {filename} — refusing to publish unshielded video: {sh_e}") from sh_e
        logger.warning(f"⚠️ Copyright music shield notice for {dest_filename}: {sh_e}")

    audio_res = None
    if shield_res and shield_res.get("unified_mastered") and shield_res.get("mastering"):
        audio_res = shield_res["mastering"]
        logger.info(
            f"🔊 Unified 3-Stem Linear Audio Mastered ({audio_res.get('status')}): "
            f"{audio_res.get('before', {}).get('integrated_lufs')} LUFS -> "
            f"{audio_res.get('after', {}).get('integrated_lufs')} LUFS | "
            f"Peak: {audio_res.get('after', {}).get('true_peak_dbtp')} dBTP | "
            f"Voice lift: {shield_res.get('voice_lift', {})}"
        )
    else:
        try:
            from audio_mastering import master_video_audio
            logger.info(
                f"🎚️ Running Broadcast EBU R128 Audio Mastering ({eff_target_lufs:.1f} LUFS / -1.0 dBTP / 48 kHz"
                f"{' + 3-Stem Isolated Voice Lift' if has_live_commentary else ''}) on {dest_filename}..."
            )
            audio_res = master_video_audio(
                working_path,
                in_place=True,
                has_live_commentary=has_live_commentary,
                game_title=game_title,
                target_lufs=eff_target_lufs,
                max_gain_db=eff_max_gain,
            )
            logger.info(
                f"🔊 Audio Mastered ({audio_res.get('status')}): "
                f"{audio_res.get('before', {}).get('integrated_lufs')} LUFS -> "
                f"{audio_res.get('after', {}).get('integrated_lufs')} LUFS | "
                f"Peak: {audio_res.get('after', {}).get('true_peak_dbtp')} dBTP"
            )
        except Exception as aud_e:
            logger.warning(f"⚠️ Audio mastering warning for {dest_filename}: {aud_e}")

    voice_intro_ok = False
    voice_outro_ok = False
    studio_intro_mode = "ambiance_skip" if is_ambiance else ("disabled_by_policy" if not ENABLE_STUDIO_VOICE_INTROS_OUTROS else "none")
    studio_outro_mode = "ambiance_skip" if is_ambiance else ("disabled_by_policy" if not ENABLE_STUDIO_VOICE_INTROS_OUTROS else "none")
    eff_in_vid_intro = False
    eff_in_vid_outro = False
    if is_ambiance:
        logger.info(f"🌅 [AMBIANCE ARCHIVE] Skipping Studio Voice Intro/Outro splice on {dest_filename} to keep soundscape uninterrupted.")
    elif not ENABLE_STUDIO_VOICE_INTROS_OUTROS:
        logger.info(f"🎬 [PURE GAMEPLAY POLICY] Studio Voice Intro/Outro splicing disabled for {dest_filename} (ENABLE_STUDIO_VOICE_INTROS_OUTROS=0).")
    else:
        try:
            from voice_intro_outro_mixer import (
                append_or_update_intro_script,
                auto_mix_available_voice_tracks,
                resolve_effective_voice_tracks,
                sync_pending_intro_scripts,
            )
            eff_v = resolve_effective_voice_tracks(working_path, game_title, part_num, speech_profile=sp_full)
            eff_in_vid_intro = bool(eff_v["in_video_intro"])
            eff_in_vid_outro = bool(eff_v["in_video_outro"])
            if has_live_commentary:
                voice_intro_ok = eff_in_vid_intro
                voice_outro_ok = eff_in_vid_outro
                if voice_intro_ok:
                    studio_intro_mode = "in_video_creator"
                if voice_outro_ok:
                    studio_outro_mode = "in_video_creator"
                if eff_v["effective_intro"] or eff_v["effective_outro"]:
                    splice_res = auto_mix_available_voice_tracks(
                        working_path,
                        game_title,
                        part_num,
                        subtitle,
                        require_both=False,
                        speech_profile=eff_v.get("speech_profile") or sp_full,
                        allow_live_partial=True,
                        chapters=chapters,
                        return_details=True,
                        cached_in_video=(eff_in_vid_intro, eff_in_vid_outro),
                    )
                    if splice_res.get("applied"):
                        if splice_res.get("intro_applied"):
                            voice_intro_ok = True
                            studio_intro_mode = splice_res.get("intro_mode", studio_intro_mode)
                        if splice_res.get("outro_applied"):
                            voice_outro_ok = True
                            studio_outro_mode = splice_res.get("outro_mode", studio_outro_mode)
                        if splice_res.get("intro_prepended_sec", 0.0) > 0.5 or splice_res.get("outro_appended_sec", 0.0) > 0.5:
                            from editorial_studio import shift_chapters_and_vtt
                            chapters = shift_chapters_and_vtt(
                                chapters,
                                vtt_path,
                                intro_prepend_sec=splice_res.get("intro_prepended_sec", 0.0),
                                outro_start_sec=splice_res.get("outro_start_sec"),
                                outro_appended_sec=splice_res.get("outro_appended_sec", 0.0),
                            )
                            stream_info = probe_video_stream(working_path)
                        logger.info(
                            f"🎙️ [STUDIO VOICE SPLICE] {dest_filename}: "
                            f"intro={studio_intro_mode} (ok={voice_intro_ok}) | "
                            f"outro={studio_outro_mode} (ok={voice_outro_ok})"
                        )
                else:
                    logger.info(
                        f"🎙️ [LIVE COMMS PRESERVED] {dest_filename} has authentic creator intro/outro protected."
                    )
                if not voice_intro_ok:
                    sync_pending_intro_scripts()
            else:
                intro_script_str = append_or_update_intro_script(game_title, part_num, subtitle, chapters=chapters)
                logger.info(f"🎙️ Wrote custom intro script to Voice Recordings/VOICE_SCRIPTS_TO_RECORD.md: \"{intro_script_str}\"")
                splice_res = auto_mix_available_voice_tracks(
                    working_path,
                    game_title,
                    part_num,
                    subtitle,
                    require_both=False,
                    speech_profile=eff_v.get("speech_profile") or sp_full,
                    chapters=chapters,
                    return_details=True,
                    cached_in_video=(eff_in_vid_intro, eff_in_vid_outro),
                )
                if splice_res.get("applied"):
                    voice_intro_ok = bool(splice_res.get("intro_applied"))
                    voice_outro_ok = bool(splice_res.get("outro_applied"))
                    studio_intro_mode = splice_res.get("intro_mode", studio_intro_mode)
                    studio_outro_mode = splice_res.get("outro_mode", studio_outro_mode)
                    if splice_res.get("intro_prepended_sec", 0.0) > 0.5 or splice_res.get("outro_appended_sec", 0.0) > 0.5:
                        from editorial_studio import shift_chapters_and_vtt
                        chapters = shift_chapters_and_vtt(
                            chapters,
                            vtt_path,
                            intro_prepend_sec=splice_res.get("intro_prepended_sec", 0.0),
                            outro_start_sec=splice_res.get("outro_start_sec"),
                            outro_appended_sec=splice_res.get("outro_appended_sec", 0.0),
                        )
                        stream_info = probe_video_stream(working_path)
                    if not voice_intro_ok and voice_outro_ok:
                        logger.info(
                            f"🎙️ [STUDIO VOICE SPLICE] {dest_filename}: outro={studio_outro_mode} applied; intro still queued in VOICE_SCRIPTS_TO_RECORD.md"
                        )
                    else:
                        logger.info(
                            f"🎙️ [STUDIO VOICE SPLICE] {dest_filename}: intro={studio_intro_mode} | outro={studio_outro_mode}"
                        )
                else:
                    logger.info(
                        f"⏸️ [COMPLETE-PACKAGE GATE] Holding {dest_filename} until recorded Voice Intro "
                        f"'intro_{game_title.replace(' ', '_').replace(':', '')}_Part_{part_num}.m4a' + Outro are stitched."
                    )
        except Exception as vo_err:
            logger.warning(f"Voice intro/outro hook notice for {dest_filename}: {vo_err}")

    # 7. Description & Package Assembly (Channel-Scoped Dynamic Playlist Resolution & Branding)
    from channel_router import (
        resolve_target_channel,
        get_channel_playlist_id,
        save_channel_playlist_id,
        get_channel_branding_info,
    )
    ch_route_pl = resolve_target_channel(game_title=game_title, is_ambiance=bool(is_ambiance), is_short=False, filename=filename)
    ch_key_pl = ch_route_pl.get("channel_key", "main")
    ch_brand = get_channel_branding_info(ch_key_pl)

    chapters = _sanitize_monotonic_chapters(chapters, video_duration=stream_info.get("duration")) or chapters
    ch_text = "\n".join(chapters)
    target_playlist_id = ""
    reg_path = os.path.join(BASE_DIR, "channel_playlists.json")
    dyn_playlists = {}
    if os.path.exists(reg_path):
        try:
            with open(reg_path, "r") as f_pl:
                dyn_playlists = json.load(f_pl)
        except Exception:
            dyn_playlists = {}

    g_low_key = (game_title or "").lower().strip()
    if ch_key_pl != "main":
        target_playlist_id = get_channel_playlist_id(ch_key_pl, game_title)
        if not target_playlist_id and is_allowlisted_game(game_title) and ch_route_pl.get("is_ready"):
            try:
                yt_pl_client = get_authenticated_service(
                    preferred_token=ch_route_pl.get("resolved_token_path"),
                    expected_channel_id=ch_route_pl.get("channel_id"),
                )
                pl_title = f"{game_title} | {'4K 60FPS Ambience' if is_ambiance else 'Native 120FPS No Commentary'}"
                pl_desc = f"Complete {game_title} archive on {ch_brand['name']}. Pure visuals, zero commentary."
                pl_resp = yt_pl_client.playlists().insert(
                    part="snippet,status",
                    body={
                        "snippet": {"title": pl_title[:140], "description": pl_desc},
                        "status": {"privacyStatus": "public"},
                    },
                ).execute()
                target_playlist_id = pl_resp.get("id", "")
                if target_playlist_id:
                    save_channel_playlist_id(ch_key_pl, g_low_key or "default", target_playlist_id)
                    logger.info(f"✨ [DYNAMIC PLAYLIST ENGINE] Auto-created playlist on '{ch_brand['name']}' for '{game_title}': {target_playlist_id}")
            except Exception as pl_create_err:
                logger.warning(f"⚠️ Could not auto-create playlist on '{ch_brand['name']}' for '{game_title}' yet ({pl_create_err}).")
    else:
        if is_afk:
            target_playlist_id = AFK_PLAYLIST_ID
        elif g_low_key in dyn_playlists and dyn_playlists[g_low_key]:
            target_playlist_id = dyn_playlists[g_low_key]
        elif game_title in GAME_SIGNATURES and GAME_SIGNATURES[game_title].get("playlist_id"):
            target_playlist_id = GAME_SIGNATURES[game_title]["playlist_id"]
        else:
            for k_pl in sorted(dyn_playlists.keys(), key=len, reverse=True):
                if k_pl in g_low_key and dyn_playlists[k_pl]:
                    target_playlist_id = dyn_playlists[k_pl]
                    break

        # If this is an allowlisted game with no existing playlist, automatically create a dedicated YouTube playlist
        if not target_playlist_id and is_allowlisted_game(game_title):
            try:
                yt_pl_client = get_authenticated_service()
                pl_title = f"{game_title} | 4K 60FPS No Commentary Playthrough"
                pl_desc = (
                    f"Complete {game_title} No Commentary gameplay playthrough and full campaign archive on "
                    f"The Silent Game Archive. Pure gameplay, zero commentary, zero distractions."
                )
                pl_resp = yt_pl_client.playlists().insert(
                    part="snippet,status",
                    body={
                        "snippet": {"title": pl_title[:140], "description": pl_desc},
                        "status": {"privacyStatus": "public"}
                    }
                ).execute()
                target_playlist_id = pl_resp.get("id", "")
                if target_playlist_id:
                    logger.info(f"✨ [DYNAMIC PLAYLIST ENGINE] Auto-created dedicated YouTube playlist for '{game_title}': {target_playlist_id}")
                    dyn_playlists[g_low_key] = target_playlist_id
                    with open(reg_path, "w") as f_pl_w:
                        json.dump(dyn_playlists, f_pl_w, indent=2)
            except Exception as pl_create_err:
                logger.warning(f"⚠️ Could not auto-create playlist for '{game_title}' yet ({pl_create_err}); will retry on upload.")

    # Extract top distinct combat/boss/mode highlights + complete episode modes breakdown
    modes_info = build_episode_modes_breakdown(game_title, chapters, subtitle=subtitle)
    chapter_highlights = []
    seen_hl = set()
    for ch_c in modes_info.get("combat_highlights", []):
        if ch_c and ch_c.lower() not in seen_hl:
            seen_hl.add(ch_c.lower())
            chapter_highlights.append(ch_c)

    for ch_line in (chapters or []):
        q_cand = extract_clean_chapter_quest(ch_line)
        if q_cand and is_clean_readable(q_cand) and len(q_cand) <= 32:
            q_low = q_cand.lower()
            if q_low not in seen_hl and q_low not in ["opening", "story quest", "world map"]:
                seen_hl.add(q_low)
                chapter_highlights.append(q_cand)

    sub_parts = [p.strip() for p in subtitle.split("&") if p.strip()]
    for sp in reversed(sub_parts):
        if sp.lower() not in seen_hl:
            chapter_highlights.insert(0, sp)
            seen_hl.add(sp.lower())

    hl_summary = ", ".join(chapter_highlights[:4]) if chapter_highlights else subtitle
    modes_section = (modes_info.get("modes_block", "") + "\n\n") if modes_info.get("modes_block") else ""
    info_callout_section = (modes_info.get("info_callout_block", "") + "\n\n") if modes_info.get("info_callout_block") else ""

    from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags

    if is_afk:
        fps_str = "120FPS"
        res_tag = "4K"
        fps_tag = fps_str
        desc_format = f"Native Mobile {fps_str}"
        desc_game = "AFK Journey"
    else:
        badge = stream_info.get("format_badge") or "4K 60FPS"
        res_tag = stream_info.get("res_label") or "4K"
        fps_tag = stream_info.get("fps_label") or "60FPS"
        desc_format = badge
        desc_game = game_title
        if "witcher" in game_title.lower() or "remaster" in filename.lower():
            desc_format = f"{badge} Next-Gen Remaster"
            desc_game = f"{game_title} (Next-Gen Remaster)"

    tag_list = build_youtube_tags(
        game_title=game_title,
        subtitle=subtitle,
        part_num=part_num,
        chapter_highlights=chapter_highlights,
        chapters_text=ch_text,
        is_short=False,
        is_afk=is_afk,
        res_label=res_tag,
        fps_label=fps_tag,
        has_live_commentary=has_live_commentary,
        channel_key=ch_key_pl,
        is_ambiance=is_ambiance,
    )
    hashtags = build_youtube_hashtags(
        game_title=game_title,
        subtitle=subtitle,
        is_short=False,
        is_afk=is_afk,
        res_label=res_tag,
        has_live_commentary=has_live_commentary,
        channel_key=ch_key_pl,
        is_ambiance=is_ambiance,
    )

    date_note = f" ({date_title})" if (is_afk and date_title) else ""
    prev_ep_vid = None if (is_ambiance or int(part_num or 1) < 2) else _find_previous_episode_video_id(game_title, int(part_num), channel_key=ch_key_pl)
    binge_hook_block = ""
    if not is_ambiance:
        bh_lines = []
        if prev_ep_vid and int(part_num or 1) >= 2:
            bh_lines.append(f"◀️ Previous Episode (Part {int(part_num) - 1}): https://youtu.be/{prev_ep_vid}")
        bh_lines.append(f"📂 Full {desc_game} Series Playlist: https://www.youtube.com/playlist?list={target_playlist_id}")
        binge_hook_block = "\n".join(bh_lines) + "\n\n"
    if is_ambiance:
        amb_hrs = max(1, int(round(dur / 3600.0)))
        description = (
            f"{desc_game} {subtitle} — uncut {desc_format} world ambience soundscape & time-lapse on {ch_brand['handle_or_name']}.\n"
            f"Recorded as a continuous {amb_hrs}-hour uninterrupted atmospheric session ideal for sleep, study, focus, "
            f"or relaxing background immersion with zero voiceover commentary.\n\n"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"📂 Binge the Full {desc_game} Series Playlist: https://www.youtube.com/playlist?list={target_playlist_id}\n"
            f"👍 Drop a Like & let us know which scenic spot you'd love to see next in the Ambience Archive!\n"
            f"🔔 Subscribe to {ch_brand['name']} for daily {desc_format} releases: {ch_brand['subscribe_url']}\n\n"
            f"{hashtags} #Ambience #GamingAmbience #Relaxing #NoCommentary"
        )
    elif has_live_commentary:
        g_low_live = (desc_game or "").lower()
        if "call of duty" in g_low_live or "modern warfare" in g_low_live:
            live_style_phrase = "with live tactical commentary and match callouts."
            live_second_line = "Experience every high-stakes objective push, killstreak rotation, and exfil defense from start to finish."
            live_cta_topic = "favorite loadout or moment"
        elif "grand theft auto" in g_low_live:
            live_style_phrase = "with live commentary and reactions."
            live_second_line = "Experience every story mission, random world event, side activity, and open-world drive across Leonida from start to finish."
            live_cta_topic = "favorite moment or world encounter"
        else:
            live_style_phrase = "with live commentary and reactions."
            live_second_line = "Experience the full progression, strategy, and key milestones from start to finish with live commentary."
            live_cta_topic = "favorite moment"
        description = (
            f"{desc_game} Part {part_num}{date_note}: {subtitle} — featuring {hl_summary} in uncut {desc_format} {live_style_phrase}\n"
            f"{live_second_line}\n\n"
            f"{binge_hook_block}"
            f"{info_callout_section}"
            f"{modes_section}"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"👍 Drop a Like & comment your {live_cta_topic} from {subtitle} to support the archive!\n"
            f"🔔 Subscribe to {ch_brand['name']} for daily {desc_format} releases: {ch_brand['subscribe_url']}\n\n"
            f"{hashtags}"
        )
    else:
        g_low_desc = (desc_game or "").lower()
        if "dmz" in g_low_desc:
            second_line = "Experience every tactical infiltration, contract execution, stronghold breach, and high-stakes exfil defense with zero voiceover chatter."
        elif "multiplayer" in g_low_desc:
            second_line = "Experience fast-paced arena firefights, objective control, and killstreak rotations from start to finish with zero voiceover chatter."
        elif "plinkidle" in g_low_desc or "ball x pit" in g_low_desc or "click the button" in g_low_desc:
            second_line = "Experience satisfying pegboard physics cascades, multiplier builds, and prestige breakthroughs in crisp high-bitrate capture with zero voiceover chatter."
        elif "clicky islands" in g_low_desc:
            second_line = "Experience relaxing island settlement expansion, resource production chains, cargo fleet upgrades, and new stage unlocks in crisp 60FPS with zero voiceover chatter."
        elif is_afk:
            second_line = "Experience high-deficit tower & boss clears, Phantimal pushes, and Esperia milestones in native 120FPS with zero voiceover chatter."
        else:
            second_line = "Experience the full story, world atmosphere, and high-intensity combat from start to finish with zero voiceover chatter."
        description = (
            f"{desc_game} Part {part_num}{date_note}: {subtitle} — featuring {hl_summary} in uncut {desc_format} with zero commentary.\n"
            f"{second_line}\n\n"
            f"{binge_hook_block}"
            f"{info_callout_section}"
            f"{modes_section}"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"👍 Drop a Like & comment your favorite moment from {subtitle} to support the archive!\n"
            f"🔔 Subscribe to {ch_brand['name']} for daily {desc_format} releases: {ch_brand['subscribe_url']}\n\n"
            f"{hashtags}"
        )

    from youtube_uploader import is_core_pillar_game, sanitize_youtube_title, sanitize_youtube_description, sanitize_youtube_tags
    full_title = sanitize_youtube_title(full_title, max_chars=100)
    description = sanitize_youtube_description(description, max_bytes=4750)
    tag_list = sanitize_youtube_tags(tag_list)

    ch_route = ch_route_pl

    pkg = {
        "video_file": dest_path,
        "video_path": dest_path,
        "game_title": game_title,
        "part_num": part_num,
        "target_channel_key": ch_route.get("channel_key", "main"),
        "target_channel_id": ch_route.get("channel_id"),
        "target_channel_name": ch_route.get("name"),
        "commentary_policy": commentary_policy,
        "dynamic_subtitle": subtitle,
        "title": full_title,
        "description": description,
        "tags": tag_list,
        "category_id": "20",
        "privacy_status": "private",
        "notify_subscribers": is_core_pillar_game(game_title),
        "scheduled_time": pub_iso,
        "scheduled_iso": pub_iso,
        "scheduled_date": pub_date,
        "playlist_id": target_playlist_id,
        "thumbnail_file": thumb_path,
        "thumbnail_path": thumb_path,
        "thumbnail_variant_b": thumb_variant_b,
        "ab_showdown_mode": thumb_meta.get("ab_showdown_mode"),
        "variant_b_distinct_collector": bool(thumb_meta.get("variant_b_distinct_collector", False)),
        "intelligent_cut_report": intelligent_cut_report,
        "standalone_highlights": standalone_highlights,
        "subtitles_file": vtt_path,
        "subtitle_path": vtt_path,
        "is_collector_poster": bool(thumb_meta.get("is_collector_poster", False)),
        "is_compilation": bool(is_ambiance),
        "is_ambiance": bool(is_ambiance),
        "shorts_generated": True if is_ambiance else False,
        "voice_intro_mixed": bool(voice_intro_ok),
        "voice_outro_mixed": bool(voice_outro_ok),
        "studio_intro_mode": studio_intro_mode,
        "studio_outro_mode": studio_outro_mode,
        "intro_outro_checked": True,
        "in_video_intro_detected": eff_in_vid_intro,
        "in_video_outro_detected": eff_in_vid_outro,
        "has_live_commentary": bool(has_live_commentary),
        "status": "ready_for_upload" if bool(thumb_meta.get("is_collector_poster", False)) else "awaiting_complete_package",
        "keyframes": scored_keyframes,
        "creation_date": date_badge if is_afk else "",
        "content_date": date_title if is_afk else "",
        "chapters": chapters,
        "copyright_music_shield": shield_res,
        "audio_mastered": bool(audio_res and audio_res.get("status") in ("mastered", "already_optimal")),
        "audio_mastering_version": "v4",
        "audio_mastering_profile": (audio_res or {}).get("voice_mode"),
        "audio_mastering_metrics": {
            "before_i_lufs": (audio_res or {}).get("before", {}).get("integrated_lufs"),
            "after_i_lufs": (audio_res or {}).get("after", {}).get("integrated_lufs"),
            "after_tp_dbtp": (audio_res or {}).get("after", {}).get("true_peak_dbtp"),
        } if audio_res else {},
        "audio_mastering": audio_res
    }

    # Atomically commit staged media -> processed/, registry, and upload_queue/package_*.json
    os.makedirs(dest_dir, exist_ok=True)
    if os.path.exists(working_path):
        try:
            os.replace(working_path, dest_path)
        except OSError:
            shutil.move(working_path, dest_path)
        logger.info(f"✅ Video atomically committed to: {dest_path}")

    try:
        src_reg_path = os.path.join(LOGS_DIR, ".processed_source_recordings.json")
        src_reg = {"stems": {}, "afk_episode_map": {}}
        if os.path.exists(src_reg_path):
            with open(src_reg_path, "r") as f_sr:
                src_reg = json.load(f_sr) or src_reg
        stems_map = src_reg.setdefault("stems", {})
        ep_map = src_reg.setdefault("afk_episode_map", {})
        raw_stem = os.path.splitext(filename)[0]
        raw_stem = re.sub(r"(?:\s+[23]|\s+\(\d+\)|\s+copy)$", "", raw_stem, flags=re.I)
        raw_stem = re.sub(r"_(?:SPLIT_PT\d+|spliced).*$", "", raw_stem, flags=re.I)
        m_sr = re.search(r"(ScreenRecording_\d{2}-\d{2}-\d{4}\s+\d{2}-\d{2}-\d{2}(?:_\d+)?)", raw_stem, flags=re.I)
        canon_stem = m_sr.group(1) if m_sr else raw_stem
        game_folder = os.path.basename(dest_dir)
        stems_map[canon_stem.lower()] = {
            "canonical": canon_stem,
            "size": orig_source_size,
            "source": f"processed/{game_folder}/{dest_filename}",
            "episode": os.path.splitext(dest_filename)[0],
        }
        if m_sr:
            ep_map[canon_stem] = os.path.splitext(dest_filename)[0]
        tmp_reg = f"{src_reg_path}.tmp.{os.getpid()}"
        with open(tmp_reg, "w") as f_sr:
            json.dump(src_reg, f_sr, indent=2, sort_keys=True)
        os.replace(tmp_reg, src_reg_path)
    except Exception as reg_err:
        logger.warning(f"Source recording registry update notice: {reg_err}")

    pkg_name_out = f"package_{clean_game_slug}_{amb_key}.json" if is_ambiance else f"package_{game_title.replace(' ', '_').replace(':', '')}_Part_{part_num}.json"
    pkg_path = os.path.join(QUEUE_DIR, pkg_name_out)
    tmp_pkg = f"{pkg_path}.tmp.{os.getpid()}"
    with open(tmp_pkg, "w") as f:
        json.dump(pkg, f, indent=2)
    os.replace(tmp_pkg, pkg_path)

    if os.path.exists(STAGING_JOB_FILE):
        try:
            os.remove(STAGING_JOB_FILE)
        except OSError:
            pass

    return process_staged_package(pkg_path)


def _read_queue_cooldown(filename: str) -> float:
    p = os.path.join(QUEUE_DIR, filename)
    try:
        if os.path.exists(p):
            with open(p, "r") as f:
                until = float(json.load(f).get("cooldown_until_epoch", 0))
            if until > time.time():
                return until
    except Exception:
        pass
    return 0.0


def _write_queue_cooldown(filename: str, duration_sec: int, reason: str = "") -> None:
    p = os.path.join(QUEUE_DIR, filename)
    try:
        os.makedirs(QUEUE_DIR, exist_ok=True)
        payload = json.dumps({
            "cooldown_until_epoch": time.time() + duration_sec,
            "reason": str(reason)[:200],
        }, indent=2)
        with open(p, "w") as f:
            f.write(payload)
    except Exception:
        pass


def _non_priority_upload_cap_reached(max_per_utc_day: int = 4) -> bool:
    """
    During GTA VI launch week (2026-11-18..2026-11-26 UTC), reserves >= 6 daily YouTube upload
    slots for Grand Theft Auto VI by capping non-priority long-form uploads to 4 per UTC day.
    """
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not ("2026-11-18" <= today_utc <= "2026-11-26"):
        return False
    cap_path = os.path.join(QUEUE_DIR, ".non_priority_upload_cap.json")
    try:
        if os.path.exists(cap_path):
            with open(cap_path, "r") as f:
                data = json.load(f) or {}
            if data.get("date") == today_utc:
                return int(data.get("count", 0)) >= int(max_per_utc_day)
    except Exception:
        pass
    return False


def _record_non_priority_upload() -> None:
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cap_path = os.path.join(QUEUE_DIR, ".non_priority_upload_cap.json")
    try:
        os.makedirs(QUEUE_DIR, exist_ok=True)
        cnt = 0
        if os.path.exists(cap_path):
            with open(cap_path, "r") as f:
                data = json.load(f) or {}
            if data.get("date") == today_utc:
                cnt = int(data.get("count", 0))
        tmp_c = f"{cap_path}.tmp.{os.getpid()}"
        with open(tmp_c, "w") as f:
            json.dump({"date": today_utc, "count": cnt + 1, "updated_at": datetime.now(timezone.utc).isoformat()}, f, indent=2)
        os.replace(tmp_c, cap_path)
    except Exception:
        pass


def _gatekeeper_fail_signature(pkg_dict: dict, pkg_path: str = "") -> str:
    """Stable content signature so routine JSON metadata edits do not defeat Gatekeeper failure backoff."""
    v_p = pkg_dict.get("video_path") or ""
    t_p = pkg_dict.get("thumbnail_path") or ""
    v_mt = os.path.getmtime(v_p) if v_p and os.path.exists(v_p) else 0
    t_mt = os.path.getmtime(t_p) if t_p and os.path.exists(t_p) else 0
    sh_st = (pkg_dict.get("copyright_music_shield") or {}).get("status", "") if isinstance(pkg_dict.get("copyright_music_shield"), dict) else ""
    return f"{v_p}|{v_mt:.1f}|{t_p}|{t_mt:.1f}|{pkg_dict.get('title', '')}|{sh_st}"


def _daily_longform_upload_cap_reached(max_per_utc_day: int = 7, channel_key: str = "main") -> bool:
    """
    Caps automated long-form uploads at 7 per UTC day *per channel* so burst backlog flushes
    on one channel never exhaust YouTube's rolling 24h channel caps or starve other channels.
    """
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cap_path = os.path.join(QUEUE_DIR, ".daily_longform_upload_cap.json")
    try:
        if os.path.exists(cap_path):
            with open(cap_path, "r") as f:
                data = json.load(f) or {}
            if data.get("date") == today_utc:
                by_ch = data.get("by_channel")
                if isinstance(by_ch, dict):
                    return int(by_ch.get(channel_key, 0) or 0) >= int(max_per_utc_day)
                if channel_key == "main":
                    return int(data.get("count", 0) or 0) >= int(max_per_utc_day)
    except Exception:
        pass
    return False


def _record_daily_longform_upload(channel_key: str = "main") -> None:
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cap_path = os.path.join(QUEUE_DIR, ".daily_longform_upload_cap.json")
    try:
        os.makedirs(QUEUE_DIR, exist_ok=True)
        by_ch = {}
        if os.path.exists(cap_path):
            with open(cap_path, "r") as f:
                data = json.load(f) or {}
            if data.get("date") == today_utc:
                raw_bc = data.get("by_channel")
                if isinstance(raw_bc, dict):
                    by_ch = {str(k): int(v or 0) for k, v in raw_bc.items()}
                elif int(data.get("count", 0) or 0) > 0:
                    by_ch["main"] = int(data["count"])
        by_ch[channel_key] = int(by_ch.get(channel_key, 0)) + 1
        tmp_c = f"{cap_path}.tmp.{os.getpid()}"
        with open(tmp_c, "w") as f:
            json.dump({"date": today_utc, "count": sum(by_ch.values()), "by_channel": by_ch, "updated_at": datetime.now(timezone.utc).isoformat()}, f, indent=2)
        os.replace(tmp_c, cap_path)
    except Exception:
        pass


def _norm_series_key(game_title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(game_title or "").lower())


def has_unready_earlier_part(game_title: str, part_num: int, queue_dir: str = QUEUE_DIR):
    """Returns `(True, earliest_blocking_part)` if any earlier episode in the same series is not yet uploaded."""
    target_key = _norm_series_key(game_title)
    try:
        target_part = int(float(part_num or 0))
    except Exception:
        return False, None
    if not target_key or target_part <= 1 or not os.path.isdir(queue_dir):
        return False, None
    blocking_parts = []
    for qf in os.listdir(queue_dir):
        if not (qf.startswith("package_") and qf.endswith(".json")):
            continue
        qp = os.path.join(queue_dir, qf)
        try:
            with open(qp, "r", encoding="utf-8") as f:
                qd = json.load(f) or {}
            if _norm_series_key(qd.get("game_title", "")) != target_key:
                continue
            q_part = int(float(qd.get("part_num") or 999999))
            if q_part >= target_part:
                continue
            if qd.get("youtube_video_id") or qd.get("status") == "uploaded":
                continue
            if qd.get("status") in ("awaiting_complete_package", "ready_for_upload", "pending_retry", "failed"):
                blocking_parts.append(q_part)
        except Exception:
            continue
    if blocking_parts:
        return True, min(blocking_parts)
    return False, None


def process_staged_package(pkg_path):
    global ACTIVE_TOKEN_NAME
    if not os.path.exists(pkg_path):
        return False
    try:
        with open(pkg_path) as f:
            pkg = json.load(f)
    except Exception as e:
        logger.error(f"Failed to read package {pkg_path}: {e}")
        return False

    if pkg.get("status") == "uploaded" or pkg.get("youtube_video_id"):
        if pkg.get("youtube_video_id") and pkg.get("status") != "uploaded":
            pkg["status"] = "uploaded"
            try:
                tmp_up = f"{pkg_path}.tmp.{os.getpid()}"
                with open(tmp_up, "w", encoding="utf-8") as fu:
                    json.dump(pkg, fu, indent=2)
                os.replace(tmp_up, pkg_path)
            except Exception:
                pass
        logger.info(f"ℹ️ Package {os.path.basename(pkg_path)} already uploaded (vid={pkg.get('youtube_video_id')}).")
        return True

    game_title = pkg.get("game_title", "Game")
    part_num = pkg.get("part_num", 1)
    is_afk = (game_title == "AFK Journey")
    is_ambiance_pkg = bool(pkg.get("is_ambiance") or "ambience" in str(pkg.get("title", "")).lower() or "ambiance" in str(pkg.get("title", "")).lower())
    is_comp_pkg = bool(pkg.get("is_compilation", False) or is_ambiance_pkg)
    eff_staged_target_lufs = -15.0 if is_ambiance_pkg else -14.2
    eff_staged_max_gain = 20.0 if is_ambiance_pkg else 22.0
    state_machine = PipelineStateMachine()
    dest_path = pkg.get("video_path") or pkg.get("video_file")
    if dest_path and not os.path.exists(dest_path) and pkg.get("video_path") and os.path.exists(pkg.get("video_path")):
        dest_path = pkg.get("video_path")
    if not dest_path or not os.path.exists(dest_path):
        logger.error(f"🛑 Video file not found on disk for package: {dest_path}")
        return False
    filename = os.path.basename(dest_path)
    thumb_path = pkg.get("thumbnail_path") or pkg.get("thumbnail_file")
    vtt_path = pkg.get("subtitle_path") or pkg.get("subtitles_file")
    full_title = pkg.get("title")
    description = pkg.get("description")
    pub_iso = pkg.get("scheduled_iso") or pkg.get("scheduled_time")
    pub_date = pkg.get("scheduled_date") or (pub_iso[:10] if pub_iso else "")
    from channel_router import resolve_target_channel as _rtc_sp, get_channel_playlist_id as _gcp_sp
    _sp_ch_key = pkg.get("target_channel_key") or _rtc_sp(
        game_title=game_title, is_ambiance=bool(pkg.get("is_ambiance")), is_short=False
    ).get("channel_key", "main")
    if _sp_ch_key != "main":
        target_playlist_id = pkg.get("playlist_id") or _gcp_sp(_sp_ch_key, game_title)
    else:
        target_playlist_id = pkg.get("playlist_id") or (AFK_PLAYLIST_ID if is_afk else GAME_SIGNATURES.get(game_title, {}).get("playlist_id", ""))
    chapters = pkg.get("chapters", [])

    # 7.8 Complete-Package Readiness Upgrade (Collector Poster required; Voice Intro & Outro opportunistic)
    pkg_updated = False
    if pkg.get("is_collector_poster") is False:
        try:
            from thumbnail_studio import resolve_baked_master_thumbnail, compose_studio_thumbnail, export_studio_package
            baked_ready = resolve_baked_master_thumbnail(game_title, part_num, pkg.get("dynamic_subtitle", ""), is_movie=bool(pkg.get("is_compilation", False)))
            if baked_ready and os.path.exists(baked_ready):
                t_meta = {
                    "game_title": game_title,
                    "part_num": part_num,
                    "dynamic_subtitle": pkg.get("dynamic_subtitle", ""),
                    "creation_date": pkg.get("creation_date", ""),
                    "is_compilation": bool(pkg.get("is_compilation", False)),
                }
                res_img = compose_studio_thumbnail(baked_ready, t_meta)
                export_studio_package(res_img, thumb_path, game_title, part_num, metadata=t_meta)
                pkg["is_collector_poster"] = True
                pkg_updated = True
                logger.info(f"🎨 [COMPLETE-PACKAGE GATE] Collector Poster verified & exported for {game_title} Part {part_num}!")
            else:
                logger.info(f"⏸️ [COMPLETE-PACKAGE GATE] Holding {game_title} Part {part_num} — awaiting True Watercolor Collector Poster thumbnail.")
                return False
        except Exception as cp_err:
            logger.warning(f"Collector poster readiness check notice: {cp_err}")
            return False

    # Ensure Copyright Music Shield (v3, zero-leak) & Broadcast EBU R128 Audio Mastering BEFORE mixing external voice memos
    force_audio_after_shield = False
    try:
        from copyright_music_shield import SHIELD_COMMENT_TAG, SHIELD_VERSION, requires_copyright_music_shield, strip_copyrighted_music_from_video
        if requires_copyright_music_shield(game_title, dest_path):
            sh_pkg = pkg.get("copyright_music_shield") or {}
            needs_v3_shield = (sh_pkg.get("shield_version") != SHIELD_VERSION)
            if not needs_v3_shield and os.path.exists(dest_path):
                try:
                    from audio_mastering import _probe_container_metadata
                    cmt_chk = _probe_container_metadata(dest_path).get("comment") or ""
                    if SHIELD_COMMENT_TAG not in cmt_chk:
                        needs_v3_shield = True
                except Exception:
                    pass
            if needs_v3_shield:
                logger.info(f"🛡️ [COPYRIGHT MUSIC SHIELD {SHIELD_VERSION}] Stripping copyrighted/radio music on staged {filename}...")
                prev_tracks = list(sh_pkg.get("recognized_tracks") or [])
                sh_res = strip_copyrighted_music_from_video(
                    dest_path,
                    game_title=game_title,
                    in_place=True,
                    force=True,
                    target_lufs=eff_staged_target_lufs,
                    max_gain_db=eff_staged_max_gain,
                )
                merged_tracks = list(dict.fromkeys(prev_tracks + list(sh_res.get("recognized_tracks") or [])))
                if merged_tracks:
                    sh_res["recognized_tracks"] = merged_tracks
                pkg["copyright_music_shield"] = sh_res
                pkg_updated = True
                if sh_res.get("unified_mastered") and sh_res.get("mastering"):
                    pkg["audio_mastering"] = sh_res["mastering"]
                    pkg["audio_mastering_version"] = "v4"
                elif sh_res.get("status") == "cleaned":
                    force_audio_after_shield = True
    except Exception as sh_st_e:
        logger.warning(f"Staged copyright music shield note: {sh_st_e}")

    if not pkg.get("audio_mastering") or force_audio_after_shield:
        try:
            from audio_mastering import master_video_audio
            logger.info(f"🎚️ Ensuring Broadcast EBU R128 Audio Mastering for staged package {filename}...")
            pkg["audio_mastering"] = master_video_audio(
                dest_path,
                in_place=True,
                force=force_audio_after_shield,
                has_live_commentary=pkg.get("has_live_commentary"),
                game_title=game_title,
                target_lufs=eff_staged_target_lufs,
                max_gain_db=eff_staged_max_gain,
            )
            pkg_updated = True
        except Exception as aud_e:
            logger.warning(f"Staged audio mastering note: {aud_e}")

    if ENABLE_STUDIO_VOICE_INTROS_OUTROS and not is_comp_pkg and not (pkg.get("voice_intro_mixed") and pkg.get("voice_outro_mixed")):
        try:
            from voice_intro_outro_mixer import (
                resolve_effective_voice_tracks,
                auto_mix_available_voice_tracks,
                find_episode_intro_audio,
                find_episode_outro_audio,
            )
            from editorial_studio import shift_chapters_and_vtt
            already_checked_io = bool(pkg.get("intro_outro_checked"))
            need_intro_disk = (
                (not pkg.get("voice_intro_mixed"))
                and (not pkg.get("in_video_intro_detected"))
                and bool(find_episode_intro_audio(game_title, part_num, allow_generic=True))
            )
            need_outro_disk = (
                (not pkg.get("voice_outro_mixed"))
                and (not pkg.get("in_video_outro_detected"))
                and bool(find_episode_outro_audio(game_title, part_num))
            )
            if (not already_checked_io) or need_intro_disk or need_outro_disk:
                is_live_pkg = bool(pkg.get("has_live_commentary", False))
                cached_io = (
                    (bool(pkg.get("in_video_intro_detected", False)), bool(pkg.get("in_video_outro_detected", False)))
                    if already_checked_io
                    else None
                )
                eff_v = resolve_effective_voice_tracks(
                    dest_path,
                    game_title,
                    part_num,
                    cached_in_video=cached_io,
                )
                if not already_checked_io:
                    pkg["intro_outro_checked"] = True
                    pkg["in_video_intro_detected"] = bool(eff_v["in_video_intro"])
                    pkg["in_video_outro_detected"] = bool(eff_v["in_video_outro"])
                    pkg_updated = True
                if is_live_pkg:
                    if eff_v["in_video_intro"] and not pkg.get("voice_intro_mixed"):
                        pkg["voice_intro_mixed"] = True
                        pkg["studio_intro_mode"] = "in_video_creator"
                        pkg_updated = True
                    if eff_v["in_video_outro"] and not pkg.get("voice_outro_mixed"):
                        pkg["voice_outro_mixed"] = True
                        pkg["studio_outro_mode"] = "in_video_creator"
                        pkg_updated = True
                need_intro = bool(eff_v["effective_intro"]) and not pkg.get("voice_intro_mixed")
                need_outro = bool(eff_v["effective_outro"]) and not pkg.get("voice_outro_mixed")
                if need_intro or need_outro:
                    splice_res = auto_mix_available_voice_tracks(
                        dest_path,
                        game_title,
                        part_num,
                        pkg.get("dynamic_subtitle", ""),
                        require_both=False,
                        speech_profile=eff_v.get("speech_profile"),
                        allow_live_partial=True,
                        chapters=pkg.get("chapters"),
                        return_details=True,
                        skip_intro=(not need_intro),
                        skip_outro=(not need_outro),
                        cached_in_video=(bool(eff_v["in_video_intro"]), bool(eff_v["in_video_outro"])),
                    )
                    if splice_res.get("applied"):
                        if splice_res.get("intro_applied") or (is_live_pkg and eff_v["in_video_intro"]):
                            pkg["voice_intro_mixed"] = True
                            pkg["studio_intro_mode"] = splice_res.get("intro_mode") or pkg.get("studio_intro_mode", "in_video_creator")
                        if splice_res.get("outro_applied") or (is_live_pkg and eff_v["in_video_outro"]):
                            pkg["voice_outro_mixed"] = True
                            pkg["studio_outro_mode"] = splice_res.get("outro_mode") or pkg.get("studio_outro_mode", "in_video_creator")
                        if splice_res.get("intro_prepended_sec", 0.0) > 0.5 or splice_res.get("outro_appended_sec", 0.0) > 0.5:
                            upd_chaps = shift_chapters_and_vtt(
                                pkg.get("chapters"),
                                vtt_path,
                                intro_prepend_sec=splice_res.get("intro_prepended_sec", 0.0),
                                outro_start_sec=splice_res.get("outro_start_sec"),
                                outro_appended_sec=splice_res.get("outro_appended_sec", 0.0),
                            )
                            pkg["chapters"] = upd_chaps
                            if description and "CHAPTERS:" in description:
                                pre_d, post_d = description.split("CHAPTERS:", 1)
                                tail_d = post_d.split("\n\n", 1)[1] if "\n\n" in post_d else ""
                                description = pre_d + "CHAPTERS:\n" + "\n".join(upd_chaps) + ("\n\n" + tail_d if tail_d else "")
                                pkg["description"] = description
                        pkg_updated = True
                        logger.info(
                            f"✅ [COMPLETE-PACKAGE GATE] Studio-spliced voice tracks into {filename} "
                            f"(intro={pkg.get('studio_intro_mode')}, outro={pkg.get('studio_outro_mode')})!"
                        )
        except Exception as vp_err:
            logger.warning(f"Opportunistic voice package check notice: {vp_err}")

    if pkg.get("status") == "awaiting_complete_package" and pkg.get("is_collector_poster", True):
        pkg["status"] = "ready_for_upload"
        pkg_updated = True

    if pkg_updated:
        with open(pkg_path, "w") as f:
            json.dump(pkg, f, indent=2)

    if not pkg.get("social_posts"):
        try:
            from social_media_generator import generate_social_media_package
            if not pkg.get("dynamic_subtitle") and full_title and ": " in full_title:
                pkg["dynamic_subtitle"] = full_title.split(": ", 1)[1].split(" (")[0].split(" |")[0].strip()
            generate_social_media_package(pkg, SOCIAL_DIR)
            with open(pkg_path, "w") as f:
                json.dump(pkg, f, indent=2)
        except Exception as sme_pre:
            logger.warning(f"Pre-audit social package note: {sme_pre}")

    # Probe duration
    try:
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", dest_path]
        res = subprocess.run(cmd, capture_output=True, text=True)
        dur = float(res.stdout.strip())
    except Exception:
        dur = pkg.get("duration", 0)

    from youtube_uploader import (
        sanitize_youtube_title,
        sanitize_youtube_description,
        sanitize_youtube_tags,
        is_non_retryable_youtube_upload_error,
    )
    san_title = sanitize_youtube_title(full_title or "", max_chars=100)
    san_desc = sanitize_youtube_description(description or "", max_bytes=4750)
    san_tags = sanitize_youtube_tags(pkg.get("tags") or [])
    if san_title != full_title or san_desc != description or san_tags != (pkg.get("tags") or []):
        full_title = san_title
        description = san_desc
        pkg["title"] = full_title
        pkg["description"] = description
        pkg["tags"] = san_tags
        with open(pkg_path, "w") as f_san:
            json.dump(pkg, f_san, indent=2)
        logger.info(f"🧹 [YOUTUBE METADATA SANITIZER] Normalized title/description ({len(description.encode('utf-8'))} UTF-8 bytes) for {os.path.basename(pkg_path)}")

    is_afk_staged = (pkg.get("target_channel_key") == "mobile") or ("afk" in str(game_title or "").lower())
    if (not is_afk_staged) and dest_path and os.path.exists(dest_path):
        try:
            pb_crop_staged = _detect_pillarbox_crop_filter(dest_path)
            if pb_crop_staged:
                logger.info(f"✂️ [PRE-UPLOAD 16:9 CROP] Removing black pillarbox sidebars from queued '{os.path.basename(dest_path)}' via '{pb_crop_staged}'...")
                if _apply_pillarbox_crop_inplace(dest_path, pb_crop_staged):
                    st_after_crop = probe_video_stream(dest_path)
                    logger.info(f"✅ [PRE-UPLOAD 16:9 CROP] Cropped '{os.path.basename(dest_path)}' -> {st_after_crop.get('width')}x{st_after_crop.get('height')}")
        except Exception as pb_st_e:
            logger.warning(f"Pre-upload pillarbox crop notice for {filename}: {pb_st_e}")

    # 8. Pre-Flight Gatekeeper Audit
    auditor = PreflightAuditGatekeeper(pkg, base_dir=BASE_DIR)
    audit_res = auditor.run_full_audit()
    if not audit_res["passed"]:
        logger.error(f"🛑 [GATEKEEPER REJECTION] Pre-flight audit failed: {audit_res['critical_failures']}")
        try:
            pkg["_last_gatekeeper_fail_epoch"] = time.time()
            pkg["_last_gatekeeper_fail_sig"] = _gatekeeper_fail_signature(pkg, pkg_path)
            with open(pkg_path, "w") as f_gk:
                json.dump(pkg, f_gk, indent=2)
        except Exception:
            pass
        send_macos_notification("Gatekeeper Rejection", f"Audit failed for {game_title} Part {part_num}", sound="Sosumi")
        return False
    if "_last_gatekeeper_fail_epoch" in pkg or "_last_gatekeeper_fail_sig" in pkg:
        pkg.pop("_last_gatekeeper_fail_epoch", None)
        pkg.pop("_last_gatekeeper_fail_sig", None)
        try:
            with open(pkg_path, "w") as f_gk:
                json.dump(pkg, f_gk, indent=2)
        except Exception:
            pass
    score_val = audit_res.get("audit_score", audit_res.get("overall_score", 100))
    logger.info(f"✅ Pre-Flight Gatekeeper PASSED (Score: {score_val}%)")
    state_machine.transition(game_title, part_num, "GATEKEEPER_PASSED")

    # 8.5 Stage-Time Multi-Short Extraction (renders Shorts BEFORE upload quota check so YouTube Shorts & TikTok never starve!)
    if not pkg.get("shorts_generated") and not pkg.get("is_compilation", False):
        try:
            ensure_episode_shorts_generated(pkg, pkg_path=pkg_path)
        except Exception as st_sh_err:
            logger.warning(f"Stage-time Short extraction note: {st_sh_err}")

    # 9. Upload Video to YouTube Studio with 3-Channel Safety Routing & Ledger Tracking
    if _read_queue_cooldown(".yt_upload_cooldown.json") > 0:
        logger.info(f"⏸️ [UPLOAD COOLDOWN] Holding {filename} during active channel uploadLimitExceeded cooldown.")
        return False

    from channel_router import resolve_target_channel
    from youtube_uploader import verify_target_channel
    ch_route = resolve_target_channel(
        game_title=game_title,
        is_ambiance=bool(pkg.get("is_ambiance", False)),
        is_short=False,
        filename=filename,
    )
    target_ch_key = pkg.get("target_channel_key") or ch_route.get("channel_key", "main")
    if target_ch_key != "main":
        if not ch_route.get("is_ready"):
            if not pkg.get("channel_auth_hold"):
                pkg["channel_auth_hold"] = True
                pkg["target_channel_key"] = target_ch_key
                try:
                    with open(pkg_path, "w") as f_ch:
                        json.dump(pkg, f_ch, indent=2)
                except Exception:
                    pass
            logger.info(
                f"⏸️ [MULTI-CHANNEL HOLD] Holding {game_title} Part {part_num} for '{ch_route.get('name')}' "
                f"({ch_route.get('ready_reason')}) — will NEVER cross-post to main channel."
            )
            return False
        if pkg.pop("channel_auth_hold", None):
            pkg["target_channel_id"] = ch_route.get("channel_id")
            pkg["target_channel_name"] = ch_route.get("name")
            try:
                with open(pkg_path, "w") as f_ch2:
                    json.dump(pkg, f_ch2, indent=2)
            except Exception:
                pass

    ledger = QuotaLedger()
    try:
        if target_ch_key != "main":
            selected_ch_tok, active_remaining = ledger.select_token_for_channel(target_ch_key, "upload")
            tok_p = (
                os.path.join(BASE_DIR, selected_ch_tok)
                if selected_ch_tok else ch_route.get("resolved_token_path")
            )
            if not selected_ch_tok or active_remaining < 1650:
                all_rems = {k: v.get("remaining", 0) for k, v in ledger.data.get("tokens", {}).items()}
                logger.info(
                    f"⏸️ [MULTI-CHANNEL QUOTA HOLD] Holding {game_title} Part {part_num} for '{ch_route.get('name')}' — "
                    f"all candidate projects (< 1650 units, rem={all_rems}) until spillover frees up or 08:00 UTC reset."
                )
                return False
            ACTIVE_TOKEN_NAME = os.path.basename(tok_p)
            yt = get_authenticated_service(preferred_token=tok_p, expected_channel_id=ch_route.get("channel_id"))
            verify_target_channel(
                yt,
                expected_channel_id=ch_route.get("channel_id"),
                expected_label=ch_route.get("name"),
            )
            try:
                vid_dur_chk = float(pkg.get("duration") or probe_video_stream(dest_path).get("duration") or 0.0)
            except Exception:
                vid_dur_chk = 0.0
            if vid_dur_chk > 895.0:
                lu_cool_file = f".yt_longupload_cooldown_{target_ch_key}.json"
                if _read_queue_cooldown(lu_cool_file) > 0:
                    logger.info(
                        f"⏸️ [LONG UPLOAD VERIFICATION HOLD] Holding >15m {target_ch_key} video '{filename}' "
                        f"until Intermediate Features phone verification unlocks long uploads."
                    )
                    return False
                try:
                    ch_st_res = yt.channels().list(part="status", mine=True).execute()
                    ledger.record_usage(ACTIVE_TOKEN_NAME, "list")
                    lu_status = ((ch_st_res.get("items") or [{}])[0].get("status") or {}).get("longUploadsStatus", "")
                    if lu_status != "allowed":
                        _write_queue_cooldown(lu_cool_file, 3600, f"longUploadsStatus={lu_status}")
                        logger.warning(
                            f"🛑 [LONG UPLOAD VERIFICATION HOLD] Channel '{ch_route.get('name')}' longUploadsStatus={lu_status!r} — "
                            f"holding >15m video '{filename}' cleanly (0 upload quota wasted) until SMS phone verification is enabled."
                        )
                        return False
                except Exception as lu_err:
                    logger.debug(f"longUploadsStatus check note for {target_ch_key}: {lu_err}")
        else:
            selected_tok, active_remaining = ledger.select_token_for_channel("main", "upload", preferred_token=ACTIVE_TOKEN_NAME)
            if not selected_tok or active_remaining < 1650:
                all_rems = {k: v.get("remaining", 0) for k, v in ledger.data.get("tokens", {}).items()}
                logger.warning(
                    f"🛑 [QUOTA CIRCUIT BREAKER] All main/spillover tokens exhausted ({all_rems}) (< 1650 required for video insert). "
                    f"Holding queue until next daily reset at 08:00 UTC."
                )
                send_macos_notification(
                    "Quota Limit Reached",
                    f"Holding {filename}. Resumes at 08:00 UTC.",
                    sound="Basso"
                )
                write_heartbeat(status="PAUSED_QUOTA", current_file=filename, details=all_rems)
                return False
            if selected_tok != ACTIVE_TOKEN_NAME:
                logger.info(
                    f"🔄 [ZERO-DOWNTIME TOKEN FAILOVER] Switching from '{ACTIVE_TOKEN_NAME}' to '{selected_tok}' "
                    f"({active_remaining:,} units remaining)!"
                )
                ACTIVE_TOKEN_NAME = selected_tok
            yt = get_authenticated_service(preferred_token=os.path.join(BASE_DIR, ACTIVE_TOKEN_NAME))
            verify_target_channel(yt)
    except RuntimeError as auth_err:
        pkg["_last_auth_retry_epoch"] = time.time()
        try:
            with open(pkg_path, "w") as f:
                json.dump(pkg, f, indent=2)
        except Exception:
            pass
        logger.warning(f"⏸️ [STAGED FOR UPLOAD] {game_title} Part {part_num} is 100% processed & Gatekeeper-verified in upload_queue/ — awaiting YouTube OAuth token refresh ({auth_err}).")
        write_heartbeat(status="AWAITING_OAUTH_REFRESH", current_file=filename)
        return False

    # Sequential Series Ordering Guard: Never upload Part N if an earlier Part < N of the same series is still un-uploaded in upload_queue/
    if not is_comp_pkg and part_num:
        try:
            cur_p_int = int(float(part_num))
            clean_g_seq = game_title.replace(" ", "_").replace(":", "")
            for earlier_p in range(1, cur_p_int):
                earlier_pkg_p = os.path.join(QUEUE_DIR, f"package_{clean_g_seq}_Part_{earlier_p}.json")
                if os.path.exists(earlier_pkg_p):
                    with open(earlier_pkg_p) as ef:
                        edata = json.load(ef)
                    if edata.get("status") in ("ready_for_upload", "awaiting_complete_package") and not edata.get("youtube_video_id"):
                        logger.info(
                            f"⏸️ [SEQUENTIAL SERIES ORDER GUARD] Holding {game_title} Part {cur_p_int} — "
                            f"earlier episode Part {earlier_p} is still queued ({edata.get('status')}) and must upload first!"
                        )
                        return False
                    earlier_iso = edata.get("scheduled_iso") or edata.get("scheduled_time")
                    if earlier_iso and pub_iso and pub_iso <= earlier_iso:
                        pub_date, pub_iso = get_channel_standard_schedule_slot(
                            game_title, is_compilation=False, part_num=cur_p_int, is_ambiance=is_ambiance_pkg
                        )
                        pkg["scheduled_time"] = pub_iso
                        pkg["scheduled_iso"] = pub_iso
                        pkg["scheduled_date"] = pub_date
                        with open(pkg_path, "w") as f:
                            json.dump(pkg, f, indent=2)
                        logger.info(f"📅 [SEQUENTIAL SERIES ORDER GUARD] Bumped {game_title} Part {cur_p_int} schedule after Part {earlier_p} -> {pub_iso}")
        except Exception as seq_e:
            logger.warning(f"Sequential series order check note: {seq_e}")

    # Note: If pub_iso is already in the past (e.g., an episode waited in upload_queue/ for the daily
    # Midnight PST quota reset), keep its original chronological pub_iso so Part N never jumps ahead of
    # Part N+1; the Two-Phase Thumbnail-First Release Gate below will automatically unlock it directly
    # to PUBLIC once its custom 1920x1080 thumbnail is applied.
    if pub_iso:
        try:
            pub_dt_check = datetime.fromisoformat(pub_iso.replace("Z", "+00:00"))
            if pub_dt_check <= datetime.now(timezone.utc) + timedelta(minutes=15):
                logger.info(
                    f"📅 Scheduled slot {pub_iso} for {game_title} Part {part_num} is now past-due — "
                    f"will unlock directly to PUBLIC immediately after custom thumbnail verification."
                )
        except Exception as dt_e:
            logger.warning(f"Schedule timestamp check note: {dt_e}")

    logger.info(f"🎬 Uploading Part {part_num} to YouTube Studio (Quota Remaining: {active_remaining:,} units)...")
    send_macos_notification(f"Uploading: {game_title} Part {part_num}", f"File: {filename}", sound="Ping")
    from subtitle_generator import build_multilang_localizations
    localizations = build_multilang_localizations(
        full_title,
        description,
        game_title,
        part_num=part_num,
        subtitle=pkg.get("dynamic_subtitle", ""),
        is_mobile=is_afk,
        has_live_commentary=bool(pkg.get("has_live_commentary", False)),
        channel_key=target_ch_key,
    )
    pre_armed_publish_at = False
    initial_status = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
    }
    if pub_iso and thumb_path and os.path.exists(thumb_path):
        try:
            pub_dt_pre = datetime.fromisoformat(pub_iso.replace("Z", "+00:00"))
            if pub_dt_pre > datetime.now(timezone.utc) + timedelta(minutes=20):
                initial_status["publishAt"] = pub_iso
                pre_armed_publish_at = True
        except Exception:
            pass

    body = {
        "snippet": {
            "title": full_title,
            "description": description,
            "tags": pkg["tags"],
            "categoryId": "20",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en"
        },
        "status": initial_status,
        "localizations": localizations
    }

    file_size = os.path.getsize(dest_path)
    if file_size > 10 * 1024 * 1024 * 1024:
        chunk_bytes = 100 * 1024 * 1024  # 100 MB
    elif file_size > 4 * 1024 * 1024 * 1024:
        chunk_bytes = 50 * 1024 * 1024   # 50 MB
    else:
        chunk_bytes = 20 * 1024 * 1024   # 20 MB

    from youtube_uploader import is_core_pillar_game
    should_notify = (
        bool(pkg.get("notify_subscribers"))
        if "notify_subscribers" in pkg
        else is_core_pillar_game(game_title)
    )
    if not should_notify:
        logger.info(f"🔕 [PILLAR GUARD] Uploading off-pillar episode with notifySubscribers=False: {full_title[:55]}")
    logger.info(f"⚡ Initializing adaptive resumable upload: Chunk = {chunk_bytes // (1024*1024)} MB (File = {file_size / (1024*1024*1024):.2f} GB)")
    media = MediaFileUpload(dest_path, chunksize=chunk_bytes, resumable=True)
    req = yt.videos().insert(part="snippet,status,localizations", body=body, media_body=media, notifySubscribers=should_notify)

    response = None
    last_p = 0
    retry_count = 0
    max_retries = 10

    while response is None:
        try:
            status, response = req.next_chunk()
            retry_count = 0  # Reset retry counter on successful chunk transfer
            if status:
                pct = int(status.progress() * 100)
                if pct - last_p >= 10 or pct == 100:
                    logger.info(f"   ⏳ Upload Progress: {pct}%")
                    last_p = pct
        except Exception as net_err:
            err_s = str(net_err)
            if "Quota exceeded for quota metric 'Video Uploads'" in err_s or "quotaExceeded" in err_s:
                if "quotaExceeded" in err_s:
                    ledger.mark_quota_exhausted(ACTIVE_TOKEN_NAME, reason=err_s)
                else:
                    ledger.mark_upload_exhausted(ACTIVE_TOKEN_NAME, reason=err_s)
                logger.warning(f"🛑 [TOKEN UPLOAD LIMIT] {ACTIVE_TOKEN_NAME} exhausted video upload quota ({err_s[:140]}). Failing over without retry stall.")
                return False
            if "uploadLimitExceeded" in err_s:
                _write_queue_cooldown(".yt_upload_cooldown.json", 3600, err_s)
                logger.warning(f"🛑 [CHANNEL UPLOAD CAP] uploadLimitExceeded hit during {filename}; pausing uploads 60m ({err_s[:140]}).")
                return False
            if is_non_retryable_youtube_upload_error(err_s):
                logger.error(f"🛑 [NON-RETRYABLE YOUTUBE API ERROR] Aborting upload immediately without retry burn: {net_err}")
                pkg["_last_gatekeeper_fail_epoch"] = time.time()
                try:
                    with open(pkg_path, "w") as f_nr:
                        json.dump(pkg, f_nr, indent=2)
                except Exception:
                    pass
                return False
            retry_count += 1
            if retry_count > max_retries:
                logger.error(f"🛑 [FATAL UPLOAD ERROR] Exceeded maximum retries ({max_retries}) during upload: {net_err}")
                raise net_err
            sleep_sec = min(120, 2 ** retry_count)
            logger.warning(
                f"⚠️ [NETWORK INTERRUPT] Upload chunk error ({net_err.__class__.__name__}: {net_err}). "
                f"Auto-resuming from current byte offset in {sleep_sec}s (Attempt {retry_count}/{max_retries})..."
            )
            time.sleep(sleep_sec)

    video_id = response.get("id")
    logger.info(f"✅ Video Uploaded! ID: {video_id}")
    ledger.record_usage(ACTIVE_TOKEN_NAME, "upload")
    _record_daily_longform_upload(channel_key=target_ch_key)
    if target_ch_key == "main" and not is_priority_launch_game(game_title):
        _record_non_priority_upload()
    state_machine.transition(game_title, part_num, "UPLOADED", {"video_id": video_id})

    pkg["youtube_video_id"] = video_id
    pkg["status"] = "uploaded"
    old_unexcised_vid = pkg.pop("old_unexcised_video_id", None)
    with open(pkg_path, "w") as f:
        json.dump(pkg, f, indent=2)

    if old_unexcised_vid and old_unexcised_vid != video_id:
        try:
            yt.videos().delete(id=old_unexcised_vid).execute()
            ledger.record_usage(ACTIVE_TOKEN_NAME, "delete")
            logger.info(f"🧹 Deleted superseded un-excised video ID {old_unexcised_vid} after clean upload {video_id}")
            def_cap_p = os.path.join(QUEUE_DIR, "deferred_captions.json")
            if os.path.exists(def_cap_p):
                try:
                    with open(def_cap_p) as dcf_in:
                        d_items = json.load(dcf_in)
                    d_kept = [x for x in d_items if x.get("video_id") != old_unexcised_vid]
                    if len(d_kept) != len(d_items):
                        if d_kept:
                            with open(def_cap_p, "w") as dcf_out:
                                json.dump(d_kept, dcf_out, indent=2)
                        else:
                            os.remove(def_cap_p)
                        logger.info(f"🧹 Pruned superseded video {old_unexcised_vid} from deferred_captions.json")
                except Exception as prune_e:
                    logger.warning(f"Could not prune deferred_captions for {old_unexcised_vid}: {prune_e}")
        except Exception as del_e:
            logger.warning(f"Could not delete superseded video {old_unexcised_vid}: {del_e}")

    # Set Master Thumbnail immediately (Thumbnail-First Release Gate)
    thumb_applied = False
    if thumb_path and os.path.exists(thumb_path):
        try:
            yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumb_path, mimetype="image/jpeg")).execute()
            ledger.record_usage(ACTIVE_TOKEN_NAME, "set_thumbnail")
            logger.info("✅ Broadcast-grade thumbnail applied!")
            thumb_applied = True
        except Exception as te:
            te_s = str(te)
            if "uploadRateLimitExceeded" in te_s or "uploaded too many thumbnails" in te_s.lower():
                _write_queue_cooldown(".yt_thumb_cooldown.json", 3600, te_s)
            try:
                from youtube_uploader import upsert_pending_thumbnail_sync, is_schedule_imminent
                imminent = is_schedule_imminent(pub_iso, threshold_minutes=90)
                if not imminent and pre_armed_publish_at:
                    logger.warning(f"🖼️ [THUMBNAIL DEFERRED] Keeping {video_id} SCHEDULED ({pub_iso}) while queuing Collector Poster in Tier-1 sync ({te}).")
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": pkg.get("title", f"{game_title} - Part {part_num}"),
                        "master_path": thumb_path,
                        "target_channel_key": pkg.get("target_channel_key") or target_ch_key,
                        "scheduled_publish_at": pub_iso,
                        "publish_at_disarmed": False,
                    }, base_dir=BASE_DIR)
                else:
                    logger.warning(
                        f"🛑 [THUMBNAIL-FIRST RELEASE GATE] Thumbnail upload deferred ({te}) — "
                        f"holding video {video_id} as strictly PRIVATE (unscheduled) until thumbnail is live!"
                    )
                    if pre_armed_publish_at:
                        try:
                            yt.videos().update(
                                part="status",
                                body={"id": video_id, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}
                            ).execute()
                            ledger.record_usage(ACTIVE_TOKEN_NAME, "update_video")
                        except Exception:
                            pass
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": pkg.get("title", f"{game_title} - Part {part_num}"),
                        "master_path": thumb_path,
                        "target_channel_key": pkg.get("target_channel_key") or target_ch_key,
                        "scheduled_publish_at": pub_iso,
                        "publish_at_disarmed": True if pub_iso else False,
                        "update_status": {
                            "privacyStatus": "private" if pub_iso else "public",
                            "publishAt": pub_iso,
                            "selfDeclaredMadeForKids": False
                        }
                    }, base_dir=BASE_DIR)
            except Exception as q_err:
                logger.warning(f"Could not queue pending thumbnail sync: {q_err}")

    if thumb_applied and pub_iso:
        if pre_armed_publish_at:
            logger.info(f"🔓 [SINGLE-CALL SCHEDULED INSERT] Custom thumbnail verified & publishAt ({pub_iso}) already armed (saved 50 quota units)!")
        else:
            status_payload = {
                "privacyStatus": "private",
                "publishAt": pub_iso,
                "selfDeclaredMadeForKids": False
            }
            try:
                pub_dt_now = datetime.fromisoformat(pub_iso.replace("Z", "+00:00"))
                if pub_dt_now <= datetime.now(timezone.utc) + timedelta(minutes=2):
                    status_payload = {
                        "privacyStatus": "public",
                        "selfDeclaredMadeForKids": False
                    }
            except Exception:
                pass
            try:
                yt.videos().update(
                    part="status",
                    body={
                        "id": video_id,
                        "status": status_payload
                    }
                ).execute()
                ledger.record_usage(ACTIVE_TOKEN_NAME, "update_video")
                if status_payload.get("privacyStatus") == "public":
                    pkg["privacy_status"] = "public"
                    pkg["unlocked_public_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    with open(pkg_path, "w") as f:
                        json.dump(pkg, f, indent=2)
                logger.info(f"🔓 [THUMBNAIL-FIRST RELEASE GATE] Custom thumbnail verified — armed release status ({status_payload})!")
            except Exception as sched_err:
                logger.warning(f"Could not arm publishAt immediately after thumbnail ({sched_err}); queuing status sync.")
                try:
                    from youtube_uploader import upsert_pending_thumbnail_sync
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": pkg.get("title", f"{game_title} - Part {part_num}"),
                        "master_path": thumb_path,
                        "target_channel_key": pkg.get("target_channel_key") or target_ch_key,
                        "thumb_already_set": True,
                        "update_status": status_payload
                    }, base_dir=BASE_DIR)
                except Exception:
                    pass

    # Smart Caption Routing: .vtt captions cost 400 units (4 captions = 1 full video upload!).
    # Defer captions to upload_queue/deferred_captions.json whenever other episodes are waiting in queue,
    # then flush them using stranded quota (450 <= remaining < 1650) for ZERO opportunity cost!
    if vtt_path and os.path.exists(vtt_path):
        other_waiting = sum(
            1 for qf_chk in os.listdir(QUEUE_DIR)
            if qf_chk.startswith("package_") and qf_chk.endswith(".json") and os.path.join(QUEUE_DIR, qf_chk) != pkg_path
            and '"status": "ready_for_upload"' in open(os.path.join(QUEUE_DIR, qf_chk), errors="ignore").read()
        )
        rem_after_thumb = ledger.data.get("tokens", {}).get(ACTIVE_TOKEN_NAME, {}).get("remaining", 0)
        if other_waiting == 0 and rem_after_thumb >= 2500:
            try:
                yt.captions().insert(
                    part="snippet",
                    body={"snippet": {"videoId": video_id, "language": "en", "name": "English", "isDraft": False}},
                    media_body=MediaFileUpload(vtt_path, mimetype="text/vtt")
                ).execute()
                ledger.record_usage(ACTIVE_TOKEN_NAME, "upload_caption")
                logger.info("✅ English subtitles uploaded immediately (queue clear)!")
            except Exception as se:
                logger.warning(f"Subtitles notice: {se}")
        else:
            def_cap_file = os.path.join(QUEUE_DIR, "deferred_captions.json")
            def_caps = []
            if os.path.exists(def_cap_file):
                try:
                    with open(def_cap_file) as dcf:
                        def_caps = json.load(dcf)
                except Exception:
                    def_caps = []
            if not any(c.get("video_id") == video_id for c in def_caps):
                def_caps.append({
                    "video_id": video_id,
                    "vtt_path": vtt_path,
                    "title": full_title,
                    "target_channel_key": target_ch_key,
                })
                with open(def_cap_file, "w") as dcf:
                    json.dump(def_caps, dcf, indent=2)
            logger.info(f"💡 Deferred .vtt caption for {video_id} to stranded-quota pool (preserving 400 units for video backlog).")

    # Add to Playlist (using direct videoId filter so playlists with >50 items never get duplicates)
    if target_playlist_id:
        try:
            existing = yt.playlistItems().list(
                part="id", playlistId=target_playlist_id, videoId=video_id, maxResults=1
            ).execute()
            if existing.get("items"):
                logger.info("ℹ️ Video already in playlist.")
            else:
                yt.playlistItems().insert(
                    part="snippet",
                    body={"snippet": {"playlistId": target_playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
                ).execute()
                ledger.record_usage(ACTIVE_TOKEN_NAME, "add_to_playlist")
                logger.info(f"✅ Added {video_id} to playlist {target_playlist_id}!")
        except Exception as pe:
            logger.warning(f"Playlist notice: {pe}")

    # Post Immediate Pinned Playlist Navigation & Conversion Comment (only if already public; scheduled videos are handled by auto_comment_daemon.py upon release)
    if pkg.get("privacy_status") == "public" and not pub_iso:
        try:
            from auto_comment_daemon import build_comment_text
            comment_body = build_comment_text(full_title, video_id, description=description, channel_key=target_ch_key)
            yt.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "topLevelComment": {
                            "snippet": {
                                "textOriginal": comment_body
                            }
                        }
                    }
                }
            ).execute()
            ledger.record_usage(ACTIVE_TOKEN_NAME, "add_comment")
            logger.info("✅ Pinned series playlist comment successfully created!")
        except Exception as ce:
            logger.warning(f"Pinned comment notice: {ce}")
    else:
        logger.info("ℹ️ Video is scheduled (private); auto_comment_daemon.py will post the pinned playlist comment upon public release.")

    # Generate End Screen Binge Loop Blueprint (deduplicated + links Part N-1 -> Part N)
    try:
        from endscreen_manager import (
            generate_endscreen_blueprint,
            upsert_endscreen_blueprint,
            update_blueprint_next_video,
            BLUEPRINT_FILE,
        )
        bp = generate_endscreen_blueprint(
            video_id=video_id,
            title=full_title,
            duration_sec=dur,
            playlist_id=target_playlist_id,
            channel_key=target_ch_key,
        )
        upsert_endscreen_blueprint(bp, blueprint_file=BLUEPRINT_FILE)
        is_ambiance_ep = bool(pkg.get("is_ambiance") or "ambience" in full_title.lower() or "ambiance" in full_title.lower())
        if int(part_num or 1) >= 2 and not is_ambiance_ep:
            prev_vid_for_bp = _find_previous_episode_video_id(game_title, int(part_num), channel_key=target_ch_key)
            if prev_vid_for_bp and video_id:
                update_blueprint_next_video(prev_vid_for_bp, video_id, blueprint_file=BLUEPRINT_FILE, channel_key=target_ch_key)
        logger.info(f"✅ Generated End Screen Binge Loop blueprint for {video_id}")
    except Exception as ebp:
        logger.warning(f"End screen blueprint notice: {ebp}")

    # Update schedule state
    if os.path.exists(SCHEDULE_STATE_FILE):
        try:
            with open(SCHEDULE_STATE_FILE) as sf:
                state = json.load(sf)
            state.setdefault("scheduled_items", []).append({
                "game_title": game_title,
                "is_mobile": is_afk,
                "target_channel_key": target_ch_key,
                "is_ambiance": bool(pkg.get("is_ambiance")),
                "publish_date": pub_date,
                "publish_iso": pub_iso,
                "video_id": video_id,
                "part": part_num
            })
            if is_afk:
                state.setdefault("AFK_Journey", {})[str(part_num)] = {
                    "video_id": video_id,
                    "scheduled_time": pub_iso,
                    "content_date": pkg.get("content_date") or pkg.get("creation_date") or ""
                }
            with open(SCHEDULE_STATE_FILE, "w") as sf:
                json.dump(state, sf, indent=2)
            logger.info(f"📅 Schedule state updated for Part {part_num}.")
        except Exception as e:
            logger.warning(f"Schedule state notice: {e}")

    state_machine.transition(game_title, part_num, "SCHEDULED", {"publish_iso": pub_iso})

    # 10. Release-Synchronized Social Dispatcher
    try:
        from social_media_generator import generate_social_media_package
        generate_social_media_package(pkg)
        queue_social_release(pkg)
        logger.info(f"📬 Queued release-synchronized social package for premiere: {pub_iso}")
    except Exception as sme:
        logger.warning(f"Social package notice: {sme}")

    # 11. Autonomic Multi-Short Episode Yield Engine & Post-Upload Parent Link Sync
    try:
        ensure_episode_shorts_generated(pkg, pkg_path=pkg_path, uploaded_video_id=video_id)
        from shorts_manager import rebalance_shorts_schedule
        rebalance_shorts_schedule(BASE_DIR)
    except Exception as se:
        logger.warning(f"Autonomic Short generator/sync note: {se}")

    # Synchronize Upcoming Social Folders, Unified TikTok 2/Day Schedule & Master Release Calendar
    try:
        from organize_social_packages import organize as sync_social_calendar
        sync_social_calendar()
        from tiktok_publisher import sync_tiktok_schedule
        sync_tiktok_schedule()
        logger.info("🗓️ Synchronized social_media_packages/upcoming/, tiktok_schedule.json, and master release calendar.")
    except Exception as oce:
        logger.warning(f"Social calendar organizer notice: {oce}")

    # 12. Enforce One-Week Storage Retention (7-Day Rule, throttled to every 12h)
    try:
        cleaned = cleanup_old_published_videos(days_threshold=7, dry_run=False, min_interval_hours=12.0)
        if cleaned:
            count = len(cleaned) if isinstance(cleaned, list) else (cleaned or 0)
            logger.info(f"✅ Storage retention complete: cleaned {count} expired recording(s).")
    except Exception as ce:
        logger.warning(f"Storage cleanup notice: {ce}")

    # 13. Automated Full-Game / Milestone Arc & Boss Supercut Compilation Check
    try:
        from compilation_builder import check_and_stage_milestone_compilation
        check_and_stage_milestone_compilation(game_title, part_num, BASE_DIR, playlist_id=target_playlist_id, logger=logger)
    except Exception as comp_err:
        logger.warning(f"Compilation check notice: {comp_err}")

    state_machine.transition(game_title, part_num, "RETAINED_SAFE")

    logger.info(f"🎉 COMPLETED PIPELINE FOR {filename} -> Video ID: {video_id}\n")
    return True


def ensure_episode_shorts_generated(pkg: dict, pkg_path: str = None, uploaded_video_id: str = None) -> list:
    """
    Renders 1+ dynamic 9:16 vertical Shorts per episode (zero artificial cap — strictly
    quality-gated at `viral_score >= 8` plus visual/OCR verification so filler never renders)
    immediately upon staging (or updates `parent_video_id` once uploaded).
    """
    game_title = pkg.get("game_title") or "Gaming"
    part_num = int(float(pkg.get("part_num") or 1))
    dest_path = pkg.get("video_path") or pkg.get("video_file") or ""
    if not dest_path or not os.path.exists(dest_path) or pkg.get("is_compilation", False):
        return []

    is_afk = "afk journey" in game_title.lower()
    t_str = (pkg.get("title") or "").lower()
    q_badge = "Native Mobile 120FPS" if is_afk else ("1440p 60FPS" if "1440p" in t_str else ("1080p 60FPS" if "1080p" in t_str else "4K 60FPS"))
    video_id = uploaded_video_id or pkg.get("youtube_video_id") or pkg.get("video_id")
    from channel_router import resolve_target_channel as _rtc_sh, get_channel_playlist_id as _gcp_sh
    _ep_ch_key = pkg.get("target_channel_key") or _rtc_sh(
        game_title=game_title, is_ambiance=bool(pkg.get("is_ambiance")), is_short=False
    ).get("channel_key", "main")
    if _ep_ch_key != "main":
        target_playlist_id = pkg.get("playlist_id") or _gcp_sh(_ep_ch_key, game_title)
    else:
        target_playlist_id = pkg.get("playlist_id") or (AFK_PLAYLIST_ID if is_afk else GAME_SIGNATURES.get(game_title, {}).get("playlist_id", ""))
    chapters = pkg.get("chapters", [])

    shorts_sched_file = os.path.join(BASE_DIR, "shorts_schedule.json")
    sched_data = {"scheduled_shorts": []}
    if os.path.exists(shorts_sched_file):
        try:
            with open(shorts_sched_file, "r") as sf:
                sched_data = json.load(sf)
        except Exception:
            pass

    # Check if Shorts already exist in shorts_schedule.json for (game_title, part_num)
    g_norm = re.sub(r"[^a-z0-9]", "", game_title.lower())
    existing_for_ep = [
        s for s in sched_data.get("scheduled_shorts", [])
        if re.sub(r"[^a-z0-9]", "", str(s.get("game") or "").lower()) == g_norm
        and int(float(s.get("part") or -1)) == part_num
        and s.get("status") not in ("quarantined_failed_audit", "skipped_low_energy")
        and os.path.exists(os.path.join(SOCIAL_DIR, "shorts", s.get("file", "")))
    ]
    if existing_for_ep:
        if video_id:
            changed_ep = False
            for s in existing_for_ep:
                if video_id and s.get("parent_video_id") != video_id:
                    s["parent_video_id"] = video_id
                    changed_ep = True
            if changed_ep:
                with open(shorts_sched_file, "w") as sf:
                    json.dump(sched_data, sf, indent=2)
        if not pkg.get("shorts_generated"):
            pkg["shorts_generated"] = True
            if pkg_path and os.path.exists(pkg_path):
                with open(pkg_path, "w") as pf:
                    json.dump(pkg, pf, indent=2)
        return existing_for_ep

    from ai_shorts_discovery import render_multiple_ai_discovered_shorts
    from youtube_seo_tag_engine import build_youtube_tags, build_youtube_hashtags
    from youtube_uploader import sanitize_youtube_title, sanitize_youtube_description, sanitize_youtube_tags

    logger.info(f"⚡ Extracting dynamic quality-gated vertical Shorts ({q_badge}) for {game_title} Part {part_num}...")
    short_moments = render_multiple_ai_discovered_shorts(
        dest_path, game_title, part_num, quality_badge=q_badge, chapters=chapters, max_shorts=None
    )
    if not short_moments:
        pkg["shorts_generated"] = True
        pkg["shorts_skipped_low_energy"] = True
        if pkg_path and os.path.exists(pkg_path):
            with open(pkg_path, "w") as pf:
                json.dump(pkg, pf, indent=2)
        return []

    from shorts_manager import build_varied_short_copy, get_playlist_url
    recent_t_styles = [x.get("title_style") for x in sched_data.get("scheduled_shorts", []) if x.get("title_style")][-5:]
    recent_d_styles = [x.get("desc_style") for x in sched_data.get("scheduled_shorts", []) if x.get("desc_style")][-5:]

    added = []
    for s_idx, short_moment in enumerate(short_moments):
        if not short_moment or not short_moment.get("output_file"):
            continue
        m_title = short_moment.get("moment_title", "Action Highlight")
        if m_title.lower().startswith(game_title.lower()):
            m_title = m_title[len(game_title):].lstrip(" -:")
        m_title = re.sub(
            r"^(?:Jason|Lucia|Main\s*Characters|Player\s*Character|(?:Male|Female)\s*Characters?(?:'s)?|Characters?(?:'s)?)\s*[-:]\s*",
            "",
            m_title,
            flags=re.I,
        ).strip()
        c_date_str = (pkg.get("content_date") or pkg.get("creation_date") or "").strip()

        res_short_lbl = (
            "1440p" if "1440p" in q_badge.lower()
            else ("1080p" if "1080p" in q_badge.lower() else ("120FPS" if is_afk else "4K"))
        )
        short_hashtags = build_youtube_hashtags(
            game_title=game_title,
            subtitle=m_title,
            is_short=True,
            is_afk=is_afk,
            res_label=res_short_lbl,
            has_live_commentary=bool(pkg.get("has_live_commentary")),
            channel_key=_ep_ch_key,
            is_ambiance=bool(pkg.get("is_ambiance")),
        )
        start_s = int(float(short_moment.get("start_sec", 0) or 0))
        short_tags = sanitize_youtube_tags(build_youtube_tags(
            game_title=game_title,
            subtitle=m_title,
            part_num=part_num,
            chapter_highlights=pkg.get("chapter_highlights", []),
            is_short=True,
            is_afk=is_afk,
            res_label=res_short_lbl,
            has_live_commentary=bool(pkg.get("has_live_commentary")),
            category=short_moment.get("category", "world_event"),
            channel_key=_ep_ch_key,
            is_ambiance=bool(pkg.get("is_ambiance")),
        ))
        pl_url = f"https://www.youtube.com/playlist?list={target_playlist_id}" if target_playlist_id else get_playlist_url(game_title, channel_key=_ep_ch_key)
        copy_res = build_varied_short_copy(
            game_title=game_title,
            moment_label=m_title,
            part_num=part_num,
            creation_date=c_date_str,
            quality_badge=q_badge,
            playlist_url=pl_url,
            parent_video_id=video_id,
            hook_reason=short_moment.get("hook_reason", ""),
            category=short_moment.get("category", "world_event"),
            recent_title_styles=recent_t_styles,
            recent_desc_styles=recent_d_styles,
            seed_key=os.path.basename(short_moment["output_file"]),
            start_sec=start_s,
            has_live_commentary=bool(pkg.get("has_live_commentary")),
            hashtags_str=short_hashtags,
        )
        recent_t_styles = (recent_t_styles + [copy_res["title_style"]])[-5:]
        recent_d_styles = (recent_d_styles + [copy_res["desc_style"]])[-5:]

        entry = {
            "file": os.path.basename(short_moment["output_file"]),
            "game": game_title,
            "part": part_num,
            "target_channel_key": _ep_ch_key,
            "is_ambiance": bool(pkg.get("is_ambiance")),
            "parent_video_id": video_id,
            "parent_timestamp_sec": start_s,
            "moment_title": m_title,
            "title": copy_res["title"],
            "title_style": copy_res["title_style"],
            "playlist_url": pl_url,
            "desc": copy_res["desc"],
            "desc_style": copy_res["desc_style"],
            "tags": short_tags,
            "release_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT17:00:00Z"),
            "status": "ready_for_upload",
            "quality_tier": "cinematic_action_hook_linear_r128",
        }
        if short_moment.get("hook_reason"):
            entry["hook_reason"] = short_moment.get("hook_reason")
        if short_moment.get("viral_score") is not None:
            entry["viral_score"] = short_moment.get("viral_score")
        if short_moment.get("category"):
            entry["moment_category"] = short_moment.get("category")
        sched_data.setdefault("scheduled_shorts", []).append(entry)
        added.append(entry)

    with open(shorts_sched_file, "w") as sf:
        json.dump(sched_data, sf, indent=2)

    try:
        from shorts_manager import rebalance_shorts_schedule
        rebalance_shorts_schedule(BASE_DIR)
        from tiktok_publisher import sync_tiktok_schedule
        sync_tiktok_schedule()
    except Exception as rb_err:
        logger.warning(f"Shorts/TikTok rebalance note: {rb_err}")

    pkg["shorts_generated"] = True
    if pkg_path and os.path.exists(pkg_path):
        with open(pkg_path, "w") as pf:
            json.dump(pkg, pf, indent=2)
    return added


def reconcile_past_due_queue_schedules() -> int:
    """
    Automatically repairs any unuploaded `ready_for_upload` packages whose `scheduled_time` has fallen into the past
    (e.g., while waiting overnight for YouTube's daily upload quota reset), rolling them forward in STRICT sequential
    `Part N` order (`Part 3 < Part 4 < ... < Part 12`) into clean prime slots so:
    1. Grand Theft Auto VI always gets the earliest priority prime slots (3/day: 15:00Z, 19:30Z, 00:30Z).
    2. Part N never collides with or publishes after Part N+1.
    3. Backlog series keep clean non-overlapping slots behind priority releases.
    """
    if not os.path.exists(QUEUE_DIR):
        return 0
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(minutes=25)

    from channel_router import resolve_target_channel as _rtc_rec
    occupied_by_ch = {"main": set(), "mobile": set(), "ambience": set()}
    by_series = {}
    updated = 0
    for qf in os.listdir(QUEUE_DIR):
        if not (qf.startswith("package_") and qf.endswith(".json")):
            continue
        qp = os.path.join(QUEUE_DIR, qf)
        try:
            d = json.load(open(qp))
            if not isinstance(d, dict):
                continue
            # Normalize legacy uploaded packages with status='unknown'
            if d.get("youtube_video_id") and d.get("status") == "unknown":
                d["status"] = "uploaded"
                with open(qp, "w") as fw:
                    json.dump(d, fw, indent=2)
            pkg_ch = d.get("target_channel_key") or _rtc_rec(
                game_title=d.get("game_title") or "",
                is_ambiance=bool(d.get("is_ambiance") or "ambien" in str(d.get("title", "")).lower()),
                is_short=False,
                filename=qf,
            ).get("channel_key", "main")
            occupied = occupied_by_ch.setdefault(pkg_ch, set())
            s_iso = d.get("scheduled_iso") or d.get("scheduled_time")
            if d.get("youtube_video_id") and s_iso and s_iso > now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"):
                occupied.add(s_iso)
            if d.get("status") in ("ready_for_upload", "awaiting_complete_package") and not d.get("youtube_video_id"):
                if d.get("is_ambiance") or d.get("is_compilation") or "ambience" in str(d.get("title", "")).lower() or "ambiance" in str(d.get("title", "")).lower():
                    if s_iso:
                        try:
                            s_dt_c = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
                        except Exception:
                            s_dt_c = None
                        if s_dt_c is None or s_dt_c <= cutoff_utc:
                            amb_base = cutoff_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
                            while amb_base.strftime("%Y-%m-%dT%H:%M:%SZ") in occupied:
                                amb_base += timedelta(hours=3)
                            new_iso_c = amb_base.strftime("%Y-%m-%dT%H:%M:%SZ")
                            d["scheduled_time"] = new_iso_c
                            d["scheduled_iso"] = new_iso_c
                            d["scheduled_date"] = new_iso_c[:10]
                            with open(qp, "w") as fw:
                                json.dump(d, fw, indent=2)
                            occupied.add(new_iso_c)
                            updated += 1
                        else:
                            occupied.add(s_iso)
                    continue
                gm = d.get("game_title") or "Game"
                try:
                    p_sort_v = int(float(d.get("part_num") or 9999))
                except Exception:
                    p_sort_v = 9999
                by_series.setdefault((pkg_ch, gm), []).append((p_sort_v, qp, d))
        except Exception:
            pass

    # Process priority launch game (GTA VI) first, scoped strictly to each channel's own occupied calendar
    ordered_keys = sorted(by_series.keys(), key=lambda cg: (0 if cg[0] == "main" else 1, 0 if is_priority_launch_game(cg[1]) else 1, cg[1]))
    for pkg_ch, gm in ordered_keys:
        occupied = occupied_by_ch.setdefault(pkg_ch, set())
        eps = sorted(by_series[(pkg_ch, gm)], key=lambda x: x[0])
        needs_roll = False
        prev_dt = None
        for _, _, d in eps:
            s_iso = d.get("scheduled_iso") or d.get("scheduled_time") or ""
            try:
                s_dt = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
            except Exception:
                s_dt = None
            if s_dt is None or s_dt <= cutoff_utc or (prev_dt and s_dt <= prev_dt):
                needs_roll = True
                break
            prev_dt = s_dt

        if not needs_roll:
            for _, _, d in eps:
                s_iso = d.get("scheduled_iso") or d.get("scheduled_time")
                if s_iso:
                    occupied.add(s_iso)
            continue

        windows = [(15, 0), (19, 30), (23, 30)] if is_priority_launch_game(gm) else [(16, 30), (20, 30)]
        cursor_dt = cutoff_utc
        for p_num, qp, d in eps:
            s_iso = d.get("scheduled_iso") or d.get("scheduled_time") or ""
            try:
                s_dt = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
            except Exception:
                s_dt = None
            if s_dt and s_dt > cursor_dt and s_iso not in occupied:
                occupied.add(s_iso)
                cursor_dt = s_dt
                continue

            assigned_dt = None
            base_day = cursor_dt.replace(hour=0, minute=0, second=0, microsecond=0)
            for d_off in range(0, 60):
                cur_d = base_day + timedelta(days=d_off)
                for hh, mm in windows:
                    cand = cur_d.replace(hour=hh, minute=mm, second=0, microsecond=0)
                    if cand <= cursor_dt + timedelta(minutes=30):
                        continue
                    c_iso = cand.strftime("%Y-%m-%dT%H:%M:%SZ")
                    if c_iso not in occupied:
                        assigned_dt = cand
                        break
                if assigned_dt:
                    break
            if assigned_dt:
                new_iso = assigned_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                d["scheduled_time"] = new_iso
                d["scheduled_iso"] = new_iso
                d["scheduled_date"] = new_iso[:10]
                with open(qp, "w") as fw:
                    json.dump(d, fw, indent=2)
                occupied.add(new_iso)
                cursor_dt = assigned_dt
                updated += 1
                logger.info(f"📅 [PRIORITY SCHEDULE RECONCILE] {gm} Part {p_num} -> {new_iso}")
    return updated


def upload_pending_shorts_from_queue(max_uploads=2):
    """
    Autonomously uploads 'ready_for_upload' Shorts from shorts_schedule.json (2 Shorts/day cadence:
    17:00 & 23:30 UTC) with automatic priority preemption so flagship GTA VI and winner series
    bump older lower-priority backlog Shorts back into later slots.
    """
    global ACTIVE_TOKEN_NAME
    shorts_sched_file = os.path.join(BASE_DIR, "shorts_schedule.json")
    shorts_dir = os.path.join(SOCIAL_DIR, "shorts")
    if not os.path.exists(shorts_sched_file):
        return 0

    try:
        with open(shorts_sched_file, "r") as sf:
            data = json.load(sf)
    except Exception:
        return 0

    scheduled_shorts = data.get("scheduled_shorts", [])
    ready_items = [s for s in scheduled_shorts if s.get("status") == "ready_for_upload"]
    if not ready_items:
        return 0

    # Auto-preempt older lower-priority backlog Shorts within the MAIN channel if GTA VI is scheduled later
    try:
        from channel_router import resolve_target_channel as _rtc_pre
        main_ready = [
            s for s in ready_items
            if (s.get("target_channel_key") or _rtc_pre(game_title=s.get("game") or "", is_short=True, filename=s.get("file", "")).get("channel_key", "main")) == "main"
        ]
        gta_dates = [str(s.get("release_date") or "9999") for s in main_ready if is_priority_launch_game(s.get("game") or s.get("title") or "")]
        non_gta_dates = [str(s.get("release_date") or "9999") for s in main_ready if not is_priority_launch_game(s.get("game") or s.get("title") or "")]
        if gta_dates and non_gta_dates and min(non_gta_dates) < max(gta_dates):
            from shorts_manager import rebalance_shorts_schedule
            rebalance_shorts_schedule(BASE_DIR)
            with open(shorts_sched_file, "r") as sf:
                data = json.load(sf)
            scheduled_shorts = data.get("scheduled_shorts", [])
            ready_items = [s for s in scheduled_shorts if s.get("status") == "ready_for_upload"]
    except Exception as pre_err:
        logger.warning(f"Shorts priority preemption rebalance notice: {pre_err}")

    has_gta_ready_short = any(
        is_priority_launch_game(s.get("game") or s.get("title") or "")
        for s in ready_items
    )

    if _read_queue_cooldown(".yt_upload_cooldown.json") > 0:
        return 0

    today_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    max_daily_shorts = 2
    daily_cap_file = os.path.join(QUEUE_DIR, ".shorts_upload_daily_cap.json")
    by_channel = {}
    try:
        if os.path.exists(daily_cap_file):
            with open(daily_cap_file, "r") as dcf:
                dc_d = json.load(dcf)
            if dc_d.get("date") == today_utc_str:
                raw_bc = dc_d.get("by_channel")
                if isinstance(raw_bc, dict):
                    by_channel = {str(k): int(v or 0) for k, v in raw_bc.items()}
                elif int(dc_d.get("uploaded", 0) or 0) > 0:
                    by_channel["main"] = int(dc_d["uploaded"])
    except Exception:
        by_channel = {}

    from channel_router import resolve_target_channel
    from youtube_uploader import verify_target_channel

    main_uploaded_today = int(by_channel.get("main", 0))
    # Reserve at least 1 guaranteed daily Short upload slot on main (2/2 when GTA VI Shorts are ready) BEFORE yielding to long-form!
    reserved_daily_floor = 2 if has_gta_ready_short else 1

    # Filter to items whose target channel still has daily Short capacity AND is authorized/ready
    eligible_items = []
    for cand_s in ready_items:
        r_chk = resolve_target_channel(game_title=cand_s.get("game") or cand_s.get("title") or "", is_short=True, filename=cand_s.get("file", ""))
        ch_k_chk = r_chk.get("channel_key", "main")
        if ch_k_chk != "main" and not r_chk.get("is_ready"):
            continue
        if int(by_channel.get(ch_k_chk, 0)) >= max_daily_shorts:
            continue
        eligible_items.append(cand_s)

    if not eligible_items:
        return 0

    hold_extra_main_for_longform = False
    if main_uploaded_today >= reserved_daily_floor:
        if os.path.exists(WATCH_DIR):
            for uf in os.listdir(WATCH_DIR):
                if not uf.startswith(".") and uf.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v")):
                    if has_gta_ready_short and not is_priority_launch_game(uf):
                        continue
                    hold_extra_main_for_longform = True
                    break
        if (not hold_extra_main_for_longform) and os.path.exists(QUEUE_DIR):
            for qf_u in os.listdir(QUEUE_DIR):
                if qf_u.startswith("package_") and qf_u.endswith(".json"):
                    try:
                        with open(os.path.join(QUEUE_DIR, qf_u), "r") as f_qu:
                            qd_u = json.load(f_qu)
                        if qd_u.get("status") in ("ready_for_upload", "awaiting_complete_package") and not qd_u.get("youtube_video_id"):
                            if has_gta_ready_short and not is_priority_launch_game(qd_u.get("game_title", "")):
                                continue
                            hold_extra_main_for_longform = True
                            break
                    except Exception:
                        pass

    if hold_extra_main_for_longform:
        eligible_items = [
            it for it in eligible_items
            if resolve_target_channel(game_title=it.get("game") or it.get("title") or "", is_short=True, filename=it.get("file", "")).get("channel_key", "main") != "main"
        ]
        if not eligible_items:
            logger.info(f"⏳ Holding extra Main Short upload while long-form footage/package awaits pipeline (main floor {main_uploaded_today}/{reserved_daily_floor} met).")
            return 0

    # Sort eligible items cleanly (earliest release_date first, GTA VI prioritized on tie)
    eligible_items.sort(key=lambda x: (x.get("release_date", "9999"), 0 if is_priority_launch_game(x.get("game") or x.get("title") or "") else 1))

    ledger = QuotaLedger()
    uploaded_count = 0

    for item in eligible_items[:max(1, int(max_uploads))]:
        f_path = os.path.join(shorts_dir, item.get("file", ""))
        if not os.path.exists(f_path):
            continue

        # Pre-Upload Short Quality Gatekeeper (Metadata-Preserving Audio Norm + Integrity/OCR Gate + Hardlink Sync)
        try:
            from shorts_renderer import verify_rendered_short_integrity
            res_eb = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostats", "-vn", "-i", f_path, "-af", "ebur128=framelog=verbose", "-f", "null", "-"],
                capture_output=True, text=True
            )
            m_i = re.findall(r"I:\s*(-?[0-9.]+)\s*LUFS", res_eb.stderr)
            lufs_val = float(m_i[-1]) if m_i else -14.0
            if lufs_val < -15.5 or lufs_val > -12.2:
                lin_gain_db = min(22.0, max(-6.0, -14.2 - lufs_val))
                tmp_norm = f_path + ".norm_tmp.mp4"
                rc_n = subprocess.run([
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", f_path,
                    "-c:v", "copy", "-map_metadata", "0",
                    "-af", f"aresample=48000,highpass=f=35,volume={lin_gain_db:.2f}dB,alimiter=limit=0.891:attack=5:release=50:level=disabled",
                    "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", tmp_norm
                ])
                if rc_n.returncode == 0 and os.path.exists(tmp_norm) and os.path.getsize(tmp_norm) > 100000:
                    old_ino = os.stat(f_path).st_ino
                    os.replace(tmp_norm, f_path)
                    # Keep any APFS upcoming/ hardlink pointing to the updated audio-normalized file
                    for up_mp4 in glob.glob(os.path.join(SOCIAL_DIR, "upcoming", "**", "video_short_9x16.mp4"), recursive=True):
                        try:
                            if os.stat(up_mp4).st_ino == old_ino:
                                tmp_ln = up_mp4 + ".ln"
                                os.link(f_path, tmp_ln)
                                os.replace(tmp_ln, up_mp4)
                        except Exception:
                            pass
                    logger.info(f"🎚️ [SHORT PRE-UPLOAD GATE] Linear-mastered {os.path.basename(f_path)} ({lufs_val:.1f} LUFS, gain={lin_gain_db:+.2f} dB -> -14.2 LUFS)")

            sh_chk = verify_rendered_short_integrity(
                f_path,
                title=item.get("title", ""),
                desc=item.get("desc", ""),
                game_title=item.get("game", ""),
                target_channel_key=item.get("target_channel_key", "main"),
                check_ocr=True,
                check_blur_bars=False,
            )
            if not sh_chk.get("passed"):
                logger.error(f"🛑 [SHORT GATEKEEPER BLOCKED] Quarantining Short '{item.get('file')}' (issues={sh_chk.get('issues')})")
                item["status"] = "quarantined_failed_audit"
                item["audit_issues"] = sh_chk.get("issues", [])
                with open(shorts_sched_file, "w") as sf:
                    json.dump(data, sf, indent=2)
                continue
        except Exception as sg_err:
            logger.warning(f"Short pre-upload gatekeeper note: {sg_err}")

        # Only hold a Short if a long-form episode due within the next 24h is still waiting in upload_queue/,
        # OR if this Short is scheduled > 30h in the future while multi-day long-form backlog exists.
        now_utc_chk = datetime.now(timezone.utc)
        short_rel_str = item.get("release_date", "")
        is_short_due_soon = False
        if short_rel_str:
            try:
                s_dt_chk = datetime.fromisoformat(short_rel_str.replace("Z", "+00:00"))
                is_short_due_soon = s_dt_chk <= now_utc_chk + timedelta(hours=30)
            except Exception:
                pass

        has_urgent_longform = False
        has_any_longform = False
        is_gta_short_item = is_priority_launch_game(item.get("game") or item.get("title") or "")
        now_gk_chk = time.time()
        if os.path.exists(QUEUE_DIR):
            for qf_chk in os.listdir(QUEUE_DIR):
                if qf_chk.startswith("package_") and qf_chk.endswith(".json"):
                    try:
                        qp_chk = os.path.join(QUEUE_DIR, qf_chk)
                        with open(qp_chk, "r") as f_chk:
                            q_d = json.load(f_chk)
                        if q_d.get("status") == "ready_for_upload" and not q_d.get("youtube_video_id"):
                            if is_gta_short_item and not is_priority_launch_game(q_d.get("game_title", "")):
                                continue
                            gk_fail_ep = float(q_d.get("_last_gatekeeper_fail_epoch", 0))
                            if gk_fail_ep > 0 and (now_gk_chk - gk_fail_ep) < 1800 and os.path.getmtime(qp_chk) <= gk_fail_ep + 2:
                                continue
                            has_any_longform = True
                            l_iso = q_d.get("scheduled_iso") or q_d.get("scheduled_time") or ""
                            if l_iso:
                                l_dt = datetime.fromisoformat(l_iso.replace("Z", "+00:00"))
                                if l_dt <= now_utc_chk + timedelta(hours=24):
                                    has_urgent_longform = True
                                    break
                    except Exception:
                        pass
        # Multi-channel target routing for Shorts (never mis-upload mobile Shorts to main channel)
        sh_ch = resolve_target_channel(game_title=item.get("game") or item.get("title") or "", is_short=True, filename=item.get("file", ""))
        sh_ch_key = sh_ch.get("channel_key", "main")
        if sh_ch_key != "main" and not sh_ch.get("is_ready"):
            continue
        if int(by_channel.get(sh_ch_key, 0)) >= max_daily_shorts:
            continue

        if sh_ch_key == "main" and int(by_channel.get("main", 0)) >= reserved_daily_floor and (has_urgent_longform or (has_any_longform and not is_short_due_soon)):
            logger.info("⏳ Holding extra Main Short upload while urgent/queued long-form episodes take priority.")
            continue

        # Check primary + smart spillover quota across all 3 GCP projects for this Short's channel
        ch_uploaded_today = int(by_channel.get(sh_ch_key, 0))
        min_short_units = 1650 if ch_uploaded_today < reserved_daily_floor else 3300
        chosen_token, _ = ledger.select_token_for_channel(
            sh_ch_key,
            operation="upload",
            min_units=min_short_units,
        )

        if not chosen_token:
            logger.info(f"⏳ Holding pending {sh_ch_key} Short upload to reserve quota across projects.")
            if sh_ch_key == "main":
                break
            continue

        try:
            yt = get_authenticated_service(
                preferred_token=os.path.join(BASE_DIR, chosen_token),
                expected_channel_id=sh_ch.get("channel_id"),
            )
            verify_target_channel(
                yt,
                expected_channel_id=sh_ch.get("channel_id"),
                expected_label=sh_ch.get("name"),
            )
            pub_at = item.get("release_date")
            # Ensure release_date is in the future for YouTube scheduled publishing
            now_utc = datetime.now(timezone.utc)
            try:
                pub_dt = datetime.fromisoformat(pub_at.replace("Z", "+00:00"))
            except Exception:
                pub_dt = now_utc + timedelta(days=1)
            if pub_dt <= now_utc + timedelta(minutes=15):
                occupied_slots = {
                    str(s.get("release_date", "")).strip()
                    for s in (data.get("scheduled_shorts") or [])
                    if s.get("status") in ("scheduled", "ready_for_upload")
                    and s.get("release_date")
                    and (s.get("target_channel_key") or resolve_target_channel(game_title=s.get("game") or "", is_short=True, filename=s.get("file", "")).get("channel_key", "main")) == sh_ch_key
                }
                earliest_open = None
                slot_hours = [(23, 30), (17, 0)] if is_priority_launch_game(item.get("game", "")) else [(17, 0), (23, 30)]
                start_day = now_utc.date()
                for d_off in range(180):
                    cand_day = start_day + timedelta(days=d_off)
                    day_cands = sorted(
                        datetime(cand_day.year, cand_day.month, cand_day.day, hr, mn, 0, tzinfo=timezone.utc)
                        for hr, mn in slot_hours
                    )
                    for c_dt in day_cands:
                        if c_dt < now_utc + timedelta(minutes=30):
                            continue
                        c_iso = c_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                        if c_iso not in occupied_slots:
                            earliest_open = c_iso
                            break
                    if earliest_open:
                        break
                if not earliest_open:
                    from shorts_cadence_sentinel import audit_cadence_integrity
                    open_s = audit_cadence_integrity().get("open_slots", [])
                    earliest_open = open_s[0] if open_s else (now_utc + timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT17:00:00Z")
                pub_at = earliest_open
                item["release_date"] = pub_at

            from youtube_seo_tag_engine import build_youtube_tags
            g_name = item.get("game", "Gaming")
            existing_tags = item.get("tags") or []
            if len(existing_tags) < 14:
                short_tags_to_use = build_youtube_tags(
                    game_title=g_name,
                    subtitle=item.get("title", ""),
                    part_num=item.get("part"),
                    is_short=True,
                )
                item["tags"] = short_tags_to_use
            else:
                short_tags_to_use = existing_tags
            from youtube_uploader import sanitize_youtube_title, sanitize_youtube_description, sanitize_youtube_tags
            item["title"] = sanitize_youtube_title(item.get("title", ""), max_chars=100)
            item["desc"] = sanitize_youtube_description(item.get("desc", ""), max_bytes=4500)
            short_tags_to_use = sanitize_youtube_tags(short_tags_to_use)
            body = {
                "snippet": {
                    "title": item["title"],
                    "description": item["desc"],
                    "tags": short_tags_to_use,
                    "categoryId": "20",
                    "defaultLanguage": "en",
                    "defaultAudioLanguage": "en"
                },
                "status": {
                    "privacyStatus": "private",
                    "publishAt": pub_at,
                    "selfDeclaredMadeForKids": False
                }
            }
            from youtube_uploader import is_core_pillar_game
            short_notify = is_core_pillar_game(item.get("game") or item.get("title") or "")
            logger.info(f"🚀 [AUTONOMOUS SHORT UPLOAD] Uploading '{item['title']}' for slot {pub_at} via {chosen_token}...")
            media = MediaFileUpload(f_path, chunksize=20 * 1024 * 1024, resumable=True)
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=short_notify)
            resp = None
            while resp is None:
                _, resp = req.next_chunk()
            vid_id = resp.get("id")
            ledger.record_usage(chosen_token, "upload")
            item["video_id"] = vid_id
            item["status"] = "scheduled"
            uploaded_count += 1
            by_channel[sh_ch_key] = int(by_channel.get(sh_ch_key, 0)) + 1
            try:
                tmp_dc = f"{daily_cap_file}.tmp.{os.getpid()}"
                with open(tmp_dc, "w") as dcf_w:
                    json.dump({"date": today_utc_str, "uploaded": sum(by_channel.values()), "by_channel": by_channel}, dcf_w, indent=2)
                os.replace(tmp_dc, daily_cap_file)
            except Exception:
                pass
            logger.info(f"✅ Short Scheduled on YouTube Studio! ID: {vid_id} ({pub_at})")

            # Record Studio v3.0 9:16 Vertical Cover Card locally without spending YouTube daily thumbnails.set quota on Shorts
            try:
                g_slug = item.get("game", "Game").replace(" ", "_").replace(":", "")
                p_num = item.get("part", 1)
                vert_card = os.path.join(SOCIAL_DIR, "graphics", "vertical_9x16", f"vertical_{g_slug}_Part_{p_num}.jpg")
                if os.path.exists(vert_card):
                    item["thumbnail_path"] = vert_card
            except Exception as th_e:
                logger.warning(f"Short vertical cover card note for {vid_id}: {th_e}")

            with open(shorts_sched_file, "w") as sf:
                json.dump(data, sf, indent=2)
            try:
                from shorts_manager import sync_shorts_to_longform_mapping
                sync_shorts_to_longform_mapping(BASE_DIR)
            except Exception as map_err:
                logger.warning(f"Shorts related-video mapping sync notice: {map_err}")
        except Exception as se:
            se_s = str(se)
            if "Quota exceeded for quota metric 'Video Uploads'" in se_s or "quotaExceeded" in se_s:
                if "quotaExceeded" in se_s:
                    ledger.mark_quota_exhausted(chosen_token, reason=se_s)
                else:
                    ledger.mark_upload_exhausted(chosen_token, reason=se_s)
                logger.warning(f"🛑 [SHORT UPLOAD LIMIT] {chosen_token} exhausted video upload quota: {se_s[:140]}")
            elif "uploadLimitExceeded" in se_s:
                _write_queue_cooldown(".yt_upload_cooldown.json", 3600, se_s)
                logger.warning(f"🛑 [CHANNEL UPLOAD CAP] uploadLimitExceeded during Short upload; pausing uploads 60m: {se_s[:140]}")
            else:
                logger.warning(f"Short upload notice for {item.get('file')}: {se}")
            break

    return uploaded_count

def get_file_chronological_time(filepath):
    """
    Extracts the true hardware recording creation time from embedded filename timestamps,
    QuickTime/MP4 container tags, falling back to filesystem birthtime and mtime.
    For split segments (_SPLIT_PT*), prioritizes embedded slice creation_time so mode-split
    segments from the same multi-hour session sort in exact down-to-the-second chronological order.
    """
    fn = os.path.basename(filepath)
    if "_SPLIT_PT" in fn.upper() and os.path.exists(filepath):
        try:
            res = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "format_tags=creation_time:stream_tags=creation_time",
                "-of", "default=noprint_wrappers=1:nokey=1", filepath
            ], capture_output=True, text=True, timeout=5)
            for line in res.stdout.splitlines():
                line = line.split(";")[0].strip()
                if line:
                    try:
                        dt = datetime.fromisoformat(line.replace("Z", "+00:00"))
                        return dt.timestamp()
                    except Exception:
                        pass
            return os.path.getmtime(filepath)
        except Exception:
            pass
    # 1. OBS / GeForce Experience: _YYYYMMDDHHMMSS
    m_obs = re.search(r'_(\d{14})', fn)
    if m_obs:
        try:
            return datetime.strptime(m_obs.group(1), "%Y%m%d%H%M%S").timestamp()
        except Exception:
            pass
    # 2. iOS Screen Recording: ScreenRecording_MM-DD-YYYY HH-MM-SS
    m_ios = re.search(r'ScreenRecording_(\d{2}-\d{2}-\d{4} \d{2}-\d{2}-\d{2})', fn)
    if m_ios:
        try:
            return datetime.strptime(m_ios.group(1), "%m-%d-%Y %H-%M-%S").timestamp()
        except Exception:
            pass
    # 3. ISO Capture Filename: YYYY-MM-DD HH-MM-SS
    m_iso = re.search(r'(\d{4}-\d{2}-\d{2}[\s_]\d{2}-\d{2}-\d{2})', fn)
    if m_iso:
        try:
            return datetime.strptime(m_iso.group(1).replace("_", " "), "%Y-%m-%d %H-%M-%S").timestamp()
        except Exception:
            pass

    try:
        res = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries",
            "format_tags=creation_time:stream_tags=creation_time",
            "-of", "default=noprint_wrappers=1:nokey=1", filepath
        ], capture_output=True, text=True, timeout=5)
        for line in res.stdout.splitlines():
            line = line.split(";")[0].strip()
            if line:
                try:
                    dt = datetime.fromisoformat(line.replace("Z", "+00:00"))
                    return dt.timestamp()
                except Exception:
                    pass
    except Exception:
        pass

    try:
        stat = os.stat(filepath)
        birthtime = getattr(stat, "st_birthtime", None)
        if birthtime:
            return birthtime
        return stat.st_mtime
    except Exception:
        return 0

def _has_quarantined_earlier_split(filename: str):
    """Blocks SPLIT_PT{N} if any earlier split PT<{N} of the same recording sits in quarantine."""
    m_sp = re.match(r"^(.+?)(?:_SPLIT)?_PT(\d+)\b", str(filename or ""), re.IGNORECASE)
    if not m_sp:
        return None
    raw_stem = m_sp.group(1).strip()
    cur_pt = int(m_sp.group(2))
    if cur_pt <= 1:
        return None
    m_rec_dt = re.search(r"(\d{4}-\d{2}-\d{2}[ _]\d{2}-\d{2}-\d{2})", raw_stem)
    rec_key = re.sub(r"[^a-z0-9]", "", m_rec_dt.group(1).lower()) if m_rec_dt else re.sub(r"[^a-z0-9]", "", raw_stem.lower())
    for q_sub in ("needs_game_id", "failed_processing"):
        q_dir = os.path.join(BASE_DIR, "quarantine", q_sub)
        if not os.path.isdir(q_dir):
            continue
        for qf in os.listdir(q_dir):
            if qf.startswith(".") or not qf.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
                continue
            m_q = re.match(r"^(.+?)(?:_SPLIT)?_PT(\d+)\b", qf, re.IGNORECASE)
            if not m_q:
                continue
            q_pt = int(m_q.group(2))
            if q_pt >= cur_pt:
                continue
            q_stem = m_q.group(1).strip()
            mq_dt = re.search(r"(\d{4}-\d{2}-\d{2}[ _]\d{2}-\d{2}-\d{2})", q_stem)
            q_key = re.sub(r"[^a-z0-9]", "", mq_dt.group(1).lower()) if mq_dt else re.sub(r"[^a-z0-9]", "", q_stem.lower())
            if q_key and q_key == rec_key:
                return f"quarantine/{q_sub}/{qf}"
    return None


def get_file_chronological_key(filename):
    filepath = os.path.join(WATCH_DIR, filename)
    ts = get_file_chronological_time(filepath)
    m_split = re.search(r'_SPLIT_PT(\d+)', filename, re.IGNORECASE)
    split_val = int(m_split.group(1)) if m_split else 0
    m_part = re.search(r'(?<!_SPLIT_)(?:part|pt)[\s_\-]*(\d+(\.\d+)?)', filename, re.IGNORECASE)
    part_val = float(m_part.group(1)) if m_part else 0
    return (round(ts, 1), split_val, part_val, filename)


def audit_and_heal_series_schedule_order(check_live_oembed=False):
    """
    Autonomous Series Schedule & Stuck-Private Self-Healer:
    1. Guarantees that across every series in upload_queue/package_*.json, upcoming/un-uploaded
       episodes are scheduled in strictly ascending part order (Part N > Part N-1) with zero collisions,
       and Full Game Movies are scheduled strictly after all episodes of that series.
    2. Optionally checks zero-quota YouTube oEmbed for any past-due uploaded episode (>30m past scheduled_iso)
       and queues it in pending_thumbnail_sync.json in ascending part order if still locked PRIVATE.
    """
    if not os.path.exists(QUEUE_DIR):
        return {"healed_schedules": 0, "queued_unlocks": 0}

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    past_due_cutoff = (now_utc - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")

    by_series = {}
    compilations = []
    for fn in sorted(os.listdir(QUEUE_DIR)):
        if not (fn.startswith("package_") and fn.endswith(".json")):
            continue
        fp = os.path.join(QUEUE_DIR, fn)
        try:
            with open(fp, "r") as f:
                d = json.load(f)
        except Exception:
            continue
        g_title = str(d.get("game_title") or "").strip()
        if not g_title:
            continue
        is_amb_ord = bool(d.get("is_ambiance") or "ambience" in str(d.get("title", "")).lower() or "ambiance" in str(d.get("title", "")).lower())
        if is_amb_ord:
            continue
        is_comp = bool(d.get("is_compilation", False) or "full game" in str(d.get("title", "")).lower() or "full movie" in str(d.get("title", "")).lower())
        if is_comp:
            compilations.append((fp, d))
            continue
        try:
            p_int = int(float(d.get("part_num")))
        except Exception:
            continue
        by_series.setdefault(g_title, []).append((p_int, fp, d))

    healed_count = 0
    from youtube_uploader import upsert_pending_thumbnail_sync

    # 1. Enforce strictly ascending schedule timestamps per series for upcoming / un-uploaded episodes
    max_series_iso = {}
    for g_title, eps in by_series.items():
        eps.sort(key=lambda x: x[0])
        prev_iso = None
        for idx, (p_int, fp, d) in enumerate(eps):
            cur_iso = d.get("scheduled_iso") or d.get("scheduled_time")
            vid = d.get("youtube_video_id")
            is_future_or_staged = (not vid) or (cur_iso and cur_iso >= now_iso)
            if prev_iso and cur_iso and is_future_or_staged and cur_iso <= prev_iso:
                # Auto-heal out-of-order or colliding slot to strictly follow prev_iso
                try:
                    prev_dt = datetime.fromisoformat(prev_iso.replace("Z", "+00:00"))
                    new_dt = prev_dt + timedelta(hours=4 if "multiplayer" in g_title.lower() or "plinkidle" in g_title.lower() else 24)
                    new_iso = new_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                    new_date = new_dt.strftime("%Y-%m-%d")
                    d["scheduled_iso"] = new_iso
                    d["scheduled_time"] = new_iso
                    d["scheduled_date"] = new_date
                    with open(fp, "w") as fw:
                        json.dump(d, fw, indent=2)
                    cur_iso = new_iso
                    healed_count += 1
                    logger.info(f"🛠️ [SCHEDULE SELF-HEALER] Repaired out-of-order/colliding schedule for {g_title} Part {p_int} -> {new_iso}")
                    if vid:
                        upsert_pending_thumbnail_sync({
                            "video_id": vid,
                            "title": d.get("title", f"{g_title} - Part {p_int}"),
                            "master_path": d.get("thumbnail_path") or d.get("thumbnail_file"),
                            "target_channel_key": d.get("target_channel_key") or "main",
                            "update_status": {
                                "privacyStatus": "private",
                                "publishAt": new_iso,
                                "selfDeclaredMadeForKids": False
                            }
                        }, base_dir=BASE_DIR)
                except Exception as he:
                    logger.warning(f"Schedule self-heal notice for {g_title} Part {p_int}: {he}")
            if cur_iso and (prev_iso is None or cur_iso > prev_iso):
                prev_iso = cur_iso
        if prev_iso:
            max_series_iso[g_title] = prev_iso

    # 2. Enforce Full Game Movie compilation scheduled strictly after all series episodes
    for fp, d in compilations:
        g_title = str(d.get("game_title") or "").strip()
        c_iso = d.get("scheduled_iso") or d.get("scheduled_time")
        vid = d.get("youtube_video_id")
        max_ep_iso = max_series_iso.get(g_title)
        if max_ep_iso and c_iso and c_iso >= now_iso and c_iso <= max_ep_iso:
            try:
                ep_dt = datetime.fromisoformat(max_ep_iso.replace("Z", "+00:00"))
                sat_dt = ep_dt + timedelta(days=1)
                while sat_dt.weekday() != 5:
                    sat_dt += timedelta(days=1)
                sat_dt = sat_dt.replace(hour=20, minute=0, second=0, microsecond=0)
                new_iso = sat_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                d["scheduled_iso"] = new_iso
                d["scheduled_time"] = new_iso
                d["scheduled_date"] = sat_dt.strftime("%Y-%m-%d")
                with open(fp, "w") as fw:
                    json.dump(d, fw, indent=2)
                healed_count += 1
                logger.info(f"🛠️ [SCHEDULE SELF-HEALER] Moved {g_title} Full Movie after final episode ({max_ep_iso}) -> {new_iso}")
                if vid:
                    upsert_pending_thumbnail_sync({
                        "video_id": vid,
                        "title": d.get("title", f"{g_title} - Full Movie"),
                        "master_path": d.get("thumbnail_path") or d.get("thumbnail_file"),
                        "target_channel_key": d.get("target_channel_key") or "main",
                        "update_status": {
                            "privacyStatus": "private",
                            "publishAt": new_iso,
                            "selfDeclaredMadeForKids": False
                        }
                    }, base_dir=BASE_DIR)
            except Exception:
                pass

    # 3. Optional zero-quota oEmbed check for RECENT past-due episodes (last 5 days only) still locked PRIVATE
    #    Older historical episodes live in backlog_legacy_thumbnail_sync.json so they never compete with current/upcoming videos.
    queued_unlocks = 0
    if check_live_oembed:
        import urllib.request
        pt_file = os.path.join(QUEUE_DIR, "pending_thumbnail_sync.json")
        bg_file = os.path.join(QUEUE_DIR, "backlog_legacy_thumbnail_sync.json")
        existing_queued_ids = set()
        for q_check_file in (pt_file, bg_file):
            if os.path.exists(q_check_file):
                try:
                    with open(q_check_file, "r") as f_pt:
                        for it in json.load(f_pt):
                            existing_queued_ids.add(it.get("video_id") or it.get("id"))
                except Exception:
                    pass

        recent_cutoff_iso = (now_utc - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        import urllib.error
        for g_title, eps in sorted(by_series.items()):
            for p_int, fp, d in sorted(eps, key=lambda x: x[0]):
                vid = d.get("youtube_video_id")
                c_iso = d.get("scheduled_iso") or d.get("scheduled_time")
                if not vid or not c_iso or vid in existing_queued_ids:
                    continue
                if d.get("is_collector_poster") is False and not is_priority_launch_game(g_title):
                    continue
                if d.get("privacy_status") == "public" or d.get("unlocked_public_at"):
                    continue
                if c_iso <= past_due_cutoff and c_iso >= recent_cutoff_iso:
                    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"
                    is_pub = True
                    try:
                        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(req, timeout=4) as resp:
                            is_pub = (resp.status == 200)
                    except urllib.error.HTTPError as he:
                        # HTTP 401 on oEmbed means the video IS public on YouTube (just embeddable=False);
                        # only HTTP 403 (Forbidden) or 404 (Not Found) indicates a private/unreleased video.
                        if he.code == 401:
                            is_pub = True
                            try:
                                d["privacy_status"] = "public"
                                d["unlocked_public_at"] = now_iso
                                with open(fp, "w") as fw_pub:
                                    json.dump(d, fw_pub, indent=2)
                            except Exception:
                                pass
                        elif he.code in (403, 404):
                            is_pub = False
                        else:
                            is_pub = True
                    except Exception:
                        is_pub = True
                    if not is_pub:
                        upsert_pending_thumbnail_sync({
                            "video_id": vid,
                            "title": d.get("title", f"{g_title} - Part {p_int}"),
                            "master_path": d.get("thumbnail_path") or d.get("thumbnail_file"),
                            "target_channel_key": d.get("target_channel_key") or "main",
                            "update_status": {
                                "privacyStatus": "public",
                                "publishAt": None,
                                "selfDeclaredMadeForKids": False
                            }
                        }, base_dir=BASE_DIR)
                        queued_unlocks += 1
                        logger.info(f"🔓 [STUCK-PRIVATE WATCHDOG] Recent past-due episode {g_title} Part {p_int} ({vid}, sched {c_iso}) detected PRIVATE — queued for PUBLIC unlock!")

    return {"healed_schedules": healed_count, "queued_unlocks": queued_unlocks}


def _has_live_custom_thumbnail_on_yt(video_id_check: str, local_thumb_path: str = None) -> bool:
    """
    Zero-quota CDN check: returns True if YouTube already serves a custom 1920x1080 maxresdefault.jpg (>=180 KB)
    AND (when local_thumb_path is provided) the live CDN image perceptually matches the local master thumbnail (MAD <= 10.0).
    If the local thumbnail was regenerated/upgraded and differs from YouTube CDN, returns False so it is overwritten.
    """
    if not video_id_check or len(video_id_check) != 11:
        return False
    try:
        import io
        import urllib.request
        req_cdn = urllib.request.Request(
            f"https://i.ytimg.com/vi/{video_id_check}/maxresdefault.jpg",
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req_cdn, timeout=5) as resp_cdn:
            data_cdn = resp_cdn.read()
            if resp_cdn.status != 200 or len(data_cdn) < 180000:
                return False
            if local_thumb_path and os.path.exists(local_thumb_path):
                try:
                    cdn_img = Image.open(io.BytesIO(data_cdn)).convert("L").resize((32, 18), Image.Resampling.BILINEAR)
                    loc_img = Image.open(local_thumb_path).convert("L").resize((32, 18), Image.Resampling.BILINEAR)
                    cdn_px = list(cdn_img.getdata())
                    loc_px = list(loc_img.getdata())
                    mad = sum(abs(a - b) for a, b in zip(cdn_px, loc_px)) / float(len(cdn_px))
                    if mad > 10.0:
                        return False
                except Exception:
                    pass
            return True
    except Exception:
        return False


def _flush_thumbnail_sync_queue(sync_file_path: str, max_thumb_uploads: int = None, queue_label: str = "ACTIVE") -> dict:
    """
    Flushes a thumbnail/status/delete sync queue file (either high-priority pending_thumbnail_sync.json
    or leftover-quota backlog_legacy_thumbnail_sync.json) using the Two-Phase Thumbnail-First Release Gate.
    """
    if not os.path.exists(sync_file_path):
        return {"remaining": 0, "pushed_thumbs": 0}
    try:
        with open(sync_file_path, "r") as f_pt:
            pt_list = json.load(f_pt)
    except Exception as e:
        logger.warning(f"Could not read {sync_file_path}: {e}")
        return {"remaining": 0, "pushed_thumbs": 0}

    if not pt_list:
        try:
            os.remove(sync_file_path)
        except Exception:
            pass
        return {"remaining": 0, "pushed_thumbs": 0}

    from youtube_uploader import sort_pending_thumbnail_sync_items
    pt_list = sort_pending_thumbnail_sync_items(pt_list)

    from googleapiclient.http import MediaFileUpload
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from channel_router import get_channel_token_candidates

    built_token_svcs = {}

    def _get_channel_services(ch_key_req: str) -> list:
        ch_norm = str(ch_key_req or "main").strip() or "main"
        cands = get_channel_token_candidates(ch_norm, base_dir=BASE_DIR)
        out = []
        for tf_cand in cands:
            if tf_cand in built_token_svcs:
                if built_token_svcs[tf_cand] is not None:
                    out.append((tf_cand, built_token_svcs[tf_cand]))
                continue
            tf_abs = tf_cand if os.path.isabs(tf_cand) else os.path.join(BASE_DIR, tf_cand)
            if os.path.exists(tf_abs):
                try:
                    c_cand = Credentials.from_authorized_user_file(tf_abs)
                    if c_cand.expired and c_cand.refresh_token:
                        c_cand.refresh(Request())
                        try:
                            from youtube_uploader import save_oauth_token_atomic
                            save_oauth_token_atomic(tf_abs, c_cand)
                        except Exception:
                            pass
                    svc_obj = build("youtube", "v3", credentials=c_cand)
                    built_token_svcs[tf_cand] = svc_obj
                    out.append((tf_cand, svc_obj))
                except Exception:
                    built_token_svcs[tf_cand] = None
        if not out and ch_norm == "main":
            out.append(("default", get_authenticated_service()))
        return out

    # Per-channel runtime state so one channel's quota/403 never stalls other channels
    ch_svc_idx = {}
    ch_quota_exhausted = {}
    ch_thumb_limit = {
        "main": _read_queue_cooldown(".yt_thumb_cooldown.json") > 0,
        "mobile": _read_queue_cooldown(".yt_thumb_cooldown_mobile.json") > 0,
        "ambience": _read_queue_cooldown(".yt_thumb_cooldown_ambience.json") > 0,
    }
    remaining_pt = []
    pushed_thumbs_count = 0

    for idx_pt, item_pt in enumerate(pt_list):
        item_ch_key = str(item_pt.get("target_channel_key") or "main").strip() or "main"
        yt_services = _get_channel_services(item_ch_key)
        svc_idx = ch_svc_idx.get(item_ch_key, 0)
        api_quota_exhausted = ch_quota_exhausted.get(item_ch_key, False)
        if item_ch_key not in ch_thumb_limit:
            ch_cool_name = ".yt_thumb_cooldown.json" if item_ch_key == "main" else f".yt_thumb_cooldown_{item_ch_key}.json"
            ch_thumb_limit[item_ch_key] = _read_queue_cooldown(ch_cool_name) > 0
        thumb_limit_exhausted = ch_thumb_limit[item_ch_key]

        if api_quota_exhausted:
            remaining_pt.append(item_pt)
            continue
        vid_pt = item_pt.get("video_id") or item_pt.get("id")
        mp_pt = item_pt.get("master_path") or item_pt.get("path") or item_pt.get("thumbnail_path")
        if item_pt.get("action") == "delete_video" and vid_pt and yt_services:
            del_tok_label, del_svc = yt_services[min(svc_idx, len(yt_services) - 1)]
            try:
                del_svc.videos().delete(id=vid_pt).execute()
                logger.info(f"🧹 [{queue_label} CLEANUP SYNC] Deleted superseded video {vid_pt} ({item_pt.get('title', '')}) [{item_ch_key}]")
            except Exception as del_err:
                if "quotaExceeded" in str(del_err):
                    ch_quota_exhausted[item_ch_key] = True
                    try:
                        QuotaLedger().mark_quota_exhausted(del_tok_label, reason=str(del_err))
                    except Exception:
                        pass
                    remaining_pt.append(item_pt)
                elif any(k in str(del_err) for k in ("429", "403")):
                    remaining_pt.append(item_pt)
                else:
                    logger.warning(f"Superseded video delete note for {vid_pt}: {del_err}")
            continue
        if vid_pt == "CHANNEL_BANNER" and mp_pt and os.path.exists(mp_pt):
            if thumb_limit_exhausted or (max_thumb_uploads is not None and pushed_thumbs_count >= max_thumb_uploads):
                remaining_pt.append(item_pt)
                continue
            try:
                from update_channel_banner import upload_and_set_channel_banner
                if upload_and_set_channel_banner(mp_pt):
                    pushed_thumbs_count += 1
                    logger.info("🎨 [BANNER SYNC] Successfully pushed 3D Master Channel Banner live to YouTube!")
                else:
                    remaining_pt.append(item_pt)
            except Exception as be:
                if "quotaExceeded" in str(be):
                    ch_quota_exhausted[item_ch_key] = True
                    try:
                        QuotaLedger().mark_quota_exhausted("token.json", reason=str(be))
                    except Exception:
                        pass
                remaining_pt.append(item_pt)
            continue
        if vid_pt and ((mp_pt and os.path.exists(mp_pt)) or item_pt.get("thumb_already_set")):
            pushed_ok = bool(item_pt.get("thumb_already_set"))
            if not pushed_ok and not item_pt.get("force_thumbnail_overwrite"):
                if _has_live_custom_thumbnail_on_yt(vid_pt, mp_pt):
                    pushed_ok = True
                    item_pt["thumb_already_set"] = True
                    logger.info(f"✅ [{queue_label} CDN THUMB VERIFIED] {vid_pt} ({item_pt.get('title') or item_pt.get('label')}) already matches local 1920x1080 thumbnail on YouTube CDN — skipping redundant thumbnails().set()!")

            if not pushed_ok and max_thumb_uploads is not None and pushed_thumbs_count >= max_thumb_uploads:
                remaining_pt.append(item_pt)
                continue

            cool_file_ch = ".yt_thumb_cooldown.json" if item_ch_key == "main" else f".yt_thumb_cooldown_{item_ch_key}.json"
            while not pushed_ok and not thumb_limit_exhausted and mp_pt and os.path.exists(mp_pt) and svc_idx < len(yt_services):
                tf_label, yt_svc = yt_services[svc_idx]
                try:
                    yt_svc.thumbnails().set(
                        videoId=vid_pt,
                        media_body=MediaFileUpload(mp_pt, mimetype="image/jpeg")
                    ).execute()
                    try:
                        QuotaLedger().record_usage(tf_label, "set_thumbnail")
                    except Exception:
                        pass
                    logger.info(f"🖼️ [{queue_label} THUMBNAIL SYNC] Successfully pushed queued thumbnail for {item_pt.get('title') or item_pt.get('label')} ({vid_pt}) [{item_ch_key}] via {tf_label}!")
                    pushed_ok = True
                    pushed_thumbs_count += 1
                    item_pt["thumb_already_set"] = True
                    item_pt.pop("force_thumbnail_overwrite", None)
                    break
                except Exception as te:
                    te_str = str(te)
                    if "uploadRateLimitExceeded" in te_str or "uploaded too many thumbnails" in te_str.lower():
                        _write_queue_cooldown(cool_file_ch, 3600, te_str)
                        logger.warning(f"⏸️ [{queue_label} THUMBNAIL RATE LIMIT] Channel '{item_ch_key}' rolling thumbnail cap active ({vid_pt}); backing off 60m.")
                        thumb_limit_exhausted = True
                        ch_thumb_limit[item_ch_key] = True
                        break
                    elif "quotaExceeded" in te_str:
                        logger.warning(f"⚠️ [{queue_label} THUMB QUOTA EXHAUSTED] {tf_label} exhausted YouTube Data API quota for {vid_pt} [{item_ch_key}]: {te_str[:140]}")
                        try:
                            QuotaLedger().mark_quota_exhausted(tf_label, reason=te_str)
                        except Exception:
                            pass
                        svc_idx += 1
                        ch_svc_idx[item_ch_key] = svc_idx
                        if svc_idx >= len(yt_services):
                            api_quota_exhausted = True
                            thumb_limit_exhausted = True
                            ch_quota_exhausted[item_ch_key] = True
                            ch_thumb_limit[item_ch_key] = True
                            break
                    elif any(k in te_str for k in ("429", "403")):
                        logger.warning(f"⚠️ [{queue_label} THUMB TOKEN SKIP] {tf_label} could not set thumbnail for {vid_pt} [{item_ch_key}]: {te_str[:140]}")
                        svc_idx += 1
                        ch_svc_idx[item_ch_key] = svc_idx
                        if svc_idx >= len(yt_services):
                            thumb_limit_exhausted = True
                            ch_thumb_limit[item_ch_key] = True
                            if item_ch_key != "main" and "403" in te_str:
                                _write_queue_cooldown(cool_file_ch, 21600, f"403_phone_verification_needed:{te_str[:120]}")
                                logger.warning(
                                    f"⏸️ [{queue_label} THUMB VERIFICATION BACKOFF] Backing off '{item_ch_key}' thumbnail sync 6h until SMS Intermediate Features is enabled."
                                )
                            break
                    else:
                        logger.warning(f"Thumbnail sync error for {vid_pt} [{item_ch_key}]: {te}")
                        break

            if not pushed_ok:
                target_sched_iso = (item_pt.get("update_status") or {}).get("publishAt") or item_pt.get("scheduled_publish_at")
                should_disarm_imminent = False
                if target_sched_iso:
                    try:
                        sched_dt = datetime.fromisoformat(str(target_sched_iso).replace("Z", "+00:00"))
                        if sched_dt <= datetime.now(timezone.utc) + timedelta(minutes=90):
                            should_disarm_imminent = True
                    except Exception:
                        pass
                if (
                    should_disarm_imminent
                    and not api_quota_exhausted
                    and not item_pt.get("publish_at_disarmed")
                    and not _has_live_custom_thumbnail_on_yt(vid_pt)
                    and yt_services
                ):
                    disarm_tok_label, disarm_svc = yt_services[0]
                    try:
                        disarm_svc.videos().update(
                            part="status",
                            body={
                                "id": vid_pt,
                                "status": {
                                    "privacyStatus": "private",
                                    "selfDeclaredMadeForKids": False,
                                },
                            },
                        ).execute()
                        item_pt["publish_at_disarmed"] = True
                        item_pt["scheduled_publish_at"] = target_sched_iso
                        if not item_pt.get("update_status"):
                            item_pt["update_status"] = {
                                "privacyStatus": "private",
                                "publishAt": target_sched_iso,
                                "selfDeclaredMadeForKids": False,
                            }
                        logger.warning(
                            f"🛡️ [PUBLISH-AT DISARMED] Disarmed imminent scheduled auto-publish on {vid_pt} ({item_pt.get('title') or item_pt.get('label')}) "
                            f"so it stays strictly PRIVATE until its custom 1920x1080 thumbnail is live!"
                        )
                    except Exception as disarm_err:
                        if "quotaExceeded" in str(disarm_err):
                            ch_quota_exhausted[item_ch_key] = True
                            try:
                                QuotaLedger().mark_quota_exhausted(disarm_tok_label, reason=str(disarm_err))
                            except Exception:
                                pass
                remaining_pt.append(item_pt)
                continue

            new_title_pt = item_pt.get("update_title")
            new_desc_pt = item_pt.get("update_description")
            new_status_pt = item_pt.get("update_status")
            if (new_title_pt or new_desc_pt or new_status_pt) and yt_services:
                try:
                    tf_meta_label, meta_svc = yt_services[min(svc_idx, len(yt_services) - 1)]
                    v_res = meta_svc.videos().list(part="snippet,status", id=vid_pt).execute()
                    try:
                        QuotaLedger().record_usage(tf_meta_label, "list")
                    except Exception:
                        pass
                    if v_res.get("items"):
                        snip = v_res["items"][0]["snippet"]
                        stat_obj = v_res["items"][0]["status"]
                        changed_parts = []
                        upd_body = {"id": vid_pt}
                        if isinstance(new_title_pt, str) and new_title_pt and snip.get("title") != new_title_pt:
                            snip["title"] = new_title_pt
                            changed_parts.append("snippet")
                        if isinstance(new_desc_pt, str) and new_desc_pt and snip.get("description") != new_desc_pt:
                            snip["description"] = new_desc_pt
                            if "snippet" not in changed_parts:
                                changed_parts.append("snippet")
                        if "snippet" in changed_parts:
                            upd_body["snippet"] = snip
                        if new_status_pt and isinstance(new_status_pt, dict):
                            orig_priv = stat_obj.get("privacyStatus")
                            orig_pub_at = stat_obj.get("publishAt")
                            for sk, sv in new_status_pt.items():
                                if sv is None:
                                    stat_obj.pop(sk, None)
                                else:
                                    stat_obj[sk] = sv
                            pub_at_str = stat_obj.get("publishAt")
                            if pub_at_str:
                                try:
                                    pub_at_dt = datetime.fromisoformat(pub_at_str.replace("Z", "+00:00"))
                                    if pub_at_dt <= datetime.now(timezone.utc) + timedelta(minutes=2):
                                        stat_obj["privacyStatus"] = "public"
                                        stat_obj.pop("publishAt", None)
                                        logger.info(f"🔓 [PAST-DUE UNLOCK] Scheduled time {pub_at_str} has passed for {vid_pt} — unlocking directly to PUBLIC!")
                                except Exception:
                                    pass
                            if stat_obj.get("privacyStatus") != orig_priv or stat_obj.get("publishAt") != orig_pub_at:
                                upd_body["status"] = {
                                    "privacyStatus": stat_obj.get("privacyStatus", "private"),
                                    "selfDeclaredMadeForKids": bool(stat_obj.get("selfDeclaredMadeForKids", False)),
                                }
                                if stat_obj.get("publishAt"):
                                    upd_body["status"]["publishAt"] = stat_obj["publishAt"]
                                changed_parts.append("status")
                        if changed_parts:
                            meta_svc.videos().update(part=",".join(changed_parts), body=upd_body).execute()
                            try:
                                QuotaLedger().record_usage(tf_meta_label, "update_video")
                            except Exception:
                                pass
                            logger.info(f"📝 [{queue_label} METADATA SYNC] Updated {','.join(changed_parts)} for {vid_pt} -> {new_title_pt or item_pt.get('title') or vid_pt}")
                        if stat_obj.get("privacyStatus") == "public":
                            for qf_p in os.listdir(QUEUE_DIR):
                                if qf_p.startswith("package_") and qf_p.endswith(".json"):
                                    qp_p = os.path.join(QUEUE_DIR, qf_p)
                                    try:
                                        with open(qp_p, "r") as f_qp:
                                            qd_p = json.load(f_qp)
                                        if qd_p.get("youtube_video_id") == vid_pt and qd_p.get("privacy_status") != "public":
                                            qd_p["privacy_status"] = "public"
                                            qd_p["unlocked_public_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                                            with open(qp_p, "w") as fw_qp:
                                                json.dump(qd_p, fw_qp, indent=2)
                                    except Exception:
                                        pass
                        item_pt.pop("update_title", None)
                        item_pt.pop("update_description", None)
                        item_pt.pop("update_status", None)
                    if isinstance(new_title_pt, str) and new_title_pt:
                        from playlist_manager import get_or_create_playlist, add_video_to_playlist
                        pl_id = get_or_create_playlist(meta_svc, new_title_pt.split(" - ")[0].strip())
                        if pl_id:
                            add_video_to_playlist(meta_svc, vid_pt, pl_id)
                except Exception as te_title:
                    if "quotaExceeded" in str(te_title):
                        ch_quota_exhausted[item_ch_key] = True
                        try:
                            QuotaLedger().mark_quota_exhausted(tf_meta_label, reason=str(te_title))
                        except Exception:
                            pass
                    else:
                        logger.warning(f"Optional title/playlist sync notice for {vid_pt}: {te_title}")
                    if item_pt.get("update_status") or item_pt.get("update_title") or item_pt.get("update_description"):
                        remaining_pt.append(item_pt)

    if remaining_pt:
        with open(sync_file_path, "w") as f_pt_w:
            json.dump(remaining_pt, f_pt_w, indent=2)
    else:
        try:
            os.remove(sync_file_path)
            logger.info(f"✅ All queued items in {os.path.basename(sync_file_path)} have been pushed live!")
        except Exception:
            pass
    return {"remaining": len(remaining_pt), "pushed_thumbs": pushed_thumbs_count}


def run_watcher_loop():
    # 0. Acquire Single-Instance OS Process Lock
    lock_fd = acquire_instance_lock()

    try:
        restored_cnt = recover_interrupted_staging_jobs()
        if restored_cnt:
            logger.info(f"♻️ [STARTUP RECOVERY] Restored {restored_cnt} interrupted file(s) from staging/ to Unprocessed videos/.")
    except Exception as rec_err:
        logger.warning(f"Startup staging recovery notice: {rec_err}")

    logger.info("👀 WATCHER ACTIVE: Monitoring 'Unprocessed videos/' for new gameplay files...")
    send_macos_notification("Watcher Active", "The Silent Game Archive daemon is monitoring for footage.", sound="Glass")
    write_heartbeat(status="IDLE")

    file_size_history = {}
    file_failure_counts = {}
    loop_tick = 0
    last_active_thumb_sync_epoch = 0.0
    last_legacy_backlog_sync_epoch = 0.0
    last_retention_epoch = 0.0
    last_daily_lf_cap_log_epoch = 0.0
    last_non_pri_cap_log_epoch = 0.0
    last_x_depleted_log_epoch = 0.0
    last_homepage_sync_epoch = 0.0
    homepage_state_file = os.path.join(LOGS_DIR, ".last_homepage_sync.json")
    try:
        if os.path.exists(homepage_state_file):
            with open(homepage_state_file, "r") as hsf:
                last_homepage_sync_epoch = float((json.load(hsf) or {}).get("last_run_epoch", 0.0))
    except Exception:
        pass
    last_invariant_check_epoch = 0.0
    invariant_state_file = os.path.join(LOGS_DIR, ".last_invariant_check.json")
    try:
        if os.path.exists(invariant_state_file):
            with open(invariant_state_file, "r") as ivf:
                last_invariant_check_epoch = float((json.load(ivf) or {}).get("last_run_epoch", 0.0))
    except Exception:
        pass

    while True:
        try:
            write_heartbeat(status="IDLE")
            loop_tick += 1
            now_epoch = time.time()

            if (now_epoch - last_retention_epoch) >= 43200.0:
                last_retention_epoch = now_epoch
                try:
                    cleanup_old_published_videos(days_threshold=7, dry_run=False, min_interval_hours=12.0)
                except Exception as ret_err:
                    logger.warning(f"Periodic retention sweep notice: {ret_err}")

            if (now_epoch - last_invariant_check_epoch) >= 86400.0:
                last_invariant_check_epoch = now_epoch
                try:
                    inv_res = subprocess.run(
                        [sys.executable, os.path.join(BASE_DIR, "test_pipeline_invariants.py")],
                        cwd=BASE_DIR,
                        capture_output=True,
                        text=True,
                        timeout=90,
                    )
                    tmp_iv = f"{invariant_state_file}.tmp.{os.getpid()}"
                    with open(tmp_iv, "w") as ivw:
                        json.dump({
                            "last_run_epoch": now_epoch,
                            "last_run_iso": datetime.now(timezone.utc).isoformat(),
                            "returncode": int(inv_res.returncode),
                        }, ivw, indent=2)
                    os.replace(tmp_iv, invariant_state_file)
                    if inv_res.returncode != 0:
                        tail_inv = (inv_res.stdout or inv_res.stderr or "")[-500:]
                        logger.error(f"🛑 [INVARIANT FAILURE] Automated 24h pipeline invariant check failed (rc={inv_res.returncode}):\n{tail_inv}")
                        send_macos_notification("Pipeline Invariant Failure", "24h pipeline health check reported a failure — inspect logs/folder_watcher.log.", sound="Basso")
                except Exception as inv_err:
                    logger.warning(f"24h invariant check notice: {inv_err}")

            if not os.path.exists(WATCH_DIR):
                time.sleep(10)
                continue

            # 0a-0. Run Series Schedule Order & Stuck-Private Self-Healer on startup and every 30 minutes
            if loop_tick == 1 or loop_tick % 180 == 2:
                try:
                    audit_and_heal_series_schedule_order(check_live_oembed=(loop_tick == 1 or loop_tick % 360 == 2))
                except Exception as sh_ord_err:
                    logger.warning(f"Schedule order self-healer notice: {sh_ord_err}")

            # =========================================================================
            # TIER 1 (HIGHEST PRIORITY): Sync Recent, Current, and Upcoming Videos FIRST
            # Runs BEFORE uploading new future packages or Shorts so already-uploaded
            # current/upcoming releases ALWAYS get their thumbnails & schedule unlocks first!
            # =========================================================================
            pending_thumb_file = os.path.join(QUEUE_DIR, "pending_thumbnail_sync.json")
            if os.path.exists(pending_thumb_file) and (loop_tick == 1 or (now_epoch - last_active_thumb_sync_epoch) >= 300):
                last_active_thumb_sync_epoch = now_epoch
                try:
                    _flush_thumbnail_sync_queue(pending_thumb_file, max_thumb_uploads=None, queue_label="TIER-1 ACTIVE")
                except Exception as pte:
                    logger.warning(f"Tier-1 active thumbnail sync check notice: {pte}")

            # =========================================================================
            # TIER 2 (CURRENT & UPCOMING UPLOADS): Staged Packages + Poster Regen + Daily Shorts
            # =========================================================================
            ready_staged_count = 0
            if os.path.exists(QUEUE_DIR):
                # 0b-1. Retry any episodes in pending_poster_regen.json FIRST so awaiting_complete_package becomes ready_for_upload
                pending_poster_file = os.path.join(QUEUE_DIR, "pending_poster_regen.json")
                _gemini_cd_file = os.path.join(QUEUE_DIR, ".gemini_image_cooldown.json")
                _env_file = os.path.join(BASE_DIR, ".env")
                _in_gemini_cd = False
                try:
                    if os.path.exists(_gemini_cd_file):
                        if os.path.exists(_env_file) and os.path.getmtime(_env_file) > os.path.getmtime(_gemini_cd_file):
                            os.remove(_gemini_cd_file)
                            logger.info("♻️ [POSTER REGEN] .env updated — cleared stale Gemini image cooldown.")
                        else:
                            with open(_gemini_cd_file, "r") as _cdf:
                                _cd_d = json.load(_cdf)
                            if float(_cd_d.get("cooldown_until_epoch", 0)) > time.time():
                                _in_gemini_cd = True
                except Exception:
                    pass
                if os.path.exists(pending_poster_file) and (loop_tick == 1 or loop_tick % 30 == 2):
                    try:
                        with open(pending_poster_file) as f_pr:
                            pr_list = json.load(f_pr)
                        if pr_list:
                            pr_list.sort(key=lambda x: (0 if is_priority_launch_game(x.get("game_title", "")) else 1))
                            from thumbnail_studio import resolve_baked_master_thumbnail, generate_baked_master_with_gemini, compose_studio_thumbnail, export_studio_package
                            still_pending_pr = []
                            for idx_pr, item_pr in enumerate(pr_list):
                                if idx_pr > 0 and still_pending_pr:
                                    still_pending_pr.append(item_pr)
                                    continue
                                g_pr = item_pr.get("game_title", "")
                                p_pr = item_pr.get("part_num", 1)
                                sub_pr = item_pr.get("subtitle", "")
                                cdate_pr = item_pr.get("creation_date", "")
                                is_mov_pr = bool(item_pr.get("is_movie", False))
                                clean_g_pr = g_pr.replace(" ", "_").replace(":", "").replace("'", "")
                                pkg_cand = os.path.join(QUEUE_DIR, f"package_{clean_g_pr}_Part_{p_pr}.json")
                                chaps_pr = []
                                kfs_raw_pr = []
                                kfs_pr = []
                                if os.path.exists(pkg_cand):
                                    try:
                                        with open(pkg_cand, "r") as f_pkg_info:
                                            pkg_info_d = json.load(f_pkg_info) or {}
                                        if pkg_info_d.get("dynamic_subtitle"):
                                            sub_pr = str(pkg_info_d["dynamic_subtitle"]).strip()
                                        if isinstance(pkg_info_d.get("chapters"), list):
                                            chaps_pr = pkg_info_d["chapters"]
                                        if isinstance(pkg_info_d.get("keyframes"), list):
                                            kfs_raw_pr = pkg_info_d["keyframes"]
                                            for kf_e in kfs_raw_pr:
                                                fp_e = kf_e.get("file_path") if isinstance(kf_e, dict) else (kf_e if isinstance(kf_e, str) else None)
                                                if fp_e and os.path.exists(fp_e) and fp_e not in kfs_pr:
                                                    kfs_pr.append(fp_e)
                                                if len(kfs_pr) >= 3:
                                                    break
                                    except Exception:
                                        pass
                                baked_pr = resolve_baked_master_thumbnail(g_pr, p_pr, sub_pr, is_movie=is_mov_pr)
                                if not baked_pr and not _in_gemini_cd:
                                    baked_pr = generate_baked_master_with_gemini(
                                        g_pr,
                                        p_pr,
                                        subtitle=sub_pr,
                                        creation_date=cdate_pr,
                                        is_movie=is_mov_pr,
                                        chapters=chaps_pr,
                                        keyframe_paths=kfs_pr,
                                    )
                                if baked_pr and os.path.exists(baked_pr):
                                    t_name = f"thumb_{clean_g_pr}_Full_Movie.jpg" if is_mov_pr else f"thumb_{clean_g_pr}_Part_{p_pr}.jpg"
                                    t_out = os.path.join(THUMB_DIR, t_name)
                                    meta_pr = {
                                        "game_title": g_pr,
                                        "part_num": p_pr,
                                        "dynamic_subtitle": sub_pr,
                                        "creation_date": cdate_pr,
                                        "is_compilation": is_mov_pr,
                                        "chapters": chaps_pr,
                                        "keyframes": kfs_raw_pr,
                                    }
                                    res_img_pr = compose_studio_thumbnail(baked_pr, meta_pr)
                                    export_studio_package(res_img_pr, t_out, g_pr, p_pr, metadata=meta_pr)
                                    try:
                                        enforce_file_size_limit(t_out)
                                        audit_thumbnail_integrity(
                                            t_out,
                                            expected_game=g_pr,
                                            expected_part=p_pr,
                                            expected_subtitle=sub_pr,
                                            expected_date=cdate_pr,
                                            expected_chapters=chaps_pr,
                                        )
                                    except Exception:
                                        pass
                                    logger.info(f"🎨 [POSTER REGEN] Regenerated Collector Movie Poster for {g_pr} Part {p_pr}: {t_out}")
                                    if os.path.exists(pkg_cand):
                                        try:
                                            with open(pkg_cand, "r") as f_pk:
                                                pk_d = json.load(f_pk)
                                            pk_d["is_collector_poster"] = True
                                            pk_d["thumbnail_path"] = t_out
                                            if pk_d.get("youtube_video_id"):
                                                pk_d["status"] = "uploaded"
                                            elif pk_d.get("status") == "awaiting_complete_package":
                                                pk_d["status"] = "ready_for_upload"
                                            with open(pkg_cand, "w") as f_pk_w:
                                                json.dump(pk_d, f_pk_w, indent=2)
                                            if pk_d.get("youtube_video_id"):
                                                from youtube_uploader import upsert_pending_thumbnail_sync
                                                upsert_pending_thumbnail_sync({
                                                    "video_id": pk_d["youtube_video_id"],
                                                    "title": pk_d.get("title", f"{g_pr} - Part {p_pr}"),
                                                    "master_path": t_out,
                                                    "target_channel_key": pk_d.get("target_channel_key") or "main",
                                                    "force_thumbnail_overwrite": True,
                                                }, base_dir=BASE_DIR)
                                        except Exception:
                                            pass
                                else:
                                    item_pr["subtitle"] = sub_pr
                                    still_pending_pr.append(item_pr)
                            if still_pending_pr:
                                with open(pending_poster_file, "w") as f_pr_w:
                                    json.dump(still_pending_pr, f_pr_w, indent=2)
                            else:
                                os.remove(pending_poster_file)
                                logger.info("✅ All items in pending_poster_regen.json have been upgraded to Collector Movie Posters!")
                    except Exception as pre_err:
                        logger.warning(f"Pending poster regen check notice: {pre_err}")

                # 0b-2. Reconcile any past-due schedules in sequential Part order & discover staged packages
                try:
                    reconcile_past_due_queue_schedules()
                except Exception as rec_s_err:
                    logger.warning(f"Queue schedule reconcile note: {rec_s_err}")

                all_tok_paths = _discover_all_token_paths()
                token_mtime = max((os.path.getmtime(tp) for tp in all_tok_paths if os.path.exists(tp)), default=0)
                staged_candidates = []
                for qf in os.listdir(QUEUE_DIR):
                    if qf.startswith("package_") and qf.endswith(".json"):
                        qp = os.path.join(QUEUE_DIR, qf)
                        try:
                            with open(qp) as f_q:
                                pdata = json.load(f_q)
                            if pdata.get("status") in ("ready_for_upload", "awaiting_complete_package") and not pdata.get("youtube_video_id"):
                                sched_sort = pdata.get("scheduled_iso") or pdata.get("scheduled_time") or "9999-12-31T23:59:59Z"
                                g_sort = pdata.get("game_title") or ""
                                is_gta_pri = 0 if is_priority_launch_game(g_sort) else 1
                                is_afk_pri = 0 if g_sort == "AFK Journey" else 1
                                try:
                                    p_sort = int(float(pdata.get("part_num") or 9999))
                                except Exception:
                                    p_sort = 9999
                                staged_candidates.append(((is_gta_pri, sched_sort, is_afk_pri, g_sort, p_sort), qf, qp, pdata))
                        except Exception:
                            pass
                staged_candidates.sort(key=lambda x: x[0])
                ready_staged_count = len(staged_candidates)
                has_priority_longform_waiting = any(
                    is_priority_launch_game(pdata.get("game_title") or "") and pdata.get("status") == "ready_for_upload"
                    for _, _, _, pdata in staged_candidates
                )
                # SHORTS-FIRST PRIORITY: Always run daily Shorts before long-form backlogs so Shorts never starve
                if _read_queue_cooldown(".yt_upload_cooldown.json") == 0:
                    try:
                        upload_pending_shorts_from_queue(max_uploads=2)
                    except Exception as sh_pre_err:
                        logger.warning(f"Priority daily Short upload check note: {sh_pre_err}")

                # Check quota upfront per target channel (each channel uses primary + spillover independently)
                from channel_router import resolve_target_channel as _rtc_loop
                _q_ledger = QuotaLedger()
                _, _best_rem_for_upload = _q_ledger.select_token_for_channel("main", "upload")
                has_non_main_staged = any(
                    (pdata.get("target_channel_key") or _rtc_loop(game_title=pdata.get("game_title") or "", is_ambiance=bool(pdata.get("is_ambiance"))).get("channel_key", "main")) != "main"
                    for _, _, _, pdata in staged_candidates
                )
                if (_best_rem_for_upload >= 1650 or has_non_main_staged) and _read_queue_cooldown(".yt_upload_cooldown.json") == 0:
                    for _, qf, qp, pdata in staged_candidates:
                        g_item = pdata.get("game_title") or ""
                        pkg_ch_k = pdata.get("target_channel_key") or _rtc_loop(
                            game_title=g_item, is_ambiance=bool(pdata.get("is_ambiance"))
                        ).get("channel_key", "main")
                        if _daily_longform_upload_cap_reached(channel_key=pkg_ch_k):
                            if (now_epoch - last_daily_lf_cap_log_epoch) >= 1800.0:
                                logger.info(
                                    f"🛡️ [DAILY LONG-FORM PACING CAP] Daily long-form pacing cap (7/day) reached for channel '{pkg_ch_k}' — "
                                    f"preserving rolling 24h upload headroom while leaving other channels unblocked."
                                )
                                last_daily_lf_cap_log_epoch = now_epoch
                            continue
                        try:
                            p_item_num = pdata.get("part_num") or 0
                            last_auth_try = float(pdata.get("_last_auth_retry_epoch", 0))
                            if last_auth_try > 0 and (now_epoch - last_auth_try) < 300 and token_mtime < last_auth_try:
                                continue
                            last_gk_fail = float(pdata.get("_last_gatekeeper_fail_epoch", 0))
                            last_gk_sig = pdata.get("_last_gatekeeper_fail_sig", "")
                            cur_gk_sig = _gatekeeper_fail_signature(pdata, qp)
                            if last_gk_fail > 0 and 0 <= (time.time() - last_gk_fail) < 1800 and (
                                (last_gk_sig and last_gk_sig == cur_gk_sig) or os.path.getmtime(qp) <= last_gk_fail + 2
                            ):
                                continue
                            if pdata.get("status") == "awaiting_complete_package" and pdata.get("is_collector_poster") is False:
                                continue
                            blocked_seq, blocking_pt = has_unready_earlier_part(g_item, p_item_num)
                            if blocked_seq:
                                if loop_tick % 30 == 2:
                                    logger.info(
                                        f"⏳ [SEQUENTIAL PART GATE] Holding '{qf}' ({g_item} Part {p_item_num}) until earlier Part {blocking_pt} completes & uploads."
                                    )
                                continue
                            if pkg_ch_k == "main" and not is_priority_launch_game(g_item) and _non_priority_upload_cap_reached():
                                if (now_epoch - last_non_pri_cap_log_epoch) >= 1800.0:
                                    logger.info(
                                        f"🛡️ [GTA VI LAUNCH CAP RESERVATION] Daily non-priority cap (4/day) reached — "
                                        f"holding '{qf}' while reserving remaining main-channel upload quota exclusively for Grand Theft Auto VI."
                                    )
                                    last_non_pri_cap_log_epoch = now_epoch
                                continue
                            if pkg_ch_k == "main" and _best_rem_for_upload < 1650:
                                continue
                            if pkg_ch_k != "main" and _q_ledger.select_token_for_channel(pkg_ch_k, "upload")[1] < 1650:
                                continue
                            logger.info(f"📤 [STAGED PACKAGE DETECTED] Found complete staged package: {qf}. Processing upload...")
                            write_heartbeat(status=f"UPLOADING_STAGED: {qf}", current_file=qf)
                            upload_ok = process_staged_package(qp)
                            if upload_ok:
                                ready_staged_count = max(0, ready_staged_count - 1)
                                logger.info(f"✅ Staged package {qf} successfully uploaded and configured!")
                            else:
                                if _read_queue_cooldown(".yt_upload_cooldown.json") > 0:
                                    break
                                _q_ledger = QuotaLedger()
                                _, _best_rem_for_upload = _q_ledger.select_token_for_channel("main", "upload")
                                if _best_rem_for_upload < 1650 and not has_non_main_staged:
                                    break
                        except OSError as ose:
                            if getattr(ose, "errno", None) == 11:
                                continue
                            logger.error(f"Error checking staged package {qf}: {ose}")
                        except Exception as qe:
                            logger.error(f"Error checking staged package {qf}: {qe}")

                if has_priority_longform_waiting and _read_queue_cooldown(".yt_upload_cooldown.json") == 0:
                    try:
                        upload_pending_shorts_from_queue(max_uploads=1)
                    except Exception as sh_post_err:
                        logger.warning(f"Post-longform Short upload check note: {sh_post_err}")

                # Opportunistically flush deferred .vtt captions using stranded quota (450 <= remaining < 1650)
                def_cap_file = os.path.join(QUEUE_DIR, "deferred_captions.json")
                if os.path.exists(def_cap_file):
                    tok_use = None
                    _cap_ledger = None
                    def_caps = None
                    try:
                        with open(def_cap_file) as dcf:
                            def_caps = json.load(dcf)
                        if not def_caps:
                            os.remove(def_cap_file)
                        else:
                            cap_item = def_caps[0]
                            cap_ch = str((cap_item or {}).get("target_channel_key") or "main").strip().lower()
                            _cap_ledger = QuotaLedger()
                            yt_cap = None
                            if cap_ch != "main":
                                from channel_router import load_channels_config, is_channel_ready_for_upload
                                cap_ready, _cap_rsn = is_channel_ready_for_upload(cap_ch)
                                if cap_ready:
                                    ch_cfg = load_channels_config().get("channels", {}).get(cap_ch, {})
                                    cap_cid = str(ch_cfg.get("channel_id") or "").strip()
                                    cap_tok_cand, _cap_rem = _cap_ledger.select_token_for_channel(cap_ch, "upload_caption")
                                    cap_tok_rel = cap_tok_cand or str(ch_cfg.get("token_file") or ((ch_cfg.get("tokens") or [""])[0])).strip()
                                    cap_tok_path = cap_tok_rel if os.path.isabs(cap_tok_rel) else os.path.join(BASE_DIR, cap_tok_rel)
                                    if cap_tok_rel and os.path.exists(cap_tok_path):
                                        tok_use = os.path.basename(cap_tok_path)
                                        yt_cap = get_authenticated_service(preferred_token=cap_tok_path, expected_channel_id=cap_cid)
                            else:
                                stranded_tok, _ = _cap_ledger.select_token("stranded_caption")
                                if stranded_tok or ready_staged_count == 0:
                                    tok_use = stranded_tok or _cap_ledger.select_token_for_channel("main", "upload_caption")[0]
                                    if tok_use:
                                        yt_cap = get_authenticated_service(preferred_token=os.path.join(BASE_DIR, tok_use))

                            if yt_cap is not None and tok_use:
                                if os.path.exists(cap_item.get("vtt_path", "")):
                                    yt_cap.captions().insert(
                                        part="snippet",
                                        body={"snippet": {"videoId": cap_item["video_id"], "language": "en", "name": "English", "isDraft": False}},
                                        media_body=MediaFileUpload(cap_item["vtt_path"], mimetype="text/vtt")
                                    ).execute()
                                    _cap_ledger.record_usage(tok_use, "upload_caption")
                                    logger.info(f"✅ Flushed deferred .vtt caption for {cap_item['video_id']} ({cap_ch}) via '{tok_use}'!")
                                def_caps.pop(0)
                                if def_caps:
                                    with open(def_cap_file, "w") as dcf:
                                        json.dump(def_caps, dcf, indent=2)
                                else:
                                    os.remove(def_cap_file)
                    except Exception as dc_err:
                        dc_s = str(dc_err)
                        if "quotaExceeded" in dc_s and _cap_ledger is not None and tok_use:
                            _cap_ledger.mark_quota_exhausted(tok_use, reason=dc_s)
                            logger.warning(f"🛑 Zeroed '{tok_use}' remaining quota in ledger via mark_quota_exhausted() after caption 403 quotaExceeded.")
                        elif any(k in dc_s for k in ("404", "videoNotFound", "forbidden", "Invalid video")) and isinstance(def_caps, list) and def_caps:
                            dead_vid = (def_caps.pop(0) or {}).get("video_id")
                            if def_caps:
                                with open(def_cap_file, "w") as dcf:
                                    json.dump(def_caps, dcf, indent=2)
                            else:
                                os.remove(def_cap_file)
                            logger.warning(f"🧹 Dropped stale/deleted video '{dead_vid}' from deferred_captions.json ({dc_s[:100]}).")
                        else:
                            logger.warning(f"Deferred caption flush notice: {dc_err}")

            # 0a-2. Every ~5 minutes (30 ticks), check if any queued Shorts can be uploaded & dispatch due social/poll packages
            if loop_tick % 30 == 1:
                try:
                    sh_up = upload_pending_shorts_from_queue(max_uploads=1)
                    if sh_up > 0:
                        from organize_social_packages import organize as sync_social_calendar
                        sync_social_calendar()
                except Exception as sh_loop_err:
                    logger.warning(f"Periodic Short queue check notice: {sh_loop_err}")

                try:
                    from social_dispatcher import dispatch_pending_releases
                    dispatch_pending_releases()
                except Exception as disp_err:
                    logger.warning(f"Periodic social/poll dispatch notice: {disp_err}")

            # 0a-2b. Periodic metadata chapter sync & daily digest markdown
            if loop_tick == 1 or loop_tick % 60 == 12:
                try:
                    ms_res = drain_pending_metadata_sync(max_updates=15)
                    if ms_res.get("updated", 0) > 0:
                        logger.info(f"🔄 [METADATA SYNC] Updated {ms_res['updated']} video(s); remaining={ms_res['remaining']}")
                except Exception as ms_err:
                    logger.warning(f"Metadata sync notice: {ms_err}")

            if loop_tick == 1 or loop_tick % 360 == 15:
                try:
                    write_daily_pipeline_digest(force=(loop_tick == 1))
                except Exception as dg_err:
                    logger.warning(f"Daily pipeline digest notice: {dg_err}")

            if loop_tick % 360 == 45:
                try:
                    clean_deleted_playlist_items(max_deletes=20)
                except Exception as pl_hyg_err:
                    logger.warning(f"Daily playlist hygiene notice: {pl_hyg_err}")

            # 0a-3. Every ~30 minutes (180 ticks), keep X OAuth 2.0 token fresh & run Safe-Max X + TikTok Growth Cycles
            if loop_tick % 180 == 5:
                try:
                    from twitter_publisher import get_valid_oauth2_access_token, is_x_auto_post_enabled
                    if is_x_auto_post_enabled():
                        get_valid_oauth2_access_token()
                except Exception:
                    pass

                try:
                    from twitter_publisher import is_x_auto_post_enabled
                    if is_x_auto_post_enabled():
                        from twitter_growth_daemon import run_x_engagement_cycle
                        cur_hr = datetime.now().hour
                        is_spotlight_window = (8 <= cur_hr <= 10) or (12 <= cur_hr <= 14) or (16 <= cur_hr <= 18) or (20 <= cur_hr <= 22)
                        x_res = run_x_engagement_cycle(
                            post_spotlight_if_due=is_spotlight_window,
                            max_likes=2,
                            max_follows=1,
                            max_replies=1,
                            max_reposts=1,
                        )
                        if isinstance(x_res, dict) and x_res.get("status") == "credits_depleted_backoff":
                            if (now_epoch - last_x_depleted_log_epoch) >= 43200.0:
                                logger.warning("🐦 [X GROWTH DAEMON v5.0] X API credits depleted (402 credits_depleted_backoff) — pausing X engagement logs for 12h.")
                                last_x_depleted_log_epoch = now_epoch
                            emit_deduped_health_alert(
                                "x_credits_depleted",
                                "X API Credits Depleted",
                                "X Growth Daemon paused (402 credits_depleted_backoff). Top up X API credits to resume.",
                                cooldown_hours=24.0,
                            )
                        else:
                            logger.info(f"🐦 [X GROWTH DAEMON v5.0] 30m Safe-Max engagement cycle: {x_res}")
                except Exception as x_err:
                    logger.warning(f"30m X growth daemon notice: {x_err}")

                try:
                    from youtube_studio_auditor import audit_recent_scheduled_packages_copyright
                    st_aud = audit_recent_scheduled_packages_copyright(only_unverified=True, max_videos=6, launch_if_closed=False)
                    cl_res = process_studio_copyright_claims(st_aud)
                    if st_aud.get("audited", 0) > 0:
                        logger.info(
                            f"🛡️ [STUDIO COPYRIGHT AUDITOR] Verified {st_aud.get('clean', 0)}/{st_aud.get('audited', 0)} "
                            f"scheduled/recent upload(s); active claims={len(st_aud.get('claimed') or [])} "
                            f"(action_queue={cl_res.get('total_claims', 0)})"
                        )
                except Exception as st_aud_err:
                    logger.warning(f"30m YouTube Studio copyright audit notice: {st_aud_err}")

                tiktok_published_now = False
                try:
                    tt_pub_cmd = (
                        "from tiktok_publisher import dispatch_due_tiktok_upcoming_shorts; "
                        "posts = dispatch_due_tiktok_upcoming_shorts(max_posts=1); "
                        "print({'posts': posts})"
                    )
                    proc_pub = subprocess.Popen(
                        [sys.executable, "-c", tt_pub_cmd],
                        cwd=BASE_DIR,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        start_new_session=True,
                    )
                    try:
                        tt_p_out, _ = proc_pub.communicate(timeout=240)
                        if tt_p_out and tt_p_out.strip():
                            last_ln = tt_p_out.strip().splitlines()[-1]
                            logger.info(f"🎵 [TIKTOK STUDIO v2.0] 2/day schedule check: {last_ln}")
                            if "'status': 'published'" in last_ln:
                                tiktok_published_now = True
                    except subprocess.TimeoutExpired:
                        import signal
                        try:
                            os.killpg(os.getpgid(proc_pub.pid), signal.SIGKILL)
                        except Exception:
                            proc_pub.kill()
                        logger.warning("⚠️ [TIKTOK STUDIO v2.0] Publish check timed out after 240s; killed cleanly.")
                except Exception as tt_p_err:
                    logger.warning(f"30m TikTok Studio publish notice: {tt_p_err}")

                if not tiktok_published_now:
                    try:
                        tt_reply_cmd = (
                            "from tiktok_growth_daemon import check_and_reply_tiktok_viewer_comments; "
                            "res = check_and_reply_tiktok_viewer_comments(headless=True); "
                            "print({'viewer_check': res})"
                        )
                        proc_rep = subprocess.Popen(
                            [sys.executable, "-c", tt_reply_cmd],
                            cwd=BASE_DIR,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            start_new_session=True,
                        )
                        try:
                            tt_r_out, _ = proc_rep.communicate(timeout=75)
                            if tt_r_out and tt_r_out.strip():
                                logger.info(f"💬 [TIKTOK VIEWER REPLIES] Studio inbox check: {tt_r_out.strip().splitlines()[-1]}")
                        except subprocess.TimeoutExpired:
                            import signal
                            try:
                                os.killpg(os.getpgid(proc_rep.pid), signal.SIGKILL)
                            except Exception:
                                proc_rep.kill()
                            logger.warning("⚠️ [TIKTOK VIEWER REPLIES] Studio inbox check timed out after 75s; killed cleanly.")
                    except Exception as tt_err:
                        logger.warning(f"TikTok viewer comment check notice: {tt_err}")

            # 0a-4. Every ~60 seconds (6 ticks), sync Voice Recordings & prune completed intro scripts
            if ENABLE_STUDIO_VOICE_INTROS_OUTROS and loop_tick % 6 == 1:
                try:
                    from voice_intro_outro_mixer import auto_ingest_new_voice_memo_files, sync_pending_intro_scripts
                    new_takes = auto_ingest_new_voice_memo_files()
                    if new_takes:
                        logger.info(f"🎙️ [VOICE MEMO AUTO-INGEST] Split & assigned {len(new_takes)} new voice intro takes!")
                    sync_pending_intro_scripts()
                except Exception as vs_err:
                    logger.warning(f"Periodic voice script sync notice: {vs_err}")

            # 0a-5. Run Pinned Comment / Poll / Shorts Cadence Sentinel on startup + every ~90 minutes (540 ticks)
            if loop_tick == 3 or loop_tick % 540 == 15:
                try:
                    from auto_comment_daemon import run_comment_check
                    run_comment_check()
                except Exception as ac_err:
                    logger.warning(f"Periodic comment/poll/binge-funnel daemon notice: {ac_err}")

                try:
                    from shorts_cadence_sentinel import auto_backfill_shorts_gaps
                    auto_backfill_shorts_gaps(min_buffer_days=7, max_renders=1)
                except Exception as sbf_err:
                    logger.warning(f"Periodic Shorts auto-backfill notice: {sbf_err}")

            # 0a-6. Every ~40 minutes (240 ticks), run Unified YouTube Studio Growth Sync (End Screens, Shorts Related Video, Comment Pins, Community Polls)
            if loop_tick % 240 == 45:
                try:
                    from youtube_studio_auditor import run_studio_growth_sync
                    run_studio_growth_sync(
                        max_endscreens=2,
                        max_related=2,
                        max_pins=2,
                        max_ab_tests=1,
                        max_playlists=1,
                        dispatch_community=True,
                        dry_run=False,
                        launch_if_closed=False,
                    )
                except Exception as rel_err:
                    logger.warning(f"Periodic Studio growth sync notice: {rel_err}")

            # =========================================================================
            # TIER 3 (LEFTOVER-QUOTA ONLY): Older Catalog Thumbnail Backfills & CTR/Playlist Retrofits
            # Strictly gated: ONLY runs when Tier 1 (pending_thumbnail_sync.json) is empty,
            # Tier 2 (staged_candidates) is empty, AND remaining daily quota >= 3,500 units!
            # =========================================================================
            legacy_backlog_file = os.path.join(QUEUE_DIR, "backlog_legacy_thumbnail_sync.json")
            has_tier1_pending = os.path.exists(pending_thumb_file)
            has_tier2_pending = (ready_staged_count > 0)
            _tier3_ledger = QuotaLedger()
            best_rem_quota = max(
                _tier3_ledger.data.get("tokens", {}).get("token.json", {}).get("remaining", 10000),
                _tier3_ledger.data.get("tokens", {}).get("token_secondary.json", {}).get("remaining", 10000),
                _tier3_ledger.data.get("tokens", {}).get("token_3.json", {}).get("remaining", 10000),
            )
            if not has_tier1_pending and not has_tier2_pending and best_rem_quota >= 3500:
                if os.path.exists(legacy_backlog_file) and (now_epoch - last_legacy_backlog_sync_epoch) >= 1800 and _read_queue_cooldown(".yt_thumb_cooldown.json") == 0:
                    last_legacy_backlog_sync_epoch = now_epoch
                    try:
                        logger.info(f"🌿 [TIER-3 LEFTOVER QUOTA] Active queues empty & {best_rem_quota} quota units remaining — syncing up to 2 legacy catalog thumbnails...")
                        _flush_thumbnail_sync_queue(legacy_backlog_file, max_thumb_uploads=2, queue_label="TIER-3 LEGACY BACKLOG")
                    except Exception as lbe:
                        logger.warning(f"Tier-3 legacy thumbnail backlog notice: {lbe}")

            if (loop_tick == 30 or loop_tick % 720 == 30) and best_rem_quota >= 1000 and (now_epoch - last_homepage_sync_epoch) >= (72.0 * 3600.0):
                last_homepage_sync_epoch = now_epoch
                try:
                    from analytics_optimizer import rotate_featured_channel_trailer, optimize_channel_playlists, sync_homepage_channel_sections
                    rotate_featured_channel_trailer()
                    optimize_channel_playlists()
                    sync_homepage_channel_sections()
                    tmp_hs = f"{homepage_state_file}.tmp.{os.getpid()}"
                    with open(tmp_hs, "w") as hsw:
                        json.dump({"last_run_epoch": now_epoch, "last_run_iso": datetime.now(timezone.utc).isoformat()}, hsw, indent=2)
                    os.replace(tmp_hs, homepage_state_file)
                except Exception as ao_err:
                    logger.warning(f"Periodic analytics & homepage shelves optimizer notice: {ao_err}")

            if loop_tick == 24 or loop_tick % 2160 == 24:
                try:
                    wd_res = run_periodic_health_watchdog()
                    if wd_res.get("issues") or wd_res.get("trimmed_logs"):
                        logger.info(f"🩺 [HEALTH WATCHDOG] issues={wd_res.get('issues')} trimmed={wd_res.get('trimmed_logs')}")
                except Exception as wd_err:
                    logger.warning(f"Periodic health watchdog notice: {wd_err}")

            if not has_tier1_pending and not has_tier2_pending and best_rem_quota >= 2000 and loop_tick % 720 == 15:
                try:
                    from ctr_watchdog import check_and_swap_underperforming_thumbnails
                    check_and_swap_underperforming_thumbnails(simulate=False, max_swaps=1)
                except Exception as ctr_err:
                    logger.warning(f"Periodic CTR A/B swapper notice: {ctr_err}")

            if (loop_tick == 12 or loop_tick % 720 == 90) and best_rem_quota >= 1500:
                try:
                    from analytics_optimizer import run_weekly_analytics_if_due
                    run_weekly_analytics_if_due(min_interval_hours=168.0)
                except Exception as wa_err:
                    logger.warning(f"Periodic weekly analytics refresh notice: {wa_err}")

            if loop_tick == 18 or loop_tick % 720 == 120:
                try:
                    import importlib.util as _imp_util
                    _ca_path = os.path.join(BASE_DIR, ".agents", "skills", "customizations-audit", "scripts", "audit_customizations.py")
                    if os.path.exists(_ca_path):
                        _ca_spec = _imp_util.spec_from_file_location("audit_customizations", _ca_path)
                        _ca_mod = _imp_util.module_from_spec(_ca_spec)
                        _ca_spec.loader.exec_module(_ca_mod)
                        _ca_res = _ca_mod.run_weekly_customizations_audit_if_due(base_dir=BASE_DIR, min_interval_hours=168.0)
                        if _ca_res.get("status") == "updated":
                            if not _ca_res.get("passed", True):
                                logger.warning(f"⚠️ [CUSTOMIZATIONS AUDIT] Weekly audit found issues: {_ca_res.get('issues')}")
                                send_macos_notification("Customizations Audit Notice", f"Found {len(_ca_res.get('issues', []))} issue(s) in .md/skills/hooks/MCP.")
                            elif _ca_res.get("antigravity_spec_updated"):
                                logger.info("🆕 [ANTIGRAVITY SPEC UPDATED] Builtin customization docs changed since last weekly audit — review updates.")
                                send_macos_notification("Customizations Audit Notice", "Antigravity customization spec updated — schedule a doc/hook review.")
                except Exception as ca_err:
                    logger.warning(f"Periodic customizations audit notice: {ca_err}")

            if loop_tick % 1440 == 180 and best_rem_quota >= 4000 and not has_tier1_pending:
                try:
                    from compilation_builder import auto_queue_peak_discovery_supercuts
                    sc_q = auto_queue_peak_discovery_supercuts(base_dir=BASE_DIR, max_supercuts=1, min_parts=4, dry_run=False)
                    if sc_q.get("queued"):
                        logger.info(f"🎬 [PEAK DISCOVERY SUPERCUT] Auto-queued winner series supercut: {sc_q['queued']}")
                except Exception as sc_auto_err:
                    logger.warning(f"Periodic Peak Discovery Supercut queue notice: {sc_auto_err}")

            # 1. Proactively detect and trigger download on hidden iCloud syncing stubs (.file.mp4.icloud)
            has_icloud_stubs = False
            for f in os.listdir(WATCH_DIR):
                if f.startswith(".") and f.endswith(".icloud"):
                    has_icloud_stubs = True
                    stub_path = os.path.join(WATCH_DIR, f)
                    target_name = f[1:-7]
                    logger.info(f"☁️ iCloud sync stub detected: {f} -> Triggering download for '{target_name}'...")
                    subprocess.run(["brctl", "download", stub_path], check=False)

            # 1a-0. Flatten any user-created series subfolders inside WATCH_DIR (e.g., 'CoD MW4 Multiplayer/' or 'AFK/')
            # before deduplication so re-dropped folders of recordings are also 100% deduplicated.
            for sub_entry in sorted(os.listdir(WATCH_DIR)):
                if sub_entry.startswith(".") or sub_entry == "keyframes":
                    continue
                sub_dir_p = os.path.join(WATCH_DIR, sub_entry)
                if os.path.isdir(sub_dir_p):
                    prefix_slug = re.sub(r"[^A-Za-z0-9]+", "_", sub_entry).strip("_")
                    for sf_name in sorted(os.listdir(sub_dir_p)):
                        if sf_name.startswith(".") and sf_name.endswith(".icloud"):
                            subprocess.run(["brctl", "download", os.path.join(sub_dir_p, sf_name)], check=False)
                            has_icloud_stubs = True
                            continue
                        if sf_name.startswith("."):
                            continue
                        if sf_name.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
                            src_sf = os.path.join(sub_dir_p, sf_name)
                            if sf_name.lower().startswith("screenrecording_") or prefix_slug.lower() in sf_name.lower():
                                dst_sf_name = sf_name
                            else:
                                dst_sf_name = f"{prefix_slug}_{sf_name}"
                            dst_sf = os.path.join(WATCH_DIR, dst_sf_name)
                            try:
                                shutil.move(src_sf, dst_sf)
                                logger.info(f"📂 Flattened subfolder video '{sub_entry}/{sf_name}' -> '{dst_sf_name}'")
                            except Exception as mv_e:
                                logger.warning(f"Subfolder flatten notice: {mv_e}")
                    try:
                        rem_files = [x for x in os.listdir(sub_dir_p) if x != ".DS_Store"]
                        if not rem_files:
                            shutil.rmtree(sub_dir_p, ignore_errors=True)
                    except Exception:
                        pass

            # 1a. Auto-clean AirDrop / iCloud duplicate copies ('filename 2.mov', 'filename 2.MP4') AND re-dropped recordings
            #     that already exist in processed/split_originals/, processed/spliced_segments/, .smart_edited_registry.json,
            #     or logs/.processed_source_recordings.json (including single-episode AFK recordings renamed to 'AFK part X.MP4').
            known_processed_files = {}
            known_processed_stems = {}
            afk_ep_lookup = {}
            for sub_proc in ("split_originals", "spliced_segments"):
                sp_dir = os.path.join(PROCESSED_BASE, sub_proc)
                if os.path.exists(sp_dir):
                    for sp_f in os.listdir(sp_dir):
                        sp_p = os.path.join(sp_dir, sp_f)
                        try:
                            if os.path.isfile(sp_p):
                                f_sz = os.path.getsize(sp_p)
                                known_processed_files[sp_f.lower()] = f_sz
                                st_k = re.sub(r"_(?:split_pt\d+|spliced).*$", "", os.path.splitext(sp_f)[0], flags=re.I).lower()
                                known_processed_stems[st_k] = {"size": f_sz, "source": f"processed/{sub_proc}/{sp_f}"}
                        except OSError:
                            pass
            smart_reg_p = os.path.join(LOGS_DIR, ".smart_edited_registry.json")
            if os.path.exists(smart_reg_p):
                try:
                    with open(smart_reg_p, "r") as f_sr:
                        sr_data = json.load(f_sr)
                    for sr_k, sr_v in (sr_data or {}).items():
                        base_k = os.path.basename(sr_k).lower()
                        sz_val = int(sr_v.get("orig_size") or sr_v.get("size") or 0) if isinstance(sr_v, dict) else 0
                        known_processed_files[base_k] = max(known_processed_files.get(base_k, 0), sz_val)
                        st_k = re.sub(r"_(?:split_pt\d+|spliced).*$", "", os.path.splitext(base_k)[0], flags=re.I).lower()
                        if st_k not in known_processed_stems:
                            known_processed_stems[st_k] = {"size": sz_val, "source": ".smart_edited_registry.json"}
                except Exception:
                    pass
            src_reg_p = os.path.join(LOGS_DIR, ".processed_source_recordings.json")
            if os.path.exists(src_reg_p):
                try:
                    with open(src_reg_p, "r") as f_psr:
                        psr_data = json.load(f_psr) or {}
                    for st_k, st_info in (psr_data.get("stems") or {}).items():
                        known_processed_stems[st_k.lower()] = st_info
                    for sr_stem, ep_lbl in (psr_data.get("afk_episode_map") or {}).items():
                        afk_ep_lookup[sr_stem.lower()] = ep_lbl
                except Exception:
                    pass

            for f in sorted(os.listdir(WATCH_DIR)):
                if f.startswith(".") or not f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
                    continue
                dup_p = os.path.join(WATCH_DIR, f)
                if not os.path.isfile(dup_p):
                    continue
                try:
                    st_dup = os.stat(dup_p)
                    is_dataless_dup = (st_dup.st_blocks == 0 and "Mobile Documents" in os.path.abspath(dup_p))
                    f_size = st_dup.st_size
                except OSError:
                    continue
                if f_size <= 50000 and not is_dataless_dup:
                    continue

                m_dup = re.match(r"^(.+?)(?:\s+[23]|\s+\(\d+\)|\s+copy)(\.[a-zA-Z0-9]+)$", f, flags=re.I)
                canon_name = f"{m_dup.group(1)}{m_dup.group(2)}" if m_dup else f
                if m_dup and not is_dataless_dup:
                    orig_p = os.path.join(WATCH_DIR, canon_name)
                    if os.path.exists(orig_p) and os.path.isfile(orig_p):
                        try:
                            if abs(os.path.getsize(orig_p) - f_size) <= 4096:
                                logger.info(f"🧹 Removing byte-identical AirDrop/iCloud duplicate copy: '{f}' (matches '{canon_name}')")
                                os.remove(dup_p)
                                continue
                        except OSError:
                            pass

                # Check if canonical stem or exact file was already processed in split_originals / spliced_segments / processed_source_recordings
                is_amb_drop = any(k in f.lower() for k in ("ambien", "ambian", "soundscape", "timelapse", "day_to_night", "day-to-night"))
                if (not is_amb_drop) and "_split_pt" not in f.lower() and not f.lower().startswith("spliced_"):
                    raw_stem = os.path.splitext(canon_name)[0]
                    m_sr = re.search(r"(ScreenRecording_\d{2}-\d{2}-\d{4}\s+\d{2}-\d{2}-\d{2}(?:_\d+)?)", raw_stem, flags=re.I)
                    canon_stem_key = (m_sr.group(1) if m_sr else raw_stem).lower()

                    matched_stem_info = known_processed_stems.get(canon_stem_key)
                    matched_hist_size = known_processed_files.get(canon_name.lower()) or known_processed_files.get(f.lower())
                    if not matched_hist_size and matched_stem_info:
                        matched_hist_size = int(matched_stem_info.get("size") or 0)

                    # Deterministic match if either:
                    # (a) Exact ScreenRecording hardware timestamp or UUID stem is in known_processed_stems (works even while iCloud dataless!), OR
                    # (b) File size matches within 1% once downloaded
                    is_stem_duplicate = bool(
                        matched_stem_info and (
                            canon_stem_key.startswith("screenrecording_")
                            or re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{2}-\d{2}-\d{2}$", canon_stem_key)
                            or re.match(r"^\d{8,}-[0-9a-f-]{10,}$", canon_stem_key)
                        )
                    )
                    is_size_duplicate = bool(
                        not is_dataless_dup
                        and matched_hist_size
                        and abs(matched_hist_size - f_size) <= max(1024 * 1024, int(matched_hist_size * 0.01))
                    )

                    if is_stem_duplicate or is_size_duplicate:
                        skip_dir = os.path.join(PROCESSED_BASE, "duplicates_skipped")
                        os.makedirs(skip_dir, exist_ok=True)
                        skip_dst = os.path.join(skip_dir, f)
                        ep_note = afk_ep_lookup.get(canon_stem_key) or (matched_stem_info or {}).get("episode") or (matched_stem_info or {}).get("source") or canon_name
                        try:
                            shutil.move(dup_p, skip_dst)
                            logger.info(
                                f"🧹 [AUTO-DEDUPLICATOR] Skipped redundant recording '{f}' ({f_size / (1024*1024):.1f} MB) — "
                                f"already processed ({ep_note})! Safely archived to processed/duplicates_skipped/."
                            )
                            continue
                        except OSError:
                            pass

            candidates = []
            for f in os.listdir(WATCH_DIR):
                if f.startswith(".") or f == "keyframes":
                    continue
                if f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
                    candidates.append(f)

            def _ingest_priority_key(fname):
                f_low = (fname or "").lower()
                if is_priority_launch_game(fname):
                    return (0, get_file_chronological_key(fname))
                if datetime.now().strftime("%Y-%m-%d") >= "2026-11-19":
                    is_non_gta_known = (
                        f_low.startswith("screenrecording_")
                        or any(k in f_low for k in ("_dmz", "_mp", "clicky", "plinkidle", "shred", "afk", "witcher", "crimson", "it_takes_two"))
                    )
                    if not is_non_gta_known:
                        m_dt = re.search(r"(\d{4}-\d{2}-\d{2})", fname)
                        rec_d = m_dt.group(1) if m_dt else ""
                        if not rec_d:
                            try:
                                st_p = os.stat(os.path.join(WATCH_DIR, fname))
                                rec_d = datetime.fromtimestamp(getattr(st_p, "st_birthtime", st_p.st_mtime)).strftime("%Y-%m-%d")
                            except Exception:
                                rec_d = ""
                        if rec_d >= "2026-11-19":
                            return (0, get_file_chronological_key(fname))
                return (1, get_file_chronological_key(fname))

            has_priority_icloud_stub = any(
                f_ic.startswith(".") and f_ic.endswith(".icloud")
                and (is_priority_launch_game(f_ic) or "2026-11-19" in f_ic)
                for f_ic in os.listdir(WATCH_DIR)
            )

            # Sort Launch-Priority GTA VI recordings #1, then chronologically by hardware recording time
            candidates.sort(key=_ingest_priority_key)

            # Check stabilization per file and per (is_mobile, calendar_day) so fully-downloaded earlier days
            # (e.g. NOV 2, NOV 3, and NOV 4 PlinkIdle) are NEVER blocked by a later mobile file still downloading from iCloud!
            stable_candidates = []
            incomplete_days = set()
            if has_icloud_stubs:
                incomplete_days.add(("ALL", "ALL"))

            for filename in candidates:
                filepath = os.path.join(WATCH_DIR, filename)
                is_mob_cand = filename.lower().startswith("screenrecording_") or "afk" in filename.lower()
                is_pri_cand = (_ingest_priority_key(filename)[0] == 0)
                try:
                    st = os.stat(filepath)
                    current_size = st.st_size
                    b_day = datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime)).strftime("%Y-%m-%d")
                except OSError:
                    incomplete_days.add(("ALL", "ALL"))
                    continue

                if st.st_blocks == 0 and "Mobile Documents" in os.path.abspath(filepath):
                    logger.info(f"☁️ File {filename} is dataless (downloading from iCloud, blocks: 0). Requesting download...")
                    subprocess.run(["brctl", "download", filepath], check=False)
                    file_size_history[filepath] = (current_size, 0)
                    incomplete_days.add((is_mob_cand, b_day))
                    continue

                # Quarantine accidental < 5 MB OBS start/stop stub files once fully downloaded from iCloud
                if st.st_blocks > 0 and 0 < current_size < 5 * 1024 * 1024:
                    prev_sz, chk_cnt = file_size_history.get(filepath, (0, 0))
                    if current_size == prev_sz and chk_cnt >= 1:
                        stub_dir = os.path.join(PROCESSED_BASE, "tiny_stubs_skipped")
                        os.makedirs(stub_dir, exist_ok=True)
                        try:
                            shutil.move(filepath, os.path.join(stub_dir, filename))
                            logger.info(
                                f"🧹 [ACCIDENTAL STUB GUARD] Quarantined tiny recording stub '{filename}' "
                                f"({current_size / 1024:.1f} KB < 5 MB) to processed/tiny_stubs_skipped/."
                            )
                        except OSError:
                            pass
                        continue

                prev_size, check_count = file_size_history.get(filepath, (0, 0))
                if current_size > 50000 and current_size == prev_size:
                    new_count = check_count + 1
                    file_size_history[filepath] = (current_size, new_count)
                    if new_count >= 2:
                        if is_pri_cand and not has_priority_icloud_stub:
                            stable_candidates.append(filename)
                        elif ("ALL", "ALL") not in incomplete_days and (is_mob_cand, b_day) not in incomplete_days:
                            stable_candidates.append(filename)
                    else:
                        incomplete_days.add((is_mob_cand, b_day))
                else:
                    file_size_history[filepath] = (current_size, 1)
                    incomplete_days.add((is_mob_cand, b_day))

            # Filter out any candidate whose series-lane day (or an earlier day in the same lane) is still incomplete
            ready_candidates = []
            for filename in stable_candidates:
                blocked_by = _has_quarantined_earlier_split(filename)
                if blocked_by:
                    logger.warning(f"⏸️ [SPLIT ORDER GUARD] Holding '{filename}' because earlier split '{blocked_by}' is in quarantine.")
                    continue
                filepath = os.path.join(WATCH_DIR, filename)
                is_mob_cand = filename.lower().startswith("screenrecording_") or "afk" in filename.lower()
                is_pri_cand = (_ingest_priority_key(filename)[0] == 0)
                try:
                    st = os.stat(filepath)
                    b_day = datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime)).strftime("%Y-%m-%d")
                    if is_pri_cand and not has_priority_icloud_stub:
                        ready_candidates.append(filename)
                    elif ("ALL", "ALL") not in incomplete_days and not any(
                        m_lane == is_mob_cand and d <= b_day for (m_lane, d) in incomplete_days if m_lane != "ALL"
                    ):
                        ready_candidates.append(filename)
                except OSError:
                    continue

            if ready_candidates:
                # 1b. Run dynamic series auto-splicer & intelligent marathon splitter on ready days
                try:
                    from video_editor import auto_splice_contiguous_sessions, auto_split_oversized_episodes
                    spliced_new = auto_splice_contiguous_sessions(WATCH_DIR, PROCESSED_BASE, logger=logger)
                    split_new = auto_split_oversized_episodes(WATCH_DIR, PROCESSED_BASE, logger=logger)
                    changed_files = (spliced_new or []) + (split_new or [])
                    if changed_files:
                        # Refresh candidate list after splicing/splitting and mark newly created outputs as stable
                        all_after = [
                            f for f in os.listdir(WATCH_DIR)
                            if not f.startswith(".") and f != "keyframes" and f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm"))
                        ]
                        all_after.sort(key=_ingest_priority_key)
                        for ch_p in changed_files:
                            if os.path.exists(ch_p):
                                file_size_history[ch_p] = (os.path.getsize(ch_p), 2)
                        ready_candidates = []
                        for f_a in all_after:
                            if _has_quarantined_earlier_split(f_a):
                                continue
                            p_a = os.path.join(WATCH_DIR, f_a)
                            is_mob_a = f_a.lower().startswith("screenrecording_") or "afk" in f_a.lower()
                            is_pri_a = (_ingest_priority_key(f_a)[0] == 0)
                            try:
                                st_a = os.stat(p_a)
                                b_day_a = datetime.fromtimestamp(getattr(st_a, "st_birthtime", st_a.st_mtime)).strftime("%Y-%m-%d")
                                if st_a.st_blocks > 0:
                                    if is_pri_a and not has_priority_icloud_stub:
                                        ready_candidates.append(f_a)
                                    elif ("ALL", "ALL") not in incomplete_days and not any(
                                        m_lane == is_mob_a and d <= b_day_a for (m_lane, d) in incomplete_days if m_lane != "ALL"
                                    ):
                                        ready_candidates.append(f_a)
                            except OSError:
                                continue
                except Exception as sp_err:
                    logger.warning(f"Session auto-splice/split notice: {sp_err}")

                # Process strictly the earliest chronological ready candidate first
                if ready_candidates:
                    filename = ready_candidates[0]
                    filepath = os.path.join(WATCH_DIR, filename)
                    current_size = os.path.getsize(filepath)
                    logger.info(f"⚡ Stable video detected ({current_size / (1024*1024):.1f} MB): {filename}")
                    write_heartbeat(status=f"PROCESSING: {filename}", current_file=filename)

                    try:
                        with open(filepath, "rb") as f_test:
                            _ = f_test.read(1024)
                        success = process_video_file(filepath)
                        if success:
                            write_heartbeat(status="IDLE", last_success=filename)
                            file_failure_counts.pop(filepath, None)
                        else:
                            write_heartbeat(status="IDLE")
                        if filepath in file_size_history:
                            del file_size_history[filepath]
                    except Exception as pe:
                        logger.error(f"Error during processing of {filename}: {pe}", exc_info=True)
                        fail_cnt = int(file_failure_counts.get(filepath, 0)) + 1
                        file_failure_counts[filepath] = fail_cnt
                        if fail_cnt >= 2 and os.path.exists(filepath):
                            q_fail_dir = os.path.join(BASE_DIR, "quarantine", "failed_processing")
                            os.makedirs(q_fail_dir, exist_ok=True)
                            q_fail_dest = os.path.join(q_fail_dir, filename)
                            try:
                                shutil.move(filepath, q_fail_dest)
                                logger.error(
                                    f"🛑 [CIRCUIT BREAKER] Quarantined '{filename}' to '{q_fail_dest}' "
                                    f"after {fail_cnt} consecutive failures: {pe}"
                                )
                                emit_deduped_health_alert(
                                    f"quarantine_failed_{filename}",
                                    "Watcher Circuit Breaker",
                                    f"Quarantined {filename} after {fail_cnt} consecutive failures.",
                                    cooldown_hours=24.0,
                                )
                            except Exception as qmv_err:
                                logger.error(f"Circuit breaker quarantine move failed for {filename}: {qmv_err}")
                            file_failure_counts.pop(filepath, None)
                            file_size_history.pop(filepath, None)
                        else:
                            emit_deduped_health_alert(
                                f"processing_err_{filename}",
                                "Watcher Processing Error",
                                f"Failed to process {filename} (attempt {fail_cnt}/2): {str(pe)[:120]}",
                                cooldown_hours=1.0,
                            )
                            file_size_history[filepath] = (current_size, 0)

            # Cleanup deleted files from history
            for track_p in list(file_size_history.keys()):
                if not os.path.exists(track_p):
                    del file_size_history[track_p]

        except Exception as loop_err:
            logger.error(f"Watcher loop error: {loop_err}", exc_info=True)
            write_heartbeat(status="ERROR", details={"error": str(loop_err)})

        time.sleep(10)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        arg = sys.argv[1].lower()
        if arg in ["--install-service", "--install-daemon", "install"]:
            install_launchd_service()
            sys.exit(0)
        elif arg in ["--uninstall-service", "--uninstall-daemon", "uninstall"]:
            uninstall_launchd_service()
            sys.exit(0)
        elif arg in ["--status", "status"]:
            print_status()
            sys.exit(0)
        elif arg in ["--help", "-h"]:
            print("The Silent Game Archive — Autonomous Folder Watcher")
            print("Usage:")
            print("  python3 video_folder_watcher.py                # Run daemon in current terminal")
            print("  python3 video_folder_watcher.py --status       # Check live daemon health & quota")
            print("  python3 video_folder_watcher.py --install-service   # Install & start as macOS LaunchAgent")
            print("  python3 video_folder_watcher.py --uninstall-service # Stop & remove macOS LaunchAgent")
            sys.exit(0)

    run_watcher_loop()
