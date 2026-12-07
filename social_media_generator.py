#!/usr/bin/env python3
"""
Silent Archive Multi-Platform Social Media & Poll Generator (v3.0)
==================================================================
Produces comprehensive, high-conversion, multi-platform social media packages:
1. Dynamic 4-Option YouTube Community Poll + Pinned Comment Poll (`build_dynamic_youtube_poll`)
   - Extracts real bosses, quests, and modes from episode chapters.
   - Enforces YouTube's strict <= 65-character limit per poll option.
2. Twitter / X Post Copy (Boss hooks, chapter highlights, creation date badge, hashtags)
3. YouTube Community Post + Poll Spec (Paired with Studio v3.0 1:1 Square Card)
4. YouTube Shorts / TikTok / Instagram Reels Copy (Paired with Studio v3.0 9:16 Vertical Card)
5. Discord Webhook Rich Embed & Reddit Playthrough Notes

Strictly complies with Channel Pipeline Standards (0% forbidden terms).
"""

import os
import sys
import json
import re
import shutil
import time
from game_vision_extractor import clean_extracted_text

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages")


_GEMINI_SOCIAL_COOLDOWN_UNTIL = 0.0

_BANNED_SOCIAL_HIGHLIGHT_PATTERNS = (
    "opening progression", "video start", "loading", "rewards screen", "menu", "routine",
    "lineup", "formation", "inventory", "settings", "game start", "game launch", "main menu",
    "tutorial", "recap", "auto battling", "crafting & managing", "preparing to", "preparing team",
    "tactical map", "map overview", "crawling through", "talking to", "speaking with",
    "follow the path", "keep your", "head down", "story quest & opening", "battle modes",
    "guild store", "cash shop", "item shop", "bundle", "forge", "thermo chest", "firing range", "analyzing challenge",
    "strategy & formation", "weapons training", "firing range", "constructing underground",
    "synthesizing", "allocating", "managing queen", "production queue", "talk to the",
    "complete the quest", "accepting the", "watching the", ".com", "your adventure",
    "stage clear & afk", "clear enemy squads", "enter the lair",
    "fatal engagement", "securing first kill", "advancing near", "operator team presentation",
    "killcam", "loadout management", "driving to gas station", "tactical relocation",
    "initial deployment", "magic charm", "homestead",
)


