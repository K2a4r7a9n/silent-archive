#!/usr/bin/env python3
"""
Autonomous Pinned Navigation Comment Daemon for The Silent Game Archive.
- Checks all public videos on the channel.
- Automatically posts structured chapter navigation comments on newly public videos.
- Automatically handles token failover (token.json <-> token_secondary.json).
- Strictly enforces 0% forbidden words (zero occurrences of 'walkthrough').
- Keeps a persistent audit log in commented_videos.json.
"""

import os
import sys
import warnings

warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.api_core")
import json
import glob
import time
from datetime import datetime, timezone
import re
import requests
import googleapiclient.discovery
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
TOKEN_PRI = os.path.join(BASE_DIR, "token.json")
TOKEN_SEC = os.path.join(BASE_DIR, "token_secondary.json")
TOKEN_THIRD = os.path.join(BASE_DIR, "token_3.json")
STATE_FILE = os.path.join(BASE_DIR, "commented_videos.json")
SILENT_ARCHIVE_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"

_GEMINI_REPLY_COOLDOWN_UNTIL = 0.0


def get_authenticated_clients():
    try:
        from quota_ledger import discover_token_files, QuotaLedger
        token_names = discover_token_files(BASE_DIR)
        ql = QuotaLedger()
        toks_d = ql.data.get("tokens") or {}
        rems = {tn: int((toks_d.get(tn) or {}).get("remaining", 0)) for tn in token_names}
        if any(r > 0 for r in rems.values()):
            token_names = [tn for tn in sorted(token_names, key=lambda n: -rems.get(n, 0)) if rems.get(tn, 0) > 0]
        else:
            token_names = sorted(token_names, key=lambda n: -rems.get(n, 0))
        token_paths = [os.path.join(BASE_DIR, name) for name in token_names]
    except Exception:
        token_paths = [TOKEN_PRI, TOKEN_SEC, TOKEN_THIRD]

    clients = []
    for token_path in token_paths:
        if os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                        from youtube_uploader import save_oauth_token_atomic
                        save_oauth_token_atomic(token_path, creds)
                    except Exception as ref_err:
                        print(f"[AUTO COMMENT DAEMON] Token refresh note for {os.path.basename(token_path)}: {ref_err}")
                yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                clients.append((os.path.basename(token_path), yt))
            except Exception as e:
                print(f"[AUTO COMMENT DAEMON] Error loading {os.path.basename(token_path)}: {e}")
    return clients

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"commented_video_ids": {}, "last_run": None}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

PLAYLIST_MAP = {
    "call of duty: modern warfare 4 multiplayer": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: modern warfare 4 dmz": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: mw4 dmz": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: mw4": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: modern warfare 4": "https://www.youtube.com/playlist?list=PLJSY7Y-vyILs",
    "plinkidle": "https://www.youtube.com/playlist?list=PLI_33jKpBThsC9haB94hY_kR7mH-t1B2N",
    "shred dead": "https://www.youtube.com/playlist?list=PLI_33jKpBThtbH2L8yE0f3A6_wV8C9k1M",
    "pokebonk": "https://www.youtube.com/playlist?list=PLPdobxgAKZXQ",
    "ant colony: wild forest": "https://www.youtube.com/playlist?list=PLJZ-YzSlNxMg",
    "ant colony": "https://www.youtube.com/playlist?list=PLJZ-YzSlNxMg",
    "poppy playtime": "https://www.youtube.com/playlist?list=PLF15mCKZXT4k",
    "afk journey": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
    "crimson desert": "https://www.youtube.com/playlist?list=PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o",
    "ball x pit": "https://www.youtube.com/playlist?list=PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w",
    "the witcher 3: wild hunt (remastered)": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "the witcher 3: wild hunt": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "the witcher 3": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "witcher": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "two-point hospital": "https://www.youtube.com/playlist?list=PLLAN0KBpxe3s",
    "two point hospital": "https://www.youtube.com/playlist?list=PLLAN0KBpxe3s",
    "two-point museum": "https://www.youtube.com/playlist?list=PLDxI7x4hbaqA",
    "two point museum": "https://www.youtube.com/playlist?list=PLDxI7x4hbaqA",
    "hell is us": "https://www.youtube.com/playlist?list=PLHkwbt1wOMG4",
    "marvel rivals": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec",
    "it takes two": "https://www.youtube.com/playlist?list=PLX412COBVGCM",
    "aniimo": "https://www.youtube.com/playlist?list=PLG_LksuV0E0g",
    "runescape: dragonwilds": "https://www.youtube.com/playlist?list=PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
    "runescape": "https://www.youtube.com/playlist?list=PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
    "dragonwilds": "https://www.youtube.com/playlist?list=PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
    "click the button": "https://www.youtube.com/playlist?list=PLRI3AR4qNDPE",
    "cyberpunk 2077": "https://www.youtube.com/playlist?list=PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn",
    "cyberpunk": "https://www.youtube.com/playlist?list=PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn",
    "stray": "https://www.youtube.com/playlist?list=PLI_33jKpBThvraGv082oTi4R0eEUUSqrP",
    "little nightmares ii": "https://www.youtube.com/playlist?list=PLI_33jKpBThvMbjxCcxx1YA0PnuRcOjGv",
    "little nightmares": "https://www.youtube.com/playlist?list=PLI_33jKpBThvMbjxCcxx1YA0PnuRcOjGv",
    "dying light": "https://www.youtube.com/playlist?list=PLI_33jKpBThuZ551N635ZMpYcJc2aEQjX",
    "pacific drive": "https://www.youtube.com/playlist?list=PLe9d2xmeL29k",
    "the outer worlds": "https://www.youtube.com/playlist?list=PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
    "outer worlds": "https://www.youtube.com/playlist?list=PLI_33jKpBThtxBpkF3XDP4Sv2Eg-Da0XQ",
    "assassin's creed": "https://www.youtube.com/playlist?list=PLI_33jKpBThuUffp-_mXdiEUVpnbXsMEG",
    "atomfall": "https://www.youtube.com/playlist?list=PLI_33jKpBThtN-zFK9dDApW8q8rn70rWn",
    "spider-man 2": "https://www.youtube.com/playlist?list=PLI_33jKpBThvcMn3ynFudEy7HWFTH1sci",
    "spider-man": "https://www.youtube.com/playlist?list=PLI_33jKpBThvcMn3ynFudEy7HWFTH1sci",
    "grand theft auto vi": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "grand theft auto 6": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "gta vi": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "gta 6": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "clicky islands": "https://www.youtube.com/@thesilentgamearchive/playlists",
}

def extract_chapters_from_text(text):
    """Extracts authentic chapter lines from video description."""
    if not text:
        return ""
    lines = text.split("\n")
    ch_lines = []
    for l in lines:
        l_strip = l.strip()
        if re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*[-:]\s*(.+)$", l_strip) or re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s+([A-Za-z0-9].+)$", l_strip):
            ch_lines.append(l_strip)
    if len(ch_lines) >= 3:
        return "\n".join(ch_lines)
    return ""

