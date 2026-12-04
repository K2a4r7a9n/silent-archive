#!/usr/bin/env python3
import os
import sys
import json
import subprocess

def format_timestamp(seconds):
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    else:
        return f"{mins:02d}:{secs:02d}"

def find_downloaded_file(base_path):
    for candidate in [base_path, base_path + ".mp4", base_path + ".mkv", base_path + ".webm"]:
        if os.path.exists(candidate) and os.path.getsize(candidate) > 1000000:
            return candidate
    # Check directory for matching prefix
    parent = os.path.dirname(base_path)
    prefix = os.path.basename(base_path)
    if os.path.exists(parent):
        for fname in os.listdir(parent):
            if fname.startswith(prefix) and not fname.endswith(".part") and not fname.endswith(".temp"):
                full = os.path.join(parent, fname)
                if os.path.getsize(full) > 1000000:
                    return full
    return None

def download_episode_from_youtube(video_id, output_path):
    existing = find_downloaded_file(output_path)
    if existing:
        print(f"Episode {video_id} already cached at: {existing}", flush=True)
        return existing
        
    print(f"[YT-DLP] Downloading source episode from YouTube (ID: {video_id})...", flush=True)
    url = f"https://www.youtube.com/watch?v={video_id}"
    cmd = [
        sys.executable, "-m", "yt_dlp", "--js-runtimes", "node:/opt/homebrew/bin/node",
        "-f", "bestvideo+bestaudio/best",
        "--merge-output-format", "mp4",
        "-o", output_path, url
    ]
    env = dict(os.environ)
    env["PATH"] = "/opt/homebrew/bin:" + env.get("PATH", "")
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    
    existing = find_downloaded_file(output_path)
    if existing:
        print(f"SUCCESS: Downloaded source episode ({os.path.getsize(existing)/(1024*1024):.2f} MB): {existing}", flush=True)
        return existing
    else:
        print(f"Warning: yt-dlp download failed for video {video_id}: {res.stderr[-300:] if res.stderr else 'Unknown error'}", flush=True)
        return None

def _resolve_comp_channel_meta(game_title: str, is_ambiance: bool = False) -> dict:
    """Resolves target channel key, branding URLs, and channel-scoped playlist for compilations & gateway clips."""
    ch_key = "main"
    ch_id = "UCGZKYQYDbCg-xtUVYyShO-A"
    ch_name = "The Silent Game Archive"
    ch_url = "https://www.youtube.com/@thesilentgamearchive"
    ch_sub_url = "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
    pl_id = ""
    pl_url = f"{ch_url}/playlists"
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info, get_channel_playlist_id
        rt = resolve_target_channel(game_title=game_title, is_ambiance=is_ambiance, is_short=False)
        ch_key = rt.get("channel_key", "main")
        ch_id = rt.get("channel_id") or ch_id
        br = get_channel_branding_info(ch_key)
        ch_name = br.get("name") or ch_name
        ch_url = br.get("channel_url") or ch_url
        ch_sub_url = br.get("subscribe_url") or ch_sub_url
        pl_url = f"{ch_url}/playlists"
        if ch_key != "main":
            pl_id = get_channel_playlist_id(ch_key, game_title=game_title) or ""
            if pl_id:
                pl_url = f"https://www.youtube.com/playlist?list={pl_id}"
        else:
            from auto_comment_daemon import get_playlist_for_game
            import re as _re_pl
            _, pl_url = get_playlist_for_game(game_title, channel_key="main")
            m_pl = _re_pl.search(r"list=([A-Za-z0-9_-]+)", pl_url or "")
            if m_pl:
                pl_id = m_pl.group(1)
    except Exception:
        pass
    return {
        "channel_key": ch_key,
        "channel_id": ch_id,
        "name": ch_name,
        "channel_url": ch_url,
        "subscribe_url": ch_sub_url,
        "playlist_id": pl_id,
        "playlist_url": pl_url,
    }


