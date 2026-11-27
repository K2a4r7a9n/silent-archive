#!/usr/bin/env python3
"""
cleanup_manager.py — Local Storage Retention & Cleanup Engine
Enforces the One-Week Delete Rule (strict minimum 7-day retention for published/processed artifacts).
- Recursively audits 'processed/', 'Unprocessed videos/', 'upload_queue/processed/',
  'upload_queue/temp_episodes/', 'quarantine/', 'social_media_packages/quarantined_legacy_shorts/',
  and 'logs/watcher_keyframes/'.
- Uses QuotaLedger-tracked YouTube API pagination plus local package metadata fallback
  and supports `min_interval_hours` throttling so sweeps never burn quota per upload.
- Strictly protects ALL files < 7-8 days old and ALL assets referenced by active un-uploaded packages.
"""

import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone

import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
RETENTION_STATE_FILE = os.path.join(LOGS_DIR, ".last_retention_sweep.json")


def get_token_file():
    primary = os.path.join(BASE_DIR, "token.json")
    secondary = os.path.join(BASE_DIR, "token_secondary.json")
    third = os.path.join(BASE_DIR, "token_3.json")
    for p in (primary, secondary, third):
        if os.path.exists(p):
            return p
    return primary


def get_service():
    """Returns `(youtube_service, token_basename)` using QuotaLedger-aware token selection."""
    try:
        from quota_ledger import QuotaLedger
        ledger = QuotaLedger()
        tok_name, rem = ledger.select_token("list")
        if tok_name and rem >= 50:
            tok_path = os.path.join(BASE_DIR, tok_name)
            if os.path.exists(tok_path):
                creds = Credentials.from_authorized_user_file(tok_path)
                return googleapiclient.discovery.build("youtube", "v3", credentials=creds), tok_name
    except Exception:
        pass
    return None, None


