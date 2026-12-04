#!/usr/bin/env python3
"""
The Silent Game Archive — Multi-Tier YouTube SEO Tag & Hashtag Engine
=====================================================================
Packs every Long-Form Episode and Vertical Short to 450-475 / 500 characters
(~20 to 28 high-intent search & recommendation tags) across 4 tiers:
  1. Exact Quest / Boss / Moment Long-Tail (Full title + Shorthand + Standalone)
  2. Franchise Shorthands, Characters, Lore & Mode Entities
  3. High-CTR Technical & Format Modifiers (4K 60FPS, 120FPS, No Commentary, Playthrough, Shorts)
  4. Genre Discovery & Channel Co-Watch Cluster ("The Silent Game Archive")

Strictly enforces 0% forbidden terms ('walkthrough', 'walk-through', 'walkthru').
"""

import re

SERIES_SEO_BANK = {
    "the witcher 3": {
        "short_names": ["Witcher 3", "The Witcher 3", "The Witcher 3 Wild Hunt"],
        "entities": [
            "Geralt of Rivia",
            "Witcher 3 Next Gen",
            "The Witcher 3 Remastered",
            "Witcher 3 Combat",
            "Witcher 3 Boss Fight",
            "Witcher 3 Ray Tracing",
            "Witcher 3 Ultra Settings",
            "Ciri",
            "Yennefer",
            "Wild Hunt",
            "CD Projekt Red",
        ],
        "genres": ["Action RPG", "Open World RPG", "Dark Fantasy RPG", "Story Rich Gameplay"],
        "hashtags": ["#TheWitcher3", "#Witcher3", "#Witcher3NextGen", "#GeraltOfRivia", "#ActionRPG"],
    },
    "afk journey": {
        "short_names": ["AFK Journey"],
        "entities": [
            "AFK Journey Boss Fight",
            "Dream Realm AFK Journey",
            "Supreme Arena AFK Journey",
            "Phantimal Apex AFK Journey",
            "AFK Journey Best Team",
            "AFK Journey Tier List",
            "AFK Journey Guide",
            "AFK Journey F2P",
            "Esperia",
            "Lilith Games",
            "AFK Journey All Heroes",
            "AFK Journey Meta",
        ],
        "genres": ["Mobile RPG", "Gacha RPG", "Strategy RPG", "Idle RPG", "Mobile Gaming"],
        "hashtags": ["#AFKJourney", "#MobileGaming", "#120FPS", "#GachaRPG", "#StrategyRPG"],
    },
    "call of duty: modern warfare 4 dmz": {
        "short_names": ["MW4 DMZ", "Call of Duty DMZ", "Modern Warfare 4 DMZ", "CoD MW4"],
        "entities": [
            "Call of Duty: Modern Warfare 4",
            "DMZ Extraction",
            "DMZ Solo Exfil",
            "Hajin City DMZ",
            "MW4 DMZ Missions",
            "DMZ Stronghold Raid",
            "MW4 Tactical Gameplay",
            "Call of Duty No Commentary",
            "DMZ High Threat Zone",
            "Extraction Shooter Gameplay",
        ],
        "genres": ["Extraction Shooter", "Tactical FPS", "First Person Shooter", "Military Shooter"],
        "hashtags": ["#CallOfDuty", "#MW4", "#DMZ", "#ModernWarfare4", "#FPSGaming"],
    },
    "call of duty: modern warfare 4 multiplayer": {
        "short_names": ["MW4 Multiplayer", "Call of Duty MW4", "Modern Warfare 4", "CoD MW4"],
        "entities": [
            "Call of Duty: Modern Warfare 4",
            "MW4 Road to Prestige",
            "MW4 Killstreak",
            "MW4 Best Loadout",
            "MW4 Shipment",
            "MW4 Hardpoint",
            "MW4 Domination",
            "Call of Duty No Commentary",
            "Next Gen Multiplayer FPS",
        ],
        "genres": ["Multiplayer FPS", "First Person Shooter", "Arena Shooter", "Action FPS"],
        "hashtags": ["#CallOfDuty", "#ModernWarfare4", "#MW4", "#CoDMultiplayer", "#FPSGaming"],
    },
    "call of duty": {
        "short_names": ["Modern Warfare 4", "Call of Duty MW4", "CoD MW4", "MW4"],
        "entities": [
            "MW4 Campaign",
            "MW4 Multiplayer",
            "Call of Duty Campaign",
            "Call of Duty 4K 60FPS",
            "Captain Price",
            "Task Force 141",
            "CoD Modern Warfare",
            "Tactical Mission",
            "Call of Duty No Commentary",
            "Next Gen Shooter",
        ],
        "genres": ["First Person Shooter", "Tactical FPS", "Military Shooter", "Action FPS"],
        "hashtags": ["#CallOfDuty", "#ModernWarfare4", "#MW4", "#CoD", "#FPSGaming"],
    },
    "crimson desert": {
        "short_names": ["Crimson Desert"],
        "entities": [
            "Kliff Crimson Desert",
            "Pywel Continent",
            "Greymanes",
            "Crimson Desert Boss Fight",
            "Crimson Desert Combat",
            "Crimson Desert Open World",
            "Pearl Abyss",
            "Crimson Desert 4K 60FPS",
            "Crimson Desert Next Gen",
        ],
        "genres": ["Open World Action RPG", "Action Adventure", "Next Gen RPG", "Fantasy Combat"],
        "hashtags": ["#CrimsonDesert", "#ActionRPG", "#OpenWorldRPG", "#NextGenGaming", "#BossFight"],
    },
    "cyberpunk 2077": {
        "short_names": ["Cyberpunk 2077", "Cyberpunk", "CP2077"],
        "entities": [
            "Night City",
            "Cyberpunk 2077 Phantom Liberty",
            "Johnny Silverhand",
            "V Cyberpunk 2077",
            "Cyberpunk 2077 Overdrive",
            "Cyberpunk 2077 Path Tracing",
            "Cyberpunk 2077 Combat",
            "Dogtown",
            "CD Projekt Red",
        ],
        "genres": ["Sci-Fi RPG", "Open World RPG", "Cyberpunk Action", "First Person RPG"],
        "hashtags": ["#Cyberpunk2077", "#PhantomLiberty", "#NightCity", "#CP2077", "#RayTracing"],
    },
    "it takes two": {
        "short_names": ["It Takes Two"],
        "entities": [
            "Cody and May",
            "It Takes Two Boss Fight",
            "It Takes Two Co-Op",
            "Dr Hakim",
            "Hazelight Studios",
            "It Takes Two All Bosses",
            "It Takes Two Puzzle",
            "Split Screen Co-Op",
        ],
        "genres": ["Co-Op Adventure", "Platformer Gameplay", "Co-Op Gaming", "Action Platformer"],
        "hashtags": ["#ItTakesTwo", "#CoOpGaming", "#BossFight", "#AdventureGaming", "#Platformer"],
    },
    "ant colony": {
        "short_names": ["Ant Colony Wild Forest", "Ant Colony"],
        "entities": [
            "Ant Colony Simulator",
            "Wild Forest Gameplay",
            "Anthill Defense",
            "Insect Strategy Game",
            "Ant Army Battle",
            "Queen Ant",
            "Insect Siege",
            "Colony Builder",
        ],
        "genres": ["Strategy Simulation", "Colony Builder", "RTS Gameplay", "Nature Survival"],
        "hashtags": ["#AntColonyWildForest", "#AntColony", "#StrategyGaming", "#ColonySim", "#SimulationGame"],
    },
    "pokebonk": {
        "short_names": ["PokeBonk"],
        "entities": [
            "PokeBonk Boss Wave",
            "PokeBonk Mega Swarm",
            "PokeBonk Survival",
            "PokeBonk Best Build",
            "Bullet Heaven Gameplay",
            "Horde Survival",
            "Roguelite Arena",
        ],
        "genres": ["Action Roguelite", "Bullet Heaven", "Horde Survival", "Indie Gaming"],
        "hashtags": ["#PokeBonk", "#ActionRoguelite", "#BulletHeaven", "#IndieGaming", "#SurvivalGaming"],
    },
    "ball x pit": {
        "short_names": ["Ball X Pit"],
        "entities": [
            "Ball X Pit Boss",
            "Ball X Pit High Score",
            "Ball X Pit Combo",
            "Arcade Roguelite",
            "Physics Action Game",
        ],
        "genres": ["Arcade Action", "Roguelite Gameplay", "Indie Action"],
        "hashtags": ["#BallXPit", "#IndieGaming", "#ArcadeAction", "#Roguelite"],
    },
    "poppy playtime": {
        "short_names": ["Poppy Playtime"],
        "entities": [
            "Huggy Wuggy",
            "CatNap",
            "Mommy Long Legs",
            "Playtime Co Factory",
            "Poppy Playtime Full Game",
            "Poppy Playtime All Jumpscares",
            "GrabPack Puzzle",
            "Mob Entertainment",
        ],
        "genres": ["Survival Horror", "Puzzle Horror", "Indie Horror", "Horror Full Movie"],
        "hashtags": ["#PoppyPlaytime", "#SurvivalHorror", "#HuggyWuggy", "#HorrorGaming"],
    },
    "little nightmares": {
        "short_names": ["Little Nightmares"],
        "entities": [
            "Six Little Nightmares",
            "Mono Little Nightmares",
            "The Maw",
            "Little Nightmares Bosses",
            "Little Nightmares Full Movie",
            "Tarsier Studios",
        ],
        "genres": ["Puzzle Platformer", "Atmospheric Horror", "Dark Adventure"],
        "hashtags": ["#LittleNightmares", "#HorrorGaming", "#PuzzlePlatformer", "#FullGameMovie"],
    },
    "stray": {
        "short_names": ["Stray", "Stray Cat Game"],
        "entities": [
            "Stray B-12",
            "Stray Cybercity",
            "Stray Zurks Chase",
            "Stray Full Game Movie",
            "Stray Midtown",
            "Cyberpunk Cat Adventure",
            "BlueTwelve Studio",
        ],
        "genres": ["Cyberpunk Adventure", "Cat Game", "Indie Adventure", "Full Game Movie"],
        "hashtags": ["#Stray", "#StrayGame", "#CyberpunkCat", "#IndieAdventure"],
    },
    "subnautica": {
        "short_names": ["Subnautica"],
        "entities": [
            "Reaper Leviathan",
            "Subnautica Lost River",
            "Subnautica Cyclops",
            "Subnautica Base Building",
            "Planet 4546B",
            "Deep Sea Exploration",
            "Gargantuan Leviathan",
        ],
        "genres": ["Underwater Survival", "Open World Survival", "Sci-Fi Exploration"],
        "hashtags": ["#Subnautica", "#SurvivalGaming", "#ReaperLeviathan", "#OpenWorld"],
    },
    "shred dead": {
        "short_names": ["Shred Dead"],
        "entities": [
            "Shred Dead Gameplay",
            "Shred Dead Zombie Defense",
            "Shred Dead DNA Skill Tree",
            "Shred Dead Prestige",
            "Shred Dead Flamethrower",
            "Shred Dead Machine Gun",
            "Zombie Horde Survival",
            "Incremental Tower Defense",
            "Zombie Squad Defense",
        ],
        "genres": ["Zombie Survival", "Tower Defense", "Incremental Strategy", "Indie Gaming"],
        "hashtags": ["#ShredDead", "#ZombieSurvival", "#TowerDefense", "#IndieGaming", "#StrategyGaming"],
    },
    "plinkidle": {
        "short_names": ["PlinkIdle"],
        "entities": [
            "PlinkIdle Gameplay",
            "PlinkIdle Prestige",
            "PlinkIdle Best Build",
            "PlinkIdle Multiplier",
            "PlinkIdle Peg Upgrades",
            "PlinkIdle Black Hole",
            "Pegboard Roguelite",
            "Incremental Pachinko Game",
            "Satisfying Physics Game",
        ],
        "genres": ["Incremental Game", "Idle Roguelite", "Arcade Physics", "Indie Gaming"],
        "hashtags": ["#PlinkIdle", "#IndieGaming", "#IncrementalGame", "#SatisfyingGaming", "#Roguelite"],
    },
    "clicky islands": {
        "short_names": ["Clicky Islands"],
        "entities": [
            "Clicky Islands Gameplay",
            "Clicky Islands Settlement",
            "Clicky Islands Ship Cargo",
            "Clicky Islands Upgrades",
            "Clicky Islands Village II",
            "Clicky Islands Apiary",
            "Clicky Islands Jam Factory",
            "Colony Builder Incremental",
            "Island Management Strategy",
        ],
        "genres": ["Colony Builder", "Incremental Strategy", "Island Management", "Indie Gaming"],
        "hashtags": ["#ClickyIslands", "#ColonyBuilder", "#IncrementalGame", "#IndieGaming", "#StrategyGaming"],
    },
    "grand theft auto": {
        "short_names": ["Grand Theft Auto VI", "GTA 6", "GTA VI"],
        "entities": [
            "GTA 6 Gameplay",
            "Grand Theft Auto VI Story",
            "GTA VI Vice City",
            "GTA 6 Leonida",
            "GTA 6 Lucia",
            "GTA 6 Jason",
            "GTA 6 Full Game",
            "GTA 6 Missions",
            "Rockstar Games GTA 6",
            "GTA 6 4K 60FPS",
            "GTA 6 Ocean Beach",
            "GTA 6 Port Gellhorn",
        ],
        "genres": ["Open World Action", "Action Adventure", "Crime Sandbox", "Next Gen Gaming"],
        "hashtags": ["#GTA6", "#GTAVI", "#GrandTheftAutoVI", "#ViceCity", "#Leonida", "#RockstarGames"],
    },
}


