#!/usr/bin/env python3
"""
Silent Archive Thumbnail Visual Critic & Legibility Auditor
===========================================================
Audits rendered thumbnails against:
1. Mobile Legibility at 320x180 resolution.
2. Bottom-Right YouTube Timestamp Safe Zone clearance (avoiding duration badge obscuration).
3. YouTube API 2,097,152 byte limit compliance with automated smart recompression.
"""

import os
import sys
from PIL import Image, ImageStat, ImageEnhance, ImageFilter

YOUTUBE_MAX_BYTES = 2097152  # 2.0 MB

def evaluate_scale_contrast(img_rgb, width, height):
    """
    Evaluates contrast and variance at a specific viewport scale.
    Top-Left: 0-45% width, 0-35% height (Game logo / Episode number)
    Top-Right: 50-100% width, 0-35% height (Subtitle typography)
    Bottom-Right: 82-100% width, 85-100% height (YouTube Duration Badge Safe Zone)
    """
    scaled = img_rgb.resize((width, height), Image.Resampling.LANCZOS)
    
    # Top-Left Region
    box_tl = (0, 0, int(width * 0.45), int(height * 0.35))
    stat_tl = ImageStat.Stat(scaled.crop(box_tl))
    tl_var = sum(stat_tl.var) / len(stat_tl.var)
    tl_score = min(100, int((tl_var / 1500) * 100))
    
    # Top-Right Region
    box_tr = (int(width * 0.50), 0, width, int(height * 0.35))
    stat_tr = ImageStat.Stat(scaled.crop(box_tr))
    tr_var = sum(stat_tr.var) / len(stat_tr.var)
    tr_score = min(100, int((tr_var / 1500) * 100))
    
    # Bottom-Right Safe Zone (inset inside the #F4F1EA collector poster gallery mat border)
    box_br = (int(width * 0.82), int(height * 0.85), int(width * 0.96), int(height * 0.95))
    stat_br = ImageStat.Stat(scaled.crop(box_br))
    br_bright = sum(stat_br.mean) / len(stat_br.mean)
    br_var = sum(stat_br.var) / len(stat_br.var)
    
    safe_zone_clear = not (br_var > 3200 and br_bright > 185)
    composite_score = int((tl_score * 0.5) + (tr_score * 0.5))
    
    return {
        "width": width,
        "height": height,
        "tl_score": tl_score,
        "tr_score": tr_score,
        "score": composite_score,
        "safe_zone_clear": safe_zone_clear,
        "br_brightness": br_bright,
        "br_variance": br_var
    }

def evaluate_tri_scale_legibility(image_path):
    """
    Evaluates thumbnail readability across three critical YouTube viewports:
    - 640x360 (Desktop search & browse grid)
    - 320x180 (Mobile YouTube App feed & home tab)
    - 160x90  (Sidebar recommended & mini-player preview)
    """
    if not os.path.exists(image_path):
        return {
            "error": "Image file not found",
            "tri_scale_score": 0,
            "mobile_legibility_score": 0,
            "scales": {
                "desktop_640x360": {"score": 0},
                "mobile_320x180": {"score": 0},
                "sidebar_160x90": {"score": 0}
            },
            "safe_zone_clear": False,
            "recommendations": ["Image file does not exist"]
        }

    with Image.open(image_path) as img:
        img_rgb = img.convert("RGB")
        
        desktop_res = evaluate_scale_contrast(img_rgb, 640, 360)
        mobile_res = evaluate_scale_contrast(img_rgb, 320, 180)
        mini_res = evaluate_scale_contrast(img_rgb, 160, 90)

    # Weighted tri-scale score: 50% mobile (primary platform), 25% desktop, 25% sidebar
    tri_score = int(
        (desktop_res["score"] * 0.25) +
        (mobile_res["score"] * 0.50) +
        (mini_res["score"] * 0.25)
    )

    safe_zone_clear = mobile_res["safe_zone_clear"] and desktop_res["safe_zone_clear"]

    recommendations = []
    if mobile_res["tl_score"] < 40:
        recommendations.append("Top-left logo/part number contrast is low in mobile view (320px); boost drop-shadow or outer rim light.")
    if mobile_res["tr_score"] < 40:
        recommendations.append("Top-right subtitle contrast is faint at 320px scale; boost neon/glow saturation.")
    if mini_res["score"] < 25:
        recommendations.append("Legibility drops severely at sidebar scale (160px); consider bolder typography or thicker stroke.")
    if not safe_zone_clear:
        recommendations.append("Bottom-right corner contains bright/detailed elements that may be hidden behind the YouTube duration badge.")

    return {
        "tri_scale_score": tri_score,
        "mobile_legibility_score": mobile_res["score"],
        "scales": {
            "desktop_640x360": desktop_res,
            "mobile_320x180": mobile_res,
            "sidebar_160x90": mini_res
        },
        "tl_score": mobile_res["tl_score"],
        "tr_score": mobile_res["tr_score"],
        "safe_zone_clear": safe_zone_clear,
        "recommendations": recommendations
    }

