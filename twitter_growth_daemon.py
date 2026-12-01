#!/usr/bin/env python3
"""
The Silent Game Archive — Autonomous X (Twitter) Growth & Engagement Daemon (v4.0)
==================================================================================
Autonomously operates @NewbyGamerz (The Silent Game Archive, ID: 1892063098057400321):
1. 3x Daily Multi-Format Tweeting:
   - Visual 3D Master Spotlights (attaching our Single-Shot Baked-In 3D Master Thumbnails + clickable YouTube link)
   - Interactive Zero-Link Gamer Polls & Discussion Questions (optimized for X's "For You" algorithm)
2. 8-Franchise Gaming Community Discovery (`GET /2/tweets/search/recent`) across all active channel series.
3. Scaled Autonomous Likes (20/day), Follows (12/day), and Outbound Comments on Other Gamers' Tweets (6/day)
   via Direct Reply (`in_reply_to_tweet_id`) + automatic Quote-Tweet (`quote_tweet_id`) fallback, plus @mention replies.
4. Smart Daily Guardrail & Deduplication Ledger (`logs/twitter_growth_ledger.json`).
"""

import os
import re
import glob
import json
import time
import random
import requests
from datetime import datetime, timezone

from twitter_publisher import (
    get_valid_oauth2_access_token,
    publish_tweet,
    _load_env_var,
    is_youtube_video_public,
    is_x_auto_post_enabled,
    is_x_credits_depleted,
    mark_x_credits_depleted,
    clear_x_credits_depleted,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LEDGER_FILE = os.path.join(LOG_DIR, "twitter_growth_ledger.json")

MY_USER_ID = "1892063098057400321"
MY_USERNAME = "DaSilentArchive"

# Credit-optimized v5.1 daily engagement targets (cuts X API v2 read-credit burn by >80% while maintaining strong daily presence)
DAILY_LIMITS = {
    "likes": 28,            # Standalone likes (~2 per 1h active cycle without needing to comment)
    "follows": 12,          # Active gamer & creator follows
    "replies": 6,           # Selective pure-gameplay direct replies (never quote-tweets random users)
    "reposts": 4,           # Clean native Reposts reserved strictly for Major Gaming Company / Studio News
    "spotlight_tweets": 4,  # 4x Daily tweets (3D Master Spotlights + Interactive Polls)
}

# Curated flagship spotlights paired with our Single-Shot Baked-In 3D Master Thumbnails.
# NOTE: _get_spotlight_pool() strictly checks `is_youtube_video_public(video_id)` so any scheduled video
# is held back until the exact day YouTube flips it to Public!
EVERGREEN_SPOTLIGHTS = [
    {
        "video_id": "yAEaJqweI10",
        "game": "The Witcher 3: Wild Hunt",
        "image_path": "thumbnails/thumb_The_Witcher_3_Wild_Hunt_Part_1.jpg",
        "text": (
            "🐺 The Witcher 3: Wild Hunt (Next-Gen 4K) — Part 1: Kaer Morhen & White Orchard\n\n"
            "From the dream of Kaer Morhen to tracking the Royal Griffin across White Orchard, the atmosphere in Next-Gen 4K 60FPS still hits like nothing else.\n\n"
            "📺 Full Episode: https://youtu.be/yAEaJqweI10\n\n"
            "#TheWitcher3 #Witcher3 #Geralt #NoCommentary #4KGaming"
        ),
        "poll": {
            "question": "What was your favorite moment in White Orchard in The Witcher 3?",
            "options": ["Kaer Morhen Opening", "Tavern Gwent Tutorial", "Noonwraith by the Well", "Royal Griffin Contract"],
        },
    },
    {
        "video_id": "Z6DjIYERlzs",
        "game": "Ball X Pit",
        "image_path": "thumbnails/thumb_Ball_X_Pit_Part_4.jpg",
        "text": (
            "❄️ Ball X Pit — Part 4: Frozen Spike & High-Intensity Survival\n\n"
            "Once the ricochet multipliers stack with freeze crowd-control in the late waves, the screen turns into pure bullet-heaven chaos 🔥\n\n"
            "📺 Full Episode: https://youtu.be/Z6DjIYERlzs\n\n"
            "#BallXPit #IndieGames #NoCommentary #4KGaming"
        ),
        "poll": {
            "question": "What matters most in late-stage Ball X Pit survival waves?",
            "options": ["Ricochet Multipliers", "Freeze Crowd Control", "Boss Burst Damage", "Arena Positioning"],
        },
    },
    {
        "video_id": "dnP37sNGJus",
        "game": "Aniimo",
        "image_path": "thumbnails/thumb_Aniimo_Part_4.jpg",
        "text": (
            "🌿 Aniimo — Part 4: Lavender Valley & Elder's Counsel\n\n"
            "Exploring Lavender Valley and chaining Synchro-Soul creature combos in 4K 60FPS—this world just keeps opening up.\n\n"
            "📺 Full Episode: https://youtu.be/dnP37sNGJus\n\n"
            "#Aniimo #OpenWorldRPG #NoCommentary #4KGaming"
        ),
    },
    {
        "video_id": "bPmYK6N3Ch0",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_56.jpg",
        "text": (
            "✨ AFK Journey — Part 56: Upgrade Radiant Spire (OCT 22)\n\n"
            "Pushing high-deficit Radiant Spire stages where a single ultimate rotation makes or breaks the clear ⚡\n\n"
            "📺 Full 120FPS Run: https://youtu.be/bPmYK6N3Ch0\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "R0FAF-_xzK8",
        "game": "Ball X Pit",
        "image_path": "thumbnails/thumb_Ball_X_Pit_Part_3.jpg",
        "text": (
            "⚡ Ball X Pit — Part 3: Storage Expansion & Void Chamber\n\n"
            "Dropping into the Void Chamber with a maxed-out synergy build—wait until the final boss wave spawns in.\n\n"
            "📺 Full Episode: https://youtu.be/R0FAF-_xzK8\n\n"
            "#BallXPit #Roguelike #NoCommentary #4KGaming"
        ),
    },
    {
        "video_id": "XfSj8inaI90",
        "game": "The Witcher 3: Wild Hunt",
        "image_path": "thumbnails/thumb_The_Witcher_3_Wild_Hunt_Part_6.jpg",
        "text": (
            "🐺 The Witcher 3: Wild Hunt — Part 6: Bloody Baron & King of the Wolves\n\n"
            "Stepping into Ciri's boots against the King of the Wolves right as the Bloody Baron storyline reaches its turning point in Velen.\n\n"
            "📺 Full Episode: https://youtu.be/XfSj8inaI90\n\n"
            "#TheWitcher3 #Witcher3 #Geralt #NoCommentary #4KGaming"
        ),
        "poll": {
            "question": "Which Velen storyline in The Witcher 3 hits the hardest?",
            "options": ["Bloody Baron Arc", "Ladies of the Wood", "Keira Metz Tower", "King of the Wolves"],
        },
    },
    {
        "video_id": "8oKx23UE9dg",
        "game": "Poppy Playtime: Chapter 1",
        "image_path": "thumbnails/thumb_Poppy_Playtime_Chapter_1_Part_1.jpg",
        "text": (
            "🟦 Poppy Playtime: Chapter 1 — Complete Game: A Tight Squeeze\n\n"
            "The moment Huggy Wuggy vanishes from the central pedestal and the conveyor vents close in still delivers pure claustrophobic terror.\n\n"
            "📺 Full Uncut Movie: https://youtu.be/8oKx23UE9dg\n\n"
            "#PoppyPlaytime #HuggyWuggy #HorrorGaming #NoCommentary #4KGaming"
        ),
        "poll": {
            "question": "What was the most intense moment in Poppy Playtime Chapter 1?",
            "options": ["Huggy Disappearing", "Make-A-Friend Machine", "The Vent Chase", "Final Catwalk Drop"],
        },
    },
    {
        "video_id": "d7vCaEeICbo",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_59.jpg",
        "text": (
            "⚔️ AFK Journey — Part 59: Phantimal Apex Stage 240 (OCT 27)\n\n"
            "Pushing through Phantimal Apex Stages 222 to 256 at high deficit in Native Mobile 120FPS—zero commentary, pure tactical progression 🔥\n\n"
            "📺 Full 120FPS Run: https://youtu.be/d7vCaEeICbo\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "B5w9VjvDt5I",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_60.jpg",
        "text": (
            "✨ AFK Journey — Part 60: Radiant Spire & Marshtoad (OCT 28)\n\n"
            "From upgrading the Radiant Spire to taking down Elite Marshtoad and Season Legend Trials in Native Mobile 120FPS ⚡\n\n"
            "📺 Full 120FPS Run: https://youtu.be/B5w9VjvDt5I\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "gTxTjycpSu8",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_61.jpg",
        "text": (
            "🛡️ AFK Journey — Part 61: Ironwall Treasure Floor 18 (OCT 29)\n\n"
            "Holding the line in Legend Trial Ironwall Treasure Floor 18 and 3-Team Supreme Arena formations in Native Mobile 120FPS 🔥\n\n"
            "📺 Full 120FPS Run: https://youtu.be/gTxTjycpSu8\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "Px-wysn1zvE",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_68.jpg",
        "text": (
            "🍄 AFK Journey — Part 68: Verdshroom Grove & Stage 380 (NOV 3)\n\n"
            "Pushing through Verdshroom Grove and clearing Stage 380 at high deficit in Native Mobile 120FPS—zero commentary, pure tactical progression ⚡\n\n"
            "📺 Full 120FPS Run: https://youtu.be/Px-wysn1zvE\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "p6brjLuY8yU",
        "game": "AFK Journey",
        "image_path": "thumbnails/thumb_AFK_Journey_Part_69.jpg",
        "text": (
            "⚔️ AFK Journey — Part 69: Ironwall Floor 21 & Phantimal 746 (NOV 4)\n\n"
            "Breaking through Ironwall Floor 21 and Phantimal Stage 746 with clean ultimate timings in Native Mobile 120FPS 🔥\n\n"
            "📺 Full 120FPS Run: https://youtu.be/p6brjLuY8yU\n\n"
            "#AFKJourney #NoCommentary #MobileGaming #120FPS"
        ),
    },
    {
        "video_id": "pyYBvFpgUoc",
        "game": "PlinkIdle",
        "image_path": "thumbnails/thumb_PlinkIdle_Part_1.jpg",
        "text": (
            "⚡ PlinkIdle — Part 1: Stage 1-1 to 2-2 & Autoball Upgrades\n\n"
            "Once the autoball speed and peg multipliers start stacking across the board, the Boss HP bar melts in 4K 60FPS 🔥\n\n"
            "📺 Full Episode: https://youtu.be/pyYBvFpgUoc\n\n"
            "#PlinkIdle #IndieGames #NoCommentary #4KGaming"
        ),
    },
]

# High-engagement zero-link community discussion questions & native polls (boosted by X's "For You" feed)
COMMUNITY_ENGAGEMENT_POLLS = [
    {
        "id": "poll_witcher_combat",
        "text": "When playing The Witcher 3 on Death March, what is your go-to build for boss contracts?",
        "poll": {
            "question": "When playing The Witcher 3 on Death March, what is your go-to build for boss contracts?",
            "options": ["Fast Attack + Cat School", "Sign Intensity (Igni/Quen)", "Alchemy Euphoria Tank", "Hybrid Combat + Signs"],
        },
    },
    {
        "id": "poll_cyberpunk_lifepath",
        "text": "In Cyberpunk 2077, which life path and combat build gives the best Night City immersion?",
        "poll": {
            "question": "In Cyberpunk 2077, which build is the most satisfying in 4K 60FPS?",
            "options": ["Sandevistan + Katana", "Stealth Netrunner", "Tech Weapons + Revolver", "Gorilla Arms Berserk"],
        },
    },
    {
        "id": "poll_afk_carry",
        "text": "For pushing extreme power-deficit stages in AFK Journey, what matters most in your formation?",
        "poll": {
            "question": "For pushing high-deficit stages in AFK Journey, what makes the biggest difference?",
            "options": ["Tank + Healer Positioning", "Artifact Timing", "Faction Talent Synergy", "Burst Assassin Backline"],
        },
    },
    {
        "id": "poll_nocommentary_pref",
        "text": "When watching a 4K 60FPS No Commentary playthrough, what do you value most?",
        "poll": {
            "question": "When watching a 4K No Commentary playthrough, what matters most to you?",
            "options": ["Unrushed World Exploration", "Flawless Boss Fights", "Full Story Cutscenes", "100% Side Quests Cleared"],
        },
    },
    {
        "id": "poll_cod_mw4_mode",
        "text": "When jumping into Call of Duty: Modern Warfare 4, what are you playing first?",
        "poll": {
            "question": "In Call of Duty: Modern Warfare 4, what mode are you playing first?",
            "options": ["Full Story Campaign", "6v6 Multiplayer", "Tactical Objective Modes", "Weapon Camo Grind"],
        },
    },
    {
        "id": "poll_gta6_leonida_first",
        "text": "When dropping into Grand Theft Auto VI across Leonida, what are you doing first?",
        "poll": {
            "question": "In GTA VI across Leonida, what are you spending the most time on first?",
            "options": ["Main Story Missions", "Cruising Vice City", "Random World Events", "Safehouse & Car Mods"],
        },
    },
]

SEARCH_QUERIES = [
    '("Call of Duty" OR "Modern Warfare 4" OR "MW4" OR "Task Force 141") (gameplay OR campaign OR multiplayer OR playthrough OR mission OR loadout OR clip) -politics -trump -biden -war -gender -woke -drama -is:retweet -is:reply lang:en',
    '("AFK Journey") (boss OR stage OR arena OR summon OR formation OR Phantimal OR Homestead OR gameplay) -is:retweet -is:reply lang:en',
    '("The Witcher 3" OR "Witcher 3") (Geralt OR Gwent OR Griffin OR combat OR playthrough OR Death March OR Velen OR Skellige) -woke -dei -gender -politics -drama -is:retweet -is:reply lang:en',
    '("Cyberpunk 2077") ("Night City" OR Sandevistan OR Phantom Liberty OR gameplay OR playthrough OR build OR Dogtown OR clip) -politics -gender -woke -drama -is:retweet -is:reply lang:en',
    '("Poppy Playtime" OR "Huggy Wuggy") (Chapter OR GrabPack OR chase OR horror OR playthrough OR boss) -is:retweet -is:reply lang:en',
    '("It Takes Two" OR "Split Fiction") ("co-op" OR "split screen" OR Hazelight OR playthrough OR gameplay OR boss) -politics -gender -relationship -divorce -is:retweet -is:reply lang:en',
    '("Ball X Pit" OR "PokeBonk" OR "PokéBonk" OR "Ant Colony: Wild Forest") (boss OR gameplay OR playthrough OR build OR survival) -is:retweet -is:reply lang:en',
    '("Crimson Desert") (Kliff OR Pywel OR Pearl Abyss OR gameplay OR combat OR boss OR 4K OR DLC OR trailer OR update) -woke -dei -gender -drama -is:retweet -is:reply lang:en',
    '("no commentary" OR "longplay" OR "full game movie") (4K OR 60FPS OR playthrough OR gameplay OR YouTube) -is:retweet -is:reply lang:en',
    # Breaking Gaming News, Major Franchise Reveals, DLC Drops & Studio Announcements (GTA VI, Elder Scrolls, Crimson Desert, Witcher 4, etc.)
    '("GTA 6" OR "GTA VI" OR "Grand Theft Auto VI" OR "Rockstar Games") (trailer OR reveal OR gameplay OR Vice City OR release OR announced OR screenshot OR update) -politics -gender -woke -dei -leak -lawsuit -is:retweet -is:reply lang:en',
    '("Elder Scrolls" OR "TES VI" OR "The Elder Scrolls VI" OR "Bethesda" OR "Fallout") (announced OR title OR reveal OR trailer OR DLC OR update OR expansion OR showcase OR gameplay) -politics -gender -woke -dei -layoffs -is:retweet -is:reply lang:en',
    '("The Witcher 4" OR "Witcher 4" OR "Elden Ring" OR "FromSoftware" OR "Monster Hunter" OR "Resident Evil" OR "Ghost of Yotei") (trailer OR DLC OR expansion OR reveal OR announced OR gameplay OR boss) -politics -gender -woke -dei -is:retweet -is:reply lang:en',
    '("State of Play" OR "Xbox Showcase" OR "Nintendo Direct" OR "Summer Game Fest" OR "The Game Awards" OR #GamingNews) (announced OR reveal OR world premiere OR new DLC OR official trailer OR release date) -politics -gender -woke -dei -layoffs -is:retweet -is:reply lang:en',
    # Broad Creator & Streamer Discovery (Big Accounts, Mid-Tier, Small Creators, Twitch Streamers & YouTubers)
    '("Twitch" OR "YouTube Gaming" OR "new video" OR "gameplay clip" OR "boss fight") (4K OR 60FPS OR playthrough OR gameplay OR RPG OR boss OR combat) -politics -gender -woke -drama -giveaway -is:retweet -is:reply lang:en',
    '(#TwitchStreamer OR #YouTubeGaming OR #GamingClips OR #SmallStreamer OR #PS5Share OR #PCGaming) (gameplay OR boss OR combat OR playthrough OR clip) -politics -gender -woke -drama -giveaway -is:retweet -is:reply lang:en',
]

# Dedicated queries for major gaming company announcements, studio updates, trailers, and industry news (for Reposts, Likes & Early News Replies)
OFFICIAL_GAMING_NEWS_QUERIES = [
    '(from:PlayStation OR from:Xbox OR from:NintendoAmerica OR from:Steam) (trailer OR reveal OR update OR launch OR showcase OR gameplay OR expansion OR announce OR DLC) -is:retweet -is:reply lang:en',
    '(from:RockstarGames OR from:BethesdaStudios OR from:Bethesda OR from:FromSoftware_pr OR from:CapcomUSA_ OR from:SquareEnix) (trailer OR reveal OR announce OR title OR DLC OR expansion OR update OR gameplay OR launch) -is:retweet -is:reply lang:en',
    '(from:CDPROJEKTRED OR from:witchergame OR from:CyberpunkGame OR from:CallofDuty OR from:AFK_Journey OR from:CrimsonDesert_ OR from:HazelightGames OR from:MarvelRivals) (update OR patch OR trailer OR reveal OR event OR DLC OR gameplay OR season OR expansion) -is:retweet -is:reply lang:en',
    '(from:thegameawards OR from:summergamefest OR from:GeoffKeighley OR from:IGN OR from:GameSpot OR from:PCGamer OR from:Eurogamer) (trailer OR gameplay OR announced OR reveal OR expansion OR DLC OR release OR title) -politics -gender -woke -dei -lawsuit -layoffs -is:retweet -is:reply lang:en',
    '(from:Shinobi602 OR from:Okami13_ OR from:Dexerto OR from:charlieINTEL) (trailer OR announced OR reveal OR DLC OR gameplay OR "GTA 6" OR "GTA VI" OR "Elder Scrolls" OR "Crimson Desert" OR "Witcher") -politics -gender -woke -dei -lawsuit -layoffs -drama -is:retweet -is:reply lang:en',
]

# Strict zero-tolerance blocklist for politics, geopolitics, gender debates, culture wars, creator beef, and messy drama
POLITICAL_AND_GENDER_BLOCKLIST = (
    # Politics, Elections & Geopolitics
    "trump", "biden", "kamala", "harris", "obama", "vance", "desantis", "pelosi", "putin", "zelensky",
    "netanyahu", "election", "ballot", "democrat", "republican", "liberal", "conservative", "leftist",
    "right-wing", "right wing", "left-wing", "left wing", "maga", "socialist", "socialism", "communist",
    "communism", "capitalism", "fascist", "fascism", "nazi", "zionist", "zionism", "israel", "palestine",
    "gaza", "hamas", "idf", "ukraine", "iran", "pentagon", "congress", "senate", "parliament",
    "tariff", "immigration", "migrant", "border patrol", "deport", "abortion", "supreme court",
    "taxpayer", "geopolitics", "regime", "protest", "activist", "activism", "politician",
    # Gender Differences, Relationships, Identity & Culture-War Drama
    "gender", "men vs women", "women vs men", "male vs female", "female vs male", "men and women",
    "women and men", "feminist", "feminism", "misogyny", "misogynist", "misandry", "patriarchy",
    "matriarchy", "incel", "femcel", "redpill", "bluepill", "blackpill", "masculinity", "femininity",
    "toxic masculinity", "high value man", "body count", "dating market", "husband", "wife",
    "boyfriend", "girlfriend", "cheating", "divorce", "marriage", "biological male", "biological female",
    "pronoun", "pronouns", "woke", "anti-woke", "antiwoke", "dei", "sweet baby", "sbi", "diversity hire",
    "esg", "agenda", "propaganda", "indoctrination", "chin", "jawline", "ugly", "sexualized",
    "censorship", "boycott", "grifter", "tourist", "culture war", "identity politics", "transgender",
    "cisgender", "non-binary", "nonbinary", "lgbt", "lgbtq", "queer", "homophobia", "transphobia",
    "racist", "racism", "sexist", "sexism", "white supremacy", "minorities", "privilege",
    "play the victim", "victim mentality", "narcissist", "gaslight",
    # Messy Creator Drama, Controversy, Negativity & Brand-Risk Situations
    "drama", "exposed", "cancelled", "canceled", "allegations", "accused", "harassment", "lawsuit",
    "layoffs", "fired", "scandal", "controversy", "beef", "feud", "slop", "dead game", "trash game",
    "garbage game", "review bomb", "scam", "fraud", "hate", "toxic", "banned", "strike", "dmca",
    "apology video", "predator", "groomer", "doxx", "doxxed", "swatted", "ragebait", "rage bait",
    # Spam, Crypto & NSFW
    "giveaway", "crypto", "bitcoin", "solana", "ethereum", "nft", "airdrop", "nsfw", "18+",
    "onlyfans", "follow back", "f4f", "selling", "account for sale", "boost", "commissions open",
)

POSITIVE_GAMING_SIGNALS = (
    "gameplay", "playthrough", "boss", "combat", "quest", "mission", "level", "stage", "4k", "60fps",
    "120fps", "ps5", "xbox", "steam", "pc gaming", "nintendo", "switch", "cutscene", "campaign",
    "multiplayer", "co-op", "split screen", "build", "loadout", "dlc", "patch", "update", "trailer",
    "expansion", "remaster", "remake", "speedrun", "roguelike", "roguelite", "rpg", "fps", "shader",
    "ray tracing", "hdr", "controller", "hitbox", "frame rate", "framerate", "soundtrack", "ost",
    "twitch", "streamer", "youtuber", "youtube gaming", "gaming clip", "boss fight", "longplay",
    "no commentary", "indie game", "geralt", "witcher", "cyberpunk", "night city", "afk journey",
    "modern warfare", "mw4", "crimson desert", "poppy playtime", "huggy wuggy", "ball x pit",
    "pokebonk", "ant colony", "plinkidle", "shred dead", "hunt showdown", "marvel rivals",
    # Breaking Gaming News, Major Studios & Upcoming Splash Franchises
    "announced", "announcement", "reveal", "revealed", "release date", "world premiere", "teaser",
    "showcase", "state of play", "nintendo direct", "game awards", "summer game fest", "new dlc",
    "roadmap", "open world", "next-gen", "unreal engine", "rockstar", "gta", "gta 6", "gta vi",
    "grand theft auto", "vice city", "bethesda", "elder scrolls", "tes vi", "skyrim", "fallout",
    "starfield", "pearl abyss", "kliff", "pywel", "witcher 4", "cd projekt", "fromsoftware",
    "elden ring", "nightreign", "capcom", "resident evil", "monster hunter", "ghost of yotei",
    "death stranding", "subnautica", "borderlands", "doom", "fable", "gears of war", "halo",
    "black ops", "battlefield", "split fiction", "hazelight",
)

GAMING_NEWS_RSS_CACHE_FILE = os.path.join(BASE_DIR, "logs", "gaming_news_rss_cache.json")
GAMING_NEWS_RSS_FEEDS = [
    ("GoogleNews_MajorSplashes", "https://news.google.com/rss/search?q=(%22GTA+6%22+OR+%22GTA+VI%22+OR+%22Rockstar+Games%22+OR+%22Elder+Scrolls%22+OR+%22Bethesda%22+OR+%22Crimson+Desert%22+OR+%22Witcher+4%22+OR+%22FromSoftware%22+OR+%22State+of+Play%22+OR+%22Xbox+Showcase%22+OR+%22Nintendo+Direct%22)+(announced+OR+reveal+OR+trailer+OR+DLC+OR+gameplay+OR+release)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("IGN", "https://feeds.feedburner.com/ign/games-all"),
    ("GameSpot", "https://www.gamespot.com/feeds/mashup/"),
    ("PCGamer", "https://www.pcgamer.com/rss/"),
    ("Eurogamer", "https://www.eurogamer.net/feed/news"),
    ("PlayStationBlog", "https://blog.playstation.com/feed/"),
]


def fetch_live_gaming_news_headlines(max_items: int = 10) -> list:
    """
    Zero-X-Credit Live Gaming News Pulse Engine:
    Fetches real-time gaming headlines (DLC drops, title reveals, studio announcements, trailers,
    showcases) from major gaming RSS feeds and Google News RSS. Caches results for 45 minutes so
    both Twitter/X (`@DaSilentArchive`) and TikTok (`@thesilentgamearchive`) stay aware of breaking
    industry splashes as time continues without burning API credits.
    """
    now_ts = int(time.time())
    try:
        if os.path.exists(GAMING_NEWS_RSS_CACHE_FILE):
            cached = json.load(open(GAMING_NEWS_RSS_CACHE_FILE))
            if now_ts - int(cached.get("fetched_at", 0)) < 2700 and cached.get("headlines"):
                return cached["headlines"][:max_items]
    except Exception:
        pass

    import urllib.request
    import xml.etree.ElementTree as ET
    import html

    high_priority_Splash_terms = (
        "gta", "grand theft auto", "rockstar", "elder scrolls", "tes vi", "bethesda",
        "crimson desert", "pearl abyss", "witcher", "cyberpunk", "cd projekt", "fromsoftware",
        "elden ring", "resident evil", "monster hunter", "capcom", "ghost of yotei",
        "state of play", "playstation showcase", "xbox showcase", "nintendo direct",
        "game awards", "summer game fest", "modern warfare", "call of duty", "afk journey",
        "marvel rivals", "poppy playtime", "split fiction", "dlc", "expansion", "trailer",
        "announced", "revealed", "release date", "official", "gameplay reveal",
    )
    hardware_deal_noise = (
        "deal", "% off", "discount", "walmart", "amazon", "best buy", "coupon", "promo code",
        "gaming chair", "monitor deal", "laptop deal", "ssd deal", "headset deal", "crossword",
        "wordle", "connections hint", "ny times", "strands hint", "spelling bee",
    )

    collected = []
    seen_titles = set()

    for source_name, url in GAMING_NEWS_RSS_FEEDS:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36"}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw_xml = resp.read()
            root = ET.fromstring(raw_xml)
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for it in items[:15]:
                title_el = it.find("title")
                if title_el is None:
                    title_el = it.find("{http://www.w3.org/2005/Atom}title")
                if title_el is None or not title_el.text:
                    continue
                raw_title = html.unescape(title_el.text).strip()
                # Strip trailing " - IGN" / " - GameSpot" from Google News RSS titles
                clean_title = re.sub(r"\s+-\s+[A-Za-z0-9 .]+$", "", raw_title).strip()
                clean_title = _sanitize_forbidden_terms(clean_title)
                low_t = clean_title.lower()
                if len(clean_title) < 20 or low_t in seen_titles:
                    continue
                if any(noise in low_t for noise in hardware_deal_noise):
                    continue
                if not is_strictly_pure_gaming_post(clean_title, require_gaming_signal=False):
                    continue
                score = sum(2 for term in high_priority_Splash_terms if term in low_t)
                if source_name == "GoogleNews_MajorSplashes":
                    score += 3
                if score <= 0:
                    continue
                seen_titles.add(low_t)
                collected.append({
                    "title": clean_title,
                    "source": source_name,
                    "score": score,
                })
        except Exception:
            continue

    collected.sort(key=lambda x: x["score"], reverse=True)
    top_items = collected[:20]
    try:
        os.makedirs(os.path.dirname(GAMING_NEWS_RSS_CACHE_FILE), exist_ok=True)
        with open(GAMING_NEWS_RSS_CACHE_FILE, "w") as f:
            json.dump({"fetched_at": now_ts, "headlines": top_items}, f, indent=2)
    except Exception:
        pass
    return top_items[:max_items]


def _generate_breaking_news_reaction_tweet(ledger):
    """
    Takes a fresh, unposted breaking gaming news headline (e.g., Crimson Desert DLC reveal,
    Bethesda announcing The Elder Scrolls VI title, Rockstar dropping GTA VI news, major showcase reveals)
    and generates an organic, high-engagement standalone reaction tweet or discussion question on @DaSilentArchive.
    Strictly 0% external news URLs in the tweet body so X's algorithm gives full 'For You' feed reach.
    """
    headlines = fetch_live_gaming_news_headlines(max_items=12)
    if not headlines:
        return None

    posted_news = set(ledger.get("posted_news_headlines", []))
    candidate = None
    for h in headlines:
        norm_key = re.sub(r"[^a-z0-9]+", "_", h["title"].lower()).strip("_")[:60]
        if norm_key not in posted_news:
            candidate = (norm_key, h["title"])
            break

    if not candidate or is_x_credits_depleted(write_only=True):
        return None

    norm_key, headline_title = candidate
    keys_to_try = list(dict.fromkeys([k for k in (_load_env_var("GEMINI_API_KEY"), _load_env_var("GOOGLE_API_KEY")) if k]))
    for api_key in keys_to_try:
        try:
            from google import genai
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 15000})
            prompt = (
                "You run @DaSilentArchive, a high-end 4K 60FPS gaming channel on X/Twitter.\n"
                f"Breaking gaming news headline just dropped:\n\"{headline_title}\"\n\n"
                "Write a punchy, authentic gamer reaction tweet (180 to 250 characters max) acknowledging this news and asking gamers a quick question to spark replies.\n"
                "CRITICAL RULES:\n"
                "1. Sound like a hyped, knowledgeable gamer reacting to the news (mention the specific game/studio/reveal naturally).\n"
                "2. End with a short, direct question that makes players want to reply in the comments (e.g., 'Are you playing day one or waiting to see raw gameplay?', 'What's the #1 thing you want them to nail?').\n"
                "3. Include 2 to 3 relevant hashtags at the very end (e.g., #GTAVI #CrimsonDesert #ElderScrolls #GamingNews).\n"
                "4. ZERO external links, ZERO 'walkthrough', ZERO politics/drama, ZERO robotic AI buzzwords ('testament', 'masterclass', 'iconic', 'hits different').\n"
                "Output ONLY the raw tweet text."
            )
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=prompt,
                        task="twitter_daemon",
                        thinking_budget=0,
                        max_output_tokens=180,
                    )
                    if res and res.text:
                        txt = (res.text or "").strip().strip('"\'')
                        txt = re.sub(r"https?://\S+", "", txt).strip()
                        txt = _sanitize_forbidden_terms(txt)
                        if is_strictly_pure_gaming_post(txt, require_gaming_signal=False) and 60 <= len(txt) <= 275:
                            return {"news_key": norm_key, "headline": headline_title, "text": txt}
                except GeminiBudgetExceeded:
                    return None
                except Exception:
                    continue
        except Exception:
            continue
    return None


def is_strictly_pure_gaming_post(text: str, require_gaming_signal: bool = True) -> bool:
    """
    Returns True ONLY if `text` has zero political, gender-war, culture-war, relationship,
    messy creator drama, or spam keywords AND (when `require_gaming_signal=True`) contains
    verifiable video-game or gaming-creator terminology.
    """
    if not text:
        return False
    low = text.lower()
    for term in POLITICAL_AND_GENDER_BLOCKLIST:
        # Match whole word or phrase boundaries for short tokens like 'dei', 'sbi', 'esg', 'idf'
        if len(term) <= 4:
            if re.search(rf"\b{re.escape(term)}\b", low):
                return False
        elif term in low:
            return False

    if require_gaming_signal:
        if not any(sig in low for sig in POSITIVE_GAMING_SIGNALS):
            return False

    return True


def _get_active_channel_games():
    """Dynamically discovers all active game series from upload_queue/package_*.json."""
    games = []
    seen = set()
    for p in sorted(glob.glob(os.path.join(BASE_DIR, "upload_queue", "package_*.json"))):
        try:
            with open(p) as f:
                d = json.load(f)
            g = (d.get("game_title") or d.get("game") or (d.get("metadata") or {}).get("game_name") or "").strip()
            if g and g.lower() not in ("unknown", "game") and g.lower() not in seen:
                seen.add(g.lower())
                games.append(g)
        except Exception:
            pass
    return games or ["The Witcher 3: Wild Hunt", "AFK Journey", "Cyberpunk 2077", "Poppy Playtime", "It Takes Two"]


def _build_dynamic_search_queries():
    """
    Combines base franchise queries with dynamically generated queries for any new game series
    added to `upload_queue/package_*.json`, using strict gameplay/boss/playthrough qualifiers
    and excluding ambiguous conversational words ('story', 'may', etc.).
    """
    queries = list(SEARCH_QUERIES)
    existing_lower = " ".join(queries).lower()
    ambiguous_titles = {"hell is us", "it takes two", "stray", "click the button"}
    for g in _get_active_channel_games():
        short_g = g.split(":")[0].strip()
        if short_g.lower() in ambiguous_titles:
            continue
        if short_g.lower() not in existing_lower and len(short_g) >= 5:
            queries.append(
                f'("{short_g}") (gameplay OR boss OR playthrough OR "4K" OR "60FPS" OR combat) '
                f'-politics -gender -woke -dei -is:retweet -is:reply lang:en'
            )
    return queries


def _generate_dynamic_community_poll(ledger):
    """
    Dynamically generates a fresh, never-repeated 4-option gaming discussion poll via Gemini Flash
    for either a breaking gaming news story (when a major industry announcement drops) or one of our
    active channel games, falling back to COMMUNITY_ENGAGEMENT_POLLS only if offline.
    """
    posted_ids = set(ledger.get("posted_polls", []))
    games = _get_active_channel_games()
    chosen_game = random.choice(games)
    live_news = fetch_live_gaming_news_headlines(max_items=5)
    news_context = ""
    if live_news and random.random() < 0.55:
        top_headline = live_news[0]["title"]
        news_context = (
            f"Either base the poll on this breaking gaming news headline: \"{top_headline}\" "
            f"(if it is a major game/DLC/studio announcement), OR create one for fans of '{chosen_game}'.\n"
        )
    else:
        news_context = f"Create a fun, casual, opinionated 4-option X (Twitter) poll for fans of '{chosen_game}'.\n"

    keys_to_try = list(dict.fromkeys([k for k in (_load_env_var("GEMINI_API_KEY"), _load_env_var("GOOGLE_API_KEY")) if k]))
    if is_x_credits_depleted(write_only=True):
        keys_to_try = []
    for api_key in keys_to_try:
        try:
            from google import genai
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 15000})
            prompt = (
                f"{news_context}"
                f"Avoid these previously used poll IDs/topics: {list(posted_ids)[-8:]}\n"
                "Return ONLY valid JSON with this exact structure:\n"
                "{\"id\": \"short_snake_case_id\", \"text\": \"Casual 1-sentence question under 140 chars?\", \"options\": [\"Option 1\", \"Option 2\", \"Option 3\", \"Option 4\"]}\n"
                "Rules:\n"
                "- Each option MUST be 22 characters or fewer.\n"
                "- Ask something real players love debating (hardest boss, best build/weapon, day-one hype for a newly announced game/DLC, best questline).\n"
                "- No hashtags, no links, no 'walkthrough'."
            )
            budget_stop = False
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=prompt,
                        task="twitter_daemon",
                        thinking_budget=0,
                        max_output_tokens=180,
                    )
                    raw = (res.text or "").strip()
                    m = re.search(r"\{.*\}", raw, flags=re.S)
                    if m:
                        obj = json.loads(m.group(0))
                        pid = obj.get("id") or f"poll_{int(time.time())}"
                        q_txt = _sanitize_forbidden_terms(obj.get("text", ""))
                        opts = [str(o).strip()[:25] for o in (obj.get("options") or []) if str(o).strip()][:4]
                        if pid not in posted_ids and q_txt and len(opts) == 4:
                            return {"id": pid, "text": q_txt, "poll": {"question": q_txt, "options": opts}}
                except GeminiBudgetExceeded:
                    budget_stop = True
                    break
                except Exception:
                    continue
            if budget_stop:
                break
        except Exception:
            continue

    unposted = [p for p in COMMUNITY_ENGAGEMENT_POLLS if p["id"] not in posted_ids]
    return unposted[0] if unposted else random.choice(COMMUNITY_ENGAGEMENT_POLLS)


def _find_master_thumb_for_video(video_id, title=""):
    """
    Finds the newest Option B Full-Atmosphere 3D Collector Movie Poster for a given YouTube video_id,
    checking thumbnails/thumb_{video_id}.jpg, upload_queue/package_*.json, and upload_queue/pending_thumbnail_sync.json.
    """
    candidates = []
    if video_id:
        direct_vid_thumb = os.path.join(BASE_DIR, "thumbnails", f"thumb_{video_id}.jpg")
        if os.path.exists(direct_vid_thumb):
            candidates.append(direct_vid_thumb)

    for p in glob.glob(os.path.join(BASE_DIR, "upload_queue", "package_*.json")):
        try:
            with open(p) as f:
                d = json.load(f)
            vid = d.get("youtube_video_id") or d.get("video_id") or (d.get("metadata") or {}).get("youtube_video_id")
            if vid == video_id:
                tp = d.get("thumbnail_path") or (d.get("metadata") or {}).get("thumbnail_path")
                if tp:
                    full_tp = tp if os.path.isabs(tp) else os.path.join(BASE_DIR, tp)
                    if os.path.exists(full_tp):
                        candidates.append(full_tp)
        except Exception:
            pass

    pt_file = os.path.join(BASE_DIR, "upload_queue", "pending_thumbnail_sync.json")
    if os.path.exists(pt_file):
        try:
            for item in json.load(open(pt_file)):
                if (item.get("video_id") or item.get("id")) == video_id:
                    mp = item.get("master_path") or item.get("path")
                    if mp and os.path.exists(mp):
                        candidates.append(mp)
        except Exception:
            pass

    if candidates:
        return max(candidates, key=lambda x: os.path.getmtime(x))
    return None


def _find_short_clip_for_game(game_name: str, part_hint: str = ""):
    """Finds a rendered 30-40s 60FPS MP4 highlight clip in social_media_packages/shorts/ matching the game series for native X video tweets."""
    if not game_name:
        return None
    clean_slug = re.sub(r"[^a-zA-Z0-9]+", "_", game_name.split(":")[0]).strip("_").lower()
    candidates = sorted(
        glob.glob(os.path.join(BASE_DIR, "social_media_packages", "shorts", "short_*.mp4"))
        + glob.glob(os.path.join(BASE_DIR, "shorts_output", "short_*.mp4"))
    )
    matching = [p for p in candidates if clean_slug and clean_slug in os.path.basename(p).lower()]
    if not matching:
        return None
    if part_hint:
        part_m = re.search(r"Part\s*(\d+)", part_hint, flags=re.I)
        if part_m:
            p_num = part_m.group(1)
            exact = [p for p in matching if f"part_{p_num}_" in os.path.basename(p).lower()]
            if exact:
                return exact[0]
    return random.choice(matching)


def _get_spotlight_pool():
    """
    Combines live public episodes from upload_queue/package_*.json (strictly prioritizing Grand Theft Auto VI
    first!), curated flagship episodes, and top-performing videos from analytics, STRICTLY filtering through
    `is_youtube_video_public(vid)` so future-scheduled/private videos are NEVER tweeted early.
    """
    pool = []
    seen_spot_keys = set()

    # 0. Dynamic Live Queue Priority: Grand Theft Auto VI & newest public episodes first!
    qdir = os.path.join(BASE_DIR, "upload_queue")
    if os.path.exists(qdir):
        dyn_pkgs = []
        for qf in os.listdir(qdir):
            if qf.startswith("package_") and qf.endswith(".json"):
                try:
                    pd = json.load(open(os.path.join(qdir, qf)))
                    if not isinstance(pd, dict):
                        continue
                    vid = pd.get("youtube_video_id") or pd.get("video_id")
                    if not vid or pd.get("is_short"):
                        continue
                    gm = pd.get("game_title") or ""
                    pt = int(float(pd.get("part_num") or 1))
                    is_gta = 0 if ("grand theft auto" in gm.lower() or "gta" in gm.lower()) else 1
                    dyn_pkgs.append((is_gta, -pt, vid, gm, pt, pd))
                except Exception:
                    pass
        dyn_pkgs.sort(key=lambda x: (x[0], x[1]))
        for is_gta, _, vid, gm, pt, pd in dyn_pkgs[:16]:
            if not is_youtube_video_public(vid):
                continue
            sub = pd.get("dynamic_subtitle") or ""
            if not sub and ": " in str(pd.get("title", "")):
                sub = str(pd["title"]).split(": ", 1)[1].split(" |")[0].strip()
            tw_txt = ((pd.get("social_posts") or {}).get("twitter") or "").strip()
            if not tw_txt or "youtube.com/@" in tw_txt:
                from social_media_generator import build_dynamic_episode_tweet, _resolve_social_hashtags
                is_mob = "afk" in gm.lower()
                q_spec = "Native Mobile 120FPS" if is_mob else ("1440p 60FPS" if "1440p" in str(pd.get("title", "")).lower() else "4K 60FPS")
                ht = _resolve_social_hashtags(gm, is_mobile=is_mob, has_live_commentary=bool(pd.get("has_live_commentary")))
                tw_txt = build_dynamic_episode_tweet(gm, pt, sub or f"Part {pt}", "", q_spec, f"https://youtu.be/{vid}", ht)
            img_p = pd.get("thumbnail_path")
            if not (img_p and os.path.exists(img_p)):
                img_p = _find_master_thumb_for_video(vid, pd.get("title", ""))
            k_dyn = f"{vid}_angle1"
            if k_dyn not in seen_spot_keys:
                pool.append({
                    "video_id": k_dyn,
                    "raw_video_id": vid,
                    "game": gm,
                    "image_path": img_p,
                    "text": _sanitize_forbidden_terms(tw_txt)[:275],
                    "poll": (pd.get("social_posts") or {}).get("poll"),
                })
                seen_spot_keys.add(k_dyn)

    for item in EVERGREEN_SPOTLIGHTS:
        vid = item["video_id"]
        if not is_youtube_video_public(vid):
            continue
        entry = dict(item)
        cand_imgs = []
        if entry.get("image_path"):
            full_img = os.path.join(BASE_DIR, entry["image_path"])
            if os.path.exists(full_img):
                cand_imgs.append(full_img)
        resolved_master = _find_master_thumb_for_video(vid)
        if resolved_master and os.path.exists(resolved_master):
            cand_imgs.append(resolved_master)
        entry["image_path"] = max(cand_imgs, key=lambda x: os.path.getmtime(x)) if cand_imgs else None
        entry["spot_key"] = f"{vid}_angle1"
        pool.append(entry)
        seen_spot_keys.add(entry["spot_key"])

        # Angle 2: Native MP4 Video Teaser (or Collector Movie Poster) + high-curiosity gamer hook
        game_name = entry.get("game", "Gaming")
        tag = re.sub(r"[^A-Za-z0-9]", "", game_name)[:20] or "Gaming"
        is_mob = "afk journey" in game_name.lower()
        qual = "Native Mobile 120FPS" if is_mob else "4K HDR 60FPS"
        angle2_key = f"{vid}_angle2"
        mp4_clip = _find_short_clip_for_game(game_name, entry.get("text", ""))
        pool.append({
            "video_id": angle2_key,
            "raw_video_id": vid,
            "game": game_name,
            "image_path": mp4_clip or entry["image_path"],
            "text": (
                f"Wait until the final sequence of this {game_name} run in {qual}—the combat pacing doesn't let up for a second 🔥\n\n"
                f"📺 Full Episode: https://youtu.be/{vid}\n\n"
                f"#{tag} #NoCommentary #Playthrough #4KGaming"
            )[:275],
        })
        seen_spot_keys.add(angle2_key)

    report_path = os.path.join(BASE_DIR, "analytics_performance_report.json")
    if os.path.exists(report_path):
        try:
            with open(report_path) as rf:
                rep = json.load(rf)
            candidates = (rep.get("top_videos_by_velocity") or []) + (rep.get("top_videos_by_views") or [])
            for v in candidates:
                vid = v.get("video_id")
                title = v.get("title", "")
                if not vid or v.get("is_short") or "#shorts" in title.lower():
                    continue
                if not is_youtube_video_public(vid):
                    continue
                clean_title = _sanitize_forbidden_terms(title.split("|")[0].strip())
                game_part = clean_title.split(" - ")[0].strip()
                quest_part = clean_title.split(": ", 1)[1].strip() if ": " in clean_title else clean_title
                tag = re.sub(r"[^A-Za-z0-9]", "", game_part)[:20] or "Gaming"
                is_mob = "afk journey" in clean_title.lower()
                qual = "Native Mobile 120FPS" if is_mob else "4K HDR 60FPS"
                img_p = _find_master_thumb_for_video(vid, clean_title)
                mp4_p = _find_short_clip_for_game(game_part, clean_title)

                k1 = f"{vid}_angle1"
                if k1 not in seen_spot_keys:
                    pool.append({
                        "video_id": k1,
                        "raw_video_id": vid,
                        "game": game_part,
                        "image_path": img_p,
                        "text": (
                            f"🎬 {clean_title}\n\n"
                            f"From the opening encounter to the climax of {quest_part}, here is the full uncut {qual} run 🔥\n\n"
                            f"📺 https://youtu.be/{vid}\n\n"
                            f"#{tag} #NoCommentary #Playthrough #Gaming"
                        )[:275]
                    })
                    seen_spot_keys.add(k1)

                k3 = f"{vid}_angle3"
                if k3 not in seen_spot_keys:
                    pool.append({
                        "video_id": k3,
                        "raw_video_id": vid,
                        "game": game_part,
                        "image_path": mp4_p or img_p,
                        "text": (
                            f"That {quest_part} showdown in {game_part} goes all out in {qual} ⚡\n\n"
                            f"What build or strategy did you use on this part?\n\n"
                            f"📺 https://youtu.be/{vid}\n\n"
                            f"#{tag} #NoCommentary #Gaming"
                        )[:275]
                    })
                    seen_spot_keys.add(k3)
        except Exception:
            pass
    return pool


def _load_ledger():
    today = datetime.now().strftime("%Y-%m-%d")
    default = {
        "daily_counts": {},
        "liked_tweets": [],
        "replied_tweets": [],
        "reposted_tweets": [],
        "followed_users": [],
        "posted_spotlights": [],
        "posted_polls": [],
        "posted_news_headlines": [],
        "history": [],
    }
    if os.path.exists(LEDGER_FILE):
        try:
            with open(LEDGER_FILE) as f:
                data = json.load(f)
            for k, v in default.items():
                data.setdefault(k, v)
            day_obj = data["daily_counts"].setdefault(
                today, {"likes": 0, "follows": 0, "replies": 0, "reposts": 0, "spotlight_tweets": 0}
            )
            day_obj.setdefault("reposts", 0)
            return data
        except Exception:
            pass
    default["daily_counts"][today] = {"likes": 0, "follows": 0, "replies": 0, "reposts": 0, "spotlight_tweets": 0}
    return default


def _save_ledger(ledger):
    with open(LEDGER_FILE, "w") as f:
        json.dump(ledger, f, indent=2)


def _sanitize_forbidden_terms(text):
    """Strictly enforces 0% forbidden terms (walkthrough, walk-through, walkthru)."""
    cleaned = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "playthrough", text)
    cleaned = re.sub(r"(?i)\bwalkthrus?\b", "playthrough", cleaned)
    return cleaned.strip()