def _match_series_bank(game_title: str) -> dict:
    gt_low = (game_title or "").lower()
    for key in sorted(SERIES_SEO_BANK.keys(), key=len, reverse=True):
        if key in gt_low:
            return SERIES_SEO_BANK[key]
    clean_g = re.sub(r"[:\-–—]", " ", game_title or "Gaming").strip()
    clean_g = re.sub(r"\s+", " ", clean_g)
    short_g = clean_g.split(" ")[0] if len(clean_g) > 22 else clean_g
    return {
        "short_names": [clean_g, short_g] if short_g != clean_g else [clean_g],
        "entities": [
            f"{clean_g} Boss Fight",
            f"{clean_g} Combat",
            f"{clean_g} Full Game",
            f"{clean_g} Story",
            f"{clean_g} All Cutscenes",
            f"{clean_g} Next Gen",
        ],
        "genres": ["Action Gameplay", "Next Gen Gaming", "Immersive Gameplay"],
        "hashtags": [f"#{re.sub(r'[^a-zA-Z0-9]', '', game_title or 'Gaming')}"],
    }


def _sanitize_tag(raw_tag: str) -> str:
    """Removes forbidden terms and illegal YouTube tag characters (<, >, commas)."""
    t = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", str(raw_tag or ""))
    t = re.sub(r"(?i)\bwalkthru\b", "Playthrough", t)
    t = re.sub(r"[<>\"#,]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -|:")
    return t


