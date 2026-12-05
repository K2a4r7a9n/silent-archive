#!/usr/bin/env python3
import os
import sys
import json
import shutil
import time
import socket
import google_auth_oauthlib.flow
import googleapiclient.discovery
import googleapiclient.errors
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.http import MediaFileUpload

CLIENT_SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.json")
TOKEN_SECONDARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token_secondary.json")
CANARY_STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", ".canary_mode.json")
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl"
]

CORE_PILLAR_SERIES_KEYWORDS = (
    "grand theft auto",
    "gta vi",
    "gta 6",
    "afk journey",
    "witcher",
    "cyberpunk",
    "crimson desert",
    "spider-man",
    "poppy playtime",
    "little nightmares",
    "hell is us",
    "it takes two",
    "stray",
    "dying light",
    "assassin's creed",
    "outer worlds",
    "atomfall",
    "pacific drive",
    "call of duty",
    "modern warfare",
)


def is_core_pillar_game(game_title: str) -> bool:
    """
    Returns True for core channel pillars whose uploads should notify subscribers,
    and False for one-off/casual indie games so off-pillar uploads don't suppress subscriber CTR.
    """
    low = str(game_title or "").strip().lower()
    return any(kw in low for kw in CORE_PILLAR_SERIES_KEYWORDS)


def arm_canary_mode(count: int = 1, reason: str = "post-edit verification") -> dict:
    """Arms private-draft-only Canary mode for the next `count` YouTube upload(s)."""
    from datetime import datetime, timezone
    payload = {
        "remaining_draft_uploads": max(0, int(count)),
        "reason": str(reason or "post-edit verification"),
        "armed_at": datetime.now(timezone.utc).isoformat(),
    }
    os.makedirs(os.path.dirname(CANARY_STATE_PATH), exist_ok=True)
    tmp_p = f"{CANARY_STATE_PATH}.tmp.{os.getpid()}"
    with open(tmp_p, "w", encoding="utf-8") as cf:
        json.dump(payload, cf, indent=2)
    os.replace(tmp_p, CANARY_STATE_PATH)
    return payload


def is_canary_draft_active():
    """Returns `(True, reason)` if UPLOAD_MODE=private_draft or Canary slots remain."""
    if os.environ.get("UPLOAD_MODE", "").strip().lower() == "private_draft":
        return True, "UPLOAD_MODE=private_draft"
    if os.path.exists(CANARY_STATE_PATH):
        try:
            with open(CANARY_STATE_PATH, "r", encoding="utf-8") as cf:
                data = json.load(cf) or {}
            rem = int(data.get("remaining_draft_uploads", 0) or 0)
            if rem > 0:
                return True, str(data.get("reason") or f"canary slots remaining: {rem}")
        except Exception:
            pass
    return False, ""


def consume_canary_draft_slot() -> int:
    """Decrements `remaining_draft_uploads` atomically and removes file when 0."""
    if not os.path.exists(CANARY_STATE_PATH):
        return 0
    try:
        with open(CANARY_STATE_PATH, "r", encoding="utf-8") as cf:
            data = json.load(cf) or {}
        rem = max(0, int(data.get("remaining_draft_uploads", 0) or 0) - 1)
        if rem <= 0:
            os.remove(CANARY_STATE_PATH)
            return 0
        data["remaining_draft_uploads"] = rem
        tmp_p = f"{CANARY_STATE_PATH}.tmp.{os.getpid()}"
        with open(tmp_p, "w", encoding="utf-8") as cf:
            json.dump(data, cf, indent=2)
        os.replace(tmp_p, CANARY_STATE_PATH)
        return rem
    except Exception:
        return 0


def save_oauth_token_atomic(token_path: str, creds) -> bool:
    """
    Atomically persists refreshed Google OAuth credentials under an exclusive `fcntl.flock`
    file lock so concurrent daemons never corrupt iCloud-synced token files or drop refresh_token.
    """
    if not token_path or creds is None:
        return False
    import fcntl
    lock_path = f"{token_path}.lock"
    tmp_path = f"{token_path}.tmp.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(token_path)), exist_ok=True)
        with open(lock_path, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                existing_rt = None
                if os.path.exists(token_path):
                    try:
                        prev_d = json.load(open(token_path, "r", encoding="utf-8"))
                        if isinstance(prev_d, dict):
                            existing_rt = prev_d.get("refresh_token")
                    except Exception:
                        pass
                tok_dict = json.loads(creds.to_json())
                if not tok_dict.get("refresh_token") and existing_rt:
                    tok_dict["refresh_token"] = existing_rt
                with open(tmp_path, "w", encoding="utf-8") as tf:
                    json.dump(tok_dict, tf)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp_path, token_path)
                return True
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return False