def get_playlist_for_game(title, description=None, channel_key=None):
    eff_ch = (channel_key or "main").strip().lower()
    if eff_ch and eff_ch != "main":
        try:
            from channel_router import get_channel_playlist_id, get_channel_branding_info
            pl_id = get_channel_playlist_id(eff_ch, game_title=title or "")
            branding = get_channel_branding_info(eff_ch)
            ch_url = branding.get("channel_url") or "https://www.youtube.com"
            label = "Ambience" if eff_ch == "ambience" else ("AFK Journey" if "afk" in (title or "").lower() else "Mobile Archive")
            pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else f"{ch_url}/playlists"
            return label, pl_url
        except Exception:
            pass
    t_lower = (title or "").lower()
    reg_path = os.path.join(BASE_DIR, "channel_playlists.json")
    if os.path.exists(reg_path):
        try:
            with open(reg_path, "r") as f:
                dyn_map = json.load(f)
            for g_k in sorted(dyn_map.keys(), key=len, reverse=True):
                if g_k in t_lower and dyn_map[g_k]:
                    pl_id = dyn_map[g_k]
                    url = pl_id if pl_id.startswith("http") else f"https://www.youtube.com/playlist?list={pl_id}"
                    return g_k.title(), url
        except Exception:
            pass
    for g_k in sorted(PLAYLIST_MAP.keys(), key=len, reverse=True):
        if g_k in t_lower:
            return g_k.title(), PLAYLIST_MAP[g_k]
    if description:
        m_pl = re.search(r"(https://www\.youtube\.com/playlist\?list=[A-Za-z0-9_-]+)", description)
        if m_pl:
            game_guess = title.split(" - ")[0].split(" |")[0].strip() or "Playthrough"
            return game_guess, m_pl.group(1)
    return "Playthrough", "https://www.youtube.com/@thesilentgamearchive/playlists"

def _build_short_question_hook(matched_game: str, clean_title: str) -> str:
    """
    Returns an authentic, game-specific 1-line question hook placed on Line 1 of Shorts pinned comments
    so viewers immediately have a high-signal prompt to reply to before seeing the Full Episode & Playlist links.
    Weaves the Short's specific moment/boss from the title into the Curiosity Loop.
    """
    g_low = (matched_game or "").lower()
    t_low = (clean_title or "").lower()
    short_moment = ""
    if " - " in clean_title:
        short_moment = clean_title.split(" - ", 1)[1].split(" |")[0].split("#")[0].strip()
    elif ": " in clean_title:
        short_moment = clean_title.split(": ", 1)[1].split(" |")[0].split("#")[0].strip()
    short_moment = re.sub(r"\s*\((?:OCT|SEP|NOV|DEC|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|Day|\d)[^)]*\)", "", short_moment, flags=re.I).strip()
    moment_ref = f" in {short_moment}" if (short_moment and len(short_moment) <= 38) else " here"

    if "modern warfare" in g_low or "call of duty" in g_low or "mw4" in t_low:
        if "dmz" in g_low or "dmz" in t_low or "exfil" in t_low or "extraction" in t_low:
            return f"💬 Would you have pushed the objective{moment_ref} or taken an early Exfil chopper out? Drop your DMZ call & loadout below 👇"
        if "multiplayer" in g_low or "mp" in t_low or "prestige" in t_low or "streak" in t_low or "hardpoint" in t_low:
            return f"💬 Rate this MW4 streak{moment_ref} 1–10 — what primary weapon & perk loadout are you running right now? 👇"
        return f"💬 Which weapon loadout would you bring into this Modern Warfare 4 breach{moment_ref}? Drop your pick below 👇"
    if "afk journey" in g_low:
        return f"💬 Which 5-hero AFK Journey formation are you running to clear{moment_ref} right now? Drop your lineup below 👇"
    if "plinkidle" in g_low:
        return f"💬 Rate this PlinkIdle multiplier cascade{moment_ref} 1–10! Are you running Black Hole or Gravity Peg builds? 👇"
    if "shred dead" in g_low:
        return f"💬 Flamethrower or Machine Gun squad — which DNA upgrade path are you maxing first{moment_ref}? 👇"
    if "witcher" in g_low:
        return f"💬 Signs, Alchemy, or Fast-Attack Combat — what is your go-to Witcher 3 build for{moment_ref}? 👇"
    if "poppy playtime" in g_low:
        return f"💬 Did this sequence{moment_ref} get your heart racing on your first run? Rate the tension 1–10! 👇"
    if "crimson desert" in g_low:
        return f"💬 Heavy greatsword slams or aerial grapple combos — what is your favorite way to break bosses{moment_ref}? 👇"
    if "marvel rivals" in g_low:
        return f"💬 Vanguard, Duelist, or Strategist — who are you maining in Marvel Rivals right now? 👇"
    if "cyberpunk" in g_low:
        return f"💬 Sandevistan blades, Netrunner quickhacks, or Tech weapons — what is your favorite Night City build{moment_ref}? 👇"
    if "grand theft auto" in g_low or "gta" in g_low or "gta" in t_low:
        return f"💬 Rate this Leonida moment{moment_ref} 1–10 — are you pushing story missions first or exploring Vice City & random street events? 👇"
    return f"💬 Rate this {matched_game} highlight{moment_ref} 1–10! How would you have played this encounter? 👇"


