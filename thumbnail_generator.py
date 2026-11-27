#!/usr/bin/env python3
"""
CHANNEL SIGNATURE MASTER THUMBNAIL GENERATOR & PIPELINE STANDARD
================================================================
Core Channel Standard:
1. SINGLE COMPLETE IMAGE: The game title logo, part number, subtitle, and badges
   must be natively integrated into the visual composition in one shot.
2. ZERO PASTED TEXT: No flat PIL text overlays, Arial fonts, or tacked-on boxes.
3. SERIES STYLE MATCHING: Every thumbnail must strictly match the established
   visual identity, fonts, color palettes, and lighting of preceding episodes.
4. SPECIFICATIONS: 1920x1080, JPEG quality 95-96, strictly < 2,097,152 bytes (2MB).
5. COMPANION GRAPHICS: Automatically synchronizes 16:9 widescreen cards and
   1080x1080 square cards for community posts and social media packages.
"""

import os
import sys
import re
import json
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from thumbnail_critic import critique_thumbnail
from signature_compositor import compose_signature_thumbnail

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THUMB_DIR = os.path.join(BASE_DIR, "thumbnails")
PROMPTS_DIR = os.path.join(THUMB_DIR, "prompts")
SOCIAL_DIR = os.path.join(BASE_DIR, "social_media_packages", "graphics")
WIDE_DIR = os.path.join(SOCIAL_DIR, "widescreen_16x9", "series_episodes")
SQUARE_DIR = os.path.join(SOCIAL_DIR, "square_1080x1080")
SQUARE_SERIES_DIR = os.path.join(SOCIAL_DIR, "square_1080x1080", "series_episodes")
VERT_DIR = os.path.join(SOCIAL_DIR, "vertical_9x16")

os.makedirs(THUMB_DIR, exist_ok=True)
os.makedirs(PROMPTS_DIR, exist_ok=True)
os.makedirs(WIDE_DIR, exist_ok=True)
os.makedirs(SQUARE_DIR, exist_ok=True)
os.makedirs(SQUARE_SERIES_DIR, exist_ok=True)
os.makedirs(VERT_DIR, exist_ok=True)

# Canonical Series Style Reference Images
SERIES_REFERENCE_IMAGES = {
    "Crimson Desert": os.path.join(THUMB_DIR, "thumb_Crimson_Desert_Part_29_authentic.jpg"),
    "It Takes Two": os.path.join(THUMB_DIR, "thumb_It_Takes_Two_Part_1.jpg"),
    "AFK Journey": os.path.join(THUMB_DIR, "thumb_Afk_Journey_Part_10_authentic.jpg"),
    "The Witcher 3": os.path.join(THUMB_DIR, "thumb_The_Witcher_3_Part_1_signature.jpg"),
    "Marvel Rivals": os.path.join(THUMB_DIR, "thumb_Marvel_Rivals_Part_1_authentic.jpg"),
    "Hell Is Us": os.path.join(THUMB_DIR, "thumb_Hell_Is_Us_Part_1_signature.jpg"),
    "Two-Point Hospital": os.path.join(THUMB_DIR, "thumb_Two_Point_Hospital_Part_1_signature.jpg"),
    "Little Nightmares II": os.path.join(THUMB_DIR, "thumb_movie_Little_Nightmares_2_signature.jpg"),
    "Watch Dogs: Legion": os.path.join(THUMB_DIR, "thumb_movie_Watch_Dogs_Legion_signature.jpg"),
    "Marvel's Spider-Man 2": os.path.join(THUMB_DIR, "thumb_movie_Spider_Man_2.jpg"),
    "Cyberpunk 2077": os.path.join(THUMB_DIR, "thumb_movie_Cyberpunk_2077_Vol_1.jpg"),
    "The Outer Worlds": os.path.join(THUMB_DIR, "thumb_movie_The_Outer_Worlds.jpg"),
}