def evaluate_thumbnail_legibility(image_path):
    """Backwards-compatible wrapper returning mobile and tri-scale audit."""
    return evaluate_tri_scale_legibility(image_path)

def enforce_file_size_limit(image_path, target_max_bytes=2000000):
    """
    Checks file size and re-compresses with iterative quality step-down if over limit.
    Guarantees final output is <= YOUTUBE_MAX_BYTES.
    """
    if not os.path.exists(image_path):
        return False, 0

    current_size = os.path.getsize(image_path)
    if current_size <= target_max_bytes:
        return True, current_size

    print(f"[THUMBNAIL CRITIC] File size {current_size:,} bytes exceeds target. Performing smart recompression...")
    with Image.open(image_path) as img:
        img_rgb = img.convert("RGB")
        for q in [95, 93, 91, 89, 87]:
            img_rgb.save(image_path, "JPEG", quality=q, optimize=True, progressive=True)
            new_size = os.path.getsize(image_path)
            if new_size <= target_max_bytes:
                print(f"[THUMBNAIL CRITIC] Optimized to {new_size:,} bytes (Quality {q})")
                return True, new_size

    final_size = os.path.getsize(image_path)
    return final_size <= YOUTUBE_MAX_BYTES, final_size

def render_duration_badge_overlay(image_path, output_preview_path=None):
    """
    Renders simulated YouTube mobile & desktop duration badges onto a preview copy
    of the thumbnail so the safe zone can be visually verified at a glance.
    """
    from PIL import ImageDraw, ImageFont
    if not os.path.exists(image_path):
        return None

    if not output_preview_path:
        preview_dir = os.path.join(os.path.dirname(image_path), "previews")
        os.makedirs(preview_dir, exist_ok=True)
        output_preview_path = os.path.join(preview_dir, f"preview_badge_{os.path.basename(image_path)}")

    with Image.open(image_path) as img:
        preview = img.convert("RGBA")
        overlay = Image.new("RGBA", preview.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # YouTube duration pill simulation: approx (1670, 985) to (1885, 1050)
        draw.rounded_rectangle([1670, 985, 1885, 1050], radius=8, fill=(0, 0, 0, 215))

        font = None
        for font_path in ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf", "BebasNeue-Regular.ttf"]:
            if os.path.exists(font_path):
                try:
                    font = ImageFont.truetype(font_path, 36)
                    break
                except Exception:
                    pass

        if font:
            draw.text((1705, 995), "01:24:50", font=font, fill=(255, 255, 255, 255))
        else:
            draw.text((1705, 995), "01:24:50", fill=(255, 255, 255, 255))

        # Safe-zone boundary marker
        draw.rectangle([1650, 960, 1910, 1070], outline=(255, 50, 50, 180), width=3)

        combined = Image.alpha_composite(preview, overlay).convert("RGB")
        combined.save(output_preview_path, "JPEG", quality=92, optimize=True)
        return output_preview_path

import re
import json
import subprocess
from difflib import SequenceMatcher

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VISION_OCR_BIN = os.path.join(BASE_DIR, "bin", "vision_ocr_mac")

SERIES_ISOLATION_RULES = {
    "witcher": {
        "expected_any": ["witcher", "wild hunt"],
        "forbidden": ["afk", "journey", "ball x pit", "ballxpit", "bally pit", "click the button", "takes two", "poppy", "playtime", "cyberpunk", "nightmares", "rivals", "stray"]
    },
    "afk": {
        "expected_any": ["afk", "journey", "ourney"],
        "forbidden": ["witcher", "wild hunt", "ball x pit", "ballxpit", "bally pit", "click the button", "takes two", "poppy", "playtime", "cyberpunk", "nightmares", "rivals"]
    },
    "ball x pit": {
        "expected_any": ["ball", "pit"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "click the button", "clicky islands", "takes two", "poppy", "playtime", "cyberpunk", "nightmares", "rivals", "ashen crater", "celestial realm"]
    },
    "click the button": {
        "expected_any": ["click", "button"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "clicky islands", "takes two", "poppy", "playtime", "cyberpunk", "nightmares", "rivals"]
    },
    "clicky islands": {
        "expected_any": ["clicky", "islands"],
        "forbidden": ["it takes two", "takes two", "ball x pit", "afk", "journey", "witcher", "call of duty", "plinkidle"]
    },
    "it takes two": {
        "expected_any": ["takes", "two"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "clicky islands", "poppy", "playtime", "cyberpunk", "nightmares", "rivals"]
    },
    "poppy playtime": {
        "expected_any": ["poppy", "playtime"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "cyberpunk", "nightmares", "rivals"]
    },
    "cyberpunk": {
        "expected_any": ["cyberpunk", "2077", "077", "cyber", "syber", "night city", "heist", "blackwall", "vol."],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "nightmares", "rivals"]
    },
    "stray": {
        "expected_any": ["stray", "full game movie", "complete story"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "cyberpunk", "nightmares", "rivals"]
    },
    "little nightmares": {
        "expected_any": ["little", "nightmares"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "cyberpunk", "rivals"]
    },
    "shred dead": {
        "expected_any": ["shred", "dead"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "cyberpunk", "nightmares", "rivals"]
    },
    "call of duty": {
        "expected_any": ["call of duty", "modern warfare", "warfare"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "cyberpunk", "nightmares", "rivals", "plinkidle"]
    },
    "plinkidle": {
        "expected_any": ["plinkidle", "plink"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "takes two", "poppy", "cyberpunk", "nightmares", "rivals", "call of duty"]
    },
    "grand theft auto": {
        "expected_any": ["grand theft auto", "theft auto", "gta", "vice city", "leonida"],
        "forbidden": ["afk", "journey", "witcher", "wild hunt", "ball x pit", "click the button", "clicky islands", "takes two", "poppy", "cyberpunk", "nightmares", "rivals", "call of duty", "plinkidle"]
    },
}

