#!/usr/bin/env python3
"""
Retroactively upgrades `description` and `tags` on upcoming scheduled episodes
(AFK Journey Part 76..82 and Call of Duty: MW4 DMZ Part 22..27) using
`build_episode_modes_breakdown()`, `build_youtube_tags()`, `build_youtube_hashtags()`,
validates each via `PreflightAuditGatekeeper`, and pushes updated YouTube snippets
with `token_3.json` prioritized + `QuotaLedger` tracking.
"""

import json
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import googleapiclient.discovery
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from audit_gatekeeper import PreflightAuditGatekeeper
from quota_ledger import QuotaLedger, discover_token_files
from video_folder_watcher import (
    audit_stream_health,
    build_episode_modes_breakdown,
)
from youtube_seo_tag_engine import build_youtube_hashtags, build_youtube_tags


def is_clean_readable(text):
    if not text or len(text.strip()) < 3:
        return False
    cleaned = re.sub(r"^[^\w]+|[^\w]+$", "", text.strip())
    words = cleaned.split()
    if not words:
        return False
    allowed_alnum = {"4k", "60fps", "120fps", "15x", "10x", "5x", "3x", "2x", "3d", "lv1", "lv2", "lv3", "lv12", "mw4", "mp4", "v1", "v2"}
    short_caps_run = 0
    for w in words:
        clean_alnum = re.sub(r"[^a-zA-Z0-9]", "", w)
        clean_w = re.sub(r"[^a-zA-Z]", "", w)
        if len(clean_w) == 1 and clean_w.upper() not in ("A", "I"):
            return False
        if re.search(r"[aeiouAEIOU]{3,}", clean_w) or re.search(r"[^aeiouAEIOU]{5,}", clean_w):
            return False
        if re.search(r"\d", clean_alnum) and re.search(r"[a-zA-Z]", clean_alnum):
            if clean_alnum.lower() not in allowed_alnum and not re.match(r"^(?:lv|rank|stage|floor)\d+$", clean_alnum.lower()):
                return False
        if len(clean_w) == 2 and clean_w.isupper() and clean_w not in ("LV", "VS", "II", "IV", "VI"):
            short_caps_run += 1
            if short_caps_run >= 2:
                return False
        else:
            short_caps_run = 0
    last_w = re.sub(r"[^a-zA-Z]", "", words[-1]).lower()
    if last_w in ("of", "the", "in", "to", "for", "with", "on", "at", "by", "from", "a", "an", "and", "or", "rankin"):
        return False
    alpha = sum(c.isalpha() for c in text)
    if alpha / max(1, len(text)) < 0.72:
        return False
    if re.search(r"\d+:\d+", text):
        return False
    bad_terms = [
        "progression", "progress", "objective", "playthrough", "gameplay", "full movie",
        "special rule", "results are", "results", "victory rewards", "loading",
        "prepare for battle", "battle ended", "world chat", "channel world", "help request",
        "auto battle cleared", "claimed", "rewards obtained", "sweep complete",
        "no specific quest", "next battle", "general battle", "request completed",
        "battle begin", "standard combat", "rewards screen", "part ", "overview", "home screen",
        "main menu", "title screen", "game start", "game launch", "season initiate", "rankin"
    ]
    if any(b in text.lower() for b in bad_terms):
        return False
    if text.strip().lower() in ("velen", "white orchard", "novigrad", "skellige", "esperia", "kaer morhen"):
        return False
    return True