def _build_curiosity_loop_hook(matched_game: str, clean_title: str, subtitle: str, ch_list: list) -> str:
    """
    Strategy C — Pinned Comment + Title + Climax Chapter Timestamp 'Curiosity Loop':
    Extracts the episode's climax/late-game chapter timestamp (e.g. '19:01') and moment title
    and connects it directly to the episode title's hook on Line 1 of the Pinned Comment.
    """
    g_low = (matched_game or "").lower()
    t_low = (clean_title or "").lower()
    climax_ts = ""
    climax_label = ""

    # Pick the best late-game/climax chapter (prefer second-to-last or last non-generic chapter after 00:00)
    valid_chapters = []
    for ch_line in (ch_list or []):
        m = re.match(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s*(?:[-–—:]\s*|\s+)(.+)$", ch_line.strip())
        if not m:
            continue
        ts_val, lbl_val = m.group(1).strip(), m.group(2).strip()
        if ts_val in ("00:00", "0:00"):
            continue
        lbl_clean = re.sub(r"^\[[^\]]+\]:?\s*", "", lbl_val).strip()
        if any(b in lbl_clean.lower() for b in (
            "opening", "main menu", "loading", "resolution", "outro", "stage clear & afk",
            "operator team", "presentation", "scoreboard", "match summary", "lobby", "pre-match",
        )):
            continue
        valid_chapters.append((ts_val, lbl_clean))

    if valid_chapters:
        # Prefer the climax chapter (last or second-to-last valid action chapter)
        climax_ts, climax_label = valid_chapters[-1]
        if len(valid_chapters) >= 3 and len(climax_label) > 42:
            climax_ts, climax_label = valid_chapters[-2]
        if len(climax_label) > 44:
            climax_label = climax_label[:44].rsplit(" ", 1)[0].rstrip(":,-& ")

    hook_sub = subtitle or matched_game
    hook_sub = re.sub(r"^(?:Road to Prestige \d+:\s*|DMZ Extraction:\s*)", "", hook_sub, flags=re.I).strip()

    if climax_ts and climax_label:
        if "dmz" in g_low or "dmz" in t_low:
            return (
                f"💬 That late-game showdown at {climax_ts} ({climax_label}) came down to the wire! "
                f"In {hook_sub}, would you have pushed the objective or taken the early exfil? Drop your call & loadout (or vote A/B/C/D) below 👇"
            )
        if "multiplayer" in g_low or "prestige" in t_low or "mw4" in t_low:
            return (
                f"💬 That streak rotation at {climax_ts} ({climax_label}) was non-stop! "
                f"For {hook_sub}, what primary weapon & perk setup are you running right now? Drop your loadout (or vote A/B/C/D) below 👇"
            )
        if "afk journey" in g_low:
            return (
                f"💬 That {climax_label} push at {climax_ts} tested the entire formation! "
                f"Which 5-hero team are you running for {hook_sub} right now? Drop your lineup (or vote A/B/C/D) below 👇"
            )
        if "plinkidle" in g_low:
            return (
                f"💬 The multiplier cascade at {climax_ts} ({climax_label}) went crazy! "
                f"Which peg synergy or prestige upgrade are you prioritizing first in {hook_sub}? Drop your build (or vote A/B/C/D) below 👇"
            )
        if "shred dead" in g_low:
            return (
                f"💬 That horde defense wave at {climax_ts} ({climax_label}) was relentless! "
                f"Which DNA skill tree upgrade are you maxing first for {hook_sub}? Drop your build (or vote A/B/C/D) below 👇"
            )
        if "witcher" in g_low:
            return (
                f"💬 That clash at {climax_ts} ({climax_label}) was intense! "
                f"How did you build Geralt for {hook_sub} — Signs, Alchemy, or Fast-Attack Swords? Drop your choice (or vote A/B/C/D) below 👇"
            )
        return (
            f"💬 That showdown at {climax_ts} ({climax_label}) was a standout moment in {hook_sub}! "
            f"How would you have played that encounter? Drop your thoughts (or vote A/B/C/D) below 👇"
        )

    return f"💬 Which moment or battle in {hook_sub} stood out most to you? Vote (A, B, C, or D) or jump to any chapter below 👇"


def build_comment_text(title, video_id, description=None, next_video_url=None, prev_video_url=None, channel_key=None):
    """
    Builds an engaging, high-conversion pinned comment with an above-the-fold micro-question & interactive poll:
    - For Shorts: Leads on Line 1 with a game-specific gamer question, then links directly to Parent Full Episode
      (with exact timestamp ?t=Xs if known) + Series Playlist + Quick Poll.
    - For Long-Form: Leads with a 1-line game-specific Micro-Question above the fold, bridges viewer to Next Episode (Part N+1)
      & Previous Episode (Part N-1), embeds real chapter timestamps, dynamic 4-option Episode Poll (A/B/C/D), and Subscribe CTA.
    - Strictly 0% occurrences of 'walkthrough'.
    """
    eff_ch = (channel_key or "main").strip().lower()
    try:
        from channel_router import get_channel_branding_info
        ch_branding = get_channel_branding_info(eff_ch)
    except Exception:
        ch_branding = {}
    ch_display_name = ch_branding.get("name") or "The Silent Game Archive"
    ch_subscribe_url = ch_branding.get("subscribe_url") or "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"

    clean_title = title.replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
    matched_game, pl_url = get_playlist_for_game(clean_title, description=description, channel_key=eff_ch)
    is_afk = "afk journey" in clean_title.lower()
    has_live_comms = "live comms" in clean_title.lower() or "live tactical commentary" in (description or "").lower()

    # 1. Shorts Conversion Comment + Question-First Hook + Timestamped Parent Episode Deep-Link + Quick Poll
    if "#shorts" in clean_title.lower() or "#short" in clean_title.lower():
        parent_line = ""
        if description:
            m_ep = re.search(
                r"(?:Watch (?:the )?Full (?:Uncut )?(?:Episode|Fight|Scene)|Full[^:\n]*?(?:episode|capture|recording|Part\s*\d+))[^:\n]*:\s*"
                r"(https://youtu\.be/[A-Za-z0-9_-]{11}(?:\?t=\d+s?)?|https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}(?:&t=\d+s?)?)",
                description,
                flags=re.IGNORECASE,
            )
            if not m_ep:
                # Fallback: any timestamped or single video URL in description that isn't a playlist/channel URL
                m_ep = re.search(
                    r"(https://youtu\.be/[A-Za-z0-9_-]{11}(?:\?t=\d+s?)?|https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}(?:&t=\d+s?)?)",
                    description,
                    flags=re.IGNORECASE,
                )
            if m_ep:
                parent_line = f"🎬 Watch the Full Uncut Episode: {m_ep.group(1)}\n"
        if not parent_line:
            try:
                sched_p = os.path.join(BASE_DIR, "shorts_schedule.json")
                if os.path.exists(sched_p):
                    with open(sched_p, "r") as sf:
                        s_items = json.load(sf).get("scheduled_shorts", [])
                    for si in s_items:
                        if si.get("video_id") == video_id and si.get("parent_video_id"):
                            p_vid = si["parent_video_id"]
                            p_ts = int(float(si.get("parent_timestamp_sec", 0) or 0))
                            ts_q = f"?t={p_ts}s" if p_ts > 10 else ""
                            parent_line = f"🎬 Watch the Full Uncut Episode (Part {si.get('part', '')}): https://youtu.be/{p_vid}{ts_q}\n"
                            break
            except Exception:
                pass
        short_q_hook = _build_short_question_hook(matched_game, clean_title)
        fps_badge = "120FPS" if is_afk else ("1440p 60FPS" if "1440p" in (description or "").lower() else "4K 60FPS")
        sub_mode_note = "live commentary & uncut gameplay" if has_live_comms else "strictly no commentary"
        return (
            f"{short_q_hook}\n\n"
            f"🔥 Want to see how this full episode plays out in {fps_badge}?\n"
            f"{parent_line}"
            f"📂 Full {matched_game} Playthrough Playlist: {pl_url}\n\n"
            f"📊 QUICK POLL — Drop a letter in the replies:\n"
            f"A) More Story & Action Highlights 🔥\n"
            f"B) Open-World Chaos & Dynamic Events ⚡\n"
            f"C) Full Uncut Playthrough Episodes 🎬\n\n"
            f"🔔 Subscribe to {ch_display_name} for daily {fps_badge} gameplay ({sub_mode_note}):\n"
            f"{ch_subscribe_url}"
        )

    # 2. Long-Form Episode Navigation, Above-the-Fold Micro-Question, Two-Way Bridge & Dynamic 4-Option Poll
    current_part = _extract_episode_part_num(clean_title)
    if current_part is None:
        part_match = re.search(r"part\s*(\d+)", clean_title, re.IGNORECASE)
        current_part = int(part_match.group(1)) if part_match else None
    next_part = current_part + 1 if current_part is not None else None
    prev_part = current_part - 1 if (current_part is not None and current_part > 1) else None

    subtitle = ""
    if ": " in clean_title and "part " in clean_title.lower().split(": ", 1)[0]:
        subtitle = clean_title.split(": ", 1)[1].split(" (")[0].split(" |")[0].strip()
    elif " - " in clean_title:
        rhs = clean_title.split(" - ", 1)[1]
        subtitle = rhs.split(" (Part")[0].split(" |")[0].strip()

    bridge_lines = []
    if next_video_url and next_part:
        bridge_lines.append(f"▶️ Next Episode (Part {next_part}): {next_video_url}")
    elif next_part:
        bridge_lines.append(f"▶️ Next Episode (Part {next_part}): Releasing soon on our daily schedule!")
    if prev_video_url and prev_part:
        bridge_lines.append(f"◀️ Previous Episode (Part {prev_part}): {prev_video_url}")
    bridge_lines.append(f"📂 Full Series Playlist: {pl_url}")

    # Extract real chapters from description or synthesize
    chapters_str = extract_chapters_from_text(description)
    if not chapters_str:
        try:
            from video_folder_watcher import synthesize_dynamic_chapters
            chs = synthesize_dynamic_chapters(1800, matched_game, current_part or 1)
            chapters_str = "\n".join(chs)
        except Exception:
            chapters_str = "00:00 - Esperia World & Opening Progression\n15:00 - Story Climax & Resolution"

    # Build dynamic 4-option episode poll & top Curiosity Loop micro-question (Strategy C)
    ch_list = [l.strip() for l in chapters_str.splitlines() if l.strip()]
    poll_block = ""
    top_question = _build_curiosity_loop_hook(matched_game, clean_title, subtitle, ch_list)
    try:
        from social_media_generator import build_dynamic_youtube_poll
        poll_data = build_dynamic_youtube_poll(matched_game, current_part or 1, subtitle=subtitle, chapters=ch_list)
        opts_lines = "\n".join(f"  {chr(65+i)}) {opt}" for i, opt in enumerate(poll_data.get("options", [])))
        poll_block = (
            f"📊 EPISODE POLL — {poll_data.get('question')}\n"
            f"Vote in the replies (A / B / C / D):\n"
            f"{opts_lines}"
        )
    except Exception:
        pass

    comment_sections = [
        top_question,
        f"🎬 {matched_game}" + (f" — Part {current_part}" if current_part else "") + " Series Navigation:\n" + "\n".join(bridge_lines)
    ]
    if poll_block:
        comment_sections.append(poll_block)
    comment_sections.append(f"📍 Quick Navigation & Chapter Timestamps:\n{chapters_str}")
    if has_live_comms:
        comment_sections.append(
            f"👍 If you enjoy high-intensity {'Native Mobile 120FPS' if is_afk else '4K 60FPS'} gameplay & live tactical callouts, leave a like to support the archive!\n"
            f"🔔 Subscribe for daily 4K releases: {ch_subscribe_url}"
        )
    else:
        comment_sections.append(
            f"👍 If you enjoy peaceful, ultra-high-fidelity {'Native Mobile 120FPS' if is_afk else '4K 60FPS'} gameplay with zero commentary, leave a like to support the archive!\n"
            f"🔔 Subscribe for daily silent releases: {ch_subscribe_url}"
        )

    return "\n\n".join(comment_sections)


def run_comment_check_non_main_channels(state):
    """Independently check & post pinned navigation comments for non-main channels ('mobile', 'ambience')."""
    try:
        from channel_router import load_channels_config, is_channel_ready_for_upload
    except Exception:
        return 0
    cfg_all = load_channels_config().get("channels", {})
    commented_ids = state.setdefault("commented_video_ids", [])
    added = 0
    for ch_key in ("mobile", "ambience"):
        ready, _reason = is_channel_ready_for_upload(ch_key)
        if not ready:
            continue
        ch_cfg = cfg_all.get(ch_key, {})
        expected_cid = str(ch_cfg.get("channel_id") or "").strip()
        token_rel = str(ch_cfg.get("token_file") or "").strip()
        if not expected_cid or not token_rel:
            continue
        token_path = token_rel if os.path.isabs(token_rel) else os.path.join(BASE_DIR, token_rel)
        if not os.path.exists(token_path):
            continue
        try:
            creds = Credentials.from_authorized_user_file(token_path)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(token_path, "w") as tf:
                    tf.write(creds.to_json())
            yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
            ch_resp = yt.channels().list(part="id,contentDetails", mine=True).execute()
            ch_items = ch_resp.get("items", [])
            if not ch_items:
                continue
            actual_cid = str(ch_items[0].get("id") or "").strip()
            if actual_cid != expected_cid:
                print(f"[AUTO COMMENT DAEMON] Token mismatch for {ch_key}: expected {expected_cid}, got {actual_cid}; skipping.")
                continue
            uploads_pl = ch_items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            if not uploads_pl:
                continue
            pl_resp = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=20).execute()
            vid_ids = [
                it.get("contentDetails", {}).get("videoId")
                for it in pl_resp.get("items", [])
                if it.get("contentDetails", {}).get("videoId") and it.get("contentDetails", {}).get("videoId") not in commented_ids
            ]
            if not vid_ids:
                continue
            v_resp = yt.videos().list(part="snippet,status", id=",".join(vid_ids[:20])).execute()
            for v in v_resp.get("items", []):
                vid_id = v.get("id")
                snip = v.get("snippet", {})
                status = v.get("status", {})
                if not vid_id or status.get("privacyStatus") != "public":
                    continue
                if str(snip.get("channelId") or "").strip() != expected_cid:
                    continue
                try:
                    ct_resp = yt.commentThreads().list(part="snippet", videoId=vid_id, maxResults=20).execute()
                    has_owner_comment = any(
                        str(it.get("snippet", {}).get("topLevelComment", {}).get("snippet", {}).get("authorChannelId", {}).get("value") or "").strip() == expected_cid
                        for it in ct_resp.get("items", [])
                    )
                    if has_owner_comment:
                        commented_ids.append(vid_id)
                        continue
                except Exception:
                    pass
                title = snip.get("title", "")
                desc = snip.get("description", "")
                comment_text = build_comment_text(title, vid_id, description=desc, channel_key=ch_key)
                comment_text = re.sub(r"\bwalk-?through\b|\bwalkthru\b", "Playthrough", comment_text, flags=re.IGNORECASE)
                yt.commentThreads().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "videoId": vid_id,
                            "topLevelComment": {"snippet": {"textOriginal": comment_text}},
                        }
                    },
                ).execute()
                commented_ids.append(vid_id)
                added += 1
                print(f"[AUTO COMMENT DAEMON] [{ch_key}] Posted pinned navigation comment on {vid_id}: {title[:60]}")
        except Exception as ch_err:
            print(f"[AUTO COMMENT DAEMON] [{ch_key}] Check note: {ch_err}")
    return added


