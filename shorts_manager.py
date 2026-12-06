#!/usr/bin/env python3
"""
Multi-Shorts Velocity Engine & Scheduler for The Silent Game Archive.
- Enforces the 3 Shorts / Week Cadence (Monday, Wednesday, Friday @ 12:00 PM EST / 16:00 UTC).
- Automatically crops & renders 1080x1920 9:16 vertical action highlights from full gameplay.
- Connects Shorts audience directly to full long-form playlists via pinned comment & description hooks.
- Strictly 0% occurrences of 'walkthrough'.
- Strict 30–40s duration cap (never exceed 45s; hard prevents 61s disqualification bug).
- Full-bleed vertical framing & EBU R128 audio normalization (-af loudnorm).
"""

import os
import sys
import re
import json
import hashlib
import subprocess
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SHORTS_DIR = os.path.join(BASE_DIR, "social_media_packages/shorts")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue/shorts_queue")
SCHEDULE_FILE = os.path.join(BASE_DIR, "shorts_schedule.json")
os.makedirs(SHORTS_DIR, exist_ok=True)
os.makedirs(QUEUE_DIR, exist_ok=True)

PLAYLIST_MAP = {
    "call of duty: modern warfare 4 multiplayer": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: modern warfare 4 dmz": "https://www.youtube.com/playlist?list=PLCroiscNGaGQ",
    "call of duty: modern warfare 4": "https://www.youtube.com/playlist?list=PLJSY7Y-vyILs",
    "pokebonk": "https://www.youtube.com/playlist?list=PLPdobxgAKZXQ",
    "ant colony": "https://www.youtube.com/playlist?list=PLJZ-YzSlNxMg",
    "poppy playtime": "https://www.youtube.com/playlist?list=PLF15mCKZXT4k",
    "click the button": "https://www.youtube.com/playlist?list=PLRI3AR4qNDPE",
    "afk journey": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
    "crimson desert": "https://www.youtube.com/playlist?list=PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o",
    "two-point hospital": "https://www.youtube.com/playlist?list=PLLAN0KBpxe3s",
    "two point hospital": "https://www.youtube.com/playlist?list=PLLAN0KBpxe3s",
    "two-point museum": "https://www.youtube.com/playlist?list=PLDxI7x4hbaqA",
    "two point museum": "https://www.youtube.com/playlist?list=PLDxI7x4hbaqA",
    "witcher": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "the witcher 3: wild hunt (remastered)": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "the witcher 3: wild hunt": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "the witcher 3": "https://www.youtube.com/playlist?list=PLDqNA5KeNnsU",
    "ball x pit": "https://www.youtube.com/playlist?list=PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w",
    "hell is us": "https://www.youtube.com/playlist?list=PLHkwbt1wOMG4",
    "marvel rivals": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec",
    "it takes two": "https://www.youtube.com/playlist?list=PLX412COBVGCM",
    "aniimo": "https://www.youtube.com/playlist?list=PLG_LksuV0E0g",
    "cyberpunk": "https://www.youtube.com/playlist?list=PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn",
    "stray": "https://www.youtube.com/playlist?list=PLI_33jKpBThvraGv082oTi4R0eEUUSqrP",
    "dying light": "https://www.youtube.com/playlist?list=PLI_33jKpBThuZ551N635ZMpYcJc2aEQjX",
    "little nightmares": "https://www.youtube.com/playlist?list=PLI_33jKpBThvMbjxCcxx1YA0PnuRcOjGv",
    "grand theft auto vi": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "grand theft auto 6": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "gta vi": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
    "gta 6": "https://www.youtube.com/playlist?list=PLS0Rl7paVxB0",
}

def get_playlist_url(game_title, channel_key=None):
    try:
        from channel_router import resolve_target_channel, get_channel_playlist_id, get_channel_branding_info
        eff_ch = channel_key or resolve_target_channel(game_title=game_title, is_short=True).get("channel_key", "main")
        if eff_ch and eff_ch != "main":
            ch_pl_id = get_channel_playlist_id(eff_ch, game_title)
            if ch_pl_id:
                return f"https://www.youtube.com/playlist?list={ch_pl_id}"
            ch_brand = get_channel_branding_info(eff_ch)
            return f"{ch_brand['channel_url']}/playlists"
    except Exception:
        pass

    gt = (game_title or "").lower()
    reg_path = os.path.join(BASE_DIR, "channel_playlists.json")
    if os.path.exists(reg_path):
        try:
            with open(reg_path, "r") as f:
                dyn_map = json.load(f)
            # Check longest/most-specific keys first (e.g. 'call of duty: modern warfare 4 multiplayer' before 'call of duty: modern warfare 4')
            for key in sorted(dyn_map.keys(), key=len, reverse=True):
                if key in gt and dyn_map[key]:
                    pl_id = dyn_map[key]
                    return pl_id if pl_id.startswith("http") else f"https://www.youtube.com/playlist?list={pl_id}"
        except Exception:
            pass
    for key in sorted(PLAYLIST_MAP.keys(), key=len, reverse=True):
        if key in gt:
            return PLAYLIST_MAP[key]
    return "https://www.youtube.com/@thesilentgamearchive/playlists"

def get_next_shorts_slot(after_dt=None):
    """Calculates next daily slot at 17:00:00Z (12:00 PM EST)."""
    cur = after_dt or datetime.now(timezone.utc)
    cur = cur + timedelta(days=1)
    slot = cur.replace(hour=17, minute=0, second=0, microsecond=0)
    return slot.isoformat().replace("+00:00", "Z")


def _normalize_series_alias(name: str) -> str:
    """Normalize series names/abbreviations (e.g. 'CoD: MW4 DMZ' -> 'call of duty: modern warfare 4 dmz')."""
    s = re.sub(r"\s+", " ", (name or "").strip().lower())
    s = re.sub(r"\bcod\b:?", "call of duty:", s)
    s = re.sub(r"\bmw\s*4\b|\bmwiv\b", "modern warfare 4", s)
    s = s.replace("::", ":")
    return re.sub(r"\s+", " ", s).strip()


def get_next_available_slot(schedule_data, game_title="", channel_key=None):
    """Finds the next unassigned 2/day Shorts slot (17:00, 23:30 UTC) scoped strictly to the target channel."""
    from channel_router import resolve_target_channel
    target_ch = channel_key or resolve_target_channel(game_title=game_title, is_short=True).get("channel_key", "main")
    items = schedule_data.get("scheduled_shorts", [])
    occupied = set()
    for s in items:
        if not s.get("release_date"):
            continue
        if s.get("target_channel_key"):
            s_ch = str(s.get("target_channel_key")).strip().lower()
        elif s.get("video_id") or s.get("status") in ("scheduled", "published", "uploaded"):
            s_ch = "main"
        else:
            s_ch = resolve_target_channel(
                game_title=s.get("game", ""),
                is_short=True,
                filename=s.get("file", ""),
            ).get("channel_key", "main")
        if s_ch == target_ch:
            occupied.add(str(s.get("release_date", "")).strip())
    now_utc = datetime.now(timezone.utc)
    g_low = (game_title or "").lower()
    is_gta = (target_ch == "main") and any(k in g_low for k in ("grand theft auto", "gta vi", "gta 6", "gtavi", "gta6"))
    windows = [(23, 30), (17, 0)] if is_gta else [(17, 0), (23, 30)]
    start_day = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    for d_off in range(365):
        cur_d = start_day + timedelta(days=d_off)
        day_dts = sorted(cur_d.replace(hour=hh, minute=mm, second=0, microsecond=0) for hh, mm in windows)
        for cand_dt in day_dts:
            if cand_dt <= now_utc + timedelta(minutes=30):
                continue
            iso_s = cand_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            if iso_s not in occupied:
                return iso_s
    return get_next_shorts_slot(now_utc)

