#!/usr/bin/env python3
"""
The Silent Game Archive — Broadcast Voice Intro & End-Screen Outro Mixer (v1.0)
===============================================================================
1. Splits a single continuous multi-take Voice Memo (.m4a/.mp3/.wav) into individual
   trimmed takes via FFmpeg silence detection (or accepts separate audio files).
2. Masters each voice recording to broadcast podcast standards:
   - 80Hz high-pass rumble filter + FFT room noise reduction (afftdn)
   - Warm presence vocal EQ + smooth dynamic compression
   - EBU R128 (-14.0 LUFS / -1.0 dBTP) loudness normalization
3. Mixes the Cold-Open Voice Intro (first 10-15s) + Lower-Third Title Banner and
   the 15s End-Screen Voice Outro + Clickable Card Frames into long-form gameplay
   videos using keyframe-aligned stream copying (completes in ~15 seconds per video).
"""

import os
import re
import sys
import json
import glob
import shutil
import tempfile
import subprocess
from typing import Optional, Tuple, List, Dict
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VOICE_DIR = os.path.join(BASE_DIR, "Voice Recordings")
INTROS_DIR = os.path.join(VOICE_DIR, "Intros")
OUTROS_DIR = os.path.join(VOICE_DIR, "Outros")

os.makedirs(INTROS_DIR, exist_ok=True)
os.makedirs(OUTROS_DIR, exist_ok=True)


def get_media_duration(path: str) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except Exception:
        return 0.0


def get_video_stream_info(video_path: str) -> dict:
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,codec_name,pix_fmt,time_base",
        "-of", "json",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        data = json.loads(res.stdout)
        st = data["streams"][0]
        fps_parts = st.get("r_frame_rate", "60/1").split("/")
        fps = float(fps_parts[0]) / float(fps_parts[1]) if len(fps_parts) == 2 and float(fps_parts[1]) else 60.0
        tb_parts = st.get("time_base", "1/16000").split("/")
        timescale = int(tb_parts[1]) if len(tb_parts) == 2 and int(tb_parts[1]) > 0 else 16000
        return {
            "width": int(st.get("width", 1920)),
            "height": int(st.get("height", 1080)),
            "fps": fps,
            "codec_name": st.get("codec_name", "h264"),
            "timescale": timescale,
        }
    except Exception:
        return {"width": 1920, "height": 1080, "fps": 60.0, "codec_name": "h264", "timescale": 16000}


def get_audio_stream_info(video_path: str) -> dict:
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels,codec_name",
        "-of", "json",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        data = json.loads(res.stdout)
        st = data["streams"][0]
        return {
            "sample_rate": int(st.get("sample_rate", 48000)),
            "channels": int(st.get("channels", 2)),
            "codec_name": st.get("codec_name", "aac"),
        }
    except Exception:
        return {"sample_rate": 48000, "channels": 2, "codec_name": "aac"}


def split_batch_voice_memo(audio_path: str, output_dir: str, min_silence_sec: float = 1.2, silence_db: int = -34) -> list:
    """
    Splits a single continuous voice memo into individual takes wherever the speaker
    pauses for >= min_silence_sec. Trims leading/trailing dead air and masters each take.
    """
    os.makedirs(output_dir, exist_ok=True)
    total_dur = get_media_duration(audio_path)
    if total_dur <= 0:
        return []

    cmd = [
        "ffmpeg", "-hide_banner", "-i", audio_path,
        "-af", f"silencedetect=noise={silence_db}dB:d={min_silence_sec}",
        "-f", "null", "-"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    stderr = res.stderr

    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", stderr)]

    # Build speech intervals (minimum 5.0s take length so mid-sentence breaths are never split)
    speech_segments = []
    cursor = 0.0
    for s_start, s_end in zip(starts, ends):
        if s_start - cursor >= 5.0:
            speech_segments.append((max(0.0, cursor - 0.12), min(total_dur, s_start + 0.18)))
        cursor = s_end
    if total_dur - cursor >= 5.0:
        speech_segments.append((max(0.0, cursor - 0.12), total_dur))

    if not speech_segments:
        speech_segments = [(0.0, total_dur)]

    out_files = []
    for idx, (st, en) in enumerate(speech_segments, 1):
        raw_slice = os.path.join(output_dir, f"_raw_take_{idx:02d}.m4a")
        out_p = os.path.join(output_dir, f"take_{idx:02d}.m4a")
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{st:.2f}", "-to", f"{en:.2f}",
            "-i", audio_path,
            "-c:a", "aac", "-b:a", "256k",
            raw_slice
        ], check=True)
        master_voice_clip(raw_slice, out_p, sample_rate=48000)
        if os.path.exists(raw_slice):
            os.remove(raw_slice)
        out_files.append(out_p)
    return out_files


def _find_speech_bounds_20ms(input_audio: str) -> Tuple[float, float]:
    """
    Analyzes 20ms RMS windows at 16kHz mono to find exact speech start and end,
    stripping pre-take mouth clicks / breaths and post-take clicks while preserving
    100% of initial phonemes and final consonant release tails.
    """
    import wave
    import struct
    import math
    import tempfile

    fd, tmp_wav = tempfile.mkstemp(suffix=".wav", prefix="voice_env_")
    os.close(fd)
    try:
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", input_audio, "-ac", "1", "-ar", "16000", tmp_wav
        ], check=True)
        with wave.open(tmp_wav, "rb") as w:
            sr = w.getframerate()
            n = w.getnframes()
            raw = struct.unpack(f"<{n}h", w.readframes(n))
        total_dur = round(n / float(sr), 3)
        win = 320  # 20ms
        dbs = []
        for i in range(0, n - win, win):
            chunk = raw[i:i + win]
            rms = math.sqrt(sum(x * x for x in chunk) / win)
            db = 20.0 * math.log10(rms / 32768.0 + 1e-9)
            dbs.append((round(i / float(sr), 3), round(db, 1)))

        # Find sustained speech start: first window > -35dB where >=3 of next 5 windows > -38dB
        start_t = 0.0
        for i in range(len(dbs) - 5):
            if dbs[i][1] > -35.0 and sum(1 for j in range(i, i + 5) if dbs[j][1] > -38.0) >= 3:
                start_t = max(0.0, round(dbs[i][0] - 0.08, 3))
                break

        # Find sustained speech end: walk backward from end to find last sustained syllable (> -34dB),
        # then walk forward across consonant release (allowing up to 120ms voiceless stop closure like /p/ in "gameplay")
        end_t = total_dur
        for i in range(len(dbs) - 1, 5, -1):
            if dbs[i][1] > -34.0 and sum(1 for j in range(i - 3, i + 1) if dbs[j][1] > -39.0) >= 2:
                k = i
                # Allow walking forward through consonant release / final syllable until 4 consecutive windows <= -44dB
                quiet_streak = 0
                for m in range(i + 1, min(len(dbs), i + 25)):
                    if dbs[m][1] <= -44.0:
                        quiet_streak += 1
                        if quiet_streak >= 4:
                            break
                    else:
                        quiet_streak = 0
                        k = m
                end_t = min(total_dur, round(dbs[k][0] + 0.10, 3))
                break

        if end_t - start_t < 1.5:
            return 0.0, total_dur
        return start_t, end_t
    except Exception:
        dur = get_media_duration(input_audio)
        return 0.0, dur
    finally:
        if os.path.exists(tmp_wav):
            os.remove(tmp_wav)


def master_voice_clip(
    input_audio: str,
    output_path: str,
    sample_rate: int = 48000,
    trim_start: Optional[float] = None,
    trim_end: Optional[float] = None,
) -> float:
    """
    Applies Two-Pass Studio Broadcast Condenser-Style Vocal Mastering to Voice Memos:
    - 20ms RMS envelope trimming to strip pre-take lip clicks/inhales and post-take clicks
    - Cosine micro-fades (50ms fade-in, 120ms fade-out) for zero pop/click entry & exit
    - 85Hz 2-pole high-pass rumble removal + adaptive FFT spectral denoising (afftdn)
    - Gentle downward expander/gate (-40dB) for clean inter-sentence pauses
    - Multi-band Broadcast EQ: +2.4dB @ 135Hz (warm chest body), -2.2dB @ 330Hz (anti-boxiness),
      +2.5dB @ 3.2kHz (vocal articulation), -2.5dB @ 6.8kHz (precision de-essing), +1.8dB @ 10kHz (air)
    - Optical-style leveling compression + Two-Pass Linear EBU R128 (-14.0 LUFS / -1.0 dBTP)
      normalization at 48kHz 320kbps Stereo AAC (eliminates single-pass lookahead pumping).
    Returns the mastered clip duration in seconds.
    """
    import re
    import json as _json

    if trim_start is None or trim_end is None:
        auto_s, auto_e = _find_speech_bounds_20ms(input_audio)
        if trim_start is None:
            trim_start = auto_s
        if trim_end is None:
            trim_end = auto_e

    clip_dur = max(1.0, trim_end - trim_start)
    fade_out_st = max(0.2, round(clip_dur - 0.12, 3))

    base_chain = (
        f"atrim=start={trim_start:.3f}:end={trim_end:.3f},asetpts=PTS-STARTPTS,"
        "highpass=f=85:poles=2,"
        "afftdn=nr=16:nf=-32:tn=1,"
        "agate=threshold=-40dB:ratio=1.8:attack=8:release=180:range=0.18,"
        "equalizer=f=135:t=q:w=1.1:g=2.4,"
        "equalizer=f=330:t=q:w=1.5:g=-2.2,"
        "equalizer=f=3200:t=q:w=1.2:g=2.5,"
        "equalizer=f=6800:t=q:w=2.2:g=-2.5,"
        "treble=g=1.8:f=10000,"
        "dynaudnorm=f=180:g=15:p=0.92:m=8.0:t=0.003,"
        "acompressor=threshold=-20dB:ratio=3.2:attack=10:release=140:makeup=3dB:knee=4dB,"
        f"afade=t=in:st=0:d=0.05:curve=qsin,afade=t=out:st={fade_out_st:.3f}:d=0.12:curve=qsin"
    )

    # Pass 1: Measure exact integrated loudness & true peak for linear Pass 2
    p1_cmd = [
        "ffmpeg", "-hide_banner", "-i", input_audio,
        "-af", f"{base_chain},loudnorm=I=-13.5:TP=-1.0:LRA=6.5:print_format=json",
        "-f", "null", "-"
    ]
    p1_res = subprocess.run(p1_cmd, capture_output=True, text=True)
    m = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p1_res.stderr)
    loudnorm_filter = "loudnorm=I=-13.5:TP=-1.0:LRA=6.5"
    if m:
        try:
            stats = _json.loads(m.group(0))
            loudnorm_filter = (
                f"loudnorm=I=-13.5:TP=-1.0:LRA=6.5:"
                f"measured_I={stats['input_i']}:"
                f"measured_TP={stats['input_tp']}:"
                f"measured_LRA={stats['input_lra']}:"
                f"measured_thresh={stats['input_thresh']}:"
                f"offset={stats['target_offset']}:linear=true"
            )
        except Exception:
            pass

    af_chain = f"{base_chain},{loudnorm_filter},aresample={sample_rate},alimiter=limit=0.794:attack=5:release=50:level=disabled"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_audio,
        "-af", af_chain,
        "-ar", str(sample_rate),
        "-ac", "2",
    ]
    if output_path.lower().endswith((".m4a", ".mp4", ".aac")):
        from audio_mastering import _get_aac_encoder
        cmd.extend(["-c:a", _get_aac_encoder(), "-b:a", "320k", output_path])
    else:
        cmd.append(output_path)
    subprocess.run(cmd, check=True)
    return get_media_duration(output_path)