def run_comment_check():
    clients = get_authenticated_clients()
    if not clients:
        print("[AUTO COMMENT DAEMON] No valid authenticated YouTube clients available.")
        return

    state = load_state()
    commented_ids = state.get("commented_video_ids", {})

    print(f"\n[AUTO COMMENT DAEMON] Checking public videos on The Silent Game Archive...")

    working_yt = None
    working_token = None
    items = None

    for name, yt in clients:
        try:
            ch = yt.channels().list(mine=True, part="contentDetails").execute()
            uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
            res = yt.playlistItems().list(part="snippet,status", playlistId=uploads_id, maxResults=50).execute()
            items = res.get("items", [])
            working_yt = yt
            working_token = name
            print(f"[AUTO COMMENT DAEMON] Successfully connected via {name}. Fetched {len(items)} uploads.")
            break
        except Exception as e:
            print(f"[AUTO COMMENT DAEMON] {name} fetch failed: {e}")
            continue

    if not working_yt or items is None:
        print("[AUTO COMMENT DAEMON] All tokens currently quota-exceeded. Will retry next scheduled cycle.")
        return

    def execute_with_fallback(call_fn):
        nonlocal working_yt, working_token
        try:
            return call_fn(working_yt)
        except Exception as err:
            if "quotaExceeded" in str(err):
                print(f"[AUTO COMMENT DAEMON] Quota exceeded on {working_token}, failing over...")
                for alt_name, alt_yt in clients:
                    if alt_name != working_token:
                        try:
                            res = call_fn(alt_yt)
                            working_yt = alt_yt
                            working_token = alt_name
                            print(f"[AUTO COMMENT DAEMON] Successfully failed over to {working_token}!")
                            return res
                        except Exception as alt_err:
                            print(f"[AUTO COMMENT DAEMON] Alt token {alt_name} failed: {alt_err}")
                raise err
            raise err

    from quota_ledger import QuotaLedger
    ledger = QuotaLedger()

    newly_commented = 0
    for it in items:
        vid = it["snippet"]["resourceId"]["videoId"]
        title = it["snippet"]["title"]
        status = it.get("status", {}).get("privacyStatus", "")
        
        # Only process PUBLIC videos
        if status != "public":
            continue

        # Skip if already verified up to date with v2 retention bridge
        c_entry = commented_ids.get(vid, {})
        if isinstance(c_entry, dict) and c_entry.get("upgraded_v2"):
            continue

        # Extract description & resolve next/previous episode URLs
        desc = it.get("snippet", {}).get("description", "")
        next_vid_url = None
        prev_vid_url = None
        part_m = re.search(r"part\s*(\d+)", title, re.IGNORECASE)
        if part_m:
            cur_p = int(part_m.group(1))
            target_next = cur_p + 1
            target_prev = cur_p - 1
            for other_it in items:
                other_t = other_it.get("snippet", {}).get("title", "")
                if get_playlist_for_game(other_t)[0] != get_playlist_for_game(title)[0]:
                    continue
                other_id = other_it.get("snippet", {}).get("resourceId", {}).get("videoId")
                if not other_id:
                    continue
                if re.search(rf"\bpart\s*{target_next}\b", other_t, re.I):
                    next_vid_url = f"https://www.youtube.com/watch?v={other_id}"
                elif target_prev >= 1 and re.search(rf"\bpart\s*{target_prev}\b", other_t, re.I):
                    prev_vid_url = f"https://www.youtube.com/watch?v={other_id}"

        # Build high-retention bridge + poll comment text
        comment_text = build_comment_text(title, vid, description=desc, next_video_url=next_vid_url, prev_video_url=prev_vid_url)

        # Verify whether a comment already exists on the video
        has_archive_comment = False
        archive_comment_id = None
        archive_comment_text = ""
        try:
            c_res = execute_with_fallback(lambda yt: yt.commentThreads().list(part="snippet", videoId=vid, maxResults=5).execute())
            ledger.record_usage(working_token, "list")
            for c_item in c_res.get("items", []):
                top_c = c_item["snippet"]["topLevelComment"]
                author = top_c["snippet"].get("authorDisplayName", "")
                if "silent" in author.lower() or "archive" in author.lower():
                    has_archive_comment = True
                    archive_comment_id = top_c["id"]
                    archive_comment_text = top_c["snippet"].get("textOriginal", "")
                    break
        except Exception as c_err:
            if "quotaExceeded" in str(c_err):
                print("[AUTO COMMENT DAEMON] YouTube API quota exceeded across all tokens. Pausing run.")
                break
            if "commentsDisabled" in str(c_err):
                print(f"Video {vid} has comments disabled. Skipping.")
                commented_ids[vid] = {"status": "comments_disabled", "upgraded_v2": True, "timestamp": datetime.now(timezone.utc).isoformat()}
                continue
            pass

        if has_archive_comment:
            is_generic = "Episode Start & Introduction" in archive_comment_text or "Main Objective Progression" in archive_comment_text
            missing_next = (next_vid_url is not None) and ("Next Episode" not in archive_comment_text)
            missing_playlist = "playlist?list=" not in archive_comment_text

            if not (is_generic or missing_next or missing_playlist):
                print(f"Video {vid} ({title[:30]}...) already has an up-to-date retention comment.")
                commented_ids[vid] = {
                    "comment_id": archive_comment_id,
                    "title": title,
                    "upgraded_v2": True,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
                continue

            # In-place upgrade of outdated generic comment
            print(f"🔄 Upgrading outdated comment on '{title[:40]}' ({vid})...")
            try:
                body = {
                    "id": archive_comment_id,
                    "snippet": {
                        "textOriginal": comment_text
                    }
                }
                execute_with_fallback(lambda yt: yt.comments().update(part="snippet", body=body).execute())
                ledger.record_usage(working_token, "update_comment")
                print(f"✅ SUCCESS: In-place upgraded comment on {vid}! ID: {archive_comment_id}")
                commented_ids[vid] = {
                    "comment_id": archive_comment_id,
                    "title": title,
                    "upgraded_v2": True,
                    "upgraded_at": datetime.now(timezone.utc).isoformat()
                }
                newly_commented += 1
                time.sleep(1.2)
                continue
            except Exception as u_err:
                print(f"⚠️ Could not upgrade comment on {vid}: {u_err}")
                if "quotaExceeded" in str(u_err):
                    print("[AUTO COMMENT DAEMON] Quota exceeded across all tokens. Pausing.")
                    break
                continue

        # Post new comment if none exists
        print(f"➕ Posting navigation comment on '{title[:40]}' ({vid})...")
        try:
            body = {
                "snippet": {
                    "videoId": vid,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": comment_text
                        }
                    }
                }
            }
            c_post = execute_with_fallback(lambda yt: yt.commentThreads().insert(part="snippet", body=body).execute())
            ledger.record_usage(working_token, "add_comment")
            cid = c_post.get("id")
            print(f"✅ SUCCESS: Comment posted on {vid}! ID: {cid}")
            commented_ids[vid] = {
                "comment_id": cid,
                "title": title,
                "upgraded_v2": True,
                "posted_at": datetime.now(timezone.utc).isoformat()
            }
            newly_commented += 1
            time.sleep(1.2)
        except Exception as p_err:
            print(f"⚠️ Could not post comment on {vid}: {p_err}")
            if "quotaExceeded" in str(p_err):
                print("[AUTO COMMENT DAEMON] Quota exceeded across all tokens during post. Pausing.")
                break

    # 3. Dynamic Description Back-Patcher ("Binge Funnel" on Part N-1 when Part N is live)
    try:
        backpatch_previous_episode_descriptions(items, execute_with_fallback, state, ledger, working_token)
    except Exception as bp_err:
        print(f"[AUTO COMMENT DAEMON] Description backpatch note: {bp_err}")

    # 4. Automated Viewer Comment & Poll Reply Bot
    try:
        auto_reply_to_viewer_comments(
            items[:12],
            execute_with_fallback,
            state,
            ledger,
            working_token,
            working_token_getter=lambda: working_token,
        )
    except Exception as vr_err:
        print(f"[AUTO COMMENT DAEMON] Viewer reply bot note: {vr_err}")

    state["commented_video_ids"] = commented_ids
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    newly_commented += run_comment_check_non_main_channels(state)
    save_state(state)
    print(f"[AUTO COMMENT DAEMON] Run complete. Newly commented/upgraded videos: {newly_commented}\n")