def extract_clean_chapter_quest(ch_line):
    if " - " not in ch_line:
        return ""
    parts = [p.strip() for p in ch_line.split(" - ") if p.strip()]
    if len(parts) < 2:
        return ""
    m_bracket = re.match(r"^\[([^\]]+)\]\s*(.*)$", parts[1])
    bracket_tag = m_bracket.group(1).strip() if m_bracket else ""
    cand = m_bracket.group(2).strip() if m_bracket else parts[1].strip()
    sub_detail = parts[2] if len(parts) >= 3 else ""
    generic_containers = [
        "elite challenge", "battle mode", "main story", "tower progress", "season event",
        "crafting & alchemy", "boss introduction", "jura tempest", "character showcase",
        "bounty contract", "guild store", "lucky flip", "kitchen", "forge", "n/a",
        "boss encounter", "main quest", "contract", "combat encounter", "story cinematic",
        "tactical engagement", "world exploration", "puzzle & traversal", "main menu", "exploration"
    ]
    if ":" in cand:
        _, rest = cand.split(":", 1)
        rest = rest.strip()
        if rest.lower() in generic_containers and sub_detail:
            cand = sub_detail
        elif bracket_tag and re.match(r"^(?:stage|floor)\s+\d+", rest, re.I) and bracket_tag.lower() not in generic_containers + ["system", "afk progress", "afk stage", "overworld", "menu"]:
            cand = f"{bracket_tag} {rest}"
        else:
            cand = rest
    cand = re.sub(r"^(?:Battling|Crafting|Clearing|Fulfilling|Manage|Managing|Challenging|Making|Searching|Inspecting|Defeating|Fighting)\s+", "", cand, flags=re.I).strip()
    if sub_detail and cand.lower() in ["alchemy workshop", "requests", "affinity", "arena mode", "arena i"] + generic_containers:
        sub_clean = re.sub(r"^(?:Battling|Crafting|Clearing|Fulfilling|Manage|Managing|Challenging|Making|Searching|Inspecting|Defeating|Fighting)\s+", "", sub_detail, flags=re.I).strip()
        if is_clean_readable(sub_clean):
            cand = sub_clean
    cand = re.sub(r"\s+(?:Boss|Combat|Event|Overview)$", "", cand, flags=re.I).strip()
    m_paren = re.match(r"^(.+?)\s*\(([^)]+)\)$", cand)
    if m_paren:
        base_part, inner_part = m_paren.group(1).strip(), m_paren.group(2).strip()
        if is_clean_readable(inner_part) and len(inner_part) >= 6:
            cand = inner_part
        else:
            cand = base_part
    return cand

QUEUE_DIR = os.path.join(BASE_DIR, "upload_queue")

TARGET_PACKAGES = (
    [f"package_AFK_Journey_Part_{p}.json" for p in range(76, 83)]
    + [f"package_Call_of_Duty_Modern_Warfare_4_DMZ_Part_{p}.json" for p in range(22, 28)]
)


def _build_yt_clients():
    """Returns ordered (token_name, yt_client) prioritizing token_3.json first."""
    discovered = discover_token_files(BASE_DIR)
    ordered = []
    if "token_3.json" in discovered:
        ordered.append("token_3.json")
    for t in discovered:
        if t not in ordered:
            ordered.append(t)

    clients = []
    for tname in ordered:
        tpath = os.path.join(BASE_DIR, tname)
        if not os.path.exists(tpath):
            continue
        try:
            creds = Credentials.from_authorized_user_file(tpath)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(tpath, "w") as tf:
                    tf.write(creds.to_json())
            yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
            clients.append((tname, yt))
        except Exception as e:
            print(f"[CLIENT INIT NOTE] Could not load {tname}: {e}")
    return clients


def _extract_funnel_prefix(existing_desc: str) -> str:
    m = re.match(r"^(▶️ NEXT EPISODE[^\n]*\n📂 FULL [^\n]*\n━+\n\n)", existing_desc or "")
    return m.group(1) if m else ""


def _resolve_date_note(pkg: dict, is_afk: bool) -> str:
    if not is_afk:
        return ""
    c_date = pkg.get("content_date") or pkg.get("creation_date") or ""
    if c_date:
        return f" ({c_date})"
    m = re.search(r"\(([^)]+)\)\s*\|", str(pkg.get("title", "")))
    if m and not m.group(1).strip().lower().startswith("part"):
        return f" ({m.group(1).strip()})"
    return ""


def _resolve_stream_labels(pkg: dict, is_afk: bool) -> dict:
    if is_afk:
        return {"res_label": "4K", "fps_label": "120FPS", "format_badge": "Native Mobile 120FPS"}
    title_str = str(pkg.get("title", ""))
    desc_str = str(pkg.get("description", ""))
    vpath = pkg.get("video_path") or pkg.get("video_file") or ""
    if vpath and os.path.exists(vpath):
        try:
            s_info = audit_stream_health(vpath)
            if s_info and s_info.get("format_badge"):
                return {
                    "res_label": s_info.get("res_label") or "1440p",
                    "fps_label": s_info.get("fps_label") or "60FPS",
                    "format_badge": s_info.get("format_badge") or "1440p 60FPS",
                }
        except Exception:
            pass
    if "1440p" in title_str or "1440p" in desc_str:
        return {"res_label": "1440p", "fps_label": "60FPS", "format_badge": "1440p 60FPS"}
    if "1080p" in title_str or "1080p" in desc_str:
        return {"res_label": "1080p", "fps_label": "60FPS", "format_badge": "1080p 60FPS"}
    return {"res_label": "4K", "fps_label": "60FPS", "format_badge": "4K 60FPS"}


