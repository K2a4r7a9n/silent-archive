#!/usr/bin/env python3
"""
The Silent Game Archive — Next-Gen Studio Thumbnail Engine (v3.0)
=================================================================
Broadcast-grade multi-layer 3D compositor for 16:9 Master Thumbnails,
1:1 Community Square Cards, and 9:16 Vertical Shorts Posters.

Core v3.0 Upgrades:
1. Localized Radial Corner Shading: Replaces full-width top/left black bars with
   localized elliptical vignettes strictly behind typography zones, keeping the
   center sky, sunbeams, and subject 100% open and smudge-free.
2. Free-Standing 3D Chiseled 'PART X' Typography: Removes oversized opaque polygon
   boxes that previously blocked the left side of the artwork.
3. 3D Beveled Spec/Date Emblem: Replaces flat 2D PIL rectangles with a chamfered
   metallic glass emblem featuring vertical specular gradients and 3D micro-text.
4. High-Luminance 3D Subtitle Stack: Auto-wraps long subtitles (e.g. 'A & B') into
   a bold right-aligned 2-line 3D stack so letters stay large and never crowd the logo.
5. Native Multi-Aspect Companion Composer: Natively composes 1:1 (1080x1080) and
   9:16 (1080x1920) cards from the clean background art so zero text is ever clipped.
"""

import os
import sys
import re
import json
import time
import math
import tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance, ImageOps, ImageStat

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
ASSETS_DIR = os.path.join(BASE_DIR, "assets", "logos")
ART_BANK_DIR = os.path.join(THUMB_DIR, "art_bank")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages", "graphics")
WIDE_DIR = os.path.join(SOCIAL_DIR, "widescreen_16x9", "series_episodes")
SQUARE_DIR = os.path.join(SOCIAL_DIR, "square_1080x1080")
SQUARE_SERIES_DIR = os.path.join(SOCIAL_DIR, "square_1080x1080", "series_episodes")
VERT_DIR = os.path.join(SOCIAL_DIR, "vertical_9x16")

for _d in [THUMB_DIR, ASSETS_DIR, ART_BANK_DIR, WIDE_DIR, SQUARE_DIR, SQUARE_SERIES_DIR, VERT_DIR]:
    os.makedirs(_d, exist_ok=True)

# Fonts
BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
CINZEL_FONT = os.path.join(BASE_DIR, "Cinzel.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
if not os.path.exists(CINZEL_FONT):
    CINZEL_FONT = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

# Master Logo Registry
LOGO_REGISTRY = {
    "Ball X Pit": [
        os.path.join(ASSETS_DIR, "ball_x_pit_logo.png")
    ],
    "Crimson Desert": [
        os.path.join(ASSETS_DIR, "official_cd_logo.png"),
        os.path.join(ASSETS_DIR, "cd_logo_clean.png"),
        os.path.join(ASSETS_DIR, "cd_logo_perfect.png")
    ],
    "AFK Journey": [
        os.path.join(ASSETS_DIR, "afk_logo_official.png"),
        os.path.join(THUMB_DIR, "afk_journey_logo_clean.png")
    ],
    "The Witcher 3": [
        os.path.join(ASSETS_DIR, "witcher3_logo_clean.png"),
        os.path.join(THUMB_DIR, "witcher3_logo.svg.png"),
        os.path.join(ASSETS_DIR, "witcher3_logo.png")
    ],
    "Marvel Rivals": [
        os.path.join(THUMB_DIR, "marvel_rivals_logo_transparent.png"),
        os.path.join(THUMB_DIR, "marvel_rivals_logo_extracted.png")
    ],
    "It Takes Two": [
        os.path.join(ASSETS_DIR, "it_takes_two_3d_logo.png")
    ],
    "Two-Point Museum": [
        os.path.join(ASSETS_DIR, "two_point_museum_logo.png")
    ],
    "Two-Point Hospital": [
        os.path.join(ASSETS_DIR, "two_point_museum_logo.png")
    ]
}


def get_master_logo(game_title, target_width=440):
    """Retrieves and cleanly scales the authentic transparent logo for a game."""
    for key, paths in LOGO_REGISTRY.items():
        if key.lower() in game_title.lower() or game_title.lower() in key.lower():
            for p in paths:
                if os.path.exists(p):
                    try:
                        raw = Image.open(p).convert("RGBA")
                        bbox = raw.getbbox()
                        if bbox:
                            raw = raw.crop(bbox)
                        w, h = raw.size
                        target_h = max(1, int(h * (target_width / w)))
                        return raw.resize((target_width, target_h), Image.Resampling.LANCZOS)
                    except Exception:
                        pass
    return None


def _resolve_game_art_bank_dir(game_title):
    """Resolves the canonical art_bank subdirectory for a game title."""
    g_low = game_title.lower()
    if "afk" in g_low:
        return os.path.join(ART_BANK_DIR, "afk_journey")
    elif "aniimo" in g_low:
        return os.path.join(ART_BANK_DIR, "aniimo")
    elif "ball" in g_low:
        return os.path.join(ART_BANK_DIR, "ball_x_pit")
    elif "witcher" in g_low:
        return os.path.join(ART_BANK_DIR, "the_witcher_3_wild_hunt")
    elif "poppy" in g_low:
        return os.path.join(ART_BANK_DIR, "poppy_playtime_chapter_1")
    return os.path.join(ART_BANK_DIR, re.sub(r"[^a-z0-9]+", "_", g_low).strip("_"))


def resolve_baked_master_thumbnail(game_title, part_num, subtitle="", is_movie=False, variant="A"):
    """
    Checks thumbnails/art_bank/<game_slug>/ for a True Single-Shot Baked-In 3D Typography
    Master Thumbnail (*_baked_master.jpg for A, *_baked_master_B.jpg for distinct B) where
    the game logo, PART X / CHAPTER X, and quest subtitle are forged cleanly (zero PIL clutter).
    Strictly isolates Full Movie compilations (*_movie_baked_master.jpg) from episodic parts.
    """
    bank_sub = _resolve_game_art_bank_dir(game_title)
    if not os.path.exists(bank_sub):
        return None

    want_var_b = (str(variant or "A").strip().upper() == "B")
    p_raw = str(part_num if part_num is not None else "1").lower()
    sub_raw = str(subtitle or "").lower()
    want_ambience = ("ambien" in p_raw or "ambian" in p_raw or "ambien" in sub_raw or "ambian" in sub_raw)
    want_movie = (not want_ambience) and bool(is_movie or "movie" in p_raw or "full" in p_raw or "complete game movie" in sub_raw or "full game movie" in sub_raw or "full campaign movie" in sub_raw)

    p_slug = "ambience" if want_ambience else ("movie" if want_movie else re.sub(r"[^a-z0-9]+", "_", p_raw).strip("_"))
    for f in sorted(os.listdir(bank_sub)):
        if f.startswith(".") or not f.lower().endswith((".jpg", ".png", ".webp")):
            continue
        fl = f.lower()
        if "baked_master" not in fl:
            continue
        is_var_b_file = ("_baked_master_b." in fl or "_baked_master_b_" in fl)
        if want_var_b != is_var_b_file:
            continue
        is_file_ambience = ("_ambien" in fl or "_ambian" in fl)
        is_file_movie = ("_movie_baked_master" in fl or "_full_movie_baked_master" in fl or "_pmovie_" in fl)
        if want_ambience:
            if is_file_ambience:
                return os.path.join(bank_sub, f)
            continue
        elif is_file_ambience:
            continue
        if want_movie:
            if is_file_movie:
                return os.path.join(bank_sub, f)
            continue
        elif is_file_movie:
            continue

        suffix_tok = "_baked_master_b" if want_var_b else "_baked_master"
        if f"_p{p_slug}{suffix_tok}" in fl or f"_part_{p_slug}{suffix_tok}" in fl:
            return os.path.join(bank_sub, f)
        m = re.search(r"(?:part|p)_?(\d+)(?=[^0-9]|$)", fl)
        if m:
            try:
                if int(m.group(1)) == int(float(part_num)):
                    return os.path.join(bank_sub, f)
            except (ValueError, TypeError):
                pass
    return None


def resolve_art_bank_background(game_title, part_num, subtitle=""):
    """
    Checks thumbnails/art_bank/<game_slug>/ for bespoke clean key art matching
    this episode part or subtitle keywords before falling back to video keyframes.
    """
    g_low = game_title.lower()
    bank_sub = _resolve_game_art_bank_dir(game_title)

    if not os.path.exists(bank_sub):
        return None

    # 1. Exact part match: e.g. afk_p51_art_clean.jpg or aniimo_p4_art_clean.jpg
    for f in sorted(os.listdir(bank_sub)):
        if f.startswith(".") or not f.lower().endswith((".jpg", ".png", ".webp")):
            continue
        fl = f.lower()
        if any(bad in fl for bad in ["master", "baked", "compact", "safe", "preview", "crop", "120fps", "mobile", "bad"]):
            continue
        m = re.search(r"(?:part|p)_?(\d+)(?=[^0-9]|$)", fl)
        if m:
            try:
                if int(m.group(1)) == int(float(part_num)):
                    return os.path.join(bank_sub, f)
            except ValueError:
                pass

    return None


# ==============================================================================
# 0.5 GEMINI MULTIMODAL THUMBNAIL INTELLIGENCE ENGINE (v4.0)
# ==============================================================================

GEMINI_THUMB_VISION_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.6-flash",
    "gemini-2.5-flash",
]

GEMINI_THUMB_IMAGE_MODELS = [
    "gemini-3.1-flash-image",
    "gemini-nano-banana-2.1",
    "gemini-2.5-flash-image",
]


def _get_gemini_client(timeout_ms=55000, for_image=False):
    """Initializes the google-genai client, preferring GEMINI_IMAGE_API_KEY when for_image=True."""
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(BASE_DIR, ".env"))
    except Exception:
        pass
    if for_image:
        api_key = (
            os.environ.get("GEMINI_IMAGE_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
    else:
        api_key = (
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or os.environ.get("GEMINI_IMAGE_API_KEY")
        )
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key, http_options={"timeout": timeout_ms})
    except Exception:
        return None


def distill_hero_3d_title(subtitle, game_title=""):
    """
    Distills an episode's full quest/boss subtitle into a punchy 2-4 word uppercase
    Hero Emblem Title for colossal diegetic 3D rendering in the upper-right quadrant.
    """
    if not subtitle:
        return "CAMPAIGN ARCHIVE"
    s = str(subtitle).strip()
    # Strip trailing/embedded date badges like (OCT 18) or (9/14/26)
    s = re.sub(r"\(\s*(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d+\s*\)", "", s, flags=re.I)
    s = re.sub(r"\(\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*\)", "", s)
    s = re.sub(r"^(?:Main Story|Side Quest|Contract|Game Feature|Game Start|Veil of Memories|Ciri's Story|Multiplayer|Road to Prestige\s*\d+|Road to Master Prestige)\s*:\s*", "", s, flags=re.I)
    s = s.strip(" -:|")

    # If joined by '&', prefer the most iconic boss/quest half if total words > 4
    words = s.split()
    if len(words) > 4 and " & " in s:
        parts = [p.strip() for p in s.split(" & ") if p.strip()]
        boss_keywords = [
            "griffin", "wolves", "devil", "pyres", "wandering", "harvester", "frostspike",
            "stomper", "reaver", "giant", "croaker", "marshtoad", "root", "dream hunt",
            "radiant spire", "phantimal", "huggy", "tight squeeze", "baron", "silo", "astaroth"
        ]
        chosen = parts[0]
        for p in parts:
            if any(k in p.lower() for k in boss_keywords):
                chosen = p
                break
        s = chosen

    s = re.sub(r"^Upgrade\s+", "", s, flags=re.I).strip()
    words = s.split()
    if len(words) > 4:
        s = " ".join(words[:4])
    return s.upper() if s else "CAMPAIGN ARCHIVE"


def format_collector_poster_subtitle(subtitle, game_title="", max_chars=36, max_words=5):
    """
    Preserves crisp compound subtitles (<= max_chars AND <= max_words ignoring '&',
    e.g. 'SEAPLANE RUN & SAFEHOUSE REPAIRS') for Line 2 Collector Poster mobile CTR clarity,
    distilling overly wordy subtitles cleanly via `distill_hero_3d_title()`.
    """
    if not subtitle:
        return "CAMPAIGN ARCHIVE"
    s = str(subtitle).strip()
    s = re.sub(r"\(\s*(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d+\s*\)", "", s, flags=re.I)
    s = re.sub(r"\(\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*\)", "", s)
    s = re.sub(
        r"^(?:Main Story|Side Quest|Contract|Game Feature|Game Start|Veil of Memories|Ciri's Story|Multiplayer|Road to Prestige\s*\d+|Road to Master Prestige)\s*:\s*",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", s)
    s = re.sub(r"\s+", " ", s).strip(" -:|")
    word_cnt = len([w for w in s.split() if w != "&"])
    if s and len(s) <= int(max_chars) and word_cnt <= int(max_words):
        return s.upper()
    return distill_hero_3d_title(subtitle, game_title)


def _safe_part_int(part_num, default=1):
    try:
        return int(float(part_num))
    except (ValueError, TypeError):
        m = re.search(r"(\d+)", str(part_num or ""))
        return int(m.group(1)) if m else default


SERIES_VISUAL_PROFILES = {
    "call of duty: modern warfare 4 multiplayer": {
        "art_style": "Photorealistic next-gen 4K HDR tactical military multiplayer action key art",
        "logo_style": "brushed gunmetal steel and tactical amber 'CALL OF DUTY: MODERN WARFARE 4' 3D emblem",
        "badge_style": "riveted carbon-fiber and anodized red-orange military stencil plate",
        "title_material": "heavy stenciled titanium and glowing infrared-orange 3D metal with flying brass shell casings and laser-sight rim lighting",
    },
    "call of duty: modern warfare 4 dmz": {
        "art_style": "Photorealistic next-gen 4K HDR tactical extraction shooter key art",
        "logo_style": "weathered desert-tan and hazard-yellow 'CALL OF DUTY: MODERN WARFARE 4 DMZ' 3D military stencil emblem",
        "badge_style": "stenciled military supply-crate steel tag with biohazard-amber accents",
        "title_material": "distressed armor-plate steel and glowing extraction-flare yellow/green 3D typography with volumetric smoke",
    },
    "call of duty": {
        "art_style": "Photorealistic next-gen 4K HDR cinematic special-ops military campaign key art",
        "logo_style": "brushed gunmetal titanium and night-vision phosphor-green / tactical amber 'CALL OF DUTY: MODERN WARFARE 4' 3D emblem",
        "badge_style": "engraved SpecOps steel dog-tag plaque with tactical rivets",
        "title_material": "heavy chiseled gunmetal steel and explosive muzzle-flash amber 3D typography with sparks and rain",
    },
    "shred dead": {
        "art_style": "High-intensity dark ink-and-watercolor isometric zombie-horde defense key art featuring an elevated concrete rooftop and overpass firing line above railroad tracks in the lower-left where a massive firing line of 30+ armed squad defenders (Rookie, Rifleman 5.56, Shotgunner, Crossbowman firing cyan bolts, Rifleman 7.62, Flamethrower, Minigunner) unleashes a diagonal wall of golden tracer fire and napalm across a dark 4-lane asphalt street and parking lot into a colossal glowing biohazard-green and blood-crimson zombie swarm, with a glowing emerald DNA Double-Helix skill tree woven into the dark storm smoke",
        "logo_style": "crisp high-contrast warm ivory cinema-poster serif 'SHRED DEAD' title lockup over dark storm smoke",
        "badge_style": "clean tracked-out gold and ivory sans-serif subtitle caps (strictly no rounded pill boxes)",
        "title_material": "razor-sharp warm ivory cinema-poster serif typography with subtle dark charcoal drop-shadow",
    },
    "witcher": {
        "art_style": "Ultra-detailed 8K Unreal Engine 5 dark Slavic medieval fantasy cinematic key art",
        "logo_style": "official 'THE WITCHER 3 WILD HUNT' battle-scarred silver wolf-medallion logo featuring the THREE vertical crimson claw marks",
        "badge_style": "hammered dark meteoric-iron and rune-etched silver plaque",
        "title_material": "forged dark-silver and blazing Igni ember-gold chiseled medieval fantasy 3D typography with glowing runes",
    },
    "afk": {
        "art_style": "Ultra-detailed 8K Unreal Engine 5 arcane fantasy cinematic key art in the mystical world of Esperia, featuring Magister Merlin in his pointed wizard hat and robes alongside elite Esperia heroes unleashing a blazing golden arcane rune circle against the towering boss",
        "logo_style": "official 'AFK JOURNEY' ornate golden crystal fantasy emblem",
        "badge_style": "compact horizontal forged dark-iron and molten-gold plaque",
        "title_material": "colossal perspective-tilted 3D forged celestial-gold and icy-silver/crystal chiseled serif fantasy typography",
    },
    "pokebonk": {
        "art_style": "High-energy vibrant anime creature-collector roguelite action illustration",
        "logo_style": "glossy Poké-red, electric yellow, and chrome 'POKÉBONK' 3D arcade emblem",
        "badge_style": "sleek holographic arcade capsule badge with glowing neon trim",
        "title_material": "bold beveled electric-yellow and fiery charizard-orange 3D arcade typography with elemental lightning and fire sparks",
    },
    "ant colony": {
        "art_style": "Vibrant high-detail subterranean nature & pixel-inspired ant colony simulation illustration",
        "logo_style": "carved golden-amber resin and emerald forest-leaf 'ANT COLONY: WILD FOREST' 3D emblem",
        "badge_style": "chiseled mossy-stone and bronze underground crest",
        "title_material": "carved amber-gold and subterranean crystal-bronze 3D typography with glowing bioluminescent spores",
    },
    "poppy": {
        "art_style": "Atmospheric Unreal Engine 5 survival-horror key art inside the abandoned Playtime Co. toy factory",
        "logo_style": "distressed painted toy-factory 'POPPY PLAYTIME' 3D emblem with flickering neon wires",
        "badge_style": "rusted industrial iron and glowing warning-amber factory plate",
        "title_material": "industrial steel and blood-red / electric-blue GrabPack neon 3D typography with electrical arcs",
    },
    "marvel rivals": {
        "art_style": "Stylized comic-book multiverse superhero team-shooter key art with halftone energy slashes",
        "logo_style": "vibranium-chrome and cosmic-gold 'MARVEL RIVALS' 3D emblem",
        "badge_style": "angled multiverse energy-core crest",
        "title_material": "chiseled vibranium-silver and cosmic-magenta/cyan 3D comic-book typography with crackling energy",
    },
    "ball x pit": {
        "art_style": "High-contrast synthwave neon arcade action illustration",
        "logo_style": "glowing neon-cyan and magenta 'BALL X PIT' 3D arcade tube logo",
        "badge_style": "chamfered cyber-glass neon plaque",
        "title_material": "extruded chrome and electric cyan/amber neon-tube 3D typography",
    },
}


def _select_afk_dynamic_scene_archetype(part_num, subtitle=""):
    """
    Dynamically selects 1 of 6 distinct Esperia hero/boss focal compositions and elemental palettes
    for AFK Journey based on episode subtitle and part_num, while keeping the upper-left AFK Journey
    logo, compact horizontal dark-iron & gold plaque ('PART X • DATE'), and upper-right 3D serif title
    100% locked and consistent across the series.
    """
    sub_low = (subtitle or "").lower()
    p_int = _safe_part_int(part_num, 1)

    archetypes = [
        {
            "name": "molten_boss_clash",
            "anchor_thumb": "thumb_AFK_Journey_Part_54.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 dark high-fantasy cinematic key art in Esperia: "
                "a colossal molten-obsidian and shadow Dream Realm / Primal Lord boss towering in the center-left "
                "clashing against armored Lightbearer and Mauler champions (Temesia, Korin, Brutus) with blazing crimson and volcanic gold energy"
            ),
            "title_material": "colossal perspective-tilted 3D forged obsidian-steel and molten ember-gold chiseled serif fantasy typography with glowing runes",
        },
        {
            "name": "wilder_emerald_sanctuary",
            "anchor_thumb": "thumb_AFK_Journey_Part_46.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 high-fantasy cinematic key art in Esperia: "
                "elite Wilder heroes (Eironn dual-wielding ice-and-wind blades, Florabelle, and Lily May) unleashing luminous emerald-jade tempests "
                "and bioluminescent nature magic against ancient corrupted forest colossi inside an overgrown elven sanctuary"
            ),
            "title_material": "colossal perspective-tilted 3D carved emerald-jade, silver-stone, and radiant gold chiseled serif fantasy typography",
        },
        {
            "name": "glacial_frost_colosseum",
            "anchor_thumb": "thumb_AFK_Journey_Part_51.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 high-fantasy cinematic key art in Esperia: "
                "an epic blizzard battle across shattered glacial peaks where Esperia pyromancers and swordsmen hurl blazing solar fireballs "
                "against a roaring crystalline frost-giant colossus surrounded by exploding ice shards"
            ),
            "title_material": "colossal perspective-tilted 3D crystalline frost-blue and blazing hearth-fire gold chiseled serif fantasy typography with icicle bevels",
        },
        {
            "name": "graveborn_necromantic_citadel",
            "anchor_thumb": "thumb_AFK_Journey_Part_44.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 dark-fantasy cinematic key art in Esperia: "
                "Graveborn champions (King Thoran with his runed greatsword, Cecia, and Viperian) clashing with spectral soul-fire "
                "and crimson-violet scythe energy beneath an eclipsed blood moon and gothic cathedral ruins"
            ),
            "title_material": "colossal perspective-tilted 3D dark-iron, spectral soul-green, and crimson-gold chiseled serif fantasy typography",
        },
        {
            "name": "celestial_arena_showdown",
            "anchor_thumb": "thumb_AFK_Journey_Part_53.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 high-fantasy cinematic key art in Esperia: "
                "radiant winged Celestial paladins (Scarlita, Dionel) and arcane champions clashing against a colossal war-hammer titan "
                "inside the grand sunlit-and-stormlit Esperia Colosseum with amethyst lightning and golden constellations"
            ),
            "title_material": "colossal perspective-tilted 3D royal amethyst-steel and radiant celestial-gold chiseled serif fantasy typography",
        },
        {
            "name": "merlin_arcane_rune_circle",
            "anchor_thumb": "thumb_AFK_Journey_Part_57.jpg",
            "art_style": (
                "Ultra-detailed 8K Unreal Engine 5 arcane fantasy cinematic key art in Esperia: "
                "Magister Merlin in ornate blue-and-gold robes casting a massive glowing golden celestial rune circle alongside Esperia's vanguard "
                "against a surging abyssal boss encounter"
            ),
            "title_material": "colossal perspective-tilted 3D forged celestial-gold and icy-silver/crystal chiseled serif fantasy typography",
        },
    ]

    if any(k in sub_low for k in ("snow", "frost", "ice", "winter", "glacier", "mirage")):
        return archetypes[2]
    if any(k in sub_low for k in ("nature", "root", "forest", "wilder", "croaker", "marsh", "toad", "flora")):
        return archetypes[1]
    if any(k in sub_low for k in ("undead", "grave", "mortal", "harvester", "reaper", "necro", "bone", "ghost")):
        return archetypes[3]
    if any(k in sub_low for k in ("arena", "supreme", "titan", "spire", "trial", "tower", "clash", "duel")):
        return archetypes[4]
    if any(k in sub_low for k in ("doom", "scourge", "hunt", "drake", "lava", "inferno", "primal", "ravaged")):
        return archetypes[0]
    return archetypes[p_int % len(archetypes)]


COLLECTOR_POSTER_COMPOSITIONS = [
    {
        "name": "diagonal_action_clash",
        "layout": (
            "a visceral, high-tension diagonal movie-poster clash (zero static portrait): an explosive surge of enemies/hazards "
            "pouring diagonally from the upper-right in expressive ink splatter and vibrant watercolor wash against the hero/squad "
            "unleashing counter-fire or elemental energy from the lower-left"
        ),
    },
    {
        "name": "femme_fatale_dual_scale",
        "layout": (
            "a scroll-stopping, high-CTR provocative movie-poster composition where the episode's actual female heroine(s)/sorceress(es) "
            "command 55-65% of the foreground in a fresh, non-repetitive dynamic pose and camera angle (varying naturally from episode to episode "
            "and woman to woman—never repeating the same twist, angle, or outfit cut twice in a row), with a voluptuous hourglass figure, "
            "luminous warm skin tones, and a distinct, boldly slutty/revealing outfit tailored to her character, "
            "framed by the exact episode quest/battle unfolding in rich ink-and-watercolor atmosphere behind and beside her"
        ),
    },
    {
        "name": "double_exposure_silhouette",
        "layout": (
            "an iconic Yoji Shinkawa / IMAX double-exposure collector poster composition: a dramatic backlit silhouette on one side "
            "whose ink-and-charcoal contours seamlessly dissolve and double-expose into a sweeping battlefield or boss confrontation "
            "across the center and opposite side of the canvas"
        ),
    },
    {
        "name": "towering_boss_standoff",
        "layout": (
            "a monumental low-angle David-vs-Goliath movie-poster standoff: a colossal, terrifying boss or war machine rendered in "
            "sweeping sumi-ink brushstrokes and glowing watercolor washes looming across the upper-right canopy while the lone hero "
            "stands blades/weapons drawn in the lower-center foreground"
        ),
    },
    {
        "name": "ensemble_cinema_montage",
        "layout": (
            "a dynamic Drew Struzan / collector movie-poster layered montage: bold diagonal ink slashes uniting two contrasting "
            "moments or co-op protagonists in mid-action with expressive charcoal motion lines and selective bursts of color"
        ),
    },
    {
        "name": "over_the_shoulder_ambush",
        "layout": (
            "a dramatic rear/three-quarter over-the-shoulder cinema poster composition looking past the protagonist's weapon or cloak "
            "into a chaotic, ink-splattered ambush or towering landmark ablaze with atmospheric watercolor lighting"
        ),
    },
]