def _create_intro_banner_png(width: int, height: int, game_title: str, part_num: int, subtitle: str, out_png: str):
    """Creates a sleek, translucent lower-third overlay PNG for the first 5.5 seconds of the episode."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bar_w = int(width * 0.54)
    bar_h = int(height * 0.105)
    bar_x = int(width * 0.04)
    bar_y = int(height * 0.83)

    # Dark glass backdrop with gold accent bar
    draw.rounded_rectangle(
        [bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
        radius=int(bar_h * 0.18),
        fill=(10, 14, 22, 215),
        outline=(255, 195, 50, 220),
        width=max(2, int(width / 640))
    )
    accent_w = max(8, int(width * 0.006))
    draw.rounded_rectangle(
        [bar_x, bar_y, bar_x + accent_w * 2, bar_y + bar_h],
        radius=int(bar_h * 0.18),
        fill=(255, 190, 40, 255)
    )

    try:
        font_top = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", int(bar_h * 0.28))
        font_main = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", int(bar_h * 0.36))
    except Exception:
        font_top = ImageFont.load_default()
        font_main = ImageFont.load_default()

    top_text = f"THE SILENT GAME ARCHIVE  •  {game_title.upper()} (PART {part_num})"
    main_text = f"{subtitle}"[:52]

    tx = bar_x + accent_w * 4
    draw.text((tx, bar_y + int(bar_h * 0.14)), top_text, font=font_top, fill=(255, 200, 60, 255))
    draw.text((tx, bar_y + int(bar_h * 0.50)), main_text, font=font_main, fill=(245, 248, 255, 255))
    img.save(out_png, "PNG")


def _create_outro_frame_png(width: int, height: int, game_title: str, out_png: str):
    """Creates a translucent End-Screen overlay with glowing Next Episode & Series Playlist card frames."""
    img = Image.new("RGBA", (width, height), (8, 10, 16, 150))
    draw = ImageDraw.Draw(img)

    try:
        font_hdr = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", int(height * 0.052))
        font_lbl = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", int(height * 0.028))
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    hdr = f"THE SILENT GAME ARCHIVE  •  {game_title.upper()}"
    draw.text((int(width * 0.08), int(height * 0.10)), hdr, font=font_hdr, fill=(255, 205, 65, 255))

    # Left & Right End-Screen Card Frames (aligned with standard YouTube End Screen regions)
    card_w = int(width * 0.36)
    card_h = int(card_w * 9 / 16)
    cy = int(height * 0.30)
    lx = int(width * 0.08)
    rx = int(width * 0.56)

    for bx, label in [(lx, "UP NEXT: NEXT EPISODE"), (rx, "BINGE: FULL SERIES PLAYLIST")]:
        draw.rounded_rectangle(
            [bx, cy, bx + card_w, cy + card_h],
            radius=16,
            fill=(14, 18, 28, 195),
            outline=(255, 195, 50, 235),
            width=max(3, int(width / 500))
        )
        draw.text((bx + 16, cy - int(height * 0.045)), label, font=font_lbl, fill=(245, 248, 255, 255))

    sub_text = "DROP A LIKE & SUBSCRIBE FOR DAILY 4K 60FPS / 120FPS RELEASES"
    draw.text((int(width * 0.08), int(height * 0.84)), sub_text, font=font_lbl, fill=(220, 230, 245, 240))
    img.save(out_png, "PNG")


def find_keyframe_near(video_path: str, target_sec: float, after: bool = True) -> float:
    """Finds the exact PTS timestamp of a video keyframe near target_sec for clean stream-copy splicing."""
    start_probe = max(0.0, target_sec - 2.0) if after else max(0.0, target_sec - 8.0)
    cmd = [
        "ffprobe", "-v", "error",
        "-read_intervals", f"{start_probe:.2f}%+12",
        "-select_streams", "v:0",
        "-skip_frame", "nokey",
        "-show_entries", "frame=pts_time",
        "-of", "csv=p=0",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    kf_times = []
    for line in res.stdout.splitlines():
        try:
            kf_times.append(float(line.strip().rstrip(",")))
        except Exception:
            pass
    if not kf_times:
        return target_sec
    if after:
        valid = [t for t in kf_times if t >= target_sec]
        return valid[0] if valid else kf_times[-1]
    else:
        valid = [t for t in kf_times if t <= target_sec]
        return valid[-1] if valid else kf_times[0]


def find_verified_climax_teaser_window(video_path: str, game_title: str = "", teaser_len: float = 3.5) -> tuple:
    """
    Scans the middle 20%–85% of the episode to locate a 100% verified high-intensity boss/combat climax
    (`score_combat_frame >= 65.0` AND active combat/boss HUD confirmed via OCR, with ZERO traversal/horse/menu terms)
    for a 3.5-second Cold-Open Highlight Teaser at 00:00.
    Returns (start_sec, end_sec, combat_score, verified_label) or (None, None, 0.0, "") if no strict climax is found.
    """
    try:
        from ai_shorts_discovery import (
            extract_candidate_frames,
            score_combat_frame,
            get_frame_ocr_cached,
            extract_onscreen_mode_or_boss,
            NON_COMBAT_MENU_OCR_TERMS,
            ACTIVE_COMBAT_OCR_TERMS,
            KILLSTREAK_FRENZY_OCR_TERMS,
        )
        duration, samples = extract_candidate_frames(video_path, num_samples=24)
        if duration < 180.0 or not samples:
            return (None, None, 0.0, "")

        best_ts = None
        best_sc = 0.0
        best_lbl = ""
        for ts, img_p, sc in sorted(samples, key=lambda x: x[2], reverse=True):
            if ts < duration * 0.15 or ts > duration * 0.88:
                continue
            if sc < 65.0:
                continue
            ocr_txt = get_frame_ocr_cached(img_p) or ""
            ocr_low = ocr_txt.lower()
            if any(bad in ocr_low for bad in NON_COMBAT_MENU_OCR_TERMS):
                continue
            mode_hit = extract_onscreen_mode_or_boss(ocr_txt, game_title=game_title)
            has_combat_hud = (
                bool(mode_hit)
                or any(k in ocr_low for k in ACTIVE_COMBAT_OCR_TERMS)
                or any(k in ocr_low for k in KILLSTREAK_FRENZY_OCR_TERMS)
            )
            if not has_combat_hud:
                continue
            best_ts = float(ts)
            best_sc = float(sc)
            best_lbl = mode_hit or "Boss Climax"
            break

        if best_ts is None:
            return (None, None, 0.0, "")

        kf_start = find_keyframe_near(video_path, max(15.0, best_ts - 1.0), after=False)
        kf_end = find_keyframe_near(video_path, kf_start + teaser_len, after=True)
        if kf_end - kf_start < 2.0 or kf_end - kf_start > 8.0:
            kf_end = kf_start + teaser_len
        return (kf_start, kf_end, best_sc, best_lbl)
    except Exception:
        return (None, None, 0.0, "")


def _create_menu_fastforward_pill_png(width: int, height: int, out_png: str):
    """Creates a sleek, minimal top-right HUD pill ('⏩ 2.5x MENU FAST-FORWARD') for accelerated menu segments."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pill_w = max(260, int(width * 0.21))
    pill_h = max(42, int(height * 0.048))
    px = width - pill_w - int(width * 0.03)
    py = int(height * 0.04)
    draw.rounded_rectangle(
        [px, py, px + pill_w, py + pill_h],
        radius=int(pill_h * 0.45),
        fill=(12, 16, 26, 210),
        outline=(255, 195, 50, 230),
        width=max(2, int(width / 960)),
    )
    try:
        font_p = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", int(pill_h * 0.42))
    except Exception:
        font_p = ImageFont.load_default()
    draw.text((px + int(pill_w * 0.08), py + int(pill_h * 0.26)), ">> 2.5x MENU FAST-FORWARD", font=font_p, fill=(255, 215, 75, 255))
    img.save(out_png, "PNG")