def _extract_episode_part_num(title: str):
    """
    Extracts Part number across both `Game - Part 14: Subtitle` and
    `Game - Subtitle (Part 14)` title conventions while skipping Shorts,
    Full Movies, and Ambiance Archives.
    """
    t = str(title or "")
    low = t.lower()
    if any(k in low for k in ("#shorts", "#short", "full movie", "ambience", "ambiance")):
        return None
    m_paren = re.search(r"\(\s*Part\s*(\d+)\s*\)", t, re.IGNORECASE)
    if m_paren:
        return int(m_paren.group(1))
    m_std = re.search(r"\bPart\s*(\d+)\b", t, re.IGNORECASE)
    if m_std:
        return int(m_std.group(1))
    return None


def backpatch_previous_episode_descriptions(items, execute_with_fallback, state, ledger, working_token, max_updates=4):
    """
    When Part N is public, automatically back-patches the description of Part N-1
    to include a direct '▶️ NEXT EPISODE (Part N)' link at the top of the description
    and syncs `endscreen_blueprints.json` (`next_video_id`) for Binge-Loop consistency.
    """
    backpatched = state.setdefault("backpatched_descriptions", {})
    updates_done = 0

    for it in items:
        if updates_done >= max_updates:
            break
        if it.get("status", {}).get("privacyStatus") != "public":
            continue
        vid = it["snippet"]["resourceId"]["videoId"]
        if backpatched.get(vid):
            continue
        title = it["snippet"].get("title", "")
        cur_p = _extract_episode_part_num(title)
        if cur_p is None:
            continue
        target_next = cur_p + 1
        matched_game, pl_url = get_playlist_for_game(title)
        matched_norm = re.sub(r"[^a-z0-9]", "", matched_game.lower())

        next_vid_id = None
        for other_it in items:
            if other_it.get("status", {}).get("privacyStatus") != "public":
                continue
            other_t = other_it.get("snippet", {}).get("title", "")
            other_p = _extract_episode_part_num(other_t)
            if other_p != target_next:
                continue
            other_game_norm = re.sub(r"[^a-z0-9]", "", get_playlist_for_game(other_t)[0].lower())
            if other_game_norm != matched_norm:
                continue
            next_vid_id = other_it["snippet"]["resourceId"]["videoId"]
            break

        if not next_vid_id:
            continue

        try:
            from endscreen_manager import update_blueprint_next_video
            update_blueprint_next_video(vid, next_vid_id)
        except Exception:
            pass

        if hasattr(ledger, "can_afford") and not ledger.can_afford(working_token, "update"):
            continue

        # Fetch full snippet for `vid` and inject Binge Funnel if not present
        v_res = execute_with_fallback(lambda yt: yt.videos().list(part="snippet", id=vid).execute())
        v_items = v_res.get("items", [])
        if not v_items:
            continue
        snip = v_items[0]["snippet"]
        desc = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("description", ""))
        next_url = f"https://youtu.be/{next_vid_id}"

        if next_vid_id in desc or "▶️ NEXT EPISODE" in desc:
            backpatched[vid] = {"next_video_id": next_vid_id, "updated_at": datetime.now(timezone.utc).isoformat()}
            continue

        funnel_header = (
            f"▶️ NEXT EPISODE (Part {target_next}): {next_url}\n"
            f"📂 FULL {matched_game.upper()} PLAYLIST: {pl_url}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        )
        new_desc = (funnel_header + desc)[:4900]
        snip["title"] = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("title", ""))[:100]
        snip["description"] = new_desc
        execute_with_fallback(lambda yt: yt.videos().update(part="snippet", body={"id": vid, "snippet": snip}).execute())
        ledger.record_usage(working_token, "update")
        backpatched[vid] = {"next_video_id": next_vid_id, "updated_at": datetime.now(timezone.utc).isoformat()}
        updates_done += 1
        print(f"🔗 [BINGE FUNNEL] Back-patched Part {cur_p} ({vid}) description with Next Episode Part {target_next} ({next_url})!")