def get_series_reference_image(game_title):
    """Returns the canonical reference image path for visual style continuity."""
    for key, path in SERIES_REFERENCE_IMAGES.items():
        if key.lower() in game_title.lower() and os.path.exists(path):
            return path
    return None

def find_master_thumbnail(metadata, only_authentic=True):
    """
    Checks if a verified authentic master thumbnail already exists in thumbnails/.
    Strictly enforces Cross-Game Isolation: never matches empty game strings or partial game names.
    """
    raw_game = metadata.get("game_title", "").strip()
    if not raw_game or raw_game.lower() in ["game", "video", "unknown"]:
        return None
    game = raw_game.replace(" ", "_").replace("'", "").replace(":", "")
    if len(game) < 3:
        return None
    part = metadata.get("part_num", "")
    is_movie = metadata.get("is_compilation", False)

    try:
        from thumbnail_studio import resolve_baked_master_thumbnail
        baked = resolve_baked_master_thumbnail(raw_game, part, metadata.get("dynamic_subtitle", ""), is_movie=is_movie)
        if baked and os.path.exists(baked):
            return baked
    except Exception:
        pass

    if is_movie:
        candidates = [
            f"thumb_{game}_Full_Movie.jpg",
            f"{game}_Full_Game_Master.jpg",
            f"thumb_movie_{game}_authentic.jpg",
            f"thumb_movie_{game}_signature.jpg",
            f"thumb_movie_{game}.jpg",
            f"thumb_{game}_Complete_Movie.jpg",
        ]
    elif only_authentic:
        candidates = [
            f"{game}_Part_{part}_Master.jpg",
            f"thumb_{game}_Part_{part}_authentic.jpg",
            f"thumb_{game}_Part_{part}_signature.jpg",
        ]
    else:
        candidates = [
            f"{game}_Part_{part}_Master.jpg",
            f"thumb_{game}_Part_{part}_authentic.jpg",
            f"thumb_{game}_Part_{part}_signature.jpg",
            f"thumb_{game}_Part_{part}.jpg",
        ]

    for cand in candidates:
        full_path = os.path.join(THUMB_DIR, cand)
        if os.path.exists(full_path):
            return full_path

    return None

