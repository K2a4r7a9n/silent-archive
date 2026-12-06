#!/usr/bin/env python3
"""
The Silent Game Archive — Automated Lossless Video Editing Engine (v1.0)
========================================================================
Provides three lossless, zero-reencode pre-processing upgrades for raw captures:

1. Contiguous Session Auto-Splicer (`auto_splice_contiguous_sessions`):
   - Detects when a single gameplay session was split into multiple files in
     `Unprocessed videos/` (e.g., due to an iOS notification, accidental stop/start,
     or OBS split recording within <= 10 minutes of the previous segment ending).
   - Losslessly stitches them (`ffmpeg -f concat -safe 0 -c copy`) into a single
     unified episode while preserving the earliest hardware `creation_time`,
     `com.apple.quicktime.creationdate`, and Display Matrix rotation metadata.

2. Smart Head & Tail Trimmer (`detect_head_tail_trim_points`):
   - Scans the first 5.0s and last 5.0s of a recording for:
     * Capture startup/shutdown black frames (`blackdetect`)
     * Frozen startup/shutdown frames (`freezedetect`)
     * Leftover static post-battle summary screens ("Tap to close" / "Confirm")
       or iOS Control Center swipe-down blur at the start/end of mobile captures.
   - Computes exact lossless trim bounds `[trim_start, trim_end]`.

3. Mid-Video Dead-Air / Idle Pause Exciser (`detect_mid_video_freezes`):
   - Scans for extended motionless AFK stalls (`>= 60.0s` of continuous frozen
     frames via `freezedetect`) mid-recording and excises them losslessly so
     viewer retention never drops on a paused menu or disconnect screen.
"""

import os
import sys
import re
import json
import shutil
import tempfile
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
from PIL import Image, ImageStat


def _probe_basic_info(video_path):
    """Returns dict with duration, width, height, fps, creation_time, apple_date, rotation, codec_name."""
    info = {
        "duration": 0.0,
        "width": 1920,
        "height": 1080,
        "codec_name": "h264",
        "creation_time": "",
        "apple_date": "",
        "rotation": 0,
        "start_epoch": 0.0,
    }
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,side_data_list:stream_tags=rotate:format=duration:format_tags=creation_time,com.apple.quicktime.creationdate",
            "-of", "json", video_path
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        data = json.loads(res.stdout)
        fmt = data.get("format", {}) or {}
        tags = fmt.get("tags", {}) or {}
        info["duration"] = float(fmt.get("duration", 0.0) or 0.0)
        info["creation_time"] = tags.get("creation_time", "")
        info["apple_date"] = tags.get("com.apple.quicktime.creationdate", "")

        v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        info["width"] = int(v_stream.get("width", 1920) or 1920)
        info["height"] = int(v_stream.get("height", 1080) or 1080)
        info["codec_name"] = v_stream.get("codec_name", "h264")

        rot = v_stream.get("tags", {}).get("rotate")
        if rot is not None:
            try:
                info["rotation"] = int(float(rot))
            except Exception:
                pass
        for sd in v_stream.get("side_data_list", []):
            if "rotation" in sd:
                try:
                    info["rotation"] = int(float(sd["rotation"]))
                except Exception:
                    pass

        # Parse chronological start epoch
        fn = os.path.basename(video_path)
        m_ios = re.search(r"ScreenRecording_(\d{2}-\d{2}-\d{4} \d{2}-\d{2}-\d{2})", fn)
        m_obs = re.search(r"_(\d{14})", fn)
        m_iso = re.search(r"(\d{4}-\d{2}-\d{2}[\s_]\d{2}-\d{2}-\d{2})", fn)
        if info["apple_date"]:
            try:
                info["start_epoch"] = datetime.fromisoformat(info["apple_date"]).timestamp()
            except Exception:
                pass
        if not info["start_epoch"] and info["creation_time"]:
            try:
                clean_ct = info["creation_time"].split(";")[0].strip().replace("Z", "+00:00")
                info["start_epoch"] = datetime.fromisoformat(clean_ct).timestamp()
            except Exception:
                pass
        if not info["start_epoch"] and m_ios:
            try:
                info["start_epoch"] = datetime.strptime(m_ios.group(1), "%m-%d-%Y %H-%M-%S").timestamp()
            except Exception:
                pass
        if not info["start_epoch"] and m_obs:
            try:
                info["start_epoch"] = datetime.strptime(m_obs.group(1), "%Y%m%d%H%M%S").timestamp()
            except Exception:
                pass
        if not info["start_epoch"] and m_iso:
            try:
                norm_iso = m_iso.group(1).replace("_", " ")
                info["start_epoch"] = datetime.strptime(norm_iso, "%Y-%m-%d %H-%M-%S").timestamp()
            except Exception:
                pass
        if not info["start_epoch"]:
            info["start_epoch"] = os.path.getmtime(video_path)
    except Exception:
        pass
    return info


def _classify_series_prefix(filename):
    """Groups filenames into canonical series buckets for dynamic series-aware splicing."""
    fn = filename.lower()
    if fn.startswith("screenrecording_") or "afk" in fn:
        return "AFK_Journey"
    if any(k in fn for k in ("shred dead", "shred_dead", "shreddead", "2912763554", "2912795739")):
        return "shred_dead"
    if any(k in fn for k in ("call of duty", "call_of_duty", "modern warfare", "modern_warfare", "2026-10-27 19-07-37")):
        return "call_of_duty_modern_warfare_4"
    base = os.path.splitext(fn)[0]
    base = re.sub(r"[_\-\s]*spliced$", "", base, flags=re.I)
    base = re.sub(r"[_\-\s]*\d{14}$", "", base)
    base = re.sub(r"[_\-\s]*\d{4}-\d{2}-\d{2}[\s_]\d{2}-\d{2}-\d{2}$", "", base)
    base = re.sub(r"[_\-\s]+(?:part|pt|ep|episode)[_\-\s]*\d+.*$", "", base, flags=re.I)
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    if "witcher" in base:
        return "the_witcher_3_wild_hunt"
    if "gta" in base or "grand_theft_auto" in base:
        return "grand_theft_auto_vi"
    if "dmz" in base:
        return "call_of_duty_modern_warfare_4_dmz"
    if "multiplayer" in base:
        return "call_of_duty_modern_warfare_4_multiplayer"
    if "poppy_playtime" in base:
        m_ch = re.search(r"chapter_\d+", base)
        return f"poppy_playtime_{m_ch.group(0)}" if m_ch else "poppy_playtime"
    return base or "unknown"


# Dynamic per-series stitching policies:
# - "full_playthrough": Stitches all segments of the game/chapter into one complete playthrough
#   even when recorded across multiple sessions/days (up to 14 days apart).
# - "episodic_rpg": Keeps full-length sessions (>= 25 min) on separate days as distinct episodes,
#   EXCEPT when:
#     (a) recordings are contiguous (within <= 30 min of each other), OR
#     (b) recorded on the same day / within <= 12 hours AND at least one clip is a short
#         continuation or tail segment (< 25 min / 1500s), OR
#     (c) either clip is a short split fragment (< 15 min / 900s) within <= 24 hours.
# - "mobile_daily": Stitches contiguous iOS recordings within <= 60 min, or same-day clips if one is < 10 min.
FULL_PLAYTHROUGH_SERIES_KEYS = (
    "poppy_playtime",
    "little_nightmares",
    "click_the_button",
    "stray",
)


def _should_stitch_pair(series_prefix, prev_info, curr_info, default_max_gap_sec=1800.0):
    """
    Dynamically evaluates whether two consecutive clips from the same series (matching resolution & codec)
    should be stitched together based on series genre and session durations.
    Returns `(should_stitch: bool, reason_str: str)`.
    """
    prev_dur = prev_info.get("duration", 0.0)
    curr_dur = curr_info.get("duration", 0.0)
    prev_end_epoch = prev_info.get("start_epoch", 0.0) + prev_dur
    gap_sec = curr_info.get("start_epoch", 0.0) - prev_end_epoch

    if gap_sec < -60.0:
        return False, "negative_overlap"

    # 1. Full-Game / Chapter-Playthrough Series (e.g. Poppy Playtime: Chapter 1)
    if any(k in series_prefix for k in FULL_PLAYTHROUGH_SERIES_KEYS):
        if gap_sec <= 14 * 86400:
            return True, f"Full-Playthrough Series Policy ({series_prefix}, gap={gap_sec/3600:.1f}h)"
        return False, "exceeds_14d_window"

    # 2. Mobile Daily Series (AFK Journey)
    if series_prefix == "AFK_Journey":
        prev_date = datetime.fromtimestamp(prev_info.get("start_epoch", 0)).strftime("%Y-%m-%d")
        curr_date = datetime.fromtimestamp(curr_info.get("start_epoch", 0)).strftime("%Y-%m-%d")
        if gap_sec <= 1800.0:
            return True, f"Contiguous AFK session (gap={gap_sec/60:.1f}m)"
        if prev_date == curr_date and gap_sec <= 64800.0:
            return True, f"Same-day AFK check-in merge ({prev_date}: {prev_dur/60:.1f}m + {curr_dur/60:.1f}m)"
        return False, "distinct_afk_episodes"

    # 3. Episodic Open-World / Story RPG Series (The Witcher 3, Crimson Desert, Cyberpunk 2077, Shred Dead, CoD, etc.)
    # Never stitch two clips if both are already full-length episodes (>= 30m) or their sum exceeds 75m
    if (prev_dur >= 1800.0 and curr_dur >= 1800.0) or (prev_dur + curr_dur) > 4500.0:
        return False, "already_full_length_episodes"

    if gap_sec <= default_max_gap_sec:
        return True, f"Contiguous RPG session (gap={gap_sec/60:.1f}m)"

    # Same calendar date OR within 12 hours where one segment is a short continuation/tail (< 25 min / 1500s)
    prev_date = datetime.fromtimestamp(prev_info.get("start_epoch", 0)).strftime("%Y-%m-%d")
    curr_date = datetime.fromtimestamp(curr_info.get("start_epoch", 0)).strftime("%Y-%m-%d")
    same_day = (prev_date == curr_date) or (gap_sec <= 43200.0)
    if same_day and min(prev_dur, curr_dur) < 1500.0:
        return True, (
            f"Same-Day RPG Continuation Policy ({prev_date}: {prev_dur/60:.1f}m + {curr_dur/60:.1f}m "
            f"-> {(prev_dur + curr_dur)/60:.1f}m episode)"
        )

    # Short fragment (< 15 min / 900s) within 24 hours
    if gap_sec <= 86400.0 and min(prev_dur, curr_dur) < 900.0:
        return True, f"RPG Short Fragment Stitch ({min(prev_dur, curr_dur)/60:.1f}m fragment within 24h)"

    return False, "distinct_rpg_episodes"


