#!/usr/bin/env python3
"""
AI Shorts Discovery, Combat Window Verifier & Multi-Clip Slicer (v3.0)
======================================================================
1. Samples candidate frames across gameplay and prioritizes Boss/Elite/Tower chapters.
2. Evaluates combat spectacle, particle density, and spatial variance (`score_combat_frame`)
   to strictly reject uniform loading screens, menus, and "Tap to continue" victory screens.
3. Verifies sustained action continuity across the entire 35s window (`verify_and_refine_combat_window`),
   automatically shifting `start_sec` if a battle ends mid-clip.
4. Supports Multi-Clip Action Montage ("Doubling Up"): combines top 2 distinct boss/combat
   peaks (`18s + 18s` with `0.25s` crossfade = `35.75s`) when multiple action chapters exist.
5. Renders pure 1080x1920 60FPS full-bleed vertical Shorts via `shorts_renderer.py` (v3.0).
"""

import os
import sys
import re
import json
import time
import base64
import subprocess
import urllib.request
import urllib.error
from PIL import Image, ImageStat, ImageFilter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")


def load_gemini_key():
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key and os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                if line.startswith("GEMINI_API_KEY=") or line.startswith("GOOGLE_API_KEY="):
                    key = line.strip().split("=", 1)[1].strip(' "\'')
                    if key:
                        break
    return key


from game_vision_extractor import run_local_ocr_on_image

_OCR_FRAME_CACHE = {}

NON_COMBAT_MENU_OCR_TERMS = [
    "alchemy workshop", "potion craft", "abandon this request", "craft product",
    "heat up", "ignite", "upgrade the forge", "fabled road", "secret trek",
    "season handbook", "select a tower", "open formations", "battle modes",
    "results in", "tap to close", "battle ended", "syncing results",
    "glossary", "inventory", "world map", "meditation", "stash weapons",
    "forfeit game", "opponent's turn", "discard pile", "click the button",
    "watch killcam", "skip killcam", "killed by", "respawning in",
    "waiting to spawn", "select loadout", "change loadout", "searching for match",
    "connecting to online", "fetching online profile", "host migration",
    "gallop", "canter", "dismount", "horse stamina", "call horse",
    "please enter a redeem code", "redeem code", "basic rewards",
    "main menu", "upgrade inventory", "show stats",
    "jason & lucia", "brief", "progress", "waypoint", "cardio workout",
    "photo studio", "retry checkpoint", "restart mission", "quit mission",
]

ACTIVE_COMBAT_OCR_TERMS = [
    "auto battling", "elite challenge", "round damage", "total damage",
    "season tower of", "phantimal apex stage", "season phantimal stage",
    "cooperative treasure", "arcane treasure", "union campaign",
    "supreme arena", "brawl", "kill the griffin", "devil by the well",
    "hardpoint", "domination", "kill confirmed", "search and destroy",
    "team deathmatch", "headquarters", "control", "capturing", "contested",
]

# High-priority Call of Duty / FPS / Hero-Shooter Killstreak & Frenzy HUD Callouts (+32.0 Score Boost)
KILLSTREAK_FRENZY_OCR_TERMS = [
    "double kill", "triple kill", "fury kill", "frenzy kill", "super kill",
    "mega kill", "ultra kill", "kill chain", "merciless", "ruthless",
    "relentless", "brutal", "nuclear", "unstoppable", "bloodthirsty",
    "kingslayer", "first blood", "longshot", "headshot", "point blank",
    "collateral", "execution", "finishing move", "quad feed", "team wipe",
    "one shot one kill", "uav online", "counter uav", "cruise missile",
    "precision airstrike", "overwatch helo", "vtol jet", "chopper gunner",
    "gunship", "advanced uav", "juggernaut", "hexa kill", "penta kill",
    "quadra kill", "ace", "savagery", "rampage",
]

# Multiplayer Death-Loop / Getting-Destroyed / Lobby Downtime Markers (Used by Smart Splicer)
MULTIPLAYER_DEATH_LOOP_TERMS = [
    "killed by", "watch killcam", "skip killcam", "killcam", "you were killed",
    "respawning in", "waiting to spawn", "eliminated by", "mistake",
    "friendly fire", "defeat", "match bonus", "select loadout", "searching for match",
]


def get_frame_ocr_cached(img_path):
    """Runs Apple Silicon Neural Engine OCR on a frame and caches the result."""
    if not img_path or not os.path.exists(img_path):
        return ""
    if img_path in _OCR_FRAME_CACHE:
        return _OCR_FRAME_CACHE[img_path]
    txt = run_local_ocr_on_image(img_path) or ""
    _OCR_FRAME_CACHE[img_path] = txt
    return txt


def extract_onscreen_mode_or_boss(ocr_text, game_title=""):
    """
    Deterministically extracts the exact on-screen game mode, tower, stage, boss, or quest
    from raw HUD OCR text so a Short or Episode title NEVER mismatches the video frames.
    """
    if not ocr_text:
        return None
    t = ocr_text

    # 1. AFK Journey: Season Tower of Light / Nature / Eternity / Will - Floor X
    m_tower = re.search(r"Season\s+(?:Tower|Power)\s+of\s+(Light|Nature|Eternity|Will)\s*[-:]?\s*Floor\s*(\d+)", t, re.I)
    if m_tower:
        t_name = m_tower.group(1).capitalize()
        fl_num = m_tower.group(2)
        if len(fl_num) >= 3 and fl_num.startswith(("48", "78", "68")):
            fl_num = fl_num[:2]
        return f"Season Tower of {t_name} Floor {fl_num}"

    # 2. AFK Journey: Named Elite Challenge / Dream Realm / Dura's Trials / Event Modes & Bosses
    m_mode_direct = re.search(
        r"(Verdshroom Grove|Home Defense|Beast Onslaught|Honor Duel|Arcane Labyrinth|Battle Drill|Clashfronts|Crystal Defense|Ravaged Realm|Dura's Trials)",
        t,
        re.I,
    )
    if m_mode_direct:
        md_clean = m_mode_direct.group(1).title()
        return f"{md_clean} Showdown"

    m_boss = re.search(
        r"(Titan Reaver|Snow Stomper|Marshtoad|King Croaker|Midnight Harvester|Talking Root|Novik|Doomscourge|Glyphshade|Undead Giant|Baba Muriel|Gloommaw|Primal Lord|Orvonia|Thalassa|Lone Gaze|Skyclops|Necrodrakon)",
        t,
        re.I,
    )
    if m_boss and any(k in t.lower() for k in ["elite challenge", "round damage", "total damage", "auto battling", "x2", "x4", "skip"]):
        b_raw = m_boss.group(1)
        b_clean = "MarshToad" if b_raw.lower() == "marshtoad" else b_raw.title()
        return f"{b_clean} Elite Boss Showdown"

    # 3. AFK Journey: Cooperative Treasure / Arcane Treasure / Union Campaign Floor X
    m_coop = re.search(r"(Cooperative Treasure|Arcane Treasure|Union Campaign)\s*[-:]?\s*Floor\s*(\d+)", t, re.I)
    if m_coop:
        mode_n = m_coop.group(1).title()
        fl_n = m_coop.group(2)
        return f"{mode_n} Floor {fl_n}"

    # 4. AFK Journey: Phantimal Apex Stage X
    m_apex = re.search(r"Phantimal\s+Apex\s+Stage\s*(\d+)", t, re.I)
    if m_apex:
        return f"Phantimal Apex Stage {m_apex.group(1)}"

    # 5. AFK Journey: Season Phantimal Stage X
    m_phant = re.search(r"Season\s+Phantimal\s+Stage\s*(\d+)", t, re.I)
    if m_phant:
        return f"Season Phantimal Stage {m_phant.group(1)}"

    # 6. AFK Journey: Supreme Arena / Endless Brawl
    if re.search(r"\bSupreme Arena\b", t, re.I):
        return "Supreme Arena Showdown"
    if re.search(r"Brawl\s*\d*\s*-\s*Endless", t, re.I):
        return "Endless Brawl Survival"

    # 7. The Witcher 3: Wild Hunt Ground-Truth Quest HUD
    w_quests = [
        ("CONTRACT: DEVIL BY THE WELL", "Contract: Devil by the Well"),
        ("DEVIL BY THE WELL", "Contract: Devil by the Well"),
        ("TWISTED FIRESTARTER", "Twisted Firestarter"),
        ("PRECIOUS CARGO", "Precious Cargo"),
        ("THE BEAST OF WHITE ORCHARD", "The Beast of White Orchard"),
        ("IMPERIAL AUDIENCE", "Imperial Audience"),
        ("FUNERAL PYRES", "Funeral Pyres"),
        ("CONTRACT: WOODLAND BEAST", "Contract: Woodland Beast"),
        ("CIRI'S STORY: THE KING OF THE WOLVES", "Ciri's Story: King of the Wolves"),
        ("THE KING OF THE WOLVES", "Ciri's Story: King of the Wolves"),
        ("BLOODY BARON", "Bloody Baron"),
        ("HUNTING A WITCH", "Hunting a Witch"),
        ("THE NILFGAARDIAN CONNECTION", "The Nilfgaardian Connection"),
        ("FAMILY MATTERS", "Family Matters"),
        ("LILAC AND GOOSEBERRIES", "Lilac and Gooseberries"),
        ("MISSING IN ACTION", "Missing in Action"),
    ]
    t_up = t.upper()
    for pat, clean_q in w_quests:
        if pat in t_up:
            return clean_q

    # 8. Call of Duty / Modern Warfare / FPS Killstreak, Mode & DMZ HUD Callouts
    if "OPERATION SILENT LEDGER" in t_up or "OPCRATION SILENT LEDGER" in t_up:
        return "Operation Silent Ledger & Casino Exfil"
    if "OPERATION SHOPPING HACKS" in t_up:
        return "Operation Shopping Hacks"
    if "SPECIAL DELIVERY" in t_up or "SPEECHE PART" in t_up:
        return "Operation Special Delivery: Songdo Wharf"
    if "DOWNED CHOPPER" in t_up:
        return "DMZ Downed Chopper Crate Extraction"

    cod_streaks = [
        ("FRENZY KILL", "Frenzy Killstreak Tear"),
        ("FURY KILL", "Fury Multi-Kill Rampage"),
        ("TRIPLE KILL", "Triple Kill & Tactical Push"),
        ("DOUBLE KILL", "Double Kill & Aggressive Push"),
        ("MERCILESS", "Merciless 10-Killstreak Tear"),
        ("RUTHLESS", "Ruthless 15-Killstreak Tear"),
        ("RELENTLESS", "Relentless 20-Killstreak Tear"),
        ("BRUTAL", "Brutal 25-Killstreak Tear"),
        ("UNSTOPPABLE", "Unstoppable Killstreak Rampage"),
        ("BLOODTHIRSTY", "Bloodthirsty Streak & Gunfight"),
        ("CHOPPER GUNNER", "Chopper Gunner Killstreak"),
        ("VTOL JET", "VTOL Jet Strike & Push"),
        ("OVERWATCH HELO", "Overwatch Helo Killstreak"),
        ("CRUISE MISSILE", "Cruise Missile Multi-Kill"),
        ("PRECISION AIRSTRIKE", "Precision Airstrike Clear"),
        ("GUNSHIP", "AC-130 Gunship Rampage"),
        ("JUGGERNAUT", "Juggernaut Assault"),
        ("COLLATERAL", "Collateral Sniper Takedown"),
        ("QUAD FEED", "Quad Feed Killstreak"),
        ("FINISHING MOVE", "Tactical Finishing Move"),
        ("KINGSLAYER", "Kingslayer Streak Push"),
    ]
    for pat, clean_s in cod_streaks:
        if pat in t_up:
            return clean_s

    if "multiplayer" in (game_title or "").lower():
        if "INFLATION" in t_up or "INFLALION" in t_up:
            return "Shipment Inflation Mode Cash Push"
        if "KILL CONFIRMED" in t_up or "KILL CONFIRMEO" in t_up or "ALL CONFIRMED" in t_up:
            return "Shipment Kill Confirmed Dog Tag Push"
        if "HARDPOINT" in t_up or "HARORCINI" in t_up:
            return "Shipment Hardpoint Objective Hold"
        if "TEAM DEATHMATCH" in t_up:
            return "Shipment Team Deathmatch Firefight"
        if "DOMINATION" in t_up:
            return "Shipment Domination Flag Control"

    return None