def build_compilation(game_title, parts_list, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    comp_filename = f"compilation_{game_title}_Full_Game.mp4".replace(" ", "_")
    comp_path = os.path.join(output_dir, comp_filename)
    
    print(f"\n==========================================")
    print(f"[COMPILATION BUILDER] Creating Full Game Mega-Movie for: {game_title}")
    print(f"==========================================")
    
    if os.path.exists(comp_path) and os.path.getsize(comp_path) > 10000000:
        print(f"Master compilation video already rendered at: {comp_path} ({os.path.getsize(comp_path)/(1024*1024):.2f} MB)", flush=True)
        # Calculate merged chapters for metadata
        current_offset = 0
        merged_chapters = []
        for idx, part in enumerate(parts_list, 1):
            dur = part.get("duration", 2400)
            start_ts = format_timestamp(current_offset)
            part_name = part.get("subtitle", f"Part {idx}")
            merged_chapters.append(f"{start_ts} - Part {idx}: {part_name}")
            current_offset += dur
            
        comp_title = f"{game_title} - FULL GAME Playthrough (4K 60FPS No Commentary) | Complete Movie"
        if len(comp_title) > 100:
            comp_title = f"{game_title} - FULL GAME Playthrough | 4K No Commentary"
            
        _cm_cached = _resolve_comp_channel_meta(game_title)
        comp_desc = (
            f"Full game playthrough of {game_title} in crisp 4K 60FPS Ultra Settings with No Commentary.\n"
            f"This complete movie compilation includes all chapters, main story quests, side missions, and full ending.\n\n"
            f"📍 Complete Movie Chapters & Timestamps:\n" + "\n".join(merged_chapters) + "\n\n"
            f"🎮 Subscribe to {_cm_cached['name']} for daily high-quality playthroughs!\n"
            f"{_cm_cached['channel_url']}\n\n"
            f"#{game_title.replace(' ', '')} #FullGame #NoCommentary #Playthrough #CompleteGame #Gaming"
        )
        return {
            "game_title": game_title,
            "is_compilation": True,
            "target_channel_key": _cm_cached["channel_key"],
            "target_channel_id": _cm_cached["channel_id"],
            "playlist_id": _cm_cached["playlist_id"],
            "title": comp_title,
            "description": comp_desc,
            "merged_chapters": merged_chapters,
            "total_duration_sec": current_offset,
            "total_duration_str": format_timestamp(current_offset),
            "parts_included": len(parts_list),
            "video_path": comp_path
        }
    
    # Check or download episode files
    episode_files = []
    temp_download_dir = os.path.join(output_dir, "temp_episodes", game_title.replace(" ", "_"))
    os.makedirs(temp_download_dir, exist_ok=True)
    
    for idx, p in enumerate(parts_list, 1):
        if p.get("path") and os.path.exists(p["path"]):
            episode_files.append(p["path"])
        elif p.get("id"):
            dl_path = os.path.join(temp_download_dir, f"part_{idx}_{p['id']}.mp4")
            downloaded = download_episode_from_youtube(p["id"], dl_path)
            if downloaded:
                episode_files.append(downloaded)
                
    # Calculate merged chapter timestamps (including sub-chapters per part if available)
    current_offset = 0
    merged_chapters = []
    
    for idx, part in enumerate(parts_list, 1):
        dur = part.get("duration", 2400)
        start_ts = format_timestamp(current_offset)
        part_no = part.get("part", idx)
        part_name = part.get("subtitle", f"Part {part_no}")
        merged_chapters.append(f"{start_ts} - Part {part_no}: {part_name}")
        for ch in part.get("chapters", [])[1:]:
            try:
                raw_ts = ch.get("timestamp", "00:00")
                segs = [int(x) for x in raw_ts.split(":")]
                ch_sec = (segs[0] * 3600 + segs[1] * 60 + segs[2]) if len(segs) == 3 else (segs[0] * 60 + segs[1])
                if 15 <= ch_sec < (dur - 15):
                    merged_chapters.append(f"{format_timestamp(current_offset + ch_sec)} - {ch.get('title', 'Milestone')}")
            except Exception:
                pass
        current_offset += dur
        
    comp_title = f"{game_title} - FULL GAME Playthrough (4K 60FPS No Commentary) | Complete Movie"
    if len(comp_title) > 100:
        comp_title = f"{game_title} - FULL GAME Playthrough | 4K No Commentary"
        
    _cm_comp = _resolve_comp_channel_meta(game_title)
    comp_desc = (
        f"Full game playthrough of {game_title} in crisp 4K 60FPS Ultra Settings with No Commentary.\n"
        f"This complete movie compilation includes all chapters, main story quests, side missions, and full ending.\n\n"
        f"📍 Complete Movie Chapters & Timestamps:\n" + "\n".join(merged_chapters) + "\n\n"
        f"🎮 Subscribe to {_cm_comp['name']} for daily high-quality playthroughs!\n"
        f"{_cm_comp['channel_url']}\n\n"
        f"#{game_title.replace(' ', '')} #FullGame #NoCommentary #Playthrough #CompleteGame #Gaming"
    )

    clean_slug = game_title.replace(" ", "_").replace(":", "").replace("'", "")
    thumb_rel = f"thumbnails/thumb_{clean_slug}_Full_Movie.jpg"
    meta = {
        "game_title": game_title,
        "is_compilation": True,
        "target_channel_key": _cm_comp["channel_key"],
        "target_channel_id": _cm_comp["channel_id"],
        "playlist_id": _cm_comp["playlist_id"],
        "part_num": "Full_Movie",
        "dynamic_subtitle": f"Complete Game Movie (Parts 1-{len(parts_list)})",
        "title": comp_title,
        "description": comp_desc,
        "merged_chapters": merged_chapters,
        "total_duration_sec": current_offset,
        "total_duration_str": format_timestamp(current_offset),
        "parts_included": len(parts_list),
        "thumbnail_file": f"thumb_{clean_slug}_Full_Movie.jpg",
        "thumbnail_path": os.path.join(os.path.dirname(os.path.abspath(__file__)), thumb_rel),
    }
    
    if len(episode_files) == len(parts_list) and len(episode_files) > 0:
        print(f"Stitching {len(episode_files)} video files using FFmpeg...", flush=True)
        normalized_files = []
        for idx, ef in enumerate(episode_files, 1):
            norm_mp4 = os.path.join(temp_download_dir, f"norm_part_{idx}.mp4")
            if os.path.exists(norm_mp4) and os.path.getsize(norm_mp4) > 1000000:
                normalized_files.append(norm_mp4)
            else:
                # Fast remux to mp4 container
                print(f"Normalizing part {idx} to MP4 container...", flush=True)
                cmd_remux = ["ffmpeg", "-y", "-i", ef, "-c", "copy", norm_mp4]
                r_remux = subprocess.run(cmd_remux, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if r_remux.returncode == 0 and os.path.exists(norm_mp4):
                    normalized_files.append(norm_mp4)
                else:
                    # Fallback copy original file if remux fails
                    normalized_files.append(ef)
                    
        concat_txt = os.path.join(output_dir, f"concat_{game_title.replace(' ', '_')}.txt")
        with open(concat_txt, "w") as f:
            for nf in normalized_files:
                escaped_nf = nf.replace("'", "'\\''")
                f.write(f"file '{escaped_nf}'\n")
                
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", concat_txt, "-c", "copy", comp_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode != 0 or not os.path.exists(comp_path):
            print(f"Stream copy concat failed, re-encoding master compilation MP4 with FFmpeg...", flush=True)
            cmd_reencode = [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", concat_txt, "-c:v", "h264_videotoolbox", "-b:v", "12M", "-c:a", "aac", "-b:a", "192k", comp_path
            ]
            res = subprocess.run(cmd_reencode, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
        if os.path.exists(comp_path) and os.path.getsize(comp_path) > 1000000:
            print(f"SUCCESS: Rendered Full Game compilation video ({os.path.getsize(comp_path)/(1024*1024):.2f} MB): {comp_path}", flush=True)
            meta["video_path"] = comp_path
            try:
                import shutil
                shutil.rmtree(temp_download_dir, ignore_errors=True)
            except Exception:
                pass
        else:
            print(f"Note: FFmpeg concat skipped or errored; compilation metadata package ready.", flush=True)
    else:
        print(f"[NOTE] Episode files for all parts not found locally ({len(episode_files)}/{len(parts_list)} found). Compilation metadata package generated.", flush=True)
        
    meta_json = os.path.join(output_dir, f"package_{game_title}_Compilation.json".replace(" ", "_"))
    with open(meta_json, "w") as f:
        json.dump(meta, f, indent=2)
        
    print(f"Compilation package saved: {meta_json}")
    return meta


_PEAK_ACTION_KWS = (
    "boss", "showdown", "heist", "chase", "ambush", "siege",
    "climax", "finale", "elite", "shootout", "escape", "raid",
)

_SCENIC_SKIP_KWS = (
    "ambience", "ambiance", "river views", "waterfront views", "waterfront deck",
    "day to night", "safehouse views", "social media browsing", "workout", "haircut",
)


def _is_scenic_or_filler_episode(part_info: dict) -> bool:
    """Returns True when an episode's title/subtitle indicates chill/scenic/menu downtime unsuitable for action Supercuts."""
    blob = f"{part_info.get('title', '')} {part_info.get('subtitle', '')}".lower()
    return any(k in blob for k in _SCENIC_SKIP_KWS)


def select_peak_supercut_window(
    part_info: dict,
    game_title: str,
    base_dir: str = None,
    target_clip_sec: float = 120.0,
    allow_fallback: bool = True,
    snap_scene: bool = False,
) -> tuple:
    """
    Selects the highest-excitement `(start_sec, clip_len)` window (`75s..150s`) for a
    10-15 minute Discovery Supercut:
      1. Scored `viral_score >= 8` peak timestamps from `shorts_schedule.json`
      2. Action/Boss/Heist/Chase chapter (or subtitle) match
      3. Optional scene-boundary snap within ±10s when local video exists
      4. When `allow_fallback=False`, returns `(None, 0.0)` instead of arbitrary mid-episode cuts.
    """
    import re
    dur = float(part_info.get("duration") or 1800.0)
    clip_len = max(75.0, min(150.0, float(target_clip_sec or 120.0)))
    if dur <= clip_len + 25.0:
        clip_len = max(30.0, dur * 0.5)

    part_no = part_info.get("part")
    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    is_scenic = _is_scenic_or_filler_episode(part_info)

    def _maybe_snap_scene(ts_val: float) -> float:
        if not snap_scene:
            return round(ts_val, 2)
        vp = part_info.get("path")
        if not vp or not os.path.exists(vp):
            return round(ts_val, 2)
        try:
            from video_editor import detect_scene_boundaries_window
            bounds = detect_scene_boundaries_window(vp, max(0.0, ts_val - 10.0), ts_val + 10.0)
            if bounds:
                nearest = min(bounds, key=lambda b: abs(b - ts_val))
                if abs(nearest - ts_val) <= 10.0 and 15.0 <= nearest < (dur - clip_len - 10.0):
                    return round(float(nearest), 2)
        except Exception:
            pass
        return round(ts_val, 2)

    # Priority 1: AI-scored Shorts peak timestamp for this game + part
    sched_p = os.path.join(bdir, "shorts_schedule.json")
    if os.path.exists(sched_p) and part_no is not None:
        try:
            g_norm = re.sub(r"[^a-z0-9]", "", str(game_title or "").lower())
            s_items = json.load(open(sched_p)).get("scheduled_shorts", [])
            scored = []
            for s in s_items:
                sg = re.sub(r"[^a-z0-9]", "", str(s.get("game") or "").lower())
                sp = int(float(s.get("part") or -1)) if s.get("part") is not None else -1
                v_score = float(s.get("viral_score") or 0)
                if sg == g_norm and sp == int(float(part_no)) and v_score >= (8.5 if (is_scenic and not allow_fallback) else 8.0):
                    ts_p = float(s.get("parent_timestamp_sec") or 0)
                    if ts_p >= 15.0:
                        scored.append((v_score, ts_p))
            if scored:
                scored.sort(reverse=True)
                best_ts = max(15.0, min(dur - clip_len - 10.0, scored[0][1] - 15.0))
                return _maybe_snap_scene(best_ts), round(clip_len, 2)
        except Exception:
            pass

    if not allow_fallback and is_scenic:
        return (None, 0.0)

    # Priority 2: Action / Boss / Heist / Chase chapter match
    chapters = part_info.get("chapters") or []
    for ch in chapters:
        ch_str = ch.get("title", "") if isinstance(ch, dict) else str(ch)
        ch_ts = None
        if isinstance(ch, dict) and ch.get("timestamp"):
            raw_ts = str(ch.get("timestamp"))
        else:
            m_t = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", ch_str.strip())
            if not m_t:
                continue
            raw_ts = m_t.group(1)
            ch_str = m_t.group(2)
        if any(k in ch_str.lower() for k in _PEAK_ACTION_KWS):
            try:
                segs = [int(x) for x in raw_ts.split(":")]
                ch_ts = (segs[0] * 3600 + segs[1] * 60 + segs[2]) if len(segs) == 3 else (segs[0] * 60 + segs[1])
                if 15.0 <= ch_ts < (dur - clip_len - 10.0):
                    return _maybe_snap_scene(float(ch_ts)), round(clip_len, 2)
            except Exception:
                continue

    sub_low = str(part_info.get("subtitle") or "").lower()
    if any(k in sub_low for k in _PEAK_ACTION_KWS):
        sub_ts = max(15.0, min(dur - clip_len - 10.0, dur * 0.45))
        return _maybe_snap_scene(sub_ts), round(clip_len, 2)

    if not allow_fallback:
        return (None, 0.0)

    fallback_st = max(15.0, min(dur - clip_len - 10.0, dur * 0.55))
    return _maybe_snap_scene(fallback_st), round(clip_len, 2)


def build_boss_action_supercut(game_title, parts_list, output_dir, vol_num=1, require_verified_peaks=True):
    """
    Extracts verified peak Boss, Heist & Action segments from qualifying episodes in `parts_list`
    via `select_peak_supercut_window()` into a curated 10-15 minute Discovery Supercut with
    smooth audio/video fades and accurate Live-Comms / resolution framing.
    """
    import re
    os.makedirs(output_dir, exist_ok=True)
    clean_slug = game_title.replace(" ", "_").replace(":", "")
    supercut_mp4 = os.path.join(output_dir, f"supercut_{clean_slug}_Vol_{vol_num}_Bosses.mp4")
    temp_dir = os.path.join(output_dir, "temp_supercut", f"{clean_slug}_v{vol_num}")
    os.makedirs(temp_dir, exist_ok=True)

    try:
        from audio_mastering import _get_aac_encoder
        aac_enc = _get_aac_encoder()
    except Exception:
        aac_enc = "aac"

    clip_files = []
    supercut_chapters = []
    cur_offset = 0
    base_dir = os.path.dirname(os.path.abspath(__file__))

    for idx, p in enumerate(parts_list, 1):
        vid_path = p.get("path")
        sub = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", p.get("subtitle", f"Part {p.get('part', idx)} Climax Highlight"))
        part_no = p.get("part", idx)

        start_sec, clip_len = select_peak_supercut_window(
            p,
            game_title,
            base_dir=base_dir,
            target_clip_sec=120.0,
            allow_fallback=not require_verified_peaks,
            snap_scene=bool(vid_path and os.path.exists(vid_path)),
        )
        if start_sec is None or clip_len <= 0:
            continue

        if vid_path and os.path.exists(vid_path):
            clip_out = os.path.join(temp_dir, f"boss_clip_p{part_no}.mp4")
            if not (os.path.exists(clip_out) and os.path.getsize(clip_out) > 500000):
                fade_out_v = max(0.5, clip_len - 0.30)
                fade_out_a = max(0.1, clip_len - 0.04)
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{start_sec:.2f}",
                    "-t", f"{clip_len:.2f}",
                    "-i", vid_path,
                    "-vf", f"fade=t=in:st=0:d=0.30,fade=t=out:st={fade_out_v:.2f}:d=0.30",
                    "-af", f"afade=t=in:st=0:d=0.04:curve=qsin,afade=t=out:st={fade_out_a:.2f}:d=0.04:curve=qsin",
                    "-c:v", "h264_videotoolbox", "-b:v", "14M",
                    "-c:a", aac_enc, "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart",
                    clip_out,
                ]
                r_enc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if r_enc.returncode != 0 or not (os.path.exists(clip_out) and os.path.getsize(clip_out) > 500000):
                    subprocess.run(
                        ["ffmpeg", "-y", "-ss", f"{start_sec:.2f}", "-t", f"{clip_len:.2f}", "-i", vid_path, "-c", "copy", clip_out],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
            if os.path.exists(clip_out) and os.path.getsize(clip_out) > 500000:
                clip_files.append(clip_out)

        supercut_chapters.append(f"{format_timestamp(cur_offset)} - Part {part_no}: {sub}")
        cur_offset += int(clip_len)

    if len(clip_files) >= 2 and not (os.path.exists(supercut_mp4) and os.path.getsize(supercut_mp4) > 2000000):
        concat_file = os.path.join(temp_dir, "concat_supercut.txt")
        with open(concat_file, "w") as cf:
            for cpath in clip_files:
                esc = cpath.replace("'", "'\\''")
                cf.write(f"file '{esc}'\n")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_file, "-c", "copy", "-movflags", "+faststart", supercut_mp4],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    gt_low = game_title.lower()
    is_mob = "afk journey" in gt_low
    is_open_world = any(k in gt_low for k in ("grand theft auto", "gta", "cyberpunk"))
    has_live = any(
        bool(p.get("has_live_comms")) or "live comms" in f"{p.get('title', '')} {p.get('subtitle', '')}".lower()
        for p in parts_list
    )
    has_1440 = any("1440p" in f"{p.get('title', '')}".lower() for p in parts_list)
    if is_mob:
        fmt_tag = "Native Mobile 120FPS No Commentary"
    elif has_live:
        fmt_tag = "1440p 60FPS Live Comms" if has_1440 else "4K 60FPS Live Comms"
    else:
        fmt_tag = "4K 60FPS No Commentary"
    if is_open_world:
        sc_title = f"{game_title} - Best Chaos, Heists & Climax Moments (Vol. {vol_num}) | {fmt_tag}"[:100]
        sc_desc_lead = f"Best Chaos, Heists, Missions & Climax Highlights from {game_title} (Volume {vol_num}) in {fmt_tag}."
        sc_tags_line = f"#{game_title.replace(' ', '').replace(':', '')} #Highlights #Heists #NoCommentary #Playthrough"
    else:
        sc_title = f"{game_title} - All Bosses & Elite Showdowns (Vol. {vol_num}) | {fmt_tag}"[:100]
        sc_desc_lead = f"All Bosses, Arena Showdowns & Climax Encounters from {game_title} (Volume {vol_num}) in {fmt_tag}."
        sc_tags_line = f"#{game_title.replace(' ', '').replace(':', '')} #BossFights #NoCommentary #Playthrough"

    _cm_sc = _resolve_comp_channel_meta(game_title)
    sc_title = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", sc_title)
    sc_desc = re.sub(
        r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b",
        "Playthrough",
        (
            f"{sc_desc_lead}\n\n"
            f"📍 Highlight & Encounter Timestamps:\n" + "\n".join(supercut_chapters) + "\n\n"
            f"🔔 Subscribe to {_cm_sc['name']}: {_cm_sc['subscribe_url']}\n\n"
            f"{sc_tags_line}"
        ),
    )
    sc_meta = {
        "game_title": game_title,
        "is_compilation": True,
        "target_channel_key": _cm_sc["channel_key"],
        "target_channel_id": _cm_sc["channel_id"],
        "playlist_id": _cm_sc["playlist_id"],
        "is_boss_supercut": True,
        "volume_num": vol_num,
        "title": sc_title,
        "description": sc_desc,
        "merged_chapters": supercut_chapters,
        "total_duration_sec": cur_offset,
        "video_path": supercut_mp4 if os.path.exists(supercut_mp4) else None
    }
    meta_out = os.path.join(output_dir, f"package_{clean_slug}_Boss_Supercut_Vol_{vol_num}.json")
    with open(meta_out, "w") as f:
        json.dump(sc_meta, f, indent=2)
    return sc_meta


SERIES_MILESTONE_THRESHOLDS = {
    "poppy playtime": 2,
    "call of duty: modern warfare 4": 3,
}


def check_and_stage_milestone_compilation(game_title, part_num, base_dir, playlist_id="", milestone_parts=4, logger=None):
    """
    Automatically checks if a PC/Console story series has completed a milestone block:
    - Poppy Playtime chapters: every 2 parts (Complete Chapter Movie)
    - Call of Duty Campaign acts: every 3 parts (Complete Act Movie)
    - Standard PC/Console series: every 4 parts (Vol. 1, Vol. 2, Vol. 3)
    - Excludes AFK Journey (since daily date-specific mobile progression is better served as daily episodes)
      and Multiplayer/DMZ modes.
    If all local episode files exist in `processed/{Game_Slug}/`, losslessly stitches
    those episodes into a Full Movie / Arc Compilation + Boss Action Supercut.
    """
    if not game_title:
        return None
    try:
        p_int = int(float(part_num))
    except Exception:
        return None

    gt_low = game_title.lower()
    if "multiplayer" in gt_low or "dmz" in gt_low or "afk journey" in gt_low:
        return None
    effective_milestone = milestone_parts
    for k, thresh in SERIES_MILESTONE_THRESHOLDS.items():
        if k in gt_low:
            effective_milestone = thresh
            break

    if p_int < effective_milestone or (p_int % effective_milestone) != 0:
        return None

    start_part = p_int - effective_milestone + 1
    vol_num = p_int // effective_milestone
    clean_slug = game_title.replace(" ", "_").replace(":", "")
    proc_dir = os.path.join(base_dir, "processed", clean_slug)
    queue_dir = os.path.join(base_dir, "upload_queue")
    if not os.path.exists(proc_dir):
        return None

    parts_list = []
    for p_idx in range(start_part, p_int + 1):
        # Locate processed video file for p_idx
        found_vid = None
        for f in sorted(os.listdir(proc_dir)):
            if f.startswith(".") or not f.lower().endswith((".mp4", ".mov", ".mkv", ".webm")):
                continue
            import re
            m = re.search(r"part[_\s]*(\d+)", f, re.I)
            if m and int(m.group(1)) == p_idx:
                found_vid = os.path.join(proc_dir, f)
                break
        if not found_vid or not os.path.exists(found_vid):
            return None

        # Probe duration and read subtitle + chapters from upload_queue package if available
        dur = 1800.0
        try:
            res = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", found_vid],
                capture_output=True, text=True, timeout=10
            )
            dur = float(res.stdout.strip())
        except Exception:
            pass

        sub = f"Part {p_idx} Campaign"
        ep_chapters = []
        pkg_cand = os.path.join(queue_dir, f"package_{clean_slug}_Part_{p_idx}.json")
        if os.path.exists(pkg_cand):
            try:
                with open(pkg_cand) as pf:
                    pdata = json.load(pf)
                sub = pdata.get("dynamic_subtitle") or sub
                ep_chapters = pdata.get("chapters") or []
            except Exception:
                pass

        parts_list.append({
            "part": p_idx,
            "duration": dur,
            "subtitle": sub,
            "chapters": ep_chapters,
            "path": found_vid
        })

    if len(parts_list) < effective_milestone:
        return None

    msg = f"🎬 [AUTO COMPILATION ENGINE] Milestone Part {p_int} (Vol. {vol_num}) reached for {game_title}! Building Parts {start_part}-{p_int} Full Movie + Boss Supercut..."
    if logger:
        logger.info(msg)
    else:
        print(msg)

    comp_meta = build_compilation(game_title, parts_list, proc_dir)
    return comp_meta


def _resolve_series_processed_dir(game_title: str, base_dir: str) -> str:
    """Resolve `processed/<SeriesDir>` matching either clean slug or normalized alphanumeric comparison."""
    import re as _re
    proc_root = os.path.join(base_dir, "processed")
    if not os.path.isdir(proc_root):
        return ""
    direct = os.path.join(proc_root, game_title.replace(" ", "_").replace(":", ""))
    if os.path.isdir(direct):
        return direct
    target_norm = _re.sub(r"[^a-z0-9]", "", str(game_title or "").lower())
    for entry in sorted(os.listdir(proc_root)):
        ep = os.path.join(proc_root, entry)
        if os.path.isdir(ep) and _re.sub(r"[^a-z0-9]", "", entry.lower()) == target_norm:
            return ep
    return ""


def auto_queue_peak_discovery_supercuts(
    base_dir: str = None,
    max_supercuts: int = 1,
    min_parts: int = 4,
    dry_run: bool = False,
    allow_when_busy: bool = False,
) -> dict:
    """
    Auto-queues curated 10-15 minute Peak Discovery Supercuts (`build_boss_action_supercut`) for
    top-performing closed-loop winner series (`Grand Theft Auto VI` first, then `winner_series`),
    filtering to verified action/heist/boss episodes only and deferring whenever regular uploads
    or recent compilations already fill the schedule.
    """
    import glob as _glob
    import re as _re
    from datetime import datetime, timedelta, timezone

    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    q_dir = os.path.join(bdir, "upload_queue")
    sig_path = os.path.join(bdir, "channel_growth_signals.json")

    if not dry_run and not allow_when_busy and os.path.isdir(q_dir):
        now_utc = datetime.now(timezone.utc)
        near_reg_days = set()
        recent_comp_nearby = False
        for pf in _glob.glob(os.path.join(q_dir, "package_*.json")):
            try:
                pd = json.load(open(pf))
                if pd.get("status") == "retired_rigid_supercut":
                    continue
                s_iso = pd.get("scheduled_iso") or pd.get("scheduled_time") or ""
                if not s_iso:
                    continue
                s_dt = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
                if pd.get("is_compilation") or pd.get("is_ambiance"):
                    if abs((s_dt.date() - now_utc.date()).days) <= 7 and s_dt >= now_utc - timedelta(days=7):
                        recent_comp_nearby = True
                elif now_utc.date() <= s_dt.date() <= (now_utc + timedelta(days=4)).date():
                    near_reg_days.add(s_dt.date())
            except Exception:
                pass
        if len(near_reg_days) >= 3 or recent_comp_nearby:
            return {
                "status": "deferred_schedule_busy",
                "eligible_candidates": [],
                "queued": [],
                "busy_future_days": len(near_reg_days),
                "recent_comp_nearby": recent_comp_nearby,
            }

    priority_series = ["Grand Theft Auto VI"]
    if os.path.exists(sig_path):
        try:
            sig_d = json.load(open(sig_path))
            for ws in sig_d.get("winner_series", []):
                if ws and ws not in priority_series:
                    priority_series.append(ws)
        except Exception:
            pass

    # Map existing episode packages for rich subtitles/chapters
    pkg_files = (
        _glob.glob(os.path.join(q_dir, "package_*.json"))
        + _glob.glob(os.path.join(q_dir, "processed", "**", "package_*.json"), recursive=True)
    )
    meta_by_vid = {}
    for pf in pkg_files:
        try:
            pd = json.load(open(pf))
            vp = pd.get("video_path") or ""
            if vp:
                meta_by_vid[os.path.basename(vp)] = pd
        except Exception:
            pass

    existing_supercut_pkgs = set()
    for pf in pkg_files:
        bn = os.path.basename(pf)
        if "Boss_Supercut_Vol_" in bn:
            existing_supercut_pkgs.add(bn)

    eligible_candidates = []
    queued = []

    for game_title in priority_series:
        gt_low = game_title.lower()
        if "afk journey" in gt_low or "multiplayer" in gt_low:
            continue
        pdir = _resolve_series_processed_dir(game_title, bdir)
        if not pdir:
            continue

        ep_items = []
        for fn in sorted(os.listdir(pdir)):
            if fn.startswith(".") or not fn.lower().endswith((".mp4", ".mov", ".mkv", ".webm")):
                continue
            fl = fn.lower()
            if "compilation" in fl or "supercut" in fl or "ambience" in fl or "short_" in fl:
                continue
            fp = os.path.join(pdir, fn)
            if os.path.getsize(fp) < 50 * 1024 * 1024:
                continue
            m_pt = _re.search(r"part[_\s]*(\d+)", fn, _re.I)
            pt_no = int(m_pt.group(1)) if m_pt else (len(ep_items) + 1)
            pd = meta_by_vid.get(fn) or {}
            ep_items.append({
                "part": int(float(pd.get("part_num") or pt_no)),
                "duration": float(pd.get("duration") or 1800.0),
                "title": pd.get("title") or "",
                "has_live_comms": bool(pd.get("has_live_comms")),
                "subtitle": pd.get("dynamic_subtitle") or f"Part {pt_no} Action Highlight",
                "chapters": pd.get("chapters") or [],
                "path": fp,
            })

        ep_items.sort(key=lambda x: x["part"])
        verified_action_eps = [
            ep for ep in ep_items
            if select_peak_supercut_window(ep, game_title, base_dir=bdir, allow_fallback=False)[0] is not None
        ]
        total_vols = len(verified_action_eps) // int(min_parts)
        for v_idx in range(1, total_vols + 1):
            clean_slug = game_title.replace(" ", "_").replace(":", "")
            pkg_name = f"package_{clean_slug}_Boss_Supercut_Vol_{v_idx}.json"
            if pkg_name in existing_supercut_pkgs:
                continue
            chunk = verified_action_eps[(v_idx - 1) * int(min_parts): v_idx * int(min_parts)]
            eligible_candidates.append({
                "game_title": game_title,
                "volume_num": v_idx,
                "parts": [c["part"] for c in chunk],
                "pkg_name": pkg_name,
            })
            if not dry_run and len(queued) < int(max_supercuts):
                sc_meta = build_boss_action_supercut(game_title, chunk, q_dir, vol_num=v_idx)
                sc_pkg_path = os.path.join(q_dir, pkg_name)
                if sc_meta.get("video_path") and os.path.exists(sc_pkg_path):
                    try:
                        sc_d = json.load(open(sc_pkg_path))
                        sc_d["status"] = "awaiting_complete_package"
                        sc_d["part_num"] = f"Boss_Supercut_Vol_{v_idx}"
                        with open(sc_pkg_path, "w") as fw:
                            json.dump(sc_d, fw, indent=2)
                        _complete_supercut_package(sc_pkg_path, bdir)
                    except Exception:
                        pass
                queued.append({"game_title": game_title, "volume_num": v_idx, "pkg_name": pkg_name, "video_path": sc_meta.get("video_path")})
                existing_supercut_pkgs.add(pkg_name)
            break

    return {
        "status": "dry_run" if dry_run else ("queued" if queued else "none_eligible"),
        "eligible_candidates": eligible_candidates,
        "queued": queued,
    }


def _complete_supercut_package(pkg_path: str, base_dir: str = None) -> dict:
    """
    Completes a staged Peak Discovery Supercut package into a Gatekeeper-verified `ready_for_upload`
    release: ensures Copyright Music Shield v3, Collector Poster 16:9 + Variant B (<2MB),
    chapters, SEO tags, playlist ID, and conflict-free schedule slot (`18:00 UTC` / 1:00 PM EST).
    """
    import glob as _glob
    from datetime import datetime, timedelta, timezone

    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    with open(pkg_path, "r") as pf:
        pkg = json.load(pf)

    game_title = pkg.get("game_title") or "Grand Theft Auto VI"
    vol_num = int(pkg.get("volume_num") or 1)
    part_num = pkg.get("part_num") or f"Boss_Supercut_Vol_{vol_num}"
    video_path = pkg.get("video_path")
    if not video_path or not os.path.exists(video_path):
        return {"passed": False, "error": f"Missing supercut video: {video_path}"}

    clean_slug = game_title.replace(" ", "_").replace(":", "")
    pkg["dynamic_subtitle"] = pkg.get("dynamic_subtitle") or f"Chaos, Heists & Climax Vol. {vol_num}"
    if not pkg.get("chapters") and pkg.get("merged_chapters"):
        pkg["chapters"] = list(pkg["merged_chapters"])

    if not pkg.get("playlist_id"):
        try:
            from auto_comment_daemon import get_playlist_for_game
            pl_id, _ = get_playlist_for_game(game_title)
            if pl_id:
                pkg["playlist_id"] = pl_id
        except Exception:
            pass

    if not pkg.get("tags"):
        try:
            from youtube_seo_tag_engine import build_youtube_tags
            pkg["tags"] = build_youtube_tags(
                game_title=game_title,
                subtitle=pkg["dynamic_subtitle"],
                part_num=vol_num,
                is_short=False,
            )
        except Exception:
            pass

    # Copyright Music Shield v3 (required for GTA VI)
    try:
        from copyright_music_shield import SHIELD_COMMENT_TAG, strip_copyrighted_music_from_video
        from audio_mastering import _probe_container_metadata
        cmt = (_probe_container_metadata(video_path).get("comment") or "")
        if SHIELD_COMMENT_TAG not in cmt or not pkg.get("copyright_music_shield"):
            sh_res = strip_copyrighted_music_from_video(video_path, game_title=game_title, in_place=True, force=False)
            pkg["copyright_music_shield"] = sh_res
    except Exception as sh_e:
        print(f"[SUPERCUT SHIELD NOTE] {sh_e}")

    # Collect keyframes from existing series watcher_keyframes or sample from video_path
    kf_paths = []
    kf_dir = os.path.join(bdir, "logs", "watcher_keyframes")
    if os.path.isdir(kf_dir):
        kf_paths = sorted(_glob.glob(os.path.join(kf_dir, f"{clean_slug}_*", "frame_*.jpg")))[:6]
    if not kf_paths:
        tmp_kf_dir = os.path.join(bdir, "thumbnails", f"temp_supercut_kf_{clean_slug}_v{vol_num}")
        os.makedirs(tmp_kf_dir, exist_ok=True)
        for idx_k, ts_k in enumerate((30, 120, 240, 360)):
            out_k = os.path.join(tmp_kf_dir, f"kf_{idx_k}.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(ts_k), "-i", video_path, "-frames:v", "1", out_k],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
            if os.path.exists(out_k) and os.path.getsize(out_k) > 10000:
                kf_paths.append(out_k)

    # Generate Collector Poster 16:9 + Variant B (<2MB, verified integrity)
    from thumbnail_studio import compose_studio_thumbnail, export_studio_package, save_optimal_jpeg
    from thumbnail_critic import audit_thumbnail_integrity, enforce_file_size_limit

    thumb_dir = os.path.join(bdir, "thumbnails")
    os.makedirs(thumb_dir, exist_ok=True)
    master_out = os.path.join(thumb_dir, f"thumb_{clean_slug}_Boss_Supercut_Vol_{vol_num}.jpg")
    vb_out = os.path.join(thumb_dir, f"thumb_variant_B_{clean_slug}_Boss_Supercut_Vol_{vol_num}.jpg")
    t_meta = {
        "game_title": game_title,
        "part_num": f"Vol. {vol_num}",
        "dynamic_subtitle": pkg["dynamic_subtitle"],
        "is_compilation": True,
        "is_ambiance": False,
        "keyframes": [{"file_path": p, "aesthetic_score": 80, "is_usable": True} for p in kf_paths],
        "chapters": pkg.get("chapters") or [],
        "video_path": video_path,
        "force_regen": not os.path.exists(master_out),
    }
    bg_primary = kf_paths[0] if kf_paths else None
    bg_alt = kf_paths[1] if len(kf_paths) >= 2 else bg_primary

    img_a = compose_studio_thumbnail(bg_primary, t_meta, variant="A")
    studio_pkg = export_studio_package(img_a, master_out, game_title, f"Vol_{vol_num}", metadata=t_meta)
    enforce_file_size_limit(master_out)
    int_res = audit_thumbnail_integrity(
        master_out,
        expected_game=game_title,
        expected_part=None,
        expected_subtitle=pkg["dynamic_subtitle"],
        use_vision_llm=False,
    )
    if not int_res.get("passed", True):
        t_meta["force_regen"] = True
        img_a = compose_studio_thumbnail(bg_primary, t_meta, variant="A")
        studio_pkg = export_studio_package(img_a, master_out, game_title, f"Vol_{vol_num}", metadata=t_meta)
        enforce_file_size_limit(master_out)

    t_meta_b = dict(t_meta)
    t_meta_b["force_regen"] = False
    t_meta_b["_skip_gemini_poster_gen"] = True
    img_b = compose_studio_thumbnail(bg_alt, t_meta_b, variant="B")
    save_optimal_jpeg(img_b, vb_out)
    enforce_file_size_limit(vb_out)

    pkg["thumbnail_path"] = os.path.abspath(studio_pkg["master_16_9"])
    pkg["thumbnail_variant_b"] = os.path.abspath(vb_out)
    pkg["thumbnail_variant_b_path"] = os.path.abspath(vb_out)
    if studio_pkg.get("community_1_1"):
        pkg["square_card_path"] = os.path.abspath(studio_pkg["community_1_1"])
    pkg["is_collector_poster"] = True

    # Schedule strictly on an open future day (`18:00 UTC` / 1:00 PM EST) with NO other long-form upload
    # and at least 7 days separation from any other non-retired compilation/supercut.
    now_utc = datetime.now(timezone.utc)
    q_dir = os.path.join(bdir, "upload_queue")
    occupied_dates = set()
    comp_dates = []
    for fn in os.listdir(q_dir):
        if fn.startswith("package_") and fn.endswith(".json"):
            try:
                od = json.load(open(os.path.join(q_dir, fn)))
                if od.get("status") == "retired_rigid_supercut":
                    continue
                o_iso = od.get("scheduled_iso") or od.get("scheduled_time")
                if not o_iso:
                    continue
                o_dt = datetime.fromisoformat(o_iso.replace("Z", "+00:00"))
                occupied_dates.add(o_dt.date())
                if od.get("is_compilation") or od.get("is_ambiance"):
                    comp_dates.append(o_dt.date())
            except Exception:
                pass
    cand_dt = (now_utc + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    for _ in range(90):
        c_day = cand_dt.date()
        if c_day not in occupied_dates and all(abs((c_day - cd).days) >= 7 for cd in comp_dates):
            break
        cand_dt += timedelta(days=1)
    sched_iso = cand_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    pkg["scheduled_iso"] = sched_iso
    pkg["scheduled_time"] = sched_iso
    pkg["scheduled_date"] = sched_iso[:10]

    from audit_gatekeeper import PreflightAuditGatekeeper
    gk_res = PreflightAuditGatekeeper(pkg, base_dir=bdir).run_full_audit()
    if gk_res.get("passed"):
        pkg["status"] = "ready_for_upload"

    tmp_p = f"{pkg_path}.tmp.{os.getpid()}"
    with open(tmp_p, "w") as fw:
        json.dump(pkg, fw, indent=2)
    os.replace(tmp_p, pkg_path)
    return {"passed": bool(gk_res.get("passed")), "status": pkg.get("status"), "scheduled_iso": sched_iso, "critical_failures": gk_res.get("critical_failures", [])}


def build_standalone_gateway_episode(
    video_path: str,
    game_title: str,
    moment_title: str,
    start_sec: float,
    end_sec: float,
    base_dir: str = None,
    use_auto_editor: bool = True,
    has_live_commentary: bool = False,
) -> dict:
    """
    Cuts a standalone 3-12 minute Boss/Mission Gateway episode (zero 'Part N' barrier)
    into `upload_queue/` with transparent 40ms `qsin` audio fades, optional `auto-editor`
    tightening, Copyright Music Shield protection, seamless audio QA verification,
    hook-first Search/Browse title, playlist link, and pillar notifySubscribers flag.
    """
    import re as _re
    bdir = base_dir or os.path.dirname(os.path.abspath(__file__))
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"Source not found: {video_path}"}

    s_t = max(0.0, float(start_sec))
    e_t = max(s_t + 60.0, min(s_t + 720.0, float(end_sec)))
    span = e_t - s_t
    clean_slug = _re.sub(r"[^A-Za-z0-9]+", "_", f"{game_title}_{moment_title}").strip("_")[:64]
    out_dir = os.path.join(bdir, "upload_queue")
    os.makedirs(out_dir, exist_ok=True)
    raw_cut = os.path.join(out_dir, f"gateway_{clean_slug}_raw.mp4")
    final_mp4 = os.path.join(out_dir, f"gateway_{clean_slug}.mp4")

    try:
        from audio_mastering import _get_aac_encoder, master_video_audio, verify_audio_seamlessness
        aac_enc = _get_aac_encoder()
    except Exception:
        aac_enc = "aac"

    fade_out_st = max(0.2, span - 0.04)
    af_fades = f"afade=t=in:st=0:d=0.04:curve=qsin,afade=t=out:st={fade_out_st:.3f}:d=0.04:curve=qsin"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{s_t:.2f}", "-to", f"{e_t:.2f}",
            "-i", video_path,
            "-map", "0:v:0", "-map", "0:a:0",
            "-c:v", "copy",
            "-af", af_fades,
            "-c:a", aac_enc, "-b:a", "320k", "-ar", "48000", "-ac", "2",
            raw_cut,
        ],
        check=True,
        timeout=600,
    )

    if use_auto_editor and span > 360.0:
        from video_editor import build_tight_action_arc_cut
        ae_res = build_tight_action_arc_cut(raw_cut, final_mp4)
        if ae_res.get("status") in ("ok", "warn_audio_qa") and os.path.exists(final_mp4):
            try:
                os.remove(raw_cut)
            except OSError:
                pass
        else:
            os.replace(raw_cut, final_mp4)
    else:
        os.replace(raw_cut, final_mp4)

    shield_res = {}
    try:
        from copyright_music_shield import strip_copyrighted_music_from_video
        shield_res = strip_copyrighted_music_from_video(final_mp4, game_title=game_title, in_place=True, force=False)
    except Exception as sh_e:
        shield_res = {"status": "warn", "error": str(sh_e)[:120]}

    master_video_audio(final_mp4, in_place=True, has_live_commentary=has_live_commentary, game_title=game_title)
    audio_qa = verify_audio_seamlessness(final_mp4)

    clean_moment = _re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(moment_title or "Boss Highlight")).strip()
    mode_lbl = "Live Comms" if has_live_commentary else "No Commentary"
    gw_title = f"{clean_moment} — {game_title} | 1440p 60FPS {mode_lbl}"
    if len(gw_title) > 100:
        gw_title = f"{clean_moment} — {game_title} | 1440p 60FPS"
    if len(gw_title) > 100:
        gw_title = f"{clean_moment} — {game_title}"[:100].rsplit(" ", 1)[0]

    _cm_gw = _resolve_comp_channel_meta(game_title)
    pl_id = _cm_gw["playlist_id"]
    pl_url = _cm_gw["playlist_url"]

    from youtube_uploader import is_core_pillar_game
    gw_desc = (
        f"{clean_moment} in {game_title} ({mode_lbl}, 1440p 60FPS).\n\n"
        f"📂 Full {game_title} Playthrough Playlist: {pl_url}\n"
        f"🎮 Subscribe to {_cm_gw['name']}: {_cm_gw['channel_url']}\n"
    )
    pkg = {
        "game_title": game_title,
        "target_channel_key": _cm_gw["channel_key"],
        "target_channel_id": _cm_gw["channel_id"],
        "part_num": 0,
        "is_gateway_cut": True,
        "dynamic_subtitle": clean_moment,
        "title": gw_title,
        "description": gw_desc,
        "playlist_id": pl_id,
        "has_live_commentary": bool(has_live_commentary),
        "notify_subscribers": is_core_pillar_game(game_title),
        "video_path": os.path.abspath(final_mp4),
        "copyright_music_shield": shield_res,
        "audio_qa": audio_qa,
        "status": "awaiting_complete_package",
    }
    pkg_p = os.path.join(out_dir, f"package_Gateway_{clean_slug}.json")
    tmp_gp = f"{pkg_p}.tmp.{os.getpid()}"
    with open(tmp_gp, "w") as gfw:
        json.dump(pkg, gfw, indent=2)
    os.replace(tmp_gp, pkg_p)
    return {"status": "staged", "package_path": pkg_p, "title": gw_title, "video_path": final_mp4, "audio_qa": audio_qa}


if __name__ == "__main__":
    test_parts = [
        {"duration": 2400, "subtitle": "Click the Giant Red Button", "path": None},
        {"duration": 2600, "subtitle": "Rare Chest Farming", "path": None},
        {"duration": 2800, "subtitle": "Final Stage & Complete Ending", "path": None}
    ]
    base = os.path.dirname(os.path.abspath(__file__))
    build_compilation("Click The Button", test_parts, os.path.join(base, "upload_queue"))