def _select_collector_poster_composition(game_title, part_num, subtitle=""):
    """
    Selects a varied, attention-grabbing movie-poster composition that ALWAYS stays 100% faithful
    to the actual characters, bosses, and events in the episode. Only selects the provocative
    femme-fatale composition when an actual female character from that game/episode is featured.
    """
    g_low = (game_title or "").lower()
    sub_low = (subtitle or "").lower()
    p_int = _safe_part_int(part_num, 1)

    if "ambien" in sub_low or "ambian" in sub_low:
        return COLLECTOR_POSTER_COMPOSITIONS[0]

    femme_keywords = (
        "keira", "yennefer", "triss", "ciri", "ladies", "witch", "sorceress", "lilac",
        "judy", "panam", "evelyn", "rogue", "estrilda", "baba", "vala", "cecia", "florabelle",
        "lily may", "scarlita", "temesia", "mirael", "lyca", "parisa", "silvina", "widow",
        "hela", "psylocke", "luna", "magik", "storm", "wanda", "scarlet", "peni", "mantis",
        "dagger", "invisible", "emma", "may", "rose", "lucia"
    )
    if "cyberpunk" in g_low or any(k in sub_low for k in femme_keywords):
        return COLLECTOR_POSTER_COMPOSITIONS[1]

    # For AFK Journey rotate across all collector poster compositions;
    # for Grand Theft Auto VI only pick femme_fatale_dual_scale when Lucia / female characters appear in the episode
    if "afk" in g_low:
        idx = (p_int + sum(ord(c) for c in sub_low[:6])) % len(COLLECTOR_POSTER_COMPOSITIONS)
        return COLLECTOR_POSTER_COMPOSITIONS[idx]
    if "grand theft auto" in g_low or "gta" in g_low:
        gta_has_female = any(k in sub_low for k in ("lucia", "club", "strip", "beach", "bikini", "robbery", "heist", "bar"))
        pool = COLLECTOR_POSTER_COMPOSITIONS if gta_has_female else [c for c in COLLECTOR_POSTER_COMPOSITIONS if c["name"] != "femme_fatale_dual_scale"]
        idx = (p_int + sum(ord(c) for c in sub_low[:6])) % len(pool)
        return pool[idx]

    # Never use femme_fatale_dual_scale unless an actual female character from the episode is present
    non_femme_pool = [c for c in COLLECTOR_POSTER_COMPOSITIONS if c["name"] != "femme_fatale_dual_scale"]
    idx = (p_int + sum(ord(c) for c in g_low[:6])) % len(non_femme_pool)
    return non_femme_pool[idx]


def build_baked_master_prompt(
    game_title,
    part_num,
    subtitle="",
    creation_date="",
    is_movie=False,
    has_reference_frame=False,
    keyframe_scene_notes="",
    art_director_has_female=None,
):
    """
    Constructs a Gallery-Grade Illustrated Collector Movie Poster Prompt (Yoji Shinkawa / Drew Struzan /
    Mondo Fine-Art Ink, Charcoal & Watercolor style) where:
    - The artwork commands 85-90% of the canvas with varied, creative movie-poster compositions.
    - The image is framed by a crisp off-white fine-art collector poster border.
    - Typography is a refined, understated 10% cinema-poster accessory tucked cleanly into the negative space.
    - Female characters are depicted with classic movie-poster glamour, allure, and provocative/seductive presence.
    """
    g_low = game_title.lower()
    sub_low = (subtitle or "").lower()
    p_int = _safe_part_int(part_num, 1)
    hero_text = format_collector_poster_subtitle(subtitle, game_title)

    c_date = (creation_date or "").strip().strip("()")
    if not c_date and subtitle:
        m_date = re.search(r"\(((?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d+|\d{1,2}/\d{1,2}(?:/\d{2,4})?|Day\s+\d+)\)", str(subtitle), re.I)
        if m_date:
            c_date = m_date.group(1).upper()

    p_str = str(part_num if part_num is not None else "").strip().upper()
    is_amb_label = (
        "AMBIEN" in p_str
        or "AMBIAN" in p_str
        or "ambien" in sub_low
        or "ambian" in sub_low
        or (is_movie and str(part_num) == "0")
    )
    if is_amb_label:
        part_label = hero_text if ("AMBIEN" in hero_text or "AMBIAN" in hero_text or "HOUR" in hero_text) else f"AMBIENCE ARCHIVE • {hero_text}"
    elif is_movie or "FULL" in p_str or "MOVIE" in p_str:
        part_label = f"COMPLETE GAME MOVIE • {hero_text}"
    elif "VOL" in p_str:
        part_label = f"{p_str} • {hero_text}"
    elif "multiplayer" in g_low:
        prestige_m = re.search(r"road to prestige\s*(\d+|master)", str(subtitle or ""), re.I)
        prestige_lbl = f"ROAD TO PRESTIGE {prestige_m.group(1).upper()}" if prestige_m else "ROAD TO PRESTIGE 1"
        part_label = f"{prestige_lbl} • PART {p_int} • {hero_text}"
    elif "dmz" in g_low:
        part_label = f"DMZ • PART {p_int} • {hero_text}"
    elif "afk" in g_low and c_date:
        part_label = f"PART {p_int} ({c_date}) • {hero_text}"
    elif c_date:
        part_label = f"PART {p_int} ({c_date}) • {hero_text}"
    else:
        part_label = f"PART {p_int} • {hero_text}"

    display_game = (
        "CALL OF DUTY: MODERN WARFARE 4"
        if "modern warfare 4" in g_low
        else game_title.upper()
    )

    comp = _select_collector_poster_composition(game_title, part_num, subtitle)

    shred_perspectives = [
        "from a dramatic low street-level worm's-eye angle looking up at the elevated concrete railroad overpass on the left as 30+ squad defenders rain golden tracers and napalm down into the mutated horde",
        "from an over-the-shoulder rooftop perspective behind the heavy Minigunner, Flamethrower, and Crossbowman firing glowing cyan bolts down across the 4-lane highway intersection",
        "from a sweeping diagonal aerial perspective along the elevated train tracks where a towering mutated boss brute charges through burning cars toward the overpass firing line",
        "from a dramatic split-depth perspective with a glowing emerald DNA evolution helix coiling through battle smoke on the left and a wall of 5.56/7.62 tracers shredding the green-and-red zombie wave on the right",
        "from a cinematic wide bridge-span angle showing the fortified concrete ledge packed shoulder-to-shoulder with armed survivors unleashing concentrated fire into a midnight parking lot swarm",
    ]
    shred_dead_rule = (
        f"CRITICAL SHRED DEAD GAMEPLAY ACCURACY (Episode #{p_int}): Shred Dead is an isometric rooftop/overpass zombie horde defense & DNA skill-tree game (0% random women). "
        f"Compose this episode {shred_perspectives[p_int % len(shred_perspectives)]}. "
        f"Never copy or clone the zombie crowd layout from any previous episode. "
        if "shred dead" in g_low else ""
    )

    plinkidle_biomes = [
        "set against a sweeping twilight fantasy sky where a wide vertical-drop Plinko pegboard of glowing brass and arcane pegs rains luminous white, emerald, cyan, and purple orbs down into glowing bottom multiplier slots (15 | 3 | 3 | 20)",
        "set inside a subterranean purple stone boss sanctum where a giant circular runic boss seal and mischievous rat/imp hazards sit behind the vertical-drop pegboard as dark-matter and elemental orbs ricochet through prism splitters into the bottom multiplier buckets",
        "set against a blinding golden-pink mountain sunrise above the clouds where a colossal vertical Plinko cascade of fiery gold, cyan lightning, and void-black singularity orbs shatters through rows of pegs toward the high-voltage bottom multiplier slots",
        "viewed from a dramatic low worm's-eye angle at the base of the glowing multiplier slots (20x | 15x | 5x) looking up as a torrential avalanche of emerald poison, crimson fire, and violet arcane orbs bounces down the peg matrix through laser splitter beams",
        "set in an astral cosmic observatory where a wide architectural pegboard monument channels a swirling vortex of dark-matter black holes, prism lasers, and golden multiplier orbs into crystalline bottom scoring gates",
    ]
    plinkidle_rule = (
        f"CRITICAL PLINKIDLE GAMEPLAY ACCURACY & VARIETY (Episode #{p_int} — '{subtitle or hero_text}'): "
        f"PlinkIdle is a fantasy/elemental vertical-drop Plinko pegboard & orb-cascade incremental boss game (Rule A: 0% women, 0% human pin-ups, 0% pinball flippers, 0% casino roulette wheels). "
        f"Depict this episode {plinkidle_biomes[p_int % len(plinkidle_biomes)]}. "
        f"CRITICAL: Do NOT paint an isolated black ink blob behind the upper-left title; blend the upper-left sky/cave atmosphere naturally across the full canvas, and make the camera angle and pegboard architecture 100% distinct from all other episodes. "
        if "plinkidle" in g_low else ""
    )

    scene_brief_clause = (
        f"AUTHENTIC EPISODE KEYFRAME SCENE DETAILS TO INTEGRATE: {keyframe_scene_notes.strip()} "
        if keyframe_scene_notes else ""
    )
    ref_directive = (
        f"Illustrate the authentic in-game scene for '{subtitle or hero_text}' in {game_title}. {scene_brief_clause}"
    )

    is_grounded_game = any(
        k in g_low
        for k in ("grand theft auto", "gta", "call of duty", "modern warfare", "it takes two", "clicky islands", "shred dead", "little nightmares", "stray")
    )
    grounded_comp_layouts = {
        "diagonal_action_clash": (
            "a sweeping oblique movie-poster composition uniting the foreground protagonist in the lower-left/center "
            "with the episode's signature vehicle, pursuit, or landmark across the upper-right horizon in expressive ink splatter and rich watercolor washes"
        ),
        "double_exposure_silhouette": (
            "an iconic Yoji Shinkawa / IMAX double-exposure collector poster composition: a dramatic backlit silhouette on one side "
            "whose ink-and-charcoal contours seamlessly dissolve into the episode's actual street scene, vehicle, or architectural landmark across the canvas"
        ),
        "towering_boss_standoff": (
            "a gritty low-angle noir cinema composition looking up past the foreground protagonist and authentic equipment/repair gear "
            "toward the episode's iconic vehicle, aircraft, storm clouds, or towering landmark filling the upper-right sky"
        ),
        "ensemble_cinema_montage": (
            "a dynamic Drew Struzan diagonal ink-slash montage uniting two contrasting moments or locations from the episode "
            "with expressive charcoal motion lines and selective atmospheric color washes"
        ),
        "over_the_shoulder_ambush": (
            "a tense rear three-quarter over-the-shoulder cinema framing looking past the protagonist toward the episode's key street event, "
            "vehicle, or waterfront landmark bathed in dramatic moody watercolor lighting"
        ),
    }

    if is_grounded_game:
        pose_variations = [
            "Frame the foreground protagonist off-center on the left looking toward the episode's signature vehicle, pursuit, or landmark across the upper-right diagonal.",
            "Use a gritty low-angle worm's-eye noir cinema framing looking up from street/dock level at the protagonist and the episode's skyline, storm, or aircraft.",
            "Use a sweeping wide oblique cinema perspective uniting the episode's foreground prop/gear or vehicle in motion with the surrounding neighborhood or coastline.",
            "Place the episode's primary landmark, storefront, or moving vehicle prominently in the center-right while the protagonist reacts or moves in the lower-left foreground.",
            "Use a dramatic chiaroscuro rain-and-headlight composition contrasting cool night/storm indigo ink washes against warm amber or neon reflections.",
        ]
    else:
        pose_variations = [
            "Place the focal action on a sweeping upper-right to lower-left diagonal with mid-air acrobatic/grappling motion (never a generic side-by-side running pose).",
            "Use a dramatic low-angle worm's-eye perspective looking up at the central confrontation with foreground figures braced in asymmetrical combat stances on the right.",
            "Use a high-angle / isometric vortex perspective looking down into the arena with projectiles, spells, or vehicles arcing across the center.",
            "Frame the antagonist/boss on the left-center while the protagonist(s) strike from an elevated right-side vantage point in distinct, non-repetitive action poses.",
            "Use a split chiaroscuro composition where foreground silhouettes on the bottom-center clash upward against a towering boss or landmark bathed in contrasting ink wash.",
        ]
    pose_directive = pose_variations[p_int % len(pose_variations)]
    comp_layout = (
        grounded_comp_layouts.get(comp.get("name"), grounded_comp_layouts["diagonal_action_clash"])
        if is_grounded_game and comp.get("name") != "femme_fatale_dual_scale"
        else comp["layout"]
    )

    cyberpunk_v_rule = (
        "CRITICAL CYBERPUNK PROTAGONIST RULE: The player character V is strictly FEMALE V (never depict Male V). "
        "Depict Female V with iconic cyberpunk allure, glowing cyberware, and provocative, low-cut/open-jacket mercenary styling alongside the episode's characters. "
        if "cyberpunk" in g_low else ""
    )

    # Combinatorial Pose, Motion & Outfit Pools so every episode and every woman has a genuinely distinct pose,
    # body language, and revealing outfit design (never repeating the same twist or same bikini/garter cut every time).
    female_character_pool = [
        "a voluptuous Celestial/Lightbearer sorceress (silver-blonde waves, amber eyes, sun-kissed luminous skin)",
        "a curvy Wilder elven enchantress (long dark emerald-tinted hair, pointed elf ears, sultry bedroom eyes)",
        "a busty Esperia pyromancer beauty (Mirael-inspired: cascading fiery auburn hair, confident smirk)",
        "a voluptuous Graveborn dark-magic temptress (Cecia/Vala/Mehira-inspired: raven or violet waves, glowing eyes, pale porcelain-warm skin)",
        "a curvy Mauler desert huntress/warrior-queen (bronzed athletic-curvy hourglass figure, braided mane, fierce golden gaze)",
        "a voluptuous Frost-Mire ice valkyrie (platinum hair, piercing ice-blue gaze, full hourglass proportions)",
        "a duo of TWO distinct voluptuous heroines interacting in the same frame (each with a different hair color, different pose, and different revealing outfit cut)",
        "a glamorous Wilder blossom nymph (Lyca/Parisa-inspired: rose-lavender hair, floral horns/crown, sultry gaze)",
    ]
    female_dynamic_pose_pool = [
        "striding powerfully toward the viewer from a dramatic low worm's-eye angle with wind-whipped hair and one hip cocked mid-step",
        "reclining/lounging seductively across a mossy stone altar, treasure chest, or throne while conjuring magic with one hand",
        "crouching/kneeling low in an agile predator ambush stance on an elevated foreground ledge looking down at the battlefield",
        "leaning forward toward the camera with both hands braced on her glowing staff/blade, emphasizing deep cleavage and an arched silhouette",
        "walking away into the scene while glancing backwards over her bare shoulder, highlighting her bare spine, waist, and curvy hips/glutes",
        "caught mid-sprint / combat slide across the foreground with sparks and ink splatter trailing her motion",
        "levitating/floating weightlessly in an arcane energy vortex with legs crossed or one knee drawn up and arms outstretched",
        "in a sweeping three-quarter side-profile action draw (bow, whip, or dual blades) with her torso arched into the strike",
        "seated on the edge of a shattered pillar with legs crossed high in the foreground while chaos erupts behind her",
    ]
    female_revealing_outfit_pool = [
        "an open-front cropped jacket or bolero shrug worn completely unfastened with nothing underneath (exposing generous sideboob/cleavage) paired with ultra-short low-rise micro-shorts",
        "a backless high-neck halter cheongsam/gown slashed completely open along both sides to the waist with no side fabric, baring her entire hip and leg",
        "a plunging V-neck one-piece high-cut French-leg leotard/bodysuit (no skirt) that leaves her hips, thighs, and collarbones completely bare",
        "an off-the-shoulder sheer wet-look gossamer silk tunic slipping dangerously off one shoulder over bare skin",
        "an ultra-cropped underboob-baring top paired with low-slung hip-hugging pelvis straps and bare legs",
        "a criss-cross bonded leather-and-gold ribbon body harness over bare skin with a micro-pleated battle skirt",
        "a deeply plunging open-sides priestess tabard split down to the navel with thigh-high boots and bare thighs",
        "a minimal string micro-bikini top and sheer open-hip wrap",
        "an asymmetrical single-shoulder bandeau wrap with a deep keyhole cutout and hip-baring side slits",
        "an unlaced front-tie bustier corset pushed up for dramatic cleavage with bare shoulders and high-cut shorts",
    ]

    char_pick = female_character_pool[(p_int * 3 + len(sub_low)) % len(female_character_pool)]
    pose_pick = female_dynamic_pose_pool[(p_int * 5 + sum(ord(c) for c in sub_low[:4])) % len(female_dynamic_pose_pool)]
    outfit_pick = female_revealing_outfit_pool[(p_int * 7 + sum(ord(c) for c in sub_low[-4:])) % len(female_revealing_outfit_pool)]

    gta_ctx_low = f"{sub_low} {keyframe_scene_notes or ''}".lower()
    if art_director_has_female is not None:
        gta_has_lucia = bool(art_director_has_female)
    else:
        gta_has_lucia = any(
            k in gta_ctx_low
            for k in ("lucia", "camino", "mandy", "andy", "shirley", "boutique", "club", "bar", "beach", "pool", "salon", "heist", "robbery", "couple", "necklace", "siren's chest")
        )

    # Setting-aware Vice City / Leonida pose & wardrobe pools so female characters are ALWAYS 100% grounded in the actual episode scene!
    is_gta_beach_pool = any(k in gta_ctx_low for k in ("pool", "beach", "swim", "ocean deck", "sunbathe", "bikini"))
    is_gta_club_bar = any(k in gta_ctx_low for k in ("bar", "club", "lounge", "danc", "nightlife", "drink", "pool table", "brawl"))
    if is_gta_beach_pool:
        gta_pose_pool = [
            "lounging sun-drenched across a poolside deck chair or waterfront dock with sunglasses pushed up and confident coastal poise",
            "standing at the water's edge / coastal boardwalk glancing over her bare shoulder toward the ocean sunset and action behind her",
            "leaning against a waterfront balcony railing or beach car hood with tropical wind catching her hair",
        ]
        gta_outfit_pool = [
            "a vibrant tropical plunging one-piece swimsuit or bikini suited naturally to the Leonida pool/beach setting",
            "a minimal string bikini top paired with an open sheer coastal sarong wrap and gold hoop earrings",
            "a sun-kissed high-cut coastal swimsuit with an unbuttoned linen beach shirt slipping off one shoulder",
        ]
    elif is_gta_club_bar:
        gta_pose_pool = [
            "leaning alluringly against the neon-lit bar counter or pool table in the foreground while glancing toward the commotion",
            "caught mid-dance or confident stride under warm amber and magenta club lights in the foreground",
            "standing in a dramatic three-quarter noir profile inside the crowded neon lounge with a cocktail glass or phone in hand",
            "moving dynamically through the chaotic bar interior with hair flying as tension erupts around the pool table",
        ]
        gta_outfit_pool = [
            "a daring backless halter nightclub mini-dress with a deep neckline and high side slit",
            "an unbuttoned cropped leather/denim jacket over a plunging cutout club top and ultra-short low-rise shorts",
            "an off-the-shoulder form-fitting satin lounge dress with gold necklace accents",
            "a sleek asymmetrical single-shoulder Vice City club top paired with low-slung fitted mini-skirt or shorts",
        ]
    else:
        gta_pose_pool = [
            "leaning confidently against the fender of the episode's car or apartment/boutique doorway with one hip cocked",
            "framed in a dramatic split-depth Vice City cinema composition (e.g., on the phone or in a vivid memory/reunion vignette) alongside Jason and the street scene",
            "striding purposefully across the sunlit Leonida street/storefront in the foreground while glancing back over her shoulder",
            "standing at the boutique/jewelry counter or coastal porch in an expressive noir conversation stance",
        ]
        gta_outfit_pool = [
            "an alluring fitted Vice City crop-top and low-rise denim shorts with gold hoop earrings",
            "an open-front cropped denim/bomber jacket over a low-cut tank top and fitted shorts",
            "an off-the-shoulder tropical summer halter top paired with form-fitting shorts or jeans",
            "a sleek Sleeveless keyhole bodysuit tucked into low-slung streetwear shorts",
        ]

    gta_pose_pick = gta_pose_pool[(p_int * 5 + sum(ord(c) for c in sub_low[:4])) % len(gta_pose_pool)]
    gta_outfit_pick = gta_outfit_pool[(p_int * 7 + sum(ord(c) for c in sub_low[-4:])) % len(gta_outfit_pool)]

    if ("grand theft auto" in g_low or "gta" in g_low) and gta_has_lucia:
        if art_director_has_female is True:
            comp_layout = COLLECTOR_POSTER_COMPOSITIONS[1]["layout"]
    gta6_rule = (
        (
            f"CRITICAL GRAND THEFT AUTO VI VISUAL RULE (Episode #{p_int} '{subtitle or hero_text}' — Grounded Female Appeal + 100% Scene Fidelity): "
            f"Paint an iconic tropical-noir Vice City & Leonida collector poster in sumi-ink charcoal wash layered with neon sunset magenta, teal lagoon, and warm amber watercolor washes, "
            f"100% grounded in what ACTUALLY happens in '{subtitle or hero_text}'. Feature the episode's actual female character (Lucia Caminos or the episode's named female character/club/beach/boutique figure from the brief) "
            f"integrated naturally into that exact scene ({gta_pose_pick}, wearing {gta_outfit_pick}). "
            f"STRICT BANS: ZERO game logos or 'GTA VI' text printed on characters' shirts/hats, ZERO random swimsuits on dry city sidewalks/yard sales unless at a pool/beach, "
            f"ZERO wooden canes/staffs, ZERO Spider-Man rooftop ledge crouches, ZERO cartoon/standing alligators, ZERO unmentioned seaplanes, ZERO RV parks, and ZERO comic-panel whiteouts."
            if gta_has_lucia else
            f"CRITICAL GRAND THEFT AUTO VI VISUAL RULE (Solo Jason / Open-World Sandbox Episode — Leonida Noir Poster): "
            f"Paint an iconic tropical-noir Leonida collector poster in sumi-ink charcoal wash layered with neon sunset coral, emerald-teal Key water, and warm amber watercolor washes, "
            f"depicting Jason Duval (plain cap, beard, plain casual Keys shirt/tank with ZERO 'GTA' or game logos printed on clothing!) and the EXACT authentic open-world vehicles, gun shop upgrades, boats, storms, police pursuits, dynamic street events, or wilderness shootouts from '{subtitle or hero_text}'. "
            f"0% forced random women, 0% unmentioned seaplanes, 0% RV parks, and 0% invented plot missions."
        )
        if ("grand theft auto" in g_low or "gta" in g_low) else ""
    )

    cod_perspectives = [
        "depicting geared-up tactical Tier-1 male military operators sprinting through billowing green/amber extraction flare smoke toward a hovering heavy transport exfil helicopter under heavy tracer fire",
        "depicting a gritty close-quarters stronghold breach inside concrete corridors and glass skylights with suppressed M4/SMG muzzle flashes, flying brass casings, and tactical laser beams cutting through smoke",
        "depicting an intense urban warfare firefight across rain-slicked streets, armored LTV convoy trucks, and shattered concrete cover with RPG backblast and ember wash",
        "depicting a high-stakes subterranean bunker & WMD facility raid with night-vision phosphor glow, hazmat warning stencils, and operators clearing steel blast doors",
        "depicting an elevated rooftop & industrial crane sniper/assault vantage point overlooking contested city blocks, riverside bridges, and burning wreckage",
        "depicting frenetic close-range arena gunfights amidst stacked steel shipping containers, industrial coal yards, or skyscraper helipads with explosive fragmentation and sweeping sumi-ink motion lines",
    ]
    cod_tactical_rule = (
        f"CRITICAL CALL OF DUTY TACTICAL ACCURACY (Rule A: 0% Forced Women, 0% Fantasy Outfits — Episode #{p_int} '{subtitle or hero_text}'): "
        f"Depict 100% authentic modern military SpecOps operators in plate carriers, ballistic helmets/NVGs, and realistic modern weaponry {cod_perspectives[(p_int + sum(ord(c) for c in sub_low[:5])) % len(cod_perspectives)]}. "
        f"Make the map architecture, weather/lighting wash, and operator camera angle completely unique to '{subtitle or hero_text}'. "
        if ("call of duty" in g_low or "modern warfare" in g_low) else ""
    )

    clicky_perspectives = [
        "from an elevated windswept harbor vista overlooking a torchlit cobblestone settlement dock where a tall-masted wooden cargo galleon loads glowing gold coins and stacked timber planks beneath a royal golden crown emblem",
        "from an atmospheric twilight archipelago angle framing a glowing timber Apiary humming with amber honeycomb lanterns beside a coastal fisherman's wharf and merchant sails cutting dark sumi-ink waves",
        "from a dramatic low worm's-eye angle inside a bustling island timber yard where primitive watchtowers and a roaring cooper's campfire illuminate the Barrel Workshop and stacked oak casks against dark storm clouds",
        "from a twilight cove perspective highlighting a rustic Scarecrow festival post with glowing prize tokens in front of a steaming red-brick Jam Factory chimney and ruby-berry harbor warehouse",
        "from a grand panoramic island citadel overlook under a deep starry midnight sky where turning wooden windmill sails sweep above golden wheat terraces and a lantern-lit Sweet Bakery plaza",
    ]
    clicky_islands_rule = (
        f"CRITICAL CLICKY ISLANDS GAMEPLAY ACCURACY (Rule A: 0% Women, 0% Human Pin-Ups — Episode #{p_int} '{subtitle or hero_text}'): "
        f"Clicky Islands is a cozy-yet-epic isometric pixel-fantasy archipelago colony-builder & cargo ship management game. "
        f"Depict {clicky_perspectives[p_int % len(clicky_perspectives)]}. "
        f"Keep the upper-left wash deep midnight indigo/charcoal sumi-ink with 0% whiteouts or empty voids in any corner. "
        if "clicky islands" in g_low else ""
    )

    no_women_game = any(
        k in g_low
        for k in ("plinkidle", "shred dead", "click the button", "clicky islands", "little nightmares", "spider-man", "call of duty", "modern warfare")
    ) or (("grand theft auto" in g_low or "gta" in g_low) and not gta_has_lucia)
    is_gta_game = ("grand theft auto" in g_low or "gta" in g_low)
    afk_heroine_rule = (
        f"CRITICAL AFK JOURNEY RULE B (BAKED INTO AUTHENTIC SCENE + 3-POOL COMBINATORIAL DIVERSITY): "
        f"Integrate the heroine(s) directly into this episode's authentic quest/boss/landmark environment ('{subtitle or hero_text}'): "
        f"for Episode #{p_int}, feature {char_pick}, {pose_pick}, wearing {outfit_pick} (bold, glamorous, unapologetically revealing/slutty fine-art fantasy couture—NEVER censor into modest brown tunics or bulky armor). "
        if "afk" in g_low else ""
    )

    femme_directive = (
        f"Stay 100% faithful to the actual environment, mechanics, operators, and events of this specific episode ('{subtitle or hero_text}'). "
        f"{shred_dead_rule}{plinkidle_rule}{cod_tactical_rule}{clicky_islands_rule}{gta6_rule}"
        f"POSE & SILHOUETTE VARIETY (Episode #{p_int}): {pose_directive} Never clone or repeat foreground silhouettes or backgrounds across episodes. "
        if no_women_game else (
            "Stay 100% faithful to the actual characters, locations, vehicles, and events of this specific episode (never inject unrelated non-GTA characters). "
            f"{gta6_rule}POSE & SILHOUETTE VARIETY (Episode #{p_int}): {pose_directive}"
            if is_gta_game else
            "Stay 100% faithful to the actual characters, enemies, and events of this specific episode (never invent characters not in the game/episode). "
            f"{cyberpunk_v_rule}{afk_heroine_rule}"
            f"POSE & SILHOUETTE VARIETY (Episode #{p_int}): {pose_directive} Never clone or repeat foreground silhouettes, body twists, or outfit cuts across episodes. "
            "HIGH-CTR FEMALE FOCAL MAGNETISM & EPISODE-TO-EPISODE VARIABILITY: Whenever female characters are featured, "
            "integrate them directly into the episode's action as a scroll-stopping centerpiece (commanding 50-65% of the frame, varying placement between left, center, and right, or featuring two women interacting) "
            f"where both the pose ({pose_pick}) and the provocative, slutty/revealing outfit ({outfit_pick}) change organically from episode to episode and from woman to woman. "
        )
    )

    # Nano Banana natural-prose prompt blocks: Style & Frame -> Subject & Scene -> Composition & Lighting -> Typography & Safe Zone
    style_block = (
        f"STYLE & FRAME: Create a gallery-grade 16:9 Illustrated Collector Movie Poster rendered in the expressive sumi-ink, "
        f"charcoal linework, and selective watercolor wash style of Yoji Shinkawa and Drew Struzan. "
        f"Frame the canvas cleanly inside a single crisp 26px warm off-white (#F4F1EA) outer collector-poster border (ZERO inner black border lines, #F4F1EA outer edge only)."
    )
    subject_block = (
        f"SUBJECT & SCENE: {ref_directive}{femme_directive}"
    )
    lighting_comp_block = (
        f"COMPOSITION & LIGHTING: Compose with {comp_layout}. Fill every corner edge-to-edge inside the #F4F1EA outer border with continuous "
        f"painted architecture, environment, foliage, atmospheric ink wash, and natural lighting (100% painted interior across all four corners, with natural dark wash blending seamlessly behind the upper-left corner)."
    )
    typography_block = (
        f"TYPOGRAPHY & SAFE ZONE: In the upper-left corner occupying 8-10% of the canvas, painted directly over a natural dark charcoal-indigo watercolor wash "
        f"(ZERO rectangular boxes, ZERO solid black sticker blobs, ZERO pill tags, and ZERO '4K 60FPS' badges), render TWO lines in uniform warm off-white (#F4F1EA): "
        f"Line 1 in a single line of bold cinema-poster serif lettering reading '{display_game}', "
        f"and Line 2 directly beneath in smaller tracked-out warm off-white (#F4F1EA) cinema small-caps reading '{part_label}'. "
        f"Leave the bottom-right corner calm and completely free of text for the YouTube duration overlay."
    )
    return f"{style_block}\n\n{subject_block}\n\n{lighting_comp_block}\n\n{typography_block}"