def synthesize_verified_clip_title(video_path, segments_or_window, game_title, parsed_chapters=None, fallback_title=""):
    """
    Extracts actual frames from the finalized Short segment timestamps, runs Apple Vision OCR,
    and guarantees that the returned `moment_title` 100% matches the in-game mode/boss/quest
    visibly rendered in the clip (preventing 'Phantimal Stage' vs 'Season Tower' mismatches).
    """
    tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_ai_shorts")
    os.makedirs(tmp_dir, exist_ok=True)
    v_slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:28]

    check_timestamps = []
    if isinstance(segments_or_window, list) and segments_or_window:
        for s_start, s_end in segments_or_window:
            mid = (int(s_start) + int(s_end)) // 2
            check_timestamps.extend([int(s_start) + 2, mid, max(int(s_start) + 3, int(s_end) - 3)])
    elif isinstance(segments_or_window, tuple) and len(segments_or_window) == 2:
        s_start, s_end = int(segments_or_window[0]), int(segments_or_window[1])
        check_timestamps = [s_start + 2, s_start + 10, s_start + 20, max(s_start + 4, s_end - 4)]

    detected_modes = []
    for ts in check_timestamps:
        img_p = os.path.join(tmp_dir, f"verify_{v_slug}_{ts}s.jpg")
        if not os.path.exists(img_p):
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-frames:v", "1", "-q:v", "3", "-vf", "scale=720:-1", "-update", "1", img_p],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
            )
        ocr_t = get_frame_ocr_cached(img_p)
        mode_hit = extract_onscreen_mode_or_boss(ocr_t, game_title=game_title)
        if mode_hit and mode_hit not in detected_modes:
            detected_modes.append(mode_hit)

    # Combine detected on-screen modes cleanly
    if detected_modes:
        if len(detected_modes) == 1:
            single = detected_modes[0]
            if "Showdown" not in single and "Battle" not in single and "Survival" not in single and "afk" in game_title.lower():
                return f"{single} Showdown"
            return single
        # Check if multiple Season Towers were climbed (e.g. Season Tower of Light Floor 68 & Season Tower of Eternity Floor 78)
        tower_hits = [ re.match(r"Season Tower of (\w+) Floor (\d+)", m) for m in detected_modes ]
        if all(tower_hits) and len(tower_hits) >= 2:
            t1, f1 = tower_hits[0].group(1), tower_hits[0].group(2)
            t2, f2 = tower_hits[1].group(1), tower_hits[1].group(2)
            if t1 != t2:
                return f"Season Tower of {t1} & {t2} (Floors {f1} & {f2})"
            return f"Season Tower of {t1} Floor {f1} & {f2} Showdown"
        # Check if multiple Phantimal Apex Stages were cleared (e.g. 76 & 119)
        apex_hits = [ re.match(r"Phantimal Apex Stage (\d+)", m) for m in detected_modes ]
        if all(apex_hits) and len(apex_hits) >= 2:
            return f"Phantimal Apex Stage {apex_hits[0].group(1)} & {apex_hits[-1].group(1)} Showdown"
        # Check if multiple Season Phantimal Stages were cleared (e.g. 454 & 456)
        phant_hits = [ re.match(r"Season Phantimal Stage (\d+)", m) for m in detected_modes ]
        if all(phant_hits) and len(phant_hits) >= 2:
            return f"Season Phantimal Stage {phant_hits[0].group(1)}-{phant_hits[-1].group(1)} Rush"
        # Otherwise combine top 2 distinct modes
        m1, m2 = detected_modes[0], detected_modes[1]
        m1_short = re.sub(r"\s+(?:Showdown|Battle|Survival)$", "", m1)
        m2_short = re.sub(r"\s+(?:Showdown|Battle|Survival)$", "", m2)
        combined = f"{m1_short} & {m2_short}"
        if len(combined) <= 48:
            return combined
        return m1

    # Fallback: if fallback_title is already a crisp, clean 3-7 word hook, keep it instead of clobbering with raw chapter prose
    clean_fb = _clean_short_moment_label(fallback_title)
    if clean_fb and 8 <= len(clean_fb) <= 44 and not any(
        bad in clean_fb.lower() for bad in ("part ", "combat encounter", "open-world highlight", "boss showdown")
    ):
        return clean_fb

    if parsed_chapters and check_timestamps:
        primary_ts = check_timestamps[0]
        nearest_ch = min(parsed_chapters, key=lambda x: abs(int(x[0]) - primary_ts))
        if abs(int(nearest_ch[0]) - primary_ts) <= 240:
            return _clean_short_moment_label(nearest_ch[1]) or clean_fb or fallback_title

    return clean_fb or fallback_title


def score_combat_frame(img_path):
    """
    Scores a frame's active combat & visual spectacle energy (0.0 to 100.0).
    Strictly rejects:
    - Dark indoor/fade frames (mean_b < 42) or bright white 'BATTLE ENDED' screens (mean_b > 170).
    - Pre-Battle ('Skip | Battle') and Post-Battle ('Tap to close') screens via bottom-HUD luminance.
    - Non-combat menus (Forge, Alchemy Workshop, Fabled Road, Season Handbook, Inventory, World Map) via Apple Vision OCR.
    """
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            gray = rgb.convert("L")
            stat_g = ImageStat.Stat(gray)
            mean_b = stat_g.mean[0]
            std_b = stat_g.stddev[0]

            # 1. Reject dark frames or bright white 'BATTLE ENDED' summary screens
            if mean_b < 42.0 or mean_b > 170.0:
                return 0.0

            # 2. Reject flat uniform screens ('Tap to continue' has std_b ~ 40.2)
            if std_b < 44.0:
                return 0.0

            # 3. For portrait mobile footage (AFK Journey), check bottom HUD strip (y = 85% to 98%)
            # and pre-battle card tray divider (y = 55% to 61%):
            if h > w:
                bot_85_98 = ImageStat.Stat(gray.crop((0, int(h * 0.85), w, int(h * 0.98)))).mean[0]
                if bot_85_98 > 104.0:
                    return 0.0
                bot_60_85 = ImageStat.Stat(gray.crop((0, int(h * 0.60), w, int(h * 0.85)))).mean[0]
                if bot_60_85 > 118.0:
                    return 0.0
                tray_divider = ImageStat.Stat(gray.crop((int(w * 0.15), int(h * 0.55), int(w * 0.85), int(h * 0.60)))).mean[0]
                if tray_divider > 155.0:
                    return 0.0

            # 4. Measure edge density in the central combat arena (y = 15% to 75%)
            arena_gray = gray.crop((int(w * 0.08), int(h * 0.15), int(w * 0.92), int(h * 0.75)))
            edges = arena_gray.filter(ImageFilter.FIND_EDGES)
            edge_mean = ImageStat.Stat(edges).mean[0]
            if edge_mean < 14.0:
                return 5.0

            # 5. Measure color vibrance (spell VFX & health bars)
            stat_rgb = ImageStat.Stat(rgb)
            r_m, g_m, b_m = stat_rgb.mean
            color_spread = max(r_m, g_m, b_m) - min(r_m, g_m, b_m)
            channel_std = sum(stat_rgb.stddev) / 3.0

            score = (std_b * 0.60) + (edge_mean * 1.25) + (color_spread * 0.40) + (channel_std * 0.35)

            # 6. Apple Vision Neural OCR verification: reject menus/death-screens & boost verified combat/killstreak banners
            ocr_txt = get_frame_ocr_cached(img_path).lower()
            if ocr_txt:
                if any(bad in ocr_txt for bad in NON_COMBAT_MENU_OCR_TERMS):
                    return 0.0
                if any(frenzy in ocr_txt for frenzy in KILLSTREAK_FRENZY_OCR_TERMS):
                    score += 32.0
                elif any(good in ocr_txt for good in ACTIVE_COMBAT_OCR_TERMS):
                    score += 18.0

            return round(min(100.0, score), 2)
    except Exception:
        return 0.0


def is_frame_valid(img_path):
    """Checks if frame has active combat detail and is not a menu/victory/loading screen."""
    return score_combat_frame(img_path) >= 35.0


def find_peak_action_entry_offset(
    video_path: str,
    approx_start_sec: int,
    duration_sec: float,
    search_span_sec: int = 16,
    target_dur: int = 24,
) -> tuple:
    """
    Locates the highest frame-to-frame motion impulse inside `[approx_start-4, approx_start+search_span]`
    so every rendered Short starts directly on peak visual action within seconds 0-2
    and lands tightly in the high-retention 18-30s range.
    """
    eff_dur_total = float(duration_sec or 0.0)
    clamped_dur = max(18, min(30, int(target_dur or 24)))
    safe_approx = max(0, int(approx_start_sec or 0))
    if eff_dur_total > clamped_dur + 4:
        safe_approx = min(safe_approx, int(eff_dur_total) - clamped_dur - 1)
    fallback = (safe_approx, min(int(eff_dur_total) if eff_dur_total > 0 else safe_approx + clamped_dur, safe_approx + clamped_dur))

    if not video_path or not os.path.exists(video_path) or eff_dur_total < clamped_dur + 6:
        return fallback
    try:
        import numpy as np
        lo = max(2, safe_approx - 4)
        hi = min(int(eff_dur_total) - clamped_dur - 2, safe_approx + max(6, int(search_span_sec)))
        if hi <= lo:
            return fallback
        prev_vec = None
        best_ts = safe_approx
        best_delta = -1.0
        n_bytes = 160 * 90
        for ts in range(lo, hi + 1, 2):
            res = subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error",
                    "-ss", str(ts), "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=160:90,format=gray",
                    "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
                ],
                capture_output=True,
                timeout=6,
            )
            raw = res.stdout or b""
            if len(raw) < n_bytes:
                continue
            vec = np.frombuffer(raw[:n_bytes], dtype=np.uint8).astype(np.float32)
            if prev_vec is not None:
                delta = float(np.mean(np.abs(vec - prev_vec)))
                if delta > best_delta:
                    best_delta = delta
                    best_ts = max(0, ts - 1)
            prev_vec = vec
        end_ts = min(int(eff_dur_total), best_ts + clamped_dur)
        if end_ts - best_ts < 18:
            best_ts = max(0, end_ts - 18)
        return int(best_ts), int(end_ts)
    except Exception:
        return fallback