def auto_splice_contiguous_sessions(watch_dir, processed_base, max_gap_sec=1800.0, logger=None):
    """
    Scans `watch_dir` for split clips belonging to the same gameplay session or full-playthrough series
    using dynamic series-aware stitching rules (`_should_stitch_pair`).
    Losslessly concatenates matching clips into a single master video file in `watch_dir`
    and archives the raw split segments to `processed/spliced_segments/`.
    Returns list of newly created spliced file paths.
    """
    watch_dir = os.path.abspath(watch_dir)
    processed_base = os.path.abspath(processed_base)
    if not os.path.exists(watch_dir):
        return []

    # Wait only if a file is actively being written right now (<15s since last write);
    # dataless files (st_blocks == 0) are filtered per-day below so earlier days can still splice immediately.
    now_ts = datetime.now().timestamp()
    for f_check in os.listdir(watch_dir):
        if not f_check.startswith(".") and f_check.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
            try:
                st_c = os.stat(os.path.join(watch_dir, f_check))
                if st_c.st_blocks > 0 and (now_ts - st_c.st_mtime) < 15:
                    return []
            except Exception:
                continue

    # Track calendar days that still have a dataless file downloading so we don't splice a half-downloaded day
    incomplete_series_days = set()
    for f_check in os.listdir(watch_dir):
        if f_check.startswith(".") and f_check.endswith(".icloud"):
            incomplete_series_days.add(("ALL", "ALL"))
        elif not f_check.startswith(".") and f_check.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
            try:
                p_chk = os.path.join(watch_dir, f_check)
                st_c = os.stat(p_chk)
                if st_c.st_blocks == 0:
                    s_pref = _classify_series_prefix(f_check)
                    b_day = datetime.fromtimestamp(getattr(st_c, "st_birthtime", st_c.st_mtime)).strftime("%Y-%m-%d")
                    incomplete_series_days.add((s_pref, b_day))
            except Exception:
                continue

    candidates = []
    for f in os.listdir(watch_dir):
        if f.startswith(".") or f == "keyframes":
            continue
        if f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
            full_p = os.path.join(watch_dir, f)
            try:
                st = os.stat(full_p)
                if st.st_blocks == 0 or st.st_size < 100000:
                    continue
                s_pref = _classify_series_prefix(f)
                b_day = datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime)).strftime("%Y-%m-%d")
                if ("ALL", "ALL") in incomplete_series_days or (s_pref, b_day) in incomplete_series_days:
                    continue
                info = _probe_basic_info(full_p)
                if "_SPLIT_PT" in f.upper():
                    # Never re-stitch already-split episode files (_SPLIT_PT1, _SPLIT_PT2, etc.)
                    continue
                if info["duration"] > 5.0:
                    candidates.append((full_p, f, info))
            except Exception:
                continue

    if len(candidates) < 2:
        return []

    # Sort by series bucket and chronological start_epoch
    candidates.sort(key=lambda x: (_classify_series_prefix(x[1]), x[2]["start_epoch"], x[1]))

    # Group clips dynamically by series policy
    groups = []
    current_group = [candidates[0]]
    current_reasons = []

    for item in candidates[1:]:
        prev_p, prev_fn, prev_info = current_group[-1]
        curr_p, curr_fn, curr_info = item

        series_pref = _classify_series_prefix(prev_fn)
        same_series = (series_pref == _classify_series_prefix(curr_fn))
        same_dims = (prev_info["width"] == curr_info["width"]) and (prev_info["height"] == curr_info["height"])
        same_codec = (prev_info["codec_name"] == curr_info["codec_name"])

        # Do not merge if both files explicitly have different Part numbers or are already split segments
        m_p1 = re.search(r"(?:part|pt|split_pt)[\s_\-]*(\d+)", prev_fn, re.I)
        m_p2 = re.search(r"(?:part|pt|split_pt)[\s_\-]*(\d+)", curr_fn, re.I)
        explicit_diff_parts = (m_p1 and m_p2 and m_p1.group(1) != m_p2.group(1))

        should_stitch = False
        stitch_reason = ""
        if same_series and same_dims and same_codec and not explicit_diff_parts:
            should_stitch, stitch_reason = _should_stitch_pair(
                series_pref, prev_info, curr_info, default_max_gap_sec=max_gap_sec
            )
            # Enforce cumulative episode duration cap for episodic series (prevents stitching into a 3-4h marathon)
            if should_stitch and not any(k in series_pref for k in FULL_PLAYTHROUGH_SERIES_KEYS):
                group_dur_so_far = sum(x[2]["duration"] for x in current_group)
                cand_dur = curr_info.get("duration", 0.0)
                max_ep_dur = 2700.0 if series_pref == "AFK_Journey" else 4500.0
                tail_grace_dur = 480.0 if series_pref == "AFK_Journey" else 720.0
                if (group_dur_so_far + cand_dur) > max_ep_dur and cand_dur >= tail_grace_dur:
                    should_stitch = False
                    stitch_reason = f"exceeds_episode_cap ({(group_dur_so_far + cand_dur)/60:.1f}m > {max_ep_dur/60:.0f}m)"

        if should_stitch:
            current_group.append(item)
            current_reasons.append(stitch_reason)
        else:
            if len(current_group) >= 2:
                groups.append((current_group, current_reasons))
            current_group = [item]
            current_reasons = []

    if len(current_group) >= 2:
        groups.append((current_group, current_reasons))

    spliced_outputs = []
    archive_seg_dir = os.path.join(processed_base, "spliced_segments")

    for grp, grp_reasons in groups:
        first_p, first_fn, first_info = grp[0]
        total_dur = sum(x[2]["duration"] for x in grp)
        seg_names = [x[1] for x in grp]
        reason_summary = "; ".join(dict.fromkeys(grp_reasons)) if grp_reasons else "Contiguous session"
        msg = (
            f"🔗 [DYNAMIC SERIES SPLICER] Stitching {len(grp)} clips ({total_dur/60:.1f} min total) "
            f"[{reason_summary}]: {seg_names}"
        )
        if logger:
            logger.info(msg)
        else:
            print(msg)

        ext = os.path.splitext(first_fn)[1]
        base_no_ext = os.path.splitext(first_fn)[0]
        spliced_fn = f"{base_no_ext}_SPLICED{ext}"
        spliced_tmp = os.path.join(watch_dir, f".tmp_splice_{spliced_fn}")
        spliced_final = os.path.join(watch_dir, spliced_fn)
        concat_txt = os.path.join(watch_dir, f".concat_list_{os.getpid()}.txt")

        norm_temps = []
        try:
            tb_first_res = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "default=noprint_wrappers=1:nokey=1", first_p],
                capture_output=True, text=True
            )
            first_tb_str = tb_first_res.stdout.strip()
            first_ts_val = first_tb_str.split("/")[1] if "/" in first_tb_str else "600"

            with open(concat_txt, "w") as cf:
                for idx_s, (seg_p, seg_fn, _) in enumerate(grp):
                    # Ensure stream 0 is video, stream 1 is audio, and video time_base matches across raw & split segments
                    pr_s = subprocess.run(
                        ["ffprobe", "-v", "error", "-select_streams", "0", "-show_entries", "stream=codec_type", "-of", "default=noprint_wrappers=1:nokey=1", seg_p],
                        capture_output=True, text=True
                    )
                    tb_seg_res = subprocess.run(
                        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "default=noprint_wrappers=1:nokey=1", seg_p],
                        capture_output=True, text=True
                    )
                    seg_tb_str = tb_seg_res.stdout.strip()
                    use_p = seg_p
                    if pr_s.stdout.strip().lower() != "video" or (seg_tb_str and first_tb_str and seg_tb_str != first_tb_str):
                        norm_p = os.path.join(watch_dir, f".tmp_norm_{os.getpid()}_{idx_s}{ext}")
                        subprocess.run(
                            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", seg_p, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", "-video_track_timescale", first_ts_val, norm_p],
                            check=True
                        )
                        norm_temps.append(norm_p)
                        use_p = norm_p
                    esc = use_p.replace("'", "'\\''")
                    cf.write(f"file '{esc}'\n")

            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0",
                "-i", concat_txt,
                "-map", "0:v:0", "-map", "0:a:0",
                "-map_metadata", "0",
                "-c", "copy",
            ]
            if ext.lower() in (".mp4", ".mov", ".m4v"):
                cmd.extend(["-movflags", "+faststart+use_metadata_tags"])
                if first_info["apple_date"]:
                    cmd.extend(["-metadata", f"com.apple.quicktime.creationdate={first_info['apple_date']}"])
                if first_info["creation_time"]:
                    clean_ct = first_info["creation_time"].split(";")[0].strip()
                    cmd.extend(["-metadata", f"creation_time={clean_ct}"])
            cmd.append(spliced_tmp)

            res = subprocess.run(cmd, capture_output=True, text=True)
            if os.path.exists(concat_txt):
                os.remove(concat_txt)
            for np_f in norm_temps:
                if os.path.exists(np_f):
                    os.remove(np_f)

            expected_size = sum(os.path.getsize(x[0]) for x in grp)
            if res.returncode == 0 and os.path.exists(spliced_tmp) and os.path.getsize(spliced_tmp) >= expected_size * 0.90:
                os.makedirs(archive_seg_dir, exist_ok=True)
                orig_atime = os.path.getatime(first_p)
                orig_mtime = os.path.getmtime(first_p)
                for seg_p, seg_fn, _ in grp:
                    shutil.move(seg_p, os.path.join(archive_seg_dir, seg_fn))
                shutil.move(spliced_tmp, spliced_final)
                os.utime(spliced_final, (orig_atime, orig_mtime))
                spliced_outputs.append(spliced_final)
                ok_msg = f"✅ [SESSION AUTO-SPLICER] Merged {len(grp)} segments into '{spliced_fn}' ({total_dur:.1f}s)"
                if logger:
                    logger.info(ok_msg)
                else:
                    print(ok_msg)
            else:
                if os.path.exists(spliced_tmp):
                    os.remove(spliced_tmp)
        except Exception as e:
            if os.path.exists(concat_txt):
                os.remove(concat_txt)
            for np_f in norm_temps:
                if os.path.exists(np_f):
                    os.remove(np_f)
            if os.path.exists(spliced_tmp):
                os.remove(spliced_tmp)
            if logger:
                logger.warning(f"Session auto-splicer warning: {e}")

    return spliced_outputs


def _is_dead_or_postbattle_startup_frame(img_path, is_afk=False):
    """
    Returns True if a head/tail frame is:
    - Pitch black / fade-out (mean_b < 18)
    - Washed-out white flash (mean_b > 235)
    - A flat/dimmed modal overlay screen like 'Primal Lord defeated! / Confirm / Tap to close'
      or iOS Control Center blur where overall stddev < 14.0 or bottom HUD is covered (bot_std < 8.0 and edge_mean < 2.8).
    """
    try:
        from PIL import ImageFilter
        with Image.open(img_path) as im:
            gray = im.convert("L")
            w, h = gray.size
            st = ImageStat.Stat(gray)
            mean_b = st.mean[0]
            std_b = st.stddev[0]
            if mean_b < 18.0 or mean_b > 235.0:
                return True
            if std_b < 14.0:
                return True
            edges = gray.filter(ImageFilter.FIND_EDGES)
            edge_mean = ImageStat.Stat(edges).mean[0]
            bot_hud = gray.crop((0, int(h * 0.88), w, int(h * 0.99)))
            bot_std = ImageStat.Stat(bot_hud).stddev[0]
            if bot_std < 8.0 and edge_mean < 2.8:
                return True
            return False
    except Exception:
        return False


def detect_head_tail_trim_points(video_path, is_afk=False, max_head_trim=5.0, max_tail_trim=4.0):
    """
    Inspects the first `max_head_trim` seconds and last `max_tail_trim` seconds of `video_path`.
    Detects dead black frames, frozen startup/shutdown frames, or dimmed modal overlays
    ('Tap to close', iOS Control Center swipe).
    Returns `(trim_start_sec, trim_end_sec, reasons_list)`.
    """
    info = _probe_basic_info(video_path)
    dur = info["duration"]
    if dur < 30.0:
        return 0.0, dur, []

    reasons = []
    trim_start = 0.0
    trim_end = dur

    tmp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "trim_probe")
    os.makedirs(tmp_dir, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:24]

    # 1. Sample head frames at 0.2s, 1.0s, 2.0s, 3.0s, 4.0s
    head_probes = [0.2, 1.0, 2.0, 3.0, 4.0]
    last_bad_head = 0.0
    for ts in head_probes:
        if ts > max_head_trim:
            break
        fp = os.path.join(tmp_dir, f"head_{slug}_{ts}s.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-frames:v", "1", "-vf", "scale=360:-1", "-pix_fmt", "yuvj420p", "-update", "1", fp],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
        )
        if os.path.exists(fp):
            is_bad = _is_dead_or_postbattle_startup_frame(fp, is_afk=is_afk)
            try:
                os.remove(fp)
            except Exception:
                pass
            if is_bad:
                last_bad_head = ts
            else:
                break

    if last_bad_head >= 0.2:
        trim_start = min(max_head_trim, round(last_bad_head + 0.6, 2))
        reasons.append(f"Head dead/overlay screen trimmed (0.0s -> {trim_start:.1f}s)")

    # 2. Sample tail frames at dur-0.2s, dur-1.0s, dur-2.0s, dur-3.0s
    tail_probes = [0.2, 1.0, 2.0, 3.0]
    earliest_bad_tail_offset = 0.0
    for off in tail_probes:
        if off > max_tail_trim:
            break
        ts = max(0.0, dur - off)
        fp = os.path.join(tmp_dir, f"tail_{slug}_{off}s.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-frames:v", "1", "-vf", "scale=360:-1", "-pix_fmt", "yuvj420p", "-update", "1", fp],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
        )
        if os.path.exists(fp):
            is_bad = _is_dead_or_postbattle_startup_frame(fp, is_afk=is_afk)
            try:
                os.remove(fp)
            except Exception:
                pass
            if is_bad:
                earliest_bad_tail_offset = off
            else:
                break

    if earliest_bad_tail_offset >= 0.2:
        trim_end = max(trim_start + 15.0, round(dur - earliest_bad_tail_offset - 0.3, 2))
        reasons.append(f"Tail dead/overlay screen trimmed ({trim_end:.1f}s -> {dur:.1f}s)")

    return trim_start, trim_end, reasons


DEFEAT_KEYWORDS_MOBILE = [
    "battle advice",
    "mega boost",
    "increase heroes",
    "exclusive equipment boost",
    "chain afk proxy",
    "afk synergy battle",
    "forget to use your ultimate",
    "forget to deploy",
    "challenge failed",
    "battle failed",
]

DEFEAT_KEYWORDS_PC = [
    "you died",
    "mission failed",
    "quest failed",
    "party wiped",
    "game over",
    "wasted",
    "desynchronized",
    "return to last checkpoint",
    "load last save",
]


def _detect_ios_center_modal_popup(gray_im) -> str:
    """
    Detects dark-mode or light-mode iOS/iPadOS center modal alerts ('Low Battery',
    '10% battery remaining', '20% battery remaining', 'Low Power Mode', 'Storage Almost Full')
    by cropping the center modal region and running Tesseract on both normal and inverted-contrast views.
    """
    try:
        import pytesseract
        from PIL import ImageOps
        w, h = gray_im.size
        modal = gray_im.crop((int(w * 0.20), int(h * 0.30), int(w * 0.80), int(h * 0.68)))
        inv = ImageOps.autocontrast(ImageOps.invert(modal))
        norm = ImageOps.autocontrast(modal)
        txt = (pytesseract.image_to_string(inv, config="--psm 6") + " " + pytesseract.image_to_string(norm, config="--psm 6")).lower()
        for kw in ("low battery", "battery remaining", "10% bat", "20% bat", "low power mode", "storage almost full", "icloud storage"):
            if kw in txt:
                return kw
    except Exception:
        pass
    return ""


def _is_defeat_or_death_ocr(txt_lower, is_afk=False):
    """Returns matched defeat/death keyword if OCR text indicates a failed battle or death screen."""
    if not txt_lower:
        return None
    # Never classify a Victory or Stage Cleared screen as a defeat
    if any(vk in txt_lower for vk in ["victory", "stage cleared", "auto battle complete", "challenge successful", "level up!"]):
        if "battle advice" not in txt_lower and "mega boost" not in txt_lower and "you died" not in txt_lower:
            return None
    for kw in (DEFEAT_KEYWORDS_MOBILE + DEFEAT_KEYWORDS_PC):
        if kw in txt_lower:
            return kw
    # Standalone 'defeat' + ('retry' or 'tap to close')
    if "defeat" in txt_lower and ("retry" in txt_lower or "tap to close" in txt_lower or "replay" in txt_lower):
        return "defeat"
    return None