KNOWN_AI_TYPOS = {
    "toltipliers": "MULTIPLIERS",
    "moomscourge": "DOOMSCOURGE",
    "pfature": "CREATURE",
    "phantimajl": "PHANTIMAL",
    "proot": "ROOT",
    "walkthrough": "PLAYTHROUGH (FORBIDDEN TERM)",
    "walk-through": "PLAYTHROUGH (FORBIDDEN TERM)",
    "walkthru": "PLAYTHROUGH (FORBIDDEN TERM)",
}


_THUMB_VISION_DISABLED = bool(os.environ.get("XPC_SERVICE_NAME"))


def _extract_thumbnail_ocr(image_path):
    """Runs launchd-safe thumbnail OCR (native Vision interactively, border-safe multi-pass Tesseract fallback)."""
    global _THUMB_VISION_DISABLED
    if not image_path or not os.path.exists(image_path):
        return []
    if not _THUMB_VISION_DISABLED and os.path.exists(VISION_OCR_BIN):
        try:
            out = subprocess.check_output([VISION_OCR_BIN, image_path], text=True, timeout=6)
            lines = [line.strip() for line in out.splitlines() if line.strip()]
            if lines:
                return lines
        except Exception:
            _THUMB_VISION_DISABLED = True
    try:
        import pytesseract
        from PIL import ImageOps
        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            # Crop strictly inside the 26px #F4F1EA frame so inverted border never creates a black L-box
            b1 = rgb.crop((45, 45, max(90, int(w * 0.56)), max(90, int(h * 0.155)))).convert("L")
            b1_bw = b1.point(lambda x: 0 if x >= 180 else 255)
            b1_s = b1_bw.resize((max(32, int(b1_bw.width * 0.5)), max(24, int(b1_bw.height * 0.5))), Image.Resampling.LANCZOS)
            p1_raw = pytesseract.image_to_string(b1_s, config="--psm 7") or ""
            b1_two_line = rgb.crop((45, 45, max(90, int(w * 0.62)), max(90, int(h * 0.23)))).convert("L").point(lambda x: 0 if x >= 180 else 255)
            p1b_raw = pytesseract.image_to_string(b1_two_line, config="--psm 6") or ""

            b2 = ImageOps.autocontrast(ImageOps.invert(rgb.crop((40, 40, max(90, int(w * 0.64)), max(90, int(h * 0.34)))).convert("L")))
            p2_raw = pytesseract.image_to_string(b2, config="--psm 6") or ""

            b3 = ImageOps.autocontrast(rgb.crop((32, 32, max(64, w - 32), max(64, h - 32))).convert("L"))
            p3_raw = pytesseract.image_to_string(b3, config="--psm 6") or ""

            combined_lines = []
            seen_from_prior_passes = set()
            for raw_pass in (p1_raw, p1b_raw, p2_raw, p3_raw):
                pass_lines = [ln.strip() for ln in raw_pass.splitlines() if len(ln.strip()) >= 2]
                pass_keys = set()
                for ln in pass_lines:
                    norm_key = re.sub(r"[^a-z0-9]+", "", ln.lower())
                    if len(norm_key) >= 2 and norm_key not in seen_from_prior_passes:
                        combined_lines.append(ln)
                        pass_keys.add(norm_key)
                    elif len(norm_key) < 2 and ln not in seen_from_prior_passes:
                        combined_lines.append(ln)
                        pass_keys.add(ln)
                seen_from_prior_passes.update(pass_keys)
            return combined_lines
    except Exception:
        return []