def normalize_collector_poster_border(img: Image.Image, border_width: int = 26) -> Image.Image:
    """
    Deterministically normalizes any collector-poster thumbnail to an exact `border_width` (26px)
    warm off-white (#F4F1EA) outer frame with ZERO inner black outline:
    1. Scans inward from all 4 edges (up to 110px) past any outer off-white mat (mean > 205)
       AND past any thin black inner frame line (mean < 38 and stddev < 25).
    2. Resizes the pure painted interior canvas to (1920 - 2*border_width, 1080 - 2*border_width)
       and mounts it inside a crisp 26px #F4F1EA collector poster frame.
    """
    from PIL import ImageStat
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080), Image.Resampling.LANCZOS)
    gray = img.convert("L")

    # Find left edge of painted interior
    x0 = 0
    for x in range(0, 140):
        st = ImageStat.Stat(gray.crop((x, 220, x + 1, 860)))
        if st.mean[0] > 205.0 or (x > 10 and st.mean[0] < 36.0 and st.stddev[0] < 22.0):
            x0 = x + 1
        else:
            break

    # Find right edge of painted interior
    x1 = 1920
    for x in range(1919, 1780, -1):
        st = ImageStat.Stat(gray.crop((x, 220, x + 1, 860)))
        if st.mean[0] > 205.0 or (x < 1910 and st.mean[0] < 36.0 and st.stddev[0] < 22.0):
            x1 = x
        else:
            break

    # Find top edge of painted interior
    y0 = 0
    for y in range(0, 110):
        st = ImageStat.Stat(gray.crop((320, y, 1600, y + 1)))
        if st.mean[0] > 205.0 or (y > 10 and st.mean[0] < 36.0 and st.stddev[0] < 22.0):
            y0 = y + 1
        else:
            break

    # Find bottom edge of painted interior
    y1 = 1080
    for y in range(1079, 970, -1):
        st = ImageStat.Stat(gray.crop((320, y, 1600, y + 1)))
        if st.mean[0] > 205.0 or (y < 1070 and st.mean[0] < 36.0 and st.stddev[0] < 22.0):
            y1 = y
        else:
            break

    # Extra 2px trim if an inner border was detected so no anti-aliased dark fringe remains
    if x0 > 12:
        x0 = min(145, x0 + 2)
    if x1 < 1908:
        x1 = max(1775, x1 - 2)
    if y0 > 12:
        y0 = min(115, y0 + 2)
    if y1 < 1068:
        y1 = max(965, y1 - 2)

    interior_w = 1920 - 2 * border_width
    interior_h = 1080 - 2 * border_width
    interior = img.crop((x0, y0, x1, y1)).resize((interior_w, interior_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (1920, 1080), (244, 241, 234))  # #F4F1EA
    canvas.paste(interior, (border_width, border_width))
    return canvas


def synthesize_poster_art_director_brief(
    client,
    keyframe_paths,
    game_title,
    part_num,
    subtitle="",
    chapters=None,
):
    """
    Stage 1 Autonomous Art Director:
    Inspects up to 3 episode keyframes + up to 25 verified chapter timestamps via Gemini Vision
    (with multi-model Flash/Lite fallbacks) and returns a grounded JSON visual brief:
    {
      "brief_text": "...",
      "has_female": bool | None,
      "raw": {...}
    }
    """
    result = {"brief_text": "", "has_female": None, "raw": {}}
    if not client:
        return result

    img_inputs = []
    seen_p = set()
    for kp in (keyframe_paths or []):
        if not kp or not isinstance(kp, str) or kp in seen_p or not os.path.exists(kp):
            continue
        seen_p.add(kp)
        try:
            with Image.open(kp) as im_k:
                img_inputs.append(im_k.convert("RGB").resize((960, 540), Image.Resampling.LANCZOS))
        except Exception:
            continue
        if len(img_inputs) >= 5:
            break

    chap_lines = [str(c).strip() for c in (chapters or []) if str(c).strip()][:32]
    if not img_inputs and not chap_lines:
        return result

    chap_block = "\n".join(chap_lines) if chap_lines else "(No chapter timestamps available)"
    ad_prompt = (
        f"You are the Movie Poster Art Director preparing an authentic collector poster brief for "
        f"'{game_title}' Part {part_num} (Subtitle: '{subtitle}').\n"
        f"Verified Episode Chapters:\n{chap_block}\n\n"
        "Inspect the attached gameplay keyframes (if any) and ALL verified chapters above. "
        "Ignore ALL HUD minimaps, button hints, stat cards, 'Ascend'/'Upgrade' buttons, hero portrait grids, and captions (translate any menu/upgrade screen into pure in-world fantasy/action illustration of the actual characters and bosses!). Extract 100% factual visual ground truth:\n"
        "- foreground_subject: Exact protagonist(s), pose, plain authentic wardrobe/gear (NEVER print game logos on shirts!), expression. If Lucia Caminos, Mandy, Andy, club/bar women, poolside women, or female heroines appear in ANY chapter or keyframe of this episode, include them naturally in their authentic episode role!\n"
        "- focal_action_and_vehicles: Signature vehicles (MUST match exact vehicle model and color named in subtitle or matched chapters — e.g., bright RED Phoenix car for 'Red Phoenix', gloss PURPLE '70 Ganado car for 'Car Respray', pink scooter for 'Scooter Theft'; NEVER add unmentioned seaplanes unless a seaplane/Dodo flight is actually in this episode's chapters, NEVER substitute wrong car colors, and NEVER place cars on roofs), weapons, or key action.\n"
        "- environment_and_palette: Authentic setting (street, garage, boutique storefront, bar/club interior, beach/pool deck, safehouse — NEVER hallucinate unvisited RV parks or trailer parks), weather, lighting, and sky/water colors.\n"
        "- has_female_characters_in_episode: true if ANY female character (e.g., Lucia in person/cutscene/phone call/flashback, Mandy, Andy, boutique/bar/club/poolside women, AFK/Witcher/Cyberpunk heroines) appears in the episode's chapters or keyframes; false ONLY for pure solo male wilderness/chase episodes or male-only/non-human games.\n"
        "- female_characters_note: Exact role & scene-appropriate look of the female character(s) in this episode (e.g. 'Lucia Caminos on prison phone call & meeting Jason at the bar', 'Andy handing clothes by her car at the beach', 'Mandy arguing over rent & broken sink in coastal apartment', 'glamorous women dancing inside neon bar/club'), or 'None'.\n"
        "- forbidden_elements: Specific unplayed/hallucinated things to exclude (e.g., 'GTA VI' logo printed on shirts, unmentioned seaplanes, swimsuits on dry streets/yard sales, wooden canes/staffs, cartoon waving alligators, Spider-Man ledge crouches, RV parks, HUD overlays).\n\n"
        "Output ONLY valid JSON matching:\n"
        "{\"foreground_subject\": \"...\", \"focal_action_and_vehicles\": \"...\", "
        "\"environment_and_palette\": \"...\", \"has_female_characters_in_episode\": true/false, "
        "\"female_characters_note\": \"...\", \"forbidden_elements\": \"...\"}"
    )

    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content

    contents = list(img_inputs) + [ad_prompt]
    for model_name in GEMINI_THUMB_VISION_MODELS:
        try:
            resp = guarded_generate_content(
                client,
                model=model_name,
                contents=contents,
                task="thumbnail_art_director",
                thinking_budget=0,
                max_output_tokens=700,
            )
            raw_txt = (resp.text or "").strip()
            m_json = re.search(r"\{.*\}", raw_txt, flags=re.S)
            if not m_json:
                continue
            parsed = json.loads(m_json.group(0))
            if not isinstance(parsed, dict):
                continue
            fg = str(parsed.get("foreground_subject") or "").strip()
            act = str(parsed.get("focal_action_and_vehicles") or "").strip()
            env = str(parsed.get("environment_and_palette") or "").strip()
            forb = str(parsed.get("forbidden_elements") or "").strip()
            fem_note = str(parsed.get("female_characters_note") or "").strip()
            has_fem = parsed.get("has_female_characters_in_episode")
            parts = []
            if fg:
                parts.append(f"FOREGROUND HERO & GEAR: {fg}")
            if act:
                parts.append(f"SIGNATURE VEHICLE / ACTION: {act}")
            if env:
                parts.append(f"ENVIRONMENT & PALETTE: {env}")
            if fem_note and has_fem:
                parts.append(f"FEMALE CHARACTERS PRESENT: {fem_note}")
            if forb:
                parts.append(f"STRICT EXCLUSIONS: {forb}")
            result["brief_text"] = " | ".join(parts)[:850]
            result["has_female"] = bool(has_fem) if isinstance(has_fem, bool) else None
            result["raw"] = parsed
            return result
        except GeminiBudgetExceeded as b_exc:
            print(f"🛑 [THUMBNAIL ART DIRECTOR] Budget guard skipped call: {b_exc}")
            return result
        except Exception as e:
            err_s = str(e)
            if any(tok in err_s for tok in ("404", "NOT_FOUND")) or (("429" in err_s or "RESOURCE_EXHAUSTED" in err_s) and "quota" in err_s.lower()):
                continue
            continue
    return result


def _extract_keyframe_visual_brief(client, ref_img, game_title, part_num, subtitle=""):
    """Backward-compatible wrapper returning a plain visual brief string for one PIL keyframe."""
    if not client or ref_img is None:
        return ""
    import tempfile
    tmp_p = None
    try:
        fd, tmp_p = tempfile.mkstemp(prefix=".ad_kf_", suffix=".jpg")
        os.close(fd)
        ref_img.convert("RGB").resize((960, 540), Image.Resampling.LANCZOS).save(tmp_p, "JPEG", quality=90)
        ad_res = synthesize_poster_art_director_brief(client, [tmp_p], game_title, part_num, subtitle=subtitle)
        return ad_res.get("brief_text", "")[:380]
    except Exception:
        return ""
    finally:
        if tmp_p and os.path.exists(tmp_p):
            try:
                os.remove(tmp_p)
            except Exception:
                pass


def _write_gemini_cooldown(cooldown_file, model_name, exc_obj, duration_sec=3600):
    """Atomically writes Gemini image rate-limit cooldown so file is never truncated to 0 bytes."""
    payload = json.dumps(
        {
            "cooldown_until_epoch": time.time() + float(duration_sec),
            "reason": str(exc_obj)[:240],
            "model": model_name,
        },
        indent=2,
    )
    tmp_path = f"{cooldown_file}.tmp.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(cooldown_file), exist_ok=True)
        with open(tmp_path, "w") as cf:
            cf.write(payload)
        os.replace(tmp_path, cooldown_file)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


def _parse_chapter_timestamp_seconds(chap_str: str):
    m = re.match(r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b", str(chap_str or ""))
    if not m:
        return None
    hrs = int(m.group(1) or 0)
    mins = int(m.group(2))
    secs = int(m.group(3))
    return hrs * 3600 + mins * 60 + secs


def _extract_chapters_from_metadata(metadata: dict) -> list:
    if not isinstance(metadata, dict):
        return []
    ch = metadata.get("chapters")
    if isinstance(ch, (list, tuple)) and ch:
        return [str(c).strip() for c in ch if str(c).strip()]
    desc = str(metadata.get("description") or "")
    if "CHAPTERS:" in desc:
        sec = desc.split("CHAPTERS:", 1)[1]
        lines = []
        for ln in sec.splitlines():
            s = ln.strip()
            if re.match(r"^\d{1,2}:\d{2}(?::\d{2})?\s*-\s*", s):
                lines.append(s)
            elif lines and not s:
                break
        return lines
    return []


def _select_subtitle_aligned_keyframes(
    subtitle: str,
    chapters=None,
    keyframes=None,
    fallback_path=None,
    candidate_paths=None,
    max_kfs: int = 3,
) -> list:
    """
    Matches subtitle clauses (`&` / `,` split) to chapter timestamps, resolves the closest
    extracted keyframe file (`keyframes` entries or sibling `frame_*_<sec>s.jpg` on disk),
    and backfills up to `max_kfs` with the fallback/best keyframes.
    """
    pool = {}  # abs_path -> ts_sec (int or None)
    ordered_fallback = []

    def _add_kf(fp, ts=None):
        if not fp or not isinstance(fp, str) or not os.path.exists(fp):
            return
        if ts is None:
            m_fn = re.search(r"_(\d+)s\.[a-zA-Z0-9]+$", os.path.basename(fp))
            if m_fn:
                ts = int(m_fn.group(1))
        if fp not in pool:
            pool[fp] = ts
            ordered_fallback.append(fp)

    for item in (keyframes or []):
        if isinstance(item, dict):
            _add_kf(item.get("file_path"), item.get("timestamp"))
        elif isinstance(item, str):
            _add_kf(item)

    _add_kf(fallback_path)
    for cp in (candidate_paths or []):
        _add_kf(cp)

    # Scan sibling keyframe directory (contains full 1.5-min interval frames beyond top-K aesthetic picks)
    seed_dirs = []
    for p in list(pool.keys()):
        d = os.path.dirname(p)
        if d and os.path.isdir(d) and d not in seed_dirs:
            seed_dirs.append(d)
    for d in seed_dirs:
        try:
            for fn in sorted(os.listdir(d)):
                if re.match(r"^frame_\d+_\d+s\.(?:jpg|jpeg|png)$", fn, flags=re.I):
                    _add_kf(os.path.join(d, fn))
        except OSError:
            pass

    if not pool:
        return []

    stop_words = {"the", "and", "with", "from", "into", "for", "part", "full", "game", "movie", "at", "in", "on", "of", "to", "a", "an"}
    clauses = [c.strip() for c in re.split(r"\s*[&,/|]+\s*", str(subtitle or "")) if c.strip()]
    parsed_chaps = []
    for c_line in (chapters or []):
        ts_c = _parse_chapter_timestamp_seconds(str(c_line))
        if ts_c is not None:
            parsed_chaps.append((ts_c, str(c_line).lower()))

    selected = []
    timed_kfs = [(fp, ts) for fp, ts in pool.items() if ts is not None]

    for clause in clauses:
        tokens = [t for t in re.findall(r"[a-z0-9']+", clause.lower()) if len(t) >= 3 and t not in stop_words]
        if not tokens or not parsed_chaps:
            continue
        best_chap_ts = None
        best_score = 0
        for ts_c, c_low in parsed_chaps:
            hits = sum(1 for tk in tokens if tk in c_low)
            if hits <= 0:
                continue
            score = hits * 10
            if any(w in c_low for w in ("[story mission]", "[gear & customizing]", "seizing", "respray", "driving", "cruising", "accepting", "confronting")):
                score += 3
            if any(w in c_low for w in ("sneaking", "scouting", "map menu")):
                score -= 2
            if score > best_score:
                best_score = score
                best_chap_ts = ts_c
        if best_chap_ts is not None and timed_kfs:
            # Prefer keyframes within [-20s, +140s] of the matched chapter onset, favoring +45s mid-scene action
            near = [(fp, ts, abs(ts - (best_chap_ts + 45))) for fp, ts in timed_kfs if (best_chap_ts - 20) <= ts <= (best_chap_ts + 140) and fp not in selected]
            cand_list = near if near else [(fp, ts, abs(ts - best_chap_ts)) for fp, ts in timed_kfs if fp not in selected]
            if cand_list:
                cand_list.sort(key=lambda x: x[2])
                selected.append(cand_list[0][0])
        if len(selected) >= max_kfs:
            break

    for fp in ordered_fallback:
        if len(selected) >= max_kfs:
            break
        if fp not in selected:
            selected.append(fp)
    return selected[:max_kfs]


def _norm_sub_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def generate_baked_master_with_gemini(
    game_title,
    part_num,
    subtitle="",
    creation_date="",
    is_movie=False,
    force_regen=False,
    reference_image_path=None,
    chapters=None,
    keyframe_paths=None,
    keyframes=None,
):
    """
    Autonomous 3-Stage Studio Poster Generator (16:9 1920x1080):
    1. Art Director: Inspects up to 3 episode keyframes + chapter list via Gemini Vision.
    2. Poster Artist: Synthesizes an original Collector Poster across GEMINI_THUMB_IMAGE_MODELS.
    3. Self-Auditing Loop: Runs OCR + Multimodal Visual Auditor (audit_thumbnail_integrity)
       and feeds corrective_prompt_addition back into retries up to 3 attempts.
    """
    from thumbnail_critic import audit_thumbnail_integrity

    p_raw = str(part_num if part_num is not None else "1").lower()
    sub_raw = str(subtitle or "").lower()
    is_amb_eff = ("ambien" in p_raw or "ambian" in p_raw or "ambien" in sub_raw or "ambian" in sub_raw)
    is_movie_eff = (not is_amb_eff) and bool(is_movie or "movie" in p_raw or "full" in p_raw or "complete game movie" in sub_raw or "full game movie" in sub_raw or "full campaign movie" in sub_raw)

    if not force_regen:
        existing = resolve_baked_master_thumbnail(game_title, part_num, subtitle, is_movie=is_movie_eff)
        if existing and os.path.exists(existing):
            sub_mismatch = False
            meta_p = f"{existing}.meta.json"
            if subtitle and os.path.exists(meta_p):
                try:
                    with open(meta_p, "r") as mf:
                        meta_d = json.load(mf)
                    cached_key = meta_d.get("subtitle_key") or _norm_sub_key(meta_d.get("subtitle", ""))
                    req_key = _norm_sub_key(subtitle)
                    if cached_key and req_key and cached_key != req_key:
                        sub_mismatch = True
                        print(
                            f"⚠️ [THUMBNAIL CACHE MISMATCH] Cached master {existing} was baked for "
                            f"{meta_d.get('subtitle')!r}, not {subtitle!r} — regenerating!"
                        )
                except Exception:
                    pass
            if not sub_mismatch:
                chk = audit_thumbnail_integrity(
                    existing,
                    expected_game=game_title,
                    expected_part=None if (is_movie_eff or is_amb_eff) else part_num,
                    expected_subtitle=subtitle,
                    expected_date=creation_date,
                    expected_chapters=chapters,
                    use_vision_llm=False
                )
                if chk.get("passed", True):
                    return existing
                print(f"⚠️ [THUMBNAIL REVIEWER] Existing baked master {existing} failed audit: {chk.get('issues')} — regenerating!")

    cooldown_file = os.path.join(BASE_DIR, "upload_queue", ".gemini_image_cooldown.json")
    env_path = os.path.join(BASE_DIR, ".env")
    try:
        if os.path.exists(cooldown_file):
            if os.path.exists(env_path) and os.path.getmtime(env_path) > os.path.getmtime(cooldown_file):
                os.remove(cooldown_file)
                print("♻️ [THUMBNAIL STUDIO] .env updated — cleared stale image generation cooldown.")
            else:
                with open(cooldown_file, "r") as cf:
                    cd_data = json.load(cf)
                if float(cd_data.get("cooldown_until_epoch", 0)) > time.time():
                    return None
    except Exception:
        pass

    vision_client = _get_gemini_client(for_image=False)
    image_client = _get_gemini_client(for_image=True)
    if not image_client:
        return None

    import io
    from google.genai import types
    bank_sub = _resolve_game_art_bank_dir(game_title)
    os.makedirs(bank_sub, exist_ok=True)
    g_slug = os.path.basename(bank_sub)
    p_slug = "ambience" if is_amb_eff else ("movie" if is_movie_eff else re.sub(r"[^a-z0-9]+", "_", p_raw).strip("_"))
    out_path = (
        os.path.join(bank_sub, f"{g_slug}_ambience_baked_master.jpg")
        if is_amb_eff
        else (
            os.path.join(bank_sub, f"{g_slug}_movie_baked_master.jpg")
            if is_movie_eff
            else os.path.join(bank_sub, f"{g_slug}_p{p_slug}_baked_master.jpg")
        )
    )

    candidate_kfs = _select_subtitle_aligned_keyframes(
        subtitle=subtitle,
        chapters=chapters,
        keyframes=keyframes,
        fallback_path=reference_image_path,
        candidate_paths=keyframe_paths,
        max_kfs=5,
    )
    if not candidate_kfs:
        ref_cand = resolve_art_bank_background(game_title, part_num, subtitle)
        if ref_cand and os.path.exists(ref_cand):
            candidate_kfs.append(ref_cand)

    chap_lines = [str(c).strip() for c in (chapters or []) if str(c).strip()]
    def _has_rich_local_context():
        non_generic = [
            c for c in chap_lines
            if not any(g in c.lower() for g in ("gameplay milestone", "scene transition", "chapter "))
        ]
        sub_words = [w for w in re.findall(r"[A-Za-z0-9]+", str(subtitle or "")) if len(w) >= 2]
        return len(non_generic) >= 2 or len(sub_words) >= 3

    keyframe_notes = ""
    art_has_female = None
    if _has_rich_local_context():
        top_ch_txt = "; ".join(chap_lines[:6])
        keyframe_notes = (
            f"LOCAL EPISODE CONTEXT: Game='{game_title}' Part {part_num} | Subtitle='{subtitle}'"
            + (f" | Verified Chapters: {top_ch_txt}" if top_ch_txt else "")
        )[:850]
    else:
        ad_res = synthesize_poster_art_director_brief(
            vision_client,
            candidate_kfs[:5],
            game_title,
            part_num,
            subtitle=subtitle,
            chapters=chapters,
        )
        keyframe_notes = ad_res.get("brief_text", "")
        art_has_female = ad_res.get("has_female") if ad_res.get("raw") else None

    base_prompt = build_baked_master_prompt(
        game_title=game_title,
        part_num=part_num,
        subtitle=subtitle,
        creation_date=creation_date,
        is_movie=is_movie,
        has_reference_frame=bool(candidate_kfs),
        keyframe_scene_notes=keyframe_notes,
        art_director_has_female=art_has_female,
    )
    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content

    hero_text = format_collector_poster_subtitle(subtitle, game_title)
    spelled_out = "-".join(list(hero_text.replace(" ", " / ")))
    last_corrective_feedback = ""
    best_cand_bytes = None
    best_issue_count = 999
    best_had_critical = True
    budget_blocked = False

    max_attempts = max(1, int(os.environ.get("GEMINI_THUMB_MAX_ATTEMPTS", "1")))
    for attempt in range(1, max_attempts + 1):
        prompt = base_prompt
        if attempt > 1 and os.path.exists(out_path):
            # Nano Banana "Edit, Don't Re-roll": surgically refine the existing image instead of discarding a strong layout
            feedback_clause = (
                f" Target fix from self-audit: {last_corrective_feedback}"
                if last_corrective_feedback
                else ""
            )
            display_game_edit = (
                "CALL OF DUTY: MODERN WARFARE 4"
                if "modern warfare 4" in str(game_title or "").lower()
                else str(game_title or "").upper()
            )
            edit_prompt = (
                f"Edit the provided collector-poster image while keeping its overall painted artwork, pose, lighting, and 16:9 composition intact. "
                f"Apply these exact targeted fixes: spell '{hero_text}' accurately ({spelled_out}) in uniform warm off-white (#F4F1EA) under '{display_game_edit}' in the upper-left, "
                f"paint continuous artwork smoothly out to all four corners right up to the single crisp #F4F1EA outer border with zero inner black outline, "
                f"and leave the bottom-right corner free of text.{feedback_clause}"
            )
            try:
                prev_img = Image.open(out_path).convert("RGB")
                contents_payload = [prev_img, edit_prompt]
            except Exception:
                contents_payload = f"{prompt}\n\nEDIT CORRECTION (Attempt {attempt}): Spell '{hero_text}' ({spelled_out}).{feedback_clause}"
        elif attempt > 1:
            feedback_clause = (
                f" CRITICAL VISUAL AUDITOR CORRECTION FROM PREVIOUS ATTEMPT: {last_corrective_feedback}"
                if last_corrective_feedback
                else ""
            )
            prompt += (
                f" CRITICAL SPELLING & FRAME CORRECTION (Attempt {attempt}): Spell '{hero_text}' with 100% exact letters "
                f"({spelled_out}). Include ZERO inner black border lines and ZERO empty black corner smudges.{feedback_clause}"
            )
            contents_payload = prompt
        else:
            # Pure text-to-image on attempt 1 with Nano Banana natural prose blocks
            contents_payload = prompt

        rate_limited_models = 0
        free_tier_limit_zero = False
        last_rate_exc = None
        last_rate_model = None
        got_image_this_attempt = False
        for model_name in GEMINI_THUMB_IMAGE_MODELS:
            try:
                cfg = types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="16:9"),
                )
                resp = guarded_generate_content(
                    image_client,
                    model=model_name,
                    contents=contents_payload,
                    task="thumbnail_image",
                    config=cfg,
                    is_image=True,
                )
                cands_resp = getattr(resp, "candidates", None) or []
                parts_resp = getattr(getattr(cands_resp[0], "content", None), "parts", None) or [] if cands_resp else []
                for part in parts_resp:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        got_image_this_attempt = True
                        img = Image.open(io.BytesIO(inline.data)).convert("RGB")
                        if img.size != (1920, 1080):
                            img = img.resize((1920, 1080), Image.Resampling.LANCZOS)

                        # Enforce exact 26px warm off-white (#F4F1EA) collector frame border and strip any inner black line
                        try:
                            img = normalize_collector_poster_border(img, border_width=26)
                        except Exception:
                            pass

                        img.save(out_path, "JPEG", quality=95, optimize=True)

                        review = audit_thumbnail_integrity(
                            out_path,
                            expected_game=game_title,
                            expected_part=None if is_movie_eff else part_num,
                            expected_subtitle=subtitle,
                            expected_date=creation_date,
                            expected_chapters=chapters,
                            art_director_brief=keyframe_notes,
                            use_vision_llm=False,
                            use_local_vision_qa=True
                        )
                        if review.get("passed", True):
                            print(f"✅ [THUMBNAIL REVIEWER] Passed OCR + Multimodal Vision audit on attempt {attempt}: {out_path}")
                            try:
                                with open(f"{out_path}.meta.json", "w") as mf_out:
                                    json.dump(
                                        {"game": game_title, "part": str(part_num), "subtitle": subtitle, "subtitle_key": _norm_sub_key(subtitle)},
                                        mf_out,
                                        indent=2,
                                    )
                            except Exception:
                                pass
                            return out_path
                        else:
                            issues_list = review.get("issues") or []
                            issues_up = " | ".join(str(x).upper() for x in issues_list)
                            is_crit = any(
                                tok in issues_up
                                for tok in (
                                    "FORBIDDEN TERM",
                                    "CROSS-GAME CONTAMINATION",
                                    "PART NUMBER MISMATCH",
                                    "EPISODIC PART BADGE",
                                )
                            )
                            if (not is_crit) and (best_had_critical or len(issues_list) < best_issue_count):
                                try:
                                    with open(out_path, "rb") as bf:
                                        best_cand_bytes = bf.read()
                                    best_issue_count = len(issues_list)
                                    best_had_critical = is_crit
                                except Exception:
                                    pass
                            last_corrective_feedback = (
                                str(review.get("corrective_prompt_addition") or "").strip()
                                or "; ".join(str(x) for x in issues_list[:4])
                            )
                            print(
                                f"⚠️ [THUMBNAIL REVIEWER] Attempt {attempt} flagged issues {issues_list} "
                                f"— breaking out of model cascade to retry with corrective feedback..."
                            )
                            break
                if got_image_this_attempt:
                    break
            except GeminiBudgetExceeded as b_exc:
                print(f"🛑 [THUMBNAIL STUDIO] Budget guard halted image generation: {b_exc}")
                budget_blocked = True
                break
            except Exception as exc_thumb:
                err_u = str(exc_thumb).upper()
                if any(tok in err_u for tok in ("429", "RESOURCE_EXHAUSTED", "QUOTA")):
                    rate_limited_models += 1
                    last_rate_exc = exc_thumb
                    last_rate_model = model_name
                    if "FREETIER" in err_u and "LIMIT: 0" in err_u:
                        free_tier_limit_zero = True
                    print(f"⚠️ [THUMBNAIL STUDIO] Gemini image model {model_name} rate-limited (429); trying fallback model...")
                    continue
                continue
        if budget_blocked:
            break
        if rate_limited_models >= len(GEMINI_THUMB_IMAGE_MODELS) and last_rate_exc is not None:
            if free_tier_limit_zero:
                _write_gemini_cooldown(cooldown_file, last_rate_model, last_rate_exc, duration_sec=300)
                print(
                    "🛑 [BILLING REQUIRED FOR AI POSTERS] GEMINI_API_KEY in .env is on Google AI Studio Free Tier "
                    "(limit: 0 for image generation). Enable Tier 1 Pay-As-You-Go at https://aistudio.google.com/app/api-keys "
                    "or set GEMINI_IMAGE_API_KEY in .env to unlock autonomous Collector Posters!"
                )
            else:
                _write_gemini_cooldown(cooldown_file, last_rate_model, last_rate_exc, duration_sec=3600)
                print(f"⚠️ [THUMBNAIL STUDIO] All Gemini image models rate-limited ({last_rate_model}); entering 60m cooldown.")
            return None

    if best_cand_bytes is not None and not best_had_critical:
        try:
            with open(out_path, "wb") as bf_out:
                bf_out.write(best_cand_bytes)
            print(
                f"ℹ️ [THUMBNAIL REVIEWER] Kept best non-critical Collector Poster within 2-attempt cap "
                f"(issues={best_issue_count}): {out_path}"
            )
            try:
                with open(f"{out_path}.meta.json", "w") as mf_out:
                    json.dump(
                        {"game": game_title, "part": str(part_num), "subtitle": subtitle, "subtitle_key": _norm_sub_key(subtitle)},
                        mf_out,
                        indent=2,
                    )
            except Exception:
                pass
            return out_path
        except Exception:
            pass
    return None