def trim_extended_menu_dead_air(
    video_path: str,
    min_dead_duration_sec: float = 30.0,
    output_path: str = None,
    mode: str = "fastforward",
    game_title: str = "",
) -> dict:
    """
    Universal Break, Pause & Menu Dead-Air Optimizer:
    Across ALL games (AFK Journey, Call of Duty, Story/Action RPGs, Indie):
    1. Detects pure pauses / breaks / static idle screens / lobby queues (>= min_dead_duration_sec)
       using low-motion pixel stasis + universal pause/lobby OCR -> cleanly EXCISES them on
       keyframe boundaries (`keep 2.0s entry + 1.5s exit` context).
    2. Detects active silent menu / Gunsmith / Stash / Upgrade tinkering (>= 35s) ->
       accelerates them 2.5x (`>> 2.5x MENU FAST-FORWARD`) or cuts if `mode="cut"`.
    3. Strictly protects 100% of spoken live commentary sentences (`overlaps_speech`), preserves
       AFK Journey Auto-Battle combat motion, keeps QuickTime creation dates, and re-encodes
       all segment audio uniformly to 48kHz stereo AAC 320k for click-free concatenation.
    """
    total_dur = get_media_duration(video_path)
    if total_dur < 120.0:
        return {"status": "clean_no_menu_bloat", "trimmed_seconds": 0.0, "output_path": output_path or video_path}

    from concurrent.futures import ThreadPoolExecutor
    from PIL import ImageChops, ImageStat, ImageOps
    from ai_shorts_discovery import (
        NON_COMBAT_MENU_OCR_TERMS,
        ACTIVE_COMBAT_OCR_TERMS,
    )

    try:
        import pytesseract
        has_pytess = True
    except Exception:
        has_pytess = False

    pause_break_terms = (
        "game paused", "resume game", "return to game", "quit to menu", "quit to desktop",
        "controller settings", "audio settings", "graphics settings", "video settings",
        "display settings", "save game", "load game", "searching for a match",
        "searching for match", "waiting for players", "connecting to online",
        "fetching online profile", "loading level", "host migration",
        "photo studio", "retry checkpoint", "restart mission", "quit mission",
    )
    universal_menu_terms = tuple(NON_COMBAT_MENU_OCR_TERMS) + (
        "create a class", "edit custom class", "custom class", "select underbarrel", "select barrel",
        "select optic", "select stock", "select muzzle", "select magazine", "camo select",
        "weapon unlocks", "gunsmith", "stash/loadout", "3d printer", "30 printer",
        "tracked upgrades", "plate carriers", "operators", "ready up", "daily challenges",
        "battle pass", "mw4 bootcamp", "boss board", "exit multiplayer",
        "quick play", "mosh pit", "mystical house", "emporium", "guild hall",
        "noble path", "hero affinity", "arcane workshop", "resonating hall", "skill tree",
    )
    active_guard_terms = tuple(ACTIVE_COMBAT_OCR_TERMS) + (
        "radiation count", "toxic gas", "hostiles killed", "activate uav",
        "exfil departing", "call exfil", "round damage", "total damage", "auto battling",
        "x2", "x4", "skip battle",
    )

    tmp_dir = tempfile.mkdtemp(prefix="menu_trim_")
    try:
        sp_prof = None
        has_live_comms = False
        try:
            from audio_mastering import get_video_speech_profile, overlaps_speech
            sp_prof = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
            has_live_comms = bool(sp_prof and sp_prof.get("has_live_commentary"))
        except Exception:
            sp_prof = None
            has_live_comms = False

        step = 5
        num_steps = int(total_dur // step)

        def _grab_step(i: int):
            w_start = float(i * step)
            w_end = float((i + 1) * step)
            t_s = i * step + 2
            if t_s < 12 or t_s > total_dur - 12:
                return (i, w_start, w_end, None, False)
            speech_ov = bool(has_live_comms and sp_prof and overlaps_speech(w_start, w_end, sp_prof, pad=2.5))
            img_p = os.path.join(tmp_dir, f"m_{t_s}.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(t_s), "-i", video_path,
                 "-frames:v", "1", "-q:v", "4", "-vf", "scale=640:-1", "-pix_fmt", "yuvj420p", "-update", "1", img_p],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
            return (i, w_start, w_end, img_p if os.path.exists(img_p) else None, speech_ov)

        with ThreadPoolExecutor(max_workers=8) as ex:
            grabbed = list(ex.map(_grab_step, range(num_steps)))

        # Compute sequential low-res MAD first (full frame + left UI panel) to catch pauses even with animated blur backgrounds
        small_frames = {}
        mads = {}
        left_mads = {}
        speech_flags = {}
        prev_idx = None
        prev_small = None
        prev_left = None
        for i, w_start, w_end, img_p, speech_ov in grabbed:
            speech_flags[i] = speech_ov
            if not img_p:
                prev_idx = None
                prev_small = None
                prev_left = None
                continue
            try:
                with Image.open(img_p) as im:
                    iw, ih = im.size
                    gray_im = im.convert("L")
                    sm = gray_im.resize((96, 54))
                    left_sm = gray_im.crop((int(iw * 0.04), int(ih * 0.08), int(iw * 0.28), int(ih * 0.88))).resize((48, 54))
                small_frames[i] = sm
                if prev_small is not None and prev_idx == i - 1:
                    mads[i] = ImageStat.Stat(ImageChops.difference(sm, prev_small)).mean[0]
                    left_mads[i] = ImageStat.Stat(ImageChops.difference(left_sm, prev_left)).mean[0]
                else:
                    mads[i] = 10.0
                    left_mads[i] = 10.0
                prev_small = sm
                prev_left = left_sm
                prev_idx = i
            except Exception:
                prev_small = None
                prev_left = None
                prev_idx = None

        ocr_targets = []
        for i, w_start, w_end, img_p, _speech_ov in grabbed:
            if not img_p:
                continue
            if (i % 2 == 0) or (mads.get(i, 10.0) < 4.5) or (left_mads.get(i, 10.0) < 1.5):
                ocr_targets.append((i, img_p))

        ocr_map = {}
        if has_pytess and ocr_targets:
            def _run_ocr(item):
                idx_o, p_o = item
                try:
                    with Image.open(p_o) as im_o:
                        g_o = ImageOps.autocontrast(im_o.convert("L"))
                    return idx_o, (pytesseract.image_to_string(g_o, config="--psm 6") or "").lower()
                except Exception:
                    return idx_o, ""
            with ThreadPoolExecutor(max_workers=8) as ex:
                for idx_o, txt_o in ex.map(_run_ocr, ocr_targets):
                    ocr_map[idx_o] = txt_o

        try:
            from game_vision_extractor import detect_boss_health_bar
        except Exception:
            detect_boss_health_bar = None

        step_kinds = []
        for i, w_start, w_end, img_p, speech_ov in grabbed:
            if not img_p:
                step_kinds.append((w_start, w_end, None))
                continue
            ocr_low = ocr_map.get(i) or ocr_map.get(i - 1, "")
            has_guard = any(g in ocr_low for g in active_guard_terms)
            if not has_guard and detect_boss_health_bar and detect_boss_health_bar(img_p):
                has_guard = True

            kind = None
            if not has_guard:
                is_pause_ocr = any(p in ocr_low for p in pause_break_terms) or (re.search(r"\bpaused\b", ocr_low) is not None)
                if is_pause_ocr or (left_mads.get(i, 10.0) < 1.0 and i in left_mads and is_pause_ocr):
                    kind = "cut"
                elif not speech_ov:
                    if mads.get(i, 10.0) < 0.85 and i in mads:
                        kind = "cut"
                    elif any(m in ocr_low for m in universal_menu_terms):
                        kind = "fast25" if mode == "fastforward" else "cut"
            step_kinds.append((w_start, w_end, kind))

        # Group contiguous intervals by kind ("cut" vs "fast25")
        dead_spans = []  # (kind, trim_start, trim_end)
        cur_kind = None
        cur_s = None
        cur_e = None
        for w_s, w_e, k in step_kinds:
            if k is not None and k == cur_kind:
                cur_e = w_e
            else:
                if cur_kind is not None:
                    req_min = min_dead_duration_sec if cur_kind == "cut" else max(min_dead_duration_sec, 35.0)
                    if (cur_e - cur_s) >= req_min:
                        dead_spans.append((cur_kind, cur_s + 2.0, cur_e - 1.5))
                cur_kind = k
                cur_s = w_s if k is not None else None
                cur_e = w_e if k is not None else None
        if cur_kind is not None:
            req_min = min_dead_duration_sec if cur_kind == "cut" else max(min_dead_duration_sec, 35.0)
            if (cur_e - cur_s) >= req_min:
                dead_spans.append((cur_kind, cur_s + 2.0, cur_e - 1.5))

        if not dead_spans:
            return {"status": "clean_no_menu_bloat", "trimmed_seconds": 0.0, "output_path": output_path or video_path}

        v_info = get_video_stream_info(video_path)
        a_info = get_audio_stream_info(video_path)
        pill_png = os.path.join(tmp_dir, "ff_pill.png")
        _create_menu_fastforward_pill_png(v_info["width"], v_info["height"], pill_png)

        segments = []
        cursor = 0.0
        saved_total = 0.0
        for span_kind, d_s, d_e in dead_spans:
            if d_e <= cursor + 5.0:
                continue
            kf_cut_start = find_keyframe_near(video_path, d_s, after=False)
            kf_cut_end = find_keyframe_near(video_path, d_e, after=True)
            if has_live_comms and sp_prof and overlaps_speech(kf_cut_start, kf_cut_end, sp_prof, pad=1.0):
                continue
            if kf_cut_end > kf_cut_start + 10.0 and kf_cut_start >= cursor + 3.0:
                segments.append(("normal", cursor, kf_cut_start))
                if span_kind == "fast25" and mode == "fastforward":
                    segments.append(("fast25", kf_cut_start, kf_cut_end))
                    saved_total += (kf_cut_end - kf_cut_start) * 0.60
                else:
                    saved_total += (kf_cut_end - kf_cut_start)
                cursor = kf_cut_end
        if cursor < total_dur:
            segments.append(("normal", cursor, total_dur))

        if len(segments) <= 1 or saved_total < 12.0:
            return {"status": "clean_no_menu_bloat", "trimmed_seconds": 0.0, "output_path": output_path or video_path}

        concat_txt = os.path.join(tmp_dir, "keep_list.txt")
        part_files = []
        is_hevc = v_info.get("codec_name") in ("hevc", "hvc1")
        v_codec = "hevc_videotoolbox" if is_hevc else "h264_videotoolbox"
        timescale = str(v_info.get("timescale", 16000))
        sr_str = "48000"

        for idx, (seg_kind, k_s, k_e) in enumerate(segments):
            p_out = os.path.join(tmp_dir, f"keep_{idx:03d}.mp4")
            if seg_kind == "normal":
                # Keep lossless video keyframes while normalizing audio format so concat is 100% clickless
                subprocess.run([
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{k_s:.2f}", "-to", f"{k_e:.2f}",
                    "-i", video_path,
                    "-map", "0:v:0", "-map", "0:a:0",
                    "-c:v", "copy", "-avoid_negative_ts", "make_zero",
                    "-c:a", "aac", "-b:a", "320k", "-ar", sr_str, "-ac", "2",
                    p_out,
                ], check=True)
            else:
                fc = (
                    f"[0:v]setpts=0.4*PTS[vfast];"
                    f"[vfast][1:v]overlay=0:0[vout];"
                    f"[0:a]atempo=2.5,volume=0.55[aout]"
                )
                cmd_fast = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{k_s:.2f}", "-to", f"{k_e:.2f}",
                    "-i", video_path, "-i", pill_png,
                    "-filter_complex", fc,
                    "-map", "[vout]", "-map", "[aout]",
                    "-c:v", v_codec, "-b:v", "18M",
                    "-pix_fmt", "yuv420p",
                    "-r", str(int(round(v_info.get("fps", 60)))),
                    "-video_track_timescale", timescale,
                    "-c:a", "aac", "-b:a", "320k", "-ar", sr_str, "-ac", "2",
                ]
                if is_hevc:
                    cmd_fast.extend(["-tag:v", "hvc1"])
                cmd_fast.append(p_out)
                rc = subprocess.run(cmd_fast)
                if rc.returncode != 0 or not os.path.exists(p_out):
                    continue
            part_files.append(p_out)

        if not part_files:
            return {"status": "clean_no_menu_bloat", "trimmed_seconds": 0.0, "output_path": output_path or video_path}

        with open(concat_txt, "w") as cf:
            for pf in part_files:
                cf.write(f"file '{pf}'\n")

        from audio_mastering import _probe_container_metadata, _build_metadata_flags
        orig_meta = _probe_container_metadata(video_path)
        orig_size = os.path.getsize(video_path)
        orig_atime = os.path.getatime(video_path)
        orig_mtime = os.path.getmtime(video_path)
        final_p = output_path or (video_path + ".trimmed.mp4")
        ext_f = os.path.splitext(final_p)[1].lower() or ".mp4"
        meta_flags = _build_metadata_flags(orig_meta, ext_f, orig_size=orig_size)

        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-fflags", "+genpts",
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            *meta_flags,
            "-c", "copy", final_p,
        ], check=True)
        new_dur = get_media_duration(final_p)
        expected_dur = total_dur - saved_total
        if new_dur < expected_dur * 0.85:
            if os.path.exists(final_p) and final_p != video_path:
                os.remove(final_p)
            return {"status": "clean_no_menu_bloat", "trimmed_seconds": 0.0, "output_path": output_path or video_path}
        if not output_path:
            shutil.move(final_p, video_path)
            os.utime(video_path, (orig_atime, orig_mtime))
        final_target = output_path or video_path
        if has_live_comms and sp_prof:
            try:
                from audio_mastering import remap_speech_profile_after_keep_segments
                normal_keeps = [(s, e) for k, s, e in segments if k == "normal"]
                if normal_keeps:
                    remap_speech_profile_after_keep_segments(sp_prof, final_target, normal_keeps, game_title=game_title)
            except Exception:
                pass
        print(f"✂️ [PAUSE/MENU OPTIMIZER] Removed/accelerated {saved_total:.1f}s of pause/break/menu downtime in {os.path.basename(video_path)} (mode={mode})")
        return {"status": "trimmed", "trimmed_seconds": round(saved_total, 1), "output_path": final_target}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def split_long_recording_into_episodes(
    video_path: str,
    target_min_sec: float = 1500.0,
    target_max_sec: float = 2100.0,
    output_dir: str = None,
) -> list:
    """
    Smart Episode Length Splitter (25–35 Minute Sweet Spot):
    If a raw recording exceeds 52 minutes (3120s), automatically splits it into 25–35 minute
    standalone episodes along natural non-combat/quest-transition keyframe boundaries so each
    part maximizes Average Percentage Viewed (APV) and session frequency.
    """
    total_dur = get_media_duration(video_path)
    if total_dur <= 3120.0:
        return [video_path]

    num_parts = max(2, round(total_dur / 1800.0))
    ideal_part_len = total_dur / num_parts
    out_dir = output_dir or os.path.dirname(os.path.abspath(video_path))
    stem, ext = os.path.splitext(os.path.basename(video_path))

    cut_points = [0.0]
    for p_i in range(1, num_parts):
        nominal_cut = p_i * ideal_part_len
        kf_cut = find_keyframe_near(video_path, nominal_cut, after=True)
        cut_points.append(kf_cut)
    cut_points.append(total_dur)

    output_episodes = []
    for idx in range(len(cut_points) - 1):
        s_t = cut_points[idx]
        e_t = cut_points[idx + 1]
        out_p = os.path.join(out_dir, f"{stem}_SplitPart_{idx + 1}{ext}")
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{s_t:.2f}", "-to", f"{e_t:.2f}",
            "-i", video_path, "-c", "copy", "-avoid_negative_ts", "make_zero",
            "-movflags", "+faststart", out_p
        ], check=True)
        output_episodes.append(out_p)
        print(f"🎬 [EPISODE SPLITTER] Created {os.path.basename(out_p)} ({(e_t - s_t)/60:.1f} mins)")
    return output_episodes


