#!/usr/bin/env python3
"""
Silent Archive In-Game Vision & OCR Extraction Engine
=====================================================
Extracts real, on-screen ground-truth quest names, objectives, boss names,
and regional milestones directly from gameplay keyframes using:
1. Local Tesseract OCR on targeted HUD regions.
2. Google Gemini Vision API for high-level semantic scene comprehension.
"""

import os
import sys
import json
import re
import subprocess
import urllib.request
import urllib.error
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TESSERACT_BIN = "/opt/homebrew/bin/tesseract"
if not os.path.exists(TESSERACT_BIN):
    # Fallback to system which
    import shutil
    TESSERACT_BIN = shutil.which("tesseract") or "tesseract"

def load_gemini_key():
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    env_file = os.path.join(BASE_DIR, ".env")
    if not key and os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if line.startswith("GEMINI_API_KEY=") or line.startswith("GOOGLE_API_KEY="):
                    key = line.strip().split("=", 1)[1].strip(' "\'')
                    if key:
                        break
    return key

def clean_extracted_text(text):
    """Sanitizes OCR text and strips forbidden terms."""
    if not text:
        return ""
    # Strip forbidden terms
    text = re.sub(r'(?i)\bwalk[- ]?through\b', 'Playthrough', text)
    text = re.sub(r'(?i)\bwalkthru\b', 'Playthrough', text)
    # Remove junk characters but preserve common quest punctuation like &, +, /, and parentheses
    text = re.sub(r'[\r\n]+', ' ', text)
    text = re.sub(r'[^a-zA-Z0-9\s:,\.\-\'!\?&+/\(\)]', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

VISION_OCR_BIN = os.path.join(BASE_DIR, "bin", "vision_ocr_mac")
_VISION_OCR_DISABLED = bool(os.environ.get("XPC_SERVICE_NAME"))


def _pytesseract_ocr_gray_or_inv(img_path: str, psm: int = 6) -> str:
    """Fast multi-pass Tesseract OCR (preprocessed autocontrast + inverted high-contrast)."""
    best = ""
    try:
        import pytesseract
        with Image.open(img_path) as im:
            gray = ImageOps.autocontrast(im.convert("L"))
            w, h = gray.size
            if w < 600:
                gray = gray.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
            t1 = clean_extracted_text(pytesseract.image_to_string(gray, config=f"--psm {psm}") or "")
            best = t1
            alpha1 = sum(c.isalpha() for c in t1)
            if alpha1 < 12:
                inv = ImageOps.autocontrast(ImageOps.invert(gray))
                t2 = clean_extracted_text(pytesseract.image_to_string(inv, config=f"--psm {psm}") or "")
                if sum(c.isalpha() for c in t2) > alpha1:
                    best = t2
    except Exception:
        pass
    if best:
        return best
    try:
        cmd = [TESSERACT_BIN, img_path, "stdout", "--psm", str(psm)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        if res.returncode == 0 and res.stdout.strip():
            return clean_extracted_text(res.stdout)
    except Exception:
        pass
    return ""


def run_local_ocr_on_image(image_path, psm=6):
    """
    Executes launchd-safe local OCR on a HUD crop:
    1. When running interactively (no XPC_SERVICE_NAME), tries native Apple Vision Neural Engine (`bin/vision_ocr_mac`)
       once; automatically disables if headless ANE hangs/fails.
    2. Preprocessed multi-pass Tesseract OCR (autocontrast + inverted pass) — never hangs in launchd.
    """
    global _VISION_OCR_DISABLED
    if not os.path.exists(image_path):
        return ""

    if not _VISION_OCR_DISABLED and os.path.exists(VISION_OCR_BIN) and os.access(VISION_OCR_BIN, os.X_OK):
        try:
            res = subprocess.run([VISION_OCR_BIN, image_path], capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and res.stdout.strip():
                cleaned = clean_extracted_text(res.stdout)
                if len(cleaned) >= 3:
                    return cleaned
        except Exception:
            _VISION_OCR_DISABLED = True

    return _pytesseract_ocr_gray_or_inv(image_path, psm=psm)

import difflib

HUD_PROFILES_FILE = os.path.join(BASE_DIR, "hud_profiles.json")
GAME_MISSIONS_DB_FILE = os.path.join(BASE_DIR, "game_missions_db.json")

def load_hud_profiles():
    if os.path.exists(HUD_PROFILES_FILE):
        try:
            with open(HUD_PROFILES_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def load_missions_db():
    if os.path.exists(GAME_MISSIONS_DB_FILE):
        try:
            with open(GAME_MISSIONS_DB_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def fuzzy_match_quest(text, game_title, cutoff=0.86):
    """Matches noisy OCR text against ground truth game missions database."""
    if not text or len(text) < 4:
        return text
    if "grand theft auto vi" in (game_title or "").lower():
        return text
    db = load_missions_db()
    for g_key, g_data in db.items():
        if g_key.lower() in game_title.lower() or game_title.lower() in g_key.lower():
            known_quests = g_data.get("quests", []) + g_data.get("bosses", [])
            matches = difflib.get_close_matches(text, known_quests, n=1, cutoff=cutoff)
            if matches:
                return matches[0]
    return text

def update_missions_db(game_title, quests=None, bosses=None, locations=None):
    """
    Dynamically and persistently updates game_missions_db.json with newly discovered
    ground-truth quests, boss encounters, and regional locations as new series are processed.
    """
    if not game_title:
        return False
    
    db = load_missions_db()
    
    # Locate existing game or create new entry
    matched_key = None
    for k in db.keys():
        if k.lower() == game_title.lower() or k.lower() in game_title.lower() or game_title.lower() in k.lower():
            matched_key = k
            break
    
    if not matched_key:
        matched_key = game_title.strip()
        db[matched_key] = {
            "quests": [],
            "bosses": [],
            "locations": []
        }
    
    entry = db[matched_key]
    entry.setdefault("quests", list(entry.get("missions", [])))
    entry.setdefault("bosses", [])
    entry.setdefault("locations", [])
    changed = False

    def sanitize_item(s):
        if not s or not isinstance(s, str):
            return None
        s = clean_extracted_text(s)
        s = re.sub(r'(?i)\bwalk[- ]?through\b', 'Playthrough', s)
        s = re.sub(r'(?i)\bwalkthru\b', 'Playthrough', s)
        banned = ["null", "none", "unknown", "gameplay", "mission", "objective", "progress", "tactical milestone", "tactical engagement"]
        if s.lower() in banned or len(s) < 3:
            return None
        return s

    if quests:
        for q in quests:
            sq = sanitize_item(q)
            if sq and sq not in entry["quests"] and not any(sq.lower() == existing.lower() for existing in entry["quests"]):
                entry["quests"].append(sq)
                changed = True

    if bosses:
        for b in bosses:
            sb = sanitize_item(b)
            if sb and sb not in entry["bosses"] and not any(sb.lower() == existing.lower() for existing in entry["bosses"]):
                entry["bosses"].append(sb)
                changed = True

    if locations:
        for loc in locations:
            sl = sanitize_item(loc)
            if sl and sl not in entry["locations"] and not any(sl.lower() == existing.lower() for existing in entry["locations"]):
                entry["locations"].append(sl)
                changed = True

    if changed:
        try:
            with open(GAME_MISSIONS_DB_FILE, "w") as f:
                json.dump(db, f, indent=2)
            print(f"📘 [MISSIONS DB SYNC] Persisted new campaign data for '{matched_key}'")
            return True
        except Exception as e:
            print(f"[MISSION DB SAVE ERROR] {e}")
    
    return False

def update_hud_profiles(game_title, hud_regions=None):
    """
    Dynamically and persistently updates hud_profiles.json with HUD bounding boxes
    [xmin, ymin, xmax, ymax] as new series or layout variants are detected.
    """
    if not game_title:
        return False
    
    profiles = load_hud_profiles()
    
    # Locate existing game or create new entry
    matched_key = None
    for k in profiles.keys():
        if k.lower() == game_title.lower() or k.lower() in game_title.lower() or game_title.lower() in k.lower():
            matched_key = k
            break
            
    if not matched_key:
        matched_key = game_title.strip()
        profiles[matched_key] = {
            "quest_log": [0.68, 0.05, 0.98, 0.35],
            "boss_bar": [0.25, 0.02, 0.75, 0.15],
            "dialogue": [0.20, 0.75, 0.80, 0.95],
            "top_left": [0.02, 0.04, 0.35, 0.22]
        }
        changed = True
    else:
        changed = False

    if hud_regions and isinstance(hud_regions, dict):
        for region_name, box in hud_regions.items():
            if isinstance(box, (list, tuple)) and len(box) == 4:
                if all(0.0 <= c <= 1.0 for c in box) and box[2] > box[0] and box[3] > box[1]:
                    profiles[matched_key][region_name] = [round(float(c), 3) for c in box]
                    changed = True

    if changed:
        try:
            with open(HUD_PROFILES_FILE, "w") as f:
                json.dump(profiles, f, indent=2)
            print(f"🎯 [HUD PROFILE SYNC] Persisted calibrated HUD profile for '{matched_key}'")
            return True
        except Exception as e:
            print(f"[HUD PROFILE SAVE ERROR] {e}")

    return False

def discover_and_register_new_game(game_title):
    """
    Autonomous Discovery Engine:
    When an unknown game series is fed into the pipeline, queries Gemini to discover
    its authentic campaign quest progression, major bosses, locations, and typical HUD layout,
    then persistently initializes both game_missions_db.json and hud_profiles.json.
    """
    api_key = load_gemini_key()
    if not api_key:
        return False

    try:
        from gemini_cost_guard import GeminiBudgetExceeded, guarded_rest_generate_content
        prompt = (
            f"Provide authentic campaign quests, bosses, locations, and HUD layout for the video game '{game_title}'. "
            "Return PURE JSON ONLY with keys:\n"
            "- 'quests': list of 8-12 authentic main story/campaign quest or stage names (never generic, no walkthrough terms)\n"
            "- 'bosses': list of 4-8 major boss or encounter names\n"
            "- 'locations': list of 5-8 authentic in-game zones, cities, or areas\n"
            "- 'hud_regions': dict with 'quest_log' [xmin, ymin, xmax, ymax], 'boss_bar' [xmin, ymin, xmax, ymax], 'dialogue' [xmin, ymin, xmax, ymax] as normalized floats between 0.0 and 1.0\n"
            "Return PURE JSON ONLY with no markdown backticks."
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}
        }
        data = guarded_rest_generate_content(
            api_key,
            "gemini-2.5-flash",
            payload,
            task="game_discovery",
            thinking_budget=0,
            max_output_tokens=768,
            timeout=15,
        )
        content = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(content)

        q_list = parsed.get("quests", [])
        b_list = parsed.get("bosses", [])
        l_list = parsed.get("locations", [])
        hud_dict = parsed.get("hud_regions", {})

        update_missions_db(game_title, quests=q_list, bosses=b_list, locations=l_list)
        update_hud_profiles(game_title, hud_regions=hud_dict)
        print(f"🌟 [AUTO-DISCOVERY COMPLETE] Registered brand-new game series: '{game_title}' ({len(q_list)} quests, {len(b_list)} bosses)")
        return True
    except Exception as e:
        print(f"[AUTO-DISCOVERY NOTE] Could not query Gemini for '{game_title}': {e}")

    # Fallback initialization if API fails
    update_missions_db(game_title, quests=[f"{game_title} Awakening", f"{game_title} Deep Expedition", f"{game_title} Climax"])
    update_hud_profiles(game_title)
    return True

def get_or_discover_game_data(game_title):
    """
    Guarantees that game_title has an active entry in game_missions_db.json and hud_profiles.json.
    """
    db = load_missions_db()
    for g_key, g_data in db.items():
        if g_key.lower() == game_title.lower() or g_key.lower() in game_title.lower() or game_title.lower() in g_key.lower():
            if not g_data.get("quests") and g_data.get("missions"):
                g_data["quests"] = list(g_data["missions"])
            if g_data.get("quests"):
                return g_key, g_data

    # Not found or empty — auto-discover and register
    discover_and_register_new_game(game_title)
    db = load_missions_db()
    return game_title, db.get(game_title, {})

def detect_boss_health_bar(image_path):
    """
    Universal multi-game Boss Health-Bar & Encounter Detector (works across PC, Console, and Mobile RPG/Action games):
    Inspects the top-center HUD band (x: 22%..78%, y: 2%..15%) for elongated crimson/scarlet/amber
    health bar structures. Returns True if an active boss bar is detected.
    """
    if not image_path or not os.path.exists(image_path):
        return False
    try:
        import numpy as np
        with Image.open(image_path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            band = rgb.crop((int(w * 0.22), int(h * 0.02), int(w * 0.78), int(h * 0.15))).resize((240, 48), Image.Resampling.BILINEAR)
            arr = np.array(band, dtype=np.float32)
            r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
            # Detect vivid red/crimson or bright gold boss health bar pixels
            crimson_mask = (r > 155) & (r > g * 1.65) & (r > b * 1.65)
            gold_mask = (r > 185) & (g > 135) & (b < 95) & ((r - b) > 100)
            ratio = float((crimson_mask | gold_mask).sum()) / float(240 * 48)
            return 0.035 <= ratio <= 0.45
    except Exception:
        return False


def crop_hud_regions(image_path, output_dir, game_title="Default"):
    """
    Crops game HUD regions using game-specific coordinates AND aspect-ratio auto-adaptation
    (Widescreen 16:9 PC/Console vs. Portrait 9:16 Mobile).
    Applies 2x Lanczos Super-Resolution + HUD luminance/contrast enhancement for sharp OCR.
    """
    os.makedirs(output_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(image_path))[0]
    cropped_regions = {}

    profiles = load_hud_profiles()
    profile = dict(profiles.get("Default", {
        "quest_log": [0.65, 0.05, 0.98, 0.38],
        "boss_bar": [0.25, 0.02, 0.75, 0.15],
        "dialogue": [0.20, 0.75, 0.80, 0.95],
        "top_left": [0.02, 0.04, 0.35, 0.25]
    }))
    for k, p in profiles.items():
        if k.lower() in game_title.lower():
            profile = dict(p)
            break

    try:
        with Image.open(image_path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            is_portrait = h > w

            # Aspect-ratio adaptation: if portrait 9:16 mobile frame vs widescreen 16:9 PC/Console frame
            if is_portrait:
                profile.setdefault("center_banner", [0.08, 0.18, 0.92, 0.36])
                profile["boss_bar"] = [0.12, 0.03, 0.88, 0.16]
            else:
                profile.setdefault("center_banner", [0.22, 0.12, 0.78, 0.28])

            for region_name in ("quest_log", "boss_bar", "dialogue", "top_left", "top_right", "bottom_right", "center_banner"):
                box_coords = profile.get(region_name)
                if not isinstance(box_coords, (list, tuple)) or len(box_coords) != 4:
                    continue
                box = (
                    int(w * box_coords[0]),
                    int(h * box_coords[1]),
                    int(w * box_coords[2]),
                    int(h * box_coords[3])
                )
                crop_rgb = rgb.crop(box)
                cw, ch = crop_rgb.size
                # 2x Lanczos Super-Resolution when HUD crop is small (< 900px wide)
                if cw < 900:
                    crop_rgb = crop_rgb.resize((cw * 2, ch * 2), Image.Resampling.LANCZOS)
                crop_rgb = ImageEnhance.Contrast(crop_rgb).enhance(1.45)
                crop_rgb = ImageEnhance.Sharpness(crop_rgb).enhance(1.65)
                out_path = os.path.join(output_dir, f"{base_name}_hud_{region_name}.jpg")
                crop_rgb.save(out_path, quality=95)
                cropped_regions[region_name] = out_path

    except Exception as e:
        print(f"[HUD CROP ERROR] {e}")

    return cropped_regions

def analyze_keyframe_with_gemini(image_path, game_title):
    """Passes keyframe to Gemini 2.5 Flash for semantic game HUD/objective extraction."""
    api_key = load_gemini_key()
    if not api_key:
        return None

    import base64
    try:
        with open(image_path, "rb") as f:
            b64_data = base64.b64encode(f.read()).decode("utf-8")

        prompt = (
            f"You are the Game Vision Analyst for '{game_title}'. "
            "Examine this gameplay screenshot carefully. Extract only what is visibly shown on screen.\n"
            "CRITICAL GROUNDING RULE: Treat any prior training memory or pre-launch rumors about brand-new releases as 0% reliable. "
            "Rely 100% on visible HUD text, subtitles, UI overlays, street/business signage, menus, and character/vehicle/environment details "
            "actually visible in this frame. Actively recognize non-mission open-world gameplay too (random dynamic world events, street commotions, "
            "cruising/driving/boating/flying, weapon/car shop customization, safehouse activities like reading books/working out/repairs, police chases). "
            "If no formal quest title is explicitly shown on screen, return null for active_quest_title rather than guessing.\n"
            "Return a JSON object with the following keys:\n"
            "- active_quest_title: The exact mission/quest name displayed in the HUD (or null if non-mission sandbox play or none shown)\n"
            "- activity_type: One of 'Story Mission', 'World Event', 'Open World Drive', 'Side Activity', 'Gear & Customizing', 'Exploration', or 'Cutscene'\n"
            "- visible_ui_text: Verbatim key text read from top-left help prompts, bottom subtitles, top-right cash/wanted/weapon HUD, shop/book menus, or signs (or null)\n"
            "- current_objective: Specific visible objective, interaction prompt, or current non-mission activity\n"
            "- location_name: Zone, street, shop, safehouse, or landmark name visibly shown on screen (or null if not shown)\n"
            "- boss_or_enemy: Name of prominent enemy/boss if present (or null)\n"
            "- visual_summary: A 1-sentence concise description of the scene\n"
            "Return PURE JSON ONLY with no markdown backticks."
        )

        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {
                        "inlineData": {
                            "mimeType": "image/jpeg",
                            "data": b64_data
                        }
                    }
                ]
            }],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json"
            }
        }

        from gemini_cost_guard import GeminiBudgetExceeded, guarded_rest_generate_content
        for _m_name in ("gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"):
            try:
                data = guarded_rest_generate_content(
                    api_key,
                    _m_name,
                    payload,
                    task="game_ground_truth",
                    thinking_budget=0,
                    max_output_tokens=384,
                    timeout=15,
                )
                content = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(content)
                return parsed
            except GeminiBudgetExceeded:
                return None
            except Exception:
                continue
    except Exception as e:
        # Fallback or quota warning
        return None

def extract_game_ground_truth(keyframes, game_title, temp_dir, use_gemini_vision=True):
    """
    Extracts high-fidelity ground truth from a list of keyframe dicts:
    [{'timestamp_sec': int, 'timestamp_str': str, 'file_path': str}]
    Automatically discovers and updates campaign database and HUD profiles.
    """
    os.makedirs(temp_dir, exist_ok=True)
    # Ensure game has an active entry or auto-discover for new series
    get_or_discover_game_data(game_title)
    findings = []

    for kf in keyframes:
        fpath = kf["file_path"]
        ts_sec = kf.get("timestamp_sec", 0)
        ts_str = kf.get("timestamp_str", "00:00:00")

        frame_data = {
            "timestamp_sec": ts_sec,
            "timestamp_str": ts_str,
            "quest_ocr": "",
            "boss_ocr": "",
            "gemini_data": None
        }

        # 1. Local OCR extraction on HUD crops with game-specific profiles
        crops = crop_hud_regions(fpath, os.path.join(temp_dir, "hud_crops"), game_title=game_title)
        if "quest_log" in crops:
            frame_data["quest_ocr"] = run_local_ocr_on_image(crops["quest_log"], psm=6)
        if "boss_bar" in crops:
            frame_data["boss_ocr"] = run_local_ocr_on_image(crops["boss_bar"], psm=7)

        findings.append(frame_data)

    # 2. Intelligent Candidate Selection for Gemini Vision:
    # Pick up to 4 top-aesthetic, usable frames distributed across the timeline
    usable_kfs = [kf for kf in keyframes if kf.get("is_usable", True)]
    if not usable_kfs:
        usable_kfs = keyframes

    if use_gemini_vision:
        gemini_targets = []
        if len(usable_kfs) <= 4:
            gemini_targets = usable_kfs
        else:
            # Divide into 4 chronological bins and pick the highest aesthetic frame from each bin
            bin_size = len(usable_kfs) / 4.0
            for b in range(4):
                bin_frames = usable_kfs[int(b * bin_size):int((b + 1) * bin_size)]
                if bin_frames:
                    best_in_bin = max(bin_frames, key=lambda x: x.get("aesthetic_score", 0))
                    gemini_targets.append(best_in_bin)

        for item in findings:
            if item["timestamp_sec"] in {t.get("timestamp_sec") for t in gemini_targets} or any(t["file_path"] == item.get("file_path") for t in gemini_targets):
                g_data = analyze_keyframe_with_gemini(item.get("file_path", ""), game_title)
                if g_data:
                    item["gemini_data"] = g_data

    # Consolidate results into structured mission summary
    gemini_quests = []
    ocr_quests = []
    objectives_found = []
    locations_found = []
    bosses_found = []

    def is_clean_readable(text):
        if not text or len(text.strip()) < 4:
            return False
        alpha = sum(c.isalpha() for c in text)
        if alpha / max(1, len(text)) < 0.65:
            return False
        if re.search(r"\d+:\d+", text):
            return False
        if any(b in text.lower() for b in ["progression", "progress", "objective", "playthrough", "gameplay", "full movie"]):
            return False
        return True

    for item in findings:
        g = item.get("gemini_data")
        if g:
            q = g.get("active_quest_title")
            obj = g.get("current_objective")
            loc = g.get("location_name")
            boss = g.get("boss_or_enemy")

            if q and len(q) > 3 and q.lower() != "null":
                cleaned_q = clean_extracted_text(q)
                matched_q = fuzzy_match_quest(cleaned_q, game_title)
                if is_clean_readable(matched_q) and matched_q not in gemini_quests:
                    gemini_quests.append(matched_q)
            if obj and len(obj) > 3 and obj.lower() != "null":
                clean_obj = clean_extracted_text(obj)
                objectives_found.append({
                    "timestamp_sec": item.get("timestamp_sec", 0),
                    "timestamp_str": item.get("timestamp_str", "00:00:00"),
                    "objective": clean_obj
                })
            if loc and len(loc) > 3 and loc.lower() != "null":
                cloc = clean_extracted_text(loc)
                if is_clean_readable(cloc) and cloc not in locations_found:
                    locations_found.append(cloc)
            if boss and len(boss) > 3 and boss.lower() != "null":
                cleaned_boss = clean_extracted_text(boss)
                matched_boss = fuzzy_match_quest(cleaned_boss, game_title)
                if is_clean_readable(matched_boss) and matched_boss not in bosses_found:
                    bosses_found.append(matched_boss)

        # Only check OCR if we don't have enough quests from Gemini
        if not gemini_quests:
            q_ocr = item.get("quest_ocr", "")
            if len(q_ocr) > 10:
                lines = [l.strip() for l in q_ocr.split("\n") if len(l.strip()) > 4]
                if lines:
                    candidate = fuzzy_match_quest(lines[0], game_title)
                    if is_clean_readable(candidate) and candidate not in ocr_quests:
                        ocr_quests.append(candidate)

    # Only verified Gemini quests are stored in missions DB
    all_quests = gemini_quests if gemini_quests else ocr_quests
    primary_quest = gemini_quests[0] if gemini_quests else (bosses_found[0] if bosses_found else (locations_found[0] if locations_found else (ocr_quests[0] if ocr_quests else None)))

    summary = {
        "primary_quest": primary_quest,
        "all_quests": all_quests,
        "objectives": objectives_found,
        "locations": locations_found,
        "bosses": bosses_found,
        "total_frames_analyzed": len(keyframes)
    }

    # Automatically persist newly discovered ground-truth data into missions database (Gemini verified only)
    if gemini_quests or summary["bosses"] or summary["locations"]:
        update_missions_db(
            game_title,
            quests=gemini_quests,
            bosses=summary["bosses"],
            locations=summary["locations"]
        )

    return summary


def _regex_fallback_game_entities(raw_text: str, game_title: str = "") -> dict:
    """Deterministic fallback extractor for quests, bosses, mail/guild updates, redemption codes, and patch notes."""
    text_clean = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", raw_text or "")
    codes = sorted(set(re.findall(r"\b(?=[A-Z0-9]{6,18}\b)(?=.*\d)[A-Z0-9]{6,18}\b", text_clean)))
    mail_hits, patch_hits, boss_hits = [], [], []
    for raw_ln in re.split(r"[\r\n|;]+", text_clean):
        ln = clean_extracted_text(raw_ln)
        if not ln:
            continue
        low = ln.lower()
        if any(k in low for k in ("mail", "guild", "alliance", "league", "compensation", "reward", "gift")):
            mail_hits.append(ln)
        if any(k in low for k in ("patch", "hotfix", "update v", "version ", "balance")):
            patch_hits.append(ln)
        if any(k in low for k in ("boss", "lord ", "king ", "warden", "titan", "dragon", "queen")):
            boss_hits.append(ln)
    return {
        "engine": "regex_fallback",
        "game_title": clean_extracted_text(game_title),
        "quests": [],
        "bosses": list(dict.fromkeys(boss_hits))[:6],
        "locations": [],
        "mail_or_guild_updates": list(dict.fromkeys(mail_hits))[:6],
        "redemption_codes": codes[:8],
        "patch_notes": list(dict.fromkeys(patch_hits))[:6],
        "spans": [],
    }


def extract_grounded_game_entities_langextract(
    raw_text: str,
    game_title: str = "",
    model_id: str = "gemini-2.5-flash",
) -> dict:
    """
    Extracts source-grounded gameplay metadata (`quest`, `boss`, `location`, `mail_or_guild_update`,
    `redemption_code`, `patch_note`) via Google's `langextract`, enforcing 0% forbidden terms and
    falling back deterministically to regex extraction if offline or unkeyed.
    """
    sanitized_in = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(raw_text or ""))
    if not sanitized_in.strip():
        return _regex_fallback_game_entities("", game_title=game_title)

    api_key = load_gemini_key()
    try:
        import langextract as lx
    except Exception:
        return _regex_fallback_game_entities(sanitized_in, game_title=game_title)

    if not api_key:
        return _regex_fallback_game_entities(sanitized_in, game_title=game_title)

    prompt = (
        "Extract grounded entities in order of appearance using exact text spans from the input. "
        "Allowed classes: quest, boss, location, mail_or_guild_update, redemption_code, patch_note. "
        "Do not paraphrase or invent text not present in the source."
    )
    examples = [
        lx.data.ExampleData(
            text=(
                "Quest: Shadows Over Ryke's Bastion | Location: Vaduso Mountains | "
                "Boss: Cryo Titan Vorak | Mail Notice: Guild Clash Rewards claimed | "
                "Gift Code: AFKJOURNEY2026 | Patch 1.4.2 Balance Update live."
            ),
            extractions=[
                lx.data.Extraction(extraction_class="quest", extraction_text="Shadows Over Ryke's Bastion"),
                lx.data.Extraction(extraction_class="location", extraction_text="Vaduso Mountains"),
                lx.data.Extraction(extraction_class="boss", extraction_text="Cryo Titan Vorak"),
                lx.data.Extraction(extraction_class="mail_or_guild_update", extraction_text="Guild Clash Rewards claimed"),
                lx.data.Extraction(extraction_class="redemption_code", extraction_text="AFKJOURNEY2026"),
                lx.data.Extraction(extraction_class="patch_note", extraction_text="Patch 1.4.2 Balance Update"),
            ],
        )
    ]

    try:
        annotated = lx.extract(
            text_or_documents=sanitized_in,
            prompt_description=prompt,
            examples=examples,
            model_id=model_id,
            api_key=api_key,
            extraction_passes=1,
            max_char_buffer=1500,
        )
        out = {
            "engine": "langextract",
            "game_title": clean_extracted_text(game_title),
            "quests": [],
            "bosses": [],
            "locations": [],
            "mail_or_guild_updates": [],
            "redemption_codes": [],
            "patch_notes": [],
            "spans": [],
        }
        cls_map = {
            "quest": "quests",
            "boss": "bosses",
            "location": "locations",
            "mail_or_guild_update": "mail_or_guild_updates",
            "redemption_code": "redemption_codes",
            "patch_note": "patch_notes",
        }
        docs = annotated if isinstance(annotated, list) else [annotated]
        for doc in docs:
            for ext in getattr(doc, "extractions", None) or []:
                e_cls = str(getattr(ext, "extraction_class", "") or "").strip().lower()
                e_txt = clean_extracted_text(str(getattr(ext, "extraction_text", "") or ""))
                if not e_txt or e_cls not in cls_map:
                    continue
                bucket = out[cls_map[e_cls]]
                if e_txt not in bucket:
                    bucket.append(e_txt)
                ci = getattr(ext, "char_interval", None)
                out["spans"].append({
                    "class": e_cls,
                    "text": e_txt,
                    "start": getattr(ci, "start_pos", None) if ci else None,
                    "end": getattr(ci, "end_pos", None) if ci else None,
                })
        return out
    except Exception:
        return _regex_fallback_game_entities(sanitized_in, game_title=game_title)


if __name__ == "__main__":
    print("In-Game Vision & OCR Extractor initialized successfully.")