def _generate_authentic_gamer_reply(tweet_text, author_username="", ledger=None):
    """
    Dynamically crafts an informal, authentic human-gamer comment (<= 115 chars) that:
    - Strictly aborts (`None`) if the tweet has any connection to politics, gender differences,
      relationships, culture-war/DEI/woke debates, creator beef, negativity, or messy drama.
    - Protects the brand (`@DaSilentArchive` / The Silent Game Archive): NEVER slanders itself,
      never makes self-deprecating jokes about being bad at games, and never joins arguments.
    - Handles BOTH gameplay clips AND breaking gaming news / DLC announcements / studio reveals
      (e.g. Crimson Desert DLC, Bethesda Elder Scrolls announcements, Rockstar GTA VI drops, showcases).
    - Sounds like an actual gamer/creator typing a quick positive reaction on their phone.
    - Never paraphrases or summarizes the original tweet back to the author.
    - Never repeats the full formal game title back to them (they already know what game they posted).
    - Reads recent comments from `logs/twitter_growth_ledger.json` so it never repeats opening words or structures.
    - Strips formal trailing periods on single-line casual replies and bans all AI/essay vocabulary.
    """
    if not is_strictly_pure_gaming_post(tweet_text, require_gaming_signal=False):
        return None

    ai_buzzwords = (
        "iconic", "psychological tension", "testament", "masterclass", "palpable", "undeniably",
        "truly shines", "atmosphere breathe", "visual direction", "elevates", "captivating",
        "symphony", "unparalleled", "breathtaking", "seamlessly", "delve", "tapestry",
        "remains a", "remains an", "showcase of", "pacing in this section", "my channel",
        "our channel", "youtube", "subscribe", "check out my", "my video", "silent game archive",
        "crucial plot point", "swift player death", "challenge design", "nothing like a",
        "nothing quite like", "classic design", "spot on", "hits different", "never gets old",
        "had no business", "such a great moment", "looking forward to", "fascinating",
        "play the victim", "thesis", "gender", "politics", "political", "woke",
        "headphones", "rollercoaster", "toss a coin", "speedrunner energy", "in the best way",
        # Anti-self-slander & anti-negativity filter
        "i suck", "im terrible", "i'm terrible", "skill issue on my part", "my bad aim",
        "my hitbox", "i always choke", "i died 50 times", "trash game", "dead game", "slop",
    )

    recent_comments = []
    recent_openers = []
    try:
        if ledger is None:
            ledger = _load_ledger()
        for h in reversed(ledger.get("history", [])):
            txt = h.get("text")
            if txt and txt not in recent_comments:
                recent_comments.append(txt)
                first_w = re.sub(r"[^a-zA-Z]", "", txt.split()[0]).lower() if txt.split() else ""
                if first_w:
                    recent_openers.append(first_w)
            if len(recent_comments) >= 8:
                break
    except Exception:
        pass

    keys_to_try = list(dict.fromkeys([k for k in (_load_env_var("GEMINI_API_KEY"), _load_env_var("GOOGLE_API_KEY")) if k]))
    if is_x_credits_depleted(write_only=True):
        return None
    for api_key in keys_to_try:
        try:
            from google import genai
            from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
            client = genai.Client(api_key=api_key, http_options={"timeout": 15000})
            prompt = (
                "You are an experienced, positive gaming creator scrolling X/Twitter. Write a quick, casual 1-line reply to this video game post (which may be a gameplay clip OR a breaking gaming news announcement / DLC reveal / trailer drop):\n"
                f"\"{tweet_text}\"\n\n"
                "CRITICAL BRAND PROTECTION, SCOPE & ANTI-ROBOTIC RULES:\n"
                "0. STRICT PURE-GAMING & ZERO-DRAMA GATE: If the post above is about politics, elections, geopolitics, gender differences, "
                "men vs women, dating/relationships, culture-war/woke/DEI drama, streamer/creator beef, accusations, lawsuits, layoffs, "
                "rage-bait, trashing a game/developer, or any messy situation, output ONLY the exact word SKIP and nothing else.\n"
                "1. ZERO SELF-SLANDER: NEVER put yourself down, never joke that you are bad at the game, never say you got folded/wrecked/choked, "
                "and never slander your own skill or channel. Keep the vibe knowledgeable, hyped, supportive of fellow creators/streamers, and sharp.\n"
                "2. NEVER summarize or paraphrase their tweet back to them.\n"
                "3. NEVER repeat the full formal name of the game in your reply (they already know what game they're posting about!).\n"
                "4. NEVER use stiff/textbook/essay phrases like 'crucial plot point', 'swift player death', 'classic challenge design', "
                "'Nothing like a...', 'psychological tension', 'iconic', 'masterclass', 'testament', 'hits different', 'never gets old'.\n"
                "5. If it's a BREAKING GAMING NEWS / DLC / STUDIO REVEAL / TRAILER post (e.g. GTA 6, Elder Scrolls, Crimson Desert DLC, Witcher 4, showcase reveal), "
                "react like a hyped gamer to a specific detail of the announcement/trailer/mechanic (6 to 15 words max). "
                "If it's a GAMEPLAY CLIP, react to the boss, weapon, build, movement, or visuals (6 to 15 words max). "
                "Casual lowercase or normal casing is fine, no trailing period at the end, zero semicolons (;), zero em-dashes (—), zero hashtags, zero self-promotion.\n"
                "6. Contrast examples of what NOT to write vs what TO write:\n"
                "   - BAD (Robotic AI): 'Nothing like a crucial plot point being interrupted by a swift player death in Split Fiction; classic challenge design right there.'\n"
                "   - GOOD (Real Gamer - Clip): 'co-op timing in that section gets chaotic so fast lol'\n"
                "   - GOOD (Real Gamer - News/DLC): 'if the open-world physics hold up at 60fps on launch day one is gonna be wild'\n"
                "   - GOOD (Real Gamer - Reveal): 'waiting years for an official title drop and that map scale already looks massive'\n"
                f"7. DO NOT start with any of these recent first words: {recent_openers[:6]}.\n"
                "8. NEVER use the word 'walkthrough'.\n"
                "Output ONLY the raw reply text (or SKIP)."
            )
            budget_stop = False
            for _m in ("gemini-3.5-flash-lite", "gemini-2.5-flash"):
                try:
                    res = guarded_generate_content(
                        client,
                        model=_m,
                        contents=prompt,
                        task="twitter_daemon",
                        thinking_budget=0,
                        max_output_tokens=180,
                    )
                    if res and res.text:
                        reply = (res.text or "").strip().strip('"\'')
                        if reply.upper().startswith("SKIP"):
                            return None
                        reply = re.sub(r"https?://\S+", "", reply).strip()
                        reply = re.sub(r"#\S+", "", reply).strip()
                        reply = reply.replace("—", " ").replace(";", ",")
                        reply = _sanitize_forbidden_terms(reply)
                        if reply.endswith(".") and not reply.endswith(".."):
                            reply = reply[:-1].strip()
                        if not is_strictly_pure_gaming_post(reply, require_gaming_signal=False):
                            continue
                        if any(bw in reply.lower() for bw in ai_buzzwords):
                            continue
                        first_word = re.sub(r"[^a-zA-Z]", "", reply.split()[0]).lower() if reply.split() else ""
                        if first_word and first_word in recent_openers[:3]:
                            continue
                        if 12 <= len(reply) <= 125:
                            return reply
                except GeminiBudgetExceeded:
                    budget_stop = True
                    break
                except Exception:
                    continue
            if budget_stop:
                break
        except Exception:
            continue

    low = tweet_text.lower()
    if "crimson desert" in low or "pearl abyss" in low or "pywel" in low:
        return random.choice([
            "the particle physics and melee weight in Pywel look unreal at 60fps",
            "if the new boss encounters keep that parry tempo day one is gonna be crazy",
            "that grapple-into-sword combo flow looks so clean in motion",
        ])
    elif "elder scrolls" in low or "tes vi" in low or "bethesda" in low or "skyrim" in low:
        return random.choice([
            "been waiting years for an official update on the new province, map scale is gonna be huge",
            "first thing everyone is doing day one is ignoring the main quest for 80 hours lol",
            "if the guild questlines go as deep as Oblivion we are in for something special",
        ])
    elif "gta" in low or "grand theft auto" in low or "rockstar" in low or "vice city" in low:
        return random.choice([
            "the lighting and crowd density in Vice City at night already look a generation ahead",
            "first drive down Ocean Drive with the radio cranked is gonna be a moment",
            "the vehicle physics and reflections in that shot look insanely detailed",
        ])
    elif "afk journey" in low:
        return random.choice([
            "moving one tank a single tile in late stages literally changes the whole clear",
            "what formation are you running here? high deficit stages reward clean positioning",
            "getting the ult timing synced up on these stages is so satisfying",
        ])
    elif "witcher" in low or "geralt" in low:
        return random.choice([
            "the Velen side quests honestly have better writing than most full games",
            "Death March makes the early contracts feel like actual prep, what build are you running?",
            "still wild how good Skellige looks when a storm rolls in",
        ])
    elif "cyberpunk" in low or "night city" in low:
        return random.choice([
            "once you unlock air dash + Sandevistan the combat flow feels unreal",
            "driving through Japantown at night with the HUD turned off looks incredible",
        ])
    elif "poppy" in low or "huggy" in low:
        return random.choice([
            "that vent chase in ch 1 still has the best pacing in the series",
            "the sound design when the factory goes dead quiet right before he appears is so clean",
        ])
    elif "takes two" in low or "split fiction" in low:
        return random.choice([
            "the co-op boss mechanics in this chapter are so well designed",
            "that Vacuum boss in chapter 1 sets the tone for co-op right away",
        ])
    elif "call of duty" in low or "modern warfare" in low or "mw4" in low:
        return random.choice([
            "the audio design on the suppressed rifles in this campaign is so crisp",
            "what attachments are you running on that loadout? recoil looks super clean",
        ])
    return None