def verify_and_refine_combat_window(video_path, candidate_sec, total_duration, window_len=18):
    """
    Verifies that [start_sec, start_sec + window_len] maintains active combat across
    its entire duration (start, middle, and end checkpoints) and never hits 'Skip | Battle',
    'BATTLE ENDED', or 'Tap to continue'.
    Scans backward and forward around candidate_sec (since x4 speed boss fights last ~22s)
    to lock onto the exact active battle window.
    """
    tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_ai_shorts")
    os.makedirs(tmp_dir, exist_ok=True)
    v_slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:28]

    offsets = [-20, -14, -7, 0, 7, -26, 14]
    best_start = max(15, min(int(total_duration - window_len - 5), int(candidate_sec)))
    best_window_score = -999.0

    for off in offsets:
        test_start = int(candidate_sec) + off
        if test_start < 10 or test_start + window_len > total_duration - 5:
            continue

        # Sample 3 checkpoints across the window: start (+1s), middle, and end (-2s)
        cp1 = test_start + 1
        cp2 = test_start + (window_len // 2)
        cp3 = test_start + max(3, window_len - 2)
        check_points = [cp1, cp2, cp3]
        cp_scores = []
        for cp in check_points:
            cp_img = os.path.join(tmp_dir, f"verify_{v_slug}_{cp}s.jpg")
            if not os.path.exists(cp_img):
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(cp), "-i", video_path, "-frames:v", "1", "-q:v", "4", "-vf", "scale=480:-1", "-update", "1", cp_img],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
                )
            sc = score_combat_frame(cp_img)
            cp_scores.append(sc)

        min_sc = min(cp_scores) if cp_scores else 0.0
        avg_sc = sum(cp_scores) / len(cp_scores) if cp_scores else 0.0
        zero_count = sum(1 for s in cp_scores if s < 25.0)

        # Heavily penalize any window where even 1 checkpoint hits a menu/victory screen (score < 25)
        window_score = avg_sc + (cp_scores[0] * 0.25) - (zero_count * 75.0)

        if window_score > best_window_score:
            best_window_score = window_score
            best_start = test_start

        if min_sc >= 50.0 and avg_sc >= 60.0:
            break

    return best_start, best_window_score


def extract_candidate_frames(video_path, num_samples=24, priority_timestamps=None):
    """Samples frames across the video and returns (duration, list of (timestamp_sec, temp_image_path, combat_score))."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        duration = float(res.stdout.strip())
    except Exception:
        duration = 600.0

    start_margin = min(45.0, duration * 0.05)
    end_margin = max(duration - 45.0, duration * 0.95)
    step = max(5.0, (end_margin - start_margin) / (num_samples + 1))

    tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_ai_shorts")
    os.makedirs(tmp_dir, exist_ok=True)
    v_slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:28]

    target_times = set(int(start_margin + i * step) for i in range(1, num_samples + 1))
    if priority_timestamps:
        for pt in priority_timestamps:
            for delta in (-16, 0, 14):
                cand_t = int(pt) + delta
                if 12 <= cand_t <= duration - 40:
                    target_times.add(cand_t)

    samples = []
    for t in sorted(target_times)[:36]:
        out_img = os.path.join(tmp_dir, f"sample_{v_slug}_{t}s.jpg")
        extract_cmd = [
            "ffmpeg", "-y",
            "-ss", str(t),
            "-i", video_path,
            "-frames:v", "1",
            "-q:v", "3",
            "-vf", "scale=720:-1",
            "-update", "1",
            out_img
        ]
        subprocess.run(extract_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        if os.path.exists(out_img) and os.path.getsize(out_img) > 1000:
            c_score = score_combat_frame(out_img)
            if c_score >= 30.0:
                samples.append((t, out_img, c_score))

    return duration, samples


def _clean_short_moment_label(raw: str) -> str:
    """Normalizes a chapter or AI moment title into a punchy <= 44-char Short hook (no 'Jason: Discussing...' prose)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^\[[^\]]+\]:?\s*", "", s).strip()
    s = re.sub(
        r"^(?:Jason\s*(?:&\s*Companion|and\s*Lucia|and\s*Companion)?|Main\s*Characters|Player\s*Character|(?:Male|Female)\s*Character(?:'s)?|Character(?:'s)?)\s*[-:]\s*",
        "",
        s,
        flags=re.I,
    ).strip()
    s = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", s)
    s = s.replace("<", "").replace(">", "")
    # Convert gerund sentence clauses into tighter hook labels when overly long
    if len(s) > 44 and " - " in s:
        lhs, rhs = [p.strip() for p in s.split(" - ", 1)]
        if len(lhs) >= 12 and lhs.lower() not in ("world event", "story mission", "side activity", "exploration", "open world drive"):
            s = lhs
        else:
            s = rhs
    if len(s) > 44:
        s = s[:44].rsplit(" ", 1)[0].rstrip(" -:,;&")
    for _ in range(2):
        s = re.sub(
            r"\s+\b(?:from|into|over|by|about|as|while|on|in|at|to|of|for|with|and|or|the|a|an|near|through|under|during)$",
            "",
            s,
            flags=re.I,
        ).strip()
    return s.strip(" -:,;")


def _parse_chapter_entry(ch):
    """Parses a dict or string chapter like '00:07:17 - Elite Challenge: MarshToad - Battle' into (sec, clean_title)."""
    if isinstance(ch, dict):
        return ch.get("timestamp_sec"), _clean_short_moment_label(str(ch.get("title", "")).strip())
    s = str(ch).strip()
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?\s*-\s*(.+)$", s)
    if not m:
        return None, _clean_short_moment_label(s)
    if m.group(3) is not None:
        sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    else:
        sec = int(m.group(1)) * 60 + int(m.group(2))
    rest = re.sub(r"^\[[^\]]+\]:?\s*", "", m.group(4).strip()).strip()
    parts = [p.strip() for p in rest.split(" - ") if p.strip()]
    core = parts[0] if parts else rest
    if ":" in core:
        prefix, after = core.split(":", 1)
        after = after.strip()
        if after.lower() in ["elite challenge", "battle mode", "main story", "tower progress", "season event"] and len(parts) > 1:
            core = parts[1].strip()
        elif prefix.strip().lower() in ("jason", "lucia", "main characters", "player character", "story mission", "world event", "side activity", "exploration", "open world drive", "safehouse life", "gear & customizing"):
            core = after
        else:
            core = after
    if core.lower() in ("jason", "jason & companion", "main characters", "player character", "npc encounter") and len(parts) > 1:
        core = parts[1].strip()
    core = re.sub(r"^(?:Battling|Clearing|Fighting)\s+", "", core, flags=re.I).strip()
    if len(parts) > 1 and len(core) < 18 and "battle" not in core.lower() and "stage" not in core.lower():
        sub = re.sub(r"^(?:Battling|Clearing|Fighting)\s+", "", parts[1], flags=re.I).strip()
        if not any(g in sub.lower() for g in ["auto battling", "loading", "no specific", "next battle", "elite challenge battle"]):
            core = f"{core}: {sub}"
    return sec, _clean_short_moment_label(core)