def detect_mid_video_dead_air_and_deaths(video_path, dur=0.0, is_afk=False, min_dead_air_sec=60.0, step_sec=6):
    """
    Fast parallel seek-based analyzer (v2.1) that scans `video_path` without decoding the full stream:
    1. Detects true Dead-Time / Frozen Stalls (>= `min_dead_air_sec`, default 60s) using 160x90 frame
       deltas and peak pixel difference so top-down/strategy/isometric gameplay with small moving sprites
       is NEVER falsely excised.
    2. Detects Battle Deaths / Defeat screens & Repeated Battle Retry Loops via OCR (`pytesseract`)
       and refines cut boundaries to 2-second precision so failed attempts and repeated wipes are excised.
    Returns `(cut_intervals, reasons_list)` where `cut_intervals` is a sorted, merged list of `(start_sec, end_sec)`.
    """
    from concurrent.futures import ThreadPoolExecutor
    from PIL import ImageChops
    import tempfile

    if dur <= 0.0:
        dur = _probe_basic_info(video_path).get("duration", 0.0)
    if dur < 60.0:
        return [], []

    try:
        import pytesseract
        has_ocr = True
    except Exception:
        has_ocr = False

    tmp_dir = tempfile.mkdtemp(prefix="sa_edit_scan_")
    timestamps = list(range(step_sec, int(dur) - step_sec, step_sec))

    def _grab_sample(ts):
        out = os.path.join(tmp_dir, f"s_{ts:05d}.jpg")
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", str(ts), "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=420:-1", "-pix_fmt", "yuvj420p", "-q:v", "5", out
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
            )
        except Exception:
            pass
        return ts, out

    raw_cuts = []
    reasons = []

    try:
        with ThreadPoolExecutor(max_workers=8) as ex:
            samples = list(ex.map(_grab_sample, timestamps))

        prev_state = None
        prev_norm_arr = None
        low_motion_streak = []
        static_cam_streak = []
        static_cam_cuts = []
        defeat_timestamps = []

        for ts, fp in samples:
            if not os.path.exists(fp):
                continue
            try:
                import numpy as np
                with Image.open(fp) as im_raw:
                    im = im_raw.convert("L")
                    w, h = im.size
                    full_small = im.resize((160, 90))
                    norm_arr = np.asarray(im.resize((160, 68)), dtype=np.float32)
                    norm_arr = (norm_arr - norm_arr.mean()) / (norm_arr.std() + 1e-5)
                    top_hud = im.crop((0, 0, w, int(h * 0.18))).resize((80, 20))
                    bot_hud = im.crop((0, int(h * 0.82), w, h)).resize((80, 20))

                    d_full, d_hud, max_diff = 99.0, 99.0, 255
                    norm_corr = 0.0
                    if prev_state is not None:
                        diff_im = ImageChops.difference(full_small, prev_state[0])
                        d_full = ImageStat.Stat(diff_im).mean[0]
                        max_diff = diff_im.getextrema()[1]
                        d_top = ImageStat.Stat(ImageChops.difference(top_hud, prev_state[1])).mean[0]
                        d_bot = ImageStat.Stat(ImageChops.difference(bot_hud, prev_state[2])).mean[0]
                        d_hud = (d_top + d_bot) / 2.0
                    if prev_norm_arr is not None:
                        norm_corr = float(np.mean(norm_arr * prev_norm_arr))
                    prev_state = (full_small, top_hud, bot_hud)
                    prev_norm_arr = norm_arr

                    # 1. Check True Frozen Screen / Disconnect Stall (requires genuinely static frame & HUD)
                    is_idle = (d_full < 0.35 and max_diff < 12 and d_hud < 0.25)
                    if is_idle:
                        low_motion_streak.append(ts)
                    else:
                        if len(low_motion_streak) * step_sec >= min_dead_air_sec:
                            s_cut = round(max(0.0, low_motion_streak[0] - step_sec + 1.5), 2)
                            e_cut = round(min(dur, low_motion_streak[-1] - 0.5), 2)
                            if (e_cut - s_cut) >= min_dead_air_sec - 2.0:
                                raw_cuts.append((s_cut, e_cut))
                                reasons.append(f"Excised {e_cut - s_cut:.1f}s dead-air/idle stall ({s_cut:.1f}s -> {e_cut:.1f}s)")
                        low_motion_streak = []

                    # 1b. Secondary Prolonged Static-Camera AFK Streak (>= 360s, brightness-normalized)
                    if not is_afk and dur >= 600.0:
                        if norm_corr >= 0.94 and d_hud < 0.80:
                            static_cam_streak.append(ts)
                        else:
                            if len(static_cam_streak) * step_sec >= 360.0:
                                sc0 = round(max(0.0, static_cam_streak[0] - step_sec + 2.0), 2)
                                sc1 = round(min(dur, static_cam_streak[-1] - 1.0), 2)
                                if (sc1 - sc0) >= 355.0:
                                    static_cam_cuts.append((sc0, sc1))
                            static_cam_streak = []

                    # 2. Check Battle Defeat / Death Screen OR iOS System Alert Popup ('Low Battery' / 'Low Power Mode') via OCR
                    if has_ocr:
                        modal_hit = _detect_ios_center_modal_popup(im)
                        if modal_hit:
                            s_pop = round(max(0.0, float(ts) - 4.0), 2)
                            e_pop = round(min(dur, float(ts) + 4.0), 2)
                            raw_cuts.append((s_pop, e_pop))
                            reasons.append(f"Excised iOS system popup ('{modal_hit}') ({s_pop:.1f}s -> {e_pop:.1f}s)")
                            continue
                        ocr_crop = im.crop((0, int(h * 0.12), w, int(h * 0.92)))
                        txt = pytesseract.image_to_string(ocr_crop, config="--psm 6").lower()
                        if any(bp in txt for bp in ("low battery", "battery remaining", "low power mode", "storage almost full", "stop recording")):
                            s_pop = round(max(0.0, float(ts) - 4.0), 2)
                            e_pop = round(min(dur, float(ts) + 4.0), 2)
                            raw_cuts.append((s_pop, e_pop))
                            reasons.append(f"Excised iOS system popup ('Low Battery' / 'Low Power Mode') ({s_pop:.1f}s -> {e_pop:.1f}s)")
                            continue
                        matched_kw = _is_defeat_or_death_ocr(txt, is_afk=is_afk)
                        if matched_kw:
                            defeat_timestamps.append((ts, matched_kw))
            except Exception:
                continue

        if len(low_motion_streak) * step_sec >= min_dead_air_sec:
            s_cut = round(max(0.0, low_motion_streak[0] - step_sec + 1.5), 2)
            e_cut = round(min(dur, low_motion_streak[-1] - 0.5), 2)
            if (e_cut - s_cut) >= min_dead_air_sec - 2.0:
                raw_cuts.append((s_cut, e_cut))
                reasons.append(f"Excised {e_cut - s_cut:.1f}s dead-air/idle stall ({s_cut:.1f}s -> {e_cut:.1f}s)")

        if len(static_cam_streak) * step_sec >= 360.0:
            sc0 = round(max(0.0, static_cam_streak[0] - step_sec + 2.0), 2)
            sc1 = round(min(dur, static_cam_streak[-1] - 1.0), 2)
            if (sc1 - sc0) >= 355.0:
                static_cam_cuts.append((sc0, sc1))
        if static_cam_cuts and sum(e - s for s, e in static_cam_cuts) < 0.60 * dur:
            for sc0, sc1 in static_cam_cuts:
                raw_cuts.append((sc0, sc1))
                reasons.append(f"Excised {sc1 - sc0:.1f}s static-camera AFK idle pause ({sc0:.1f}s -> {sc1:.1f}s)")

        # 3. Group and refine Battle Death / Retry Loop intervals
        if defeat_timestamps:
            # Cluster defeats that occur within <= 120s of each other (repeated deaths in same battle)
            clusters = []
            curr_cluster = [defeat_timestamps[0]]
            for item in defeat_timestamps[1:]:
                if (item[0] - curr_cluster[-1][0]) <= 120:
                    curr_cluster.append(item)
                else:
                    clusters.append(curr_cluster)
                    curr_cluster = [item]
            clusters.append(curr_cluster)

            for cl in clusters:
                first_defeat_ts = cl[0][0]
                last_defeat_ts = cl[-1][0]

                # Refine the exact end of the final defeat screen (+2s steps up to +14s)
                cut_end = float(last_defeat_ts + 3.0)
                if has_ocr:
                    for probe_t in range(last_defeat_ts + 2, min(int(dur), last_defeat_ts + 16), 2):
                        pf = os.path.join(tmp_dir, f"fine_{probe_t}.jpg")
                        subprocess.run(
                            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(probe_t), "-i", video_path, "-frames:v", "1", "-vf", "scale=360:-1", "-pix_fmt", "yuvj420p", pf],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6
                        )
                        if os.path.exists(pf):
                            with Image.open(pf) as pim:
                                p_txt = pytesseract.image_to_string(pim.convert("L"), config="--psm 6").lower()
                            if _is_defeat_or_death_ocr(p_txt, is_afk=is_afk):
                                cut_end = float(probe_t + 2.0)
                            else:
                                break

                if is_afk:
                    # Genre-Aware Policy for AFK Journey (Tactical Strategy RPG):
                    # - Single defeat: RETAIN in full so viewers see the initial wipe and tactical formation recalibration.
                    # - Repeated defeats (>= 2 in same battle window): RETAIN the first attempt + Defeat #1 screen
                    #   (up to first_defeat_ts + 4.0s) to establish the strategic wall, then EXCISE only the redundant
                    #   subsequent failed retries up to cut_end (right before the final winning adjustment).
                    if len(cl) >= 2 and (last_defeat_ts - first_defeat_ts) >= 12:
                        cut_start = min(cut_end - 6.0, float(first_defeat_ts + 4.0))
                        if (cut_end - cut_start) >= 8.0:
                            raw_cuts.append((round(cut_start, 2), round(cut_end, 2)))
                            reasons.append(
                                f"AFK Tactical Edit: Kept initial defeat @ {first_defeat_ts}s for narrative context; "
                                f"excised {len(cl) - 1} redundant failed retry attempt(s) ({cut_start:.1f}s -> {cut_end:.1f}s)"
                            )
                else:
                    # Genre-Aware Policy for Traditional Action / Open-World RPGs (Witcher 3, Crimson Desert, Spider-Man 2, etc.):
                    # - Excise both single deaths and repeated death cycles so tedious checkpoint reloads never break immersion.
                    cut_start = max(0.0, float(first_defeat_ts - 24.0))
                    raw_cuts.append((round(cut_start, 2), round(cut_end, 2)))
                    if len(cl) >= 2 and (last_defeat_ts - first_defeat_ts) >= 12:
                        reasons.append(
                            f"RPG Cinematic Edit: Excised repeated death/retry cycle ({len(cl)} deaths, {cut_start:.1f}s -> {cut_end:.1f}s)"
                        )
                    else:
                        reasons.append(
                            f"RPG Cinematic Edit: Excised failed attempt & death screen ({cut_start:.1f}s -> {cut_end:.1f}s)"
                        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Sort and merge overlapping or adjacent cut intervals (within 3.0s)
    if not raw_cuts:
        return [], []
    raw_cuts.sort(key=lambda x: x[0])
    merged = [raw_cuts[0]]
    for s, e in raw_cuts[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e + 3.0:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))

    return merged, reasons


def detect_mid_video_freezes(video_path, min_freeze_sec=20.0):
    """Backwards-compatible wrapper around detect_mid_video_dead_air_and_deaths."""
    cuts, _ = detect_mid_video_dead_air_and_deaths(video_path, min_dead_air_sec=min_freeze_sec)
    return cuts


IOS_APP_LABELS = (
    "safari", "messages", "facetime", "app store", "settings", "photos",
    "camera", "calendar", "notes", "reminders", "clock", "weather",
    "podcasts", "shortcuts", "files", "find my", "contacts", "mail",
    "maps", "youtube", "discord", "netflix", "tiktok", "reddit",
    "chrome", "gmail", "goodnotes", "notability", "procreate", "spotify",
    "apple tv", "calculator", "passwords", "freeform", "voice memos",
    "garageband", "imovie", "pages", "numbers", "keynote", "testflight",
    "yt studio", "productivity", "lifestyle", "entertainment", "action games",
    "books", "fantasy",
)

IOS_SYSTEM_PHRASES = (
    "no older notifications", "notification center", "screen recording",
    "stop recording", "do not disturb", "stage manager", "screen mirroring",
    "slide to power off", "swipe up to unlock", "enter passcode",
    "control center", "airdrop", "ask gemini", "recent episodes",
    "launch podcasts to enable", "my teams", "big ten", "mostly cloudy",
    "low battery", "battery remaining", "low power mode", "10% battery",
    "20% battery", "storage almost full", "icloud storage", "software update",
    "trust this computer", "allow paste",
)


def _is_ios_homescreen_ocr(full_txt_lower: str, top_bar_txt_lower: str = "") -> str:
    """Returns reason string if OCR text matches iPadOS/iOS Home Screen, App Switcher, or Control Center."""
    if not full_txt_lower and not top_bar_txt_lower:
        return ""
    for sp in IOS_SYSTEM_PHRASES:
        if sp in full_txt_lower or sp in top_bar_txt_lower:
            return f"iOS/iPadOS system overlay ('{sp}')"
    matched_apps = [app for app in IOS_APP_LABELS if re.search(rf"\b{re.escape(app)}\b", full_txt_lower)]
    if len(matched_apps) >= 2:
        return f"iPadOS/iOS Home Screen app icons ({', '.join(matched_apps[:3])})"
    # Check iPadOS top-left status bar date pattern (e.g. 'Fri Oct 30', 'Thu Oct 29', 'Sat Oct 31')
    if re.search(r"\b(?:mon|tue|wed|thu|fri|sat|sun)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+\d{1,2}\b", top_bar_txt_lower):
        if not any(gk in full_txt_lower for gk in ("resonating", "mystic", "noble path", "victory", "battle", "confirm", "growth")):
            return "iPadOS status bar & Home Screen"
    return ""


def _load_gemini_key_for_editor() -> str:
    val = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    env_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not val and os.path.exists(env_p):
        try:
            with open(env_p) as f:
                for line in f:
                    ls = line.strip()
                    if ls.startswith("GEMINI_API_KEY=") or ls.startswith("GOOGLE_API_KEY="):
                        val = ls.split("=", 1)[1].strip(' "\'')
                        if val:
                            break
        except Exception:
            pass
    return val or ""