def mix_intro_and_outro_into_video(
    video_path: str,
    intro_audio_path: str,
    outro_audio_path: str,
    game_title: str,
    part_num: int,
    subtitle: str,
    output_path: str = None,
    already_mastered: bool = True,
) -> bool:
    """
    Mixes the Studio-Mastered 48kHz 320kbps Cold-Open Voice Intro (with smooth game-audio ducking)
    and the 15s End-Screen Voice Outro (with smooth game-audio ducking) into `video_path` while
    preserving 100% lossless native video stream copy (`-c:v copy`, keeping full 4K/Retina 120FPS
    and original hvc1/rotation metadata intact with zero re-encoding artifacts).
    """
    total_dur = get_media_duration(video_path)
    if total_dur < 60.0:
        print(f"Video too short for intro/outro splice ({total_dur:.1f}s)")
        return False

    sr = 48000
    tmp_dir = tempfile.mkdtemp(prefix="silent_archive_vo_")
    try:
        intro_wav = os.path.join(tmp_dir, "intro_master.wav")
        if intro_audio_path and os.path.exists(intro_audio_path):
            if os.path.abspath(INTROS_DIR) in os.path.abspath(intro_audio_path):
                subprocess.run([
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", intro_audio_path, "-ar", str(sr), "-ac", "2", intro_wav
                ], check=True)
                intro_dur = get_media_duration(intro_wav)
            else:
                intro_dur = master_voice_clip(intro_audio_path, intro_wav, sample_rate=sr)
        else:
            intro_dur = 0.0

        outro_wav = os.path.join(tmp_dir, "outro_master.wav")
        if outro_audio_path and os.path.exists(outro_audio_path):
            if os.path.abspath(OUTROS_DIR) in os.path.abspath(outro_audio_path):
                subprocess.run([
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", outro_audio_path, "-ar", str(sr), "-ac", "2", outro_wav
                ], check=True)
                outro_dur = get_media_duration(outro_wav)
            else:
                outro_dur = master_voice_clip(outro_audio_path, outro_wav, sample_rate=sr)
        else:
            outro_dur = 0.0

        # 1. Render Continuous Seamless 48kHz Stereo Audio Track (Game Audio + Ducked Voice Intro & Outro)
        from audio_mastering import _get_aac_encoder
        is_webm = (output_path or video_path).lower().endswith(".webm")
        a_codec = "libopus" if is_webm else _get_aac_encoder()
        a_bitrate = "256k" if is_webm else "320k"
        merged_a = os.path.join(tmp_dir, "merged_a.webm" if is_webm else "merged_a.m4a")
        duck_intro_end = intro_dur + 0.75
        outro_start_sec = max(intro_dur + 5.0, total_dur - outro_dur - 1.2) if outro_dur > 0 else total_dur + 10.0
        outro_delay_ms = int(outro_start_sec * 1000)
        base_ga_chain = (
            f"aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo"
            if already_mastered
            else f"aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,highpass=f=32,loudnorm=I=-14.0:TP=-1.2:LRA=11.0"
        )

        if intro_dur > 0 and outro_dur > 0:
            d_end = round(duck_intro_end, 2)
            o_st = round(max(d_end + 1.0, outro_start_sec - 0.5), 2)
            duck_expr = (
                f"if(between(t,0,0.45),1.0-0.78*(t/0.45),"
                f"if(between(t,0.45,{d_end}),0.22,"
                f"if(between(t,{d_end},{d_end+0.85:.2f}),0.22+0.78*((t-{d_end})/0.85),"
                f"if(between(t,{o_st},{o_st+0.60:.2f}),1.0-0.78*((t-{o_st})/0.60),"
                f"if(gte(t,{o_st+0.60:.2f}),0.22,1.0)))))"
            )
            af_mix = (
                f"[0:a]{base_ga_chain},"
                f"volume='{duck_expr}':eval=frame[ga];"
                f"[1:a]adelay=300|300,volume=1.0[vi];"
                f"[2:a]adelay={outro_delay_ms}|{outro_delay_ms},volume=1.0[vo];"
                f"[ga][vi][vo]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,"
                f"alimiter=limit=0.794:attack=5:release=50:level=disabled[aout]"
            )
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", intro_wav, "-i", outro_wav,
                "-filter_complex", af_mix,
                "-map", "[aout]",
                "-c:a", a_codec, "-b:a", a_bitrate, "-ar", str(sr), "-ac", "2",
                merged_a
            ], check=True)
        elif intro_dur > 0:
            d_end = round(duck_intro_end, 2)
            duck_expr = (
                f"if(between(t,0,0.45),1.0-0.78*(t/0.45),"
                f"if(between(t,0.45,{d_end}),0.22,"
                f"if(between(t,{d_end},{d_end+0.85:.2f}),0.22+0.78*((t-{d_end})/0.85),1.0)))"
            )
            af_mix = (
                f"[0:a]{base_ga_chain},"
                f"volume='{duck_expr}':eval=frame[ga];"
                f"[1:a]adelay=300|300,volume=1.0[vi];"
                f"[ga][vi]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                f"alimiter=limit=0.794:attack=5:release=50:level=disabled[aout]"
            )
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", intro_wav,
                "-filter_complex", af_mix,
                "-map", "[aout]",
                "-c:a", a_codec, "-b:a", a_bitrate, "-ar", str(sr), "-ac", "2",
                merged_a
            ], check=True)
        elif outro_dur > 0:
            o_st = round(max(5.0, outro_start_sec - 0.5), 2)
            duck_expr = (
                f"if(between(t,{o_st},{o_st+0.60:.2f}),1.0-0.78*((t-{o_st})/0.60),"
                f"if(gte(t,{o_st+0.60:.2f}),0.22,1.0))"
            )
            af_mix = (
                f"[0:a]{base_ga_chain},"
                f"volume='{duck_expr}':eval=frame[ga];"
                f"[1:a]adelay={outro_delay_ms}|{outro_delay_ms},volume=1.0[vo];"
                f"[ga][vo]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                f"alimiter=limit=0.794:attack=5:release=50:level=disabled[aout]"
            )
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", outro_wav,
                "-filter_complex", af_mix,
                "-map", "[aout]",
                "-c:a", a_codec, "-b:a", a_bitrate, "-ar", str(sr), "-ac", "2",
                merged_a
            ], check=True)
        else:
            return False

        # 2. Losslessly Mux Untouched Native Video Stream (-c:v copy) + Seamless 48kHz Audio (preserving QuickTime metadata)
        from audio_mastering import _probe_container_metadata, _build_metadata_flags
        orig_meta = _probe_container_metadata(video_path)
        orig_size = os.path.getsize(video_path)
        orig_atime = os.path.getatime(video_path)
        orig_mtime = os.path.getmtime(video_path)
        ext_f = os.path.splitext(output_path or video_path)[1].lower() or ".mp4"
        existing_cmt = (orig_meta.get("comment") or "").strip()
        if "sa_voice_mixed" not in existing_cmt:
            preserve_tag = f"{existing_cmt}+sa_voice_mixed" if existing_cmt else "sa_voice_mixed"
        else:
            preserve_tag = existing_cmt
        meta_flags = _build_metadata_flags(orig_meta, ext_f, orig_size=orig_size, comment_tag=preserve_tag)

        ext_sfx = ".voiced.webm" if is_webm else ".voiced.mp4"
        final_out = output_path or (video_path + ext_sfx)
        mux_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path, "-i", merged_a,
            "-map", "0:v:0", "-map", "1:a:0",
            *meta_flags,
            "-c:v", "copy", "-c:a", "copy",
            final_out,
        ]
        subprocess.run(mux_cmd, check=True)

        if not output_path:
            os.replace(final_out, video_path)
            os.utime(video_path, (orig_atime, orig_mtime))
        print(f"✅ Mixed Voice Intro ({intro_dur:.1f}s) & End-Screen Outro ({outro_dur:.1f}s) + 48kHz 320kbps Audio into {os.path.basename(output_path or video_path)}")
        return True
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _clean_chapter_for_voice_script(raw_ch: str) -> str:
    """
    Cleans a raw chapter line into a natural spoken phrase suitable for a 10-12s voiceover intro.
    Filters out menus, scoreboards, firing range practice, raw numeric quest counters, and OCR typos.
    """
    if " - " not in raw_ch:
        return ""
    lbl = raw_ch.split(" - ", 1)[1].strip()
    # If chapter starts with a bracketed mode/map tag like "[Possession Domination - Transit 213]: ...",
    # preserve the bracketed mode/map if it contains a specific map/stage name rather than generic "[Tactical Raid]"
    m_br = re.match(r"^\[([^\]]+)\]:?\s*(.*)$", lbl)
    if m_br:
        br_tag, br_rest = m_br.group(1).strip(), m_br.group(2).strip()
        if any(g in br_tag.lower() for g in ("tactical raid", "dmz mission", "stronghold breach", "exfil showdown", "operation ")):
            lbl = br_rest
        elif " - " in br_tag:
            # e.g. "Possession Domination - Transit 213" -> "Possession Domination on Transit 213"
            b_mode, b_map = [x.strip() for x in br_tag.split(" - ", 1)]
            lbl = f"{b_mode} on {b_map}"
        elif br_tag.lower().startswith("stage ") and br_rest:
            lbl = f"{br_tag} {br_rest.split(' - ')[0].strip()}"
        else:
            lbl = br_rest or br_tag
    # Strip category prefixes like "DMZ Mission P2:", "Tactical Raid:", "Stage Progression:", etc.
    while True:
        new_lbl = re.sub(
            r"^(?:dmz\s+mission(?:\s+p\d+)?|dmz\s+orders|tactical\s+raid|stronghold\s+breach|exfil\s+showdown|"
            r"tactical\s+surveillance|free\s+roam|stage\s+progression|main\s+menu|world\s+map|minigames\s*&\s*rewards|"
            r"rainbow\s+stage|main\s+quest|reputation\s+system|story|guild|afk\s+stage|location|mission|operation|"
            r"multiplayer\s+match|multiplayer|customization|combat|settings|stage|mode|quest)\s*:\s*",
            "",
            lbl,
            flags=re.I,
        ).strip()
        if new_lbl == lbl:
            break
        lbl = new_lbl

    # Fix common OCR typos in map/landmark names
    typo_fixes = [
        (r"\bDeadtowm\b", "Deadtown"),
        (r"\bTajin\s+Suburb\b", "Hajin Suburb"),
        (r"\bNuriGO\b", "Nurigo"),
        (r"\bVMD\b", "WMD"),
    ]
    for pat, rep in typo_fixes:
        lbl = re.sub(pat, rep, lbl, flags=re.I)

    banned_voice_fragments = (
        "episode start", "opening gameplay", "outro", "player downed", "player eliminated",
        "reviewing killcam", "killcam replay", "stick sensitivity", "controller options",
        "configuring custom class", "editing custom class", "loadout management", "menu navigation",
        "operator team presentation", "scoreboard", "round loss", "firing range", "proving grounds",
        "pistol practice", "timed challenge", "initial engagements", "aiming down sights",
        "fatal engagement", "advancing near red bus", "securing first kill", "starting new match",
        "world selection", "what comes next", "initial game launch", "watching story scene",
        "searching for opponent",
    )
    if any(b in lbl.lower() for b in banned_voice_fragments):
        return ""
    # Reject raw numeric counter strings like "890k / 1.32M (Rank 8)"
    if re.search(r"\d+(?:\.\d+)?[km]\s*/\s*\d+", lbl, flags=re.I):
        return ""

    if " - " in lbl:
        p_left, p_right = [x.strip() for x in lbl.split(" - ", 1)]
        if any(b in p_right.lower() for b in banned_voice_fragments):
            lbl = p_left
        elif p_left.lower() in p_right.lower():
            lbl = p_right
        elif len(p_left) + len(p_right) <= 44 and any(v in p_right.lower() for v in ("breach", "clearing", "securing", "hacking", "activating", "searching", "infiltrating", "defending", "pushing", "capturing", "repairing", "looting")):
            lbl = f"{p_right} at {p_left}"
        else:
            lbl = p_left
    if ": " in lbl:
        p_left, p_right = [x.strip() for x in lbl.split(": ", 1)]
        if any(b in p_right.lower() for b in banned_voice_fragments):
            lbl = p_left
        elif p_left.lower() in ("operation shopping hacks", "operation critical extraction", "operation silent ledger", "operation ignition point", "operation special delivery", "breaking new ground"):
            lbl = f"{p_left} at {p_right.split(' - ')[0].strip()}" if len(p_right) <= 28 else p_left
        elif p_left.lower().startswith("stage "):
            lbl = f"{p_left} {p_right.split(' - ')[0].strip()}" if p_left.lower() not in p_right.lower() else p_right
        else:
            lbl = p_left

    # Strip any remaining parenthetical notes so the script reads smoothly out loud
    lbl = re.sub(r"\s*\([^)]*\)", "", lbl)
    lbl = re.sub(r"\s+", " ", lbl).strip(" -|:,.")
    return lbl