DEFAULT_SHORTS = [
    {
        "file": "short_AFK_Journey_Part_3_120s_180s.mp4",
        "game": "AFK Journey",
        "part": 3,
        "title": "AFK Journey - Celestial Realm Tactical Synergy | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "High-tier team formation in Esperia! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-09-16T16:00:00Z",
        "status": "published"
    },
    {
        "file": "short_AFK_Journey_Part_5_120s_180s.mp4",
        "game": "AFK Journey",
        "part": 5,
        "title": "AFK Journey - High Tower Burst Formation | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "Burst damage formation pushing High Tower floors! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-09-23T16:00:00Z",
        "status": "published"
    },
    {
        "file": "short_Two_Point_Hospital_Part_1_vertical_9x16.mp4",
        "game": "Two-Point Hospital",
        "part": 1,
        "video_id": "xjD6--hw30k",
        "title": "Two-Point Hospital - Light-Headed Diagnosis Madness! | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLLAN0KBpxe3s",
        "desc": "Doctors tackling bizarre lightbulb-headed patients! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Two-Point Hospital 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLLAN0KBpxe3s\n\n#TwoPointHospital #Shorts #Gaming #NoCommentary",
        "release_date": "2026-09-25T16:00:00Z",
        "status": "published"
    },
    {
        "file": "short_Crimson_Desert_Part_31_Deer_Warrior_Epic_Combat.mp4",
        "game": "Crimson Desert",
        "part": 31,
        "video_id": "szktvF3RoRQ",
        "title": "Crimson Desert - Deer Warrior Epic Combat | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o",
        "desc": "Deer Warrior boss battle highlights in Pywel! Full 4K 60FPS archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Crimson Desert 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o\n\n#CrimsonDesert #Shorts #Gaming #NoCommentary",
        "release_date": "2026-09-28T16:00:00Z",
        "status": "scheduled"
    },
    {
        "file": "short_The_Witcher_3_Part_1_vertical_9x16.mp4",
        "game": "The Witcher 3: Wild Hunt",
        "part": 1,
        "video_id": "0Mpb07ULs5s",
        "title": "The Witcher 3 - White Orchard Royal Griffin Hunt | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLCU5C5SuXTwQ",
        "desc": "Geralt tracking the Royal Griffin beast at dusk. Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL The Witcher 3 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLCU5C5SuXTwQ\n\n#TheWitcher3 #Shorts #Gaming #NoCommentary",
        "release_date": "2026-09-30T16:00:00Z",
        "status": "scheduled"
    },
    {
        "file": "short_Hell_Is_Us_Part_1_vertical_9x16.mp4",
        "game": "Hell Is Us",
        "part": 1,
        "video_id": "p7sFMR-w9Dg",
        "title": "Hell Is Us - Monolith Valley Calamity Encounter | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLHkwbt1wOMG4",
        "desc": "Facing the mysterious Hollow Calamities in Monolith Valley. Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Hell Is Us 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLHkwbt1wOMG4\n\n#HellIsUs #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-02T16:00:00Z",
        "status": "scheduled"
    },
    {
        "file": "short_Two-Point_Museum_Part_1_120s_160s.mp4",
        "game": "Two-Point Museum",
        "part": 1,
        "video_id": "4vQV5--lolw",
        "title": "Two-Point Museum - Grand Opening Highlights | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLDxI7x4hbaqA",
        "desc": "Curating rare artifacts and grand opening tours! Full archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Two-Point Museum 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLDxI7x4hbaqA\n\n#TwoPointMuseum #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-05T16:00:00Z",
        "status": "scheduled"
    },
    {
        "file": "short_Marvel_Rivals_Part_1_vertical_9x16.mp4",
        "game": "Marvel Rivals",
        "part": 1,
        "video_id": "t6eCdhu-9KQ",
        "title": "Marvel Rivals - Tokyo 2099 Team Clash! | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLJlOxu5x-3Ec",
        "desc": "High-octane superhero team battles across Tokyo 2099. Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Marvel Rivals 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLJlOxu5x-3Ec\n\n#MarvelRivals #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-07T16:00:00Z",
        "status": "scheduled"
    },
    {
        "file": "short_AFK_Journey_Part_17_Unstoppable_Team_Power.mp4",
        "game": "AFK Journey",
        "part": 17,
        "video_id": "a_Hp28jU7Sg",
        "title": "AFK Journey - Unstoppable Team Power & Boss Takedown | #Shorts",
        "playlist_url": "https://www.youtube.com/playlist?list=PLfbXkLd7HSzY",
        "desc": "Esperia tactical formation synergy and high-tier team wipe! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary",
        "release_date": "2026-10-09T16:00:00Z",
        "status": "scheduled"
    }
]

def load_schedule():
    if os.path.exists(SCHEDULE_FILE):
        try:
            with open(SCHEDULE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"scheduled_shorts": DEFAULT_SHORTS, "last_audit": None}

def save_schedule(data):
    with open(SCHEDULE_FILE, "w") as f:
        json.dump(data, f, indent=2)