def _trim_tag_words(text: str, max_len: int) -> str:
    """Truncates a tag cleanly on a word boundary (never mid-word) up to `max_len`."""
    s = re.sub(r"\s+", " ", str(text or "")).strip(" -:,;")
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(" -:,;&")
    return cut if cut else s[:max_len]


def extract_meta_build_entities(
    game_title: str,
    subtitle: str = "",
    chapter_highlights: list = None,
    chapters_text: str = "",
) -> list:
    """
    Strategy B — Dynamic Weapon Meta, Hero Formation & Synergy Build Tag Extractor:
    Scans episode subtitle, chapter highlights, and full chapter lines for specific weapons,
    loadouts, carry heroes, bosses, and synergy builds, returning high-velocity search tags.
    """
    g_low = (game_title or "").lower()
    corpus = " ".join([
        str(subtitle or ""),
        " ".join(str(x) for x in (chapter_highlights or [])),
        str(chapters_text or ""),
    ]).lower()

    meta_tags = []

    if "modern warfare" in g_low or "call of duty" in g_low:
        weapon_patterns = [
            (("m4a1", "m4 "), "MW4 M4A1 Loadout"),
            (("mp5", "lachmann"), "MW4 Lachmann Sub Loadout"),
            (("taq-56", "taq 56", "scar"), "MW4 TAQ-56 Build"),
            (("kastov", "ak-47", "ak47"), "MW4 Kastov 762 Loadout"),
            (("vaznev", "pp19"), "MW4 Vaznev-9K Class"),
            (("vel 46", "mp7"), "MW4 VEL 46 SMG Build"),
            (("sniper", "mcpr", "fjx", "victus", "intervention", "overwatch"), "MW4 Sniper Gameplay"),
            (("shotgun", "broadside", "bryson", "lockwood"), "MW4 Shotgun Class"),
            (("vtol", "chopper gunner", "juggernaut", "advanced uav", "gunship"), "MW4 High Killstreak Gameplay"),
        ]
        for kws, tag_val in weapon_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)

        if "dmz" in g_low or "dmz" in corpus:
            dmz_patterns = [
                (("weapons case", "weapon case"), "DMZ Weapons Case Extraction"),
                (("sam site", "airspace"), "DMZ SAM Site Capture"),
                (("chemist", "radiation", "m13b"), "DMZ Chemist Boss Guide"),
                (("stronghold", "keycard"), "DMZ Stronghold Solo Clear"),
                (("hostage", "rescue"), "DMZ Hostage Exfil"),
                (("dead drop", "contraband"), "DMZ Dead Drop Locations"),
                (("final exfil", "emergency exfil"), "DMZ Final Exfil Clutch"),
                (("counterfeit",), "MW4 DMZ Operation Counterfeit"),
                (("deadtown",), "MW4 DMZ Deadtown Raid"),
                (("revolution dam",), "MW4 DMZ Revolution Dam"),
                (("hajin river", "hajin city", "hajin suburb"), "MW4 DMZ Hajin City"),
                (("nurigo",), "MW4 DMZ Nurigo Mall"),
                (("casino",), "MW4 DMZ Casino Stronghold"),
                (("safe",), "MW4 DMZ Safe Raid"),
            ]
            for kws, tag_val in dmz_patterns:
                if any(k in corpus for k in kws):
                    meta_tags.append(tag_val)
            meta_tags.extend([
                "DMZ Solo Loadout",
                "MW4 DMZ Best Weapons",
                "DMZ Insured Weapon Build",
            ])
        elif "multiplayer" in g_low:
            mp_patterns = [
                (("hardpoint",), "MW4 Hardpoint Best Loadout"),
                (("domination", " b flag", " dom"), "MW4 Domination Class Setup"),
                (("kill confirmed", " kc"), "MW4 Kill Confirmed Streak"),
                (("possession",), "MW4 Possession Mode Gameplay"),
                (("shipment",), "MW4 Shipment High Kills"),
                (("highrise",), "MW4 Highrise Gameplay"),
                (("shoot house",), "MW4 Shoot House Gameplay"),
                (("transit",), "MW4 Transit Map Gameplay"),
                (("farm 18",), "MW4 Farm 18 Gameplay"),
                (("wolves stadium",), "MW4 Wolves Stadium Gameplay"),
                (("hanex bank",), "MW4 Hanex Bank Gameplay"),
                (("citadel",), "MW4 The Citadel Gameplay"),
                (("search and destroy", "s&d"), "MW4 Search and Destroy"),
            ]
            for kws, tag_val in mp_patterns:
                if any(k in corpus for k in kws):
                    meta_tags.append(tag_val)
            meta_tags.extend([
                "Best MW4 Loadout",
                "MW4 Meta Class Setup",
                "MW4 Multiplayer Loadout",
            ])
        else:
            meta_tags.extend([
                "MW4 Tactical Loadout",
                "MW4 Realism Combat",
            ])

    elif "afk journey" in g_low:
        hero_patterns = [
            (("lily may",), "AFK Journey Lily May Team"),
            (("odie",), "AFK Journey Odie Formation"),
            (("cecia",), "AFK Journey Cecia Carry Team"),
            (("smokey",), "AFK Journey Smokey & Meerky"),
            (("thoran",), "AFK Journey Thoran Tank Comp"),
            (("phraesto",), "AFK Journey Phraesto Formation"),
            (("talene",), "AFK Journey Talene Build"),
            (("eironn",), "AFK Journey Eironn Nuke Team"),
            (("koko",), "AFK Journey Koko Deficit Team"),
            (("reinier",), "AFK Journey Reinier Boss Comp"),
            (("harak",), "AFK Journey Harak Meta Team"),
            (("tasi",), "AFK Journey Tasi Control Team"),
            (("rowan",), "AFK Journey Rowan Energy Comp"),
            (("marshtoad",), "AFK Journey Marshtoad Dream Realm"),
            (("skyclops", "king croaker", "necrolord", "necrodrakon", "snow stomper", "crystal beetle", "plague creeper", "orach", "midnight harvester", "dream realm"), "AFK Journey Dream Realm Best Team"),
            (("clashfront",), "AFK Journey Clashfronts Mode"),
            (("desolate grounds",), "AFK Journey Desolate Grounds"),
            (("battle drill",), "AFK Journey Battle Drills"),
            (("honor duel",), "AFK Journey Honor Duel"),
            (("arcane labyrinth",), "AFK Journey Arcane Labyrinth"),
            (("dura's trial", "duras trial"), "AFK Journey Duras Trials"),
            (("fabled road",), "AFK Journey Fabled Road"),
            (("relentless rumble",), "AFK Journey Relentless Rumble"),
            (("showdown smackdown",), "AFK Journey Showdown Smackdown"),
            (("homestead", "alchemy workshop"), "AFK Journey Homestead Mode"),
            (("phantimal", "apex stage"), "AFK Journey Phantimal Apex Formation"),
            (("supreme arena", "arena"), "AFK Journey Supreme Arena Defense"),
            (("legend trial", "season tower", "tower of"), "AFK Journey Legend Trial Formation"),
            (("afk stage",), "AFK Journey AFK Stages Push"),
        ]
        for kws, tag_val in hero_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)
        meta_tags.extend([
            "AFK Journey Best Formation",
            "AFK Journey Deficit Team",
            "AFK Journey Meta Lineup",
        ])

    elif "plinkidle" in g_low:
        plink_patterns = [
            (("black hole", "singularity"), "PlinkIdle Black Hole Build"),
            (("gravity", "vortex"), "PlinkIdle Gravity Peg Combo"),
            (("autoball", "auto ball", "spawner"), "PlinkIdle Autoball Build"),
            (("portal", "teleport"), "PlinkIdle Portal Loop Build"),
            (("prestige", "ascension"), "PlinkIdle Fast Prestige Guide"),
            (("multiplier", "matrix", "combo"), "PlinkIdle Max Multiplier Build"),
        ]
        for kws, tag_val in plink_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)
        meta_tags.extend([
            "PlinkIdle Best Peg Setup",
            "PlinkIdle Synergy Build",
        ])

    elif "shred dead" in g_low:
        shred_patterns = [
            (("flamethrower", "fire"), "Shred Dead Flamethrower Build"),
            (("dna", "skill tree", "mutation"), "Shred Dead DNA Skill Tree Build"),
            (("machine gun", "minigun", "turret"), "Shred Dead Max Firepower Build"),
            (("prestige",), "Shred Dead Prestige Strategy"),
        ]
        for kws, tag_val in shred_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)
        meta_tags.extend([
            "Shred Dead Best Build",
            "Shred Dead Weapon Upgrades",
        ])

    elif "witcher 3" in g_low:
        witcher_patterns = [
            (("griffin", "royal griffin"), "Witcher 3 Royal Griffin Boss"),
            (("nithral", "wild hunt"), "Witcher 3 Nithral Boss Fight"),
            (("keira", "wandering in the dark"), "Witcher 3 Keira Metz Quest"),
            (("baron", "botchling", "family matters"), "Witcher 3 Bloody Baron Quest"),
            (("crones", "ladies of the wood", "whispering hillock"), "Witcher 3 Crones of Crookback Bog"),
            (("noonwraith", "jenny", "wraith"), "Witcher 3 Wraith Contract"),
        ]
        for kws, tag_val in witcher_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)
        meta_tags.extend([
            "Witcher 3 Combat Build",
            "Witcher 3 Sign & Sword Build",
            "Witcher 3 Death March Gameplay",
        ])

    elif "crimson desert" in g_low:
        meta_tags.extend([
            "Crimson Desert Sword & Grapple Build",
            "Crimson Desert Boss Mechanics",
        ])

    elif "grand theft auto" in g_low or "gta" in g_low:
        gta_patterns = [
            (("jason",), "GTA 6 Jason"),
            (("lucia",), "GTA 6 Lucia"),
            (("vice city", "beach", "ocean"), "GTA 6 Vice City"),
            (("leonida",), "GTA 6 Leonida"),
            (("heist", "robbery", "bank"), "GTA 6 Heist"),
            (("police", "chase", "pursuit", "wanted"), "GTA 6 Police Chase"),
            (("seaplane", "plane", "flight"), "GTA 6 Seaplane"),
            (("yacht", "boat", "speedboat", "scuba", "diving"), "GTA 6 Boat & Ocean"),
            (("gun", "weapon", "mods", "shootout", "gunfight"), "GTA 6 Gunplay"),
            (("gym", "workout", "strength"), "GTA 6 Gym & Stats"),
            (("fishing",), "GTA 6 Fishing"),
        ]
        for kws, tag_val in gta_patterns:
            if any(k in corpus for k in kws):
                meta_tags.append(tag_val)
        meta_tags.extend([
            "GTA 6 Story Mode",
            "GTA 6 Open World",
            "Rockstar Games",
        ])

    viewer_info_tags = []
    g_short = _match_series_bank(game_title).get("short_names", [game_title])[0]
    if any(k in corpus for k in ("redeem code", "gift code", "promo code", "redemption code")):
        viewer_info_tags.extend([f"{g_short} Redeem Codes", f"{g_short} Gift Codes"])
    if any(k in corpus for k in ("patch notes", "patch note", "game update", "update notice", "hotfix")):
        viewer_info_tags.extend([f"{g_short} Patch Notes", f"{g_short} Update"])
    if any(k in corpus for k in ("guild mail", "alliance mail", "league mail", "guild & alliance mail")):
        viewer_info_tags.append(f"{g_short} Guild Update")

    return viewer_info_tags + meta_tags


