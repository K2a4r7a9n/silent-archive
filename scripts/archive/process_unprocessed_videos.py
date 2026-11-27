#!/usr/bin/env python3
import os
import json
import subprocess
from datetime import datetime
from scheduler import get_next_publish_time
from subtitle_generator import generate_subtitles
from thumbnail_generator import generate_ab_thumbnails
from shorts_generator import generate_short_package
from community_post_generator import generate_community_post

def process_all_unprocessed():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    unproc_dir = os.path.join(base_dir, "Unprocessed videos")
    queue_dir = os.path.join(base_dir, "upload_queue")
    thumb_dir = os.path.join(base_dir, "thumbnails")
    os.makedirs(queue_dir, exist_ok=True)
    os.makedirs(thumb_dir, exist_ok=True)

    targets = [
        {
            "raw_file": "AFK part 3.MP4",
            "game_title": "AFK Journey",
            "part_num": 3,
            "subtitle": "CELESTIAL REALM",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part3_character_bg_1788971190340.jpg",
            "chapters": [
                "00:00 - Main Quest: Esperia Chapter 3 - Celestial Realm Entry",
                "04:15 - Boss Fight: Eee-Kee & Elemental Guardians",
                "08:30 - Side Quest: Ancient Relic Excavation",
                "13:00 - AFK Tower Stage 3-20 & Supreme Ascension"
            ]
        },
        {
            "raw_file": "AFK part 4.MP4",
            "game_title": "AFK Journey",
            "part_num": 4,
            "subtitle": "ASHEN CRATER",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part4_concept_bg_1788970697848.jpg",
            "chapters": [
                "00:00 - Main Quest: Esperia Chapter 4 - Ashen Crater",
                "03:40 - Side Quest: Rune Artifact Unlocking & Volcanic Cavern",
                "07:20 - Mystic Vaults Exploration & Ancient Chest Unlocks",
                "11:00 - Guild Boss Arena Skirmishes & Supreme Hero Ascension",
                "14:40 - AFK Tower Stage 4-10 & Stage 4-50 Clears"
            ]
        },
        {
            "raw_file": "AFK part 5.MP4",
            "game_title": "AFK Journey",
            "part_num": 5,
            "subtitle": "HIGH TOWER",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part5_concept_bg_1788970725409.jpg",
            "chapters": [
                "00:00 - Main Quest: Esperia Chapter 5 - High Tower Citadel",
                "05:00 - Mythic Artifact Forging & Elemental Trial",
                "10:20 - Guild Battle Clears & Hero Ascensions",
                "16:40 - High Tower Regional Mastery"
            ]
        },
        {
            "raw_file": "AFK part 6.MP4",
            "game_title": "AFK Journey",
            "part_num": 6,
            "subtitle": "MYSTIC RUINS",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part3_character_bg_1788971190340.jpg",
            "chapters": [
                "00:00 - Main Quest: Esperia Chapter 6 - Mystic Ruins Exploration",
                "04:40 - Trial of Stars & Celestial Rune Unlocking",
                "09:15 - Boss Fight: Corrupted Guardian Skirmish",
                "15:30 - Supreme Hero Ascensions & Gear Engraving"
            ]
        },
        {
            "raw_file": "AFK part 7.MP4",
            "game_title": "AFK Journey",
            "part_num": 7,
            "subtitle": "SUPREME ASCENSION",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/afk_part3_character_bg_1788971190340.jpg",
            "chapters": [
                "00:00 - Guild Boss Arena: Supreme Trial Push",
                "05:20 - Main Quest: Esperia Chapter 7 - Ancient Sanctuary",
                "11:10 - AFK Tower Stage 7-10 & Stage 7-50 Master Clears",
                "17:40 - End Game Lineup Optimization & Tactical Mastery"
            ]
        },
        {
            "raw_file": "Crimson desert part 29.mp4",
            "game_title": "Crimson Desert",
            "part_num": 29,
            "subtitle": "HIGHLAND FORTRESS",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/cd_part29_concept_bg_1788970773382.jpg",
            "chapters": [
                "00:00 - Main Quest: Highland Fortress Siege",
                "06:30 - Boss Fight: Armored Behemoth Skirmish",
                "14:20 - Dragon Flight Battle & Castle Assault",
                "22:10 - Highland Fortress Victory & Loot Collection"
            ]
        },
        {
            "raw_file": "Hell is Us part 1.mp4",
            "game_title": "Hell Is Us",
            "part_num": 1,
            "subtitle": "MONOLITH VALLEY",
            "bg_file": "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2/hell_part1_concept_bg_1788970811357.jpg",
            "chapters": [
                "00:00 - Opening Cinematic & World Initiation",
                "04:30 - Main Quest: Exploring the Ruins of Hadea",
                "09:15 - Drone Sword Combat Mechanics & Alien Entity First Encounter",
                "15:00 - Investigation & Mystery Clues in Foggy Valley",
                "21:40 - Part 1 Regional Wrap-Up & Shelter Activation"
            ]
        }
    ]

    processed_summary = []

    for item in targets:
        raw_path = os.path.join(unproc_dir, item["raw_file"])
        if not os.path.exists(raw_path):
            print(f"Skipping missing file: {raw_path}")
            continue

        game_title = item["game_title"]
        part_num = item["part_num"]
        subtitle = item["subtitle"]
        bg_file = item["bg_file"]

        pkg_file = os.path.join(queue_dir, f"package_{game_title.replace(' ', '_')}_Part_{part_num}.json")
        if os.path.exists(pkg_file):
            print(f"Package already exists for '{game_title} Part {part_num}'. Skipping generation.")
            continue

        print(f"\n==========================================")
        print(f"[PIPELINE PROCESSOR] Processing '{game_title} Part {part_num}'")
        print(f"==========================================")

        # 1. Schedule Slot
        pub_date, pub_iso = get_next_publish_time(game_title)
        print(f"Scheduled Slot: {pub_date} at 09:00 AM EST ({pub_iso})")

        # 2. Build Title & Description
        is_mobile = "AFK" in game_title
        fps_tag = "Native Mobile 120FPS" if is_mobile else "4K 60FPS"
        title = f"{game_title} - Part {part_num}: {subtitle} | {fps_tag} No Commentary"
        if len(title) > 100:
            title = f"{game_title} - Part {part_num}: {subtitle} | {fps_tag}"

        desc = (
            f"In Part {part_num} of {game_title}, we continue our playthrough with '{subtitle}'.\n"
            f"Includes all main story objectives, side quests, boss fights, secret items, and gameplay progression.\n\n"
            f"No commentary gameplay archive — High-Definition Ultra Settings.\n\n"
            f"📍 Timestamps & Chapters:\n" + "\n".join(item["chapters"]) + "\n\n"
            f"🔔 Subscribe to The Silent Game Archive for daily high-quality 4K playthroughs:\n"
            f"https://www.youtube.com/@thesilentgamearchive\n\n"
            f"#{game_title.replace(' ', '')} #Playthrough #NoCommentary #Gameplay #4K #Part{part_num}"
        )

        meta = {
            "video_path": raw_path,
            "game_title": game_title,
            "part_num": part_num,
            "dynamic_subtitle": subtitle,
            "title": title,
            "description": desc,
            "tags": [game_title, f"{game_title} playthrough", f"{game_title} part {part_num}", "no commentary", "4k playthrough", "the silent game archive"],
            "duration": 1800.0,
            "merged_chapters": item["chapters"],
            "scheduled_date": pub_date,
            "scheduled_iso": pub_iso
        }

        # 3. Generate Subtitles
        sub_name = f"subtitles_{game_title.replace(' ', '_')}_Part_{part_num}.vtt"
        sub_path = os.path.join(queue_dir, sub_name)
        generate_subtitles(meta, sub_path)
        meta["subtitle_path"] = sub_path

        # 4. Generate Signature Dual A/B Thumbnails
        thumb_paths = generate_ab_thumbnails(meta, thumb_dir, custom_bg_file=bg_file)
        meta["thumbnail_path"] = thumb_paths["variant_a"]
        meta["thumbnail_variant_b"] = thumb_paths["variant_b"]

        # 5. Generate Short Package
        shorts_meta = generate_short_package(meta, os.path.join(base_dir, "social_media_packages/shorts"))
        meta["short_package"] = shorts_meta

        # 6. Generate Community Post
        comm_meta = generate_community_post(meta, os.path.join(base_dir, "social_media_packages/community_posts"))
        meta["community_post"] = comm_meta

        # 7. Save Queue Package
        with open(pkg_file, "w") as f:
            json.dump(meta, f, indent=2)

        print(f"SUCCESS: Created Package -> {pkg_file}")
        processed_summary.append({
            "game": game_title,
            "part": part_num,
            "publish_date": pub_date,
            "publish_iso": pub_iso,
            "package_file": pkg_file
        })

    print("\n==========================================")
    print(f"[PIPELINE COMPLETED] Processed {len(processed_summary)} Video Packages into Queue!")
    print("==========================================")
    return processed_summary

if __name__ == "__main__":
    process_all_unprocessed()