def _is_clean_action_highlight(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 5 or len(t) > 48:
        return False
    tl = t.lower()
    if any(b in tl for b in _BANNED_SOCIAL_HIGHLIGHT_PATTERNS):
        return False
    # Reject punctuation/OCR noise (e.g. ". by ws , . xy At Y" or "Ae aL")
    if any(ch in t for ch in (".", ",", ";", "!", "?", '"', "@", "=", "_", "/")):
        return False
    words = t.split()
    if len(words) > 6:
        return False
    alpha_words = [w for w in words if re.match(r"^[A-Za-z][A-Za-z0-9'-]{2,}$", w)]
    if len(alpha_words) < max(1, len(words) - 1):
        return False
    # Reject 2-word all-short OCR fragments like "ap eh ge" or "Ae aL"
    if all(len(w) <= 3 for w in words):
        return False
    return True


def _extract_chapter_highlights(chapters, subtitle=""):
    """Extracts up to 4 clean, distinct boss/quest/mode highlights from chapter lines (strictly excluding menus/setup/dialogue)."""
    highlights = []
    seen = set()

    if subtitle:
        for p in [x.strip() for x in subtitle.split("&") if x.strip()]:
            clean_p = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", p).strip()
            clean_p = re.sub(r"^\[[^\]]+\]:?\s*", "", clean_p).strip()
            if _is_clean_action_highlight(clean_p) and clean_p.lower() not in seen:
                seen.add(clean_p.lower())
                highlights.append(clean_p)

    for ch in (chapters or []):
        if isinstance(ch, dict):
            raw = str(ch.get("title", "")).strip()
        elif isinstance(ch, (list, tuple)) and len(ch) >= 2:
            raw = str(ch[1]).strip()
        else:
            s = str(ch).strip()
            parts = s.split(" - ", 1)
            raw = parts[1].strip() if len(parts) > 1 else s

        raw = re.sub(r"^\[[^\]]+\]:?\s*", "", raw).strip()
        raw = re.sub(r":\s*N/A\s*-\s*", ": ", raw, flags=re.I)
        raw = re.sub(r"\bN/A\s*-\s*", "", raw, flags=re.I)
        if not _is_clean_action_highlight(raw):
            continue

        segs = [x.strip() for x in raw.split(" - ") if x.strip()]
        cand = segs[-1] if len(segs) >= 2 else (segs[0] if segs else raw)
        cand = re.sub(r"^\[[^\]]+\]:?\s*", "", cand).strip()
        if ":" in cand:
            cand = cand.split(":", 1)[1].strip()
        cand = re.sub(r"^(?:Battling|Challenging|Clearing|Fighting|Inspecting|Exploring|Navigating|Setting Up)\s+", "", cand, flags=re.I).strip()
        cand = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", cand).strip()

        if _is_clean_action_highlight(cand) and cand.lower() not in seen:
            seen.add(cand.lower())
            highlights.append(cand[:48])
        if len(highlights) >= 5:
            break

    return highlights


def build_dynamic_youtube_poll(game_title, part_num, subtitle="", chapters=None):
    """
    Generates an episode-specific 4-option YouTube Community & Pinned Comment Poll.
    Strictly keeps Poll Options semantically matched to the Poll Question (e.g. Loadout questions
    ONLY get weapon/role loadouts, never raw chapter labels!).
    Each option is guaranteed <= 62 characters (YouTube Community Poll hard limit is 65 chars).
    """
    highlights = _extract_chapter_highlights(chapters, subtitle=subtitle)
    g_lower = (game_title or "Game").lower()
    use_highlight_options = True

    if "afk journey" in g_lower:
        question = (
            f"⚔️ AFK Journey Part {part_num} ({subtitle}): Which boss encounter or mode are you pushing hardest right now?"
            if subtitle else
            f"⚔️ AFK Journey Part {part_num}: Which Esperia game mode is your top daily priority?"
        )
        default_pool = [
            "Dream Realm & Primal Lord Bosses",
            "Supreme Arena & PvP Showdowns",
            "Season Legend Trial Towers",
            "Phantimal & AFK Stage Pushing",
        ]
    elif "modern warfare" in g_lower and "dmz" in g_lower:
        use_highlight_options = False
        question = f"🚁 {game_title} Part {part_num} ({subtitle}): How do you run your DMZ raids?"
        default_pool = [
            "🔥 Solo Stealth Infil & Contract Rush",
            "⚔️ Stronghold Breach & Boss Hunting",
            "🎯 Sniper Overwatch & High-Ground Control",
            "🚁 Radiation Zone & Final Exfil Clutch",
        ]
    elif "modern warfare" in g_lower and "multiplayer" in g_lower:
        use_highlight_options = False
        question = f"🎯 {game_title} Part {part_num} ({subtitle}): Which loadout role are you running in lobbies right now?"
        default_pool = [
            "🔥 Aggressive SMG & Close-Quarters Rush",
            "⚡ Assault Rifle & Objective Lockdown",
            "🎯 Marksman / Sniper Lane Overwatch",
            "💥 High Killstreak & Shotgun Push",
        ]
    elif "modern warfare" in g_lower:
        question = f"🔫 {game_title} Part {part_num} ({subtitle}): What stood out most in this campaign mission?"
        default_pool = [
            "Tactical CQB & Night-Vision Breaching",
            "High-Intensity Firefights & Set Pieces",
            "Stealth Infiltration & Precision Sniping",
            "Campaign Story & Task Force 141 Cinematics",
        ]
    elif "plinkidle" in g_lower:
        use_highlight_options = False
        question = f"🟣 PlinkIdle Part {part_num} ({subtitle}): Which pegboard synergy build do you prioritize first?"
        default_pool = [
            "🔥 Peg Multiplier & Combo Scaling",
            "⚡ Autoball Spawner & Ball Speed",
            "🌀 Black Hole / Gravity Vortex Pegs",
            "💎 Fast Prestige & Skill Tree Rush",
        ]
    elif "poppy" in g_lower:
        question = f"🩸 {game_title} Part {part_num} ({subtitle}): What was the most intense moment inside Playtime Co.?"
        default_pool = [
            "GrabPack Electrical & Physics Puzzles",
            "High-Tension Factory Chase Sequences",
            "Hidden VHS Lore Tapes & Secrets",
            "Surviving Huggy Wuggy & Toy Encounters",
        ]
    elif "witcher" in g_lower:
        use_highlight_options = False
        question = f"🐺 The Witcher 3 Part {part_num} ({subtitle}): Which combat style do you favor for monster contracts?"
        default_pool = [
            "⚔️ Fast Attack Swordplay (Cat School)",
            "🛡️ Heavy Armor & Alchemy (Bear School)",
            "🔥 Pure Sign Casting (Griffin School)",
            "🧪 Hybrid Blade Oils & Bombs",
        ]
    elif "crimson" in g_lower:
        question = f"⚔️ Crimson Desert Part {part_num} ({subtitle}): What has been the standout highlight of this chapter?"
        default_pool = [
            "Boss Duels & Tactical Parries",
            "Open-World Pywel Exploration",
            "Fortress Sieges & Outlaw Camps",
            "Main Story Cinematics & Lore",
        ]
    elif "grand theft auto" in g_lower or "gta" in g_lower:
        question = f"🌴 {game_title} Part {part_num} ({subtitle}): What was your favorite moment in Leonida this episode?"
        default_pool = [
            "Story Missions & Cinematics",
            "Random World Events & Street Encounters",
            "Open-World Cruising & Police Chases",
            "Safehouse Life & Weapon/Car Upgrades",
        ]
    else:
        question = f"🎮 {game_title} Part {part_num} ({subtitle}): What was your favorite moment in this episode?"
        default_pool = [
            "Boss Showdowns & High-Stakes Combat",
            "World Exploration & Hidden Secrets",
            "Main Story Progression & Cutscenes",
            "Tactical Builds & Gear Upgrades",
        ]

    options = []
    used_low = set()
    if use_highlight_options:
        for hl in highlights[:2]:
            opt = f"🔥 {hl}"[:60].strip()
            if opt.lower() not in used_low:
                used_low.add(opt.lower())
                options.append(opt)

    for fallback_opt in default_pool:
        if len(options) >= 4:
            break
        opt = (fallback_opt if fallback_opt[:1] in "🔥⚡🎯🚁⚔️🛡️🧪🌀💎💥" else f"⚡ {fallback_opt}")[:60].strip()
        if opt.lower() not in used_low:
            used_low.add(opt.lower())
            options.append(opt)

    while len(options) < 4:
        idx = len(options)
        options.append(default_pool[idx % len(default_pool)][:60])

    return {
        "question": re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", question),
        "options": [re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", o)[:62] for o in options[:4]],
    }


def build_engagement_question(game_title, subtitle):
    """Generates an engaging community discussion prompt based on the game and quest."""
    g_lower = game_title.lower()
    if "modern warfare" in g_lower and "dmz" in g_lower:
        return f"Are you running solo stealth contracts or hunting rival squads during {subtitle}?"
    elif "modern warfare" in g_lower and "multiplayer" in g_lower:
        return f"What weapon loadout and perk package are you running on {subtitle}?"
    elif "modern warfare" in g_lower:
        return f"What was your favorite tactical breach or firefight during {subtitle}?"
    elif "plinkidle" in g_lower:
        return f"Are you scaling peg multipliers, rapid auto-drop rate, or prestige relics first during {subtitle}?"
    elif "poppy" in g_lower:
        return f"Which GrabPack puzzle or encounter in {subtitle} had the highest tension?"
    elif "crimson" in g_lower:
        return f"Which mercenary combat style or weapon combo do you prefer when tackling {subtitle} in Pywel?"
    elif "it takes two" in g_lower:
        return f"What's been your favorite co-op puzzle mechanic or boss showdown in {subtitle}?"
    elif "afk journey" in g_lower:
        return f"What hero lineup synergy are you running for {subtitle} and high-tier Esperia stages?"
    elif "witcher" in g_lower:
        return f"Fast attack swordplay, heavy armor alchemy, or pure Sign casting—how do you build Geralt for {subtitle}?"
    elif "marvel" in g_lower:
        return "Who is your go-to vanguard or strategist pick for holding down tight choke points?"
    elif "hospital" in g_lower or "museum" in g_lower:
        return "How do you balance guest immersion and staff efficiency as star ratings increase?"
    elif "grand theft auto" in g_lower or "gta" in g_lower:
        return f"What was your favorite moment, random street event, or ride in Leonida during {subtitle}?"
    else:
        return f"What was your favorite highlight or battle in {game_title} ({subtitle})?"


def _resolve_social_hashtags(game_title, is_mobile=False, has_live_commentary=False):
    """Builds clean, real search hashtags instead of giant concatenated strings."""
    g_low = (game_title or "").lower()
    try:
        from youtube_seo_tag_engine import _match_series_bank
        bank = _match_series_bank(game_title)
        if bank and bank.get("hashtags"):
            base_tags = list(bank["hashtags"][:3])
        else:
            base_tags = []
    except Exception:
        base_tags = []

    if not base_tags:
        if "modern warfare" in g_low and "dmz" in g_low:
            base_tags = ["#CallOfDuty", "#MW4", "#DMZ"]
        elif "modern warfare" in g_low and "multiplayer" in g_low:
            base_tags = ["#CallOfDuty", "#MW4", "#CoDMultiplayer"]
        elif "modern warfare" in g_low:
            base_tags = ["#CallOfDuty", "#ModernWarfare4", "#MW4"]
        elif "afk journey" in g_low:
            base_tags = ["#AFKJourney", "#MobileGaming", "#120FPS"]
        elif "plinkidle" in g_low:
            base_tags = ["#PlinkIdle", "#IncrementalGames", "#IndieGames"]
        elif "witcher" in g_low:
            base_tags = ["#TheWitcher3", "#Witcher3", "#NextGen"]
        elif "grand theft auto" in g_low or "gta" in g_low:
            base_tags = ["#GTA6", "#GTAVI", "#ViceCity"]
        elif "clicky islands" in g_low:
            base_tags = ["#ClickyIslands", "#ColonySim", "#IndieGames"]
        else:
            clean_game_tag = re.sub(r"[^a-zA-Z0-9]", "", game_title)[:24]
            base_tags = [f"#{clean_game_tag}", "#Gaming"]

    extra = "#LiveGameplay" if has_live_commentary else ("#120FPS" if is_mobile else "#NoCommentary")
    if extra.lower() not in [t.lower() for t in base_tags]:
        base_tags.append(extra)
    return " ".join(base_tags[:4])


def build_dynamic_episode_tweet(
    game,
    part,
    subtitle,
    date_tag,
    quality_spec,
    short_yt_link,
    hashtags,
    highlights=None,
    engagement_q="",
    audio_mode_label="No Commentary",
    cached_hook="",
    return_hook=False,
):
    """
    Generates an authentic, episode-specific X/Twitter announcement hook that talks about
    the actual boss, killstreak, extraction op, or quest stakes—with a 15-minute 429 circuit-breaker.
    """
    global _GEMINI_SOCIAL_COOLDOWN_UNTIL
    highlights = highlights or []
    hl_pair = " & ".join(highlights[:2]) if len(highlights) >= 2 else (highlights[0] if highlights else subtitle)
    g_low = (game or "").lower()
    _m_p = re.search(r"\d+", str(part or "1"))
    p_idx = int(_m_p.group(0)) if _m_p else 1

    custom_hook = str(cached_hook or "").strip()

    # Try Gemini Flash first ONLY if no cached hook and not in 429 cooldown
    env_file = os.path.join(BASE_DIR, ".env")
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not custom_hook and not api_key and os.path.exists(env_file):
        try:
            with open(env_file) as ef:
                for line in ef:
                    if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                        api_key = line.strip().split("=", 1)[1].strip(' "\'')
                        if api_key:
                            break
        except Exception:
            pass

    if not custom_hook and api_key and time.time() >= _GEMINI_SOCIAL_COOLDOWN_UNTIL:
        try:
            from google import genai
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 12000})
            prompt = (
                f"Write a punchy, authentic 1-2 sentence gamer hook (under 140 characters) announcing "
                f"'{game}' Part {part}: '{subtitle}' ({hl_pair}) in {quality_spec} ({audio_mode_label}).\n"
                "Rules:\n"
                "- Focus 100% on the combat, extraction op, boss encounter, mission stakes, or world atmosphere.\n"
                "- NEVER mention menus, routines, lineups, UI, settings, loading screens, tutorials, or setup.\n"
                "- NEVER mention 'headphones', 'with headphones on', 'masterclass', 'testament', 'iconic', 'wipe', or 'walkthrough'.\n"
                "- Do NOT use bullet points (•). Sound like a real gamer hyped about this exact mission/boss.\n"
                "- Output ONLY the hook text (no links, no hashtags)."
            )
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=prompt,
                        task="social_hook",
                        thinking_budget=0,
                        max_output_tokens=100,
                    )
                    if res and res.text:
                        cand = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", res.text.strip().strip('"\''))
                        cand = re.sub(r"(?i)\b(?:with\s+)?headphones(?:\s+on)?\b", "", cand).strip()
                        bad_hook_words = ("menu", "routine", "inventory", "setting", "loading", "tutorial", "lineup", "wipe", "game start")
                        if 25 <= len(cand) <= 155 and not any(bw in cand.lower() for bw in bad_hook_words):
                            custom_hook = cand
                            break
                except GeminiBudgetExceeded:
                    break
                except Exception as ge:
                    err_s = str(ge)
                    if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s or "quota" in err_s.lower():
                        _GEMINI_SOCIAL_COOLDOWN_UNTIL = time.time() + 900.0
                        break
                    continue
        except Exception:
            pass

    if not custom_hook:
        if "modern warfare" in g_low and "dmz" in g_low:
            templates = [
                f"High-risk DMZ infil across {subtitle}—clearing contract objectives, contested zones, and final exfil pressure 🔥",
                f"Every squad rotation and contract push in {subtitle} comes down to making it out on the final chopper.",
                f"Dropping into {subtitle} for high-tier loot runs, stronghold clears, and contested extraction gunfights.",
            ]
        elif "modern warfare" in g_low and ("multiplayer" in g_low or "multiplayer" in subtitle.lower()):
            templates = [
                f"Locked in on {subtitle}—non-stop objective gunfights, multi-kills, and aggressive pushes in {quality_spec} 🔥",
                f"The lobby pace on {subtitle} was relentless from the opening hardpoint to the final streak.",
                f"Pushing the Road to Prestige on {subtitle}—fast {quality_spec} gunskill and killstreak momentum.",
            ]
        elif "modern warfare" in g_low:
            templates = [
                f"The firefights and breach sequences across {subtitle} hit like a summer blockbuster in {quality_spec} 🔥",
                f"Every firefight in {subtitle} escalates fast—here is the full uncut {quality_spec} mission run.",
            ]
        elif "plinkidle" in g_low:
            templates = [
                f"The pegboard cascades and multiplier combos go completely exponential during {subtitle} ⚡",
                f"Stacking massive prestige scaling and board-wide combo chains in {subtitle} ({quality_spec}).",
            ]
        elif "witcher" in g_low:
            templates = [
                f"Tracking down contracts and unravelling {subtitle} across the Continent in {quality_spec} 🐺",
                f"The dark fantasy atmosphere and swordplay during {subtitle} still stand in a league of their own.",
            ]
        elif "afk journey" in g_low:
            templates = [
                f"Tackling {subtitle}{date_tag}—high-tier Esperia boss clears and stage pushes in {quality_spec} ⚡",
                f"Dialing in the exact team formations and ult timings for {subtitle}{date_tag}.",
            ]
        elif "grand theft auto" in g_low or "gta" in g_low:
            templates = [
                f"Cruising Leonida through {subtitle}—missions, random world events & unscripted chaos in {quality_spec} 🌴🔥",
                f"From story encounters to spontaneous street moments during {subtitle} in {game} ({quality_spec}).",
            ]
        else:
            templates = [
                f"Things escalate fast during {subtitle}—full uncut {quality_spec} run ({audio_mode_label}) 🔥",
                f"From {hl_pair} to the final showdown, {game} Part {part} goes all out in {quality_spec}.",
                f"Diving straight into {subtitle} in {game} (Part {part})—uncut {quality_spec} gameplay.",
            ]
        custom_hook = templates[p_idx % len(templates)]

    def _x_weighted_len(txt: str) -> int:
        # X/Twitter wraps every URL to 23 chars via t.co regardless of raw URL length
        normalized = re.sub(r"https?://\S+", "x" * 23, txt or "")
        return len(normalized)

    tweet = (
        f"🎬 {game} — Part {part}: {subtitle}{date_tag}\n\n"
        f"{custom_hook}\n\n"
        f"📺 Full Episode: {short_yt_link}\n\n"
        f"{hashtags}"
    )
    if _x_weighted_len(tweet) > 275:
        max_hook = max(40, 275 - _x_weighted_len(
            f"🎬 {game} — Part {part}: {subtitle}{date_tag}\n\n\n\n📺 Full Episode: {short_yt_link}\n\n{hashtags}"
        ))
        short_hook = custom_hook[:max_hook].rsplit(" ", 1)[0].rstrip(" ,;:-—")
        tweet = (
            f"🎬 {game} — Part {part}: {subtitle}{date_tag}\n\n"
            f"{short_hook}\n\n"
            f"📺 Full Episode: {short_yt_link}\n\n"
            f"{hashtags}"
        )
    if _x_weighted_len(tweet) > 275:
        tweet = (
            f"🎬 {game} — Part {part}: {subtitle}{date_tag}\n\n"
            f"📺 Full {quality_spec} Episode: {short_yt_link}\n\n"
            f"{hashtags}"
        )
    if return_hook:
        return tweet, custom_hook
    return tweet