def normalize_title(t):
    t = t.lower()
    t = re.sub(r"[\-_:\(\)\[\]\|]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def match_game_and_part(file_name, youtube_title):
    f_norm = normalize_title(file_name)
    t_norm = normalize_title(youtube_title)

    series_tags = [
        ("gta6", ["grand theft auto vi", "grand theft auto 6", "gta vi", "gta 6"]),
        ("afk", ["afk journey", "afk"]),
        ("plinkidle", ["plinkidle"]),
        ("clicky", ["clicky islands"]),
        ("crimson", ["crimson desert"]),
        ("museum", ["two point museum"]),
        ("hospital", ["two point hospital"]),
        ("click", ["click the button"]),
        ("rivals", ["marvel rivals"]),
        ("spider", ["spider man 2", "marvel s spider man 2"]),
        ("witcher", ["witcher 3", "the witcher 3"]),
        ("aniimo", ["aniimo"]),
        ("takes two", ["it takes two"]),
        ("hell", ["hell is us"]),
        ("cod_mw", ["modern warfare 4", "modern warfare"]),
        ("cod_bo", ["black ops 6", "black ops cold war", "black ops"]),
        ("shred", ["shred dead"]),
        ("hunt", ["hunt showdown", "hunt showdown 1896"]),
        ("ball", ["ball x pit", "ball pit"]),
        ("poppy", ["poppy playtime"]),
        ("ant", ["ant colony", "antcolony", "ant colony wild forest"]),
        ("runescape", ["runescape", "dragonwilds"]),
        ("pokebonk", ["pokebonk"]),
        ("stray", ["stray"]),
        ("cyberpunk", ["cyberpunk 2077", "cyberpunk"]),
        ("pacific", ["pacific drive"]),
        ("dying light", ["dying light 2", "dying light"]),
        ("outer worlds", ["the outer worlds", "outer worlds"]),
        ("nightmares", ["little nightmares ii", "little nightmares 2", "little nightmares"]),
        ("valhalla", ["assassin s creed valhalla", "assassins creed valhalla"]),
    ]

    matched_series = False
    for _, aliases in series_tags:
        file_has = any(a in f_norm for a in aliases)
        yt_has = any(a in t_norm for a in aliases)
        if file_has and yt_has:
            if "rivals" in f_norm and "spider" in t_norm:
                return False
            if "spider" in f_norm and "rivals" in t_norm:
                return False
            matched_series = True
            break

    if not matched_series:
        return False

    if ("#shorts" in t_norm or "short" in t_norm) and "short" not in f_norm:
        return False
    if "short" in f_norm and ("#shorts" not in t_norm and "short" not in t_norm):
        return False

    p_f = re.search(r"(?:part\s*|\bp)(\d+(?:\.\d+)?)\b", f_norm)
    p_t = re.search(r"(?:part\s*|\bp)(\d+(?:\.\d+)?)\b", t_norm)
    if p_f and p_t:
        if ("multiplayer" in f_norm) != ("multiplayer" in t_norm):
            return False
        if ("dmz" in f_norm) != ("dmz" in t_norm):
            return False
        return float(p_f.group(1)) == float(p_t.group(1))
    if p_f and not p_t:
        return False
    if p_t and not p_f:
        return False

    if any(k in f_norm for k in ["compilation", "full game", "full movie", "supercut"]):
        if not any(k in t_norm for k in ["compilation", "full game", "full movie", "all bosses", "vol"]):
            return False
    else:
        return False

    return matched_series


def match_series_only(file_name, youtube_title):
    """Matches series name for legacy un-numbered raw recordings in processed/."""
    f_norm = normalize_title(file_name)
    t_norm = normalize_title(youtube_title)
    if ("#shorts" in t_norm or "short" in t_norm) or "short" in f_norm:
        return False
    series_tags = [
        ("runescape", ["runescape", "dragonwilds"]),
        ("rivals", ["marvel rivals"]),
        ("ball", ["ball x pit", "ball pit"]),
        ("aniimo", ["aniimo"]),
        ("takes two", ["it takes two"]),
        ("witcher_p1", ["witcher 3", "the witcher 3"]),
    ]
    for key, aliases in series_tags:
        if any(a in f_norm for a in aliases) and any(a in t_norm for a in aliases):
            if key == "witcher_p1":
                return "20261008" in f_norm and "part 1" in t_norm
            return True
    return False


def _collect_active_package_refs():
    """Collects ALL file paths and keyframe dirs referenced by active un-uploaded packages & Shorts."""
    active_paths = set()
    active_kf_dirs = set()
    uq_dir = os.path.join(BASE_DIR, "upload_queue")
    if os.path.exists(uq_dir):
        for pfile in os.listdir(uq_dir):
            if not (pfile.startswith("package_") and pfile.endswith(".json")):
                continue
            try:
                with open(os.path.join(uq_dir, pfile), "r", encoding="utf-8") as f:
                    pdata = json.load(f)
                if not isinstance(pdata, dict) or pdata.get("status") == "uploaded":
                    continue
                for k in ("video_file", "video_path", "thumbnail_file", "thumbnail_path", "subtitles_file", "subtitle_path"):
                    vp = pdata.get(k)
                    if vp and isinstance(vp, str):
                        active_paths.add(os.path.abspath(vp))
                        active_paths.add(os.path.realpath(vp))
                for kf in (pdata.get("keyframes") or []):
                    fp = kf.get("file_path") if isinstance(kf, dict) else (kf if isinstance(kf, str) else "")
                    if fp and "watcher_keyframes" in fp:
                        active_kf_dirs.add(os.path.basename(os.path.dirname(fp)))
            except Exception:
                pass

    sh_file = os.path.join(BASE_DIR, "shorts_schedule.json")
    if os.path.exists(sh_file):
        try:
            with open(sh_file, "r", encoding="utf-8") as sf:
                sdata = json.load(sf)
            for s in (sdata.get("scheduled_shorts") or []):
                if s.get("status") != "uploaded" and s.get("file"):
                    sp = os.path.join(BASE_DIR, "social_media_packages", "shorts", str(s["file"]))
                    active_paths.add(os.path.abspath(sp))
                    active_paths.add(os.path.realpath(sp))
        except Exception:
            pass
    return active_paths, active_kf_dirs


def _is_path_protected(fpath, active_paths):
    try:
        return os.path.abspath(fpath) in active_paths or os.path.realpath(fpath) in active_paths
    except Exception:
        return True


def _load_local_old_uploads(cutoff):
    """Fallback & supplement: reads old uploaded packages from upload_queue/package_*.json with zero API cost."""
    out = []
    uq_dir = os.path.join(BASE_DIR, "upload_queue")
    if not os.path.exists(uq_dir):
        return out
    for pfile in os.listdir(uq_dir):
        if not (pfile.startswith("package_") and pfile.endswith(".json")):
            continue
        try:
            with open(os.path.join(uq_dir, pfile), "r", encoding="utf-8") as f:
                pdata = json.load(f)
            if not isinstance(pdata, dict) or pdata.get("status") != "uploaded":
                continue
            vid = pdata.get("youtube_video_id") or pdata.get("video_id")
            if not vid:
                continue
            priv = str(pdata.get("privacy_status") or "").lower()
            unlocked = pdata.get("unlocked_public_at")
            sched = pdata.get("scheduled_time") or pdata.get("scheduled_iso")
            pub_str = unlocked or sched
            if priv == "private" and not unlocked:
                continue
            if not pub_str:
                continue
            pub_dt = datetime.fromisoformat(str(pub_str).replace("Z", "+00:00"))
            if pub_dt < cutoff:
                out.append({
                    "title": pdata.get("title", ""),
                    "video_id": vid,
                    "published_at": pub_str,
                    "pub_dt": pub_dt,
                })
        except Exception:
            continue
    return out


def cleanup_old_published_videos(days_threshold=7, dry_run=False, min_interval_hours=0.0, force=False):
    days_threshold = max(7, int(days_threshold))
    min_age_days = max(days_threshold + 1, 8)
    min_age_sec = float(min_age_days) * 86400.0
    now_ts = time.time()

    if not force and not dry_run and min_interval_hours and min_interval_hours > 0:
        try:
            if os.path.exists(RETENTION_STATE_FILE):
                with open(RETENTION_STATE_FILE, "r", encoding="utf-8") as rf:
                    last_ep = float((json.load(rf) or {}).get("last_run_epoch", 0.0))
                if (now_ts - last_ep) < (float(min_interval_hours) * 3600.0):
                    return []
        except Exception:
            pass

    prefix = "[DRY-RUN] " if dry_run else ""
    print(f"\n{prefix}[CLEANUP MANAGER] Enforcing >= {days_threshold}-day retention (safe expiry threshold >= {min_age_days} days)...")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days_threshold)

    published_old_videos = []
    seen_vids = set()

    # 1. Fetch public YouTube uploads (QuotaLedger-guarded) + merge verified local old packages
    service, tok_name = get_service()
    if service is not None:
        try:
            from quota_ledger import QuotaLedger
            ledger = QuotaLedger()
            resp = service.channels().list(mine=True, part="contentDetails").execute()
            if tok_name:
                ledger.record_usage(tok_name, "list")
            items = resp.get("items", [])
            if items:
                uploads_playlist_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
                next_token = None
                while True:
                    _, tok_rem = ledger.select_token("list") if tok_name else (None, 9999)
                    if tok_rem < 50:
                        break
                    playlist_resp = service.playlistItems().list(
                        playlistId=uploads_playlist_id,
                        part="snippet,status",
                        maxResults=50,
                        pageToken=next_token,
                    ).execute()
                    if tok_name:
                        ledger.record_usage(tok_name, "list")
                    for item in playlist_resp.get("items", []):
                        snip = item["snippet"]
                        status = item.get("status", {}).get("privacyStatus")
                        pub_str = snip.get("publishedAt")
                        title = snip.get("title", "")
                        vid = snip.get("resourceId", {}).get("videoId")
                        if status == "public" and pub_str:
                            pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                            if pub_dt < cutoff:
                                published_old_videos.append({
                                    "title": title,
                                    "video_id": vid,
                                    "published_at": pub_str,
                                    "pub_dt": pub_dt,
                                })
                                if vid:
                                    seen_vids.add(vid)
                    next_token = playlist_resp.get("nextPageToken")
                    if not next_token:
                        break
        except Exception as yt_err:
            print(f"⚠️ [CLEANUP MANAGER] YouTube pagination fallback to local packages: {yt_err}")

    for loc_item in _load_local_old_uploads(cutoff):
        if loc_item.get("video_id") not in seen_vids:
            published_old_videos.append(loc_item)
            if loc_item.get("video_id"):
                seen_vids.add(loc_item["video_id"])

    print(f"Found {len(published_old_videos)} public YouTube/archive videos published before {cutoff.strftime('%Y-%m-%d %H:%M UTC')}.")
    old_by_vid = {v["video_id"]: v for v in published_old_videos if v.get("video_id")}

    active_paths, active_kf_dirs = _collect_active_package_refs()

    pkg_file_to_vid = {}
    uq_dir = os.path.join(BASE_DIR, "upload_queue")
    if os.path.exists(uq_dir):
        for pfile in os.listdir(uq_dir):
            if pfile.endswith(".json"):
                try:
                    with open(os.path.join(uq_dir, pfile), "r", encoding="utf-8") as f:
                        pdata = json.load(f)
                    if not isinstance(pdata, dict):
                        continue
                    yvid = pdata.get("youtube_video_id")
                    if yvid:
                        for k in ["video_file", "video_path", "original_file", "source_video"]:
                            vpath = pdata.get(k)
                            if vpath:
                                pkg_file_to_vid[os.path.basename(vpath)] = yvid
                except Exception:
                    pass

    freed_bytes = 0
    deleted_files = []
    deleted_abs = set()

    # 2. Published episodes in Unprocessed videos/ and processed/
    search_dirs = [
        os.path.join(BASE_DIR, "Unprocessed videos"),
        os.path.join(BASE_DIR, "processed"),
    ]
    for sdir in search_dirs:
        if not os.path.exists(sdir):
            continue
        for root, _, files in os.walk(sdir):
            for fname in files:
                if fname.startswith("."):
                    continue
                if not fname.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".avi")):
                    continue
                fpath = os.path.join(root, fname)
                if _is_path_protected(fpath, active_paths):
                    continue
                if (now_ts - os.path.getmtime(fpath)) < (days_threshold * 86400.0):
                    continue

                matched_vinfo = None
                mapped_vid = pkg_file_to_vid.get(fname)
                if mapped_vid and mapped_vid in old_by_vid:
                    matched_vinfo = old_by_vid[mapped_vid]
                if not matched_vinfo:
                    for vinfo in published_old_videos:
                        if match_game_and_part(fname, vinfo["title"]):
                            matched_vinfo = vinfo
                            break
                if not matched_vinfo and "processed" in fpath and (now_ts - os.path.getmtime(fpath)) > (14 * 86400.0):
                    if not re.search(r"(?:part\s*|\bp)(\d+(?:\.\d+)?)\b", normalize_title(fname)):
                        for vinfo in published_old_videos:
                            if match_series_only(fname, vinfo["title"]):
                                matched_vinfo = vinfo
                                break

                if matched_vinfo:
                    size = os.path.getsize(fpath)
                    days_old = (now - matched_vinfo["pub_dt"]).total_seconds() / 86400.0
                    action_str = "Would delete" if dry_run else "Deleting"
                    print(f"🗑️ [{action_str}] {days_old:.1f}-day-old local footage: {fpath} ({size / (1024**3):.2f} GB) [YT: {matched_vinfo['title']}]")
                    if not dry_run:
                        os.remove(fpath)
                    deleted_abs.add(os.path.abspath(fpath))
                    freed_bytes += size
                    deleted_files.append((fname, size))

    # 3. Clean expired (>= max(days_threshold+1, 8) days old) staging/pre-split/temp/quarantine artifacts
    expired_dirs = [
        os.path.join(BASE_DIR, "upload_queue", "processed"),
        os.path.join(BASE_DIR, "upload_queue", "temp_episodes"),
        os.path.join(BASE_DIR, "processed", "split_originals"),
        os.path.join(BASE_DIR, "processed", "spliced_segments"),
        os.path.join(BASE_DIR, "processed", "duplicates_skipped"),
        os.path.join(BASE_DIR, "quarantine"),
        os.path.join(BASE_DIR, "social_media_packages", "quarantined_legacy_shorts"),
    ]
    for edir in expired_dirs:
        if not os.path.exists(edir):
            continue
        for root, _, files in os.walk(edir):
            for fname in files:
                if fname.startswith("."):
                    continue
                fpath = os.path.join(root, fname)
                if os.path.abspath(fpath) in deleted_abs:
                    continue
                if _is_path_protected(fpath, active_paths):
                    continue
                try:
                    if not os.path.isfile(fpath) or os.path.islink(fpath):
                        continue
                    st_f = os.stat(fpath)
                    if (now_ts - st_f.st_mtime) < min_age_sec:
                        continue
                    size = st_f.st_size
                    age_d = (now_ts - st_f.st_mtime) / 86400.0
                    action_str = "Would delete" if dry_run else "Deleting"
                    print(f"🧹 [{action_str}] {age_d:.1f}-day-old expired artifact: {fpath} ({size / (1024**3):.2f} GB)")
                    if not dry_run:
                        os.remove(fpath)
                    deleted_abs.add(os.path.abspath(fpath))
                    freed_bytes += size
                    deleted_files.append((fname, size))
                except OSError:
                    continue

    # Remove empty leftover dirs in upload_queue/temp_episodes/
    uq_temp = os.path.join(BASE_DIR, "upload_queue", "temp_episodes")
    if not dry_run and os.path.exists(uq_temp):
        for root, dirs, files in os.walk(uq_temp, topdown=False):
            if root == uq_temp:
                continue
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass

    # 4. Clean expired or published keyframe caches (strictly skip active_kf_dirs!)
    for kf_dir in [os.path.join(BASE_DIR, "processed", "keyframes"), os.path.join(BASE_DIR, "logs", "watcher_keyframes")]:
        if not os.path.exists(kf_dir):
            continue
        for kf_folder in os.listdir(kf_dir):
            if kf_folder in active_kf_dirs or kf_folder.startswith("."):
                continue
            kf_path = os.path.join(kf_dir, kf_folder)
            if not os.path.isdir(kf_path):
                continue
            matched_pub = any(match_game_and_part(kf_folder, vinfo["title"]) for vinfo in published_old_videos)
            mtimes = []
            kf_size = 0
            for root_k, _, fs_k in os.walk(kf_path):
                for fk in fs_k:
                    fpk = os.path.join(root_k, fk)
                    try:
                        stk = os.stat(fpk)
                        mtimes.append(stk.st_mtime)
                        kf_size += stk.st_size
                    except OSError:
                        pass
            latest_m = max(mtimes) if mtimes else os.path.getmtime(kf_path)
            age_sec_kf = now_ts - latest_m
            if (matched_pub and age_sec_kf >= days_threshold * 86400.0) or age_sec_kf >= min_age_sec:
                action_str = "Would remove" if dry_run else "Removing"
                print(f"🧹 [{action_str}] expired keyframe cache: {kf_folder} ({kf_size / (1024**2):.1f} MB)")
                if not dry_run:
                    shutil.rmtree(kf_path, ignore_errors=True)
                freed_bytes += kf_size

    # 5. Clean leftover temp_episodes and temp_supercut directories inside processed/ (>= 8d old)
    proc_dir = os.path.join(BASE_DIR, "processed")
    if os.path.exists(proc_dir):
        for root, dirs, _ in os.walk(proc_dir, topdown=False):
            for dname in dirs:
                if dname in ("temp_episodes", "temp_supercut"):
                    dpath = os.path.join(root, dname)
                    try:
                        mtimes_t = [os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(dpath) for f in fs]
                        latest_t = max(mtimes_t) if mtimes_t else os.path.getmtime(dpath)
                        if (now_ts - latest_t) < min_age_sec:
                            continue
                        dsize = sum(
                            os.path.getsize(os.path.join(r, f))
                            for r, _, fs in os.walk(dpath)
                            for f in fs if os.path.isfile(os.path.join(r, f))
                        )
                        action_str = "Would remove" if dry_run else "Removing"
                        print(f"🧹 [{action_str}] leftover compilation temp folder: {dpath} ({dsize / (1024**3):.2f} GB)")
                        if not dry_run:
                            shutil.rmtree(dpath, ignore_errors=True)
                        freed_bytes += dsize
                    except OSError:
                        pass

    if not dry_run:
        try:
            os.makedirs(LOGS_DIR, exist_ok=True)
            tmp_rs = f"{RETENTION_STATE_FILE}.tmp.{os.getpid()}"
            with open(tmp_rs, "w", encoding="utf-8") as rfw:
                json.dump({
                    "last_run_epoch": time.time(),
                    "last_run_iso": datetime.now(timezone.utc).isoformat(),
                    "deleted_count": len(deleted_files),
                    "freed_bytes": freed_bytes,
                }, rfw, indent=2)
            os.replace(tmp_rs, RETENTION_STATE_FILE)
        except Exception:
            pass

    summary_action = "Would reclaim" if dry_run else "Reclaimed"
    print(f"\n{prefix}[CLEANUP COMPLETE] Matched {len(deleted_files)} files. {summary_action} disk space: {freed_bytes / (1024**3):.2f} GB.")
    return deleted_files


if __name__ == "__main__":
    import sys
    is_dry = "--dry-run" in sys.argv
    is_force = "--force" in sys.argv
    cleanup_old_published_videos(7, dry_run=is_dry, force=is_force)