def build_gemini_unified_prompt(metadata):
    """
    Builds the exact all-in-one Gemini Image Creator prompt for any game series,
    guaranteeing seamless integration of official logo, matching part typography,
    and game-accurate background/character scene in ONE SINGLE IMAGE without pasted text.
    """
    game_title = metadata.get("game_title", "").strip()
    part_num = metadata.get("part_num", 1)
    is_movie = metadata.get("is_compilation", False)
    subtitle = metadata.get("dynamic_subtitle", "ADVENTURE").strip()
    created_date = metadata.get("created_date", metadata.get("content_date", ""))

    part_label = "THE COMPLETE MOVIE" if is_movie else f"PART {part_num}"

    # 1. Crimson Desert
    if "Crimson Desert" in game_title or "Crimson" in game_title:
        return {
            "prompt": (
                f"A cinematic, AAA game concept art key visual in 16:9 aspect ratio for Crimson Desert, "
                f"matching the exact visual style and layout of the established series. The rugged medieval mercenary "
                f"captain (Kliff Macduff), intense weathered face and brown hair, wearing battle-worn dark steel plate "
                f"armor with a thick fur collar, holding a broadsword on a rocky mountain crag. In the background, an epic "
                f"quest scenery of '{subtitle}' under dramatic atmospheric lighting with flying ember sparks. "
                f"In the top left, the authentic official 'CRIMSON DESERT' game title logo in weathered carved stone with the "
                f"central red dragon claw emblem, and clean bold typography '{part_label}' directly below it. "
                f"In the top right, prominent glowing neon cyan condensed title text '{subtitle.upper()}'. "
                f"Photorealistic 8K render, dramatic cinematic lighting, matching the exact series style."
            ),
            "reference_image": get_series_reference_image("Crimson Desert")
        }

    # 2. It Takes Two
    elif "It Takes Two" in game_title or "Takes Two" in game_title:
        return {
            "prompt": (
                f"A vibrant, cinematic 3D animated YouTube thumbnail in 16:9 aspect ratio for the video game 'It Takes Two'. "
                f"Featuring the tiny handcrafted doll characters Cody (the clay man with leafy hair) and May (the knitted yarn doll "
                f"with blue yarn hair) in an action-packed scene related to '{subtitle}'. In the upper left corner, seamlessly "
                f"integrated in 3D into the scene, is the authentic official 'IT TAKES TWO' game title logo made of handcrafted "
                f"wooden and yarn letters in warm yellow and orange, with bold matching 3D letters '{part_label}' directly beneath it. "
                f"In the upper right corner, vibrant stylized 3D toy letters read '{subtitle.upper()}'. "
                f"Pixar-quality 3D render, incredible textures of yarn, wood, and clay, dynamic cinematic lighting, 8k resolution."
            ),
            "reference_image": get_series_reference_image("It Takes Two")
        }

    # 3. AFK Journey (Strict Date Preservation: Creation Date in badge, NOT release date)
    elif "AFK Journey" in game_title or "AFK" in game_title:
        date_badge = ""
        if created_date:
            date_clean = re.sub(r"\(|\)", "", created_date).strip()
            if "9:14" in date_clean or "9/14" in date_clean:
                date_badge = "SEP 14 • 120FPS"
            elif "9:15" in date_clean or "9/15" in date_clean:
                date_badge = "SEP 15 • 120FPS"
            elif "day" in date_clean.lower():
                date_badge = f"{date_clean.upper()} • 120FPS"
            else:
                date_badge = f"{date_clean.upper()} • 120FPS"
        else:
            date_badge = f"PART {part_num} • 120FPS"

        return {
            "prompt": (
                f"A breathtaking, high-quality anime cel-shaded digital illustration in 16:9 aspect ratio for AFK Journey, "
                f"matching the exact visual style and layout of the established series. An epic storybook fantasy scene featuring "
                f"heroic characters confronting challenges in '{subtitle}'. In the top left corner, the authentic official white "
                f"'AFK JOURNEY' game title logo, with clean bold white typography '{part_label}' directly below it, and a yellow outlined "
                f"rectangular badge '{date_badge}' underneath. In the top right corner, prominent glowing bold condensed title text "
                f"'{subtitle.upper()}'. Crisp clean linework, magical lighting, fairytale storybook aesthetic."
            ),
            "reference_image": get_series_reference_image("AFK Journey")
        }

    # 4. The Witcher 3: Wild Hunt (Next-Gen Remaster)
    elif "Witcher" in game_title:
        return {
            "prompt": (
                f"A professional YouTube gaming thumbnail in the dark fantasy masterwork digital painting style of The Witcher 3 Wild Hunt Next-Gen Remaster. "
                f"In the top left, the iconic game logo title 'THE WITCHER 3: WILD HUNT' with metallic silver and weathered red claw marks, "
                f"with a sleek subtle silver badge reading 'NEXT-GEN REMASTER', "
                f"and directly beneath it, elegant weathered medieval chiseled gold serif letters read '{part_label}'. "
                f"In the top right, glowing amber/flame condensed letters read '{subtitle.upper()}'. "
                f"The scene features Geralt of Rivia in high-detail next-gen armor facing mythological beasts across an autumnal landscape with ray-traced lighting and ultra textures, 16:9 aspect ratio."
            ),
            "reference_image": get_series_reference_image("The Witcher 3")
        }

    # 5. Marvel Rivals
    elif "Marvel Rivals" in game_title or "Rivals" in game_title:
        # Extract hero keywords if present in description or tags
        hero_desc = metadata.get("hero_description", "")
        if not hero_desc:
            desc_text = (metadata.get("title", "") + " " + metadata.get("description", "") + " " + " ".join(metadata.get("tags", []))).lower()
            if "scarlet witch" in desc_text:
                hero_desc = "the powerful sorceress hero Scarlet Witch with ornate crimson and gold horned crown, glowing eyes, and flowing cape, channeling swirling ribbons of glowing red energy into the foreground"
            elif "punisher" in desc_text:
                hero_desc = "the tactical hero The Punisher in heavy black cyber-armor and combat vest in an aggressive forward battle stance"
            elif "wolverine" in desc_text:
                hero_desc = "the fierce mutant hero Wolverine in yellow and blue suit leaping forward with extended glowing adamantium claws"
            elif "storm" in desc_text:
                hero_desc = "the weather goddess hero Storm soaring with flowing white hair and radiating crackling blue electrical lightning bolts"
            elif "spider-man" in desc_text or "spiderman" in desc_text:
                hero_desc = "the acrobatic hero Spider-Man in red and blue suit web-slinging dynamically toward the camera"
            elif "iron man" in desc_text:
                hero_desc = "the armored hero Iron Man in gleaming red and gold nanotech armor firing repulsor rays from his gauntlet"
            elif "hulk" in desc_text:
                hero_desc = "the colossal green behemoth Hulk delivering a thunderous ground-shattering smash"
            else:
                hero_desc = "prominent stylized playable superhero characters in dynamic comic-book action combat poses with glowing powers"

        return {
            "prompt": (
                f"Master YouTube gaming video thumbnail in 16:9 widescreen composition, in dynamic 3D stylized superhero comic-book action style. "
                f"Featuring a full, dramatic key visual of {hero_desc}. "
                f"In the top-left corner, the bold stylized 3D metallic graphic title logo reads 'RIVALS', "
                f"with stylized comic typography reading '{part_label}' directly beneath it in vibrant solid yellow with dark drop shadow. "
                f"In the bottom-left corner, glowing electric cyan title text reads '{subtitle.upper()}'. "
                f"In the bottom-right corner, a sleek metallic badge reads '4K 60FPS'. "
                f"Dynamic futuristic arena background with glowing energy beams, particle lighting, and comic action streaks. "
                f"High contrast, vibrant colors, AAA video game cover art."
            ),
            "reference_image": get_series_reference_image("Marvel Rivals")
        }

    # 6. Hell Is Us
    elif "Hell Is Us" in game_title:
        return {
            "prompt": (
                f"A professional YouTube gaming thumbnail in the gritty, atmospheric dark action-adventure style of Hell Is Us. "
                f"In the top left corner, the official stylized game logo 'HELL IS US' rendered in weathered dark stone typography, "
                f"with '{part_label}' carved directly beneath it in matching stone serif lettering. "
                f"In the top right, glowing warm amber title text reads '{subtitle.upper()}'. "
                f"Moody civil-war-torn European misty valley with ancient monoliths and calamity creatures, 16:9 aspect ratio."
            ),
            "reference_image": get_series_reference_image("Hell Is Us")
        }

    # 7. Ball X Pit
    elif "Ball X Pit" in game_title or "Ball" in game_title:
        return {
            "prompt": (
                f"Master YouTube gaming video thumbnail in 16:9 widescreen composition for 'Ball X Pit'. "
                f"In the top-left corner, the bold stylized 3D neon and metallic graphic title logo reads 'BALL X PIT', "
                f"with stylized typography reading '{part_label}' directly beneath it in vibrant glowing yellow. "
                f"In the bottom-left corner, glowing electric cyan title text reads '{subtitle.upper()}'. "
                f"In the bottom-right corner, a sleek metallic badge reads '4K 60FPS'. "
                f"The visual features a dynamic arcade roguelite dungeon scene related to '{subtitle}', with glowing celestial "
                f"energy spheres colliding and ricocheting, intense particle lighting, and mysterious ancient ruins. "
                f"Vibrant colors, AAA arcade roguelite cover art, dramatic lighting, zero flat pasted text."
            ),
            "reference_image": os.path.join(THUMB_DIR, "thumb_Ball_X_Pit_Part_1.jpg")
        }

    # 8. Generic Fallback
    else:
        return {
            "prompt": (
                f"A cinematic AAA YouTube gaming thumbnail in 16:9 aspect ratio for '{game_title}'. "
                f"In the top left corner, the authentic official game title logo rendered seamlessly in 3D, "
                f"with matching bold typography '{part_label}' directly below it. "
                f"In the top right corner, glowing stylized title text reads '{subtitle.upper()}'. "
                f"Photorealistic 8K render, dynamic lighting, epic action scene representing the gameplay, zero flat pasted text."
            ),
            "reference_image": None
        }