def generate_social_media_package(meta, output_dir=None):
    """Generates complete multi-platform social media copy, interactive polls, and links companion graphics."""
    out_dir = output_dir or SOCIAL_DIR
    os.makedirs(out_dir, exist_ok=True)

    game = meta.get("game_title", "Game")
    part = meta.get("part_num", 1)
    full_title = meta.get("title", "")
    subtitle = meta.get("dynamic_subtitle") or full_title
    if " - Part " in subtitle and ": " in subtitle:
        subtitle = subtitle.split(": ", 1)[1].split(" (")[0].split(" |")[0].strip()
    creation_date = meta.get("creation_date") or meta.get("content_date") or meta.get("day_str", "")
    is_mobile = "AFK Journey" in game
    chapters = meta.get("chapters", [])

    has_live_commentary = bool(meta.get("has_live_commentary"))
    voice_intro_mixed = bool(meta.get("voice_intro_mixed"))

    # Accurate resolution detection (never claim 4K on 1440p or 1080p episodes)
    if is_mobile:
        quality_spec = "Native Mobile 120FPS"
    elif "1440p" in full_title.lower() or str(meta.get("resolution", "")).startswith(("2560", "1440")):
        quality_spec = "1440p 60FPS"
    elif "1080p" in full_title.lower() or str(meta.get("resolution", "")).startswith(("1920", "1080")):
        quality_spec = "1080p 60FPS"
    else:
        quality_spec = "4K 60FPS Ultra"

    g_low_audio = (game or "").lower()
    if has_live_commentary:
        if "call of duty" in g_low_audio or "modern warfare" in g_low_audio:
            audio_mode_label = "Live Squad Comms & Gameplay"
            community_audio_badge = "Live Squad Comms & Tactical Audio"
            reddit_footer = "*Archived by The Silent Game Archive — High-bitrate uncut gameplay & live tactical comms.*"
        else:
            audio_mode_label = "Live Commentary & Gameplay"
            community_audio_badge = "Live Commentary & In-Game Audio"
            reddit_footer = "*Archived by The Silent Game Archive — High-bitrate uncut gameplay with live creator commentary.*"
    elif voice_intro_mixed:
        audio_mode_label = "Brief Intro + Uninterrupted Gameplay"
        community_audio_badge = "Brief Episode Intro • Pure Uninterrupted Gameplay"
        reddit_footer = "*Archived by The Silent Game Archive — Brief episode intro followed by 100% uninterrupted gameplay.*"
    else:
        audio_mode_label = "No Commentary"
        community_audio_badge = "Zero Commentary"
        reddit_footer = "*Archived by The Silent Game Archive — Preserving pure gameplay with zero voice commentary.*"

    # Narrative extraction
    raw_desc = meta.get("description", "")
    paragraphs = [p.strip() for p in raw_desc.split("\n\n") if p.strip()]
    narrative = paragraphs[0] if paragraphs else f"Full high-fidelity playthrough of {game} Part {part}: {subtitle}."
    narrative = clean_extracted_text(narrative)

    yt_id = meta.get("video_id") or meta.get("youtube_video_id") or ""
    yt_link = f"https://www.youtube.com/watch?v={yt_id}" if yt_id else "https://www.youtube.com/@thesilentgamearchive"
    playlist_id = meta.get("playlist_id", "")
    playlist_link = f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else yt_link

    highlights = _extract_chapter_highlights(chapters, subtitle=subtitle)
    poll_data = build_dynamic_youtube_poll(game, part, subtitle=subtitle, chapters=chapters)

    # 1. Twitter / X Copy
    date_tag = f" ({creation_date})" if creation_date and is_mobile else ""
    short_yt_link = f"https://youtu.be/{yt_id}" if yt_id else "https://www.youtube.com/@thesilentgamearchive"
    hashtags = _resolve_social_hashtags(game, is_mobile=is_mobile, has_live_commentary=has_live_commentary)

    engagement_q = build_engagement_question(game, subtitle)
    cached_tw_hook = str((meta.get("social_posts") or {}).get("twitter_hook") or "").strip()
    tweet_text, used_tw_hook = build_dynamic_episode_tweet(
        game=game,
        part=part,
        subtitle=subtitle,
        date_tag=date_tag,
        quality_spec=quality_spec,
        short_yt_link=short_yt_link,
        hashtags=hashtags,
        highlights=highlights,
        engagement_q=engagement_q,
        audio_mode_label=audio_mode_label,
        cached_hook=cached_tw_hook,
        return_hook=True,
    )

    # 2. YouTube Community Post + Interactive Poll Copy
    poll_options_md = "\n".join(f"- [ ] **{chr(65+i)})** {opt}" for i, opt in enumerate(poll_data["options"]))
    community_post = (
        f"🚨 NEW ARCHIVE RELEASE: {game} — Part {part}{date_tag} 🚨\n\n"
        f"⚔️ \"{subtitle}\"\n\n"
        f"{narrative}\n\n"
        f"✨ {quality_spec} | Broadcast EBU R128 Audio | {community_audio_badge}\n\n"
        f"💬 {engagement_q}\n"
        f"👇 Vote in the poll below & jump straight into the episode:\n\n"
        f"📺 Full Episode: {yt_link}\n"
        f"📂 Series Binge Playlist: {playlist_link}\n\n"
        f"Hit Like and Subscribe to support daily game archives! 🔔"
    )

    # 3. YouTube Shorts / TikTok / Instagram Reels Cross-Post Copy
    shorts_mode_suffix = "Live Comms" if has_live_commentary else "Pure Gameplay"
    shorts_caption = (
        f"⚔️ {game} — {subtitle}{date_tag} ({quality_spec} {shorts_mode_suffix})\n\n"
        f"🎬 Watch Full Episode (Part {part}): {yt_link}\n"
        f"📂 Full Series Playlist: {playlist_link}\n\n"
        f"{hashtags} #Shorts #GamingClips"
    )

    shorts_spec = (
        f"# YouTube Shorts / TikTok / Reels Cross-Post Package: {game} Part {part}\n\n"
        f"- **Format**: 9:16 Full-Bleed Vertical Video (`1080x1920 @ 60FPS`, EBU R128 `-14 LUFS`)\n"
        f"- **Cover Asset**: `vertical_{game.replace(' ', '_').replace(':', '')}_Part_{part}.jpg`\n"
        f"- **Ready-to-Paste Caption (TikTok / Reels / Shorts)**:\n"
        f"```text\n{shorts_caption}\n```"
    )

    # 4. Reddit & Discord Community Notes
    reddit_post = (
        f"# [{game}] Playthrough Archive Part {part}: {subtitle}{date_tag}\n\n"
        f"**Platform**: {quality_spec} | **Audio**: Broadcast EBU R128 (-14 LUFS) | **Format**: {audio_mode_label}\n\n"
        f"### Overview & Highlights\n"
        f"{narrative}\n\n"
        f"### Key Chapters & Timestamps\n"
    )
    for ch in chapters[:10]:
        if isinstance(ch, dict):
            reddit_post += f"- `{ch.get('timestamp_str', '00:00')}` — {ch.get('title', '')}\n"
        elif isinstance(ch, (list, tuple)) and len(ch) >= 2:
            reddit_post += f"- `{ch[0]}` — {ch[1]}\n"
        elif isinstance(ch, str):
            reddit_post += f"- {ch}\n"

    reddit_post += (
        f"\n**Watch Full Episode**: [{game} Part {part}: {subtitle}]({yt_link})\n"
        f"**Full Series Playlist**: [Binge All Episodes]({playlist_link})\n\n"
        f"{reddit_footer}"
    )

    # Save consolidated package markdown
    clean_game_name = game.replace(" ", "_").replace(":", "")
    package_filename = f"social_posts_{clean_game_name}_Part_{part}.md"
    package_path = os.path.join(out_dir, package_filename)

    with open(package_path, "w", encoding="utf-8") as f:
        f.write(f"# Social Media & Poll Distribution Package: {game} Part {part}\n\n")
        f.write("## 1. 🐤 Twitter / X Post Copy (Attach 16:9 Master Card)\n\n```text\n")
        f.write(tweet_text)
        f.write("\n```\n\n")
        f.write("## 2. 📊 YouTube Community Poll & Post (Attach 1:1 Square Card)\n\n")
        f.write(f"**Poll Question**: `{poll_data['question']}`\n\n")
        f.write("**Poll Options (<= 65 chars each)**:\n")
        f.write(f"{poll_options_md}\n\n")
        f.write("**Community Post Body**:\n```text\n")
        f.write(community_post)
        f.write("\n```\n\n")
        f.write("## 3. 📱 YouTube Shorts / TikTok / Reels Package\n\n")
        f.write(shorts_spec)
        f.write("\n\n")
        f.write("## 4. 🎮 Reddit & Discord Community Notes\n\n```markdown\n")
        f.write(reddit_post)
        f.write("\n```\n")

    # Link promo companion graphic
    thumb_path = meta.get("thumbnail_path") or meta.get("thumbnail_file")
    if thumb_path and os.path.exists(thumb_path):
        promo_img = os.path.join(out_dir, f"promo_{clean_game_name}_Part_{part}.jpg")
        shutil.copyfile(thumb_path, promo_img)

    meta["social_posts"] = {
        "twitter": tweet_text,
        "twitter_hook": used_tw_hook,
        "community_post": community_post,
        "poll": poll_data,
        "shorts_caption": shorts_caption,
        "discord_markdown": reddit_post,
        "package_file": package_path
    }

    # Generate interactive YouTube feed preview card
    try:
        from feed_preview_generator import generate_feed_preview_html
        feed_preview = generate_feed_preview_html(meta)
        meta["feed_preview_path"] = feed_preview
    except Exception as fe:
        print(f"Feed preview note: {fe}")

    print(f"📦 Multi-Platform Social Media & Poll Package generated: {package_path}")
    return package_path


if __name__ == "__main__":
    test_meta = {
        "game_title": "AFK Journey",
        "part_num": 53,
        "title": "AFK Journey - Part 53: Titan Reaver & Glyphshade (OCT 16) | Native Mobile 120FPS No Commentary",
        "dynamic_subtitle": "Titan Reaver & Glyphshade",
        "creation_date": "OCT 16",
        "description": "AFK Journey Part 53 (OCT 16): Titan Reaver & Glyphshade — featuring Titan Reaver, Glyphshade, Ironwall Treasure, and Noble Path in smooth Native Mobile 120FPS with zero commentary.",
        "video_id": "jDRMwjCIzLk",
        "playlist_id": "PLfbXkLd7HSzY",
        "chapters": [
            "00:00 - Esperia World & Opening Progression",
            "03:30 - Boss Introduction:Glyphshade",
            "09:00 - Boss Introduction: Titan Reaver",
            "11:30 - Event Interface: Ironwall Treasure"
        ]
    }
    generate_social_media_package(test_meta)
