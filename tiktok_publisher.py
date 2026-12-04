#!/usr/bin/env python3
"""
The Silent Game Archive — Unified TikTok Studio Publisher & 2/Day Scheduler (v2.0)
==================================================================================
Architecture & Guardrails:
1. Single Unified Queue (`tiktok_schedule.json`):
   - Strictly 2 prime gaming slots per day in Eastern Time (`America/New_York`):
     * Slot 1: 12:00 PM ET (Midday lunch / global gaming window)
     * Slot 2:  7:00 PM ET (Prime-time US evening gaming window)
   - Round-robin series interleaving so consecutive TikToks rotate across active series
     (`AFK Journey`, `Call of Duty: MW4 DMZ`, `Call of Duty: MW4 Multiplayer`, `PlinkIdle`, `Hunt Showdown 1896`, etc.).
   - Strict 1-clip-per-episode & 14-day episode deduplication (`(game, part)` never posted twice in 14 days).
2. Triple-Layer Anti-Burst Protection:
   - Hard >= 6.0 hour minimum cooldown (`MIN_HOURS_BETWEEN_POSTS = 6.0`) enforced inside `publish_short_to_tiktok()`.
   - Hard 2 posts/day cap (`MAX_DAILY_POSTS = 2` per Eastern calendar day).
   - Active Prime-Window Dispatch Only (`12:00–14:45 ET` & `19:00–21:45 ET`): missed/offline past slots roll forward
     cleanly to the next open future slot and NEVER dump back-to-back on wakeup.
3. True Post-Upload Verification:
   - Captures pre-upload `Posts <N>` count on `/tiktokstudio/content`, uploads in an isolated tab,
     then reloads `/tiktokstudio/content` cleanly to confirm the post actually landed before recording it as published.
4. Zero Self-Comments & Zero Forbidden Terms:
   - Captions carry the scroll-stopping hook + clean YouTube CTA (`@thesilentgamearchive — link in bio`).
   - Strictly 0% occurrences of 'walkthrough', 'walk-through', 'walkthru'.
"""

import os
import re
import sys
import json
import time
import random
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
SESSION_FILE = os.path.join(BASE_DIR, "tiktok_session.json")
TOKENS_FILE = os.path.join(BASE_DIR, "tiktok_tokens.json")
PROFILE_DIR = os.path.expanduser("~/.tiktok_chrome_profile")
LEDGER_FILE = os.path.join(BASE_DIR, "tiktok_publish_ledger.json")
TIKTOK_SCHEDULE_FILE = os.path.join(BASE_DIR, "tiktok_schedule.json")
SHORTS_SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")
SHORTS_DIR = os.path.join(BASE_DIR, "social_media_packages", "shorts")
UPCOMING_DIR = os.path.join(BASE_DIR, "social_media_packages", "upcoming")

ET_TZ = ZoneInfo("America/New_York")
PRIME_ET_SLOTS = ((12, 0), (19, 0))          # 12:00 PM ET & 7:00 PM ET
PRIME_WINDOW_GRACE_MINUTES = 165             # 2h 45m dispatch window per slot; never catch-up burst after window
MIN_HOURS_BETWEEN_POSTS = 6.0                # Hard >= 6.0h minimum gap between any two TikTok uploads
MAX_DAILY_POSTS = 2                          # Hard ceiling: max 2 TikTok uploads per ET calendar day
EPISODE_DEDUP_DAYS = 14                      # Never post 2 clips from the same (game, part) within 14 days


def inject_tiktok_sessionid(sessionid: str) -> bool:
    """Saves a TikTok sessionid cookie directly into tiktok_session.json for Playwright."""
    sessionid = (sessionid or "").strip()
    if not sessionid:
        return False
    state = {
        "cookies": [
            {
                "name": "sessionid",
                "value": sessionid,
                "domain": ".tiktok.com",
                "path": "/",
                "expires": int(time.time()) + 86400 * 180,
                "httpOnly": True,
                "secure": True,
                "sameSite": "None",
            },
            {
                "name": "sessionid_ss",
                "value": sessionid,
                "domain": ".tiktok.com",
                "path": "/",
                "expires": int(time.time()) + 86400 * 180,
                "httpOnly": True,
                "secure": True,
                "sameSite": "None",
            },
        ],
        "origins": [],
    }
    with open(SESSION_FILE, "w") as f:
        json.dump(state, f, indent=2)
    return True


def sanitize_tiktok_text(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", text)
    cleaned = re.sub(r"(?i)\bwalkthru\b", "Playthrough", cleaned)
    return cleaned.strip()


def _normalize_game_key(game_title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (game_title or "").lower())


def _load_gemini_key() -> str:
    val = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not val and os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE) as f:
                for line in f:
                    ls = line.strip()
                    if ls.startswith("GEMINI_API_KEY=") or ls.startswith("GOOGLE_API_KEY="):
                        val = ls.split("=", 1)[1].strip(' "\'')
                        if val:
                            break
        except Exception:
            pass
    return val or ""


def inspect_video_clip_ground_truth(video_path: str, game_title: str = "") -> dict:
    """
    Samples 4 actual frames (at 3s, 10s, 18s, and 26s) from the vertical Short MP4 before publishing to TikTok,
    running Apple Vision OCR + combat scoring so the TikTok caption 100% matches the visual content on screen,
    NEVER claims a mode/floor/boss that isn't playing in the clip, and REJECTS any legacy Short with burned-in PIL text or menu screens.
    """
    info = {
        "ocr_summary": "",
        "verified_mode": "",
        "primary_opening_mode": "",
        "is_traversal_or_dialogue": False,
        "has_legacy_burned_text": False,
        "is_static_menu": False,
        "max_combat_score": 0.0,
        "frame_paths": [],
    }
    if not video_path or not os.path.exists(video_path):
        return info
    try:
        import subprocess
        import tempfile
        from game_vision_extractor import run_local_ocr_on_image
        from ai_shorts_discovery import extract_onscreen_mode_or_boss, score_combat_frame

        ocr_chunks = []
        scores = []
        modes = []
        for idx, ts in enumerate((3, 10, 18, 26)):
            tmp_jpg = os.path.join(tempfile.gettempdir(), f"tt_verify_{os.getpid()}_{ts}.jpg")
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path, "-frames:v", "1", "-q:v", "3", "-vf", "scale=720:-1", "-update", "1", tmp_jpg],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
            )
            if os.path.exists(tmp_jpg):
                info["frame_paths"].append(tmp_jpg)
                txt = (run_local_ocr_on_image(tmp_jpg) or "").strip()
                if txt:
                    ocr_chunks.append(re.sub(r"\s+", " ", txt)[:120])
                m_hit = extract_onscreen_mode_or_boss(txt, game_title=game_title)
                if m_hit:
                    if not info["primary_opening_mode"] and idx <= 2:
                        info["primary_opening_mode"] = m_hit
                    if m_hit not in modes:
                        modes.append(m_hit)
                sc = score_combat_frame(tmp_jpg)
                scores.append(sc)
        joined_ocr = " | ".join(ocr_chunks)
        low_ocr = joined_ocr.lower()
        info["ocr_summary"] = joined_ocr[:360]
        info["max_combat_score"] = max(scores) if scores else 0.0
        if info["primary_opening_mode"]:
            info["verified_mode"] = info["primary_opening_mode"]
        elif modes:
            info["verified_mode"] = modes[0]
        if any(w in low_ocr for w in ("gallop", "canter", "dismount", "horse stamina", "go to the", "follow ", "talk to ")):
            info["is_traversal_or_dialogue"] = True
        if any(w in low_ocr for w in ("clutch ", "no commentary", "can they survive", "click the button", "can this hero win", "full playthrough archiv")):
            info["has_legacy_burned_text"] = True
        if any(w in low_ocr for w in ("settings graphics", "quick chitchat", "upgrade inventory", "drop item here to sell", "safari back")):
            info["is_static_menu"] = True
    except Exception:
        pass
    return info