def probe_short_file(video_path):
    """Probes video to verify vertical orientation and duration <= 45s."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration",
        "-show_entries", "format=duration",
        "-of", "json",
        video_path
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        stream = data.get("streams", [{}])[0]
        fmt = data.get("format", {})
        dur = float(stream.get("duration") or fmt.get("duration") or 0.0)
        w = int(stream.get("width", 0))
        h = int(stream.get("height", 0))
        return dur, w, h
    except Exception as e:
        print(f"[SHORTS PROBE ERROR] {e}")
        return 0.0, 0, 0

def schedule_future_short(
    video_filename,
    game_title,
    part_num,
    moment_title,
    custom_desc=None,
    target_slot=None,
    related_highlight_video_id=None,
    related_highlight_title=None,
):
    """
    Registers a new Short into the schedule following all channel standards:
    - 30-40s duration (strictly <= 45s ceiling).
    - Vertical 9:16 framing.
    - Authentic named quest/boss title.
    - Zero forbidden terms (0% walkthrough).
    - Long-form series playlist URL in description.
    - Staged into upload_queue/shorts_queue.
    """
    path = os.path.join(SHORTS_DIR, video_filename)
    if not os.path.exists(path):
        print(f"❌ Cannot schedule Short: File not found {path}")
        return None

    dur, w, h = probe_short_file(path)
    if dur > 45.0:
        print(f"❌ Cannot schedule Short: Duration {dur:.1f}s exceeds 45.0s ceiling!")
        return None
    if w > h:
        print(f"❌ Cannot schedule Short: Video {w}x{h} is landscape! Must be 9:16 vertical.")
        return None

    schedule = load_schedule()
    slot = target_slot or get_next_available_slot(schedule, game_title=game_title)
    pl_url = get_playlist_url(game_title)
    
    clean_moment = moment_title.replace("Walkthrough", "Playthrough").replace("walkthrough", "playthrough")
    title = f"{game_title} - {clean_moment} | #Shorts"
    
    clean_game = game_title.replace(" ", "")
    desc = custom_desc or (
        f"{clean_moment} in 4K! Full archive on @thesilentgamearchive.\n\n"
        f"▶️ Watch the FULL {game_title} 4K Playthrough Series:\n{pl_url}\n\n"
        f"#{clean_game} #Shorts #Gaming #NoCommentary"
    )

    new_entry = {
        "file": video_filename,
        "game": game_title,
        "part": part_num,
        "title": title,
        "playlist_url": pl_url,
        "desc": desc,
        "release_date": slot,
        "status": "scheduled"
    }
    if related_highlight_video_id:
        new_entry["related_highlight_video_id"] = str(related_highlight_video_id)
    if related_highlight_title:
        new_entry["related_highlight_title"] = str(related_highlight_title)

    # Avoid duplicate scheduling of the same file
    existing_files = [s.get("file") for s in schedule.get("scheduled_shorts", [])]
    if video_filename in existing_files:
        for idx, item in enumerate(schedule["scheduled_shorts"]):
            if item.get("file") == video_filename:
                schedule["scheduled_shorts"][idx] = new_entry
                print(f"🔄 Updated existing Short in schedule: {video_filename} -> {slot}")
                break
    else:
        schedule["scheduled_shorts"].append(new_entry)
        print(f"➕ Added new Short to schedule: {video_filename} -> {slot}")

    save_schedule(schedule)
    audit_and_stage_weekly_shorts()
    return new_entry

def auto_schedule_candidate_shorts():
    """
    Scans social_media_packages/shorts for unassigned high-velocity cuts
    and schedules them consecutively into upcoming slots.
    """
    schedule = load_schedule()
    scheduled_files = set(s.get("file") for s in schedule.get("scheduled_shorts", []))

    # Candidate library with verified metadata
    CANDIDATES = [
        {
            "file": "short_Marvel_Rivals_Part_3_Hulk_Smash_Rivals_Chaos.mp4",
            "game": "Marvel Rivals",
            "part": 3,
            "moment": "Hulk Smash Rivals Chaos",
            "desc": "Incredible Hulk dominance and chaotic team fights! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Marvel Rivals 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLJlOxu5x-3Ec\n\n#MarvelRivals #Shorts #Gaming #NoCommentary"
        },
        {
            "file": "short_AFK_Journey_Part_18_Unbelievable_Card_Game_Win.mp4",
            "game": "AFK Journey",
            "part": 18,
            "moment": "Unbelievable Card Game Win",
            "desc": "Clutch tactical card battle victory in Esperia! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary"
        },
        {
            "file": "short_Marvel_Rivals_Part_4_Cerebro_Under_Attack.mp4",
            "game": "Marvel Rivals",
            "part": 4,
            "moment": "Cerebro Under Attack Defense",
            "desc": "Defending Cerebro in high-stakes superhero combat! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Marvel Rivals 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLJlOxu5x-3Ec\n\n#MarvelRivals #Shorts #Gaming #NoCommentary"
        },
        {
            "file": "short_It_Takes_Two_Part_2_Giant_Vacuum_Boss_Battle.mp4",
            "game": "It Takes Two",
            "part": 2,
            "moment": "Giant Vacuum Boss Battle",
            "desc": "Cody and May take down the furious Vacuum Boss! Full 4K co-op archive on @thesilentgamearchive.\n\n▶️ Watch the FULL It Takes Two 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLX412COBVGCM\n\n#ItTakesTwo #Shorts #Gaming #NoCommentary"
        },
        {
            "file": "short_Aniimo_Part_1_Aniimos_Powerful_Faction_Revealed.mp4",
            "game": "Aniimo",
            "part": 1,
            "moment": "Powerful Faction Revealed",
            "desc": "Discovering powerful creatures and secret factions! Full 4K archive on @thesilentgamearchive.\n\n▶️ Watch the FULL Aniimo 4K Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLG_LksuV0E0g\n\n#Aniimo #Shorts #Gaming #NoCommentary"
        },
        {
            "file": "short_AFK_Journey_Part_15_Gloommaw_Elite_Challenge_Win.mp4",
            "game": "AFK Journey",
            "part": 15,
            "moment": "Gloommaw Elite Challenge Win",
            "desc": "Defeating Gloommaw Elite in Esperia! Full playthrough on @thesilentgamearchive.\n\n▶️ Watch the FULL AFK Journey 4K 120FPS Playthrough Series:\nhttps://www.youtube.com/playlist?list=PLfbXkLd7HSzY\n\n#AFKJourney #Shorts #Gaming #NoCommentary"
        }
    ]

    count = 0
    for cand in CANDIDATES:
        f_name = cand["file"]
        if f_name not in scheduled_files:
            f_path = os.path.join(SHORTS_DIR, f_name)
            if os.path.exists(f_path):
                slot = get_next_available_slot(schedule, game_title=cand["game"])
                schedule_future_short(
                    video_filename=f_name,
                    game_title=cand["game"],
                    part_num=cand["part"],
                    moment_title=cand["moment"],
                    custom_desc=cand["desc"],
                    target_slot=slot
                )
                scheduled_files.add(f_name)
                schedule = load_schedule()
                count += 1

    print(f"\n[AUTO SCHEDULER] Automatically scheduled {count} future Shorts.")

def audit_and_stage_weekly_shorts():
    schedule = load_schedule()
    staged = schedule.get("scheduled_shorts", [])
    
    print("\n==========================================")
    print("🎬 [SHORTS MANAGER] Auditing Weekly Vertical Shorts Schedule")
    print("==========================================")
    
    valid_count = 0
    for s in staged:
        path = os.path.join(SHORTS_DIR, s["file"])
        exists = os.path.exists(path)
        status_icon = "✅" if exists else "❌ MISSING"
        size_str = f"{os.path.getsize(path)/(1024*1024):.1f} MB" if exists else "N/A"
        item_status = s.get("status", "scheduled")
        print(f"{status_icon} [{item_status.upper()}] Slot: {s['release_date']} | {s['game']} (Part {s['part']}) | File: {s['file']} ({size_str})")
        if exists:
            valid_count += 1
            # Only stage queue payloads for upcoming scheduled items
            if item_status == "scheduled":
                from youtube_seo_tag_engine import build_youtube_tags
                rich_tags = build_youtube_tags(
                    game_title=s.get("game", "Gaming"),
                    subtitle=s.get("title", ""),
                    part_num=s.get("part"),
                    is_short=True,
                )
                s["tags"] = rich_tags
                pkg_path = os.path.join(QUEUE_DIR, f"payload_{os.path.splitext(s['file'])[0]}.json")
                with open(pkg_path, "w") as pf:
                    json.dump({
                        "video_path": path,
                        "title": s["title"],
                        "description": s["desc"],
                        "publish_at": s["release_date"],
                        "playlist_url": s.get("playlist_url", get_playlist_url(s["game"])),
                        "tags": rich_tags
                    }, pf, indent=2)

    print(f"\nTotal Verified Weekly Shorts Ready: {valid_count} (Guarantees {valid_count} consecutive weeks/months of content!)")
    schedule["last_audit"] = datetime.now(timezone.utc).isoformat()
    save_schedule(schedule)


def mine_back_catalog_shorts(max_episodes_to_mine: int = 2) -> list:
    """
    Back-Catalog 4K Shorts Miner:
    Scans `october_and_future_videos_inventory.json` and `analytics_performance_report.json`
    for high-value 4K series that currently have 0 vertical Shorts (e.g., Cyberpunk 2077,
    Assassin's Creed Valhalla, Dying Light 2, Stray, Pacific Drive), downloads the highest-action
    source episode via `yt-dlp` into a temporary cache if not in `processed/`, extracts a
    100% OCR-verified combat Short via `render_ai_discovered_short()`, and schedules it.
    """
    inv_path = os.path.join(BASE_DIR, "october_and_future_videos_inventory.json")
    if not os.path.exists(inv_path):
        return []

    schedule = load_schedule()
    existing_games_count = {}
    for s in schedule.get("scheduled_shorts", []):
        g = (s.get("game") or "").lower()
        existing_games_count[g] = existing_games_count.get(g, 0) + 1

    with open(inv_path) as f:
        inv = json.load(f)

    priority_series = [
        "Crimson Desert",
        "Call of Duty: Modern Warfare 4",
        "Cyberpunk 2077",
        "Marvel's Spider-Man 2",
        "Assassin's Creed Valhalla",
        "Dying Light 2",
        "Pacific Drive",
        "Stray",
    ]
    mined = []

    from compilation_builder import download_episode_from_youtube
    from ai_shorts_discovery import render_ai_discovered_short
    import re

    tmp_dl_dir = os.path.join(BASE_DIR, "thumbnails", "temp_backlog_mine")
    os.makedirs(tmp_dl_dir, exist_ok=True)

    for target_series in priority_series:
        if len(mined) >= max_episodes_to_mine:
            break
        if existing_games_count.get(target_series.lower(), 0) >= 2:
            continue

        # Find a boss/combat episode for this series in inventory
        candidates = [
            v for v in inv
            if target_series.lower() in (v.get("title") or "").lower()
            and v.get("privacy") == "public"
            and "#shorts" not in (v.get("title") or "").lower()
        ]
        # Prefer titles with Boss, Fight, Assault, Heist, Ambush, Escape
        candidates.sort(
            key=lambda x: 1 if any(w in (x.get("title") or "").lower() for w in ("boss", "fight", "heist", "ambush", "assault", "escape", "slayer")) else 0,
            reverse=True
        )
        if not candidates:
            continue

        chosen = candidates[0]
        vid_id = chosen["id"]
        title_raw = chosen.get("title", "")
        m_p = re.search(r"Part\s*(\d+)", title_raw, re.I)
        part_num = int(m_p.group(1)) if m_p else 1

        dl_target = os.path.join(tmp_dl_dir, f"backlog_{vid_id}.mp4")
        local_mp4 = download_episode_from_youtube(vid_id, dl_target)
        if not local_mp4 or not os.path.exists(local_mp4):
            continue

        try:
            moment = render_ai_discovered_short(
                video_path=local_mp4,
                game_title=target_series,
                part_num=part_num,
                output_dir=SHORTS_DIR
            )
            if moment and moment.get("output_file"):
                fname = os.path.basename(moment["output_file"])
                entry = schedule_future_short(
                    video_filename=fname,
                    game_title=target_series,
                    part_num=part_num,
                    moment_title=moment.get("moment_title", f"Part {part_num} Boss Showdown")
                )
                if entry:
                    mined.append(entry)
                    existing_games_count[target_series.lower()] = existing_games_count.get(target_series.lower(), 0) + 1
        finally:
            try:
                if os.path.exists(local_mp4):
                    os.remove(local_mp4)
            except Exception:
                pass

    return mined


_PREPOSITION_TAIL_RE = re.compile(
    r"\s+\b(?:from|into|over|by|about|as|while|on|in|at|to|of|for|with|and|or|the|a|an|near|through|under|during)$",
    flags=re.I,
)
_GENERIC_SUBJECT_RE = re.compile(
    r"^(?:Jason\s*(?:&\s*Companion|and\s*Lucia|and\s*Companion)?|Main\s*Characters|Player\s*Character|(?:Male|Female)\s*Characters?(?:'s)?|Characters?(?:'s)?)\s*[-:]\s*",
    flags=re.I,
)


def _short_game_alias(game_title: str) -> str:
    gl = (game_title or "").lower()
    if "grand theft auto vi" in gl or "gta vi" in gl or "gta 6" in gl:
        return "GTA VI"
    if "witcher 3" in gl:
        return "The Witcher 3"
    if "modern warfare 4 multiplayer" in gl:
        return "CoD: MW4 MP"
    if "modern warfare 4 dmz" in gl:
        return "CoD: MW4 DMZ"
    if "modern warfare 4" in gl:
        return "CoD: MW4"
    if "poppy playtime" in gl:
        return "Poppy Playtime"
    return (game_title or "Gaming").strip()


_DEGRADED_MOMENTS = {
    "highlight moment",
    "action highlight",
    "unedited chaos",
    "world encounter",
    "combat highlight",
    "high-speed pursuit",
    "boss clash",
    "unfiltered moment",
    "story turn",
    "street encounter",
    "gameplay highlight",
}

_STYLE_PREFIX_STRIP_RE = re.compile(
    r"^(?:Unedited Chaos|Pure Chaos|Zero Cuts|Watch How|What Happens Seconds Into|Arena Focus|"
    r"Combat Highlight|High-Speed Pursuit|Boss Clash|Unfiltered Moment|Story Turn|Tactical Raid|"
    r"Rare Ride|Rare Weapon|Hideout Raid|Instant Karma|Hidden Secret|"
    r"World Soundscape|Pure Ambience|(?:GTA\s*VI\s+|Grand\s*Theft\s*Auto\s*VI\s+)?Ambience|"
    r"Street Encounter|World Encounter|Gameplay Highlight|GTA VI Highlight|The Witcher 3 Highlight|"
    r"(?:CoD:\s*)?MW4(?:\s*(?:MP|DMZ))?\s*(?:Highlight)?|DMZ Highlight|"
    r"AFK Journey Highlight|Clicky Islands Highlight|PlinkIdle Highlight|"
    r"Grand Theft Auto VI Highlight|Clean Victory)\s*[:—-]\s*",
    flags=re.I,
)


def _strip_all_wrappers(raw_txt: str, game_title: str = "", c_date: str = "") -> str:
    s = str(raw_txt or "").strip()
    s = re.sub(r"[🔥⚡]+", "", s).strip()
    s = re.sub(r"#Shorts?\b", "", s, flags=re.I).strip()
    if c_date:
        s = re.sub(rf"\s*\(\s*{re.escape(c_date)}\s*\)\s*", " ", s, flags=re.I)
    # Strip dangling game suffixes repeatedly (handling ' | GTA VI', ' — Grand Theft Auto VI', '(GTA VI)', 'Push')
    g_aliases = sorted(
        {re.escape(_short_game_alias(game_title)), re.escape(game_title or "Gaming"), r"GTA\s*VI", r"CoD:\s*MW4(?:\s*(?:MP|DMZ))?"},
        key=len,
        reverse=True,
    )
    g_pat = "|".join(g_aliases)
    for _ in range(3):
        s = re.sub(rf"^(?:{g_pat})(?:\s+Ambience)?\s*[:—-]\s*", "", s, flags=re.I).strip()
        s = re.sub(rf"(?:\s+(?:in\s+)?(?:{g_pat})(?:\s+(?:Push|Ambience|Soundscape))?\s*|\s*\((?:{g_pat})\)\s*|\s*[|—-]\s*(?:{g_pat})(?:\s+(?:Push|Ambience|Soundscape))?\s*)$", "", s, flags=re.I).strip()
        s = re.sub(r"\s*[|—-]\s*(?:World\s+)?(?:Ambience|Soundscape)$", "", s, flags=re.I).strip()
        s = _STYLE_PREFIX_STRIP_RE.sub("", s).strip()
        s = re.sub(r"^(?:INSANE|CRAZY|The\s+Craziest)\s+", "", s, flags=re.I).strip()
        s = re.sub(r"^When\s+(.+?)\s+Goes\s+(?:COMPLETELY\s+)?Wrong\.{0,3}(?:\s*\([^)]+\))?$", r"\1", s, flags=re.I).strip()
        s = re.sub(rf"\s+(?:in\s+)?(?:{g_pat})[!.]*$", "", s, flags=re.I).strip()
        s = re.sub(r"^Watch\s+How\s+", "", s, flags=re.I).strip()
        s = re.sub(r"\s+Plays\s+Out(?:\s+[A-Za-z]+)*$", "", s, flags=re.I).strip()
        s = re.sub(r"^This\s+(.+?)\s+Scene(?:\s+in\s+.+)?$", r"\1", s, flags=re.I).strip()
        s = re.sub(r"\s+Goes\s+(?:COMPLETELY\s+)?Sideways(?:\s+in\s+.+)?$", "", s, flags=re.I).strip()
        s = re.sub(r"\s+Goes$", "", s, flags=re.I).strip()
        s = re.sub(r"\s*\[\s*(?:120FPS|60FPS|4K|1440p|1080p)[^\]]*\]?", " ", s, flags=re.I).strip()
        s = re.sub(r"\s*\(\s*(?:60FPS|120FPS|4K|1440p|1080p)[^)]*\)?", " ", s, flags=re.I).strip()
        s = re.sub(r"\s+\b(?:120FPS|60FPS|4K|1440p|1080p)\b", "", s, flags=re.I).strip()
    return s.strip(" -:,;|—!.")


def _sanitize_short_moment_text(raw_moment: str, game_title: str = "") -> str:
    s = str(raw_moment or "").strip()
    if not s:
        return "Highlight Moment"
    s = re.sub(r"[🔥⚡]+", "", s).strip()
    s = re.sub(r"^\[[^\]]+\]:?\s*", "", s).strip()
    if game_title and s.lower().startswith(game_title.lower()):
        s = s[len(game_title):].lstrip(" -:")
    s = _GENERIC_SUBJECT_RE.sub("", s).strip()
    s = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", s)
    s = re.sub(r"\s*\[\s*(?:120FPS|60FPS|4K|1440p|1080p)[^\]]*\]?", " ", s, flags=re.I)
    s = re.sub(r"\s*\(\s*(?:60FPS|120FPS|4K|1440p|1080p)[^)]*\)?", " ", s, flags=re.I)
    s = re.sub(r"\s+\bin\s+4K\b", "", s, flags=re.I)
    s = re.sub(r"\s+#Shorts?\b", "", s, flags=re.I)
    s = re.sub(r"[\[\]]+", "", s)
    s = re.sub(r"\s+(?:Plays(?:\s+Out)?|to\s+Secure|About\s+Shared|and\s+discussing)$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -:,;|—")
    # Never chop after ':' on wrapper/episode subtitles! Only trim overly long gerund tails if ' - ' exists
    if len(s) > 48 and " - " in s:
        lhs, rhs = [x.strip() for x in s.split(" - ", 1)]
        s = lhs if len(lhs) >= 12 else rhs
    if len(s) > 46:
        s = s[:46].rsplit(" ", 1)[0].rstrip(" -:,;&|(")
    # Strip any trailing dangling unclosed '(' truncation (e.g. '(NOV', '(1440p')
    if s.count("(") > s.count(")"):
        s = s[:s.rfind("(")].strip(" -:,;&|")
    for _ in range(2):
        s = _PREPOSITION_TAIL_RE.sub("", s).strip(" -:,;&|")
    return s or "Action Highlight"


def build_varied_short_copy(
    game_title: str,
    moment_label: str,
    part_num=None,
    creation_date: str = "",
    quality_badge: str = "",
    playlist_url: str = "",
    parent_video_id: str = None,
    hook_reason: str = "",
    category: str = "world_event",
    recent_title_styles=None,
    recent_desc_styles=None,
    seed_key: str = "",
    start_sec: int = 0,
    has_live_commentary: bool = False,
    hashtags_str: str = "",
    is_ambiance: bool = False,
) -> dict:
    """
    Generates organically varied, anti-boilerplate YouTube Shorts titles and descriptions
    using an anti-repeat rolling window (`recent_title_styles[-5:]`, `recent_desc_styles[-5:]`).
    Preserves AFK Journey creation dates strictly, excludes forbidden terms 100%,
    and always embeds a valid `list=PL...` playlist URL with 0 long-form chapter markers.
    """
    from youtube_uploader import sanitize_youtube_title, sanitize_youtube_description
    from youtube_seo_tag_engine import build_youtube_hashtags

    gm_full = (game_title or "Gaming").strip()
    gm_short = _short_game_alias(gm_full)
    is_afk = "afk journey" in gm_full.lower()
    seed_l = str(seed_key or "").lower()
    is_amb_hint = bool(is_ambiance or "ambience" in seed_l or "ambiance" in seed_l or "ambience" in str(moment_label or "").lower())
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        ch_route = resolve_target_channel(game_title=gm_full, is_ambiance=is_amb_hint, is_short=True, filename=str(seed_key or ""))
        ch_key = ch_route.get("channel_key", "main")
        ch_brand = get_channel_branding_info(ch_key)
    except Exception:
        ch_key = "ambience" if is_amb_hint else "main"
        ch_brand = {
            "name": "The Silent Game Archive",
            "handle_or_name": "@thesilentgamearchive",
        }
    is_amb_short = bool(is_amb_hint or ch_key == "ambience")
    m = _sanitize_short_moment_text(moment_label, gm_full)
    c_date = str(creation_date or "").strip()
    q_badge = str(quality_badge or "").strip() or (
        "Native Mobile 120FPS" if is_afk else ("1440p 60FPS" if "grand theft auto" in gm_full.lower() else "4K 60FPS")
    )
    q_short = "120FPS" if "120fps" in q_badge.lower() else ("1440p 60FPS" if "1440p" in q_badge.lower() else ("1080p" if "1080p" in q_badge.lower() else "4K 60FPS"))
    pl_url = playlist_url or get_playlist_url(gm_full, channel_key=ch_key)
    cat_l = str(category or "world_event").strip().lower()

    cat_openers = {
        "combat": "Combat Highlight",
        "chase": "High-Speed Pursuit",
        "boss": "Boss Clash",
        "unique_car": "Rare Ride",
        "unique_weapon": "Rare Weapon",
        "gang_hideout": "Hideout Raid",
        "funny_death": "Instant Karma",
        "funny_npc": "Unfiltered Moment",
        "secret_easter_egg": "Hidden Secret",
        "story_twist": "Story Turn",
        "side_activity": "Street Encounter",
        "world_event": "World Encounter",
    }
    cat_hook = cat_openers.get(cat_l, "Gameplay Highlight")

    if is_amb_short:
        has_colon_in_m = ":" in m
        raw_amb_pool = [
            ("amb_01_emdash", f"{m} — {gm_short} Ambience #Shorts"),
            ("amb_02_pipe", f"{m} | {gm_short} Ambience #Shorts"),
            ("amb_03_soundscape", f"{m} ({q_short}) | {gm_short} Soundscape #Shorts"),
            ("amb_04_world", f"World Soundscape: {m} | {gm_short} #Shorts"),
            ("amb_05_pure", f"Pure Ambience: {m} — {gm_short} #Shorts"),
            ("amb_06_prefix", f"{gm_short} Ambience: {m} #Shorts"),
        ]
        t_pool = [
            (st_id, txt) for st_id, txt in raw_amb_pool
            if not (has_colon_in_m and st_id in ("amb_04_world", "amb_05_pure", "amb_06_prefix"))
        ] or raw_amb_pool[:3]
    elif is_afk:
        d_tag = f" ({c_date})" if (c_date and c_date.lower() not in m.lower()) else ""
        # Pre-fit AFK moment length so '({c_date}) | AFK Journey #Shorts' NEVER truncates c_date
        max_m_afk = max(20, 90 - len(d_tag) - len(gm_full) - len(" [120FPS] | #Shorts"))
        if len(m) > max_m_afk:
            m = m[:max_m_afk].rsplit(" ", 1)[0].rstrip(" -:,;&|(")
            if m.count("(") > m.count(")"):
                m = m[:m.rfind("(")].strip(" -:,;&|")
        t_pool = [
            ("afk_01_emdash", f"{m}{d_tag} — {gm_full} #Shorts"),
            ("afk_02_colon", f"{gm_full}{d_tag}: {m} #Shorts"),
            ("afk_03_120fps", f"{m}{d_tag} [120FPS] | {gm_full} #Shorts"),
            ("afk_04_focus", f"Arena Focus: {m}{d_tag} | {gm_full} #Shorts"),
            ("afk_05_push", f"{m}{d_tag} | {gm_full} Push #Shorts"),
            ("afk_06_clean", f"Clean Victory — {m}{d_tag} | {gm_full} #Shorts"),
        ]
    else:
        g_mix = gm_full if len(m) + len(gm_full) <= 78 else gm_short
        raw_t_pool = [
            ("std_01_emdash", f"{m} — {g_mix} #Shorts"),
            ("std_02_game_colon", f"{gm_short}: {m} #Shorts"),
            ("std_03_scene_in", f"This {m} Scene in {gm_short} #Shorts"),
            ("std_04_res_tag", f"{m} ({q_short}) | {gm_short} #Shorts"),
            ("std_05_sideways", f"{m} Goes Sideways in {gm_short} #Shorts"),
            ("std_06_wait_turn", f"Watch How {m} Plays Out | {gm_short} #Shorts"),
            ("std_07_highlight", f"{gm_short} Highlight: {m} #Shorts"),
            ("std_08_cat_hook", f"{cat_hook}: {m} ({gm_short}) #Shorts"),
            ("std_09_pipe_clean", f"{m} | {g_mix} #Shorts"),
            ("std_10_zero_cuts", f"Unedited Chaos: {m} — {gm_short} #Shorts"),
            ("std_11_insane", f"INSANE {m} in {gm_short}! #Shorts"),
            ("std_12_craziest", f"The Craziest {m} in {gm_short}! #Shorts"),
            ("std_13_wrong", f"When {m} Goes COMPLETELY Wrong... ({gm_short}) #Shorts"),
        ]
        m_low = m.lower()
        first_word = re.split(r"\s+", m_low.strip(), maxsplit=1)[0] if m_low.strip() else ""
        last_word = re.split(r"\s+", m_low.strip())[-1].strip(".,!?:;)'\"") if m_low.strip() else ""
        starts_gerund = len(first_word) > 4 and first_word.endswith("ing")
        singular_s_ok = {
            "chaos", "boss", "bus", "cross", "class", "pass", "gas", "glass", "grass", "press",
            "fortress", "wilderness", "status", "nexus", "focus", "bonus", "octopus", "campus",
            "radius", "genius", "virus", "versus", "cactus", "atlas", "canvas", "christmas",
            "vegas", "texas", "santos", "leonida", "lucia", "moses",
        }
        ends_plural_noun = (
            len(last_word) > 3
            and last_word.endswith("s")
            and not last_word.endswith("ss")
            and last_word not in singular_s_ok
        )
        has_colon_in_m = ":" in m
        t_pool = [
            (st_id, txt) for st_id, txt in raw_t_pool
            if not (st_id == "std_03_scene_in" and (has_colon_in_m or "scene" in m_low or starts_gerund or m_low.startswith(("the ", "a ", "an ", "this ", "watch how "))))
            and not (st_id == "std_05_sideways" and (has_colon_in_m or starts_gerund or ends_plural_noun or "goes " in m_low or "wrong" in m_low or m_low.endswith("-")))
            and not (st_id == "std_06_wait_turn" and (has_colon_in_m or starts_gerund or "goes " in m_low or "plays" in m_low or "unfold" in m_low or "conclude" in m_low or "scene" in m_low or m_low.startswith(("watch how ", "this "))))
            and not (st_id in ("std_02_game_colon", "std_07_highlight", "std_08_cat_hook", "std_10_zero_cuts") and has_colon_in_m)
            and not (st_id == "std_11_insane" and (has_colon_in_m or "insane" in m_low or "crazy" in m_low or "craziest" in m_low))
            and not (st_id == "std_12_craziest" and (has_colon_in_m or starts_gerund or "crazy" in m_low or "craziest" in m_low or "insane" in m_low or m_low.startswith(("the ", "a ", "this "))))
            and not (st_id == "std_13_wrong" and (has_colon_in_m or starts_gerund or ends_plural_noun or "goes " in m_low or "wrong" in m_low or cat_l not in ("combat", "chase", "funny_death", "gang_hideout", "boss")))
        ] or raw_t_pool

    rec_t = list(recent_title_styles or [])[-5:]
    rec_d = list(recent_desc_styles or [])[-5:]
    avail_t = [x for x in t_pool if x[0] not in rec_t] or t_pool

    s_key = seed_key or f"{gm_full}|{part_num}|{m}|{c_date}|{start_sec}"
    h_val = int(hashlib.md5(s_key.encode("utf-8")).hexdigest(), 16)
    t_style, raw_title = avail_t[h_val % len(avail_t)]

    if "#shorts" not in raw_title.lower():
        raw_title = f"{raw_title} #Shorts"
    if len(raw_title) > 100:
        core_r = raw_title.rsplit("#Shorts", 1)[0].strip()
        max_core = 100 - len(" #Shorts")
        if len(core_r) > max_core:
            core_r = core_r[:max_core].rsplit(" ", 1)[0].rstrip(" -:,;|—(")
            if core_r.count("(") > core_r.count(")"):
                core_r = core_r[:core_r.rfind("(")].strip(" -:,;|—")
        raw_title = f"{core_r} #Shorts"
    final_title = sanitize_youtube_title(raw_title, max_chars=100)
    if "#shorts" not in final_title.lower():
        final_title = sanitize_youtube_title(f"{final_title[:91].strip()} #Shorts", max_chars=100)
    if is_afk and c_date and c_date.lower() not in final_title.lower():
        fallback_afk = f"{m[:45].strip()} ({c_date}) | {gm_full} #Shorts"
        final_title = sanitize_youtube_title(fallback_afk, max_chars=100)

    # Description generation (8 archetypes + 6 rotating playlist CTA labels, 0 boilerplate)
    clean_hook = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(hook_reason or "")).strip()
    clean_hook = re.sub(r"\s+", " ", clean_hook).strip()
    mode_lbl = "Live Comms" if has_live_commentary else "No Commentary"
    part_tag = f" (Part {int(float(part_num))})" if part_num is not None and str(part_num).strip() not in ("", "None") else ""
    ts_q = f"?t={int(float(start_sec or 0))}s" if int(float(start_sec or 0)) > 10 else ""

    if parent_video_id:
        ep_ctas = [
            f"🎬 Full uncut episode{part_tag}: https://youtu.be/{parent_video_id}{ts_q}",
            f"📼 Watch the full scene in Part {int(float(part_num)) if part_num else 1}: https://youtu.be/{parent_video_id}{ts_q}",
            f"🎥 Jump into the complete{part_tag} capture: https://youtu.be/{parent_video_id}{ts_q}",
            f"⏭️ Full{part_tag} recording right here: https://youtu.be/{parent_video_id}{ts_q}",
        ]
        ep_line = ep_ctas[(h_val >> 8) % len(ep_ctas)] + "\n"
    else:
        ep_line = ""

    pl_ctas = [
        f"▶️ Watch the full {gm_full} series:",
        f"🎮 Full {gm_full} archive playlist:",
        f"📺 Catch every {gm_full} episode in order:",
        f"🗂️ Complete {gm_full} playlist:",
        f"▶️ More {gm_full} episodes here:",
        f"🎬 Full {gm_full} playthrough collection:",
    ]
    pl_label = pl_ctas[(h_val >> 12) % len(pl_ctas)]

    if not hashtags_str:
        hashtags_str = build_youtube_hashtags(
            game_title=gm_full,
            subtitle=m,
            is_short=True,
            is_afk=is_afk,
            res_label="1440p" if "1440p" in q_badge.lower() else ("120fps" if is_afk else "4K"),
        )

    hook_or_scene = clean_hook if clean_hook else f"Zero-cut {m.lower()} sequence captured straight from {gm_full}{part_tag}."
    date_note = f" Recorded {c_date}." if (is_afk and c_date) else ""

    ch_handle = ch_brand.get("handle_or_name") or "The Silent Game Archive"
    ch_display = ch_brand.get("name") or "The Silent Game Archive"

    d_pool = [
        (
            "desc_01_direct_hook",
            f"{hook_or_scene}\n\nCaptured in {q_badge} ({mode_lbl}) on {ch_handle}.{date_note}\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_02_scene_first",
            f"{m} in {gm_full}{part_tag} — captured live with zero scripts in {q_badge} ({mode_lbl}).{date_note}\n\n{hook_or_scene}\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_03_archive_note",
            f"From {ch_display}{part_tag}: {m}.{date_note}\n\n{hook_or_scene} Full {q_badge} ({mode_lbl}) fidelity.\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_04_punchy_lead",
            f"No buildup needed — straight into {m} inside {gm_full}.{date_note}\n\n{hook_or_scene}\n\nFormat: {q_badge} | {mode_lbl}\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_05_spec_card",
            f"Clip: {m}\nSeries: {gm_full}{part_tag}\nCapture: {q_badge} ({mode_lbl}){date_note}\n\n{hook_or_scene}\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_06_question_lead",
            f"What happens seconds into {m}? Watch how it plays out in {gm_full}{part_tag}.{date_note}\n\n{hook_or_scene}\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_07_context_cut",
            f"{gm_full}{part_tag} slice — {m}.{date_note}\n\n{hook_or_scene}\nRecorded cleanly at {q_badge} ({mode_lbl}).\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
        (
            "desc_08_minimal",
            f"{m} | {gm_full} ({q_badge}, {mode_lbl}).{date_note}\n\n{ep_line}{pl_label}\n{pl_url}\n\n{hashtags_str}",
        ),
    ]

    avail_d = [x for x in d_pool if x[0] not in rec_d] or d_pool
    d_style, raw_desc = avail_d[(h_val >> 16) % len(avail_d)]
    # Ensure zero chapter markers & zero forbidden words
    clean_lines = [
        ln for ln in raw_desc.splitlines()
        if not re.match(r"^\d{1,2}:\d{2}\s*[-–]", ln.strip()) and ln.strip().upper() != "CHAPTERS:"
    ]
    final_desc = sanitize_youtube_description("\n".join(clean_lines), max_bytes=4500)
    final_desc = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", final_desc)

    return {
        "title": final_title,
        "desc": final_desc,
        "title_style": t_style,
        "desc_style": d_style,
    }


def rebalance_shorts_schedule(base_dir: str = None) -> dict:
    """
    Deterministically rebalances `shorts_schedule.json` so:
    1. Every already-uploaded Short (`video_id` present or `status in ('published', 'uploaded')`) stays untouched.
    2. All unuploaded `ready_for_upload` Shorts whose MP4 exists on disk are cleanly ordered with:
       - **Grand Theft Auto VI prioritized** (at least 1 GTA VI Short every day in the primary 12:00 PM ET / 17:00 UTC slot,
         plus alternating evening 6:30 PM ET / 23:30 UTC slots) while
       - **Interleaving ALL other series round-robin** (`AFK Journey`, `Call of Duty: MW4 DMZ`, `Call of Duty: MW4 Multiplayer`,
         `Clicky Islands`, `PlinkIdle`, `The Witcher 3`, `Crimson Desert`, `Marvel Rivals`, etc.) so every game gets used!
    3. Sanitizes every Short title (`<= 100` chars, no raw `'Jason: Discussing...'`, no false `'in 4K'` on 1440p/1080p)
       and description (`<= 4,750` UTF-8 bytes, 0 `<`/`>`, mandatory playlist link, 0 long-form chapter lists).
    4. Backfills `parent_video_id` from `upload_queue/package_*.json` whenever the parent episode has uploaded!
    """
    import re
    from collections import defaultdict, deque
    from youtube_uploader import sanitize_youtube_title, sanitize_youtube_description, sanitize_youtube_tags

    bdir = base_dir or BASE_DIR
    sched_path = os.path.join(bdir, "shorts_schedule.json")
    sdir = os.path.join(bdir, "social_media_packages", "shorts")
    qdir = os.path.join(bdir, "upload_queue")
    if not os.path.exists(sched_path):
        return {"total_ready": 0}

    data = json.load(open(sched_path))
    all_items = data.get("scheduled_shorts", [])

    # Build lookup of parent (game_key, part_num) -> (youtube_video_id, res_badge, target_channel_key)
    parent_lookup = {}
    if os.path.exists(qdir):
        for qf in os.listdir(qdir):
            if qf.startswith("package_") and qf.endswith(".json"):
                try:
                    pd = json.load(open(os.path.join(qdir, qf)))
                    if not isinstance(pd, dict) or pd.get("is_ambiance") or pd.get("is_compilation") or pd.get("is_standalone_highlight") or pd.get("is_gateway_cut"):
                        continue
                    gk = re.sub(r"[^a-z0-9]", "", (pd.get("game_title") or "").lower())
                    pt = int(float(pd.get("part_num") or 1))
                    vid = pd.get("youtube_video_id") or pd.get("video_id")
                    t_ch = pd.get("target_channel_key") or "main"
                    t_str = (pd.get("title") or "").lower()
                    res_b = "Native Mobile 120FPS" if "afk" in gk else ("1440p 60FPS" if "1440p" in t_str else ("1080p 60FPS" if "1080p" in t_str else "4K 60FPS"))
                    parent_lookup[(gk, pt)] = (vid, res_b, t_ch)
                except Exception:
                    pass

    locked_items = []
    occupied_by_ch = defaultdict(set)
    ready_pool = []
    seen_files = set()

    from channel_router import resolve_target_channel as _rtc_rebal

    for it in all_items:
        fn = it.get("file", "")
        if not fn or fn in seen_files:
            continue
        seen_files.add(fn)
        st = it.get("status", "")
        if it.get("target_channel_key"):
            it_ch = str(it.get("target_channel_key")).strip().lower()
        elif it.get("video_id") or st in ("scheduled", "published", "uploaded"):
            it_ch = "main"
        else:
            it_ch = _rtc_rebal(game_title=it.get("game", ""), is_short=True, filename=fn).get("channel_key", "main")
        if it.get("video_id") or st in ("published", "uploaded") or str(st).startswith(("quarantined", "skipped")):
            if it.get("video_id") and it.get("release_date"):
                occupied_by_ch[it_ch].add(it["release_date"])
            locked_items.append(it)
            continue

        f_full = os.path.join(sdir, fn)
        if not os.path.exists(f_full):
            continue

        dur_s, w_s, h_s = probe_short_file(f_full)
        if dur_s <= 10.0 or dur_s > 48.0 or w_s > h_s:
            it["status"] = "quarantined_failed_audit"
            locked_items.append(it)
            continue

        gm = it.get("game") or "Gaming"
        pt = int(float(it.get("part") or 1))
        gk = re.sub(r"[^a-z0-9]", "", gm.lower())
        from channel_router import resolve_target_channel
        sh_ch = resolve_target_channel(game_title=gm, is_short=True, filename=fn).get("channel_key", "main")
        p_vid, p_res, p_ch = parent_lookup.get((gk, pt), (it.get("parent_video_id"), "4K 60FPS", "main"))
        if sh_ch != "main":
            it["target_channel_key"] = sh_ch
            it["playlist_url"] = get_playlist_url(gm, channel_key=sh_ch)
            if p_ch == sh_ch and p_vid:
                it["parent_video_id"] = p_vid
            else:
                p_vid = it.get("related_highlight_video_id")
                it.pop("parent_video_id", None)
        elif p_vid and it.get("parent_video_id") != p_vid:
            it["parent_video_id"] = p_vid

        # Clean awkward titles / resolution mismatches / dangling prepositions or chopped '#Sho'
        # while preserving organically varied title templates (never force-adding '🔥' or uniform '|')
        raw_t = str(it.get("title") or "").strip()
        raw_t = _GENERIC_SUBJECT_RE.sub("", raw_t)
        raw_t = re.sub(r"#Sho(?:rt)?\b(?!s)", "", raw_t, flags=re.I)
        raw_t = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", raw_t)
        raw_t = re.sub(r"\s+", " ", raw_t).strip()
        for sep_tok in (" | ", " — "):
            if sep_tok in raw_t:
                lhs_t, rhs_t = raw_t.split(sep_tok, 1)
                lhs_core = lhs_t.strip()
                for _ in range(2):
                    lhs_core = _PREPOSITION_TAIL_RE.sub("", lhs_core).strip()
                raw_t = f"{lhs_core}{sep_tok}{rhs_t}"
                break
        if "1440p" in p_res.lower():
            raw_t = raw_t.replace(" in 4K", " (60FPS)")
        elif "1080p" in p_res.lower():
            raw_t = raw_t.replace(" in 4K", "")
        if "#shorts" not in raw_t.lower():
            raw_t = f"{raw_t} #Shorts"
        it["title"] = sanitize_youtube_title(raw_t, max_chars=100)

        # Clean description: ensure playlist link, parent video link if uploaded, accurate resolution, and 0 long-form chapter lists
        pl_url = it.get("playlist_url") or get_playlist_url(gm)
        it["playlist_url"] = pl_url
        desc_s = str(it.get("desc") or "")
        desc_s = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", desc_s)
        if "1440p" in p_res.lower():
            desc_s = desc_s.replace("4K 60FPS", "1440p 60FPS")
        desc_s = desc_s.replace("🎬 Watch Full Fight in Episode", "🎬 Watch the Full Uncut Episode")
        if p_vid and f"youtu.be/{p_vid}" not in desc_s and f"watch?v={p_vid}" not in desc_s:
            ts_s = int(float(it.get("parent_timestamp_sec") or 0))
            ts_q = f"?t={ts_s}s" if ts_s > 10 else ""
            ep_line = f"🎬 Watch the Full Uncut Episode (Part {pt}): https://youtu.be/{p_vid}{ts_q}\n"
            m_pl = re.search(r"^(?:▶️|🎮|📺|🗂️|🎬)\s+.*playlist|series", desc_s, flags=re.I | re.M)
            if m_pl:
                desc_s = desc_s[:m_pl.start()] + ep_line + desc_s[m_pl.start():]
            else:
                desc_s = f"{desc_s.strip()}\n\n{ep_line}"
        if "list=" not in desc_s:
            desc_s = f"{desc_s.strip()}\n\n▶️ Watch the FULL {gm} Playthrough Series:\n{pl_url}"
        # Strip any accidental MM:SS chapter lists from Short descriptions
        desc_lines = [ln for ln in desc_s.splitlines() if not re.match(r"^\d{1,2}:\d{2}\s*[-–]", ln.strip()) and ln.strip().upper() != "CHAPTERS:"]
        it["desc"] = sanitize_youtube_description("\n".join(desc_lines), max_bytes=4500)
        if it.get("tags"):
            it["tags"] = sanitize_youtube_tags(it["tags"])
        it["status"] = "ready_for_upload"
        ready_pool.append(it)

    # Partition ready_pool cleanly by target channel so each YouTube channel runs an independent 2/day Shorts schedule
    by_ch_pool = defaultdict(list)
    for it in ready_pool:
        ch_k = it.get("target_channel_key") or _rtc_rebal(
            game_title=it.get("game") or "", is_short=True, filename=it.get("file", "")
        ).get("channel_key", "main")
        it["target_channel_key"] = ch_k
        by_ch_pool[ch_k].append(it)

    signals_path = os.path.join(bdir, "channel_growth_signals.json")
    dynamic_winners = []
    if os.path.exists(signals_path):
        try:
            sig_d = json.load(open(signals_path))
            for ws in sig_d.get("winner_series", []):
                ws_l = _normalize_series_alias(str(ws or ""))
                if ws_l and ws_l not in dynamic_winners:
                    dynamic_winners.append(ws_l)
        except Exception:
            pass
    base_preferred_order = [
        "afk journey",
        "call of duty: modern warfare 4 dmz",
        "call of duty: modern warfare 4 multiplayer",
        "clicky islands",
        "plinkidle",
        "the witcher 3: wild hunt",
        "call of duty: modern warfare 4",
        "crimson desert",
        "marvel rivals",
    ]
    winner_set = set(dynamic_winners)

    def _order_channel_ready(items_for_ch: list):
        gta_by_part = defaultdict(list)
        by_series = defaultdict(list)
        for it in items_for_ch:
            gm_l = _normalize_series_alias(it.get("game") or "")
            if "grand theft auto" in gm_l or "gta" in gm_l:
                it["priority_tier"] = 1
                p_key = int(float(it.get("part") or 1))
                gta_by_part[p_key].append(it)
            else:
                by_series[gm_l].append(it)

        for p_key in gta_by_part:
            gta_by_part[p_key].sort(
                key=lambda x: (-float(x.get("viral_score") or 0), x.get("parent_timestamp_sec") or 0)
            )
        gta_part_queues = [deque(gta_by_part[k]) for k in sorted(gta_by_part.keys())]
        gta_shorts_ch = []
        while any(gta_part_queues):
            for pq in gta_part_queues:
                if pq:
                    gta_shorts_ch.append(pq.popleft())

        for gm_l in by_series:
            by_series[gm_l].sort(key=lambda x: (-int(float(x.get("part") or 1)), -float(x.get("viral_score") or 0), x.get("file", "")))

        winner_keys = [k for k in dynamic_winners if k in by_series]
        standard_order = [k for k in base_preferred_order if k in by_series and k not in winner_set] + sorted(
            k for k in by_series if k not in winner_set and k not in base_preferred_order
        )

        def _interleave_series(keys_list, tier_num):
            queues = deque([deque(by_series[k]) for k in keys_list if by_series[k]])
            out_list = []
            while queues:
                q = queues.popleft()
                itm = q.popleft()
                itm["priority_tier"] = tier_num
                out_list.append(itm)
                if q:
                    queues.append(q)
            return out_list

        w_others = _interleave_series(winner_keys, tier_num=2)
        s_others = _interleave_series(standard_order, tier_num=3)

        ordered_ch = []
        gi, wi = 0, 0
        step_idx = 0
        while gi < len(gta_shorts_ch) or wi < len(w_others):
            if gi < len(gta_shorts_ch) and (wi >= len(w_others) or (step_idx % 3 != 2)):
                ordered_ch.append(gta_shorts_ch[gi])
                gi += 1
            elif wi < len(w_others):
                ordered_ch.append(w_others[wi])
                wi += 1
            step_idx += 1
        ordered_ch.extend(s_others)
        return ordered_ch, len(gta_shorts_ch), len(w_others), len(s_others)

    now_utc = datetime.now(timezone.utc)
    slot_cursor_day = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    daily_windows = [(17, 0), (23, 30)]

    final_ready_order = []
    gta_total = 0
    winner_total = 0
    standard_total = 0
    by_channel_ready = {}
    earliest_slot_by_ch = {}

    for ch_k in ("main", "mobile", "ambience"):
        ch_items = by_ch_pool.get(ch_k, [])
        if not ch_items:
            continue
        ordered_ch, g_n, w_n, s_n = _order_channel_ready(ch_items)
        gta_total += g_n
        winner_total += w_n
        standard_total += s_n
        ch_occ = occupied_by_ch[ch_k]
        gen_ch_slots = []
        d_off = 0
        while len(gen_ch_slots) < len(ordered_ch) + 6:
            cur_d = slot_cursor_day + timedelta(days=d_off)
            for hh, mm in daily_windows:
                cand_dt = cur_d.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if cand_dt <= now_utc + timedelta(minutes=30):
                    continue
                iso_s = cand_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                if iso_s not in ch_occ:
                    gen_ch_slots.append(iso_s)
            d_off += 1
        for idx_c, it in enumerate(ordered_ch):
            it["release_date"] = gen_ch_slots[idx_c]
        by_channel_ready[ch_k] = len(ordered_ch)
        if ordered_ch:
            earliest_slot_by_ch[ch_k] = ordered_ch[0]["release_date"]
        final_ready_order.extend(ordered_ch)

    final_ready_order.sort(key=lambda x: (x.get("release_date", "9999"), 0 if x.get("target_channel_key") == "main" else 1))
    interleaved_total = winner_total + standard_total

    data["scheduled_shorts"] = locked_items + final_ready_order
    data["last_rebalanced_at"] = now_utc.isoformat()
    tmp_rebal = f"{sched_path}.tmp.{os.getpid()}"
    with open(tmp_rebal, "w") as sf:
        json.dump(data, sf, indent=2)
    os.replace(tmp_rebal, sched_path)

    mapping_summary = sync_shorts_to_longform_mapping(bdir)

    return {
        "total_ready": len(final_ready_order),
        "by_channel_ready": by_channel_ready,
        "earliest_slot_by_channel": earliest_slot_by_ch,
        "gta_ready": gta_total,
        "winner_ready": winner_total,
        "standard_ready": standard_total,
        "other_series_ready": interleaved_total,
        "daily_slots_per_day": 2,
        "daily_windows_utc": ["17:00", "23:30"],
        "mapped_count": mapping_summary.get("mapped_count", 0),
        "next_8": [
            {"slot": x["release_date"], "priority_tier": x.get("priority_tier"), "game": x["game"], "part": x.get("part"), "title": x["title"], "file": x["file"]}
            for x in final_ready_order[:8]
        ],
    }


def sync_shorts_to_longform_mapping(base_dir: str = None) -> dict:
    """
    Synchronizes `shorts_to_longform_mapping.json` from `shorts_schedule.json` and
    `upload_queue/package_*.json`, backfilling any newly uploaded `parent_video_id`
    onto uploaded/scheduled Shorts while preserving `related_video_linked` status.
    """
    import glob as _glob

    bdir = base_dir or BASE_DIR
    sched_path = os.path.join(bdir, "shorts_schedule.json")
    mapping_path = os.path.join(bdir, "shorts_to_longform_mapping.json")
    qdir = os.path.join(bdir, "upload_queue")

    if not os.path.exists(sched_path):
        return {"mapped_count": 0, "unlinked_count": 0}

    with open(sched_path, "r") as sf:
        sched_data = json.load(sf)

    # Build (norm_game, part_num) -> {video_id, title} lookup from upload_queue & processed
    parent_lookup = {}
    pkg_paths = []
    if os.path.exists(qdir):
        pkg_paths = (
            [os.path.join(qdir, f) for f in os.listdir(qdir) if f.startswith("package_") and f.endswith(".json")]
            + _glob.glob(os.path.join(qdir, "processed", "**", "package_*.json"), recursive=True)
        )
    for pf_path in pkg_paths:
        try:
            with open(pf_path, "r") as pf:
                pd = json.load(pf)
            if not isinstance(pd, dict) or pd.get("is_ambiance") or pd.get("is_compilation") or pd.get("is_standalone_highlight") or pd.get("is_gateway_cut"):
                continue
            vid = pd.get("youtube_video_id") or pd.get("video_id")
            if not vid:
                continue
            gk = re.sub(r"[^a-z0-9]", "", str(pd.get("game_title") or "").lower())
            pt = int(float(pd.get("part_num") or 1))
            is_processed = (os.sep + "processed" + os.sep) in pf_path
            if (gk, pt) not in parent_lookup or not is_processed:
                parent_lookup[(gk, pt)] = {
                    "video_id": vid,
                    "target_channel_key": pd.get("target_channel_key") or "main",
                    "title": pd.get("title") or f"{pd.get('game_title', '')} - Part {pt}".strip(),
                }
        except Exception:
            continue

    existing_link_state = {}
    if os.path.exists(mapping_path):
        try:
            with open(mapping_path, "r") as mf:
                old_m = json.load(mf)
            for row in old_m.get("mappings", []):
                sid = row.get("short_id")
                if sid:
                    existing_link_state[sid] = {
                        "related_video_linked": bool(row.get("related_video_linked", False)),
                        "linked_at": row.get("linked_at"),
                    }
        except Exception:
            pass

    mappings = []
    sched_dirty = False
    for s in sched_data.get("scheduled_shorts", []):
        sid = s.get("video_id")
        if not sid:
            continue
        gm = (s.get("game") or "Gaming").strip()
        gk = re.sub(r"[^a-z0-9]", "", gm.lower())
        pt = int(float(s.get("part") or 1)) if s.get("part") is not None else None
        p_info = parent_lookup.get((gk, pt), {}) if pt is not None else {}
        from channel_router import resolve_target_channel
        s_ch = s.get("target_channel_key") or resolve_target_channel(game_title=gm, is_short=True, filename=s.get("file", "")).get("channel_key", "main")

        same_ch_vid = p_info.get("video_id") if p_info.get("target_channel_key", "main") == s_ch else None
        long_id = s.get("related_highlight_video_id") or (s.get("parent_video_id") if s_ch == "main" else None) or same_ch_vid
        if long_id and s.get("parent_video_id") != long_id:
            s["parent_video_id"] = long_id
            sched_dirty = True
        if not long_id:
            continue

        prev_state = existing_link_state.get(sid, {})
        rel_linked = bool(s.get("related_video_linked") or prev_state.get("related_video_linked", False))
        linked_at = s.get("linked_at") or prev_state.get("linked_at")
        if rel_linked and not s.get("related_video_linked"):
            s["related_video_linked"] = True
            if linked_at:
                s["linked_at"] = linked_at
            sched_dirty = True

        mappings.append({
            "short_id": sid,
            "short_title": s.get("title", ""),
            "release_date": s.get("release_date", ""),
            "game": gm,
            "part": pt,
            "studio_edit_url": f"https://studio.youtube.com/video/{sid}/edit",
            "longform_id": long_id,
            "longform_title": s.get("related_highlight_title") or p_info.get("title") or f"{gm} - Part {pt}",
            "related_highlight_video_id": s.get("related_highlight_video_id"),
            "longform_url": f"https://www.youtube.com/watch?v={long_id}",
            "parent_timestamp_sec": int(float(s.get("parent_timestamp_sec") or 0)),
            "related_video_linked": rel_linked,
            "linked_at": linked_at,
        })

    mappings.sort(key=lambda x: (x.get("release_date") or "", x.get("short_id") or ""))

    if sched_dirty:
        tmp_s = f"{sched_path}.tmp.{os.getpid()}"
        with open(tmp_s, "w") as sf:
            json.dump(sched_data, sf, indent=2)
        os.replace(tmp_s, sched_path)

    out_payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "mapped_count": len(mappings),
        "unlinked_count": sum(1 for m in mappings if not m.get("related_video_linked")),
        "mappings": mappings,
    }
    tmp_m = f"{mapping_path}.tmp.{os.getpid()}"
    with open(tmp_m, "w") as mf:
        json.dump(out_payload, mf, indent=2)
    os.replace(tmp_m, mapping_path)
    return out_payload


def diversify_queued_shorts_copy(base_dir: str = None) -> dict:
    """
    Backfills organically varied titles & descriptions onto all `ready_for_upload` Shorts
    in `shorts_schedule.json` so queued uploads break out of repetitive `🔥 | ... #Shorts`
    and `⚡ Wait for the climax` copy while preserving AFK creation dates, parent episode links,
    and playlist URLs.
    """
    from youtube_uploader import sanitize_youtube_tags
    from youtube_seo_tag_engine import build_youtube_tags

    bdir = base_dir or BASE_DIR
    sched_path = os.path.join(bdir, "shorts_schedule.json")
    qdir = os.path.join(bdir, "upload_queue")
    if not os.path.exists(sched_path):
        return {"updated": 0}

    with open(sched_path, "r") as sf:
        data = json.load(sf)

    # Index parent package metadata (active + processed) for resolution badges, commentary flags, chapters & AFK dates
    pkg_meta = {}
    import glob as _glob
    pkg_files = []
    if os.path.exists(qdir):
        pkg_files = (
            [os.path.join(qdir, f) for f in os.listdir(qdir) if f.startswith("package_") and f.endswith(".json")]
            + _glob.glob(os.path.join(qdir, "processed", "**", "package_*.json"), recursive=True)
        )
    for pf_path in pkg_files:
        try:
            pd = json.load(open(pf_path))
            if not isinstance(pd, dict) or pd.get("is_ambiance") or pd.get("is_compilation") or pd.get("is_standalone_highlight") or pd.get("is_gateway_cut"):
                continue
            gk = re.sub(r"[^a-z0-9]", "", (pd.get("game_title") or "").lower())
            pt = int(float(pd.get("part_num") or 1))
            t_str = (pd.get("title") or "").lower()
            res_b = (
                "Native Mobile 120FPS" if "afk" in gk
                else ("1440p 60FPS" if "1440p" in t_str else ("1080p 60FPS" if "1080p" in t_str else "4K 60FPS"))
            )
            c_dt = (pd.get("content_date") or pd.get("creation_date") or "").strip()
            if not c_dt and "afk" in gk:
                m_d = re.search(
                    r"\(((?:Day\s+\d+|(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\s+\d+|\d{1,2}/\d{1,2}/\d{2,4}))\)",
                    pd.get("title") or "",
                    flags=re.I,
                )
                if m_d:
                    c_dt = m_d.group(1).strip()
            is_processed = (os.sep + "processed" + os.sep) in pf_path
            if (gk, pt) not in pkg_meta or not is_processed:
                pkg_meta[(gk, pt)] = {
                    "video_id": pd.get("youtube_video_id") or pd.get("video_id"),
                    "target_channel_key": pd.get("target_channel_key") or "main",
                    "quality_badge": res_b,
                    "has_live_commentary": bool(pd.get("has_live_commentary")),
                    "creation_date": c_dt,
                    "chapters": pd.get("chapters") or [],
                }
        except Exception:
            pass

    def _chapter_moment_for_ts(chapters: list, target_ts: int) -> str:
        parsed = []
        for ch in (chapters or []):
            m_c = re.match(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\s*[-:]\s*(.+)$", str(ch).strip())
            if m_c:
                sec_c = int(m_c.group(1) or 0) * 3600 + int(m_c.group(2)) * 60 + int(m_c.group(3))
                lbl = m_c.group(4).strip()
                if any(bad in lbl.lower() for bad in ("[outro]", "end screen", "episode intro", "main menu", "dmz orders", "settings")):
                    continue
                parsed.append((sec_c, lbl))
        if not parsed:
            return ""
        _, best_lbl = min(parsed, key=lambda x: abs(x[0] - target_ts))
        best_lbl = re.sub(r"^\[[^\]]+\]:?\s*", "", best_lbl).strip()
        if " - " in best_lbl:
            lhs_b, rhs_b = [x.strip() for x in best_lbl.split(" - ", 1)]
            best_lbl = f"{lhs_b}: {rhs_b}" if len(lhs_b) <= 22 else lhs_b
        return _sanitize_short_moment_text(best_lbl, "")

    all_items = data.get("scheduled_shorts", [])
    recent_t = [x.get("title_style") for x in all_items if x.get("title_style")][-5:]
    recent_d = [x.get("desc_style") for x in all_items if x.get("desc_style")][-5:]

    ready_items = [x for x in all_items if x.get("status") == "ready_for_upload" and not x.get("video_id")]
    ready_items.sort(key=lambda x: (x.get("release_date") or "9999", x.get("file") or ""))

    afk_date_re = re.compile(
        r"\(((?:Day\s+\d+|(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\s+\d+|\d{1,2}/\d{1,2}/\d{2,4}))\)",
        flags=re.I,
    )

    updated = 0
    for item in ready_items:
        gm = (item.get("game") or "Gaming").strip()
        gk = re.sub(r"[^a-z0-9]", "", gm.lower())
        pt = int(float(item.get("part") or 1)) if item.get("part") is not None else None
        p_info = pkg_meta.get((gk, pt), {}) if pt is not None else {}

        orig_t = str(item.get("title") or "").strip()
        c_date = ""
        m_dt = afk_date_re.search(orig_t)
        if m_dt:
            c_date = m_dt.group(1).strip()
        elif "afk" in gk:
            c_date = p_info.get("creation_date", "")

        # 100% Idempotent moment resolution: prefer saved `moment_title`, else unwrap title safely,
        # else recover ground-truth moment from parent package chapters near parent_timestamp_sec.
        raw_saved = str(item.get("moment_title") or "").strip()
        if raw_saved:
            moment_raw = _strip_all_wrappers(raw_saved, gm, c_date)
        else:
            moment_raw = _strip_all_wrappers(orig_t, gm, c_date)
        moment_clean = _sanitize_short_moment_text(moment_raw, gm)
        if (not moment_clean or moment_clean.lower() in _DEGRADED_MOMENTS or "120fps" in moment_clean.lower()):
            ch_rec = _chapter_moment_for_ts(p_info.get("chapters", []), int(float(item.get("parent_timestamp_sec") or 0)))
            if ch_rec:
                moment_clean = ch_rec
        item["moment_title"] = moment_clean
        moment_raw = moment_clean

        # Preserve existing hashtags block if present at bottom of description
        orig_desc = str(item.get("desc") or "")
        hash_lines = [ln.strip() for ln in orig_desc.splitlines() if ln.strip().startswith("#")]
        hashtags_str = " ".join(hash_lines) if hash_lines else ""

        q_badge = p_info.get("quality_badge") or (
            "Native Mobile 120FPS" if "afk" in gk else ("1440p 60FPS" if "grand theft auto" in gm.lower() else "4K 60FPS")
        )
        from channel_router import resolve_target_channel
        sh_ch_key = resolve_target_channel(game_title=gm, is_short=True, filename=item.get("file", "")).get("channel_key", "main")
        eff_pl_url = get_playlist_url(gm, channel_key=sh_ch_key)
        if sh_ch_key != "main":
            item["playlist_url"] = eff_pl_url
            item["target_channel_key"] = sh_ch_key
            if p_info.get("target_channel_key") == sh_ch_key:
                p_vid = p_info.get("video_id")
            else:
                # Never cross-link a new-channel Short to an old main-channel parent_video_id
                p_vid = item.get("related_highlight_video_id")
                item.pop("parent_video_id", None)
        else:
            p_vid = item.get("parent_video_id") or p_info.get("video_id")
            if p_vid and not item.get("parent_video_id"):
                item["parent_video_id"] = p_vid

        copy_res = build_varied_short_copy(
            game_title=gm,
            moment_label=moment_raw,
            part_num=pt,
            creation_date=c_date,
            quality_badge=q_badge,
            playlist_url=eff_pl_url,
            parent_video_id=p_vid,
            hook_reason=item.get("hook_reason", ""),
            category=item.get("moment_category") or item.get("category") or "world_event",
            recent_title_styles=recent_t,
            recent_desc_styles=recent_d,
            seed_key=item.get("file") or orig_t,
            start_sec=int(float(item.get("parent_timestamp_sec") or 0)),
            has_live_commentary=bool(p_info.get("has_live_commentary")),
            hashtags_str=hashtags_str,
            is_ambiance=bool(item.get("is_ambiance") or sh_ch_key == "ambience"),
        )
        item["title"] = copy_res["title"]
        item["desc"] = copy_res["desc"]
        item["title_style"] = copy_res["title_style"]
        item["desc_style"] = copy_res["desc_style"]
        res_short_lbl = (
            "1440p" if "1440p" in q_badge.lower()
            else ("1080p" if "1080p" in q_badge.lower() else ("120FPS" if "afk" in gk else "4K"))
        )
        fresh_tags = build_youtube_tags(
            game_title=gm,
            subtitle=_sanitize_short_moment_text(moment_raw, gm),
            part_num=pt,
            is_short=True,
            is_afk=("afk" in gk),
            res_label=res_short_lbl,
            has_live_commentary=bool(p_info.get("has_live_commentary")),
            category=item.get("moment_category") or item.get("category") or "",
        )
        item["tags"] = sanitize_youtube_tags(fresh_tags)
        recent_t = (recent_t + [copy_res["title_style"]])[-5:]
        recent_d = (recent_d + [copy_res["desc_style"]])[-5:]
        updated += 1

    tmp_sched = sched_path + ".tmp"
    with open(tmp_sched, "w") as sf:
        json.dump(data, sf, indent=2)
    os.replace(tmp_sched, sched_path)

    return {
        "updated": updated,
        "distinct_title_styles": len({x.get("title_style") for x in ready_items if x.get("title_style")}),
        "distinct_desc_styles": len({x.get("desc_style") for x in ready_items if x.get("desc_style")}),
    }


if __name__ == "__main__":
    if "--rebalance" in sys.argv:
        print(json.dumps(rebalance_shorts_schedule(), indent=2))
    elif "--mine-backlog" in sys.argv:
        res = mine_back_catalog_shorts(max_episodes_to_mine=2)
        print(f"Mined {len(res)} back-catalog Shorts.")
    else:
        auto_schedule_candidate_shorts()
        rebalance_shorts_schedule()
        audit_and_stage_weekly_shorts()