def save_prompt_spec(metadata):
    """Saves the prompt specification JSON for review and reproducibility."""
    game = metadata.get("game_title", "Game").replace(" ", "_")
    part = metadata.get("part_num", 1)
    spec = build_gemini_unified_prompt(metadata)

    spec_filename = f"spec_{game}_Part_{part}.json"
    spec_path = os.path.join(PROMPTS_DIR, spec_filename)
    with open(spec_path, "w") as f:
        json.dump({
            "game_title": metadata.get("game_title"),
            "part_num": metadata.get("part_num"),
            "dynamic_subtitle": metadata.get("dynamic_subtitle"),
            "prompt": spec["prompt"],
            "reference_image": spec["reference_image"]
        }, f, indent=2)
    return spec_path

def calculate_saliency_centroid_x(img):
    """
    Calculates the horizontal visual center of mass of the image based on edge energy.
    Returns the optimal left offset for a 1080x1080 crop (clamped between 0 and 1920 - 1080).
    """
    try:
        small = img.resize((320, 180), Image.Resampling.BILINEAR).convert("L")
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

def generate_companion_social_graphics(thumb_path, game_title, part_num, metadata=None):
    """
    Generates native 1:1 square cards (1080x1080), 16:9 widescreen cards,
    and 9:16 vertical cards with dual JPEG + WebP export using Thumbnail Studio v3.0.
    """
    if not os.path.exists(thumb_path):
        return None

    from thumbnail_studio import compose_native_companion_cards, resolve_art_bank_background, apply_cinematic_studio_grade

    game_clean = game_title.replace(" ", "_").replace(":", "")
    wide_name = os.path.basename(thumb_path)
    sq_name_std = f"square_{game_clean}_Part_{part_num}.jpg"
    sq_name_series = f"community_{game_clean}_Part_{part_num}.jpg"
    vert_name = f"vertical_{game_clean}_Part_{part_num}.jpg"

    dst_wide = os.path.join(WIDE_DIR, wide_name)
    dst_sq_std = os.path.join(SQUARE_DIR, sq_name_std)
    dst_sq_series = os.path.join(SQUARE_SERIES_DIR, sq_name_series)
    dst_vert = os.path.join(VERT_DIR, vert_name)

    img = Image.open(thumb_path).convert("RGB")
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080), Image.Resampling.LANCZOS)
    img.save(dst_wide, "JPEG", quality=95, optimize=True, progressive=True)
    img.save(dst_wide.replace(".jpg", ".webp"), "WEBP", quality=95)

    meta = metadata or {"game_title": game_title, "part_num": part_num}
    clean_bg = meta.get("_clean_graded_bg_16_9")
    if clean_bg is None:
        art_cand = resolve_art_bank_background(game_title, part_num, meta.get("dynamic_subtitle", ""))
        if art_cand and os.path.exists(art_cand):
            clean_bg = apply_cinematic_studio_grade(Image.open(art_cand).convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS))
        else:
            clean_bg = img

    sq, vert = compose_native_companion_cards(clean_bg, meta)
    sq.save(dst_sq_std, "JPEG", quality=95, optimize=True, progressive=True)
    sq.save(dst_sq_std.replace(".jpg", ".webp"), "WEBP", quality=95)
    sq.save(dst_sq_series, "JPEG", quality=95, optimize=True, progressive=True)

    vert.save(dst_vert, "JPEG", quality=95, optimize=True, progressive=True)
    vert.save(dst_vert.replace(".jpg", ".webp"), "WEBP", quality=95)

    return {
        "widescreen": dst_wide,
        "square": dst_sq_std,
        "vertical": dst_vert
    }