BANNED_HOOK_CLICHES = (
    "so intense so fast",
    "that intense so fast",
    "get so intense",
    "get that intense",
    "get so insane",
    "get this insanely",
    "that insanely fast",
    "wait until you see",
    "wait till you see",
    "wait for the",
    "wait for how",
    "zero chill",
    "hits different",
    "walkthrough",
    "headphones",
    "masterclass",
    "testament",
    "iconic",
)


def _clean_quest_subtitle(raw_sub: str) -> str:
    """Strips raw OCR garbage, URLs, timers, filenames, brackets, and duplicate FPS/date tags from a quest subtitle."""
    s = str(raw_sub or "")
    if re.search(r"(?:video_short|short_[A-Za-z0-9_]+|\.mp4|\.mov|_SPLIT_PT)", s, flags=re.I):
        s = re.sub(r"\b(?:video_short_9x16|short_[A-Za-z0-9_]+)\b", "", s, flags=re.I)
        s = re.sub(r"\.(?:mp4|mov|mkv)\b", "", s, flags=re.I)
    s = re.sub(r"\b\S+\.(?:com|net|org|io)\b", "", s, flags=re.I)
    s = re.sub(r"\b\d+:\d+(?:\.\d+)?\b", "", s)
    s = re.sub(r"\b\d+(?:\.\d+)?k\s*/\s*\d+(?:\.\d+)?k\b", "", s, flags=re.I)
    s = re.sub(r"\(\s*Rank\s*\d+\s*\)", "", s, flags=re.I)
    s = re.sub(r"\(\s*(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d+\s*\)", "", s, flags=re.I)
    s = re.sub(r"\[([^\]]+)\]\s*:?\s*", r"\1 — ", s)
    s = re.sub(r"\b(?:0\s+Zone\s+\d+/\d+|NORMAL|CALMI|in\s+4K|Match\s+\d+)\b", "", s, flags=re.I)
    s = re.sub(r"\((?:Native Mobile 120FPS|4K 60FPS|1080p 60FPS)[^)]*\)", "", s, flags=re.I)
    s = re.sub(r"[🔥⚡💀⚔️🐜🎬📺]+", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -|:,")
    return s or "High-Intensity Combat"


def _build_game_hashtags(game_title: str, is_afk: bool = False) -> str:
    gl = (game_title or "").lower()
    if is_afk or "afk" in gl:
        return "#AFKJourney #MobileGaming #RPG #GamingOnTikTok #120FPS #Gamer #FYP"
    if "modern warfare" in gl or "call of duty" in gl:
        if "dmz" in gl:
            return "#CallOfDuty #MW4 #DMZ #FPSGaming #GamingOnTikTok #4KGaming #FYP"
        return "#CallOfDuty #ModernWarfare4 #MW4 #FPS #GamingOnTikTok #4KGaming #FYP"
    if "witcher" in gl:
        return "#TheWitcher3 #Witcher3 #GeraltOfRivia #RPG #GamingOnTikTok #4KGaming #FYP"
    if "plinkidle" in gl:
        return "#PlinkIdle #IndieGames #SatisfyingGaming #ArcadeGaming #GamingOnTikTok #Gamer #FYP"
    if "shred dead" in gl:
        return "#ShredDead #ZombieSurvival #IndieGaming #ActionGaming #GamingOnTikTok #4KGaming #FYP"
    if "hunt" in gl and "showdown" in gl:
        return "#HuntShowdown #HuntShowdown1896 #ExtractionShooter #FPSGaming #GamingOnTikTok #4KGaming #FYP"
    if "crimson desert" in gl:
        return "#CrimsonDesert #ActionRPG #BossFight #NextGenGaming #GamingOnTikTok #4KGaming #FYP"
    if "grand theft auto" in gl or "gta" in gl:
        return "#GTA6 #GTAVI #GrandTheftAutoVI #ViceCity #GamingOnTikTok #60FPS #FYP"
    if "marvel rivals" in gl:
        return "#MarvelRivals #HeroShooter #MarvelGaming #GamingOnTikTok #4KGaming #Gamer #FYP"
    clean_gm = re.sub(r"[^a-zA-Z0-9]", "", (game_title or "Gaming").split(":")[0])[:22]
    return f"#{clean_gm} #Gaming #GamingOnTikTok #4KGaming #Gamer #FYP"


def build_tiktok_caption(game_title: str, part_num: int, title: str, is_afk: bool = False, video_path: str = None, gt_info: dict = None) -> str:
    """
    Builds a scroll-stopping, attention-grabbing TikTok description verified against actual frames in `video_path`,
    paired with a clean Episode-specific YouTube CTA and authentic franchise hashtags.
    """
    owns_gt_frames = gt_info is None
    if gt_info is None:
        gt_info = inspect_video_clip_ground_truth(video_path, game_title=game_title) if video_path else {}
    clean_title = sanitize_tiktok_text(title).replace("| #Shorts", "").replace("#Shorts", "").strip()
    if " | " in clean_title and not clean_title.lower().startswith((game_title or "x").lower()[:8]):
        quest_sub = clean_title.split(" | ")[0].strip()
    elif " - " in clean_title:
        quest_sub = clean_title.split(" - ", 1)[1].split(" |")[0].strip()
    elif ": " in clean_title:
        quest_sub = clean_title.split(": ", 1)[1].split(" |")[0].strip()
    else:
        quest_sub = clean_title

    if gt_info.get("verified_mode"):
        quest_sub = gt_info["verified_mode"]
    quest_sub = _clean_quest_subtitle(quest_sub)

    fps_tag = "120FPS" if is_afk else "4K 60FPS"
    is_traversal = gt_info.get("is_traversal_or_dialogue", False)
    ocr_context = _clean_quest_subtitle(gt_info.get("ocr_summary", ""))

    recent_hooks = []
    if os.path.exists(LEDGER_FILE):
        try:
            ldata = json.load(open(LEDGER_FILE)).get("published_files", {})
            for v in list(ldata.values())[-10:]:
                c = v.get("caption", "")
                if c:
                    recent_hooks.append(c.split("—")[0].split("|")[0].split("\n")[0].strip()[:55])
        except Exception:
            pass

    hook_line = ""
    api_key = _load_gemini_key()
    if api_key:
        try:
            from google import genai
            from PIL import Image
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 15000})
            scene_desc = (
                f"On-screen HUD/OCR text verified directly from the video frames: '{ocr_context}'. "
                f"Active moment on screen: '{quest_sub}'. "
                f"{'NOTE: This clip shows open-world atmosphere/story progression, NOT a boss fight.' if is_traversal else 'This clip features high-action gameplay.'}"
                if ocr_context else f"Active moment on screen: '{quest_sub}'."
            )
            prompt = (
                f"Write a scroll-stopping, attention-grabbing 1-sentence TikTok hook (8 to 15 words max) for this {fps_tag} clip of '{game_title}' (Episode {part_num}).\n"
                f"{scene_desc}\n"
                "STRICT VIRAL HOOK RULES:\n"
                "1. Grab the viewer's curiosity in the first 5 words! Describe the visual spectacle, clutch survival moment, chain reaction, or high-stakes play happening right on screen.\n"
                "2. NEVER sound like a file name, patch note, or spreadsheet! DO NOT include raw numbers like '44.5k / 67.5k', 'Stage 4-0', 'Stage 755', or boring phrases like 'with auto progress', 'grabbing milestone rewards', or 'hitting Rank 4'.\n"
                "3. BANNED CLICHÉS: NEVER write 'How did this ... get so intense so fast', 'Wait until you see', 'Wait for the', 'zero chill', 'hits different', 'walkthrough', 'headphones', 'iconic', 'masterclass', or 'testament'.\n"
                f"4. Make it completely distinct from these recent hooks: {recent_hooks[:6]}.\n"
                "Output ONLY the single hook sentence (you may include 1 fitting emoji like 🔥, 💀, ⚡, or 🎯 at the end)."
            )
            mm_contents = [prompt]
            for fp in gt_info.get("frame_paths", [])[:3]:
                if os.path.exists(fp):
                    try:
                        mm_contents.append(Image.open(fp))
                    except Exception:
                        pass
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=mm_contents,
                        task="tiktok_hook",
                        thinking_budget=0,
                        max_output_tokens=120,
                    )
                    if res and res.text:
                        cand = sanitize_tiktok_text(res.text.strip().strip('"\''))
                        cand = re.sub(r"\b(?:with auto progress|auto progress|Stage \d+-\d+|\d+\.\d+k)\b", "", cand, flags=re.I)
                        cand = re.sub(r"\s+", " ", cand).strip()
                        if any(cl in cand.lower() for cl in BANNED_HOOK_CLICHES):
                            continue
                        if is_traversal and "boss" in cand.lower():
                            continue
                        if 18 <= len(cand) <= 105:
                            hook_line = cand
                            break
                except GeminiBudgetExceeded:
                    break
                except Exception as gm_err:
                    err_s = str(gm_err)
                    if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s or "quota" in err_s.lower():
                        break
                    continue
        except Exception:
            pass
    if owns_gt_frames:
        for fp in gt_info.get("frame_paths", []):
            try:
                if os.path.exists(fp):
                    os.remove(fp)
            except Exception:
                pass

    gl = (game_title or "").lower()
    if not hook_line:
        if "plinkidle" in gl:
            hook_pool = [
                "When the entire pegboard chain-reacts at once and the multipliers go nuclear 🔥",
                "Once the gravity pegs and autoball speed lock in, the whole screen loses its mind ⚡",
                "Building an unstoppable multiplier cascade that clears the board in seconds 🎯",
                "There is something ridiculously satisfying about watching every multiplier peg light up at once 🔥",
            ]
        elif "dmz" in gl:
            hook_pool = [
                f"Pushing deep into a high-threat zone on {quest_sub} with zero backup and one shot at exfil 🔥",
                f"Every corner in {quest_sub} is an ambush when you're trying to secure the contract and extract alive 💀",
                f"Solo clearing the stronghold on {quest_sub} before the final extraction chopper touches down 🎯",
            ]
        elif "modern warfare" in gl or "call of duty" in gl:
            hook_pool = [
                f"Getting pinched from three angles on {quest_sub} and somehow turning it into a streak 🔥",
                f"Zero breathing room on {quest_sub} when the whole lobby is fighting over one lane 🎯",
                f"Snapping onto every angle to lock down the objective on {quest_sub} 💀",
            ]
        elif is_afk:
            hook_pool = [
                f"One mistimed ultimate here wipes the whole squad—clutching {quest_sub} at high deficit ⚡",
                f"When the frontline barely holds on 1 HP and the ultimate rotation melts the entire phase 🔥",
                f"Pushing way past our power deficit on {quest_sub} with this exact formation ⚡",
            ]
        elif is_traversal:
            hook_pool = [
                f"The world design and atmosphere riding through {quest_sub} in {game_title} is unreal 🔥",
                f"No HUD clutter, no chatter—just pure {fps_tag} immersion through {quest_sub} in {game_title} ⚡",
            ]
        else:
            hook_pool = [
                f"One mistake in {quest_sub} and the entire fight goes sideways—clutching it in {fps_tag} 🔥",
                f"Every dodge and counter had to be frame-perfect during {quest_sub} in {game_title} ⚔️",
                f"No commentary, just pure {fps_tag} combat intensity through {quest_sub} 🔥",
            ]
        hook_line = hook_pool[part_num % len(hook_pool)]

    tags = _build_game_hashtags(game_title, is_afk=is_afk)
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        ch_key = resolve_target_channel(game_title=game_title, is_short=True).get("channel_key", "main")
        yt_handle = get_channel_branding_info(ch_key).get("handle_or_name") or "@thesilentgamearchive"
    except Exception:
        yt_handle = "@thesilentgamearchive"
    cta_variants = [
        f"Full uncut {fps_tag} {game_title} Episode {part_num} is on YouTube ({yt_handle} — link in bio)!",
        f"Watch full {fps_tag} {game_title} Episode {part_num} on YouTube ({yt_handle} — link in bio) 🎮",
    ]
    return f"{hook_line} — {cta_variants[part_num % len(cta_variants)]} {tags}"[:2100]


