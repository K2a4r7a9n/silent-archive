#!/usr/bin/env python3
import os
import sys
import json
import time
import shutil
import subprocess
import googleapiclient.discovery
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials

BASE_DIR = "/Users/karan/Library/Mobile Documents/com~apple~CloudDocs/Projects/Silent Archive"
TOKEN_FILE = os.path.join(BASE_DIR, "token_secondary.json")
UNPROCESSED_DIR = os.path.join(BASE_DIR, "Unprocessed videos")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")

PLAYLISTS = {
    "Crimson Desert": "PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o",
    "It Takes Two": "PLX412COBVGCM",
    "AFK Journey": "PLfbXkLd7HSzY"
}

BATCH_CONFIGS = [
    {
        "file_name": "It Takes Two_part 2.webm",
        "game_title": "It Takes Two",
        "part_num": 2,
        "title": "It Takes Two - Part 2: Vacuum Boss & The Tool Shed | 4K 60FPS Co-Op No Commentary",
        "dynamic_subtitle": "Vacuum Boss",
        "scheduled_iso": "2026-10-01T13:00:00Z", # Thu Oct 01 @ 9:00 AM EDT
        "thumbnail": "thumb_It_Takes_Two_Part_2.jpg",
        "processed_subfolder": "It_Takes_Two",
        "chapters": [
            ("0:00", "The Tool Shed Ventilation Shafts"),
            ("2:15", "Circuit Board Bypass & Spark Plug Puzzles"),
            ("4:45", "Giant Industrial Fan Platforming"),
            ("6:30", "The Menacing Vacuum Cleaner Boss Encounter"),
            ("8:15", "Hose Navigation & Explosive Defeat of the Vacuum"),
            ("9:30", "Escape to the Garden Path"),
        ],
        "description_body": (
            "In Part 2 of It Takes Two, Cody and May confront the terrifying Vacuum Cleaner boss deep inside the tool shed workshop. "
            "Working together across high-voltage electrical wires, ventilation shafts, and hazardous grinding gears, they solve intricate "
            "co-op platforming puzzles before defeating the vengeful appliance in an explosive showdown.\n\n"
            "Captured in Native 4K 60FPS on PC / PS5 with zero commentary."
        ),
        "tags": [
            "It Takes Two", "It Takes Two gameplay", "It Takes Two part 2", "It Takes Two vacuum boss",
            "It Takes Two co-op", "It Takes Two 4k 60fps", "the silent game archive",
            "no commentary playthrough", "full playthrough", "Cody and May", "The Tool Shed"
        ]
    },
    {
        "file_name": "It Takes Two_part 1.webm",
        "game_title": "It Takes Two",
        "part_num": 1,
        "title": "It Takes Two - Part 1: The Shed & Vacuum Boss | 4K 60FPS Co-Op No Commentary",
        "dynamic_subtitle": "The Shed",
        "scheduled_iso": "2026-09-29T13:00:00Z", # Tue Sep 29 @ 9:00 AM EDT
        "thumbnail": "thumb_It_Takes_Two_Part_1.jpg",
        "processed_subfolder": "It_Takes_Two",
        "chapters": [
            ("0:00", "Prologue: Rose's Wish & The Doll Transformation"),
            ("6:20", "Awakening in the Shed & Dr. Hakim's Introduction"),
            ("14:40", "Power Generator Circuit Activation & Fuse Chases"),
            ("23:15", "Oversized Tool Bench & Hammer Claw Navigation"),
            ("32:00", "Sawblade Crossing & Conveyor Belt Timing"),
            ("40:30", "Approaching the Vacuum Lair"),
            ("47:00", "The Workshop Arena Standoff"),
        ],
        "description_body": (
            "Part 1 marks the beginning of our It Takes Two co-op playthrough on The Silent Game Archive. "
            "Turned into handcrafted dolls by their daughter's tears, Cody and May awaken in the family tool shed and must learn to cooperate "
            "under the eccentric guidance of the Book of Love. They navigate giant workbench hazards, power generators, and live circuits.\n\n"
            "Captured in Native 4K 60FPS with zero commentary."
        ),
        "tags": [
            "It Takes Two", "It Takes Two gameplay", "It Takes Two part 1", "It Takes Two prologue",
            "It Takes Two the shed", "It Takes Two co-op", "It Takes Two 4k 60fps", "the silent game archive",
            "no commentary playthrough", "full playthrough", "Dr Hakim", "Hazelight Studios"
        ]
    },
    {
        "file_name": "AFK part 12 (9:14:26).MP4",
        "game_title": "AFK Journey",
        "part_num": 12,
        "title": "AFK Journey - Part 12: Starfallen Trial (9/14/26) | 120FPS No Commentary",
        "dynamic_subtitle": "Starfallen Trial",
        "scheduled_iso": "2026-09-26T18:00:00Z", # Sat Sep 26 @ 2:00 PM EDT
        "thumbnail": "thumb_Afk_Journey_Part_12_authentic.jpg",
        "processed_subfolder": "AFK_Journey",
        "chapters": [
            ("0:00", "Daily Login Sweep & Quest Log Catchup (9/14/26)"),
            ("5:40", "Starfallen Trial: Celestial Forest Glyphs"),
            ("12:15", "Esperia Astral Altar Waystone Activation"),
            ("18:50", "AFK Battle Stage 12-1 to 12-25 Clears"),
            ("25:30", "Hero Tier Ascension & Starforge Equipment Upgrades"),
            ("31:45", "Legend Arena Push & Formation Synergy"),
            ("35:30", "Daily Progression Summary"),
        ],
        "description_body": (
            "In Part 12 of AFK Journey (recorded on 9/14/26), we tackle the high-tier Starfallen Trial within Esperia's moonlit astral groves. "
            "Features full daily quest completions, celestial altar puzzle solving, AFK Stage 12 pushing, and tactical team grid adjustments.\n\n"
            "Recorded in Native 120FPS on Mobile with zero commentary."
        ),
        "tags": [
            "AFK Journey", "AFK Journey gameplay", "AFK Journey part 12", "Starfallen Trial",
            "AFK Journey 120fps", "AFK Journey stage pushing", "AFK Journey esperia", "the silent game archive",
            "no commentary playthrough", "mobile gaming 120fps"
        ]
    },
    {
        "file_name": "AFK part 13 (9:15:26).MP4",
        "game_title": "AFK Journey",
        "part_num": 13,
        "title": "AFK Journey - Part 13: Doomscourge Raid (9/15/26) | 120FPS No Commentary",
        "dynamic_subtitle": "Doomscourge Raid",
        "scheduled_iso": "2026-09-27T18:00:00Z", # Sun Sep 27 @ 2:00 PM EDT
        "thumbnail": "thumb_Afk_Journey_Part_13_authentic.jpg",
        "processed_subfolder": "AFK_Journey",
        "chapters": [
            ("0:00", "Esperia Regional Daily Tasks Sweep (9/15/26)"),
            ("7:10", "Doomscourge Primal Lord Raid Standoff"),
            ("15:30", "Guild Battle Skirmishes & Damage Multiplier Tuning"),
            ("23:45", "AFK Stage 13-1 to 13-30 Rapid Progression"),
            ("31:20", "Mythic+ Hero Ascension & Resonance Level Ups"),
            ("38:50", "Dura's Trials Floor Clears"),
            ("43:30", "Session Wrap-Up & Milestone Rewards"),
        ],
        "description_body": (
            "In Part 13 of AFK Journey (recorded on 9/15/26), our expeditionary forces unite against the colossal Doomscourge Primal Lord raid boss. "
            "Covers maximum DPS formation tuning, rapid AFK Stage 13 pushing, and Mythic+ hero upgrades.\n\n"
            "Recorded in Native 120FPS on Mobile with zero commentary."
        ),
        "tags": [
            "AFK Journey", "AFK Journey gameplay", "AFK Journey part 13", "Doomscourge Raid",
            "AFK Journey 120fps", "AFK Journey stage pushing", "AFK Journey esperia", "the silent game archive",
            "no commentary playthrough", "mobile gaming 120fps"
        ]
    },
    {
        "file_name": "AFK part 14 (9:15:26).mov",
        "game_title": "AFK Journey",
        "part_num": 14,
        "title": "AFK Journey - Part 14: Void Abyss (9/15/26) | 120FPS No Commentary",
        "dynamic_subtitle": "Void Abyss",
        "scheduled_iso": "2026-09-28T18:00:00Z", # Mon Sep 28 @ 2:00 PM EDT
        "thumbnail": "thumb_Afk_Journey_Part_14_authentic.jpg",
        "processed_subfolder": "AFK_Journey",
        "chapters": [
            ("0:00", "Prolific Afternoon Session Kickoff (9/15/26)"),
            ("18:30", "Descent into Void Abyss & Runic Gate Disruption"),
            ("38:45", "Elite Corrupted Vanguard Confrontation"),
            ("59:20", "AFK Battle Stage 14-1 to 14-60 Continuous Clear"),
            ("82:10", "High Tier Equipment Reforging & Stat Rerolls"),
            ("105:30", "Void Anomaly Primal Lord Elimination"),
            ("128:40", "Full Session Overview & Inventory Sorting"),
        ],
        "description_body": (
            "In Part 14 of AFK Journey (recorded on 9/15/26), we embark on an epic 2-hour marathon deep into the Void Abyss anomaly. "
            "Features extended AFK Stage 14 clearing, Dura Trial deep climbs, high-tier gear reforging, and Primal Lord eliminations.\n\n"
            "Recorded in Native 120FPS on Mobile with zero commentary."
        ),
        "tags": [
            "AFK Journey", "AFK Journey gameplay", "AFK Journey part 14", "Void Abyss",
            "AFK Journey 120fps", "AFK Journey stage pushing", "AFK Journey esperia", "the silent game archive",
            "no commentary playthrough", "mobile gaming 120fps"
        ]
    },
    {
        "file_name": "Crimson Desert part 30.webm",
        "game_title": "Crimson Desert",
        "part_num": 30,
        "title": "Crimson Desert - Part 30: Bared Fangs & The Beighen Rebels | 4K 60FPS No Commentary",
        "dynamic_subtitle": "Bared Fangs",
        "scheduled_iso": "2026-09-30T13:00:00Z", # Wed Sep 30 @ 9:00 AM EDT
        "thumbnail": "thumb_Crimson_Desert_Part_30.jpg",
        "processed_subfolder": "Crimson_Desert",
        "chapters": [
            ("0:00", "Macduff's Reconnaissance at Beighen Outskirts"),
            ("8:45", "Main Quest: Bared Fangs - Infiltrating the Rebel Palisades"),
            ("18:20", "Highland Outpost Skirmish & Shield Wall Breaches"),
            ("29:10", "Campfire Interrogation & Secret Map Discovery"),
            ("39:50", "The Beighen Rebel Captain Boss Duel"),
            ("49:30", "Fortress Liberation & Loot Stash Securing"),
            ("55:40", "Highlands Sunset Horizon Overview"),
        ],
        "description_body": (
            "In Part 30 of Crimson Desert, Kliff Macduff advances his mercenary campaign into the treacherous autumn valleys of Beighen. "
            "Under the main quest 'Bared Fangs', he infiltrates the heavily fortified rebel encampment, dismantling barricades, "
            "battling elite vanguard officers, and clashing with the Rebel Commander in a brutal duel.\n\n"
            "Captured in Native 4K 60FPS on PC / PS5 with zero commentary."
        ),
        "tags": [
            "Crimson Desert", "Crimson Desert gameplay", "Crimson Desert part 30", "Bared Fangs",
            "Beighen Rebels", "Kliff Macduff", "Crimson Desert 4k 60fps", "the silent game archive",
            "no commentary playthrough", "full playthrough", "Pearl Abyss", "open world rpg"
        ]
    }
]