def detect_ios_homescreen_excursions(video_path: str, dur: float = 0.0, step_sec: int = 2):
    """
    Scans an iPad/iOS screen recording (`ScreenRecording_...` / AFK Journey) at 2-second resolution
    across the full duration (0s -> dur) to detect ANY excursion to the iPad/iOS Home Screen,
    App Switcher, Control Center, Notification Center, or non-game app:
      1. Fast parallel 2-second sampling with full-frame + status-bar Tesseract OCR and scene-shift tracking.
      2. Gemini Vision (`gemini-2.5-flash` / `gemini-3-flash-preview`) contact-sheet inspection of all
         scene-shift neighborhoods + uniform checkpoints (catches icon-only iPadOS Docks, wallpapers,
         and brief 1-5s swipes to the Home Screen even when zero text labels are visible).
      3. High-precision `0.5s` boundary refinement around every detected excursion with a `0.5s` safety
         pad on both ends so not a single frame of the Home Screen or swipe-out transition remains.
    Returns `(cut_intervals, reasons_list)`.
    """
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    from PIL import ImageChops, ImageDraw

    if dur <= 0.0:
        dur = _probe_basic_info(video_path).get("duration", 0.0)
    if dur < 10.0:
        return [], []

    try:
        import pytesseract
        has_ocr = True
    except Exception:
        has_ocr = False

    tmp_dir = tempfile.mkdtemp(prefix="sa_ios_homescreen_")
    timestamps = [round(float(t), 1) for t in range(1, max(2, int(dur)), step_sec)]
    if 0.4 not in timestamps:
        timestamps.insert(0, 0.4)
    if round(dur - 0.4, 1) > timestamps[-1]:
        timestamps.append(round(dur - 0.4, 1))

    def _grab_frame(ts):
        out = os.path.join(tmp_dir, f"hs_{int(ts*10):06d}.jpg")
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", str(ts), "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=640:-1", "-pix_fmt", "yuvj420p", "-q:v", "5", out
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
            )
        except Exception:
            pass
        return ts, out

    flagged_hits = {}  # ts -> reason
    scene_shift_times = set()
    frame_map = {}
    frame_hists = {}
    top_bar_stats = {}
    diff_vals = {}

    def _hist16(gray_img):
        raw_h = gray_img.histogram()
        tot = float(sum(raw_h) or 1)
        return [sum(raw_h[i * 16:(i + 1) * 16]) / tot for i in range(16)]

    try:
        with ThreadPoolExecutor(max_workers=8) as ex:
            samples = list(ex.map(_grab_frame, timestamps))

        prev_small = None
        for ts, fp in samples:
            if not os.path.exists(fp):
                continue
            frame_map[ts] = fp
            try:
                with Image.open(fp) as im_raw:
                    gray = im_raw.convert("L")
                    w, h = gray.size
                    frame_hists[ts] = _hist16(gray)
                    tb_stat = ImageStat.Stat(gray.crop((0, 0, w, max(12, int(h * 0.04)))))
                    top_bar_stats[ts] = (float(tb_stat.mean[0]), float(tb_stat.stddev[0]))

                    small = gray.resize((96, 160))
                    if prev_small is not None:
                        d_val = float(ImageStat.Stat(ImageChops.difference(small, prev_small)).mean[0])
                        diff_vals[ts] = d_val
                        if d_val >= 8.0:
                            scene_shift_times.add(ts)
                    prev_small = small

                    if has_ocr and (ts in scene_shift_times or int(ts) % 4 == 1 or ts < 10.0 or ts > dur - 10.0):
                        modal_hit = _detect_ios_center_modal_popup(gray)
                        if modal_hit:
                            flagged_hits[ts] = f"iOS system alert popup ('{modal_hit}')"
                            continue
                        full_txt = pytesseract.image_to_string(gray, config="--psm 6").lower()
                        top_txt = pytesseract.image_to_string(gray.crop((0, 0, w, max(16, int(h * 0.06)))), config="--psm 6").lower()
                        ocr_reason = _is_ios_homescreen_ocr(full_txt, top_txt)
                        if ocr_reason:
                            flagged_hits[ts] = ocr_reason
            except Exception:
                continue

        # Local histogram & top-bar anomaly detector ($0.00): only escalate to Gemini Vision on real anomalies
        med_hist = None
        local_visual_anomalies = set()
        if frame_hists:
            hist_vals = list(frame_hists.values())
            n_h = len(hist_vals)
            med_hist = [sorted(hv[b] for hv in hist_vals)[n_h // 2] for b in range(16)]
            tb_means = sorted(v[0] for v in top_bar_stats.values())
            med_top_mean = tb_means[len(tb_means) // 2] if tb_means else 50.0
            for ts_k, hv in frame_hists.items():
                d_v = diff_vals.get(ts_k, 0.0)
                hist_l1 = sum(abs(a - b) for a, b in zip(hv, med_hist))
                tb_m, tb_s = top_bar_stats.get(ts_k, (med_top_mean, 20.0))
                if (
                    (d_v >= 15.0 and hist_l1 >= 0.35)
                    or (abs(tb_m - med_top_mean) >= 35.0 and (tb_m > 185.0 or (tb_s < 8.0 and d_v >= 12.0)))
                    or ((ts_k <= 4.0 or ts_k >= dur - 4.0) and d_v >= 14.0)
                ):
                    local_visual_anomalies.add(ts_k)

        vision_candidates = sorted({
            ts for ts in frame_map
            if any(abs(ts - at) <= 2.0 for at in local_visual_anomalies)
        })

        api_key = _load_gemini_key_for_editor()
        if api_key and local_visual_anomalies and vision_candidates:
            try:
                from google import genai
                client = genai.Client(api_key=api_key)
                # Pack up to 36 frames per contact-sheet grid (6x6 tiles) so even a 30m video takes only 4-6 grids
                batch_size = 36
                for b_idx in range(0, len(vision_candidates), batch_size):
                    batch_ts = vision_candidates[b_idx:b_idx + batch_size]
                    cols = 6
                    rows = (len(batch_ts) + cols - 1) // cols
                    tile_w, tile_h = 220, 320
                    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (12, 12, 16))
                    draw = ImageDraw.Draw(sheet)
                    for i, ts_val in enumerate(batch_ts):
                        r_i, c_i = divmod(i, cols)
                        x0, y0 = c_i * tile_w, r_i * tile_h
                        try:
                            with Image.open(frame_map[ts_val]) as tim:
                                t_resized = tim.convert("RGB").resize((tile_w - 4, tile_h - 26))
                                sheet.paste(t_resized, (x0 + 2, y0 + 24))
                        except Exception:
                            pass
                        draw.rectangle([x0, y0, x0 + tile_w, y0 + 22], fill=(0, 0, 0))
                        draw.text((x0 + 6, y0 + 4), f"T={ts_val:.1f}s", fill=(255, 230, 0))

                    prompt = (
                        "Inspect this contact sheet of timestamped frames (labeled T=...s) from an iPad/iOS screen recording of the game AFK Journey.\n"
                        "Identify ANY frame that shows:\n"
                        "- An iOS/iPadOS system alert popup such as 'Low Battery' ('10% battery remaining', '20% battery remaining', 'Low Power Mode', 'Close')\n"
                        "- The iPad/iOS Home Screen (app icons, widgets, wallpaper, or bottom iPadOS Dock)\n"
                        "- The iPadOS App Switcher / Multitasking view (shrunk app card windows on wallpaper)\n"
                        "- iOS/iPadOS Control Center, Notification Center, Lock Screen, Settings, Safari, or any non-game screen\n"
                        "- Any swipe-up transition leaving the game to the iPad Home Screen.\n"
                        "Do NOT flag normal in-game AFK Journey gameplay, menus, dialogues, map screens, or loading screens.\n"
                        "Return ONLY valid JSON in the exact format: {\"homescreen_timestamps\": [list of float T values from the labels]} (use [] if all frames are clean inside AFK Journey)."
                    )
                    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
                    for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                        try:
                            res = guarded_generate_content(
                                client,
                                model=_m,
                                contents=[sheet, prompt],
                                task="video_editor_ios",
                                thinking_budget=0,
                                max_output_tokens=256,
                            )
                            if res and res.text:
                                m_json = re.search(r"\{.*\}", res.text, re.S)
                                if m_json:
                                    parsed = json.loads(m_json.group(0))
                                    for hit_t in parsed.get("homescreen_timestamps", []):
                                        try:
                                            ht = float(hit_t)
                                            closest = min(batch_ts, key=lambda x: abs(x - ht))
                                            if abs(closest - ht) <= 1.5:
                                                flagged_hits.setdefault(closest, "iPad/iOS Home Screen or System UI (Gemini Vision verified)")
                                        except Exception:
                                            pass
                                break
                        except GeminiBudgetExceeded:
                            break
                        except Exception:
                            continue
            except Exception:
                pass

        if not flagged_hits:
            return [], []

        # Group flagged timestamps within <= 20s into excursion clusters and refine to 0.5s precision
        sorted_hits = sorted(flagged_hits.keys())
        clusters = [[sorted_hits[0]]]
        for ht in sorted_hits[1:]:
            if ht - clusters[-1][-1] <= 20.0:
                clusters[-1].append(ht)
            else:
                clusters.append([ht])

        refined_cuts = []
        reasons = []
        for cl in clusters:
            c_start_rough = cl[0]
            c_end_rough = cl[-1]
            reason_label = flagged_hits[cl[0]]

            # Extract 0.5-second frames across [c_start_rough - 5.0s, c_end_rough + 5.0s] to find exact 0.5s cut points
            w_s = max(0.0, round(c_start_rough - 5.0, 1))
            w_e = min(round(dur, 1), round(c_end_rough + 5.0, 1))
            fine_ts_list = []
            cur_t = w_s
            while cur_t <= w_e + 0.05:
                fine_ts_list.append(round(cur_t, 1))
                cur_t += 0.5

            with ThreadPoolExecutor(max_workers=8) as ex:
                fine_samples = list(ex.map(_grab_frame, fine_ts_list))

            fine_valid = [(t, p) for t, p in fine_samples if os.path.exists(p)]
            exact_start = max(0.0, c_start_rough - float(step_sec))
            exact_end = min(dur, c_end_rough + float(step_sec))

            # Local 0.5s boundary refinement first ($0.00): OCR + modal + histogram divergence
            local_bad_ts = []
            for t_v, f_p in fine_valid:
                try:
                    with Image.open(f_p) as f_im:
                        fg_l = f_im.convert("L")
                        fw, fh = fg_l.size
                        is_bad = bool(_detect_ios_center_modal_popup(fg_l))
                        if not is_bad and has_ocr:
                            ftxt = pytesseract.image_to_string(fg_l, config="--psm 6").lower()
                            ttxt = pytesseract.image_to_string(fg_l.crop((0, 0, fw, max(16, int(fh * 0.06)))), config="--psm 6").lower()
                            is_bad = bool(_is_ios_homescreen_ocr(ftxt, ttxt))
                        if not is_bad and med_hist is not None:
                            h_l1 = sum(abs(a - b) for a, b in zip(_hist16(fg_l), med_hist))
                            if h_l1 >= 0.35:
                                is_bad = True
                        if is_bad:
                            local_bad_ts.append(t_v)
                except Exception:
                    continue

            local_boundary_clean = False
            if local_bad_ts and fine_valid:
                has_clean_before = (fine_valid[0][0] < local_bad_ts[0]) or local_bad_ts[0] <= 1.0
                has_clean_after = (fine_valid[-1][0] > local_bad_ts[-1]) or local_bad_ts[-1] >= (dur - 1.0)
                if has_clean_before and has_clean_after:
                    exact_start = float(local_bad_ts[0])
                    exact_end = float(local_bad_ts[-1])
                    local_boundary_clean = True

            if api_key and fine_valid and not local_boundary_clean:
                try:
                    from google import genai
                    client = genai.Client(api_key=api_key)
                    cols = 6
                    rows = (len(fine_valid) + cols - 1) // cols
                    tile_w, tile_h = 220, 320
                    f_sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (12, 12, 16))
                    f_draw = ImageDraw.Draw(f_sheet)
                    for i, (t_v, f_p) in enumerate(fine_valid):
                        r_i, c_i = divmod(i, cols)
                        x0, y0 = c_i * tile_w, r_i * tile_h
                        try:
                            with Image.open(f_p) as tim:
                                f_sheet.paste(tim.convert("RGB").resize((tile_w - 4, tile_h - 26)), (x0 + 2, y0 + 24))
                        except Exception:
                            pass
                        f_draw.rectangle([x0, y0, x0 + tile_w, y0 + 22], fill=(0, 0, 0))
                        f_draw.text((x0 + 6, y0 + 4), f"T={t_v:.1f}s", fill=(0, 255, 180))

                    f_prompt = (
                        "These 0.5-second frames capture the moment an iPad screen recording shows an iOS system popup ('Low Battery' / 'Low Power Mode'), Home Screen, App Switcher, or Control Center.\n"
                        "Find:\n"
                        "1. `first_bad_t`: the FIRST timestamp T where the iOS system popup ('Low Battery' / dimmed overlay) or Home Screen swipe begins.\n"
                        "2. `last_bad_t`: the LAST timestamp T before the popup/overlay is completely dismissed and the screen is 100% back inside normal AFK Journey gameplay.\n"
                        "Return ONLY valid JSON: {\"first_bad_t\": float, \"last_bad_t\": float}."
                    )
                    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
                    for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                        try:
                            f_res = guarded_generate_content(
                                client,
                                model=_m,
                                contents=[f_sheet, f_prompt],
                                task="video_editor_ios",
                                thinking_budget=0,
                                max_output_tokens=256,
                            )
                            if f_res and f_res.text:
                                m_j = re.search(r"\{.*\}", f_res.text, re.S)
                                if m_j:
                                    fparsed = json.loads(m_j.group(0))
                                    if fparsed.get("first_bad_t") is not None and fparsed.get("last_bad_t") is not None:
                                        exact_start = float(fparsed["first_bad_t"])
                                        exact_end = float(fparsed["last_bad_t"])
                                break
                        except GeminiBudgetExceeded:
                            break
                        except Exception:
                            continue
                except Exception:
                    pass

            # Pad by 0.6s on both sides to guarantee zero transition/swipe frames remain
            cut_s = max(0.0, round(exact_start - 0.6, 2))
            cut_e = min(round(dur, 2), round(exact_end + 0.6, 2))
            if cut_s <= 2.5:
                cut_s = 0.0
            if cut_e >= dur - 2.5:
                cut_e = round(dur, 2)
            if cut_e > cut_s + 0.5:
                refined_cuts.append((cut_s, cut_e))
                reasons.append(
                    f"Excised iPad/iOS Home Screen excursion ({cut_s:.1f}s -> {cut_e:.1f}s, {cut_e - cut_s:.1f}s removed: {reason_label})"
                )

        if not refined_cuts:
            return [], []
        refined_cuts.sort(key=lambda x: x[0])
        merged = [refined_cuts[0]]
        for s, e in refined_cuts[1:]:
            prev_s, prev_e = merged[-1]
            if s <= prev_e + 2.0:
                merged[-1] = (prev_s, max(prev_e, e))
            else:
                merged.append((s, e))
        return merged, reasons
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _probe_window_audio_rms_db(video_path: str, start_sec: float, duration_sec: float = 6.5) -> float:
    """Fast probe returning mean RMS audio level (dBFS) over [start_sec, start_sec + duration_sec]."""
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-hide_banner",
                "-ss", f"{max(0.0, float(start_sec)):.2f}",
                "-t", f"{max(1.0, float(duration_sec)):.2f}",
                "-i", video_path,
                "-vn", "-af", "astats=metadata=0:reset=0",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=8,
        )
        rms_vals = []
        for m in re.finditer(r"RMS level dB:\s*(-?[0-9]+(?:\.[0-9]+)?|-inf)", res.stderr or "", re.IGNORECASE):
            val_s = m.group(1).lower()
            if val_s != "-inf":
                try:
                    rms_vals.append(float(val_s))
                except Exception:
                    pass
        if rms_vals:
            return round(sum(rms_vals) / len(rms_vals), 2)
    except Exception:
        pass
    return -40.0


def detect_opening_menu_or_loading_trim_sec(
    video_path: str,
    start_offset: float = 0.0,
    max_scan_sec: float = 45.0,
    min_dead_sec: float = 6.0,
) -> float:
    """
    Scans the leading window at 1 fps (160x90 grayscale rawvideo) to detect static title menus
    or dark/unresponsive loading screens right before live gameplay begins. Returns the exact
    live gameplay start timestamp (rounded float) or `round(start_offset, 2)` when active motion starts early.
    """
    base_off = round(float(start_offset or 0.0), 2)
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{base_off:.2f}",
                "-t", f"{max(8.0, float(max_scan_sec)):.2f}",
                "-i", video_path,
                "-vf", "fps=1,scale=160:90,format=gray",
                "-f", "rawvideo", "pipe:1",
            ],
            capture_output=True,
            timeout=25,
        )
        raw = res.stdout or b""
        frame_bytes = 160 * 90
        num_frames = len(raw) // frame_bytes
        if num_frames < int(min_dead_sec) + 2:
            return base_off

        import numpy as np
        frames = np.frombuffer(raw[:num_frames * frame_bytes], dtype=np.uint8).reshape((num_frames, 90, 160)).astype(np.float32)
        consec_live = 0
        for idx in range(1, num_frames):
            f_cur = frames[idx]
            f_prev = frames[idx - 1]
            diff = float(np.mean(np.abs(f_cur - f_prev)))
            if float(np.std(f_cur)) >= 12.0 and float(np.mean(f_cur)) >= 16.0 and diff >= 3.2:
                consec_live += 1
                if consec_live >= 2:
                    live_idx = idx - 1
                    if live_idx >= int(min_dead_sec) and live_idx <= 40:
                        return round(base_off + float(live_idx) - 0.5, 2)
                    return base_off
            else:
                consec_live = 0
    except Exception:
        pass
    return base_off