def has_valid_tiktok_session() -> bool:
    """Checks if a saved TikTok Studio browser session (.tiktok_chrome_profile or tiktok_session.json) or API token exists."""
    if os.path.exists(SESSION_FILE) and os.path.getsize(SESSION_FILE) > 200:
        try:
            data = json.load(open(SESSION_FILE))
            cookies = data.get("cookies", [])
            if any(c.get("name") in ("sessionid", "sessionid_ss", "sid_tt", "uid_tt") for c in cookies):
                return True
        except Exception:
            pass
    cookie_db = os.path.join(PROFILE_DIR, "Default", "Cookies")
    if os.path.exists(cookie_db):
        try:
            import sqlite3
            import shutil
            import tempfile
            tmp = tempfile.mktemp()
            shutil.copy2(cookie_db, tmp)
            conn = sqlite3.connect(tmp)
            rows = conn.execute(
                "SELECT name FROM cookies WHERE host_key LIKE '%tiktok%' AND name IN ('sessionid', 'sessionid_ss', 'sid_tt', 'uid_tt')"
            ).fetchall()
            conn.close()
            os.remove(tmp)
            if rows:
                return True
        except Exception:
            pass
    if os.path.exists(TOKENS_FILE):
        try:
            tdata = json.load(open(TOKENS_FILE))
            if tdata.get("access_token"):
                return True
        except Exception:
            pass
    return False