def build_full_description(cfg):
    chapters_text = "\n".join([f"{ts} {desc}" for ts, desc in cfg["chapters"]])
    full_desc = (
        f"{cfg['description_body']}\n\n"
        f"Chapters:\n"
        f"{chapters_text}\n\n"
        f"Subscribe to The Silent Game Archive for immersive, 4K 60FPS & 120FPS native gameplay playthroughs without commentary."
    )
    return full_desc

def generate_vtt(cfg, vtt_path):
    with open(vtt_path, "w") as f:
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
    yt = get_service()
    print("🚀 STARTING AUTOMATED PIPELINE FOR 6 UNPROCESSED VIDEOS")
    print("=" * 60)

    for idx, cfg in enumerate(BATCH_CONFIGS, 1):
        video_file = os.path.join(UNPROCESSED_DIR, cfg["file_name"])
        if not os.path.exists(video_file):
            proc_check = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"], cfg["file_name"])
            if os.path.exists(proc_check):
                print(f"[{idx}/{len(BATCH_CONFIGS)}] ALREADY PROCESSED: {cfg['file_name']}")
                continue
            else:
                print(f"[{idx}/{len(BATCH_CONFIGS)}] MISSING FILE: {video_file}")
                continue

        file_size_gb = os.path.getsize(video_file) / (1024 * 1024 * 1024)
        print(f"\n[{idx}/{len(BATCH_CONFIGS)}] PROCESSING: {cfg['file_name']} ({file_size_gb:.2f} GB)")
        print(f"   Title: {cfg['title']}")
        print(f"   Slot: {cfg['scheduled_iso']}")

        # 1. Generate Subtitle .vtt
        vtt_name = f"subtitles_{cfg['game_title'].replace(' ', '_')}_Part_{cfg['part_num']}.vtt"
        vtt_path = os.path.join(QUEUE_DIR, vtt_name)
        generate_vtt(cfg, vtt_path)
        print(f"   ✅ Subtitle track created: {vtt_name}")

        # 2. Generate and save upload package JSON
        pkg_name = f"package_{cfg['game_title'].replace(' ', '_')}_Part_{cfg['part_num']}.json"
        pkg_path = os.path.join(QUEUE_DIR, pkg_name)
        full_desc = build_full_description(cfg)
        with open(pkg_path, "w") as pf:
            json.dump({
                "video_file": video_file,
                "title": cfg["title"],
                "description": full_desc,
                "tags": cfg["tags"],
                "scheduled_iso": cfg["scheduled_iso"],
                "thumbnail": cfg["thumbnail"],
                "chapters": cfg["chapters"]
            }, pf, indent=2)
        print(f"   ✅ Upload package JSON saved: {pkg_name}")

        # 3. Verify Master Thumbnail
        thumb_path = os.path.join(THUMB_DIR, cfg["thumbnail"])
        if not os.path.exists(thumb_path):
            print(f"   ⚠️ WARNING: Master thumbnail not found at {thumb_path}")
        else:
            print(f"   ✅ Master thumbnail ready: {cfg['thumbnail']} ({os.path.getsize(thumb_path)/1024:.1f} KB)")

        # 4. Upload to YouTube Studio
        print(f"   📤 Uploading {cfg['file_name']} to YouTube Studio (Resumable)...")
        try:
            body = {
                "snippet": {
                    "title": cfg["title"],
                    "description": full_desc,
                    "tags": cfg["tags"],
                    "categoryId": "20"
                },
                "status": {
                    "privacyStatus": "private",
                    "publishAt": cfg["scheduled_iso"],
                    "selfDeclaredMadeForKids": False
                }
            }

            media = MediaFileUpload(
                video_file,
                chunksize=20 * 1024 * 1024,
                resumable=True
            )

            request = yt.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media
            )

            response = None
            start_time = time.time()
            last_print = start_time
            while response is None:
                status, response = request.next_chunk()
                if status:
                    prog = int(status.progress() * 100)
                    now = time.time()
                    if now - last_print >= 15:
                        elapsed = int(now - start_time)
                        print(f"      Upload Progress: {prog}% ({elapsed}s elapsed)...")
                        last_print = now

            video_id = response.get("id")
            print(f"   🎉 SUCCESS! Uploaded Video ID: {video_id}")

            # 5. Set Master Thumbnail
            if os.path.exists(thumb_path):
                print(f"   🖼️ Setting custom thumbnail: {cfg['thumbnail']}...")
                try:
                    yt.thumbnails().set(
                        videoId=video_id,
                        media_body=MediaFileUpload(thumb_path)
                    ).execute()
                    print(f"   ✅ Thumbnail applied successfully!")
                except Exception as th_err:
                    print(f"   ⚠️ Thumbnail upload error: {th_err}")

            # 6. Assign Playlist
            pl_id = PLAYLISTS.get(cfg["game_title"])
            if pl_id:
                print(f"   📋 Adding to Playlist: {cfg['game_title']} ({pl_id})...")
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
                    print(f"   ✅ Added to playlist {pl_id}!")
                except Exception as pl_err:
                    print(f"   ⚠️ Playlist insert error: {pl_err}")

            # 7. Move file to processed/<game>/
            dest_dir = os.path.join(PROCESSED_DIR, cfg["processed_subfolder"])
            os.makedirs(dest_dir, exist_ok=True)
            dest_file = os.path.join(dest_dir, cfg["file_name"])
            shutil.move(video_file, dest_file)
            print(f"   📦 Moved video file to: {dest_file}")

        except Exception as up_err:
            print(f"   ❌ Upload failed for {cfg['file_name']}: {up_err}")

    print("\n============================================================")
    print("✨ BATCH PIPELINE PROCESSING COMPLETED!")
    print("============================================================")

if __name__ == "__main__":
    main()