def find_climax_cold_open_window(
    video_path,
    dur=0.0,
    trim_start=0.0,
    trim_end=0.0,
    excluded_intervals=None,
    hook_duration_sec: float = 7.0,
):
    """
    Scans mid-to-late episode gameplay (20% -> 86% of duration, excluding the opening 60s
    and final 30s) using 3-frame motion/saturation/edge analysis + audio RMS energy scoring
    to select a crisp 6.5-7.5s Cold-Open Teaser Hook when the raw opening is slow/calm.
    Returns `(climax_start, climax_end)` or `None`.
    """
    import tempfile
    from PIL import ImageChops, ImageFilter

    hook_dur = max(6.5, min(7.5, float(hook_duration_sec or 7.0)))
    if dur <= 0.0:
        dur = _probe_basic_info(video_path).get("duration", 0.0)
    if dur < 180.0:
        return None

    if trim_end <= 0.0:
        trim_end = dur
    excluded_intervals = excluded_intervals or []

    tmp_dir = tempfile.mkdtemp(prefix="sa_climax_hook_")
    try:
        # 1. Check opening energy across trim_start + 1s, + 3.5s, + 6.0s + audio RMS
        open_frames = []
        for idx_o, dt_o in enumerate((1.0, 3.5, 6.0)):
            f_o = os.path.join(tmp_dir, f"open_{idx_o}.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{trim_start + dt_o:.2f}", "-i", video_path, "-frames:v", "1", "-vf", "scale=320:-1", "-q:v", "5", f_o],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
            )
            if os.path.exists(f_o):
                open_frames.append(f_o)

        opening_score = 0.0
        if len(open_frames) >= 2:
            open_motions = []
            edge_open = 0.0
            for j in range(len(open_frames) - 1):
                with Image.open(open_frames[j]) as im1, Image.open(open_frames[j + 1]) as im2:
                    g1, g2 = im1.convert("L").resize((64, 36)), im2.convert("L").resize((64, 36))
                    open_motions.append(ImageStat.Stat(ImageChops.difference(g1, g2)).mean[0])
                    if j == 0:
                        edge_open = ImageStat.Stat(g2.filter(ImageFilter.FIND_EDGES)).stddev[0]
            open_rms = _probe_window_audio_rms_db(video_path, trim_start, duration_sec=6.0)
            open_audio_bonus = max(0.0, min(14.0, (open_rms + 36.0) * 0.65))
            avg_open_motion = sum(open_motions) / max(1, len(open_motions))
            opening_score = (avg_open_motion * 1.6) + (edge_open * 0.5) + open_audio_bonus

        # 2. Sample 12 candidate windows across 20% -> 86% of video (never first 60s or last 30s)
        search_start = max(trim_start + 60.0, dur * 0.20)
        search_end = min(trim_end - 30.0 - hook_dur, dur * 0.86)
        if search_end <= search_start + 20.0:
            return None

        num_candidates = 12
        step = (search_end - search_start) / float(num_candidates)
        best_window = None
        best_score = opening_score * 1.25  # Only prepend cold-open if climax significantly outperforms raw opening

        for idx in range(num_candidates):
            cand_t = round(search_start + idx * step, 1)
            if any((cand_t + hook_dur + 1.0 >= es and cand_t - 2.0 <= ee) for es, ee in excluded_intervals):
                continue

            c_imgs = []
            for s_idx, sub_off in enumerate((0.0, 2.5, 5.0)):
                fc = os.path.join(tmp_dir, f"c_{idx}_{s_idx}.jpg")
                subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{cand_t + sub_off:.2f}", "-i", video_path, "-frames:v", "1", "-vf", "scale=320:-1", "-q:v", "5", fc],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
                )
                if os.path.exists(fc):
                    c_imgs.append(fc)

            if len(c_imgs) < 2:
                continue

            grays = []
            lums = []
            edges_list = []
            sats = []
            for fc in c_imgs:
                with Image.open(fc) as ic:
                    g = ic.convert("L").resize((64, 36))
                    grays.append(g)
                    lums.append(ImageStat.Stat(g).mean[0])
                    edges_list.append(ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).stddev[0])
                    sats.append(ImageStat.Stat(ic.convert("HSV")).mean[1])

            avg_lum = sum(lums) / len(lums)
            if avg_lum < 16.0 or avg_lum > 240.0:
                continue

            pair_diffs = [
                ImageStat.Stat(ImageChops.difference(grays[k], grays[k + 1])).mean[0]
                for k in range(len(grays) - 1)
            ]
            avg_motion = sum(pair_diffs) / max(1, len(pair_diffs))
            if avg_motion < 9.0:
                continue

            rms_db = _probe_window_audio_rms_db(video_path, cand_t, duration_sec=hook_dur)
            audio_bonus = max(0.0, min(14.0, (rms_db + 36.0) * 0.65))
            edges = sum(edges_list) / len(edges_list)
            sat = sum(sats) / len(sats)
            score = (avg_motion * 1.8) + (edges * 0.55) + (sat * 0.15) + audio_bonus

            if score > best_score:
                best_score = score
                best_window = (round(cand_t, 2), round(cand_t + hook_dur, 2))

        return best_window
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _snap_cut_to_keyframes(video_path: str, start_s: float, end_s: float, sp_prof: dict = None) -> tuple:
    """Snaps a keep-segment [start_s, end_s] to exact ffprobe IDR/keyframe PTS timestamps for clean -c copy concat."""
    try:
        from voice_intro_outro_mixer import find_keyframe_near
        s_kf = float(start_s)
        e_kf = float(end_s)
        if start_s > 0.5:
            cand_after = find_keyframe_near(video_path, start_s, after=True)
            cand_before = find_keyframe_near(video_path, start_s, after=False)
            # Prefer starting on a keyframe at/after start_s (up to 3.5s) unless speech would be clipped
            if cand_after - start_s <= 3.5:
                clips_speech = False
                if sp_prof and sp_prof.get("has_live_commentary"):
                    from audio_mastering import overlaps_speech
                    clips_speech = overlaps_speech(start_s, cand_after, sp_prof, pad=0.5)
                s_kf = cand_before if clips_speech else cand_after
            elif start_s - cand_before <= 3.5:
                s_kf = cand_before
        cand_end = find_keyframe_near(video_path, end_s, after=False)
        if end_s - cand_end <= 3.5 and cand_end > s_kf + 2.0:
            if sp_prof and sp_prof.get("has_live_commentary"):
                from audio_mastering import overlaps_speech
                if overlaps_speech(cand_end, end_s, sp_prof, pad=0.5):
                    cand_end_after = find_keyframe_near(video_path, end_s, after=True)
                    if cand_end_after - end_s <= 3.5:
                        cand_end = cand_end_after
            e_kf = cand_end
        if e_kf > s_kf + 2.0:
            return round(s_kf, 3), round(e_kf, 3)
    except Exception:
        pass
    return start_s, end_s


AMBIANCE_FILENAME_KEYWORDS = (
    "ambience", "ambiance", "soundscape", "timelapse", "time_lapse",
    "day_to_night", "day-to-night", "sleep_ambience", "relaxing_views", "ambient_archive",
)


def detect_ambiance_recording(video_path: str, game_title: str = "") -> dict:
    """
    Identifies long scenic/day-to-night Ambiance Archive recordings via filename tags
    OR brightness-normalized static-camera structural correlation across 8 frames
    (requiring speech-free audio so live-commentary episodes are never misclassified).
    """
    fn_low = os.path.basename(video_path or "").lower()
    g_low = (game_title or "").lower()
    is_afk = fn_low.startswith("screenrecording_") or "afk journey" in g_low

    info = _probe_basic_info(video_path) if (video_path and os.path.exists(video_path)) else {}
    dur = float(info.get("duration", 0.0) or 0.0)
    w = int(info.get("width", 1920) or 1920)
    h = int(info.get("height", 1080) or 1080)

    if any(k in fn_low for k in AMBIANCE_FILENAME_KEYWORDS):
        return {
            "is_ambiance": True,
            "reason": "filename_tag",
            "median_corr": 1.0,
            "static_ratio": 1.0,
            "duration_sec": round(dur, 1),
        }

    if dur < 1800.0 or is_afk or h > w or not os.path.exists(video_path):
        return {
            "is_ambiance": False,
            "reason": "not_long_landscape",
            "median_corr": 0.0,
            "static_ratio": 0.0,
            "duration_sec": round(dur, 1),
        }

    try:
        import numpy as np
        fracs = (0.05, 0.18, 0.31, 0.44, 0.57, 0.70, 0.83, 0.94)
        tmp_dir = tempfile.mkdtemp(prefix="sa_amb_chk_")
        frames = []
        try:
            def _grab_amb(frac_idx):
                ts = max(1, int(dur * fracs[frac_idx]))
                out_p = os.path.join(tmp_dir, f"a_{frac_idx}.jpg")
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(ts), "-i", video_path,
                        "-frames:v", "1", "-vf", "scale=160:68", "-pix_fmt", "yuvj420p", "-update", "1", out_p,
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12,
                )
                return out_p

            with ThreadPoolExecutor(max_workers=8) as ex:
                paths = list(ex.map(_grab_amb, range(len(fracs))))
            for p_img in paths:
                if os.path.exists(p_img):
                    arr = np.asarray(Image.open(p_img).convert("L"), dtype=np.float32)
                    arr = (arr - arr.mean()) / (arr.std() + 1e-5)
                    frames.append(arr)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        if len(frames) < 4:
            return {"is_ambiance": False, "reason": "insufficient_frames", "median_corr": 0.0, "static_ratio": 0.0, "duration_sec": round(dur, 1)}

        corrs = [float(np.mean(frames[i] * frames[i + 1])) for i in range(len(frames) - 1)]
        median_corr = float(np.median(corrs))
        static_ratio = sum(1 for c in corrs if c >= 0.70) / float(len(corrs))

        # Pause Menu Guard: reject completely frozen UI menus before ever classifying as Ambience
        if median_corr >= 0.992:
            return {
                "is_ambiance": False,
                "is_pause_menu": True,
                "reason": f"frozen_pause_menu_detected (corr_med={median_corr:.4f}, static={static_ratio:.0%})",
                "median_corr": round(median_corr, 4),
                "static_ratio": round(static_ratio, 3),
                "duration_sec": round(dur, 1),
            }

        if median_corr >= 0.74 and static_ratio >= 0.75:
            # OCR sanity check on middle frame to catch pause screens whose background shifts slightly
            try:
                mid_tmp = tempfile.mkdtemp(prefix="sa_pause_ocr_")
                mid_img = os.path.join(mid_tmp, "mid.jpg")
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(int(dur * 0.5)), "-i", video_path,
                        "-frames:v", "1", "-vf", "scale=960:-1", "-q:v", "4", mid_img,
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                )
                if os.path.exists(mid_img):
                    from game_vision_extractor import run_local_ocr_on_image
                    ocr_low = str(run_local_ocr_on_image(mid_img) or "").lower()
                    if (
                        ("photo studio" in ocr_low and "settings" in ocr_low)
                        or ("map" in ocr_low and "store" in ocr_low and "settings" in ocr_low)
                        or ("resume" in ocr_low and "settings" in ocr_low and "quit" in ocr_low)
                    ):
                        shutil.rmtree(mid_tmp, ignore_errors=True)
                        return {
                            "is_ambiance": False,
                            "is_pause_menu": True,
                            "reason": f"frozen_pause_menu_ocr_detected (corr_med={median_corr:.3f})",
                            "median_corr": round(median_corr, 3),
                            "static_ratio": round(static_ratio, 3),
                            "duration_sec": round(dur, 1),
                        }
                shutil.rmtree(mid_tmp, ignore_errors=True)
            except Exception:
                pass
            has_live = False
            try:
                from audio_mastering import detect_live_voice_commentary
                lv = detect_live_voice_commentary(video_path, game_title=game_title)
                has_live = bool(lv.get("has_live_commentary", False))
            except Exception:
                has_live = False
            if not has_live:
                return {
                    "is_ambiance": True,
                    "reason": f"static_camera_ambiance (corr_med={median_corr:.2f}, static={static_ratio:.0%})",
                    "median_corr": round(median_corr, 3),
                    "static_ratio": round(static_ratio, 3),
                    "duration_sec": round(dur, 1),
                }
        return {
            "is_ambiance": False,
            "reason": f"active_gameplay (corr_med={median_corr:.2f}, static={static_ratio:.0%})",
            "median_corr": round(median_corr, 3),
            "static_ratio": round(static_ratio, 3),
            "duration_sec": round(dur, 1),
        }
    except Exception:
        return {"is_ambiance": False, "reason": "error_fallback", "median_corr": 0.0, "static_ratio": 0.0, "duration_sec": round(dur, 1)}