def generate_thumbnail(metadata, output_path, custom_bg_file=None):
    """
    Master entry point for thumbnail generation:
    1. Checks if authentic master thumbnail already exists in thumbnails/.
    2. If NOT found, automatically synthesizes the signature series thumbnail from keyframes!
    3. Auto-generates subject-aware companion social graphics (1:1, 16:9, 9:16) in JPEG + WebP.
    4. Runs Thumbnail Visual Critic & legibility auditor.
    """
    target_w, target_h = 1920, 1080
    save_prompt_spec(metadata)

    # 1. Check for existing verified authentic master thumbnail
    existing_master = find_master_thumbnail(metadata, only_authentic=True)
    chosen_source = existing_master if (existing_master and os.path.exists(existing_master)) else custom_bg_file

    if chosen_source and os.path.exists(chosen_source):
        img = Image.open(chosen_source).convert("RGB")
        if img.size != (target_w, target_h):
            img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    else:
        # 2. Autonomous Signature Synthesis from Keyframe or Art Bank
        kf_list = metadata.get("keyframes", [])
        kf_path = None
        if kf_list:
            sorted_kfs = sorted(kf_list, key=lambda x: x.get("aesthetic_score", 0), reverse=True)
            kf_path = sorted_kfs[0].get("file_path")

        print(f"🎨 [AUTONOMOUS COMPOSITOR] Synthesizing signature series thumbnail for '{metadata.get('game_title')} Part {metadata.get('part_num')}'...")
        img = compose_signature_thumbnail(kf_path, metadata, variant="A")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img.save(output_path, "JPEG", quality=95, optimize=True, progressive=True)
    img.save(output_path.replace(".jpg", ".webp"), "WEBP", quality=95)

    # Run Visual Critic & enforce size limit
    critique = critique_thumbnail(output_path)
    print(f"💎 Master Thumbnail Finalized: {output_path} ({critique['file_size_bytes']/1024:.1f} KB)")
    print(f"   [CRITIC SCORE] Mobile Legibility: {critique['legibility']['mobile_legibility_score']}/100 | Duration Safe: {critique['legibility']['safe_zone_clear']}")

    # Automatically pre-render Variant B (Action / Boss Combat Grade) for Autonomous CTR Watchdog A/B Swapping
    try:
        game_clean = metadata.get("game_title", "Game").replace(" ", "_").replace(":", "")
        part_num = metadata.get("part_num", 1)
        var_b_path = os.path.join(THUMB_DIR, f"thumb_variant_B_{game_clean}_Part_{part_num}.jpg")
        if os.path.abspath(output_path) != os.path.abspath(var_b_path):
            kf_list = metadata.get("keyframes", [])
            alt_kf = None
            if len(kf_list) >= 2:
                sorted_kfs = sorted(kf_list, key=lambda x: x.get("aesthetic_score", 0), reverse=True)
                alt_kf = sorted_kfs[1].get("file_path")
            if alt_kf and os.path.exists(alt_kf):
                img_b = compose_signature_thumbnail(alt_kf, metadata, variant="B")
            else:
                img_b = ImageEnhance.Color(img.copy()).enhance(1.14)
                img_b = ImageEnhance.Contrast(img_b).enhance(1.12)
                img_b = ImageEnhance.Sharpness(img_b).enhance(1.20)
            img_b.save(var_b_path, "JPEG", quality=95, optimize=True, progressive=True)
    except Exception as vb_err:
        print(f"   [VARIANT B NOTE] {vb_err}")

    generate_companion_social_graphics(output_path, metadata.get("game_title", "Game"), metadata.get("part_num", 1), metadata=metadata)
    return output_path