def discover_best_short_moment(video_path, game_title, part_num, chapters=None):
    """
    Uses Gemini 2.5 Flash + Combat Continuity Verification to discover the optimal Shorts highlight.
    Automatically builds a 2-Clip Action Montage (`segments`) when 2 distinct high-intensity
    boss/combat moments are present in the episode.
    """
    api_key = load_gemini_key()

    priority_ts = []
    action_chapters = []
    parsed_chapters = []
    high_action_keywords = [
        "boss", "elite", "marshtoad", "talking root", "king croaker", "novik",
        "doomscourge", "harvester", "desolate", "corrupt", "showdown", "trial",
        "spire", "tower", "arena", "primal", "phantimal", "combat", "battle",
        "clash", "fight", "challenge", "climax", "escape", "hunt", "griffin",
        "titan reaver", "glyphshade", "undead giant", "snow stomper", "ironhoof",
        "ironwall", "supreme arena", "battle drills", "labyrinth", "jura tempest",
        "exfil", "stronghold", "bunker", "raid", "breach", "sabotage", "killstreak",
        "hardpoint", "domination", "drop zone", "kill confirmed", "ambush", "general kang",
        "chase", "police", "shootout", "robbery", "heist", "world event", "seaplane",
        "speedboat", "brawl", "commotion", "crash", "storm", "tiger", "gator",
        "unique car", "rare car", "supercar", "custom car", "muscle car", "drift", "stunt",
        "unique weapon", "rare weapon", "gunshop", "gang hideout", "hideout", "cartel",
        "turf war", "compound", "funny death", "wasted", "ragdoll", "easter egg", "secret location"
    ]
    ignore_keywords = [
        "loading", "no specific", "upgrade the", "lumbermill", "refinery",
        "requests", "affinity", "reward", "results", "statistics", "defeated at",
        "operator team presentation", "team presentation", "loadout", "menu",
        "killcam", "scoreboard", "lobby", "prestige menu", "daily routine",
        "homestead", "magic charm", "alchemy", "kitchen", "forge", "mill",
        "gas station", "vehicle refuel", "tactical relocation", "initial deployment",
        "infiltration", "match start", "episode intro", "end screen", "[outro]",
        "browsing social media", "scrolling through", "reading comments",
        "viewing comments", "checking navigation", "world map", "wardrobe",
        "fridge", "discussing rental", "settings & setup", "radio selection",
        "preparing for sleep", "urinal"
    ]

    if chapters:
        for ch in chapters:
            sec, clean_title = _parse_chapter_entry(ch)
            raw_lower = str(ch).lower()
            if any(ik in raw_lower for ik in ignore_keywords):
                continue
            if sec is not None and sec < 22:
                continue
            if sec is not None and clean_title:
                parsed_chapters.append((sec, clean_title))
                if any(kw in raw_lower for kw in high_action_keywords):
                    priority_ts.append(int(sec))
                    action_chapters.append((int(sec), clean_title))

    default_short_lbl = "Open-World Highlight" if ("grand theft auto" in (game_title or "").lower() or "gta" in (game_title or "").lower()) else f"Part {part_num} Boss Showdown"
    hook_fallback_title = action_chapters[0][1] if action_chapters else (parsed_chapters[0][1] if parsed_chapters else default_short_lbl)
    if len(action_chapters) >= 2 and action_chapters[0][1].lower() != action_chapters[1][1].lower():
        combined_t = f"{action_chapters[0][1]} & {action_chapters[1][1]}"
        if len(combined_t) <= 38:
            hook_fallback_title = combined_t

    duration, samples = extract_candidate_frames(video_path, num_samples=22, priority_timestamps=priority_ts)

    # Sort samples by combat score to know the highest-energy timestamps on disk
    top_scored_samples = sorted(samples, key=lambda x: x[2], reverse=True)

    def _align_cold_open_frame0(cand_start, seg_len):
        """
        Refines `cand_start` within [cand_start, cand_start + 2s] so Frame 0.0s opens
        at maximum visual particle/combat spectacle while keeping the segment tail inside combat.
        """
        tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_ai_shorts")
        os.makedirs(tmp_dir, exist_ok=True)
        v_slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:28]
        best_s = cand_start
        best_f0 = -1.0
        for shift in (0, 1, 2):
            ts_test = cand_start + shift
            if ts_test + seg_len > duration - 4:
                continue
            f0_img = os.path.join(tmp_dir, f"verify_{v_slug}_{ts_test}s.jpg")
            if not os.path.exists(f0_img):
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(ts_test), "-i", video_path, "-frames:v", "1", "-q:v", "4", "-vf", "scale=480:-1", "-update", "1", f0_img],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
                )
            sc0 = score_combat_frame(f0_img)
            if sc0 > best_f0 and sc0 >= 40.0:
                # Verify tail frame still active
                tail_ts = ts_test + seg_len - 2
                tail_img = os.path.join(tmp_dir, f"verify_{v_slug}_{tail_ts}s.jpg")
                if not os.path.exists(tail_img):
                    subprocess.run(
                        ["ffmpeg", "-y", "-ss", str(tail_ts), "-i", video_path, "-frames:v", "1", "-q:v", "4", "-vf", "scale=480:-1", "-update", "1", tail_img],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8
                    )
                if score_combat_frame(tail_img) >= 35.0:
                    best_f0 = sc0
                    best_s = ts_test
        return best_s

    def _build_montage_or_single(primary_sec, m_title, crop_focus="center"):
        # Verify primary active combat window
        refined_s1, score1 = verify_and_refine_combat_window(video_path, primary_sec, duration, window_len=18)
        if score1 < 20.0 and top_scored_samples:
            refined_s1, score1 = verify_and_refine_combat_window(video_path, top_scored_samples[0][0], duration, window_len=18)

        # Render each Short as a single continuous 35-second combat highlight so the visual mode/boss/stage
        # from 0s to 35s is 100% unified and never jumps across unrelated modes mid-clip
        # (render_multiple_ai_discovered_shorts extracts additional independent Shorts from the remaining peaks).
        refined_35, _ = verify_and_refine_combat_window(video_path, refined_s1, duration, window_len=35)
        refined_35 = _align_cold_open_frame0(refined_35, 35)
        verified_title = synthesize_verified_clip_title(
            video_path, (refined_35, refined_35 + 35), game_title, parsed_chapters=parsed_chapters, fallback_title=m_title
        )
        return {
            "start_sec": refined_35,
            "end_sec": refined_35 + 35,
            "duration": 35,
            "segments": None,
            "moment_title": verified_title,
            "suggested_hook": f"INTENSE {verified_title.upper()[:24]}!",
            "crop_focus": crop_focus
        }

    if not samples:
        start_cand = priority_ts[0] if priority_ts else 120
        return _build_montage_or_single(start_cand, hook_fallback_title)

    if not api_key:
        start_cand = priority_ts[0] if priority_ts else top_scored_samples[0][0]
        return _build_montage_or_single(start_cand, hook_fallback_title)

    chapter_context_str = ""
    if parsed_chapters:
        ch_lines = [f"  - {sec}s: {ct}" for sec, ct in parsed_chapters[:12]]
        chapter_context_str = "\nKNOWN IN-GAME CHAPTERS / BOSSES IN THIS EPISODE:\n" + "\n".join(ch_lines) + "\n"

    prompt_text = (
        f"You are the Master Editor and Retention Strategist for @thesilentgamearchive, a premier 4K gaming archive.\n"
        f"Analyze these {len(samples)} gameplay frames from '{game_title}' Part {part_num}.\n"
        f"{chapter_context_str}"
        f"Identify the SINGLE BEST 35-second combat, killstreak/frenzy, or boss highlight for a viral vertical YouTube Short & TikTok (1080x1920).\n\n"
        f"MANDATORY RETENTION CRITERIA:\n"
        f"1. COLD OPEN ON FRAME 0: The clip MUST start directly in the heat of active combat, a multi-kill / killstreak frenzy tear, boss encounter, or explosive team fight.\n"
        f"2. KILLSTREAK & FRENZY PRIORITY (FPS / MULTIPLAYER): If this is Call of Duty / FPS gameplay, strongly prioritize moments where the player is on a killstreak, frenzy tear, multi-kill push, or calling in high-tier streaks (Chopper Gunner, VTOL, Overwatch Helo, Merciless/Frenzy medals).\n"
        f"3. STRICT NEGATIVE CRITERIA (DO NOT SELECT):\n"
        f"   - NEVER select death screens, killcams ('Killed By', 'Watch Killcam'), respawn timers, lobby menus, or stretches where the player is getting eliminated.\n"
        f"   - NEVER select 'Tap to continue', victory/reward screens, loading screens, or dialogue boxes.\n"
        f"   - NEVER select homestead building upgrades, menus, or walking across empty terrain.\n"
        f"4. SPECIFIC IN-GAME NAMING: 'moment_title' MUST include the specific killstreak/mode, boss name, challenge name, or quest name (e.g., 'Frenzy Killstreak Tear on Hardpoint', 'MarshToad Elite Boss Showdown'). NEVER output generic titles.\n"
        f"5. ZERO FORBIDDEN TERMS: 0% occurrences of 'walkthrough'.\n\n"
        f"Respond STRICTLY with a valid JSON object matching this schema:\n"
        f"{{\n"
        f'  "selected_sample_time": <integer timestamp from candidate frames with the most intense active combat>,\n'
        f'  "start_sec": <integer start timestamp where combat is ALREADY actively happening>,\n'
        f'  "end_sec": <integer end timestamp 35 seconds after start_sec>,\n'
        f'  "moment_title": "<3-6 word specific boss/killstreak/quest high-CTR title, zero forbidden terms>",\n'
        f'  "crop_focus": "center"\n'
        f"}}"
    )

    parts = [{"text": prompt_text}]
    for t, img_path, c_score in samples[:24]:
        try:
            with open(img_path, "rb") as f:
                b64_data = base64.b64encode(f.read()).decode("utf-8")
            parts.append({"text": f"Candidate Frame at timestamp {t}s (Combat Energy Score: {c_score}/100):"})
            parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": b64_data
                }
            })
        except Exception:
            pass

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json"
        }
    }

    from gemini_cost_guard import GeminiBudgetExceeded, guarded_rest_generate_content
    models_to_try = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"]
    for attempt_idx, model_name in enumerate(models_to_try):
        try:
            resp_data = guarded_rest_generate_content(
                api_key,
                model_name,
                payload,
                task="shorts_combat_pick",
                thinking_budget=0,
                max_output_tokens=300,
                timeout=40,
            )
            text = resp_data["candidates"][0]["content"]["parts"][0]["text"]
            res_json = json.loads(text)

            start_sec = int(res_json.get("start_sec", top_scored_samples[0][0]))
            m_title = str(res_json.get("moment_title", "")).strip()
            generic_phrases = ["epic boss takedown", "heroic battle victory", "gameplay", "action climax", "epic tower battle victory"]
            if not m_title or any(gp in m_title.lower() for gp in generic_phrases):
                m_title = hook_fallback_title

            result = _build_montage_or_single(start_sec, m_title, crop_focus=res_json.get("crop_focus", "center"))
            print(f"✨ [AI SHORTS DISCOVERY v3.0] Verified Combat Highlight: '{result['moment_title']}' (start={result['start_sec']}s, segments={result.get('segments')})")
            return result
        except GeminiBudgetExceeded:
            break
        except Exception:
            time.sleep(1.5 * (attempt_idx + 1))

    best_fallback_sec = priority_ts[0] if priority_ts else top_scored_samples[0][0]
    result = _build_montage_or_single(best_fallback_sec, hook_fallback_title)
    print(f"✨ [AI SHORTS DISCOVERY v3.0] Chapter/Combat Verified Highlight: '{result['moment_title']}' (start={result['start_sec']}s, segments={result.get('segments')})")
    return result


def _quarantine_failed_short(short_path: str, issues: list):
    """Moves a failed-gate rendered Short safely into `quarantine/failed_shorts/`."""
    if not short_path or not os.path.exists(short_path):
        return
    try:
        import shutil
        qdir = os.path.join(BASE_DIR, "quarantine", "failed_shorts")
        os.makedirs(qdir, exist_ok=True)
        dst = os.path.join(qdir, os.path.basename(short_path))
        shutil.move(short_path, dst)
        print(f"🛑 [SHORT GATEKEEPER] Quarantined {os.path.basename(short_path)} -> {dst} (issues={issues})")
    except Exception:
        pass


def render_ai_discovered_short(video_path, game_title, part_num, output_dir=None, custom_hook=None, quality_badge=None, chapters=None):
    """
    Combines AI combat discovery & window continuity verification with hardware-accelerated
    1080x1920 60FPS full-bleed rendering and EBU R128 audio normalization.
    """
    if output_dir is None:
        output_dir = os.path.join(BASE_DIR, "social_media_packages", "shorts")
    os.makedirs(output_dir, exist_ok=True)

    moment = discover_best_short_moment(video_path, game_title, part_num, chapters=chapters)
    start_s = moment["start_sec"]
    end_s = moment["end_sec"]
    segments = moment.get("segments")

    from shorts_renderer import render_vertical_short
    output_path = render_vertical_short(
        video_path=video_path,
        start_sec=start_s,
        end_sec=end_s,
        game_title=game_title,
        part_num=part_num,
        output_dir=output_dir,
        mode="auto",
        custom_hook=custom_hook or moment.get("moment_title"),
        quality_badge=quality_badge,
        crop_focus=moment.get("crop_focus", "center"),
        segments=segments
    )

    if output_path and os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
        # Ensure Copyright Music Shield on GTA VI Shorts (either run shield if source wasn't shielded, or stamp verified tag)
        try:
            from copyright_music_shield import requires_copyright_music_shield, strip_copyrighted_music_from_video, SHIELD_COMMENT_TAG
            if requires_copyright_music_shield(game_title, video_path):
                from audio_mastering import _probe_container_metadata
                src_cmt = _probe_container_metadata(video_path).get("comment") or ""
                src_shielded = (SHIELD_COMMENT_TAG in src_cmt)
                if not src_shielded:
                    strip_copyrighted_music_from_video(output_path, game_title=game_title, in_place=True, force=True)
                else:
                    tmp_tag = output_path + ".tag.mp4"
                    rc_t = subprocess.run(
                        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", output_path, "-c", "copy", "-metadata", f"comment={SHIELD_COMMENT_TAG}+short", "-movflags", "+faststart", tmp_tag]
                    )
                    if rc_t.returncode == 0 and os.path.exists(tmp_tag) and os.path.getsize(tmp_tag) > 10000:
                        os.replace(tmp_tag, output_path)
        except Exception as sh_s_err:
            print(f"[SHORT SHIELD NOTE] {sh_s_err}")

        # Post-Render Ground-Truth OCR Lock: inspect the rendered Short .mp4 itself at 2s, 10s, 20s, 30s
        post_verified_title = synthesize_verified_clip_title(
            output_path, (0, 34), game_title, parsed_chapters=None, fallback_title=moment["moment_title"]
        )
        if post_verified_title and post_verified_title != moment["moment_title"]:
            print(f"🔒 [POST-RENDER OCR LOCK] Updated Short title '{moment['moment_title']}' -> '{post_verified_title}' to match rendered frames!")
            moment["moment_title"] = post_verified_title
        from shorts_renderer import verify_rendered_short_integrity
        s_chk = verify_rendered_short_integrity(
            output_path,
            title=moment["moment_title"],
            game_title=game_title,
            check_ocr=True,
            check_blur_bars=True,
        )
        if not s_chk.get("passed"):
            _quarantine_failed_short(output_path, s_chk.get("issues", []))
            return None
        sz_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"✅ [SUCCESS] AI Short v4.0 created: {output_path} ({sz_mb:.2f} MB) | Verified Title: '{moment['moment_title']}'")
        moment["output_file"] = output_path
        return moment
    else:
        print("❌ [ERROR] Could not render short file.")
        return None


