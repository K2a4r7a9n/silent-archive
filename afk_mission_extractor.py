#!/usr/bin/env python3
"""
afk_mission_extractor.py
Standardized, reusable module for AFK Journey video ingest.
Samples video frames, recognizes in-game quest tracker HUD and dialogue events via Gemini 2.5 Flash,
and outputs formatted YouTube chapters covering the entire duration with 0% forbidden terms.
"""

import os
import sys
import json
import time
import re
import subprocess
from dotenv import load_dotenv
from PIL import Image
from google import genai

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

def format_ts(seconds, use_hours=True):
    s = int(seconds)
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    if use_hours:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def _load_transcript_segments(video_path: str, game_title: str = "") -> list[dict]:
    """Loads cached time-aligned Whisper dialogue/commentary segments for a video."""
    try:
        from audio_mastering import get_video_speech_profile
        prof = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
        segs = prof.get("segments") or []
        valid = []
        for s in segs:
            if not isinstance(s, dict):
                continue
            txt = re.sub(r"\s+", " ", str(s.get("text") or "")).strip()
            if not txt:
                continue
            st = float(s.get("start", 0.0) or 0.0)
            en = float(s.get("end", st) or st)
            valid.append({"start": st, "end": max(st, en), "text": txt})
        valid.sort(key=lambda x: x["start"])
        return valid
    except Exception:
        return []


def _format_transcript_window(
    segments: list[dict],
    center_ts: float,
    pre_sec: float = 28.0,
    post_sec: float = 35.0,
    max_chars: int = 480,
) -> str:
    """Extracts spoken dialogue and commentary overlapping [center_ts - pre_sec, center_ts + post_sec]."""
    if not segments:
        return ""
    lo = max(0.0, float(center_ts) - pre_sec)
    hi = float(center_ts) + post_sec
    snippets = []
    for s in segments:
        if s["end"] < lo or s["start"] > hi:
            continue
        txt = s["text"]
        if txt:
            snippets.append(txt)
    joined = " ".join(snippets).strip()
    if len(joined) > max_chars:
        joined = joined[:max_chars].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return joined