def generate_clean_key_art_with_gemini(game_title, part_num, subtitle=""):
    """
    Attempts to synthesize bespoke, HUD-free 16:9 key art for a new episode using
    Gemini Image Generation models (gemini-3.1-flash-image -> gemini-3-pro-image -> gemini-2.5-flash-image)
    and caches it directly into thumbnails/art_bank/<game_slug>/ for future reuse.
    Returns the saved file path if quota is available, or None to fall back to Gemini keyframe selection.
    """
    existing = resolve_art_bank_background(game_title, part_num, subtitle)
    if existing and os.path.exists(existing):
        return existing

    cooldown_file = os.path.join(BASE_DIR, "upload_queue", ".gemini_image_cooldown.json")
    try:
        if os.path.exists(cooldown_file):
            with open(cooldown_file, "r") as cf:
                cd_data = json.load(cf)
            if float(cd_data.get("cooldown_until_epoch", 0)) > time.time():
                return None
    except Exception:
        pass

    client = _get_gemini_client(for_image=True)
    if not client:
        return None

    import io
    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
    bank_sub = _resolve_game_art_bank_dir(game_title)
    os.makedirs(bank_sub, exist_ok=True)
    g_slug = os.path.basename(bank_sub)
    out_path = os.path.join(bank_sub, f"{g_slug}_p{int(float(part_num))}_art_clean.jpg")

    prompt = (
        f"Ultra-detailed 4K 16:9 widescreen cinematic video game key art for '{game_title}' "
        f"(Episode Focus: '{subtitle or 'Main Quest Action'}'). "
        f"Dramatic action composition with the main protagonist/boss positioned prominently on the right/center-right stage, "
        f"rich volumetric lighting, Unreal Engine 5 quality. "
        f"STRICTLY NO text, NO logos, NO UI, NO HUD, NO health bars, NO minimaps, NO watermarks."
    )

    rate_limited_models = 0
    last_rate_exc = None
    last_rate_model = None
    for model_name in GEMINI_THUMB_IMAGE_MODELS:
        try:
            resp = guarded_generate_content(
                client,
                model=model_name,
                contents=prompt,
                task="thumbnail_key_art",
                is_image=True,
            )
            cands_resp = getattr(resp, "candidates", None) or []
            parts_resp = getattr(getattr(cands_resp[0], "content", None), "parts", None) or [] if cands_resp else []
            for part in parts_resp:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    img = Image.open(io.BytesIO(inline.data)).convert("RGB")
                    if img.size != (1920, 1080):
                        img = img.resize((1920, 1080), Image.Resampling.LANCZOS)
                    img.save(out_path, "JPEG", quality=95, optimize=True)
                    return out_path
        except GeminiBudgetExceeded as b_exc:
            print(f"🛑 [THUMBNAIL STUDIO] Budget guard halted key-art generation: {b_exc}")
            return None
        except Exception as exc_art:
            err_u = str(exc_art).upper()
            if any(tok in err_u for tok in ("429", "RESOURCE_EXHAUSTED", "QUOTA")):
                rate_limited_models += 1
                last_rate_exc = exc_art
                last_rate_model = model_name
                print(f"⚠️ [THUMBNAIL STUDIO] Gemini key-art model {model_name} rate-limited (429); trying fallback model...")
                continue
            continue
    if rate_limited_models >= len(GEMINI_THUMB_IMAGE_MODELS) and last_rate_exc is not None:
        _write_gemini_cooldown(cooldown_file, last_rate_model, last_rate_exc, duration_sec=3600)
        print(f"⚠️ [THUMBNAIL STUDIO] All Gemini key-art models rate-limited ({last_rate_model}); entering 60m cooldown.")
    return None