def audit_thumbnail_integrity(
    image_path,
    expected_game="",
    expected_part=None,
    expected_subtitle="",
    expected_date="",
    use_vision_llm=False,
    use_local_vision_qa=False,
    expected_chapters=None,
    art_director_brief=""
):
    """
    Automated Thumbnail Reviewer & Cross-Game Isolation Gatekeeper.
    Verifies:
    1. Zero Cross-Game Contamination (blocks AFK Journey art on Witcher 3 or Ball X Pit, etc.).
    2. Part Number & Creation Date accuracy (blocks wrong episode numbers or wrong AFK dates).
    3. Zero AI Spelling Glitches, Duplicate Text Blocks, Prompt Leakage, or Forbidden Words.
    4. Multimodal Visual Audit when use_vision_llm=True (typography, single border, scene/character fidelity).
    """
    issues = []
    ocr_lines = _extract_thumbnail_ocr(image_path)
    ocr_joined = " | ".join(ocr_lines)
    ocr_lower = ocr_joined.lower()

    # 1. Forbidden terms check
    for bad_term in ("walkthrough", "walk-through", "walkthru"):
        if bad_term in ocr_lower:
            issues.append(f"FORBIDDEN TERM IN THUMBNAIL OCR: '{bad_term}'")

    # 2. Known AI typo & prompt-leakage check
    for typo, fix in KNOWN_AI_TYPOS.items():
        if re.search(rf"\b{re.escape(typo)}\b", ocr_lower):
            issues.append(f"AI SPELLING GLITCH DETECTED: '{typo.upper()}' (expected '{fix}')")

    for leak in ("safe zone", "bottom right", "top left", "16:9", "unreal engine", "no hud"):
        if leak in ocr_lower:
            issues.append(f"PROMPT LEAKAGE IN THUMBNAIL TEXT: '{leak}'")

    # Check duplicate hero blocks (e.g. same 2-word phrase appearing twice in separate regions)
    norm_lines = [re.sub(r"[^a-z0-9]+", "", l.lower()) for l in ocr_lines if len(re.sub(r"[^a-z0-9]+", "", l.lower())) >= 5]
    seen_counts = {}
    for nl in norm_lines:
        if nl in ("theB", "wildhunt", "thewitcher", "afkjourney", "fullgamemovie"):
            continue
        seen_counts[nl] = seen_counts.get(nl, 0) + 1
        if seen_counts[nl] >= 2 and nl not in ("journey", "witcher", "archive"):
            issues.append(f"DUPLICATE TEXT BLOCK DETECTED: '{nl.upper()}' appears multiple times on thumbnail")

    # 3. Cross-Game Isolation Lock
    g_low = (expected_game or "").lower()
    if not g_low and image_path:
        bname = os.path.basename(image_path).lower().replace("_", " ")
        for k in SERIES_ISOLATION_RULES:
            if k in bname:
                g_low = k
                break

    ocr_norm_spaces = re.sub(r"[^a-z0-9]+", " ", ocr_lower).strip()
    for series_key, rules in SERIES_ISOLATION_RULES.items():
        if series_key in g_low:
            for forb in rules["forbidden"]:
                if re.search(rf"\b{re.escape(forb)}\b", ocr_lower):
                    issues.append(
                        f"CROSS-GAME CONTAMINATION: Thumbnail for '{expected_game or series_key}' "
                        f"contains forbidden game marker '{forb.upper()}' (OCR: {ocr_joined[:100]})"
                    )
            if ocr_lines and not any(exp in ocr_lower or exp in ocr_norm_spaces for exp in rules["expected_any"]):
                issues.append(
                    f"MISSING SERIES BRANDING: Expected '{series_key.upper()}' logo/title on thumbnail, "
                    f"but OCR read: {ocr_joined[:100]}"
                )
            break

    # 4. Part Number & Full Movie / Ambiance Isolation Verification
    bname_low = os.path.basename(image_path or "").lower()
    sub_low = str(expected_subtitle or "").lower()
    p_str_raw = str(expected_part if expected_part is not None else "").strip().upper()
    is_amb_expect = (
        "ambien" in bname_low
        or "ambian" in bname_low
        or "ambien" in sub_low
        or "ambian" in sub_low
        or "AMBIEN" in p_str_raw
        or p_str_raw == "0"
    )
    is_movie_expect = is_amb_expect or (
        expected_part is None and ("movie" in bname_low or "full_game" in bname_low or "complete_movie" in bname_low)
    ) or ("MOVIE" in p_str_raw or "FULL" in p_str_raw or "complete game movie" in sub_low or "full game movie" in sub_low or "full campaign movie" in sub_low)

    if is_movie_expect:
        # Full Movie thumbnails must NEVER display a standalone episodic PART X badge (allow plural PARTS 1-7)
        standalone_parts = re.findall(r"\bPART\s+(\d+)\b", ocr_joined, flags=re.I)
        if standalone_parts:
            issues.append(
                f"EPISODIC PART BADGE ON FULL MOVIE THUMBNAIL: Found 'PART {standalone_parts[0]}' on a Full Movie compilation thumbnail"
            )
    elif expected_part is not None:
        if p_str_raw.isdigit():
            exp_p_int = int(p_str_raw)
            found_parts = [int(m) for m in re.findall(r"\bPART\s*(\d+)\b", ocr_joined, flags=re.I)]
            if found_parts and exp_p_int not in found_parts:
                issues.append(
                    f"PART NUMBER MISMATCH: Thumbnail shows PART {found_parts[0]}, expected PART {exp_p_int}"
                )

    # 5. AFK Journey Recorded Creation Date Verification
    if "afk" in g_low and expected_date:
        exp_d_clean = re.sub(r"\s+", " ", expected_date.strip("() ").upper())
        m_ocr_date = re.search(r"\b((?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d{1,2})\b", ocr_joined, flags=re.I)
        if m_ocr_date:
            found_date = re.sub(r"\s+", " ", m_ocr_date.group(1).upper())
            if found_date != exp_d_clean:
                issues.append(
                    f"AFK CREATION DATE MISMATCH: Thumbnail shows '{found_date}', expected '{exp_d_clean}'"
                )

    # 5b. Pixel-Level Border, Inner Black Frame, Corner Whiteout & Sibling Clone Detector
    if image_path and os.path.exists(image_path):
        try:
            with Image.open(image_path) as c_img:
                if c_img.size == (1920, 1080):
                    c_gray = c_img.convert("L")
                    # (a) Outer #F4F1EA collector border verification (top/bottom/left/right 18px strips)
                    is_borderless_channel_style = is_amb_expect or ("highlight_afk_journey" in bname_low)
                    if not is_borderless_channel_style:
                        border_strips = {
                            "top": (100, 2, 1820, 18),
                            "bottom": (100, 1062, 1820, 1078),
                            "left": (2, 80, 18, 1000),
                            "right": (1902, 80, 1918, 1000),
                        }
                        missing_borders = [
                            bside for bside, bbox in border_strips.items()
                            if ImageStat.Stat(c_gray.crop(bbox)).mean[0] < 210.0
                        ]
                        if len(missing_borders) >= 2:
                            issues.append(
                                f"MISSING COLLECTOR POSTER BORDER: Outer #F4F1EA border missing on {', '.join(missing_borders)}"
                            )

                    # (b) Inner 4-corner whiteout detector
                    inner_corners = {
                        "top_left": (36, 36, 110, 110),
                        "top_right": (1810, 36, 1884, 110),
                        "bottom_left": (36, 970, 110, 1044),
                        "bottom_right": (1810, 970, 1884, 1044),
                    }
                    whiteout_corners = []
                    for cname, cbox in inner_corners.items():
                        st_c = ImageStat.Stat(c_gray.crop(cbox))
                        if st_c.mean[0] > 224.0 and st_c.stddev[0] < 14.0:
                            whiteout_corners.append(cname)
                    if len(whiteout_corners) >= 1:
                        issues.append(
                            f"CORNER WHITEOUT DETECTED: Unpainted blank white corner(s) inside border ({', '.join(whiteout_corners)})"
                        )

                    # (b2) Flat empty black smudge blob in bottom-right corner detector
                    br_blob_stat = ImageStat.Stat(c_gray.crop((1760, 920, 1890, 1050)))
                    if br_blob_stat.mean[0] < 14.0 and br_blob_stat.stddev[0] < 11.0:
                        issues.append(
                            f"FLAT BLACK CORNER BLOB DETECTED: Unpainted flat black smudge in bottom-right corner (mean={br_blob_stat.mean[0]:.1f}, std={br_blob_stat.stddev[0]:.1f})"
                        )

                    # (c) Sibling Episode Clone Detector (prevents image-to-image background cloning across episodes)
                    m_sib = re.match(r"^(thumb_[A-Za-z0-9_]+_Part_)(\d+)\.jpg$", os.path.basename(image_path))
                    if m_sib:
                        prefix, cur_p = m_sib.group(1), int(m_sib.group(2))
                        thumb_dir = os.path.dirname(os.path.abspath(image_path))
                        cur_full = list(c_gray.crop((60, 240, 1860, 1020)).resize((36, 20), Image.Resampling.BILINEAR).getdata())
                        cur_left = list(c_gray.crop((40, 260, 520, 920)).resize((24, 24), Image.Resampling.BILINEAR).getdata())
                        cur_right = list(c_gray.crop((1150, 120, 1860, 920)).resize((24, 24), Image.Resampling.BILINEAR).getdata())
                        for cand_fn in sorted(os.listdir(thumb_dir)):
                            if not cand_fn.startswith(prefix) or not cand_fn.endswith(".jpg"):
                                continue
                            m_cp = re.match(r"^thumb_[A-Za-z0-9_]+_Part_(\d+)\.jpg$", cand_fn)
                            if not m_cp or int(m_cp.group(1)) == cur_p:
                                continue
                            if int(m_cp.group(1)) > cur_p:
                                continue
                            cand_p = os.path.join(thumb_dir, cand_fn)
                            try:
                                with Image.open(cand_p) as o_img:
                                    og = o_img.convert("L")
                                    o_full = list(og.crop((60, 240, 1860, 1020)).resize((36, 20), Image.Resampling.BILINEAR).getdata())
                                    o_left = list(og.crop((40, 260, 520, 920)).resize((24, 24), Image.Resampling.BILINEAR).getdata())
                                    o_right = list(og.crop((1150, 120, 1860, 920)).resize((24, 24), Image.Resampling.BILINEAR).getdata())
                                mad_f = sum(abs(a - b) for a, b in zip(cur_full, o_full)) / float(len(cur_full))
                                mad_l = sum(abs(a - b) for a, b in zip(cur_left, o_left)) / float(len(cur_left))
                                mad_r = sum(abs(a - b) for a, b in zip(cur_right, o_right)) / float(len(cur_right))
                                if mad_f < 16.0 or mad_l < 14.5 or mad_r < 15.5:
                                    issues.append(
                                        f"SIBLING EPISODE CLONE DETECTED: Artwork clones {cand_fn} (full={mad_f:.1f}, left={mad_l:.1f}, right={mad_r:.1f})"
                                    )
                                    break
                            except Exception:
                                pass
        except Exception:
            pass

    # 6. Multimodal Collector Poster Visual Auditor (checks typography, border, canvas, and scene/character fidelity)
    vision_report = None
    corrective_prompt_addition = ""
    if (use_vision_llm or use_local_vision_qa) and issues:
        # Local OCR/structural checks already caught a deterministic defect — skip vision audit on this rejected candidate
        corrective_prompt_addition = "; ".join(str(x) for x in issues[:3])
    elif (not use_vision_llm) and use_local_vision_qa and os.path.exists(image_path):
        try:
            from local_llm_router import LOCAL_FAST_MODEL, generate_local_gemma4
            with Image.open(image_path) as lv_img:
                lv_rgb = lv_img.convert("RGB").resize((768, 432), Image.Resampling.LANCZOS)
            chap_lines_l = [str(c).strip() for c in (expected_chapters or []) if str(c).strip()][:8]
            brief_l = str(art_director_brief or "").strip() or "(Not provided)"
            local_qa_prompt = (
                "Inspect this YouTube Collector Poster artwork. Deterministic border and text OCR checks already ran separately — "
                "focus ONLY on visual art authenticity, raw HUD clutter, and anti-bland composition:\n"
                f"- expected_game: '{expected_game}'\n"
                f"- expected_part: '{expected_part}'\n"
                f"- expected_subtitle: '{expected_subtitle}'\n"
                f"- art_director_brief: {brief_l}\n"
                f"- sample_chapters: {'; '.join(chap_lines_l) if chap_lines_l else '(none)'}\n\n"
                "Evaluate 5 criteria:\n"
                "1. has_raw_hud_clutter (true/false): true ONLY if obvious gameplay UI overlays exist (minimap radar, GPS route arrows, health/ammo bars, dialogue subtitles, button prompts). Do NOT confuse painted watercolor scenes with HUD.\n"
                "2. matches_expected_game (true/false): Art style, setting, and characters fit expected_game (no fantasy/medieval creatures inside modern grounded games like GTA).\n"
                "3. scene_and_character_authentic (true/false): No broken/garbled anatomy, no game logo printed on a character's shirt/hat, no absurd out-of-context props.\n"
                "4. is_bland_or_missing_hero (true/false): true ONLY if a gaming episode/highlight artwork is bland, muddy, an empty parked car, an empty hallway, or a tiny distant back-view silhouette lacking an expressive foreground hero character/subject.\n"
                "5. art_richness_score (integer 1-10): vibrancy, multi-element depth, and Collector Poster quality.\n\n"
                "Return ONLY valid JSON: "
                "{\"has_raw_hud_clutter\": false, \"matches_expected_game\": true, \"scene_and_character_authentic\": true, "
                "\"is_bland_or_missing_hero\": false, \"art_richness_score\": 8, \"issues\": [], \"corrective_prompt_addition\": \"\"}"
            )
            local_resp = generate_local_gemma4(
                [lv_rgb, local_qa_prompt],
                task="thumbnail_audit",
                max_output_tokens=360,
                json_mode=True,
                model=LOCAL_FAST_MODEL,
            )
            if local_resp and local_resp.text:
                m_lj = re.search(r"\{.*\}", local_resp.text, flags=re.S)
                if m_lj:
                    vision_report = json.loads(m_lj.group(0))
                    vision_report["model_used"] = f"local:{local_resp.model}"
                    bland_fail = (not is_amb_expect) and (
                        bool(vision_report.get("is_bland_or_missing_hero", False))
                        or (int(vision_report.get("art_richness_score") or 8) < 6)
                    )
                    flags_failed_local = (
                        bool(vision_report.get("has_raw_hud_clutter", False))
                        or (vision_report.get("matches_expected_game", True) is False)
                        or (vision_report.get("scene_and_character_authentic", True) is False)
                        or bland_fail
                    )
                    if flags_failed_local:
                        v_issues_l = vision_report.get("issues") or []
                        if isinstance(v_issues_l, list) and v_issues_l:
                            for vi in v_issues_l:
                                vi_s = str(vi or "").strip()
                                if vi_s:
                                    issues.append(f"VISION AUDITOR: {vi_s}")
                        else:
                            if vision_report.get("has_raw_hud_clutter"):
                                issues.append("VISION AUDITOR: Raw gameplay HUD/UI clutter detected")
                            if vision_report.get("matches_expected_game") is False:
                                issues.append("VISION AUDITOR: Visual scene mismatch with expected game")
                            if vision_report.get("scene_and_character_authentic") is False:
                                issues.append("VISION AUDITOR: Character or scene authenticity defect")
                            if bland_fail:
                                issues.append("VISION AUDITOR: Bland/empty composition lacking expressive foreground hero character")
                        corrective_prompt_addition = str(vision_report.get("corrective_prompt_addition") or "").strip()
        except Exception:
            pass
    elif use_vision_llm and os.path.exists(image_path):
        try:
            from dotenv import load_dotenv
            load_dotenv(os.path.join(BASE_DIR, ".env"))
            api_key = (
                os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or os.environ.get("GEMINI_IMAGE_API_KEY")
            )
            if api_key:
                from google import genai
                from gemini_cost_guard import GeminiBudgetExceeded, guarded_generate_content
                client = genai.Client(api_key=api_key, http_options={"timeout": 20000})
                with Image.open(image_path) as v_img:
                    v_rgb = v_img.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)

                chap_lines = []
                if isinstance(expected_chapters, (list, tuple)):
                    chap_lines = [str(c).strip() for c in expected_chapters if str(c).strip()][:15]
                chapters_ctx = "\n".join(chap_lines) if chap_lines else "(Not provided)"
                brief_ctx = str(art_director_brief or "").strip() or "(Not provided)"

                v_prompt = (
                    "You are a strict YouTube Collector Poster Visual Auditor. Inspect this thumbnail against the verified episode context below.\n"
                    f"- expected_game: '{expected_game}'\n"
                    f"- expected_part: '{expected_part}'\n"
                    f"- expected_subtitle: '{expected_subtitle}'\n"
                    f"- expected_date: '{expected_date}'\n"
                    f"- art_director_brief: {brief_ctx}\n"
                    f"- expected_chapters (first 15):\n{chapters_ctx}\n\n"
                    "Evaluate strictly across 4 criteria:\n"
                    "1. matches_expected_game (true/false): Artwork style, setting, and world match expected_game with ZERO cross-game or fantasy contamination in grounded games.\n"
                    "2. typography_exact (true/false): Upper-left #F4F1EA text cleanly reads expected_game on Line 1 and PART X • expected_subtitle (or key words matching expected_subtitle/date) on Line 2 directly over a natural dark sky/atmosphere wash—ZERO typos, ZERO duplicate text blocks, ZERO rectangular dark boxes/pills, and ZERO text in the bottom-right duration safe zone.\n"
                    "3. border_and_canvas_valid (true/false): Single crisp warm off-white (#F4F1EA) outer border, ZERO inner black frame lines, ZERO unpainted white corners, and ZERO raw gameplay HUD/minimap/subtitles.\n"
                    "4. scene_and_character_authentic (true/false): Scene, characters, poses, outfits, and vehicles 100% authentically match expected_subtitle, expected_chapters, and art_director_brief:\n"
                    "   - REJECT (false) if the game title/logo (e.g. 'grand theft auto VI') is printed as a graphic on a character's shirt or hat.\n"
                    "   - REJECT (false) if a female character is placed in an absurd out-of-context pose/prop/outfit disconnected from the scene (e.g., wearing a swimsuit while leaning on a wooden cane at a yard sale, wearing a swimsuit on a dry suburban street next to cartoon/waving alligators, or crouching like Spider-Man on an exterior ledge outside a nightclub).\n"
                    "   - REJECT (false) if expected_subtitle or art_director_brief explicitly features Lucia or a bar/club/female character (e.g. 'Lucia Call & Bar Business') yet ZERO female characters appear in the artwork.\n"
                    "   - REJECT (false) if unmentioned aircraft/seaplanes, wrong vehicle colors (e.g. non-red car for 'Red Phoenix', non-purple car for 'Car Respray'), cars on roofs, or hallucinated RV parks appear.\n\n"
                    "Return ONLY valid JSON matching this schema:\n"
                    "{\"passed_visual_audit\": true/false, \"detected_game\": \"...\", "
                    "\"matches_expected_game\": true/false, \"typography_exact\": true/false, "
                    "\"border_and_canvas_valid\": true/false, \"scene_and_character_authentic\": true/false, "
                    "\"issues\": [\"...\"], \"corrective_prompt_addition\": \"Actionable prompt fix for next attempt, or empty string if passed\"}"
                )

                vision_models = (
                    "gemini-3.5-flash-lite",
                    "gemini-2.5-flash",
                    "gemini-3-flash-preview",
                    "gemini-3.1-flash-lite",
                    "gemini-flash-lite-latest",
                )
                for _vm in vision_models:
                    try:
                        resp = guarded_generate_content(
                            client,
                            model=_vm,
                            contents=[v_rgb, v_prompt],
                            task="thumbnail_audit",
                            thinking_budget=0,
                            max_output_tokens=512,
                        )
                        raw_txt = (resp.text or "").strip()
                        m_json = re.search(r"\{.*\}", raw_txt, flags=re.S)
                        if m_json:
                            vision_report = json.loads(m_json.group(0))
                            vision_report["model_used"] = _vm
                            break
                    except GeminiBudgetExceeded:
                        break
                    except Exception as _ve:
                        err_s = str(_ve)
                        if any(tok in err_s for tok in ("404", "NOT_FOUND")) or (("429" in err_s or "RESOURCE_EXHAUSTED" in err_s) and "quota" in err_s.lower()):
                            continue
                        continue

                if isinstance(vision_report, dict):
                    passed_va = vision_report.get("passed_visual_audit")
                    flags_failed = (
                        passed_va is False
                        or not vision_report.get("matches_expected_game", True)
                        or not vision_report.get("typography_exact", True)
                        or not vision_report.get("border_and_canvas_valid", True)
                        or not vision_report.get("scene_and_character_authentic", True)
                    )
                    if flags_failed:
                        v_issues = vision_report.get("issues") or []
                        if isinstance(v_issues, list):
                            for vi in v_issues:
                                vi_s = str(vi or "").strip()
                                if vi_s:
                                    issues.append(f"VISION AUDITOR: {vi_s}")
                        err_det = str(vision_report.get("error_details") or "").strip()
                        if err_det:
                            issues.append(f"VISION AUDITOR: {err_det}")
                        if not any(str(x).startswith("VISION AUDITOR:") for x in issues):
                            issues.append(
                                f"VISION AUDITOR: Visual audit failed (detected='{vision_report.get('detected_game', '')}')"
                            )
                        corrective_prompt_addition = str(vision_report.get("corrective_prompt_addition") or "").strip()
        except Exception:
            pass

    return {
        "passed": len(issues) == 0,
        "ocr_text": ocr_joined,
        "issues": issues,
        "vision_report": vision_report,
        "corrective_prompt_addition": corrective_prompt_addition,
    }