def get_authenticated_service(token_path=None):
    tokens_to_try = [token_path] if token_path else [TOKEN_FILE, TOKEN_SECONDARY]
    for t_path in tokens_to_try:
        if not t_path or not os.path.exists(t_path):
            continue
        try:
            creds = Credentials.from_authorized_user_file(t_path)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                save_oauth_token_atomic(t_path, creds)
            if creds and creds.valid:
                svc = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                return svc
        except Exception as e:
            continue
    creds = None
        
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CLIENT_SECRETS_FILE):
                print(f"Error: {CLIENT_SECRETS_FILE} not found!")
                print("Please create client_secret.json or run oauth_setup.py to initiate auth.")
                return None
            flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
                CLIENT_SECRETS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        save_oauth_token_atomic(token_path or TOKEN_FILE, creds)
            
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def get_authorization_url():
    if not os.path.exists(CLIENT_SECRETS_FILE):
        return None
    flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
        CLIENT_SECRETS_FILE, SCOPES, redirect_uri="urn:ietf:wg:oauth:2.0:oob")
    auth_url, _ = flow.authorization_url(prompt="consent")
    return auth_url

SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"


def sanitize_youtube_title(title: str, max_chars: int = 100) -> str:
    """
    Enforces YouTube Data API v3 snippet.title invariants:
    - 0% forbidden terms ('walkthrough', 'walk-through', 'walkthru').
    - 0 angle brackets ('<', '>') or ASCII control characters.
    - Clean <= 100 character cap on whole-word boundaries.
    """
    import re
    s = str(title or "").strip()
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s)
    s = s.replace("->", "→").replace("<-", "←").replace("<", "(").replace(">", ")")
    s = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", s)
    s = re.sub(r"(?i)\bwalkthrus?\b", "Playthrough", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= max_chars:
        return s
    if " | " in s:
        head, tail = s.rsplit(" | ", 1)
        budget = max_chars - len(tail) - 3
        if budget >= 24:
            cut_h = head[:budget].rsplit(" ", 1)[0].rstrip(" -:|•,&")
            cand = f"{cut_h} | {tail}"
            if len(cand) <= max_chars:
                return cand
    return s[:max_chars].rsplit(" ", 1)[0].rstrip(" -:|•,&")


def _compact_chapter_line(line: str, max_line_chars: int = 74) -> str:
    """Compacts verbose chapter descriptions while preserving 100% of clickable MM:SS timestamps."""
    import re
    m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*([-–—:])\s*(.+)$", line.strip())
    if not m:
        return line
    ts, sep, body = m.group(1), m.group(2), m.group(3).strip()
    # Strip bracketed category tag e.g. '[Open World Drive]: ' when compacting
    body = re.sub(r"^\[[^\]]+\]:?\s*", "", body).strip()
    if len(body) > max_line_chars:
        if " - " in body:
            lhs, rhs = body.split(" - ", 1)
            rem = max_line_chars - len(lhs) - 3
            if rem >= 14:
                rhs_cut = rhs[:rem].rsplit(" ", 1)[0].rstrip(" ,;:-")
                body = f"{lhs.strip()} - {rhs_cut}"
            else:
                body = lhs[:max_line_chars].rsplit(" ", 1)[0].rstrip(" ,;:-")
        else:
            body = body[:max_line_chars].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{ts} - {body}"


def sanitize_youtube_description(description: str, max_bytes: int = 4750) -> str:
    """
    Enforces YouTube Data API v3 snippet.description invariants (prevents HttpError 400 invalidDescription):
    - 0% forbidden terms ('walkthrough', 'walk-through', 'walkthru').
    - 0 literal '<' or '>' angle brackets (forbidden by YouTube API v3).
    - 0 invalid ASCII control characters.
    - Strictly <= `max_bytes` UTF-8 bytes (hard YouTube limit is 5,000 UTF-8 bytes),
      smartly compacting verbose chapter clauses first so all timestamps, playlist URLs,
      and hashtags remain intact.
    """
    import re
    s = str(description or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s)
    s = s.replace("->", "→").replace("<-", "←").replace(">>", "⏩").replace("<<", "⏪")
    s = s.replace("<", "(").replace(">", ")")
    s = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", s)
    s = re.sub(r"(?i)\bwalkthrus?\b", "Playthrough", s)
    s = re.sub(r"\n{4,}", "\n\n\n", s).strip()

    if len(s.encode("utf-8")) <= max_bytes:
        return s

    # Pass 1: Compact verbose chapter lines (strip '[Category]:' & cap per-chapter sub-clause length)
    for max_ch_len in (72, 54, 42):
        compacted_lines = [_compact_chapter_line(ln, max_line_chars=max_ch_len) for ln in s.split("\n")]
        cand = "\n".join(compacted_lines).strip()
        if len(cand.encode("utf-8")) <= max_bytes:
            return cand
    s = cand

    # Pass 2: Drop non-essential middle bullet blocks before CHAPTERS while keeping lead paragraph + CHAPTERS + links/hashtags
    lines = s.split("\n")
    ch_idx = next((i for i, ln in enumerate(lines) if "CHAPTERS" in ln.upper() or re.match(r"^0?0:00\s*[-–]", ln.strip())), -1)
    if ch_idx > 2:
        lead = lines[:2]
        tail = lines[ch_idx:]
        cand2 = ("\n".join(lead).strip() + "\n\n" + "\n".join(tail).strip()).strip()
        if len(cand2.encode("utf-8")) <= max_bytes:
            return cand2
        s = cand2

    # Pass 3: UTF-8 safe byte slice preserving whole lines and trailing hashtags/links if possible
    raw_b = s.encode("utf-8")[:max_bytes]
    safe_s = raw_b.decode("utf-8", errors="ignore")
    if "\n" in safe_s:
        safe_s = safe_s.rsplit("\n", 1)[0].strip()
    return safe_s


def sanitize_youtube_tags(tags: list, max_total_chars: int = 460) -> list:
    """Sanitizes YouTube tags (0 forbidden terms, 0 '<'/'>', deduplicated, <= 460 total chars)."""
    import re
    out = []
    seen = set()
    used_chars = 0
    for raw_t in (tags or []):
        t = str(raw_t or "").strip()
        t = re.sub(r"[\x00-\x1f\x7f<>]", "", t)
        t = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", t)
        t = re.sub(r"(?i)\bwalkthrus?\b", "Playthrough", t)
        t = re.sub(r"\s+", " ", t).strip()
        if not t or len(t) > 95 or t.lower() in seen:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if used_chars + cost > max_total_chars:
            continue
        seen.add(t.lower())
        out.append(t)
        used_chars += cost
    return out


def is_non_retryable_youtube_upload_error(err_str: str) -> bool:
    """
    Returns True for deterministic 4xx metadata/auth/quota errors on `videos.insert` that MUST NEVER
    be retried 10x as transient network interrupts (which otherwise burns daily Video Uploads quota!).
    """
    s = str(err_str or "")
    fatal_markers = (
        "Quota exceeded for quota metric 'Video Uploads'",
        "quotaExceeded",
        "uploadLimitExceeded",
        "invalidDescription",
        "invalidTitle",
        "invalidTags",
        "invalidCategoryId",
        "invalidPublishAt",
        "invalidVideoMetadata",
        "forbidden",
        "unauthorized",
        "youtubeSignupRequired",
    )
    if any(m in s for m in fatal_markers):
        return True
    if "HttpError 400" in s or "HttpError 401" in s or "HttpError 403" in s:
        return True
    return False

def verify_target_channel(service, expected_channel_id=None, expected_label=None):
    """
    STRICT SAFETY LOCK:
    Verifies that the authenticated YouTube API service matches the intended
    channel (`The Silent Game Archive`, `The Silent Ambience Archive`, or
    `The Silent Mobile Archive`) before any upload or mutation runs.
    """
    target_cid = str(expected_channel_id or SILENT_ARCHIVE_CHANNEL_ID).strip()
    target_lbl = str(expected_label or "The Silent Game Archive").strip()

    res = service.channels().list(mine=True, part="id,snippet").execute()
    items = res.get("items", [])
    if not items:
        raise RuntimeError("CRITICAL ERROR: No YouTube channel found for authenticated token!")

    ch_id = items[0]["id"]
    ch_title = items[0]["snippet"]["title"]

    if ch_id != target_cid:
        raise RuntimeError(
            f"CRITICAL CHANNEL SAFETY LOCK TRIGGERED:\n"
            f"Authenticated account is '{ch_title}' ({ch_id})!\n"
            f"Expected '{target_lbl}' ({target_cid}).\n"
            f"Aborting upload immediately to prevent accidental wrong-channel posting."
        )
    print(f"🔒 [SAFETY LOCK VERIFIED] Target Channel: '{ch_title}' ({ch_id})", flush=True)

def is_schedule_imminent(publish_iso, threshold_minutes: int = 90) -> bool:
    """Returns True if publish_iso is missing or within threshold_minutes of now (past-due or about to go live)."""
    if not publish_iso:
        return True
    try:
        from datetime import datetime, timezone, timedelta
        pub_dt = datetime.fromisoformat(str(publish_iso).replace("Z", "+00:00"))
        return pub_dt <= datetime.now(timezone.utc) + timedelta(minutes=threshold_minutes)
    except Exception:
        return True


def sort_pending_thumbnail_sync_items(items: list) -> list:
    """Orders sync queue items with immediate/public unlocks first, then earliest scheduled publishAt."""
    def _sort_key(item):
        upd = item.get("update_status") or {}
        prio = 0 if upd.get("privacyStatus") == "public" else 1
        sched = upd.get("publishAt") or item.get("scheduled_publish_at") or "9999-12-31T23:59:59Z"
        return (prio, str(sched))
    return sorted(items, key=_sort_key)


def upsert_pending_thumbnail_sync(new_entry, base_dir=None):
    """
    Safely inserts or updates an entry in upload_queue/pending_thumbnail_sync.json
    WITHOUT ever wiping out an existing entry's update_status, update_title, or update_description.
    Maintains chronological priority order (public/imminent releases first).
    """
    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    q_dir = os.path.join(bdir, "upload_queue")
    os.makedirs(q_dir, exist_ok=True)
    pt_file = os.path.join(q_dir, "pending_thumbnail_sync.json")
    pt_items = []
    if os.path.exists(pt_file):
        try:
            with open(pt_file, "r") as f_pt:
                pt_items = json.load(f_pt)
        except Exception:
            pt_items = []

    vid = new_entry.get("video_id") or new_entry.get("id")
    if new_entry.get("thumbnail_path") and not new_entry.get("master_path"):
        new_entry["master_path"] = new_entry["thumbnail_path"]

    merged = dict(new_entry)
    filtered = []
    for item in pt_items:
        item_vid = item.get("video_id") or item.get("id")
        if vid and item_vid == vid and item.get("action") == new_entry.get("action"):
            # Preserve existing fields if not explicitly overridden
            for k_pres in (
                "update_status",
                "update_title",
                "update_description",
                "master_path",
                "title",
                "thumb_already_set",
                "scheduled_publish_at",
                "publish_at_disarmed",
            ):
                if k_pres in item and k_pres not in merged:
                    merged[k_pres] = item[k_pres]
        else:
            filtered.append(item)

    filtered.append(merged)
    ordered = sort_pending_thumbnail_sync_items(filtered)
    payload = json.dumps(ordered, indent=2)
    with open(pt_file, "w") as f_pt_w:
        f_pt_w.write(payload)


def upload_video(service, video_path, metadata, thumbnail_path, publish_iso):
    # Enforce strict target channel verification (defaults fail-closed to main channel)
    verify_target_channel(
        service,
        expected_channel_id=metadata.get("target_channel_id") or SILENT_ARCHIVE_CHANNEL_ID,
        expected_label=metadata.get("target_channel_name") or "The Silent Game Archive",
    )

    # COMPLETE-PACKAGE PRE-UPLOAD GATE:
    # 1. Verify valid non-fallback Collector Poster thumbnail exists before uploading video bytes.
    is_short = metadata.get("is_short", False) or "#shorts" in str(metadata.get("title", "")).lower()
    is_comp = bool(metadata.get("is_compilation", False) or "full game" in str(metadata.get("title", "")).lower() or "full movie" in str(metadata.get("title", "")).lower())
    game_title = str(metadata.get("game_title", "Gameplay")).strip()
    part_num = metadata.get("part_num", 1)

    if not is_short:
        if not thumbnail_path or not os.path.exists(thumbnail_path):
            raise RuntimeError(f"🛑 [COMPLETE-PACKAGE GATE] Cannot upload {game_title} Part {part_num}: Thumbnail missing ({thumbnail_path})!")
        if metadata.get("is_collector_poster") is False:
            raise RuntimeError(f"🛑 [COMPLETE-PACKAGE GATE] Cannot upload {game_title} Part {part_num}: Thumbnail is a temporary 429 fallback!")

    # 2. Verify recorded Voice Intro + Voice Outro are stitched into long-form episodes before upload.
    if not is_short and not is_comp and not metadata.get("has_live_commentary", False):
        from voice_intro_outro_mixer import resolve_episode_voice_tracks, auto_mix_available_voice_tracks
        tracks = resolve_episode_voice_tracks(game_title, part_num)
        if not tracks["is_complete_pair"]:
            raise RuntimeError(
                f"🛑 [COMPLETE-PACKAGE GATE] Cannot upload {game_title} Part {part_num}: "
                f"Voice Intro ({tracks['has_intro']}) and/or Voice Outro ({tracks['has_outro']}) missing on disk!"
            )
        if not (metadata.get("voice_intro_mixed") and metadata.get("voice_outro_mixed")):
            print(f"🎙️ [COMPLETE-PACKAGE GATE] Stitching recorded Voice Intro + Outro into {os.path.basename(video_path)} before upload...", flush=True)
            if auto_mix_available_voice_tracks(video_path, game_title, part_num, metadata.get("dynamic_subtitle", ""), require_both=True):
                metadata["voice_intro_mixed"] = True
                metadata["voice_outro_mixed"] = True
            else:
                raise RuntimeError(f"🛑 [COMPLETE-PACKAGE GATE] Failed to stitch Voice Intro + Outro into {video_path}!")

    metadata["title"] = sanitize_youtube_title(metadata.get("title", ""))
    metadata["description"] = sanitize_youtube_description(metadata.get("description", ""))
    metadata["tags"] = sanitize_youtube_tags(metadata.get("tags", []))

    from audit_gatekeeper import run_preflight_audit
    metadata["video_path"] = video_path
    metadata["thumbnail_path"] = thumbnail_path
    audit_rep = run_preflight_audit(metadata)
    if not audit_rep.get("passed", False):
        raise RuntimeError(
            f"🛑 [COMPLETE-PACKAGE GATE] Pre-flight audit failed for {game_title} Part {part_num}: {audit_rep.get('critical_failures')}"
        )

    from subtitle_generator import build_multilang_localizations
    is_mob = "afk journey" in str(metadata.get("game_title", "")).lower() or metadata.get("device") == "mobile"
    localizations = build_multilang_localizations(
        metadata["title"],
        metadata["description"],
        metadata.get("game_title", "Gameplay"),
        part_num=metadata.get("part_num", 1),
        subtitle=metadata.get("dynamic_subtitle", ""),
        is_mobile=is_mob,
        has_live_commentary=bool(metadata.get("has_live_commentary", False)),
    )

    canary_on, canary_reason = is_canary_draft_active()
    pre_armed_publish_at = False
    initial_status = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
    }
    if not canary_on and publish_iso and thumbnail_path and os.path.exists(thumbnail_path):
        try:
            from datetime import datetime, timezone, timedelta
            pub_dt_pre = datetime.fromisoformat(str(publish_iso).replace("Z", "+00:00"))
            if pub_dt_pre > datetime.now(timezone.utc) + timedelta(minutes=20):
                initial_status["publishAt"] = publish_iso
                pre_armed_publish_at = True
        except Exception:
            pass

    body = {
        "snippet": {
            "title": metadata["title"],
            "description": metadata["description"],
            "tags": metadata.get("tags", []),
            "categoryId": "20",  # Gaming Category
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en"
        },
        "status": initial_status,
        "localizations": localizations
    }
    
    file_size = os.path.getsize(video_path)
    if file_size > 10 * 1024 * 1024 * 1024:
        chunk_bytes = 100 * 1024 * 1024  # 100 MB
    elif file_size > 4 * 1024 * 1024 * 1024:
        chunk_bytes = 50 * 1024 * 1024   # 50 MB
    else:
        chunk_bytes = 20 * 1024 * 1024   # 20 MB

    print(f"⚡ [ADAPTIVE UPLOAD] Chunk size: {chunk_bytes // (1024*1024)} MB for {file_size / (1024*1024*1024):.2f} GB file.", flush=True)
    should_notify = (
        bool(metadata.get("notify_subscribers"))
        if "notify_subscribers" in metadata
        else is_core_pillar_game(metadata.get("game_title") or metadata.get("title") or "")
    )
    if not should_notify:
        print(f"🔕 [PILLAR GUARD] Setting notifySubscribers=False for off-pillar upload '{metadata.get('title', '')[:55]}'.", flush=True)
    media = MediaFileUpload(video_path, chunksize=chunk_bytes, resumable=True)
    request = service.videos().insert(
        part="snippet,status,localizations",
        body=body,
        media_body=media,
        notifySubscribers=should_notify,
    )
    
    response = None
    last_p = 0
    retry_count = 0
    max_retries = 10
    print(f"Uploading {os.path.basename(video_path)} to YouTube...", flush=True)
    while response is None:
        try:
            status, response = request.next_chunk()
            retry_count = 0
            if status:
                pct = int(status.progress() * 100)
                if pct - last_p >= 10 or pct == 100:
                    print(f"Uploaded {pct}%", flush=True)
                    last_p = pct
        except Exception as net_err:
            err_s = str(net_err)
            if is_non_retryable_youtube_upload_error(err_s):
                print(f"🛑 [NON-RETRYABLE UPLOAD ERROR] Aborting immediately without retry loop: {net_err}", flush=True)
                raise net_err
            retry_count += 1
            if retry_count > max_retries:
                print(f"🛑 [FATAL UPLOAD ERROR] Exceeded maximum retries ({max_retries}): {net_err}", flush=True)
                raise net_err
            sleep_sec = min(120, 2 ** retry_count)
            print(f"⚠️ [NETWORK INTERRUPT] Chunk error ({net_err.__class__.__name__}: {net_err}). Retrying in {sleep_sec}s (Attempt {retry_count}/{max_retries})...", flush=True)
            time.sleep(sleep_sec)
            
    video_id = response.get("id")
    print(f"Video uploaded successfully! Video ID: {video_id}", flush=True)
    
    # Upload thumbnail FIRST before arming publishAt (Two-Phase Thumbnail-First Release Gate)
    thumb_applied = False
    if thumbnail_path and os.path.exists(thumbnail_path):
        print("Uploading thumbnail...")
        try:
            service.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(thumbnail_path)
            ).execute()
            print("Thumbnail set successfully!")
            thumb_applied = True
        except Exception as t_err:
            if is_schedule_imminent(publish_iso, threshold_minutes=90):
                print(f"🛑 [THUMBNAIL-FIRST RELEASE GATE] Thumbnail upload deferred ({t_err}) — holding imminent video {video_id} PRIVATE until thumbnail is live!")
                if pre_armed_publish_at:
                    try:
                        service.videos().update(
                            part="status",
                            body={"id": video_id, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}
                        ).execute()
                    except Exception:
                        pass
                try:
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": metadata.get("title", video_id),
                        "master_path": thumbnail_path,
                        "target_channel_key": metadata.get("target_channel_key") or "main",
                        "scheduled_publish_at": publish_iso,
                        "publish_at_disarmed": True,
                        "update_status": {
                            "privacyStatus": "private" if publish_iso else "public",
                            "publishAt": publish_iso,
                            "selfDeclaredMadeForKids": False
                        }
                    })
                except Exception as q_err:
                    print(f"Warning: could not queue pending thumbnail sync: {q_err}")
            else:
                print(f"🖼️ [THUMBNAIL DEFERRED] Keeping {video_id} SCHEDULED ({publish_iso}) while queuing thumbnail sync ({t_err}).")
                try:
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": metadata.get("title", video_id),
                        "master_path": thumbnail_path,
                        "target_channel_key": metadata.get("target_channel_key") or "main",
                        "scheduled_publish_at": publish_iso,
                        "publish_at_disarmed": False,
                    })
                except Exception as q_err:
                    print(f"Warning: could not queue pending thumbnail sync: {q_err}")

    if canary_on:
        consume_canary_draft_slot()
        metadata["canary_draft"] = True
        print(
            f"🧪 [CANARY DRAFT MODE] Uploaded '{metadata.get('title', video_id)}' strictly as PRIVATE draft "
            f"(no publishAt) — inspect in YouTube Studio before scheduling ({canary_reason})"
        )
    elif thumb_applied and publish_iso:
        if pre_armed_publish_at:
            print(f"🔓 [SINGLE-CALL SCHEDULED INSERT] Custom thumbnail verified & publishAt ({publish_iso}) already armed!")
        else:
            from datetime import datetime, timezone, timedelta
            status_payload = {
                "privacyStatus": "private",
                "publishAt": publish_iso,
                "selfDeclaredMadeForKids": False
            }
            try:
                pub_dt = datetime.fromisoformat(publish_iso.replace("Z", "+00:00"))
                if pub_dt <= datetime.now(timezone.utc) + timedelta(minutes=2):
                    status_payload = {
                        "privacyStatus": "public",
                        "selfDeclaredMadeForKids": False
                    }
            except Exception:
                pass
            try:
                service.videos().update(
                    part="status",
                    body={
                        "id": video_id,
                        "status": status_payload
                    }
                ).execute()
                print(f"🔓 [THUMBNAIL-FIRST RELEASE GATE] Custom thumbnail verified — armed release status ({status_payload})!")
            except Exception as s_err:
                print(f"Warning: could not arm publishAt immediately ({s_err}); queuing status sync.")
                try:
                    upsert_pending_thumbnail_sync({
                        "video_id": video_id,
                        "title": metadata.get("title", video_id),
                        "master_path": thumbnail_path,
                        "target_channel_key": metadata.get("target_channel_key") or "main",
                        "thumb_already_set": True,
                        "scheduled_publish_at": publish_iso,
                        "update_status": status_payload
                    })
                except Exception:
                    pass
            
    # Generate & Upload Subtitles / Captions
    try:
        from subtitle_generator import generate_subtitles
        sub_dir = os.path.join(os.path.dirname(os.path.abspath(video_path)), "upload_queue")
        sub_filename = f"subtitles_{metadata.get('game_title', 'Video')}_Part_{metadata.get('part_num', 1)}.vtt".replace(" ", "_")
        sub_path = os.path.join(sub_dir, sub_filename)
        generate_subtitles(metadata, sub_path)
        
        if os.path.exists(sub_path):
            print("Uploading English subtitle track to YouTube...")
            cap_body = {
                "snippet": {
                    "videoId": video_id,
                    "language": "en",
                    "name": "English",
                    "isDraft": False
                }
            }
            service.captions().insert(
                part="snippet",
                body=cap_body,
                media_body=MediaFileUpload(sub_path, mimetype="text/vtt")
            ).execute()
            print("SUCCESS: Subtitles uploaded successfully!")
    except Exception as sub_err:
        print("Subtitle generation/upload note:", sub_err)
        
    # Move video to processed folder under game subdirectory if not already there
    if "/processed/" not in os.path.abspath(video_path):
        game_clean = metadata.get("game_title", "General").replace(" ", "_").replace(":", "")
        processed_dir = os.path.join(os.path.dirname(os.path.abspath(video_path)), "processed", game_clean)
        os.makedirs(processed_dir, exist_ok=True)
        dest_path = os.path.join(processed_dir, os.path.basename(video_path))
        if os.path.abspath(video_path) != os.path.abspath(dest_path):
            shutil.move(video_path, dest_path)
            print(f"Moved {os.path.basename(video_path)} to processed folder: {dest_path}")
    else:
        print(f"File {os.path.basename(video_path)} is already in processed directory.")
    
    return video_id


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Silent Archive YouTube Uploader & Canary Controls")
    parser.add_argument("--arm-canary", type=int, default=None, help="Arm private-draft Canary mode for next N uploads")
    parser.add_argument("--clear-canary", action="store_true", help="Clear armed Canary draft mode")
    parser.add_argument("--reason", default="post-edit verification", help="Canary arm reason")
    args = parser.parse_args()
    if args.arm_canary is not None:
        print(json.dumps(arm_canary_mode(args.arm_canary, reason=args.reason), indent=2))
    elif args.clear_canary:
        if os.path.exists(CANARY_STATE_PATH):
            os.remove(CANARY_STATE_PATH)
        print("Cleared Canary draft mode.")
    else:
        active, why = is_canary_draft_active()
        print(f"Canary draft mode: {'ARMED (' + why + ')' if active else 'INACTIVE'}")