def build_natural_intro_script(game_title: str, part_num: int, subtitle: str, chapters: list = None) -> str:
    """
    Generates a conversational, non-repetitive 8-12 second Episode Intro script that:
    1. Distinguishes routine dailies/menus (e.g. AFK Journey Store, Forge, Kitchen, Alchemy, Season Handbook)
       from actual major modes/bosses (Dream Realm bosses, Season Tower floors, Supreme Arena, Phantimal stages).
    2. Extracts exact Operations/Missions, Cities/Maps, and Modes for CoD DMZ & Multiplayer without repeating
       the same POI multiple times in one sentence.
    3. Rotates openings and sign-offs naturally (with ZERO robotic '120/60 frames per second' filler).
    """
    g_low = (game_title or "").lower()
    p_idx = max(1, int(float(part_num or 1)))

    clean_sub = re.sub(r"\s*\((?:OCT|SEP|NOV|DEC|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|Day|\d)[^)]*\)", "", subtitle or "", flags=re.I).strip()
    clean_sub = re.sub(r"\bKC\b", "Kill Confirmed", clean_sub)
    clean_sub = re.sub(r"\bTDM\b", "Team Deathmatch", clean_sub)
    clean_sub = re.sub(r"\bDom\b", "Domination", clean_sub)

    openings = [
        f"Welcome back to The Silent Game Archive. In Part {p_idx} of {game_title},",
        f"Welcome back to the channel. Now in Part {p_idx} of {game_title},",
        f"Thank you so much for watching The Silent Game Archive. In Part {p_idx} of {game_title},",
        f"Welcome to Part {p_idx} of {game_title} on The Silent Game Archive, where",
    ]
    closings = [
        "Sit back and enjoy.",
        "Sit back and enjoy the gameplay.",
        "So sit back and enjoy this gameplay.",
        "Sit back and enjoy as we continue through the grind.",
    ]
    opening = openings[(p_idx - 1) % len(openings)]
    closing = closings[(p_idx - 1) % len(closings)]

    if "afk journey" in g_low:
        has_dailies = False
        major_modes = []
        stage_pushes = []
        daily_kw = (
            "daily routine", "season handbook", "alchemy workshop", "kitchen", "forge",
            "store", "town requests", "mutual assists", "guild hall", "guild hub",
            "magic charm", "homestead", "bounty contract", "daily quests"
        )
        for ch in (chapters or []):
            ch_str = ch.get("title", "") if isinstance(ch, dict) else str(ch)
            ch_low = ch_str.lower()
            if any(k in ch_low for k in daily_kw):
                has_dailies = True
                continue
            m_tw_fl = re.search(r"(Season\s+Tower\s+of\s+[A-Za-z]+)\s*[-:]?\s*(Floor\s*\d+)", ch_str, flags=re.I)
            if m_tw_fl:
                cleaned = f"{m_tw_fl.group(1)} {m_tw_fl.group(2)}"
            else:
                cleaned = _clean_chapter_for_voice_script(ch_str if " - " in ch_str else f"00:00 - {ch_str}")
            if not cleaned or len(cleaned) < 4 or cleaned.lower() in ("season legend trial", "resonating hall"):
                continue
            # Filter out noisy OCR tokens
            if re.search(r"\b(?:a non yi|icky flip|non-season)\b", cleaned, flags=re.I):
                continue
            if any(k in cleaned.lower() for k in ("phantimal stage", "afk stage", "stage ")):
                if not stage_pushes or cleaned.lower() != stage_pushes[-1].lower():
                    stage_pushes.append(cleaned)
            elif "tower of " in cleaned.lower():
                # Keep the highest floor of the same tower
                tower_base = re.sub(r"\s*floor\s*\d+.*$", "", cleaned.lower()).strip()
                major_modes = [m for m in major_modes if not m.lower().startswith(tower_base)]
                major_modes.append(cleaned)
            else:
                if not any(cleaned.lower() in m.lower() or m.lower() in cleaned.lower() for m in major_modes):
                    major_modes.append(cleaned)

        # Build natural AFK Journey action summary
        parts_spoken = []
        if has_dailies:
            parts_spoken.append("knocking out our daily routine")
        for m_item in major_modes[:2]:
            if "king croaker" in m_item.lower() or "midnight harvester" in m_item.lower() or "snow stomper" in m_item.lower() or "talking root" in m_item.lower():
                boss_name = m_item.split("(")[0].replace("Elite Challenge", "").strip(" -:")
                parts_spoken.append(f"taking on {boss_name} in the Dream Realm")
            elif "tower of " in m_item.lower():
                parts_spoken.append(f"climbing {m_item}")
            else:
                parts_spoken.append(f"running {m_item}")
        if stage_pushes:
            parts_spoken.append(f"pushing through {stage_pushes[-1]}")
        elif clean_sub and not any(clean_sub.lower() in p.lower() for p in parts_spoken):
            parts_spoken.append(f"pushing through {clean_sub}")

        if not parts_spoken:
            action_line = f"continuing our daily routine and pushing higher through {clean_sub or 'the Season Tower and Phantimal stages'}"
        elif len(parts_spoken) == 1:
            action_line = parts_spoken[0]
        elif len(parts_spoken) == 2:
            if parts_spoken[0] == "knocking out our daily routine":
                action_line = f"{parts_spoken[0]} before {parts_spoken[1]}"
            else:
                action_line = f"{parts_spoken[0]} and {parts_spoken[1]}"
        else:
            if parts_spoken[0] == "knocking out our daily routine":
                action_line = f"{parts_spoken[0]} before {', '.join(parts_spoken[1:-1])}, and {parts_spoken[-1]}"
            else:
                action_line = f"{', '.join(parts_spoken[:-1])}, and {parts_spoken[-1]}"
        return f"{opening} we’re {action_line}. {closing}"

    highlights = []
    seen_low = set()
    for ch in (chapters or []):
        ch_str = ch.get("title", "") if isinstance(ch, dict) else str(ch)
        cleaned = _clean_chapter_for_voice_script(ch_str if " - " in ch_str else f"00:00 - {ch_str}")
        if not cleaned or len(cleaned) < 4:
            continue
        c_low = cleaned.lower()
        base_key = re.split(r"[:(]| in | at | on ", c_low)[0].strip()
        if c_low in seen_low or base_key in seen_low or any(w in c_low for w in ("achieving match victory", "close-quarters combat", "hostile suppression")):
            continue
        # Prevent repeating the same POI (e.g. 'Nurigo Mall') across multiple highlights
        if any(poi in c_low and any(poi in prev for prev in seen_low) for poi in ("nurigo mall", "cheongun village", "dead battery", "hajin city", "south island", "deadtown")):
            continue
        seen_low.add(c_low)
        seen_low.add(base_key)
        highlights.append(cleaned)
        if len(highlights) >= 3:
            break

    if len(highlights) < 2 and clean_sub:
        for sc in [x.strip() for x in clean_sub.split("&") if x.strip()]:
            sc_low = sc.lower()
            if sc_low not in seen_low and not any(sc_low in h.lower() for h in highlights):
                highlights.insert(0, sc)
                seen_low.add(sc_low)

    if "modern warfare 4 dmz" in g_low:
        if len(highlights) >= 3:
            action_line = f"deploying into {highlights[0]}, tackling {highlights[1]}, and fighting through {highlights[2]}"
        elif len(highlights) == 2:
            action_line = f"deploying into {highlights[0]} and fighting through {highlights[1]}"
        else:
            action_line = f"deploying into the exclusion zone for {clean_sub or 'active contracts and extraction'}"
    elif "modern warfare 4 multiplayer" in g_low:
        if len(highlights) >= 2:
            action_line = f"dropping into {clean_sub} across {highlights[0]} and {highlights[1]}"
        else:
            action_line = f"continuing our multiplayer grind across {clean_sub}"
    elif "plinkidle" in g_low:
        if p_idx % 2 == 0:
            action_line = f"continuing our push through {clean_sub} and upgrading our board multipliers"
        else:
            action_line = f"pushing through {clean_sub} and unlocking the next set of stages"
    else:
        if len(highlights) >= 2:
            action_line = f"jumping into {highlights[0]} and pushing through {highlights[1]}"
        else:
            action_line = f"pushing through {clean_sub or game_title}"

    return f"{opening} we’re {action_line}. {closing}"


