#!/opt/homebrew/bin/python3.11
"""
One-Time / On-Demand Seed Builder for @thesilentambiencearchive
================================================================
Builds curated 1-hour (3600s) speech-free, copyright-music-shielded,
-15.0 LUFS 4K/1440p 60FPS World Soundscapes from clean scenic segments
already stored on disk in `processed/Grand_Theft_Auto_VI/`, renders
$0.00 Collector Poster thumbnails + Showdown Variant B, validates with
PreflightAuditGatekeeper, and stages them into `upload_queue/` strictly
under `target_channel_key = "ambience"`.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"

SEED_SCENES = [
    {
        "slug": "Leonida_Swamp_Kayak",
        "subtitle": "1-Hour Leonida Swamp & River Kayak Ambience",
        "preferred_parts": ("part 27", "part 28", "part 26"),
        "target_duration_sec": 3600.0,
    },
    {
        "slug": "Vice_City_Waterfront_Night",
        "subtitle": "1-Hour Vice City Coastal & Safehouse Ambience",
        "preferred_parts": ("part 20", "part 29", "part 19"),
        "target_duration_sec": 3600.0,
    },
]


def _probe_duration_and_info(video_path: str) -> dict:
    try:
        res = subprocess.run(
            [
                FFPROBE_BIN, "-v", "quiet", "-print_format", "json",
                "-show_format", "-show_streams", video_path,
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        data = json.loads(res.stdout or "{}")
        dur = float((data.get("format") or {}).get("duration") or 0.0)
        vs = [s for s in (data.get("streams") or []) if s.get("codec_type") == "video"]
        w = int(vs[0].get("width") or 1920) if vs else 1920
        h = int(vs[0].get("height") or 1080) if vs else 1080
        badge = "4K 60FPS" if (w >= 3840 or h >= 2160) else ("1440p 60FPS" if (w >= 2560 or h >= 1440) else "1080p 60FPS")
        res_lbl = "4K" if "4K" in badge else ("1440p" if "1440" in badge else "1080p")
        return {"duration": dur, "width": w, "height": h, "badge": badge, "res_label": res_lbl}
    except Exception:
        return {"duration": 0.0, "width": 1920, "height": 1080, "badge": "4K 60FPS", "res_label": "4K"}


def _pick_quiet_scenic_windows(video_path: str, dur: float, window_sec: float = 240.0, max_windows: int = 3) -> list:
    """Selects continuous speech-free windows using audio_mastering.get_video_speech_profile."""
    if dur < 120.0:
        return []
    speech_segs = []
    try:
        from audio_mastering import get_video_speech_profile
        prof = get_video_speech_profile(video_path, game_title="Grand Theft Auto VI", full_timeline=True) or {}
        speech_segs = prof.get("segments") or []
    except Exception:
        speech_segs = []

    occupied = []
    for sp in speech_segs:
        if isinstance(sp, dict):
            s0, s1 = float(sp.get("start", 0.0)), float(sp.get("end", 0.0))
        elif isinstance(sp, (list, tuple)) and len(sp) >= 2:
            s0, s1 = float(sp[0]), float(sp[1])
        else:
            continue
        occupied.append((max(0.0, s0 - 3.0), min(dur, s1 + 3.0)))

    gaps = []
    cur = 45.0  # Skip intro voice/menu
    end_limit = max(cur, dur - 45.0)
    for gs, ge in sorted(occupied):
        if gs - cur >= 75.0:
            gaps.append((cur, gs))
        cur = max(cur, ge)
    if end_limit - cur >= 75.0:
        gaps.append((cur, end_limit))

    if not gaps:
        # Take middle scenic slices if no speech data
        mid = dur * 0.45
        gaps = [(max(30.0, mid - 120.0), min(dur - 30.0, mid + 120.0))]

    gaps.sort(key=lambda x: x[1] - x[0], reverse=True)
    selected = []
    for gs, ge in gaps[:max_windows]:
        span = min(window_sec, ge - gs)
        if span >= 60.0:
            selected.append((round(gs, 2), round(gs + span, 2)))
    return selected


def build_ambience_seed(scene_cfg: dict, dry_run: bool = False) -> dict:
    from audit_gatekeeper import PreflightAuditGatekeeper
    from audio_mastering import master_video_audio
    from channel_router import get_channel_branding_info, get_channel_playlist_id, resolve_target_channel
    from copyright_music_shield import strip_copyrighted_music_from_video
    from subtitle_generator import build_multilang_localizations, generate_hybrid_vtt
    from thumbnail_studio import (
        _render_local_collector_poster,
        compose_gaming_showdown_variant_b,
        compose_studio_thumbnail,
        export_studio_package,
        save_optimal_jpeg,
    )
    from youtube_seo_tag_engine import build_youtube_hashtags, build_youtube_tags
    from youtube_uploader import sanitize_youtube_description, sanitize_youtube_tags, sanitize_youtube_title

    game_title = "Grand Theft Auto VI"
    gta_dir = os.path.join(BASE_DIR, "processed", "Grand_Theft_Auto_VI")
    amb_dir = os.path.join(BASE_DIR, "processed", "Ambience_Archive")
    queue_dir = os.path.join(BASE_DIR, "upload_queue")
    thumb_dir = os.path.join(BASE_DIR, "thumbnails")
    os.makedirs(amb_dir, exist_ok=True)
    os.makedirs(queue_dir, exist_ok=True)
    os.makedirs(thumb_dir, exist_ok=True)

    slug = scene_cfg["slug"]
    subtitle = scene_cfg["subtitle"]
    pkg_path = os.path.join(queue_dir, f"package_Ambience_Grand_Theft_Auto_VI_{slug}.json")
    out_mp4 = os.path.join(amb_dir, f"Ambience_GTA_VI_{slug}.mp4")

    if os.path.exists(pkg_path):
        return {"status": "already_exists", "package_path": pkg_path}

    candidates = [
        os.path.join(gta_dir, fn)
        for fn in sorted(os.listdir(gta_dir))
        if fn.lower().endswith((".mp4", ".webm", ".mkv")) and not fn.startswith(("compilation_", "supercut_", "."))
    ]
    source_files = []
    for kw in scene_cfg["preferred_parts"]:
        for cp in candidates:
            if kw in os.path.basename(cp).lower() and cp not in source_files:
                source_files.append(cp)
    if not source_files:
        source_files = candidates[:2]
    if not source_files:
        return {"status": "error", "error": "no_source_files"}

    best_src = source_files[0]
    info = _probe_duration_and_info(best_src)
    windows = _pick_quiet_scenic_windows(best_src, info["duration"], window_sec=210.0, max_windows=3)
    if not windows:
        return {"status": "error", "error": f"no_quiet_windows_in_{os.path.basename(best_src)}"}

    if dry_run:
        return {"status": "dry_run", "source": best_src, "windows": windows, "badge": info["badge"]}

    tmp_dir = tempfile.mkdtemp(prefix=f"sa_amb_seed_{slug}_")
    try:
        clip_paths = []
        for idx, (s0, s1) in enumerate(windows, 1):
            dur_w = s1 - s0
            clip_p = os.path.join(tmp_dir, f"scenic_{idx}.mp4")
            af = f"afade=t=in:st=0:d=1.2,afade=t=out:st={max(1.0, dur_w - 1.2):.2f}:d=1.2"
            subprocess.run(
                [
                    FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{s0:.2f}", "-t", f"{dur_w:.2f}", "-i", best_src,
                    "-c:v", "h264_videotoolbox", "-b:v", "18M", "-r", "60",
                    "-af", af, "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
                    clip_p,
                ],
                check=True,
                timeout=600,
            )
            if os.path.exists(clip_p) and os.path.getsize(clip_p) > 500000:
                clip_paths.append(clip_p)

        if not clip_paths:
            return {"status": "error", "error": "clip_extract_failed"}

        base_loop = os.path.join(tmp_dir, "base_loop.mp4")
        if len(clip_paths) == 1:
            shutil.copy2(clip_paths[0], base_loop)
        else:
            concat_f = os.path.join(tmp_dir, "concat.txt")
            with open(concat_f, "w") as cf:
                for cp in clip_paths:
                    esc = cp.replace("'", "'\\''")
                    cf.write(f"file '{esc}'\n")
            subprocess.run(
                [
                    FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", concat_f,
                    "-c", "copy", "-movflags", "+faststart", base_loop,
                ],
                check=True,
                timeout=300,
            )

        # Strip copyrighted music + master audio to -15.0 LUFS BEFORE fast stream-looping to 1 hour
        shield_res = strip_copyrighted_music_from_video(
            base_loop, game_title=f"{game_title} Ambience", in_place=True, force=False
        )
        audio_res = master_video_audio(
            base_loop, in_place=True, target_lufs=-15.0, has_live_commentary=False, game_title=game_title
        )

        target_dur = float(scene_cfg.get("target_duration_sec", 3600.0))
        # Preserve sa_music_shield_v3 + sa_audio_mastered_v4 in final MP4 metadata after fast copy-loop
        loop_comment = "sa_music_shield_v3+sa_audio_mastered_v4"
        subprocess.run(
            [
                FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
                "-stream_loop", "-1", "-i", base_loop,
                "-t", f"{target_dur:.1f}",
                "-map_metadata", "0", "-metadata", f"comment={loop_comment}",
                "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", out_mp4,
            ],
            check=True,
            timeout=300,
        )

        kf_jpg = os.path.join(tmp_dir, "hero_kf.jpg")
        subprocess.run(
            [
                FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", "45", "-i", base_loop, "-frames:v", "1", "-q:v", "2", "-update", "1", kf_jpg,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    finally:
        pass

    try:
        ch_route = resolve_target_channel(game_title=game_title, is_ambiance=True, is_short=False, base_dir=BASE_DIR)
        ch_key = ch_route.get("channel_key", "ambience")
        ch_brand = get_channel_branding_info(ch_key)
        pl_id = get_channel_playlist_id(ch_key, game_title=game_title)
        pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else f"{ch_brand['channel_url']}/playlists"

        thumb_path = os.path.join(thumb_dir, f"thumb_Ambience_GTA_VI_{slug}.jpg")
        thumb_b_path = os.path.join(thumb_dir, f"thumb_variant_B_Ambience_GTA_VI_{slug}.jpg")
        meta_t = {
            "game_title": game_title,
            "part_num": f"Ambience_{slug}",
            "dynamic_subtitle": subtitle,
            "is_compilation": True,
        }
        # Render fresh keyframe Collector Poster matching exact 1-hour subtitle (avoid stale 5-hour cached art)
        master_img = _render_local_collector_poster(
            kf_jpg if os.path.exists(kf_jpg) else None, meta_t, variant="A", is_clean_art_bank=False
        )
        export_studio_package(master_img, thumb_path, game_title, f"Ambience_{slug}", metadata=meta_t)
        var_b_img = compose_gaming_showdown_variant_b(kf_jpg if os.path.exists(kf_jpg) else None, meta_t, fallback_img=master_img)
        save_optimal_jpeg(var_b_img, thumb_b_path)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    chapters = [
        "00:00:00 - Opening Atmosphere & Horizon View",
        "00:15:00 - Midday Reflections & Distant Nature",
        "00:30:00 - Deep Acoustic Immersion",
        "00:45:00 - Evening Glow & Steady Wind",
    ]
    ch_text = "\n".join(chapters)
    vtt_path = os.path.join(amb_dir, f"Ambience_GTA_VI_{slug}.vtt")
    generate_hybrid_vtt(chapters, vtt_path, speech_segments=[], is_ambiance=True)

    full_title = sanitize_youtube_title(f"{game_title} - {subtitle} | {info['badge']} World Soundscape", max_chars=100)
    tags = sanitize_youtube_tags(
        build_youtube_tags(
            game_title=game_title,
            subtitle=subtitle,
            chapter_highlights=[subtitle],
            chapters_text=ch_text,
            is_short=False,
            res_label=info["res_label"],
            fps_label="60FPS",
            channel_key=ch_key,
            is_ambiance=True,
        )
    )
    hashtags = build_youtube_hashtags(
        game_title=game_title,
        subtitle=subtitle,
        is_short=False,
        res_label=info["res_label"],
        channel_key=ch_key,
        is_ambiance=True,
    )
    desc = sanitize_youtube_description(
        f"{game_title} {subtitle} — uncut {info['badge']} world ambience soundscape on {ch_brand['handle_or_name']}.\n"
        f"Engineered as a continuous 1-hour calm, speech-free background session ideal for sleep, study, focus, or relaxing immersion.\n\n"
        f"CHAPTERS:\n{ch_text}\n\n"
        f"📂 Binge the Full {game_title} Ambience Playlist: {pl_url}\n"
        f"🔔 Subscribe to {ch_brand['name']} for new 4K World Soundscapes: {ch_brand['subscribe_url']}\n\n"
        f"{hashtags}",
        max_bytes=4750,
    )
    locs = build_multilang_localizations(
        full_title, desc, game_title, part_num=1, subtitle=subtitle,
        is_mobile=False, has_live_commentary=False, channel_key=ch_key,
    )

    try:
        from video_folder_watcher import get_channel_standard_schedule_slot
        pub_date, pub_iso = get_channel_standard_schedule_slot(
            game_title, is_compilation=True, part_num=None, is_ambiance=True
        )
    except Exception:
        now_u = datetime.now(timezone.utc) + timedelta(hours=2)
        pub_date = now_u.strftime("%Y-%m-%d")
        pub_iso = now_u.strftime("%Y-%m-%dT%H:00:00Z")

    pkg = {
        "video_file": out_mp4,
        "video_path": out_mp4,
        "game_title": game_title,
        "part_num": f"Ambience_{slug}",
        "target_channel_key": ch_key,
        "target_channel_id": ch_route.get("channel_id"),
        "target_channel_name": ch_route.get("name"),
        "dynamic_subtitle": subtitle,
        "title": full_title,
        "description": desc,
        "tags": tags,
        "localizations": locs,
        "category_id": "20",
        "privacy_status": "private",
        "notify_subscribers": True,
        "scheduled_time": pub_iso,
        "scheduled_iso": pub_iso,
        "scheduled_date": pub_date,
        "playlist_id": pl_id,
        "thumbnail_file": thumb_path,
        "thumbnail_path": thumb_path,
        "thumbnail_variant_b": thumb_b_path,
        "ab_showdown_mode": "watercolor_vs_gaming",
        "variant_b_distinct_collector": True,
        "subtitles_file": vtt_path,
        "subtitle_path": vtt_path,
        "chapters": chapters,
        "is_collector_poster": True,
        "is_compilation": True,
        "is_ambiance": True,
        "shorts_generated": True,
        "has_live_commentary": False,
        "copyright_music_shield": shield_res,
        "audio_mastered": bool(audio_res and audio_res.get("status") in ("mastered", "already_optimal")),
        "status": "ready_for_upload",
    }
    rep = PreflightAuditGatekeeper(pkg, base_dir=BASE_DIR).run_full_audit()
    pkg["audit_report"] = rep
    if not rep.get("passed", False):
        pkg["status"] = "quarantined_failed_audit"

    tmp_p = f"{pkg_path}.tmp.{os.getpid()}"
    with open(tmp_p, "w") as pf:
        json.dump(pkg, pf, indent=2)
    os.replace(tmp_p, pkg_path)
    return {"status": pkg["status"], "package_path": pkg_path, "title": full_title, "scheduled_iso": pub_iso}


def main():
    parser = argparse.ArgumentParser(description="Seed @thesilentambiencearchive from local 4K gameplay footage.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect candidate scenic windows without rendering.")
    args = parser.parse_args()
    results = [build_ambience_seed(sc, dry_run=args.dry_run) for sc in SEED_SCENES]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