def generate_ab_thumbnails(metadata, output_dir, custom_bg_file=None):
    """
    Standard Dual-Variant generation:
    - Variant A: Master Story / World Landmark composition
    - Variant B: High-Intensity Boss Combat / Action Grade composition
    """
    game = metadata.get("game_title", "Game").replace(" ", "_")
    part = metadata.get("part_num", 1)

    os.makedirs(output_dir, exist_ok=True)
    path_a = os.path.join(output_dir, f"thumb_variant_A_{game}_Part_{part}.jpg")
    path_b = os.path.join(output_dir, f"thumb_variant_B_{game}_Part_{part}.jpg")

    master_path = generate_thumbnail(metadata, path_a, custom_bg_file=custom_bg_file)

    # Determine background for Variant B
    kf_list = metadata.get("keyframes", [])
    action_kf_path = None
    if len(kf_list) >= 2:
        # Pick 2nd highest scored or mid/late combat frame
        sorted_kfs = sorted(kf_list, key=lambda x: x.get("aesthetic_score", 0), reverse=True)
        action_kf_path = sorted_kfs[1].get("file_path")

    if not find_master_thumbnail(metadata) and action_kf_path:
        img_b = compose_signature_thumbnail(action_kf_path, metadata, variant="B")
    elif os.path.exists(master_path):
        img_b = Image.open(master_path).convert("RGB")
        img_b = ImageEnhance.Color(img_b).enhance(1.14)
        img_b = ImageEnhance.Contrast(img_b).enhance(1.15)
        img_b = ImageEnhance.Sharpness(img_b).enhance(1.25)
    else:
        img_b = compose_signature_thumbnail(None, metadata, variant="B")

    img_b.save(path_b, "JPEG", quality=95, optimize=True, progressive=True)
    img_b.save(path_b.replace(".jpg", ".webp"), "WEBP", quality=95)
    critique_b = critique_thumbnail(path_b)
    print(f"🔥 Variant B (Action / Combat Grade) generated: {path_b} (Score: {critique_b['legibility']['mobile_legibility_score']}/100)")

    return {"variant_a": path_a, "variant_b": path_b}