def sync_pending_intro_scripts() -> dict:
    """
    Master Self-Pruning Intro Script Synchronizer:
    1. Scans `upload_queue/package_*.json` for all queued episodes that have NOT yet been uploaded
       to YouTube (`not pkg.get('youtube_video_id')`) and are NOT compilations/shorts.
    2. Checks `Voice Recordings/Intros/` (and `pkg.get('voice_intro_mixed')`) and automatically
       REMOVES any episode whose intro `.m4a` has already been recorded or mixed.
    3. Checks `Voice Recordings/Outros/outro_A..C.m4a` and removes the Reusable Outros section once
       all 3 universal outros are recorded.
    4. Writes the clean, chronologically ordered script list to BOTH:
       - `Voice Recordings/VOICE_SCRIPTS_TO_RECORD.md`
       - `Unprocessed videos/INTRO_SCRIPTS_TO_RECORD.md`
    """
    q_dir = os.path.join(BASE_DIR, "upload_queue")
    pending_by_game = {}
    recorded_count = 0
    uploaded_skipped = 0

    for f_name in sorted(os.listdir(q_dir)) if os.path.exists(q_dir) else []:
        if not (f_name.startswith("package_") and f_name.endswith(".json")):
            continue
        p_path = os.path.join(q_dir, f_name)
        try:
            with open(p_path, "r") as f:
                pkg = json.load(f)
        except Exception:
            continue

        if pkg.get("is_compilation") or pkg.get("is_short") or pkg.get("has_live_commentary"):
            continue
        part_raw = pkg.get("part_num")
        try:
            part_num = int(part_raw)
        except Exception:
            continue

        game_title = pkg.get("game_title", "").strip()
        if not game_title:
            continue

        tracks = resolve_episode_voice_tracks(game_title, part_num)
        if tracks["has_intro"] or pkg.get("voice_intro_mixed"):
            recorded_count += 1
            continue

        # If the episode is already uploaded to YouTube, its video/audio stream is locked on YouTube
        if pkg.get("youtube_video_id"):
            uploaded_skipped += 1
            continue

        subtitle = pkg.get("dynamic_subtitle") or ""
        desc = pkg.get("description") or ""
        chapters = [
            l.strip() for l in desc.splitlines()
            if re.match(r"^\d{1,2}:\d{2}(?::\d{2})?\s*[-:]", l.strip())
        ]
        script_text = build_natural_intro_script(game_title, part_num, subtitle, chapters=chapters)
        slug = game_title.replace(" ", "_").replace(":", "")
        target_rel = f"Voice Recordings/Intros/intro_{slug}_Part_{part_num}.m4a"

        pending_by_game.setdefault(game_title, []).append({
            "part_num": part_num,
            "subtitle": subtitle,
            "target_rel": target_rel,
            "script_text": script_text,
        })

    # Sort each series chronologically by Part number
    for gt in pending_by_game:
        pending_by_game[gt].sort(key=lambda x: x["part_num"])

    # Check if Reusable Outros A, B, C are already recorded
    outros_done = all(
        os.path.exists(os.path.join(OUTROS_DIR, f"outro_{let}.m4a"))
        and os.path.getsize(os.path.join(OUTROS_DIR, f"outro_{let}.m4a")) > 5000
        for let in ("A", "B", "C")
    )

    # Check Reusable Part-Agnostic Generic Intros (Series + Universal Channel)
    generic_script_defs = [
        (
            "Grand Theft Auto VI — Generic Series Intro A (Part-Agnostic)",
            "Voice Recordings/Intros/intro_Grand_Theft_Auto_VI_Generic_A.m4a",
            "Hey guys, welcome back to The Silent Game Archive. We’re jumping right back into Grand Theft Auto VI across Leonida, so sit back and enjoy the episode.",
        ),
        (
            "Grand Theft Auto VI — Generic Series Intro B (Part-Agnostic)",
            "Voice Recordings/Intros/intro_Grand_Theft_Auto_VI_Generic_B.m4a",
            "What’s going on everyone, welcome back to the channel. We’re picking our Grand Theft Auto VI playthrough right back up, so sit back, relax, and enjoy.",
        ),
        (
            "Universal Channel — Generic Intro A (Works Across All Series)",
            "Voice Recordings/Intros/intro_Channel_Generic_A.m4a",
            "Hey guys, welcome back to The Silent Game Archive. We’re jumping right back into the action, so sit back and enjoy the gameplay.",
        ),
        (
            "Universal Channel — Generic Intro B (Works Across All Series)",
            "Voice Recordings/Intros/intro_Channel_Generic_B.m4a",
            "What’s up everyone, welcome back to the channel. Thanks for hanging out with us — let’s jump straight into this episode.",
        ),
    ]
    seen_gen_rels = {item[1] for item in generic_script_defs}
    for gt_act in pending_by_game:
        slug_act = gt_act.replace(" ", "_").replace(":", "")
        rel_g = f"Voice Recordings/Intros/intro_{slug_act}_Generic_A.m4a"
        if rel_g not in seen_gen_rels and not glob.glob(os.path.join(INTROS_DIR, f"intro_{slug_act}_Generic*.m4a")):
            generic_script_defs.append((
                f"{gt_act} — Generic Series Intro A (Part-Agnostic)",
                rel_g,
                f"Hey guys, welcome back to The Silent Game Archive for another episode of {gt_act}. Sit back and enjoy the gameplay.",
            ))
            seen_gen_rels.add(rel_g)

    pending_generics = [
        (lbl, rel, txt) for lbl, rel, txt in generic_script_defs
        if not (os.path.exists(os.path.join(BASE_DIR, rel)) and os.path.getsize(os.path.join(BASE_DIR, rel)) > 5000)
    ]

    total_pending = sum(len(v) for v in pending_by_game.values()) + len(pending_generics)
    lines = [
        "# 🎙️ Voice Recording Scripts — Active Episode & Generic Intros",
        "",
        "You can record **multiple takes in a single continuous Voice Memo** (`.m4a` / `.wav` / `.mp3`)!",
        "Just **pause for 3 full seconds of silence** between each script so `voice_intro_outro_mixer.py` can automatically split, noise-reduce, master, and splice each take into the right episode.",
        "",
        "Drop your finished recording into:",
        "`Voice Recordings/` (or `Voice Recordings/Intros/` for individual files).",
        "",
        "> ✅ **Auto-Pruned Status:** Recorded intros (`AFK Journey Parts 62–67, 73–75`, `CoD DMZ`, `CoD Multiplayer`, `PlinkIdle`) and `Reusable Outros A–C` are already mastered in `Voice Recordings/`. Any generic intro recorded below will automatically cover Live Comms split parts and new episodes lacking a spoken greeting.",
        "",
        f"**Total Remaining Scripts to Record:** `{total_pending}`",
        "",
        "---",
    ]

    if pending_generics:
        lines.extend([
            "",
            "## Reusable Generic Intros (Part-Agnostic — Record Once, Used Automatically Across Split Parts & Future Episodes)",
            "",
        ])
        for lbl, rel, txt in pending_generics:
            lines.extend([
                f"### {lbl}",
                f"**Target Intro File:** `{rel}`",
                f"> \"{txt}\"",
                "",
                "*(Pause for 3 seconds)*",
                "",
                "---",
            ])

    # Preferred series ordering
    series_order = [
        "PlinkIdle",
        "Call of Duty: Modern Warfare 4 Multiplayer",
        "Call of Duty: Modern Warfare 4 DMZ",
        "AFK Journey",
    ]
    ordered_games = [g for g in series_order if g in pending_by_game] + [
        g for g in sorted(pending_by_game.keys()) if g not in series_order
    ]

    for sec_idx, gt in enumerate(ordered_games, 1):
        ep_list = pending_by_game[gt]
        p_first = ep_list[0]["part_num"]
        p_last = ep_list[-1]["part_num"]
        range_lbl = f"Parts {p_first}–{p_last}" if p_first != p_last else f"Part {p_first}"
        lines.append("")
        lines.append(f"## PART {sec_idx}: {gt} ({range_lbl} — {len(ep_list)} {'Intro' if len(ep_list) == 1 else 'Intros'})")
        lines.append("")
        for item in ep_list:
            pn = item["part_num"]
            sub = item["subtitle"]
            lines.append(f"### {gt} — Part {pn} (`{sub}`)")
            lines.append(f"**Target Intro File:** `{item['target_rel']}`")
            lines.append(f"> \"{item['script_text']}\"")
            lines.append("")
            lines.append("*(Pause for 3 seconds)*")
            lines.append("")
            lines.append("---")

    if not outros_done:
        lines.extend([
            "",
            "## Reusable Rotating End-Screen Outros (Record Once — Reused Forever)",
            "",
            "### Reusable Outro A",
            "**Target File:** `Voice Recordings/Outros/outro_A.m4a`",
            "> \"Thanks for watching The Silent Game Archive. Click the video on screen right now to jump straight into the next episode, or hit the playlist on the right to binge the full series from the beginning. Drop a like if you enjoyed the run, and I’ll see you in the next part.\"",
            "",
            "*(Pause for 3 seconds)*",
            "",
            "---",
            "",
            "### Reusable Outro B",
            "**Target File:** `Voice Recordings/Outros/outro_B.m4a`",
            "> \"That wraps up this episode on The Silent Game Archive. If you want to keep watching, the next part is linked on screen right now along with the full series playlist. Make sure to subscribe for daily 4K and 120FPS releases, and I’ll catch you in the next one.\"",
            "",
            "*(Pause for 3 seconds)*",
            "",
            "---",
            "",
            "### Reusable Outro C",
            "**Target File:** `Voice Recordings/Outros/outro_C.m4a`",
            "> \"Appreciate you tuning in to The Silent Game Archive. Let me know your favorite moment or build from this episode down in the comments, and click the next episode on screen to keep the run going. Don’t forget to like and subscribe, and I’ll see you next time.\"",
            "",
            "---",
        ])

    full_md = "\n".join(lines).strip() + "\n"
    md_path = os.path.join(VOICE_DIR, "VOICE_SCRIPTS_TO_RECORD.md")
    with open(md_path, "w") as f:
        f.write(full_md)

    unproc_dir = os.path.join(BASE_DIR, "Unprocessed videos")
    if os.path.exists(unproc_dir):
        unproc_md = os.path.join(unproc_dir, "INTRO_SCRIPTS_TO_RECORD.md")
        try:
            with open(unproc_md, "w") as dst_f:
                dst_f.write(full_md)
        except Exception:
            pass

    return {
        "total_pending": total_pending,
        "recorded_pruned": recorded_count,
        "uploaded_pruned": uploaded_skipped,
        "outros_done": outros_done,
        "series_counts": {gt: len(pending_by_game[gt]) for gt in ordered_games},
    }


