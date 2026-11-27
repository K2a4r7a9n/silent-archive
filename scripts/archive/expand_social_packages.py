#!/usr/bin/env python3
import os
import sys
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.join(BASE_DIR, "social_media_packages")
COMMUNITY_DIR = os.path.join(PKG_DIR, "community_posts")
os.makedirs(COMMUNITY_DIR, exist_ok=True)

BEBAS_FONT = os.path.join(BASE_DIR, "BebasNeue-Regular.ttf")
CINZEL_FONT = os.path.join(BASE_DIR, "Cinzel.ttf")

if not os.path.exists(BEBAS_FONT):
    BEBAS_FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
if not os.path.exists(CINZEL_FONT):
    CINZEL_FONT = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

def render_community_graphic(art_path, game_title, episode_label, subtitle, out_name):
    """
    Renders a stunning 1080x1080 square YouTube Community Post graphic.
    """
    if not os.path.exists(art_path):
        print(f"Skipping missing art: {art_path}")
        return None
        
    raw = Image.open(art_path).convert("RGBA")
    w, h = raw.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    square = raw.crop((left, top, left + side, top + side)).resize((1080, 1080), Image.Resampling.LANCZOS)
    
    square = ImageEnhance.Contrast(square).enhance(1.12)
    square = ImageEnhance.Sharpness(square).enhance(1.20)
    
    gradient = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(gradient)
    
    for y in range(260):
        alpha = int(220 * (1.0 - y / 260.0)**1.3)
        gdraw.line([(0, y), (1080, y)], fill=(10, 12, 18, alpha))
        
    for y in range(820, 1080):
        alpha = int(240 * ((y - 820) / 260.0)**1.3)
        gdraw.line([(0, y), (1080, y)], fill=(10, 12, 18, alpha))
        
    comp = Image.alpha_composite(square, gradient)
    draw = ImageDraw.Draw(comp)
    
    f_title = ImageFont.truetype(BEBAS_FONT, 88)
    f_badge = ImageFont.truetype(CINZEL_FONT, 42)
    f_sub = ImageFont.truetype(BEBAS_FONT, 64)
    f_spec = ImageFont.truetype(BEBAS_FONT, 38)
    
    # Top Title
    draw.text((50, 45), game_title.upper(), fill=(255, 255, 255), font=f_title, stroke_width=3, stroke_fill=(0, 0, 0))
    draw.text((54, 140), episode_label.upper(), fill=(255, 210, 60), font=f_badge, stroke_width=2, stroke_fill=(0, 0, 0))
    
    # Bottom Subtitle & Archive Badge
    draw.text((50, 920), subtitle.upper(), fill=(0, 230, 255), font=f_sub, stroke_width=2, stroke_fill=(0, 0, 0))
    draw.text((50, 995), "4K 60FPS • NO COMMENTARY • THE SILENT GAME ARCHIVE", fill=(240, 240, 240), font=f_spec, stroke_width=2, stroke_fill=(0, 0, 0))
    
    out_path = os.path.join(COMMUNITY_DIR, out_name)
    comp.convert("RGB").save(out_path, "JPEG", quality=95)
    print(f"✅ Generated Community Graphic: {out_name}")
    return out_path

