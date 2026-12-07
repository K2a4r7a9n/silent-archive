#!/usr/bin/env python3
"""
The Silent Game Archive — Dynamic Studio Editorial, Narrative Splitter & B-Roll Splicer
========================================================================================
Provides genre-adaptive, studio-grade editorial intelligence across every series:
1. `get_series_editorial_profile`: Dynamic editing grammar per game genre
   (Open-World Story, Competitive/Extraction, Linear Story/Co-op, Mobile Progression, Idle/Sandbox).
2. `identify_game_title_fast`: Resolves game titles from generic OBS captures using Vision AI.
3. `find_studio_split_boundary`: Multimodal Narrative & Mission-Boundary Splitter combining
   synchronized timestamped contact sheets + Whisper transcripts so episodes ONLY split cleanly
   between completed missions, cutscenes, or calm driving/walking transitions (never mid-mission).
4. `classify_in_video_intro_outro`: Accurately detects genuine viewer-directed creator intros
   and sign-offs (rejecting NPC story dialogue and mid-session chatter).
5. `find_best_calm_transition_broll` & `splice_studio_intro_and_outro`: Splices calm, speech-free
   driving/walking/scenic B-roll intros & outros (with YouTube End-Screen polish) onto episodes
   using hardware-matched B-roll encoding while keeping the main 45m body 100% `-c:v copy`.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageStat

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GAME_ID_CACHE_PATH = os.path.join(BASE_DIR, "logs", ".game_id_cache.json")

GEMINI_EDITORIAL_VISION_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-3-flash-preview",
)

GEMINI_EDITORIAL_FAST_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-3-flash-preview",
)


def _bin(name: str) -> str:
    """Resolves `ffmpeg`/`ffprobe` binary path safely under both interactive shells and launchd."""
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        cand = os.path.join(prefix, name)
        if os.path.exists(cand):
            return cand
    return name


def _load_env_value(keys: tuple) -> str:
    for k in keys:
        v = os.environ.get(k)
        if v and str(v).strip():
            return str(v).strip()
    env_p = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_p):
        try:
            with open(env_p, "r") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k_line, v_line = s.split("=", 1)
                    if k_line.strip() in keys:
                        clean_v = v_line.strip().strip('"').strip("'")
                        if clean_v:
                            return clean_v
        except Exception:
            pass
    return ""


def _get_editorial_gemini_client():
    """Returns an initialized google.genai Client for text/vision editorial analysis, or None."""
    api_key = _load_env_value(("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


# ==============================================================================
# 1. DYNAMIC SERIES EDITORIAL PROFILES
# ==============================================================================

_EDITORIAL_PROFILES: Dict[str, dict] = {
    "open_world_story": {
        "genre_key": "open_world_story",
        "target_part_sec": 2160.0,     # 36m sweet spot
        "min_part_sec": 1380.0,        # 23m floor
        "max_part_sec": 3060.0,        # 51m ceiling (allows long missions to finish cleanly)
        "flex_window_sec": 720.0,      # +/- 12m search window
        "max_parts": None,
        "allow_broll_prepend_append": True,
        "prefer_calm_traversal_tail": True,
        "disable_noisy_hud_ocr_split": True,
        "good_cut_states": (
            "Mission / Job Complete banner or reward screen",
            "Post-briefing exit walking or driving away from a finished mission",
            "Calm free-roam driving, cruising, or walking toward another location",
            "Safehouse / wardrobe / garage / gun shop downtime between missions",
        ),
        "forbidden_cut_states": (
            "Inside an active story mission, heist, stealth compound infiltration, or chase",
            "Active gunfight, explosions, or wanted police pursuit",
            "Mid-cutscene or multi-line character / quest-giver story dialogue",
            "Weapon wheel or tactical aim during active mission combat",
        ),
        "broll_keywords": (
            "open world drive", "cruising", "driving", "highway", "coastal",
            "exploration", "walking", "safehouse", "strolling", "roaming", "scenic", "road",
        ),
    },
    "competitive_extraction": {
        "genre_key": "competitive_extraction",
        "target_part_sec": 2160.0,
        "min_part_sec": 1200.0,
        "max_part_sec": 2880.0,
        "flex_window_sec": 540.0,
        "max_parts": None,
        "allow_broll_prepend_append": True,
        "prefer_calm_traversal_tail": False,
        "disable_noisy_hud_ocr_split": False,
        "good_cut_states": (
            "Post-match scoreboard, victory/defeat summary, or extraction summary",
            "Lobby / operator / loadout menu between matches or raids",
        ),
        "forbidden_cut_states": (
            "Active gunfight, killstreak, or round in progress",
            "Active exfil timer or boss fight inside DMZ",
        ),
        "broll_keywords": (
            "lobby", "deployment", "tactical", "transit", "exfil", "loadout", "movement", "staging",
        ),
    },
    "linear_story_coop": {
        "genre_key": "linear_story_coop",
        "target_part_sec": 2280.0,
        "min_part_sec": 1320.0,
        "max_part_sec": 3000.0,
        "flex_window_sec": 660.0,
        "max_parts": None,
        "allow_broll_prepend_append": True,
        "prefer_calm_traversal_tail": True,
        "disable_noisy_hud_ocr_split": True,
        "good_cut_states": (
            "Chapter / Act title transition or cinematic fade-to-black",
            "Boss defeated / puzzle solved and players walking calmly into new zone",
        ),
        "forbidden_cut_states": (
            "Mid-boss fight, chase sequence, or unresolved environmental puzzle",
            "Mid-cutscene dialogue",
        ),
        "broll_keywords": (
            "exploration", "walking", "entering", "scenic", "corridor", "transit", "gliding",
        ),
    },
    "mobile_progression": {
        "genre_key": "mobile_progression",
        "target_part_sec": 2400.0,
        "min_part_sec": 1320.0,
        "max_part_sec": 3000.0,
        "flex_window_sec": 540.0,
        "max_parts": 2,
        "allow_broll_prepend_append": False,  # VFR iOS HEVC safety — direct audio-duck mix only
        "prefer_calm_traversal_tail": False,
        "disable_noisy_hud_ocr_split": False,
        "good_cut_states": (
            "Transition between Daily Routine, Dream Realm, Season Tower, Arena, or AFK Stages",
            "World map or town hub between battle modes",
        ),
        "forbidden_cut_states": (
            "Mid-battle combat or mid-dialogue cutscene",
        ),
        "broll_keywords": ("world map", "town", "hub", "daily"),
    },
    "idle_sandbox_sim": {
        "genre_key": "idle_sandbox_sim",
        "target_part_sec": 2160.0,
        "min_part_sec": 1200.0,
        "max_part_sec": 2880.0,
        "flex_window_sec": 540.0,
        "max_parts": None,
        "allow_broll_prepend_append": False,
        "prefer_calm_traversal_tail": False,
        "disable_noisy_hud_ocr_split": False,
        "good_cut_states": (
            "Prestice / shop reset / stage transition / calm idle upgrade breather",
        ),
        "forbidden_cut_states": (
            "Mid-wave horde rush or active boss encounter",
        ),
        "broll_keywords": ("island", "overview", "management", "calm", "idle"),
    },
}


def get_series_editorial_profile(game_title: str = "", filename: str = "") -> dict:
    """Returns the dynamic editorial profile matching a game title or raw capture filename."""
    txt = f"{game_title or ''} {filename or ''}".lower()
    if filename.lower().startswith("screenrecording_") or "afk journey" in txt or "afk_journey" in txt:
        key = "mobile_progression"
    elif any(k in txt for k in ("grand theft auto", "gta vi", "gta 6", "gta6", "cyberpunk", "witcher", "crimson desert", "spider-man", "red dead", "elden ring")):
        key = "open_world_story"
    elif any(k in txt for k in ("call of duty", "modern warfare", "dmz", "multiplayer", "marvel rivals", "warzone")):
        key = "competitive_extraction"
    elif any(k in txt for k in ("it takes two", "little nightmares", "poppy playtime", "stray", "subnautica", "resident evil")):
        key = "linear_story_coop"
    elif any(k in txt for k in ("plinkidle", "clicky islands", "click the button", "ball x pit", "shred dead", "pokebonk", "ant colony", "two point")):
        key = "idle_sandbox_sim"
    else:
        key = "open_world_story"
    return dict(_EDITORIAL_PROFILES[key])


def _probe_video_duration(video_path: str) -> float:
    cmd = [
        _bin("ffprobe"), "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
    try:
        return float(res.stdout.strip() or 0.0)
    except Exception:
        return 0.0


def identify_game_title_fast(video_path: str) -> str:
    """
    Identifies the game title of a raw video before splitting using filename heuristics
    first and a 2-frame Gemini Vision check on generic OBS timestamps (`2026-11-...`).
    """
    fn = os.path.basename(video_path or "").lower()
    if fn.startswith("screenrecording_") or "afk" in fn:
        return "AFK Journey"
    if "gta" in fn or "grand theft auto" in fn or "grand_theft_auto" in fn:
        return "Grand Theft Auto VI"
    if "dmz" in fn:
        return "Call of Duty: Modern Warfare 4 DMZ"
    if "multiplayer" in fn or "modern_warfare" in fn or "call_of_duty" in fn:
        return "Call of Duty: Modern Warfare 4"
    if "witcher" in fn:
        return "The Witcher 3: Wild Hunt"
    if "cyberpunk" in fn:
        return "Cyberpunk 2077"
    if "clicky" in fn:
        return "Clicky Islands"
    if "plinkidle" in fn:
        return "PlinkIdle"
    if "stray" in fn:
        return "Stray"
    if "little nightmares" in fn or "little_nightmares" in fn:
        return "Little Nightmares II"
    if "it takes two" in fn or "it_takes_two" in fn:
        return "It Takes Two"

    cache_key = ""
    cache_data = {}
    try:
        st_v = os.stat(video_path)
        cache_key = f"{os.path.basename(video_path)}:{st_v.st_size}:{int(st_v.st_mtime)}"
        if os.path.exists(GAME_ID_CACHE_PATH):
            with open(GAME_ID_CACHE_PATH, "r") as cf:
                loaded_c = json.load(cf)
            if isinstance(loaded_c, dict):
                cache_data = loaded_c
                hit = cache_data.get(cache_key)
                if isinstance(hit, dict) and hit.get("title"):
                    return str(hit["title"])
                if isinstance(hit, str) and hit:
                    return hit
    except Exception:
        cache_data = {}

    dur = _probe_video_duration(video_path)
    if dur < 10.0:
        return ""
    client = _get_editorial_gemini_client()
    if not client:
        return ""

    tmp_dir = tempfile.mkdtemp(prefix="sa_id_game_")
    try:
        imgs = []
        for idx, frac in enumerate((0.15, 0.45, 0.75)):
            fp = os.path.join(tmp_dir, f"f_{idx}.jpg")
            subprocess.run(
                [
                    _bin("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{max(2.0, dur * frac):.2f}", "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=640:-1", "-q:v", "4", fp,
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
            if os.path.exists(fp):
                with Image.open(fp) as im:
                    imgs.append(im.convert("RGB").copy())
        if not imgs:
            return ""
        prompt = (
            "Identify the exact video game shown in these gameplay screenshots.\n"
            "Return ONLY the official game title (for example: 'Grand Theft Auto VI', "
            "'Call of Duty: Modern Warfare 4', 'Cyberpunk 2077', 'Clicky Islands', 'The Witcher 3: Wild Hunt')."
        )
        from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
        for m_name in GEMINI_EDITORIAL_FAST_MODELS:
            try:
                resp = guarded_generate_content(
                    client,
                    model=m_name,
                    contents=list(imgs) + [prompt],
                    task="editorial_game_id",
                    thinking_budget=0,
                    max_output_tokens=64,
                )
                txt = (resp.text or "").strip().splitlines()[0].strip(" \"'*`")
                try:
                    rec_mt = os.path.getmtime(video_path)
                except Exception:
                    rec_mt = 0
                if rec_mt >= 1795046400 and re.fullmatch(r"(?:grand theft auto\s*v|gta\s*(?:v|5))", txt.lower()):
                    txt = "Grand Theft Auto VI"
                if txt and len(txt) <= 80:
                    if cache_key:
                        try:
                            cache_data[cache_key] = {"title": txt, "ts": int(time.time())}
                            if len(cache_data) > 300:
                                newest = sorted(
                                    cache_data.items(),
                                    key=lambda x: int(x[1].get("ts", 0)) if isinstance(x[1], dict) else 0,
                                    reverse=True,
                                )[:300]
                                cache_data = dict(newest)
                            os.makedirs(os.path.dirname(GAME_ID_CACHE_PATH), exist_ok=True)
                            tmp_c = f"{GAME_ID_CACHE_PATH}.tmp.{os.getpid()}"
                            with open(tmp_c, "w") as cfw:
                                json.dump(cache_data, cfw, indent=2)
                            os.replace(tmp_c, GAME_ID_CACHE_PATH)
                        except Exception:
                            pass
                    return txt
            except GeminiBudgetExceeded:
                return ""
            except Exception:
                continue
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return ""


# ==============================================================================
# 2. REAL CREATOR INTRO & OUTRO DETECTOR (ZERO NPC / BANTER FALSE POSITIVES)
# ==============================================================================

_STRONG_INTRO_PATTERNS = (
    r"\bwelcome\s+back\b",
    r"\bwe['’]?re\s+back\b",
    r"\bwe\s+are\s+back\b",
    r"\bback\s+with\s+some\s+more\b",
    r"\bsilent\s+game\s+archive\b",
    r"\bwelcome\s+to\s+(?:part|the\s+channel|grand\s+theft|gta|call\s+of\s+duty|afk)\b",
    r"\bcontinuing\s+our\s+(?:journey|playthrough|run|series)\b",
    r"\bwhat['’]?s\s+up\s+(?:guys|everyone|everybody|y['’]?all)\b",
    r"\bwhat['’]?s\s+going\s+on\s+(?:guys|everyone|everybody)\b",
    r"\b(?:hey|hello|yo)\s+(?:guys|everyone|everybody)\b",
    r"\bladies\s+and\s+gentlemen\b.*\b(?:time|finally\s+here|waiting\s+so\s+long)\b",
    r"\b(?:alright|all\s+right)\s+(?:guys|everyone),?\s+we\s+are\s+continuing\b",
    r"\bplaying\s+(?:clicky|cookie)\s+islands\b",
)

_STRONG_OUTRO_PATTERNS = (
    r"\bthank(?:s|\s+you)(?:\s+(?:guys|everybody|everyone|so\s+much))*\s+for\s+(?:watching|tuning\s+in)\b",
    r"\bappreciate\s+you\s+(?:watching|tuning\s+in)\b",
    r"\bsee\s+you\s+(?:guys\s+)?in\s+the\s+next\b",
    r"\bsee\s+you\s+next\s+time\b",
    r"\bcatch\s+you\s+(?:guys\s+)?in\s+the\s+next\b",
    r"\bthat\s+wraps\s+(?:it\s+)?up\b",
    r"\bwhat\s+we['’]?ll\s+be\s+doing\s+next\s+time\b",
    r"\bleave\s+(?:this\s+episode|the\s+video|it)\s+here\b",
    r"\bend\s+(?:this\s+episode|the\s+video|it)\s+here\b",
    r"\bdrop\s+a\s+like\b.*\bsubscribe\b",
)


def classify_in_video_intro_outro(
    speech_profile: dict,
    game_title: str = "",
    use_llm: bool = True,
) -> Tuple[bool, bool, str]:
    """
    Distinguishes authentic viewer-directed Creator Intros (first 65s) and Sign-Off Outros
    (final 65s) from in-game NPC cutscenes or mid-episode gameplay reactions.
    Returns `(has_creator_intro, has_creator_outro, detail_note)`.
    """
    if not speech_profile or not speech_profile.get("has_live_commentary"):
        return False, False, "not_live_commentary"

    dur = float(speech_profile.get("duration_sec") or 0.0)
    segs = speech_profile.get("segments") or []
    head_segs = [s for s in segs if float(s.get("start", 9999.0)) <= 65.0]
    tail_segs = [s for s in segs if dur > 40.0 and float(s.get("end", 0.0)) >= max(0.0, dur - 65.0)]

    head_txt = " ".join(str(s.get("text", "")).strip() for s in head_segs).strip()
    tail_txt = " ".join(str(s.get("text", "")).strip() for s in tail_segs).strip()
    head_low = head_txt.lower()
    tail_low = tail_txt.lower()

    has_intro = any(re.search(pat, head_low, flags=re.I) for pat in _STRONG_INTRO_PATTERNS)
    has_outro = any(re.search(pat, tail_low, flags=re.I) for pat in _STRONG_OUTRO_PATTERNS)

    # Disambiguate ambiguous speech in head or tail with fast Gemini text classifier
    need_llm_intro = (not has_intro) and bool(head_txt) and len(head_segs) >= 2
    need_llm_outro = (not has_outro) and bool(tail_txt) and len(tail_segs) >= 2
    if use_llm and (need_llm_intro or need_llm_outro):
        client = _get_editorial_gemini_client()
        if client:
            prompt = (
                f"You are analyzing transcripts from a Live-Commentary '{game_title or 'Gameplay'}' video.\n"
                "Determine ONLY whether the YouTuber/creator themselves spoke to the YouTube audience with:\n"
                "1. `has_creator_intro`: An actual opening greeting to viewers ('hey guys', 'welcome back', introducing the part/game).\n"
                "   Mid-mission gameplay callouts, reacting to an enemy, or NPC character dialogue MUST return false.\n"
                "2. `has_creator_outro`: An actual closing sign-off to viewers ('thanks for watching', 'that's what we'll do next time', 'see you next part', asking to like/subscribe).\n"
                "   NPC story lines, radio lyrics, or abrupt gameplay chatter MUST return false.\n\n"
                f"FIRST 65s TRANSCRIPT:\n{head_txt[:900] or '(None)'}\n\n"
                f"FINAL 65s TRANSCRIPT:\n{tail_txt[:900] or '(None)'}\n\n"
                "Return ONLY JSON: {\"has_creator_intro\": true/false, \"has_creator_outro\": true/false}"
            )
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            for m_name in GEMINI_EDITORIAL_FAST_MODELS:
                try:
                    resp = guarded_generate_content(
                        client,
                        model=m_name,
                        contents=prompt,
                        task="editorial_intro_outro",
                        thinking_budget=0,
                        max_output_tokens=128,
                    )
                    m_j = re.search(r"\{.*\}", resp.text or "", flags=re.S)
                    if m_j:
                        parsed = json.loads(m_j.group(0))
                        if need_llm_intro and isinstance(parsed.get("has_creator_intro"), bool):
                            has_intro = parsed["has_creator_intro"]
                        if need_llm_outro and isinstance(parsed.get("has_creator_outro"), bool):
                            has_outro = parsed["has_creator_outro"]
                        break
                except GeminiBudgetExceeded:
                    break
                except Exception:
                    continue

    note = f"intro={has_intro} (head_segs={len(head_segs)}), outro={has_outro} (tail_segs={len(tail_segs)})"
    return bool(has_intro), bool(has_outro), note


# ==============================================================================
# 3. MULTIMODAL NARRATIVE & MISSION-BOUNDARY SPLITTER
# ==============================================================================

def _fmt_mmss(sec: float) -> str:
    sec_i = max(0, int(round(sec)))
    h, rem = divmod(sec_i, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def _build_contact_sheet(
    video_path: str,
    timestamps: list,
    tmp_dir: str,
    prefix: str = "cs",
    cols: int = 6,
    tile_w: int = 320,
    tile_h: int = 180,
) -> Optional[Image.Image]:
    """Extracts video frames in parallel and packs them into a cleanly labeled contact sheet."""
    os.makedirs(tmp_dir, exist_ok=True)
    ffmpeg_bin = _bin("ffmpeg")

    def _grab(t_val: float):
        fp = os.path.join(tmp_dir, f"{prefix}_{int(round(t_val * 10)):07d}.jpg")
        try:
            subprocess.run(
                [
                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{max(0.0, t_val):.2f}", "-i", video_path,
                    "-frames:v", "1", "-vf", f"scale={tile_w}:-2", "-q:v", "4", fp,
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        except Exception:
            pass
        return t_val, fp

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_grab, timestamps))

    valid = [(t, fp) for t, fp in results if os.path.exists(fp)]
    if not valid:
        return None

    rows = (len(valid) + cols - 1) // cols
    bar_h = 22
    cell_h = tile_h + bar_h
    sheet = Image.new("RGB", (cols * tile_w, rows * cell_h), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)

    for idx, (t_val, fp) in enumerate(valid):
        r_i, c_i = divmod(idx, cols)
        x0 = c_i * tile_w
        y0 = r_i * cell_h
        try:
            with Image.open(fp) as im:
                frame = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.BILINEAR)
            sheet.paste(frame, (x0, y0 + bar_h))
        except Exception:
            pass
        draw.rectangle([x0, y0, x0 + tile_w, y0 + bar_h], fill=(8, 10, 16))
        draw.text((x0 + 6, y0 + 4), f"T={int(round(t_val))}s ({_fmt_mmss(t_val)})", fill=(255, 225, 70))
    return sheet


def _format_transcript_digest(speech_profile: dict, w_start: float, w_end: float, bucket_sec: float = 30.0) -> str:
    """Formats synchronized Whisper transcript snippets across `[w_start - 30s, w_end + 30s]`."""
    segs = (speech_profile or {}).get("segments") or []
    if not segs:
        return "(No speech transcript available in this window)"
    lo = max(0.0, w_start - 30.0)
    hi = w_end + 30.0
    buckets: Dict[int, List[str]] = {}
    for s in segs:
        st = float(s.get("start", 0.0))
        if st < lo or st > hi:
            continue
        txt = str(s.get("text", "")).strip()
        if not txt:
            continue
        b_idx = int(st // bucket_sec)
        buckets.setdefault(b_idx, []).append(txt)
    if not buckets:
        return "(No speech overlapping this search window)"
    lines = []
    for b_idx in sorted(buckets.keys()):
        t_b = b_idx * bucket_sec
        joined = " ".join(buckets[b_idx])
        if len(joined) > 150:
            joined = joined[:147] + "..."
        lines.append(f"[{int(round(t_b))}s / {_fmt_mmss(t_b)}] {joined}")
    return "\n".join(lines[:45])


def find_studio_split_boundary(
    video_path: str,
    target_sec: float,
    dur: float,
    game_title: str = "",
    profile: Optional[dict] = None,
    window_sec: Optional[float] = None,
    min_bound_sec: Optional[float] = None,
    max_bound_sec: Optional[float] = None,
    speech_profile: Optional[dict] = None,
) -> Tuple[Optional[float], str, dict]:
    """
    Multimodal Studio Narrative Split Detector:
    Uses a timestamped 6x6 Contact Sheet + synchronized Whisper transcript digest
    plus a 2.5s fine-grained visual verification pass to pick genuine post-mission /
    post-cutscene / calm-traversal episode boundaries.
    Returns `(cut_sec, reason_str, meta_dict)` or `(None, "", {})` if unavailable.
    """
    prof = profile or get_series_editorial_profile(game_title, os.path.basename(video_path))
    win = float(window_sec or prof.get("flex_window_sec") or 600.0)

    w_start = max(300.0, round(target_sec - win, 2))
    w_end = min(round(dur - 360.0, 2), round(target_sec + win, 2))
    if min_bound_sec is not None:
        w_start = max(w_start, round(min_bound_sec, 2))
    if max_bound_sec is not None:
        w_end = min(w_end, round(max_bound_sec, 2))
    if (w_end - w_start) < 60.0:
        return None, "", {}

    client = _get_editorial_gemini_client()
    if not client:
        return None, "", {}

    if speech_profile is None:
        try:
            from audio_mastering import get_video_speech_profile
            speech_profile = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
        except Exception:
            speech_profile = None

    tmp_dir = tempfile.mkdtemp(prefix="sa_studio_split_")
    try:
        span = w_end - w_start
        n_tiles = 30 if span >= 600.0 else 24
        step = max(16.0, span / float(n_tiles))
        coarse_times = [round(w_start + i * step, 1) for i in range(n_tiles + 1) if (w_start + i * step) <= w_end]
        coarse_sheet = _build_contact_sheet(video_path, coarse_times, tmp_dir, prefix="coarse", cols=6, tile_w=320, tile_h=180)
        if coarse_sheet is None:
            return None, "", {}

        transcript_digest = _format_transcript_digest(speech_profile, w_start, w_end, bucket_sec=30.0)
        good_rules = "\n".join(f"  - {r}" for r in prof.get("good_cut_states", ()))
        forbid_rules = "\n".join(f"  - {r}" for r in prof.get("forbidden_cut_states", ()))

        prompt_a = (
            f"You are the Lead Episode Editor cutting a long '{game_title or 'Gameplay'}' session "
            f"into standalone episodic YouTube parts.\n"
            f"SEARCH WINDOW: {int(w_start)}s ({_fmt_mmss(w_start)}) to {int(w_end)}s ({_fmt_mmss(w_end)}). "
            f"Ideal midpoint target: {int(target_sec)}s ({_fmt_mmss(target_sec)}).\n\n"
            f"GOOD CUT POINTS (select ONLY moments like these):\n{good_rules}\n\n"
            f"FORBIDDEN CUT POINTS (NEVER cut inside these):\n{forbid_rules}\n\n"
            "CRITICAL EDITORIAL RULE:\n"
            "- Never end an episode in the middle of an active story mission, sneaking/stealth sequence, "
            "gunfight, boss battle, chase, or active narrative cutscene!\n"
            "- If a completed mission/cutscene transitions into calm driving, walking, safehouse exploration, "
            "or a breather BEFORE the next mission begins, cut AFTER the calm traversal breather (~10–20s of calm "
            "driving/walking leading to the end of the episode) right before the next mission starts.\n\n"
            f"SYNCHRONIZED AUDIO TRANSCRIPT DIGEST:\n{transcript_digest}\n\n"
            "Inspect EVERY labeled frame (`T=XXXXs`) on the attached contact sheet together with the transcript.\n"
            "Return ONLY valid JSON with up to 3 ranked valid cut candidates inside "
            f"[{int(w_start)}, {int(w_end)}]:\n"
            "{\n"
            "  \"candidates\": [\n"
            "    {\n"
            "      \"cut_sec\": float,\n"
            "      \"state\": \"MISSION_COMPLETE_TRANSITION|CALM_TRAVERSAL_TRANSITION|HUB_SAFEHOUSE_CUSTOMIZE|SCENE_TRANSITION\",\n"
            "      \"has_calm_lead_in_sec\": float,\n"
            "      \"before_summary\": \"What just finished before cut_sec\",\n"
            "      \"after_summary\": \"What starts cleanly after cut_sec\",\n"
            "      \"reason\": \"Short editorial explanation\"\n"
            "    }\n"
            "  ]\n"
            "}"
        )

        from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content

        stage_a_cands = []
        for m_name in GEMINI_EDITORIAL_VISION_MODELS:
            try:
                resp = guarded_generate_content(
                    client,
                    model=m_name,
                    contents=[coarse_sheet, prompt_a],
                    task="editorial_split_coarse",
                    thinking_budget=0,
                    max_output_tokens=900,
                )
                m_j = re.search(r"\{.*\}", resp.text or "", flags=re.S)
                if m_j:
                    parsed = json.loads(m_j.group(0))
                    if isinstance(parsed, dict) and "candidates" in parsed:
                        raw_cands = parsed.get("candidates") or []
                        for c in raw_cands:
                            cs = float(c.get("cut_sec", -1.0))
                            if w_start <= cs <= w_end:
                                stage_a_cands.append(c)
                        break
            except GeminiBudgetExceeded:
                break
            except Exception:
                continue

        if not stage_a_cands:
            return None, "", {}

        # Stage B: Fine 2.5s visual verification of top candidate(s) (never blindly accept a coarse jump)
        chosen = stage_a_cands[0]
        for cand in stage_a_cands[:2]:
            c_t = float(cand["cut_sec"])
            fine_lo = max(w_start, c_t - 20.0)
            fine_hi = min(w_end, c_t + 10.0)
            fine_times = []
            cur = fine_lo
            while cur <= fine_hi + 0.1:
                fine_times.append(round(cur, 1))
                cur += 2.5
            fine_sheet = _build_contact_sheet(video_path, fine_times, tmp_dir, prefix=f"fine_{int(c_t)}", cols=4, tile_w=320, tile_h=180)
            if fine_sheet is None:
                continue

            fine_transcript = _format_transcript_digest(speech_profile, fine_lo - 10.0, fine_hi + 10.0, bucket_sec=15.0)
            prompt_b = (
                f"Verify whether cutting at T={int(c_t)}s ({_fmt_mmss(c_t)}) in '{game_title or 'Gameplay'}' "
                f"cleanly separates episodes WITHOUT cutting inside an active story mission, firefight, or cutscene.\n"
                f"Stage A assessment: state={cand.get('state')} | before={cand.get('before_summary')} | after={cand.get('after_summary')}\n"
                f"Local transcript:\n{fine_transcript}\n\n"
                "Inspect these 2.5-second frames carefully:\n"
                "- Are `[T - 10s, T]` frames calm/post-mission/driving/walking/fade (NOT active stealth/gunfight/cutscene)?\n"
                "- Return `verified_valid`: true ONLY if genuinely safe to end the episode here, and set `exact_cut_sec` "
                "within these frames at the cleanest pause/fade/traversal beat.\n"
                "Return ONLY valid JSON: "
                "{\"verified_valid\": true/false, \"exact_cut_sec\": float, \"reason\": \"...\"}"
            )
            verified_ok = False
            budget_hit_b = False
            for m_name in GEMINI_EDITORIAL_FAST_MODELS:
                try:
                    resp_b = guarded_generate_content(
                        client,
                        model=m_name,
                        contents=[fine_sheet, prompt_b],
                        task="editorial_split_fine",
                        thinking_budget=0,
                        max_output_tokens=256,
                    )
                    m_jb = re.search(r"\{.*\}", resp_b.text or "", flags=re.S)
                    if m_jb:
                        pb = json.loads(m_jb.group(0))
                        if pb.get("verified_valid", True):
                            ex_t = float(pb.get("exact_cut_sec", c_t))
                            ex_t = max(w_start, min(w_end, ex_t))
                            chosen = {
                                **cand,
                                "cut_sec": ex_t,
                                "reason": pb.get("reason") or cand.get("reason", ""),
                            }
                            verified_ok = True
                        break
                except GeminiBudgetExceeded:
                    budget_hit_b = True
                    break
                except Exception:
                    continue
            if verified_ok or budget_hit_b:
                break

        best_cut = float(chosen["cut_sec"])
        state_lbl = str(chosen.get("state") or "MISSION_COMPLETE_TRANSITION")
        rsn_txt = str(chosen.get("reason") or f"{state_lbl} ({_fmt_mmss(best_cut)})").strip()

        # Snap cut cleanly into a verified speech-free pause inside +/- 18s (never mid-sentence!)
        if speech_profile and speech_profile.get("has_live_commentary"):
            try:
                from audio_mastering import find_nearest_speech_free_cut
                snapped_t, ok_gap = find_nearest_speech_free_cut(
                    best_cut,
                    max(w_start, best_cut - 18.0),
                    min(w_end, best_cut + 18.0),
                    speech_profile,
                    min_gap_sec=1.8,
                )
                if ok_gap and abs(snapped_t - best_cut) <= 20.0:
                    best_cut = float(snapped_t)
                    rsn_txt = f"{state_lbl}: {rsn_txt} + Speech-Safe Gap"
                else:
                    rsn_txt = f"{state_lbl}: {rsn_txt}"
            except Exception:
                rsn_txt = f"{state_lbl}: {rsn_txt}"
        else:
            best_cut = _snap_to_audio_valley_local(video_path, best_cut, dur, search_before=3.5, search_after=4.5)
            rsn_txt = f"{state_lbl}: {rsn_txt}"

        best_cut = max(w_start, min(w_end, round(best_cut, 2)))
        return best_cut, rsn_txt, {
            "state": state_lbl,
            "before_summary": chosen.get("before_summary", ""),
            "after_summary": chosen.get("after_summary", ""),
            "has_calm_lead_in_sec": chosen.get("has_calm_lead_in_sec", 0.0),
        }
    except Exception:
        return None, "", {}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _snap_to_visual_shot_boundary(video_path: str, center_sec: float, dur: float, search_before: float = 3.5, search_after: float = 4.5) -> Optional[float]:
    """Detect visual scene cuts near `center_sec` using PySceneDetect on a tiny 8s extract."""
    start_s = max(5.0, round(center_sec - search_before, 2))
    end_s = min(round(dur - 5.0, 2), round(center_sec + search_after, 2))
    span = round(end_s - start_s, 2)
    if span <= 1.0:
        return None
    tmp_dir = tempfile.mkdtemp(prefix="sa_shot_snap_")
    try:
        clip_p = os.path.join(tmp_dir, "window.mp4")
        res = subprocess.run(
            [_bin("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-ss", str(start_s), "-t", str(span), "-i", video_path, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-vf", "scale=480:-2", clip_p],
            capture_output=True, text=True, timeout=15,
        )
        if res.returncode != 0 or not os.path.exists(clip_p):
            return None
        from scenedetect import ContentDetector, SceneManager, open_video
        video = open_video(clip_p)
        sm = SceneManager()
        sm.add_detector(ContentDetector(threshold=27.0))
        sm.detect_scenes(video, show_progress=False)
        scenes = sm.get_scene_list()
        cuts = [round(start_s + float(sc_end.get_seconds()), 2) for _, sc_end in scenes[:-1] if 0.5 < float(sc_end.get_seconds()) < span - 0.5]
        if cuts:
            cuts.sort(key=lambda t: abs(t - center_sec))
            return cuts[0]
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return None


def _snap_to_audio_valley_local(video_path: str, center_sec: float, dur: float, search_before: float = 3.0, search_after: float = 4.5) -> float:
    start_s = max(5.0, round(center_sec - search_before, 2))
    end_s = min(round(dur - 5.0, 2), round(center_sec + search_after, 2))
    span = round(end_s - start_s, 2)
    if span <= 0.5:
        return round(center_sec, 2)
    shot_cut = _snap_to_visual_shot_boundary(video_path, center_sec, dur, search_before=search_before, search_after=search_after)
    try:
        res = subprocess.run(
            [
                _bin("ffmpeg"), "-hide_banner", "-nostats",
                "-ss", str(start_s), "-t", str(span),
                "-i", video_path, "-af", "silencedetect=noise=-34dB:d=0.30", "-f", "null", "-",
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10,
        )
        mids = []
        last_st = None
        for ln in (res.stderr or "").splitlines():
            if "silence_start:" in ln:
                m = re.search(r"silence_start:\s*([0-9.]+)", ln)
                if m:
                    last_st = float(m.group(1))
            elif "silence_end:" in ln and last_st is not None:
                m = re.search(r"silence_end:\s*([0-9.]+)", ln)
                if m:
                    s_en = float(m.group(1))
                    mids.append(start_s + (last_st + min(s_en, last_st + 1.2)) / 2.0)
                    last_st = None
        if mids:
            if shot_cut is not None:
                near_shot = [m for m in mids if abs(m - shot_cut) <= 1.5]
                if near_shot:
                    return round(shot_cut, 2)
            mids.sort(key=lambda t: (0 if t >= center_sec - 0.5 else 1, abs(t - (center_sec + 1.0))))
            return round(mids[0], 2)
    except Exception:
        pass
    if shot_cut is not None:
        return round(shot_cut, 2)
    return round(center_sec, 2)


# ==============================================================================
# 4. CALM NON-ACTION B-ROLL SELECTOR & STUDIO B-ROLL INTRO/OUTRO SPLICER
# ==============================================================================

def _window_overlaps_speech(start_s: float, end_s: float, speech_profile: Optional[dict], pad: float = 1.0) -> float:
    """Returns total overlapping speech seconds inside `[start_s - pad, end_s + pad]`."""
    segs = (speech_profile or {}).get("segments") or []
    if not segs:
        return 0.0
    lo = start_s - pad
    hi = end_s + pad
    overlap = 0.0
    for s in segs:
        st = float(s.get("start", 0.0))
        en = float(s.get("end", 0.0))
        ov_s = max(lo, st)
        ov_e = min(hi, en)
        if ov_e > ov_s:
            overlap += (ov_e - ov_s)
    return round(overlap, 2)


def _sample_window_motion_stats(video_path: str, win_start: float, win_dur: float, n_frames: int = 4) -> Optional[dict]:
    """Probes `n_frames` evenly across `[win_start, win_start + win_dur]` and returns luminance + delta stats."""
    tmp_dir = tempfile.mkdtemp(prefix="sa_broll_probe_")
    ffmpeg_bin = _bin("ffmpeg")
    try:
        offsets = [win_start + win_dur * (i / float(max(1, n_frames - 1))) for i in range(n_frames)]
        grays = []
        lums = []
        for idx, t_val in enumerate(offsets):
            fp = os.path.join(tmp_dir, f"b_{idx}.jpg")
            subprocess.run(
                [
                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{max(0.0, t_val):.2f}", "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=160:90", "-q:v", "5", fp,
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
            )
            if os.path.exists(fp):
                with Image.open(fp) as im:
                    g = im.convert("L")
                    grays.append(g)
                    lums.append(float(ImageStat.Stat(g).mean[0]))
        if len(grays) < 2:
            return None
        deltas = [float(ImageStat.Stat(ImageChops.difference(grays[i], grays[i - 1])).mean[0]) for i in range(1, len(grays))]
        return {
            "min_lum": min(lums),
            "max_lum": max(lums),
            "avg_lum": sum(lums) / len(lums),
            "avg_delta": sum(deltas) / len(deltas),
            "max_delta": max(deltas),
        }
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def is_head_calm_and_speech_free(video_path: str, head_sec: float, speech_profile: Optional[dict]) -> bool:
    """Returns True ONLY if opening `[0, head_sec + 1.0s]` has zero overlapping speech."""
    if _window_overlaps_speech(0.0, head_sec, speech_profile, pad=1.0) > 0.15:
        return False
    stats = _sample_window_motion_stats(video_path, 0.5, max(2.0, head_sec - 0.5), n_frames=3)
    if stats and (stats["min_lum"] < 14.0 or stats["max_delta"] > 22.0):
        return False
    return True


def is_tail_calm_and_speech_free(video_path: str, tail_sec: float, speech_profile: Optional[dict]) -> bool:
    """Returns True ONLY if closing `[dur - tail_sec - 1.0s, dur]` is calm and speech-free."""
    dur = float((speech_profile or {}).get("duration_sec") or _probe_video_duration(video_path) or 0.0)
    if dur <= tail_sec + 5.0:
        return False
    st = max(0.0, dur - tail_sec)
    if _window_overlaps_speech(st, dur, speech_profile, pad=1.0) > 0.15:
        return False
    stats = _sample_window_motion_stats(video_path, st, tail_sec - 0.4, n_frames=3)
    if stats and (stats["min_lum"] < 14.0 or stats["max_delta"] > 22.0):
        return False
    return True


def _parse_chap_ts(line: str) -> Optional[float]:
    m = re.match(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\s*[-:]\s*(.*)$", str(line or ""))
    if not m:
        return None
    h = int(m.group(1) or 0)
    mn = int(m.group(2))
    sc = int(m.group(3))
    return float(h * 3600 + mn * 60 + sc)


def find_best_calm_transition_broll(
    video_path: str,
    clip_dur: float,
    speech_profile: Optional[dict],
    chapters: Optional[list] = None,
    profile: Optional[dict] = None,
    prefer_late: bool = True,
) -> dict:
    """
    Finds the best `clip_dur`-second calm non-action driving/walking/scenic window inside `video_path`:
      - Strict zero-speech margin (`>= 1.0s`) preferred so creator/NPC dialogue NEVER clashes.
      - Prefers chapters matching `profile['broll_keywords']` (and rejects combat/cutscene/menu chapters).
      - Confirms natural smooth traversal motion (`18 < lum < 235`, `1.5 <= avg_delta <= 16.5`).
    Returns dict `{start, end, score, speech_overlap_sec, chapter_label, low_speech_fallback}`.
    """
    dur = float((speech_profile or {}).get("duration_sec") or _probe_video_duration(video_path) or 0.0)
    prof = profile or get_series_editorial_profile("", os.path.basename(video_path))
    if dur <= clip_dur + 10.0:
        return {"start": 2.0, "end": 2.0 + clip_dur, "score": 0.0, "speech_overlap_sec": 0.0, "chapter_label": "", "low_speech_fallback": True}

    parsed_chaps = []
    for c_line in (chapters or []):
        c_str = c_line.get("title", "") if isinstance(c_line, dict) else str(c_line)
        ts_c = _parse_chap_ts(c_str)
        if ts_c is not None:
            parsed_chaps.append((ts_c, c_str))

    broll_kws = tuple(k.lower() for k in prof.get("broll_keywords", ()))
    bad_chap_kws = ("cutscene", "combat", "gunfight", "boss", "robbery", "chase", "shootout", "menu", "customize", "wardrobe", "shop", "magazine")

    def _chapter_bonus_at(t_mid: float) -> Tuple[float, str]:
        best_c = ""
        for ts_c, c_str in parsed_chaps:
            if ts_c <= t_mid:
                best_c = c_str
            else:
                break
        c_low = best_c.lower()
        bonus = 0.0
        if any(k in c_low for k in broll_kws):
            bonus += 35.0
        if any(b in c_low for b in bad_chap_kws):
            bonus -= 30.0
        return bonus, best_c

    # Search Speech-Free gaps first, plus sliding 8s candidates across preferred zone (last 40% if prefer_late else 10%..55%)
    segs = (speech_profile or {}).get("segments") or []
    candidate_starts = []
    if segs:
        cursor = 5.0
        for s in sorted(segs, key=lambda x: float(x.get("start", 0.0))):
            st = float(s.get("start", 0.0))
            en = float(s.get("end", 0.0))
            if (st - 1.2) - (cursor + 1.2) >= clip_dur:
                gap_s = cursor + 1.2
                gap_e = st - 1.2
                # Add start, middle, and late positions in large silent traversal gaps
                candidate_starts.append(gap_s)
                if gap_e - gap_s >= clip_dur * 2.0:
                    candidate_starts.append(round((gap_s + gap_e - clip_dur) / 2.0, 2))
                    candidate_starts.append(round(gap_e - clip_dur, 2))
            cursor = max(cursor, en)
        if (dur - 5.0) - (cursor + 1.2) >= clip_dur:
            candidate_starts.append(round(cursor + 1.2, 2))

    # Also add regular grid points as fallback (in case talkative session has small overlap or no speech map)
    grid_lo = max(12.0, dur * (0.52 if prefer_late else 0.10))
    grid_hi = min(dur - clip_dur - 5.0, dur * (0.98 if prefer_late else 0.55))
    if grid_hi > grid_lo:
        step = max(15.0, (grid_hi - grid_lo) / 18.0)
        cur = grid_lo
        while cur <= grid_hi:
            candidate_starts.append(round(cur, 2))
            cur += step

    # Deduplicate within 4s & keep valid bounds
    dedup = []
    for cs in sorted(set(candidate_starts)):
        if cs < 5.0 or cs + clip_dur > dur - 3.0:
            continue
        if not dedup or (cs - dedup[-1]) >= 4.0:
            dedup.append(cs)

    scored = []
    for cs in dedup:
        ov = _window_overlaps_speech(cs, cs + clip_dur, speech_profile, pad=1.0)
        ch_bonus, ch_lbl = _chapter_bonus_at(cs + clip_dur * 0.5)
        recency_pref = 12.0 * (cs / max(1.0, dur)) if prefer_late else 12.0 * (1.0 - cs / max(1.0, dur))
        pre_score = (-ov * 25.0) + ch_bonus + recency_pref
        scored.append((pre_score, ov, cs, ch_lbl))

    scored.sort(key=lambda x: x[0], reverse=True)
    # Visually probe top 10 candidates
    best_pick = None
    best_total = -1e9
    for pre_sc, ov, cs, ch_lbl in scored[:10]:
        st_m = _sample_window_motion_stats(video_path, cs, clip_dur, n_frames=4)
        vis_bonus = 0.0
        if st_m:
            if st_m["min_lum"] < 18.0 or st_m["max_lum"] > 235.0:
                vis_bonus -= 50.0  # avoid fade-to-black or flashbang
            elif 2.2 <= st_m["avg_delta"] <= 13.5:
                vis_bonus += 25.0  # smooth calm driving / walking
            elif 1.0 <= st_m["avg_delta"] < 2.2:
                vis_bonus += 8.0   # slow walk / safehouse
            elif st_m["max_delta"] > 22.0:
                vis_bonus -= 35.0  # avoid high-chaos explosion/combat
        tot = pre_sc + vis_bonus
        if tot > best_total:
            best_total = tot
            best_pick = {
                "start": round(cs, 2),
                "end": round(cs + clip_dur, 2),
                "score": round(tot, 2),
                "speech_overlap_sec": ov,
                "chapter_label": ch_lbl,
                "low_speech_fallback": ov > 0.25,
            }

    if best_pick:
        return best_pick
    fallback_st = max(5.0, round(dur * 0.65, 2))
    return {
        "start": fallback_st,
        "end": round(min(dur - 2.0, fallback_st + clip_dur), 2),
        "score": 0.0,
        "speech_overlap_sec": _window_overlaps_speech(fallback_st, fallback_st + clip_dur, speech_profile, pad=0.5),
        "chapter_label": "",
        "low_speech_fallback": True,
    }


def _probe_concat_stream_spec(video_path: str) -> dict:
    cmd = [
        _bin("ffprobe"), "-v", "error",
        "-select_streams", "v:0",
        "-show_entries",
        "stream=codec_name,profile,level,pix_fmt,width,height,r_frame_rate,avg_frame_rate,time_base,bit_rate,color_range,color_space,color_transfer,color_primaries",
        "-of", "json",
        video_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
    try:
        st = (json.loads(res.stdout).get("streams") or [{}])[0]
    except Exception:
        st = {}
    tb = str(st.get("time_base") or "1/16000")
    timescale = tb.split("/")[1] if "/" in tb else "16000"
    fps_expr = str(st.get("r_frame_rate") or "60/1")
    if fps_expr in ("0/0", ""):
        fps_expr = "60/1"
    return {
        "codec_name": str(st.get("codec_name") or "h264").lower(),
        "profile": str(st.get("profile") or "High"),
        "level": int(st.get("level") or 51),
        "pix_fmt": str(st.get("pix_fmt") or "yuv420p"),
        "width": int(st.get("width") or 1920),
        "height": int(st.get("height") or 1080),
        "fps_expr": fps_expr,
        "timescale": str(timescale),
        "bit_rate": int(st.get("bit_rate") or 12000000),
        "color_range": str(st.get("color_range") or "tv"),
        "color_space": str(st.get("color_space") or "bt709"),
        "color_transfer": str(st.get("color_transfer") or "bt709"),
        "color_primaries": str(st.get("color_primaries") or "bt709"),
    }


def _render_broll_segment(
    src_video: str,
    broll_start: float,
    broll_dur: float,
    spec: dict,
    out_video_only: str,
    out_audio_wav: str,
    voice_wav: str,
    is_outro: bool,
    low_speech_fallback: bool,
    game_title: str = "",
) -> float:
    """
    Renders ONLY a short (~13-16s) hardware/stream-matched B-roll video clip (`out_video_only`)
    and mixed 48 kHz WAV (`out_audio_wav`) for Intro B-Roll Prepend or End-Screen Outro Append.
    Returns exact probed video duration of `out_video_only`.
    """
    ffmpeg_bin = _bin("ffmpeg")
    if is_outro:
        # Guarantee a clean 12-16s End-Screen window so YouTube end-screen cards never overlap combat/story
        broll_dur = max(12.0, min(16.0, float(broll_dur)))
    is_hevc = spec["codec_name"] in ("hevc", "hvc1")
    # Video clip (visual fades + optional subtle dark vignette at very bottom/edges on outro)
    vf_parts = [
        f"fps={spec['fps_expr']}",
        f"scale={spec['width']}:{spec['height']}:flags=lanczos",
        "setsar=1",
        f"format={spec['pix_fmt']}",
    ]
    fade_in_d = 0.45 if is_outro else 0.35
    fade_out_d = 0.60 if is_outro else 0.45
    fade_out_st = max(1.0, broll_dur - fade_out_d)
    if is_outro:
        # Subtle edge vignette leaving center clear for YouTube End-Screen cards & clean contrast
        vf_parts.append("vignette=angle=PI/5")
    vf_parts.append(f"fade=t=in:st=0:d={fade_in_d:.2f}")
    vf_parts.append(f"fade=t=out:st={fade_out_st:.2f}:d={fade_out_d:.2f}")
    vf_str = ",".join(vf_parts)

    cmd_v = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{broll_start:.3f}", "-t", f"{broll_dur:.3f}",
        "-i", src_video,
        "-an",
        "-vf", vf_str,
    ]
    if is_hevc:
        cmd_v.extend([
            "-c:v", "hevc_videotoolbox",
            "-b:v", f"{max(6000000, min(24000000, spec['bit_rate']))}",
            "-tag:v", "hvc1",
        ])
    else:
        lvl_str = f"{spec['level'] // 10}.{spec['level'] % 10}" if spec["level"] >= 10 else "4.2"
        cmd_v.extend([
            "-c:v", "h264_videotoolbox",
            "-profile:v", "high" if "high" in spec["profile"].lower() else "main",
            "-level:v", lvl_str,
            "-b:v", f"{max(6000000, min(24000000, spec['bit_rate']))}",
        ])
    cmd_v.extend([
        "-r", spec["fps_expr"],
        "-video_track_timescale", spec["timescale"],
        "-colorspace", spec["color_space"],
        "-color_primaries", spec["color_primaries"],
        "-color_trc", spec["color_transfer"],
        "-color_range", spec["color_range"],
        out_video_only,
    ])
    subprocess.run(cmd_v, check=True, timeout=180)
    actual_v_dur = _probe_video_duration(out_video_only) or broll_dur

    # Render mixed B-roll WAV synced EXACTLY to `actual_v_dur`
    bg_vol = 0.08 if low_speech_fallback else 0.26
    vo_delay_ms = 550 if is_outro else 350
    af_broll = (
        f"[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"atrim=duration={actual_v_dur:.4f},asetpts=PTS-STARTPTS,"
        f"volume={bg_vol:.2f},afade=t=in:st=0:d={fade_in_d:.2f},afade=t=out:st={max(0.5, actual_v_dur - fade_out_d):.3f}:d={fade_out_d:.2f}[bg];"
        f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"adelay={vo_delay_ms}|{vo_delay_ms},apad=whole_dur={actual_v_dur:.4f},atrim=duration={actual_v_dur:.4f}[vo];"
        f"[bg][vo]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.891:attack=5:release=50:level=disabled[aout]"
    )
    subprocess.run([
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{broll_start:.3f}", "-t", f"{actual_v_dur + 0.5:.3f}", "-i", src_video,
        "-i", voice_wav,
        "-filter_complex", af_broll,
        "-map", "[aout]",
        "-acodec", "pcm_f32le", "-ar", "48000", "-ac", "2",
        out_audio_wav,
    ], check=True, timeout=120)
    return actual_v_dur


def splice_studio_intro_and_outro(
    video_path: str,
    intro_audio_path: Optional[str],
    outro_audio_path: Optional[str],
    game_title: str,
    part_num: int,
    subtitle: str,
    chapters: Optional[list] = None,
    speech_profile: Optional[dict] = None,
    profile: Optional[dict] = None,
) -> dict:
    """
    Studio-grade Intro/Outro Splicer:
    - Uses Direct Audio-Ducked Mix (zero video re-encode) whenever the episode's opening/closing
      is calm & speech-free (or series `allow_broll_prepend_append` is False).
    - When `allow_broll_prepend_append` is True and opening/closing already has active dialogue,
      renders ONLY a matched 13-16s calm driving/walking/scenic B-roll clip and concatenates
      losslessly (`-c:v copy` on the entire main episode) + emits one continuous sample-locked
      48 kHz 320k AAC stream (zero cumulative A/V sync drift!).
    """
    res_empty = {
        "applied": False,
        "intro_applied": False,
        "outro_applied": False,
        "intro_mode": "none",
        "outro_mode": "none",
        "intro_prepended_sec": 0.0,
        "outro_appended_sec": 0.0,
        "outro_start_sec": None,
        "broll_intro_src": None,
        "broll_outro_src": None,
    }
    if not video_path or not os.path.exists(video_path):
        return res_empty
    main_dur = _probe_video_duration(video_path)
    if main_dur < 60.0:
        return res_empty
    if not intro_audio_path and not outro_audio_path:
        return res_empty

    prof = profile or get_series_editorial_profile(game_title, os.path.basename(video_path))
    if speech_profile is None:
        try:
            from audio_mastering import get_video_speech_profile
            speech_profile = get_video_speech_profile(video_path, game_title=game_title, full_timeline=True)
        except Exception:
            speech_profile = {}

    from voice_intro_outro_mixer import INTROS_DIR, OUTROS_DIR, master_voice_clip
    from audio_mastering import _get_aac_encoder, _probe_container_metadata, _build_metadata_flags

    ffmpeg_bin = _bin("ffmpeg")
    sr = 48000
    tmp_dir = tempfile.mkdtemp(prefix="sa_studio_splice_")
    try:
        # 1. Prepare mastered 48kHz WAV voice tracks
        intro_wav = os.path.join(tmp_dir, "intro_vo.wav")
        intro_dur = 0.0
        if intro_audio_path and os.path.exists(intro_audio_path):
            if os.path.abspath(INTROS_DIR) in os.path.abspath(intro_audio_path):
                subprocess.run([ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", intro_audio_path, "-ar", str(sr), "-ac", "2", intro_wav], check=True)
                intro_dur = _probe_video_duration(intro_wav)
            else:
                intro_dur = master_voice_clip(intro_audio_path, intro_wav, sample_rate=sr)

        outro_wav = os.path.join(tmp_dir, "outro_vo.wav")
        outro_dur = 0.0
        if outro_audio_path and os.path.exists(outro_audio_path):
            if os.path.abspath(OUTROS_DIR) in os.path.abspath(outro_audio_path):
                subprocess.run([ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", outro_audio_path, "-ar", str(sr), "-ac", "2", outro_wav], check=True)
                outro_dur = _probe_video_duration(outro_wav)
            else:
                outro_dur = master_voice_clip(outro_audio_path, outro_wav, sample_rate=sr)

        if intro_dur <= 0.1 and outro_dur <= 0.1:
            return res_empty

        # 2. Decide per-end mode: Direct Audio Duck vs Calm B-Roll Splicing
        is_webm_src = os.path.splitext(video_path)[1].lower() == ".webm"
        allow_broll = bool(prof.get("allow_broll_prepend_append", True)) and not is_webm_src
        intro_mode = "none"
        if intro_dur > 0.1:
            if is_head_calm_and_speech_free(video_path, intro_dur + 1.0, speech_profile) or not allow_broll:
                intro_mode = "direct_duck"
            else:
                intro_mode = "broll_prepend"

        outro_mode = "none"
        if outro_dur > 0.1:
            if is_tail_calm_and_speech_free(video_path, outro_dur + 1.5, speech_profile) or not allow_broll:
                outro_mode = "direct_duck"
            else:
                outro_mode = "broll_append"

        # Fast path: both are direct_duck -> delegate directly to lossless audio-mix path without rendering B-roll video
        need_broll = (intro_mode == "broll_prepend") or (outro_mode == "broll_append")
        spec = _probe_concat_stream_spec(video_path) if need_broll else None

        intro_broll_v = os.path.join(tmp_dir, "broll_intro_v.mp4")
        intro_broll_a = os.path.join(tmp_dir, "broll_intro_a.wav")
        intro_prepended_sec = 0.0
        broll_intro_src = None
        if intro_mode == "broll_prepend":
            b_pick = find_best_calm_transition_broll(video_path, intro_dur + 1.6, speech_profile, chapters=chapters, profile=prof, prefer_late=False)
            b_dur_req = max(6.0, round(b_pick["end"] - b_pick["start"], 3))
            intro_prepended_sec = _render_broll_segment(
                video_path, b_pick["start"], b_dur_req, spec,
                intro_broll_v, intro_broll_a, intro_wav,
                is_outro=False, low_speech_fallback=bool(b_pick.get("low_speech_fallback")),
                game_title=game_title,
            )
            broll_intro_src = (b_pick["start"], b_pick["end"])

        outro_broll_v = os.path.join(tmp_dir, "broll_outro_v.mp4")
        outro_broll_a = os.path.join(tmp_dir, "broll_outro_a.wav")
        outro_appended_sec = 0.0
        broll_outro_src = None
        if outro_mode == "broll_append":
            b_pick = find_best_calm_transition_broll(video_path, outro_dur + 2.2, speech_profile, chapters=chapters, profile=prof, prefer_late=True)
            b_dur_req = max(8.0, round(b_pick["end"] - b_pick["start"], 3))
            outro_appended_sec = _render_broll_segment(
                video_path, b_pick["start"], b_dur_req, spec,
                outro_broll_v, outro_broll_a, outro_wav,
                is_outro=True, low_speech_fallback=bool(b_pick.get("low_speech_fallback")),
                game_title=game_title,
            )
            broll_outro_src = (b_pick["start"], b_pick["end"])

        # 3. Prepare Main Body Video (video-only lossless) & Main Body Audio WAV (with any direct_duck overlays)
        main_a_wav = os.path.join(tmp_dir, "main_body_a.wav")
        main_v_dur = main_dur
        if need_broll:
            main_v_only = os.path.join(tmp_dir, "main_v_only.mp4")
            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-map", "0:v:0", "-c:v", "copy", "-an", main_v_only,
            ], check=True, timeout=300)
            main_v_dur = _probe_video_duration(main_v_only) or main_dur

        # Render main body audio matching exact `main_v_dur` with smooth direct_duck if requested
        direct_inputs = ["-i", video_path]
        duck_parts = []
        mix_tags = ["[ga]"]
        idx_in = 1
        extra_filters = []
        if intro_mode == "direct_duck":
            direct_inputs.extend(["-i", intro_wav])
            d_end = round(intro_dur + 0.75, 2)
            duck_parts.append(
                f"if(between(t,0,0.45),1.0-0.75*(t/0.45),"
                f"if(between(t,0.45,{d_end}),0.25,"
                f"if(between(t,{d_end},{d_end+0.85:.2f}),0.25+0.75*((t-{d_end})/0.85),PLACEHOLDER_TAIL)))"
            )
            extra_filters.append(f"[{idx_in}:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,adelay=300|300[vi]")
            mix_tags.append("[vi]")
            idx_in += 1

        if outro_mode == "direct_duck":
            direct_inputs.extend(["-i", outro_wav])
            outro_st = max(5.0, main_v_dur - outro_dur - 1.2)
            outro_ms = int(round(outro_st * 1000))
            o_st = round(max(4.0, outro_st - 0.5), 2)
            tail_expr = f"if(between(t,{o_st},{o_st+0.60:.2f}),1.0-0.75*((t-{o_st})/0.60),if(gte(t,{o_st+0.60:.2f}),0.25,1.0))"
            extra_filters.append(f"[{idx_in}:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,adelay={outro_ms}|{outro_ms}[vo]")
            mix_tags.append("[vo]")
            idx_in += 1
        else:
            tail_expr = "1.0"

        if duck_parts:
            duck_expr = duck_parts[0].replace("PLACEHOLDER_TAIL", tail_expr)
            ga_filter = f"[0:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={main_v_dur:.4f},volume='{duck_expr}':eval=frame[ga]"
        elif outro_mode == "direct_duck":
            ga_filter = f"[0:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={main_v_dur:.4f},volume='{tail_expr}':eval=frame[ga]"
        else:
            ga_filter = f"[0:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={main_v_dur:.4f}[ga]"

        main_fc = ";".join(
            [ga_filter]
            + extra_filters
            + [
                f"{''.join(mix_tags)}amix=inputs={len(mix_tags)}:duration=first:dropout_transition=0:normalize=0,"
                f"apad=whole_dur={main_v_dur:.4f},atrim=duration={main_v_dur:.4f},"
                f"alimiter=limit=0.891:attack=5:release=50:level=disabled[aout]"
            ]
        )
        subprocess.run([
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
            *direct_inputs,
            "-filter_complex", main_fc,
            "-map", "[aout]",
            "-acodec", "pcm_f32le", "-ar", str(sr), "-ac", "2",
            main_a_wav,
        ], check=True, timeout=300)

        # 4. Concatenate lossless Video Stream + encode ONE unified 48kHz 320k AAC Audio Stream
        orig_meta = _probe_container_metadata(video_path)
        orig_size = os.path.getsize(video_path)
        orig_atime = os.path.getatime(video_path)
        orig_mtime = os.path.getmtime(video_path)
        ext_f = os.path.splitext(video_path)[1].lower() or ".mp4"
        existing_cmt = (orig_meta.get("comment") or "").strip()
        if "sa_voice_mixed" not in existing_cmt:
            new_cmt = f"{existing_cmt}+sa_voice_mixed" if existing_cmt else "sa_voice_mixed"
        else:
            new_cmt = existing_cmt
        meta_flags = _build_metadata_flags(orig_meta, ext_f, orig_size=orig_size, comment_tag=new_cmt)

        aac_enc = "libopus" if ext_f == ".webm" else _get_aac_encoder()
        a_br = "256k" if ext_f == ".webm" else "320k"
        unified_aac = os.path.join(tmp_dir, "unified.webm" if ext_f == ".webm" else "unified.m4a")
        temp_final = os.path.join(os.path.dirname(os.path.abspath(video_path)), f".studio_splice_tmp_{os.path.basename(video_path)}")

        if need_broll:
            v_segs = []
            a_segs = []
            if intro_mode == "broll_prepend":
                v_segs.append(intro_broll_v)
                a_segs.append(intro_broll_a)
            v_segs.append(main_v_only)
            a_segs.append(main_a_wav)
            if outro_mode == "broll_append":
                v_segs.append(outro_broll_v)
                a_segs.append(outro_broll_a)

            v_concat_txt = os.path.join(tmp_dir, "v_concat.txt")
            with open(v_concat_txt, "w") as vf:
                for vp in v_segs:
                    vf.write(f"file '{vp}'\n")
            concat_v_only = os.path.join(tmp_dir, "concat_v_only.mp4")
            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-fflags", "+genpts", "-f", "concat", "-safe", "0", "-i", v_concat_txt,
                "-c:v", "copy", concat_v_only,
            ], check=True, timeout=300)

            a_in_args = []
            for ap in a_segs:
                a_in_args.extend(["-i", ap])
            if len(a_segs) == 2:
                # Subtle 0.12s smooth crossfade across B-roll boundary
                a_fc = "[0:a][1:a]acrossfade=d=0.12:c1=tri:c2=tri[aout]" if False else "[0:a][1:a]concat=n=2:v=0:a=1[aout]"
            else:
                a_fc = "".join(f"[{i}:a]" for i in range(len(a_segs))) + f"concat=n={len(a_segs)}:v=0:a=1[aout]"
            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                *a_in_args,
                "-filter_complex", a_fc, "-map", "[aout]",
                "-c:a", aac_enc, "-b:a", a_br, "-ar", str(sr), "-ac", "2",
                unified_aac,
            ], check=True, timeout=300)

            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-i", concat_v_only, "-i", unified_aac,
                "-map", "0:v:0", "-map", "1:a:0",
                *meta_flags, "-c", "copy", temp_final,
            ], check=True, timeout=300)
        else:
            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-i", main_a_wav,
                "-c:a", aac_enc, "-b:a", a_br, "-ar", str(sr), "-ac", "2",
                unified_aac,
            ], check=True, timeout=300)
            subprocess.run([
                ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path, "-i", unified_aac,
                "-map", "0:v:0", "-map", "1:a:0",
                *meta_flags, "-c", "copy", temp_final,
            ], check=True, timeout=300)

        new_size = os.path.getsize(temp_final)
        if new_size < orig_size * 0.90:
            if os.path.exists(temp_final):
                os.remove(temp_final)
            return res_empty

        shutil.move(temp_final, video_path)
        os.utime(video_path, (orig_atime, orig_mtime))
        outro_start_sec = (
            round(intro_prepended_sec + main_v_dur, 2)
            if outro_mode == "broll_append"
            else (round(intro_prepended_sec + max(5.0, main_v_dur - outro_dur - 1.2), 2) if outro_mode == "direct_duck" else None)
        )
        return {
            "applied": True,
            "intro_applied": intro_mode != "none",
            "outro_applied": outro_mode != "none",
            "intro_mode": intro_mode,
            "outro_mode": outro_mode,
            "intro_prepended_sec": round(intro_prepended_sec, 2),
            "outro_appended_sec": round(outro_appended_sec, 2),
            "outro_start_sec": outro_start_sec,
            "broll_intro_src": broll_intro_src,
            "broll_outro_src": broll_outro_src,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def shift_chapters_and_vtt(
    chapters: Optional[list],
    vtt_path: Optional[str],
    intro_prepend_sec: float = 0.0,
    outro_start_sec: Optional[float] = None,
    outro_appended_sec: float = 0.0,
) -> list:
    """
    Shifts all chapter timestamps & WebVTT cues when a calm B-roll intro is prepended,
    inserts `00:00 - [Intro]: Welcome Back`, and appends `{MM:SS} - [Outro]: End Screen & Next Episode`.
    """
    shifted = []
    shift_s = max(0.0, float(intro_prepend_sec or 0.0))
    if shift_s > 0.5:
        shifted.append("00:00 - [Intro]: Welcome Back")

    for ch in (chapters or []):
        s_ch = str(ch).strip()
        ts_val = _parse_chap_ts(s_ch)
        if ts_val is None:
            shifted.append(s_ch)
            continue
        if shift_s > 0.5 and ts_val == 0.0 and ("[Outro]" in s_ch or "[Intro]" in s_ch):
            continue
        rest = re.sub(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\s*[-:]\s*", "", s_ch).strip()
        new_ts = max(0.0, ts_val + shift_s)
        if shift_s > 0.5 and ts_val == 0.0 and rest:
            shifted.append(f"{_fmt_mmss(new_ts)} - {rest}")
        else:
            shifted.append(f"{_fmt_mmss(new_ts)} - {rest}")

    if outro_appended_sec > 0.5 and outro_start_sec is not None:
        safe_outro_sec = max(0.0, float(outro_start_sec))
        # Clamp strictly below video EOF so integer rounding never places Outro >= duration
        if outro_appended_sec >= 2.0:
            safe_outro_sec = max(0.0, min(safe_outro_sec, safe_outro_sec + float(outro_appended_sec) - 2.0))
        outro_ts = _fmt_mmss(int(safe_outro_sec))
        if not any("[Outro]:" in ln for ln in shifted):
            shifted.append(f"{outro_ts} - [Outro]: End Screen & Next Episode")

    if vtt_path and os.path.exists(vtt_path):
        try:
            with open(vtt_path, "r") as vf:
                raw_vtt = vf.read()
            if shift_s > 0.5:
                def _fmt_vtt_ts(sec_v: float) -> str:
                    h, rem = divmod(max(0.0, sec_v), 3600.0)
                    m, s = divmod(rem, 60.0)
                    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"

                def _parse_vtt_ts(ts_s: str) -> float:
                    pts = [float(x) for x in ts_s.replace(",", ".").split(":")]
                    if len(pts) == 3:
                        return pts[0] * 3600.0 + pts[1] * 60.0 + pts[2]
                    if len(pts) == 2:
                        return pts[0] * 60.0 + pts[1]
                    return 0.0

                def _repl(match):
                    t1 = _parse_vtt_ts(match.group(1)) + shift_s
                    t2 = _parse_vtt_ts(match.group(2)) + shift_s
                    return f"{_fmt_vtt_ts(t1)} --> {_fmt_vtt_ts(t2)}"

                upd_vtt = re.sub(r"(\d{2}:\d{2}(?::\d{2})?[.,]\d{3})\s*-->\s*(\d{2}:\d{2}(?::\d{2})?[.,]\d{3})", _repl, raw_vtt)
                with open(vtt_path, "w") as vf:
                    vf.write(upd_vtt)
        except Exception:
            pass
    return shifted