def append_or_update_intro_script(game_title: str, part_num: int, subtitle: str, chapters: list = None) -> str:
    """
    Automatically generates a natural 10-12 second custom Episode Intro script from the extracted
    in-game quests/chapters, appends/updates it if needed, and runs `sync_pending_intro_scripts()`
    so completed or uploaded intros are immediately pruned from `VOICE_SCRIPTS_TO_RECORD.md` and
    `Unprocessed videos/INTRO_SCRIPTS_TO_RECORD.md`.
    """
    script_text = build_natural_intro_script(game_title, part_num, subtitle, chapters=chapters)
    try:
        sync_pending_intro_scripts()
    except Exception:
        pass
    return script_text


def find_episode_intro_audio(game_title: str, part_num: int, allow_generic: bool = True) -> Optional[str]:
    """
    Resolves Voice Intro in priority order:
      1. Episode-specific `intro_{Game}_Part_{N}.m4a`
      2. Reusable series generic `intro_{Game}_Generic*.m4a` (when allow_generic=True)
      3. Universal channel generic `intro_Channel_Generic*.m4a` (when allow_generic=True)
    """
    slug = game_title.replace(" ", "_").replace(":", "")
    slug_short = slug.replace("Modern_Warfare_4", "MW4")
    slug_long = slug.replace("MW4", "Modern_Warfare_4")
    for cand_slug in dict.fromkeys([slug, slug_short, slug_long]):
        cand_intro = os.path.join(INTROS_DIR, f"intro_{cand_slug}_Part_{part_num}.m4a")
        if os.path.exists(cand_intro) and os.path.getsize(cand_intro) > 5000:
            return cand_intro

    if allow_generic:
        generic_choices = []
        for cand_slug in dict.fromkeys([slug, slug_short, slug_long]):
            for gp in sorted(glob.glob(os.path.join(INTROS_DIR, f"intro_{cand_slug}_Generic*.m4a"))):
                if os.path.exists(gp) and os.path.getsize(gp) > 5000 and gp not in generic_choices:
                    generic_choices.append(gp)
        if generic_choices:
            return generic_choices[(max(1, int(float(part_num))) - 1) % len(generic_choices)]

        channel_generics = [
            gp for gp in sorted(glob.glob(os.path.join(INTROS_DIR, "intro_Channel_Generic*.m4a")))
            if os.path.exists(gp) and os.path.getsize(gp) > 5000
        ]
        if channel_generics:
            return channel_generics[(max(1, int(float(part_num))) - 1) % len(channel_generics)]
    return None