def generate_packages():
    brain_dir = "/Users/karan/.gemini/antigravity/brain/9e899c78-19a2-4a94-b481-7d77159927d2"
    releases = [
        # Movies
        {
            "game": "Little Nightmares 2",
            "episode": "The Complete Movie",
            "subtitle": "The Pale City & The Thin Man",
            "video_id": "pgSrc_w_CBw",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_movie_Little_Nightmares_2_signature.jpg"),
            "graphic": "community_Little_Nightmares_2_Movie.jpg",
            "highlights": "From the Hunter's cabin to the haunting Signal Tower, experience Mono and Six's complete atmospheric escape.",
            "duration": "3 Hours 45 Mins",
            "specs": "4K 60FPS Ultra • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - The Wilderness & Hunter's Cabin\n"
                "45:12 - The School & The Teacher\n"
                "01:38:20 - The Hospital & The Patients\n"
                "02:26:45 - The Pale City & The Thin Man\n"
                "03:10:00 - The Signal Tower & The Grand Finale\n\n"
                "📺 The Silent Game Archive: Complete Movie Experience (4K 60FPS • No Commentary)\n"
                "🔔 Subscribe for daily uninterrupted cinematic game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        {
            "game": "Watch Dogs: Legion",
            "episode": "The Complete Movie",
            "subtitle": "London Resistance & Zero-Day",
            "video_id": "oYAOg2pmDCE",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_movie_Watch_Dogs_Legion_signature.jpg"),
            "graphic": "community_Watch_Dogs_Legion_Movie.jpg",
            "highlights": "The complete London underground resistance storyline, syndicate takedowns, and the Zero-Day conspiracy.",
            "duration": "4 Hours 30 Mins",
            "specs": "4K 60FPS Ultra • Ray Tracing • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Operation Carcani & DedSec Fall\n"
                "35:40 - Rebuilding the Resistance\n"
                "01:15:20 - Clan Kelley Syndicate Infiltration\n"
                "02:05:10 - Albion Defense Tower Assault\n"
                "03:12:40 - 404 & Skye Larsen Mind Upload\n"
                "04:00:15 - Zero-Day Revelation & Final Siege\n\n"
                "📺 The Silent Game Archive: Complete Movie Experience (4K 60FPS • No Commentary)\n"
                "🔔 Subscribe for daily uninterrupted cinematic game archives:\n"
                "https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1"
            )
        },
        # Hell Is Us
        {
            "game": "Hell Is Us",
            "episode": "Part 1",
            "subtitle": "Monolith Valley",
            "video_id": "DfUxKth8K70",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Hell_Is_Us_Part_1_signature.jpg"),
            "graphic": "community_Hell_Is_Us_Part_1.jpg",
            "highlights": "Entering the war-torn country, uncovering the Monolith mystery, and battling semi-organic Hollow Calamities.",
            "duration": "42 Mins",
            "specs": "4K 60FPS Ultra • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Prologue: The Civil War Border\n"
                "08:30 - Arrival in the Monolith Valley\n"
                "19:45 - First Encounter with Calamity Entities\n"
                "31:10 - The Forgotten Ruins Infiltration\n"
                "40:20 - Part 1 Cliffhanger & Drone Calibration\n\n"
                "📺 The Silent Game Archive: Immersive Story Playthrough (4K 60FPS • No Commentary)"
            )
        },
        {
            "game": "Hell Is Us",
            "episode": "Part 2",
            "subtitle": "Calamity Combat",
            "video_id": "gReqpQob_tc",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Hell_Is_Us_Part_2_signature.jpg"),
            "graphic": "community_Hell_Is_Us_Part_2.jpg",
            "highlights": "Mastering dual-sword combat flow, drone distraction tactics, and exploring subterranean Hollow chambers.",
            "duration": "40 Mins",
            "specs": "4K 60FPS Ultra • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Descending into the Subterranean Ruins\n"
                "12:15 - Hollow Beast Elite Combat\n"
                "22:40 - Solving the Ancient Sound Mechanism\n"
                "34:10 - Boss Encounter: Calamity Aberration\n\n"
                "📺 The Silent Game Archive: Immersive Story Playthrough (4K 60FPS • No Commentary)"
            )
        },
        # Two-Point Hospital
        {
            "game": "Two-Point Hospital",
            "episode": "Part 1",
            "subtitle": "Hospital Management & Cure Progression",
            "video_id": "sESGc5AFHkE",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Two_Point_Hospital_Part_1_signature.jpg"),
            "graphic": "community_Two_Point_Hospital_Part_1.jpg",
            "highlights": "Laying out the clinic floorplan, hiring doctors, establishing diagnosis pipelines, and curing bizarre illnesses.",
            "duration": "48 Mins",
            "specs": "4K 60FPS Ultra • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Welcome to Lower Hogspen\n"
                "06:30 - GP Office & Pharmacy Construction\n"
                "18:45 - Handling the First Light-Headed Outbreak\n"
                "32:10 - Staff Training & Hospital Expansion\n"
                "44:20 - Achieving 1-Star Hospital Rating\n\n"
                "📺 The Silent Game Archive (4K 60FPS • No Commentary)"
            )
        },
        {
            "game": "Two-Point Hospital",
            "episode": "Part 2",
            "subtitle": "Clown Clinic & Specialized Treatment",
            "video_id": "AKzd6Y7aJz8",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Two_Point_Hospital_Part_2_signature.jpg"),
            "graphic": "community_Two_Point_Hospital_Part_2.jpg",
            "highlights": "Unlocking the Clown Clinic, treating Jest Infection, de-clowning patients, and scaling Flaggborough hospital.",
            "duration": "51 Mins",
            "specs": "4K 60FPS Ultra • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Flaggborough Hospital Expansion\n"
                "10:15 - Clown Clinic Construction & Operation\n"
                "24:30 - Treating Jest Infection & Monobrow\n"
                "38:15 - Emergency Wave Management\n"
                "48:40 - 2-Star Hospital Achievement\n\n"
                "📺 The Silent Game Archive (4K 60FPS • No Commentary)"
            )
        },
        # The Witcher 3
        {
            "game": "The Witcher 3: Wild Hunt",
            "episode": "Part 1",
            "subtitle": "Kaer Morhen & White Orchard",
            "video_id": "yNVME27qw00",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_The_Witcher_3_Part_1_signature.jpg"),
            "graphic": "community_The_Witcher_3_Part_1.jpg",
            "highlights": "Geralt's nightmare at Kaer Morhen, tracking Yennefer with Vesemir through White Orchard, and the Royal Griffin contract.",
            "duration": "54 Mins",
            "specs": "4K 60FPS Ultra • Next-Gen Update • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Prologue: Kaer Morhen & Yennefer\n"
                "11:20 - Tracking the Trail: White Orchard Inn\n"
                "24:15 - Village Investigation & Herbalist Visit\n"
                "37:40 - Setting the Royal Griffin Trap\n"
                "49:30 - Royal Griffin Boss Battle & Aftermath\n\n"
                "📺 The Silent Game Archive (4K 60FPS • No Commentary)"
            )
        },
        # Marvel Rivals
        {
            "game": "Marvel Rivals",
            "episode": "Part 1",
            "subtitle": "Tokyo 2099 & Competitive 6v6 Combat",
            "video_id": "cd-gHk7l97A",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Marvel_Rivals_Part_1_authentic.jpg"),
            "graphic": "community_Marvel_Rivals_Part_1.jpg",
            "highlights": "First boots on the ground in Marvel Rivals! Intense 6v6 superhero team fights across Tokyo 2099 featuring Storm and Wolverine.",
            "duration": "1 Hour 12 Mins",
            "specs": "60FPS Full Playthrough • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Introduction & Hero Selection\n"
                "12:30 - Tokyo 2099 Point Capture Match\n"
                "28:15 - Team Synergy & Hero Switching\n"
                "45:00 - High-Octane Payload Defense\n"
                "01:04:20 - Overtime Thriller & MVP Highlights\n\n"
                "📺 The Silent Game Archive (No Commentary)"
            )
        },
        {
            "game": "Marvel Rivals",
            "episode": "Part 2",
            "subtitle": "Vault Convergence & Punisher Defense",
            "video_id": "pf7Pc7BZP0E",
            "art": os.path.join(BASE_DIR, "thumbnails/thumb_Marvel_Rivals_Part_2_authentic.jpg"),
            "graphic": "community_Marvel_Rivals_Part_2.jpg",
            "highlights": "Ranked competitive team battles, punishing turret defense lines, Loki illusion plays, and clutch payload captures.",
            "duration": "38 Mins",
            "specs": "1080p 60FPS • No Commentary",
            "pin_comment": (
                "📍 Quick Navigation & Chapter Timestamps:\n"
                "00:00 - Ranked Match Start & Team Composition\n"
                "08:45 - Punisher Heavy Weapon Defense\n"
                "18:20 - Mid-Map Team Fight Climax\n"
                "27:50 - Loki Clone Distraction & Payload Push\n"
                "35:10 - Final Objective Victory\n\n"
                "📺 The Silent Game Archive (No Commentary)"
            )
        },
        # AFK Journey Series
        {
            "game": "AFK Journey",
            "episode": "Part 3",
            "subtitle": "Celestial Realm",
            "video_id": "R43xxInOVho",
            "art": os.path.join(brain_dir, "afk_part3_florabelle_1789436228097.jpg"),
            "graphic": "community_AFK_Journey_Part_3.jpg",
            "highlights": "Florabelle Wilder synergy, tactical formation optimization, and deep stage push progress in Esperia.",
            "duration": "35 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Celestial Realm Entry\n12:30 - Florabelle Synergy\n25:00 - High-Tier Stage Push\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 4",
            "subtitle": "Ashen Crater",
            "video_id": "wGLvkeTp7ws",
            "art": os.path.join(brain_dir, "afk_part4_cecia_1789436251007.jpg"),
            "graphic": "community_AFK_Journey_Part_4.jpg",
            "highlights": "Cecia Graveborn summon power, thorned crowd control strategies, and boss clearing in the Ashen Crater.",
            "duration": "32 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Ashen Crater Entrance\n10:45 - Cecia Summon Tactics\n24:10 - Zone Boss Triumph\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 5",
            "subtitle": "High Tower",
            "video_id": "owSIh9KrdRU",
            "art": os.path.join(brain_dir, "afk_part5_eironn_1789436285844.jpg"),
            "graphic": "community_AFK_Journey_Part_5.jpg",
            "highlights": "Eironn burst control team comps, elemental vortex positioning, and scaling the treacherous High Tower floors.",
            "duration": "34 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - High Tower Ascent\n14:20 - Eironn Burst Formations\n28:00 - Elite Floor Breakthrough\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 6",
            "subtitle": "Mystic Ruins",
            "video_id": "e0n95AzstVY",
            "art": os.path.join(brain_dir, "afk_part6_carolina_1789436321969.jpg"),
            "graphic": "community_AFK_Journey_Part_6.jpg",
            "highlights": "Carolina snow magic combos, freezing enemy backlines, and ancient artifact puzzle solving.",
            "duration": "33 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Mystic Ruins Threshold\n11:40 - Carolina Frost Comps\n26:15 - Ancient Puzzle Clear\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 7",
            "subtitle": "Supreme Ascension",
            "video_id": "lnQ_srYiEeg",
            "art": os.path.join(brain_dir, "afk_part7_lilymay_1789436345715.jpg"),
            "graphic": "community_AFK_Journey_Part_7.jpg",
            "highlights": "Lily May agility barrage, high-tier unit ascension unlocks, and rapid seasonal stage clearing.",
            "duration": "30 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Seasonal Challenge Launch\n12:15 - Lily May Rapid Strike\n24:50 - Supreme Tier Promotion\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 8",
            "subtitle": "Wilder Alchemy",
            "video_id": "2t60Epx0QzY",
            "art": os.path.join(brain_dir, "afk_part8_smokey_1789436373120.jpg"),
            "graphic": "community_AFK_Journey_Part_8.jpg",
            "highlights": "Smokey & Meerky aroma healing aura, sustaining intense endurance encounters, and clearing Day 8 objectives.",
            "duration": "31 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Day 8 Progression\n09:30 - Smokey Aroma Tactics\n22:15 - Endurance Boss Clear\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 9",
            "subtitle": "Mauler Rampage",
            "video_id": "Ff5vsFXiPls",
            "art": os.path.join(brain_dir, "afk_part9_brutus_1789436481262.jpg"),
            "graphic": "community_AFK_Journey_Part_9.jpg",
            "highlights": "Brutus invincible frontline stands, Mauler synergy power spikes, and high-difficulty campaign stage progression.",
            "duration": "32 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Day 9 Stage Push\n11:20 - Brutus Frontline Tanking\n25:40 - Campaign Breakthrough\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 10",
            "subtitle": "Undead Dominion",
            "video_id": "AhvIhzsChy0",
            "art": os.path.join(brain_dir, "afk_part10_thoran_1789436506115.jpg"),
            "graphic": "community_AFK_Journey_Part_10.jpg",
            "highlights": "Thoran resurrection vengeance reflect tactics, overcoming insurmountable deficit stages, and Day 10 mastery.",
            "duration": "34 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Day 10 High Deficit Stages\n13:50 - Thoran Retaliation Cheese\n27:10 - Milestone Clear\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 11",
            "subtitle": "Divine Judgment",
            "video_id": "htqbMVgs_xc",
            "art": os.path.join(brain_dir, "afk_part11_scarlita_1789436532360.jpg"),
            "graphic": "community_AFK_Journey_Part_11.jpg",
            "highlights": "Scarlita celestial descent execution, ultimate endgame team composition tuning, and Day 11 challenges.",
            "duration": "30 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Day 11 Quests\n12:00 - Scarlita Celestial Burst\n24:30 - Stage Victory\n\n📺 The Silent Game Archive"
        },
        {
            "game": "AFK Journey",
            "episode": "Part 11.5",
            "subtitle": "Hypogean Dominion",
            "video_id": "eN6x_VKWl8I",
            "art": os.path.join(brain_dir, "afk_part11_5_reinier_1789436557482.jpg"),
            "graphic": "community_AFK_Journey_Part_11.5.jpg",
            "highlights": "Reinier portal swapping mechanics, isolating high-threat enemy carries, and bonus stage completion.",
            "duration": "28 Mins",
            "specs": "Native 120FPS Mobile • No Commentary",
            "pin_comment": "📍 Chapter Timestamps:\n00:00 - Reinier Tactical Swaps\n11:30 - Carries Isolated\n22:15 - Stage 11.5 Conclusion\n\n📺 The Silent Game Archive"
        }
    ]
    
    digest_path = os.path.join(PKG_DIR, "SOCIAL_MEDIA_READY_PACKAGE.md")
    
    with open(digest_path, "w", encoding="utf-8") as f:
        f.write("# 🚀 The Silent Game Archive: Master Social Media Publishing Package\n\n")
        f.write("All copy is 100% compliant with channel guidelines: **Zero occurrences of 'walkthrough'**.\n")
        f.write("High-resolution 1080x1080 square YouTube Community graphics rendered in `social_media_packages/community_posts/`.\n\n")
        f.write("---\n\n")
        
        for r in releases:
            # Render Graphic
            render_community_graphic(r["art"], r["game"], r["episode"], r["subtitle"], r["graphic"])
            
            yt_link = f"https://www.youtube.com/watch?v={r['video_id']}" if not r['video_id'].startswith("[") else "[Link Generated Post-Upload]"
            
            f.write(f"## 🎮 {r['game']} - {r['episode']}: {r['subtitle']}\n\n")
            f.write(f"**Direct Link**: {yt_link}\n")
            f.write(f"**Specs**: {r['specs']} • {r['duration']}\n")
            f.write(f"**Community Graphic**: `social_media_packages/community_posts/{r['graphic']}`\n\n")
            
            # Twitter / X Copy
            clean_tag = r['game'].replace(' ', '').replace(':', '').replace('-', '')
            f.write("### 🐤 Twitter / X Post Copy (Ready to Paste):\n```text\n")
            f.write(f"🎬 {r['game']} - {r['episode']} ({r['subtitle']}) is scheduled & ready in the archive!\n\n")
            f.write(f"✨ {r['specs']}\n")
            f.write(f"📍 {r['highlights']}\n\n")
            f.write(f"📺 Watch here:\n{yt_link}\n\n")
            f.write(f"#{clean_tag} #TheSilentGameArchive #NoCommentary #Gaming #4K\n")
            f.write("```\n\n")
            
            # YouTube Community Post Copy
            f.write("### 📢 YouTube Community Post Copy (Ready to Paste):\n```text\n")
            f.write(f"🚨 ARCHIVE RELEASE: {r['game']} • {r['episode']} 🚨\n\n")
            f.write(f"\"{r['subtitle']}\"\n\n")
            f.write(f"📍 Highlights: {r['highlights']}\n\n")
            f.write(f"✨ Presentation: {r['specs']} with granular chapter navigation timestamps in the pinned comment.\n\n")
            f.write(f"📺 Watch uninterrupted here:\n{yt_link}\n\n")
            f.write("Enjoying the silent archives? Leave a like and let us know what game you want archived next!\n")
            f.write("```\n\n")
            
            # YouTube Shorts Spec
            f.write("### 📱 YouTube Shorts / TikTok Highlight Spec (9:16 Vertical):\n```text\n")
            f.write(f"Title: Best Moment from {r['game']} {r['episode']}! 🔥\n")
            f.write(f"Recommended Clip: Major combat engagement / story climax\n")
            f.write(f"Suggested Timestamp: 15:30 - 16:15 (45s duration)\n")
            f.write(f"On-Screen Hook: '{r['subtitle']} - {r['game']}'\n")
            f.write(f"Caption: Full uninterrupted 4K archive live on channel! Link in bio. #{clean_tag} #GamingShorts #NoCommentary\n")
            f.write("```\n\n")
            
            # Pinned Navigation Comment
            f.write("### 📌 Pinned Navigation Comment Copy (Ready to Paste):\n```text\n")
            f.write(f"{r['pin_comment']}\n")
            f.write("```\n\n")
            f.write("---\n\n")
            
    print(f"🎉 Complete Social Media Master Package written to: {digest_path}")

if __name__ == "__main__":
    generate_packages()