def interactive_tiktok_login(wait_seconds: int = 300) -> bool:
    """Launches a visible foreground Google Chrome window for TikTok Studio login and saves tiktok_session.json."""
    import subprocess
    from playwright.sync_api import sync_playwright

    os.makedirs(PROFILE_DIR, exist_ok=True)
    abs_profile = os.path.abspath(PROFILE_DIR)
    login_url = "https://www.tiktok.com/tiktokstudio/upload"

    print("🌐 Launching foreground Google Chrome window for TikTok Studio...")
    subprocess.run([
        "open", "-na", "Google Chrome", "--args",
        f"--user-data-dir={abs_profile}",
        "--remote-debugging-port=9224",
        "--no-first-run",
        "--no-default-browser-check",
        login_url,
    ])
    time.sleep(3.5)

    with sync_playwright() as p:
        ctx = None
        for _ in range(15):
            try:
                browser = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
                ctx = browser.contexts[0] if browser.contexts else browser.new_context()
                break
            except Exception:
                time.sleep(1.0)

        if not ctx:
            print("⚠️ Could not attach to Chrome over CDP port 9224.")
            return False

        start_t = time.time()
        while time.time() - start_t < wait_seconds:
            try:
                cookies = ctx.cookies("https://www.tiktok.com")
                auth_cookies = [
                    c for c in cookies
                    if c.get("name") in ("sessionid", "sessionid_ss", "sid_tt", "uid_tt") and c.get("value")
                ]
                if auth_cookies:
                    tt_only = [c for c in cookies if "tiktok" in c.get("domain", "")]
                    with open(SESSION_FILE, "w") as sf:
                        json.dump({"cookies": tt_only, "origins": []}, sf, indent=2)
                    print(f"✅ TikTok session authenticated and saved to {SESSION_FILE}!")
                    return True
            except Exception:
                pass
            time.sleep(2.0)
        return False


def load_publish_ledger() -> dict:
    if os.path.exists(LEDGER_FILE):
        try:
            data = json.load(open(LEDGER_FILE))
            data.setdefault("published_files", {})
            data.setdefault("skipped_files", {})
            return data
        except Exception:
            pass
    return {"published_files": {}, "skipped_files": {}}


def save_publish_ledger(ledger: dict):
    with open(LEDGER_FILE, "w") as lf:
        json.dump(ledger, lf, indent=2)


def check_tiktok_rate_limits(ledger: dict) -> dict:
    """
    Evaluates global TikTok rate limits in Eastern Time (`America/New_York`):
    1. Minimum `MIN_HOURS_BETWEEN_POSTS` (6.0h) since the most recent published TikTok (or throttled attempt).
    2. Maximum `MAX_DAILY_POSTS` (2) confirmed posts per ET calendar day.
    """
    now_utc = datetime.now(timezone.utc)
    today_et = now_utc.astimezone(ET_TZ).strftime("%Y-%m-%d")

    latest_pub_dt = None
    posts_today_et = 0
    for meta in ledger.get("published_files", {}).values():
        p_iso = meta.get("published_at")
        if not p_iso:
            continue
        try:
            dt = datetime.fromisoformat(p_iso.replace("Z", "+00:00"))
            if latest_pub_dt is None or dt > latest_pub_dt:
                latest_pub_dt = dt
            if dt.astimezone(ET_TZ).strftime("%Y-%m-%d") == today_et:
                posts_today_et += 1
        except Exception:
            pass

    last_throttled_iso = ledger.get("last_throttled_at")
    if last_throttled_iso:
        try:
            th_dt = datetime.fromisoformat(last_throttled_iso.replace("Z", "+00:00"))
            if latest_pub_dt is None or th_dt > latest_pub_dt:
                latest_pub_dt = th_dt
        except Exception:
            pass

    if posts_today_et >= MAX_DAILY_POSTS:
        return {
            "allowed": False,
            "reason": "daily_cap_reached",
            "posts_today_et": posts_today_et,
            "max_daily_posts": MAX_DAILY_POSTS,
        }

    if latest_pub_dt is not None:
        elapsed_hours = (now_utc - latest_pub_dt).total_seconds() / 3600.0
        if elapsed_hours < MIN_HOURS_BETWEEN_POSTS:
            return {
                "allowed": False,
                "reason": "cooldown_active",
                "elapsed_hours": round(elapsed_hours, 2),
                "min_hours_required": MIN_HOURS_BETWEEN_POSTS,
                "remaining_minutes": round((MIN_HOURS_BETWEEN_POSTS - elapsed_hours) * 60.0, 1),
            }

    return {"allowed": True, "posts_today_et": posts_today_et}


def _read_studio_posts_snapshot(page) -> tuple:
    """Navigates to `/tiktokstudio/content` cleanly and returns `(posts_count, top_descriptions_text)`."""
    try:
        page.goto("https://www.tiktok.com/tiktokstudio/content", wait_until="domcontentloaded", timeout=30000)
        time.sleep(4.5)
        body_txt = page.locator("body").inner_text(timeout=5000)
        m_cnt = re.search(r"\bPosts\s+(\d+)\b", body_txt)
        cnt = int(m_cnt.group(1)) if m_cnt else -1
        return cnt, body_txt[:2600]
    except Exception:
        return -1, ""