def smart_trim_and_excise_dead_air(video_path, is_afk=False, check_mid_freezes=True, min_freeze_sec=25.0, enable_cold_open=False, in_place=True, logger=None, is_ambiance: bool = False):
    """
    Executes lossless head/tail trimming, mid-video dead-air excision, battle death/retry loop
    excision, and 5-Second Climax Cold-Open Teaser Hook prepending (`-c copy`) while preserving all QuickTime
    `creation_time`, `com.apple.quicktime.creationdate`, and Display Matrix rotation metadata.
    Returns dict summarizing any edits applied.
    """
    if not os.path.exists(video_path):
        return {"status": "error", "error": "File not found"}
    if is_ambiance:
        info_amb = _probe_basic_info(video_path)
        return {
            "status": "clean_no_edits_needed",
            "original_duration": round(float(info_amb.get("duration", 0.0) or 0.0), 2),
            "new_duration": round(float(info_amb.get("duration", 0.0) or 0.0), 2),
            "reasons": ["Ambiance Archive preserved 100% uncut"],
        }

    # Idempotency guard: never run in-place smart_trim_and_excise_dead_air more than once on the same file
    reg_file = os.path.join(BASE_DIR, "logs", ".smart_edited_registry.json")
    base_key = os.path.basename(video_path)
    edited_reg = {}
    if os.path.exists(reg_file):
        try:
            with open(reg_file) as rf:
                edited_reg = json.load(rf)
        except Exception:
            edited_reg = {}
    if in_place and base_key in edited_reg:
        info_cached = _probe_basic_info(video_path)
        return {
            "status": "already_edited_skip",
            "original_duration": info_cached["duration"],
            "new_duration": info_cached["duration"],
            "reasons": ["Already processed by smart_trim_and_excise_dead_air"]
        }

    info = _probe_basic_info(video_path)
    dur = info["duration"]
    if dur < 30.0:
        return {"status": "skipped_short", "duration": dur}

    series_pref = _classify_series_prefix(os.path.basename(video_path))
    is_topdown_or_incremental = series_pref in (
        "shred_dead", "click_the_button", "pokebonk", "plinkidle",
        "ant_colony_wild_forest", "two_point_hospital", "ball_x_pit"
    ) or "plinkidle" in base_key.lower()
    # VFR iOS ScreenRecording files and incremental games must not have mid-stream -c copy cuts or cold-open splices
    # because VFR open-GOP HEVC slices cause POC reference errors and audio/video PTS drift, and Auto-Battle arenas are active gameplay.
    if is_topdown_or_incremental or is_afk or series_pref == "AFK_Journey":
        check_mid_freezes = False
        enable_cold_open = False

    # Speech-protection guard: never chop spoken intros, spoken outros, or mid-video commentary sentences,
    # and never prepend a 5s cold-open teaser clip in front of a live spoken intro.
    sp_prof = None
    has_live_comms = False
    try:
        from audio_mastering import get_video_speech_profile, overlaps_speech
        sp_prof = get_video_speech_profile(video_path, full_timeline=True)
        has_live_comms = bool(sp_prof and sp_prof.get("has_live_commentary"))
        if has_live_comms:
            enable_cold_open = False
    except Exception:
        sp_prof = None
        has_live_comms = False

    trim_start, trim_end, reasons = detect_head_tail_trim_points(video_path, is_afk=is_afk)

    # Trim dead static menus / dark loading screens at the start of PC/Console episodes so action begins immediately after the cold-open hook
    if not is_afk and not is_topdown_or_incremental and not has_live_comms and dur >= 120.0:
        menu_trim = detect_opening_menu_or_loading_trim_sec(video_path, start_offset=trim_start)
        if menu_trim >= trim_start + 5.5 and menu_trim < dur - 60.0:
            trim_start = menu_trim
            reasons.append(f"Trimmed dead opening menu/loading screen -> {trim_start:.1f}s for instant post-hook action")

    # For live-commentary episodes:
    # 1. If there is a long silent lobby setup (18s..85s) BEFORE the creator's spoken intro (e.g. 23-04-34.mp4's 51s silent DMZ setup),
    #    trim the silent pre-intro setup cleanly up to ~2.0s before the first spoken word so the episode opens on the spoken intro!
    # 2. Otherwise clamp trim_start/trim_end so head/tail trimming NEVER clips any spoken word at the start or end.
    if has_live_comms and sp_prof:
        first_sp = sp_prof.get("first_speech_start")
        last_sp = sp_prof.get("last_speech_end")
        if first_sp is not None:
            if sp_prof.get("has_in_video_intro") and 20.0 <= float(first_sp) <= 85.0:
                pre_intro_trim = round(max(0.0, float(first_sp) - 6.0), 2)
                if pre_intro_trim > trim_start:
                    trim_start = pre_intro_trim
                    reasons.append(f"Trimmed pre-intro silent lobby setup (0.0s -> {trim_start:.1f}s before spoken intro @ {float(first_sp):.1f}s)")
            else:
                safe_max_head = max(0.0, round(float(first_sp) - 1.2, 2))
                if trim_start > safe_max_head:
                    trim_start = safe_max_head
        if last_sp is not None:
            safe_min_tail = min(dur, round(float(last_sp) + 1.0, 2))
            if trim_end < safe_min_tail:
                trim_end = safe_min_tail

    freeze_intervals = []
    if (is_afk or series_pref == "AFK_Journey") and dur >= 15.0:
        hs_cuts, hs_reasons = detect_ios_homescreen_excursions(video_path, dur=dur, step_sec=2)
        for hs_s, hs_e in hs_cuts:
            if hs_s <= trim_start + 2.5:
                trim_start = max(trim_start, hs_e)
            elif hs_e >= trim_end - 2.5:
                trim_end = min(trim_end, hs_s)
            elif (hs_e - hs_s) >= 0.8:
                freeze_intervals.append((hs_s, hs_e))
        reasons.extend(hs_reasons)

    if check_mid_freezes and dur >= 90.0:
        raw_cuts, mid_reasons = detect_mid_video_dead_air_and_deaths(
            video_path, dur=dur, is_afk=is_afk, min_dead_air_sec=max(min_freeze_sec, 25.0)
        )
        for cs_raw, ce_raw in raw_cuts:
            cs = max(trim_start, cs_raw)
            ce = min(trim_end, ce_raw)
            if (ce - cs) >= 6.0:
                if has_live_comms and sp_prof and overlaps_speech(cs, ce, sp_prof, pad=1.0):
                    continue
                freeze_intervals.append((cs, ce))
        if freeze_intervals:
            reasons.extend(mid_reasons)

    if len(freeze_intervals) > 1:
        freeze_intervals.sort(key=lambda x: x[0])
        merged_fi = [freeze_intervals[0]]
        for fs_i, fe_i in freeze_intervals[1:]:
            ps, pe = merged_fi[-1]
            if fs_i <= pe + 2.0:
                merged_fi[-1] = (ps, max(pe, fe_i))
            else:
                merged_fi.append((fs_i, fe_i))
        freeze_intervals = merged_fi

    # 4. Find 6.5-7.5s High-Action Climax Cold-Open Hook for episodes >= 3 minutes
    climax_hook = None
    if enable_cold_open and dur >= 180.0:
        climax_hook = find_climax_cold_open_window(
            video_path, dur=dur, trim_start=trim_start, trim_end=trim_end, excluded_intervals=freeze_intervals
        )
        if climax_hook:
            reasons.append(
                f"Prepended {climax_hook[1] - climax_hook[0]:.1f}s Climax Cold-Open Teaser Hook "
                f"(from {climax_hook[0]:.1f}s -> {climax_hook[1]:.1f}s)"
            )

    has_head_trim = trim_start >= 0.8
    has_tail_trim = (dur - trim_end) >= 0.8
    has_freezes = len(freeze_intervals) > 0
    has_climax_hook = climax_hook is not None

    if not (has_head_trim or has_tail_trim or has_freezes or has_climax_hook):
        return {
            "status": "clean_no_edits_needed",
            "original_duration": round(dur, 2),
            "new_duration": round(dur, 2),
            "reasons": []
        }

    # Build keep-segments [(s0, e0), (s1, e1), ...]
    keep_segments = []
    if has_climax_hook:
        keep_segments.append(climax_hook)

    cursor = trim_start if has_head_trim else 0.0
    final_end = trim_end if has_tail_trim else dur

    for fs, fe in freeze_intervals:
        if fs > cursor + 2.0:
            keep_segments.append((round(cursor, 2), round(fs, 2)))
        cursor = fe
    if final_end > cursor + 2.0:
        keep_segments.append((round(cursor, 2), round(final_end, 2)))

    if not keep_segments:
        return {"status": "clean_no_edits_needed", "original_duration": round(dur, 2)}

    dir_name = os.path.dirname(os.path.abspath(video_path))
    base_name = os.path.basename(video_path)
    ext = os.path.splitext(base_name)[1]
    temp_out = os.path.join(dir_name, f".edit_tmp_{base_name}")
    orig_atime = os.path.getatime(video_path)
    orig_mtime = os.path.getmtime(video_path)

    meta_flags = ["-map_metadata", "0"]
    if ext.lower() in (".mp4", ".mov", ".m4v"):
        meta_flags.extend(["-movflags", "+faststart+use_metadata_tags"])
        if info["apple_date"]:
            meta_flags.extend(["-metadata", f"com.apple.quicktime.creationdate={info['apple_date']}"])
        if info["creation_time"]:
            clean_ct = info["creation_time"].split(";")[0].strip()
            meta_flags.extend(["-metadata", f"creation_time={clean_ct}"])

    try:
        if len(keep_segments) > 1 or has_freezes:
            snapped_keeps = []
            for s_seg, e_seg in keep_segments:
                s_k, e_k = _snap_cut_to_keyframes(video_path, s_seg, e_seg, sp_prof=sp_prof)
                snapped_keeps.append((s_k, e_k))
            keep_segments = snapped_keeps

        if len(keep_segments) == 1:
            s0, e0 = keep_segments[0]
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", str(s0), "-to", str(e0),
                "-i", video_path,
                "-map", "0:v:0", "-map", "0:a:0",
                *meta_flags,
                "-c", "copy", "-avoid_negative_ts", "make_zero",
                temp_out
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
        else:
            # Multi-segment lossless-video keyframe-snapped splice with transparent 40ms qsin audio micro-fades
            try:
                from audio_mastering import _get_aac_encoder
                aac_enc_seg = _get_aac_encoder()
            except Exception:
                aac_enc_seg = "aac"
            seg_files = []
            concat_txt = os.path.join(dir_name, f".edit_concat_{os.getpid()}.txt")
            n_segs = len(keep_segments)
            for idx, (s_seg, e_seg) in enumerate(keep_segments):
                seg_p = os.path.join(dir_name, f".edit_seg_{idx}_{base_name}")
                seg_done = False
                seg_dur_est = max(0.2, float(e_seg) - float(s_seg))
                af_parts = []
                if idx == 0 and has_climax_hook and seg_dur_est > 1.0:
                    fade_out_st = max(0.5, seg_dur_est - 0.30)
                    af_parts = ["afade=t=in:st=0:d=0.25:curve=qsin", f"afade=t=out:st={fade_out_st:.2f}:d=0.30:curve=qsin"]
                else:
                    if idx > 0:
                        af_parts.append("afade=t=in:st=0:d=0.04:curve=qsin")
                    if idx < (n_segs - 1) and seg_dur_est > 0.12:
                        fade_out_m = max(0.05, seg_dur_est - 0.04)
                        af_parts.append(f"afade=t=out:st={fade_out_m:.3f}:d=0.04:curve=qsin")

                if af_parts:
                    cmd_seg_fade = [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(s_seg), "-to", str(e_seg),
                        "-i", video_path,
                        "-map", "0:v:0", "-map", "0:a:0",
                        "-c:v", "copy",
                        "-af", ",".join(af_parts),
                        "-c:a", aac_enc_seg, "-b:a", "320k", "-ar", "48000", "-ac", "2",
                        "-avoid_negative_ts", "make_zero",
                        seg_p,
                    ]
                    r_fade = subprocess.run(cmd_seg_fade, capture_output=True, text=True)
                    if r_fade.returncode == 0 and os.path.exists(seg_p) and os.path.getsize(seg_p) > 50000:
                        seg_done = True
                if not seg_done:
                    cmd_seg = [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(s_seg), "-to", str(e_seg),
                        "-i", video_path,
                        "-map", "0:v:0", "-map", "0:a:0",
                        "-c", "copy", "-avoid_negative_ts", "make_zero",
                        seg_p,
                    ]
                    subprocess.run(cmd_seg, capture_output=True, text=True)
                if os.path.exists(seg_p) and os.path.getsize(seg_p) > 50000:
                    seg_files.append(seg_p)

            with open(concat_txt, "w") as cf:
                for sp in seg_files:
                    esc = sp.replace("'", "'\\''")
                    cf.write(f"file '{esc}'\n")

            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0",
                "-i", concat_txt,
                "-map", "0:v:0", "-map", "0:a:0",
                *meta_flags,
                "-c", "copy",
                temp_out
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            for sp in seg_files:
                if os.path.exists(sp):
                    os.remove(sp)
            if os.path.exists(concat_txt):
                os.remove(concat_txt)

        if res.returncode != 0 or not os.path.exists(temp_out):
            if os.path.exists(temp_out):
                os.remove(temp_out)
            return {"status": "error", "error": res.stderr.strip() if res.stderr else "ffmpeg trim failed"}

        new_info = _probe_basic_info(temp_out)
        new_dur = new_info["duration"]
        expected_dur = sum(e - s for s, e in keep_segments)
        if new_dur < expected_dur * 0.85:
            os.remove(temp_out)
            return {"status": "error", "error": f"Trimmed duration anomaly ({new_dur:.1f}s vs {expected_dur:.1f}s)"}

        if in_place:
            if has_freezes:
                try:
                    backup_dir = os.path.join(BASE_DIR, "processed", "spliced_segments")
                    os.makedirs(backup_dir, exist_ok=True)
                    backup_path = os.path.join(backup_dir, f"pre_edit_{base_name}")
                    if not os.path.exists(backup_path):
                        shutil.copy2(video_path, backup_path)
                        if logger:
                            logger.info(f"💾 [SMART VIDEO EDITOR] Saved pre-edit backup -> {backup_path}")
                except Exception as bk_err:
                    if logger:
                        logger.warning(f"⚠️ [SMART VIDEO EDITOR] Pre-edit backup skipped: {bk_err}")
            shutil.move(temp_out, video_path)
            os.utime(video_path, (orig_atime, orig_mtime))
            final_path = video_path
            try:
                os.makedirs(os.path.dirname(reg_file), exist_ok=True)
                edited_reg[base_key] = {"edited_at": datetime.now(timezone.utc).isoformat(), "new_duration": round(new_dur, 2)}
                with open(reg_file, "w") as rf:
                    json.dump(edited_reg, rf, indent=2)
            except Exception:
                pass
        else:
            final_path = temp_out

        if sp_prof and sp_prof.get("has_live_commentary"):
            try:
                from audio_mastering import remap_speech_profile_after_keep_segments
                remap_speech_profile_after_keep_segments(sp_prof, final_path, keep_segments)
            except Exception:
                pass

        if logger:
            logger.info(f"✂️ [SMART VIDEO EDITOR] {base_name}: {dur:.1f}s -> {new_dur:.1f}s | {', '.join(reasons)}")

        return {
            "status": "edited",
            "original_duration": round(dur, 2),
            "new_duration": round(new_dur, 2),
            "keep_segments": keep_segments,
            "reasons": reasons,
            "file_path": final_path
        }
    except Exception as e:
        if os.path.exists(temp_out):
            os.remove(temp_out)
        return {"status": "error", "error": str(e)}


def _extract_hud_quest_signature(video_path, ts_sec, tmp_dir):
    """
    Extracts a frame at `ts_sec` and runs Tesseract OCR on the Center Banner and HUD Quest Tracker
    regions (top-right and top-left) to detect:
      1. Explicit Mission/Quest Completion or Chapter banners ('QUEST COMPLETED', 'MISSION COMPLETE', etc.)
      2. The active HUD quest title string so we can detect when Quest A transitions to Quest B.
    Returns `(is_mission_banner: bool, banner_text: str, quest_tracker_sig: str)`.
    """
    import tempfile
    frame_p = os.path.join(tmp_dir, f"probe_{int(ts_sec*10)}.jpg")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(round(ts_sec, 2)), "-i", video_path, "-frames:v", "1", "-q:v", "4", frame_p],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
        )
        if not os.path.exists(frame_p):
            return False, "", ""
        import pytesseract
        from PIL import ImageOps
        with Image.open(frame_p) as im:
            w, h = im.size
            # 1. Center Banner + Upper-Center Notification Region (where "QUEST COMPLETED" / "NEW QUEST" / "VICTORY" appears)
            banner_crop = im.crop((int(w * 0.18), int(h * 0.12), int(w * 0.82), int(h * 0.55)))
            banner_gray = ImageOps.autocontrast(banner_crop.convert("L"))
            banner_raw = pytesseract.image_to_string(banner_gray, config="--psm 6").upper()

            banner_keywords = (
                "QUEST COMPLETED", "QUEST COMPLETE", "MISSION COMPLETED", "MISSION COMPLETE",
                "MISSION PASSED", "JOB COMPLETE", "HEIST PASSED",
                "NEW QUEST", "MAIN QUEST", "OBJECTIVE COMPLETE", "STAGE CLEAR", "VICTORY",
                "BOSS DEFEATED", "CHAPTER ", "ACT I", "ACT II", "ACT III", "CHECKPOINT REACHED",
                "CHALLENGE COMPLETE", "AREA DISCOVERED", "LEVEL UP", "REWARDS", "FAST TRAVEL",
                "BONFIRE", "MEDITATE", "STAGE COMPLETED", "MATCH SUMMARY", "SCOREBOARD",
                "EXTRACTION SUCCESSFUL", "EXTRACTION SUMMARY", "FAILED TO EXFIL",
                "MISSING IN ACTION", "MATCH BONUS", "BEST PLAY", "FINAL KILL"
            )
            for kw in banner_keywords:
                if kw in banner_raw:
                    return True, kw, ""

            # 2. HUD Quest Tracker Regions (Top-Right & Right-Mid for Witcher/Cyberpunk/RPGs, Top-Left for Mobile/Action)
            tr_crop = im.crop((int(w * 0.68), int(h * 0.04), int(w * 0.98), int(h * 0.36)))
            tl_crop = im.crop((int(w * 0.02), int(h * 0.04), int(w * 0.32), int(h * 0.30)))
            tr_txt = pytesseract.image_to_string(ImageOps.autocontrast(tr_crop.convert("L")), config="--psm 6")
            tl_txt = pytesseract.image_to_string(ImageOps.autocontrast(tl_crop.convert("L")), config="--psm 6")
            combined_hud = re.sub(r"[^a-zA-Z0-9\s]", " ", f"{tr_txt} {tl_txt}").lower()
            words = [wd for wd in combined_hud.split() if len(wd) >= 4]
            sig = " ".join(words[:8])
            return False, "", sig
    except Exception:
        return False, "", ""


def _snap_to_audio_valley(video_path: str, center_sec: float, dur: float, search_before: float = 3.0, search_after: float = 4.5) -> float:
    """
    Scans a [-search_before, +search_after] micro-window around `center_sec` using ffmpeg
    `silencedetect` / low-RMS windowing so the split point lands in a natural pause between
    dialogue lines, music phrases, or sound effects rather than chopping mid-word or mid-explosion.
    """
    start_s = max(5.0, round(center_sec - search_before, 2))
    end_s = min(round(dur - 5.0, 2), round(center_sec + search_after, 2))
    span = round(end_s - start_s, 2)
    if span <= 0.5:
        return round(center_sec, 2)
    try:
        cmd = [
            "ffmpeg", "-hide_banner", "-nostats",
            "-ss", str(start_s), "-t", str(span),
            "-i", video_path,
            "-af", "silencedetect=noise=-34dB:d=0.30",
            "-f", "null", "-"
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=8)
        stderr_txt = res.stderr or ""
        silence_mids = []
        last_start = None
        for line in stderr_txt.splitlines():
            if "silence_start:" in line:
                m = re.search(r"silence_start:\s*([0-9.]+)", line)
                if m:
                    last_start = float(m.group(1))
            elif "silence_end:" in line and last_start is not None:
                m = re.search(r"silence_end:\s*([0-9.]+)", line)
                if m:
                    s_end = float(m.group(1))
                    mid_rel = (last_start + min(s_end, last_start + 1.2)) / 2.0
                    silence_mids.append(start_s + mid_rel)
                    last_start = None
        if silence_mids:
            # Prefer a silence pause at or slightly after center_sec (so completion banners/voicelines finish)
            silence_mids.sort(key=lambda t: (0 if t >= center_sec - 0.5 else 1, abs(t - (center_sec + 1.0))))
            return round(silence_mids[0], 2)
    except Exception:
        pass
    return round(center_sec, 2)