def comment_or_quote_tweet(access_token, target_tweet_id, comment_text, allow_quote_fallback=False):
    """
    Engages with another gamer's tweet by:
    1. Attempting a direct reply (`reply.in_reply_to_tweet_id`) first (succeeds on @mentions & open threads).
    2. By default (`allow_quote_fallback=False`), NEVER posts random-user Quote-Comments onto the main
       @DaSilentArchive profile timeline so the brand feed stays 100% clean and curated.
    """
    comment_text = _sanitize_forbidden_terms(comment_text)[:220]
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    # 1. Try direct reply first
    resp = requests.post(
        "https://api.x.com/2/tweets",
        headers=headers,
        json={
            "text": comment_text,
            "reply": {"in_reply_to_tweet_id": str(target_tweet_id)},
        },
        timeout=15,
    )
    if resp.status_code in (200, 201):
        tid = (resp.json().get("data") or {}).get("id")
        print(f"💬 [X DIRECT REPLY] Replied to {target_tweet_id} -> Tweet ID {tid}: {comment_text}")
        return {"id": tid, "mode": "reply", "text": comment_text}

    # 2. Quote-Comment fallback (NO automatic native retweet on regular user posts)
    if allow_quote_fallback:
        quote_payload_text = f"{comment_text}\n\nhttps://x.com/i/status/{target_tweet_id}"
        r_quote = requests.post(
            "https://api.x.com/2/tweets",
            headers=headers,
            json={"text": quote_payload_text},
            timeout=15,
        )
        if r_quote.status_code in (200, 201):
            tid = (r_quote.json().get("data") or {}).get("id")
            print(f"💬 [X QUOTE COMMENT] Quoted {target_tweet_id} -> Tweet ID {tid}: {comment_text}")
            return {"id": tid, "mode": "quote_comment", "text": comment_text}
        else:
            print(f"[X COMMENT/QUOTE NOTE] HTTP {r_quote.status_code}: {r_quote.text[:200]}")
    else:
        print(f"[X REPLY NOTE] HTTP {resp.status_code}: {resp.text[:200]}")

    return None