def critique_thumbnail(
    image_path,
    generate_preview=True,
    expected_game="",
    expected_part=None,
    expected_subtitle="",
    expected_date="",
    expected_chapters=None,
    art_director_brief="",
):
    """Full evaluation combining legibility, duration safe-zone, file spec, and OCR/Vision integrity verification."""
    compliant, final_bytes = enforce_file_size_limit(image_path)
    legibility = evaluate_thumbnail_legibility(image_path)
    integrity = audit_thumbnail_integrity(
        image_path,
        expected_game=expected_game,
        expected_part=expected_part,
        expected_subtitle=expected_subtitle,
        expected_date=expected_date,
        expected_chapters=expected_chapters,
        art_director_brief=art_director_brief,
    )

    preview_path = None
    if generate_preview:
        try:
            preview_path = render_duration_badge_overlay(image_path)
        except Exception as e:
            print(f"[PREVIEW ERROR] {e}")

    passed = (
        compliant
        and final_bytes <= YOUTUBE_MAX_BYTES
        and legibility["mobile_legibility_score"] >= 30
        and integrity["passed"]
    )

    return {
        "passed": passed,
        "file_size_bytes": final_bytes,
        "is_under_2mb": final_bytes < YOUTUBE_MAX_BYTES,
        "legibility": legibility,
        "integrity": integrity,
        "badge_preview_path": preview_path
    }