_UNSAFE_COMMENT_PATTERNS = (
    r"https?://",
    r"\b(?:bit\.ly|t\.me|tinyurl\.com|wa\.me|whatsapp|telegram)\b",
    r"\b(?:crypto|forex|binary\s*options|sub4sub|check\s+my\s+channel)\b",
    r"\b(?:kill\s*yourself|kys)\b",
)

_BRAND_UNSAFE_REPLY_WORDS = (
    "walkthrough",
    "walk-through",
    "walkthru",
    "subscribe to me",
    "check out my channel",
)


def _get_gemini_api_key():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key.strip()
    env_path = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r") as ef:
                for line in ef:
                    line = line.strip()
                    if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return None


def _is_comment_brand_safe(text: str) -> bool:
    low = (text or "").lower()
    return not any(re.search(pat, low, re.IGNORECASE) for pat in _UNSAFE_COMMENT_PATTERNS)


def _detect_video_live_comms(vid: str, title: str, description: str) -> bool:
    combined = f"{title or ''}\n{description or ''}".lower()
    if any(k in combined for k in ("live comms", "live commentary", "with commentary")):
        return True
    if os.path.exists(QUEUE_DIR):
        for pf in glob.glob(os.path.join(QUEUE_DIR, "package_*.json")):
            try:
                with open(pf, "r") as f:
                    d = json.load(f)
                if (d.get("youtube_video_id") or d.get("video_id")) == vid:
                    if d.get("has_live_commentary"):
                        return True
                    t_low = str(d.get("title", "")).lower()
                    if "live comms" in t_low or "live commentary" in t_low:
                        return True
                    return False
            except Exception:
                continue
    return False


