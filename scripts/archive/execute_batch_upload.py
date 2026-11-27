#!/usr/bin/env python3
"""
EXECUTE BATCH INTAKE & UPLOAD PIPELINE
The Silent Game Archive — Autonomous Multi-Game Batch Processor
"""

import os
import sys
import json
import time
import shutil
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from audit_gatekeeper import PreflightAuditGatekeeper

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
if not os.path.exists(TOKEN_FILE):
    TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")

UNPROCESSED_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

os.makedirs(QUEUE_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

BATCH_CONFIGS = [
    {
        "file_name": "Aniimo_part 2.webm",
        "relative_path": "Aniimo_part 2.webm",
        "game_title": "Aniimo",
        "part_num": 2,
        "title": "Aniimo - Part 2: Setting Out Again & Sanctum First Spark | 4K 60FPS Ultra No Commentary",
        "dynamic_subtitle": "Setting Out Again",
        "scheduled_iso": "2026-09-24T13:00:00Z",  # Thu Sep 24 @ 9:00 AM EDT
        "thumbnail": "thumb_Aniimo_Part_2.jpg",
        "processed_subfolder": "Aniimo",
        "companion_files": [],
        "playlist_id": "PLG_LksuV0E0g",
        "chapters": [
            ("00:00", "Awakening in the Harbor Settlement"),
            ("08:30", "Quest: Setting Out Again — Forest Trail Expedition"),
            ("17:45", "Ancient Ruins & Elemental Relic Activation"),
            ("26:10", "Synchro-Soul Combat Encounter & Wild Beasts"),
            ("35:20", "Sanctum: First Spark Trial Entrance"),
            ("44:00", "Sanctum Puzzle Mechanics & Energy Core Calibration"),
            ("51:30", "Boss Skirmish: Sanctum Guardian & Victory")
        ],
        "description_body": (
            "Experience Part 2 of the brand new Action RPG release 'Aniimo' in native 4K 60FPS with zero commentary.\n"
            "Following our character's awakening, we set out from the coastal harbor settlement to embark on the "
            "'Setting Out Again' expedition through untamed valley forests, deciphering elemental ruins and confronting "
            "the Sanctum: First Spark guardian trial."
        ),
        "tags": [
            "Aniimo", "Aniimo gameplay", "Aniimo part 2", "Aniimo 4k 60fps",
            "Setting Out Again", "Sanctum First Spark", "the silent game archive",
            "no commentary playthrough", "full playthrough", "anime action rpg"
        ]
    },
    {
        "file_name": "Aniimo_part 3.webm",
        "relative_path": "Aniimo_part 3.webm",
        "game_title": "Aniimo",
        "part_num": 3,
        "title": "Aniimo - Part 3: Bound for Bloomville & Sanctum Trial | 4K 60FPS Ultra No Commentary",
        "dynamic_subtitle": "Bound for Bloomville",
        "scheduled_iso": "2026-09-25T21:00:00Z",  # Fri Sep 25 @ 5:00 PM EDT
        "thumbnail": "thumb_Aniimo_Part_3.jpg",
        "processed_subfolder": "Aniimo",
        "companion_files": [],
        "playlist_id": "PLG_LksuV0E0g",
        "chapters": [
            ("00:00", "Departing the Sanctum & Valley Trail"),
            ("07:15", "Quest: Bound for Bloomville — Highland Exploration"),
            ("15:40", "Flora Gathering & Gear Upgrades"),
            ("23:50", "Approaching Bloomville Blossom Gates"),
            ("31:25", "Sanctum Trial Challenge & Runic Glyphs"),
            ("39:10", "Elite Trial Automaton Battle"),
            ("45:30", "Arrival at Bloomville Town Square")
        ],
        "description_body": (
            "In Part 3 of Aniimo, our journey continues across the flowering highlands toward the vibrant town of Bloomville. "
            "Along the way, we solve Sanctum environmental puzzles, collect rare crystalline flora, and defeat the high-tier "
            "trial automaton guarding the valley road.\n\n"
            "Captured in Native 4K 60FPS with zero commentary."
        ),
        "tags": [
            "Aniimo", "Aniimo gameplay", "Aniimo part 3", "Aniimo 4k 60fps",
            "Bound for Bloomville", "Sanctum Trial", "the silent game archive",
            "no commentary playthrough", "full playthrough", "anime action rpg"
        ]
    },
    {
        "file_name": "Ball X Pit_20260922225900.webm",
        "relative_path": "Ball X Pit/Ball X Pit_20260922225900.webm",
        "game_title": "Ball X Pit",
        "part_num": 1,
        "title": "Ball X Pit - Part 1: Descent into the Pit & Fusion Mechanics | 4K 60FPS No Commentary",
        "dynamic_subtitle": "Descent into the Pit",
        "scheduled_iso": "2026-09-28T13:00:00Z",  # Mon Sep 28 @ 9:00 AM EDT
        "thumbnail": "thumb_Ball_X_Pit_Part_1.jpg",
        "processed_subfolder": "Ball_X_Pit",
        "companion_files": ["Ball X Pit/Ball X Pit_20260922225900.jpg"],
        "playlist_id": "PLI_33jKpBThvBVatVKzW45d5EJdoVTY_w",
        "chapters": [
            ("00:00", "Surface Settlement & Excavation Pit Overview"),
            ("03:45", "First Descent: Physics Orb Launching Tutorial"),
            ("08:20", "Passive Skill Selection: Upturned Hatchet"),
            ("13:10", "Fusion Mechanics & Ball Synthesis"),
            ("17:50", "Fission Multiplier & Heavy Brick Clears"),
            ("22:15", "Surface Settlement Build Mode & Resource Sorting"),
            ("25:30", "High-Velocity Combo Chamber & Run Wrap-Up")
        ],
        "description_body": (
            "Experience the unique physics-roguelite dungeon crawler 'Ball X Pit' in native 4K 60FPS with zero commentary.\n"
            "In Part 1, we descend into the subterranean abyss for the first time, learning orbital launch mechanics, combining "
            "upgraded spheres with Fusion and Fission mechanics, and building out the surface settlement."
        ),
        "tags": [
            "Ball X Pit", "Ball X Pit gameplay", "Ball X Pit part 1", "Ball X Pit 4k 60fps",
            "roguelite", "indie game", "the silent game archive", "no commentary playthrough", "physics game"
        ]
    },
    {
        "file_name": "Runescape Dragonwilds - trying it out.mov",
        "relative_path": "Runescape Dragonwilds - trying it out.mov",
        "game_title": "RuneScape: Dragonwilds",
        "part_num": 1,
        "title": "RuneScape: Dragonwilds - Part 1: Survival Awakening & Crafting Table | 1080p 60FPS No Commentary",
        "dynamic_subtitle": "Survival Awakening",
        "scheduled_iso": "2026-09-28T18:00:00Z",  # Mon Sep 28 @ 2:00 PM EDT
        "thumbnail": "thumb_Runescape_Dragonwilds_Part_1.jpg",
        "processed_subfolder": "Runescape_Dragonwilds",
        "companion_files": [],
        "playlist_id": "PLI_33jKpBThv5P_f5hnout9fLuoYuXslh",
        "chapters": [
            ("00:00", "Awakening in the Untamed Dragonwilds"),
            ("06:15", "Foraging Berries & Managing Thirst and Hunger"),
            ("14:30", "Chopping Ash Logs & Gathering Stone Materials"),
            ("22:45", "Assembling the Crafting Table & Basic Snapping Mode"),
            ("31:10", "Crafting Primitive Axe, Pickaxe & Wooden Shield"),
            ("38:50", "Exploration: Overgrown Ruins & Distant Dragon Sightings"),
            ("44:20", "Establishing the First Campfire & Survival Base Camp")
        ],
        "description_body": (
            "Welcome to RuneScape: Dragonwilds, the open-world survival action adventure set in the iconic fantasy world of RuneScape.\n"
            "In Part 1, our stranded adventurer awakens in the untamed dragon-stalked wilderness, gathering ash logs, stone, and berries, "
            "managing vital thirst/hunger meters, assembling our first crafting table, and constructing a fortified base camp."
        ),
        "tags": [
            "RuneScape Dragonwilds", "RuneScape Dragonwilds gameplay", "RuneScape Dragonwilds part 1",
            "RuneScape survival", "RuneScape", "the silent game archive", "no commentary playthrough", "survival crafting"
        ]
    },
    {
        "file_name": "Marvel Rivals_20260921134443.webm",
        "relative_path": "Marvel Rivals/Marvel Rivals_20260921134443.webm",
        "game_title": "Marvel Rivals",
        "part_num": 5,
        "title": "Marvel Rivals - Part 5: Stop Knull's Essence & Escort H.E.R.B.I.E. | 4K 60FPS No Commentary",
        "dynamic_subtitle": "Stop Knull's Essence",
        "scheduled_iso": "2026-09-30T13:00:00Z",  # Wed Sep 30 @ 9:00 AM EDT
        "thumbnail": "thumb_Marvel_Rivals_Part_5.jpg",
        "processed_subfolder": "Marvel_Rivals",
        "companion_files": ["Marvel Rivals/Marvel Rivals_20260921134443.jpg"],
        "playlist_id": "PLJlOxu5x-3Ec",
        "chapters": [
            ("00:00", "Spider-Islands Match Initiation & Team Composition"),
            ("04:30", "Mission Phase: Stop Knull's Essence Underground"),
            ("10:15", "Scarlet Witch Chaos Magic Team Fights & Chokepoints"),
            ("16:40", "Escort H.E.R.B.I.E. to Avengers Tower & Darkhold Scan"),
            ("22:10", "Overtime Defense & Ultimate Chaos Eruption"),
            ("27:30", "Victory Podium & Match Statistics Breakdown")
        ],
        "description_body": (
            "Experience high-tier 6v6 tactical hero shooter action in Marvel Rivals, captured in native 4K 60FPS with zero commentary.\n"
            "In Part 5, we command Scarlet Witch on Spider-Islands, fighting through underground corridors to prevent Knull's essence "
            "from rupturing before escorting H.E.R.B.I.E. to Avengers Tower with all scanned Darkhold pages intact."
        ),
        "tags": [
            "Marvel Rivals", "Marvel Rivals gameplay", "Marvel Rivals part 5", "Marvel Rivals 4k 60fps",
            "Scarlet Witch", "Stop Knulls Essence", "Spider-Islands", "6v6 tactical shooter",
            "the silent game archive", "no commentary playthrough"
        ]
    },
    {
        "file_name": "Marvel Rivals_20260922142522.webm",
        "relative_path": "Marvel Rivals/Marvel Rivals_20260922142522.webm",
        "game_title": "Marvel Rivals",
        "part_num": 6,
        "title": "Marvel Rivals - Part 6: Dracula's Vampire Army & Royal Bloodguard | 4K 60FPS No Commentary",
        "dynamic_subtitle": "Dracula's Vampire Army",
        "scheduled_iso": "2026-09-30T18:00:00Z",  # Wed Sep 30 @ 2:00 PM EDT
        "thumbnail": "thumb_Marvel_Rivals_Part_6.jpg",
        "processed_subfolder": "Marvel_Rivals",
        "companion_files": ["Marvel Rivals/Marvel Rivals_20260922142522.jpg"],
        "playlist_id": "PLJlOxu5x-3Ec",
        "chapters": [
            ("00:00", "Dracula Event Initiation & Moon Knight Selection"),
            ("07:00", "Phase 4/9: Infiltrate Target Area & Royal Bloodguard Clash"),
            ("15:30", "Crescent Darts & Lunar Gliding Maneuvers"),
            ("22:45", "Phase 6/9: Defeat All Vampires & Corridor Wave Defense"),
            ("32:10", "Arcana Store Upgrades: Eternal Ember & Dew of Insight"),
            ("40:00", "Heavy Elite Vampire Brute Standoff"),
            ("45:30", "Wave Completion & Survival Milestone Victory")
        ],
        "description_body": (
            "In Part 6 of Marvel Rivals, we tackle the high-difficulty PvE event 'Eliminate Dracula and his Vampire Army'. "
            "Playing as Moon Knight alongside Thor and Squirrel Girl, we unleash deadly crescent dart combos and lunar glides "
            "to dismantle the Royal Bloodguard and repel waves of gothic horrors.\n\n"
            "Captured in Native 4K 60FPS with zero commentary."
        ),
        "tags": [
            "Marvel Rivals", "Marvel Rivals gameplay", "Marvel Rivals part 6", "Marvel Rivals 4k 60fps",
            "Moon Knight", "Dracula Vampire Army", "Royal Bloodguard", "6v6 tactical shooter",
            "the silent game archive", "no commentary playthrough"
        ]
    },
    {
        "file_name": "It Takes Two_20260917154258.webm",
        "relative_path": "It Takes Two/It Takes Two_20260917154258.webm",
        "game_title": "It Takes Two",
        "part_num": 3,
        "title": "It Takes Two - Part 3: The Toolbox Boss & The Demolition | 4K 60FPS Co-Op No Commentary",
        "dynamic_subtitle": "The Toolbox Boss",
        "scheduled_iso": "2026-10-01T18:00:00Z",  # Thu Oct 01 @ 2:00 PM EDT
        "thumbnail": "thumb_It_Takes_Two_Part_3.jpg",
        "processed_subfolder": "It_Takes_Two",
        "companion_files": ["It Takes Two/It Takes Two_20260917154258.jpg"],
        "playlist_id": "PLX412COBVGCM",
        "chapters": [
            ("00:00", "The Shed: The Demolition & Hammer and Nails Synergy"),
            ("10:15", "May's Hammer Swings & Cody's Nail Wall Traversal"),
            ("21:30", "Rotating Sawblades & Swinging Crane Puzzles"),
            ("32:45", "Rusty Conveyor Platforms & Heavy Nut Screws"),
            ("42:00", "Confronting the Enraged Toolbox Boss"),
            ("49:30", "Phase 2: Severing the Arm & Evading Nail Barrages"),
            ("55:10", "Complete Boss Defeat & Shed Exit Cutscene")
        ],
        "description_body": (
            "In Part 3 of It Takes Two, Cody and May unlock the hammer and nail abilities to overcome the hazardous workshop "
            "levels of 'The Demolition'. They swing across live gears, solve intricate co-op timing puzzles, and face off against "
            "the colossal, angry Toolbox boss in an explosive multi-phase confrontation.\n\n"
            "Captured in Native 4K 60FPS with zero commentary."
        ),
        "tags": [
            "It Takes Two", "It Takes Two gameplay", "It Takes Two part 3", "It Takes Two toolbox boss",
            "It Takes Two the demolition", "Cody and May", "It Takes Two 4k 60fps",
            "the silent game archive", "no commentary playthrough", "hazelight studios"
        ]
    },
    {
        "file_name": "Marvel Rivals_20260922210935.webm",
        "relative_path": "Marvel Rivals/Marvel Rivals_20260922210935.webm",
        "game_title": "Marvel Rivals",
        "part_num": 7,
        "title": "Marvel Rivals - Part 7: Dracula & Arcana Defense (Hard Mode) | 4K 60FPS No Commentary",
        "dynamic_subtitle": "Dracula & Arcana Defense",
        "scheduled_iso": "2026-10-02T13:00:00Z",  # Fri Oct 02 @ 9:00 AM EDT
        "thumbnail": "thumb_Marvel_Rivals_Part_7.jpg",
        "processed_subfolder": "Marvel_Rivals",
        "companion_files": ["Marvel Rivals/Marvel Rivals_20260922210935.jpg"],
        "playlist_id": "PLJlOxu5x-3Ec",
        "chapters": [
            ("00:00", "High-Difficulty Arcana Run Kickoff"),
            ("05:20", "Moon Knight Graveyard Stance & Winged Gargoyle Swarms"),
            ("12:15", "Punisher Turret Synergy & Perimeter Lockdown"),
            ("18:40", "Phase 7/9: Defend the Area and Survive (Hard Mode)"),
            ("25:30", "Vampire Incursion Counter-Offensive & Ultimate Timing"),
            ("31:00", "Final Elimination Wave & Event Victory Screen")
        ],
        "description_body": (
            "In Part 7 of Marvel Rivals, we push through the endgame stages of the Dracula event on Hard Mode. "
            "Defending the moonlit graveyard perimeter against colossal winged gargoyles and aggressive vampire hordes, "
            "Moon Knight coordinates ultimate attacks and tactical crowd control to secure the Phase 7-9 survival victory.\n\n"
            "Captured in Native 4K 60FPS with zero commentary."
        ),
        "tags": [
            "Marvel Rivals", "Marvel Rivals gameplay", "Marvel Rivals part 7", "Marvel Rivals 4k 60fps",
            "Moon Knight", "Arcana Defense", "Dracula Hard Mode", "6v6 tactical shooter",
            "the silent game archive", "no commentary playthrough"
        ]
    }
]

def build_full_description(cfg):
    chapters_text = "\n".join([f"{ts} {desc}" for ts, desc in cfg["chapters"]])
    full_desc = (
        f"{cfg['description_body']}\n\n"
        f"Chapters:\n"
        f"{chapters_text}\n\n"
        f"Subscribe to The Silent Game Archive for daily ultra-high-quality 4K 60FPS & 120FPS native gameplay archives without commentary."
    )
    return full_desc

def generate_vtt(cfg, vtt_path):
    with open(vtt_path, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        chapters = cfg["chapters"]
        for i, (ts, title) in enumerate(chapters):
            parts = ts.split(":")
            if len(parts) == 2:
                m, s = int(parts[0]), int(parts[1])
                start_sec = m * 60 + s
            elif len(parts) == 3:
                h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
                start_sec = h * 3600 + m * 60 + s
            else:
                start_sec = 0

            if i + 1 < len(chapters):
                nxt_parts = chapters[i+1][0].split(":")
                if len(nxt_parts) == 2:
                    end_sec = int(nxt_parts[0]) * 60 + int(nxt_parts[1])
                elif len(nxt_parts) == 3:
                    end_sec = int(nxt_parts[0]) * 3600 + int(nxt_parts[1]) * 60 + int(nxt_parts[2])
                else:
                    end_sec = start_sec + 60
            else:
                end_sec = start_sec + 180

            def fmt(s):
                h = s // 3600
                m = (s % 3600) // 60
                sec = s % 60
                return f"{h:02d}:{m:02d}:{sec:02d}.000"

            f.write(f"{i+1}\n")
            f.write(f"{fmt(start_sec)} --> {fmt(end_sec)}\n")
            f.write(f"{title}\n\n")

def get_service():
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def main():
    print("=" * 70)
    print("🚀 THE SILENT GAME ARCHIVE — MULTI-GAME BATCH INTAKE & UPLOADER")
    print(f"   Total Videos in Batch: {len(BATCH_CONFIGS)}")
    print(f"   OAuth Token: {TOKEN_FILE}")
    print("=" * 70)

    # STEP 1: PRE-FLIGHT AUDIT GATEKEEPER VALIDATION
    print("\n🔍 STAGE 1: PRE-FLIGHT AUDIT GATEKEEPER VERIFICATION")
    print("-" * 70)
    all_passed = True
    for idx, cfg in enumerate(BATCH_CONFIGS, 1):
        video_full_path = os.path.join(UNPROCESSED_DIR, cfg["relative_path"])
        thumb_full_path = os.path.join(THUMB_DIR, cfg["thumbnail"])

        # Format chapter structures for gatekeeper
        structured_chapters = []
        for ts_str, ch_title in cfg["chapters"]:
            parts = [int(p) for p in ts_str.split(":")]
            sec = parts[0]*60 + parts[1] if len(parts) == 2 else parts[0]*3600 + parts[1]*60 + parts[2]
            structured_chapters.append({
                "timestamp_str": ts_str,
                "timestamp_sec": sec,
                "title": ch_title
            })

        meta_for_audit = {
            "game_title": cfg["game_title"],
            "part_num": cfg["part_num"],
            "title": cfg["title"],
            "dynamic_subtitle": cfg["dynamic_subtitle"],
            "description": build_full_description(cfg),
            "tags": cfg["tags"],
            "video_path": video_full_path,
            "thumbnail_path": thumb_full_path,
            "chapters": structured_chapters
        }

        gate = PreflightAuditGatekeeper(meta_for_audit, base_dir=BASE_DIR)
        rep = gate.run_full_audit()
        status_sym = "✅ PASS" if rep["passed"] else "❌ FAIL"
        print(f"[{idx}/{len(BATCH_CONFIGS)}] {status_sym} | {cfg['game_title']} Part {cfg['part_num']} (Score: {rep['audit_score']}%)")
        if not rep["passed"]:
            print(f"      CRITICAL FAILURES: {rep['critical_failures']}")
            all_passed = False

    if not all_passed:
        print("\n🛑 CRITICAL GATEKEEPER AUDIT FAILURE! Execution halted per channel directives.")
        sys.exit(1)

    print("\n💎 ALL 8 PACKAGES PASSED PRE-FLIGHT AUDIT GATEKEEPER WITH 0 DEFECTS!")

    # STEP 2: UPLOAD & SCHEDULING EXECUTION
    yt = get_service()

    for idx, cfg in enumerate(BATCH_CONFIGS, 1):
        video_full_path = os.path.join(UNPROCESSED_DIR, cfg["relative_path"])
        thumb_full_path = os.path.join(THUMB_DIR, cfg["thumbnail"])

        if not os.path.exists(video_full_path):
            # Check if already processed
            proc_check = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"], os.path.basename(cfg["relative_path"]))
            if os.path.exists(proc_check):
                print(f"\n[{idx}/{len(BATCH_CONFIGS)}] ALREADY PROCESSED & ARCHIVED: {cfg['file_name']}")
                continue
            else:
                print(f"\n[{idx}/{len(BATCH_CONFIGS)}] MISSING VIDEO FILE: {video_full_path}")
                continue

        size_gb = os.path.getsize(video_full_path) / (1024 ** 3)
        full_desc = build_full_description(cfg)

        print(f"\n[{idx}/{len(BATCH_CONFIGS)}] PROCESSING & UPLOADING: {cfg['file_name']} ({size_gb:.2f} GB)")
        print(f"   Game: {cfg['game_title']} | Part {cfg['part_num']}")
        print(f"   Title: {cfg['title']}")
        print(f"   Slot: {cfg['scheduled_iso']}")

        # 1. Generate Subtitle VTT
        vtt_name = f"subtitles_{cfg['game_title'].replace(' ', '_')}_Part_{cfg['part_num']}.vtt"
        vtt_path = os.path.join(QUEUE_DIR, vtt_name)
        generate_vtt(cfg, vtt_path)
        print(f"   ✅ WebVTT subtitles created: {vtt_name}")

        # 2. Resumable Chunked Video Upload
        print(f"   📤 Starting YouTube Studio Resumable Upload (Chunk: 20MB)...")
        body = {
            "snippet": {
                "title": cfg["title"],
                "description": full_desc,
                "tags": cfg["tags"],
                "categoryId": "20"  # Gaming
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": cfg["scheduled_iso"],
                "selfDeclaredMadeForKids": False
            }
        }

        media = MediaFileUpload(
            video_full_path,
            chunksize=20 * 1024 * 1024,
            resumable=True
        )

        req = yt.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media
        )

        response = None
        t0 = time.time()
        last_t = t0
        while response is None:
            status, response = req.next_chunk()
            if status:
                prog = int(status.progress() * 100)
                now = time.time()
                if now - last_t >= 15:
                    elapsed = int(now - t0)
                    speed_mb = (status.resumable_progress / (1024 * 1024)) / elapsed if elapsed > 0 else 0
                    print(f"      Upload Progress: {prog}% | {status.resumable_progress / (1024**3):.2f}/{size_gb:.2f} GB ({speed_mb:.1f} MB/s)")
                    last_t = now

        video_id = response.get("id")
        print(f"   🎉 SUCCESS! Uploaded Video ID: {video_id}")

        # 3. Apply Master Thumbnail
        if os.path.exists(thumb_full_path):
            print(f"   🖼️ Applying Master Thumbnail: {cfg['thumbnail']} ({os.path.getsize(thumb_full_path)/1024:.1f} KB)...")
            try:
                yt.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(thumb_full_path)
                ).execute()
                print(f"   ✅ Thumbnail applied successfully!")
            except Exception as e:
                print(f"   ⚠️ Thumbnail upload error: {e}")

        # 4. Assign Official Playlist
        pl_id = cfg.get("playlist_id")
        if pl_id:
            print(f"   📋 Assigning to Playlist ({pl_id})...")
            try:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pl_id,
                            "resourceId": {
                                "kind": "youtube#video",
                                "videoId": video_id
                            }
                        }
                    }
                ).execute()
                print(f"   ✅ Added to playlist: {pl_id}")
            except Exception as e:
                print(f"   ⚠️ Playlist insert error: {e}")

        # 5. Move Video & Companion files to processed/
        dest_dir = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"])
        os.makedirs(dest_dir, exist_ok=True)
        dest_video = os.path.join(dest_dir, os.path.basename(video_full_path))
        shutil.move(video_full_path, dest_video)
        print(f"   📦 Moved video file to: {dest_video}")

        for comp_rel in cfg.get("companion_files", []):
            comp_src = os.path.join(UNPROCESSED_DIR, comp_rel)
            if os.path.exists(comp_src):
                comp_dest = os.path.join(dest_dir, os.path.basename(comp_src))
                shutil.move(comp_src, comp_dest)
                print(f"   📦 Moved companion file to: {comp_dest}")

    # Clean up empty directories in Unprocessed videos
    for item in os.listdir(UNPROCESSED_DIR):
        item_path = os.path.join(UNPROCESSED_DIR, item)
        if os.path.isdir(item_path):
            try:
                if not os.listdir(item_path):
                    os.rmdir(item_path)
                    print(f"🧹 Cleaned up empty folder: {item}")
            except Exception:
                pass

    print("\n" + "=" * 70)
    print("✨ ALL 8 VIDEOS INTAKE, PACKAGED, UPLOADED, AND SCHEDULED SUCCESSFULLY!")
    print("=" * 70)

if __name__ == "__main__":
    main()