def repost_tweet(access_token, tweet_id):
    """
    Performs a clean native Repost (Retweet) without commentary — reserved strictly for
    major gaming company announcements, official studio trailers, patch notes, and big industry news.
    """
    resp = requests.post(
        f"https://api.x.com/2/users/{MY_USER_ID}/retweets",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"tweet_id": str(tweet_id)},
        timeout=15,
    )
    if resp.status_code in (200, 201):
        print(f"🔁 [X OFFICIAL NEWS REPOST] Reposted major gaming announcement {tweet_id}")
        return True
    else:
        print(f"[X REPOST NOTE] HTTP {resp.status_code}: {resp.text[:200]}")
        return False


def like_tweet(access_token, tweet_id):
    """Likes a target tweet on behalf of @NewbyGamerz (can be used standalone without commenting or reposting)."""
    resp = requests.post(
        f"https://api.x.com/2/users/{MY_USER_ID}/likes",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"tweet_id": str(tweet_id)},
        timeout=15,
    )
    if resp.status_code in (200, 201):
        print(f"❤️ [X AUTO-LIKE] Liked tweet {tweet_id}")
        return True
    else:
        print(f"[X LIKE NOTE] HTTP {resp.status_code}: {resp.text[:200]}")
        return False


def follow_user(access_token, target_user_id):
    """Follows a target gaming creator/player on behalf of @NewbyGamerz."""
    resp = requests.post(
        f"https://api.x.com/2/users/{MY_USER_ID}/following",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"target_user_id": str(target_user_id)},
        timeout=15,
    )
    if resp.status_code in (200, 201):
        print(f"➕ [X AUTO-FOLLOW] Followed user {target_user_id}")
        return True
    else:
        print(f"[X FOLLOW NOTE] HTTP {resp.status_code}: {resp.text[:200]}")
        return False