def _sanitize_reply_text(text: str, pl_url: str, has_live_comms: bool) -> str:
    clean = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", str(text or "")).strip()
    clean = re.sub(r"\s+", " ", clean)
    if has_live_comms:
        clean = re.sub(r"(?i)\bno[- ]commentary\b", "Live Comms", clean)
    if pl_url and pl_url not in clean:
        clean = f"{clean} — full playlist: {pl_url}"
    return clean[:450]


def _log_viewer_comment_inbox(entry: dict) -> bool:
    """Appends a newly detected viewer comment/poll reply to `logs/viewer_comments_inbox.json` (max 200 entries). Returns True if newly added."""
    cid = str((entry or {}).get("comment_id") or "").strip()
    if not cid:
        return False
    inbox_path = os.path.join(BASE_DIR, "logs", "viewer_comments_inbox.json")
    os.makedirs(os.path.dirname(inbox_path), exist_ok=True)
    items = []
    if os.path.exists(inbox_path):
        try:
            with open(inbox_path, "r", encoding="utf-8") as rf:
                loaded = json.load(rf)
                if isinstance(loaded, list):
                    items = loaded
                elif isinstance(loaded, dict):
                    items = list(loaded.get("comments") or [])
        except Exception:
            items = []
    if any(str((it or {}).get("comment_id") or "") == cid for it in items):
        return False
    items.insert(0, entry)
    items = items[:200]
    try:
        tmp_p = f"{inbox_path}.tmp.{os.getpid()}"
        with open(tmp_p, "w", encoding="utf-8") as wf:
            json.dump({"updated_at": datetime.now(timezone.utc).isoformat(), "comments": items}, wf, indent=2)
        os.replace(tmp_p, inbox_path)
    except Exception:
        return False
    return True


def _notify_viewer_comment(author_name: str, comment_text: str, video_title: str) -> None:
    """Sends a non-blocking macOS notification and optional mobile push alert when a new viewer comment arrives."""
    a_clean = str(author_name or "Viewer").replace('"', '\\"').replace("'", "")[:30]
    c_clean = re.sub(r"\s+", " ", str(comment_text or "")).replace('"', '\\"').replace("'", "")[:80]
    t_clean = str(video_title or "").replace('"', '\\"').replace("'", "")[:40]
    try:
        import subprocess
        script = f'display notification "{a_clean}: {c_clean}" with title "New Viewer Comment" subtitle "{t_clean}" sound name "Glass"'
        subprocess.run(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=5)
    except Exception:
        pass
    try:
        from video_folder_watcher import send_remote_push_alert
        send_remote_push_alert(
            f"New Comment ({t_clean})",
            f"{a_clean}: {c_clean}",
            priority="default",
            tags="speech_balloon",
        )
    except Exception:
        pass


def _generate_contextual_viewer_reply(
    matched_game: str,
    title: str,
    pl_url: str,
    author_name: str,
    comment_text: str,
    is_poll_vote: bool,
    has_live_comms: bool,
    mention_handle: str = "",
) -> str:
    global _GEMINI_REPLY_COOLDOWN_UNTIL
    prefix = f"@{mention_handle} " if mention_handle else ""

    if is_poll_vote:
        fallback = (
            f"{prefix}Appreciate your vote in the episode poll! 🎮🔥 "
            f"More {matched_game} bosses & runs are on the way — full playlist: {pl_url}"
        )
    elif has_live_comms:
        fallback = (
            f"{prefix}Thanks for watching The Silent Game Archive! 🎙️🎮 "
            f"Glad you caught the {matched_game} Live Comms episode — full series playlist: {pl_url}"
        )
    else:
        fallback = (
            f"{prefix}Thanks for watching The Silent Game Archive! 🎮 "
            f"Enjoy the pure no-commentary experience — full {matched_game} series playlist: {pl_url}"
        )

    api_key = _get_gemini_api_key()
    now_ts = time.time()
    if not api_key or now_ts < _GEMINI_REPLY_COOLDOWN_UNTIL or len((comment_text or "").strip()) < 3:
        return fallback

    style_note = (
        "This episode HAS live creator voice commentary (Live Comms). Never call it no-commentary."
        if has_live_comms
        else "This episode is pure No Commentary 4K/120FPS archival gameplay."
    )
    prompt = (
        f"You run the YouTube channel 'The Silent Game Archive'. Write ONE concise, warm, authentic reply "
        f"(max 2 sentences, under 220 characters before URL) to viewer '{author_name}' who commented on "
        f"'{title}' ({matched_game}).\n"
        f"Context: {style_note}\n"
        f"Viewer comment: \"{comment_text[:300]}\"\n"
        f"Strict Rules:\n"
        f"- NEVER use the word 'walkthrough' or any variant.\n"
        f"- Do NOT include any URLs (we append the playlist link).\n"
        f"- Do NOT claim no-commentary if Live Comms is active.\n"
        f"- Return ONLY the plain reply text."
    )
    try:
        from gemini_cost_guard import GeminiBudgetExceeded, guarded_rest_generate_content
        data = guarded_rest_generate_content(
            api_key,
            "gemini-3.5-flash-lite",
            {"contents": [{"parts": [{"text": prompt}]}]},
            task="youtube_reply",
            thinking_budget=0,
            max_output_tokens=120,
            timeout=10,
        )
        cand = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
            .strip('"')
        )
        low_cand = cand.lower()
        if (
            cand
            and not any(bad in low_cand for bad in _BRAND_UNSAFE_REPLY_WORDS)
            and not re.search(r"https?://", low_cand)
        ):
            composed = f"{prefix}{cand} — full series playlist: {pl_url}"
            return _sanitize_reply_text(composed, pl_url, has_live_comms)
    except GeminiBudgetExceeded:
        return fallback
    except Exception as exc:
        if getattr(exc, "code", None) == 429 or "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
            _GEMINI_REPLY_COOLDOWN_UNTIL = time.time() + 1800
            return fallback
    return fallback


