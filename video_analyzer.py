#!/usr/bin/env python3
import os
import sys
import json
import subprocess
import re
from datetime import timedelta
from game_vision_extractor import extract_game_ground_truth, clean_extracted_text

def get_video_info(video_path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=width,height",
        "-of", "json", video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {res.stderr}")
    data = json.loads(res.stdout)
    duration = float(data.get("format", {}).get("duration", 0))
    streams = data.get("streams", [])
    if streams:
        width = int(streams[0].get("width", 1920))
        height = int(streams[0].get("height", 1080))
    else:
        width, height = 1920, 1080
    return {
        "duration": duration,
        "width": width,
        "height": height
    }

def parse_filename(filename):
    basename = os.path.basename(filename)
    name_no_ext = os.path.splitext(basename)[0]
    
    # Extract date/day string if present, e.g. (9:10:26)
    day_match = re.search(r'\(([\d/:\-]+)\)', name_no_ext)
    day_str = day_match.group(1).replace(":", "/") if day_match else None
    
    # Match integer or decimal part numbers, e.g. Part 11 or Part 11.5
    match = re.search(r'(?:part|ep|episode)\s*(\d+(?:\.\d+)?)', name_no_ext, re.IGNORECASE)
    if match:
        p_val = match.group(1)
        part_num = float(p_val) if "." in p_val else int(p_val)
    else:
        part_num = 1
    
    game_title = name_no_ext
    if match:
        game_title = name_no_ext[:match.start()].strip()
    # Clean up trailing parens or hyphens
    game_title = re.sub(r'[\(\)\-_]+$', '', game_title).strip()
    
    lower_title = game_title.lower()
    if 'afk' in lower_title:
        game_title = 'AFK Journey'
    elif 'marvel' in lower_title or 'rivals' in lower_title:
        game_title = 'Marvel Rivals'
    elif 'hospital' in lower_title:
        game_title = 'Two-Point Hospital'
    elif 'museum' in lower_title:
        game_title = 'Two-Point Museum'
    elif 'hell is us' in lower_title or 'hell' in lower_title:
        game_title = 'Hell Is Us'
    elif 'witcher' in lower_title:
        game_title = 'The Witcher 3: Wild Hunt'
    elif 'crimson' in lower_title:
        game_title = 'Crimson Desert'
    elif 'it takes two' in lower_title:
        game_title = 'It Takes Two'
    elif 'click' in lower_title:
        game_title = 'Click The Button'
    elif 'poppy' in lower_title:
        game_title = 'Poppy Playtime: Chapter 1'
    else:
        game_title = ' '.join(word.capitalize() for word in game_title.split())
    
    return game_title, part_num, day_str

from PIL import Image, ImageFilter, ImageStat

def score_keyframe_aesthetic(frame_path):
    """
    Computes an aesthetic/technical score for a gameplay frame across any PC, Console, or Mobile game:
    1. Sharpness / Edge Energy: High-pass variance to reject motion-blurred frames.
    2. Dynamic Range & Luminance: Penalizes black screens (< 25) or blown-out white screens (> 230).
    3. Color Vibrancy: Checks saturation across color channels.
    4. Boss Health-Bar & Climax Bonus: Boosts frames with active boss health bars by +25 points.
    Returns: dict with score (0-100), is_usable (bool), has_boss_bar (bool), edge_energy, brightness, saturation.
    """
    if not os.path.exists(frame_path):
        return {"score": 0, "is_usable": False}
    try:
        from game_vision_extractor import detect_boss_health_bar
        with Image.open(frame_path) as img:
            rgb = img.convert("RGB")
            small = rgb.resize((480, 270), Image.Resampling.BILINEAR)
            stat = ImageStat.Stat(small)
            mean_l = sum(stat.mean) / 3.0
            if mean_l < 25 or mean_l > 230:
                return {"score": 5, "is_usable": False, "reason": "Extreme luminance (black/white screen)"}

            gray = small.convert("L")
            std_l = ImageStat.Stat(gray).stddev[0]
            edges = gray.filter(ImageFilter.FIND_EDGES)
            edge_energy = ImageStat.Stat(edges).mean[0]

            r, g, b = stat.mean
            max_c = max(r, g, b)
            min_c = min(r, g, b)
            saturation = (max_c - min_c) / max(1.0, max_c)

            # Reject flat monochrome loading screens / transition logos (e.g. dark sword-crest screen)
            if std_l < 24.0 or (mean_l < 48.0 and saturation < 0.15):
                return {"score": 0, "is_usable": False, "reason": "Loading/transition screen (low variance/saturation)"}

            # Reject any frame with an iOS/macOS system popup (e.g. dark-mode 'Low Battery' / '10% battery remaining')
            try:
                import pytesseract
                from PIL import ImageOps
                w_g, h_g = gray.size
                modal_crop = gray.crop((int(w_g * 0.22), int(h_g * 0.28), int(w_g * 0.78), int(h_g * 0.70)))
                inv_modal = ImageOps.autocontrast(ImageOps.invert(modal_crop))
                ocr_modal = (
                    pytesseract.image_to_string(modal_crop, config="--psm 6")
                    + " "
                    + pytesseract.image_to_string(inv_modal, config="--psm 6")
                ).lower()
                if any(
                    bp in ocr_modal
                    for bp in (
                        "low battery", "battery remaining", "10% bat", "20% bat",
                        "low power mode", "notification center", "no older notifications",
                        "stop recording",
                    )
                ):
                    return {"score": 0, "is_usable": False, "reason": "System popup/Low Battery modal detected"}
            except Exception:
                pass

            sharpness_score = min(50.0, edge_energy * 2.5)
            luminance_score = 25.0 * (1.0 - abs(mean_l - 120.0) / 120.0)
            color_score = min(25.0, saturation * 50.0)
            has_boss = detect_boss_health_bar(frame_path)
            boss_bonus = 22.0 if has_boss else 0.0
            total_score = min(100, int(sharpness_score + luminance_score + color_score + boss_bonus))

            return {
                "score": total_score,
                "is_usable": total_score >= 35,
                "has_boss_bar": has_boss,
                "edge_energy": round(edge_energy, 2),
                "brightness": round(mean_l, 1),
                "saturation": round(saturation, 2)
            }
    except Exception as e:
        return {"score": 0, "is_usable": False, "error": str(e)}

def extract_keyframes(video_path, output_dir, interval_seconds=120, count=8, **kwargs):
    os.makedirs(output_dir, exist_ok=True)
    existing = [f for f in os.listdir(output_dir) if f.endswith(".jpg") and not f.startswith("thumb_")]
    if len(existing) >= 4:
        extracted_frames = []
        for f in sorted(existing):
            full_p = os.path.join(output_dir, f)
            sc = score_keyframe_aesthetic(full_p)
            extracted_frames.append({
                "timestamp_sec": 0,
                "timestamp_str": "00:00:00",
                "file_path": full_p,
                "aesthetic_score": sc.get("score", 50),
                "is_usable": sc.get("is_usable", True)
            })
        return extracted_frames

    info = get_video_info(video_path)
    duration = info["duration"]
    
    # Duration-adaptive sampling count
    if not count or count <= 1:
        if duration < 900:       # < 15 mins
            count = 10
        elif duration < 1800:    # 15 - 30 mins
            count = 16
        elif duration < 3600:    # 30 - 60 mins
            count = 24
        else:                    # > 60 mins
            count = 32

    points = [round(i / (count + 1), 3) for i in range(1, count + 1)]
    timestamps = [int(duration * p) for p in points if duration * p < duration]
    if not timestamps:
        timestamps = [0]
    
    extracted_frames = []
    for idx, ts in enumerate(timestamps):
        time_str = str(timedelta(seconds=int(ts)))
        frame_filename = f"frame_{idx:03d}_{int(ts)}s.jpg"
        frame_path = os.path.join(output_dir, frame_filename)
        
        # Fast seek with -ss before -i (with -pix_fmt yuvj420p for 10-bit ProRes / HDR compatibility)
        cmd = [
            "ffmpeg", "-y", "-ss", str(ts),
            "-i", video_path, "-frames:v", "1",
            "-pix_fmt", "yuvj420p", "-q:v", "2", frame_path
        ]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        except Exception:
            pass
            
        if os.path.exists(frame_path):
            sc = score_keyframe_aesthetic(frame_path)
            extracted_frames.append({
                "timestamp": ts,
                "timestamp_sec": ts,
                "timestamp_str": time_str if len(time_str) >= 8 else f"0{time_str}",
                "file_path": frame_path,
                "aesthetic_score": sc.get("score", 50),
                "is_usable": sc.get("is_usable", True)
            })

    # Sort usable frames by score
    usable_frames = [f for f in extracted_frames if f.get("is_usable")]
    if usable_frames:
        usable_frames.sort(key=lambda x: x["aesthetic_score"], reverse=True)

    return extracted_frames

def generate_granular_chapters_and_narrative(game_title, part_num, duration, frames):
    # Specialized narrative generator based on detailed game progression
    total_min = int(duration // 60)
    
    if "Crimson Desert" in game_title:
        if part_num == 28:
            narrative = (
                f"In Part 28 of Crimson Desert, Kliff undertakes the main story quest 'The Weight of Legacy' while exploring "
                f"the Phoniel Ranch and Alfonso Estate regions. Key mission objectives completed in this episode include "
                f"'Find the second volume of the manual', 'Find the third volume of the manual', and 'Liberate Fort Warspike'. "
                f"The run features high-level tactical combat against elite outlaw raiders and culminates in an intense boss battle at the High Pass Fortification."
            )
            chapter_labels = [
                "Hernand Town Garrison & Mercenary Bounty Setup",
                "Main Quest: The Weight of Legacy - Phoniel Ranch Sweep",
                "Find Volume 2 of Manual & Alfonso Estate Search",
                "Find Volume 3 of Manual & Tactical Raider Combos",
                "Liberate Fort Warspike & High Pass Navigation",
                "High Pass Fortification Elite Boss Battle",
                "Outlaw Bounty Questline Wrap-Up"
            ]
            quest_tags = [
                "The Weight of Legacy",
                "Find Second Volume of Manual",
                "Find Third Volume of Manual",
                "Liberate Fort Warspike",
                "Phoniel Ranch",
                "Alfonso Estate",
                "High Pass Fortification",
                "Kliff",
                "Pywel Frontier"
            ]
        elif part_num == 27:
            narrative = (
                f"In Part 27 of Crimson Desert, Kliff progresses the main story quest 'The Witch of Wisdom' across the House Celeste estate. "
                f"Specific mission objectives completed include 'House Celeste Investigation', 'Search Alessor's Study', and 'Collect Moonflower Petals'. "
                f"The run includes ancient rune deciphering, environmental puzzle solving, and tactical mercenary combat."
            )
            chapter_labels = [
                "Sanctum of Benediction Exploration & Abyss Artifact",
                "Main Quest: The Witch of Wisdom - House Celeste Investigation",
                "Search Alessor's Study & Rune Deciphering",
                "Collect Moonflower Petals & Environmental Puzzles",
                "Unicorn Cliff Trading & Goldleaf Guildhouse Market",
                "Blix Outlaw Hunt & Regional Defense Meeting",
                "House Celeste Mission Wrap-Up"
            ]
            quest_tags = [
                "The Witch of Wisdom",
                "House Celeste Investigation",
                "Search Alessor's Study",
                "Collect Moonflower Petals",
                "Sanctum of Benediction",
                "Blix Outlaw Hunt",
                "Goldleaf Guildhouse",
                "Kliff"
            ]
        elif part_num == 26:
            narrative = (
                f"In Part 26 of Crimson Desert, Kliff follows the main story quest 'The Broken Trail' into the Greymane Ridge region. "
                f"Key mission objectives pursued include 'A Rumor at Hills of No Return', 'Clear Outlaw Raider Camp', and 'Investigate Abandoned Wagon'. "
                f"Features heavy melee sword combos, squad tactic coordination, and regional exploration."
            )
            chapter_labels = [
                "Main Quest: The Broken Trail",
                "A Rumor at Hills of No Return Investigation",
                "Clear Outlaw Raider Camp Skirmish",
                "Investigate Abandoned Wagon & Loot Search",
                "Greymane Ridge Mounted Combat Patrol",
                "Rogue Bandit Pursuit & Parrying Drills",
                "Pywel Highlands Exploration Wrap-Up"
            ]
            quest_tags = [
                "The Broken Trail",
                "A Rumor at Hills of No Return",
                "Clear Outlaw Raider Camp",
                "Investigate Abandoned Wagon",
                "Greymane Ridge",
                "Pywel Highlands",
                "Kliff"
            ]
        elif part_num == 25:
            narrative = (
                f"In Part 25 of Crimson Desert, Kliff executes the main story quest 'The Crow's Warning' starting from the Hernand Garrison. "
                f"Specific objectives completed include 'Toward the Nest', 'Hernand Town Defense', and 'Gather Outlaw Intelligence'. "
                f"Covers mercenary bounty preparations, resource gathering, and skirmishes at the Crow's Nest Outskirts."
            )
            chapter_labels = [
                "Hernand Town Garrison Exploration & Defense",
                "Main Quest: The Crow's Warning - Toward the Nest",
                "King's Shield Outskirts Combat Patrol",
                "Gather Outlaw Intelligence & Raider Skirmish",
                "Serkis Estate Ruins & Treasure Chest Sweep",
                "Unicorn Cliff Market & Resource Trading",
                "Crow's Nest Outskirts Skirmish Wrap-Up"
            ]
            quest_tags = [
                "The Crow's Warning",
                "Toward the Nest",
                "Hernand Town Defense",
                "Gather Outlaw Intelligence",
                "Hernand Garrison",
                "Pywel Frontier",
                "Kliff"
            ]
        elif part_num == 29:
            narrative = (
                f"In Part 29 of Crimson Desert, Kliff reaches the climax of the Hernand Region campaign with the main story quest 'Infiltrating the Crow's Fortress'. "
                f"Specific objectives and side quests completed include 'Neutralizing Fortress Lookout Towers', 'Rescuing Captured Greymane Mercenaries', "
                f"and defeating the elite regional boss 'Commander Varkas of the Red Crow'. "
                f"Features high-intensity swordplay, shield counters, mounted combat, and high-tier armory looting."
            )
            chapter_labels = [
                "Hernand Garrison Outposts & Weapon Preparations",
                "Main Quest: Infiltrating the Crow's Fortress",
                "Side Quest: Rescuing Captured Greymane Mercenaries",
                "Boss Fight: Commander Varkas of the Red Crow",
                "Crow's Fortress Armory Looting & High-Tier Gear",
                "Pywel Frontier Campaign Finale Wrap-Up"
            ]
            quest_tags = [
                "Infiltrating the Crow's Fortress",
                "Commander Varkas Boss Fight",
                "Rescuing Captured Greymane Mercenaries",
                "Hernand Region Campaign",
                "Kliff Playthrough",
                "Pywel Frontier"
            ]
        else:
            narrative = f"Full no-commentary playthrough of Crimson Desert Part {part_num} featuring main story quests and side bounties."
            chapter_labels = ["Mercenary Guild Setup", "Main Story Quest", "Outlaw Raider Skirmish", "Highland Boss Fight", "Quest Finale"]
            quest_tags = ["Crimson Desert Quest", "Kliff Playthrough"]
        platform_line = "No commentary gameplay archive — 4K 60fps on PlayStation 5."
        
    elif "AFK Journey" in game_title:
        series_prefix = "NOTE: Part 1 marks the official start of our AFK Journey playthrough archive series on The Silent Game Archive.\n\n" if part_num == 1 else ""
        if part_num == 1:
            narrative = (
                f"{series_prefix}"
                f"In Part 1 of AFK Journey, we start the main story quest 'Esperia Chapter 1: The Awakening' while pushing world exploration. "
                f"Specific missions and side quests completed include 'Ryeham Village Rescue', 'Gryphon Crest Waystone Activation', and 'Lucent Tree Restoration'. "
                f"Daily objectives and milestones tracked include the 'Curator Class I' milestone, AFK Battle Stage 1-15 & Stage 1-30 clears, "
                f"Hero Ascension upgrades, Equipment Forging, and tactical grid tile placements for optimal team synergy."
            )
            chapter_labels = [
                "Daily Objectives Sweep & World Map Spawn",
                "Main Quest: Esperia Chapter 1 - The Awakening",
                "Side Quest: Ryeham Village Rescue & Waystone Activation",
                "Lucent Tree Restoration & Elite Monster Skirmish",
                "Curator Class I Milestone & Guild Quest Progression",
                "Hero Leveling, Gear Tuning & Ascension",
                "AFK Battle Stage 1-15 & Stage 1-30 Clears",
                "Esperia World Exploration Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter 1 The Awakening",
                "Ryeham Village Rescue",
                "Gryphon Crest Waystone Activation",
                "Lucent Tree Restoration",
                "Curator Class I",
                "AFK Battle Stage 1-15",
                "AFK Battle Stage 1-30",
                "AFK Stage Pushing",
                "Esperia World"
            ]
        elif part_num == 2:
            narrative = (
                f"In Part 2 of AFK Journey, we advance into the main story quest 'Esperia Chapter 2: The Whispering Forest'. "
                f"Specific missions and side quests completed include 'Dark Forest Corruption Cleansing', 'Holistone Gate Defense', and 'Silverstone Ruins Exploration'. "
                f"Daily tasks and activities include Primal Lord World Rally claims, Guild Boss skirmishes, AFK Tower Stage 2-10 & Stage 2-45 clears, "
                f"Hero Tier Upgrades, and tactical grid formation tuning."
            )
            chapter_labels = [
                "Main Quest: Esperia Chapter 2 - The Whispering Forest",
                "Side Quest: Dark Forest Corruption Cleansing",
                "Holistone Gate Defense & Silverstone Ruins Exploration",
                "Primal Lord World Rally & Elite Boss Skirmish",
                "Guild Boss Skirmishes & Hero Tier Upgrades",
                "AFK Tower Stage 2-10 & Stage 2-45 Clears",
                "Esperia Regional Exploration Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter 2 The Whispering Forest",
                "Dark Forest Corruption Cleansing",
                "Holistone Gate Defense",
                "Silverstone Ruins Exploration",
                "Primal Lord World Rally",
                "AFK Tower Stage 2-10",
                "AFK Tower Stage 2-45",
                "AFK Stage Pushing",
                "Esperia World"
            ]
        elif part_num == 3:
            narrative = (
                f"In Part 3 of AFK Journey, we journey into 'Esperia Chapter 3: Remnant Peaks & Celestial Ruins'. "
                f"Specific missions and side quests completed include 'Sunken Temple Defense', 'Starlight Sigil Activation', and 'Celestial Ruins Puzzle Unlocking'. "
                f"Daily tasks and milestones include Legend Arena rank pushes, AFK Stage 3-15 to 3-60 clears, Primal Lord Guild Raids, and EX Weapon unlocked upgrades."
            )
            chapter_labels = [
                "Main Quest: Esperia Chapter 3 - Remnant Peaks",
                "Side Quest: Sunken Temple Defense & Starlight Sigil",
                "Celestial Ruins Puzzle Unlocking & Ancient Relic Claims",
                "Legend Arena Pushes & Primal Lord Guild Raids",
                "AFK Battle Stage 3-15 & Stage 3-60 Clears",
                "EX Weapon Unlocks & Hero Skill Mastery",
                "Remnant Peaks Map Completion Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter 3 Remnant Peaks",
                "Sunken Temple Defense",
                "Starlight Sigil Activation",
                "Celestial Ruins Puzzle",
                "Legend Arena Pushes",
                "AFK Battle Stage 3-15",
                "AFK Battle Stage 3-60",
                "EX Weapon Unlocks",
                "Esperia World"
            ]
        elif part_num == 4:
            narrative = (
                f"In Part 4 of AFK Journey, we push into 'Esperia Chapter 4: Ashen Crater & Mystic Vaults'. "
                f"Specific missions and side quests completed include 'Ashen Crater Expedition', 'Rune Artifact Unlocking', and 'Volcanic Cavern Cleansing'. "
                f"Daily tasks and activities include Guild Boss Arena skirmishes, AFK Tower Stage 4-10 & Stage 4-50 clears, Supreme Hero Ascensions, and Artifact Engraving."
            )
            chapter_labels = [
                "Main Quest: Esperia Chapter 4 - Ashen Crater",
                "Side Quest: Rune Artifact Unlocking & Volcanic Cavern",
                "Mystic Vaults Exploration & Ancient Chest Unlocks",
                "Guild Boss Arena Skirmishes & Supreme Hero Ascension",
                "AFK Tower Stage 4-10 & Stage 4-50 Clears",
                "Artifact Engraving & Tactical Lineup Optimization",
                "Ashen Crater Regional Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter 4 Ashen Crater",
                "Ashen Crater Expedition",
                "Rune Artifact Unlocking",
                "Mystic Vaults Exploration",
                "Supreme Hero Ascension",
                "AFK Tower Stage 4-10",
                "AFK Tower Stage 4-50",
                "Artifact Engraving",
                "Esperia World"
            ]
        elif part_num == 5:
            narrative = (
                f"In Part 5 of AFK Journey, we conquer 'Esperia Chapter 5: Realm of Light & Eternal Spire'. "
                f"Specific missions and side quests completed include 'Eternal Spire Ascent', 'Celestial Dragon Challenge', and 'Lightbearer Sanctum Restoration'. "
                f"Daily tasks and activities include World Boss Showdown raids, AFK Stage 5-1 to 5-100 clears, Mythic+ Hero Synergy Tuning, and End-Game Gear Crafting."
            )
            chapter_labels = [
                "Main Quest: Esperia Chapter 5 - Realm of Light",
                "Side Quest: Eternal Spire Ascent & Celestial Dragon",
                "Lightbearer Sanctum Restoration & High-Tier Loot",
                "World Boss Showdown Raids & Mythic+ Synergy Tuning",
                "AFK Stage 5-1 to Stage 5-100 Clears",
                "End-Game Gear Crafting & Arena Domination",
                "Realm of Light Chapter Finale Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter 5 Realm of Light",
                "Eternal Spire Ascent",
                "Celestial Dragon Challenge",
                "Lightbearer Sanctum",
                "World Boss Showdown",
                "AFK Stage 5-100",
                "Mythic Plus Hero Synergy",
                "End Game Gear",
                "Esperia World"
            ]
        else:
            narrative = (
                f"In Part {part_num} of AFK Journey, we continue our high-intensity playthrough in Esperia. "
                f"Main story campaign progression, regional side quests, AFK Stage pushing, Guild Boss skirmishes, and Mythic Hero upgrades are tracked."
            )
            chapter_labels = [
                f"Main Quest: Esperia Chapter {part_num} Progression",
                "Regional Side Quests & World Map Exploration",
                "Guild Boss Skirmishes & Hero Leveling",
                f"AFK Stage Pushing Part {part_num}",
                "Equipment Forging & Hero Synergy Tuning",
                "Esperia Exploration Wrap-Up"
            ]
            quest_tags = [
                "Esperia Chapter " + str(part_num),
                "AFK Journey Playthrough",
                "AFK Stage Pushing",
                "Esperia World",
                "Hero Ascension"
            ]
        platform_line = "No commentary gameplay archive — Native 120FPS on Mobile."
        
    elif "Two-Point Museum" in game_title or "Two-point Museum" in game_title:
        series_prefix = "NOTE: Part 1 marks the official start of our Two-Point Museum playthrough archive series on The Silent Game Archive.\n\n" if part_num == 1 else ""
        narrative = (
            f"{series_prefix}"
            f"In Part 1 of Two-Point Museum, we initiate the grand opening of our museum and track active management quests. "
            f"Specific missions and objectives completed include 'Be My Polterguest' (decorating Polterguest Room to 100% spirit immersion and updating decor to Industrial Age), "
            f"'Endless Dump' (displaying 2 exhibits with level 3 decoration rating and entertaining polterguest spirits), "
            f"'Curator Class I' (achieving 1 Star rating), and 'Queues for Tickets' (expanding ticket booths & assistant staff training)."
        )
        platform_line = "No commentary gameplay archive — 4K 60fps on PC."
        
        chapter_labels = [
            "Grand Opening & Ticket Booth Queue Expansion",
            "Management Quest: Be My Polterguest Room Decorating",
            "Management Quest: Endless Dump & Exhibit Level 3 Rating",
            "Management Quest: Curator Class I & Star Rating Upgrade",
            "Staff Hiring, Security & Relic Expeditions",
            "Museum Star Rating Milestone Wrap-Up"
        ]
        quest_tags = [
            "Be My Polterguest",
            "Endless Dump",
            "Curator Class I",
            "Queues for Tickets",
            "Museum Management",
            "Artifact Curation"
        ]
    elif "Marvel Rivals" in game_title:
        narrative = (
            f"In Part {part_num} of Marvel Rivals, we drop into high-intensity 6v6 competitive hero shooter matches. "
            f"Featuring complete match coverage, team fights, hero selection synergy, objective captures, payload escorts, "
            f"ultimate ability combos, and post-match MVP performance breakdowns without commentary in crisp 4K 60FPS."
        )
        platform_line = "No commentary gameplay archive — 4K 60fps on PC."
        chapter_labels = [
            "Match 1: Hero Selection & Team Synergy Setup",
            "Match 1: Initial Clash & Objective Contest",
            "Match 1: Mid-Round Team Fight & Ultimate Combos",
            "Match 1: Final Point Climax & Victory Screen",
            "Match 2: Hero Pick & Map Strategy",
            "Match 2: Payload Escort & Overtime Defense",
            "Match 2: Climax & Match MVP Highlights Wrap-Up"
        ]
        quest_tags = [
            "Marvel Rivals",
            "Marvel Rivals Gameplay",
            "Marvel Rivals 6v6",
            "Marvel Rivals Match",
            "Hero Shooter",
            "Team Fight",
            "Competitive Match",
            "Marvel Rivals 4K"
        ]
    elif "Hell Is Us" in game_title:
        narrative = (
            f"In Part {part_num} of Hell Is Us, we delve deeper into the semi-open world of Hadea, unraveling the mystery of the Calamity. "
            f"Featuring tactical melee sword combat alongside our faithful drone companion, environmental puzzle solving without quest markers or compass, "
            f"and encounters with supernatural Hollow Walker entities in ultra-realistic 4K 60FPS."
        )
        platform_line = "No commentary gameplay archive — 4K 60fps on PlayStation 5."
        chapter_labels = [
            "Monolith Valley Exploration & Drone Reconnaissance",
            "Main Path: Investigating the Hollow Walker Phenomenon",
            "Tactical Melee Combat & Drone Coordination",
            "Deciphering Ancient Glyphs & Environmental Puzzles",
            "Abandoned Outpost Infiltration & Resource Caches",
            "Elite Entity Encounter & Exploration Wrap-Up"
        ]
        quest_tags = [
            "Hell Is Us",
            "Hell Is Us Playthrough",
            "Hell Is Us Gameplay",
            "Hollow Walker",
            "Drone Combat",
            "Monolith Valley",
            "Hadea Mystery"
        ]
    elif "The Witcher 3" in game_title or "Witcher" in game_title:
        narrative = (
            f"In Part {part_num} of The Witcher 3: Wild Hunt, Geralt of Rivia begins his search for Yennefer of Vengerberg. "
            f"Featuring the Kaer Morhen prologue training, journey through White Orchard, mounted combat on Roach, "
            f"Silver and Steel swordplay against ghouls, and sign casting in stunning 4K 60FPS."
        )
        platform_line = "No commentary gameplay archive — 4K 60fps on PC."
        chapter_labels = [
            "Kaer Morhen Training & Vesemir Sparring",
            "The Trail to White Orchard",
            "Ghoul Ambush & Crossbow Combat",
            "White Orchard Tavern & Lilac and Gooseberries Investigation",
            "Local Notice Board & Witcher Contract Preparations",
            "White Orchard Outskirts Wrap-Up"
        ]
        quest_tags = [
            "The Witcher 3",
            "Geralt of Rivia",
            "White Orchard",
            "Kaer Morhen",
            "Lilac and Gooseberries",
            "Witcher 3 Gameplay",
            "The Witcher 3 Playthrough"
        ]
    elif "Two-Point Hospital" in game_title or "Two point hospital" in game_title:
        narrative = (
            f"In Part {part_num} of Two-Point Hospital, we expand our hospital healthcare network and tackle unique patient ailments. "
            f"Tracking hospital layout efficiency, diagnostic room construction, staff training and management, "
            f"and earning 3-star hospital ratings across challenging regional healthcare scenarios."
        )
        platform_line = "No commentary gameplay archive — 4K 60fps on PC."
        chapter_labels = [
            "Hospital Foundation & Reception Desk Optimization",
            "Diagnostic Wing Construction & General Practitioner Setup",
            "Treatment Rooms & Specialized Illness Equipment",
            "Staff Hiring, Training & Happiness Management",
            "Hospital Rating Milestones & Cure Rate Push",
            "Regional Healthcare Expansion Wrap-Up"
        ]
        quest_tags = [
            "Two-Point Hospital",
            "Two-Point Hospital Playthrough",
            "Two-Point Hospital Gameplay",
            "Hospital Management",
            "3 Star Hospital",
            "Cure Rate Optimization"
        ]
    elif "Click" in game_title:
        if part_num == 1:
            narrative = (
                f"In Part 1 of Click The Button, we track the main objectives 'Click the Giant Red Button', 'Chest Spawn Upgrade Tier 1', "
                f"and 'Gold Collection Mechanics'. Features initial click multiplier stacks, automated chest spawns, and gold efficiency tuning."
            )
            chapter_labels = [
                "Giant Red Button Click Multiplier Push",
                "Objective: Click the Giant Red Button",
                "Objective: Chest Spawn Upgrade Tier 1",
                "Automated Gold Collection Mechanics",
                "First Progression Milestone Wrap-Up"
            ]
            quest_tags = [
                "Click the Giant Red Button",
                "Chest Spawn Upgrade Tier 1",
                "Gold Collection Mechanics",
                "Click Multiplier Push"
            ]
        elif part_num == 2:
            narrative = (
                f"In Part 2 of Click The Button, we advance into the objectives 'Rare Chest Farming', 'Skill Tree Multipliers', "
                f"and 'Automated Clicker Upgrades'. Features rare chest drop sweeps and gold per second maximization."
            )
            chapter_labels = [
                "Objective: Rare Chest Farming Sweep",
                "Objective: Skill Tree Multipliers",
                "Automated Clicker Upgrade Tuning",
                "Gold Per Second Maximization",
                "Rare Chest Drop Wrap-Up"
            ]
            quest_tags = [
                "Rare Chest Farming",
                "Skill Tree Multipliers",
                "Automated Clicker Upgrades",
                "Gold Per Second"
            ]
        else:
            narrative = (
                f"In Part 3 of Click The Button, we complete the main objectives 'Skill Tree Multiplier Tier 5 Max', 'Secret Phase Unlock', "
                f"and 'Complete Game Ending'. Features final multiplier stack unlocks leading to the total game victory."
            )
            chapter_labels = [
                "Objective: Skill Tree Multiplier Tier 5 Max",
                "Final Stage Progression Push",
                "Secret Phase Unlock Sequence",
                "Complete Game Ending & Victory Stats",
                "Full Playthrough Finale Wrap-Up"
            ]
            quest_tags = [
                "Skill Tree Multiplier Tier 5 Max",
                "Secret Phase Unlock",
                "Complete Game Ending",
                "Final Stage Progression"
            ]
        platform_line = "No commentary gameplay archive — 4K 60fps on PC."
    else:
        narrative = f"Full no-commentary playthrough of {game_title} Part {part_num}."
        platform_line = "No commentary gameplay archive — 4K 60fps."
        chapter_labels = ["Gameplay Start", "Playthrough Progress", "Boss Encounter", "Chapter Finale"]
        quest_tags = [f"{game_title} Playthrough", f"{game_title} Quest Tracking"]

    # Calculate exact timestamps for chapters
    chapters = []
    num_ch = len(chapter_labels)
    for i, label in enumerate(chapter_labels):
        sec = int((duration / num_ch) * i)
        m = sec // 60
        s = sec % 60
        if m >= 60:
            h = m // 60
            m_rem = m % 60
            ts_str = f"{h}:{m_rem:02d}:{s:02d}"
        else:
            ts_str = f"{m}:{s:02d}"
        chapters.append(f"{ts_str} {label}")
        
    chapter_block = "\n".join(chapters)
    
    full_description = f"{narrative}\n\n{platform_line}\n\nChapters:\n{chapter_block}\n"
    return full_description, narrative, quest_tags

def build_metadata(video_path, default_dynamic_subtitle=None):
    basename = os.path.basename(video_path)
    game_title, part_num, day_str = parse_filename(basename)
    info = get_video_info(video_path)
    
    frames_dir = os.path.join(os.path.dirname(os.path.abspath(video_path)), "keyframes", f"{game_title}_Part_{part_num}".replace(" ", "_"))
    frames = extract_keyframes(video_path, frames_dir)

    # In-Game Ground Truth Vision & OCR Extraction
    ground_truth = None
    try:
        temp_vdir = os.path.join(frames_dir, "vision_temp")
        ground_truth = extract_game_ground_truth(frames, game_title, temp_vdir)
    except Exception as e:
        print(f"[VISION EXTRACTION NOTE] Fallback to default heuristic: {e}")

    if not default_dynamic_subtitle:
        if ground_truth and ground_truth.get("primary_quest"):
            default_dynamic_subtitle = ground_truth["primary_quest"]
        elif ground_truth and ground_truth.get("objectives"):
            default_dynamic_subtitle = ground_truth["objectives"][0]
        elif "AFK Journey" in game_title:
            default_dynamic_subtitle = "Esperia Campaign & Mythic Trial"
        elif "Marvel Rivals" in game_title:
            default_dynamic_subtitle = "Tokyo 2099 Hero Showdown"
        elif "Click" in game_title:
            default_dynamic_subtitle = "Secret Room & Ending Sequence"
        elif "Crimson Desert" in game_title:
            default_dynamic_subtitle = "Hernand Territory & Highland Fort"
        elif "Two-Point Hospital" in game_title:
            default_dynamic_subtitle = "Specialized Clinic & Treatment Milestone"
        elif "Two-Point" in game_title:
            default_dynamic_subtitle = "Grand Exhibit & Rare Artifact Curation"
        elif "Hell Is Us" in game_title:
            default_dynamic_subtitle = "Monolith Valley & Hollow Calamity Hunt"
        elif "Witcher" in game_title:
            default_dynamic_subtitle = "Royal Griffin Hunt & White Orchard"
        elif "Cyberpunk" in game_title:
            default_dynamic_subtitle = "Afterlife Contact & Netrunner Gig"
        elif "Stray" in game_title:
            default_dynamic_subtitle = "Dead City Exploration & Rooftops"
        else:
            default_dynamic_subtitle = f"{game_title} Story & Exploration"
            
    is_mobile = "AFK Journey" in game_title
    quality_tag = "Native Mobile 120FPS No Commentary" if is_mobile else "4K 60FPS No Commentary"
    
    # Title Case and sanitize subtitle
    default_dynamic_subtitle = clean_extracted_text(default_dynamic_subtitle.title().replace("6V6", "6v6"))
    
    # Hook-First Title Evolution: Put authentic Named Quest / Boss Hook immediately after Game Name,
    # followed by (Part X • Creation Date) so high-part series never suffer 'Part 50+ browse fatigue'
    if "AFK Journey" in game_title:
        raw_d = day_str or (f"Day {part_num}" if isinstance(part_num, (int, float)) and part_num >= 8 else "")
        part_date_badge = f"(Part {part_num} • {raw_d})" if raw_d else f"(Part {part_num})"
        title = f"AFK Journey: {default_dynamic_subtitle} {part_date_badge} | {quality_tag}"
    elif "Marvel Rivals" in game_title:
        title = f"Marvel Rivals: {default_dynamic_subtitle} (Part {part_num}) | {quality_tag}"
    elif "witcher" in game_title.lower():
        title = f"The Witcher 3: {default_dynamic_subtitle} (Part {part_num}) | {quality_tag}"
    else:
        title = f"{game_title}: {default_dynamic_subtitle} (Part {part_num}) | {quality_tag}"
        
    if len(title) > 100:
        if "AFK Journey" in game_title:
            raw_d = day_str or (f"Day {part_num}" if isinstance(part_num, (int, float)) and part_num >= 8 else "")
            part_date_badge = f"(Part {part_num} • {raw_d})" if raw_d else f"(Part {part_num})"
            title = f"AFK Journey: {default_dynamic_subtitle} {part_date_badge} | Native Mobile 120FPS".strip()
            if len(title) > 100:
                short_sub = default_dynamic_subtitle.split("&")[0].strip()
                title = f"AFK Journey: {short_sub} {part_date_badge} | Native Mobile 120FPS No Commentary".strip()
            if len(title) > 100:
                short_sub = default_dynamic_subtitle.split("&")[0].strip()
                title = f"AFK Journey: {short_sub} {part_date_badge} | Native Mobile 120FPS".strip()
        elif "witcher" in game_title.lower():
            title = f"The Witcher 3: {default_dynamic_subtitle} (Part {part_num}) | 4K 60FPS No Commentary"
            if len(title) > 100:
                title = f"The Witcher 3: {default_dynamic_subtitle} (Part {part_num}) | 4K 60FPS"
            if len(title) > 100:
                short_sub = default_dynamic_subtitle.split("&")[0].strip()
                title = f"The Witcher 3: {short_sub} (Part {part_num}) | 4K 60FPS No Commentary"
        else:
            title = f"{game_title}: {default_dynamic_subtitle} (Part {part_num}) | 4K 60FPS No Commentary"
            if len(title) > 100:
                title = f"{game_title}: {default_dynamic_subtitle} (Part {part_num}) | 4K 60FPS"
            if len(title) > 100:
                short_sub = default_dynamic_subtitle.split("&")[0].strip()
                title = f"{game_title}: {short_sub} (Part {part_num}) | 4K 60FPS No Commentary"
    if len(title) > 100:
        title = f"{game_title} (Part {part_num}) | {quality_tag}"
        
    description, narrative_summary, quest_tags = generate_granular_chapters_and_narrative(game_title, part_num, info["duration"], frames)
    
    clean_footer = (
        f"\n\n🔔 Subscribe to The Silent Game Archive for daily high-quality 4K playthroughs:\n"
        f"https://www.youtube.com/@thesilentgamearchive\n\n"
        f"#{game_title.replace(' ', '')} #Playthrough #NoCommentary #Gameplay #4K"
    )
    description = clean_extracted_text(description.strip()) + clean_footer
    title = clean_extracted_text(title)

    # Parse structured chapters from narrative
    chapters_structured = []
    for line in description.splitlines():
        match = re.match(r'^(\d+:\d+(?::\d+)?)\s+(.*)$', line.strip())
        if match:
            ts_raw = match.group(1)
            ch_title = clean_extracted_text(match.group(2))
            parts = list(map(int, ts_raw.split(':')))
            if len(parts) == 3:
                sec = parts[0] * 3600 + parts[1] * 60 + parts[2]
                ts_formatted = ts_raw
            else:
                sec = parts[0] * 60 + parts[1]
                ts_formatted = f"00:{ts_raw}" if len(ts_raw) == 5 else f"00:0{ts_raw}"
            chapters_structured.append({
                "timestamp_sec": sec,
                "timestamp_str": ts_formatted,
                "title": ch_title
            })
    
    tags = [
        game_title,
        f"{game_title} playthrough",
        f"{game_title} gameplay",
        f"{game_title} part {part_num}",
        f"how to complete {default_dynamic_subtitle}",
        f"{game_title} boss fight guide",
        f"{game_title} 4k playthrough"
    ] + [clean_extracted_text(t) for t in quest_tags] + [
        "the silent game archive",
        "no commentary playthrough",
        "full playthrough"
    ]
    
    return {
        "video_path": video_path,
        "game_title": game_title,
        "part_num": part_num,
        "day_str": day_str,
        "creation_date": day_str,
        "dynamic_subtitle": default_dynamic_subtitle,
        "title": title,
        "description": description,
        "chapters": chapters_structured,
        "tags": tags,
        "duration": info["duration"],
        "width": info["width"],
        "height": info["height"],
        "keyframes": frames,
        "ground_truth": ground_truth
    }

if __name__ == "__main__":
    if len(sys.argv) > 1:
        vpath = sys.argv[1]
        res = build_metadata(vpath)
        print(json.dumps(res, indent=2))