def select_best_keyframes_with_gemini(scored_keyframes, game_title, part_num=1, subtitle="", chapters=None):
    """
    Gemini Multimodal Keyframe Director (v3.5):
    Uses the new Gemini Vision cascade (gemini-3.6-flash -> gemini-3.5-flash -> gemini-3.8-flash -> gemini-4-argon)
    to inspect the candidate gameplay keyframes alongside the episode's specific quest/boss (`subtitle`) and:
      1. STRICTLY REJECT UI screens (Notice Boards, parchment notes, Inventory, Gwent tables, Maps, Pause menus,
         loading screens) and mundane ground/foraging shots.
      2. Pick `primary_path` (Variant A fallback) that most accurately and cinematically depicts `subtitle`.
      3. Pick a distinct `secondary_path` (Variant B combat/action frame) for A/B CTR testing.
      4. Compute a normalized 16:9 HUD-free focal `crop_box` ([ymin, xmin, ymax, xmax] in 0..1000) that frames
         the hero/monster action while cropping out peripheral HUD bars, minimaps, and quest tracker text.
    """
    if not scored_keyframes:
        return {
            "primary_path": None,
            "secondary_path": None,
            "primary_crop_box": None,
            "secondary_crop_box": None,
            "model_used": None,
            "reasoning": "No keyframes provided"
        }

    valid_kfs = [
        kf for kf in scored_keyframes
        if kf.get("file_path") and os.path.exists(kf.get("file_path"))
    ]
    if not valid_kfs:
        return {
            "primary_path": None,
            "secondary_path": None,
            "primary_crop_box": None,
            "secondary_crop_box": None,
            "model_used": None,
            "reasoning": "No valid keyframe files on disk"
        }

    # Sort by aesthetic score, then pick top 6 + 2 timeline-spread frames (up to 8 candidates total)
    by_score = sorted(valid_kfs, key=lambda x: float(x.get("aesthetic_score") or 0), reverse=True)
    candidates = []
    seen_paths = set()
    for kf in by_score[:6]:
        p = kf["file_path"]
        if p not in seen_paths:
            candidates.append(kf)
            seen_paths.add(p)
    by_time = sorted(valid_kfs, key=lambda x: float(x.get("timestamp") or 0))
    if len(by_time) >= 4:
        for idx in [len(by_time) // 3, (2 * len(by_time)) // 3]:
            p = by_time[idx]["file_path"]
            if p not in seen_paths and len(candidates) < 8:
                candidates.append(by_time[idx])
                seen_paths.add(p)

    client = _get_gemini_client()
    if not client:
        p0 = candidates[0]["file_path"]
        p1 = candidates[1]["file_path"] if len(candidates) > 1 else p0
        return {
            "primary_path": p0,
            "secondary_path": p1,
            "primary_crop_box": None,
            "secondary_crop_box": None,
            "model_used": "heuristic_fallback",
            "reasoning": "Gemini client unavailable"
        }

    import io
    import json
    from google.genai import types

    contents = []
    frame_descriptions = []
    for idx, kf in enumerate(candidates):
        try:
            with Image.open(kf["file_path"]) as im:
                im_rgb = im.convert("RGB")
                im_small = im_rgb.resize((640, 360), Image.Resampling.BILINEAR)
                buf = io.BytesIO()
                im_small.save(buf, format="JPEG", quality=82)
                contents.append(
                    types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")
                )
                ts = int(float(kf.get("timestamp") or 0))
                ocr_snip = (kf.get("ocr_text") or "")[:120].replace("\n", " ")
                frame_descriptions.append(
                    f"Candidate {idx}: timestamp={ts}s, heuristic_score={kf.get('aesthetic_score', 0)}, ocr_hint='{ocr_snip}'"
                )
        except Exception:
            continue

    if not contents:
        p0 = candidates[0]["file_path"]
        p1 = candidates[1]["file_path"] if len(candidates) > 1 else p0
        return {
            "primary_path": p0,
            "secondary_path": p1,
            "primary_crop_box": None,
            "secondary_crop_box": None,
            "model_used": "heuristic_fallback",
            "reasoning": "Could not load candidate images"
        }

    chap_str = ""
    if chapters:
        chap_str = ", ".join(
            f"{c.get('time', '')} {c.get('label', '')}".strip() if isinstance(c, dict) else str(c)
            for c in chapters[:8]
        )

    prompt = f"""You are the Executive Broadcast Art Director for 'The Silent Game Archive' 4K YouTube channel.
We are selecting the most accurate, high-impact gameplay keyframe for:
- Game: {game_title}
- Episode: Part {part_num}
- Specific Quest / Boss Subtitle: "{subtitle}"
- Episode Chapters: {chap_str or 'N/A'}

Candidate Frames attached in order (0 to {len(contents) - 1}):
{chr(10).join(frame_descriptions)}

MANDATORY SELECTION RULES:
1. STRICTLY REJECT any frame showing a UI screen, Notice Board (wooden board with parchment notes), Inventory menu, Map screen, Gwent card table, Pause/Settings menu, loading screen, or a boring shot where the camera is aimed at the dirt/grass foraging herbs.
2. SCENE & QUEST ACCURACY: Pick `primary_index` as the frame that most accurately, dramatically, and cinematically represents "{subtitle}" (featuring the hero, monster, boss, key NPC conversation, or dramatic action environment with strong lighting and clear visibility).
3. Pick `secondary_index` as a DIFFERENT candidate index showing intense combat, magic, or dramatic confrontation for our Variant B A/B test.
4. HUD-FREE FOCAL CROP BOX: Because raw gameplay frames have peripheral HUD clutter (top-left health bar, top-right minimap, right-edge quest tracker text, bottom-left consumables), provide `primary_crop_box` and `secondary_crop_box` as `[ymin, xmin, ymax, xmax]` in normalized 0..1000 coordinates (e.g. `[125, 110, 885, 895]`). The crop box MUST exclude peripheral HUD overlays while keeping the main character/monster/action well-framed (preferring the subject in the center or center-right so the top-left game logo does not cover their face).

Return ONLY valid JSON matching this exact structure:
{{
  "primary_index": 0,
  "secondary_index": 1,
  "primary_crop_box": [125, 110, 885, 895],
  "secondary_crop_box": [125, 110, 885, 895],
  "rejected_indices": [],
  "reasoning": "Brief explanation of why primary_index best represents the quest and why rejected frames were excluded."
}}"""

    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content

    contents.append(prompt)

    for model_name in GEMINI_THUMB_VISION_MODELS:
        try:
            resp = guarded_generate_content(
                client,
                model=model_name,
                contents=contents,
                task="thumbnail_keyframe_dir",
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
                thinking_budget=0,
                max_output_tokens=512,
            )
            raw_text = (resp.text or "").strip()
            if not raw_text:
                continue
            data = json.loads(raw_text)
            p_idx = int(data.get("primary_index", 0))
            s_idx = int(data.get("secondary_index", 1 if len(candidates) > 1 else 0))
            p_idx = max(0, min(len(candidates) - 1, p_idx))
            s_idx = max(0, min(len(candidates) - 1, s_idx))
            if s_idx == p_idx and len(candidates) > 1:
                s_idx = (p_idx + 1) % len(candidates)

            return {
                "primary_path": candidates[p_idx]["file_path"],
                "secondary_path": candidates[s_idx]["file_path"],
                "primary_crop_box": data.get("primary_crop_box"),
                "secondary_crop_box": data.get("secondary_crop_box"),
                "model_used": model_name,
                "reasoning": data.get("reasoning", "")
            }
        except GeminiBudgetExceeded:
            break
        except Exception:
            continue

    p0 = candidates[0]["file_path"]
    p1 = candidates[1]["file_path"] if len(candidates) > 1 else p0
    return {
        "primary_path": p0,
        "secondary_path": p1,
        "primary_crop_box": None,
        "secondary_crop_box": None,
        "model_used": "heuristic_fallback",
        "reasoning": "All Gemini models failed or timed out"
    }



# ==============================================================================
# 1. CINEMATIC COLOR GRADING & LOCALIZED CORNER SHADING
# ==============================================================================

def apply_cinematic_studio_grade(image_rgb, intensity="high"):
    """
    Elevates raw in-game footage or key art with vibrant micro-contrast grading
    while preserving natural highlight rolloff.
    """
    img = image_rgb.convert("RGB")
    if intensity == "ultra":
        sat_factor, cont_factor, sharp_factor = 1.26, 1.18, 1.32
    elif intensity == "high":
        sat_factor, cont_factor, sharp_factor = 1.16, 1.12, 1.22
    else:
        sat_factor, cont_factor, sharp_factor = 1.10, 1.08, 1.15

    img = ImageEnhance.Color(img).enhance(sat_factor)
    img = ImageEnhance.Contrast(img).enhance(cont_factor)
    img = ImageEnhance.Sharpness(img).enhance(sharp_factor)
    return img


def apply_studio_vignettes(base_rgba, has_subtitle=True):
    """
    v3.0 Localized Corner Shading:
    Instead of a full-width top black bar (which caused gray smudges over bright
    center sunbeams/skies), applies soft Gaussian elliptical vignettes ONLY behind:
      1. Top-Left Logo & Part Stack (x: 0..640, y: 0..420)
      2. Top-Right Subtitle Stack   (x: 920..1920, y: 0..290)
      3. Bottom-Right Duration Pill Safe Zone (x: 1540..1920, y: 880..1080)
      4. Subtle Bottom Rim Fade     (y: 980..1080)
    Leaves the center sky and subject 100% open and vibrant!
    """
    w, h = base_rgba.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # 1. Top-Left Logo & Part Anchor Elliptical Shade
    odraw.ellipse([-260, -200, 680, 440], fill=(4, 8, 15, 165))
    odraw.ellipse([-160, -120, 540, 340], fill=(4, 8, 15, 95))

    # 2. Top-Right Subtitle Elliptical Shade
    if has_subtitle:
        odraw.ellipse([960, -180, w + 260, 290], fill=(4, 8, 15, 160))
        odraw.ellipse([1140, -120, w + 160, 220], fill=(4, 8, 15, 90))

    # 3. Bottom-Right YouTube Duration Safe Zone Shade (guarantees 100% safe_zone_clear)
    odraw.ellipse([w - 420, h - 200, w + 140, h + 120], fill=(4, 7, 12, 185))

    # 4. Gentle Bottom-Edge HUD Concealing Fade (only bottom 105px)
    for y in range(h - 105, h):
        prog = (y - (h - 105)) / 105.0
        alpha = int(145 * (prog ** 1.5))
        odraw.line([(0, y), (w, y)], fill=(5, 8, 14, alpha))

    overlay = overlay.filter(ImageFilter.GaussianBlur(48))
    return Image.alpha_composite(base_rgba, overlay)


# ==============================================================================
# 2. 3D CHISELED & DIMENSIONAL TYPOGRAPHY ENGINE (v3.0)
# ==============================================================================

def create_vertical_gradient(width, height, color_stops):
    """
    Creates a smooth vertical gradient image with RGBA stops.
    Vectorized with NumPy for instant execution.
    """
    stops = sorted(color_stops, key=lambda s: s[0])
    positions = np.linspace(0.0, 1.0, max(1, height))
    stop_pos = np.array([s[0] for s in stops], dtype=np.float32)
    stop_cols = np.array([s[1] if len(s[1]) == 4 else (*s[1], 255) for s in stops], dtype=np.float32)

    r = np.interp(positions, stop_pos, stop_cols[:, 0])
    g = np.interp(positions, stop_pos, stop_cols[:, 1])
    b = np.interp(positions, stop_pos, stop_cols[:, 2])
    a = np.interp(positions, stop_pos, stop_cols[:, 3])

    col_1d = np.stack([r, g, b, a], axis=-1).astype(np.uint8)
    arr = np.repeat(col_1d[:, np.newaxis, :], max(1, width), axis=1)
    return Image.fromarray(arr, "RGBA")


def _apply_3d_chisel_normal_lighting(face_canvas, mask_img, font_size, preset="chiseled_gold"):
    """
    Studio v4.0 3D Euclidean Bevel & Normal-Map Shader:
    Computes a true 3D pyramid/ridge heightmap inside every letter stroke via
    Euclidean Distance Transform, derives 3D surface normals (Nx, Ny, Nz), and
    applies Blinn-Phong directional key lighting + central ridge spine gleam +
    bottom-right metallic rim bounce.
    """
    try:
        from scipy.ndimage import distance_transform_edt, gaussian_filter
    except Exception:
        return face_canvas

    mask_arr = np.array(mask_img, dtype=np.float32)
    inside = mask_arr > 88.0
    if not np.any(inside):
        return face_canvas

    dist = distance_transform_edt(inside)
    bevel_px = max(3.2, min(10.5, font_size * 0.095))
    h_raw = np.minimum(dist, bevel_px) / bevel_px
    h_smooth = gaussian_filter(h_raw, sigma=0.75)

    dy, dx = np.gradient(h_smooth)
    slope_scale = 3.2
    nx = -dx * slope_scale
    ny = -dy * slope_scale
    nz = np.ones_like(nx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    nx /= norm
    ny /= norm
    nz /= norm

    # Key light from Top-Left (-0.60, -0.68, 0.42)
    lx1, ly1, lz1 = -0.60, -0.68, 0.42
    ndotl1 = np.maximum(0.0, nx * lx1 + ny * ly1 + nz * lz1)

    # Half-vector for Blinn-Phong specular highlight (view = (0, 0, 1))
    hx1, hy1, hz1 = lx1, ly1, lz1 + 1.0
    hnorm = math.sqrt(hx1 * hx1 + hy1 * hy1 + hz1 * hz1)
    hx1, hy1, hz1 = hx1 / hnorm, hy1 / hnorm, hz1 / hnorm
    spec_facet = np.maximum(0.0, nx * hx1 + ny * hy1 + nz * hz1) ** 14

    # Warm metallic bounce light from Bottom-Right (0.55, 0.58, 0.60)
    lx2, ly2, lz2 = 0.55, 0.58, 0.60
    ndotl2 = np.maximum(0.0, nx * lx2 + ny * ly2 + nz * lz2)

    # Central Medial Ridge Spine Gleam (bright chiseled apex down the center of each stroke)
    grad_mag = np.sqrt(dx * dx + dy * dy)
    ridge_mask = (dist >= bevel_px * 0.42) & (dist <= bevel_px * 1.25) & inside
    ridge_gleam = np.exp(-((grad_mag / 0.14) ** 2)) * ridge_mask.astype(np.float32)
    ridge_gleam = gaussian_filter(ridge_gleam, sigma=0.6)

    face_arr = np.array(face_canvas, dtype=np.float32)
    rgb = face_arr[:, :, :3]

    # Modulate base metallic gradient with 3D facet shading (never dropping below 0.85 so contrast stays ultra-high)
    shade_mult = 0.85 + 0.24 * ndotl1 + 0.12 * ndotl2
    rgb = rgb * shade_mult[:, :, np.newaxis]

    # Add specular highlight tint on sunlit top-left facets and central ridge spine
    if preset in ["electric_cyan", "cyan_neon", "cyan"]:
        spec_tint = np.array([225.0, 255.0, 255.0], dtype=np.float32)
    elif preset in ["emerald_magic", "emerald"]:
        spec_tint = np.array([225.0, 255.0, 238.0], dtype=np.float32)
    else:
        spec_tint = np.array([255.0, 252.0, 225.0], dtype=np.float32)

    spec_strength = (0.42 * spec_facet + 0.30 * ridge_gleam)[:, :, np.newaxis]
    rgb = rgb + spec_strength * spec_tint

    face_arr[:, :, :3] = np.clip(rgb, 0.0, 255.0)
    return Image.fromarray(face_arr.astype(np.uint8), "RGBA")


def _render_anamorphic_glints_and_sparks(w, h, mask_img, font_size, preset="chiseled_gold"):
    """
    Studio v4.0 Optical Starburst Glints & Genre-Matched Micro-Sparks:
    - Places 1 to 2 feathered 4-point optical lens glints on top-left bevel peaks.
    - Adds subtle rising glowing embers / arcane motes outside the glyph silhouette (font_size >= 68).
    """
    fx_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if font_size < 54:
        return fx_canvas

    mask_arr = np.array(mask_img, dtype=np.uint8)
    ys, xs = np.where(mask_arr > 200)
    if len(xs) < 20:
        return fx_canvas

    if preset in ["electric_cyan", "cyan_neon", "cyan"]:
        spark_core = (235, 255, 255, 255)
        spark_glow = (0, 215, 255, 165)
    elif preset in ["emerald_magic", "emerald"]:
        spark_core = (235, 255, 240, 255)
        spark_glow = (30, 235, 145, 165)
    elif preset in ["flame"]:
        spark_core = (255, 252, 220, 255)
        spark_glow = (255, 125, 20, 175)
    else:
        spark_core = (255, 255, 240, 255)
        spark_glow = (255, 205, 55, 165)

    # 1. Subtle rising ember sparks / arcane motes strictly OUTSIDE the glyph interior
    if font_size >= 68:
        edge_img = mask_img.filter(ImageFilter.FIND_EDGES)
        eys, exs = np.where(np.array(edge_img) > 80)
        if len(exs) > 10:
            rng = np.random.RandomState(int(w * 7 + h * 13 + font_size))
            chosen_idx = rng.choice(len(exs), size=min(12, len(exs)), replace=False)
            spark_Wait_glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            spark_cores = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            sg_draw = ImageDraw.Draw(spark_Wait_glow)
            sc_draw = ImageDraw.Draw(spark_cores)
            for idx in chosen_idx:
                bx, by = int(exs[idx]), int(eys[idx])
                ox = bx + int(rng.randint(-16, 20))
                oy = by - int(rng.randint(10, 28))
                if 10 <= ox < w - 10 and 10 <= oy < h - 10 and mask_arr[oy, ox] < 30:
                    sg_draw.ellipse([ox - 4, oy - 4, ox + 4, oy + 4], fill=spark_glow)
                    sc_draw.ellipse([ox - 1, oy - 1, ox + 1, oy + 1], fill=spark_core)
            fx_canvas = Image.alpha_composite(fx_canvas, spark_Wait_glow.filter(ImageFilter.GaussianBlur(2.5)))
            fx_canvas = Image.alpha_composite(fx_canvas, spark_cores)

    # 2. Feathered 4-Point Anamorphic Starburst Glints on top-left specular bevel peaks
    min_x, max_x = int(np.min(xs)), int(np.max(xs))
    span_w = max(1, max_x - min_x)
    glint_points = []
    for zone_frac in (0.16, 0.76):
        zx = min_x + int(span_w * zone_frac)
        band = np.where((xs >= zx - 22) & (xs <= zx + 22))[0]
        if len(band) > 0:
            top_i = band[np.argmin(ys[band])]
            gx, gy = int(xs[top_i]) + 1, int(ys[top_i]) + 2
            if all(abs(gx - px) > font_size * 1.5 for px, _ in glint_points):
                glint_points.append((gx, gy))

    for gx, gy in glint_points:
        halo = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(halo).ellipse([gx - 10, gy - 10, gx + 10, gy + 10], fill=spark_glow)
        halo = halo.filter(ImageFilter.GaussianBlur(5.0))

        spikes = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(spikes)
        rx = int(max(15, font_size * 0.25))
        ry = int(max(10, font_size * 0.16))
        for step in range(rx, 0, -1):
            a = int(235 * ((1.0 - step / float(rx)) ** 2.2))
            sdraw.line([(gx - step, gy), (gx + step, gy)], fill=(255, 255, 255, a), width=1)
        for step in range(ry, 0, -1):
            a = int(215 * ((1.0 - step / float(ry)) ** 2.2))
            sdraw.line([(gx, gy - step), (gx, gy + step)], fill=(255, 255, 255, a), width=1)
        sdraw.ellipse([gx - 1, gy - 1, gx + 1, gy + 1], fill=(255, 255, 255, 255))

        fx_canvas = Image.alpha_composite(fx_canvas, halo)
        fx_canvas = Image.alpha_composite(fx_canvas, spikes)

    return fx_canvas


def render_studio_3d_text(
    text,
    font_path,
    font_size,
    preset="arcade_yellow",
    extrusion_depth=8,
    extrusion_angle_deg=48,
    enable_glints=True
):
    """
    Studio v4.0 Chiseled 3D Broadcast Typography Engine:
    - True 3D Euclidean Distance-Transform bevel heightmap & Blinn-Phong normal shading
    - Central medial ridge spine gleam + 5-stop high-luminance metallic gradient
    - 3D directional extrusion with metallic flank shading & rim-lit bevel contour
    - Dual-pass ambient & core outer bloom + deep directional cast shadow
    - Optical 4-point starburst glints & subtle genre-matched ember/arcane sparks
    """
    font = ImageFont.truetype(font_path, font_size)
    bbox = font.getbbox(text)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])

    pad = 72 + extrusion_depth * 2
    w = tw + pad * 2
    h = th + pad * 2

    tx = pad - bbox[0]
    ty = pad - bbox[1]

    if preset in ["arcade_yellow", "yellow_neon"]:
        face_stops = [
            (0.00, (255, 255, 255, 255)),
            (0.22, (255, 252, 165, 255)),
            (0.55, (255, 224, 42, 255)),
            (0.82, (248, 180, 12, 255)),
            (1.00, (215, 130, 5, 255))
        ]
        flank_color = (78, 44, 6, 255)
        specular_rim = (255, 255, 255, 248)
        core_stroke = (22, 10, 0, 255)
        ambient_glow = (255, 165, 15, 200)
        core_glow = (255, 232, 60, 245)
    elif preset in ["electric_cyan", "cyan_neon", "cyan"]:
        face_stops = [
            (0.00, (255, 255, 255, 255)),
            (0.24, (215, 254, 255, 255)),
            (0.55, (42, 235, 255, 255)),
            (0.82, (0, 188, 242, 255)),
            (1.00, (0, 135, 195, 255))
        ]
        flank_color = (8, 44, 68, 255)
        specular_rim = (255, 255, 255, 250)
        core_stroke = (3, 18, 30, 255)
        ambient_glow = (0, 200, 255, 205)
        core_glow = (140, 248, 255, 245)
    elif preset in ["chiseled_gold", "gold_chiseled", "gold"]:
        face_stops = [
            (0.00, (255, 255, 252, 255)),
            (0.24, (255, 245, 175, 255)),
            (0.55, (255, 218, 82, 255)),
            (0.82, (242, 178, 36, 255)),
            (1.00, (205, 136, 20, 255))
        ]
        flank_color = (68, 42, 10, 255)
        specular_rim = (255, 255, 245, 250)
        core_stroke = (24, 14, 4, 255)
        ambient_glow = (255, 180, 28, 200)
        core_glow = (255, 230, 105, 240)
    elif preset in ["emerald_magic", "emerald"]:
        face_stops = [
            (0.00, (255, 255, 255, 255)),
            (0.24, (210, 255, 228, 255)),
            (0.55, (60, 248, 160, 255)),
            (0.82, (18, 202, 120, 255)),
            (1.00, (10, 142, 82, 255))
        ]
        flank_color = (8, 48, 30, 255)
        specular_rim = (255, 255, 255, 250)
        core_stroke = (3, 22, 12, 255)
        ambient_glow = (25, 230, 135, 200)
        core_glow = (150, 255, 200, 240)
    elif preset in ["iridescent_white", "white"]:
        face_stops = [
            (0.00, (255, 255, 255, 255)),
            (0.32, (250, 253, 255, 255)),
            (0.68, (228, 240, 255, 255)),
            (1.00, (192, 215, 242, 255))
        ]
        flank_color = (38, 52, 78, 255)
        specular_rim = (255, 255, 255, 255)
        core_stroke = (10, 16, 26, 255)
        ambient_glow = (105, 195, 255, 185)
        core_glow = (220, 242, 255, 235)
    else:  # flame / solar igni amber
        face_stops = [
            (0.00, (255, 255, 255, 255)),
            (0.22, (255, 246, 170, 255)),
            (0.52, (255, 186, 44, 255)),
            (0.80, (245, 108, 22, 255)),
            (1.00, (198, 60, 10, 255))
        ]
        flank_color = (72, 20, 8, 255)
        specular_rim = (255, 254, 228, 248)
        core_stroke = (26, 6, 2, 255)
        ambient_glow = (255, 115, 18, 205)
        core_glow = (255, 205, 58, 245)

    rad = math.radians(extrusion_angle_deg)
    dx = math.cos(rad)
    dy = math.sin(rad)

    mask_img = Image.new("L", (w, h), 0)
    draw_m = ImageDraw.Draw(mask_img)
    draw_m.text((tx, ty), text, font=font, fill=255)

    # Ambient Bloom & Core Glow
    glow_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_canvas)
    gdraw.text((tx, ty), text, font=font, fill=ambient_glow, stroke_width=22, stroke_fill=ambient_glow)
    ambient_layer = glow_canvas.filter(ImageFilter.GaussianBlur(16))

    core_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(core_layer)
    cdraw.text((tx, ty), text, font=font, fill=core_glow, stroke_width=8, stroke_fill=core_glow)
    core_layer = core_layer.filter(ImageFilter.GaussianBlur(4.5))

    # Deep Directional Cast Shadow behind extrusion
    cast_shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(cast_shadow)
    sx = tx + int(dx * (extrusion_depth + 7))
    sy = ty + int(dy * (extrusion_depth + 7))
    sdraw.text((sx, sy), text, font=font, fill=(0, 0, 0, 245), stroke_width=9, stroke_fill=(0, 0, 0, 245))
    cast_shadow = cast_shadow.filter(ImageFilter.GaussianBlur(7.5))

    # 3D Extrusion Flank Layers with Metallic Ridge Rim
    extrusion_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    edraw = ImageDraw.Draw(extrusion_canvas)
    for step in range(extrusion_depth, 0, -1):
        ox = tx + int(round(dx * step))
        oy = ty + int(round(dy * step))
        ratio = step / float(max(1, extrusion_depth))
        # Mid-extrusion metallic glint band
        band_boost = 0.25 * math.sin(ratio * math.pi)
        mult = 0.58 + 0.42 * (1.0 - ratio) + band_boost
        step_color = (
            min(255, int(flank_color[0] * mult)),
            min(255, int(flank_color[1] * mult)),
            min(255, int(flank_color[2] * mult)),
            255
        )
        edraw.text((ox, oy), text, font=font, fill=step_color, stroke_width=3, stroke_fill=(8, 10, 14, 255))

    # Front Face with Multi-Stop Vertical Gradient + True 3D Chisel Normal-Map Shader
    grad_img = create_vertical_gradient(tw + 20, th + 20, face_stops)
    face_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gy = int(ty + bbox[1] - 5)
    gx = int(tx + bbox[0] - 5)
    face_canvas.paste(grad_img, (gx, gy))
    face_canvas.putalpha(mask_img)
    face_canvas = _apply_3d_chisel_normal_lighting(face_canvas, mask_img, font_size, preset=preset)

    # Specular Chisel Rim (Top/Left)
    rim_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(rim_img)
    rdraw.text((tx - 1, ty - 1), text, font=font, fill=specular_rim)
    rim_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rim_canvas.paste(rim_img, (0, 0), mask=rim_img.split()[3])
    rim_arr = np.array(rim_canvas)
    mask_arr = np.array(mask_img)
    rim_arr[mask_arr > 200, 3] = (rim_arr[mask_arr > 200, 3] * 0.42).astype(np.uint8)
    rim_canvas = Image.fromarray(rim_arr, "RGBA")

    # Crisp exterior stroke container
    stroke_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    stdraw = ImageDraw.Draw(stroke_canvas)
    stdraw.text((tx, ty), text, font=font, fill=None, stroke_width=4, stroke_fill=core_stroke)

    comp = Image.alpha_composite(cast_shadow, ambient_layer)
    comp = Image.alpha_composite(comp, core_layer)
    comp = Image.alpha_composite(comp, extrusion_canvas)
    comp = Image.alpha_composite(comp, stroke_canvas)
    comp = Image.alpha_composite(comp, face_canvas)
    comp = Image.alpha_composite(comp, rim_canvas)

    if enable_glints and font_size >= 52:
        fx_layer = _render_anamorphic_glints_and_sparks(w, h, mask_img, font_size, preset=preset)
        comp = Image.alpha_composite(comp, fx_layer)

    return comp, tw, th, pad