def detect_scene_boundaries_window(
    video_path: str,
    start_sec: float,
    end_sec: float,
    max_scan_sec: float = 180.0,
) -> list:
    """
    Uses PySceneDetect (`AdaptiveDetector` + `ThresholdDetector`) over a fast low-res proxy clip
    extracted from `[start_sec, end_sec]` to find true visual scene cuts and fade-to-black transitions.
    Returns sorted list of absolute video timestamps (seconds).
    """
    import tempfile
    s_abs = max(0.0, float(start_sec or 0.0))
    span = min(float(max_scan_sec), max(0.0, float(end_sec or 0.0) - s_abs))
    if span < 10.0 or not os.path.exists(video_path):
        return []
    tmp_d = tempfile.mkdtemp(prefix="sa_scenedetect_")
    proxy_mp4 = os.path.join(tmp_d, "proxy.mp4")
    try:
        from scenedetect import AdaptiveDetector, SceneManager, ThresholdDetector, open_video
        r_ext = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{s_abs:.2f}", "-t", f"{span:.2f}",
                "-i", video_path, "-an",
                "-vf", "scale=320:-2,fps=6",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                proxy_mp4,
            ],
            capture_output=True,
            timeout=60,
        )
        if r_ext.returncode != 0 or not os.path.exists(proxy_mp4) or os.path.getsize(proxy_mp4) < 5000:
            return []
        video = open_video(proxy_mp4)
        sm = SceneManager()
        sm.add_detector(AdaptiveDetector())
        sm.add_detector(ThresholdDetector(threshold=12, min_scene_len=15))
        sm.detect_scenes(video=video, show_progress=False)
        scenes = sm.get_scene_list()
        cuts = []
        for idx_sc, (sc_start, _sc_end) in enumerate(scenes):
            if idx_sc == 0:
                continue
            local_t = float(sc_start.get_seconds())
            if 3.0 <= local_t <= (span - 3.0):
                cuts.append(round(s_abs + local_t, 2))
        return sorted(set(cuts))
    except Exception:
        return []
    finally:
        shutil.rmtree(tmp_d, ignore_errors=True)