def rebuild_package_metadata(pkg: dict) -> dict:
    game_title = pkg.get("game_title", "")
    part_num = int(pkg.get("part_num", 1) or 1)
    subtitle = pkg.get("dynamic_subtitle") or f"Part {part_num}"
    chapters = pkg.get("chapters") or []
    ch_text = "\n".join(chapters)
    is_afk = "afk journey" in game_title.lower()
    has_live = bool(pkg.get("has_live_commentary", False) or "live comms" in str(pkg.get("title", "")).lower())
    target_playlist_id = pkg.get("playlist_id") or ("PLfbXkLd7HSzY" if is_afk else "PLCroiscNGaGQ")

    modes_info = build_episode_modes_breakdown(game_title, chapters, subtitle=subtitle)
    chapter_highlights = []
    seen_hl = set()
    for ch_c in modes_info.get("combat_highlights", []):
        if ch_c and ch_c.lower() not in seen_hl:
            seen_hl.add(ch_c.lower())
            chapter_highlights.append(ch_c)

    for ch_line in chapters:
        q_cand = extract_clean_chapter_quest(ch_line)
        if q_cand and is_clean_readable(q_cand) and len(q_cand) <= 32:
            q_low = q_cand.lower()
            if q_low not in seen_hl and q_low not in ("opening", "story quest", "world map"):
                seen_hl.add(q_low)
                chapter_highlights.append(q_cand)

    sub_parts = [p.strip() for p in subtitle.split("&") if p.strip()]
    for sp in reversed(sub_parts):
        if sp.lower() not in seen_hl:
            chapter_highlights.insert(0, sp)
            seen_hl.add(sp.lower())

    hl_summary = ", ".join(chapter_highlights[:4]) if chapter_highlights else subtitle
    modes_section = (modes_info.get("modes_block", "") + "\n\n") if modes_info.get("modes_block") else ""

    s_labels = _resolve_stream_labels(pkg, is_afk)
    res_tag = s_labels["res_label"]
    fps_tag = s_labels["fps_label"]
    desc_format = "Native Mobile 120FPS" if is_afk else s_labels["format_badge"]
    desc_game = "AFK Journey" if is_afk else game_title
    if "witcher" in game_title.lower():
        desc_format = f"{desc_format} Next-Gen Remaster"
        desc_game = f"{game_title} (Next-Gen Remaster)"

    tag_list = build_youtube_tags(
        game_title=game_title,
        subtitle=subtitle,
        part_num=part_num,
        chapter_highlights=chapter_highlights,
        chapters_text=ch_text,
        is_short=False,
        is_afk=is_afk,
        res_label=res_tag,
        fps_label=fps_tag,
        has_live_commentary=has_live,
    )
    hashtags = build_youtube_hashtags(
        game_title=game_title,
        subtitle=subtitle,
        is_short=False,
        is_afk=is_afk,
        res_label=res_tag,
        has_live_commentary=has_live,
    )

    date_note = _resolve_date_note(pkg, is_afk)
    if has_live:
        description = (
            f"{desc_game} Part {part_num}{date_note}: {subtitle} — featuring {hl_summary} in uncut {desc_format} with live tactical commentary and match callouts.\n"
            f"Experience every high-stakes objective push, killstreak rotation, and exfil defense from start to finish.\n\n"
            f"{modes_section}"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"📂 Binge the Full {desc_game} Series Playlist: https://www.youtube.com/playlist?list={target_playlist_id}\n"
            f"👍 Drop a Like & comment your favorite loadout or moment from {subtitle} to support the archive!\n"
            f"🔔 Subscribe to The Silent Game Archive for daily {desc_format} releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
            f"{hashtags}"
        )
    else:
        g_low_desc = (desc_game or "").lower()
        if "dmz" in g_low_desc:
            second_line = "Experience every tactical infiltration, contract execution, stronghold breach, and high-stakes exfil defense with zero voiceover chatter."
        elif "multiplayer" in g_low_desc:
            second_line = "Experience fast-paced arena firefights, objective control, and killstreak rotations from start to finish with zero voiceover chatter."
        elif is_afk:
            second_line = "Experience high-deficit tower & boss clears, Phantimal pushes, and Esperia milestones in native 120FPS with zero voiceover chatter."
        else:
            second_line = "Experience the full story, world atmosphere, and high-intensity combat from start to finish with zero voiceover chatter."
        description = (
            f"{desc_game} Part {part_num}{date_note}: {subtitle} — featuring {hl_summary} in uncut {desc_format} with zero commentary.\n"
            f"{second_line}\n\n"
            f"{modes_section}"
            f"CHAPTERS:\n{ch_text}\n\n"
            f"📂 Binge the Full {desc_game} Series Playlist: https://www.youtube.com/playlist?list={target_playlist_id}\n"
            f"👍 Drop a Like & comment your favorite moment from {subtitle} to support the archive!\n"
            f"🔔 Subscribe to The Silent Game Archive for daily {desc_format} releases: https://www.youtube.com/@thesilentgamearchive?sub_confirmation=1\n\n"
            f"{hashtags}"
        )

    funnel_prefix = _extract_funnel_prefix(pkg.get("description", ""))
    full_desc = f"{funnel_prefix}{description}" if funnel_prefix else description
    # Strip any accidental forbidden term
    full_desc = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", full_desc)
    pkg["description"] = full_desc[:4950]
    pkg["tags"] = tag_list
    return pkg