def publish_short_to_tiktok(
    video_path: str,
    game_title: str,
    part_num: int = 1,
    title: str = "",
    custom_caption: str = None,
    headless: bool = True,
    force: bool = False,
) -> dict:
    """
    Uploads and publishes a 9:16 Short MP4 to TikTok Studio with:
    - Hard >= 6.0h minimum spacing & <= 2/day cap (unless `force=True`).
    - 14-day episode deduplication (`(game, part)`).
    - Frame-level visual/OCR quality gate.
    - Isolated Playwright tab + post-upload `/tiktokstudio/content` confirmation before writing `published_files`.
    """
    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"Video file not found: {video_path}"}

    if not has_valid_tiktok_session():
        return {"status": "skipped_no_session", "error": "TikTok session not yet authenticated (run: python3 tiktok_publisher.py --login)"}

    ledger = load_publish_ledger()
    fname = os.path.basename(video_path)
    parent_dir = os.path.basename(os.path.dirname(os.path.abspath(video_path)))
    ledger_key = f"{parent_dir}/{fname}" if fname == "video_short_9x16.mp4" else fname
    published_map = ledger.get("published_files", {})
    if ledger_key in published_map or fname in published_map:
        return {"status": "already_published", "file": ledger_key}

    if not force:
        rate_chk = check_tiktok_rate_limits(ledger)
        if not rate_chk.get("allowed"):
            return {"status": rate_chk["reason"], **rate_chk}

    # Permanent episode-level deduplication: never repost any (game, part) already live on TikTok
    norm_gm = _normalize_game_key(game_title)
    for prev_k, prev_v in published_map.items():
        prev_gm = _normalize_game_key(prev_v.get("game") or "")
        if prev_gm == norm_gm and int(prev_v.get("part") or -1) == int(part_num):
            return {"status": "already_published_episode", "file": ledger_key, "matched": prev_k}

    # Pre-Flight Visual & OCR Quality Gate
    gt_check = inspect_video_clip_ground_truth(video_path, game_title=game_title)
    if gt_check.get("has_legacy_burned_text") or gt_check.get("is_static_menu"):
        reason = "legacy_burned_in_pil_text" if gt_check.get("has_legacy_burned_text") else "static_menu_screen"
        print(f"🛑 [TIKTOK QUALITY GATE] Rejected {ledger_key} ({reason}: {gt_check.get('ocr_summary', '')[:90]})")
        return {"status": "rejected_quality_gate", "reason": reason, "file": ledger_key}

    try:
        is_afk = "afk" in (game_title or "").lower()
        caption = sanitize_tiktok_text(
            custom_caption if custom_caption else build_tiktok_caption(
                game_title, part_num, title or fname, is_afk=is_afk, video_path=video_path, gt_info=gt_check
            )
        )
    finally:
        for _fp in gt_check.get("frame_paths", []):
            try:
                if os.path.exists(_fp):
                    os.remove(_fp)
            except Exception:
                pass

    from playwright.sync_api import sync_playwright
    import subprocess
    import shutil
    import tempfile

    hook_stem = caption.split("—")[0].split("#")[0].strip()
    hook_stem = re.sub(r'[\\/*?:"<>|\n\r\t]+', "", hook_stem).strip()[:80] or f"{game_title} Highlight"
    staged_upload_path = os.path.join(tempfile.gettempdir(), f"{hook_stem}.mp4")
    try:
        if os.path.exists(staged_upload_path):
            os.remove(staged_upload_path)
        try:
            os.link(os.path.abspath(video_path), staged_upload_path)
        except Exception:
            shutil.copy2(os.path.abspath(video_path), staged_upload_path)
    except Exception:
        staged_upload_path = os.path.abspath(video_path)

    os.makedirs(PROFILE_DIR, exist_ok=True)
    cdp_url = ""
    try:
        urllib.request.urlopen("http://127.0.0.1:9224/json", timeout=2)
        cdp_url = "http://127.0.0.1:9224"
    except Exception:
        subprocess.run([
            "open", "-g", "-na", "Google Chrome", "--args",
            f"--user-data-dir={os.path.abspath(PROFILE_DIR)}",
            "--remote-debugging-port=9224",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ])
        for _ in range(10):
            time.sleep(1.0)
            try:
                urllib.request.urlopen("http://127.0.0.1:9224/json", timeout=2)
                cdp_url = "http://127.0.0.1:9224"
                break
            except Exception:
                pass

    with sync_playwright() as p:
        is_cdp = False
        ctx = None
        if cdp_url:
            try:
                browser = p.chromium.connect_over_cdp(cdp_url)
                ctx = browser.contexts[0] if browser.contexts else browser.new_context()
                is_cdp = True
            except Exception as cdp_err:
                print(f"[TIKTOK STUDIO] CDP 9224 fallback to Chrome context ({cdp_err})")
                is_cdp = False
        if not ctx:
            browser = p.chromium.launch(
                channel="chrome",
                headless=headless,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            ctx = browser.new_context(
                storage_state=SESSION_FILE if os.path.exists(SESSION_FILE) else None,
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
                viewport={"width": 1360, "height": 920},
            )

        live_tt_cookies = {c["name"]: c["value"] for c in ctx.cookies("https://www.tiktok.com")}
        if not live_tt_cookies.get("sessionid") and os.path.exists(SESSION_FILE):
            try:
                saved = json.load(open(SESSION_FILE))
                if saved.get("cookies"):
                    tt_only = [c for c in saved["cookies"] if "tiktok" in c.get("domain", "")]
                    ctx.add_cookies(tt_only)
            except Exception:
                pass

        # Prune leaked leftover TikTok tabs from prior timed-out/killed runs (keep 1 lightweight anchor tab if CDP)
        if is_cdp:
            try:
                existing_pages = list(ctx.pages)
                has_blank = any(p_old.url == "about:blank" for p_old in existing_pages)
                kept_anchor = False
                for p_old in existing_pages:
                    u_old = p_old.url or ""
                    if (not has_blank and not kept_anchor) or (u_old == "about:blank" and not kept_anchor):
                        if u_old != "about:blank":
                            try:
                                p_old.goto("about:blank", timeout=5000)
                            except Exception:
                                pass
                        kept_anchor = True
                        continue
                    if "tiktok.com" in u_old or u_old in ("", "about:blank"):
                        try:
                            p_old.close()
                        except Exception:
                            pass
            except Exception:
                pass

        # Always open a dedicated tab for this upload and close ONLY our own tab(s) when finished
        page = ctx.new_page()
        verify_page = None
        create_state = {"sent": False, "resp": {}}

        def _on_tk_request(req):
            ru = (req.url or "").lower()
            if req.method == "POST" and any(tok in ru for tok in ("/project/post", "/item/create", "/aweme/v1/web/aweme/post")):
                create_state["sent"] = True

        def _on_tk_response(resp):
            ru = (resp.url or "").lower()
            if resp.request.method == "POST" and any(tok in ru for tok in ("/project/post", "/item/create", "/aweme/v1/web/aweme/post")):
                body_snip = ""
                try:
                    if "json" in (resp.headers.get("content-type", "") or "").lower():
                        body_snip = (resp.text() or "")[:300]
                except Exception:
                    pass
                create_state["resp"] = {"url": resp.url, "status": resp.status, "body": body_snip}

        page.on("request", _on_tk_request)
        page.on("response", _on_tk_response)
        try:
            pre_count, _ = _read_studio_posts_snapshot(page)

            page.goto("https://www.tiktok.com/tiktokstudio/upload", wait_until="domcontentloaded", timeout=60000)
            time.sleep(random.uniform(3.5, 5.0))

            cur_u = (page.url or "").lower()
            if "login" in cur_u:
                return {"status": "error", "error": f"TikTok Studio redirected to login page: {page.url}"}

            try:
                if page.locator('[id*="captcha" i], .captcha_verify_container, iframe[src*="captcha" i]').first.is_visible(timeout=800):
                    return {"status": "captcha_blocked", "error": "CAPTCHA challenge displayed by TikTok Studio"}
            except Exception:
                pass

            file_input = page.locator('input[type="file"][accept*="video"], input[type="file"]').first
            file_input.wait_for(state="attached", timeout=20000)
            try:
                cdp = ctx.new_cdp_session(page)
                doc = cdp.send("DOM.getDocument")
                q = cdp.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": 'input[type="file"][accept*="video"], input[type="file"]'})
                cdp.send("DOM.setFileInputFiles", {"files": [os.path.abspath(staged_upload_path)], "nodeId": q["nodeId"]})
            except Exception:
                file_input.set_input_files(os.path.abspath(staged_upload_path))
            print(f"📤 [TIKTOK STUDIO] Uploading {ledger_key} ({os.path.getsize(video_path)/(1024*1024):.1f} MB)...")

            caption_box = page.locator('div[contenteditable="true"]').first
            caption_box.wait_for(state="visible", timeout=90000)
            time.sleep(random.uniform(2.5, 4.0))

            def _dismiss_studio_modals():
                for btn_label in ["Turn on", "Got it", "Not now", "Cancel"]:
                    try:
                        modal_btn = page.locator(f'div[data-floating-ui-portal] button:has-text("{btn_label}"), .TUXModal-overlay button:has-text("{btn_label}")').first
                        if modal_btn.is_visible(timeout=800):
                            modal_btn.click(force=True)
                            time.sleep(0.8)
                    except Exception:
                        pass

            _dismiss_studio_modals()

            # Smart 45s readiness check (30 * 1.5s) across upload + check-lite completion
            for _ in range(30):
                try:
                    body_txt = (page.inner_text("body") or "")
                    has_uploaded = (
                        page.locator('button:has-text("Replace"), span:has-text("Replace")').first.is_visible()
                        or "uploaded" in body_txt.lower()
                    )
                    checking_in_progress = "checking in progress" in body_txt.lower()
                    pb_chk = page.locator('button[data-e2e="post_video_button"]').first
                    pb_ready = pb_chk.count() > 0 and pb_chk.is_visible() and pb_chk.is_enabled() and pb_chk.get_attribute("aria-disabled") != "true"
                    if has_uploaded and not checking_in_progress and pb_ready:
                        break
                except Exception:
                    pass
                time.sleep(1.5)

            def _clear_and_insert_caption():
                caption_box.click(force=True)
                time.sleep(0.3)
                for _clr in range(3):
                    page.evaluate("""() => {
                        const el = document.querySelector('div[contenteditable="true"]');
                        if (el) {
                            el.focus();
                            const sel = window.getSelection();
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            sel.removeAllRanges();
                            sel.addRange(range);
                        }
                    }""")
                    time.sleep(0.15)
                    page.keyboard.press("Meta+A")
                    time.sleep(0.1)
                    page.keyboard.press("Backspace")
                    time.sleep(0.25)
                    if not (caption_box.inner_text() or "").strip():
                        break
                    caption_box.click(click_count=3)
                    page.keyboard.press("Backspace")
                    time.sleep(0.25)

                flat_c = " — ".join([line.strip() for line in caption.splitlines() if line.strip()])
                tags_c = re.findall(r"#[A-Za-z0-9_]+", flat_c)
                body_c = re.sub(r"#[A-Za-z0-9_]+", "", flat_c).strip()
                body_c = re.sub(r"\s*[|—]\s*$", "", body_c).strip()

                page.keyboard.insert_text(body_c + " ")
                time.sleep(0.4)
                for tag_token in tags_c:
                    page.keyboard.type(f"{tag_token} ", delay=30)
                    time.sleep(0.35)
                return flat_c

            flat_caption = _clear_and_insert_caption()
            time.sleep(0.5)
            cur_box_txt = (caption_box.inner_text() or "").strip()
            if any(bad in cur_box_txt.lower() for bad in ("video_short", "short_", "_part_", ".mp4")) or len(cur_box_txt) > len(flat_caption) + 25:
                flat_caption = _clear_and_insert_caption()

            try:
                page.keyboard.press("Escape")
                time.sleep(0.4)
                # Explicitly verify 'Who can see this post' is set to 'Everyone' (never leave as 'Only me' or 'Friends')
                page.evaluate("""() => {
                    const els = Array.from(document.querySelectorAll('button, div[role="combobox"], div[role="button"], span'));
                    for (const el of els) {
                        const txt = (el.innerText || '').trim();
                        if ((txt === 'Only me' || txt === 'Friends') && el.offsetParent !== null) {
                            el.click();
                            return true;
                        }
                    }
                    return false;
                }""")
                time.sleep(0.5)
                ev_opt = page.locator('div[role="option"]:has-text("Everyone"), li:has-text("Everyone"), span:text-is("Everyone")').first
                if ev_opt.count() > 0 and ev_opt.is_visible(timeout=800):
                    ev_opt.click(force=True)
                    time.sleep(0.4)
            except Exception:
                pass
            time.sleep(1.0)

            post_btn = page.locator('button[data-e2e="post_video_button"]').first
            if post_btn.count() == 0:
                post_btn = page.locator('button:text-is("Post")').last

            # Poll up to 30s until Post button is genuinely enabled
            for _ in range(20):
                try:
                    _dismiss_studio_modals()
                    if post_btn.is_visible() and post_btn.is_enabled() and post_btn.get_attribute("aria-disabled") != "true":
                        break
                except Exception:
                    pass
                time.sleep(1.5)

            post_btn.scroll_into_view_if_needed()
            time.sleep(1.0)
            post_btn.click()
            time.sleep(3.0)

            def _click_confirm_modals():
                for confirm_label in ["Post now", "Continue to post", "Post anyway", "Confirm"]:
                    try:
                        cbtn = page.locator(f'button:has-text("{confirm_label}")').first
                        if cbtn.is_visible(timeout=1500):
                            cbtn.click(force=True)
                            time.sleep(2.5)
                    except Exception:
                        pass

            _click_confirm_modals()

            # If still sitting on /upload without /item/create sent and Post button visible, trigger native DOM click once
            if not create_state["sent"] and "/upload" in (page.url or ""):
                time.sleep(2.5)
                try:
                    if not create_state["sent"] and "/upload" in (page.url or "") and post_btn.is_visible(timeout=1000) and post_btn.is_enabled():
                        post_btn.evaluate("el => el.click()")
                        time.sleep(2.5)
                        _click_confirm_modals()
                except Exception:
                    pass

            # Keep upload tab open up to 45s waiting for TikTok Studio's native completion signal (never abort XHR via goto!)
            native_done = False
            for _ in range(30):
                try:
                    if (
                        "/content" in (page.url or "")
                        or page.locator('text="Manage your posts"').count() > 0
                        or page.locator('text="View profile"').count() > 0
                        or page.locator('text="Upload another video"').count() > 0
                        or page.locator('text="Your video is being uploaded"').count() > 0
                    ):
                        native_done = True
                        break
                except Exception:
                    pass
                time.sleep(1.5)

            # Verify in a SEPARATE tab so the upload tab's XHR/state is never interrupted
            verify_page = ctx.new_page()
            post_count, post_body = _read_studio_posts_snapshot(verify_page)
            probe_prefix = re.sub(r"\s+", " ", hook_stem[:28]).strip().lower()
            landed_ok = (
                (pre_count >= 0 and post_count > pre_count)
                or (probe_prefix and len(probe_prefix) >= 12 and probe_prefix in re.sub(r"\s+", " ", post_body).lower())
            )
            for _chk_retry in range(2):
                if landed_ok:
                    break
                time.sleep(7.0)
                c_next, b_next = _read_studio_posts_snapshot(verify_page)
                if c_next >= 0:
                    post_count = c_next
                landed_ok = (
                    (pre_count >= 0 and post_count > pre_count)
                    or (probe_prefix and len(probe_prefix) >= 12 and probe_prefix in re.sub(r"\s+", " ", b_next).lower())
                )
            try:
                verify_page.screenshot(path="/tmp/tiktok_last_publish.png")
            except Exception:
                pass

            if not landed_ok:
                try:
                    page.screenshot(path="/tmp/tiktok_last_upload_state.png")
                except Exception:
                    pass
                ledger["last_throttled_at"] = datetime.now(timezone.utc).isoformat()
                save_publish_ledger(ledger)
                print(f"⚠️ [TIKTOK STUDIO] Upload submitted for {ledger_key} (native_done={native_done}, create_api_response={create_state['resp']}), but post was NOT confirmed in /tiktokstudio/content (Posts {pre_count}->{post_count}). Entering 6h safety cooldown.")
                return {
                    "status": "unconfirmed_studio_drop",
                    "file": ledger_key,
                    "pre_posts": pre_count,
                    "post_posts": post_count,
                    "native_done": native_done,
                    "create_api_response": create_state["resp"],
                }

            ledger.setdefault("published_files", {})[ledger_key] = {
                "game": game_title,
                "part": part_num,
                "caption": flat_caption[:160],
                "published_at": datetime.now(timezone.utc).isoformat(),
                "studio_posts_count": post_count,
            }
            ledger.pop("last_throttled_at", None)
            save_publish_ledger(ledger)

            print(f"✅ [TIKTOK STUDIO] Verified & Published {ledger_key} to TikTok (Posts: {post_count})!")
            return {"status": "published", "file": ledger_key, "caption": flat_caption, "studio_posts_count": post_count}

        except Exception as e:
            return {"status": "error", "error": str(e)}
        finally:
            try:
                if os.path.exists(staged_upload_path) and staged_upload_path != os.path.abspath(video_path):
                    os.remove(staged_upload_path)
            except Exception:
                pass
            if verify_page is not None:
                try:
                    verify_page.close()
                except Exception:
                    pass
            try:
                page.close()
            except Exception:
                pass
            if not is_cdp:
                try:
                    ctx.close()
                except Exception:
                    pass


def _next_prime_et_slots(count: int, start_after_utc: datetime = None) -> list:
    """Generates `count` upcoming `12:00 PM ET` and `7:00 PM ET` slot UTC ISO strings in chronological order."""
    now_et = (start_after_utc or datetime.now(timezone.utc)).astimezone(ET_TZ)
    slots = []
    day_cursor = now_et.date()
    for d_off in range(0, max(count + 5, 30)):
        cur_date = day_cursor + timedelta(days=d_off)
        for hh, mm in PRIME_ET_SLOTS:
            slot_et = datetime(cur_date.year, cur_date.month, cur_date.day, hh, mm, 0, tzinfo=ET_TZ)
            # Include an active slot if we're currently inside its 2h 45m prime window, or any future slot
            if slot_et + timedelta(minutes=PRIME_WINDOW_GRACE_MINUTES) <= now_et:
                continue
            slots.append(slot_et.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if len(slots) >= count:
                return slots
    return slots


def sync_tiktok_schedule() -> dict:
    """
    Builds and maintains the single unified `tiktok_schedule.json` queue:
    - Collects 1 best Short MP4 per unpublished `(game, part)` episode from `shorts_schedule.json`
      and `social_media_packages/shorts/`.
    - Excludes any `(game, part)` already published to TikTok in the last 14 days.
    - Interleaves games round-robin so consecutive TikTok slots never stack the same game back-to-back.
    - Assigns strictly 2 slots/day (`12:00 PM ET` & `7:00 PM ET`), rolling any missed past slots forward cleanly.
    """
    ledger = load_publish_ledger()
    published_map = ledger.get("published_files", {})
    skipped_map = ledger.get("skipped_files", {})
    now_utc = datetime.now(timezone.utc)

    recent_episodes = set()
    for pv in published_map.values():
        gm_k = _normalize_game_key(pv.get("game", ""))
        pt_n = int(pv.get("part") or -1)
        recent_episodes.add((gm_k, pt_n))

    existing_sched = {"cadence": "2_per_day_12pm_7pm_ET", "min_cooldown_hours": MIN_HOURS_BETWEEN_POSTS, "items": []}
    if os.path.exists(TIKTOK_SCHEDULE_FILE):
        try:
            existing_sched = json.load(open(TIKTOK_SCHEDULE_FILE))
        except Exception:
            pass

    # Gather candidate episodes from shorts_schedule.json (1 best clip per (game, part))
    candidates_by_ep = {}
    if os.path.exists(SHORTS_SCHEDULE_FILE):
        try:
            sh_items = json.load(open(SHORTS_SCHEDULE_FILE)).get("scheduled_shorts", [])
            for sh in sh_items:
                if sh.get("status") == "quarantined_failed_audit":
                    continue
                fn = sh.get("file", "")
                vp = os.path.join(SHORTS_DIR, fn) if fn else ""
                if not fn or not os.path.exists(vp):
                    continue
                if fn in published_map or fn in skipped_map:
                    continue
                gm = sh.get("game", "Gaming")
                pt = int(sh.get("part") or 1)
                ep_key = (_normalize_game_key(gm), pt)
                if ep_key in recent_episodes:
                    continue
                rel_dt = sh.get("release_date") or "9999"
                # Only schedule active/upcoming Shorts (Nov 9+ or newly queued)
                if rel_dt < "2026-11-09":
                    continue
                if ep_key not in candidates_by_ep:
                    candidates_by_ep[ep_key] = {
                        "video_file": fn,
                        "video_path": vp,
                        "game": gm,
                        "part": pt,
                        "title": sh.get("title", f"{gm} Part {pt}"),
                        "youtube_release_date": rel_dt,
                    }
        except Exception:
            pass

    # Also include existing scheduled items not yet in shorts_schedule.json so nothing valid is lost
    for it in existing_sched.get("items", []):
        if it.get("status") == "published":
            continue
        gm = it.get("game", "Gaming")
        pt = int(it.get("part") or 1)
        ep_k = (_normalize_game_key(gm), pt)
        vp = it.get("video_path") or os.path.join(SHORTS_DIR, it.get("video_file", ""))
        fn = it.get("video_file") or os.path.basename(vp)
        if ep_k in recent_episodes or not vp or not os.path.exists(vp) or fn in published_map or fn in skipped_map:
            continue
        if ep_k not in candidates_by_ep:
            candidates_by_ep[ep_k] = {
                "video_file": fn,
                "video_path": vp,
                "game": gm,
                "part": pt,
                "title": it.get("title", f"{gm} Part {pt}"),
                "youtube_release_date": it.get("youtube_release_date", "9999"),
            }

    # Check if today's slots already had confirmed uploads so we don't double-book an active window
    rate_chk = check_tiktok_rate_limits(ledger)
    min_next_utc = now_utc
    for pv in published_map.values():
        try:
            p_dt = datetime.fromisoformat(pv.get("published_at", "").replace("Z", "+00:00"))
            cand_next = p_dt + timedelta(hours=MIN_HOURS_BETWEEN_POSTS)
            if cand_next > min_next_utc:
                min_next_utc = cand_next
        except Exception:
            pass
    if ledger.get("last_throttled_at"):
        try:
            th_dt = datetime.fromisoformat(ledger["last_throttled_at"].replace("Z", "+00:00"))
            cand_next = th_dt + timedelta(hours=MIN_HOURS_BETWEEN_POSTS)
            if cand_next > min_next_utc:
                min_next_utc = cand_next
        except Exception:
            pass
    if not rate_chk.get("allowed") and rate_chk.get("reason") == "daily_cap_reached":
        tmr_et = (now_utc.astimezone(ET_TZ) + timedelta(days=1)).replace(hour=11, minute=55, second=0, microsecond=0)
        if tmr_et.astimezone(timezone.utc) > min_next_utc:
            min_next_utc = tmr_et.astimezone(timezone.utc)

    # Dynamically rebuild slot order so Launch-Priority Grand Theft Auto VI ALWAYS takes the immediate front prime slots
    # (never pushed behind weeks of older queued items!), interleaved round-robin with all other active games!
    by_game = defaultdict(list)
    gta_priority_items = []
    for ep_k, meta in sorted(candidates_by_ep.items(), key=lambda kv: (kv[1]["part"], kv[1]["youtube_release_date"])):
        gk_norm = _normalize_game_key(meta["game"])
        if "grandtheftauto" in gk_norm or gk_norm in ("gtavi", "gta6") or "gta" in meta.get("game", "").lower():
            gta_priority_items.append(meta)
        else:
            by_game[gk_norm].append(meta)

    gta_priority_items.sort(key=lambda x: int(x["part"]))
    for gk_norm in by_game:
        by_game[gk_norm].sort(key=lambda x: -int(x["part"]))

    preferred_tt_order = [
        "afkjourney",
        "callofdutymodernwarfare4dmz",
        "callofdutymodernwarfare4multiplayer",
        "clickyislands",
        "plinkidle",
        "thewitcher3wildhunt",
        "callofdutymodernwarfare4",
        "crimsondesert",
        "marvelrivals",
    ]
    ordered_gk = [k for k in preferred_tt_order if k in by_game] + sorted([k for k in by_game if k not in preferred_tt_order])
    game_queues = deque([deque(by_game[k]) for k in ordered_gk if by_game[k]])
    interleaved_other = []
    while game_queues:
        q = game_queues.popleft()
        interleaved_other.append(q.popleft())
        if q:
            game_queues.append(q)

    # Interleave: 1 GTA VI slot + 1 rotating flagship series slot per day (so every day features GTA VI AND variety!)
    to_assign = []
    gi, oi = 0, 0
    while gi < len(gta_priority_items) or oi < len(interleaved_other):
        if gi < len(gta_priority_items):
            to_assign.append(gta_priority_items[gi])
            gi += 1
        if oi < len(interleaved_other):
            to_assign.append(interleaved_other[oi])
            oi += 1

    open_slots = _next_prime_et_slots(len(to_assign) + 6, start_after_utc=min_next_utc)
    kept_future = []
    for idx, item in enumerate(to_assign):
        if idx >= len(open_slots):
            break
        s_iso = open_slots[idx]
        s_dt = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
        kept_future.append({
            "scheduled_slot_utc": s_iso,
            "scheduled_slot_et": s_dt.astimezone(ET_TZ).strftime("%Y-%m-%d %I:%M %p %Z"),
            "game": item["game"],
            "part": item["part"],
            "title": item["title"],
            "video_file": item["video_file"],
            "video_path": item["video_path"],
            "youtube_release_date": item.get("youtube_release_date", ""),
            "status": "scheduled",
        })

    kept_future.sort(key=lambda x: x["scheduled_slot_utc"])
    out_sched = {
        "cadence": "2_per_day_12pm_7pm_ET",
        "slots_et": ["12:00 PM ET", "07:00 PM ET"],
        "min_cooldown_hours": MIN_HOURS_BETWEEN_POSTS,
        "max_daily_posts": MAX_DAILY_POSTS,
        "updated_at": now_utc.isoformat(),
        "total_queued": len(kept_future),
        "items": kept_future,
    }
    with open(TIKTOK_SCHEDULE_FILE, "w") as sf:
        json.dump(out_sched, sf, indent=2)
    return out_sched


def dispatch_due_tiktok_upcoming_shorts(max_posts: int = 1) -> list:
    """
    Unified 2/day TikTok dispatcher:
    1. Syncs `tiktok_schedule.json` (rolling over any expired windows cleanly — zero catch-up bursts).
    2. Checks if current Eastern Time (`America/New_York`) is inside an active prime window
       (`12:00 PM – 2:45 PM ET` or `7:00 PM – 9:45 PM ET`) AND global rate limits (`>= 6.0h` gap, `< 2/day`) allow posting.
    3. Publishes at most `1` due item and verifies it on `/tiktokstudio/content`.
    """
    if not has_valid_tiktok_session():
        return []

    ledger = load_publish_ledger()
    rate_chk = check_tiktok_rate_limits(ledger)
    if not rate_chk.get("allowed"):
        return []

    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET_TZ)
    # Fast prime-window gate: only evaluate uploads during [12:00..14:45] ET or [19:00..21:45] ET
    in_prime_window = False
    for hh, mm in PRIME_ET_SLOTS:
        win_start = now_et.replace(hour=hh, minute=mm, second=0, microsecond=0)
        win_end = win_start + timedelta(minutes=PRIME_WINDOW_GRACE_MINUTES)
        if win_start <= now_et <= win_end:
            in_prime_window = True
            break
    if not in_prime_window:
        return []

    sched = sync_tiktok_schedule()
    items = sched.get("items", [])
    results = []
    published_count = 0

    for item in items:
        if item.get("status") != "scheduled":
            continue
        s_iso = item.get("scheduled_slot_utc", "")
        try:
            s_dt = datetime.fromisoformat(s_iso.replace("Z", "+00:00"))
        except Exception:
            continue

        if s_dt > now_utc:
            break
        if (now_utc - s_dt).total_seconds() > PRIME_WINDOW_GRACE_MINUTES * 60:
            continue

        vpath = item.get("video_path") or os.path.join(SHORTS_DIR, item.get("video_file", ""))
        if not os.path.exists(vpath):
            item["status"] = "missing_file"
            continue

        res = publish_short_to_tiktok(
            video_path=vpath,
            game_title=item["game"],
            part_num=int(item["part"]),
            title=item.get("title", ""),
            headless=True,
        )
        st = res.get("status")
        if st in ("already_published", "already_published_episode", "already_published_episode_recently", "rejected_quality_gate"):
            item["status"] = f"skipped_{st}"
            cur_ledger = load_publish_ledger()
            cur_ledger.setdefault("skipped_files", {})[item["video_file"]] = {
                "status": st,
                "detail": res.get("matched") or res.get("reason") or "",
                "skipped_at": datetime.now(timezone.utc).isoformat(),
            }
            save_publish_ledger(cur_ledger)
            with open(TIKTOK_SCHEDULE_FILE, "w") as sf:
                json.dump(sched, sf, indent=2)
            continue

        results.append(res)
        if st == "published":
            item["status"] = "published"
            item["published_at"] = datetime.now(timezone.utc).isoformat()
            with open(TIKTOK_SCHEDULE_FILE, "w") as sf:
                json.dump(sched, sf, indent=2)
            published_count += 1
            if published_count >= max_posts:
                break
        else:
            # On cooldown, daily cap, unconfirmed drop, or error -> stop immediately (never loop/retry in same tick!)
            break

    return results


if __name__ == "__main__":
    if "--login" in sys.argv:
        interactive_tiktok_login(wait_seconds=300)
    elif "--set-session" in sys.argv and len(sys.argv) > 2:
        ok = inject_tiktok_sessionid(sys.argv[2])
        print(json.dumps({"authenticated": ok, "session_file": SESSION_FILE}, indent=2))
    elif "--status" in sys.argv:
        ledger = load_publish_ledger()
        sched = sync_tiktok_schedule()
        print(json.dumps({
            "authenticated": has_valid_tiktok_session(),
            "rate_limits": check_tiktok_rate_limits(ledger),
            "total_queued": sched.get("total_queued", 0),
            "next_6_slots": [
                {
                    "slot_et": x["scheduled_slot_et"],
                    "game": x["game"],
                    "part": x["part"],
                    "file": x["video_file"],
                }
                for x in sched.get("items", [])[:6]
            ],
        }, indent=2))
    elif "--sync-schedule" in sys.argv:
        sched = sync_tiktok_schedule()
        print(json.dumps({"total_queued": sched["total_queued"], "next_10": sched["items"][:10]}, indent=2))
    elif "--dispatch-due" in sys.argv:
        print(json.dumps(dispatch_due_tiktok_upcoming_shorts(max_posts=1), indent=2))
    elif len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        vp = sys.argv[1]
        print(json.dumps(publish_short_to_tiktok(vp, game_title="The Silent Game Archive", part_num=1, headless=False, force=("--force" in sys.argv)), indent=2))
    else:
        print("Usage: python3 tiktok_publisher.py [--login | --set-session <sessionid> | --status | --sync-schedule | --dispatch-due | <video_short_9x16.mp4>]")