def find_episode_outro_audio(game_title: str, part_num: int) -> Optional[str]:
    """Resolves rotating Universal End-Screen Voice Outro (outro_A/B/C.m4a)."""
    outro_choices = [
        p for p in sorted(glob.glob(os.path.join(OUTROS_DIR, "outro_*.m4a")))
        if os.path.exists(p) and os.path.getsize(p) > 5000
    ]
    return outro_choices[(max(1, int(float(part_num))) - 1) % len(outro_choices)] if outro_choices else None


def resolve_episode_voice_tracks(game_title: str, part_num: int) -> dict:
    """
    Resolves the exact paths for an episode's custom Voice Intro (`Voice Recordings/Intros/intro_{Game}_Part_{N}.m4a`,
    falling back to reusable generic series/channel intros when present)
    and rotating Universal Voice Outro (`Voice Recordings/Outros/outro_A/B/C.m4a`).
    """
    intro_p = find_episode_intro_audio(game_title, part_num, allow_generic=True)
    outro_p = find_episode_outro_audio(game_title, part_num)

    return {
        "intro_path": intro_p,
        "outro_path": outro_p,
        "has_intro": bool(intro_p),
        "has_outro": bool(outro_p),
        "is_complete_pair": bool(intro_p and outro_p),
    }


def resolve_effective_voice_tracks(
    video_path: str,
    game_title: str,
    part_num: int,
    speech_profile: Optional[dict] = None,
    cached_in_video: Optional[Tuple[bool, bool]] = None,
) -> dict:
    """
    Resolves `effective_intro` and `effective_outro` independently using true creator
    intro/outro verification (`classify_in_video_intro_outro`):
    - Never mistakes in-game NPC cutscenes or mid-session gameplay speech for an intro or outro.
    - Allows Series Generic and Universal Channel Generic intros on Live Comms split parts
      that lack their own opening greeting.
    - Supplies rotating studio outros (`outro_A/B/C.m4a`) whenever a video lacks a real sign-off.
    """
    sp_full = speech_profile
    try:
        from audio_mastering import get_video_speech_profile
        if sp_full is None or not sp_full.get("is_full_timeline"):
            sp_full = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
    except Exception:
        sp_full = sp_full or {}

    has_live = bool((sp_full or {}).get("has_live_commentary"))
    in_vid_intro = False
    in_vid_outro = False
    if cached_in_video is not None:
        in_vid_intro = bool(cached_in_video[0])
        in_vid_outro = bool(cached_in_video[1])
    elif has_live:
        try:
            from editorial_studio import classify_in_video_intro_outro
            in_vid_intro, in_vid_outro, _ = classify_in_video_intro_outro(sp_full, game_title=game_title, use_llm=True)
        except Exception:
            in_vid_intro = bool((sp_full or {}).get("has_in_video_intro"))
            in_vid_outro = bool((sp_full or {}).get("has_in_video_outro"))

    eff_intro = None if in_vid_intro else find_episode_intro_audio(game_title, part_num, allow_generic=True)
    eff_outro = None if in_vid_outro else find_episode_outro_audio(game_title, part_num)
    return {
        "effective_intro": eff_intro,
        "effective_outro": eff_outro,
        "has_live_commentary": has_live,
        "in_video_intro": in_vid_intro,
        "in_video_outro": in_vid_outro,
        "speech_profile": sp_full,
    }


def auto_mix_available_voice_tracks(
    video_path: str,
    game_title: str,
    part_num: int,
    subtitle: str,
    require_both: bool = False,
    speech_profile: Optional[dict] = None,
    allow_live_partial: bool = True,
    chapters: Optional[list] = None,
    return_details: bool = False,
    skip_intro: bool = False,
    skip_outro: bool = False,
    cached_in_video: Optional[Tuple[bool, bool]] = None,
):
    """
    Checks `Voice Recordings/Intros/` and `Voice Recordings/Outros/` and studio-splices any
    needed tracks into `video_path` using calm B-roll transitions where appropriate,
    preserving authentic live spoken intros/outros and previously mixed ends independently.
    """
    eff = resolve_effective_voice_tracks(
        video_path,
        game_title,
        part_num,
        speech_profile=speech_profile,
        cached_in_video=cached_in_video,
    )
    has_live = eff["has_live_commentary"]
    intro_p = None if skip_intro else eff["effective_intro"]
    outro_p = None if skip_outro else eff["effective_outro"]
    sp_eff = eff.get("speech_profile") or speech_profile

    empty_res = {
        "applied": False,
        "intro_applied": False,
        "outro_applied": False,
        "intro_mode": "none",
        "outro_mode": "none",
        "intro_prepended_sec": 0.0,
        "outro_appended_sec": 0.0,
        "outro_start_sec": None,
    }

    if has_live:
        if not allow_live_partial or (not intro_p and not outro_p):
            return empty_res if return_details else False
    elif require_both and not (intro_p and outro_p):
        return empty_res if return_details else False
    elif not intro_p and not outro_p:
        return empty_res if return_details else False

    from editorial_studio import splice_studio_intro_and_outro
    splice_res = splice_studio_intro_and_outro(
        video_path=video_path,
        intro_audio_path=intro_p,
        outro_audio_path=outro_p,
        game_title=game_title,
        part_num=part_num,
        subtitle=subtitle,
        chapters=chapters,
        speech_profile=sp_eff,
    )
    ok = bool(splice_res.get("applied"))
    if ok:
        try:
            sync_pending_intro_scripts()
        except Exception:
            pass
    return splice_res if return_details else ok


def auto_ingest_new_voice_memo_files() -> list:
    """
    Watches `Voice Recordings/` for any newly dropped continuous Voice Memo (.m4a, .wav, .mp3),
    splits it into individual mastered takes via `split_batch_voice_memo()`, assigns each take
    in order to the active pending scripts in `VOICE_SCRIPTS_TO_RECORD.md`, and immediately
    prunes completed scripts via `sync_pending_intro_scripts()`.
    """
    if not os.path.exists(VOICE_DIR):
        return []
    reg_path = os.path.join(VOICE_DIR, ".processed_voice_memos.json")
    processed_memos = {"Intros and Outros.m4a": True}
    if os.path.exists(reg_path):
        try:
            with open(reg_path, "r") as rf:
                processed_memos.update(json.load(rf))
        except Exception:
            pass

    newly_assigned = []
    for fname in sorted(os.listdir(VOICE_DIR)):
        if fname.startswith(".") or not fname.lower().endswith((".m4a", ".wav", ".mp3", ".aac")):
            continue
        if fname in processed_memos:
            continue
        fpath = os.path.join(VOICE_DIR, fname)
        if not os.path.isfile(fpath) or os.path.getsize(fpath) < 15000:
            continue

        # Check if filename itself already specifies a single game+part (e.g. intro_PlinkIdle_Part_11.m4a)
        if fname.lower().startswith("intro_"):
            dst_intro = os.path.join(INTROS_DIR, fname)
            master_voice_clip(fpath, dst_intro, sample_rate=48000)
            processed_memos[fname] = True
            newly_assigned.append(dst_intro)
            continue

        # Otherwise split continuous multi-take voice memo in order of active pending scripts
        md_path = os.path.join(VOICE_DIR, "VOICE_SCRIPTS_TO_RECORD.md")
        if not os.path.exists(md_path):
            sync_pending_intro_scripts()
        with open(md_path, "r") as mf:
            md_txt = mf.read()
        target_rels = re.findall(r"\*\*Target (?:Intro )?File:\*\*\s*`([^`]+\.m4a)`", md_txt)
        pending_targets = [
            os.path.join(BASE_DIR, rel) for rel in target_rels
            if not os.path.exists(os.path.join(BASE_DIR, rel))
        ]
        if not pending_targets:
            continue

        tmp_takes_dir = tempfile.mkdtemp(prefix="voice_memo_takes_")
        try:
            takes = split_batch_voice_memo(fpath, tmp_takes_dir)
            for take_p, dst_p in zip(takes, pending_targets):
                os.makedirs(os.path.dirname(dst_p), exist_ok=True)
                shutil.move(take_p, dst_p)
                newly_assigned.append(dst_p)
                print(f"🎙️ [VOICE MEMO INGEST] Assigned {os.path.basename(take_p)} -> {os.path.basename(dst_p)}")
            processed_memos[fname] = True
        finally:
            shutil.rmtree(tmp_takes_dir, ignore_errors=True)

    if newly_assigned:
        try:
            with open(reg_path, "w") as rf:
                json.dump(processed_memos, rf, indent=2)
        except Exception:
            pass
        sync_pending_intro_scripts()

    return newly_assigned