def main():
    clients = _build_yt_clients()
    if not clients:
        raise RuntimeError("No authenticated YouTube OAuth clients available!")
    ledger = QuotaLedger()
    print(f"[UPGRADE] Initial YouTube quota remaining: {ledger.get_all_remaining()}")
    print(f"[UPGRADE] Authenticated client order: {[c[0] for c in clients]}")

    updated_count = 0
    for fname in TARGET_PACKAGES:
        pkg_path = os.path.join(QUEUE_DIR, fname)
        if not os.path.exists(pkg_path):
            raise FileNotFoundError(f"Missing target package: {pkg_path}")

        with open(pkg_path, "r") as f:
            pkg = json.load(f)

        pkg = rebuild_package_metadata(pkg)
        report = PreflightAuditGatekeeper(pkg, base_dir=BASE_DIR).run_full_audit()
        if not report.get("passed"):
            raise AssertionError(
                f"PreflightAuditGatekeeper failed for {fname}: {report.get('critical_failures')}"
            )

        with open(pkg_path, "w") as f:
            json.dump(pkg, f, indent=2)

        vid = pkg.get("youtube_video_id") or pkg.get("video_id")
        if not vid:
            print(f"⚠️ {fname}: audited PASS (score {report.get('audit_score')}%), no youtube_video_id to push.")
            continue

        pushed = False
        last_err = None
        for tok_name, yt in clients:
            try:
                v_res = yt.videos().list(part="snippet", id=vid).execute()
                ledger.record_usage(tok_name, "list")
                items = v_res.get("items", [])
                if not items:
                    raise RuntimeError(f"Video {vid} not found via {tok_name}")
                snippet = items[0]["snippet"]
                snippet["title"] = re.sub(
                    r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b",
                    "Playthrough",
                    pkg.get("title") or snippet.get("title", ""),
                )[:100]
                snippet["description"] = pkg["description"][:4950]
                snippet["tags"] = pkg["tags"]
                snippet["categoryId"] = str(pkg.get("category_id") or snippet.get("categoryId") or "20")

                yt.videos().update(part="snippet", body={"id": vid, "snippet": snippet}).execute()
                ledger.record_usage(tok_name, "update")
                pushed = True
                updated_count += 1
                has_modes = "IN THIS EPISODE:" in pkg["description"]
                print(
                    f"✅ {fname} ({vid}) -> audit PASS ({report.get('audit_score')}%), "
                    f"modes_block={has_modes}, tags={len(pkg['tags'])}, pushed via {tok_name}"
                )
                break
            except Exception as e:
                last_err = e
                if "quotaExceeded" in str(e):
                    print(f"[QUOTA FAILOVER] {tok_name} quota exceeded on {vid}, trying next token...")
                    continue
                raise

        if not pushed:
            raise RuntimeError(f"Failed to push snippet update for {fname} ({vid}): {last_err}")

    print(f"\n[UPGRADE COMPLETE] Updated {updated_count}/{len(TARGET_PACKAGES)} packages & live YouTube snippets.")
    print(f"[UPGRADE] Remaining YouTube quota: {ledger.get_all_remaining()}")


if __name__ == "__main__":
    main()