def build_youtube_tags(
    game_title: str,
    subtitle: str = "",
    part_num: int = None,
    chapter_highlights: list = None,
    chapters_text: str = "",
    is_short: bool = False,
    is_afk: bool = None,
    res_label: str = "4K",
    fps_label: str = "60FPS",
    max_total_chars: int = 472,
    has_live_commentary: bool = False,
    category: str = "",
    channel_key: str = None,
    is_ambiance: bool = False,
) -> list:
    """
    Constructs a high-density, 4-tier YouTube tag list packed up to `max_total_chars` (default 472/500)
    to maximize YouTube Search ranking, Suggested Video co-occurrence, and Shorts Feed discovery.
    """
    if is_afk is None:
        is_afk = "afk journey" in (game_title or "").lower()

    bank = _match_series_bank(game_title)
    short_names = bank.get("short_names", [game_title])
    primary_short = short_names[0] if short_names else game_title
    clean_game = re.sub(r"[:]", "", game_title).strip()

    # Clean subtitle & extract atomic quest/moment phrases
    clean_sub = re.sub(r"\s*\((?:OCT|SEP|NOV|DEC|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|Day|\d)[^)]*\)", "", subtitle or "", flags=re.I)
    clean_sub = re.sub(r"\s*(?:in 4K|⚡|🔥|\|.*|#Shorts).*$", "", clean_sub, flags=re.I).strip(" -|:")
    sub_clauses = [p.strip() for p in re.split(r"[&/,+]| - ", clean_sub) if len(p.strip()) >= 4]

    hl_list = []
    for h in (chapter_highlights or []):
        h_clean = _sanitize_tag(h)
        if h_clean and len(h_clean) >= 4 and h_clean.lower() not in ("opening", "story quest", "world map", "main menu"):
            hl_list.append(h_clean)

    candidates = []

    # ── 1. Core Franchise & Shorthand Anchors ──
    candidates.append(game_title)
    if clean_game != game_title:
        candidates.append(clean_game)
    for sn in short_names[:3]:
        candidates.append(sn)

    # ── 2. Primary Episode / Moment Quest, Boss & Search-Intent Query Long-Tail ──
    g_low = (game_title or "").lower()
    is_dmz = "dmz" in g_low
    is_mp = "multiplayer" in g_low
    is_plink = "plinkidle" in g_low

    def _expand_mode_abbrevs(text):
        out = re.sub(r"\bKC\b", "Kill Confirmed", text)
        out = re.sub(r"\bTDM\b", "Team Deathmatch", out)
        out = re.sub(r"\bSnD\b", "Search and Destroy", out)
        return out

    if clean_sub and len(clean_sub) <= 38:
        candidates.append(_trim_tag_words(f"{primary_short} {clean_sub}", 58))
        candidates.append(_trim_tag_words(clean_sub, 55))
        exp_sub = _expand_mode_abbrevs(clean_sub)
        if exp_sub != clean_sub:
            candidates.append(_trim_tag_words(f"{primary_short} {exp_sub}", 58))

    boss_kws = (
        "boss", "butcher", "croaker", "marshtoad", "stomper", "griffin", "wolves",
        "wuggy", "chemist", "harvester", "general kang", "juggernaut", "reaver", "doomscourge",
    )
    mission_complete_kws = (
        "mission", "quest", "heist", "contract", "challenge", "trial",
        "raid", "escape", "rescue", "puzzle", "level", "stage",
    )
    dmz_mission_kws = (
        "ignition point", "silent ledger", "shopping hacks", "special delivery",
        "critical extraction", "black box", "sabotage", "sam site", "operation", "contract",
    )
    afk_mode_kws = ("tower", "floor", "stage", "arena", "phantimal", "labyrinth", "spire", "drills")

    for sc in sub_clauses[:2]:
        sc_exp = _expand_mode_abbrevs(sc)
        candidates.append(_trim_tag_words(f"{primary_short} {sc_exp}", 55))
        candidates.append(_trim_tag_words(sc_exp, 45))
        if sc_exp != sc:
            candidates.append(_trim_tag_words(sc, 45))
        sc_low = sc_exp.lower()
        if any(b_kw in sc_low for b_kw in boss_kws):
            candidates.append(_trim_tag_words(f"how to beat {sc_exp}", 55))
            candidates.append(_trim_tag_words(f"{sc_exp} Boss Fight", 55))
        elif is_dmz:
            if any(m_kw in sc_low for m_kw in dmz_mission_kws):
                candidates.append(_trim_tag_words(f"{sc_exp} DMZ Mission", 55))
                if len(sc_exp) <= 26:
                    candidates.append(_trim_tag_words(f"how to complete {sc_exp} DMZ", 55))
            else:
                candidates.append(_trim_tag_words(f"{sc_exp} DMZ", 55))
                candidates.append(_trim_tag_words(f"MW4 DMZ {sc_exp}", 55))
        elif is_mp and len(sc_exp) <= 32:
            candidates.append(_trim_tag_words(f"{sc_exp} Best Loadout", 55))
            candidates.append(_trim_tag_words(f"MW4 {sc_exp}", 55))
        elif is_plink and len(sc_exp) <= 32:
            candidates.append(_trim_tag_words(f"{sc_exp} Best Build", 55))
        elif is_afk and any(a_kw in sc_low for a_kw in afk_mode_kws):
            candidates.append(_trim_tag_words(f"{sc_exp} Best Team", 55))
        elif len(sc_exp) <= 30 and any(mk in sc_low for mk in mission_complete_kws):
            candidates.append(_trim_tag_words(f"how to complete {sc_exp}", 55))

    # ── 2.5. Dynamic Weapon Meta, Hero Formation & Synergy Build Tags (Strategy B) ──
    meta_build_tags = extract_meta_build_entities(
        game_title=game_title,
        subtitle=subtitle,
        chapter_highlights=hl_list,
        chapters_text=chapters_text,
    )
    for mb_tag in meta_build_tags[:8]:
        candidates.append(mb_tag)

    for hl in hl_list[:2]:
        candidates.append(_trim_tag_words(f"{primary_short} {hl}", 55))
        candidates.append(_trim_tag_words(hl, 45))

    # ── 3. Format, Part Number & Channel Co-Watch Anchor ──
    comms_phrase = "Live Commentary" if has_live_commentary else "No Commentary"
    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        _eff_ch_t = channel_key or resolve_target_channel(
            game_title=game_title,
            is_ambiance=bool(is_ambiance or "ambien" in clean_sub.lower() or "ambian" in clean_sub.lower() or "soundscape" in clean_sub.lower()),
            is_short=bool(is_short),
        ).get("channel_key", "main")
        _ch_brand_t = get_channel_branding_info(_eff_ch_t)
        _ch_anchor_tag = _ch_brand_t.get("name") or "The Silent Game Archive"
    except Exception:
        _eff_ch_t = "main"
        _ch_anchor_tag = "The Silent Game Archive"
    candidates.append(_ch_anchor_tag)
    if _eff_ch_t == "ambience":
        candidates.extend([f"{primary_short} Ambience", "4K Game Ambience", "Gaming Ambience", "Study Ambience", "Sleep Ambience", "World Soundscape"])
    if is_short:
        for sn in short_names[:2]:
            candidates.append(f"{sn} Shorts")
            candidates.append(f"{sn} Gameplay")
        if is_afk:
            candidates.extend(["Native Mobile 120FPS", "AFK Journey 120FPS", "Mobile Gaming Shorts"])
        else:
            candidates.extend([f"{primary_short} {res_label}", f"{res_label} {fps_label} Gameplay", f"{res_label} Gaming Shorts"])
        is_boss_short = (str(category or "").strip().lower() == "boss") or ("boss" in clean_sub.lower())
        candidates.extend([
            "Shorts", "YouTube Shorts", "Gaming Shorts", comms_phrase,
            "Boss Fight Shorts" if is_boss_short else f"{primary_short} Clips",
            "Gaming Clips",
        ])
    else:
        if part_num is not None:
            candidates.append(f"{primary_short} Part {part_num}")
            if primary_short != game_title:
                candidates.append(f"{game_title} Part {part_num}"[:60])
        for sn in short_names[:2]:
            candidates.append(f"{sn} Gameplay")
            candidates.append(f"{sn} Playthrough")
            candidates.append(f"{sn} {comms_phrase}")
            if has_live_commentary:
                candidates.append(f"{sn} Live Comms")
        if is_afk:
            candidates.extend(["Native Mobile 120FPS", "120FPS Gameplay", "No Commentary Playthrough"])
        else:
            candidates.extend([
                f"{primary_short} {res_label} {fps_label}",
                f"{res_label} {fps_label} Gameplay",
                f"{comms_phrase} Playthrough",
                "Ultra Settings",
                f"{primary_short} Full Game",
            ])

    # ── 4. High-Volume Franchise Entities, Characters, Bosses & Modes ──
    for ent in bank.get("entities", []):
        if has_live_commentary and "no commentary" in ent.lower():
            candidates.append(re.sub(r"(?i)no commentary", "Live Commentary", ent))
        else:
            candidates.append(ent)

    # ── 5. Genre Discovery & Remaining Chapter Highlights ──
    for g_tag in bank.get("genres", []):
        candidates.append(g_tag)
    for hl in hl_list[2:5]:
        candidates.append(_trim_tag_words(hl, 45))
        candidates.append(_trim_tag_words(f"{primary_short} {hl}", 55))
    candidates.extend([f"{comms_phrase} Gameplay", "Playthrough", "Complete Game Archive"])

    # Deduplicate and pack strictly up to `max_total_chars`
    # Note: YouTube API counts commas between tags and quotes if spaces exist;
    # keeping `sum(len(t)) + len(tags) * 2 <= max_total_chars` guarantees 0 API errors.
    final_tags = []
    seen = set()
    used_chars = 0

    for raw in candidates:
        clean = _sanitize_tag(raw)
        if not clean or len(clean) < 2 or len(clean) > 65:
            continue
        low = clean.lower()
        if low in seen:
            continue
        cost = len(clean) + (2 if final_tags else 0)
        if used_chars + cost > max_total_chars:
            continue
        seen.add(low)
        final_tags.append(clean)
        used_chars += cost

    return final_tags