def generate_thumbnail_package(metadata, output_dir=None, custom_bg_file=None):
    """
    Comprehensive pipeline helper producing full multi-format asset package:
    - Master Variant A (16:9 1920x1080 JPEG + WebP)
    - Action Variant B (16:9 1920x1080 JPEG + WebP)
    - Community Card (1:1 1080x1080 JPEG + WebP)
    - Shorts Cover Card (9:16 1080x1920 JPEG + WebP)
    """
    if not output_dir:
        output_dir = THUMB_DIR

    game = metadata.get("game_title", "Game").replace(" ", "_")
    part = metadata.get("part_num", 1)

    ab_res = generate_ab_thumbnails(metadata, output_dir, custom_bg_file=custom_bg_file)
    master_16_9 = ab_res["variant_a"]
    variant_b_16_9 = ab_res["variant_b"]

    companion = generate_companion_social_graphics(master_16_9, metadata.get("game_title", "Game"), part)

    return {
        "master_16_9": master_16_9,
        "variant_b_16_9": variant_b_16_9,
        "master_webp": master_16_9.replace(".jpg", ".webp"),
        "community_1_1": companion["square"] if companion else None,
        "shorts_9_16": companion["vertical"] if companion else None,
        "widescreen_social": companion["widescreen"] if companion else None
    }

if __name__ == "__main__":
    if len(sys.argv) > 2:
        meta_file = sys.argv[1]
        out_path = sys.argv[2]
        with open(meta_file) as f:
            meta = json.load(f)
        generate_thumbnail(meta, out_path)
    else:
        print("Master Thumbnail Generator loaded. Use as module or pass (metadata.json, output.jpg).")