def auto_reply_to_viewer_comments(
    items,
    execute_with_fallback,
    state,
    ledger,
    working_token,
    max_replies=2,
    working_token_getter=None,
):
    """
    Scans recent public videos for viewer comments or poll votes (A/B/C/D) and posts
    an authentic, contextual reply with brand-safety filtering and QuotaLedger tracking.
    """
    replied_map = state.setdefault("replied_viewer_comments", {})
    replies_sent = 0

    def _active_token():
        if working_token_getter:
            try:
                return working_token_getter() or working_token
            except Exception:
                pass
        return working_token

    for it in items:
        if replies_sent >= max_replies:
            break
        if it.get("status", {}).get("privacyStatus") != "public":
            continue
        vid = it["snippet"]["resourceId"]["videoId"]
        title = it["snippet"].get("title", "")
        description = it["snippet"].get("description", "")
        matched_game, pl_url = get_playlist_for_game(title, description)
        has_live_comms = _detect_video_live_comms(vid, title, description)

        try:
            c_res = execute_with_fallback(
                lambda yt: yt.commentThreads().list(part="snippet,replies", videoId=vid, maxResults=10).execute()
            )
            ledger.record_usage(_active_token(), "list")
        except Exception:
            continue

        for thread in c_res.get("items", []):
            if replies_sent >= max_replies:
                break
            top_c = thread["snippet"]["topLevelComment"]
            cid = top_c["id"]
            if cid in replied_map:
                continue
            author_name = top_c["snippet"].get("authorDisplayName", "")
            author_ch = top_c["snippet"].get("authorChannelId", {}).get("value", "")

            # Skip our own pinned channel comment (unless checking viewer replies inside it)
            if author_ch == SILENT_ARCHIVE_CHANNEL_ID or "silent" in author_name.lower() or "archive" in author_name.lower():
                existing_replies = thread.get("replies", {}).get("comments", [])
                viewer_poll_reply = None
                already_answered_by_us = False
                for rep in existing_replies:
                    r_ch = rep.get("snippet", {}).get("authorChannelId", {}).get("value", "")
                    r_id = rep.get("id", "")
                    if r_ch == SILENT_ARCHIVE_CHANNEL_ID:
                        already_answered_by_us = True
                    elif r_id not in replied_map:
                        viewer_poll_reply = rep
                if viewer_poll_reply and not already_answered_by_us:
                    r_id = viewer_poll_reply["id"]
                    r_author = viewer_poll_reply["snippet"].get("authorDisplayName", "Viewer")
                    r_text = viewer_poll_reply["snippet"].get("textOriginal", "").strip()
                    if not _is_comment_brand_safe(r_text):
                        replied_map[r_id] = {"video_id": vid, "skipped_unsafe": True, "checked_at": datetime.now(timezone.utc).isoformat()}
                        continue
                    is_r_poll = bool(re.match(r"^[A-Da-d][\)\.\s!]*$", r_text) or re.search(r"\boption\s*[A-Da-d]\b", r_text, re.I))
                    reply_text = _generate_contextual_viewer_reply(
                        matched_game, title, pl_url, r_author, r_text, is_r_poll or True, has_live_comms, mention_handle=r_author
                    )
                    replied_ok = False
                    try:
                        execute_with_fallback(
                            lambda yt: yt.comments().insert(
                                part="snippet",
                                body={"snippet": {"parentId": cid, "textOriginal": reply_text}}
                            ).execute()
                        )
                        ledger.record_usage(_active_token(), "add_comment")
                        replied_map[r_id] = {"video_id": vid, "replied_at": datetime.now(timezone.utc).isoformat()}
                        replies_sent += 1
                        replied_ok = True
                        print(f"💬 [POLL REPLY BOT] Replied to viewer poll vote by {r_author} on {vid}!")
                    except Exception:
                        pass
                    if _log_viewer_comment_inbox({
                        "comment_id": r_id,
                        "video_id": vid,
                        "video_title": title,
                        "author": r_author,
                        "text": r_text,
                        "is_poll_vote": True,
                        "replied": replied_ok,
                        "reply_text": reply_text if replied_ok else "",
                        "detected_at": datetime.now(timezone.utc).isoformat(),
                    }):
                        _notify_viewer_comment(r_author, r_text, title)
                continue

            # Top-level viewer comment
            text_orig = top_c["snippet"].get("textOriginal", "").strip()
            if not _is_comment_brand_safe(text_orig):
                replied_map[cid] = {"video_id": vid, "skipped_unsafe": True, "checked_at": datetime.now(timezone.utc).isoformat()}
                _log_viewer_comment_inbox({
                    "comment_id": cid,
                    "video_id": vid,
                    "video_title": title,
                    "author": author_name,
                    "text": text_orig,
                    "is_poll_vote": False,
                    "replied": False,
                    "reply_text": "[skipped_unsafe]",
                    "detected_at": datetime.now(timezone.utc).isoformat(),
                })
                continue

            is_poll_vote = bool(re.match(r"^[A-Da-d][\)\.\s!]*$", text_orig) or re.search(r"\boption\s*[A-Da-d]\b", text_orig, re.I))
            reply_text = _generate_contextual_viewer_reply(
                matched_game, title, pl_url, author_name, text_orig, is_poll_vote, has_live_comms
            )

            replied_ok = False
            try:
                execute_with_fallback(
                    lambda yt: yt.comments().insert(
                        part="snippet",
                        body={"snippet": {"parentId": cid, "textOriginal": reply_text}}
                    ).execute()
                )
                ledger.record_usage(_active_token(), "add_comment")
                replied_map[cid] = {"video_id": vid, "replied_at": datetime.now(timezone.utc).isoformat()}
                replies_sent += 1
                replied_ok = True
                print(f"💬 [VIEWER REPLY BOT] Replied to viewer comment by {author_name} on '{title[:35]}' ({vid})!")
            except Exception as r_err:
                print(f"[VIEWER REPLY NOTE] {r_err}")
            if _log_viewer_comment_inbox({
                "comment_id": cid,
                "video_id": vid,
                "video_title": title,
                "author": author_name,
                "text": text_orig,
                "is_poll_vote": is_poll_vote,
                "replied": replied_ok,
                "reply_text": reply_text if replied_ok else "",
                "detected_at": datetime.now(timezone.utc).isoformat(),
            }):
                _notify_viewer_comment(author_name, text_orig, title)


if __name__ == "__main__":
    run_comment_check()