def publish_community_poll_tweet(access_token, poll_entry):
    """Publishes a standalone zero-link interactive 4-option gaming poll to boost 'For You' feed reach."""
    text = _sanitize_forbidden_terms(poll_entry["text"])
    opts = poll_entry.get("poll", {}).get("options", [])[:4]
    resp = requests.post(
        "https://api.x.com/2/tweets",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={
            "text": text[:260],
            "poll": {
                "options": [o[:25] for o in opts],
                "duration_minutes": 2880,
            },
        },
        timeout=15,
    )
    if resp.status_code in (200, 201):
        tid = (resp.json().get("data") or {}).get("id")
        print(f"📊 [X COMMUNITY POLL] Published standalone gamer poll -> Tweet ID {tid}: {text}")
        return tid
    return None


def run_x_engagement_cycle(post_spotlight_if_due=False, max_likes=2, max_follows=1, max_replies=1, max_reposts=1):
    """
    Executes one autonomous v5.0 X growth & engagement cycle (paced across all 16 waking hours, 7 AM - 11 PM):
    - Publishes up to 4 daily Spotlight / Interactive Poll tweets.
    - Strictly filters out all political, geopolitical, gender-difference, relationship, and culture-war posts.
    - Likes up to `max_likes` pure gaming posts per cycle WITHOUT needing to comment on them (up to 64/day all day).
    - Reposts (`POST /retweets`) up to `max_reposts` major announcements/trailers/updates from official gaming companies/studios (up to 6/day).
    - Selectively comments on at most `max_replies` pure-gameplay post when appropriate (up to 10/day).
    """
    if not is_x_auto_post_enabled():
        return {"status": "paused_by_config"}
    if is_x_credits_depleted(write_only=True):
        return {"status": "credits_depleted_backoff"}

    access_token = get_valid_oauth2_access_token()
    if not access_token:
        print("[X GROWTH DAEMON] No valid OAuth 2.0 access token found.")
        return {"status": "no_token"}

    ledger = _load_ledger()
    today = datetime.now().strftime("%Y-%m-%d")
    counts = ledger["daily_counts"][today]

    summary = {"liked": [], "followed": [], "replied": [], "reposted": [], "spotlight_posted": False}

    # 1. Multi-Slot Daily Tweeting (Up to 4/day: 3D Master Visual Spotlights + Standalone Gamer Polls + Breaking Gaming News Reactions)
    if post_spotlight_if_due and counts.get("spotlight_tweets", 0) < DAILY_LIMITS["spotlight_tweets"]:
        current_slot = counts.get("spotlight_tweets", 0)
        if current_slot == 1:
            chosen_poll = _generate_dynamic_community_poll(ledger)
            poll_tid = publish_community_poll_tweet(access_token, chosen_poll)
            if poll_tid:
                counts["spotlight_tweets"] = current_slot + 1
                ledger.setdefault("posted_polls", []).append(chosen_poll["id"])
                summary["spotlight_posted"] = f"POLL:{chosen_poll['id']}:{poll_tid}"
                ledger["history"].append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "action": "community_poll_tweet",
                    "poll_id": chosen_poll["id"],
                    "tweet_id": poll_tid,
                })
                _save_ledger(ledger)
        elif current_slot == 2:
            news_tweet = _generate_breaking_news_reaction_tweet(ledger)
            if news_tweet:
                pub_res = publish_tweet(news_tweet["text"], image_path=None, poll_data=None)
                if pub_res and pub_res != "DUPLICATE":
                    counts["spotlight_tweets"] = current_slot + 1
                    ledger.setdefault("posted_news_headlines", []).append(news_tweet["news_key"])
                    summary["spotlight_posted"] = f"NEWS:{news_tweet['news_key']}"
                    ledger["history"].append({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "action": "breaking_news_reaction_tweet",
                        "news_key": news_tweet["news_key"],
                        "headline": news_tweet["headline"],
                        "text": news_tweet["text"],
                    })
                    _save_ledger(ledger)
                elif pub_res == "DUPLICATE":
                    ledger.setdefault("posted_news_headlines", []).append(news_tweet["news_key"])
                    _save_ledger(ledger)
            if not summary.get("spotlight_posted"):
                spotlight_pool = _get_spotlight_pool()
                unposted = [s for s in spotlight_pool if s["video_id"] not in ledger["posted_spotlights"]] or spotlight_pool
                for chosen in unposted[:2]:
                    clean_text = _sanitize_forbidden_terms(chosen["text"])
                    pub_res = publish_tweet(clean_text, image_path=chosen.get("image_path"), poll_data=chosen.get("poll"))
                    if pub_res and pub_res != "DUPLICATE":
                        counts["spotlight_tweets"] = current_slot + 1
                        ledger["posted_spotlights"].append(chosen["video_id"])
                        summary["spotlight_posted"] = chosen["video_id"]
                        _save_ledger(ledger)
                        break
        else:
            spotlight_pool = _get_spotlight_pool()
            unposted = [s for s in spotlight_pool if s["video_id"] not in ledger["posted_spotlights"]]
            if not unposted:
                ledger["posted_spotlights"] = []
                unposted = spotlight_pool
            for chosen in unposted[:3]:
                clean_text = _sanitize_forbidden_terms(chosen["text"])
                img_path = chosen.get("image_path")
                poll_obj = chosen.get("poll")
                pub_res = publish_tweet(clean_text, image_path=img_path, poll_data=poll_obj)
                if pub_res == "DUPLICATE":
                    ledger["posted_spotlights"].append(chosen["video_id"])
                    _save_ledger(ledger)
                    continue
                if pub_res:
                    counts["spotlight_tweets"] = current_slot + 1
                    ledger["posted_spotlights"].append(chosen["video_id"])
                    summary["spotlight_posted"] = chosen["video_id"]
                    ledger["history"].append({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "action": "spotlight_tweet_3d_master",
                        "video_id": chosen["video_id"],
                        "image_attached": bool(img_path),
                    })
                    _save_ledger(ledger)
                    break
                if is_x_credits_depleted():
                    return {"status": "credits_depleted_backoff", **summary}
                break

    # 2. Run community likes/follows/reposts/comments during active waking & evening gaming hours (7:00 AM - 11:59 PM)
    local_hr = datetime.now().hour
    if not (7 <= local_hr <= 23):
        return summary

    # 3. Check remaining daily engagement budgets
    rem_likes = max(0, min(max_likes, DAILY_LIMITS["likes"] - counts.get("likes", 0)))
    rem_follows = max(0, min(max_follows, DAILY_LIMITS["follows"] - counts.get("follows", 0)))
    rem_replies = max(0, min(max_replies, DAILY_LIMITS["replies"] - counts.get("replies", 0)))
    rem_reposts = max(0, min(max_reposts, DAILY_LIMITS["reposts"] - counts.get("reposts", 0)))

    if rem_likes == 0 and rem_follows == 0 and rem_replies == 0 and rem_reposts == 0:
        print(f"ℹ️ [X GROWTH DAEMON] Daily engagement targets already completed for {today}: {counts}")
        return summary

    now_ep = int(time.time())

    # If read-endpoints recently returned 402, skip mention/search reads cleanly while still allowing Spotlight/Poll writes above!
    if is_x_credits_depleted(write_only=False):
        summary["read_status"] = "read_credits_depleted_backoff"
        return summary

    # 4. Check incoming @DaSilentArchive mentions at most once every 2 hours (protects X API v2 read credits)
    if now_ep - int(ledger.get("last_mention_check_epoch", 0) or 0) >= 7200:
        try:
            incoming_Map = {}
            r_men_ep = requests.get(
                f"https://api.x.com/2/users/{MY_USER_ID}/mentions",
                headers={"Authorization": f"Bearer {access_token}"},
                params={
                    "max_results": 10,
                    "tweet.fields": "author_id,created_at,text,conversation_id,in_reply_to_user_id",
                },
                timeout=15,
            )
            if r_men_ep.status_code == 402:
                mark_x_credits_depleted(21600, endpoint_type="read")
                return {"status": "read_credits_depleted_backoff", **summary}
            if r_men_ep.status_code == 200:
                ledger["last_mention_check_epoch"] = now_ep
                for item in r_men_ep.json().get("data", []):
                    incoming_Map[str(item.get("id", ""))] = item

            conv_counts = ledger.setdefault("conversation_reply_counts", {})
            short_closers = {"thanks", "thank you", "ty", "tysm", "appreciate it", "lol", "lmao", "facts", "true", "fr", "real", "nice", "gg", "ggs"}

            for m_id, m_tw in incoming_Map.items():
                if not m_id:
                    continue
                m_aid = str(m_tw.get("author_id", ""))
                m_txt = m_tw.get("text", "")
                conv_id = str(m_tw.get("conversation_id") or m_id)
                if not m_aid or m_aid == MY_USER_ID:
                    continue
                if not is_strictly_pure_gaming_post(m_txt, require_gaming_signal=False):
                    continue

                if m_id not in ledger["liked_tweets"] and rem_likes > 0:
                    if like_tweet(access_token, m_id):
                        ledger["liked_tweets"].append(m_id)
                        counts["likes"] = counts.get("likes", 0) + 1
                        rem_likes -= 1
                        summary["liked"].append(m_id)

                if m_aid not in ledger["followed_users"] and rem_follows > 0:
                    if follow_user(access_token, m_aid):
                        ledger["followed_users"].append(m_aid)
                        counts["follows"] = counts.get("follows", 0) + 1
                        rem_follows -= 1
                        summary["followed"].append(m_aid)

                if m_id in ledger["replied_tweets"] or rem_replies <= 0:
                    continue
                if conv_counts.get(conv_id, 0) >= 2:
                    ledger["replied_tweets"].append(m_id)
                    continue

                stripped_txt = re.sub(r"@\w+", "", m_txt).strip().lower().rstrip("!?. ")
                is_short_closer = (len(stripped_txt) < 18 and "?" not in m_txt) or (stripped_txt in short_closers)
                if is_short_closer:
                    ledger["replied_tweets"].append(m_id)
                    continue

                reply_body = _generate_authentic_gamer_reply(m_txt, ledger=ledger)
                if reply_body:
                    res_c = comment_or_quote_tweet(access_token, m_id, reply_body, allow_quote_fallback=False)
                    if res_c:
                        ledger["replied_tweets"].append(m_id)
                        conv_counts[conv_id] = conv_counts.get(conv_id, 0) + 1
                        counts["replies"] = counts.get("replies", 0) + 1
                        rem_replies -= 1
                        summary["replied"].append({"target": m_id, **res_c})
                        ledger["history"].append({
                            "ts": datetime.now(timezone.utc).isoformat(),
                            "action": f"incoming_reply_{res_c['mode']}",
                            "target_tweet_id": m_id,
                            "conversation_id": conv_id,
                            "tweet_id": res_c["id"],
                            "text": res_c["text"],
                        })
            _save_ledger(ledger)
        except Exception as me:
            print(f"[X MENTION/REPLY CHECK NOTE] {me}")

    # Rate-limit outbound search to at most once every 60 minutes to preserve X API v2 pay-per-use read credits
    if now_ep - int(ledger.get("last_search_epoch", 0) or 0) < 3600:
        return summary

    # 5. Official Gaming Company / Studio News Reposts, Likes & Early Replies (high-visibility engagement on major industry announcements)
    if (rem_reposts > 0 or rem_replies > 0) and random.random() < 0.70:
        news_query = random.choice(OFFICIAL_GAMING_NEWS_QUERIES)
        try:
            r_news = requests.get(
                "https://api.x.com/2/tweets/search/recent",
                headers={"Authorization": f"Bearer {access_token}"},
                params={
                    "query": news_query,
                    "max_results": 10,
                    "tweet.fields": "author_id,created_at,public_metrics,lang,reply_settings",
                },
                timeout=15,
            )
            if r_news.status_code == 402:
                mark_x_credits_depleted(21600, endpoint_type="read")
                return {"status": "read_credits_depleted_backoff", **summary}
            if r_news.status_code == 200:
                news_tweets = r_news.json().get("data", [])
                news_tweets.sort(
                    key=lambda x: (x.get("public_metrics", {}).get("like_count", 0) + x.get("public_metrics", {}).get("retweet_count", 0)),
                    reverse=True,
                )
                for ntw in news_tweets:
                    ntid = str(ntw.get("id", ""))
                    ntxt = ntw.get("text", "")
                    likes_cnt = ntw.get("public_metrics", {}).get("like_count", 0)
                    reply_settings = ntw.get("reply_settings", "everyone")
                    if not ntid or (ntid in ledger["reposted_tweets"] and ntid in ledger["replied_tweets"]):
                        continue
                    if likes_cnt < 10 or not is_strictly_pure_gaming_post(ntxt, require_gaming_signal=True):
                        continue
                    acted_on_news = False
                    if rem_reposts > 0 and ntid not in ledger["reposted_tweets"]:
                        if repost_tweet(access_token, ntid):
                            ledger["reposted_tweets"].append(ntid)
                            counts["reposts"] = counts.get("reposts", 0) + 1
                            rem_reposts -= 1
                            summary["reposted"].append(ntid)
                            ledger["history"].append({"ts": datetime.now(timezone.utc).isoformat(), "action": "official_news_repost", "tweet_id": ntid})
                            acted_on_news = True
                    if ntid not in ledger["liked_tweets"] and rem_likes > 0:
                        if like_tweet(access_token, ntid):
                            ledger["liked_tweets"].append(ntid)
                            counts["likes"] = counts.get("likes", 0) + 1
                            rem_likes -= 1
                            summary["liked"].append(ntid)
                            acted_on_news = True
                    if rem_replies > 0 and ntid not in ledger["replied_tweets"] and reply_settings in ("everyone", None, ""):
                        news_reply = _generate_authentic_gamer_reply(ntxt, ledger=ledger)
                        if news_reply:
                            res_nr = comment_or_quote_tweet(access_token, ntid, news_reply, allow_quote_fallback=False)
                            if res_nr:
                                ledger["replied_tweets"].append(ntid)
                                counts["replies"] = counts.get("replies", 0) + 1
                                rem_replies -= 1
                                summary["replied"].append({"target": ntid, **res_nr})
                                ledger["history"].append({
                                    "ts": datetime.now(timezone.utc).isoformat(),
                                    "action": f"official_news_reply_{res_nr['mode']}",
                                    "target_tweet_id": ntid,
                                    "tweet_id": res_nr["id"],
                                    "text": res_nr["text"],
                                })
                                acted_on_news = True
                    if acted_on_news:
                        _save_ledger(ledger)
                        break
        except Exception as ne:
            print(f"[X OFFICIAL NEWS CHECK NOTE] {ne}")

    # 6. Search recent high-signal pure gaming posts across our channel franchises (max_results=10 to conserve read credits)
    query = random.choice(_build_dynamic_search_queries())
    try:
        resp = requests.get(
            "https://api.x.com/2/tweets/search/recent",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "query": query,
                "max_results": 10,
                "tweet.fields": "author_id,created_at,public_metrics,lang,reply_settings",
            },
            timeout=15,
        )
        if resp.status_code == 402:
            mark_x_credits_depleted(21600, endpoint_type="read")
            return {"status": "read_credits_depleted_backoff", **summary}
        if resp.status_code != 200:
            print(f"[X SEARCH NOTE] HTTP {resp.status_code}: {resp.text[:200]}")
            _save_ledger(ledger)
            return summary
        ledger["last_search_epoch"] = now_ep
        tweets = resp.json().get("data", [])
    except Exception as e:
        print(f"[X SEARCH ERROR] {e}")
        _save_ledger(ledger)
        return summary

    # Strictly filter out politics, gender debates, culture wars, messy drama, and non-gaming posts
    raw_candidates = []
    for tw in tweets:
        tid = str(tw.get("id", ""))
        aid = str(tw.get("author_id", ""))
        txt = tw.get("text", "")
        if not tid or not aid or aid == MY_USER_ID:
            continue
        if tid in ledger["liked_tweets"] or tid in ledger["replied_tweets"]:
            continue
        if len(txt) < 25:
            continue
        if not is_strictly_pure_gaming_post(txt, require_gaming_signal=True):
            continue
        raw_candidates.append(tw)

    # Blend all account sizes: interleave established/high-engagement posts with small/emerging creators, Twitchers & YouTubers
    big_creators = [
        x for x in raw_candidates
        if (x.get("public_metrics", {}).get("like_count", 0) + x.get("public_metrics", {}).get("reply_count", 0)) >= 20
    ]
    small_and_mid_creators = [
        x for x in raw_candidates
        if (x.get("public_metrics", {}).get("like_count", 0) + x.get("public_metrics", {}).get("reply_count", 0)) < 20
    ]
    big_creators.sort(
        key=lambda x: (x.get("public_metrics", {}).get("like_count", 0) + x.get("public_metrics", {}).get("reply_count", 0)),
        reverse=True,
    )
    random.shuffle(small_and_mid_creators)

    candidates = []
    max_len = max(len(big_creators), len(small_and_mid_creators))
    for idx in range(max_len):
        if idx < len(big_creators):
            candidates.append(big_creators[idx])
        if idx < len(small_and_mid_creators):
            candidates.append(small_and_mid_creators[idx])

    # Space out comments across the day (~35% chance per 30m cycle) so most interactions are standalone Likes!
    allow_comment_this_cycle = (rem_replies > 0) and (random.random() < 0.38)

    for tw in candidates:
        tid = str(tw["id"])
        aid = str(tw["author_id"])
        txt = tw.get("text", "")

        # A. Standalone Like on pure gaming post (does NOT require commenting or reposting!)
        if rem_likes > 0 and tid not in ledger["liked_tweets"]:
            if like_tweet(access_token, tid):
                ledger["liked_tweets"].append(tid)
                counts["likes"] = counts.get("likes", 0) + 1
                rem_likes -= 1
                summary["liked"].append(tid)
                ledger["history"].append({"ts": datetime.now(timezone.utc).isoformat(), "action": "like", "tweet_id": tid})
                time.sleep(1.2)

        # B. Follow active gamer/creator
        if rem_follows > 0 and aid not in ledger["followed_users"]:
            if follow_user(access_token, aid):
                ledger["followed_users"].append(aid)
                counts["follows"] = counts.get("follows", 0) + 1
                rem_follows -= 1
                summary["followed"].append(aid)
                ledger["history"].append({"ts": datetime.now(timezone.utc).isoformat(), "action": "follow", "user_id": aid})
                time.sleep(1.2)

        # C. Selective Comment on pure-gameplay post (only when `allow_comment_this_cycle` is True, never auto-retweets or quote-tweets onto main feed)
        if allow_comment_this_cycle and rem_replies > 0 and tid not in ledger["replied_tweets"]:
            comment_body = _generate_authentic_gamer_reply(txt, ledger=ledger)
            if comment_body:
                res_c = comment_or_quote_tweet(access_token, tid, comment_body, allow_quote_fallback=False)
                if res_c:
                    ledger["replied_tweets"].append(tid)
                    counts["replies"] = counts.get("replies", 0) + 1
                    rem_replies -= 1
                    allow_comment_this_cycle = False
                    summary["replied"].append({"target": tid, **res_c})
                    ledger["history"].append({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "action": f"community_{res_c['mode']}",
                        "target_tweet_id": tid,
                        "tweet_id": res_c["id"],
                        "text": res_c["text"],
                    })
                    time.sleep(1.5)

        if rem_likes == 0 and rem_follows == 0 and not allow_comment_this_cycle:
            break

    _save_ledger(ledger)
    return summary


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Autonomous X Growth & Engagement Daemon v5.0")
    parser.add_argument("--spotlight", action="store_true", help="Also post next due 3D Master Spotlight or Gamer Poll")
    parser.add_argument("--likes", type=int, default=2, help="Max standalone likes this cycle")
    parser.add_argument("--follows", type=int, default=1, help="Max follows this cycle")
    parser.add_argument("--replies", type=int, default=1, help="Max outbound comments this cycle")
    parser.add_argument("--reposts", type=int, default=1, help="Max official gaming news reposts this cycle")
    args = parser.parse_args()
    res = run_x_engagement_cycle(
        post_spotlight_if_due=args.spotlight,
        max_likes=args.likes,
        max_follows=args.follows,
        max_replies=args.replies,
        max_reposts=args.reposts,
    )
    print(json.dumps(res, indent=2))