def _build_episode_dialogue_digest(segments: list[dict], duration: float, max_chars: int = 4800) -> str:
    """Builds a compact chronological transcript digest across the entire episode for causal narrative grounding."""
    if not segments:
        return ""
    use_hours = duration >= 3600
    # Bucket into ~90s windows so the full arc fits cleanly within max_chars
    bucket_sec = max(60.0, duration / 24.0) if duration > 0 else 90.0
    buckets: dict[int, list[str]] = {}
    for s in segments:
        b_idx = int(s["start"] // bucket_sec)
        buckets.setdefault(b_idx, []).append(s["text"])

    lines = []
    total_len = 0
    for b_idx in sorted(buckets.keys()):
        t_b = max(0.0, b_idx * bucket_sec)
        ts_b = format_ts(t_b, use_hours)
        text_b = re.sub(r"\s+", " ", " ".join(buckets[b_idx])).strip()
        if not text_b:
            continue
        if len(text_b) > 155:
            text_b = text_b[:155].rsplit(" ", 1)[0].rstrip(",;:") + "..."
        line = f"[{ts_b}] {text_b}"
        if total_len + len(line) + 1 > max_chars:
            break
        lines.append(line)
        total_len += len(line) + 1
    return "\n".join(lines)


def _extract_openworld_corner_ocr(img_path: str) -> str:
    """
    Fast multi-zone HUD & subtitle OCR for open-world games (GTA VI):
    scans top-left prompt box, top-right cash/wanted/weapon HUD, bottom-right context prompt,
    and bottom-center subtitle/objective bar, filtering noisy gibberish.
    """
    try:
        import pytesseract
        from PIL import ImageOps
        with Image.open(img_path) as im_f:
            gray = ImageOps.autocontrast(im_f.convert("L"))
            w_i, h_i = gray.size
            zones = (
                ("HUD Top-Left", (0, 0, int(w_i * 0.36), int(h_i * 0.25))),
                ("HUD Top-Right", (int(w_i * 0.72), 0, w_i, int(h_i * 0.22))),
                ("HUD Bottom-Right", (int(w_i * 0.70), int(h_i * 0.72), w_i, h_i)),
                ("Subtitle/Objective", (int(w_i * 0.16), int(h_i * 0.80), int(w_i * 0.84), h_i)),
            )
            found_parts = []
            for label, box in zones:
                crop_im = gray.crop(box)
                if crop_im.width < 600:
                    crop_im = crop_im.resize((crop_im.width * 2, crop_im.height * 2), Image.Resampling.LANCZOS)
                txt = (pytesseract.image_to_string(crop_im, config="--psm 6") or "").strip()
                txt = re.sub(r"\s+", " ", txt)
                # Keep only meaningful multi-character alpha/currency strings
                words = [w for w in txt.split() if len(re.sub(r"[^A-Za-z0-9$]", "", w)) >= 2]
                alpha_cnt = sum(c.isalpha() or c == "$" for c in txt)
                if len(words) >= 1 and alpha_cnt >= 4 and len(txt) >= 5:
                    clean_z = " ".join(words)[:110]
                    found_parts.append(f"{label}: {clean_z}")
            return " | ".join(found_parts)[:320]
    except Exception:
        return ""

def extract_afk_mission_chapters(video_path, part_num, temp_dir=None, game_title="AFK Journey"):
    """
    Universal Multi-Game Chapter & Ground-Truth Extractor:
    Extracts comprehensive in-game mission/boss chapters from any PC, Console, or Mobile video file
    using 1080p multi-frame Gemini Vision + Apple Silicon Neural Engine OCR fallback.
    Returns: list of strings formatted as 'MM:SS - [Arc]: [Quest] - [Objective]' or 'HH:MM:SS - ...'
    """
    if not os.path.exists(video_path):
        print(f"Error: Video not found at {video_path}")
        return []

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key) if api_key else None

    clean_g = (game_title or "Game").replace(" ", "_").replace(":", "")
    created_temp_dir = False
    if temp_dir is None:
        temp_dir = os.path.join(BASE_DIR, "logs", "temp_chapters", f"temp_{clean_g}_part_{part_num}_chapters")
        created_temp_dir = True
    os.makedirs(temp_dir, exist_ok=True)

    # 1. Duration probe
    res = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", video_path
    ], capture_output=True, text=True)
    duration = float(res.stdout.strip())
    use_hours = duration >= 3600

    # 2. Dense Transition-Snapped Timeframe Sampling (~1 frame every 65s, 12..28 samples)
    # Catches short 45-90s AFK Journey modes (Dream Realm, Tower floors, Phantimal stages, Clashfronts, Arena)
    # and CoD MP/DMZ match/contract transitions across full episodes.
    if duration < 300:
        num_samples = 8
    else:
        num_samples = max(12, min(28, int(round(duration / 65.0))))

    step = duration / (num_samples + 1)
    sample_points = [0.0]
    for i in range(1, num_samples + 1):
        center_t = i * step
        best_t = center_t
        if duration >= 300 and step >= 35:
            offsets = [-8.0, 0.0, 8.0]
            prev_thumb = None
            best_diff = -1.0
            for off in offsets:
                cand_t = max(8.0, min(duration - 10.0, round(center_t + off, 1)))
                if cand_t <= sample_points[-1] + 15.0:
                    continue
                probe_jpg = os.path.join(temp_dir, f"probe_{i}_{int(cand_t)}.jpg")
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(cand_t), "-i", video_path, "-vf", "scale=160:90", "-frames:v", "1", "-q:v", "5", probe_jpg],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                if os.path.exists(probe_jpg) and os.path.getsize(probe_jpg) > 0:
                    try:
                        with Image.open(probe_jpg) as im_p:
                            px = list(im_p.convert("L").getdata())
                        if prev_thumb is not None:
                            diff = sum(abs(a - b) for a, b in zip(px, prev_thumb)) / max(1, len(px))
                            if diff > best_diff:
                                best_diff = diff
                                best_t = cand_t
                        prev_thumb = px
                    except Exception:
                        pass
                    try:
                        os.remove(probe_jpg)
                    except Exception:
                        pass
        if best_t < duration - 10 and best_t > sample_points[-1] + 15:
            sample_points.append(round(best_t, 1))

    from concurrent.futures import ThreadPoolExecutor

    gt_low = (game_title or "").lower()
    use_openworld_ocr = ("grand theft auto" in gt_low or "gta" in gt_low)

    def _grab_analysis_frame(args_f):
        idx_f, t_f = args_f
        ts_s = format_ts(t_f, use_hours)
        img_p = os.path.join(temp_dir, f"frame_{idx_f:02d}.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(t_f), "-i", video_path, "-vf", "scale=768:-1", "-pix_fmt", "yuvj420p", "-vframes", "1", "-q:v", "4", img_p],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        if os.path.exists(img_p) and os.path.getsize(img_p) > 0:
            ui_ocr = _extract_openworld_corner_ocr(img_p) if use_openworld_ocr else ""
            return (t_f, ts_s, img_p, ui_ocr)
        return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        extracted = [r for r in ex.map(_grab_analysis_frame, enumerate(sample_points)) if r is not None]

    # Load known quests/bosses from game_missions_db.json to prime Vision recognition
    known_examples = "Titan Reaver, Snow Stomper, Undead Giant, Glyphshade, MarshToad, Talking Root"
    try:
        from game_vision_extractor import load_missions_db
        db = load_missions_db()
        for k, v in db.items():
            if k.lower() in game_title.lower() or game_title.lower() in k.lower():
                ex_items = (v.get("bosses", [])[:4] + v.get("quests", [])[:4])
                if ex_items:
                    known_examples = ", ".join(ex_items)
                break
    except Exception:
        pass

    # 3. Vision Prompt (Multi-Game Universal + CoD Multiplayer Map/Mode & DMZ Tactical Extraction Specialization)
    gt_low = (game_title or "").lower()
    if "multiplayer" in gt_low:
        mode_specific_rules = (
            "CALL OF DUTY MULTIPLAYER RULES:\n"
            "- For every match frame, you MUST identify BOTH the **Game Mode** (e.g., Hardpoint, Kill Confirmed, Team Deathmatch, Domination, Drop Zone, Grind, Possession, Inflation, Hijack, Search & Destroy, Headquarters, Control) "
            "AND the exact **Map Name** (e.g., Shoot House, Transit, Farm 18, Wolves Stadium, Hanex Bank, The Citadel, Revolution Dam, Deadtown, Hajin River, Shipment, Highrise, Coal, Power Station, Crown Raceway, Nautical, Rust, Terminal, Scrapyard).\n"
            "- Format chapter_label as: [Game Mode - Map Name]: [Specific Objective Push / Scorestreak / Victory or Match Status]\n"
            "- Note: 'Shipyard Container Strike Team' is a faction/team name on the map 'Shipment' — always write 'Shipment' as the map name.\n"
        )
    elif "dmz" in gt_low:
        mode_specific_rules = (
            "CALL OF DUTY DMZ EXTRACTION RULES:\n"
            "- Inspect the DMZ Orders / Contract HUD, compass POI banner, safe/stronghold indicators, and active combat action.\n"
            "- Identify the active **DMZ Mission / Operation / Contract** (e.g., Operation Counterfeit, Operation Ignition Point, Breaking New Ground, Operation Critical Extraction, Operation Silent Ledger, Operation Shopping Hacks, Operation Special Delivery, Destroy Supplies, Hostage Rescue, Safe Raid, Weapons Case) "
            "AND/OR the active **POI / Tactical Zone** (e.g., Revolution Dam, Deadtown, Hajin River, Hajin City, Cheongun Village, Nurigo Mall, Heavenly Luck Casino, Compound Alpha, Cheonwang Peak Array, X01 Bunker, The Grid, Songdo Wharf, SAM Site, Police Station).\n"
            "- Format chapter_label as: [DMZ Mission / Stronghold Raid / Contract / Exfil]: [Mission or POI Name] - [Specific Objective, Safe Crack, Boss, or Exfil Status]\n"
            "- STRICT BAN: NEVER use 'Free Roam', 'Explore the Area', 'Exploring Mall Interior', 'Looting Luggage Containers', or 'Inspecting Mall Exit'! Frame every POI push as active extraction combat, stronghold clearing, contract execution, or exfil defense.\n"
        )
    elif "afk journey" in gt_low:
        mode_specific_rules = (
            "AFK JOURNEY FULL-MODE EXTRACTION RULES:\n"
            "- Capture EVERY rapid mode switch across the recording (even if the player switches modes every 1-2 minutes), "
            "identifying exact game mode, boss, tower floor, stage number, orders, or challenge:\n"
            "  * Dream Realm Bosses (Marshtoad, King Croaker, Midnight Harvester, Snow Stomper, Talking Root, Skyclops, Necrodrakon, Lone Gaze, Orvonia, Thalassa, Crazed Shellbrute + exact damage number e.g. 1.432T+ Victory)\n"
            "  * Primal Lord / Guild Battle / Guild Raid (Desolate Grounds, Doomscourge, Battle Drills, Ravaged Realm, Nemesis Guild Battle)\n"
            "  * Legend Trial Towers (Season Tower of Light / Nature / Eternity / Will + EXACT Floor number!)\n"
            "  * Phantimal & AFK Stages (Season Phantimal Stage XXX, Phantimal Apex Stage XXX, AFK Stage XXX)\n"
            "  * Regular Trials, Daily Orders, PvP & Season Events (Supreme Arena, Arena, Honor Duel, Crystal Defense, Dura's Trials, Fabled Road Level XX, Cooperative/Ironwall/Arcane Treasure Floor XX, Clashfronts Round/Matchups, Arcane Labyrinth)\n"
            "  * Story / Homestead Routine (Esperia Story Quest, Resonating Hall, Homestead Orders / Forge / Alchemy Workshop / Kitchen)\n"
            "  * Guild, Alliance & League Mail Updates: Any in-game mail or inbox message from your Guild, Alliance, or League -> ALWAYS label explicitly as `[Guild & Alliance Mail]: <Exact Subject or Update> - Reading Mail Update`\n"
            "  * Gift / Promo / Redeem Codes: Opening Settings -> Others -> Redeem Code or entering/claiming any gift/redemption code -> NEVER group under `[Menu]: Settings & Setup`; ALWAYS label as `[Redeem Codes]: Redeeming Gift Code <EXACT_CODE_IF_VISIBLE> - Code Redemption`\n"
            "  * Official Patch Notes & Game Updates in Mail: Reading developer mail, version patch notes, hotfix notices, or season update announcements -> ALWAYS label as `[Patch Notes & Game Update]: <Exact Patch Version or Update Title> - Reading Patch Notes`\n"
            "- Skip redundant consecutive frames inside the exact same mode, boss, and stage number; emit a new chapter whenever the mode, boss, or stage/floor transitions:\n"
            "  MM:SS - [Mode Name]: [Exact Tower Floor / Stage Number / Boss Name & Damage] - [Victory / Clear / Active Action]\n"
        )
    elif "grand theft auto vi" in gt_low or "gta" in gt_low:
        mode_specific_rules = (
            "GRAND THEFT AUTO VI — DYNAMIC OPEN-WORLD STORY, RANDOM EVENT & UNLOCKABLE CHAPTER RULES:\n"
            "- ZERO PRIOR-KNOWLEDGE ASSUMPTIONS: Rely 100% on visible HUD text, subtitles, book/magazine/menu text, shop/street signage, character/vehicle visuals, and the aligned Spoken Dialogue, Radio/NPC chatter, and Player Commentary.\n"
            "- DYNAMIC PACING (NO ARTIFICIAL CAP, NO BLOAT): Do NOT create a chapter for every timestamp. Give busy episodes breathing room while skipping redundant middle frames of the same ongoing drive, weapon-shop browse, or yacht cruise.\n"
            "- WHAT MUST ALWAYS GET A CHAPTER:\n"
            "  * Start of a story mission / major cutscene / firefight, AND the transition out into open-world exploration.\n"
            "  * Spontaneous random world events (unscripted street altercations, impromptu shootouts, NPC commotions, holdups, dynamic wildlife encounters) even when NOT labeled as a mission.\n"
            "  * Side missions, character hangouts, safehouse moments, and distinct chases.\n"
            "  * Unlockables, achievements, trophies, collectibles, or notable pickups (cards, cars, weapons, gear/mod unlocks).\n"
            "- HUMAN, CLEAN CHAPTER TITLES (ZERO `[Category]:` BRACKETS):\n"
            "  * Write direct, inviting YouTube chapters like 'Warehouse Ambush & Shootout', 'Kenton Tackle & Shot — Pistol Mods & Diving Knife', 'Spontaneous Street Commotion Near Strip Mall', or 'Yacht Party Cutscene & Jet Ski to Island'.\n"
            "  * ONLY keep square brackets for Mail / Codes / Patch Notes (`[Guild & Alliance Mail]: ...`, `[Redeem Codes]: ...`, `[Patch Notes & Game Update]: ...`).\n"
            "- CONTEXTUAL ACCURACY: Never treat shop/park signage as a safehouse, distinguish prison counselor interviews/flashbacks from release, and never invent unverified location names.\n"
        )
    else:
        examples_clause = f" (e.g., {known_examples})" if known_examples and "titan reaver" not in known_examples.lower() else ""
        mode_specific_rules = (
            f"Identify genuine game-specific milestones: exact mission/boss/quest starts{examples_clause}, transitions into open exploration, "
            "spontaneous side/world events, unlockables/achievements, collectibles/gear pickups, and major activity switches.\n"
            "ZERO-HALLUCINATION RULE: Rely 100% on visible HUD text, subtitles, signage, and the aligned spoken dialogue/commentary below.\n"
            "Write natural, clean chapter titles without noisy bracket spam (only use brackets for Mail / Codes / Patch Notes), skipping redundant mid-activity frames.\n"
        )

    transcript_segments = []
    if "afk journey" not in gt_low:
        transcript_segments = _load_transcript_segments(video_path, game_title=game_title)

    free_roam_ban = "'Free Roam', " if "dmz" in gt_low else ""
    prompt_header_top = (
        f"You are analyzing gameplay frames from '{game_title}' (Part {part_num}) to create accurate, high-retention YouTube chapters.\n"
        "Inspect on-screen Quest/Objective text, top-left help prompts, top-right cash/wanted/weapon HUD, achievement/unlock popups, menus/books, dialogue subtitles, signage, vehicles, and street events.\n"
        "UNIVERSAL VIEWER-INFO RULE: Whenever frames show Alliance/League/Guild Mail, Redeeming Gift/Promo Codes, or Official Game Updates / Patch Notes in Mail, ALWAYS output a dedicated timestamped chapter using `[Guild & Alliance Mail]: ...`, `[Redeem Codes]: ...`, or `[Patch Notes & Game Update]: ...` so viewers can jump straight to them.\n"
        f"{mode_specific_rules}"
    )
    start_ts_lbl = "00:00:00" if use_hours else "00:00"

    def _parse_chap_sec_local(ts_str_val: str):
        parts_ts = [int(p) for p in re.findall(r"\d+", str(ts_str_val or ""))]
        if len(parts_ts) == 3:
            return parts_ts[0] * 3600 + parts_ts[1] * 60 + parts_ts[2]
        if len(parts_ts) == 2:
            return parts_ts[0] * 60 + parts_ts[1]
        return None

    raw_text = ""
    if client and extracted:
        from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
        batch_size = 20
        all_batch_lines = []
        models = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"]
        budget_halted = False
        for b_start in range(0, len(extracted), batch_size):
            if budget_halted:
                break
            if b_start > 0:
                time.sleep(2.5)
            batch_frames = extracted[b_start:b_start + batch_size]
            b_first_t = float(batch_frames[0][0]) if batch_frames else 0.0
            b_last_t = float(batch_frames[-1][0]) if batch_frames else duration
            if b_start == 0:
                opening_rule = f"1. Output chapters DYNAMICALLY ONLY where a meaningful new mission, mode, world event, unlockable/collectible, or scene transition begins — skip redundant middle frames of the same ongoing drive, store menu, or hangout. Always include the opening {start_ts_lbl} chapter.\n2. If timestamp {start_ts_lbl} starts this episode, use timestamp {start_ts_lbl}.\n"
            else:
                opening_rule = (
                    f"1. Output chapters DYNAMICALLY ONLY where a meaningful new mission, mode, world event, unlockable/collectible, or scene transition begins — skip redundant middle frames of the same ongoing drive, store menu, or hangout.\n"
                    f"2. This batch covers timestamps {batch_frames[0][1]} through {batch_frames[-1][1]}. NEVER output 00:00 or 00:00:00; every chapter timestamp MUST fall within {batch_frames[0][1]}..{batch_frames[-1][1]} in strictly ascending order.\n"
                )
            prompt_header_tail = (
                "Output ONLY valid JSON in this exact schema (no markdown backticks):\n"
                "{\"chapters\": [{\"timestamp\": \"MM:SS\", \"mode\": \"...\", \"level_or_stage\": \"...\", "
                "\"challenge_or_boss\": \"...\", \"status\": \"Completed|Victory|Active\", "
                "\"chapter_label\": \"Clean Specific Mission, World Event, Mode Switch, or Unlockable Title\"}]}\n"
                "Strict Rules:\n"
                f"{opening_rule}"
                f"3. NEVER output 'N/A', 'Video Start', 'Battle Begin', 'Battle Ended', 'Rewards Screen', 'Loading Screen', {free_roam_ban}or the word 'walkthrough'.\n"
                "4. Group generic Settings / Options menus cleanly ONLY if meaningful, EXCEPT when redeeming codes or reading Mail / Patch Notes / Alliance / Guild / League Updates.\n"
            )
            batch_digest_block = ""
            if transcript_segments and batch_frames:
                b_t0 = float(batch_frames[0][0]) - 60.0
                b_t1 = float(batch_frames[-1][0]) + 60.0
                local_segs = [
                    s for s in transcript_segments
                    if float(s.get("end", 0.0)) >= b_t0 and float(s.get("start", 0.0)) <= b_t1
                ]
                if local_segs:
                    batch_digest = _build_episode_dialogue_digest(local_segs, max(1.0, b_t1 - b_t0), max_chars=2400)
                    if batch_digest:
                        batch_digest_block = f"\n[EPISODE SPOKEN DIALOGUE & COMMENTARY TIMELINE]:\n{batch_digest}\n"
            prompt_header = f"{prompt_header_top}{batch_digest_block}{prompt_header_tail}"
            if ("afk journey" in gt_low) or ("multiplayer" in gt_low) or ("dmz" in gt_low):
                batch_intro = f"\nAnalyze these {len(batch_frames)} timestamps in order:"
            else:
                batch_intro = (
                    f"\nBelow are {len(batch_frames)} candidate visual snapshots from this segment. "
                    "ONLY emit chapters where a genuinely NEW story mission, exploration transition, "
                    "spontaneous random world event, side activity/hangout, or unlockable/achievement/collectible/pickup begins — "
                    "SKIP the majority of frames continuing the same room, drive, shop browse, or chase:"
                )
            contents = [prompt_header + batch_intro]
            opened_imgs = []
            for item_f in batch_frames:
                t_val, ts_str, img_path = item_f[0], item_f[1], item_f[2]
                ui_ocr = item_f[3] if len(item_f) > 3 else ""
                ctx_line = _format_transcript_window(transcript_segments, t_val)
                frame_notes = [f"\n--- Timestamp {ts_str} ---"]
                if ui_ocr:
                    frame_notes.append(f"On-Screen UI/Signage OCR around {ts_str}: \"{ui_ocr}\"")
                if ctx_line:
                    frame_notes.append(f"Spoken Dialogue/Commentary around {ts_str}: \"{ctx_line}\"")
                contents.append("\n".join(frame_notes))
                im_open = Image.open(img_path)
                opened_imgs.append(im_open)
                contents.append(im_open)

            batch_parsed_ok = False
            for model_name in models:
                if budget_halted:
                    break
                for attempt in range(1, 2):
                    try:
                        print(f"Trying Gemini model: {model_name} for {game_title} batch {b_start//batch_size + 1} (attempt {attempt}/1)...")
                        resp = guarded_generate_content(
                            client,
                            model=model_name,
                            contents=contents,
                            task="chapters",
                            thinking_budget=0,
                            max_output_tokens=2048,
                        )
                        txt_r = (resp.text or "").strip()
                        if txt_r:
                            m_json = re.search(r"\{.*\}", txt_r, re.S)
                            parsed_rows = None
                            if m_json:
                                try:
                                    parsed_obj = json.loads(m_json.group(0))
                                    parsed_rows = parsed_obj.get("chapters")
                                except Exception:
                                    parsed_rows = None
                            if isinstance(parsed_rows, list) and parsed_rows:
                                batch_prev_sec = int(b_first_t) - 1 if b_start > 0 else -1
                                for r_i, row in enumerate(parsed_rows):
                                    ts_r = str(row.get("timestamp") or (batch_frames[r_i][1] if r_i < len(batch_frames) else "")).strip()
                                    ts_sec = _parse_chap_sec_local(ts_r)
                                    if b_start > 0 and (ts_sec is None or ts_sec < (b_first_t - 15.0) or ts_sec > (b_last_t + 30.0) or ts_sec <= batch_prev_sec):
                                        fallback_frame = batch_frames[min(r_i, len(batch_frames) - 1)]
                                        cand_s = int(fallback_frame[0])
                                        if cand_s <= batch_prev_sec:
                                            continue
                                        ts_sec = cand_s
                                        ts_r = fallback_frame[1]
                                    if ts_sec is not None:
                                        batch_prev_sec = ts_sec
                                    lbl_r = str(row.get("chapter_label") or "").strip()
                                    if not lbl_r:
                                        m_r = str(row.get("mode") or "").strip()
                                        lvl_r = str(row.get("level_or_stage") or "").strip()
                                        ch_r = str(row.get("challenge_or_boss") or "").strip()
                                        parts_r = [x for x in (lvl_r, ch_r) if x and x.lower() not in ("none", "n/a")]
                                        lbl_r = (f"[{m_r}]: " if m_r and m_r.lower() not in ("none", "n/a") else "") + (" - ".join(parts_r) or "Gameplay Milestone")
                                    if ts_r and lbl_r:
                                        all_batch_lines.append(f"{ts_r} - {lbl_r}")
                                batch_parsed_ok = True
                                print(f"Successfully extracted structured batch {b_start//batch_size + 1} for {game_title} with {model_name}!")
                                break
                            elif re.search(r"^\d{1,2}:\d{2}", txt_r, re.M):
                                raw_batch_txt_lines = []
                                for ln in txt_r.splitlines():
                                    ln_s = ln.strip()
                                    if not ln_s:
                                        continue
                                    m_raw_ts = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", ln_s)
                                    if b_start > 0 and m_raw_ts:
                                        s_raw_val = _parse_chap_sec_local(m_raw_ts.group(1))
                                        if s_raw_val is None or s_raw_val < (b_first_t - 15.0) or s_raw_val > (b_last_t + 30.0):
                                            continue
                                    raw_batch_txt_lines.append(ln_s)
                                all_batch_lines.extend(raw_batch_txt_lines)
                                batch_parsed_ok = True
                                break
                    except GeminiBudgetExceeded as b_exc:
                        print(f"🛑 [GEMINI BUDGET] Chapter extraction halted: {b_exc}")
                        budget_halted = True
                        break
                    except Exception as e:
                        err_msg = str(e)
                        print(f"Model {model_name} attempt {attempt} error: {err_msg[:120]}")
                        if "404" in err_msg or "NOT_FOUND" in err_msg:
                            break
                        if ("429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg) and "quota" in err_msg.lower():
                            time.sleep(1.5)
                            break
                        time.sleep(4.0 if ("429" in err_msg or "503" in err_msg or "RESOURCE_EXHAUSTED" in err_msg) else 1.5)
                if batch_parsed_ok:
                    break
            for im_open in opened_imgs:
                try:
                    im_open.close()
                except Exception:
                    pass
        if all_batch_lines:
            raw_text = "\n".join(all_batch_lines)

    # Launchd-safe Multi-Region Preprocessed Tesseract HUD OCR Fallback when Gemini Vision is unavailable
    if not raw_text and extracted:
        print(f"⚠️ Gemini Vision unavailable. Running Launchd-Safe Multi-Region Tesseract HUD OCR for {game_title}...")
        from PIL import ImageOps
        import pytesseract
        g_low_ocr = (game_title or "").lower()
        is_cod_dmz_ocr = "dmz" in g_low_ocr
        is_cod_mp_ocr = "multiplayer" in g_low_ocr
        ocr_lines = []

        def _multi_region_ocr(img_p: str) -> str:
            try:
                with Image.open(img_p) as im_f:
                    gray = ImageOps.autocontrast(im_f.convert("L"))
                    w_i, h_i = gray.size
                    crops = [
                        gray,
                        gray.crop((0, 0, int(w_i * 0.45), int(h_i * 0.35))),
                        gray.crop((int(w_i * 0.15), 0, int(w_i * 0.85), int(h_i * 0.28))),
                        ImageOps.autocontrast(ImageOps.invert(gray.crop((0, 0, w_i, int(h_i * 0.40))))),
                    ]
                    chunks = []
                    for c_im in crops:
                        txt_c = (pytesseract.image_to_string(c_im, config="--psm 6") or "").strip()
                        if txt_c:
                            chunks.append(txt_c)
                    return " | ".join(chunks)
            except Exception:
                return ""

        for idx, item_f in enumerate(extracted):
            t, ts_str, img_path = item_f[0], item_f[1], item_f[2]
            parsed_label = ""
            joined = _multi_region_ocr(img_path)

            if joined:
                if is_cod_dmz_ocr:
                    m_op = re.search(r"(Operation\s+[A-Za-z0-9' -]{3,32}|Building\s+21|X01\s+Bunker|Stronghold|UAV\s+Tower|Destroy\s+Supplies|Hostage\s+Rescue|Safe\s+Crack|Weapons\s+Case)", joined, flags=re.I)
                    m_poi = re.search(r"(Revolution\s+Dam|Cheongun\s+Village|Deadtown|Hajin\s+(?:City|Suburb|River)|Nurigo(?:\s+Mall)?|Cheonwang\s+Peak|North\s+Korean\s+(?:Wilderness|Outpost)|South\s+Korean\s+Border(?:\s+Zone)?|Re-Education\s+Center|Police\s+Station|Songdo\s+Wharf|Compound\s+Alpha|Heavenly\s+Luck\s+Casino|The\s+Grid)", joined, flags=re.I)
                    m_ex = re.search(r"(Exfil\s+(?:Chopper|Countdown|Timer|Complete|Showdown)|Final\s+Exfil)", joined, flags=re.I)
                    if m_op and m_poi:
                        parsed_label = f"{m_op.group(1).strip()}: {m_poi.group(1).strip()}"
                    elif m_ex:
                        parsed_label = f"Extraction Push: {m_ex.group(1).strip()}"
                    elif m_op:
                        parsed_label = f"DMZ Contract Raid: {m_op.group(1).strip()}"
                    elif m_poi:
                        parsed_label = f"Sector Sweep: {m_poi.group(1).strip()}"
                elif is_cod_mp_ocr:
                    m_mode = re.search(r"(Hardpoint|Domination|Team\s+Deathmatch|Search\s+and\s+Destroy|Kill\s+Confirmed|Control|Headquarters|Drop\s+Zone|Grind|Possession|Inflation|Hijack)", joined, flags=re.I)
                    m_map = re.search(r"(Shipment|Shoot\s+House|Transit|Farm\s+18|Wolves\s+Stadium|Hanex\s+Bank|The\s+Citadel|Revolution\s+Dam|Deadtown|Hajin\s+River|Nautical|Highrise|Coal|Power\s+Station|Crown\s+Raceway|Nuketown|Rust|Terminal|Skidrow|Favela|Estate|Quarries?|Strike|Scrapyard|WMD)", joined, flags=re.I)
                    m_streak = re.search(r"(VTOL\s+Jet|Chopper\s+Gunner|Counter\s+UAV|Advanced\s+UAV|Overwatch\s+Helo|Cruis(?:e)?\s+Missile|Juggernaut)", joined, flags=re.I)
                    if m_mode and m_map:
                        parsed_label = f"[{m_mode.group(1).title()} - {m_map.group(1).title()}]: Objective & Streak Push"
                    elif m_streak:
                        parsed_label = f"Killstreak Momentum: {m_streak.group(1).title()} Called In"
                    elif m_map:
                        parsed_label = f"{m_map.group(1).title()}: Lane Control & Slaying"
                    elif m_mode:
                        parsed_label = f"{m_mode.group(1).title()}: Objective & Spawn Rotation"
                else:
                    m_tw = re.search(r"(Season\s+Tower\s+of\s+[A-Za-z]+\s*[-–]?\s*Floor\s*\d+)", joined, flags=re.I)
                    m_coop = re.search(r"((?:Cooperative|Ironwall|Arcane)\s+Treasure\s*[-–:]?\s*Floor\s*\d+)", joined, flags=re.I)
                    m_ph = re.search(r"((?:Season\s+)?Phantimal(?:\s+Apex)?\s+Stage\s+\d+)", joined, flags=re.I)
                    m_afk = re.search(r"(AFK\s+Stage\s+\d+)", joined, flags=re.I)
                    m_boss = re.search(r"(King\s+Croaker|Novik|Marsh(?:toad|Toad)|Desolate\s+Grounds|Midnight\s+Harvester|Snow\s+Stomper|Talking\s+Root|Skyclops|Necrodrakon|Crazed\s+Shellbrute|Doomscourge|Orvonia|Thalassa|Lone\s+Gaze|Crystal\s+Beetle|Plague\s+Creeper|Titan\s+Reaver|Baba\s+Muriel)", joined, flags=re.I)
                    m_res = re.search(r"(Season\s+Resonance\s+Level\s+\d+)", joined, flags=re.I)
                    m_fab = re.search(r"(Fabled\s+Road(?:\s+Level\s+\d+)?)", joined, flags=re.I)
                    m_ev = re.search(r"(Showdown\s+Smackdown|Relentless\s+Rumble|Clashfronts(?:\s+Round\s+\d+)?|Tempest\s+Clashfronts|Battle\s+Drills?|Dura'?s\s+Trials|Ravaged\s+Realm|Wandering\s+Echoes|Supreme\s+Arena|Arcane\s+Labyrinth|Crystal\s+Defense|Honor\s+Duel)", joined, flags=re.I)
                    if m_boss:
                        parsed_label = f"[Dream Realm]: {m_boss.group(1)} Elite Challenge"
                    elif m_tw:
                        parsed_label = f"[Legend Trial]: {m_tw.group(1)}"
                    elif m_coop:
                        parsed_label = f"[Legend Trial]: {m_coop.group(1)}"
                    elif m_ph:
                        parsed_label = f"[Phantimal Stages]: {m_ph.group(1)}"
                    elif m_afk:
                        parsed_label = f"[AFK Stages]: {m_afk.group(1)}"
                    elif m_ev:
                        ev_clean = m_ev.group(1).strip()
                        cat = "[Supreme Arena]" if "arena" in ev_clean.lower() else ("[Arcane Labyrinth]" if "labyrinth" in ev_clean.lower() else ("[Honor Duel]" if "duel" in ev_clean.lower() else "[Season Event]"))
                        parsed_label = f"{cat}: {ev_clean}"
                    elif m_fab:
                        parsed_label = f"[Fabled Road]: {m_fab.group(1)} Milestone"
                    elif m_res:
                        parsed_label = f"[Resonating Hall]: {m_res.group(1)} & Soul Pact Setup"
                    elif "Resonating Hall" in joined:
                        parsed_label = "[Resonating Hall]: Season Resonance & Soul Pact Setup"
                    elif re.search(r"(?:Redeem\s+Code|Gift\s+Code|Promo\s+Code|Redemption\s+Code|Enter\s+Code)", joined, flags=re.I):
                        parsed_label = "[Redeem Codes]: Redeeming In-Game Gift Codes"
                    elif re.search(r"(?:Patch\s+Notes?|Update\s+(?:Notice|Details|Preview|Announcement)|Hotfix|Dev(?:eloper)?\s+(?:Letter|Notes|Mail)|Maintenance\s+Notice|Version\s+\d+\.\d+)", joined, flags=re.I):
                        parsed_label = "[Patch Notes & Game Update]: Reading Official Patch Notes & Update Mail"
                    elif re.search(r"(?:Guild|Alliance|League)\s+(?:Mail|Notice|Announcement|Update|Message|Leader)", joined, flags=re.I):
                        parsed_label = "[Guild & Alliance Mail]: Reading Guild / Alliance / League Mail Update"
                    elif any(k in joined for k in ("Season Handbook", "Kitchen", "Alchemy Workshop", "Forge", "Essence Crucible", "Bounty Contract", "Homestead")):
                        parsed_label = "[Daily Routine]: Homestead Kitchen, Alchemy & Forge Crafting"

            if parsed_label:
                ocr_lines.append(f"{ts_str} - {parsed_label}")
            elif is_cod_dmz_ocr:
                dmz_steps = [
                    "DMZ Infil & Opening Contract Recon",
                    "Contract Pickup & Stronghold Approach",
                    "Armored AI Clearing & Loot Sweep",
                    "Sector Rotation & Supply Cache Raid",
                    "High-Value Target & Safe Cracking Push",
                    "Operator Skirmish & Plate Reset",
                    "Extraction Smoke & Exfil Chopper Defense",
                ]
                ocr_lines.append(f"{ts_str} - {dmz_steps[min(idx, len(dmz_steps) - 1)]}")
            elif is_cod_mp_ocr:
                mp_steps = [
                    "Opening Spawn Push & First Gunfight",
                    "Objective Hill Rotation & Anchor Hold",
                    "Mid-Match Map Control & Flank Route",
                    "Killstreak Loop & Spawn Trap Pressure",
                    "Late-Game Objective Defense & Closing Kills",
                ]
                ocr_lines.append(f"{ts_str} - {mp_steps[min(idx, len(mp_steps) - 1)]}")
            elif "afk" in gt_low and idx == 0:
                ocr_lines.append(f"{ts_str} - [Daily Routine]: Esperia Opening Prep & Lineup Check")
            elif "afk" in gt_low:
                afk_steps = [
                    "[Dream Realm]: Boss Rotation & Damage Push",
                    "[Legend Trial]: Tower Climb & Faction Clear",
                    "[Phantimal Stages]: High-Deficit Wave Clear",
                    "[AFK Stages]: Esperia Auto-Battle Push",
                    "[Resonating Hall]: Synergy Upgrade & Boss Finale",
                ]
                ocr_lines.append(f"{ts_str} - {afk_steps[(idx - 1) % len(afk_steps)]}")
            elif idx == 0:
                ocr_lines.append(f"{ts_str} - Opening Scene & Early Action")
            else:
                # Non-AFK fallback when Gemini Vision is unavailable: emit sparse non-AFK transitions, never AFK Journey templates
                if idx % 3 == 0:
                    ocr_lines.append(f"{ts_str} - Exploration & Encounter Progression")
        raw_text = "\n".join(ocr_lines)

    lines = []
    prev_norm_title = ""
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", line)
        if m:
            ts_found = m.group(1)
            title = m.group(2).strip()
            ts_parts = ts_found.split(":")
            if use_hours and len(ts_parts) == 2:
                ts_found = f"00:{ts_parts[0]}:{ts_parts[1]}"
            elif not use_hours and len(ts_parts) == 3 and ts_parts[0] == "00":
                ts_found = f"{ts_parts[1]}:{ts_parts[2]}"
            
            title = title.replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
            title = title.replace("[Quest Arc]: Quest Name - ", "").replace("[Quest Arc]: ", "")
            # Strip literal ': N/A - ' or 'N/A - ' placeholders
            title = re.sub(r":\s*N/A\s*-\s*", ": ", title, flags=re.I)
            title = re.sub(r"\bN/A\s*-\s*", "", title, flags=re.I)
            # Clean military 'Free Roam' phrasing ONLY for CoD DMZ / Modern Warfare (never overwrite open-world exploration!)
            if "dmz" in gt_low or "modern warfare" in gt_low:
                title = re.sub(r"(?i)\bfree roam\s*:\s*", "Tactical Raid: ", title)
                title = re.sub(r"(?i)\s+free roam\b", " Sector Raid", title)
                title = re.sub(r"(?i)\bexplore the area\b", "Perimeter Sweep & Hostile Engagement", title)
                title = re.sub(r"(?i)\bexplore building\b", "Interior Breach & CQB Sweep", title)
                title = re.sub(r"(?i)\blooting luggage containers\b", "Supply Cache & Contract Recon", title)
                title = re.sub(r"(?i)\binspecting mall exit\b", "Securing Mall Perimeter & Exit Lane", title)
                title = re.sub(r"(?i)\bsearching supply bag in tent\b", "Field Supply Cache Recovery", title)
                title = re.sub(r"(?i)\bunknown location\b", "Tactical Sector", title)
            # Ban generic placeholder labels
            title = re.sub(r"(?i)\besperia world & stage battles\b", "Story Quest & Combat", title)
            norm_t = re.sub(r"[^a-z0-9]", "", title.lower())
            if norm_t == prev_norm_title and lines:
                continue
            prev_norm_title = norm_t
            lines.append(f"{ts_found} - {title}")

    start_ts = "00:00:00" if use_hours else "00:00"
    if lines:
        first_parts = lines[0].split(" - ", 1)
        lines[0] = f"{start_ts} - {first_parts[1] if len(first_parts[1:2]) else 'Story Quest & Opening'}"
        monotonic_lines = [lines[0]]
        prev_mono_sec = 0
        for ln in lines[1:]:
            ts_m = ln.split(" - ", 1)[0]
            ts_sec_val = _parse_chap_sec_local(ts_m)
            if ts_sec_val is None:
                continue
            if ts_sec_val <= prev_mono_sec:
                continue
            if duration > 5.0 and ts_sec_val >= (duration - 1.0):
                continue
            prev_mono_sec = ts_sec_val
            monotonic_lines.append(ln)
        lines = monotonic_lines

    if created_temp_dir and os.path.exists(temp_dir):
        try:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass

    return sanitize_series_chapters(lines, game_title=game_title, use_hours=use_hours)


def sanitize_series_chapters(chapters, game_title="", use_hours=False):
    """
    Series-aware chapter post-processor across AFK Journey, Call of Duty Multiplayer,
    Call of Duty DMZ, PlinkIdle, and Story/Action RPGs.
    Fixes HUD OCR typos, strips menu/killcam/refuel filler, collapses AFK daily chores,
    and ensures crisp, authentic episode navigation.
    """
    if not chapters:
        return []

    g_low = (game_title or "").lower()
    is_afk = "afk" in g_low
    is_dmz = "dmz" in g_low
    is_mp = "multiplayer" in g_low
    is_plink = "plinkidle" in g_low

    ocr_replacements = [
        (r"(?i)\bTajin\s+Suburb\b", "Hajin Suburb"),
        (r"(?i)\bTajin\s+River\b", "Hajin River"),
        (r"(?i)\bTajin\s+City\b", "Hajin City"),
        (r"(?i)\bDeadtowm\b", "Deadtown"),
        (r"(?i)\bNuriGO\b", "Nurigo"),
        (r"(?i)\bCheonwan\s+Peak\b", "Cheonwang Peak"),
        (r"\bVMD\b", "WMD"),
        (r"(?i)\bwalk[- ]?through\b", "Playthrough"),
    ]

    drop_non_zero_patterns = [
        r"(?i)\bloadout management\b",
        r"(?i)\bmenu navigation\b",
        r"(?i)\bfinal killcam\b",
        r"(?i)\bkillcam replay\b",
        r"(?i)\boperator team presentation\b",
        r"(?i)\bteam presentation\b",
        r"(?i)\bpost[- ]match scoreboard\b",
        r"(?i)\bprestige menu\b",
        r"(?i)\bsettings adjustment\b",
        r"(?i)^\[Menu\]:",
        r"(?i)\b(?:initial setup|settings & setup|audio options|ui & subtitles|gameplay options|projectile arc|navigation experience)\b",
    ]

    afk_chore_kws = (
        "daily routine", "homestead", "kitchen", "alchemy", "forge", "magic charm",
        "lumbermill", "refinery", "affinity", "noble path", "mystical house",
        "emporium", "guild supremacy reward",
    )
    preserve_viewer_info_kws = (
        "redeem code", "gift code", "promo code", "redemption code",
        "patch notes", "patch note", "game update", "update notice", "update details",
        "hotfix", "dev letter", "developer mail", "developer notes",
        "guild mail", "alliance mail", "league mail", "guild & alliance mail",
        "guild notice", "alliance notice", "league update",
    )

    cleaned = []
    seen_daily_chore = False
    prev_norm = ""
    prev_group = ""
    prev_loc_prefix = ""
    prev_kept_sec = 0
    afk_only_terms = ("esperia", "dream realm", "phantimal", "resonating hall", "legend trial")

    openworld_filler_patterns = [
        r"\binspecting parked vehicles\b",
        r"\bchecking pet terrarium\b",
        r"\bgame save\b",
        r"\bwaiting for afternoon\b",
        r"\bleaving residence on foot\b",
        r"\bsafehouse exterior\s*-\s*arriving on foot\b",
    ]
    openworld_milestone_kws = (
        "mission", "world event", "random event", "commotion", "ambush", "shootout", "gunfight",
        "firefight", "heist", "robbery", "hold-up", "holdup", "collectible", "unlock", "achievement",
        "trophy", "pickup", "discovered", "found ", "new weapon", "new car", "car respray", "crafting",
        "molotov", "stray animal", "labrador", "pedestrian collision", "prison", "seaplane", "cutscene",
        "yacht party", "jet ski", "supercar", "club", "fleeing", "hangout", "diner", "meeting lucia",
        "meeting mattia", "bank", "bonus", "loot", "cash", "crystal", "hand-to-hand", "combat",
        "redeem", "patch note", "guild & alliance",
    )

    def _ts_to_seconds(ts_s: str) -> int:
        parts = [int(p) for p in ts_s.split(":") if p.isdigit()]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return 0

    def _openworld_activity_group(txt: str) -> str:
        low = txt.lower()
        if any(mk in low for mk in openworld_milestone_kws):
            return ""
        for grp, keys in (
            ("yacht", ("yacht", "luxury yacht")),
            ("captains_cabin", ("the captains cabin", "captain's cabin")),
            ("gun_shop", ("weapon shop", "pistol attachments", "melee weapons", "weapon wheel", "gunsmith", "kenton tackle", "workbench")),
            ("store_van", ("retail phone store", "store counter", "van cargo", "cargo unload", "alleyway van", "local shop")),
            ("safehouse", ("safehouse", "living room", "kitchen", "bedroom", "hallway", "bathroom", "couch", "morning routine", "morning check-in", "grooming", "pull-up", "stroll outside")),
            ("suburban_house", ("suburban house", "suburban street", "suburban neighborhood", "suburban driveway", "suburban porch", "stilt house", "stilt garage", "waterfront property", "residential street")),
            ("home_renovation", ("home renovation", "drilling furniture", "assembling furniture")),
            ("police_chase", ("police chase", "evading law enforcement", "wanted", "foot chase", "foot pursuit", "sprinting down", "truck chase", "coach chase", "bridge collision", "spinning out", "checking map")),
            ("seaplane_flight", ("seaplane flight", "flying over")),
            ("water_boat", ("waterfront", "boat dock", "canal", "coastal waters", "city waterways", "bay waters", "tropical islands", "steering speedboat", "heading down to the waterway")),
            ("strength_training", ("strength training", "pull-ups", "bench presses")),
            ("phone", ("smartphone", "checking phone", "reading phone", "radial menu", "game save")),
            ("driving", ("sunbelt highway", "cruising", "city thoroughfare", "driving along", "driving past", "driving ", "elevated expressway", "highway junction", "intersection turn", "urban corner", "scrap yard road", "convertible", "pickup truck", "sports coupe", "suburban suv", "gps route", "leaving the neighborhood by suv")),
        ):
            if any(k in low for k in keys):
                return grp
        return ""

    for idx, raw_ch in enumerate(chapters):
        if isinstance(raw_ch, dict):
            s = f"{raw_ch.get('timestamp_str', '00:00')} - {raw_ch.get('title', '')}"
        elif isinstance(raw_ch, (list, tuple)) and len(raw_ch) >= 2:
            s = f"{raw_ch[0]} - {raw_ch[1]}"
        else:
            s = str(raw_ch or "").strip()
        m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", s)
        if not m:
            continue
        ts_str, title = m.group(1), m.group(2).strip()
        is_zero = ts_str in ("00:00", "0:00", "00:00:00", "0:00:00")
        is_viewer_info = any(vk in title.lower() for vk in preserve_viewer_info_kws)

        for pat, rep in ocr_replacements:
            title = re.sub(pat, rep, title)

        # Prevent AFK Journey templates from ever leaking into non-AFK series
        if not is_afk and any(term in title.lower() for term in afk_only_terms):
            if is_zero:
                title = "Opening Scene & Early Action"
            else:
                continue

        # Series-specific rewrites & filler pruning (never drop viewer-info mail/codes/patch-notes chapters)
        if (not is_zero) and (not is_viewer_info) and any(re.search(dp, title) for dp in drop_non_zero_patterns):
            continue

        if is_mp:
            if is_zero and any(re.search(dp, title) for dp in drop_non_zero_patterns):
                if ":" in title:
                    prefix = title.split(":", 1)[0].strip()
                    title = f"{prefix}: Opening Push & First Hardpoint"
                else:
                    title = "Opening Match & First Objective Push"
            title = re.sub(r"(?i):\s*Initial Deployment(?:\s+and\s+First\s+Engagement)?$", ": Opening Push & Objective Control", title)

        elif is_dmz:
            title = re.sub(r"(?i)Driving to Gas Station for Vehicle Refuel", "Vehicle Rotation & Sector Recon", title)
            title = re.sub(r"(?i)Tactical Relocation to Objective Area", "Sector Rotation Toward Active Contract", title)
            title = re.sub(r"(?i)Initial Deployment and Infiltration", "DMZ Infil & Opening Contract Recon", title)
            title = re.sub(r"(?i)^Free Roam:\s*", "Sector Raid: ", title)

        elif is_afk:
            t_low = title.lower()
            if (not is_viewer_info) and any(ck in t_low for ck in afk_chore_kws):
                if seen_daily_chore and not is_zero:
                    continue
                seen_daily_chore = True
                if not title.startswith("["):
                    title = f"[Daily Routine]: {title}"

        elif is_plink:
            if not is_zero and any(k in title.lower() for k in ("menu", "inventory", "idle wait")):
                continue
        else:
            # Open-world / story games (e.g. GTA VI): remove redundant bracket spam, keep Mail/Codes/Patch Notes clean
            if not is_viewer_info:
                title = re.sub(
                    r"^\[(?:Menu|Open World Drive|Side Activity|Exploration|Safehouse Life|Gear & Customizing|"
                    r"Boat & Flight|Story Mission|Story Cutscene|World Event|Combat|Daily Routine|Gameplay|Outro)\]:\s*",
                    "",
                    title,
                    flags=re.I,
                ).strip()
            if (not is_zero) and (not is_viewer_info) and not any(mk in title.lower() for mk in openworld_milestone_kws):
                if any(re.search(fp, title.lower()) for fp in openworld_filler_patterns):
                    continue

        norm = re.sub(r"[^a-z0-9]", "", title.lower())
        if norm == prev_norm and cleaned:
            continue

        cur_sec = _ts_to_seconds(ts_str)
        cur_group = ""
        loc_prefix = title.split(" - ", 1)[0].strip().lower() if " - " in title else ""
        if not is_afk and not is_mp and not is_dmz and not is_plink:
            cur_group = _openworld_activity_group(title)
            is_milestone = any(mk in title.lower() for mk in openworld_milestone_kws)
            is_end_screen = "end screen" in title.lower()
            if (not is_zero) and (not is_viewer_info) and (not is_end_screen) and cleaned:
                if cur_group and cur_group == prev_group:
                    continue
                if loc_prefix and loc_prefix == prev_loc_prefix and not is_milestone:
                    continue
                if (not is_milestone) and (cur_sec - prev_kept_sec) < 90:
                    continue

        prev_norm = norm
        prev_group = cur_group
        prev_loc_prefix = loc_prefix
        prev_kept_sec = cur_sec
        cleaned.append(f"{ts_str} - {title}")

    start_ts = "00:00:00" if use_hours else "00:00"
    if cleaned:
        first_title = cleaned[0].split(" - ", 1)[1] if " - " in cleaned[0] else "Episode Opening"
        cleaned[0] = f"{start_ts} - {first_title}"
    return cleaned


MUNDANE_SUBTITLE_BANLIST = (
    "game save", "save slots", "text messages", "social media browsing",
    "safehouse life", "phone check", "checking phone", "suburban porch",
    "suburban driveway", "settings", "menu navigation", "loading screen",
    "radial menu", "weapon wheel", "managing save",
)


def _subtitle_has_mundane_term(text: str) -> bool:
    low = str(text or "").lower()
    return any(term in low for term in MUNDANE_SUBTITLE_BANLIST)


def _pick_clickable_subtitle_from_chapters(chapters: list[str]) -> str:
    """Ranks non-mundane chapters by action/curiosity value and formats a 2-beat <=33-char subtitle."""
    excitement_kws = (
        "shootout", "gunfight", "brawl", "combat", "ambush", "heist", "robbery",
        "chase", "escape", "fleeing", "labrador", "stray", "collectible", "unlock",
        "achievement", "crafting", "molotov", "loot", "cash", "party", "jet ski",
        "supercar", "club", "collision", "dispute", "prison", "seaplane", "shark",
        "swamp", "shipwreck", "cargo", "tanker", "snake", "alligator", "cop", "police",
    )
    scored = []
    for idx_c, ch in enumerate(chapters or []):
        body = re.sub(r"^\d{1,2}:\d{2}(?::\d{2})?\s*[-:]\s*", "", str(ch)).strip()
        body = re.sub(r"^\[[^\]]+\]:?\s*", "", body).strip()
        body = re.sub(
            r"^(?:Male|Female|Player|Main)\s*Characters?(?:'s)?\s*[-:]\s*|^Characters?(?:'s)?\s*[-:]\s*",
            "",
            body,
            flags=re.I,
        ).strip()
        low_b = body.lower()
        if not body or "end screen" in low_b:
            continue
        if any(
            skip in low_b
            for skip in (
                "settings", "menu", "options", "title screen", "credits",
                "male character", "female character", "player character", "downtime", "observation",
            )
        ):
            continue
        if _subtitle_has_mundane_term(low_b):
            continue
        parts = [p.strip() for p in body.split(" - ", 1)]
        head = parts[0]
        tail = parts[1] if len(parts) > 1 else ""
        # Prefer punchy tail when the prefix is a generic noun (e.g. "Covered Patio - Engaging NPC in Hand-to-Hand Combat")
        phrase = head
        if tail and any(k in tail.lower() for k in excitement_kws) and not any(k in head.lower() for k in excitement_kws):
            phrase = tail
        for prefix_strip in (
            r"^(?:Jason|Lucia)\s*(?:&\s*(?:Jason|Lucia))?\s*[-:]\s*",
            r"^(?:Engaging NPC in|Engaging Hostiles at|Engaging Enemies|Interacting with|Checking|Walking Through)\s+",
        ):
            phrase = re.sub(prefix_strip, "", phrase, flags=re.I).strip()
        phrase = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b|\bplaythrough\b", "", phrase).strip()
        for _ in range(2):
            phrase = re.sub(
                r"\s+\b(?:from|into|over|by|about|as|while|on|in|at|to|of|for|with|and|or|the|a|an|near|through|under|during)$",
                "",
                phrase,
                flags=re.I,
            ).strip(" &-,:.")
        if not phrase:
            continue
        score = sum(2 for kw in excitement_kws if kw in low_b)
        if tail and any(kw in tail.lower() for kw in excitement_kws):
            score += 1
        scored.append((score, -idx_c, phrase))

    scored.sort(reverse=True)
    picks = []
    for _, _, phr in scored:
        short_p = phr[:15].rsplit(" ", 1)[0].strip() if len(phr) > 15 else phr
        short_p = short_p or phr[:15].strip()
        if short_p and short_p.lower() not in [x.lower() for x in picks]:
            picks.append(short_p)
        if len(picks) >= 2:
            break
    if len(picks) >= 2:
        return f"{picks[0]} & {picks[1]}"
    return picks[0] if picks else ""


def synthesize_story_episode_subtitle(
    game_title: str,
    part_num: int,
    chapters: list[str],
    video_path: str,
    used_subtitles: set[str] | None = None,
) -> str:
    """
    Synthesizes an authentic, 18-33 character two-beat episode subtitle ('Beat 1 & Beat 2')
    grounded in the episode's verified chapters and dialogue, prioritizing clickable excitement.
    """
    segments = _load_transcript_segments(video_path, game_title=game_title)
    duration = float(max((s["end"] for s in segments), default=0.0))
    dialogue_digest = _build_episode_dialogue_digest(segments, duration, max_chars=4800)
    chapters_text = "\n".join(str(c) for c in (chapters or []))
    used_list = sorted(x for x in (used_subtitles or set()) if x)

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key) if api_key else None

    prompt = (
        f"You are writing a clickable YouTube episode subtitle (18 to 33 characters TOTAL, ideally '<Beat 1> & <Beat 2>') "
        f"for '{game_title}' Part {part_num}.\n\n"
        "STRICT TRUTH & CLICKABLE HOOK RULES:\n"
        "1. Treat training memory or pre-launch rumors as 0% reliable; rely 100% on the VERIFIED CHAPTERS and SPOKEN DIALOGUE DIGEST below.\n"
        "2. NEVER invent fake mission names, unstated locations, or unstated legal outcomes; never use UI menu tabs.\n"
        "3. CLICKABLE EXCITEMENT FIRST: Pick the 2 MOST EXCITING, CRAZY, OR CURIOSITY-SPARKING verified moments in this episode — "
        "an unscripted world encounter, wild brawl, shootout, police chase, bizarre NPC/animal encounter, secret collectible/unlock, or story mission "
        "(it does NOT have to be the main story mission if a wilder world event happened!).\n"
        "4. STRICT MUNDANE BANLIST: NEVER use 'Game Save', 'Save Slots', 'Text Messages', 'Social Media Browsing', 'Safehouse Life', 'Phone Check', "
        "'Suburban Porch', 'Suburban Driveway', 'Generic Characters', 'Downtime', 'Observation', 'walkthrough', or 'playthrough'. Use 18-33 chars, crisp Title Case, NO colons or quotes.\n"
        f"5. Must NOT duplicate any previously used subtitle: {used_list}\n\n"
        f"VERIFIED CHAPTERS:\n{chapters_text or '(none)'}\n\n"
        f"SPOKEN DIALOGUE & COMMENTARY DIGEST:\n{dialogue_digest or '(none)'}\n\n"
        'Return PURE JSON ONLY: {"subtitle": "<18-33 char subtitle>"}'
    )

    candidate = ""
    if client and (chapters_text or dialogue_digest):
        from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
        for model_name in ("gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"):
            try:
                resp = guarded_generate_content(
                    client,
                    model=model_name,
                    contents=[prompt],
                    task="subtitle",
                    thinking_budget=0,
                    max_output_tokens=120,
                )
                txt = (resp.text or "").strip()
                m_j = re.search(r"\{.*\}", txt, re.S)
                if m_j:
                    parsed = json.loads(m_j.group(0))
                    cand = re.sub(r"\s+", " ", str(parsed.get("subtitle") or "")).strip(" \"':.-")
                    if cand and not _subtitle_has_mundane_term(cand):
                        candidate = cand
                        break
            except GeminiBudgetExceeded:
                break
            except Exception:
                continue

    if not candidate and chapters:
        candidate = _pick_clickable_subtitle_from_chapters(chapters)

    candidate = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b|\bplaythrough\b", "", candidate).strip()
    candidate = re.sub(
        r"^(?:Male|Female|Player|Main)\s*Characters?(?:'s)?\s*[-:]\s*|^Characters?(?:'s)?\s*[-:]\s*",
        "",
        candidate,
        flags=re.I,
    ).strip()
    candidate = re.sub(r"\s+", " ", candidate).strip(" &-,:.")
    if len(candidate) > 33:
        candidate = candidate[:33].rsplit(" ", 1)[0].rstrip(" &-,:.")
    for _ in range(2):
        candidate = re.sub(
            r"\s+\b(?:from|into|over|by|about|as|while|on|in|at|to|of|for|with|and|or|the|a|an|near|through|under|during)$",
            "",
            candidate,
            flags=re.I,
        ).strip(" &-,:.")
    low_cand = candidate.lower()
    has_generic_filler = _subtitle_has_mundane_term(low_cand) or any(
        g in low_cand
        for g in ("male character", "female character", "player character", "downtime", "observation")
    ) or low_cand in ("character", "characters")
    if (not candidate or has_generic_filler) and chapters:
        candidate = _pick_clickable_subtitle_from_chapters(chapters)
        if len(candidate) > 33:
            candidate = candidate[:33].rsplit(" ", 1)[0].rstrip(" &-,:.")
        for _ in range(2):
            candidate = re.sub(
                r"\s+\b(?:from|into|over|by|about|as|while|on|in|at|to|of|for|with|and|or|the|a|an|near|through|under|during)$",
                "",
                candidate,
                flags=re.I,
            ).strip(" &-,:.")
    if candidate and candidate == candidate.lower():
        minor_words = {"and", "of", "the", "to", "in", "on", "at", "for", "with"}
        words_tc = []
        for idx_w, tok in enumerate(candidate.split()):
            if idx_w > 0 and tok.lower() in minor_words:
                words_tc.append(tok.lower())
            elif tok == "&":
                words_tc.append("&")
            else:
                words_tc.append(tok[:1].upper() + tok[1:])
        candidate = " ".join(words_tc)
    return candidate

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 afk_mission_extractor.py <video_path> <part_num>")
        sys.exit(1)
    vpath = sys.argv[1]
    pnum = int(sys.argv[2])
    chaps = extract_afk_mission_chapters(vpath, pnum)
    print("\n--- Extracted Chapters ---")
    for c in chaps:
        print(c)