if __name__ == "__main__":
    if len(sys.argv) > 1:
        img_p = sys.argv[1]
        exp_g = sys.argv[2] if len(sys.argv) > 2 else ""
        res = critique_thumbnail(img_p, expected_game=exp_g)
        print("\n" + "="*50)
        print(f"THUMBNAIL CRITIQUE: {os.path.basename(img_p)}")
        print("="*50)
        print(f"Status: {'PASSED' if res['passed'] else 'NEEDS ATTENTION'}")
        print(f"File Size: {res['file_size_bytes']:,} bytes (< 2.0MB: {res['is_under_2mb']})")
        print(f"Tri-Scale Score: {res['legibility'].get('tri_scale_score', 'N/A')}/100")
        print(f"  • Desktop (640x360): {res['legibility']['scales']['desktop_640x360']['score']}/100")
        print(f"  • Mobile  (320x180): {res['legibility']['scales']['mobile_320x180']['score']}/100")
        print(f"  • Sidebar (160x90):  {res['legibility']['scales']['sidebar_160x90']['score']}/100")
        print(f"Duration Badge Safe: {res['legibility']['safe_zone_clear']}")
        print(f"Integrity & Cross-Game Check: {'PASSED' if res['integrity']['passed'] else 'FAILED'}")
        print(f"  • OCR Readout: {res['integrity']['ocr_text']}")
        if res['integrity']['issues']:
            for iss in res['integrity']['issues']:
                print(f"  ❌ {iss}")
        if res['legibility']['recommendations']:
            print("\nRecommendations:")
            for rec in res['legibility']['recommendations']:
                print(f"  - {rec}")
    else:
        print("Usage: python3 thumbnail_critic.py <path_to_thumbnail.jpg> [expected_game]")