def _find_natural_split_boundary(
    video_path,
    target_sec,
    dur,
    window_sec=600.0,
    min_bound_sec=None,
    max_bound_sec=None,
    game_title="",
    profile=None,
    speech_profile=None,
):
    """
    Narrative & Scene-Aware Episode Ending Detector (v4.0).
    Delegates first to `editorial_studio.find_studio_split_boundary()` (Vision Contact Sheet +
    synchronized Whisper transcript narrative verification + 2.5s fine check), falling back
    safely to pixel-motion + banner OCR + audio-valley snapping when Vision AI is unavailable.
    """
    try:
        from editorial_studio import find_studio_split_boundary
        studio_ts, studio_reason, _ = find_studio_split_boundary(
            video_path,
            target_sec,
            dur,
            game_title=game_title,
            profile=profile,
            window_sec=window_sec,
            min_bound_sec=min_bound_sec,
            max_bound_sec=max_bound_sec,
            speech_profile=speech_profile,
        )
        if studio_ts is not None:
            return round(studio_ts, 2), studio_reason
    except Exception:
        pass

    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    from difflib import SequenceMatcher
    from PIL import ImageChops

    w_start = max(300.0, round(target_sec - window_sec, 2))
    w_end = min(round(dur - 480.0, 2), round(target_sec + window_sec, 2))
    if min_bound_sec is not None:
        w_start = max(w_start, round(min_bound_sec, 2))
    if max_bound_sec is not None:
        w_end = min(w_end, round(max_bound_sec, 2))
    w_dur = round(w_end - w_start, 2)
    if w_dur <= 30.0:
        snapped = _snap_to_audio_valley(video_path, target_sec, dur)
        return snapped, "balanced_midpoint_audio_pause"

    tmp_dir = tempfile.mkdtemp(prefix="sa_mission_split_")
    candidates = []  # (timestamp_sec, priority_tier, penalty_score, reason)

    try:
        # Tier-1/2 PySceneDetect visual transition scan on tight +/-90s focus window around target_sec
        sc_lo = max(w_start, round(target_sec - 90.0, 2))
        sc_hi = min(w_end, round(target_sec + 90.0, 2))
        if sc_hi - sc_lo >= 20.0:
            for sc_ts in detect_scene_boundaries_window(video_path, sc_lo, sc_hi, max_scan_sec=180.0):
                candidates.append((sc_ts, 1, abs(sc_ts - target_sec) * 0.85, "PySceneDetect Cut Transition"))

        step = 10
        probe_times = list(range(int(w_start), int(w_end) + 1, step))

        def _grab_coarse(ts):
            fp = os.path.join(tmp_dir, f"c_{ts:06d}.jpg")
            try:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(ts), "-i", video_path,
                        "-frames:v", "1", "-vf", "scale=320:-1", "-q:v", "5", fp
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
                )
            except Exception:
                pass
            return ts, fp

        with ThreadPoolExecutor(max_workers=8) as ex:
            coarse_samples = list(ex.map(_grab_coarse, probe_times))

        black_candidates = []
        resolution_candidates = []
        pause_candidates = []
        all_deltas = []
        sample_stats = []
        prev_im = None

        for ts, fp in coarse_samples:
            if not os.path.exists(fp):
                continue
            try:
                with Image.open(fp) as im_raw:
                    g = im_raw.convert("L").resize((160, 90))
                    st = ImageStat.Stat(g)
                    lum = st.mean[0]
                    std = st.stddev[0]
                    delta = 0.0
                    if prev_im is not None:
                        delta = ImageStat.Stat(ImageChops.difference(g, prev_im)).mean[0]
                        all_deltas.append(delta)
                    prev_im = g
                    sample_stats.append((ts, lum, std, delta))
            except Exception:
                continue

        sorted_d = sorted(all_deltas)
        median_delta = sorted_d[len(sorted_d) // 2] if sorted_d else 8.0
        shift_thresh = max(6.5, min(32.0, median_delta * 1.85))
        calm_thresh = max(2.2, median_delta * 0.65)

        for idx_s, (ts, lum, std, delta) in enumerate(sample_stats):
            # 1. Fade-to-black or dark loading transition
            if lum < 14.0 or (lum < 20.0 and std < 12.0):
                black_candidates.append((ts, lum))
                continue

            # Look at local neighborhood: preceding 2-3 samples (20-30s before) vs following 1-2 samples (10-20s after)
            prev_slice = [sample_stats[j][3] for j in range(max(0, idx_s - 3), idx_s)]
            next_slice = [sample_stats[j][3] for j in range(idx_s + 1, min(len(sample_stats), idx_s + 3))]
            avg_prev_motion = (sum(prev_slice) / len(prev_slice)) if prev_slice else delta
            avg_next_motion = (sum(next_slice) / len(next_slice)) if next_slice else delta

            # 2. Post-Encounter Resolution / State Transition:
            # Either a clean UI/Screen shift followed by calm/menu stability (NOT continuous chaotic combat),
            # OR a high-action combat sequence that drops into a calm post-fight breather.
            if delta >= shift_thresh and avg_next_motion <= median_delta * 1.05:
                resolution_candidates.append((ts, delta, "Scene/Menu State Transition"))
            elif avg_prev_motion >= median_delta * 1.35 and delta <= calm_thresh and avg_next_motion <= calm_thresh * 1.2:
                resolution_candidates.append((ts, avg_prev_motion, "Post-Combat Resolution Breather"))
            elif 0.0 < delta < 1.15 and avg_next_motion <= calm_thresh:
                pause_candidates.append((ts, delta))

        # Refine top transition neighborhoods at 3-second resolution
        fine_centers = (
            [t for t, _ in sorted(black_candidates, key=lambda x: abs(x[0] - target_sec))[:6]]
            + [t for t, _, _ in sorted(resolution_candidates, key=lambda x: (-x[1], abs(x[0] - target_sec)))[:6]]
        )
        fine_times = sorted({
            max(int(w_start), min(int(w_end), tc + d))
            for tc in fine_centers for d in (-9, -6, -3, 0, 3, 6, 9)
        })

        if fine_times:
            with ThreadPoolExecutor(max_workers=8) as ex:
                fine_samples = list(ex.map(_grab_coarse, fine_times))
            prev_f = None
            prev_t = None
            for ts, fp in fine_samples:
                if not os.path.exists(fp):
                    continue
                try:
                    with Image.open(fp) as im_raw:
                        g = im_raw.convert("L").resize((160, 90))
                        lum = ImageStat.Stat(g).mean[0]
                        if lum < 14.0:
                            candidates.append((float(ts), 1, abs(ts - target_sec), f"Cinematic Fade-to-Black (lum={lum:.1f})"))
                        if prev_f is not None and (ts - prev_t) <= 6:
                            f_delta = ImageStat.Stat(ImageChops.difference(g, prev_f)).mean[0]
                            if f_delta >= shift_thresh * 0.85:
                                candidates.append((float(ts), 2, abs(ts - target_sec), f"Scene/Menu Transition (delta={f_delta:.1f})"))
                        prev_f = g
                        prev_t = ts
                except Exception:
                    continue

        for ts, lum in black_candidates:
            candidates.append((float(ts), 1, abs(ts - target_sec), f"Scene Fade-to-Black (lum={lum:.1f})"))
        for ts, score_v, label_v in resolution_candidates:
            candidates.append((float(ts), 2, abs(ts - target_sec), f"{label_v} (score={score_v:.1f})"))
        for ts, _ in pause_candidates:
            candidates.append((float(ts), 3, abs(ts - target_sec), "Calm Hub / Menu Breather"))

        # Probe top 10 candidate timestamps with OCR for explicit Mission/Quest/Victory banners or HUD Quest changes
        ocr_probes = sorted({int(c[0]) for c in sorted(candidates, key=lambda x: (x[1], x[2]))[:10]})
        for t_probe in ocr_probes:
            is_b1, kw1, sig_before = _extract_hud_quest_signature(video_path, max(10.0, t_probe - 4.0), tmp_dir)
            is_b2, kw2, sig_after = _extract_hud_quest_signature(video_path, min(dur - 10.0, t_probe + 6.0), tmp_dir)
            if is_b1 or is_b2:
                kw = kw1 or kw2
                # Add +3.5s settle time so the viewer sees the Quest Complete / Victory banner before the episode cuts
                settle_ts = min(w_end, float(t_probe) + 3.5)
                candidates.append((settle_ts, 0, abs(t_probe - target_sec) * 0.45, f"Mission/Quest Banner '{kw}'"))
                continue
            if (not (profile and profile.get("disable_noisy_hud_ocr_split"))) and sig_before and sig_after and len(sig_before) >= 6 and len(sig_after) >= 6:
                sim = SequenceMatcher(None, sig_before, sig_after).ratio()
                if sim < 0.42:
                    candidates.append((float(t_probe), 0, abs(t_probe - target_sec) * 0.65, "HUD Active Quest Transition"))

        # Fallback: if no candidates matched above, pick the calmest low-motion sample closest to target_sec
        if not candidates and sample_stats:
            calmest = sorted(
                sample_stats,
                key=lambda s: (s[3] * 1.5 + (abs(s[0] - target_sec) / max(60.0, window_sec)) * 5.0)
            )[0]
            candidates.append((float(calmest[0]), 4, abs(calmest[0] - target_sec), f"Calm Exploration Breather (delta={calmest[3]:.1f})"))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    sp_prof = None
    try:
        from audio_mastering import get_video_speech_profile, overlaps_speech, find_nearest_speech_free_cut
        sp_prof = get_video_speech_profile(video_path, full_timeline=True)
    except Exception:
        sp_prof = None

    if not candidates:
        snapped = _snap_to_audio_valley(video_path, target_sec, dur)
        if sp_prof and sp_prof.get("has_live_commentary"):
            snapped, _ = find_nearest_speech_free_cut(snapped, w_start, w_end, sp_prof, min_gap_sec=2.5)
        return snapped, "balanced_interval_audio_pause"

    if sp_prof and sp_prof.get("has_live_commentary"):
        adjusted = []
        for c_ts, c_tier, c_pen, c_rsn in candidates:
            in_sp = overlaps_speech(c_ts, c_ts, sp_prof, pad=1.0)
            adjusted.append((c_ts, c_tier + (10 if in_sp else 0), c_pen, c_rsn))
        candidates = adjusted

    candidates.sort(key=lambda x: (x[1], x[2]))
    best_ts, best_tier, _, best_reason = candidates[0]
    # Snap to the nearest audio silence/dip within [-2.5s, +4.0s] (except exact fade-to-black frames which are already silent/visual cuts)
    if best_tier not in (1, 11):
        best_ts = _snap_to_audio_valley(video_path, best_ts, dur, search_before=2.5, search_after=4.0)
    if sp_prof and sp_prof.get("has_live_commentary"):
        safe_ts, ok_gap = find_nearest_speech_free_cut(best_ts, w_start, w_end, sp_prof, min_gap_sec=2.5)
        if safe_ts != round(best_ts, 2):
            best_reason = f"{best_reason} + Speech-Safe Gap ({'clean' if ok_gap else 'nearest'})"
        best_ts = safe_ts
    return round(best_ts, 2), best_reason


def _detect_cod_mode_segments(video_path: str, dur: float) -> list:
    """
    Checks whether a long desktop recording contains a mid-session switch between
    Call of Duty Multiplayer ('hardpoint', 'domination', 'team deathmatch', 'kill confirmed', 'gunfight')
    and Call of Duty DMZ ('dmz orders', 'radiation countdown', 'toxic gas spreading', 'hostiles killed').
    If only one mode (or non-CoD) is present, returns `[("", 0.0, dur)]`.
    If a mid-session mode switch is detected, refines the transition boundary to ~30s precision
    and snaps into a speech-free transition gap so spoken commentary is never chopped mid-sentence.
    """
    if dur < 1800.0:
        return [("", 0.0, dur)]
    try:
        from game_vision_extractor import run_local_ocr_on_image
    except Exception:
        return [("", 0.0, dur)]

    mp_kws = ("hardpoint", "domination", "team deathmatch", "kill confirmed", "search and destroy", "gunfight", "drop zone", "grind", "possession", "mosh pit", "create a class", "edit custom class")
    dmz_kws = ("dmz orders", "radiation countdown", "toxic gas spreading", "hostiles killed", "exfil chopper", "extraction successful", "failed to exfil", "stash/loadout", "3d printer", "30 printer")

    def _classify_ts(ts_val: float) -> str:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            jpg = tf.name
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(int(ts_val)), "-i", video_path, "-pix_fmt", "yuvj420p", "-vframes", "1", "-q:v", "3", jpg],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
            )
            txt = (run_local_ocr_on_image(jpg, psm=11) or "").lower() if os.path.exists(jpg) else ""
        except Exception:
            txt = ""
        finally:
            try:
                os.remove(jpg)
            except Exception:
                pass
        has_dmz = any(k in txt for k in dmz_kws)
        has_mp = any(k in txt for k in mp_kws)
        if has_dmz and not has_mp:
            return "DMZ"
        if has_mp and not has_dmz:
            return "MP"
        return ""

    # Coarse scan every ~8 minutes in parallel
    step = max(360, int(dur // 10))
    probe_ts = list(range(120, int(dur) - 120, step))
    with ThreadPoolExecutor(max_workers=8) as ex:
        raw_modes = list(ex.map(_classify_ts, probe_ts))
    samples = [(float(t), m) for t, m in zip(probe_ts, raw_modes) if m]

    modes_seen = {m for _, m in samples}
    if not modes_seen:
        return [("", 0.0, dur)]
    if len(modes_seen) == 1:
        only_mode = next(iter(modes_seen))
        return [(only_mode, 0.0, dur)]

    sp_prof = None
    try:
        from audio_mastering import get_video_speech_profile, find_nearest_speech_free_cut
        sp_prof = get_video_speech_profile(video_path, full_timeline=True)
    except Exception:
        sp_prof = None

    # Find transition intervals where mode changes and refine at 30s resolution + speech-safe gap
    macro_segments = []
    cur_start = 0.0
    cur_mode = samples[0][1]
    for i in range(1, len(samples)):
        prev_t, prev_m = samples[i - 1]
        next_t, next_m = samples[i]
        if next_m != cur_mode:
            split_t = (prev_t + next_t) / 2.0
            refine_ts = list(range(int(prev_t) + 30, int(next_t), 30))
            with ThreadPoolExecutor(max_workers=8) as ex:
                refine_modes = list(ex.map(_classify_ts, refine_ts))
            for probe_t, pm in zip(refine_ts, refine_modes):
                if pm == next_m:
                    split_t = float(probe_t)
                    break
                elif pm == cur_mode:
                    split_t = float(probe_t + 30)
            if sp_prof and sp_prof.get("has_live_commentary"):
                split_t, _ = find_nearest_speech_free_cut(
                    split_t,
                    max(cur_start + 600.0, split_t - 95.0),
                    min(dur - 600.0, split_t + 65.0),
                    sp_prof,
                    min_gap_sec=2.5,
                )
            else:
                split_t = _snap_to_audio_valley(video_path, split_t, dur, search_before=4.0, search_after=4.0)
            if split_t - cur_start >= 600.0 and (dur - split_t) >= 600.0:
                macro_segments.append((cur_mode, round(cur_start, 2), round(split_t, 2)))
                cur_start = round(split_t, 2)
                cur_mode = next_m

    macro_segments.append((cur_mode, round(cur_start, 2), round(dur, 2)))
    return macro_segments if len(macro_segments) >= 2 else [(samples[0][1], 0.0, dur)]


def auto_split_oversized_episodes(watch_dir, processed_base, logger=None):
    """
    Scans `watch_dir` for oversized raw recordings (e.g. a 2-to-9 hour marathon capture)
    of episodic series and losslessly splits them (`-c copy`) between actual Missions, Quests,
    Game-Mode Switches (e.g., Call of Duty Multiplayer <-> DMZ), or Cinematic Scene Transitions
    rather than cutting at a rigid clock timer.
    Preserves chronological `creation_time`, `com.apple.quicktime.creationdate`, and `mtime`
    offsets (`+ seg_start_sec`) so `video_folder_watcher.py` ingests them as sequential Parts.
    """
    watch_dir = os.path.abspath(watch_dir)
    processed_base = os.path.abspath(processed_base)
    if not os.path.exists(watch_dir):
        return []

    now_ts = datetime.now().timestamp()
    split_outputs = []
    archive_split_dir = os.path.join(processed_base, "split_originals")

    for f in sorted(os.listdir(watch_dir)):
        if f.startswith(".") or f == "keyframes" or "_SPLIT_PT" in f.upper():
            continue
        if not f.lower().endswith((".mp4", ".mov", ".mkv", ".m4v", ".webm")):
            continue

        full_p = os.path.join(watch_dir, f)
        try:
            st = os.stat(full_p)
            if st.st_blocks == 0 or st.st_size < 100000 or (now_ts - st.st_mtime) < 15:
                continue
        except Exception:
            continue

        series_pref = _classify_series_prefix(f)
        # Do not split dedicated Full-Game / Full-Chapter Movie series (e.g. Poppy Playtime, Stray)
        if any(k in series_pref for k in FULL_PLAYTHROUGH_SERIES_KEYS):
            continue

        info = _probe_basic_info(full_p)
        dur = info.get("duration", 0.0)
        is_afk = (series_pref == "AFK_Journey")
        is_cod_name = any(k in f.lower() for k in ("call of duty", "modern warfare", "dmz", "multiplayer", "cod"))
        if not is_afk and not is_cod_name and dur <= 2880.0:
            continue

        try:
            from editorial_studio import get_series_editorial_profile, identify_game_title_fast
            detected_game = "AFK Journey" if is_afk else (identify_game_title_fast(full_p) or series_pref)
            ed_profile = get_series_editorial_profile(detected_game, f)
        except Exception:
            detected_game = "AFK Journey" if is_afk else series_pref
            ed_profile = {}

        try:
            amb_info = detect_ambiance_recording(full_p, game_title=detected_game)
            if amb_info.get("is_pause_menu"):
                pm_msg = f"🛑 [PAUSE MENU DETECTED] Skipping episode splitter for stuck pause-menu recording '{f}' ({amb_info.get('reason')})."
                if logger:
                    logger.warning(pm_msg)
                else:
                    print(pm_msg)
                continue
            if amb_info.get("is_ambiance"):
                amb_msg = (
                    f"🌅 [AMBIANCE ARCHIVE DETECTED] Keeping '{f}' ({dur/3600:.2f}h) as ONE uncut "
                    f"Ambiance Archive video ({amb_info.get('reason')}) — skipping episode splitter."
                )
                if logger:
                    logger.info(amb_msg)
                else:
                    print(amb_msg)
                continue
        except Exception:
            pass

        max_single_ep_sec = float(ed_profile.get("max_part_sec") or (3000.0 if is_afk else 2880.0))
        target_part_sec = float(ed_profile.get("target_part_sec") or (2400.0 if is_afk else 2160.0))
        flex_window_sec = float(ed_profile.get("flex_window_sec") or (540.0 if is_afk else 660.0))
        profile_min_part_sec = float(ed_profile.get("min_part_sec") or (1320.0 if is_afk else 1200.0))

        # Check for mid-recording CoD Multiplayer <-> DMZ mode switches first so we NEVER mix MP and DMZ
        is_cod_cand = any(k in (detected_game + " " + f).lower() for k in ("call of duty", "modern warfare", "dmz", "multiplayer"))
        mode_macro_segs = _detect_cod_mode_segments(full_p, dur) if (not is_afk and is_cod_cand) else [("", 0.0, dur)]
        if len(mode_macro_segs) == 1 and dur <= max_single_ep_sec:
            continue

        sp_prof_parent = None
        try:
            from audio_mastering import get_video_speech_profile
            sp_prof_parent = get_video_speech_profile(full_p, game_title=detected_game, full_timeline=True)
        except Exception:
            sp_prof_parent = None

        split_plan = []  # list of (mode_tag, mode_part_idx, s_sec, e_sec)
        split_reasons = []

        for m_tag, m_start, m_end in mode_macro_segs:
            m_dur = m_end - m_start
            if m_dur <= max_single_ep_sec:
                split_plan.append((m_tag, 1, round(m_start, 2), round(m_end, 2)))
                if m_tag:
                    split_reasons.append(f"{m_tag} Pt1 ({m_dur/60:.1f}m @ {m_start/60:.1f}m-{m_end/60:.1f}m [Mode-Pure Block])")
                continue

            if is_afk or ed_profile.get("max_parts") == 2:
                total_parts = 2
                min_part_sec = max(profile_min_part_sec, m_dur * 0.35)
                max_part_sec = min(max_single_ep_sec, m_dur * 0.65)
            else:
                total_parts = max(2, int(round(m_dur / target_part_sec)))
                while (m_dur / total_parts) > max_single_ep_sec:
                    total_parts += 1
                while total_parts > 2 and (m_dur / total_parts) < profile_min_part_sec:
                    total_parts -= 1
                min_part_sec = profile_min_part_sec
                max_part_sec = max_single_ep_sec

            m_bounds = [round(m_start, 2)]
            cursor = m_start
            for part_idx in range(1, total_parts):
                parts_remaining = total_parts - part_idx + 1
                remaining_dur = m_end - cursor
                ideal_part_len = remaining_dur / float(parts_remaining)
                ideal_t = cursor + ideal_part_len

                earliest_allowed = cursor + max(min_part_sec, remaining_dur - (parts_remaining - 1) * max_part_sec)
                latest_allowed = cursor + min(max_part_sec, remaining_dur - (parts_remaining - 1) * min_part_sec)
                if latest_allowed <= earliest_allowed + 60.0:
                    earliest_allowed = cursor + ideal_part_len * 0.80
                    latest_allowed = cursor + ideal_part_len * 1.20

                b_sec, b_reason = _find_natural_split_boundary(
                    full_p,
                    ideal_t,
                    m_end,
                    window_sec=flex_window_sec,
                    min_bound_sec=earliest_allowed,
                    max_bound_sec=latest_allowed,
                    game_title=detected_game,
                    profile=ed_profile,
                    speech_profile=sp_prof_parent,
                )
                b_sec = max(round(earliest_allowed, 2), min(round(latest_allowed, 2), b_sec))
                part_dur_min = (b_sec - cursor) / 60.0
                m_bounds.append(b_sec)
                lbl = f"{m_tag} " if m_tag else ""
                split_reasons.append(f"{lbl}Pt{part_idx} ({part_dur_min:.1f}m) -> Pt{part_idx+1} @ {b_sec/60:.1f}m [{b_reason}]")
                cursor = b_sec

            m_bounds.append(round(m_end, 2))
            for idx_b in range(len(m_bounds) - 1):
                split_plan.append((m_tag, idx_b + 1, m_bounds[idx_b], m_bounds[idx_b + 1]))

        num_parts = len(split_plan)
        if num_parts < 2:
            continue

        msg = (
            f"🔪 [MISSION & SCENE-AWARE SPLITTER] Breaking {dur/60:.1f}m recording '{f}' into "
            f"{num_parts} episodic parts ({', '.join(split_reasons)})"
        )
        if logger:
            logger.info(msg)
        else:
            print(msg)

        ext = os.path.splitext(f)[1]
        base_no_ext = os.path.splitext(f)[0]
        base_epoch = info.get("start_epoch") or os.path.getmtime(full_p)
        created_parts = []
        all_ok = True

        for idx, (m_tag, m_pidx, s_sec, e_sec) in enumerate(split_plan):
            if m_tag:
                part_fn = f"{base_no_ext}_{m_tag}_SPLIT_PT{m_pidx}{ext}"
            else:
                part_fn = f"{base_no_ext}_SPLIT_PT{idx + 1}{ext}"
            part_tmp = os.path.join(watch_dir, f".tmp_split_{part_fn}")
            part_final = os.path.join(watch_dir, part_fn)

            seg_epoch = base_epoch + s_sec
            seg_dt_utc = datetime.fromtimestamp(seg_epoch, tz=timezone.utc)
            seg_dt_local = datetime.fromtimestamp(seg_epoch).astimezone()
            iso_utc = seg_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            iso_apple = seg_dt_local.strftime("%Y-%m-%dT%H:%M:%S%z")

            meta_flags = ["-map_metadata", "0"]
            if ext.lower() in (".mp4", ".mov", ".m4v"):
                meta_flags.extend([
                    "-movflags", "+faststart+use_metadata_tags",
                    "-metadata", f"creation_time={iso_utc}",
                    "-metadata", f"com.apple.quicktime.creationdate={iso_apple}",
                ])

            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", str(s_sec), "-to", str(e_sec),
                "-i", full_p,
                "-map", "0:v:0", "-map", "0:a?",
                *meta_flags,
                "-c", "copy",
                part_tmp
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0 and os.path.exists(part_tmp) and os.path.getsize(part_tmp) > 100000:
                shutil.move(part_tmp, part_final)
                os.utime(part_final, (seg_epoch, seg_epoch))
                try:
                    from audio_mastering import register_speech_profile_slice
                    register_speech_profile_slice(full_p, part_final, s_sec, e_sec, game_title=detected_game)
                except Exception:
                    pass
                created_parts.append(part_final)
            else:
                all_ok = False
                if os.path.exists(part_tmp):
                    os.remove(part_tmp)
                break

        if all_ok and len(created_parts) == num_parts:
            os.makedirs(archive_split_dir, exist_ok=True)
            shutil.move(full_p, os.path.join(archive_split_dir, f))
            split_outputs.extend(created_parts)
        else:
            for cp in created_parts:
                if os.path.exists(cp):
                    os.remove(cp)

    return split_outputs


def build_tight_action_arc_cut(
    video_path: str,
    output_path: str,
    motion_threshold: float = 0.025,
    audio_threshold: float = 0.035,
    margin_sec: float = 0.35,
    target_lufs: float = -14.2,
) -> dict:
    """
    Two-Tier Tight Story/Boss Cut helper powered by `auto-editor`:
    Creates a compact high-retention action/story cut at `output_path` WITHOUT altering
    the uncut archival master (`video_path`), then applies linear EBU R128 mastering and
    verifies zero distortion/clipping via `verify_audio_seamlessness()`.
    """
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"Source not found: {video_path}"}
    if not output_path or os.path.abspath(output_path) == os.path.abspath(video_path):
        raise ValueError("Refusing to overwrite uncut archival source video_path in build_tight_action_arc_cut()")

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    orig_dur = float((_probe_basic_info(video_path) or {}).get("duration", 0.0) or 0.0)

    ae_bin = shutil.which("auto-editor") or "/opt/homebrew/bin/auto-editor"
    if not os.path.exists(ae_bin):
        return {"status": "error", "error": "auto-editor binary not installed"}

    edit_expr = f"audio:threshold={float(audio_threshold)},stream=all or motion:threshold={float(motion_threshold)}"
    cmd = [
        ae_bin,
        video_path,
        "--edit", edit_expr,
        "--margin", f"{float(margin_sec):.2f}sec",
        "--no-open",
        "-o", output_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if res.returncode != 0 or not os.path.exists(output_path):
        return {"status": "error", "error": (res.stderr or res.stdout or "auto-editor failed")[-300:]}

    from audio_mastering import master_video_audio, verify_audio_seamlessness
    master_video_audio(output_path, in_place=True, force=True, target_lufs=target_lufs)
    audio_qa = verify_audio_seamlessness(output_path)
    new_dur = float((_probe_basic_info(output_path) or {}).get("duration", 0.0) or 0.0)
    return {
        "status": "ok" if audio_qa.get("passed") else "warn_audio_qa",
        "output_path": os.path.abspath(output_path),
        "original_duration": round(orig_dur, 2),
        "new_duration": round(new_dur, 2),
        "audio_qa": audio_qa,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        vp = sys.argv[1]
        is_afk_flag = "afk" in vp.lower() or "screenrecording" in vp.lower()
        if "--apply" in sys.argv:
            print(json.dumps(smart_trim_and_excise_dead_air(vp, is_afk=is_afk_flag, in_place=True), indent=2))
        else:
            ts, te, r = detect_head_tail_trim_points(vp, is_afk=is_afk_flag)
            print(json.dumps({"trim_start": ts, "trim_end": te, "reasons": r}, indent=2))
    else:
        print("Usage: python3 video_editor.py <video_path> [--apply]")