SHORT_FILLER_IGNORE_KEYWORDS = (
    "loading", "no specific", "upgrade the", "lumbermill", "refinery",
    "requests", "affinity", "reward", "results", "statistics", "defeated at",
    "operator team presentation", "team presentation", "loadout", "menu",
    "killcam", "scoreboard", "lobby", "prestige menu", "daily routine",
    "homestead", "magic charm", "alchemy", "kitchen", "forge", "mill",
    "gas station", "vehicle refuel", "tactical relocation", "initial deployment",
    "infiltration", "match start", "episode intro", "end screen", "[outro]",
    "browsing social media", "scrolling through", "reading comments",
    "viewing comments", "checking navigation", "world map", "wardrobe",
    "fridge", "discussing rental", "settings & setup", "radio selection",
    "preparing for sleep", "urinal",
    "waterfront relaxation", "watching the water", "coastal neighborhood",
    "yard sale", "conversing with neighbor", "neighbor's request",
    "copper wire", "radio show", "news broadcast", "news report",
    "cheaper police", "sitting on", "idle", "waiting around",
    "walking outside", "strolling", "window shopping", "driving casually",
    "parking", "phone call recap", "ambiance", "ambience",
    "summoning personal vehicle", "water cooler", "intermission",
    "checking map", "auto shop locations",
)

DYNAMIC_SHORT_CATEGORIES = (
    "combat",
    "chase",
    "boss",
    "unique_car",
    "unique_weapon",
    "gang_hideout",
    "funny_death",
    "funny_npc",
    "secret_easter_egg",
    "world_event",
    "story_twist",
    "side_activity",
)


def _probe_video_duration_sec(video_path: str) -> float:
    if not video_path or not os.path.exists(video_path):
        return 0.0
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            capture_output=True, text=True, timeout=15,
        )
        return float(res.stdout.strip())
    except Exception:
        return 600.0


def _parse_valid_chapters(chapters):
    parsed = []
    for ch in (chapters or []):
        sec, clean_t = _parse_chapter_entry(ch)
        raw_l = str(ch).lower()
        if any(ik in raw_l for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            continue
        if sec is not None and sec >= 20 and clean_t:
            raw_clean = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", str(ch.get("title", ch) if isinstance(ch, dict) else ch)).strip()
            parsed.append((int(sec), clean_t, raw_clean))
    return parsed


def _check_noncombat_liveness(video_path: str, start_sec: int, duration: float, min_score: float = 32.0) -> bool:
    """Rejects dark/loading/menu/static screens across all 3 checkpoints (+2s, +16s, +30s)."""
    tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_ai_shorts")
    os.makedirs(tmp_dir, exist_ok=True)
    v_slug = re.sub(r"[^a-zA-Z0-9]", "_", os.path.basename(video_path))[:28]
    scores = []
    for off in (2, 16, 30):
        ts = min(int(max(1, duration - 3)), int(start_sec) + off)
        cp_img = os.path.join(tmp_dir, f"live_{v_slug}_{ts}s.jpg")
        if not os.path.exists(cp_img):
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-frames:v", "1", "-q:v", "4", "-vf", "scale=480:-1", "-update", "1", cp_img],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        if os.path.exists(cp_img):
            try:
                with Image.open(cp_img) as im:
                    gray = im.convert("L")
                    st = ImageStat.Stat(gray)
                    mean_b, std_b = st.mean[0], st.stddev[0]
                    if mean_b < 32.0 or mean_b > 190.0 or std_b < 36.0:
                        scores.append(0.0)
                        continue
                sc = score_combat_frame(cp_img)
                ocr_l = get_frame_ocr_cached(cp_img).lower()
                if any(bad in ocr_l for bad in NON_COMBAT_MENU_OCR_TERMS):
                    scores.append(0.0)
                    continue
                scores.append(max(sc, std_b * 0.55) if sc > 0.0 else std_b * 0.50)
            except Exception:
                scores.append(0.0)
    return len(scores) == 3 and min(scores) >= 22.0 and (sum(scores) / len(scores)) >= min_score


def discover_dynamic_short_candidates(
    video_path,
    game_title,
    part_num,
    duration,
    chapters=None,
    max_ceiling=None,
):
    """
    AI Viral Shorts Producer (v5.1 — Uncapped, Strict Scroll-Stopper Quality Gate):
    Dynamically inspects timestamped episode chapters to select ONLY true 8+/10 scroll-stopper
    moments (NO minimum, NO hard cap unless explicitly requested — slow/chill episodes return 0-1,
    packed episodes return every genuinely standout scene >= 120s apart).
    """
    cap_limit = max(1, int(max_ceiling)) if (max_ceiling is not None and int(max_ceiling) > 0) else None
    valid_chapters = _parse_valid_chapters(chapters)
    api_key = load_gemini_key()
    if len(valid_chapters) < 2 or not api_key or float(duration or 0) < 120:
        return []

    ch_lines = [f"  - {sec}s: {raw_c[:110]}" for sec, _, raw_c in valid_chapters[:50]]
    grounded_hints_str = ""
    try:
        from grounded_entity_extractor import extract_grounded_episode_entities, format_grounded_shorts_hints
        grounded_ents = extract_grounded_episode_entities(chapters=chapters, game_title=game_title, use_llm=False)
        grounded_hints_str = format_grounded_shorts_hints(grounded_ents)
    except Exception:
        grounded_hints_str = ""
    cap_clause = f"up to {cap_limit}" if cap_limit is not None else "NO minimum and NO maximum count"
    prompt_text = (
        f"You are the ruthless Lead Shorts Producer for @thesilentgamearchive, a premier 4K/1440p gaming channel.\n"
        f"Episode: '{game_title}' Part {part_num} (Duration: {int(duration)}s = {duration / 60.0:.1f} min).\n\n"
        f"TIMESTAMPED EPISODE CHAPTERS:\n" + "\n".join(ch_lines) + "\n\n"
        + grounded_hints_str +
        f"TASK: Select ALL genuinely viral, standalone 18–30 second YouTube Shorts moments ({cap_clause}).\n"
        f"CRITICAL QUALITY BAR — NEVER PUMP FILLER FOR VOLUME:\n"
        f"- Return ONLY scenes that open IMMEDIATELY mid-action in seconds 0–2 (ZERO slow lead-in or routine walking) and stop a cold viewer scrolling YouTube Shorts/TikTok.\n"
        f"- If this episode is slow/chill and only has 0-1 true scroll-stopper moments, return ONLY 0-1.\n"
        f"- If an episode is genuinely loaded with 7, 8, or more distinct 8+/10 viral moments, return ALL of them.\n"
        f"- STRICT RUBRIC (1-10):\n"
        f"  * 9-10: Jaw-dropping viral scroll-stopper (major shootout/heist climax, insane police escape, gang hideout raid/compound clearout, rare/unique car stunt/theft, unique/legendary weapon showcase or execution, hilarious single-player open-world ragdoll/instant-karma death, hidden easter egg discovery, boss takedown, wild unhinged NPC chaos).\n"
        f"  * 8: Strong standalone 18–30s highlight that hooks a cold viewer in seconds 0–2 with curiosity or shock and drives clicks to the full episode.\n"
        f"  * 1-7: Ordinary gameplay, casual errands, normal conversations, routine driving, multiplayer killcam/respawn screens, walking around, shopping/barber/wardrobe/workout/social-media browsing/menu screens — STRICTLY REJECT (DO NOT INCLUDE).\n"
        f"- CATEGORY TARGETS: Use 'unique_car' for rare/exotic/custom vehicle finds, steals, or stunts; 'unique_weapon' for rare/custom weapons & gunplay; 'gang_hideout' for cartel/gang compound raids; 'funny_death' for hilarious open-world wipeouts/ragdoll fails/instant-karma moments (distinct from FPS multiplayer killcams); 'secret_easter_egg' for hidden spots/easter eggs; 'funny_npc' for weird unhinged NPC chaos.\n"
        f"- Every selected clip MUST start at least 120 seconds apart from every other selected clip and satisfy 20 <= start_sec <= {max(25, int(duration) - 32)}.\n"
        f"- Categories allowed: {', '.join(DYNAMIC_SHORT_CATEGORIES)}.\n"
        f"- Titles MUST be punchy (<= 44 chars), omit the game name prefix, contain ZERO generic filler ('Gameplay', 'Boss Showdown'), and ZERO occurrences of 'walkthrough'.\n"
        f"- Include a concise non-empty `hook_reason` explaining why a cold viewer will NOT swipe away in the first 2 seconds.\n\n"
        f"Respond STRICTLY with a valid JSON object:\n"
        f'{{"moments": [{{"start_sec": 120, "moment_title": "Punchy Specific Hook", "viral_score": 9, "category": "chase", "crop_focus": "center", "hook_reason": "Sudden police pit maneuver mid-intersection explosion"}}]}}'
    )

    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    from gemini_cost_guard import GeminiBudgetExceeded, guarded_rest_generate_content
    raw_moments = None
    for idx_m, model_name in enumerate(("gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview")):
        try:
            resp_data = guarded_rest_generate_content(
                api_key,
                model_name,
                payload,
                task="shorts_dynamic_pick",
                thinking_budget=0,
                max_output_tokens=1024,
                timeout=35,
            )
            txt = resp_data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(txt)
            raw_moments = parsed.get("moments") if isinstance(parsed, dict) else parsed
            if isinstance(raw_moments, list):
                break
        except GeminiBudgetExceeded:
            break
        except Exception:
            time.sleep(1.0 * (idx_m + 1))

    if not isinstance(raw_moments, list):
        return []

    generic_bad = (
        "epic boss takedown", "heroic battle victory", "gameplay", "action climax",
        "open-world highlight", "combat encounter", "epic tower battle victory",
    )
    filtered = []
    for item in raw_moments:
        if not isinstance(item, dict):
            continue
        try:
            st = int(float(item.get("start_sec", -1)))
            vscore = int(float(item.get("viral_score", 0)))
        except Exception:
            continue
        if vscore < 8 or st < 20 or st > int(duration) - 42:
            continue
        hook_reason = str(item.get("hook_reason") or "").strip()
        if not hook_reason:
            continue
        raw_title = str(item.get("moment_title") or "").strip()
        if any(bad in raw_title.lower() for bad in ("walkthrough", "walk-through", "walkthru")):
            continue
        raw_title = re.sub(r"^(?:GTA\s*(?:VI|6)|Grand\s+Theft\s+Auto\s*(?:VI|6)?)\s*[:\-–]\s*", "", raw_title, flags=re.I).strip()
        title = _clean_short_moment_label(raw_title)
        if not title or len(title) < 6 or any(gp == title.lower() or gp in title.lower() for gp in generic_bad):
            continue
        cat = str(item.get("category") or "world_event").strip().lower()
        if cat not in DYNAMIC_SHORT_CATEGORIES:
            cat = "world_event"
        cf = str(item.get("crop_focus") or "center").strip().lower()
        if cf not in ("center", "left", "right"):
            cf = "center"
        filtered.append({
            "start_sec": st,
            "moment_title": title[:44],
            "viral_score": vscore,
            "category": cat,
            "crop_focus": cf,
            "hook_reason": hook_reason[:160],
        })

    # Keep highest viral_score first while enforcing >= 120s separation (NO numeric truncation when cap_limit is None)
    filtered.sort(key=lambda x: (-x["viral_score"], x["start_sec"]))
    accepted = []
    for cand in filtered:
        if any(abs(cand["start_sec"] - a["start_sec"]) < 120 for a in accepted):
            continue
        accepted.append(cand)
        if cap_limit is not None and len(accepted) >= cap_limit:
            break
    return accepted


def _is_window_static_camera(video_path: str, start_sec: int, dur_sec: int = 35) -> bool:
    """
    Detects static/AFK camera windows by sampling 3 grayscale 160x68 frames across
    [start+2s, start+dur//2, start+dur-3s], normalizing to zero-mean/unit-std
    (brightness-invariant across water/cloud shifts), and returning True when both
    consecutive Pearson correlations are >= 0.78. Fails open (False) on probe error.
    """
    if not video_path or not os.path.exists(video_path):
        return False
    try:
        import numpy as np
        d_i = max(12, int(dur_sec))
        st_i = max(0, int(start_sec))
        ts_list = [st_i + 2, st_i + max(4, d_i // 2), st_i + max(8, d_i - 3)]
        vecs = []
        n_bytes = 160 * 68
        for ts in ts_list:
            res = subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error",
                    "-ss", str(ts), "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=160:68,format=gray",
                    "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
                ],
                capture_output=True,
                timeout=8,
            )
            if res.returncode != 0 or len(res.stdout) < n_bytes:
                return False
            arr = np.frombuffer(res.stdout[:n_bytes], dtype=np.uint8).astype(np.float32)
            std = float(arr.std())
            vecs.append((arr - float(arr.mean())) / std if std >= 1e-3 else arr * 0.0)
        if len(vecs) < 3:
            return False
        r1 = float(np.dot(vecs[0], vecs[1]) / len(vecs[0]))
        r2 = float(np.dot(vecs[1], vecs[2]) / len(vecs[1]))
        return r1 >= 0.78 and r2 >= 0.78
    except Exception:
        return False


def _apply_short_shield_and_ocr_lock(
    out_path: str,
    source_video_path: str,
    game_title: str,
    ref_start: int,
    fallback_title: str,
    parsed_chapters=None,
) -> str:
    """Applies mandatory v3 music shield (or verified tag inheritance) and post-render OCR title lock."""
    try:
        from copyright_music_shield import SHIELD_COMMENT_TAG, requires_copyright_music_shield, strip_copyrighted_music_from_video
        if requires_copyright_music_shield(game_title, source_video_path):
            from audio_mastering import _probe_container_metadata
            src_cmt = _probe_container_metadata(source_video_path).get("comment") or ""
            if SHIELD_COMMENT_TAG not in src_cmt:
                strip_copyrighted_music_from_video(out_path, game_title=game_title, in_place=True, force=True)
            else:
                tmp_tag = out_path + ".tag.mp4"
                rc_t = subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", out_path, "-c", "copy", "-metadata", f"comment={SHIELD_COMMENT_TAG}+short", "-movflags", "+faststart", tmp_tag]
                )
                if rc_t.returncode == 0 and os.path.exists(tmp_tag) and os.path.getsize(tmp_tag) > 10000:
                    os.replace(tmp_tag, out_path)
    except Exception as sh_err:
        print(f"[SHORT SHIELD NOTE] {sh_err}")

    post_t = synthesize_verified_clip_title(
        out_path, (0, 34), game_title, parsed_chapters=parsed_chapters, fallback_title=fallback_title
    )
    return _clean_short_moment_label(post_t or fallback_title) or fallback_title