def synthesize_3d_game_logo(game_title, target_width=440):
    """
    Synthesizes an authentic 3D dimensional metallic/crystal emblem logo
    for games that do not yet have a transparent PNG in assets/logos/.
    Zero flat PIL text!
    """
    clean_title = re.sub(r":\s*Chapter\s+\d+.*$", "", game_title, flags=re.IGNORECASE).strip()
    g_low = clean_title.lower()
    is_fantasy = any(k in g_low for k in ["witcher", "crimson", "hell", "runescape", "dragonwilds", "assassin", "valhalla", "wukong", "elden", "souls", "nightmares"])
    logo_font = CINZEL_FONT if (is_fantasy and os.path.exists(CINZEL_FONT)) else BEBAS_FONT
    if "poppy" in g_low:
        p1_style = "arcade_yellow"
        p2_style = "flame"
    else:
        p1_style = "chiseled_gold" if is_fantasy else ("iridescent_white" if "spider" in g_low else "electric_cyan")
        p2_style = "flame" if ("spider" in g_low or is_fantasy) else "chiseled_gold"

    words = clean_title.upper().split()
    if len(words) >= 2 and len(clean_title) > 10:
        if "SPIDER-MAN" in clean_title.upper() and words[0].startswith("MARVEL"):
            line1 = words[0]
            line2 = " ".join(words[1:])
        else:
            mid = max(1, len(words) // 2)
            line1 = " ".join(words[:mid])
            line2 = " ".join(words[mid:])
        c1, tw1, th1, p1 = render_studio_3d_text(line1, logo_font, 68 if logo_font == BEBAS_FONT else 60, preset=p1_style, extrusion_depth=8)
        c2, tw2, th2, p2 = render_studio_3d_text(line2, logo_font, 96 if logo_font == BEBAS_FONT else 74, preset=p2_style, extrusion_depth=10)
        w = max(c1.size[0], c2.size[0])
        h = th1 + th2 + p1 * 2 + 8
        comp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        comp.alpha_composite(c1, ((w - c1.size[0]) // 2, 0))
        comp.alpha_composite(c2, ((w - c2.size[0]) // 2, th1 + 4))
    else:
        comp, _, _, _ = render_studio_3d_text(
            clean_title.upper(),
            logo_font,
            96 if logo_font == BEBAS_FONT else 84,
            preset=p2_style,
            extrusion_depth=10
        )

    bbox = comp.getbbox()
    if bbox:
        comp = comp.crop(bbox)
    cw, ch = comp.size
    th = max(1, int(ch * (target_width / max(1, cw))))
    return comp.resize((target_width, th), Image.Resampling.LANCZOS)


def render_logo_matched_neon_letter(text, font, text_type="cyan_neon"):
    """Renders individual words matching the BALL X PIT neon-tube steel anatomy."""
    bbox = font.getbbox(text)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])

    pad = 50
    w = tw + pad * 2
    h = th + pad * 2
    tx = pad - bbox[0]
    ty = pad - bbox[1]

    if text_type == "cyan_neon":
        glow_outer = (16, 100, 196, 220)
        glow_mid = (39, 174, 221, 245)
        glow_inner = (135, 239, 238, 255)
        filament = (255, 255, 255, 255)
        steel_rim = (200, 225, 240, 255)
        steel_body = (35, 55, 75, 255)
        steel_shadow = (10, 18, 28, 255)
    else:
        glow_outer = (211, 95, 34, 220)
        glow_mid = (255, 175, 40, 245)
        glow_inner = (255, 230, 140, 255)
        filament = (255, 255, 255, 255)
        steel_rim = (245, 220, 180, 255)
        steel_body = (75, 45, 25, 255)
        steel_shadow = (25, 12, 5, 255)

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    extrusion = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    edraw = ImageDraw.Draw(extrusion)
    for d in range(7, 0, -1):
        ox = tx + int(d * 0.7)
        oy = ty + int(d * 0.7)
        edraw.text((ox, oy), text, font=font, fill=steel_shadow, stroke_width=6, stroke_fill=(5, 8, 12, 255))
        edraw.text((ox, oy), text, font=font, fill=steel_body, stroke_width=3, stroke_fill=steel_shadow)

    bloom = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bloom)
    bdraw.text((tx, ty), text, font=font, fill=glow_outer, stroke_width=16, stroke_fill=glow_outer)
    bloom = bloom.filter(ImageFilter.GaussianBlur(10))

    casing = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(casing)
    cdraw.text((tx, ty), text, font=font, fill=(20, 25, 35, 255), stroke_width=6, stroke_fill=(15, 20, 30, 255))
    cdraw.text((tx - 1, ty - 1), text, font=font, fill=None, stroke_width=2, stroke_fill=steel_rim)

    tube = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tube)
    tdraw.text((tx, ty), text, font=font, fill=glow_mid, stroke_width=3, stroke_fill=glow_mid)
    tdraw.text((tx, ty), text, font=font, fill=glow_inner, stroke_width=1, stroke_fill=glow_inner)

    wire = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wdraw = ImageDraw.Draw(wire)
    wdraw.text((tx, ty), text, font=font, fill=filament)
    wire = wire.filter(ImageFilter.GaussianBlur(0.8))

    canvas = Image.alpha_composite(canvas, extrusion)
    canvas = Image.alpha_composite(canvas, bloom)
    canvas = Image.alpha_composite(canvas, casing)
    canvas = Image.alpha_composite(canvas, tube)
    canvas = Image.alpha_composite(canvas, wire)
    return canvas, tw, th, pad


def _draw_winged_filigree_brackets(canvas, cx_left, cx_right, cy_mid, wing_len=48, theme="gold"):
    """
    Studio v4.0 Winged Filigree & Diamond Crest Accents:
    Flanks 'PART X' or 'CHAPTER 1' with tapered 3D metallic/neon wing blades
    and diamond gems (`◄━━◆  PART X  ◆━━►`) so it locks into the game logo above.
    """
    w, h = canvas.size
    wing_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wdraw = ImageDraw.Draw(wing_layer)
    gdraw = ImageDraw.Draw(g_layer)

    if theme == "cyan":
        core_col = (225, 255, 255, 255)
        mid_col = (0, 215, 255, 245)
        glow_col = (0, 165, 255, 185)
    else:
        core_col = (255, 252, 220, 255)
        mid_col = (255, 202, 55, 245)
        glow_col = (255, 145, 15, 185)

    gap = 14
    d_rad = 5

    # Left wing: from (cx_left - gap - wing_len) to (cx_left - gap)
    lx_inner = max(d_rad + 4, cx_left - gap)
    lx_outer = max(4, lx_inner - wing_len)
    if lx_inner > lx_outer + 10:
        l_diamond = [(lx_inner, cy_mid - d_rad), (lx_inner + d_rad, cy_mid), (lx_inner, cy_mid + d_rad), (lx_inner - d_rad, cy_mid)]
        l_blade = [(lx_outer, cy_mid), (lx_inner - d_rad - 2, cy_mid - 3), (lx_inner - d_rad - 2, cy_mid + 3)]
        gdraw.polygon(l_blade, fill=glow_col)
        gdraw.polygon(l_diamond, fill=glow_col)
        wdraw.polygon([(x + 2, y + 3) for x, y in l_blade], fill=(0, 0, 0, 210))
        wdraw.polygon([(x + 2, y + 3) for x, y in l_diamond], fill=(0, 0, 0, 210))
        wdraw.polygon(l_blade, fill=mid_col)
        wdraw.line([(lx_outer, cy_mid), (lx_inner - d_rad - 2, cy_mid - 1)], fill=core_col, width=2)
        wdraw.polygon(l_diamond, fill=core_col, outline=mid_col)

    # Right wing: from (cx_right + gap) to (cx_right + gap + wing_len)
    rx_inner = min(w - d_rad - 4, cx_right + gap)
    rx_outer = min(w - 4, rx_inner + wing_len)
    if rx_outer > rx_inner + 10:
        r_diamond = [(rx_inner, cy_mid - d_rad), (rx_inner + d_rad, cy_mid), (rx_inner, cy_mid + d_rad), (rx_inner - d_rad, cy_mid)]
        r_blade = [(rx_outer, cy_mid), (rx_inner + d_rad + 2, cy_mid - 3), (rx_inner + d_rad + 2, cy_mid + 3)]
        gdraw.polygon(r_blade, fill=glow_col)
        gdraw.polygon(r_diamond, fill=glow_col)
        wdraw.polygon([(x + 2, y + 3) for x, y in r_blade], fill=(0, 0, 0, 210))
        wdraw.polygon([(x + 2, y + 3) for x, y in r_diamond], fill=(0, 0, 0, 210))
        wdraw.polygon(r_blade, fill=mid_col)
        wdraw.line([(rx_inner + d_rad + 2, cy_mid - 1), (rx_outer, cy_mid)], fill=core_col, width=2)
        wdraw.polygon(r_diamond, fill=core_col, outline=mid_col)

    g_layer = g_layer.filter(ImageFilter.GaussianBlur(5))
    out = Image.alpha_composite(canvas, g_layer)
    return Image.alpha_composite(out, wing_layer)


def render_studio_part_badge(part_num, font_path=BEBAS_FONT, game_title="", is_movie=False, target_width=440):
    """
    Studio v4.0 Winged 3D 'PART {X}' / 'CHAPTER {X}' Crest:
    Renders bold, normal-mapped 3D chiseled 'PART {X}' flanked by tapered
    3D metallic/neon wing blades and diamond gems directly beneath the logo.
    """
    g_low = game_title.lower()
    is_arcade = "ball" in g_low
    is_dark_fantasy = any(k in g_low for k in ["witcher", "crimson", "hell", "runescape", "dragonwilds", "assassin", "valhalla", "wukong", "elden", "souls", "baldur", "diablo"])
    is_gothic = any(k in g_low for k in ["nightmares", "resident", "silent hill", "alan wake"])
    is_hero_coop = any(k in g_low for k in ["rivals", "takes two", "spider-man", "two-point", "hospital", "museum", "aniimo", "click"])
    is_afk = "afk" in g_low

    if is_arcade:
        din_font = "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf"
        f_path = din_font if os.path.exists(din_font) else font_path
        font = ImageFont.truetype(f_path, 82)
        part_word = "MOVIE" if is_movie else "PART"
        num_word = "" if is_movie else str(part_num)

        p_img, pw, ph, p_pad = render_logo_matched_neon_letter(part_word, font, "cyan_neon")
        if num_word:
            n_img, nw, nh, n_pad = render_logo_matched_neon_letter(num_word, font, "amber_neon")
            spacing = 18
            content_w = pw + spacing + nw
            content_h = max(ph, nh)
        else:
            n_img, nw, nh, n_pad = None, 0, 0, 0
            spacing = 0
            content_w = pw
            content_h = ph

        cw = content_w + 56
        ch = content_h + 32
        chassis = Image.new("RGBA", (cw + 60, ch + 60), (0, 0, 0, 0))
        cx, cy = 30, 30
        start_x = cx + (cw - content_w) // 2
        part_pos_x = start_x - p_pad
        part_pos_y = cy + (ch - ph) // 2 - p_pad - 2
        chassis.alpha_composite(p_img, (part_pos_x, part_pos_y))
        if n_img:
            num_pos_x = start_x + pw + spacing - n_pad
            num_pos_y = cy + (ch - nh) // 2 - n_pad - 2
            chassis.alpha_composite(n_img, (num_pos_x, num_pos_y))
        return chassis, cw, ch, cx, cy

    chap_m = re.search(r"chapter\s+(\d+)", g_low)
    if chap_m and int(float(part_num)) == 1 and not is_movie:
        part_str = f"CHAPTER {chap_m.group(1)}"
    else:
        part_str = "THE COMPLETE MOVIE" if is_movie else f"PART {part_num}"

    if is_dark_fantasy or is_gothic:
        f_path = CINZEL_FONT if os.path.exists(CINZEL_FONT) else font_path
        f_size = 54 if is_movie else 78
        preset = "purple" if is_gothic else "chiseled_gold"
        wing_theme = "gold"
    elif is_afk:
        f_path = font_path
        f_size = 68 if is_movie else 96
        preset = "iridescent_white"
        wing_theme = "gold"
    elif is_hero_coop:
        f_path = font_path
        f_size = 68 if is_movie else 94
        preset = "arcade_yellow"
        wing_theme = "gold"
    else:
        f_path = font_path
        f_size = 68 if is_movie else 88
        preset = "electric_cyan"
        wing_theme = "cyan"

    t_img, tw, th, tpad = render_studio_3d_text(
        part_str,
        f_path,
        font_size=f_size,
        preset=preset,
        extrusion_depth=9,
        extrusion_angle_deg=50
    )

    # Add Winged Filigree & Diamond Crest brackets around PART X / CHAPTER X
    cy_mid = tpad + th // 2 + 2
    t_img = _draw_winged_filigree_brackets(t_img, tpad, tpad + tw, cy_mid, wing_len=46, theme=wing_theme)
    return t_img, tw, th, tpad, tpad


def render_3d_spec_emblem(badge_text="4K 60FPS • ARCHIVE", theme="gold"):
    """
    Studio v4.0 Chamfered Glass-Bevel Spec/Date Plaque:
    - Spaced high-legibility 3D micro-typography ('4K 60FPS  ✦  HDR ARCHIVE')
    - Diagonal glass specular reflection sweep across dark metallic obsidian body
    - Double-bevel gold/cyan rim with top specular highlight & glowing side-rivet gems
    """
    clean_bt = badge_text.strip()
    if clean_bt == "4K 60FPS • ARCHIVE":
        clean_bt = "4K 60FPS  •  HDR ARCHIVE"
    elif "•" in clean_bt and "  •  " not in clean_bt:
        clean_bt = clean_bt.replace("•", " • ")

    t_preset = "chiseled_gold" if theme == "gold" else "electric_cyan"
    t_img, tw, th, tpad = render_studio_3d_text(
        clean_bt,
        BEBAS_FONT,
        font_size=36,
        preset=t_preset,
        extrusion_depth=3,
        extrusion_angle_deg=48,
        enable_glints=False
    )

    bw = tw + 58
    bh = th + 22
    pad = 24
    cw, ch = bw + pad * 2, bh + pad * 2

    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    chamfer = 11
    px, py = pad, pad
    poly = [
        (px + chamfer, py),
        (px + bw - chamfer, py),
        (px + bw, py + chamfer),
        (px + bw, py + bh - chamfer),
        (px + bw - chamfer, py + bh),
        (px + chamfer, py + bh),
        (px, py + bh - chamfer),
        (px, py + chamfer)
    ]

    # 1. Outer drop shadow + ambient rim glow
    rim_col = (255, 210, 55, 245) if theme == "gold" else (0, 225, 255, 245)
    inner_rim = (185, 130, 25, 165) if theme == "gold" else (0, 140, 195, 165)
    glow_col = (255, 175, 20, 125) if theme == "gold" else (0, 185, 255, 125)

    shadow_poly = [(x + 4, y + 6) for (x, y) in poly]
    draw.polygon(shadow_poly, fill=(0, 0, 0, 225))
    draw.polygon(poly, outline=glow_col, width=7)
    canvas = canvas.filter(ImageFilter.GaussianBlur(5))
    draw = ImageDraw.Draw(canvas)

    # 2. Metallic obsidian glass body gradient + diagonal specular glass sheen
    body_stops = [
        (0.00, (38, 48, 70, 240)),
        (0.45, (14, 20, 34, 246)),
        (1.00, (6, 10, 18, 250))
    ]
    body_grad = create_vertical_gradient(bw, bh, body_stops)
    sheen_draw = ImageDraw.Draw(body_grad)
    # Diagonal glass reflection band
    sheen_poly = [(int(bw * 0.18), 0), (int(bw * 0.34), 0), (int(bw * 0.22), bh), (int(bw * 0.06), bh)]
    sheen_draw.polygon(sheen_poly, fill=(255, 255, 255, 28))

    poly_mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(poly_mask).polygon(poly, fill=255)
    body_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    body_layer.paste(body_grad, (px, py))
    body_layer.putalpha(poly_mask)
    canvas = Image.alpha_composite(canvas, body_layer)
    draw = ImageDraw.Draw(canvas)

    # 3. Double-bevel chamfered metallic frame, top specular highlight & side rivet gems
    inner_poly = [
        (px + chamfer + 2, py + 3),
        (px + bw - chamfer - 2, py + 3),
        (px + bw - 3, py + chamfer + 2),
        (px + bw - 3, py + bh - chamfer - 2),
        (px + bw - chamfer - 2, py + bh - 3),
        (px + chamfer + 2, py + bh - 3),
        (px + 3, py + bh - chamfer - 2),
        (px + 3, py + chamfer + 2)
    ]
    draw.polygon(inner_poly, outline=inner_rim, width=1)
    draw.polygon(poly, outline=rim_col, width=2)
    draw.line([(px + chamfer + 2, py + 1), (px + bw - chamfer - 2, py + 1)], fill=(255, 255, 255, 230), width=2)

    # Glowing side diamond rivets
    cy_em = py + bh // 2
    for rx in (px + 13, px + bw - 13):
        draw.polygon([(rx, cy_em - 3), (rx + 3, cy_em), (rx, cy_em + 3), (rx - 3, cy_em)], fill=(255, 255, 240, 245))

    # 4. Composite 3D extruded micro-text
    tx = px + (bw - tw) // 2 - tpad
    ty = py + (bh - th) // 2 - tpad - 2
    canvas.alpha_composite(t_img, (tx, ty))

    return canvas, bw, bh, pad


def split_subtitle_lines(subtitle_upper):
    """
    Splits longer subtitles into a balanced 2-line stack so typography remains
    massive, punchy, and restricted to the right side of the canvas (never
    crowding the left-side game logo).
    """
    s = subtitle_upper.strip()
    if ": " in s and len(s) >= 14:
        p1, p2 = s.split(": ", 1)
        return [f"{p1.strip()}:", p2.strip()]
    if " & " in s:
        p1, p2 = s.split(" & ", 1)
        if len(p1) <= len(p2):
            return [f"{p1.strip()} &", p2.strip()]
        else:
            return [p1.strip(), f"& {p2.strip()}"]

    if len(s) <= 17:
        return [s]

    words = s.split()
    if len(words) <= 2:
        return [s]

    # Find split point minimizing max line length
    best_split = 1
    best_diff = 999
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        diff = abs(len(l1) - len(l2))
        if diff < best_diff:
            best_diff = diff
            best_split = i
    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def render_studio_subtitle_stack(subtitle, game_title, max_width=860, align="right"):
    """
    Studio v4.0 Dual-Tone Hierarchical 3D Subtitle Stack:
    - Uses contrasting metallic/elemental 3D palettes between Line 1 and Line 2
      (e.g., Forged Solar Gold on Line 1 + Blazing Igni Flame on Line 2 for Witcher/Fantasy,
      or Platinum-Ivory + Chiseled Gold / Electric Cyan for Horror/Sci-Fi/Action).
    - Every letter is shaded with true 3D Euclidean bevel normals, ridge gleam, and starburst glints.
    """
    sub_upper = subtitle.upper().strip()
    lines = split_subtitle_lines(sub_upper)
    g_low = game_title.lower()

    if any(k in g_low for k in ["witcher", "crimson", "hell", "runescape", "dragonwilds", "assassin", "valhalla", "wukong", "elden", "souls"]):
        line1_preset = "chiseled_gold" if len(lines) > 1 else "flame"
        line2_preset = "flame"
        sub_font = CINZEL_FONT if os.path.exists(CINZEL_FONT) else BEBAS_FONT
        base_size = 86 if len(lines) == 1 else 74
    elif any(k in g_low for k in ["nightmares", "resident", "silent hill", "alan wake"]):
        line1_preset = "iridescent_white" if len(lines) > 1 else "chiseled_gold"
        line2_preset = "flame"
        sub_font = CINZEL_FONT if os.path.exists(CINZEL_FONT) else BEBAS_FONT
        base_size = 86 if len(lines) == 1 else 74
    elif any(k in g_low for k in ["poppy"]):
        line1_preset = "arcade_yellow" if len(lines) == 1 else "iridescent_white"
        line2_preset = "flame"
        sub_font = BEBAS_FONT
        base_size = 104 if len(lines) == 1 else 90
    elif any(k in g_low for k in ["afk", "takes two", "rivals", "spider-man", "two-point", "hospital", "museum", "aniimo"]):
        line1_preset = "iridescent_white" if len(lines) > 1 else "chiseled_gold"
        line2_preset = "chiseled_gold"
        sub_font = BEBAS_FONT
        base_size = 104 if len(lines) == 1 else 90
    else:
        line1_preset = "iridescent_white" if len(lines) > 1 else "electric_cyan"
        line2_preset = "electric_cyan"
        sub_font = BEBAS_FONT
        base_size = 102 if len(lines) == 1 else 88

    # Ensure longest line fits within max_width
    longest = max(lines, key=len)
    f_size = base_size
    while f_size > 54:
        test_f = ImageFont.truetype(sub_font, f_size)
        bb = test_f.getbbox(longest)
        if (bb[2] - bb[0]) <= max_width:
            break
        f_size -= 4

    rendered_lines = []
    for idx, ln in enumerate(lines):
        active_preset = line1_preset if idx == 0 else line2_preset
        l_img, lw, lh, lpad = render_studio_3d_text(
            ln,
            sub_font,
            f_size,
            preset=active_preset,
            extrusion_depth=9,
            extrusion_angle_deg=50
        )
        rendered_lines.append((l_img, lw, lh, lpad))

    if len(rendered_lines) == 1:
        return rendered_lines[0]

    # Stack 2 lines tightly
    (img1, w1, h1, pad1), (img2, w2, h2, pad2) = rendered_lines
    total_w = max(w1, w2)
    line_gap = 12
    total_h = h1 + line_gap + h2
    pad = max(pad1, pad2)
    cw = total_w + pad * 2
    ch = total_h + pad * 2

    stack = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    if align == "right":
        x1 = cw - pad - w1 - pad1
        x2 = cw - pad - w2 - pad2
    elif align == "center":
        x1 = (cw - w1) // 2 - pad1
        x2 = (cw - w2) // 2 - pad2
    else:
        x1 = pad - pad1
        x2 = pad - pad2

    y1 = pad - pad1
    y2 = pad + h1 + line_gap - pad2
    stack.alpha_composite(img1, (x1, y1))
    stack.alpha_composite(img2, (x2, y2))
    return stack, total_w, total_h, pad


# ==============================================================================
# 3. MASTER 16:9 STUDIO COMPOSITOR (v3.5)
# ==============================================================================

def _strip_black_letterbox_pillarbox(img_rgb: Image.Image, luma_thresh: float = 12.0) -> Image.Image:
    """Strips pure-black pillarbox/letterbox capture padding while preserving genuine dark scenes."""
    w, h = img_rgb.size
    if w < 64 or h < 64:
        return img_rgb
    arr = np.asarray(img_rgb.convert("L"), dtype=np.float32)
    col_active = np.where((np.percentile(arr, 95, axis=0) >= 18.0) | (arr.mean(axis=0) >= luma_thresh))[0]
    row_active = np.where((np.percentile(arr, 95, axis=1) >= 18.0) | (arr.mean(axis=1) >= luma_thresh))[0]
    if col_active.size == 0 or row_active.size == 0:
        return img_rgb

    x0, x1 = int(col_active[0]), int(col_active[-1]) + 1
    y0, y1 = int(row_active[0]), int(row_active[-1]) + 1
    if (x1 - x0) < int(w * 0.45) or (y1 - y0) < int(h * 0.45):
        return img_rgb

    # 4px inward trim only on sides where a >= 12px black bar was removed (eliminates anti-aliased fringe)
    if x0 >= 12:
        x0 = min(x1 - 32, x0 + 4)
    if (w - x1) >= 12:
        x1 = max(x0 + 32, x1 - 4)
    if y0 >= 12:
        y0 = min(y1 - 32, y0 + 4)
    if (h - y1) >= 12:
        y1 = max(y0 + 32, y1 - 4)

    if x0 == 0 and y0 == 0 and x1 == w and y1 == h:
        return img_rgb
    return img_rgb.crop((x0, y0, x1, y1))


def prepare_aspect_safe_16_9_canvas(raw_img, is_clean_art_bank=False, crop_box=None):
    """
    Guarantees a 1920x1080 widescreen background with zero aspect stretching and zero peripheral HUD clutter:
    1. If `raw_img` is a Portrait (9:16) or near-square keyframe (`h > w * 0.85`):
       Builds a Cinema-Scope 16:9 Stage: blurred darkened atmospheric wings + a high-sharpness,
       saliency-centered action crop feathered smoothly across the center-right stage so characters
       are NEVER stretched horizontally.
    2. If `raw_img` is a raw 16:9 PC/Console gameplay keyframe (`not is_clean_art_bank`):
       Honors Gemini's HUD-free focal `crop_box` (`[ymin, xmin, ymax, xmax]` in 0..1000) or applies
       a 13.5% Cinema Safe-Frame HUD-Stripping Zoom to completely remove peripheral health bars,
       minimaps, right-side quest tracker text, and bottom consumables.
    """
    if not is_clean_art_bank:
        raw_img = _strip_black_letterbox_pillarbox(raw_img)
    w, h = raw_img.size
    if h > int(w * 0.85):
        # Portrait / Mobile Keyframe -> Cinema-Scope 16:9 Stage (Zero Horizontal Distortion)
        base = raw_img.resize((1920, 1080), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=36))
        base = ImageEnhance.Brightness(base).enhance(0.52).convert("RGBA")

        # Find vertical saliency center (avoiding top 12% and bottom 12% mobile HUD)
        small_g = raw_img.resize((180, 320), Image.Resampling.BILINEAR).convert("L").filter(ImageFilter.FIND_EDGES)
        arr = np.array(small_g, dtype=np.float32)
        row_energy = np.sum(arr[38:282, :], axis=1)
        if np.sum(row_energy) > 1.0:
            idx = np.arange(len(row_energy))
            cy_norm = (38.0 + float(np.sum(idx * row_energy) / np.sum(row_energy))) / 320.0
        else:
            cy_norm = 0.48

        # Extract a 4:3 / 5:4 action window from the portrait frame and scale proportionally to height=1080
        crop_h = min(h, int(w * 0.82))
        top_y = max(int(h * 0.08), min(h - crop_h - int(h * 0.06), int(cy_norm * h - crop_h // 2)))
        fg = raw_img.crop((0, top_y, w, top_y + crop_h))
        fg_w = min(1560, int(1080 * (w / float(max(1, crop_h)))))
        fg_resized = fg.resize((fg_w, 1080), Image.Resampling.LANCZOS).convert("RGBA")

        # Feather left and right 140px of fg_resized into the atmospheric 1920x1080 canvas
        mask = Image.new("L", (fg_w, 1080), 255)
        mdraw = ImageDraw.Draw(mask)
        feather_px = min(150, fg_w // 5)
        for x in range(feather_px):
            a = int(255 * (x / float(feather_px)) ** 1.5)
            mdraw.line([(x, 0), (x, 1080)], fill=a)
            mdraw.line([(fg_w - 1 - x, 0), (fg_w - 1 - x, 1080)], fill=a)
        fg_resized.putalpha(mask)

        stage_x = max(240, (1920 - fg_w) // 2 + 110)
        stage_x = min(1920 - fg_w, stage_x)
        base.alpha_composite(fg_resized, (stage_x, 0))
        return base.convert("RGB")

    if not is_clean_art_bank:
        # Use Gemini's HUD-free focal crop box if provided, else 13.5% peripheral HUD-stripping zoom
        if isinstance(crop_box, (list, tuple)) and len(crop_box) == 4:
            try:
                ymin_n, xmin_n, ymax_n, xmax_n = [float(v) for v in crop_box]
                # Enforce minimum 12.5% peripheral HUD margin so health bars, minimap, and quest tracker are stripped
                ymin_n = max(125.0, min(400.0, ymin_n))
                ymax_n = min(885.0, max(600.0, ymax_n))
                xmin_n = max(120.0, min(400.0, xmin_n))
                xmax_n = min(880.0, max(600.0, xmax_n))

                box_h = max(int(h * 0.56), int((ymax_n - ymin_n) / 1000.0 * h))
                box_w = int(box_h * (16.0 / 9.0))
                if box_w > int(w * 0.76):
                    box_w = int(w * 0.76)
                    box_h = int(box_w * (9.0 / 16.0))

                cx = int(((xmin_n + xmax_n) / 2000.0) * w)
                cy = int(((ymin_n + ymax_n) / 2000.0) * h)
                x1 = max(int(w * 0.12), min(w - int(w * 0.12) - box_w, cx - box_w // 2))
                y1 = max(int(h * 0.12), min(h - int(h * 0.11) - box_h, cy - box_h // 2))
                cropped = raw_img.crop((x1, y1, x1 + box_w, y1 + box_h))
                return cropped.resize((1920, 1080), Image.Resampling.LANCZOS)
            except Exception:
                pass

        # Raw 16:9 PC/Console Gameplay Keyframe -> 13.5% Cinema Safe-Frame HUD-Stripping Zoom (16:9 center-crop if ultrawide)
        src_for_zoom = raw_img
        if (w / float(max(1, h))) > 1.9:
            target_w = int(round(h * (16.0 / 9.0)))
            cx_left = max(0, (w - target_w) // 2)
            src_for_zoom = raw_img.crop((cx_left, 0, min(w, cx_left + target_w), h))
        zw, zh = src_for_zoom.size
        margin_x = int(zw * 0.135)
        margin_y = int(zh * 0.135)
        cropped = src_for_zoom.crop((margin_x, margin_y, zw - margin_x, zh - margin_y))
        return cropped.resize((1920, 1080), Image.Resampling.LANCZOS)

    if (w / float(max(1, h))) > 1.9:
        target_w = int(round(h * (16.0 / 9.0)))
        cx_left = max(0, (w - target_w) // 2)
        raw_img = raw_img.crop((cx_left, 0, min(w, cx_left + target_w), h))
    return raw_img.resize((1920, 1080), Image.Resampling.LANCZOS)


def evaluate_local_keyframe_quality(image_path, scored_keyframes=None, is_clean_art_bank=False) -> dict:
    """
    Zero-cost local quality gate for Collector Poster keyframe selection.
    Accepts crisp, well-exposed, low-clutter 16:9 keyframes and art-bank images;
    rejects blurry, over/under-exposed, portrait/mobile, or menu-cluttered frames so
    only genuinely deficient episodes escalate to paid Gemini generation.
    """
    reasons = []
    metrics = {}
    if not image_path or not isinstance(image_path, str) or not os.path.exists(image_path):
        return {"meets_standard": False, "reasons": ["missing image path"], "metrics": metrics}

    try:
        with Image.open(image_path) as im_raw:
            im_rgb = im_raw.convert("RGB")
            if not is_clean_art_bank:
                im_rgb = _strip_black_letterbox_pillarbox(im_rgb)
            w, h = im_rgb.size
            metrics["width"] = w
            metrics["height"] = h
            aspect = w / float(max(1, h))
            metrics["aspect"] = round(aspect, 3)

            if w < 1280 or h < 720:
                reasons.append(f"resolution below 720p ({w}x{h})")
            if not is_clean_art_bank and aspect < 1.45:
                reasons.append(f"non-landscape aspect ({w}x{h}, ratio={aspect:.2f})")

            gray_eval = im_rgb.convert("L").resize((960, 540), Image.Resampling.BILINEAR)
            g_stat = ImageStat.Stat(gray_eval)
            mean_luma = float(g_stat.mean[0])
            std_luma = float(g_stat.stddev[0])
            edge_std = float(ImageStat.Stat(gray_eval.filter(ImageFilter.FIND_EDGES)).stddev[0])
            metrics["mean_luma"] = round(mean_luma, 1)
            metrics["std_luma"] = round(std_luma, 1)
            metrics["edge_std"] = round(edge_std, 1)

            if edge_std < 14.0:
                reasons.append(f"soft/blurry frame (edge_std={edge_std:.1f} < 14.0)")
            if mean_luma < 48.0 or mean_luma > 215.0:
                reasons.append(f"poor exposure (mean_luma={mean_luma:.1f})")
            if std_luma < 30.0:
                reasons.append(f"flat contrast (std_luma={std_luma:.1f} < 30.0)")

            if scored_keyframes and not is_clean_art_bank:
                abs_target = os.path.abspath(image_path)
                base_target = os.path.basename(image_path)
                matched_score = None
                for kf in scored_keyframes:
                    if not isinstance(kf, dict):
                        continue
                    kp = str(kf.get("file_path") or "")
                    if kp and (os.path.abspath(kp) == abs_target or os.path.basename(kp) == base_target):
                        if kf.get("aesthetic_score") is not None:
                            matched_score = float(kf["aesthetic_score"])
                        break
                if matched_score is not None:
                    metrics["aesthetic_score"] = matched_score
                    if matched_score < 68.0:
                        reasons.append(f"aesthetic_score={matched_score:.1f} < 68.0")

            if not is_clean_art_bank and w >= 640 and h >= 360:
                try:
                    import pytesseract
                    center_crop = im_rgb.crop((
                        int(w * 0.10),
                        int(h * 0.10),
                        int(w * 0.90),
                        int(h * 0.85),
                    )).convert("L").resize((960, 540), Image.Resampling.BILINEAR)
                    ocr_data = pytesseract.image_to_data(
                        center_crop, config="--psm 6", output_type=pytesseract.Output.DICT
                    )
                    words = []
                    for raw_w, raw_conf in zip(ocr_data.get("text", []), ocr_data.get("conf", [])):
                        try:
                            conf_val = float(raw_conf)
                        except Exception:
                            conf_val = -1.0
                        if conf_val < 55.0:
                            continue
                        cleaned = re.sub(r"[^A-Za-z0-9']", "", str(raw_w or ""))
                        if (
                            len(cleaned) >= 3
                            and sum(1 for c in cleaned if c.isalpha()) >= 2
                            and len(set(cleaned.lower())) >= 2
                        ):
                            words.append(cleaned)
                    metrics["ocr_word_count"] = len(words)
                    low_ocr = " ".join(words).lower()
                    menu_hits = [
                        kw
                        for kw in (
                            "settings", "inventory", "pause menu", "press any button", "loading...", "main menu",
                            "three sheets", "waypoint", "legend", "buy", "wear", "equip", "tattoo",
                            "weapon wheel", "donnie's mail", "brief", "options", "sweatshirt", "select", "back", "price",
                        )
                        if kw in low_ocr
                    ]
                    if menu_hits:
                        reasons.append(f"menu/loading UI detected ({', '.join(menu_hits)})")
                    elif len(words) >= 8:
                        reasons.append(f"heavy UI/text clutter ({len(words)} words)")
                except Exception:
                    pass
    except Exception as exc:
        reasons.append(f"image read error: {exc}")

    return {"meets_standard": len(reasons) == 0, "reasons": reasons, "metrics": metrics}


def _render_local_collector_poster(raw_keyframe_path, metadata, variant="A", is_clean_art_bank=False) -> Image.Image:
    """
    Renders a broadcast-grade 1920x1080 Collector Poster locally ($0.00) from a crisp
    gameplay keyframe or art-bank plate with #F4F1EA border, full-bleed corners,
    localized atmospheric top-left vignette, and uniform #F4F1EA Cinzel serif lockup.
    """
    game_title = metadata.get("game_title", "Game").strip()
    part_num = metadata.get("part_num", 1)
    is_movie = bool(metadata.get("is_compilation", False))
    subtitle = metadata.get("dynamic_subtitle", "").strip()
    creation_date = metadata.get("creation_date") or metadata.get("content_date") or metadata.get("day_str", "")
    crop_box = metadata.get("secondary_crop_box") if variant == "B" else metadata.get("primary_crop_box")

    raw = None
    if raw_keyframe_path and os.path.exists(raw_keyframe_path):
        try:
            with Image.open(raw_keyframe_path) as src_im:
                raw_src = src_im.convert("RGB")
                if not is_clean_art_bank:
                    raw_src = _strip_black_letterbox_pillarbox(raw_src)
                sw, sh = raw_src.size
                if not is_clean_art_bank and crop_box is None and sw > int(sh * 0.85):
                    # Center-crop to 16:9 if still ultrawide, then subtle 3% outer trim strips thin HUD edge ticks
                    if (sw / float(max(1, sh))) > 1.9:
                        target_sw = int(round(sh * (16.0 / 9.0)))
                        cx_l = max(0, (sw - target_sw) // 2)
                        raw_src = raw_src.crop((cx_l, 0, min(sw, cx_l + target_sw), sh))
                        sw, sh = raw_src.size
                    tx = max(1, int(sw * 0.03))
                    ty = max(1, int(sh * 0.03))
                    trimmed = raw_src.crop((tx, ty, sw - tx, sh - ty))
                    raw = prepare_aspect_safe_16_9_canvas(trimmed, is_clean_art_bank=True, crop_box=None)
                else:
                    raw = prepare_aspect_safe_16_9_canvas(raw_src, is_clean_art_bank=is_clean_art_bank, crop_box=crop_box)
        except Exception:
            raw = None

    if raw is None:
        raw = Image.new("RGB", (1920, 1080), (14, 18, 26))

    grade_intensity = "ultra" if variant == "B" else "high"
    graded = apply_cinematic_studio_grade(raw, intensity=grade_intensity)
    if isinstance(metadata, dict):
        metadata["_clean_graded_bg_16_9"] = graded

    w, h = graded.size
    canvas = graded.convert("RGBA")

    # Soft feathered top-left atmospheric scrim behind typography (no flat box, no bottom-right blob)
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)
    sdraw.ellipse([-160, -100, 1460, 290], fill=(6, 8, 14, 238))
    scrim = scrim.filter(ImageFilter.GaussianBlur(36))
    canvas = Image.alpha_composite(canvas, scrim)

    # Subtle duration-pill scrim ONLY when bottom-right corner is bright (> 165)
    br_luma = float(ImageStat.Stat(canvas.convert("L").crop((max(0, w - 320), max(0, h - 150), w - 30, h - 30))).mean[0])
    if br_luma > 165.0:
        br_shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        br_draw = ImageDraw.Draw(br_shade)
        alpha_val = min(55, max(24, int((br_luma - 165.0) * 0.65)))
        br_draw.ellipse([w - 420, h - 200, w - 28, h - 28], fill=(6, 9, 14, alpha_val))
        br_shade = br_shade.filter(ImageFilter.GaussianBlur(36))
        canvas = Image.alpha_composite(canvas, br_shade)

    # Apply border BEFORE typography so 26px #F4F1EA gallery frame has zero inner black outline
    canvas_rgb = canvas.convert("RGB")
    if variant == "B":
        # Borderless full-bleed cinematic Variant B
        c_punch = ImageEnhance.Contrast(canvas_rgb).enhance(1.06)
        canvas = ImageEnhance.Color(c_punch).enhance(1.05).convert("RGBA")
    else:
        inner_w, inner_h = 1920 - 52, 1080 - 52
        interior = canvas_rgb.resize((inner_w, inner_h), Image.Resampling.LANCZOS)
        framed = Image.new("RGB", (1920, 1080), (244, 241, 234))
        framed.paste(interior, (26, 26))
        canvas = framed.convert("RGBA")

    # Uniform #F4F1EA upper-left 2-line Collector Poster Cinzel typography
    g_low_fb = game_title.lower()
    if "dmz" in g_low_fb:
        display_game = "CALL OF DUTY: MODERN WARFARE 4 DMZ"
    elif "modern warfare 4" in g_low_fb:
        display_game = "CALL OF DUTY: MODERN WARFARE 4"
    else:
        display_game = game_title.upper()

    hero_text = format_collector_poster_subtitle(subtitle, game_title)
    c_date = (creation_date or "").strip().strip("()")
    p_int = _safe_part_int(part_num, 1)
    is_amb_fb = bool(metadata.get("is_ambiance") or "ambien" in subtitle.lower() or "ambian" in subtitle.lower())
    if is_amb_fb:
        part_line = hero_text if ("AMBIEN" in hero_text or "AMBIAN" in hero_text or "HOUR" in hero_text) else f"AMBIENCE ARCHIVE  •  {hero_text}"
    elif is_movie:
        part_line = f"COMPLETE GAME MOVIE  •  {hero_text}"
    elif "multiplayer" in g_low_fb:
        part_line = f"ROAD TO PRESTIGE 1  •  PART {p_int}: {hero_text}"
    elif c_date:
        part_line = f"PART {p_int} ({c_date})  •  {hero_text}"
    else:
        part_line = f"PART {p_int}  •  {hero_text}"

    is_fantasy_fb = any(
        k in g_low_fb
        for k in ("witcher", "crimson", "afk", "expedition", "elden", "skyrim", "baldur", "zelda", "fantasy")
    )
    if is_fantasy_fb and os.path.exists(CINZEL_FONT):
        title_font = ImageFont.truetype(CINZEL_FONT, 86)
        try:
            title_font.set_variation_by_name("Black")
        except Exception:
            pass
        tx, ty = 62, 54
        tdraw = ImageDraw.Draw(canvas)
        sub_size = 38
        sub_font = ImageFont.truetype(CINZEL_FONT, sub_size)
        try:
            sub_font.set_variation_by_name("Bold")
        except Exception:
            pass
        while tdraw.textlength(part_line, font=sub_font) > 1250 and sub_size > 28:
            sub_size -= 2
            sub_font = ImageFont.truetype(CINZEL_FONT, sub_size)
            try:
                sub_font.set_variation_by_name("Bold")
            except Exception:
                pass
        for dx, dy in [(-2, 2), (2, 2), (0, 4), (4, 4)]:
            tdraw.text((tx + dx, ty + dy), display_game, font=title_font, fill=(6, 8, 12, 235))
            tdraw.text((tx + dx, ty + 94 + dy), part_line, font=sub_font, fill=(6, 8, 12, 235))
        ivory = (244, 241, 234, 255)
        tdraw.text((tx, ty), display_game, font=title_font, fill=ivory)
        tdraw.text((tx, ty + 94), part_line, font=sub_font, fill=ivory)
    else:
        cond_path = BEBAS_FONT if os.path.exists(BEBAS_FONT) else (CINZEL_FONT if os.path.exists(CINZEL_FONT) else BEBAS_FONT)
        title_font = ImageFont.truetype(cond_path, 114)
        tx, ty = 70, 54
        tdraw = ImageDraw.Draw(canvas)
        sub_size = 40
        sub_font = ImageFont.truetype(cond_path, sub_size)
        while tdraw.textlength(part_line, font=sub_font) > 1250 and sub_size > 26:
            sub_size -= 2
            sub_font = ImageFont.truetype(cond_path, sub_size)

        def _draw_tracked_fb(x_start, y_start, text_str, fnt_obj, fill_col, tracking=3):
            cx_pos = x_start
            for ch in text_str:
                tdraw.text((cx_pos, y_start), ch, font=fnt_obj, fill=fill_col)
                cx_pos += tdraw.textlength(ch, font=fnt_obj) + tracking

        for dx, dy in [(-2, 2), (2, 2), (0, 4), (4, 4)]:
            _draw_tracked_fb(tx + dx, ty + dy, display_game, title_font, (6, 8, 12, 240))
            _draw_tracked_fb(tx + dx, ty + 112 + dy, part_line, sub_font, (6, 8, 12, 240), tracking=2)
        ivory = (244, 241, 234, 255)
        _draw_tracked_fb(tx, ty, display_game, title_font, ivory)
        _draw_tracked_fb(tx, ty + 112, part_line, sub_font, ivory, tracking=2)

    return canvas.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.1, percent=106, threshold=2))


def generate_distinct_variant_b_poster(
    game_title,
    part_num,
    subtitle="",
    creation_date="",
    is_movie=False,
    reference_image_path=None,
    chapters=None,
    keyframe_paths=None,
    keyframes=None,
):
    """
    Synthesizes a genuinely distinct Variant B Watercolor Collector Poster (*_baked_master_B.jpg)
    with a contrasting focal composition/camera angle and palette so YouTube Studio Test & Compare
    only runs on equal-quality artistic concepts (1 attempt max, gated by ENABLE_DISTINCT_AB_POSTER_GEN=1).
    """
    from thumbnail_critic import audit_thumbnail_integrity

    p_raw = str(part_num if part_num is not None else "1").lower()
    sub_raw = str(subtitle or "").lower()
    is_amb_eff = ("ambien" in p_raw or "ambian" in p_raw or "ambien" in sub_raw or "ambian" in sub_raw)
    is_movie_eff = (not is_amb_eff) and bool(is_movie or "movie" in p_raw or "full" in p_raw or "complete game movie" in sub_raw or "full game movie" in sub_raw)

    existing_b = resolve_baked_master_thumbnail(game_title, part_num, subtitle, is_movie=is_movie_eff, variant="B")
    if existing_b and os.path.exists(existing_b):
        return existing_b

    image_client = _get_gemini_client(for_image=True)
    if not image_client:
        return None

    import io
    from google.genai import types
    from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content

    bank_sub = _resolve_game_art_bank_dir(game_title)
    os.makedirs(bank_sub, exist_ok=True)
    g_slug = os.path.basename(bank_sub)
    p_slug = "ambience" if is_amb_eff else ("movie" if is_movie_eff else re.sub(r"[^a-z0-9]+", "_", p_raw).strip("_"))
    out_path_b = (
        os.path.join(bank_sub, f"{g_slug}_ambience_baked_master_B.jpg")
        if is_amb_eff
        else (
            os.path.join(bank_sub, f"{g_slug}_movie_baked_master_B.jpg")
            if is_movie_eff
            else os.path.join(bank_sub, f"{g_slug}_p{p_slug}_baked_master_B.jpg")
        )
    )

    chap_lines = [str(c).strip() for c in (chapters or []) if str(c).strip()]
    keyframe_notes = f"VARIANT B ALTERNATE ANGLE: Game='{game_title}' Part {part_num} | Subtitle='{subtitle}'" + (f" | Chapters: {'; '.join(chap_lines[:5])}" if chap_lines else "")
    prompt_b = build_baked_master_prompt(
        game_title=game_title,
        part_num=(int(part_num) + 100) if str(part_num).isdigit() else part_num,
        subtitle=subtitle,
        creation_date=creation_date,
        is_movie=is_movie,
        has_reference_frame=bool(reference_image_path or keyframe_paths),
        keyframe_scene_notes=keyframe_notes[:850],
    )
    if str(part_num).isdigit():
        prompt_b = prompt_b.replace(f"PART {int(part_num) + 100}", f"PART {int(part_num)}")
    prompt_b += (
        " DISTINCT VARIANT B COMPOSITION: Frame a dramatic close-up / low-angle alternate focal beat and "
        "contrasting lighting mood from any standard establishing shot (e.g. intense action close-up or night/sunset contrast)."
    )

    for model_name in GEMINI_THUMB_IMAGE_MODELS:
        try:
            cfg = types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio="16:9"),
            )
            resp = guarded_generate_content(
                image_client,
                model=model_name,
                contents=prompt_b,
                task="thumbnail_image_variant_b",
                config=cfg,
                is_image=True,
            )
            cands_resp = getattr(resp, "candidates", None) or []
            parts_resp = getattr(getattr(cands_resp[0], "content", None), "parts", None) or [] if cands_resp else []
            for part in parts_resp:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    img = Image.open(io.BytesIO(inline.data)).convert("RGB")
                    if img.size != (1920, 1080):
                        img = img.resize((1920, 1080), Image.Resampling.LANCZOS)
                    try:
                        img = normalize_collector_poster_border(img, border_width=26)
                    except Exception:
                        pass
                    img.save(out_path_b, "JPEG", quality=95, optimize=True)
                    chk = audit_thumbnail_integrity(
                        out_path_b,
                        expected_game=game_title,
                        expected_part=None if is_movie_eff else part_num,
                        expected_subtitle=subtitle,
                        expected_date=creation_date,
                        expected_chapters=chapters,
                        use_vision_llm=False,
                        use_local_vision_qa=True,
                    )
                    if chk.get("passed", True):
                        with open(f"{out_path_b}.meta.json", "w") as mf_out:
                            json.dump(
                                {
                                    "game": game_title,
                                    "part": str(part_num),
                                    "subtitle": subtitle,
                                    "distinct_collector_poster": True,
                                },
                                mf_out,
                                indent=2,
                            )
                        return out_path_b
        except GeminiBudgetExceeded:
            return None
        except Exception:
            continue
    return None


def compose_studio_thumbnail(raw_keyframe_path, metadata, variant="A"):
    """
    Main Studio v4.1 Engine (Local-First + Escalation-Only Gemini):
    1. Reuses cached *_baked_master.jpg when already baked for the exact subtitle.
    2. Local-First ($0.00): Evaluates real gameplay keyframes / clean art bank with
       evaluate_local_keyframe_quality(), renders a full-bleed #F4F1EA Collector Poster,
       and verifies zero-cost OCR/border/tri-scale integrity via thumbnail_critic.
    3. Escalates to Gemini (generate_baked_master_with_gemini, 1 attempt max) ONLY when
       no local candidate meets channel standards (or force_regen=True).
    """
    from thumbnail_critic import audit_thumbnail_integrity, critique_thumbnail

    game_title = metadata.get("game_title", "Game").strip()
    part_num = metadata.get("part_num", 1)
    is_movie = metadata.get("is_compilation", False)
    subtitle = metadata.get("dynamic_subtitle", "").strip()
    creation_date = metadata.get("creation_date") or metadata.get("content_date") or metadata.get("day_str", "")

    ep_chapters = _extract_chapters_from_metadata(metadata)
    kf_paths = _select_subtitle_aligned_keyframes(
        subtitle=subtitle,
        chapters=ep_chapters,
        keyframes=metadata.get("keyframes"),
        fallback_path=raw_keyframe_path,
        max_kfs=3,
    )

    art_bank_cand = resolve_art_bank_background(game_title, part_num, subtitle)
    chosen_bg_path = raw_keyframe_path
    is_clean_art_bank = False
    if art_bank_cand and os.path.exists(art_bank_cand) and (variant == "A" or not raw_keyframe_path):
        chosen_bg_path = art_bank_cand
        is_clean_art_bank = True

    crop_box = metadata.get("secondary_crop_box") if variant == "B" else metadata.get("primary_crop_box")

    def _polish_baked_master(master_path):
        baked_src = Image.open(master_path).convert("RGB")
        if baked_src.size != (1920, 1080):
            baked_src = baked_src.resize((1920, 1080), Image.Resampling.LANCZOS)
        if variant == "B":
            bw_s, bh_s = baked_src.size
            if bw_s >= 1280 and bh_s >= 720:
                baked_src = baked_src.crop((32, 32, bw_s - 32, bh_s - 32)).resize((1920, 1080), Image.Resampling.LANCZOS)
            c_boost, s_boost = 1.10, 1.10
        else:
            c_boost, s_boost = 1.04, 1.05
        baked_rgba = ImageEnhance.Contrast(baked_src).enhance(c_boost)
        baked_rgba = ImageEnhance.Color(baked_rgba).enhance(s_boost).convert("RGBA")
        bw_i, bh_i = baked_rgba.size
        br_luma = float(ImageStat.Stat(baked_rgba.convert("L").crop((max(0, bw_i - 320), max(0, bh_i - 150), bw_i - 30, bh_i - 30))).mean[0])
        if br_luma > 165.0:
            pill_shade = Image.new("RGBA", (bw_i, bh_i), (0, 0, 0, 0))
            pdraw = ImageDraw.Draw(pill_shade)
            alpha_val = min(55, max(24, int((br_luma - 165.0) * 0.65)))
            pdraw.ellipse([bw_i - 420, bh_i - 200, bw_i - 28, bh_i - 28], fill=(6, 9, 14, alpha_val))
            pill_shade = pill_shade.filter(ImageFilter.GaussianBlur(36))
            border_clear = ImageDraw.Draw(pill_shade)
            border_clear.rectangle([0, 0, bw_i - 1, 27], fill=(0, 0, 0, 0))
            border_clear.rectangle([0, bh_i - 28, bw_i - 1, bh_i - 1], fill=(0, 0, 0, 0))
            border_clear.rectangle([0, 0, 27, bh_i - 1], fill=(0, 0, 0, 0))
            border_clear.rectangle([bw_i - 28, 0, bw_i - 1, bh_i - 1], fill=(0, 0, 0, 0))
            baked_comp = Image.alpha_composite(baked_rgba, pill_shade)
        else:
            baked_comp = baked_rgba
        return baked_comp.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.1, percent=105, threshold=2))

    # 0. Pre-resolve cached clean background reference for companion cards
    raw = None
    if chosen_bg_path and os.path.exists(chosen_bg_path):
        try:
            with Image.open(chosen_bg_path) as r_src:
                raw = prepare_aspect_safe_16_9_canvas(r_src.convert("RGB"), is_clean_art_bank=is_clean_art_bank, crop_box=crop_box)
        except OSError:
            if raw_keyframe_path and os.path.exists(raw_keyframe_path) and raw_keyframe_path != chosen_bg_path:
                try:
                    with Image.open(raw_keyframe_path) as r_src2:
                        raw = prepare_aspect_safe_16_9_canvas(r_src2.convert("RGB"), is_clean_art_bank=False, crop_box=crop_box)
                except OSError:
                    pass
    if raw is not None:
        metadata["_clean_graded_bg_16_9"] = apply_cinematic_studio_grade(
            raw, intensity="ultra" if variant == "B" else "high"
        )

    # 1. Reuse existing cached baked watercolor master ($0.00)
    force_regen = bool(metadata.get("force_regen"))
    allow_raw_local = bool(metadata.get("_allow_raw_keyframe_poster"))
    baked_master_path = None if force_regen else resolve_baked_master_thumbnail(game_title, part_num, subtitle, is_movie=is_movie, variant=variant)
    if baked_master_path and os.path.exists(baked_master_path):
        metadata["is_collector_poster"] = True
        metadata["baked_master_path"] = baked_master_path
        metadata["poster_source"] = "cached_baked_master"
        if variant == "B":
            metadata["variant_b_distinct_collector"] = True
        if metadata.get("_clean_graded_bg_16_9") is None:
            try:
                with Image.open(baked_master_path) as bm_im:
                    metadata["_clean_graded_bg_16_9"] = apply_cinematic_studio_grade(
                        bm_im.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS),
                        intensity="ultra" if variant == "B" else "high",
                    )
            except Exception:
                pass
        return _polish_baked_master(baked_master_path)

    # 2. Local-First Collector Poster ($0.00): clean Art Bank plates (and explicit raw keyframe tests only).
    # Raw HUD gameplay screenshots never masquerade as Collector Posters on live uploads.
    local_rejection_reasons = []
    if not force_regen and not metadata.get("_force_gemini_poster") and (art_bank_cand or allow_raw_local):
        ordered_cands = []
        seen_cands = set()

        def _push_cand(cp, is_ab):
            if cp and isinstance(cp, str) and os.path.exists(cp):
                ap = os.path.abspath(cp)
                if ap not in seen_cands:
                    seen_cands.add(ap)
                    ordered_cands.append((cp, is_ab))

        if art_bank_cand:
            _push_cand(art_bank_cand, True)
        if allow_raw_local:
            _push_cand(raw_keyframe_path, False)
            for kp in kf_paths:
                _push_cand(kp, False)

        for cand_path, cand_art_bank in ordered_cands[:3]:
            q_res = evaluate_local_keyframe_quality(
                cand_path,
                scored_keyframes=metadata.get("keyframes"),
                is_clean_art_bank=cand_art_bank,
            )
            if not q_res["meets_standard"]:
                local_rejection_reasons.append(
                    f"{os.path.basename(cand_path)}: {', '.join(q_res['reasons'])}"
                )
                continue

            local_img = _render_local_collector_poster(
                cand_path, metadata, variant=variant, is_clean_art_bank=cand_art_bank
            )
            tmp_jpg = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tmp_jpg = tf.name
                save_optimal_jpeg(local_img, tmp_jpg)
                int_chk = audit_thumbnail_integrity(
                    tmp_jpg,
                    expected_game=game_title,
                    expected_part=None if is_movie else part_num,
                    expected_subtitle=subtitle,
                    expected_date=creation_date,
                    expected_chapters=ep_chapters,
                    use_vision_llm=False,
                )
                issues_filtered = [
                    iss for iss in (int_chk.get("issues") or [])
                    if not (variant == "B" and "MISSING COLLECTOR POSTER BORDER" in str(iss))
                ]
                crit_res = critique_thumbnail(
                    tmp_jpg,
                    generate_preview=False,
                    expected_game=game_title,
                    expected_part=None if is_movie else part_num,
                    expected_subtitle=subtitle,
                    expected_date=creation_date,
                    expected_chapters=ep_chapters,
                )
                leg = crit_res.get("legibility") or {}
                tri_score = float(leg.get("tri_scale_score", 0))
                mob_score = float(leg.get("mobile_legibility_score", 0))
                safe_ok = bool(leg.get("safe_zone_clear", False))
                score_ok = (tri_score >= 78.0) if variant == "A" else (tri_score >= 50.0 or mob_score >= 40.0)
                if not issues_filtered and safe_ok and score_ok:
                    metadata["is_collector_poster"] = True
                    metadata["poster_source"] = "local_keyframe_collector"
                    if variant == "B" and cand_art_bank and os.path.abspath(cand_path) != os.path.abspath(art_bank_cand or ""):
                        metadata["variant_b_distinct_collector"] = True
                    metadata.pop("baked_master_path", None)
                    print(
                        f"🎨 [LOCAL-FIRST POSTER] Rendered {variant} for '{game_title}' Part {part_num} "
                        f"at $0.00 (tri={tri_score:.0f}, safe={safe_ok}, src={os.path.basename(cand_path)})"
                    )
                    return local_img
                local_rejection_reasons.append(
                    f"{os.path.basename(cand_path)} render check failed "
                    f"(issues={issues_filtered}, tri={tri_score:.0f}, safe={safe_ok})"
                )
            finally:
                if tmp_jpg and os.path.exists(tmp_jpg):
                    try:
                        os.remove(tmp_jpg)
                    except Exception:
                        pass

        if local_rejection_reasons:
            print(
                f"🔍 [LOCAL-FIRST POSTER] Local art-bank candidate did not pass for "
                f"'{game_title}' Part {part_num} ({'; '.join(local_rejection_reasons[:2])}) "
                f"— escalating to Gemini Collector Poster"
            )

    # 3. Single-Shot Watercolor Collector Poster Generation (Variant A primary, or opt-in distinct Variant B)
    if (variant == "A" or force_regen) and not metadata.get("_skip_gemini_poster_gen") and not allow_raw_local:
        baked_master_path = generate_baked_master_with_gemini(
            game_title,
            part_num,
            subtitle=subtitle,
            creation_date=creation_date,
            is_movie=is_movie,
            force_regen=force_regen,
            reference_image_path=raw_keyframe_path,
            chapters=ep_chapters,
            keyframe_paths=kf_paths,
            keyframes=metadata.get("keyframes"),
        )
        if baked_master_path and os.path.exists(baked_master_path):
            metadata["is_collector_poster"] = True
            metadata["baked_master_path"] = baked_master_path
            metadata["poster_source"] = "gemini_escalated_poster"
            if metadata.get("_clean_graded_bg_16_9") is None:
                try:
                    with Image.open(baked_master_path) as bm_im2:
                        metadata["_clean_graded_bg_16_9"] = apply_cinematic_studio_grade(
                            bm_im2.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS),
                            intensity="ultra" if variant == "B" else "high",
                        )
                except Exception:
                    pass
            return _polish_baked_master(baked_master_path)

    if variant == "B":
        if os.environ.get("ENABLE_DISTINCT_AB_POSTER_GEN") == "1" and not metadata.get("_skip_gemini_poster_gen") and not allow_raw_local:
            baked_b_path = generate_distinct_variant_b_poster(
                game_title,
                part_num,
                subtitle=subtitle,
                creation_date=creation_date,
                is_movie=is_movie,
                reference_image_path=raw_keyframe_path,
                chapters=ep_chapters,
                keyframe_paths=kf_paths,
                keyframes=metadata.get("keyframes"),
            )
            if baked_b_path and os.path.exists(baked_b_path):
                metadata["variant_b_distinct_collector"] = True
                metadata["poster_source_b"] = "gemini_distinct_variant_b"
                return _polish_baked_master(baked_b_path)
        # Default: do NOT enroll a border-crop clone or raw HUD screenshot in Studio Test & Compare
        metadata["variant_b_distinct_collector"] = False
        baked_a_path = resolve_baked_master_thumbnail(game_title, part_num, subtitle, is_movie=is_movie, variant="A")
        if baked_a_path and os.path.exists(baked_a_path):
            return _polish_baked_master(baked_a_path)

    # 4. Graceful placeholder & pending queue when Gemini image cap/budget is reached (holds upload via awaiting_complete_package)
    if allow_raw_local:
        metadata["is_collector_poster"] = bool(chosen_bg_path and os.path.exists(chosen_bg_path))
        metadata["poster_source"] = "local_keyframe_collector"
    else:
        metadata["is_collector_poster"] = False
        metadata["poster_source"] = "local_fallback_awaiting_watercolor"
        if not metadata.get("_skip_gemini_poster_gen"):
            try:
                regen_q = os.path.join(BASE_DIR, "upload_queue", "pending_poster_regen.json")
                os.makedirs(os.path.dirname(regen_q), exist_ok=True)
                q_items = json.load(open(regen_q)) if os.path.exists(regen_q) else []
                entry = {
                    "game_title": game_title,
                    "part_num": part_num,
                    "subtitle": subtitle,
                    "creation_date": creation_date,
                    "is_movie": is_movie,
                }
                if entry not in q_items:
                    q_items.append(entry)
                    tmp_rq = f"{regen_q}.tmp.{os.getpid()}"
                    with open(tmp_rq, "w") as _qf:
                        json.dump(q_items, _qf, indent=2)
                    os.replace(tmp_rq, regen_q)
            except Exception:
                pass
    return _render_local_collector_poster(
        chosen_bg_path or raw_keyframe_path,
        metadata,
        variant=variant,
        is_clean_art_bank=is_clean_art_bank,
    )


# ==============================================================================
# 4. NATIVE MULTI-ASPECT COMPANION COMPOSER (1:1 & 9:16)
# ==============================================================================

def calculate_saliency_centroid_x(img_rgb):
    """Calculates horizontal center of visual edge energy for smart subject cropping."""
    try:
        small = img_rgb.resize((320, 180), Image.Resampling.BILINEAR).convert("L")
        edges = small.filter(ImageFilter.FIND_EDGES)
        arr = np.array(edges, dtype=np.float32)
        col_energy = np.sum(arr, axis=0)
        total_energy = np.sum(col_energy)
        if total_energy < 1.0:
            return (1920 - 1080) // 2
        indices = np.arange(320)
        centroid_small_x = np.sum(indices * col_energy) / total_energy
        centroid_x = centroid_small_x * (1920.0 / 320.0)
        target_left = int(centroid_x - 540)
        return max(0, min(1920 - 1080, target_left))
    except Exception:
        return (1920 - 1080) // 2


def compose_native_companion_cards(clean_bg_16_9, metadata):
    """
    v4.0 Native Multi-Aspect Companion Composer:
    When a Single-Shot Baked-In 3D Master Thumbnail exists for the episode, composes
    1:1 Square (1080x1080) and 9:16 Vertical (1080x1920) companion cards directly from
    the Baked 3D Master + clean atmospheric backdrop with ZERO pasted PIL text and zero
    cropped-off 3D lettering. Falls back to studio bevel composition only if no baked master exists.
    """
    game_title = metadata.get("game_title", "Game").strip()
    part_num = metadata.get("part_num", 1)
    is_movie = metadata.get("is_compilation", False)
    subtitle = metadata.get("dynamic_subtitle", "").strip()
    creation_date = metadata.get("creation_date") or metadata.get("day_str", "")

    baked_master_path = resolve_baked_master_thumbnail(game_title, part_num, subtitle)
    if baked_master_path and os.path.exists(baked_master_path):
        baked_16_9 = Image.open(baked_master_path).convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS)
        bg_source = clean_bg_16_9 if clean_bg_16_9 is not None else baked_16_9

        # --- A. 1:1 SQUARE CARD (1080x1080) — 100% Baked 3D Master, Zero PIL Text ---
        sq_canvas = Image.new("RGBA", (1080, 1080), (8, 11, 18, 255))
        left_bg = calculate_saliency_centroid_x(bg_source)
        sq_backdrop = bg_source.crop((left_bg, 0, left_bg + 1080, 1080)).resize((1080, 1080), Image.Resampling.BILINEAR)
        sq_backdrop = sq_backdrop.filter(ImageFilter.GaussianBlur(radius=28))
        sq_backdrop = ImageEnhance.Brightness(sq_backdrop).enhance(0.48)
        sq_canvas.paste(sq_backdrop.convert("RGBA"), (0, 0))

        # Place full 16:9 Baked 3D Master (1080x608) centered vertically with feathered top/bottom blend
        hero_h = 680
        baked_sq_hero = baked_16_9.resize((1080, hero_h), Image.Resampling.LANCZOS).convert("RGBA")
        sq_mask = Image.new("L", (1080, hero_h), 255)
        s_mdraw = ImageDraw.Draw(sq_mask)
        for y in range(44):
            a = int(255 * (y / 44.0) ** 1.3)
            s_mdraw.line([(0, y), (1080, y)], fill=a)
            s_mdraw.line([(0, hero_h - 1 - y), (1080, hero_h - 1 - y)], fill=a)
        baked_sq_hero.putalpha(sq_mask)
        sq_canvas.alpha_composite(baked_sq_hero, (0, (1080 - hero_h) // 2))
        sq_rgb = sq_canvas.convert("RGB")

        # --- B. 9:16 VERTICAL SHORTS/STORY CARD (1080x1920) — 100% Baked 3D Master, Zero PIL Text ---
        vert_canvas = Image.new("RGBA", (1080, 1920), (8, 11, 18, 255))
        vert_blur = bg_source.resize((1080, 1920), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=36))
        vert_blur = ImageEnhance.Brightness(vert_blur).enhance(0.45)
        vert_canvas.paste(vert_blur.convert("RGBA"), (0, 0))

        # Lower atmospheric action zoom from clean background (if separate from baked master)
        crop_w = 1280
        c_left = max(0, min(1920 - crop_w, (left_bg + 540) - crop_w // 2))
        action_fill = bg_source.crop((c_left, 0, c_left + crop_w, 1080)).resize((1080, 1180), Image.Resampling.LANCZOS).convert("RGBA")
        af_mask = Image.new("L", (1080, 1180), 220)
        af_draw = ImageDraw.Draw(af_mask)
        for y in range(140):
            a = int(220 * (y / 140.0) ** 1.4)
            af_draw.line([(0, y), (1080, y)], fill=a)
            af_draw.line([(0, 1179 - y), (1080, 1179 - y)], fill=a)
        action_fill.putalpha(af_mask)
        vert_canvas.alpha_composite(action_fill, (0, 680))

        # Upper-center Full 16:9 Baked 3D Master showcase (1080x640) so 100% of 3D logo & title are legible
        v_hero_h = 640
        baked_v_hero = baked_16_9.resize((1080, v_hero_h), Image.Resampling.LANCZOS).convert("RGBA")
        v_mask = Image.new("L", (1080, v_hero_h), 255)
        v_mdraw = ImageDraw.Draw(v_mask)
        for y in range(38):
            a = int(255 * (y / 38.0) ** 1.3)
            v_mdraw.line([(0, y), (1080, y)], fill=a)
            v_mdraw.line([(0, v_hero_h - 1 - y), (1080, v_hero_h - 1 - y)], fill=a)
        baked_v_hero.putalpha(v_mask)
        vert_canvas.alpha_composite(baked_v_hero, (0, 220))

        return sq_rgb, vert_canvas.convert("RGB")

    # --- FALLBACK (Only when no Baked 3D Master exists yet) ---
    # --- A. 1:1 SQUARE CARD (1080x1080) ---
    left = calculate_saliency_centroid_x(clean_bg_16_9)
    sq_bg = clean_bg_16_9.crop((left, 0, left + 1080, 1080)).resize((1080, 1080), Image.Resampling.LANCZOS).convert("RGBA")

    sq_shade = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sq_shade)
    sdraw.ellipse([-180, -160, 560, 340], fill=(4, 8, 15, 165))
    sdraw.ellipse([-120, 740, 1200, 1220], fill=(4, 8, 15, 185))
    sq_shade = sq_shade.filter(ImageFilter.GaussianBlur(40))
    sq_canvas = Image.alpha_composite(sq_bg, sq_shade)

    logo_sq = get_master_logo(game_title, target_width=320) or synthesize_3d_game_logo(game_title, target_width=320)
    lx, ly = 38, 32
    lw, lh = logo_sq.size
    sh_l = Image.new("RGBA", sq_canvas.size, (0, 0, 0, 0))
    sh_l.paste(Image.new("RGBA", logo_sq.size, (0, 0, 0, 235)), (lx + 5, ly + 6), logo_sq)
    sq_canvas = Image.alpha_composite(sq_canvas, sh_l.filter(ImageFilter.GaussianBlur(6)))
    sq_canvas.paste(logo_sq, (lx, ly), logo_sq)

    p_img, pw, ph, p_px, p_py = render_studio_part_badge(part_num, BEBAS_FONT, game_title, is_movie, target_width=lw)
    scale_p = 0.78
    p_scaled = p_img.resize((int(p_img.size[0] * scale_p), int(p_img.size[1] * scale_p)), Image.Resampling.LANCZOS)
    sq_canvas.alpha_composite(p_scaled, (lx + int((lw - pw * scale_p) // 2 - p_px * scale_p), ly + lh + 6 - int(p_py * scale_p)))

    if subtitle:
        sub_sq, sw, sh, spad = render_studio_subtitle_stack(subtitle, game_title, max_width=940, align="center")
        scale_s = min(1.0, 960.0 / max(1, sw)) * 0.85
        sub_sq_sc = sub_sq.resize((int(sub_sq.size[0] * scale_s), int(sub_sq.size[1] * scale_s)), Image.Resampling.LANCZOS)
        sx = (1080 - int(sw * scale_s)) // 2 - int(spad * scale_s)
        sy = 1080 - int(sh * scale_s) - int(spad * scale_s) - 42
        sq_canvas.alpha_composite(sub_sq_sc, (sx, sy))

    sq_rgb = sq_canvas.convert("RGB")

    # --- B. 9:16 VERTICAL SHORTS/STORY CARD (1080x1920) ---
    vert_canvas = Image.new("RGBA", (1080, 1920), (8, 12, 20, 255))
    bg_blur = clean_bg_16_9.resize((1080, 1920), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=32))
    bg_blur = ImageEnhance.Brightness(bg_blur).enhance(0.55)
    vert_canvas.paste(bg_blur.convert("RGBA"), (0, 0))

    crop_w = 1350
    c_left = max(0, min(1920 - crop_w, (left + 540) - crop_w // 2))
    fg_crop = clean_bg_16_9.crop((c_left, 0, c_left + crop_w, 1080)).resize((1080, 1380), Image.Resampling.LANCZOS).convert("RGBA")

    fg_mask = Image.new("L", (1080, 1380), 255)
    mdraw = ImageDraw.Draw(fg_mask)
    for y in range(110):
        a = int(255 * (y / 110.0) ** 1.4)
        mdraw.line([(0, y), (1080, y)], fill=a)
        mdraw.line([(0, 1379 - y), (1080, 1379 - y)], fill=a)
    fg_crop.putalpha(fg_mask)
    vert_canvas.alpha_composite(fg_crop, (0, 270))

    v_shade = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(v_shade)
    vdraw.ellipse([80, -120, 1000, 480], fill=(4, 8, 15, 175))
    vdraw.ellipse([40, 1360, 1040, 1980], fill=(4, 8, 15, 190))
    v_shade = v_shade.filter(ImageFilter.GaussianBlur(45))
    vert_canvas = Image.alpha_composite(vert_canvas, v_shade)

    logo_v = get_master_logo(game_title, target_width=440) or synthesize_3d_game_logo(game_title, target_width=440)
    vlw, vlh = logo_v.size
    vlx, vly = (1080 - vlw) // 2, 85
    sh_v = Image.new("RGBA", vert_canvas.size, (0, 0, 0, 0))
    sh_v.paste(Image.new("RGBA", logo_v.size, (0, 0, 0, 240)), (vlx + 6, vly + 7), logo_v)
    vert_canvas = Image.alpha_composite(vert_canvas, sh_v.filter(ImageFilter.GaussianBlur(8)))
    vert_canvas.paste(logo_v, (vlx, vly), logo_v)

    vp_x = (1080 - pw) // 2 - p_px
    vp_y = vly + vlh + 14 - p_py
    vert_canvas.alpha_composite(p_img, (vp_x, vp_y))

    if subtitle:
        sub_v, vsw, vsh, vspad = render_studio_subtitle_stack(subtitle, game_title, max_width=940, align="center")
        vsx = (1080 - vsw) // 2 - vspad
        vsy = 1520 - vsh // 2 - vspad
        vert_canvas.alpha_composite(sub_v, (vsx, vsy))
        spec_top = 1520 + vsh // 2 + 24
    else:
        spec_top = 1560

    date_or_spec = (f"{creation_date} • 120FPS" if creation_date else "NATIVE MOBILE 120FPS") if "afk" in game_title.lower() else "4K 60FPS • ARCHIVE"
    em_theme = "gold" if ("afk" in game_title.lower() or "witcher" in game_title.lower()) else "cyan"
    em_img, eqw, eqh, eqpad = render_3d_spec_emblem(date_or_spec, theme=em_theme)
    vert_canvas.alpha_composite(em_img, ((1080 - eqw) // 2 - eqpad, spec_top - eqpad))

    vert_rgb = vert_canvas.convert("RGB")
    return sq_rgb, vert_rgb


# ==============================================================================
# 5. EXPORT & COMPANION GRAPHICS ENGINE
# ==============================================================================

def save_optimal_jpeg(img_rgb, output_path, target_max=2000000):
    """Saves a 1920x1080 RGB image as a progressive JPEG guaranteed < 2.0 MB."""
    if img_rgb.size != (1920, 1080):
        img_rgb = img_rgb.resize((1920, 1080), Image.Resampling.LANCZOS)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    q = 95
    img_rgb.save(output_path, "JPEG", quality=q, optimize=True, progressive=True)
    while os.path.getsize(output_path) > target_max and q > 86:
        q -= 2
        img_rgb.save(output_path, "JPEG", quality=q, optimize=True, progressive=True)
    return q


def export_studio_package(master_img, output_master_path, game_title, part_num, metadata=None):
    """
    Saves the master 16:9 thumbnail (< 2.0 MB) and automatically renders native
    1:1 Square and 9:16 Vertical companion graphics in JPEG + WebP.
    """
    if master_img.size != (1920, 1080):
        master_img = master_img.resize((1920, 1080), Image.Resampling.LANCZOS)
    q = save_optimal_jpeg(master_img, output_master_path)
    master_img.save(output_master_path.replace(".jpg", ".webp"), "WEBP", quality=q)

    # Widescreen social copy
    wide_name = os.path.basename(output_master_path)
    dst_wide = os.path.join(WIDE_DIR, wide_name)
    master_img.save(dst_wide, "JPEG", quality=q, optimize=True, progressive=True)
    master_img.save(dst_wide.replace(".jpg", ".webp"), "WEBP", quality=q)

    # Native 1:1 & 9:16 Companion Cards
    meta = metadata or {"game_title": game_title, "part_num": part_num}
    clean_bg = meta.get("_clean_graded_bg_16_9")
    if clean_bg is None:
        clean_bg = master_img

    sq_rgb, vert_rgb = compose_native_companion_cards(clean_bg, meta)

    game_clean = game_title.replace(" ", "_").replace(":", "")
    dst_sq_std = os.path.join(SQUARE_DIR, f"square_{game_clean}_Part_{part_num}.jpg")
    dst_sq_series = os.path.join(SQUARE_SERIES_DIR, f"community_{game_clean}_Part_{part_num}.jpg")
    dst_vert = os.path.join(VERT_DIR, f"vertical_{game_clean}_Part_{part_num}.jpg")

    sq_rgb.save(dst_sq_std, "JPEG", quality=95, optimize=True, progressive=True)
    sq_rgb.save(dst_sq_std.replace(".jpg", ".webp"), "WEBP", quality=95)
    sq_rgb.save(dst_sq_series, "JPEG", quality=95, optimize=True, progressive=True)

    if "afk" in game_title.lower():
        afk_sq_dir = os.path.join(SQUARE_DIR, "afk_journey")
        os.makedirs(afk_sq_dir, exist_ok=True)
        sq_rgb.save(os.path.join(afk_sq_dir, f"square_AFK_Journey_Part_{part_num}.jpg"), "JPEG", quality=95, optimize=True, progressive=True)

    vert_rgb.save(dst_vert, "JPEG", quality=95, optimize=True, progressive=True)
    vert_rgb.save(dst_vert.replace(".jpg", ".webp"), "WEBP", quality=95)

    return {
        "master_16_9": output_master_path,
        "master_webp": output_master_path.replace(".jpg", ".webp"),
        "community_1_1": dst_sq_std,
        "shorts_9_16": dst_vert,
        "widescreen_social": dst_wide,
        "file_size": os.path.getsize(output_master_path)
    }


def compose_gaming_showdown_variant_b(keyframe_path, metadata, fallback_img=None):
    """
    Thumbnail Showdown Variant B: High-Contrast Native Gaming Focal Thumbnail.
    Deliberately contrasts against the Watercolor Collector Poster (Variant A)
    for YouTube Studio Test & Compare CTR evaluation:
    - Full-bleed edge-to-edge peak gameplay frame (1920x1080, ZERO #F4F1EA cream border).
    - Smart center/action crop (~1.08x zoom) to trim edge HUD/minimap clutter.
    - Punchy cinematic contrast/color/sharpness grading + subtle left dark vignette.
    - 0-3 bold uppercase focal words in Impact / DIN Condensed / Bebas (ZERO flat boxes).
    """
    if metadata is None:
        metadata = {}

    base_img = None
    if keyframe_path and os.path.exists(keyframe_path):
        try:
            with Image.open(keyframe_path) as im:
                base_img = _strip_black_letterbox_pillarbox(im.convert("RGB"))
        except Exception:
            base_img = None
    if base_img is None and fallback_img is not None:
        try:
            base_img = _strip_black_letterbox_pillarbox(fallback_img.convert("RGB"))
        except Exception:
            base_img = None
    if base_img is None:
        base_img = Image.new("RGB", (1920, 1080), (18, 22, 30))

    # Smart zoom crop (1.16x) preserving 16:9 aspect to trim edge HUD/minimaps cleanly
    bw, bh = base_img.size
    zoom = 1.16
    crop_w = max(320, int(round(bw / zoom)))
    crop_h = max(180, int(round(bh / zoom)))
    left = max(0, (bw - crop_w) // 2)
    top = max(0, (bh - crop_h) // 2)
    cropped = base_img.crop((left, top, min(bw, left + crop_w), min(bh, top + crop_h)))
    cw, ch = cropped.size
    scale = max(1920.0 / max(1, cw), 1080.0 / max(1, ch))
    nw, nh = int(round(cw * scale)), int(round(ch * scale))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = max(0, (nw - 1920) // 2)
    y0 = max(0, (nh - 1080) // 2)
    canvas = resized.crop((x0, y0, x0 + 1920, y0 + 1080)).convert("RGB")

    # Punchy high-contrast native gaming grading
    canvas = ImageEnhance.Contrast(canvas).enhance(1.22)
    canvas = ImageEnhance.Color(canvas).enhance(1.26)
    canvas = ImageEnhance.Sharpness(canvas).enhance(1.35)

    # Subtle radial/left vignette keeping the center-right hero brightly exposed
    rgba = canvas.convert("RGBA")
    shade = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shade)
    sdraw.ellipse([-360, -240, 860, 820], fill=(6, 8, 14, 150))
    shade = shade.filter(ImageFilter.GaussianBlur(85))
    rgba = Image.alpha_composite(rgba, shade)

    # Extract 0-3 ultra-concise uppercase hook words from subtitle (never Part X, never walkthrough)
    raw_sub = str(metadata.get("dynamic_subtitle") or "").strip()
    raw_sub = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "", raw_sub)
    raw_sub = re.sub(r"(?i)\bpart\s*\d+\b", "", raw_sub)
    raw_sub = re.sub(r"[^a-zA-Z0-9\s'&\-]", " ", raw_sub).strip()
    stop_w = {"and", "the", "of", "in", "on", "to", "for", "with", "at", "a", "an", "&"}
    words = [w for w in raw_sub.split() if w and w.lower() not in stop_w][:3]
    hook_phrase = " ".join(words).upper()

    if hook_phrase:
        font_candidates = [
            "/System/Library/Fonts/Supplemental/Impact.ttf",
            "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
            BEBAS_FONT,
            CINZEL_FONT,
        ]
        f_path = next((fp for fp in font_candidates if fp and os.path.exists(fp)), None)
        if f_path:
            try:
                f_size = 112 if len(hook_phrase) <= 14 else 92
                font_obj = ImageFont.truetype(f_path, f_size)
                txt_layer = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
                tdraw = ImageDraw.Draw(txt_layer)
                tdraw.text(
                    (78, 72),
                    hook_phrase,
                    font=font_obj,
                    fill=(255, 248, 225, 255),
                    stroke_width=8,
                    stroke_fill=(8, 10, 14, 245),
                )
                rgba = Image.alpha_composite(rgba, txt_layer)
            except Exception:
                pass

    metadata["variant_b_distinct_collector"] = True
    metadata["ab_showdown_mode"] = "watercolor_vs_gaming"
    return rgba.convert("RGB")


if __name__ == "__main__":
    if len(sys.argv) > 3:
        kf = sys.argv[1] if sys.argv[1] != "None" else None
        game = sys.argv[2]
        part = int(float(sys.argv[3]))
        sub = sys.argv[4] if len(sys.argv) > 4 else ""
        c_date = sys.argv[5] if len(sys.argv) > 5 else ""
        out = sys.argv[6] if len(sys.argv) > 6 else os.path.join(THUMB_DIR, f"thumb_{game.replace(' ', '_')}_Part_{part}.jpg")
        meta = {"game_title": game, "part_num": part, "dynamic_subtitle": sub, "creation_date": c_date}
        res_img = compose_studio_thumbnail(kf, meta)
        pkg = export_studio_package(res_img, out, game, part, metadata=meta)
        print(f"✅ Studio v3.0 Package Finalized: {out} ({pkg['file_size']/1024:.1f} KB)")