def build_youtube_hashtags(
    game_title: str,
    subtitle: str = "",
    is_short: bool = False,
    is_afk: bool = None,
    res_label: str = "4K",
    has_live_commentary: bool = False,
    channel_key: str = None,
    is_ambiance: bool = False,
) -> str:
    """
    Generates 8-10 high-intent description hashtags.
    The first 3 hashtags are franchise/quest specific so YouTube renders them above the title.
    """
    if is_afk is None:
        is_afk = "afk journey" in (game_title or "").lower()

    bank = _match_series_bank(game_title)
    tags = list(bank.get("hashtags", []))

    # Add a dynamic quest/boss hashtag if clean and concise
    clean_sub = re.sub(r"\s*\((?:OCT|SEP|NOV|DEC|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|Day|\d)[^)]*\)", "", subtitle or "", flags=re.I)
    first_clause = re.split(r"[&/,+:]| - |\bin 4K\b", clean_sub, flags=re.I)[0].strip()
    alnum_clause = re.sub(r"[^a-zA-Z0-9]", "", first_clause)
    if 4 <= len(alnum_clause) <= 24:
        quest_ht = f"#{alnum_clause}"
        if quest_ht.lower() not in [h.lower() for h in tags]:
            tags.insert(min(2, len(tags)), quest_ht)

    try:
        from channel_router import resolve_target_channel, get_channel_branding_info
        _eff_ch_h = channel_key or resolve_target_channel(
            game_title=game_title,
            is_ambiance=bool(is_ambiance or "ambien" in (subtitle or "").lower() or "ambian" in (subtitle or "").lower() or "soundscape" in (subtitle or "").lower()),
            is_short=bool(is_short),
        ).get("channel_key", "main")
        _ch_name_h = get_channel_branding_info(_eff_ch_h).get("name") or "The Silent Game Archive"
        _ch_ht = "#" + re.sub(r"[^A-Za-z0-9]", "", _ch_name_h)
    except Exception:
        _eff_ch_h = "main"
        _ch_ht = "#TheSilentGameArchive"

    comms_ht = "#LiveGameplay" if has_live_commentary else "#NoCommentary"
    if _eff_ch_h == "ambience":
        tail = ["#GameAmbience", "#StudyAmbience", "#SleepAmbience", comms_ht, f"#{res_label}Gaming", _ch_ht]
    elif is_short:
        tail = ["#Shorts", "#YouTubeShorts", "#GamingShorts", comms_ht, "#120FPS" if is_afk else f"#{res_label}Gaming", _ch_ht]
    else:
        tail = [comms_ht, "#Playthrough", "#Gameplay", "#120FPS" if is_afk else f"#{res_label}Gaming", "#60FPS", _ch_ht]

    seen = set()
    final_ht = []
    for h in tags + tail:
        if not h.startswith("#"):
            h = "#" + h
        h_clean = re.sub(r"(?i)walk[- ]?through|walkthru", "Playthrough", h)
        low = h_clean.lower()
        if low not in seen:
            seen.add(low)
            final_ht.append(h_clean)
        if len(final_ht) >= 10:
            break

    return " ".join(final_ht)


if __name__ == "__main__":
    # Quick self-test
    t_long = build_youtube_tags(
        "The Witcher 3: Wild Hunt",
        subtitle="Hunting a Witch & Wandering in the Dark",
        part_num=7,
        chapter_highlights=["Midcopse Village", "Keira Metz Portal", "Nithral Boss Fight"],
        is_short=False,
    )
    print(f"Witcher 3 Long-Form ({len(t_long)} tags, {sum(len(x) for x in t_long)+len(t_long)-1}/500 chars):\n  {t_long}")
    t_short = build_youtube_tags(
        "AFK Journey",
        subtitle="Phantimal Apex Stage 184 Showdown (OCT 26)",
        is_short=True,
        is_afk=True,
    )
    print(f"AFK Short ({len(t_short)} tags, {sum(len(x) for x in t_short)+len(t_short)-1}/500 chars):\n  {t_short}")