def render_multiple_ai_discovered_shorts(
    video_path,
    game_title,
    part_num,
    output_dir=None,
    quality_badge=None,
    chapters=None,
    max_shorts=None,
):
    """
    Uncapped, Zero-Filler Multi-Short Yield Engine (v6.0):
    Never forces filler Shorts onto chill/static recordings.
    - Multi-chapter episodes (>= 2 valid chapters): queries `discover_dynamic_short_candidates` FIRST
      (strict `viral_score >= 8` + non-empty `hook_reason`), optionally adds at most 1 non-AI peak
      if `score >= 68.0` and non-filler, and rejects any static/AFK window via `_is_window_static_camera`.
      Returns `[]` cleanly when 0 moments pass.
    - Unchaptered/single-chapter videos (< 2 valid chapters): requires `score >= 52.0` AND
      `_is_window_static_camera == False`; otherwise returns `[]`.
    """
    if output_dir is None:
        output_dir = os.path.join(BASE_DIR, "social_media_packages", "shorts")
    os.makedirs(output_dir, exist_ok=True)

    duration_probe = _probe_video_duration_sec(video_path)
    hard_cap = max(1, int(max_shorts)) if (max_shorts is not None and int(max_shorts) > 0) else None

    parsed_ch_full = _parse_valid_chapters(chapters)
    parsed_chapters = [(sec, ct) for sec, ct, _ in parsed_ch_full]
    raw_chapter_pairs = []
    for ch in (chapters or []):
        sec_r, _ = _parse_chapter_entry(ch)
        if sec_r is not None:
            raw_chapter_pairs.append((int(sec_r), str(ch).lower()))

    from shorts_renderer import render_vertical_short

    # Branch A: Unchaptered / minimal-chapter recordings — strict visual & static-camera gate (no mandatory filler)
    if len(parsed_ch_full) < 2:
        moment = discover_best_short_moment(video_path, game_title, part_num, chapters=chapters)
        if not moment:
            return []
        st_s = int(float(moment.get("start_sec", 0) or 0))
        st_s, en_s = find_peak_action_entry_offset(video_path, st_s, duration_probe, target_dur=24)
        dur_chk = max(18, min(30, en_s - st_s))
        if _is_window_static_camera(video_path, st_s, dur_chk):
            print(f"⏸️ [ZERO-FILLER SHORTS GATE] Rejected static-camera window @ {st_s}s for {game_title} Part {part_num}; 0 Shorts generated.")
            return []
        _, v_score = verify_and_refine_combat_window(video_path, st_s, duration_probe, window_len=dur_chk)
        if v_score < 52.0:
            print(f"⏸️ [ZERO-FILLER SHORTS GATE] Rejected low-intensity window (score={v_score:.1f} < 52.0) for {game_title} Part {part_num}; 0 Shorts generated.")
            return []
        if any(ik in str(moment.get("moment_title", "")).lower() for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            print(f"⏸️ [ZERO-FILLER SHORTS GATE] Rejected filler title '{moment.get('moment_title')}' for {game_title} Part {part_num}.")
            return []

        out_p = render_vertical_short(
            video_path=video_path,
            start_sec=st_s,
            end_sec=en_s,
            game_title=game_title,
            part_num=part_num,
            output_dir=output_dir,
            mode="auto",
            custom_hook=moment.get("moment_title"),
            quality_badge=quality_badge,
            crop_focus=moment.get("crop_focus", "center"),
            segments=moment.get("segments"),
        )
        if not (out_p and os.path.exists(out_p) and os.path.getsize(out_p) > 100000):
            return []
        verified_t = _apply_short_shield_and_ocr_lock(
            out_p, video_path, game_title, st_s, moment.get("moment_title", "Highlight"), parsed_chapters=None
        )
        verified_t = _clean_short_moment_label(verified_t or moment.get("moment_title", "Highlight"))
        from shorts_renderer import verify_rendered_short_integrity
        s_chk_a = verify_rendered_short_integrity(
            out_p,
            title=verified_t,
            game_title=game_title,
            check_ocr=True,
            check_blur_bars=True,
        )
        if not s_chk_a.get("passed"):
            _quarantine_failed_short(out_p, s_chk_a.get("issues", []))
            return []
        return [{
            "start_sec": st_s,
            "end_sec": en_s,
            "duration": en_s - st_s,
            "segments": moment.get("segments"),
            "moment_title": verified_t,
            "output_file": out_p,
            "crop_focus": moment.get("crop_focus", "center"),
            "viral_score": int(moment.get("viral_score") or 8),
            "category": str(moment.get("category") or "combat"),
            "hook_reason": str(moment.get("hook_reason") or "").strip(),
        }]

    # Branch B: Rich multi-chapter episodes — AI dynamic producer runs FIRST with 0-minimum gate
    ai_candidates = discover_dynamic_short_candidates(
        video_path, game_title, part_num, duration_probe, chapters=chapters, max_ceiling=hard_cap
    )
    priority_ts = sorted({int(c["start_sec"]) for c in ai_candidates} | {sec for sec, _ in parsed_chapters[:12]})
    duration, samples = extract_candidate_frames(video_path, num_samples=28, priority_timestamps=priority_ts)

    combat_cats = {"combat", "chase", "boss", "gang_hideout", "unique_weapon"}
    rich_chapters_present = len(parsed_chapters) >= 4
    visual_extras_used = 0
    rendered_list = []
    used_timestamps = []

    unified_candidates = [
        {
            "start_sec": int(c["start_sec"]),
            "moment_title": c["moment_title"],
            "viral_score": c["viral_score"],
            "category": c["category"],
            "crop_focus": c["crop_focus"],
            "hook_reason": c.get("hook_reason", ""),
            "is_ai": True,
        }
        for c in ai_candidates
    ]

    # At most 1 supplementary non-AI visual peak ONLY when score >= 68.0, non-filler chapter, and non-static
    supplementary_added = 0
    for cand_ts, _, cand_score in sorted(samples, key=lambda x: x[2], reverse=True):
        if supplementary_added >= 1:
            break
        if cand_score < 68.0 or cand_ts < 22 or cand_ts > duration - 45:
            continue
        nearest_raw = ""
        if raw_chapter_pairs:
            nearest_r = min(raw_chapter_pairs, key=lambda x: abs(x[0] - cand_ts))
            if abs(nearest_r[0] - cand_ts) <= 240:
                nearest_raw = nearest_r[1]
        if nearest_raw and any(ik in nearest_raw for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            continue
        fallback_ch_t = f"Part {part_num} Combat Highlight"
        if parsed_chapters:
            nearest_ch = min(parsed_chapters, key=lambda x: abs(x[0] - cand_ts))
            fallback_ch_t = nearest_ch[1]
        if any(ik in fallback_ch_t.lower() for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            continue
        if _is_window_static_camera(video_path, int(cand_ts), 35):
            continue
        unified_candidates.append({
            "start_sec": int(cand_ts),
            "moment_title": fallback_ch_t,
            "viral_score": 8,
            "category": "combat",
            "crop_focus": "center",
            "hook_reason": "Sudden high-intensity combat spike erupting mid-mission.",
            "is_ai": False,
        })
        supplementary_added += 1

    for cand in unified_candidates:
        if hard_cap is not None and len(rendered_list) >= hard_cap:
            break
        if (not cand["is_ai"]) and (visual_extras_used >= 1 or (rich_chapters_present and len(rendered_list) >= 1 and not ai_candidates)):
            continue
        cand_ts = cand["start_sec"]
        if cand_ts < 20 or cand_ts > duration - 42:
            continue
        if any(abs(cand_ts - ut) < 120 for ut in used_timestamps):
            continue

        # Validate moment title & nearby raw chapter against filler blacklist BEFORE rendering
        cand_low = str(cand.get("moment_title") or "").lower()
        if any(ik in cand_low for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            continue
        if raw_chapter_pairs:
            near_r = min(raw_chapter_pairs, key=lambda x: abs(x[0] - cand_ts))
            if abs(near_r[0] - cand_ts) <= 90 and any(ik in near_r[1] for ik in SHORT_FILLER_IGNORE_KEYWORDS):
                continue

        cat = cand["category"]
        if cat in combat_cats:
            min_r = 42.0 if cand["is_ai"] else 62.0
            ref_start, ref_score = verify_and_refine_combat_window(video_path, cand_ts, duration, window_len=24)
            if ref_score < min_r:
                continue
        else:
            ref_start = max(20, min(int(duration - 32), cand_ts))
            if not _check_noncombat_liveness(video_path, ref_start, duration, min_score=32.0):
                continue

        ref_start, ref_end = find_peak_action_entry_offset(video_path, ref_start, duration, target_dur=25)
        clip_dur_target = max(18, min(30, ref_end - ref_start))

        if any(abs(ref_start - ut) < 120 for ut in used_timestamps):
            continue
        if _is_window_static_camera(video_path, ref_start, clip_dur_target):
            print(f"⏸️ [STATIC CAMERA FILTER] Skipped static/AFK window '{cand['moment_title']}' @ {ref_start}s")
            continue

        sec_title = synthesize_verified_clip_title(
            video_path,
            (ref_start, ref_start + clip_dur_target),
            game_title,
            parsed_chapters=parsed_chapters,
            fallback_title=cand["moment_title"],
        )
        sec_title = _clean_short_moment_label(sec_title or cand["moment_title"]) or cand["moment_title"]
        if any(ik in sec_title.lower() for ik in SHORT_FILLER_IGNORE_KEYWORDS):
            sec_title = _clean_short_moment_label(cand["moment_title"])
        existing_titles = {m.get("moment_title", "").lower() for m in rendered_list}
        if sec_title.lower() in existing_titles:
            if cand["moment_title"].lower() not in existing_titles:
                sec_title = cand["moment_title"]
            else:
                sec_title = f"{sec_title} Part {len(rendered_list) + 1}"

        out_p = render_vertical_short(
            video_path=video_path,
            start_sec=ref_start,
            end_sec=ref_start + clip_dur_target,
            game_title=game_title,
            part_num=part_num,
            output_dir=output_dir,
            mode="auto",
            custom_hook=sec_title,
            quality_badge=quality_badge,
            crop_focus=cand.get("crop_focus", "center"),
            segments=None,
        )
        if out_p and os.path.exists(out_p) and os.path.getsize(out_p) > 100000:
            verified_t = _apply_short_shield_and_ocr_lock(
                out_p, video_path, game_title, ref_start, sec_title, parsed_chapters=None
            )
            verified_t = _clean_short_moment_label(verified_t or sec_title) or sec_title
            if verified_t.lower() in existing_titles:
                verified_t = sec_title
            from shorts_renderer import verify_rendered_short_integrity
            s_chk_b = verify_rendered_short_integrity(
                out_p,
                title=verified_t,
                game_title=game_title,
                check_ocr=True,
                check_blur_bars=True,
            )
            if not s_chk_b.get("passed"):
                _quarantine_failed_short(out_p, s_chk_b.get("issues", []))
                continue
            used_timestamps.append(int(ref_start))
            if not cand["is_ai"]:
                visual_extras_used += 1
            rendered_list.append({
                "start_sec": int(ref_start),
                "end_sec": int(ref_start + clip_dur_target),
                "duration": int(clip_dur_target),
                "segments": None,
                "moment_title": verified_t,
                "output_file": out_p,
                "crop_focus": cand.get("crop_focus", "center"),
                "viral_score": cand["viral_score"],
                "category": cat,
                "hook_reason": str(cand.get("hook_reason") or "").strip(),
            })
            print(
                f"✅ [DYNAMIC MULTI-SHORT ENGINE v6.0] Short #{len(rendered_list)} (score={cand['viral_score']}/10, cat={cat}) "
                f"for {game_title} Part {part_num}: '{verified_t}' (@ {ref_start}s)"
            )

    if not rendered_list:
        print(f"⏸️ [ZERO-FILLER SHORTS GATE] 0 moments passed viral 8+/10 + motion gates for {game_title} Part {part_num}; skipping Shorts.")
    return rendered_list


def analyze_and_splice_multiplayer_session(
    video_paths,
    output_path=None,
    segment_window_sec=30,
    min_action_score=34.0,
    max_target_duration_sec=3600,
):
    """
    Call of Duty: Modern Warfare / FPS Smart Match Splicer & Dead-Streak Trimmer (v1.0):
    1. Accepts either a single long multiplayer recording (e.g., a multi-hour session) OR a list of
       multiple separate multiplayer match recordings.
    2. Scans every `segment_window_sec` (default 30s) across each recording using Apple Vision HUD OCR
       and `score_combat_frame()`:
       - Identifies and SPLICE-TRIMS OUT rough 'getting destroyed' death-loops (`killed by`, `watch killcam`,
         `respawning in`, `waiting to spawn`), pre-match lobbies, and loadout-selection downtime.
       - Boosts and preserves high-momentum stretches, killstreaks (`Double Kill`, `Triple Kill`,
         `Frenzy Kill`, `Merciless`, `VTOL`, `Chopper Gunner`, etc.), and active objective gunfights.
    3. Merges adjacent high-action windows (bridging brief <= 30s tactical rotations between firefights)
       and concatenates the winning segments cleanly via `ffmpeg -c copy` into a tight, action-packed
       long-form episode (capped at `max_target_duration_sec` if the raw recording is ultra-long).
    Returns a dict with `output_path`, `kept_segments`, `trimmed_dead_seconds`, and `killstreak_peaks`.
    """
    if isinstance(video_paths, str):
        video_paths = [video_paths]
    valid_paths = [p for p in video_paths if p and os.path.exists(p)]
    if not valid_paths:
        return {"status": "no_valid_inputs", "output_path": None}

    tmp_dir = os.path.join(BASE_DIR, "thumbnails", "temp_mp_splicer")
    os.makedirs(tmp_dir, exist_ok=True)

    all_kept_Timeline = []  # list of (video_path, start_s, end_s, avg_score, has_killstreak)
    total_raw_sec = 0.0
    total_trimmed_sec = 0.0
    killstreak_peaks = []
    any_live_comms = False
    primary_sp_prof = None

    for v_idx, v_path in enumerate(valid_paths):
        sp_prof = None
        has_v_comms = False
        try:
            from audio_mastering import get_video_speech_profile, overlaps_speech
            sp_prof = get_video_speech_profile(v_path, full_timeline=True)
            has_v_comms = bool(sp_prof and sp_prof.get("has_live_commentary"))
            if has_v_comms:
                any_live_comms = True
                if v_idx == 0:
                    primary_sp_prof = sp_prof
        except Exception:
            sp_prof = None
            has_v_comms = False

        cmd_dur = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            v_path,
        ]
        res = subprocess.run(cmd_dur, capture_output=True, text=True)
        try:
            dur = float(res.stdout.strip())
        except Exception:
            dur = 0.0
        if dur <= 60.0:
            all_kept_Timeline.append((v_path, 0.0, max(10.0, dur), 50.0, False))
            total_raw_sec += dur
            continue

        total_raw_sec += dur
        import hashlib
        v_hash = hashlib.md5(os.path.abspath(v_path).encode("utf-8")).hexdigest()[:8]
        v_slug = f"{re.sub(r'[^a-zA-Z0-9]', '_', os.path.basename(v_path))[:18]}_{v_hash}"
        win_sec = int(segment_window_sec)
        num_windows = max(1, int(dur // win_sec))

        PURE_LOBBY_WAIT_TERMS = (
            "searching for a match",
            "waiting for players",
            "match starts in",
            "connecting to online",
            "loading level",
            "fetching online profile",
            "find a match",
            "stash/loadout",
            "3d printer",
            "30 printer",
            "tracked upgrades",
            "select a mission",
            "mw4 bootcamp",
            "battlepass active",
            "blackcell overview",
            "showcase operator",
            "classic prestige reset",
        )
        ACTIVE_RAID_GUARD = (
            "radiation count",
            "toxic gas",
            "hostiles killed",
            "activate uav",
            "exfil departing",
            "call exfil",
            "hardpoint",
            "domination",
            "team deathmatch",
            "kill confirmed",
            "drop zone",
            "capturing",
            "contested",
        )

        from concurrent.futures import ThreadPoolExecutor

        def _probe_mp_window(w_i: int):
            w_start = w_i * win_sec
            w_end = min(dur, (w_i + 1) * win_sec)
            mid_ts = int((w_start + w_end) / 2)
            sample_img = os.path.join(tmp_dir, f"mp_{v_slug}_{mid_ts}s.jpg")
            if not os.path.exists(sample_img):
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", str(mid_ts), "-i", v_path,
                        "-frames:v", "1", "-q:v", "4", "-vf", "scale=640:-1", "-pix_fmt", "yuvj420p",
                        "-update", "1", sample_img,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
            sc = score_combat_frame(sample_img)
            ocr_low = get_frame_ocr_cached(sample_img).lower()
            in_active_raid = any(ag in ocr_low for ag in ACTIVE_RAID_GUARD)
            is_dmz_lobby = (
                any(k in ocr_low for k in ("bank ", "dmz orders", "operators ", "gunsmith", "ready up"))
                and not in_active_raid
            )
            is_pure_lobby = (any(lt in ocr_low for lt in PURE_LOBBY_WAIT_TERMS) and not in_active_raid) or is_dmz_lobby
            is_dmz_spectate = (
                ("spectating" in ocr_low or "spectatins" in ocr_low or "helmet cam" in ocr_low)
                and "respawn next round" not in ocr_low
                and "gunfight" not in ocr_low
                and "best play" not in ocr_low
            )
            has_streak = any(ks in ocr_low for ks in KILLSTREAK_FRENZY_OCR_TERMS)
            return (w_i, float(w_start), float(w_end), sc, ocr_low, is_pure_lobby, is_dmz_spectate, has_streak, mid_ts)

        with ThreadPoolExecutor(max_workers=8) as ex:
            probed_rows = list(ex.map(_probe_mp_window, range(num_windows)))

        raw_windows = []
        for w_i, w_start, w_end, sc, ocr_low, is_pure_lobby, is_dmz_spectate, has_streak, mid_ts in probed_rows:
            if has_streak:
                sc = min(100.0, sc + 25.0)
                killstreak_peaks.append({
                    "video_path": v_path,
                    "timestamp_sec": mid_ts,
                    "score": sc,
                    "streak_label": extract_onscreen_mode_or_boss(ocr_low, "Call of Duty") or "Killstreak Frenzy",
                })
            raw_windows.append({
                "start": w_start,
                "end": w_end,
                "score": sc,
                "is_dead": is_pure_lobby,
                "is_spectate": is_dmz_spectate,
                "has_streak": has_streak,
            })

        # Flag prolonged DMZ post-elimination teammate spectating (>= 2 consecutive windows = >= 60s),
        # keeping the very first spectate window for elimination context and excising the rest.
        spec_run = []
        for idx_w, rw in enumerate(raw_windows):
            if rw.get("is_spectate"):
                spec_run.append(idx_w)
            else:
                if len(spec_run) >= 2:
                    for cut_idx in spec_run[1:]:
                        raw_windows[cut_idx]["is_dead"] = True
                spec_run = []
        if len(spec_run) >= 2:
            for cut_idx in spec_run[1:]:
                raw_windows[cut_idx]["is_dead"] = True

        # Speech-protection guard: NEVER mark any window dead if the creator is speaking inside [w_start, w_end]
        # (protects spoken intros, spoken outros, Gunsmith/DMZ Orders commentary, and mid-raid callouts 100%!).
        if has_v_comms and sp_prof:
            for rw in raw_windows:
                if rw["is_dead"] and overlaps_speech(rw["start"], rw["end"], sp_prof, pad=2.0):
                    rw["is_dead"] = False
            # In live-commentary sessions, require >= 3 consecutive silent dead windows (>= 90s of total silence)
            # before excising an inter-match wait so natural 30-60s transitions never jump-cut sentences.
            dead_run = []
            for idx_w, rw in enumerate(raw_windows):
                if rw["is_dead"]:
                    dead_run.append(idx_w)
                else:
                    if 0 < len(dead_run) < 3:
                        for keep_i in dead_run:
                            raw_windows[keep_i]["is_dead"] = False
                    dead_run = []
            if 0 < len(dead_run) < 3:
                for keep_i in dead_run:
                    raw_windows[keep_i]["is_dead"] = False

        # Never chop single-window holes inside an active match: only trim leading/trailing lobby windows,
        # or a sustained >= 2-window (>= 60s) lobby/spectate block between matches/raids.
        for i in range(1, len(raw_windows) - 1):
            if raw_windows[i]["is_dead"] and (not raw_windows[i - 1]["is_dead"] and not raw_windows[i + 1]["is_dead"]):
                raw_windows[i]["is_dead"] = False

        # Merge contiguous non-dead windows into clean segments (>= 45s each, or any segment containing live speech)
        cur_seg = None
        for w in raw_windows:
            if not w["is_dead"]:
                if cur_seg is None:
                    cur_seg = {
                        "start": w["start"],
                        "end": w["end"],
                        "scores": [w["score"]],
                        "has_streak": w["has_streak"],
                    }
                else:
                    cur_seg["end"] = w["end"]
                    cur_seg["scores"].append(w["score"])
                    cur_seg["has_streak"] = cur_seg["has_streak"] or w["has_streak"]
            else:
                if cur_seg is not None:
                    seg_len = cur_seg["end"] - cur_seg["start"]
                    has_seg_speech = bool(has_v_comms and sp_prof and overlaps_speech(cur_seg["start"], cur_seg["end"], sp_prof, pad=1.0))
                    if seg_len >= 45.0 or cur_seg["has_streak"] or has_seg_speech:
                        avg_s = sum(cur_seg["scores"]) / len(cur_seg["scores"])
                        all_kept_Timeline.append((v_path, cur_seg["start"], cur_seg["end"], avg_s, cur_seg["has_streak"]))
                    else:
                        total_trimmed_sec += seg_len
                    cur_seg = None
                total_trimmed_sec += (w["end"] - w["start"])

        if cur_seg is not None:
            seg_len = cur_seg["end"] - cur_seg["start"]
            has_seg_speech = bool(has_v_comms and sp_prof and overlaps_speech(cur_seg["start"], cur_seg["end"], sp_prof, pad=1.0))
            if seg_len >= 45.0 or cur_seg["has_streak"] or has_seg_speech:
                avg_s = sum(cur_seg["scores"]) / len(cur_seg["scores"])
                all_kept_Timeline.append((v_path, cur_seg["start"], cur_seg["end"], avg_s, cur_seg["has_streak"]))

    if not all_kept_Timeline:
        # Safety fallback: never return an empty video if OCR couldn't read HUD
        return {
            "status": "unchanged_fallback",
            "output_path": valid_paths[0],
            "kept_segments": [(valid_paths[0], 0.0, total_raw_sec)],
            "trimmed_dead_seconds": 0.0,
            "killstreak_peaks": killstreak_peaks,
        }

    # If the combined kept segments exceed max_target_duration_sec (e.g., 15-hour recording) AND there is NO live commentary,
    # rank by (has_streak, avg_score) and keep the top segments up to max_target_duration_sec, then sort chronologically.
    # Live-commentary episodes are already split cleanly by `auto_split_oversized_episodes` and must NEVER drop spoken segments!
    kept_total = sum(seg[2] - seg[1] for seg in all_kept_Timeline)
    if kept_total > max_target_duration_sec and not any_live_comms:
        ranked = sorted(all_kept_Timeline, key=lambda x: (1 if x[4] else 0, x[3]), reverse=True)
        selected = []
        acc_dur = 0.0
        for seg in ranked:
            s_len = seg[2] - seg[1]
            if acc_dur + s_len <= max_target_duration_sec or not selected:
                selected.append(seg)
                acc_dur += s_len
        # Restore chronological order per input file
        path_order = {p: idx for idx, p in enumerate(valid_paths)}
        all_kept_Timeline = sorted(selected, key=lambda x: (path_order.get(x[0], 0), x[1]))
        total_trimmed_sec = max(0.0, total_raw_sec - acc_dur)

    # If single file and < 35s of dead time was detected, skip re-muxing
    if len(valid_paths) == 1 and total_trimmed_sec < max(35.0, total_raw_sec * 0.02):
        print(f"✅ [MP SMART SPLICER] Recording is already high-intensity ({total_trimmed_sec:.0f}s dead time < 2%). Using full match.")
        return {
            "status": "already_clean",
            "output_path": valid_paths[0],
            "kept_segments": [(s[0], s[1], s[2]) for s in all_kept_Timeline],
            "trimmed_dead_seconds": round(total_trimmed_sec, 1),
            "killstreak_peaks": killstreak_peaks,
        }

    if output_path is None:
        base_dir_out = os.path.dirname(valid_paths[0])
        stem = os.path.splitext(os.path.basename(valid_paths[0]))[0]
        output_path = os.path.join(base_dir_out, f"{stem}_Spliced_Master.mp4")

    concat_list_file = os.path.join(tmp_dir, f"concat_{int(time.time())}.txt")
    slice_files = []
    out_ext = os.path.splitext(output_path)[1].lower() or ".mp4"
    # Check if all input files share identical codec, dimensions, and container compatibility with output_path
    first_ext = os.path.splitext(valid_paths[0])[1].lower()
    mixed_inputs = len({os.path.splitext(p)[1].lower() for p in valid_paths}) > 1 or (first_ext == ".webm" and out_ext == ".mp4")

    for idx, (vp, s_sec, e_sec, avg_sc, has_ks) in enumerate(all_kept_Timeline):
        vp_ext = os.path.splitext(vp)[1].lower()
        slice_ext = ".mp4" if mixed_inputs else (vp_ext if vp_ext in (".mp4", ".webm", ".mov", ".mkv") else ".mp4")
        part_mp4 = os.path.join(tmp_dir, f"slice_{idx:03d}{slice_ext}")
        dur_slice = max(5.0, e_sec - s_sec)
        if mixed_inputs:
            # Normalize mixed-resolution / mixed-codec (.webm VP9 + .mp4 H264) multiplayer matches to 1920x1080 60fps H264 MP4
            cmd_slice = [
                "ffmpeg", "-y",
                "-ss", f"{s_sec:.2f}",
                "-i", vp,
                "-t", f"{dur_slice:.2f}",
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=60",
                "-c:v", "h264_videotoolbox", "-b:v", "14M",
                "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
                part_mp4,
            ]
        else:
            cmd_slice = [
                "ffmpeg", "-y",
                "-ss", f"{s_sec:.2f}",
                "-i", vp,
                "-t", f"{dur_slice:.2f}",
                "-c", "copy",
                "-avoid_negative_ts", "make_zero",
                part_mp4,
            ]
        subprocess.run(cmd_slice, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
        if os.path.exists(part_mp4) and os.path.getsize(part_mp4) > 10000:
            slice_files.append(part_mp4)

    if not slice_files:
        return {
            "status": "unchanged_fallback",
            "output_path": valid_paths[0],
            "kept_segments": [(s[0], s[1], s[2]) for s in all_kept_Timeline],
            "trimmed_dead_seconds": 0.0,
            "killstreak_peaks": killstreak_peaks,
        }

    with open(concat_list_file, "w") as cf:
        for sf in slice_files:
            safe_sf = sf.replace("'", "'\\''")
            cf.write(f"file '{safe_sf}'\n")

    cmd_concat = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", concat_list_file,
        "-c", "copy",
        output_path,
    ]
    subprocess.run(cmd_concat, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)

    # Clean up temporary slice files
    for sf in slice_files:
        try:
            os.remove(sf)
        except Exception:
            pass

    if os.path.exists(output_path) and os.path.getsize(output_path) > 100000:
        if len(valid_paths) == 1 and primary_sp_prof and primary_sp_prof.get("has_live_commentary"):
            try:
                from audio_mastering import remap_speech_profile_after_keep_segments
                remap_speech_profile_after_keep_segments(
                    primary_sp_prof,
                    output_path,
                    [(s[1], s[2]) for s in all_kept_Timeline],
                )
            except Exception:
                pass
        kept_dur = sum(s[2] - s[1] for s in all_kept_Timeline)
        print(
            f"🎬 [MP SMART SPLICER] Spliced {len(all_kept_Timeline)} high-action segments "
            f"({kept_dur/60:.1f}m kept, {total_trimmed_sec/60:.1f}m rough/dead-streaks removed, "
            f"{len(killstreak_peaks)} killstreak peaks locked) -> {output_path}"
        )
        return {
            "status": "spliced",
            "output_path": output_path,
            "kept_segments": [(s[0], s[1], s[2]) for s in all_kept_Timeline],
            "trimmed_dead_seconds": round(total_trimmed_sec, 1),
            "killstreak_peaks": killstreak_peaks,
        }

    return {
        "status": "unchanged_fallback",
        "output_path": valid_paths[0],
        "kept_segments": [(s[0], s[1], s[2]) for s in all_kept_Timeline],
        "trimmed_dead_seconds": 0.0,
        "killstreak_peaks": killstreak_peaks,
    }



